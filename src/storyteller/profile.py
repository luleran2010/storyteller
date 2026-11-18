"""Company profile (profiles/<company>/*.yaml) as typed models. Nothing company-specific lives in code."""

from __future__ import annotations

from datetime import date
from fnmatch import fnmatchcase
from pathlib import Path
from typing import Any, Literal

import yaml
from pydantic import BaseModel, Field


class DocType(BaseModel):
    id: str
    label: str = ""
    match: list[str] = []
    keywords: list[str] = []
    table: bool = False
    main_entity: str | None = None
    header: list[str] = []
    supersession: Literal["entity", "series", "none"] = "none"
    fields: list[str] = []
    series: dict[str, str] | None = None
    extract: list[dict[str, Any]] = []
    llm_extract: dict[str, Any] | None = None
    aggregates: list[dict[str, Any]] = []

    def matches(self, rel_path: str) -> bool:
        return any(glob_match(rel_path, g) for g in self.match)


class DiscoveryRule(BaseModel):
    doc_type: str
    mode: Literal["rows", "key_value", "file"]
    type: str
    id: str | None = None
    names: list[str] = []
    attrs: dict[str, str] = {}
    relations: dict[str, str] = {}
    id_from_alias: bool = False
    id_from_file: bool = False


class EntitySeed(BaseModel):
    id: str
    type: str
    name: str | None = None
    aliases: list[str] = []


class TextRelationRule(BaseModel):
    """A relation stated in a document's prose: (document's main entity, relation, entity named in the match)."""

    doc_type: str
    relation: str
    pattern: str                 # regex; the target is the first entity of target_type named in group "target"
    target_type: str
    expand: bool = False         # a question about the target also covers the subjects (a customer -> its vessels)


class EntityConfig(BaseModel):
    types: list[str]
    strip_suffixes: list[str] = []
    discover: list[DiscoveryRule] = []
    text_relations: list[TextRelationRule] = []
    people_from_author: bool = True
    seeds: list[EntitySeed] = []
    general_types: list[str] = []          # types that belong to no project (always offered, e.g. a vessel segment)

    @property
    def expand_relations(self) -> set[str]:
        return {r.relation for r in self.text_relations if r.expand}


class EntityRuleRef(BaseModel):
    id: str
    link: Literal["any", "main"] = "any"


class ProjectRules(BaseModel):
    paths: list[str] = []
    entities: list[EntityRuleRef] = []
    doc_types: list[str] = []


class ProjectAssumption(BaseModel):
    key: str
    value: Any
    unit: str | None = None
    reason: str


class ProjectDef(BaseModel):
    id: str
    name: str
    kind: str | None = None
    aliases: list[str] = []
    period: dict[str, date] | None = None
    status: Literal["active", "archived"] = "active"
    rules: ProjectRules = ProjectRules()
    assumption_sources: list[str] = []
    assumptions: list[ProjectAssumption] = []

    @classmethod
    def from_yaml(cls, raw: dict) -> ProjectDef:
        rules = dict(raw.get("rules") or {})
        rules["entities"] = [e if isinstance(e, dict) else {"id": e} for e in rules.get("entities", [])]
        return cls.model_validate({**raw, "rules": rules})


class NarrativeTemplate(BaseModel):
    """A narrative template (narrative_templates.yaml): preset request fields and writing guidance (plan 3.5)."""

    id: str
    name: str
    audience: str                                     # customer | report | management (checked by the writer)
    description: str = ""
    scope: Literal["company", "project", "any"] = "any"   # company: never in a project; project: needs one
    topic: str = ""                                   # pre-fills the request's topic
    entities: list[str] = []                          # entity ids the text is about
    length: Literal["short", "medium", "long"] = "medium"
    guidance: str = ""                                # added to the plan and writing prompts
    outline: list[str] = []                           # what the content plan should cover, in order


class Profile(BaseModel):
    id: str
    company: str
    language: str = "en"
    reporting_year: int
    reporting_date: date
    archive_folders: list[str] = ["archive"]
    root: Path
    doc_types: list[DocType] = []
    entities: EntityConfig
    projects: list[ProjectDef] = []
    source_rules: dict[str, dict[str, Any]] = Field(default_factory=dict)
    calc_modules: dict[str, dict[str, Any]] = Field(default_factory=dict)
    plausibility: dict[str, dict[str, Any]] = Field(default_factory=dict)
    narrative_templates: list[NarrativeTemplate] = []

    def doc_type(self, id: str) -> DocType:
        for t in self.doc_types:
            if t.id == id:
                return t
        raise KeyError(id)

    def project(self, id: str) -> ProjectDef:
        for p in self.projects:
            if p.id == id:
                return p
        raise KeyError(id)

    def narrative_template(self, id: str) -> NarrativeTemplate:
        for t in self.narrative_templates:
            if t.id == id:
                return t
        raise KeyError(id)


def glob_match(rel_path: str, pattern: str) -> bool:
    """Glob on '/'-separated paths: '*' stays within one folder, '**/' spans any number of folders."""
    rel_path = rel_path.replace("\\", "/")
    if "**" not in pattern:
        return fnmatchcase(rel_path, pattern) and rel_path.count("/") == pattern.count("/")
    if pattern.endswith("/**"):
        return rel_path.startswith(pattern[:-3] + "/")
    head, _, tail = pattern.partition("**/")
    if not rel_path.startswith(head):
        return False
    rest = rel_path[len(head):].split("/")
    return any(glob_match("/".join(rest[i:]), tail) for i in range(len(rest)))


def _yaml(path: Path) -> Any:
    return yaml.safe_load(path.read_text(encoding="utf-8")) if path.exists() else None


def load_profile(root: Path) -> Profile:
    base = _yaml(root / "profile.yaml") or {}
    types = (_yaml(root / "document_types.yaml") or {}).get("types", [])
    ents = _yaml(root / "entities.yaml") or {"types": []}
    projects = [ProjectDef.from_yaml(p) for p in (_yaml(root / "projects.yaml") or [])]
    rules = _yaml(root / "source_rules.yaml") or {}
    calc = _yaml(root / "calc_modules.yaml") or {}
    plaus = _yaml(root / "plausibility.yaml") or {}
    templates = (_yaml(root / "narrative_templates.yaml") or {}).get("templates", [])
    # rules the app learned from fact suggestions ("make it a rule"): extra llm_extract attributes per type
    learned = ((_yaml(root / "learned_attributes.yaml") or {}).get("rules") or {})
    for t in types:
        extra = learned.get(t.get("id")) or []
        if not extra:
            continue
        spec = t.get("llm_extract") or {"entity": extra[0]["entity"], "attributes": [],
                                         "qualifiers": {"basis": "reported"}}
        have = {a["attribute"] for a in spec["attributes"]}
        spec["attributes"] = [*spec["attributes"], *({k: a[k] for k in ("attribute", "label", "unit")} for a in extra
                                                     if a["entity"] == spec["entity"] and a["attribute"] not in have)]
        t["llm_extract"] = spec
    ids = [t["id"] for t in templates]
    if len(ids) != len(set(ids)):
        raise ValueError(f"narrative_templates.yaml: duplicate template ids in {ids}")
    return Profile.model_validate(
        {**base, "root": root, "doc_types": types, "entities": ents, "projects": projects, "source_rules": rules,
         "calc_modules": calc, "plausibility": plaus, "narrative_templates": templates}
    )
