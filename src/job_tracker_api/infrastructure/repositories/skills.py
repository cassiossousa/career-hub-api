"""Technical-skill catalog persistence."""

from __future__ import annotations

from collections.abc import Mapping
from datetime import UTC, datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from job_tracker_api.domain.portfolio import SkillCategory
from job_tracker_api.domain.skills import (
    SkillDraft,
    SkillGroupLabels,
    SkillPatch,
    TechnicalSkill,
    skill_name_key,
)
from job_tracker_api.domain.validation import SkillId
from job_tracker_api.infrastructure.models import (
    SkillGroupLabelModel,
    TechnicalSkillModel,
)
from job_tracker_api.infrastructure.repositories._common import flush_translating_errors
from job_tracker_api.infrastructure.resilience import retry_read


def _string_labels(raw: Mapping[str, object]) -> dict[str, str]:
    """JSONB columns hold arbitrary objects; keep only string label values."""
    return {key: value for key, value in raw.items() if isinstance(value, str)}


class SqlAlchemySkillRepository:
    """Skill catalog persistence."""

    def __init__(self, session: Session) -> None:
        self._session = session

    @retry_read
    def list_all(
        self,
        *,
        group: SkillCategory | None,
        limit: int,
        offset: int,
    ) -> tuple[list[TechnicalSkill], int]:
        stmt = select(TechnicalSkillModel)
        count_stmt = select(func.count()).select_from(TechnicalSkillModel)
        if group is not None:
            stmt = stmt.where(TechnicalSkillModel.group == group.value)
            count_stmt = count_stmt.where(TechnicalSkillModel.group == group.value)
        total = self._session.scalar(count_stmt)
        rows = self._session.scalars(
            stmt.order_by(TechnicalSkillModel.name_key.asc(), TechnicalSkillModel.id.asc())
            .limit(limit)
            .offset(offset)
        ).all()
        return [self._to_domain(row) for row in rows], int(total or 0)

    @retry_read
    def list_catalog(self) -> list[TechnicalSkill]:
        rows = self._session.scalars(
            select(TechnicalSkillModel).order_by(
                TechnicalSkillModel.name_key.asc(), TechnicalSkillModel.id.asc()
            )
        ).all()
        return [self._to_domain(row) for row in rows]

    @retry_read
    def get(self, skill_id: SkillId) -> TechnicalSkill | None:
        row = self._session.get(TechnicalSkillModel, int(skill_id))
        return self._to_domain(row) if row is not None else None

    @retry_read
    def get_by_name_key(self, name_key: str) -> TechnicalSkill | None:
        row = self._session.scalars(
            select(TechnicalSkillModel).where(TechnicalSkillModel.name_key == name_key)
        ).first()
        return self._to_domain(row) if row is not None else None

    def add(self, draft: SkillDraft) -> TechnicalSkill:
        model = TechnicalSkillModel(
            name=draft.name,
            name_key=skill_name_key(draft.name),
            group=draft.group.value,
            labels=dict(draft.labels),
        )
        self._session.add(model)
        flush_translating_errors(self._session, duplicate_message="skill already exists")
        return self._to_domain(model)

    def update(self, skill_id: SkillId, patch: SkillPatch) -> TechnicalSkill | None:
        model = self._session.get(TechnicalSkillModel, int(skill_id))
        if model is None:
            return None
        if patch.name is not None:
            model.name = patch.name
            model.name_key = skill_name_key(patch.name)
        if patch.group is not None:
            model.group = patch.group.value
        if patch.labels is not None:
            model.labels = dict(patch.labels)
        model.updated_at = datetime.now(UTC)
        flush_translating_errors(self._session, duplicate_message="skill already exists")
        return self._to_domain(model)

    def delete(self, skill_id: SkillId) -> bool:
        model = self._session.get(TechnicalSkillModel, int(skill_id))
        if model is None:
            return False
        self._session.delete(model)
        self._session.flush()
        return True

    @retry_read
    def list_group_labels(self) -> list[SkillGroupLabels]:
        rows = self._session.scalars(
            select(SkillGroupLabelModel).order_by(SkillGroupLabelModel.group.asc())
        ).all()
        return [
            SkillGroupLabels(
                group=SkillCategory(row.group),
                labels=_string_labels(row.labels),
            )
            for row in rows
        ]

    def replace_group_labels(self, entry: SkillGroupLabels) -> SkillGroupLabels:
        model = self._session.scalars(
            select(SkillGroupLabelModel).where(SkillGroupLabelModel.group == entry.group.value)
        ).first()
        if model is None:
            model = SkillGroupLabelModel(group=entry.group.value, labels={})
            self._session.add(model)
        model.labels = dict(entry.labels)
        model.updated_at = datetime.now(UTC)
        flush_translating_errors(self._session, duplicate_message="skill group already exists")
        return entry

    @staticmethod
    def _to_domain(model: TechnicalSkillModel) -> TechnicalSkill:
        return TechnicalSkill(
            id=SkillId(model.id),
            name=model.name,
            group=SkillCategory(model.group),
            created_at=model.created_at,
            updated_at=model.updated_at,
            labels=_string_labels(model.labels),
        )
