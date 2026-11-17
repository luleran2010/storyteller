"""Chat evaluation (plan 5.8), outside the system under test.

    uv run python scripts/run_chat_eval.py --name st_chat                 # dev questions as single chat turns
    uv run python scripts/run_chat_eval.py --name st_chat --scenarios     # multi-turn scenarios
    uv run python scripts/run_chat_eval.py --name st_chat --scenarios --only CS01 CS03

then, in the corpus repository:
    python baseline/score.py st_chat --judge            (questions)
    python baseline/score_chat.py st_chat --judge       (scenarios)

This script reads eval/questions.jsonl and eval/chat_scenarios.jsonl, which the system itself never does (rule 1):
it only sends each user message to the chat. Answers are scored as rendered text (markers replaced by their source
paths); `retrieved` lists the sources the turn's tools used. Per turn it also records citation_ok, consistency_ok,
repair kinds and the auto-cite count.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from storyteller.chat.facts import render_citations
from storyteller.settings import get_settings
from storyteller.workspace import Workspace


def ask(ws: Workspace, cid: str, text: str, run: str) -> dict:
    t0 = time.time()
    done, errors = None, []
    for ev in ws.chat.send(cid, text, user="eval", run=run):
        if ev["type"] == "done":
            done = ev
        elif ev["type"] == "error":
            errors.append(ev["message"])
    done = done or {"text": "", "citation_ok": False, "consistency_ok": False, "consistency": {}, "repairs": 0,
                    "repair_kinds": [], "auto_cited": 0, "sources": [], "trace_ids": [], "tool_calls": []}
    rendered = render_citations(done["text"], ws.chat.agent.resolver)
    files = list(dict.fromkeys([*done["sources"],
                                *(s for tid in done["trace_ids"] for s in _trace_sources(ws, tid))]))
    return {"answer": rendered, "answer_marked": done["text"], "retrieved": [{"file": f, "score": 1.0} for f in files],
            "citation_ok": done["citation_ok"], "consistency_ok": done["consistency_ok"],
            "consistency": done["consistency"], "repairs": done["repairs"], "repair_kinds": done["repair_kinds"],
            "auto_cited": done["auto_cited"], "removed": done.get("removed", []), "traces": done["trace_ids"],
            "tool_calls": done["tool_calls"], "errors": errors, "seconds": round(time.time() - t0, 1)}


def _trace_sources(ws: Workspace, tid: str) -> list[str]:
    try:
        t = ws.traces.load(tid)
    except FileNotFoundError:
        return []
    return sorted({e.source for s in t for e in s.evidence})


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[attr-defined]
    s = get_settings()
    corpus_repo = s.workspace().corpus_path.parent
    p = argparse.ArgumentParser()
    p.add_argument("--name", required=True)
    p.add_argument("--scenarios", action="store_true")
    p.add_argument("--only", nargs="*")
    a = p.parse_args()
    ws = Workspace()
    out_dir = s.eval_results_dir or ROOT / "runs"
    out_dir.mkdir(parents=True, exist_ok=True)
    stats = {"turns": 0, "citation_repairs": 0, "sentence_repairs": 0, "auto_cited": 0, "citation_ok": 0,
             "consistency_ok": 0}

    def tally(r: dict) -> None:
        stats["turns"] += 1
        stats["citation_repairs"] += any("citation" in k for k in r["repair_kinds"])
        stats["sentence_repairs"] += any("sentence" in k for k in r["repair_kinds"])
        stats["auto_cited"] += r["auto_cited"]
        stats["citation_ok"] += bool(r["citation_ok"])
        stats["consistency_ok"] += bool(r["consistency_ok"])

    if a.scenarios:
        path = corpus_repo / "eval" / "chat_scenarios.jsonl"
        scenarios = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
        if a.only:
            scenarios = [x for x in scenarios if x["id"] in a.only]
        rows = []
        for sc in scenarios:
            cid = ws.chat.create("eval", title=f"{a.name} {sc['id']}")["id"]
            turns = []
            for i, t in enumerate(sc["turns"], 1):
                r = ask(ws, cid, t["user"], f"{a.name}:{sc['id']}")
                turns.append(r)
                tally(r)
                print(f"{sc['id']}.{i} ({r['seconds']}s) citation_ok={r['citation_ok']} consistency_ok="
                      f"{r['consistency_ok']} repairs={r['repair_kinds']} tools={[c['tool'] for c in r['tool_calls']]}")
            rows.append({"id": sc["id"], "conversation_id": cid, "turns": turns})
        out = out_dir / f"{a.name}.chat.jsonl"
    else:
        path = corpus_repo / "eval" / "questions.jsonl"
        questions = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
        if a.only:
            questions = [q for q in questions if q["id"] in a.only]
        rows = []
        for q in questions:
            cid = ws.chat.create("eval", title=f"{a.name} {q['id']}")["id"]
            r = ask(ws, cid, q["question"], f"{a.name}:{q['id']}")
            tally(r)
            rows.append({"id": q["id"], "question": q["question"], **r})
            print(f"{q['id']} ({r['seconds']}s) citation_ok={r['citation_ok']} consistency_ok={r['consistency_ok']} "
                  f"repairs={r['repair_kinds']} tools={[c['tool'] for c in r['tool_calls']]} errors={r['errors']}")
        out = out_dir / f"{a.name}.jsonl"
    out.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")
    n = stats["turns"] or 1
    print(f"repair rate: citation {stats['citation_repairs'] / n:.2f}, sentence {stats['sentence_repairs'] / n:.2f}; "
          f"auto-cited {stats['auto_cited']}; citation_ok {stats['citation_ok']}/{n}; "
          f"consistency_ok {stats['consistency_ok']}/{n}")
    print(f"wrote {out}")


if __name__ == "__main__":
    main()
