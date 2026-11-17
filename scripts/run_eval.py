"""Evaluation harness (outside the system under test): answer the dev questions and write a scoring run.

    uv run python scripts/run_eval.py --name st_entities
    uv run python scripts/run_eval.py --name st_entities --only Q08 Q10
then, in the corpus repository:  python baseline/score.py st_entities --judge

This script reads eval/questions.jsonl, which the system itself never does (rule 1): it only passes
each question text to Workspace.ask. Scoring runs use no project scope (plan section 4).
Never point --questions at the held-out set while developing.
"""

from __future__ import annotations

import argparse
import json
import shutil
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from storyteller.settings import get_settings
from storyteller.store.traces import trace_file
from storyteller.workspace import Workspace


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[attr-defined]
    s = get_settings()
    corpus_repo = s.workspace().corpus_path.parent
    p = argparse.ArgumentParser()
    p.add_argument("--name", required=True)
    p.add_argument("--questions", default=str(corpus_repo / "eval" / "questions.jsonl"))
    p.add_argument("--only", nargs="*")
    a = p.parse_args()

    questions = [json.loads(line) for line in Path(a.questions).read_text(encoding="utf-8").splitlines() if line.strip()]
    if a.only:
        questions = [q for q in questions if q["id"] in a.only]
    ws = Workspace()
    out_dir = s.eval_results_dir or ROOT / "runs"
    out_dir.mkdir(parents=True, exist_ok=True)
    out = out_dir / f"{a.name}.jsonl"
    trace_dir = ROOT / "runs" / a.name / "traces"
    trace_dir.mkdir(parents=True, exist_ok=True)
    rows = []
    for q in questions:
        t0 = time.time()
        ans = ws.ask(q["question"], detect_project=False, run=a.name)
        rows.append({
            "id": q["id"], "question": q["question"], "answer": ans.answer, "retrieved": ans.retrieved,
            "cited": ans.cited, "bad_citations": ans.bad_citations, "unverified_numbers": ans.unverified_numbers,
            "entities": ans.entities, "route": ans.route, "tool_calls": ans.tool_calls, "traces": ans.traces,
            "answer_marked": ans.answer_marked, "citation_ok": ans.citation_ok, "consistency_ok": ans.consistency_ok,
            "consistency": ans.consistency, "claim_violations": ans.claim_violations,
            "seconds": round(time.time() - t0, 1),
        })
        for tid in ans.traces:   # plan 4c: the run keeps a copy of every trace its answers rely on
            src = trace_file(ws.ws.traces_dir, tid)
            shutil.copy2(src, trace_file(trace_dir, tid))
        print(f"{q['id']} ({rows[-1]['seconds']}s) route={ans.route} entities={ans.entities} "
              f"traces={ans.traces} cited={len(ans.cited)} unverified={ans.unverified_numbers}")
    out.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")
    print(f"wrote {out}")


if __name__ == "__main__":
    main()
