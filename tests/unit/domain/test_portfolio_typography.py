"""Unit tests for the banned-typography write-path guard."""

from __future__ import annotations

import re
from dataclasses import replace

import pytest

from job_tracker_api.domain.portfolio import ExperienceBullet, ExperienceEntry
from job_tracker_api.domain.portfolio_typography import assert_no_banned_typography
from job_tracker_api.domain.validation import DomainValidationError
from tests.support.fakes.builders import portfolio_content


class TestAssertNoBannedTypography:
    def test_clean_content_passes(self) -> None:
        assert_no_banned_typography(portfolio_content())

    @pytest.mark.parametrize(
        ("text", "code"),
        [
            ("Senior \u2014 engineer", "U+2014"),
            ("wait\u2026 what", "U+2026"),
            ("say \u201chello\u201d", "U+201C"),
            ("it\u2019s fine", "U+2019"),
        ],
    )
    def test_banned_codepoints_rejected_with_code(self, text: str, code: str) -> None:
        bad = replace(portfolio_content(), summary=text)
        with pytest.raises(DomainValidationError, match=re.escape(code)):
            assert_no_banned_typography(bad)

    def test_ascii_equivalents_and_accents_pass(self) -> None:
        good = replace(
            portfolio_content(),
            summary='Engenheiro - saida rapida... "aspas" e acentuacao',
        )
        assert_no_banned_typography(good)

    def test_nested_bullet_reports_trail(self) -> None:
        bullet = ExperienceBullet(text="shipped \u2014 fast")
        entry = ExperienceEntry(
            company="Acme",
            role="Dev",
            location=None,
            start="2021-03",
            end=None,
            present=False,
            bullets=(bullet,),
        )
        bad = replace(portfolio_content(), experience=(entry,))
        with pytest.raises(DomainValidationError, match="experience"):
            assert_no_banned_typography(bad)
