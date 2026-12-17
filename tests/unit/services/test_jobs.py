"""JobService tests with in-memory fake repositories (state assertions)."""

from __future__ import annotations

from dataclasses import replace

import pytest

from job_tracker_api.domain.applications import ApplicationDraft, ApplicationStatus
from job_tracker_api.domain.job_notes import JobNoteNotFoundError
from job_tracker_api.domain.jobs import (
    JobArea,
    JobFilter,
    JobLevel,
    JobPatch,
    JobSource,
)
from job_tracker_api.domain.portfolio import PortfolioFilters
from job_tracker_api.domain.validation import (
    DomainValidationError,
    DuplicateJobError,
    JobId,
    JobNoteId,
    JobNotFoundError,
    PortfolioId,
)
from job_tracker_api.services.jobs import MAX_DUPLICATE_SCAN, JobService
from tests.support.fakes import (
    FakeApplicationRepository,
    FakeJobNoteRepository,
    FakeJobRepository,
    FakePortfolioRepository,
    job,
    job_draft,
    portfolio,
)


class TestJobService:
    def test_list_jobs_without_preset(self) -> None:
        repo = FakeJobRepository([job(1), job(2)])
        service = JobService(
            repo, FakePortfolioRepository(), FakeApplicationRepository(), FakeJobNoteRepository()
        )
        jobs, total = service.list_jobs(filters=JobFilter(), limit=50, offset=0)
        assert total == 2
        assert len(jobs) == 2

    def test_preset_profile_merges_portfolio_filters(self) -> None:
        portfolio_filters = portfolio(
            PortfolioFilters(
                levels=(JobLevel.SENIOR,),
                areas=(JobArea.FRONTEND,),
                locations=("Salvador",),
                remote_only=True,
            )
        )
        repo = FakeJobRepository([job(1)])
        service = JobService(
            repo,
            FakePortfolioRepository(portfolio_filters),
            FakeApplicationRepository(),
            FakeJobNoteRepository(),
        )
        service.list_jobs(filters=JobFilter(), limit=50, offset=0, preset="profile")
        merged = repo.list_calls[0]
        assert merged.levels == (JobLevel.SENIOR,)
        assert merged.areas == (JobArea.FRONTEND,)
        assert merged.locations == ("Salvador",)
        assert merged.remote_only is True

    def test_preset_does_not_override_explicit_params(self) -> None:
        portfolio_filters = portfolio(PortfolioFilters(levels=(JobLevel.SENIOR,)))
        repo = FakeJobRepository([job(1)])
        service = JobService(
            repo,
            FakePortfolioRepository(portfolio_filters),
            FakeApplicationRepository(),
            FakeJobNoteRepository(),
        )
        service.list_jobs(
            filters=JobFilter(level=JobLevel.JUNIOR),
            limit=50,
            offset=0,
            preset="profile",
        )
        assert repo.list_calls[0].level is JobLevel.JUNIOR
        assert repo.list_calls[0].levels == ()

    def test_preset_without_portfolio_is_noop(self) -> None:
        repo = FakeJobRepository([job(1)])
        service = JobService(
            repo,
            FakePortfolioRepository(None),
            FakeApplicationRepository(),
            FakeJobNoteRepository(),
        )
        jobs, _ = service.list_jobs(filters=JobFilter(), limit=50, offset=0, preset="profile")
        assert len(jobs) == 1

    def test_preset_unknown_value_ignored(self) -> None:
        repo = FakeJobRepository([job(1)])
        service = JobService(
            repo,
            FakePortfolioRepository(portfolio()),
            FakeApplicationRepository(),
            FakeJobNoteRepository(),
        )
        jobs, _ = service.list_jobs(filters=JobFilter(), limit=50, offset=0, preset="other")
        assert len(jobs) == 1
        assert repo.list_calls[0].levels == ()

    def test_get_job(self) -> None:
        repo = FakeJobRepository([job(1)])
        service = JobService(
            repo, FakePortfolioRepository(), FakeApplicationRepository(), FakeJobNoteRepository()
        )
        assert service.get_job(JobId(1)).id == JobId(1)
        with pytest.raises(JobNotFoundError):
            service.get_job(JobId(999))

    def test_create_job_dedup_conflict(self) -> None:
        repo = FakeJobRepository([replace(job(1), url="https://example.com/dup")])
        service = JobService(
            repo, FakePortfolioRepository(), FakeApplicationRepository(), FakeJobNoteRepository()
        )
        with pytest.raises(DuplicateJobError):
            service.create_job(replace(job_draft(), url="https://example.com/dup"))

    def test_create_job_dedup_by_source_external_id(self) -> None:
        repo = FakeJobRepository(
            [replace(job(1), source=JobSource.GUPY, external_id="g1", url="https://a")]
        )
        service = JobService(
            repo, FakePortfolioRepository(), FakeApplicationRepository(), FakeJobNoteRepository()
        )
        with pytest.raises(DuplicateJobError):
            service.create_job(
                replace(
                    job_draft(), source=JobSource.GUPY, external_id="g1", url="https://different"
                )
            )
        created = service.create_job(
            replace(job_draft(), source=JobSource.SOLIDES, external_id="g1", url="https://b")
        )
        assert created.url == "https://b"

    def test_update_job(self) -> None:
        repo = FakeJobRepository([job(1)])
        service = JobService(
            repo, FakePortfolioRepository(), FakeApplicationRepository(), FakeJobNoteRepository()
        )
        updated = service.update_job(JobId(1), JobPatch(title="Renamed"))
        assert updated.title == "Renamed"
        with pytest.raises(JobNotFoundError):
            service.update_job(JobId(42), JobPatch(title="x"))

    def test_stats_delegates(self) -> None:
        service = JobService(
            FakeJobRepository([job(1)]),
            FakePortfolioRepository(),
            FakeApplicationRepository(),
            FakeJobNoteRepository(),
        )
        stats = service.stats()
        assert stats.total == 1

    def test_list_jobs_enriches_tracked_jobs(self) -> None:
        apps = FakeApplicationRepository()
        apps.add(
            ApplicationDraft(job_id=JobId(1), status=ApplicationStatus.APPLIED),
            PortfolioId(1),
        )
        service = JobService(
            FakeJobRepository([job(1), job(2)]),
            FakePortfolioRepository(),
            apps,
            FakeJobNoteRepository(),
        )
        jobs, _ = service.list_jobs(filters=JobFilter(), limit=50, offset=0)
        by_id = {j.id: j for j in jobs}
        tracked = by_id[JobId(1)]
        assert tracked.application_status is ApplicationStatus.APPLIED
        assert tracked.application_id is not None
        untracked = by_id[JobId(2)]
        assert untracked.application_id is None
        assert untracked.application_status is None

    def test_get_job_enriches_application(self) -> None:
        apps = FakeApplicationRepository()
        apps.add(ApplicationDraft(job_id=JobId(1)), PortfolioId(1))
        service = JobService(
            FakeJobRepository([job(1)]), FakePortfolioRepository(), apps, FakeJobNoteRepository()
        )
        result = service.get_job(JobId(1))
        assert result.application_status is ApplicationStatus.SAVED
        assert result.application_id is not None


class TestJobAnnotations:
    def _service(self) -> tuple[JobService, FakeJobRepository, FakeJobNoteRepository]:
        repo = FakeJobRepository([job(1)])
        notes = FakeJobNoteRepository()
        service = JobService(repo, FakePortfolioRepository(), FakeApplicationRepository(), notes)
        return service, repo, notes

    def test_set_favorite_toggles_and_404s(self) -> None:
        service, repo, _ = self._service()
        favorited = service.set_favorite(JobId(1), True)
        assert favorited.is_favorite is True
        assert repo.jobs[0].is_favorite is True
        unfavorited = service.set_favorite(JobId(1), False)
        assert unfavorited.is_favorite is False
        with pytest.raises(JobNotFoundError):
            service.set_favorite(JobId(99), True)

    def test_discard_and_restore_toggle_discarded_at(self) -> None:
        service, repo, _ = self._service()
        discarded = service.discard(JobId(1))
        assert discarded.discarded_at is not None
        assert repo.jobs[0].discarded_at is not None
        restored = service.restore(JobId(1))
        assert restored.discarded_at is None
        with pytest.raises(JobNotFoundError):
            service.discard(JobId(99))
        with pytest.raises(JobNotFoundError):
            service.restore(JobId(99))

    def test_add_and_list_notes_require_existing_job(self) -> None:
        service, _, notes = self._service()
        with pytest.raises(JobNotFoundError):
            service.add_note(JobId(99), "note")
        with pytest.raises(JobNotFoundError):
            service.list_notes(JobId(99))
        note = service.add_note(JobId(1), "  Ask about on-call  ")
        assert note.job_id == JobId(1)
        assert note.body == "Ask about on-call"
        listed = service.list_notes(JobId(1))
        assert [n.id for n in listed] == [note.id]
        assert notes.notes == list(listed)

    def test_delete_note_removes_and_404s(self) -> None:
        service, _, notes = self._service()
        note = service.add_note(JobId(1), "note")
        service.delete_note(note.id)
        assert notes.notes == []
        with pytest.raises(JobNoteNotFoundError):
            service.delete_note(note.id)

    def test_find_duplicates_rejects_out_of_range_limit(self) -> None:
        service, _, _ = self._service()
        for bad in (0, -1, MAX_DUPLICATE_SCAN + 1):
            with pytest.raises(DomainValidationError, match="limit"):
                service.find_duplicates(limit=bad)

    def test_find_duplicates_accepts_boundary_limits(self) -> None:
        service, _, _ = self._service()
        assert service.find_duplicates(limit=1) == ()
        assert service.find_duplicates(limit=MAX_DUPLICATE_SCAN) == ()

    def test_annotation_404s_include_job_id_in_message(self) -> None:
        service, _, _ = self._service()
        with pytest.raises(JobNotFoundError, match="job 99 not found"):
            service.set_favorite(JobId(99), True)
        with pytest.raises(JobNotFoundError, match="job 99 not found"):
            service.discard(JobId(99))
        with pytest.raises(JobNotFoundError, match="job 99 not found"):
            service.restore(JobId(99))
        with pytest.raises(JobNotFoundError, match="job 99 not found"):
            service.add_note(JobId(99), "x")
        with pytest.raises(JobNotFoundError, match="job 99 not found"):
            service.list_notes(JobId(99))

    def test_delete_note_404_message_names_note(self) -> None:
        service, _, _ = self._service()
        with pytest.raises(JobNoteNotFoundError, match="job note 42 not found"):
            service.delete_note(JobNoteId(42))
