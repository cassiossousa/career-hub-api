# pylint: disable=too-many-lines
# Immutable applied migration; the data transforms for both legacy JSONB
# shapes are intentionally kept inline.
"""Per-application resumes table + single-locale document rewrite.

Creates the ``resumes`` table (one JSONB resume per application;
``submitted_at`` is stamped when the application leaves ``saved`` and is
write-once — see docs/adr/0011-resume-document.md), then rewrites existing
``portfolio.data`` from per-field locale maps to
``{"filters": ..., "documents": {locale: doc}}`` — one document per locale,
each with plain-string text fields (see
docs/adr/0012-single-locale-documents.md).

The ``resumes`` table is created empty in this same revision, so no
old-format resume rows can exist and no resume data transform is needed.

Revision ID: 0002_resumes_and_localized_documents
Revises: 0001_initial_job_tracker
Create Date: 2025-01-02 00:00:00.000000

"""

from __future__ import annotations

from collections.abc import Mapping

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

# revision identifiers, used by Alembic.
revision = "0002_resumes_and_localized_documents"
down_revision = "0001_initial_job_tracker"
branch_labels = None
depends_on = None

_BASICS_LOCALIZED_KEYS = ("headline", "subtitle", "location")


def _map_keys(value: object) -> set[str]:
    return set(value) if isinstance(value, dict) else set()


def _pick(translations: object, locale: str) -> object:
    """Old locale->text map -> text for ``locale`` (primary fallback)."""
    if not isinstance(translations, dict) or not translations:
        return translations
    if locale in translations:
        return translations[locale]
    return translations[min(translations)]


def _wrap(value: object, locale: str) -> object:
    """Plain text -> single-entry locale->text map (downgrade path)."""
    return {locale: value} if isinstance(value, str) else value


def _locales_in_basics(basics: object) -> set[str]:
    locales: set[str] = set()
    if isinstance(basics, dict):
        for key in _BASICS_LOCALIZED_KEYS:
            locales |= _map_keys(basics.get(key))
    return locales


def _locales_in_experience(experience: object) -> set[str]:
    locales: set[str] = set()
    if not isinstance(experience, list):
        return locales
    for entry in experience:
        if not isinstance(entry, dict):
            continue
        locales |= _map_keys(entry.get("role"))
        locales |= _map_keys(entry.get("location"))
        bullets = entry.get("bullets")
        if isinstance(bullets, list):
            for bullet in bullets:
                if isinstance(bullet, dict):
                    locales |= _map_keys(bullet.get("text"))
    return locales


def _locales_in_projects(projects: object) -> set[str]:
    locales: set[str] = set()
    if not isinstance(projects, list):
        return locales
    for project in projects:
        if not isinstance(project, dict):
            continue
        locales |= _map_keys(project.get("summary"))
        highlights = project.get("highlights")
        if isinstance(highlights, list):
            for highlight in highlights:
                locales |= _map_keys(highlight)
    return locales


def _portfolio_locales(data: Mapping[str, object]) -> set[str]:
    locales = _locales_in_basics(data.get("basics"))
    locales |= _locales_in_experience(data.get("experience"))
    locales |= _locales_in_projects(data.get("projects"))
    return locales


def _flatten_basics(basics: object, locale: str) -> object:
    if not isinstance(basics, dict):
        return basics
    out = dict(basics)
    for key in _BASICS_LOCALIZED_KEYS:
        if key in out:
            out[key] = _pick(out[key], locale)
    return out


def _flatten_experience(experience: object, locale: str) -> object:
    if not isinstance(experience, list):
        return experience
    out = []
    for entry in experience:
        if not isinstance(entry, dict):
            out.append(entry)
            continue
        item = dict(entry)
        if "role" in item:
            item["role"] = _pick(item["role"], locale)
        if item.get("location") is not None:
            item["location"] = _pick(item["location"], locale)
        bullets = item.get("bullets")
        if isinstance(bullets, list):
            item["bullets"] = [
                (
                    {**bullet, "text": _pick(bullet.get("text"), locale)}
                    if isinstance(bullet, dict)
                    else bullet
                )
                for bullet in bullets
            ]
        out.append(item)
    return out


def _flatten_projects(projects: object, locale: str) -> object:
    if not isinstance(projects, list):
        return projects
    out = []
    for project in projects:
        if not isinstance(project, dict):
            out.append(project)
            continue
        item = dict(project)
        if "summary" in item:
            item["summary"] = _pick(item["summary"], locale)
        highlights = item.get("highlights")
        if isinstance(highlights, list):
            item["highlights"] = [_pick(highlight, locale) for highlight in highlights]
        out.append(item)
    return out


def _flatten_portfolio_doc(data: Mapping[str, object], locale: str) -> dict[str, object]:
    return {
        "basics": _flatten_basics(data.get("basics"), locale),
        "experience": _flatten_experience(data.get("experience"), locale),
        "skill_groups": data.get("skill_groups", []),
        "projects": _flatten_projects(data.get("projects"), locale),
    }


def _migrate_portfolio(data: Mapping[str, object]) -> dict[str, object]:
    locales = sorted(_portfolio_locales(data))
    return {
        "filters": data.get("filters", {}),
        "documents": {locale: _flatten_portfolio_doc(data, locale) for locale in locales},
    }


def _restore_basics(basics: object, locale: str) -> object:
    if not isinstance(basics, dict):
        return basics
    out = dict(basics)
    for key in _BASICS_LOCALIZED_KEYS:
        if key in out:
            out[key] = _wrap(out[key], locale)
    return out


def _restore_experience(experience: object, locale: str) -> object:
    if not isinstance(experience, list):
        return experience
    out = []
    for entry in experience:
        if not isinstance(entry, dict):
            out.append(entry)
            continue
        item = dict(entry)
        if "role" in item:
            item["role"] = _wrap(item["role"], locale)
        if item.get("location") is not None:
            item["location"] = _wrap(item["location"], locale)
        bullets = item.get("bullets")
        if isinstance(bullets, list):
            item["bullets"] = [
                (
                    {**bullet, "text": _wrap(bullet.get("text"), locale)}
                    if isinstance(bullet, dict)
                    else bullet
                )
                for bullet in bullets
            ]
        out.append(item)
    return out


def _restore_projects(projects: object, locale: str) -> object:
    if not isinstance(projects, list):
        return projects
    out = []
    for project in projects:
        if not isinstance(project, dict):
            out.append(project)
            continue
        item = dict(project)
        if "summary" in item:
            item["summary"] = _wrap(item["summary"], locale)
        highlights = item.get("highlights")
        if isinstance(highlights, list):
            item["highlights"] = [_wrap(highlight, locale) for highlight in highlights]
        out.append(item)
    return out


def _restore_portfolio_doc(data: Mapping[str, object], locale: str) -> dict[str, object]:
    return {
        "basics": _restore_basics(data.get("basics"), locale),
        "experience": _restore_experience(data.get("experience"), locale),
        "skill_groups": data.get("skill_groups", []),
        "projects": _restore_projects(data.get("projects"), locale),
    }


def _demote_portfolio(data: Mapping[str, object]) -> dict[str, object]:
    """New locale map -> old single doc with per-field locale maps.

    Best-effort: keeps the alphabetically-first locale's document and wraps
    each text field in a single-entry map; other locales are dropped.
    """
    documents = data.get("documents")
    if not isinstance(documents, dict) or not documents:
        return dict(data)
    locale = min(documents)
    doc = _restore_portfolio_doc(documents[locale], locale)
    doc["filters"] = data.get("filters", {})
    return doc


def upgrade() -> None:
    op.create_table(
        "resumes",
        sa.Column("id", sa.BigInteger, sa.Identity(), primary_key=True),
        sa.Column("application_id", sa.BigInteger, nullable=False),
        sa.Column("data", postgresql.JSONB, nullable=False),
        sa.Column("submitted_at", sa.DateTime(timezone=True)),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.ForeignKeyConstraint(
            ["application_id"],
            ["applications.id"],
            name="fk_resumes_application_id",
            ondelete="CASCADE",
        ),
        sa.UniqueConstraint("application_id", name="uq_resumes_application_id"),
    )
    # migration-lint: allow new table is empty — non-concurrent is safe
    op.create_index("ix_resumes_submitted_at", "resumes", ["submitted_at"])

    bind = op.get_bind()
    portfolio = sa.table(
        "portfolio",
        sa.column("id", sa.BigInteger),
        sa.column("data", postgresql.JSONB),
    )
    for row in bind.execute(sa.select(portfolio.c.id, portfolio.c.data)):
        bind.execute(
            sa.update(portfolio)
            .where(portfolio.c.id == row.id)
            .values(data=_migrate_portfolio(row.data))
        )


def downgrade() -> None:
    bind = op.get_bind()
    portfolio = sa.table(
        "portfolio",
        sa.column("id", sa.BigInteger),
        sa.column("data", postgresql.JSONB),
    )
    for row in bind.execute(sa.select(portfolio.c.id, portfolio.c.data)):
        bind.execute(
            sa.update(portfolio)
            .where(portfolio.c.id == row.id)
            .values(data=_demote_portfolio(row.data))
        )

    # migration-lint: allow downgrade path — only used for local resets/teardowns
    op.drop_index("ix_resumes_submitted_at", table_name="resumes")
    # migration-lint: allow downgrade path — only used for local resets/teardowns
    op.drop_table("resumes")
