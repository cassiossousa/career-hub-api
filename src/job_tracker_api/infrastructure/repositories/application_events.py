"""Application timeline event persistence."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from job_tracker_api.domain.application_events import (
    ApplicationEvent,
    ApplicationEventDraft,
    ApplicationEventKind,
)
from job_tracker_api.domain.validation import ApplicationEventId, ApplicationId
from job_tracker_api.infrastructure.models import ApplicationEventModel
from job_tracker_api.infrastructure.resilience import retry_read


class SqlAlchemyApplicationEventRepository:
    """Append-only timeline event persistence."""

    def __init__(self, session: Session) -> None:
        self._session = session

    @retry_read
    def list_by_application(
        self,
        application_id: ApplicationId,
        *,
        limit: int,
        offset: int,
    ) -> tuple[list[ApplicationEvent], int]:
        clauses = [ApplicationEventModel.application_id == int(application_id)]
        total = self._session.scalar(
            select(func.count()).select_from(ApplicationEventModel).where(*clauses)
        )
        stmt = (
            select(ApplicationEventModel)
            .where(*clauses)
            .order_by(
                ApplicationEventModel.created_at.desc(),
                ApplicationEventModel.id.desc(),
            )
            .limit(limit)
            .offset(offset)
        )
        rows = self._session.scalars(stmt).all()
        return [self._to_domain(row) for row in rows], int(total or 0)

    def add(self, draft: ApplicationEventDraft) -> ApplicationEvent:
        model = ApplicationEventModel(
            application_id=int(draft.application_id),
            kind=draft.kind.value,
            payload=dict(draft.payload),
        )
        self._session.add(model)
        self._session.flush()
        return self._to_domain(model)

    @retry_read
    def llm_tokens_since(self, since: datetime) -> int:
        """Sum ``tokens_in`` + ``tokens_out`` over LLM-audited event kinds.

        Covers ``apply_llm_draft`` and ``resume_tailoring`` events so both
        drafting surfaces share the monthly token budget killswitch.
        """
        tokens_in = func.coalesce(ApplicationEventModel.payload["tokens_in"].as_integer(), 0)
        tokens_out = func.coalesce(ApplicationEventModel.payload["tokens_out"].as_integer(), 0)
        total = self._session.scalar(
            select(func.coalesce(func.sum(tokens_in + tokens_out), 0)).where(
                ApplicationEventModel.kind.in_(
                    [
                        ApplicationEventKind.APPLY_LLM_DRAFT.value,
                        ApplicationEventKind.RESUME_TAILORING.value,
                    ]
                ),
                ApplicationEventModel.created_at >= since,
            )
        )
        return int(total or 0)

    @staticmethod
    def _to_domain(model: ApplicationEventModel) -> ApplicationEvent:
        return ApplicationEvent(
            id=ApplicationEventId(model.id),
            application_id=ApplicationId(model.application_id),
            kind=ApplicationEventKind(model.kind),
            payload=model.payload,
            created_at=model.created_at,
        )
