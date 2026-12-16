"""Resume document schema versioning: reads self-migrate, writes stamp."""

from __future__ import annotations

import pytest

from job_tracker_api.domain.resume_schema import (
    LEGACY_SCHEMA_VERSION,
    RESUME_SCHEMA_VERSION,
    migrate_resume_document,
    schema_version_of,
)
from job_tracker_api.domain.resumes import ResumeContent
from job_tracker_api.domain.validation import DomainValidationError
from tests.support.fakes.builders import portfolio_basics


def _document() -> dict[str, object]:
    return ResumeContent(locale="en", summary="Sum", basics=portfolio_basics()).to_dict()


class TestSchemaVersionOf:
    def test_missing_key_is_legacy(self) -> None:
        assert schema_version_of({}) == LEGACY_SCHEMA_VERSION

    def test_reads_declared_version(self) -> None:
        assert schema_version_of({"schema_version": 1}) == 1

    @pytest.mark.parametrize("raw", [True, "x", -1, 1.5])
    def test_rejects_non_integer_or_negative(self, raw: object) -> None:
        with pytest.raises(DomainValidationError):
            schema_version_of({"schema_version": raw})


class TestMigrateResumeDocument:
    def test_stamps_legacy_document(self) -> None:
        data = _document()
        data.pop("schema_version")
        migrated = migrate_resume_document(data)
        assert migrated["schema_version"] == RESUME_SCHEMA_VERSION
        assert "schema_version" not in data  # input untouched

    def test_current_document_passes_through(self) -> None:
        data = _document()
        assert migrate_resume_document(data) == data

    def test_newer_version_fails_closed(self) -> None:
        data = {**_document(), "schema_version": RESUME_SCHEMA_VERSION + 1}
        with pytest.raises(DomainValidationError, match="newer than"):
            migrate_resume_document(data)


class TestResumeContentSchemaVersion:
    def test_from_dict_migrates_legacy_payload(self) -> None:
        data = _document()
        data.pop("schema_version")
        content = ResumeContent.from_dict(data)
        assert content.schema_version == RESUME_SCHEMA_VERSION
        assert content.to_dict()["schema_version"] == RESUME_SCHEMA_VERSION

    def test_to_dict_carries_version(self) -> None:
        assert _document()["schema_version"] == RESUME_SCHEMA_VERSION
