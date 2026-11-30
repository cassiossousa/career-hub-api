"""Parser tests for the Gupy portal search API (pure, no network)."""

from __future__ import annotations

import pytest

from job_tracker_api.domain.job_types import JobLevel
from job_tracker_api.infrastructure.ingestion_parsers_gupy import parse_gupy_jobs


def _job(job_id: int, **overrides: object) -> dict[str, object]:
    job: dict[str, object] = {
        "id": job_id,
        "name": f"Desenvolvedor {job_id}",
        "careerPageName": "Acme",
        "city": "São Paulo",
        "state": "São Paulo",
        "workplaceType": "on-site",
        "type": "vacancy_type_effective",
        "publishedDate": "2026-11-29T03:05:06.722Z",
        "jobUrl": f"https://acme.gupy.io/job/{job_id}",
        "description": "<p>Build&nbsp;things</p>",
    }
    job.update(overrides)
    return job


def _page(*jobs: object) -> dict[str, object]:
    return {"data": list(jobs), "pagination": {"total": 82049, "limit": 100, "offset": 0}}


class TestParseGupyJobs:
    def test_maps_posting_fields(self) -> None:
        (item,) = parse_gupy_jobs(_page(_job(1)))
        assert item.url == "https://acme.gupy.io/job/1"
        assert item.title == "Desenvolvedor 1"
        assert item.company == "Acme"
        assert item.location == "São Paulo"
        assert item.external_id == "gupy:1"
        assert item.remote is False
        assert item.posted_at is not None
        assert item.posted_at.tzinfo is not None
        assert item.level is None

    def test_internship_type_maps_to_intern_level(self) -> None:
        (item,) = parse_gupy_jobs(_page(_job(2, type="vacancy_type_internship")))
        assert item.level is JobLevel.INTERN

    def test_remote_workplace_flag_and_location_fallback(self) -> None:
        (item,) = parse_gupy_jobs(_page(_job(3, workplaceType="remote", city="", state="")))
        assert item.remote is True
        assert item.location == "Remote"

    def test_city_and_state_combine_when_distinct(self) -> None:
        (item,) = parse_gupy_jobs(_page(_job(4, city="Campinas", state="SP")))
        assert item.location == "Campinas, SP"

    def test_missing_company_falls_back_to_confidencial(self) -> None:
        (item,) = parse_gupy_jobs(_page(_job(5, careerPageName="")))
        assert item.company == "Confidencial"

    def test_skips_incomplete_rows(self) -> None:
        items = parse_gupy_jobs(
            _page(
                _job(6, jobUrl=""),
                _job(7, name=""),
                {"id": 8},
                "not-a-dict",
                _job(9),
            )
        )
        assert [i.external_id for i in items] == ["gupy:9"]

    def test_rejects_malformed_payloads(self) -> None:
        with pytest.raises(ValueError, match="not an object"):
            parse_gupy_jobs(["nope"])
        with pytest.raises(ValueError, match="'data' list"):
            parse_gupy_jobs({"data": "nope"})

    def test_pcd_flag_becomes_tag(self) -> None:
        (item,) = parse_gupy_jobs(_page(_job(10, disabilities=True)))
        assert item.tags == ("pcd",)
