"""In-memory LlmGateway fake: replays a completion or raises."""

from __future__ import annotations

from job_tracker_api.domain.llm import LlmCompletion


class FakeLlmGateway:
    """Scripted LLM gateway for service tests."""

    def __init__(self, text: str = "{}") -> None:
        self.text = text
        self.error: Exception | None = None
        self.calls: list[dict[str, object]] = []

    def complete(self, *, system: str, user: str, max_tokens: int) -> LlmCompletion:
        self.calls.append({"system": system, "user": user, "max_tokens": max_tokens})
        if self.error is not None:
            raise self.error
        return LlmCompletion(text=self.text, tokens_in=120, tokens_out=40, model="fake-model")
