"""Prompt contract for LLM resume tailoring."""

from __future__ import annotations

import json

from job_tracker_api.domain.portfolio import (
    ExperienceBullet,
    ExperienceEntry,
    PortfolioBasics,
)
from job_tracker_api.domain.resume_tailoring import (
    TailoringGuidance,
    TailoringSuggestions,
)
from job_tracker_api.domain.resumes import ResumeContent
from job_tracker_api.services.resume_tailoring_prompts import (
    build_resume_tailoring_prompt,
)
from tests.support.fakes.builders import job


def _content() -> ResumeContent:
    return ResumeContent(
        locale="en",
        summary="Backend developer",
        basics=PortfolioBasics(full_name="Ada", headline="", subtitle="", location=""),
        experience=(
            ExperienceEntry(
                company="Acme",
                role="Engineer",
                location=None,
                start="2023-01",
                end=None,
                bullets=(ExperienceBullet(text="Built APIs in Python"),),
            ),
        ),
    )


def _suggestions() -> TailoringSuggestions:
    return TailoringSuggestions(
        missing_terms=("kubernetes",),
        unmet_requirements=(),
        suggested_skill_terms=("Kubernetes",),
        guidance=(TailoringGuidance.KEEP_FACTS_UNCHANGED,),
    )


def test_system_prompt_freezes_facts_without_skill_tagging() -> None:
    system, _ = build_resume_tailoring_prompt(
        job=job(), base=_content(), suggestions=_suggestions()
    )
    assert "NEVER add, remove, or alter" in system
    # Bullets no longer carry skill tags; the prompt must not ask the
    # model to tag or retag them.
    assert "tag" not in system.casefold()


def test_user_payload_carries_resume_document_without_skill_fields() -> None:
    _, user = build_resume_tailoring_prompt(job=job(), base=_content(), suggestions=_suggestions())
    payload = json.loads(user.split("\n\n", 1)[1])
    document = payload["resume_document"]
    bullet = document["experience"][0]["bullets"][0]
    assert bullet == {"text": "Built APIs in Python"}
    assert "summarySkills" not in document
    assert "skill_groups" in document


def test_suggestions_and_job_fields_are_embedded() -> None:
    _, user = build_resume_tailoring_prompt(job=job(3), base=_content(), suggestions=_suggestions())
    payload = json.loads(user.split("\n\n", 1)[1])
    assert payload["job"]["title"] == "Job 3"
    assert payload["suggestions"]["missing_terms"] == ["kubernetes"]
    assert payload["suggestions"]["guidance"] == ["keep_facts_unchanged"]
