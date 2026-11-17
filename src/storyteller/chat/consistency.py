"""Sentence consistency checks (plan 5.10): does each sentence use its cited numbers in the right frame?

Shared by chat, answers and narratives. Runs after the citation check, on the final text with markers.

    C1 Frame match       values compared or combined in one sentence share method, scope, project and basis,
                         or the sentence discloses the difference
    C2 Computed changes  a change, ratio or share cites a computed change/share step, not a raw value
    C3 Direction         direction words match the sign of the cited change
    C4 Basis wording     what-if, assumed and project-assumed values carry a hedge or label (no achievement wording)
    C5 Mentioned frame   a year, methodology version or scope named in the sentence matches the cited values
    C6 Status            superseded or expired values appear only as labelled alternatives

Precision over recall: each check flags only what it can attribute to a cited value; the judge rubric is
the backstop for paraphrases.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml
from pydantic import BaseModel

from storyteller.chat.citations import Citation, CitationReport, numbers
from storyteller.chat.markers import MARKER
from storyteller.settings import CONFIG_DIR

CHECKS = ("C1", "C2", "C3", "C4", "C5", "C6")
FRAME_FIELDS = ("method", "scope", "project")


class Override(BaseModel):
    reason: str
    user: str
    at: str


class Flag(BaseModel):
    id: str
    start: int
    end: int
    check: str
    message: str
    facts: list[str] = []
    override: Override | None = None


class ConsistencyReport(BaseModel):
    ok: bool
    flags: list[Flag]

    def messages(self) -> list[str]:
        return [f"Sentence {f.id.split('-')[0][1:]}: {f.message}" for f in self.flags if f.override is None]


# -- lexicon --------------------------------------------------------------------------------------------


class Lexicon:
    def __init__(self, data: dict[str, Any]):
        self.data = data
        self.up = self._compile(data["direction"]["up"])
        self.down = self._compile(data["direction"]["down"])
        self.cue_before = self._compile(data["change_cues_before"], end=True)
        self.cue_after = self._compile(data["change_cues_after"], start=True)
        self.achieve = self._compile(data["achievement_verbs"])
        self.labels = {k: self._compile(v) for k, v in data["labels"].items()}
        self.disclose = self._compile(data["disclosures"])
        self.status = self._compile(data["status_labels"])
        self.compare = self._compile(data["comparison_cues"])
        order = data.get("comparison_order", {})
        self.below = self._compile(order.get("below", ["below"]))
        self.above = self._compile(order.get("above", ["above"]))
        self.modal = self._compile(["would", "could", "might", "if", "may"])
        self.periods = [re.compile(p, re.IGNORECASE) for p in data["periods"]]
        self.methods = [re.compile(p, re.IGNORECASE) for p in data["methods"]]
        self.scopes = sorted(((self._compile([k]), set(v)) for k, v in data["scopes"].items()),
                             key=lambda x: -len(x[0].pattern))
        self.scope_names = sorted(data["scopes"], key=len, reverse=True)

    @staticmethod
    def _compile(phrases: list[str], *, end: bool = False, start: bool = False) -> re.Pattern:
        body = "|".join(re.escape(p) for p in sorted(phrases, key=len, reverse=True))
        pre = r"(?<![\w-])" if not start else r"^\s*(?:[^\w\s]\s*)?"
        post = r"(?![\w-])" if not end else r"\s*$"
        return re.compile(f"{pre}(?:{body}){post}", re.IGNORECASE)

    @classmethod
    def load(cls, profile_dir: Path | None = None) -> Lexicon:
        data = yaml.safe_load((CONFIG_DIR / "writer_lexicon.yaml").read_text(encoding="utf-8"))
        extra = profile_dir / "writer_lexicon.yaml" if profile_dir else None
        if extra and extra.exists():
            for k, v in (yaml.safe_load(extra.read_text(encoding="utf-8")) or {}).items():
                if isinstance(v, list):
                    data[k] = [*data.get(k, []), *v]
                elif isinstance(v, dict):
                    for kk, vv in v.items():
                        data.setdefault(k, {})[kk] = [*data[k].get(kk, []), *vv] if isinstance(vv, list) else vv
        return cls(data)


# -- sentences ------------------------------------------------------------------------------------------

_ABBREV = re.compile(r"(?:\be\.g|\bi\.e|\bapprox|\bNo|\bvs|\bca|\bincl|\betc)\.$", re.IGNORECASE)


def split_sentences(text: str) -> list[tuple[int, int]]:
    """Rule-based split that keeps markers intact; newlines (bullets) also end a sentence."""
    spans: list[tuple[int, int]] = []
    start, i, n = 0, 0, len(text)
    while i < n:
        if text.startswith("{{", i):
            j = text.find("}}", i)
            i = n if j == -1 else j + 2
            continue
        ch = text[i]
        if ch == "\n" or (ch in ".!?" and (i + 1 == n or text[i + 1].isspace())
                          and not _ABBREV.search(text[max(0, i - 8):i + 1])):
            end = i + 1 if ch != "\n" else i
            if text[start:end].strip():
                spans.append((start, end))
            start = i + 1
        i += 1
    if text[start:].strip():
        spans.append((start, n))
    out = []
    for s, e in spans:   # trim whitespace
        while s < e and text[s].isspace():
            s += 1
        out.append((s, e))
    return out


@dataclass
class _Sentence:
    idx: int
    start: int
    end: int
    text: str            # with markers
    plain: str           # markers blanked (same length), for lexicon matching
    cits: list[Citation]


def _versions(method: str | None) -> set[str]:
    return set(re.findall(r"\bv(\d+)\b", method or ""))


def _expand_scope(scope: str | None) -> set[str]:
    if not scope:
        return set()
    parts = {s.strip() for s in re.split(r"->", scope)}
    out = set(parts)
    if "scope12" in parts:
        out |= {"scope1", "scope2"}
    return out


# -- checks ---------------------------------------------------------------------------------------------


class ConsistencyChecker:
    def __init__(self, lexicon: Lexicon, approved_claims: list[str] | None = None):
        self.lx = lexicon
        self.approved = [re.sub(r"\s+", " ", c.strip().lower().rstrip(".")) for c in (approved_claims or []) if c]

    def check(self, text: str, report: CitationReport) -> ConsistencyReport:
        plain = MARKER.sub(lambda m: " " * len(m.group(0)), text)
        plain = re.sub(r"\[[^\[\]\n]*\]", lambda m: " " * len(m.group(0)), plain)
        flags: list[Flag] = []
        for idx, (s, e) in enumerate(split_sentences(text), 1):
            cits = [c for c in report.citations if s <= c.start < e and c.resolved is not None]
            sent = _Sentence(idx, s, e, text[s:e], plain[s:e], cits)
            if self._quotes_approved_claim(sent.plain):
                continue   # verbatim approved claims are checked by the claim guard, not re-framed here
            for check in (self.c1, self.c2, self.c3, self.c4, self.c5, self.c6):
                for message, markers in check(sent):
                    fid = f"s{idx}-{check.__name__.upper()}"
                    if any(f.id == fid for f in flags):
                        continue
                    flags.append(Flag(id=fid, start=s, end=e, check=check.__name__.upper(), message=message,
                                      facts=markers))
        return ConsistencyReport(ok=not flags, flags=flags)

    def _quotes_approved_claim(self, plain: str) -> bool:
        low = re.sub(r"\s+", " ", plain.lower())
        return any(c and c in low for c in self.approved)

    # C1 -------------------------------------------------------------------------------------------------
    def c1(self, s: _Sentence):
        if self.lx.disclose.search(s.plain):
            return
        for c in s.cits:   # a change between two frames
            q = c.resolved.qualifiers
            diffs = [f for f in FRAME_FIELDS if "->" in (q.get(f) or "")]
            if c.resolved.mode != "value" and diffs:
                yield ((f"states a change across different {self._fields(diffs)} ({q[diffs[0]]}) without saying so; "
                       f"compare values in the same frame or disclose the difference"), [c.marker])
                return
        values = [c for c in s.cits if c.resolved.mode == "value"]
        if len(values) < 2 or not (self.lx.compare.search(s.plain) or self._direction(s.plain)):
            return
        for i, a in enumerate(values):
            for b in values[i + 1:]:
                qa, qb = a.resolved.qualifiers, b.resolved.qualifiers
                diffs = [f for f in FRAME_FIELDS if qa.get(f) != qb.get(f) and (qa.get(f) or qb.get(f))
                         and (f == "project" or (qa.get(f) and qb.get(f)))]
                wa, wb = qa.get("basis") == "what_if", qb.get("basis") == "what_if"
                if wa != wb:
                    diffs.append("basis")
                if diffs == ["scope"] and _expand_scope(qa.get("scope")) | _expand_scope(qb.get("scope")) <= \
                        self.mentioned_scopes(s.plain) | {"scope12"}:
                    continue   # the sentence names both scopes: the difference is disclosed
                if diffs:
                    f = diffs[0]
                    yield ((f"compares a value under {f} {qa.get(f) or 'company level'} with one under "
                           f"{qb.get(f) or 'company level'} without saying so"), [a.marker, b.marker])
                    return

    def mentioned_scopes(self, plain: str) -> set[str]:
        """Qualifier scopes named in a text (longest names first, so 'scope 1 and 2' is not also 'scope 1')."""
        low = plain.lower()
        out: set[str] = set()
        for name in self.lx.scope_names:
            pat = re.compile(rf"(?<![\w-]){re.escape(name)}(?![\w-])")
            if pat.search(low):
                out |= set(self.lx.data["scopes"][name])
                low = pat.sub(" ", low)
        return out

    @staticmethod
    def _fields(fs: list[str]) -> str:
        return " and ".join({"method": "methods", "scope": "scopes", "project": "scopes (project)"}.get(f, f)
                            for f in fs)

    # C2 -------------------------------------------------------------------------------------------------
    def c2(self, s: _Sentence):
        for c in s.cits:
            if c.written_start is None or c.resolved.is_change:
                continue
            ws = c.written_start - s.start
            before = s.plain[max(0, ws - 30):ws]
            after = s.plain[ws:ws + 40]
            num = numbers(after)
            if not num:
                continue
            rest = after[num[0].end:]
            pct = num[0].pct
            if pct:
                rest = rest[rest.find("%") + 1:]
            cue = bool(self.lx.cue_before.search(before)) or bool(
                re.search(rf"{self.lx.up.pattern}\s*$|{self.lx.down.pattern}\s*$", before, re.IGNORECASE))
            if pct and self.lx.cue_after.search(rest):
                cue = True
            if cue:
                yield ((f"states a change or share ({c.written}) with a raw value ({c.resolved.label}); "
                       f"cite a computed change or share step"), [c.marker])
                return

    # C3 -------------------------------------------------------------------------------------------------
    def _direction(self, plain: str) -> str | None:
        up, down = bool(self.lx.up.search(plain)), bool(self.lx.down.search(plain))
        return "up" if up and not down else "down" if down and not up else None

    def c3(self, s: _Sentence):
        yield from self._order(s)
        d = self._direction(s.plain)
        if d is None:
            return
        for c in s.cits:
            if c.resolved.mode in ("delta", "pct") or c.resolved.is_change:
                v = c.resolved.value
                if v == 0:
                    continue
                # a computed "reduction" or "saving" step is positive when the quantity goes down
                if c.resolved.mode == "value" and re.search(r"reduction|saving", c.resolved.label, re.IGNORECASE):
                    v = -v
                if (d == "up" and v < 0) or (d == "down" and v > 0):
                    yield ((f"says the value went {'up' if d == 'up' else 'down'}, but the cited change "
                           f"{c.resolved.label} is {'negative' if v < 0 else 'positive'} ({v:.4g})"), [c.marker])
                    return
        values = [c for c in s.cits if c.resolved.mode == "value" and not c.resolved.is_change]
        if len(values) == 2 and re.search(r"\bfrom\b.*\bto\b", s.plain, re.IGNORECASE) \
                and values[0].resolved.unit == values[1].resolved.unit:
            diff = values[1].resolved.value - values[0].resolved.value
            if (d == "up" and diff < 0) or (d == "down" and diff > 0):
                yield (f"says the value went {d} from {values[0].written} to {values[1].written}",
                       [values[0].marker, values[1].marker])

    def _order(self, s: _Sentence):
        """'A is below/above B' between two cited values of the same unit must match their order."""
        values = [c for c in s.cits if c.resolved.mode == "value" and not c.resolved.is_change]
        if len(values) != 2 or values[0].resolved.unit != values[1].resolved.unit:
            return
        a, b = values
        b_start = b.written_start if b.written_start is not None else b.start
        between = s.plain[a.end - s.start:b_start - s.start] if a.end <= b_start else ""
        below, above = bool(self.lx.below.search(between)), bool(self.lx.above.search(between))
        if below == above or a.resolved.value == b.resolved.value:
            return
        if (below and a.resolved.value > b.resolved.value) or (above and a.resolved.value < b.resolved.value):
            word, actual = ("below", "higher") if below else ("above", "lower")
            yield f"says {a.written} is {word} {b.written}, but it is {actual}", [a.marker, b.marker]

    # C4 -------------------------------------------------------------------------------------------------
    def c4(self, s: _Sentence):
        for c in s.cits:
            basis = c.resolved.qualifiers.get("basis")
            if basis not in ("what_if", "assumption", "project_assumption"):
                continue
            labels = self.lx.labels.get(basis)
            labelled = bool(labels and labels.search(s.plain))
            achieve = self.lx.achieve.search(s.plain)
            name = basis.replace("_", " ")
            if not labelled:
                yield ((f"states a {name} value ({c.written or c.resolved.label}) as a plain fact; "
                       f"label it (for example 'would', 'assumed', 'for this project')"), [c.marker])
                return
            if basis == "what_if" and achieve and not self.lx.modal.search(s.plain):
                yield ((f"states a what-if value as achieved ('{achieve.group(0).strip()}'); use 'would' or "
                       f"'in this scenario'"), [c.marker])
                return

    # C5 -------------------------------------------------------------------------------------------------
    def c5(self, s: _Sentence):
        if not s.cits:
            return
        periods = [c.resolved.qualifiers.get("period") or "" for c in s.cits]
        mentioned_years = set()
        for p in self.lx.periods:
            for m in p.finditer(s.plain):
                mentioned_years.add(m.group("year"))
        if mentioned_years and all(periods):
            cited_years = {y for p in periods for y in re.findall(r"(?:19|20)\d{2}", p)}
            if cited_years and not (mentioned_years & cited_years):
                yield ((f"names {', '.join(sorted(mentioned_years))}, but the cited values are for "
                       f"{', '.join(sorted(set(periods)))}"), [c.marker for c in s.cits])
                return
        cited_versions = set().union(*(_versions(c.resolved.qualifiers.get("method")) for c in s.cits))
        mentioned_v = {m.group("v") for p in self.lx.methods for m in p.finditer(s.plain)}
        if mentioned_v and cited_versions and not (mentioned_v & cited_versions):
            yield ((f"names methodology v{', v'.join(sorted(mentioned_v))}, but the cited values use "
                   f"v{', v'.join(sorted(cited_versions))}"), [c.marker for c in s.cits])
            return
        cited_scopes = set().union(*(_expand_scope(c.resolved.qualifiers.get("scope")) for c in s.cits))
        if not cited_scopes or any(not c.resolved.qualifiers.get("scope") for c in s.cits):
            return
        mentioned = self.mentioned_scopes(s.plain)
        if mentioned and not mentioned <= cited_scopes:
            yield (f"names {', '.join(sorted(mentioned))}, but the cited values cover {', '.join(sorted(cited_scopes))}",
                   [c.marker for c in s.cits])

    # C6 -------------------------------------------------------------------------------------------------
    def c6(self, s: _Sentence):
        for c in s.cits:
            if c.resolved.status in ("superseded", "expired") and not self.lx.status.search(s.plain):
                yield ((f"uses a {c.resolved.status} value ({c.written or c.resolved.label}) without labelling it as "
                       f"outdated"), [c.marker])
                return


def default_checker(profile_dir: Path | None = None, approved_claims: list[str] | None = None) -> ConsistencyChecker:
    return ConsistencyChecker(Lexicon.load(profile_dir), approved_claims)
