"""Unit tests for job list dependency builders and filter assembly."""

from __future__ import annotations

from job_tracker_api.api.routes.jobs import (
    JobListPage,
    JobListRefinementsQuery,
    JobListScope,
    _job_list_page,
    _job_list_refinements,
    _job_list_scope,
    list_jobs,
)
from job_tracker_api.domain.jobs import (
    JobArea,
    JobDiscardedFilter,
    JobFilter,
    JobLevel,
    JobSortOrder,
    JobSource,
)
from job_tracker_api.domain.validation import DEFAULT_PAGE_SIZE
from job_tracker_api.services.jobs import JobService
from tests.support.fakes import (
    FakeApplicationRepository,
    FakeJobNoteRepository,
    FakeJobRepository,
    FakePortfolioRepository,
    job,
)


def _service() -> tuple[JobService, FakeJobRepository]:
    repo = FakeJobRepository([job(1)])
    service = JobService(
        repo, FakePortfolioRepository(), FakeApplicationRepository(), FakeJobNoteRepository()
    )
    return service, repo


class TestJobListPage:
    def test_explicit_values_are_kept(self) -> None:
        page = _job_list_page(limit=5, offset=10, preset="profile")
        assert page == JobListPage(limit=5, offset=10, preset="profile")

    def test_defaults(self) -> None:
        page = _job_list_page()
        assert page.limit == DEFAULT_PAGE_SIZE
        assert page.offset == 0
        assert page.preset is None


class TestJobListScope:
    def test_values_are_kept(self) -> None:
        scope = _job_list_scope(
            source=JobSource.GUPY,
            level=JobLevel.SENIOR,
            area=JobArea.BACKEND,
            location="Remote",
        )
        assert scope == JobListScope(
            source=JobSource.GUPY,
            level=JobLevel.SENIOR,
            area=JobArea.BACKEND,
            location="Remote",
        )

    def test_defaults_are_none(self) -> None:
        assert _job_list_scope() == JobListScope(None, None, None, None)


class TestJobListRefinements:
    def test_query_defaults(self) -> None:
        refinements = _job_list_refinements(JobListRefinementsQuery())
        assert refinements.remote_only is None
        assert refinements.max_age_days is None
        assert refinements.sort is JobSortOrder.POSTED_DESC
        assert refinements.tag is None
        assert refinements.favorite is None
        assert refinements.discarded is JobDiscardedFilter.EXCLUDE

    def test_query_values_are_kept(self) -> None:
        query = JobListRefinementsQuery.model_validate(
            {
                "remoteOnly": True,
                "maxAgeDays": 14,
                "sort": "posted_desc",
                "tag": "python",
                "favorite": False,
                "discarded": "only",
            }
        )
        refinements = _job_list_refinements(query)
        assert refinements.remote_only is True
        assert refinements.max_age_days == 14
        assert refinements.sort is JobSortOrder.POSTED_DESC
        assert refinements.tag == "python"
        assert refinements.favorite is False
        assert refinements.discarded is JobDiscardedFilter.ONLY


class TestListJobsFilterAssembly:
    def _call(self, *, favorite: bool | None, discarded: JobDiscardedFilter) -> JobFilter:
        service, repo = _service()
        list_jobs(
            service,
            JobListPage(limit=10, offset=0, preset=None),
            JobListScope(None, None, None, None),
            _job_list_refinements(JobListRefinementsQuery(favorite=favorite, discarded=discarded)),
        )
        assert len(repo.list_calls) == 1
        return repo.list_calls[0]

    def test_favorite_true_sets_favorite_only(self) -> None:
        assert self._call(favorite=True, discarded=JobDiscardedFilter.EXCLUDE).favorite_only is True

    def test_favorite_false_does_not_set_favorite_only(self) -> None:
        assert (
            self._call(favorite=False, discarded=JobDiscardedFilter.EXCLUDE).favorite_only is False
        )

    def test_favorite_absent_does_not_set_favorite_only(self) -> None:
        assert (
            self._call(favorite=None, discarded=JobDiscardedFilter.EXCLUDE).favorite_only is False
        )

    def test_discarded_filter_is_forwarded(self) -> None:
        for value in JobDiscardedFilter:
            assert self._call(favorite=None, discarded=value).discarded is value

    def test_scope_and_refinements_reach_filter(self) -> None:
        service, repo = _service()
        list_jobs(
            service,
            JobListPage(limit=10, offset=0, preset=None),
            JobListScope(JobSource.GUPY, JobLevel.SENIOR, JobArea.BACKEND, "Remote"),
            _job_list_refinements(
                JobListRefinementsQuery.model_validate(
                    {
                        "remoteOnly": True,
                        "maxAgeDays": 7,
                        "sort": "posted_desc",
                        "tag": "go",
                    }
                )
            ),
        )
        filters = repo.list_calls[0]
        assert filters.source is JobSource.GUPY
        assert filters.level is JobLevel.SENIOR
        assert filters.area is JobArea.BACKEND
        assert filters.location == "Remote"
        assert filters.remote_only is True
        assert filters.max_age_days == 7
        assert filters.sort is JobSortOrder.POSTED_DESC
        assert filters.tag == "go"
