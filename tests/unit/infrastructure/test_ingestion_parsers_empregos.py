"""Parser tests for the Empregos.com.br search API payloads (no network)."""

from __future__ import annotations

import pytest

from job_tracker_api.domain.job_types import JobLevel, SalaryPeriod
from job_tracker_api.infrastructure.ingestion_parsers_empregos import (
    parse_empregos_search,
)


def _item(**overrides: object) -> dict[str, object]:
    base: dict[str, object] = {
        "referenceId": 12345,
        "title": "Desenvolvedor Backend",
        "company": {"name": "Acme"},
        "location": [{"city": "São Paulo", "stateAbbreviation": "SP"}],
        "workplaceTypes": "Remoto",
        "role": {"hierarchicalLevel": "Pleno"},
        "description": "<p>Trabalhe <b>com Python</b></p>",
        "createdAt": "2025-11-20T10:00:00.000Z",
    }
    base.update(overrides)
    return base


def test_parse_empregos_maps_fields() -> None:
    jobs = parse_empregos_search({"jobPostingCollection": [_item()]})
    assert len(jobs) == 1
    job = jobs[0]
    assert job.url == "https://www.empregos.com.br/vaga/12345"
    assert job.title == "Desenvolvedor Backend"
    assert job.company == "Acme"
    assert job.location == "São Paulo, SP"
    assert job.external_id == "empregos-12345"
    assert job.remote is True
    assert job.level is JobLevel.MID
    assert job.posted_at is not None
    assert job.posted_at.year == 2025
    assert "Python" in job.description
    assert "<" not in job.description


def test_parse_empregos_bold_terms_become_emphasized() -> None:
    jobs = parse_empregos_search({"jobPostingCollection": [_item()]})
    assert jobs[0].emphasized == ("com Python",)


def test_parse_empregos_rejects_malformed_payloads() -> None:
    with pytest.raises(ValueError, match="not an object"):
        parse_empregos_search([1, 2])
    with pytest.raises(ValueError, match="jobPostingCollection"):
        parse_empregos_search({"other": []})


def test_parse_empregos_skips_items_missing_required_fields() -> None:
    jobs = parse_empregos_search(
        {
            "jobPostingCollection": [
                _item(referenceId=None),
                _item(title=""),
                _item(company={}),
                "not-a-dict",
            ]
        }
    )
    assert jobs == ()


def test_parse_empregos_level_mapping() -> None:
    for label, expected in (
        ("Estágio", JobLevel.INTERN),
        ("Júnior", JobLevel.JUNIOR),
        ("Pleno", JobLevel.MID),
        ("Senior", JobLevel.SENIOR),
        ("Gerente", JobLevel.LEAD),
    ):
        jobs = parse_empregos_search(
            {"jobPostingCollection": [_item(role={"hierarchicalLevel": label})]}
        )
        assert jobs[0].level is expected, label


def test_parse_empregos_presencial_and_missing_location() -> None:
    jobs = parse_empregos_search(
        {
            "jobPostingCollection": [
                _item(workplaceTypes="Presencial", location=[]),
            ]
        }
    )
    assert jobs[0].remote is False
    assert jobs[0].location == "Brasil"


def test_parse_empregos_deterministic() -> None:
    payload = {"jobPostingCollection": [_item()]}
    assert parse_empregos_search(payload) == parse_empregos_search(payload)


def test_parse_empregos_display_name_and_native_score() -> None:
    jobs = parse_empregos_search(
        {
            "jobPostingCollection": [
                _item(
                    company={"name": ".add"},
                    displayName="Abbler",
                    score=474.48,
                    contractForm="CLT",
                    salary={"min": 5000, "max": 8000, "format": "R$ 5.000 - R$ 8.000"},
                    pcd=True,
                    requiredQualification="Python e FastAPI",
                    benefits="Vale refeição",
                )
            ]
        }
    )
    job = jobs[0]
    assert job.company == "Abbler"
    assert job.source_score == 474.48
    assert job.contract_type == "CLT"
    assert job.salary_min == 5000
    assert job.salary_max == 8000
    assert job.currency == "BRL"
    assert job.salary_period == SalaryPeriod.MONTHLY
    assert job.tags == ("pcd",)
    assert "Qualificação exigida" in job.description
    assert "Python e FastAPI" in job.description
    assert "Benefícios" in job.description


def test_parse_empregos_zero_salary_and_bad_score_degrade() -> None:
    jobs = parse_empregos_search(
        {
            "jobPostingCollection": [
                _item(salary={"min": 0, "max": 0}, score=-1),
            ]
        }
    )
    job = jobs[0]
    assert job.salary_min is None
    assert job.salary_max is None
    assert job.salary_period is None
    assert job.source_score is None
