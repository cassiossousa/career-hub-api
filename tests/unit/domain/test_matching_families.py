"""Equivalence families for requirement coverage (matching_families).

Job requirements name technology *families* ("bancos de dados relacionais
(SQL) e não relacionais (NoSQL)", "frameworks Java como Spring"); candidate
evidence names concrete products (PostgreSQL, MongoDB, DynamoDB). Families
let a requirement token count as covered when the candidate evidences any
member — while keeping relational and non-relational databases disjoint, so
MongoDB can never satisfy a relational-SQL requirement.
"""

from __future__ import annotations

from job_tracker_api.domain.job_documents import (
    JobDraft,
    Requirement,
    RequirementClassification,
)
from job_tracker_api.domain.job_types import JobArea, JobLevel, JobSource
from job_tracker_api.domain.matching import MatchAlgorithm, score_match
from job_tracker_api.domain.matching_families import FAMILIES, family_members
from job_tracker_api.domain.matching_text import _canonical_tokens
from job_tracker_api.domain.portfolio import (
    PortfolioBasics,
    PortfolioContent,
    SkillGroup,
)

from .matching_fixtures import BASELINE


def _basics() -> PortfolioBasics:
    return PortfolioBasics(full_name="Cassio", headline="Engineer")


def _candidate_with_skills(*skills: str) -> PortfolioContent:
    return PortfolioContent(
        basics=_basics(),
        skill_groups=(SkillGroup(category="databases", items=skills),),
    )


def _job_with_requirement(text: str) -> JobDraft:
    return JobDraft(
        source=JobSource.MANUAL,
        url="https://example.com/job/1",
        title="Backend Developer",
        company="Acme",
        location="Remote",
        area=JobArea.BACKEND,
        level=JobLevel.SENIOR,
        requirements=(
            Requirement(
                text=text,
                classification=RequirementClassification.UNPROVEN,
                weight=5,
            ),
        ),
    )


def _req_matched(job: JobDraft, candidate: PortfolioContent) -> bool:
    result = score_match(job, candidate, MatchAlgorithm.KEYWORD, BASELINE)
    assert result.requirements, "expected one requirement in result"
    return result.requirements[0].matched


class TestFamilyTable:
    def test_families_are_pairwise_disjoint(self) -> None:
        seen: set[str] = set()
        for family in FAMILIES:
            assert family.isdisjoint(seen), "token claimed by two families"
            seen |= family

    def test_members_are_canonical_single_tokens(self) -> None:
        for family in FAMILIES:
            for member in family:
                assert _canonical_tokens(member) == (
                    member,
                ), f"{member!r} canonicalizes to {_canonical_tokens(member)!r}"

    def test_unknown_token_has_no_family(self) -> None:
        assert family_members("kubernetes") == frozenset()


class TestRelationalDatabaseFamily:
    def test_postgresql_satisfies_sql_requirement(self) -> None:
        job = _job_with_requirement("SQL databases")
        candidate = _candidate_with_skills("PostgreSQL")
        assert _req_matched(job, candidate) is True

    def test_mysql_satisfies_sql_requirement(self) -> None:
        job = _job_with_requirement("SQL databases")
        candidate = _candidate_with_skills("MySQL")
        assert _req_matched(job, candidate) is True


class TestNonRelationalDatabaseFamily:
    def test_mongodb_satisfies_nosql_requirement(self) -> None:
        job = _job_with_requirement("NoSQL databases")
        candidate = _candidate_with_skills("MongoDB")
        assert _req_matched(job, candidate) is True

    def test_dynamodb_satisfies_nosql_requirement(self) -> None:
        job = _job_with_requirement("NoSQL databases")
        candidate = _candidate_with_skills("DynamoDB")
        assert _req_matched(job, candidate) is True


class TestFamilyDisjointness:
    def test_mongodb_does_not_satisfy_sql_requirement(self) -> None:
        job = _job_with_requirement("SQL databases")
        candidate = _candidate_with_skills("MongoDB")
        assert _req_matched(job, candidate) is False

    def test_postgresql_does_not_satisfy_nosql_requirement(self) -> None:
        job = _job_with_requirement("NoSQL databases")
        candidate = _candidate_with_skills("PostgreSQL")
        assert _req_matched(job, candidate) is False
