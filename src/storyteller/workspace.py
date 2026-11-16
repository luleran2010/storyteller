"""A workspace = one company: settings, profile, stores and models wired together."""

from __future__ import annotations

from functools import cached_property

from storyteller.calc.runner import CalcRunner
from storyteller.db import CATALOG_SCHEMA, connect
from storyteller.entities.index import EntityIndex
from storyteller.facts.extract import extract_facts
from storyteller.facts.store import FACTS_SCHEMA, FactStore, save_facts
from storyteller.ingest.pipeline import IngestStats, build_catalog
from storyteller.llm import LLM, OllamaClient
from storyteller.orchestrator.retrieval import Retriever
from storyteller.profile import Profile, load_profile
from storyteller.settings import Settings, WorkspaceSettings, get_settings
from storyteller.store.structured import STORE_SCHEMA, build_store
from storyteller.store.traces import TRACES_SCHEMA, TraceStore

_DERIVED = ("entity_index", "retriever", "facts", "runner")


class Workspace:
    def __init__(self, workspace_id: str | None = None, *, settings: Settings | None = None,
                 llm: LLM | None = None, embedder: LLM | None = None):
        self.settings = settings or get_settings()
        self.ws: WorkspaceSettings = self.settings.workspace(workspace_id)
        self._llm = llm
        self._embedder = embedder

    @cached_property
    def profile(self) -> Profile:
        return load_profile(self.ws.profile)

    @cached_property
    def catalog(self):
        return connect(self.ws.catalog_db, CATALOG_SCHEMA + FACTS_SCHEMA)

    @cached_property
    def store(self):
        return connect(self.ws.store_db, STORE_SCHEMA + TRACES_SCHEMA)

    @property
    def llm(self) -> LLM:
        if self._llm is None:
            self._llm = OllamaClient(self.settings.ollama, cache_dir=self.ws.cache_dir)
        return self._llm

    @property
    def embedder(self) -> LLM:
        return self._embedder or self.llm

    # -- build ------------------------------------------------------------------------------------
    def ingest(self, progress=None) -> IngestStats:
        say = progress or (lambda m: None)
        r = self.settings.retrieval
        docs, idx, stats = build_catalog(
            self.catalog, self.ws.corpus_path, self.profile, self.embedder,
            chunk_chars=r.chunk_chars, chunk_overlap=r.chunk_overlap,
            doc_prefix=self.settings.ollama.embed_doc_prefix, progress=progress,
        )
        say("extracting facts and building the structured store")
        facts = [f for d in docs for f in extract_facts(d, self.profile, idx)]
        facts += build_store(self.store, docs, self.profile)
        with self.catalog:
            save_facts(self.catalog, facts)
        for name in _DERIVED:
            self.__dict__.pop(name, None)
        stale = self.traces.mark_stale(self.runner.current_hash)
        stats.facts = len(facts)
        stats.stale_traces = len(stale)
        return stats

    @cached_property
    def entity_index(self) -> EntityIndex:
        return EntityIndex.load(self.catalog, self.profile.entities.strip_suffixes)

    @cached_property
    def retriever(self) -> Retriever:
        return Retriever(self.catalog, self.profile, self.entity_index, self.embedder,
                         query_prefix=self.settings.ollama.embed_query_prefix)

    @cached_property
    def facts(self) -> FactStore:
        return FactStore(self.catalog, self.profile)

    @property
    def traces(self) -> TraceStore:
        return TraceStore(self.store, self.ws.traces_dir)

    @cached_property
    def runner(self) -> CalcRunner:
        return CalcRunner(self.profile, self.facts, self.traces, self.entity_index, self.catalog)

    # -- answer -----------------------------------------------------------------------------------
    def ask(self, question: str, *, project: str | None = None, detect_project: bool = True,
            top_k: int | None = None, run: str = "interactive"):
        from storyteller.orchestrator.pipeline import answer_question

        return answer_question(self, question, project=project, detect_project=detect_project,
                               top_k=top_k or self.settings.retrieval.top_k, run=run)
