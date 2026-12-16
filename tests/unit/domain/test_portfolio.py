"""Portfolio domain invariant tests: content types, filters, entity."""

from __future__ import annotations

from dataclasses import replace
from typing import TypedDict, Unpack

import pytest

from job_tracker_api.domain import jobs as job_domain
from job_tracker_api.domain import portfolio as port_domain
from job_tracker_api.domain import validation as val

from .portfolio_fixtures import _base_basics, _experience_dict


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
        assert restored.basics.full_name == "Ada Lovelace"
        assert restored.summary == "Builds APIs"
        assert restored.skill_groups[0].items == ("Python",)
        empty = port_domain.PortfolioContent(basics=_base_basics())
        assert empty.experience == ()
        assert empty.summary == ""

    def test_content_summary_skills_roundtrip_and_bounds(self) -> None:
        content = port_domain.PortfolioContent(
            basics=_base_basics(),
            summary_skills=(" React ", "TypeScript"),
        )
        restored = port_domain.PortfolioContent.from_dict(content.to_dict())
        assert restored.summary_skills == ("React", "TypeScript")
        legacy = port_domain.PortfolioContent.from_dict({"basics": _base_basics().to_dict()})
        assert legacy.summary_skills == ()
        with pytest.raises(val.DomainValidationError):
            port_domain.PortfolioContent(
                basics=_base_basics(), summary_skills=("x" * (port_domain.ITEM_MAX_LENGTH + 1),)
            )
        with pytest.raises(val.DomainValidationError):
            port_domain.PortfolioContent(
                basics=_base_basics(),
                summary_skills=tuple(
                    f"skill-{index}" for index in range(port_domain.MAX_ITEMS_PER_GROUP + 1)
                ),
            )

    def test_content_summary_is_optional_and_bounded(self) -> None:
        legacy = port_domain.PortfolioContent.from_dict({"basics": _base_basics().to_dict()})
        blanked = port_domain.PortfolioContent(basics=_base_basics(), summary="   ")
        assert legacy.summary == blanked.summary == ""
        with pytest.raises(val.DomainValidationError):
            port_domain.PortfolioContent(basics=_base_basics(), summary="x" * 2001)

    def test_basics_optional_fields(self) -> None:
        minimal = port_domain.PortfolioBasics(full_name="Ada")
        assert minimal.headline is None
        assert minimal.subtitle is None
        assert minimal.location is None
        assert minimal.pronouns is None
        data = minimal.to_dict()
        del data["headline"], data["subtitle"], data["location"], data["pronouns"]
        assert port_domain.PortfolioBasics.from_dict(data) == minimal
        blanked = replace(minimal, headline="  ", subtitle="", location=None, pronouns="  ")
        assert blanked.headline is None
        assert blanked.subtitle is None
        assert blanked.pronouns is None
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


class _ExpKwargs(TypedDict, total=False):
    company: str
    role: str
    location: str | None
    start: str
    end: str | None
    present: bool
    bullets: tuple[port_domain.ExperienceBullet, ...]


def _exp(**kw: Unpack[_ExpKwargs]) -> port_domain.ExperienceEntry:
    return port_domain.ExperienceEntry(
        company=kw.get("company", "Acme"),
        role=kw.get("role", "Dev"),
        location=kw.get("location"),
        start=kw.get("start", "2020-01"),
        end=kw.get("end"),
        present=kw.get("present", False),
        bullets=kw.get("bullets", ()),
    )


class TestExperienceFieldMessages:
    def test_bullet_field_names_in_errors(self) -> None:
        with pytest.raises(
            val.DomainValidationError, match=r"^bullet text must be at most 2000 characters$"
        ):
            port_domain.ExperienceBullet(text="x" * 2001)
        with pytest.raises(
            val.DomainValidationError, match=r"^skill must be at most 100 characters$"
        ):
            port_domain.ExperienceBullet(text="ok", skills=("x" * 101,))

    def test_entry_month_field_names_in_errors(self) -> None:
        with pytest.raises(val.DomainValidationError, match=r"^start must be YYYY-MM$"):
            _exp(start="bad")
        with pytest.raises(val.DomainValidationError, match=r"^end must be YYYY-MM$"):
            _exp(start="2020-01", end="bad")

    def test_entry_ordering_and_present_messages(self) -> None:
        with pytest.raises(val.DomainValidationError, match=r"^start must not be after end$"):
            _exp(start="2022-01", end="2021-12")
        with pytest.raises(
            val.DomainValidationError,
            match=r"^present must be false when end is set$",
        ):
            _exp(start="2019-01", end="2021-02", present=True)

    def test_entry_bullets_bound_message_and_limit(self) -> None:
        bullets = tuple(
            port_domain.ExperienceBullet(text=f"b{i}")
            for i in range(port_domain.MAX_BULLETS_PER_ENTRY + 1)
        )
        with pytest.raises(
            val.DomainValidationError,
            match=rf"^bullets must have at most {port_domain.MAX_BULLETS_PER_ENTRY} items$",
        ):
            _exp(bullets=bullets)
        at_limit = tuple(
            port_domain.ExperienceBullet(text=f"b{i}")
            for i in range(port_domain.MAX_BULLETS_PER_ENTRY)
        )
        assert len(_exp(bullets=at_limit).bullets) == port_domain.MAX_BULLETS_PER_ENTRY

    def test_entry_text_field_messages(self) -> None:
        with pytest.raises(
            val.DomainValidationError, match=r"^company must be at most 200 characters$"
        ):
            _exp(company="x" * 201)
        with pytest.raises(
            val.DomainValidationError, match=r"^role must be at most 2000 characters$"
        ):
            _exp(role="x" * 2001)
        with pytest.raises(
            val.DomainValidationError, match=r"^location must be at most 2000 characters$"
        ):
            _exp(location="x" * 2001)

    def test_entry_same_month_start_end_allowed(self) -> None:
        entry = _exp(start="2020-01", end="2020-01")
        assert entry.start == entry.end == "2020-01"

    def test_entry_from_dict_location_non_str_becomes_none(self) -> None:
        entry = port_domain.ExperienceEntry.from_dict(
            {
                "company": "Acme",
                "role": "Dev",
                "location": 123,
                "start": "2020-01",
                "end": None,
                "bullets": [],
            }
        )
        assert entry.location is None


class TestContentFieldMessages:
    def test_link_field_messages(self) -> None:
        with pytest.raises(
            val.DomainValidationError, match=r"^link url must be at most 2000 characters$"
        ):
            port_domain.PortfolioLink(kind=port_domain.PortfolioLinkKind.GITHUB, url="x" * 2001)
        with pytest.raises(
            val.DomainValidationError, match=r"^link label must be at most 100 characters$"
        ):
            port_domain.PortfolioLink(
                kind=port_domain.PortfolioLinkKind.GITHUB, url="https://x", label="x" * 101
            )

    def test_basics_field_messages(self) -> None:
        with pytest.raises(
            val.DomainValidationError, match=r"^full_name must be at most 200 characters$"
        ):
            port_domain.PortfolioBasics(full_name="x" * 201)
        with pytest.raises(
            val.DomainValidationError, match=r"^headline must be at most 2000 characters$"
        ):
            port_domain.PortfolioBasics(full_name="Ada", headline="x" * 2001)
        with pytest.raises(
            val.DomainValidationError, match=r"^subtitle must be at most 2000 characters$"
        ):
            port_domain.PortfolioBasics(full_name="Ada", subtitle="x" * 2001)
        with pytest.raises(
            val.DomainValidationError, match=r"^location must be at most 2000 characters$"
        ):
            port_domain.PortfolioBasics(full_name="Ada", location="x" * 2001)
        with pytest.raises(
            val.DomainValidationError, match=r"^pronouns must be at most 2000 characters$"
        ):
            port_domain.PortfolioBasics(full_name="Ada", pronouns="x" * 2001)

    def test_basics_pronouns_roundtrip(self) -> None:
        basics = port_domain.PortfolioBasics(full_name="Ada", pronouns="she/her")
        assert port_domain.PortfolioBasics.from_dict(basics.to_dict()).pronouns == "she/her"

    def test_basics_links_bound_message(self) -> None:
        links = tuple(
            port_domain.PortfolioLink(kind=port_domain.PortfolioLinkKind.OTHER, url="u")
            for _ in range(port_domain.MAX_LINKS + 1)
        )
        with pytest.raises(
            val.DomainValidationError,
            match=rf"^links must have at most {port_domain.MAX_LINKS} items$",
        ):
            port_domain.PortfolioBasics(full_name="Ada", links=links)

    def test_skill_group_messages(self) -> None:
        with pytest.raises(
            val.DomainValidationError, match=r"^skill must be at most 100 characters$"
        ):
            port_domain.SkillGroup(category="frontend", items=("x" * 101,))
        with pytest.raises(
            val.DomainValidationError,
            match=rf"^items must have at most {port_domain.MAX_ITEMS_PER_GROUP} per group$",
        ):
            port_domain.SkillGroup(
                category="frontend",
                items=tuple(f"s{i}" for i in range(port_domain.MAX_ITEMS_PER_GROUP + 1)),
            )
