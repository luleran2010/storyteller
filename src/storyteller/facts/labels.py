"""Readable labels for fact keys (profiles/<company>/attributes.yaml) and plain-language frames."""

from __future__ import annotations

import fnmatch
from functools import lru_cache
from pathlib import Path

import yaml

from storyteller.facts.extract import entity_of
from storyteller.facts.store import attribute_type

_BASIS = {"reported": "reported in a document", "calculated": "calculated", "assumption": "methodology assumption",
          "project_assumption": "project assumption (applies to this project only)", "default_factor": "standard factor",
          "what_if": "what-if scenario value"}
_SCOPE = {"cat11": "Scope 3 Category 11", "cat1": "Scope 3 Category 1", "scope1": "Scope 1", "scope2": "Scope 2",
          "scope12": "Scope 1 and 2", "fueleu": "FuelEU Maritime"}
_UPPER = {"mgo": "MGO", "lng": "LNG"}


@lru_cache(maxsize=8)
def _labels(profile_dir: str) -> dict[str, str]:
    """attributes.yaml, plus labels the app learned from accepted fact suggestions (learned_attributes.yaml)."""
    p, learned = Path(profile_dir) / "attributes.yaml", Path(profile_dir) / "learned_attributes.yaml"
    out = (yaml.safe_load(p.read_text(encoding="utf-8")) or {}) if p.exists() else {}
    extra = ((yaml.safe_load(learned.read_text(encoding="utf-8")) or {}).get("labels") or {}) if learned.exists() else {}
    return {**extra, **out}


def fact_label(key: str, profile_dir: Path, entity_name=None) -> str:
    """'product.W-32DF.sfoc@75' -> 'W-32DF specific fuel consumption at 75% load'; unknown keys stay as they are."""
    labels = _labels(str(profile_dir))
    at = attribute_type(key)
    template = labels.get(at) or next((t for p, t in labels.items() if "*" in p and fnmatch.fnmatchcase(key, p)), None)
    if not template:
        return key
    eid = entity_of(key) or key.split(".")[1] if key.count(".") >= 2 else None
    name = entity_name(eid) if entity_name and eid else eid
    last = key.split("@")[0].rsplit(".", 1)[-1]
    return template.format(entity=name or "", point=key.split("@")[1] if "@" in key else "",
                           last=_UPPER.get(last, last.replace("_", " ")))


def describe_frame(q: dict[str, str]) -> str:
    """Plain words for a frame, e.g. 'for 2025; Scope 3 Category 11; method cat11 v3; methodology assumption'."""
    parts = []
    if q.get("period"):
        parts.append(f"for {q['period']}")
    if q.get("scope"):
        parts.append(_SCOPE.get(q["scope"], q["scope"]))
    if q.get("method"):
        parts.append(f"method {q['method']}")
    if q.get("project"):
        parts.append(f"project {q['project']}")
    if q.get("basis"):
        parts.append(_BASIS.get(q["basis"], q["basis"]))
    return "; ".join(parts)
