"""Service tests for application export."""

from __future__ import annotations

from job_tracker_api.domain.applications import (
    Application,
    ApplicationDraft,
    ApplicationFilter,
    ApplicationFollowUpFilter,
    ApplicationStatus,
)
from job_tracker_api.domain.export import EXPORT_MAX_ROWS
from job_tracker_api.domain.validation import JobId, PortfolioId
from job_tracker_api.services.export import ExportService
from tests.support.fakes import (
    FakeApplicationRepository,
    FakeJobRepository,
    job,
)


def _service() -> tuple[ExportService, FakeApplicationRepository, FakeJobRepository]:
    apps = FakeApplicationRepository()
    jobs = FakeJobRepository([job(1)])
    return ExportService(apps, jobs), apps, jobs


def _add_application(
    apps: FakeApplicationRepository,
    *,
    job_id: int = 1,
    status: ApplicationStatus | None = None,
) -> None:
    draft = ApplicationDraft(job_id=JobId(job_id), status=status or ApplicationStatus.SAVED)
    apps.add(draft, PortfolioId(1))


def test_export_joins_application_with_job() -> None:
    service, apps, _ = _service()
    _add_application(apps)
    result = service.export_applications(filters=ApplicationFilter())
    assert result.truncated is False
    assert len(result.rows) == 1
    row = result.rows[0]
    assert row.job_id == 1
    assert row.title == "Job 1"
    assert row.company == "Acme"
    assert row.source == "manual"
    assert row.status == "saved"


def test_export_applies_filters() -> None:
    apps = FakeApplicationRepository()
    jobs = FakeJobRepository([job(1), job(2)])
    _add_application(apps, job_id=1, status=ApplicationStatus.SAVED)
    _add_application(apps, job_id=2, status=ApplicationStatus.APPLIED)
    service = ExportService(apps, jobs)
    result = service.export_applications(
        filters=ApplicationFilter(status=ApplicationStatus.APPLIED)
    )
    assert len(result.rows) == 1
    assert result.rows[0].status == "applied"


def test_export_missing_job_yields_empty_job_fields() -> None:
    service, apps, _ = _service()
    apps.add(ApplicationDraft(job_id=JobId(999)), PortfolioId(1))
    result = service.export_applications(filters=ApplicationFilter())
    row = result.rows[0]
    assert row.job_id == 999
    assert row.title == ""
    assert row.url == ""


class _OvercountingApplicationRepository(FakeApplicationRepository):
    """Reports a total larger than the rows it returns (cap hit)."""

    def list_by(
        self,
        *,
        status: ApplicationStatus | None,
        job_id: JobId | None,
        tag: str | None,
        follow_up: ApplicationFollowUpFilter | None,
        limit: int,
        offset: int,
    ) -> tuple[list[Application], int]:
        rows, _ = super().list_by(
            status=status,
            job_id=job_id,
            tag=tag,
            follow_up=follow_up,
            limit=limit,
            offset=offset,
        )
        return rows, EXPORT_MAX_ROWS + 1


def test_export_truncated_when_total_exceeds_rows() -> None:
    apps = _OvercountingApplicationRepository()
    apps.add(ApplicationDraft(job_id=JobId(1)), PortfolioId(1))
    service = ExportService(apps, FakeJobRepository([job(1)]))
    result = service.export_applications(filters=ApplicationFilter())
    assert result.truncated is True
    assert len(result.rows) == 1
