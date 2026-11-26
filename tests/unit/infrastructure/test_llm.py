"""Unit tests for infrastructure/llm.py — OpenAI-compatible gateway."""

from __future__ import annotations

import json

import httpx
import pytest

from job_tracker_api.domain.llm import LlmError
from job_tracker_api.infrastructure.ingestion_http import PoliteHttpClient
from job_tracker_api.infrastructure.llm import OpenAiCompatibleLlmGateway


def _gateway(handler: httpx.MockTransport) -> OpenAiCompatibleLlmGateway:
    client = PoliteHttpClient(min_interval_seconds=0, transport=handler)
    return OpenAiCompatibleLlmGateway(
        client,
        base_url="https://llm.example.com/v1/",
        api_key="sk-test",
        model="test-model",
    )


def _completion_body(content: object = '{"answers": {}}') -> dict[str, object]:
    return {
        "choices": [{"message": {"role": "assistant", "content": content}}],
        "usage": {"prompt_tokens": 11, "completion_tokens": 7},
    }


def test_complete_returns_text_and_tokens() -> None:
    seen: dict[str, object] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/robots.txt":
            return httpx.Response(404)
        seen["url"] = str(request.url)
        seen["auth"] = request.headers.get("authorization")
        seen["body"] = json.loads(request.content)
        return httpx.Response(200, json=_completion_body())

    gateway = _gateway(httpx.MockTransport(handler))
    completion = gateway.complete(system="sys", user="usr", max_tokens=500)

    assert completion.text == '{"answers": {}}'
    assert completion.tokens_in == 11
    assert completion.tokens_out == 7
    assert completion.model == "test-model"
    assert seen["url"] == "https://llm.example.com/v1/chat/completions"
    assert seen["auth"] == "Bearer sk-test"
    body = seen["body"]
    assert isinstance(body, dict)
    assert body["model"] == "test-model"
    assert body["max_tokens"] == 500
    assert body["response_format"] == {"type": "json_object"}


def test_http_error_raises_llm_error() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/robots.txt":
            return httpx.Response(404)
        return httpx.Response(500, json={"error": "boom"})

    gateway = _gateway(httpx.MockTransport(handler))
    with pytest.raises(LlmError):
        gateway.complete(system="s", user="u", max_tokens=10)


def test_non_json_response_raises_llm_error() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/robots.txt":
            return httpx.Response(404)
        return httpx.Response(200, text="<html>oops</html>")

    gateway = _gateway(httpx.MockTransport(handler))
    with pytest.raises(LlmError):
        gateway.complete(system="s", user="u", max_tokens=10)


@pytest.mark.parametrize(
    "body",
    [
        {},
        {"choices": []},
        {"choices": [{"message": {"content": ["not", "text"]}}]},
        {"choices": [{"message": {}}]},
    ],
)
def test_malformed_response_raises_llm_error(body: dict[str, object]) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/robots.txt":
            return httpx.Response(404)
        return httpx.Response(200, json=body)

    gateway = _gateway(httpx.MockTransport(handler))
    with pytest.raises(LlmError):
        gateway.complete(system="s", user="u", max_tokens=10)
