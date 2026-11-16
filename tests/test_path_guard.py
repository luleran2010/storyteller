"""Rule 1 guard: runtime modules never open the answer key or the evaluation files.

Each later phase adds its pipeline to ``RUNTIME_ENTRY_POINTS`` so that it runs under the open recorder.
"""

from __future__ import annotations

import importlib
import pkgutil
import re
from pathlib import Path

import pytest

import storyteller
from storyteller.guard import ForbiddenPathError, assert_allowed, is_forbidden, watch_opens
from storyteller.settings import load_settings

SRC = Path(storyteller.__file__).parent


@pytest.mark.parametrize(
    "path, forbidden",
    [
        ("C:/dev/wartsilli-corpus/truth/computed_totals.json", True),
        ("../wartsilli-corpus/eval/defects.json", True),
        ("../wartsilli-corpus/eval/questions.jsonl", True),
        ("../wartsilli-corpus/eval/questions_heldout.jsonl", True),
        ("../wartsilli-corpus/eval/chat_scenarios.jsonl", True),
        ("../wartsilli-corpus/eval/results/st_full.jsonl", False),
        ("../wartsilli-corpus/corpus/procurement/EPD_summary_S05.md", False),
        ("profiles/wartsilli/source_rules.yaml", False),
    ],
)
def test_is_forbidden(path: str, forbidden: bool) -> None:
    assert is_forbidden(path) is forbidden


def test_assert_allowed_raises() -> None:
    with pytest.raises(ForbiddenPathError):
        assert_allowed("x/truth/defect_plan.json")


def test_recorder_sees_opens(tmp_path: Path) -> None:
    f = tmp_path / "truth" / "a.json"
    f.parent.mkdir()
    f.write_text("{}")
    with watch_opens() as opened:
        f.read_text()
    assert any(is_forbidden(p) for p in opened)


def _runtime_modules() -> list[str]:
    names = []
    for m in pkgutil.walk_packages([str(SRC)], prefix="storyteller."):
        if ".codegen" in m.name:  # development-time tool (section 6), may read reference material
            continue
        names.append(m.name)
    return names


def test_importing_runtime_modules_opens_no_forbidden_path() -> None:
    with watch_opens() as opened:
        for name in _runtime_modules():
            importlib.import_module(name)
        load_settings()
    bad = [p for p in opened if is_forbidden(p)]
    assert not bad, bad


# Strings that would point runtime code at the answer key or eval files.
_FORBIDDEN_LITERAL = re.compile(r"""["'][^"'\n]*\b(truth|eval)[/\\][^"'\n]*["']""")


def test_no_runtime_source_names_forbidden_paths() -> None:
    hits = []
    for py in SRC.rglob("*.py"):
        if "codegen" in py.parts or py.name == "guard.py":
            continue
        for i, line in enumerate(py.read_text(encoding="utf-8").splitlines(), 1):
            for m in _FORBIDDEN_LITERAL.finditer(line):
                if "eval/results" not in m.group(0):
                    hits.append(f"{py.relative_to(SRC)}:{i}: {m.group(0)}")
    assert not hits, hits
