"""Rule 1: the system under test reads only ``corpus/`` and its own config and profiles.

It must never read the answer key (``truth/``) or the evaluation files. ``assert_allowed`` is
called by every loader before it opens a corpus file; ``watch_opens`` is used by tests to
record every file open (via a Python audit hook) while runtime code runs.
"""

from __future__ import annotations

import sys
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path, PurePath
from typing import ClassVar

# Path parts that are always forbidden. Under eval/ only eval/results/ (run outputs) is allowed.
FORBIDDEN_DIRS = ("truth",)


class ForbiddenPathError(PermissionError):
    pass


def is_forbidden(path: str | PurePath) -> bool:
    parts = [p.lower() for p in PurePath(str(path)).parts]
    if any(d in parts for d in FORBIDDEN_DIRS):
        return True
    if "eval" in parts:
        i = len(parts) - 1 - parts[::-1].index("eval")
        rest = parts[i + 1 :]
        # eval/results/ is where scoring runs are written; everything else under eval/ is off limits
        return not (rest and rest[0] == "results")
    return False


def assert_allowed(path: str | Path) -> None:
    if is_forbidden(path):
        raise ForbiddenPathError(f"Rule 1: runtime code may not read {path}")


class _OpenRecorder:
    active: ClassVar[list[list[str]]] = []
    installed: ClassVar[bool] = False

    @classmethod
    def hook(cls, event: str, args: tuple) -> None:
        if event == "open" and cls.active and args and isinstance(args[0], (str, bytes, PurePath)):
            p = args[0].decode(errors="replace") if isinstance(args[0], bytes) else str(args[0])
            for rec in cls.active:
                rec.append(p)


@contextmanager
def watch_opens() -> Iterator[list[str]]:
    """Record every path opened inside the block (audit hooks cannot be removed, so it is installed once)."""
    if not _OpenRecorder.installed:
        sys.addaudithook(_OpenRecorder.hook)
        _OpenRecorder.installed = True
    rec: list[str] = []
    _OpenRecorder.active.append(rec)
    try:
        yield rec
    finally:
        _OpenRecorder.active.remove(rec)
