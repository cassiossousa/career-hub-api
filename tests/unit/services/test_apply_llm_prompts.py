"""Unit tests for services/apply_llm_prompts.py — LLM prompt builders."""

from __future__ import annotations

import json

from job_tracker_api.domain.apply_forms import ApplyFormField
from job_tracker_api.domain.profile_facts import (
    FactCategory,
    FactSensitivity,
    ProfileFact,
)
from job_tracker_api.services.apply_llm_prompts import (
    LLM_RESUME_EXCERPT_MAX_CHARS,
    build_cover_letter_prompt,
    build_llm_draft_prompt,
)
from tests.support.fakes.builders import NOW


def _fact(key: str, *, sensitivity: FactSensitivity = FactSensitivity.NORMAL) -> ProfileFact:
    return ProfileFact(
        id=1,
        key=key,
        category=FactCategory.PREFERENCES,
        value=f"{key}-value",
        sensitivity=sensitivity,
        created_at=NOW,
        updated_at=NOW,
    )


class TestBuildLlmDraftPrompt:
    def test_prompt_contains_job_fields_and_non_pii_facts(self) -> None:
        fields = (ApplyFormField(key="essay", label="Why us?", section="Extras"),)
        facts = (
            _fact("work_authorization"),
            _fact("ssn", sensitivity=FactSensitivity.PII),
        )
        system, user = build_llm_draft_prompt(
            job_title="Engineer", company="Acme", fields=fields, facts=facts
        )
        payload = json.loads(user)
        assert payload["job"] == {"title": "Engineer", "company": "Acme"}
        assert payload["fields"] == [
            {"key": "essay", "label": "Why us?", "section": "Extras", "kind": "text"}
        ]
        assert payload["facts"] == [
            {"key": "work_authorization", "value": "work_authorization-value"}
        ]
        assert "ssn-value" not in user
        assert "JSON" in system


class TestBuildCoverLetterPrompt:
    def test_prompt_contains_job_facts_and_excerpt(self) -> None:
        facts = (_fact("work_authorization"), _fact("ssn", sensitivity=FactSensitivity.PII))
        system, user = build_cover_letter_prompt(
            job_title="Engineer",
            company="Acme",
            facts=facts,
            resume_excerpt="Ada — senior engineer",
        )
        payload = json.loads(user)
        assert payload["job"] == {"title": "Engineer", "company": "Acme"}
        assert payload["resume_excerpt"] == "Ada — senior engineer"
        assert payload["facts"] == [
            {"key": "work_authorization", "value": "work_authorization-value"}
        ]
        assert "ssn-value" not in user
        assert "letter" in system

    def test_excerpt_is_bounded(self) -> None:
        _system, user = build_cover_letter_prompt(
            job_title="t",
            company="c",
            facts=[],
            resume_excerpt="x" * (LLM_RESUME_EXCERPT_MAX_CHARS + 100),
        )
        payload = json.loads(user)
        assert len(str(payload["resume_excerpt"])) == LLM_RESUME_EXCERPT_MAX_CHARS
