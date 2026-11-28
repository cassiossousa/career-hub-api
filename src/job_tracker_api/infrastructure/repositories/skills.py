"""Technical-skill catalog persistence."""

from __future__ import annotations

from collections.abc import Mapping
from datetime import UTC, datetime

from psycopg.errors import ForeignKeyViolation
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from job_tracker_api.domain.skill_groups import (
    SkillGroupDefinition,
    SkillGroupInUseError,
    SkillGroupLabels,
)
from job_tracker_api.domain.skills import (
    SkillDraft,
    SkillPatch,
    TechnicalSkill,
    skill_name_key,
)
from job_tracker_api.domain.validation import SkillId, clean_skill_group_name
from job_tracker_api.infrastructure.models import (
    SkillGroupLabelModel,
    SkillGroupModel,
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
        group: str | None,
        limit: int,
        offset: int,
    ) -> tuple[list[TechnicalSkill], int]:
        stmt = select(TechnicalSkillModel)
        count_stmt = select(func.count()).select_from(TechnicalSkillModel)
        if group is not None:
            stmt = stmt.where(TechnicalSkillModel.group == group)
            count_stmt = count_stmt.where(TechnicalSkillModel.group == group)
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
            group=draft.group,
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
            model.group = patch.group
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
    def list_groups(self) -> list[SkillGroupDefinition]:
        rows = self._session.scalars(
            select(SkillGroupModel).order_by(
                SkillGroupModel.position.asc(), SkillGroupModel.name.asc()
            )
        ).all()
        return [self._to_group_domain(row) for row in rows]

    @retry_read
    def get_group(self, name: str) -> SkillGroupDefinition | None:
        row = self._session.scalars(
            select(SkillGroupModel).where(SkillGroupModel.name == name)
        ).first()
        return self._to_group_domain(row) if row is not None else None

    @retry_read
    def group_skill_counts(self) -> dict[str, int]:
        rows = self._session.execute(
            select(TechnicalSkillModel.group, func.count())
            .group_by(TechnicalSkillModel.group)
            .order_by(TechnicalSkillModel.group.asc())
        ).all()
        return {str(group): int(count) for group, count in rows}

    def add_group(self, name: str) -> SkillGroupDefinition:
        next_position = self._session.scalar(
            select(func.coalesce(func.max(SkillGroupModel.position), -1))
        )
        model = SkillGroupModel(
            name=clean_skill_group_name(name),
            position=(int(next_position) if next_position is not None else 0) + 1,
        )
        self._session.add(model)
        flush_translating_errors(self._session, duplicate_message="skill group already exists")
        return self._to_group_domain(model)

    def rename_group(self, current_name: str, new_name: str) -> SkillGroupDefinition | None:
        model = self._session.scalars(
            select(SkillGroupModel).where(SkillGroupModel.name == current_name)
        ).first()
        if model is None:
            return None
        model.name = clean_skill_group_name(new_name)
        model.updated_at = datetime.now(UTC)
        # ON UPDATE CASCADE moves technical_skills.group and
        # skill_group_labels.group to the new slug at flush time.
        flush_translating_errors(self._session, duplicate_message="skill group already exists")
        return self._to_group_domain(model)

    def delete_group(self, name: str) -> bool:
        model = self._session.scalars(
            select(SkillGroupModel).where(SkillGroupModel.name == name)
        ).first()
        if model is None:
            return False
        self._session.delete(model)
        try:
            with self._session.begin_nested():
                self._session.flush()
        except IntegrityError as exc:
            if isinstance(exc.orig, ForeignKeyViolation):
                raise SkillGroupInUseError(f"skill group '{name}' still has skills") from exc
            raise
        return True

    @retry_read
    def list_group_labels(self) -> list[SkillGroupLabels]:
        rows = self._session.scalars(
            select(SkillGroupLabelModel).order_by(SkillGroupLabelModel.group.asc())
        ).all()
        return [
            SkillGroupLabels(
                group=clean_skill_group_name(row.group),
                labels=_string_labels(row.labels),
            )
            for row in rows
        ]

    def replace_group_labels(self, entry: SkillGroupLabels) -> SkillGroupLabels:
        model = self._session.scalars(
            select(SkillGroupLabelModel).where(SkillGroupLabelModel.group == entry.group)
        ).first()
        if model is None:
            model = SkillGroupLabelModel(group=entry.group, labels={})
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
            group=model.group,
            created_at=model.created_at,
            updated_at=model.updated_at,
            labels=_string_labels(model.labels),
        )

    @staticmethod
    def _to_group_domain(model: SkillGroupModel) -> SkillGroupDefinition:
        return SkillGroupDefinition(
            name=model.name,
            position=model.position,
            created_at=model.created_at,
            updated_at=model.updated_at,
        )
