"""Profile-fact persistence."""

from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from job_tracker_api.domain.profile_facts import (
    FactCategory,
    FactSensitivity,
    ProfileFact,
    ProfileFactDraft,
)
from job_tracker_api.infrastructure.models import ProfileFactModel
from job_tracker_api.infrastructure.resilience import retry_read


class SqlAlchemyProfileFactRepository:
    """Key→value fact store persistence."""

    def __init__(self, session: Session) -> None:
        self._session = session

    @retry_read
    def list_all(
        self,
        *,
        category: FactCategory | None,
        limit: int,
        offset: int,
    ) -> tuple[list[ProfileFact], int]:
        stmt = select(ProfileFactModel)
        count_stmt = select(func.count()).select_from(ProfileFactModel)
        if category is not None:
            stmt = stmt.where(ProfileFactModel.category == category.value)
            count_stmt = count_stmt.where(ProfileFactModel.category == category.value)
        total = self._session.scalar(count_stmt)
        rows = self._session.scalars(
            stmt.order_by(ProfileFactModel.key.asc()).limit(limit).offset(offset)
        ).all()
        return [self._to_domain(row) for row in rows], int(total or 0)

    @retry_read
    def get_by_key(self, key: str) -> ProfileFact | None:
        row = self._session.scalar(select(ProfileFactModel).where(ProfileFactModel.key == key))
        return self._to_domain(row) if row is not None else None

    def upsert(self, draft: ProfileFactDraft) -> ProfileFact:
        model = self._session.scalar(
            select(ProfileFactModel).where(ProfileFactModel.key == draft.key).with_for_update()
        )
        if model is None:
            model = ProfileFactModel(key=draft.key)
            self._session.add(model)
        model.category = draft.category.value
        model.value = draft.value
        model.sensitivity = draft.sensitivity.value
        model.updated_at = datetime.now(UTC)
        self._session.flush()
        return self._to_domain(model)

    def delete_by_key(self, key: str) -> bool:
        model = self._session.scalar(select(ProfileFactModel).where(ProfileFactModel.key == key))
        if model is None:
            return False
        self._session.delete(model)
        self._session.flush()
        return True

    @staticmethod
    def _to_domain(model: ProfileFactModel) -> ProfileFact:
        return ProfileFact(
            id=int(model.id),
            key=model.key,
            category=FactCategory(model.category),
            value=model.value,
            sensitivity=FactSensitivity(model.sensitivity),
            created_at=model.created_at,
            updated_at=model.updated_at,
        )
