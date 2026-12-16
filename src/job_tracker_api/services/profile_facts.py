"""Profile-facts service: canonical answers for employer application forms."""

from __future__ import annotations

from job_tracker_api.domain.profile_facts import (
    FactCategory,
    ProfileFact,
    ProfileFactDraft,
    ProfileFactNotFoundError,
    ProfileFactRepository,
    clean_fact_key,
)


class ProfileFactService:
    """CRUD over the key→value fact store."""

    def __init__(self, facts: ProfileFactRepository) -> None:
        self._facts = facts

    def list_facts(
        self,
        *,
        category: FactCategory | None,
        limit: int,
        offset: int,
    ) -> tuple[list[ProfileFact], int]:
        return self._facts.list_all(category=category, limit=limit, offset=offset)

    def get_fact(self, key: str) -> ProfileFact:
        fact = self._facts.get_by_key(clean_fact_key(key))
        if fact is None:
            raise ProfileFactNotFoundError(f"profile fact {key!r} not found")
        return fact

    def upsert_fact(self, draft: ProfileFactDraft) -> ProfileFact:
        return self._facts.upsert(draft)

    def delete_fact(self, key: str) -> None:
        if not self._facts.delete_by_key(clean_fact_key(key)):
            raise ProfileFactNotFoundError(f"profile fact {key!r} not found")
