"""LLM extraction of facts from prose (plan 5.4), for document types with ``llm_extract`` in the profile.

The model returns candidate values with the sentence they were read from. Code keeps a candidate only
if the quote appears verbatim in the document (whitespace-normalised) and the number appears in the
quote; everything else is rejected and logged. Results are cached by document hash, prompt version
and model, so re-ingesting does not call the model again for unchanged documents.
"""

from __future__ import annotations

import hashlib
import json
import logging
import re
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Literal

from pydantic import create_model

from storyteller.entities.index import EntityIndex
from storyteller.facts.extract import Fact, entity_of
from storyteller.ingest.catalog import CatalogDoc
from storyteller.llm import LLM, LLMError, chat_json
from storyteller.profile import Profile
from storyteller.writer.answer import load_prompt

log = logging.getLogger(__name__)
PROMPT_VERSION = "extract-v1"


def _ws(s: str) -> str:
    return re.sub(r"\s+", " ", s).strip().lower()


def _number_in(value: str, quote: str) -> bool:
    try:
        target = Decimal(value)
    except InvalidOperation:
        return False
    # whole numbers only: the 2 in "tCO2e/t" or the 32 in "W-32DF" is not a stated value
    for m in re.finditer(r"(?<![\w.])(?:\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?)(?![\w])", quote):
        try:
            if Decimal(m.group(0).replace(",", "")) == target:
                return True
        except InvalidOperation:
            continue
    return False


class LLMExtractor:
    def __init__(self, llm: LLM, profile: Profile, index: EntityIndex, cache_dir: Path | None = None,
                 model_name: str = ""):
        self.llm, self.profile, self.index = llm, profile, index
        self.cache_file = cache_dir / "llm_extract.json" if cache_dir else None
        self.cache: dict[str, list[dict]] = (
            json.loads(self.cache_file.read_text(encoding="utf-8"))
            if self.cache_file and self.cache_file.exists() else {})
        self.model_name = model_name
        self.rejected: list[dict] = []

    def save(self) -> None:
        if self.cache_file:
            self.cache_file.parent.mkdir(parents=True, exist_ok=True)
            self.cache_file.write_text(json.dumps(self.cache, indent=1), encoding="utf-8")

    def extract(self, doc: CatalogDoc) -> list[Fact]:
        spec = self.profile.doc_type(doc.doc_type).llm_extract
        if not spec:
            return []
        entities = self._entities(doc, spec)
        if not entities:
            return []
        attrs = spec["attributes"]
        key = hashlib.sha256(f"{PROMPT_VERSION}|{self.model_name}|{doc.content_hash}|{json.dumps(spec)}|"
                             f"{','.join(entities)}".encode()).hexdigest()
        if key not in self.cache:
            items = self._ask(doc, attrs, entities)
            if items is None:
                return []
            self.cache[key] = items
        return self._validate(doc, spec, self.cache[key], entities)

    def _entities(self, doc: CatalogDoc, spec: dict) -> list[str]:
        if spec.get("entity") == "doc_entity":
            return [doc.main_entity] if doc.main_entity else []
        etype = spec.get("entity")
        all_of_type = sorted(e.id for e in self.index.entities.values() if e.type == etype)
        # Offer only the entities the document names (the model otherwise picks a plausible-looking wrong one);
        # fall back to every entity of the type when the document names none.
        named = sorted(e for e in self.index.find_mentions(doc.text) if e in all_of_type)
        return named or all_of_type

    def _ask(self, doc: CatalogDoc, attrs: list[dict], entities: list[str]) -> list[dict] | None:
        names = [a["attribute"].split(".")[-1] for a in attrs]
        item = create_model("Item", attribute=(Literal[tuple(names)], ...), entity=(Literal[tuple(entities)], ...),
                            value=(float, ...), unit=(str, ...), quote=(str, ...))
        schema = create_model("Extraction", items=(list[item], []))
        attr_lines = "\n".join(f"- {n}: {a['label']} (unit {a['unit']})" for n, a in zip(names, attrs))
        ent_lines = "\n".join(f"- {e}: {self.index.entities[e].name}" for e in entities)
        prompt = load_prompt("extract.md").substitute(attributes=attr_lines, entities=ent_lines,
                                                      text=doc.text[:12000])
        try:
            out = chat_json(self.llm, [{"role": "user", "content": prompt}], schema)
        except LLMError as e:
            log.warning("LLM extraction failed for %s: %s", doc.id, e)
            return None
        return [i.model_dump() for i in out.items]

    def _validate(self, doc: CatalogDoc, spec: dict, items: list[dict], entities: list[str]) -> list[Fact]:
        by_name = {a["attribute"].split(".")[-1]: a for a in spec["attributes"]}
        text = _ws(doc.text)
        out: list[Fact] = []
        seen: set[tuple[str, str]] = set()
        for it in items:
            d = Decimal(str(it["value"]))
            value = str(d.to_integral_value()) if d == d.to_integral_value() else f"{d.normalize():f}"
            reason = None
            if it["attribute"] not in by_name or it["entity"] not in entities:
                reason = "attribute or entity outside the schema"
            elif _ws(it["quote"]) not in text:
                reason = "quote not found verbatim in the document"
            elif not _number_in(value, it["quote"]):
                reason = "value does not appear in the quote"
            if reason:
                self.rejected.append({"doc": doc.id, **it, "reason": reason})
                continue
            a = by_name[it["attribute"]]
            fact_key = a["attribute"].format(entity=it["entity"])
            if (fact_key, value) in seen:
                continue
            seen.add((fact_key, value))
            q = dict(spec.get("qualifiers") or {})
            q.setdefault("period", str(doc.doc_date.year) if doc.doc_date else str(self.profile.reporting_year))
            out.append(Fact(fact_key, value, a["unit"], False, doc.id, None, it["quote"].strip()[:300],
                            "llm", q, entity_of(fact_key), confidence=0.8))
        return out
