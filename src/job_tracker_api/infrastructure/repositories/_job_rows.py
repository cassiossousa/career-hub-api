"""JobModel <-> domain mapping helpers shared by the job repository."""

from __future__ import annotations

import sqlalchemy as sa
from sqlalchemy.orm import InstrumentedAttribute

from job_tracker_api.domain.jobs import (
    JobDraft,
    JobFilter,
    JobPatch,
    Requirement,
    RequirementClassification,
)
from job_tracker_api.infrastructure.models import JobModel


def escape_like(value: str) -> str:
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def like_clause(
    column: sa.ColumnElement[str] | InstrumentedAttribute[str], needle: str
) -> sa.ColumnElement[bool]:
    return column.ilike(f"%{escape_like(needle)}%", escape="\\")


def requirements_to_json(requirements: tuple[Requirement, ...]) -> list[dict[str, object]]:
    return [
        {
            "text": req.text,
            "classification": req.classification.value,
            "weight": req.weight,
        }
        for req in requirements
    ]


def requirements_from_json(raw: list[dict[str, object]]) -> tuple[Requirement, ...]:
    result: list[Requirement] = []
    for item in raw:
        result.append(
            Requirement(
                text=str(item["text"]),
                classification=RequirementClassification(str(item["classification"])),
                weight=_as_int(item.get("weight", 5)),
            )
        )
    return tuple(result)


def _as_int(value: object) -> int:
    if isinstance(value, bool):
        raise ValueError("weight must be an integer")
    if isinstance(value, int):
        return value
    return int(str(value))


def _apply_job_text_scalars(model: JobModel, patch: JobPatch) -> None:
    if patch.title is not None:
        model.title = patch.title
    if patch.company is not None:
        model.company = patch.company
    if patch.location is not None:
        model.location = patch.location
    if patch.contract_type is not None:
        model.contract_type = patch.contract_type


def _apply_job_detail_scalars(model: JobModel, patch: JobPatch) -> None:
    if patch.description is not None:
        model.description = patch.description
    if patch.currency is not None:
        model.currency = patch.currency
    if patch.salary_period is not None:
        model.salary_period = patch.salary_period.value


def apply_job_patch_scalars(model: JobModel, patch: JobPatch) -> None:
    _apply_job_text_scalars(model, patch)
    _apply_job_detail_scalars(model, patch)


def apply_job_patch_values(model: JobModel, patch: JobPatch) -> None:
    if patch.remote is not None:
        model.remote = patch.remote
    if patch.salary_min is not None:
        model.salary_min = patch.salary_min
    if patch.salary_max is not None:
        model.salary_max = patch.salary_max
    if patch.posted_at is not None:
        model.posted_at = patch.posted_at


def apply_job_patch_relations(model: JobModel, patch: JobPatch) -> None:
    if patch.area is not None:
        model.area = patch.area.value
    if patch.level is not None:
        model.level = patch.level.value
    if patch.requirements is not None:
        model.requirements = requirements_to_json(patch.requirements)
    if patch.filter_result is not None:
        model.filter_result = patch.filter_result.value
    if patch.tags is not None:
        model.tags = list(patch.tags)


def apply_job_patch(model: JobModel, patch: JobPatch) -> None:
    apply_job_patch_scalars(model, patch)
    apply_job_patch_values(model, patch)
    apply_job_patch_relations(model, patch)


def apply_ingested_fields(model: JobModel, draft: JobDraft) -> None:
    """Overwrite every scraper-owned field on dedup refresh."""
    model.source = draft.source.value
    model.external_id = draft.external_id
    model.url = draft.url
    model.title = draft.title
    model.company = draft.company
    model.location = draft.location
    model.area = draft.area.value
    model.level = draft.level.value
    model.contract_type = draft.contract_type
    model.description = draft.description
    model.remote = draft.remote
    model.salary_min = draft.salary_min
    model.salary_max = draft.salary_max
    model.currency = draft.currency
    model.salary_period = draft.salary_period.value
    model.posted_at = draft.posted_at
    model.requirements = requirements_to_json(draft.requirements)
    model.filter_result = draft.filter_result.value
    model.tags = list(draft.tags)


def _level_clauses(filters: JobFilter) -> list[sa.ColumnElement[bool]]:
    level_values = [level.value for level in filters.levels]
    if filters.level is not None:
        level_values = [filters.level.value]
    return [JobModel.level.in_(level_values)] if level_values else []


def _area_clauses(filters: JobFilter) -> list[sa.ColumnElement[bool]]:
    area_values = [area.value for area in filters.areas]
    if filters.area is not None:
        area_values = [filters.area.value]
    return [JobModel.area.in_(area_values)] if area_values else []


def categorical_clauses(filters: JobFilter) -> list[sa.ColumnElement[bool]]:
    """Level/area/location constraints: singular params override whitelists."""
    clauses = _level_clauses(filters) + _area_clauses(filters)
    if filters.location is not None:
        clauses.append(like_clause(JobModel.location, filters.location))
    for loc in filters.locations:
        clauses.append(like_clause(JobModel.location, loc))
    return clauses
