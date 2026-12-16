#!/usr/bin/env python3
"""Rewrite stored resume documents to the current ``schema_version``.

Reads every ``resumes.data`` JSONB row, runs it through
``domain.resume_schema.migrate_resume_document``, and writes back only the
rows that actually change (legacy documents gain ``schema_version: 1``).
Reads already self-migrate via ``ResumeContent.from_dict`` — this script
exists so stored payloads carry the version key explicitly for audits and
future migrations. See ``.agents/context/0035-resume-document-schema.md``.

Usage:
    python scripts/migrate_resume_schema.py [--dry-run]

Requires DATABASE_URL only (no API_KEY); .env is loaded automatically.
"""

from __future__ import annotations

import sys
from collections import Counter

from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker

from job_tracker_api.domain.resume_schema import (
    RESUME_SCHEMA_VERSION,
    migrate_resume_document,
    schema_version_of,
)
from job_tracker_api.domain.validation import DomainValidationError
from job_tracker_api.infrastructure.config import get_database_url, normalize_database_url
from job_tracker_api.infrastructure.models.application_documents import ResumeModel
from scripts.db_utils import load_env_file


def _row_action(row: ResumeModel, *, dry_run: bool) -> str:
    """Classify one resume row; returns ``migrated``/``current``/``failed``."""
    data = dict(row.data)
    try:
        version = schema_version_of(data)
    except DomainValidationError as exc:
        print(f"resume {row.id}: invalid schema_version ({exc}); skipped")
        return "failed"
    if version >= RESUME_SCHEMA_VERSION:
        return "current"
    upgraded = migrate_resume_document(data)
    if not dry_run:
        row.data = upgraded
    print(f"resume {row.id}: schema {version} -> {RESUME_SCHEMA_VERSION}")
    return "migrated"


def main(argv: list[str]) -> int:
    dry_run = "--dry-run" in argv[1:]
    load_env_file()
    engine = create_engine(normalize_database_url(get_database_url()))
    factory = sessionmaker(bind=engine, expire_on_commit=False)

    counts: Counter[str] = Counter()
    with factory() as session:
        rows = session.scalars(select(ResumeModel).order_by(ResumeModel.id)).all()
        for row in rows:
            counts[_row_action(row, dry_run=dry_run)] += 1
        if not dry_run:
            session.commit()
    engine.dispose()

    verb = "would migrate" if dry_run else "migrated"
    print(
        f"scanned={sum(counts.values())} {verb}={counts['migrated']} "
        f"already_current={counts['current']} failed={counts['failed']}"
    )
    return 1 if counts["failed"] else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
