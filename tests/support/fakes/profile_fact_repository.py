"""In-memory ProfileFactRepository."""

from __future__ import annotations

from dataclasses import replace

from job_tracker_api.domain.profile_facts import (
    FactCategory,
    ProfileFact,
    ProfileFactDraft,
    clean_fact_key,
)
from tests.support.fakes.builders import NOW


class FakeProfileFactRepository:
    def __init__(self) -> None:
        self.facts: list[ProfileFact] = []
        self._next_id = 1

    def list_all(
        self,
        *,
        category: FactCategory | None,
        limit: int,
        offset: int,
    ) -> tuple[list[ProfileFact], int]:
        rows = sorted(self.facts, key=lambda f: f.key)
        if category is not None:
            rows = [f for f in rows if f.category is category]
        return rows[offset : offset + limit], len(rows)

    def get_by_key(self, key: str) -> ProfileFact | None:
        cleaned = clean_fact_key(key)
        return next((f for f in self.facts if f.key == cleaned), None)

    def upsert(self, draft: ProfileFactDraft) -> ProfileFact:
        existing = self.get_by_key(draft.key)
        if existing is None:
            self._next_id += 1
            fact = ProfileFact(
                id=self._next_id,
                key=draft.key,
                category=draft.category,
                value=draft.value,
                sensitivity=draft.sensitivity,
                created_at=NOW,
                updated_at=NOW,
            )
            self.facts.append(fact)
            return fact
        updated = replace(
            existing,
            category=draft.category,
            value=draft.value,
            sensitivity=draft.sensitivity,
            updated_at=NOW,
        )
        self.facts = [updated if f.key == draft.key else f for f in self.facts]
        return updated

    def delete_by_key(self, key: str) -> bool:
        cleaned = clean_fact_key(key)
        before = len(self.facts)
        self.facts = [f for f in self.facts if f.key != cleaned]
        return len(self.facts) < before
