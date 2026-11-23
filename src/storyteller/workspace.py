"""A workspace = one company: settings, profile, stores and models wired together."""

from __future__ import annotations

from functools import cached_property

from storyteller.calc.runner import CalcRunner
from storyteller.db import CATALOG_SCHEMA, connect, drop_columns, ensure_columns
from storyteller.entities.index import EntityIndex
from storyteller.facts.extract import extract_facts
from storyteller.facts.issues import (
    ISSUES_SCHEMA,
    claim_usage_issues,
    compute_issues,
    missing_context_issues,
    sync_issues,
)
from storyteller.facts.llm_extract import LLMExtractor
from storyteller.facts.store import FACTS_SCHEMA, FactStore, save_facts
from storyteller.facts.suggest import revalidate_confirmed
from storyteller.ingest.pipeline import IngestStats, build_catalog
from storyteller.llm import LLM, FakeLLM, OllamaClient
from storyteller.orchestrator.retrieval import Retriever
from storyteller.profile import Profile, load_profile
from storyteller.settings import Settings, WorkspaceSettings, get_settings
from storyteller.store.structured import STORE_SCHEMA, build_store
from storyteller.store.traces import CALC_INPUTS_COLUMNS, CALC_RESULTS_COLUMNS, TRACES_SCHEMA, TraceStore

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
        con = connect(self.ws.catalog_db)
        ensure_columns(con, "facts", {"added_by": "TEXT", "added_at": "TEXT"})   # pre-phase-4 workspaces
        con.executescript(CATALOG_SCHEMA + FACTS_SCHEMA + ISSUES_SCHEMA)
        # project assumptions were removed: their facts go, the rest stay company level
        if "project_id" in {r[1] for r in con.execute('PRAGMA table_info("facts")')}:
            with con:
                con.execute("DELETE FROM facts WHERE project_id IS NOT NULL")
        drop_columns(con, "facts", ["project_id"])
        drop_columns(con, "issues", ["project_id"])
        # facts, issues and claims are not project members: a project's come from its documents
        with con:
            con.execute("DELETE FROM project_members WHERE object_kind IN ('fact', 'issue', 'claim')")
        return con

    @cached_property
    def store(self):
        con = connect(self.ws.store_db, STORE_SCHEMA + TRACES_SCHEMA)
        ensure_columns(con, "calc_inputs", CALC_INPUTS_COLUMNS)     # traces stored before inputs kept their value
        ensure_columns(con, "calc_results", CALC_RESULTS_COLUMNS)
        drop_columns(con, "calc_inputs", ["fact_project_id"])     # project assumptions were removed
        return con

    @cached_property
    def app(self):
        """Application data: narratives, comments (later: conversations, users)."""
        from storyteller.writer.narrative import NARRATIVE_COMMENTS_COLUMNS, NARRATIVES_COLUMNS, NARRATIVES_SCHEMA

        con = connect(self.ws.app_db, NARRATIVES_SCHEMA)
        ensure_columns(con, "narratives", NARRATIVES_COLUMNS)
        ensure_columns(con, "narrative_comments", NARRATIVE_COMMENTS_COLUMNS)
        return con

    @cached_property
    def requests(self):
        from storyteller.facts.requests import DataRequests

        return DataRequests(self)

    @cached_property
    def suggestions(self):
        from storyteller.facts.suggest import FactSuggester

        return FactSuggester(self)

    def refresh_issues(self) -> dict[str, int]:
        """Detect every data issue from the current facts (as at ingest) and sync them.
        Run at ingest and right after a person adds facts (an accepted suggestion, a new rule)."""
        for name in _DERIVED:
            self.__dict__.pop(name, None)
        issues = compute_issues(self.facts, list(self.store.execute("SELECT * FROM completeness")))
        issues += missing_context_issues(self.store) + claim_usage_issues(self.catalog, self.profile,
                                                                           self.entity_index)
        return sync_issues(self.catalog, issues)

    def refresh_claim_issues(self) -> dict[str, int]:
        """Re-run the claim-usage check now (after a claim decision or a confirmed use), not only at ingest."""
        for name in ("entity_index", "retriever"):
            self.__dict__.pop(name, None)
        return sync_issues(self.catalog, claim_usage_issues(self.catalog, self.profile, self.entity_index),
                           types={"unsupported_claim"})

    @cached_property
    def claim_finder(self):
        from storyteller.writer.claim_finder import ClaimFinder

        return ClaimFinder(self)

    @cached_property
    def narratives(self):
        from storyteller.writer.narrative import NarrativeService

        return NarrativeService(self)

    @cached_property
    def chat(self):
        from storyteller.chat.conversations import ChatService

        return ChatService(self)

    @property
    def llm(self) -> LLM:
        if self._llm is None:
            self._llm = OllamaClient(self.settings.ollama, cache_dir=self.ws.cache_dir)
        return self._llm

    @property
    def embedder(self) -> LLM:
        return self._embedder or self.llm

    # -- build ------------------------------------------------------------------------------------
    def ingest(self, progress=None, *, extract_with_llm: bool | None = None) -> IngestStats:
        """Build catalog, entities, facts, store, issues and memberships. ``extract_with_llm`` defaults to
        True with a real model and False with the test stand-in."""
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
        if extract_with_llm is None:
            extract_with_llm = not isinstance(self.llm, FakeLLM)
        if extract_with_llm:
            ex = LLMExtractor(self.llm, self.profile, idx, self.ws.cache_dir, self.settings.ollama.chat_model)
            todo = [d for d in docs if self.profile.doc_type(d.doc_type).llm_extract]
            say(f"LLM extraction from {len(todo)} documents")
            for d in todo:
                facts += ex.extract(d)
            ex.save()
            stats.llm_rejected = len(ex.rejected)
        with self.catalog:
            save_facts(self.catalog, facts)
            revalidate_confirmed(self.catalog, {d.id: d.text for d in docs})
        for name in _DERIVED:
            self.__dict__.pop(name, None)
        say("detecting issues")
        stats.issues = self.refresh_issues()
        stale = self.traces.mark_stale(self.runner.current_hash)
        stats.requests_answered = len(self.requests.sync())     # data requests whose value arrived
        stats.facts = len(facts)
        stats.stale_traces = len(stale)
        return stats

    @cached_property
    def entity_index(self) -> EntityIndex:
        idx = EntityIndex.load(self.catalog, self.profile.entities.strip_suffixes)
        self.claim_register.apply(idx)      # claims the app added, and decisions over the register document
        return idx

    @cached_property
    def claim_register(self):
        from storyteller.writer.claim_register import ClaimRegister

        return ClaimRegister(self.catalog)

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
