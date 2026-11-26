"""Unit tests for ProfileFactService."""

from __future__ import annotations

import pytest

from job_tracker_api.domain.profile_facts import (
    FactCategory,
    ProfileFactDraft,
    ProfileFactNotFoundError,
)
from job_tracker_api.domain.validation import DomainValidationError
from job_tracker_api.services.profile_facts import ProfileFactService
from tests.support.fakes import FakeProfileFactRepository


def _service() -> tuple[ProfileFactService, FakeProfileFactRepository]:
    repo = FakeProfileFactRepository()
    return ProfileFactService(repo), repo


def _draft(
    key: str = "work_authorization",
    *,
    value: str = "Yes",
    category: FactCategory = FactCategory.WORK_AUTHORIZATION,
) -> ProfileFactDraft:
    return ProfileFactDraft(key=key, category=category, value=value)


class TestUpsertAndGet:
    def test_upsert_creates_then_replaces(self) -> None:
        service, _ = _service()
        created = service.upsert_fact(_draft())
        assert created.key == "work_authorization"
        assert created.value == "Yes"

        updated = service.upsert_fact(_draft(value="No"))
        assert updated.id == created.id
        assert updated.value == "No"
        assert service.get_fact("work_authorization").value == "No"

    def test_get_missing_raises(self) -> None:
        service, _ = _service()
        with pytest.raises(ProfileFactNotFoundError):
            service.get_fact("nope")

    def test_get_normalizes_key_case(self) -> None:
        service, _ = _service()
        service.upsert_fact(_draft())
        assert service.get_fact("Work_Authorization").key == "work_authorization"

    def test_get_rejects_invalid_key(self) -> None:
        service, _ = _service()
        with pytest.raises(DomainValidationError):
            service.get_fact("Bad-Key!")


class TestListAndDelete:
    def test_list_filter_by_category(self) -> None:
        service, _ = _service()
        service.upsert_fact(_draft("work_authorization"))
        service.upsert_fact(_draft("phone", value="+1", category=FactCategory.CONTACT))
        facts, total = service.list_facts(category=FactCategory.CONTACT, limit=50, offset=0)
        assert total == 1
        assert [f.key for f in facts] == ["phone"]

    def test_delete_missing_raises(self) -> None:
        service, _ = _service()
        with pytest.raises(ProfileFactNotFoundError):
            service.delete_fact("missing")

    def test_delete_removes(self) -> None:
        service, _ = _service()
        service.upsert_fact(_draft())
        service.delete_fact("work_authorization")
        assert service.list_facts(category=None, limit=50, offset=0)[1] == 0
