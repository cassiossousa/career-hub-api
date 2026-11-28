"""Portfolio domain invariant tests: content types, filters, entity."""

from __future__ import annotations

from dataclasses import replace
from datetime import UTC, datetime

import pytest

from job_tracker_api.domain import jobs as job_domain
from job_tracker_api.domain import portfolio as port_domain
from job_tracker_api.domain import validation as val


def _base_basics() -> port_domain.PortfolioBasics:
    return port_domain.PortfolioBasics(
        full_name="Cassio Sousa",
        headline="Backend Engineer",
        subtitle="Open to work",
        location="Salvador, BR",
    )


def _experience_dict(**overrides: object) -> dict[str, object]:
    base: dict[str, object] = {
        "company": "Acme",
        "role": "Dev",
        "location": None,
        "start": "2021-03",
        "end": None,
        "bullets": [],
    }
    base.update(overrides)
    return base


class TestPortfolioDomain:
    def test_basics_validation(self) -> None:
        basics = _base_basics()
        assert basics.links == ()
        with pytest.raises(val.DomainValidationError):
            replace(basics, full_name="  ")
        link = port_domain.PortfolioLink(
            kind=port_domain.PortfolioLinkKind.GITHUB, url="https://github.com/x"
        )
        assert link.kind is port_domain.PortfolioLinkKind.GITHUB
        assert port_domain.PortfolioLink.from_dict(link.to_dict()) == link
        with pytest.raises(val.DomainValidationError):
            port_domain.PortfolioLink(kind=port_domain.PortfolioLinkKind.GITHUB, url="  ")
        basics2 = replace(basics, links=(link,))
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
            role="Dev",
            location=None,
            start="2020-01",
            end=None,
            bullets=(port_domain.ExperienceBullet(text="Did things", skills=("Python",)),),
        )
        assert entry.end is None
        assert entry.bullets[0].skills == ("Python",)
        for bad_start, bad_end in (("2021-13", None), ("2022-01", "2021-12"), ("bad", None)):
            with pytest.raises(val.DomainValidationError):
                port_domain.ExperienceEntry(
                    company="A",
                    role="Dev",
                    location=None,
                    start=bad_start,
                    end=bad_end,
                )
        with pytest.raises(val.DomainValidationError):
            port_domain.ExperienceBullet(text="x", skills=("x" * 101,))

    def test_experience_present_flag(self) -> None:
        ongoing = port_domain.ExperienceEntry(
            company="Acme",
            role="Dev",
            location=None,
            start="2021-03",
            end=None,
            present=True,
        )
        assert port_domain.ExperienceEntry.from_dict(ongoing.to_dict()) == ongoing
        finished = port_domain.ExperienceEntry(
            company="Acme",
            role="Dev",
            location=None,
            start="2019-01",
            end="2021-02",
        )
        assert port_domain.ExperienceEntry.from_dict(finished.to_dict()) == finished
        with pytest.raises(val.DomainValidationError):
            port_domain.ExperienceEntry(
                company="Acme",
                role="Dev",
                location=None,
                start="2019-01",
                end="2021-02",
                present=True,
            )

    def test_experience_present_inferred_for_legacy_documents(self) -> None:
        # Documents written before the flag existed carry no ``present`` key;
        # ``end: null`` meant "ongoing" and must keep rendering as such.
        ongoing = port_domain.ExperienceEntry.from_dict(_experience_dict())
        assert ongoing.present is True
        finished = port_domain.ExperienceEntry.from_dict(
            _experience_dict(start="2019-01", end="2021-02")
        )
        assert finished.present is False
        explicit_unset = port_domain.ExperienceEntry.from_dict(_experience_dict(present=False))
        assert explicit_unset.present is False

    def test_skill_group_and_project(self) -> None:
        group = port_domain.SkillGroup(category=" Frontend ", items=("React", "TS"))
        assert group.category == "frontend"
        assert port_domain.SkillGroup.from_dict(group.to_dict()) == group
        with pytest.raises(val.DomainValidationError, match="category must match"):
            port_domain.SkillGroup(category="Not A Group", items=())
        with pytest.raises(val.DomainValidationError):
            port_domain.SkillGroup(category="frontend", items=("x" * 101,))

        project = port_domain.ProjectEntry(
            slug="job-tracker",
            title="Job Tracker",
            summary="Tracks jobs",
            highlights=("Deterministic matching",),
            repo_url="https://github.com/x/y",
            demo_url=None,
            featured=True,
            technologies=("Python", "FastAPI"),
            topics=("api",),
            category="backend",
            stars=10,
        )
        assert project.featured is True
        assert port_domain.ProjectEntry.from_dict(project.to_dict()) == project
        with pytest.raises(val.DomainValidationError):
            port_domain.ProjectEntry(slug=" ", title="t", summary="s")
        with pytest.raises(val.DomainValidationError):
            port_domain.ProjectEntry(slug="s", title="t", summary="s", stars=-1)
        with pytest.raises(val.DomainValidationError):
            port_domain.ProjectEntry(slug="s", title="t", summary="s", topics=("x" * 81,))

    def test_filters_and_content_roundtrip(self) -> None:
        filters = port_domain.PortfolioFilters(
            levels=(job_domain.JobLevel.JUNIOR,),
            areas=(job_domain.JobArea.BACKEND,),
            locations=("Salvador",),
            remote_only=True,
        )
        assert filters.levels == (job_domain.JobLevel.JUNIOR,)
        assert filters.remote_only is True
        with pytest.raises(val.DomainValidationError):
            port_domain.PortfolioFilters(locations=("x" * 201,))

        content = port_domain.PortfolioContent(
            basics=_base_basics(),
            summary="  Builds APIs  ",
            skill_groups=(port_domain.SkillGroup(category="backend", items=("Python",)),),
        )
        restored = port_domain.PortfolioContent.from_dict(content.to_dict())
        assert restored.basics.full_name == "Cassio Sousa"
        assert restored.summary == "Builds APIs"
        assert restored.skill_groups[0].items == ("Python",)
        empty = port_domain.PortfolioContent(basics=_base_basics())
        assert empty.experience == ()
        assert empty.summary == ""

    def test_content_summary_is_optional_and_bounded(self) -> None:
        legacy = port_domain.PortfolioContent.from_dict({"basics": _base_basics().to_dict()})
        blanked = port_domain.PortfolioContent(basics=_base_basics(), summary="   ")
        assert legacy.summary == blanked.summary == ""
        with pytest.raises(val.DomainValidationError):
            port_domain.PortfolioContent(basics=_base_basics(), summary="x" * 2001)

    def test_portfolio_entity_validates_documents(self) -> None:
        content = port_domain.PortfolioContent(basics=_base_basics())
        portfolio = port_domain.Portfolio(
            id=val.PortfolioId(1),
            filters=port_domain.PortfolioFilters(),
            documents={"en": content, "pt-BR": content},
            created_at=datetime(2025, 1, 1, tzinfo=UTC),
            updated_at=datetime(2025, 1, 1, tzinfo=UTC),
        )
        assert set(portfolio.documents) == {"en", "pt-BR"}
        with pytest.raises(val.DomainValidationError):
            port_domain.Portfolio(
                id=val.PortfolioId(1),
                filters=port_domain.PortfolioFilters(),
                documents={},
                created_at=datetime(2025, 1, 1, tzinfo=UTC),
                updated_at=datetime(2025, 1, 1, tzinfo=UTC),
            )
        with pytest.raises(val.DomainValidationError):
            port_domain.Portfolio(
                id=val.PortfolioId(1),
                filters=port_domain.PortfolioFilters(),
                documents={"EN": content},
                created_at=datetime(2025, 1, 1, tzinfo=UTC),
                updated_at=datetime(2025, 1, 1, tzinfo=UTC),
            )
        docs = port_domain.documents_from({"en": content.to_dict(), "pt-BR": content.to_dict()})
        assert set(docs) == {"en", "pt-BR"}
        assert docs["en"].basics.full_name == "Cassio Sousa"

    def test_basics_optional_fields(self) -> None:
        minimal = port_domain.PortfolioBasics(full_name="Cassio")
        assert minimal.headline is None
        assert minimal.subtitle is None
        assert minimal.location is None
        data = minimal.to_dict()
        del data["headline"], data["subtitle"], data["location"]
        assert port_domain.PortfolioBasics.from_dict(data) == minimal
        blanked = replace(minimal, headline="  ", subtitle="", location=None)
        assert blanked.headline is None
        assert blanked.subtitle is None
        with pytest.raises(val.DomainValidationError):
            replace(minimal, headline="x" * 2001)
        with pytest.raises(val.DomainValidationError):
            port_domain.PortfolioBasics(full_name=" ")
        with pytest.raises(val.DomainValidationError):
            port_domain.PortfolioBasics(full_name="x" * 201)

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
            role="Dev",
            location="Remote",
            start="2021-03",
            end="2023-11",
            bullets=(port_domain.ExperienceBullet(text="Shipped API", skills=("Go",)),),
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
                    "role": "r",
                    "location": None,
                    "start": "2020-01",
                    "end": None,
                    "bullets": [],
                },
            ],
            "skill_groups": "not-a-list",
            "projects": [42],
        }
        content = port_domain.PortfolioContent.from_dict(doc)
        assert len(content.experience) == 1
        assert content.skill_groups == ()
        assert content.projects == ()

    def test_languages_roundtrip_and_bound(self) -> None:
        language = port_domain.PortfolioLanguage(
            language=port_domain.LanguageName.ENGLISH,
            proficiency="c1",
            labels={"pt-BR": port_domain.LanguageLabels(name="Inglês", proficiency="Avançado")},
        )
        content = port_domain.PortfolioContent(basics=_base_basics(), languages=(language,))
        restored = port_domain.PortfolioContent.from_dict(content.to_dict())
        assert restored.languages == (language,)
        assert restored.languages[0].display_name("pt-BR") == "Inglês"
        with pytest.raises(val.DomainValidationError):
            port_domain.PortfolioContent(
                basics=_base_basics(),
                languages=tuple(
                    port_domain.PortfolioLanguage(
                        language=port_domain.LanguageName.ENGLISH,
                        proficiency="a1",
                    )
                    for _ in range(port_domain.MAX_PORTFOLIO_LANGUAGES + 1)
                ),
            )
