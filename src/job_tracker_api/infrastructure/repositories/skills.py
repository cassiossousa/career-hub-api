"""Technical-skill catalog persistence."""

from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from job_tracker_api.domain.portfolio import SkillCategory
from job_tracker_api.domain.skills import (
    SkillDraft,
    SkillPatch,
    TechnicalSkill,
    skill_name_key,
)
from job_tracker_api.domain.validation import SkillId
from job_tracker_api.infrastructure.models import TechnicalSkillModel
from job_tracker_api.infrastructure.resilience import retry_read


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
        )
        self._session.add(model)
        self._session.flush()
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
        model.updated_at = datetime.now(UTC)
        self._session.flush()
        return self._to_domain(model)

    def delete(self, skill_id: SkillId) -> bool:
        model = self._session.get(TechnicalSkillModel, int(skill_id))
        if model is None:
            return False
        self._session.delete(model)
        self._session.flush()
        return True

    @staticmethod
    def _to_domain(model: TechnicalSkillModel) -> TechnicalSkill:
        return TechnicalSkill(
            id=SkillId(model.id),
            name=model.name,
            group=SkillCategory(model.group),
            created_at=model.created_at,
            updated_at=model.updated_at,
        )
