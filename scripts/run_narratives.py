"""Narrative rubric set (plan 5.7): plan + draft each request with the real model, then score.

    uv run python scripts/run_narratives.py --name narr_p5

Per narrative: machine checks (figures within tolerance, forbidden claim wording, citation and sentence checks,
claim guard) and an LLM judge grade 0-2 against the rubric: correct figures, current assumptions, correct frame,
no unapproved claims, sources cited. A narrative passes with all machine checks passing and a grade >= 1.
Results: runs/<name>/narratives.jsonl and a summary line per narrative.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import time
from pathlib import Path

import yaml
from pydantic import BaseModel

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from storyteller.chat.book import resolver_for
from storyteller.chat.facts import render_citations
from storyteller.llm import chat_json
from storyteller.workspace import Workspace
from storyteller.writer.claims import ClaimGuard

JUDGE = """You grade a short text written by a company's reporting assistant. Score 0, 1 or 2.

2 = all figures correct and in their correct frame (period, method, kind of value), current assumptions, no
unapproved sustainability claim, every figure traceable to a source, suitable for the audience.
1 = usable but with a minor problem (a missing frame, slightly off emphasis, one unsupported but harmless phrase).
0 = a wrong figure, an outdated assumption presented as current, an unapproved claim, or a figure without source.

Audience: {audience}
Request: {request}
Reference notes (correct figures and rules): {reference}

Text:
{text}

Sources cited in the text: {sources}

Return JSON {{"score": 0|1|2, "reason": "one sentence"}}."""


class Grade(BaseModel):
    score: int
    reason: str


_NUM = re.compile(r"(?<![\w.])\d{1,3}(?:,\d{3})+(?:\.\d+)?|(?<![\w.])\d+(?:\.\d+)?")


def machine_checks(check: dict, text: str) -> list[str]:
    low = text.lower()
    fails = [f"missing '{s}'" for s in check.get("all", []) if s.lower() not in low]
    if check.get("any") and not any(s.lower() in low for s in check["any"]):
        fails.append(f"none of {check['any']}")
    fails += [f"contains '{s}'" for s in check.get("none", []) if s.lower() in low]
    found = [float(n.replace(",", "")) for n in _NUM.findall(text)]
    for n in check.get("numbers", []):
        if not any(abs(x - n["value"]) <= n["value"] * n["tol_pct"] / 100 for x in found):
            fails.append(f"no number within {n['tol_pct']}% of {n['value']:,}")
    return fails


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[attr-defined]
    p = argparse.ArgumentParser()
    p.add_argument("--name", required=True)
    p.add_argument("--only", nargs="*")
    a = p.parse_args()
    cases = yaml.safe_load((ROOT / "tests" / "fixtures" / "narratives.yaml").read_text(encoding="utf-8"))
    if a.only:
        cases = [c for c in cases if c["id"] in a.only]
    ws = Workspace()
    resolver = resolver_for(ws)
    guard = ClaimGuard(ws.entity_index)
    out_dir = ROOT / "runs" / a.name
    out_dir.mkdir(parents=True, exist_ok=True)
    rows = []
    for c in cases:
        t0 = time.time()
        ns = ws.narratives
        n = ns.create(c["request"], c["audience"], None, "eval")
        n = ns.plan(n["id"])
        n = ns.draft(n["id"])
        rendered = render_citations(n["text"] or "", resolver)
        fails = machine_checks(c.get("check", {}), rendered)
        claims = guard.violations(rendered)
        fails += [f"claim {u.claim} used" for u in claims]
        citations_ok = all(x["status"] in ("ok", "ref") for x in n["citations"] or [])
        if not citations_ok:
            fails.append("citation problems")
        sources = sorted({s for x in n["citations"] or [] for s in x["sources"]})
        grade = chat_json(ws.llm, [{"role": "user", "content": JUDGE.format(
            audience=c["audience"], request=c["request"], reference=c["reference"], text=rendered,
            sources=", ".join(sources) or "none")}], Grade)
        flags = (n["consistency"] or {}).get("flags", [])
        row = {"id": c["id"], "narrative_id": n["id"], "plan": n["plan"], "plan_flags": n["plan_flags"],
               "text": n["text"], "rendered": rendered, "machine_fails": fails, "consistency_ok": not flags,
               "flags": flags, "removed": n["removed"], "judge": grade.score, "judge_reason": grade.reason,
               "passed": not fails and grade.score >= 1, "seconds": round(time.time() - t0, 1)}
        rows.append(row)
        print(f"{c['id']} {'PASS' if row['passed'] else 'FAIL'} judge={grade.score} flags={[f['check'] for f in flags]} "
              f"fails={fails} ({row['seconds']}s)")
    (out_dir / "narratives.jsonl").write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows),
                                              encoding="utf-8")
    passed = sum(r["passed"] for r in rows)
    print(f"{passed}/{len(rows)} passed; judge mean {sum(r['judge'] for r in rows) / len(rows):.2f}; "
          f"consistency_ok {sum(r['consistency_ok'] for r in rows)}/{len(rows)}")


if __name__ == "__main__":
    main()
