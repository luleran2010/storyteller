"""The consulting chat agent loop (plan 5.8), ported from Kompass: answer with tools, cite, check, repair once.

    user message
      -> model <-> tools        (stream text, run tool calls until the model answers)
      -> finalise               (expand {{F3}} fact references, auto-cite unambiguous numbers)
      -> check                  (citations, then sentence checks C1-C6 and the claim guard)
      -> clean? done : [Citation check] / [Sentence check] message -> model again (``repair_attempts`` times)

The model runs locally on Ollama, called through the official ``anthropic`` SDK (Ollama serves the Messages API
at ``/v1/messages``). The client gets an explicit base URL and a placeholder key, so no Anthropic credentials or
endpoints from the environment are used (decision 9.2-5: the Anthropic provider option is not ported).

``Agent.run`` is a generator of plain-dict events (forwarded as server-sent events by the API):

    {"type": "text", "text"}                         streamed answer text (may contain {{F3}} references)
    {"type": "thinking"} / {"type": "progress"}      reasoning started / heartbeat while nothing streams
    {"type": "tool_call", "id", "name", "input"} / {"type": "tool_result", "id", "name", "is_error", "preview"}
    {"type": "facts", "facts": {"F3": {...}}}        references usable this turn
    {"type": "repair", "attempt", "kinds", "problems"}
    {"type": "done", "text", "citations", "citation_ok", "consistency_ok", "consistency", "removed", ...}
    {"type": "error", "message"}
"""

from __future__ import annotations

import json
import time
from collections.abc import Generator, Iterator
from dataclasses import dataclass, field
from string import Template
from typing import TYPE_CHECKING, Any

import anthropic
from pydantic import BaseModel

from storyteller.chat.book import resolver_for
from storyteller.chat.consistency import ConsistencyReport, default_checker
from storyteller.chat.facts import FactBook, Finalised, finalise, problem_lines
from storyteller.chat.tools import ToolContext, run_tool, tool_schemas
from storyteller.writer.answer import label_outdated_citations, load_prompt
from storyteller.writer.claims import ClaimGuard

if TYPE_CHECKING:
    from storyteller.workspace import Workspace

MAX_JSON_RETRIES = 2
HEARTBEAT_SECONDS = 2.0
REPAIR_TAIL = (
    "\n\nRewrite your whole answer with these fixed. Write numbers as fact references such as {{F3}} from the tool "
    "results; call a tool if you need a value you don't have. If a number is not in any tool result, remove it or "
    "say it is not tracked. Do not mention this check."
)


class ChatConfig(BaseModel):
    model: str = "gemma4:12b"
    base_url: str = "http://localhost:11434"
    max_tokens: int = 4096
    max_tool_rounds: int = 8
    repair_attempts: int = 1
    repair_uncited: bool = True


def make_client(config: ChatConfig) -> anthropic.Anthropic:
    # Explicit base URL and key: environment credentials and endpoints are never read. Ollama ignores the key.
    return anthropic.Anthropic(base_url=config.base_url, api_key="ollama", max_retries=1)


@dataclass
class Draft:
    fin: Finalised
    consistency: ConsistencyReport
    claim_problems: list[str]
    citation_problems: list[str]

    @property
    def problems(self) -> int:
        return len(self.citation_problems) + len(self.consistency.flags) + len(self.claim_problems)


@dataclass
class _TurnState:
    stop_reason: str | None = None
    halted: bool = False
    ctx: ToolContext | None = None
    tool_calls: list[dict[str, Any]] = field(default_factory=list)


def _block(b: Any) -> dict[str, Any]:
    """A response content block as a plain dict, so the history can be stored as JSON and sent again."""
    if b.type == "text":
        return {"type": "text", "text": b.text}
    return {"type": "tool_use", "id": b.id, "name": b.name, "input": b.input}


def company_context(ws: Workspace) -> str:
    from storyteller.orchestrator.planner import describe_modules

    p, idx = ws.profile, ws.entity_index
    def names(t: str, n: int = 30) -> str:
        return ", ".join(sorted(e.id for e in idx.entities.values() if e.type == t)[:n]) or "(none)"

    projects = ws.catalog.execute("SELECT id, name FROM projects WHERE status='active' ORDER BY id").fetchall()
    return "\n".join([
        f"## {p.company}", "",
        f"- Reporting year: {p.reporting_year}",
        f"- Products: {names('product')}",
        f"- Segments: {names('segment')}",
        f"- Facilities: {names('facility')}",
        f"- Customer vessels: {names('vessel')}",
        "- Projects: " + (", ".join(f"{r['id']} ({r['name']})" for r in projects) or "(none)"),
        "", "Calculation modules (for run_calc):", describe_modules(ws),
    ])


class Agent:
    def __init__(self, ws: Workspace, config: ChatConfig | None = None, client: Any | None = None):
        self.ws = ws
        self.config = config or ChatConfig(model=ws.settings.ollama.chat_model, base_url=ws.settings.ollama.host)
        self.client = client if client is not None else make_client(self.config)
        self.system = Template(load_prompt("chat_system.md").template).safe_substitute(
            company=ws.profile.company, context=company_context(ws))
        self.resolver = resolver_for(ws)
        self.guard = ClaimGuard(ws.entity_index)
        self.checker = default_checker(ws.profile.root, self.guard.approved_texts())

    def _open_stream(self, messages: list[Any]):
        return self.client.messages.stream(model=self.config.model, max_tokens=self.config.max_tokens,
                                           system=self.system, tools=tool_schemas(), messages=messages)

    # -- one answer: model <-> tools until the model stops calling tools ---------------------------------------------
    def _answer(self, messages: list[Any], ctx: ToolContext, usage: dict[str, int],
                state: _TurnState) -> Generator[dict[str, Any], None, str]:
        parts: list[str] = []
        json_retries = rounds = 0
        while True:
            rounds += 1
            if rounds > self.config.max_tool_rounds:
                yield {"type": "error", "message": f"Stopped after {self.config.max_tool_rounds} tool rounds."}
                state.halted = True
                break
            round_text: list[str] = []
            last_beat = time.monotonic()
            try:
                with self._open_stream(messages) as stream:
                    for event in stream:
                        et = getattr(event, "type", None)
                        if et == "text":
                            if not round_text and parts:
                                yield {"type": "text", "text": "\n\n"}
                            round_text.append(event.text)
                            yield {"type": "text", "text": event.text}
                        elif et == "content_block_start" and event.content_block.type == "thinking":
                            yield {"type": "thinking"}
                        elif time.monotonic() - last_beat >= HEARTBEAT_SECONDS:
                            last_beat = time.monotonic()
                            yield {"type": "progress"}
                    final = stream.get_final_message()
                json_retries = 0
            except ValueError:
                json_retries += 1   # tool-input JSON the SDK could not parse: re-issue the turn (bounded)
                if json_retries > MAX_JSON_RETRIES:
                    raise
                continue
            if round_text:
                if parts:
                    parts.append("\n\n")
                parts.append("".join(round_text))
            u = getattr(final, "usage", None)
            if u is not None:
                usage["input_tokens"] += getattr(u, "input_tokens", 0) or 0
                usage["output_tokens"] += getattr(u, "output_tokens", 0) or 0
            state.stop_reason = final.stop_reason
            content = [_block(b) for b in final.content if b.type in ("text", "tool_use")]  # no unsigned thinking
            if final.stop_reason == "pause_turn":
                messages.append({"role": "assistant", "content": content})
                continue
            if final.stop_reason == "refusal":
                messages.append({"role": "assistant", "content": content})
                yield {"type": "error", "message": "The model declined to answer this request."}
                state.halted = True
                break
            tool_uses = [b for b in content if b["type"] == "tool_use"]
            if not tool_uses:
                messages.append({"role": "assistant", "content": content or [{"type": "text", "text": ""}]})
                break
            if final.stop_reason == "max_tokens":
                yield {"type": "error", "message": "The reply hit the token limit in the middle of a tool call."}
                state.halted = True
                break
            messages.append({"role": "assistant", "content": content})
            results = []
            for block in tool_uses:
                yield {"type": "tool_call", "id": block["id"], "name": block["name"], "input": block["input"]}
                out, is_error = run_tool(ctx, block["name"], block["input"])
                state.tool_calls.append({"tool": block["name"], "input": block["input"], "ok": not is_error})
                yield {"type": "tool_result", "id": block["id"], "name": block["name"], "is_error": is_error,
                       "preview": out[:400]}
                results.append({"type": "tool_result", "tool_use_id": block["id"], "content": out,
                                **({"is_error": True} if is_error else {})})
            messages.append({"role": "user", "content": results})
            yield {"type": "facts", "facts": {r: ctx.book.public()[r] for r in ctx.book.turn_refs}}
        return "".join(parts)

    # -- checks -----------------------------------------------------------------------------------------------------
    def check(self, raw: str, book: FactBook) -> Draft:
        fin = finalise(raw, book, self.resolver)
        fin.text = label_outdated_citations(fin.text, self.ws.retriever.docs)
        consistency = self.checker.check(fin.text, fin.report)
        claims = [f"Sentence with claim {u.claim}: {u.message()}" for u in self.guard.violations(fin.text)]
        cites = problem_lines(fin.report, book) if self.config.repair_uncited else \
            [f"{c.marker}: {c.message or c.status}" for c in fin.report.citations if c.status not in ("ok", "ref")]
        return Draft(fin, consistency, claims, cites)

    @staticmethod
    def repair_message(d: Draft) -> tuple[str, list[str]]:
        blocks, kinds = [], []
        if d.citation_problems:
            kinds.append("citation")
            blocks.append("[Citation check]\n" + "\n".join(f"- {p}" for p in d.citation_problems))
        sentence = d.consistency.messages() + d.claim_problems
        if sentence:
            kinds.append("sentence")
            blocks.append("[Sentence check]\n" + "\n".join(f"- {p}" for p in sentence))
        return "\n\n".join(blocks) + REPAIR_TAIL, kinds

    # -- one user turn ----------------------------------------------------------------------------------------------
    def run(self, messages: list[Any], user_text: str, *, focus: str | None = None, book: FactBook | None = None,
            project: str | None = None, run: str = "chat") -> Iterator[dict[str, Any]]:
        """Append the user's message to ``messages`` and stream the reply. ``messages`` and ``book`` are extended in
        place; on an API error the history is rolled back to where it was."""
        book = book if book is not None else FactBook()
        book.start_turn()
        ctx = ToolContext(self.ws, book, self.resolver, project=project, run=run)
        start_len = len(messages)
        from storyteller.chat.context import turn_context

        # the conversation's project and the user's focus, described (the tools already work in the project)
        prefix = turn_context(self.ws, project, focus)
        content = f"{prefix}\n{user_text}" if prefix else user_text
        messages.append({"role": "user", "content": content})
        usage = {"input_tokens": 0, "output_tokens": 0}
        state = _TurnState(ctx=ctx)
        drafts: list[Draft] = []
        repairs: list[list[str]] = []
        try:
            while True:
                raw = yield from self._answer(messages, ctx, usage, state)
                if not raw.strip():
                    break
                d = self.check(raw, book)
                drafts.append(d)
                if not d.problems or state.halted or len(repairs) >= self.config.repair_attempts:
                    break
                msg, kinds = self.repair_message(d)
                repairs.append(kinds)
                yield {"type": "repair", "attempt": len(repairs), "kinds": kinds,
                       "problems": d.citation_problems + d.consistency.messages() + d.claim_problems}
                messages.append({"role": "user", "content": msg})
        except anthropic.APIConnectionError:
            yield from self._fail(messages, start_len, f"Cannot reach Ollama at {self.config.base_url}. Is it running?")
            return
        except anthropic.NotFoundError as e:
            yield from self._fail(messages, start_len, f"Model not found ({self.config.model}): {e.message}")
            return
        except anthropic.APIStatusError as e:
            yield from self._fail(messages, start_len, f"API error {e.status_code}: {e.message}")
            return
        except ValueError as e:
            yield from self._fail(messages, start_len, f"The model produced a tool call that could not be parsed: {e}")
            return
        yield self._done(drafts, repairs, book, state, usage)

    def _done(self, drafts: list[Draft], repairs: list[list[str]], book: FactBook, state: _TurnState,
              usage: dict[str, int]) -> dict[str, Any]:
        best = min(reversed(drafts), key=lambda d: d.problems) if drafts else None   # later one on a tie
        text, removed = (best.fin.text if best else ""), []
        if best is not None:
            # unapproved claims never survive; the text is re-checked after removing their sentences
            for use in sorted(self.guard.violations(text), key=lambda u: -u.start):
                removed.append({"claim": use.claim, "sentence": text[use.start:use.end].strip(),
                                "reason": use.message()})
                text = (text[:use.start] + text[use.end:]).strip()
            if removed:
                best = self.check(text, book)
                text = best.fin.text
        report = best.fin.report if best else None
        consistency = best.consistency if best else ConsistencyReport(ok=True, flags=[])
        first = drafts[0] if drafts else None
        ctx = state.ctx
        return {
            "type": "done", "text": text,
            "citations": json.loads(report.model_dump_json()) if report else {"citations": [], "uncited": []},
            "citation_ok": report.ok if report else True,
            "consistency_ok": consistency.ok, "consistency": json.loads(consistency.model_dump_json()),
            "removed": removed, "auto_cited": best.fin.auto_cited if best else 0,
            "repairs": len(repairs), "repair_kinds": repairs,
            "first_draft": None if first is None else {
                "citation_ok": first.fin.report.ok, "consistency_ok": first.consistency.ok,
                "problems": first.problems, "auto_cited": first.fin.auto_cited},
            "drafts": [d.fin.text for d in drafts] if len(drafts) > 1 else [],
            "tool_calls": state.tool_calls,
            "trace_ids": ctx.trace_ids if ctx else [], "sources": sorted(set(ctx.sources)) if ctx else [],
            "facts": book.public(), "usage": usage, "model": self.config.model, "stop_reason": state.stop_reason,
        }

    @staticmethod
    def _fail(messages: list[Any], start_len: int, message: str) -> Iterator[dict[str, Any]]:
        del messages[start_len:]
        yield {"type": "error", "message": message}
