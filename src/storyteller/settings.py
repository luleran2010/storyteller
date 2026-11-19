"""Runtime settings (config/settings.yaml) and workspace paths."""

from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path

import yaml
from pydantic import BaseModel

REPO_ROOT = Path(__file__).resolve().parents[2]
CONFIG_DIR = REPO_ROOT / "config"


class OllamaSettings(BaseModel):
    host: str = "http://localhost:11434"
    chat_model: str = "gemma4:12b"
    embed_model: str = "nomic-embed-text"
    embed_doc_prefix: str = ""      # nomic-embed-text expects task prefixes
    embed_query_prefix: str = ""
    temperature: float = 0.2
    num_ctx: int = 16384
    think: bool | None = False
    timeout_s: float = 900


class RetrievalSettings(BaseModel):
    chunk_chars: int = 1200
    chunk_overlap: int = 200
    top_k: int = 8


class WorkspaceSettings(BaseModel):
    """One company: its corpus folder, profile and data directory."""

    id: str
    corpus_path: Path
    profile: Path
    data_dir: Path

    @property
    def catalog_db(self) -> Path:
        return self.data_dir / "catalog.sqlite"

    @property
    def store_db(self) -> Path:
        return self.data_dir / "store.sqlite"

    @property
    def app_db(self) -> Path:
        return self.data_dir / "app.sqlite"

    @property
    def traces_dir(self) -> Path:
        return self.data_dir / "traces"

    @property
    def cache_dir(self) -> Path:
        return self.data_dir / "cache"


class Settings(BaseModel):
    workspaces: dict[str, WorkspaceSettings]
    default_workspace: str
    ollama: OllamaSettings = OllamaSettings()
    retrieval: RetrievalSettings = RetrievalSettings()
    runs_dir: Path
    eval_results_dir: Path | None = None

    def workspace(self, id: str | None = None) -> WorkspaceSettings:
        return self.workspaces[id or self.default_workspace]


def _resolve(p: str | Path) -> Path:
    p = Path(p)
    return (p if p.is_absolute() else REPO_ROOT / p).resolve()


def load_settings(path: Path | None = None) -> Settings:
    raw = yaml.safe_load((path or CONFIG_DIR / "settings.yaml").read_text(encoding="utf-8"))
    workspaces = {}
    for wid, w in raw.get("workspaces", {}).items():
        corpus = os.environ.get(f"STORYTELLER_CORPUS_{wid.upper()}") or w["corpus_path"]
        data = os.environ.get(f"STORYTELLER_DATA_{wid.upper()}") or w["data_dir"]
        profile = os.environ.get(f"STORYTELLER_PROFILE_{wid.upper()}") or w["profile"]
        workspaces[wid] = WorkspaceSettings(
            id=wid, corpus_path=_resolve(corpus), profile=_resolve(profile), data_dir=_resolve(data)
        )
    raw["workspaces"] = workspaces
    raw["runs_dir"] = _resolve(raw.get("runs_dir", "runs"))
    if raw.get("eval_results_dir"):
        raw["eval_results_dir"] = _resolve(raw["eval_results_dir"])
    settings = Settings.model_validate(raw)
    host = os.environ.get("OLLAMA_HOST")
    if host:
        settings.ollama.host = host if host.startswith("http") else f"http://{host}"
    return settings


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return load_settings()
