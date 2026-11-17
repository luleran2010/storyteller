"""Models for the development-time generator (decision 9.2-2: Claude at development time; runtime stays local).

ClaudeProvider uses the official Anthropic SDK with schema-validated output (``messages.parse``) and the
server-side refusal fallback. Where no Claude credentials are configured, the local Ollama model stands in so
the pipeline still runs; its results are weaker and every spec still goes through human review.
"""

from __future__ import annotations

import os
from typing import Protocol, TypeVar

from pydantic import BaseModel

T = TypeVar("T", bound=BaseModel)
CLAUDE_MODEL = "claude-opus-5-5"
FALLBACK_BETA = "server-side-fallback-2026-07-01"


class CodegenError(RuntimeError):
    pass


class CodegenLLM(Protocol):
    name: str

    def structured(self, prompt: str, schema: type[T]) -> T: ...

    def text(self, prompt: str) -> str: ...


class ClaudeProvider:
    def __init__(self, model: str = CLAUDE_MODEL, effort: str = "high"):
        import anthropic

        self.client = anthropic.Anthropic()
        self.model, self.effort = model, effort
        self.name = f"claude:{model}"

    def _check(self, response) -> None:
        if response.stop_reason == "refusal":
            details = getattr(response, "stop_details", None)
            raise CodegenError(f"the model declined the request ({getattr(details, 'category', None)})")
        if response.stop_reason == "max_tokens":
            raise CodegenError("the response hit max_tokens; split the document section")

    def structured(self, prompt: str, schema: type[T]) -> T:
        response = self.client.beta.messages.parse(
            model=self.model,
            max_tokens=16000,
            betas=[FALLBACK_BETA],
            fallbacks="default",            # re-run a refused request on a fallback model server-side
            output_config={"effort": self.effort},
            messages=[{"role": "user", "content": prompt}],
            output_format=schema,
        )
        self._check(response)
        if response.parsed_output is None:
            raise CodegenError("no structured output in the response")
        return response.parsed_output

    def text(self, prompt: str) -> str:
        response = self.client.beta.messages.create(
            model=self.model,
            max_tokens=16000,
            betas=[FALLBACK_BETA],
            fallbacks="default",
            output_config={"effort": self.effort},
            messages=[{"role": "user", "content": prompt}],
        )
        self._check(response)
        return "".join(b.text for b in response.content if b.type == "text").strip()


class LocalProvider:
    """Stand-in on the local Ollama model (no Claude credentials configured)."""

    def __init__(self, llm, model: str | None = None):
        self.llm, self.model = llm, model
        self.name = f"local:{model or 'default'}"

    def structured(self, prompt: str, schema: type[T]) -> T:
        from storyteller.llm import chat_json

        return chat_json(self.llm, [{"role": "user", "content": prompt}], schema, retries=2, max_tokens=4096)

    def text(self, prompt: str) -> str:
        return self.llm.chat([{"role": "user", "content": prompt}], model=self.model)


def claude_available() -> bool:
    return bool(os.environ.get("ANTHROPIC_API_KEY") or os.environ.get("ANTHROPIC_AUTH_TOKEN")
                or os.environ.get("ANTHROPIC_PROFILE"))


def default_provider(local_llm=None, local_model: str | None = None) -> CodegenLLM:
    if claude_available():
        return ClaudeProvider()
    if local_llm is None:
        raise CodegenError("no Claude credentials and no local model configured")
    return LocalProvider(local_llm, local_model)
