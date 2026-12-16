"""Unit tests for contact domain validation."""

from __future__ import annotations

import pytest

from job_tracker_api.domain.contacts import (
    ContactDraft,
    ContactPatch,
)
from job_tracker_api.domain.validation import DomainValidationError


class TestContactDraft:
    def test_normalizes_name_and_fields(self) -> None:
        draft = ContactDraft(
            name="  Jane Doe  ",
            email=" jane@acme.com ",
            linkedin_url="https://linkedin.com/in/jane",
        )
        assert draft.name == "Jane Doe"
        assert draft.email == "jane@acme.com"
        assert draft.linkedin_url == "https://linkedin.com/in/jane"

    def test_rejects_empty_name(self) -> None:
        with pytest.raises(DomainValidationError):
            ContactDraft(name="")

    def test_rejects_invalid_email(self) -> None:
        with pytest.raises(DomainValidationError):
            ContactDraft(name="Jane", email="not-an-email")

    def test_rejects_non_http_url(self) -> None:
        with pytest.raises(DomainValidationError):
            ContactDraft(name="Jane", linkedin_url="ftp://example.com")

    def test_rejects_scheme_less_url(self) -> None:
        with pytest.raises(DomainValidationError):
            ContactDraft(name="Jane", linkedin_url="linkedin.com/in/jane")

    def test_notes_length_enforced(self) -> None:
        with pytest.raises(DomainValidationError):
            ContactDraft(name="Jane", notes="x" * 2001)


class TestContactPatch:
    def test_clear_flag_conflicts_with_value(self) -> None:
        with pytest.raises(DomainValidationError):
            ContactPatch(clear_email=True, email="a@b.com")

    def test_clear_flag_alone_is_valid(self) -> None:
        patch = ContactPatch(clear_phone=True)
        assert patch.clear_phone is True
        assert patch.phone is None
