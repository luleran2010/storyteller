"""PDF export of narratives (plan 5.7): the text with numbered citations, plus an optional appendix of
sources, calculation steps, project assumptions and overridden sentence flags.

WeasyPrint is the planned renderer (it needs the Pango libraries, present in the Linux container). Where it
cannot load, as on a Windows developer laptop without GTK, the pure-Python xhtml2pdf renders the same HTML.
"""

from __future__ import annotations

import contextlib
import html
import io
import re
from functools import lru_cache
from typing import TYPE_CHECKING

from storyteller.chat.markers import MARKER, MarkerError
from storyteller.facts.labels import describe_frame
from storyteller.writer.claims import ClaimGuard

if TYPE_CHECKING:
    from storyteller.workspace import Workspace

CSS = """
@page { size: A4; margin: 22mm 20mm; }
body { font-family: Helvetica, Arial, sans-serif; font-size: 10.5pt; line-height: 1.45; color: #14212b; }
h1 { font-size: 15pt; margin: 0 0 4pt; } h2 { font-size: 12pt; margin: 16pt 0 6pt; border-bottom: 0.5pt solid #999; }
.meta { color: #555; font-size: 9pt; margin-bottom: 12pt; }
sup { font-size: 7pt; color: #0f6e8c; }
table { border-collapse: collapse; width: 100%; font-size: 8.5pt; }
td, th { border: 0.5pt solid #bbb; padding: 3pt 4pt; vertical-align: top; text-align: left; }
th { background: #eef2f4; }
td.src { font-size: 7pt; }
pre { font-size: 7.5pt; white-space: pre-wrap; background: #f6f8f9; padding: 4pt; }
.flag { color: #8a5a00; }
"""


def narrative_html(ws: Workspace, n: dict, appendix: bool = True) -> str:
    from storyteller.chat.book import resolver_for

    resolver = resolver_for(ws)
    refs: dict[str, int] = {}

    def placeholder(m) -> str:
        return f"\x00{refs.setdefault(m.group(0), len(refs) + 1)}\x00"

    body = html.escape(MARKER.sub(placeholder, n["text"] or ""))
    body = re.sub("\x00(\\d+)\x00", r"<sup>[\1]</sup>", body)
    paras = "".join(f"<p>{p}</p>" for p in body.split("\n\n") if p.strip())
    status = "Approved" if n["status"] == "approved" else f"Draft ({n['status']})"
    parts = [f"<h1>{html.escape(n['request'])}</h1>",
             (f"<div class='meta'>{status} · audience {html.escape(n['audience'])}"
             f"{' · project ' + html.escape(n['project_id']) if n.get('project_id') else ''}"
             f"{' · approved by ' + html.escape(n['approved_by']) if n.get('approved_by') else ''}</div>"), paras]
    if appendix:
        rows, steps, assumptions = [], [], []
        for marker, i in refs.items():
            try:
                r = resolver.resolve(marker)
            except MarkerError:
                rows.append(f"<tr><td>[{i}]</td><td colspan='3'>{html.escape(marker)} (not resolvable)</td></tr>")
                continue
            frame = describe_frame(r.qualifiers)
            srcs = "<br/>".join(html.escape(s) for s in r.sources)
            rows.append(f"<tr><td width='6%'>[{i}]</td><td width='28%'>{html.escape(r.label)}</td>"
                        f"<td width='26%'>{r.value.normalize():f} {html.escape(r.unit)}<br/><i>{html.escape(frame)}</i>"
                        f"</td><td width='40%' class='src'>{srcs}</td></tr>")
            if r.qualifiers.get("basis") == "project_assumption":
                assumptions.append(f"<li>[{i}] {html.escape(r.label)} = {r.value.normalize():f} {html.escape(r.unit)} "
                                   f"(project {html.escape(r.qualifiers.get('project', ''))})</li>")
            m = MARKER.fullmatch(marker)
            if m and m["a"] and not m["b"]:
                try:
                    trace = ws.traces.load(m["a"])
                    steps.append(f"<p><b>[{i}] {html.escape(m['a'])}</b></p>"
                                 f"<pre>{html.escape(trace.explain(m['step'].strip(), max_depth=3, frame=True))}</pre>")
                except (FileNotFoundError, KeyError):
                    pass
        parts.append("<h2>Sources</h2><table><tr><th>#</th><th>Value</th><th>Figure and frame</th><th>Sources</th></tr>"
                     + "".join(rows) + "</table>")
        quoted = [(cid, text, basis) for cid, text, basis in ClaimGuard(ws.entity_index).approved()
                  if _norm(text) in _norm(n["text"] or "")]
        if quoted:
            parts.append("<h2>Approved claims quoted</h2><ul>" + "".join(
                f"<li>{html.escape(cid)}: “{html.escape(text)}” (claim register, approved; basis "
                f"{html.escape(basis or 'not stated')})</li>" for cid, text, basis in quoted) + "</ul>")
        if steps:
            parts.append("<h2>Calculation steps</h2>" + "".join(steps))
        if assumptions:
            parts.append("<h2>Project assumptions</h2><ul>" + "".join(assumptions) + "</ul>")
        overrides = n.get("overrides") or []
        if overrides:
            parts.append("<h2>Sentence flags approved with an override</h2><ul>" + "".join(
                f"<li class='flag'>{html.escape(o['flag_id'])} ({html.escape(str(o.get('check')))}): "
                f"{html.escape(o['reason'])} — {html.escape(o['user'])}, {html.escape(o['at'])}</li>"
                for o in overrides) + "</ul>")
    return (f"<!doctype html><html><head><meta charset='utf-8'><style>{CSS}</style></head><body>"
            + "".join(parts) + "</body></html>")


@lru_cache(maxsize=1)
def _weasyprint():
    """WeasyPrint's HTML class, or None where its native libraries are missing (checked once, quietly)."""
    sink = io.StringIO()
    try:
        with contextlib.redirect_stdout(sink), contextlib.redirect_stderr(sink):
            from weasyprint import HTML  # type: ignore[import-not-found]
        return HTML
    except (ImportError, OSError):
        return None


def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", MARKER.sub("", text)).strip().lower().rstrip(".")


def html_to_pdf(page: str) -> bytes:
    html_cls = _weasyprint()
    if html_cls is not None:
        return html_cls(string=page).write_pdf()
    from xhtml2pdf import pisa  # type: ignore[import-untyped]

    buf = io.BytesIO()
    with contextlib.redirect_stdout(io.StringIO()):
        result = pisa.CreatePDF(page, dest=buf, encoding="utf-8")
    if result.err:
        raise RuntimeError("PDF rendering failed")
    return buf.getvalue()


def narrative_pdf(ws: Workspace, n: dict, appendix: bool = True) -> bytes:
    if not n.get("text"):
        raise ValueError("the narrative has no text yet")
    return html_to_pdf(narrative_html(ws, n, appendix))
