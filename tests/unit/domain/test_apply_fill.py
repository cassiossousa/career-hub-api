"""Unit tests for browser-extension fill report value objects."""

from __future__ import annotations

import pytest

from job_tracker_api.domain.apply_fill import (
    FILL_BLOCKER_MAX_LENGTH,
    FILL_FIELD_REASON_MAX_LENGTH,
    FILL_MAX_PAGES,
    FILL_REPORT_MAX_FIELDS,
    FILL_URL_MAX_LENGTH,
    FillFieldReport,
    FillReport,
)
from job_tracker_api.domain.validation import DomainValidationError


def _field(key: str = "email", label: str = "Email") -> FillFieldReport:
    return FillFieldReport(key=key, label=label)


class TestFillFieldReport:
    def test_reason_is_cleaned(self) -> None:
        report = FillFieldReport(key="q", label="Q", reason="  unknown  ")
        assert report.reason == "unknown"
        assert FillFieldReport(key="q", label="Q", reason="   ").reason is None

    def test_reason_length_boundary(self) -> None:
        assert (
            FillFieldReport(key="q", label="Q", reason="x" * FILL_FIELD_REASON_MAX_LENGTH).reason
            == "x" * FILL_FIELD_REASON_MAX_LENGTH
        )
        with pytest.raises(
            DomainValidationError, match=r"^missed reason must be at most 300 characters$"
        ):
            FillFieldReport(key="q", label="Q", reason="x" * (FILL_FIELD_REASON_MAX_LENGTH + 1))

    def test_to_json_omits_missing_reason(self) -> None:
        assert _field().to_json() == {"key": "email", "label": "Email"}
        assert FillFieldReport(key="q", label="Q", reason="r").to_json() == {
            "key": "q",
            "label": "Q",
            "reason": "r",
        }


class TestFillReport:
    def test_field_count_boundary(self) -> None:
        filled = tuple(_field(key=f"f{i}") for i in range(FILL_REPORT_MAX_FIELDS))
        assert len(FillReport(filled=filled).filled) == FILL_REPORT_MAX_FIELDS
        with pytest.raises(
            DomainValidationError,
            match=rf"^fill report must cover at most {FILL_REPORT_MAX_FIELDS} fields$",
        ):
            FillReport(filled=filled, missed=(_field(key="extra"),))

    def test_page_count_bounds(self) -> None:
        assert FillReport(page_count=0).page_count == 0
        assert FillReport(page_count=FILL_MAX_PAGES).page_count == FILL_MAX_PAGES
        for bad in (-1, FILL_MAX_PAGES + 1, True):
            with pytest.raises(
                DomainValidationError,
                match=rf"^page_count must be between 0 and {FILL_MAX_PAGES}$",
            ):
                FillReport(page_count=bad)

    def test_blocker_and_url_bounds(self) -> None:
        assert FillReport(blocker="x" * FILL_BLOCKER_MAX_LENGTH).blocker == "x" * (
            FILL_BLOCKER_MAX_LENGTH
        )
        with pytest.raises(
            DomainValidationError, match=r"^blocker must be at most 500 characters$"
        ):
            FillReport(blocker="x" * (FILL_BLOCKER_MAX_LENGTH + 1))
        assert FillReport(current_url="https://example.com/apply").current_url == (
            "https://example.com/apply"
        )
        with pytest.raises(
            DomainValidationError, match=r"^current_url must be at most 2000 characters$"
        ):
            FillReport(current_url="x" * (FILL_URL_MAX_LENGTH + 1))

    def test_to_json_golden(self) -> None:
        report = FillReport(
            filled=(_field(),),
            missed=(FillFieldReport(key="q9", label="Referral", reason="unknown"),),
            done=True,
            blocker=None,
            page_count=2,
            current_url=None,
        )
        assert report.to_json() == {
            "filled": [{"key": "email", "label": "Email"}],
            "missed": [{"key": "q9", "label": "Referral", "reason": "unknown"}],
            "done": True,
            "blocker": None,
            "pageCount": 2,
            "currentUrl": None,
        }
