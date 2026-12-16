"""OpenAI-compatible chat-completions gateway for LLM answer drafting.

Speaks the de-facto ``/chat/completions`` API (OpenAI, OpenRouter,
Ollama, vLLM, …) over the shared ``PoliteHttpClient`` so timeouts,
robots, and per-host pacing apply here too. See
``.agents/context/0031-llm-answer-drafts.md``.
"""

from __future__ import annotations

from collections.abc import Mapping

from job_tracker_api.domain.llm import LlmCompletion, LlmError
from job_tracker_api.infrastructure.ingestion_http import FetchError, PoliteHttpClient


def _as_int(value: object) -> int:
    return value if isinstance(value, int) and not isinstance(value, bool) else 0


class OpenAiCompatibleLlmGateway:
    """``LlmGateway`` backed by an OpenAI-compatible chat endpoint."""

    def __init__(
        self,
        client: PoliteHttpClient,
        *,
        base_url: str,
        api_key: str,
        model: str,
    ) -> None:
        self._client = client
        self._base_url = base_url.rstrip("/")
        self._api_key = api_key
        self._model = model

    def complete(self, *, system: str, user: str, max_tokens: int) -> LlmCompletion:
        payload = {
            "model": self._model,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            "temperature": 0,
            "max_tokens": max_tokens,
            "response_format": {"type": "json_object"},
        }
        try:
            response = self._client.post(
                f"{self._base_url}/chat/completions",
                payload,
                headers={"Authorization": f"Bearer {self._api_key}"},
            )
        except FetchError as exc:
            raise LlmError(str(exc)) from exc
        try:
            data = response.json()
        except ValueError as exc:
            raise LlmError("LLM response is not valid JSON") from exc
        return self._parse(data)

    def _parse(self, data: object) -> LlmCompletion:
        try:
            body = _require_mapping(data)
            choices = body["choices"]
            message = _require_mapping(_require_sequence(choices)[0])["message"]
            content = _require_mapping(message)["content"]
            usage = _require_mapping(body.get("usage") or {})
        except (KeyError, IndexError, TypeError) as exc:
            raise LlmError("LLM response is missing expected fields") from exc
        if not isinstance(content, str):
            raise LlmError("LLM response content is not text")
        return LlmCompletion(
            text=content,
            tokens_in=_as_int(usage.get("prompt_tokens")),
            tokens_out=_as_int(usage.get("completion_tokens")),
            model=self._model,
        )


def _require_mapping(value: object) -> Mapping[str, object]:
    if not isinstance(value, Mapping):
        raise TypeError("expected a JSON object")
    return value


def _require_sequence(value: object) -> list[object]:
    if not isinstance(value, list):
        raise TypeError("expected a JSON array")
    return value
