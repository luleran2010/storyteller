"""A workspace = one company: settings, profile, stores and models wired together."""

from __future__ import annotations

from functools import cached_property

from storyteller.db import CATALOG_SCHEMA, connect
from storyteller.entities.index import EntityIndex
from storyteller.ingest.pipeline import IngestStats, build_catalog
from storyteller.llm import LLM, OllamaClient
from storyteller.orchestrator.retrieval import Retriever
from storyteller.profile import Profile, load_profile
from storyteller.settings import Settings, WorkspaceSettings, get_settings
from storyteller.writer.answer import Answer, write_answer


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
        return connect(self.ws.catalog_db, CATALOG_SCHEMA)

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
        r = self.settings.retrieval
        _, _, stats = build_catalog(
            self.catalog, self.ws.corpus_path, self.profile, self.embedder,
            chunk_chars=r.chunk_chars, chunk_overlap=r.chunk_overlap,
            doc_prefix=self.settings.ollama.embed_doc_prefix, progress=progress,
        )
        for name in ("entity_index", "retriever"):
            self.__dict__.pop(name, None)
        return stats

    @cached_property
    def entity_index(self) -> EntityIndex:
        return EntityIndex.load(self.catalog, self.profile.entities.strip_suffixes)

    @cached_property
    def retriever(self) -> Retriever:
        return Retriever(self.catalog, self.profile, self.entity_index, self.embedder,
                         query_prefix=self.settings.ollama.embed_query_prefix)

    # -- answer -----------------------------------------------------------------------------------
    def ask(self, question: str, *, project: str | None = None, detect_project: bool = True,
            top_k: int | None = None) -> Answer:
        result = self.retriever.search(question, top_k=top_k or self.settings.retrieval.top_k,
                                       project=project, detect_project=detect_project)
        return write_answer(self.llm, question, result, self.entity_index, self.profile, self.retriever.docs)
