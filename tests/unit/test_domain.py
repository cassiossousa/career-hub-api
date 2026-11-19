"""Domain invariant tests: validation primitives, jobs, applications, portfolio."""

from __future__ import annotations

from dataclasses import replace
from datetime import UTC, datetime

import pytest

from job_tracker_api.domain import applications as app_domain
from job_tracker_api.domain import jobs as job_domain
from job_tracker_api.domain import portfolio as port_domain
from job_tracker_api.domain import validation as val


def _localized(**kw: str) -> val.LocalizedText:
    return val.LocalizedText(translations=kw or {"en": "Hello"})


def _base_draft() -> job_domain.JobDraft:
    return job_domain.JobDraft(
        source=job_domain.JobSource.MANUAL,
        url="https://example.com/job/1",
        title="Backend Dev",
        company="Acme",
        location="Salvador",
        area=job_domain.JobArea.BACKEND,
        level=job_domain.JobLevel.JUNIOR,
    )


def _base_basics() -> port_domain.PortfolioBasics:
    return port_domain.PortfolioBasics(
        full_name="Cassio Sousa",
        headline=_localized(en="Backend Engineer"),
        subtitle=_localized(en="Open to work"),
        username="cassi",
        location=_localized(**{"en-US": "Salvador, BR"}),
    )


class TestValidation:
    def test_clean_text_strips_and_rejects_empty(self) -> None:
        assert val.clean_text("  hi  ", field="f", max_length=10) == "hi"
        with pytest.raises(val.DomainValidationError):
            val.clean_text("   ", field="f", max_length=10)
        with pytest.raises(val.DomainValidationError):
            val.clean_text("x" * 11, field="f", max_length=10)

    def test_clean_optional_text_blank_to_none(self) -> None:
        assert val.clean_optional_text(None, field="f", max_length=5) is None
        assert val.clean_optional_text("  ", field="f", max_length=5) is None
        assert val.clean_optional_text(" hi ", field="f", max_length=5) == "hi"
        with pytest.raises(val.DomainValidationError):
            val.clean_optional_text("x" * 6, field="f", max_length=5)

    def test_localized_text_requires_locale_and_non_empty(self) -> None:
        with pytest.raises(val.DomainValidationError):
            val.LocalizedText(translations={})
        with pytest.raises(val.DomainValidationError):
            val.LocalizedText(translations={"EN": "x"})
        with pytest.raises(val.DomainValidationError):
            val.LocalizedText(translations={"en": "  "})
        with pytest.raises(val.DomainValidationError):
            val.LocalizedText(translations={"en": "x" * 2001})
        lt = val.LocalizedText(translations={"en": "Hi", "pt-BR": "Olá"})
        assert lt.get("en") == "Hi"
        assert lt.get("fr") is None
        assert lt.get("fr", default="d") == "d"
        assert lt.primary() in {"Hi", "Olá"}
        assert lt.to_dict() == {"en": "Hi", "pt-BR": "Olá"}
        assert val.LocalizedText.from_dict(lt.to_dict()) == lt


class TestJobDomain:
    def test_draft_minimal_valid(self) -> None:
        draft = _base_draft()
        assert draft.currency == "BRL"
        assert draft.remote is False
        assert draft.filter_result is job_domain.JobFilterResult.UNEVALUATED
        assert draft.description == ""

    def test_draft_rejects_bad_enums_and_empty_fields(self) -> None:
        with pytest.raises(ValueError, match="not a valid"):
            job_domain.JobSource("not-a-source")
        with pytest.raises(val.DomainValidationError):
            replace(_base_draft(), title="  ")
        with pytest.raises(val.DomainValidationError):
            replace(_base_draft(), url="x" * 2001)
        with pytest.raises(ValueError, match="not a valid"):
            job_domain.JobArea("wizard")

    def test_draft_salary_and_currency_validation(self) -> None:
        with pytest.raises(val.DomainValidationError):
            replace(_base_draft(), salary_min=-1)
        with pytest.raises(val.DomainValidationError):
            replace(_base_draft(), salary_max=-5)
        with pytest.raises(val.DomainValidationError):
            replace(_base_draft(), salary_min=100, salary_max=50)
        with pytest.raises(val.DomainValidationError):
            replace(_base_draft(), currency="US")
        with pytest.raises(val.DomainValidationError):
            replace(_base_draft(), currency="US1")
        assert replace(_base_draft(), currency="usd").currency == "USD"

    def test_draft_match_score_bounds(self) -> None:
        with pytest.raises(val.DomainValidationError):
            replace(_base_draft(), match_score=-1)
        with pytest.raises(val.DomainValidationError):
            replace(_base_draft(), match_score=101)
        assert replace(_base_draft(), match_score=0).match_score == 0
        assert replace(_base_draft(), match_score=100).match_score == 100

    def test_draft_posted_at_requires_tz(self) -> None:
        with pytest.raises(val.DomainValidationError):
            replace(_base_draft(), posted_at=datetime(2025, 1, 1))  # noqa: DTZ001
        aware = datetime(2025, 1, 1, tzinfo=UTC)
        assert replace(_base_draft(), posted_at=aware).posted_at == aware

    def test_draft_optional_text_cleaning(self) -> None:
        draft = replace(_base_draft(), external_id="  ext-1 ", contract_type="  CLT  ")
        assert draft.external_id == "ext-1"
        assert draft.contract_type == "CLT"
        assert replace(_base_draft(), external_id="   ").external_id is None

    def test_requirement_validation(self) -> None:
        req = job_domain.Requirement(
            text="Python", classification=job_domain.RequirementClassification.PROVEN, weight=7
        )
        assert req.classification is job_domain.RequirementClassification.PROVEN
        assert req.weight == 7
        with pytest.raises(val.DomainValidationError):
            job_domain.Requirement(
                text=" ", classification=job_domain.RequirementClassification.PROVEN
            )
        with pytest.raises(val.DomainValidationError):
            job_domain.Requirement(
                text="x", classification=job_domain.RequirementClassification.PROVEN, weight=0
            )
        with pytest.raises(val.DomainValidationError):
            job_domain.Requirement(
                text="x", classification=job_domain.RequirementClassification.PROVEN, weight=11
            )
        with pytest.raises(val.DomainValidationError):
            job_domain.Requirement(
                text="x" * 501, classification=job_domain.RequirementClassification.PROVEN
            )
        many = tuple(
            job_domain.Requirement(
                text=f"r{i}", classification=job_domain.RequirementClassification.PARTIAL
            )
            for i in range(job_domain.REQUIREMENTS_MAX_COUNT + 1)
        )
        with pytest.raises(val.DomainValidationError):
            replace(_base_draft(), requirements=many)

    def test_patch_semantics(self) -> None:
        patch = job_domain.JobPatch(title="New", match_score=88)
        assert patch.title == "New"
        assert patch.company is None
        with pytest.raises(val.DomainValidationError):
            job_domain.JobPatch(title="  ")
        with pytest.raises(val.DomainValidationError):
            job_domain.JobPatch(match_score=200)
        with pytest.raises(val.DomainValidationError):
            job_domain.JobPatch(salary_min=10, salary_max=5)
        with pytest.raises(val.DomainValidationError):
            job_domain.JobPatch(currency="EURO")
        with pytest.raises(val.DomainValidationError):
            job_domain.JobPatch(posted_at=datetime(2025, 1, 1))  # noqa: DTZ001
        with pytest.raises(ValueError, match="not a valid"):
            job_domain.JobLevel("wizard")

    def test_filter_validation(self) -> None:
        f = job_domain.JobFilter(level=job_domain.JobLevel.SENIOR, max_age_days=7)
        assert f.level is job_domain.JobLevel.SENIOR
        with pytest.raises(val.DomainValidationError):
            job_domain.JobFilter(max_age_days=0)
        with pytest.raises(val.DomainValidationError):
            job_domain.JobFilter(min_match_score=101)
        with pytest.raises(val.DomainValidationError):
            job_domain.JobFilter(location="x" * 201)
        with pytest.raises(val.DomainValidationError):
            job_domain.JobFilter(locations=("x" * 201,))
        with pytest.raises(ValueError, match="not a valid"):
            job_domain.JobLevel("nope")
        f2 = job_domain.JobFilter(
            levels=(job_domain.JobLevel.JUNIOR, job_domain.JobLevel.MID),
            areas=(job_domain.JobArea.BACKEND,),
        )
        assert f2.levels == (job_domain.JobLevel.JUNIOR, job_domain.JobLevel.MID)
        assert f2.areas == (job_domain.JobArea.BACKEND,)


class TestApplicationDomain:
    def test_draft_defaults_and_validation(self) -> None:
        draft = app_domain.ApplicationDraft(job_id=val.JobId(1))
        assert draft.status is app_domain.ApplicationStatus.SAVED
        assert draft.notes is None
        with pytest.raises(val.DomainValidationError):
            app_domain.ApplicationDraft(job_id=val.JobId(1), notes="x" * 2001)
        with pytest.raises(ValueError, match="not a valid"):
            app_domain.ApplicationStatus("bogus")

    def test_patch_validation(self) -> None:
        patch = app_domain.ApplicationPatch(
            status=app_domain.ApplicationStatus.INTERVIEW, notes="call scheduled"
        )
        assert patch.status is app_domain.ApplicationStatus.INTERVIEW
        with pytest.raises(val.DomainValidationError):
            app_domain.ApplicationPatch(notes="x" * 2001)

    def test_entity_requires_aware_datetimes(self) -> None:
        with pytest.raises(val.DomainValidationError):
            app_domain.Application(
                id=val.ApplicationId(1),
                job_id=val.JobId(2),
                portfolio_id=val.PortfolioId(3),
                status=app_domain.ApplicationStatus.SAVED,
                notes=None,
                applied_at=None,
                status_changed_at=datetime(2025, 1, 1),  # noqa: DTZ001
                created_at=datetime(2025, 1, 1, tzinfo=UTC),
            )

    def test_filter_coerces_status(self) -> None:
        f = app_domain.ApplicationFilter(status=app_domain.ApplicationStatus.OFFER)
        assert f.status is app_domain.ApplicationStatus.OFFER


class TestPortfolioDomain:
    def test_basics_validation(self) -> None:
        basics = _base_basics()
        assert basics.avatar_url is None
        assert basics.links == ()
        with pytest.raises(val.DomainValidationError):
            replace(basics, full_name="  ")
        with pytest.raises(val.DomainValidationError):
            replace(basics, username="x" * 101)
        link = port_domain.PortfolioLink(
            kind=port_domain.PortfolioLinkKind.GITHUB, url="https://github.com/x"
        )
        assert link.kind is port_domain.PortfolioLinkKind.GITHUB
        assert port_domain.PortfolioLink.from_dict(link.to_dict()) == link
        with pytest.raises(val.DomainValidationError):
            port_domain.PortfolioLink(kind=port_domain.PortfolioLinkKind.GITHUB, url="  ")
        basics2 = replace(basics, avatar_url=" https://x.dev/a.png ", links=(link,))
        assert basics2.avatar_url == "https://x.dev/a.png"
        assert basics2.links == (link,)
        with pytest.raises(val.DomainValidationError):
            replace(
                basics,
                links=tuple(
                    port_domain.PortfolioLink(kind=port_domain.PortfolioLinkKind.OTHER, url="u")
                    for _ in range(21)
                ),
            )

    def test_experience_month_and_ordering(self) -> None:
        entry = port_domain.ExperienceEntry(
            company="Acme",
            role=_localized(en="Dev"),
            location=None,
            start="2020-01",
            end=None,
            bullets=(
                port_domain.ExperienceBullet(text=_localized(en="Did things"), skills=("Python",)),
            ),
        )
        assert entry.end is None
        assert entry.bullets[0].skills == ("Python",)
        for bad_start, bad_end in (("2021-13", None), ("2022-01", "2021-12"), ("bad", None)):
            with pytest.raises(val.DomainValidationError):
                port_domain.ExperienceEntry(
                    company="A",
                    role=_localized(),
                    location=None,
                    start=bad_start,
                    end=bad_end,
                )
        with pytest.raises(val.DomainValidationError):
            port_domain.ExperienceBullet(text=_localized(), skills=("x" * 101,))

    def test_skill_group_and_project(self) -> None:
        group = port_domain.SkillGroup(
            category=port_domain.SkillCategory.FRONTEND, items=("React", "TS")
        )
        assert group.category is port_domain.SkillCategory.FRONTEND
        assert port_domain.SkillGroup.from_dict(group.to_dict()) == group
        with pytest.raises(ValueError, match="not a valid"):
            port_domain.SkillCategory("alchemy")
        with pytest.raises(val.DomainValidationError):
            port_domain.SkillGroup(category=port_domain.SkillCategory.FRONTEND, items=("x" * 101,))

        project = port_domain.ProjectEntry(
            slug="job-tracker",
            title="Job Tracker",
            summary=_localized(en="Tracks jobs"),
            highlights=(_localized(en="Deterministic matching"),),
            repo_url="https://github.com/x/y",
            demo_url=None,
            featured=True,
            technologies=("Python", "FastAPI"),
            topics=("api",),
            category=port_domain.SkillCategory.BACKEND,
            stars=10,
        )
        assert project.featured is True
        assert port_domain.ProjectEntry.from_dict(project.to_dict()) == project
        with pytest.raises(val.DomainValidationError):
            port_domain.ProjectEntry(slug=" ", title="t", summary=_localized())
        with pytest.raises(val.DomainValidationError):
            port_domain.ProjectEntry(slug="s", title="t", summary=_localized(), stars=-1)
        with pytest.raises(val.DomainValidationError):
            port_domain.ProjectEntry(slug="s", title="t", summary=_localized(), topics=("x" * 81,))

    def test_filters_and_content_roundtrip(self) -> None:
        filters = port_domain.PortfolioFilters(
            levels=(job_domain.JobLevel.JUNIOR,),
            areas=(job_domain.JobArea.BACKEND,),
            locations=("Salvador",),
            remote_only=True,
        )
        content = port_domain.PortfolioContent(
            basics=_base_basics(),
            skill_groups=(
                port_domain.SkillGroup(
                    category=port_domain.SkillCategory.BACKEND, items=("Python",)
                ),
            ),
            filters=filters,
        )
        restored = port_domain.PortfolioContent.from_dict(content.to_dict())
        assert restored.basics.full_name == "Cassio Sousa"
        assert restored.filters.levels == (job_domain.JobLevel.JUNIOR,)
        assert restored.filters.remote_only is True
        assert restored.skill_groups[0].items == ("Python",)
        with pytest.raises(val.DomainValidationError):
            port_domain.PortfolioFilters(locations=("x" * 201,))
        empty = port_domain.PortfolioContent(basics=_base_basics())
        assert empty.experience == ()
        assert empty.filters.remote_only is False

    def test_basics_from_dict_roundtrip(self) -> None:
        basics = replace(
            _base_basics(),
            links=(
                port_domain.PortfolioLink(
                    kind=port_domain.PortfolioLinkKind.LINKEDIN, url="https://li/x", label="in"
                ),
            ),
        )
        assert port_domain.PortfolioBasics.from_dict(basics.to_dict()) == basics

    def test_entry_from_dict_roundtrip(self) -> None:
        entry = port_domain.ExperienceEntry(
            company="Acme",
            role=_localized(en="Dev", **{"pt-BR": "Dev"}),
            location=_localized(en="Remote"),
            start="2021-03",
            end="2023-11",
            bullets=(
                port_domain.ExperienceBullet(text=_localized(en="Shipped API"), skills=("Go",)),
            ),
        )
        assert port_domain.ExperienceEntry.from_dict(entry.to_dict()) == entry

    def test_content_from_dict_skips_non_mapping_items(self) -> None:
        data = _base_basics().to_dict()
        doc = {
            "basics": data,
            "experience": [
                "junk",
                {
                    "company": "A",
                    "role": {"en": "r"},
                    "location": None,
                    "start": "2020-01",
                    "end": None,
                    "bullets": [],
                },
            ],
            "skill_groups": "not-a-list",
            "projects": [42],
            "filters": {},
        }
        content = port_domain.PortfolioContent.from_dict(doc)
        assert len(content.experience) == 1
        assert content.skill_groups == ()
        assert content.projects == ()
        assert content.filters.levels == ()
