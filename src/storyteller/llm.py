"""Ollama client: chat, embeddings and JSON-schema constrained output.

Every LLM output that feeds code is validated against a pydantic model (design principle
"deterministic first, LLM second"). Embeddings are cached by content hash.
"""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
from typing import Any, Protocol, TypeVar

import httpx
from pydantic import BaseModel, ValidationError

from storyteller.settings import OllamaSettings

T = TypeVar("T", bound=BaseModel)
_THINK = re.compile(r"<think>.*?</think>", re.DOTALL)
_FENCE = re.compile(r"```(?:json)?\s*(.*?)```", re.DOTALL)
STRUCTURED_MAX_TOKENS = 1024


class LLMError(RuntimeError):
    pass


class LLM(Protocol):
    def chat(self, messages: list[dict[str, Any]], *, fmt: dict | None = None, model: str | None = None,
             max_tokens: int | None = None) -> str: ...

    def embed(self, texts: list[str]) -> list[list[float]]: ...


class OllamaClient:
    def __init__(self, cfg: OllamaSettings, cache_dir: Path | None = None):
        self.cfg = cfg
        self.cache_dir = cache_dir
        self._http = httpx.Client(base_url=cfg.host.rstrip("/"), timeout=cfg.timeout_s)
        self._cache: dict[str, list[float]] | None = None

    def _post(self, path: str, body: dict) -> dict:
        try:
            r = self._http.post(path, json=body)
            r.raise_for_status()
        except httpx.HTTPError as e:  # pragma: no cover - network
            raise LLMError(f"Ollama request to {path} failed: {e}") from e
        return r.json()

    def chat(self, messages: list[dict[str, Any]], *, fmt: dict | None = None, model: str | None = None,
             max_tokens: int | None = None) -> str:
        body: dict[str, Any] = {
            "model": model or self.cfg.chat_model,
            "stream": False,
            "messages": messages,
            "options": {"temperature": self.cfg.temperature, "num_ctx": self.cfg.num_ctx, "seed": 42},
        }
        if self.cfg.think is not None:
            body["think"] = self.cfg.think
        if fmt is not None:
            body["format"] = fmt
            # schema-constrained generation can run away (endless whitespace) up to num_ctx; cap it
            body["options"]["num_predict"] = max_tokens or STRUCTURED_MAX_TOKENS
        return _THINK.sub("", self._post("/api/chat", body)["message"]["content"]).strip()

    def embed(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []
        cache = self._load_cache()
        keys = [_hash(self.cfg.embed_model, t) for t in texts]
        missing = [i for i, k in enumerate(keys) if k not in cache]
        for start in range(0, len(missing), 32):
            batch = missing[start : start + 32]
            vectors = self._post("/api/embed", {"model": self.cfg.embed_model, "input": [texts[i] for i in batch]})
            for i, v in zip(batch, vectors["embeddings"]):
                cache[keys[i]] = v
        if missing:
            self._save_cache()
        return [cache[k] for k in keys]

    def _cache_file(self) -> Path | None:
        if not self.cache_dir:
            return None
        safe = re.sub(r"[^A-Za-z0-9_.-]", "_", self.cfg.embed_model)
        return self.cache_dir / f"embeddings_{safe}.json"

    def _load_cache(self) -> dict[str, list[float]]:
        if self._cache is None:
            f = self._cache_file()
            self._cache = json.loads(f.read_text(encoding="utf-8")) if f and f.exists() else {}
        return self._cache

    def _save_cache(self) -> None:
        f = self._cache_file()
        if f and self._cache is not None:
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_text(json.dumps(self._cache), encoding="utf-8")


def _hash(model: str, text: str) -> str:
    return hashlib.sha256(f"{model}\x00{text}".encode()).hexdigest()


def chat_json(llm: LLM, messages: list[dict[str, Any]], schema: type[T], *, retries: int = 1,
              max_tokens: int | None = None) -> T:
    """Chat with JSON-schema constrained output, validated by pydantic; retry with the error message."""
    fmt = schema.model_json_schema()
    msgs = list(messages)
    last: Exception | None = None
    for _ in range(retries + 1):
        raw = llm.chat(msgs, fmt=fmt, **({"max_tokens": max_tokens} if max_tokens else {}))
        m = _FENCE.search(raw)
        try:
            return schema.model_validate_json(m.group(1) if m else raw)
        except ValidationError as e:
            last = e
            msgs = [
                *msgs,
                {"role": "assistant", "content": raw},
                {"role": "user", "content": f"The JSON did not validate: {e}. Return corrected JSON only."},
            ]
    raise LLMError(f"LLM output did not validate against {schema.__name__}: {last}")


class FakeLLM:
    """Deterministic stand-in for tests and --mock runs: bag-of-words embeddings, scripted chat replies."""

    def __init__(self, replies: list[str] | None = None, dim: int = 256):
        self.replies = list(replies or [])
        self.dim = dim
        self.calls: list[list[dict[str, Any]]] = []

    def chat(self, messages, *, fmt=None, model=None, max_tokens=None) -> str:
        self.calls.append(messages)
        if not self.replies:
            raise LLMError("FakeLLM has no scripted reply left")
        return self.replies.pop(0)

    def embed(self, texts: list[str]) -> list[list[float]]:
        out = []
        for t in texts:
            v = [0.0] * self.dim
            for w in re.findall(r"[a-z0-9]+", t.lower()):
                v[int(hashlib.md5(w.encode()).hexdigest(), 16) % self.dim] += 1.0
            out.append(v)
        return out
