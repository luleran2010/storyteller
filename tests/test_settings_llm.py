from __future__ import annotations

import os

import pytest
from pydantic import BaseModel

from storyteller.llm import FakeLLM, LLMError, OllamaClient, chat_json
from storyteller.settings import REPO_ROOT, load_settings


def test_settings_resolve_workspace_paths() -> None:
    s = load_settings()
    ws = s.workspace()
    assert ws.id == "wartsilli"
    assert ws.corpus_path.name == "corpus"
    assert ws.profile == (REPO_ROOT / "profiles" / "wartsilli").resolve()
    assert ws.catalog_db.parent == ws.data_dir


def test_ollama_host_env_override(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("OLLAMA_HOST", "gpu-box:11434")
    assert load_settings().ollama.host == "http://gpu-box:11434"


class Route(BaseModel):
    kind: str
    entities: list[str]


def test_chat_json_validates_and_retries() -> None:
    llm = FakeLLM(['{"kind": "lookup"}', '```json\n{"kind": "lookup", "entities": ["S05"]}\n```'])
    out = chat_json(llm, [{"role": "user", "content": "q"}], Route)
    assert out.entities == ["S05"]
    assert "did not validate" in llm.calls[1][-1]["content"]


def test_chat_json_gives_up() -> None:
    llm = FakeLLM(["nope", "still nope"])
    with pytest.raises(LLMError):
        chat_json(llm, [{"role": "user", "content": "q"}], Route)


def test_fake_embeddings_are_deterministic() -> None:
    a, b = FakeLLM().embed(["Supplier E EPD", "Supplier E EPD"])
    assert a == b and sum(a) == 3


@pytest.mark.ollama
@pytest.mark.skipif(not os.environ.get("STORYTELLER_OLLAMA_TESTS"), reason="set STORYTELLER_OLLAMA_TESTS=1")
def test_ollama_roundtrip(tmp_path) -> None:
    s = load_settings()
    client = OllamaClient(s.ollama, cache_dir=tmp_path)
    vec = client.embed(["hello"])[0]
    assert len(vec) > 100
    assert client.embed(["hello"])[0] == vec  # served from cache
    out = chat_json(client, [{"role": "user", "content": "Return kind=lookup and entities=['W-38']."}], Route)
    assert out.kind
