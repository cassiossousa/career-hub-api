"""Map an ``IngestedJob`` to a persistable ``JobDraft``.

Split from ``services.ingestion`` to keep modules under the length cap.
"""

from __future__ import annotations

from job_tracker_api.domain.ingestion import IngestedJob
from job_tracker_api.domain.job_classification import classify_area
from job_tracker_api.domain.job_documents import JobDraft
from job_tracker_api.domain.job_filters import FilterSubject, evaluate_filter_result
from job_tracker_api.domain.job_types import JobLevel, JobSource, SalaryPeriod
from job_tracker_api.domain.portfolio import PortfolioFilters
from job_tracker_api.domain.requirement_emphasis import (
    extract_requirements,
    merge_emphasis_terms,
)


def to_job_draft(source: JobSource, item: IngestedJob, filters: PortfolioFilters) -> JobDraft:
    level = item.level or JobLevel.UNKNOWN
    # Scrapers rarely emit area; classify from text so tech postings do
    # not all collapse into OTHER and fail area whitelists.
    area = item.area or classify_area(item.title, item.description)
    result = evaluate_filter_result(
        subject=FilterSubject(level=level, area=area, location=item.location, remote=item.remote),
        filters=filters,
    )
    return JobDraft(
        source=source,
        url=item.url,
        title=item.title,
        company=item.company,
        location=item.location,
        external_id=item.external_id,
        description=item.description,
        remote=item.remote,
        posted_at=item.posted_at,
        area=area,
        level=level,
        salary_min=item.salary_min,
        salary_max=item.salary_max,
        currency=item.currency or "BRL",
        salary_period=item.salary_period or SalaryPeriod.UNKNOWN,
        contract_type=item.contract_type,
        requirements=merge_emphasis_terms(
            extract_requirements(item.title, item.description), item.emphasized
        ),
        tags=item.tags,
        filter_result=result,
    )
