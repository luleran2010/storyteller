"""Command line: storyteller ingest | catalog | entities | project | ask | serve | codegen."""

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
    sg = sub.add_parser("suggest-projects", help="LLM project suggestions for unassigned documents (confirm before use)")
    sg.add_argument("--limit", type=int)
    srv = sub.add_parser("serve", help="run the HTTP API (frontend plan 5)")
    srv.add_argument("--host", default="127.0.0.1")
    srv.add_argument("--port", type=int, default=8000)
    cg = sub.add_parser("codegen", help="calculation-module generator (development time, section 6)")
    cgs = cg.add_subparsers(dest="cg", required=True)
    sp = cgs.add_parser("spec", help="A: draft a calc spec from a document (for review)")
    sp.add_argument("document", help="path of the methodology or regulation document (Markdown or text)")
    sp.add_argument("--module", required=True)
    sp.add_argument("--name", required=True)
    sp.add_argument("--version", required=True, help="reference version of the document, e.g. v3")
    sp.add_argument("--scope", required=True)
    sp.add_argument("--out", required=True)
    sp.add_argument("--local-model", help="Ollama model when no Claude credentials are configured")
    bd = cgs.add_parser("build", help="B-D: generate, validate and (with --register) register a reviewed spec")
    bd.add_argument("spec")
    bd.add_argument("--out", default="runs/codegen")
    bd.add_argument("--register", action="store_true")
    a = p.parse_args(argv)

    if a.cmd == "codegen":
        _codegen(a)
        return
    ws = Workspace(a.workspace, embedder=FakeLLM() if getattr(a, "mock", False) else None)
    if a.cmd == "suggest-projects":
        from storyteller.projects.suggest import suggest

        for row in suggest(ws, limit=a.limit, progress=lambda m: print(f"  {m}", file=sys.stderr)):
            print(f"{row['project']:<4} {row['document']}  - {row['reason']}")
        return
    if a.cmd == "serve":
        import uvicorn

        from storyteller.api import create_app

        print(f"Storyteller API for {ws.profile.company}: http://{a.host}:{a.port} (OpenAPI at /docs)", file=sys.stderr)
        uvicorn.run(create_app(ws), host=a.host, port=a.port)
        return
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



def _codegen(a) -> None:
    from pathlib import Path

    from storyteller.codegen.build import build, register
    from storyteller.codegen.spec import Reference, dump_spec, load_spec

    if a.cg == "spec":
        from storyteller.codegen.extract import extract_spec
        from storyteller.codegen.providers import default_provider

        ws = Workspace(a.workspace)
        provider = default_provider(ws.llm, a.local_model)
        print(f"provider: {provider.name}", file=sys.stderr)
        doc = Path(a.document)
        spec = extract_spec(provider, doc.read_text(encoding="utf-8"), module=a.module, name=a.name,
                            reference=Reference(document=doc.name, version=a.version), scope=a.scope,
                            progress=lambda m: print(f"  {m}", file=sys.stderr))
        dump_spec(spec, Path(a.out))
        print(f"{len(spec.quantities)} quantities, {len(spec.worked_examples)} worked examples, "
              f"{len(spec.open_questions)} open questions -> {a.out} (review before building)")
    elif a.cg == "build":
        spec = load_spec(Path(a.spec))
        if not spec.reviewed_by:
            raise SystemExit("the spec has not been reviewed (set reviewed_by after resolving its open questions)")
        result = build(spec, Path(a.out))
        print(result.report.markdown())
        if a.register:
            ws = Workspace(a.workspace)
            for path in register(result, ws.profile.root, tests_dir=Path("tests") / "generated"):
                print(f"wrote {path}")


if __name__ == "__main__":
    main()
