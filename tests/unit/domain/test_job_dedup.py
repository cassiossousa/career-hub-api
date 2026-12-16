"""Fuzzy cross-source duplicate detection (jobfit-style semantics)."""

from __future__ import annotations

from dataclasses import replace

from job_tracker_api.domain.job_dedup import (
    canonical_opening_key,
    find_duplicate_groups,
    location_bucket,
    normalize_company,
    same_role,
)
from job_tracker_api.domain.job_types import JobSource
from tests.support.fakes.builders import job


class TestNormalizeCompany:
    def test_strips_legal_suffixes_and_punctuation(self) -> None:
        assert normalize_company("Acme Corp., Inc.") == "acme"
        assert normalize_company("  GlOBEX   GmbH ") == "globex"

    def test_empty_stays_empty(self) -> None:
        assert normalize_company("  ") == ""


class TestSameRole:
    def test_word_order_does_not_matter(self) -> None:
        assert same_role("Backend Software Engineer", "Software Engineer Backend")

    def test_synonyms_fold(self) -> None:
        assert same_role("Backend Developer", "Backend Engineer")
        assert same_role("Sr. Engineer", "Senior Engineer")

    def test_gender_markers_ignored(self) -> None:
        assert same_role("Engineer (m/f/d)", "Engineer")

    def test_typo_tolerance_on_long_words(self) -> None:
        assert same_role("Platfrom Engineer", "Platform Engineer")

    def test_different_word_means_different_job(self) -> None:
        assert not same_role("Senior Data Engineer", "Backend Engineer")
        assert not same_role("Engineer", "Senior Engineer")

    def test_short_words_must_match_exactly(self) -> None:
        assert not same_role("AI Engineer", "ML Engineer")


class TestLocationBucket:
    def test_remote_collapses(self) -> None:
        remote = replace(job(1), remote=True, location="Berlin")
        assert location_bucket(remote) == "remote"
        plain = replace(job(2), remote=False, location="Berlin, Germany")
        assert location_bucket(plain) == "berlin germany"


class TestFindDuplicateGroups:
    def test_groups_same_opening_across_sources(self) -> None:
        greenhouse = replace(
            job(1),
            source=JobSource.GREENHOUSE,
            company="Acme Inc.",
            title="Backend Engineer",
            remote=True,
            location="Remote",
        )
        lever = replace(
            job(2),
            source=JobSource.LEVER,
            company="ACME",
            title="Engineer Backend",
            remote=True,
            location="Worldwide",
        )
        other = replace(job(3), company="Globex", title="Backend Engineer", remote=True)
        groups = find_duplicate_groups([other, lever, greenhouse])
        assert len(groups) == 1
        assert groups[0].job_ids == (1, 2)

    def test_different_locations_do_not_merge(self) -> None:
        berlin = replace(job(1), company="Acme", title="Engineer", location="Berlin")
        paris = replace(job(2), company="Acme", title="Engineer", location="Paris")
        assert find_duplicate_groups([berlin, paris]) == ()

    def test_single_job_produces_no_group(self) -> None:
        assert find_duplicate_groups([job(1)]) == ()

    def test_canonical_key_is_deterministic(self) -> None:
        posting = replace(job(1), company="Acme GmbH", title="Dev", remote=True)
        assert canonical_opening_key(posting) == canonical_opening_key(
            replace(posting, company="acme", title="Developer")
        )
