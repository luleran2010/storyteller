"""Command line: storyteller ingest | catalog | entities | project | ask."""

from __future__ import annotations

import argparse
import json
import sys

from storyteller.llm import FakeLLM
from storyteller.projects.index import members
from storyteller.workspace import Workspace


def main(argv: list[str] | None = None) -> None:
    sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[attr-defined]
    p = argparse.ArgumentParser(prog="storyteller")
    p.add_argument("--workspace", "-w")
    sub = p.add_subparsers(dest="cmd", required=True)
    ing = sub.add_parser("ingest", help="build the document catalog, entity index and project members")
    ing.add_argument("--mock", action="store_true", help="fake embeddings, no Ollama")
    cat = sub.add_parser("catalog", help="list documents with type and derived status")
    cat.add_argument("--status")
    cat.add_argument("--type")
    ent = sub.add_parser("entities", help="list entities, or show one")
    ent.add_argument("id", nargs="?")
    prj = sub.add_parser("project", help="list a project's members")
    prj.add_argument("id")
    ask = sub.add_parser("ask", help="answer a question")
    ask.add_argument("question")
    ask.add_argument("--project")
    ask.add_argument("--json", action="store_true")
    a = p.parse_args(argv)

    ws = Workspace(a.workspace, embedder=FakeLLM() if getattr(a, "mock", False) else None)
    if a.cmd == "ingest":
        stats = ws.ingest(progress=lambda m: print(f"  {m}", file=sys.stderr))
        print(json.dumps(stats.__dict__, indent=2))
    elif a.cmd == "catalog":
        q, args = "SELECT id, doc_type, status, status_reason FROM documents WHERE 1=1", []
        if a.status:
            q, args = q + " AND status=?", [*args, a.status]
        if a.type:
            q, args = q + " AND doc_type=?", [*args, a.type]
        for r in ws.catalog.execute(q + " ORDER BY id", args):
            print(f"{r['status']:<10} {r['doc_type']:<17} {r['id']}  - {r['status_reason']}")
    elif a.cmd == "entities":
        idx = ws.entity_index
        if a.id:
            e = idx.entities[a.id]
            print(f"{e.id} ({e.type}) {e.name}\n  aliases: {', '.join(sorted(e.aliases))}\n  attrs: {e.attrs}")
            for r in ws.catalog.execute("SELECT doc_id, role, mentions FROM doc_entities WHERE entity_id=?", (a.id,)):
                print(f"  {r['role']:<8} {r['doc_id']} ({r['mentions']} mentions)")
        else:
            for e in sorted(idx.entities.values(), key=lambda e: (e.type, e.id)):
                print(f"{e.type:<9} {e.id:<24} {e.name}")
    elif a.cmd == "project":
        for m in members(ws.catalog, a.id):
            print(f"{m['object_kind']:<9} {m['origin']:<7} {m['object_id']}  - {m['reason']}")
    elif a.cmd == "ask":
        ans = ws.ask(a.question, project=a.project)
        if a.json:
            print(json.dumps(ans.__dict__, indent=2, ensure_ascii=False))
        else:
            print(ans.answer)
            if ans.bad_citations:
                print(f"\n[cited paths not in the catalog: {ans.bad_citations}]")
            if ans.unverified_numbers:
                print(f"[numbers not found in the evidence: {ans.unverified_numbers}]")


if __name__ == "__main__":
    main()
