"""Resume document schema versioning.

The resume JSON document is the contract the PDF pipeline renders; its
*shape* is versioned here in git — never the content. Stored documents
carry a ``schema_version`` key so readers and migration scripts know which
format they conform to. Reactive Resume serves the same idea publicly as
``/schema.json``; here the domain module is the single source of truth and
``scripts/migrate_resume_schema.py`` rewrites stored rows when the shape
evolves. See ``.agents/context/0035-resume-document-schema.md``.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping

from job_tracker_api.domain.validation import DomainValidationError

# Version of the resume document shape implemented by ``ResumeContent``.
RESUME_SCHEMA_VERSION = 1
# Documents written before versioning carry no ``schema_version`` key.
LEGACY_SCHEMA_VERSION = 0

SCHEMA_VERSION_KEY = "schema_version"

_Migration = Callable[[Mapping[str, object]], Mapping[str, object]]


def _migrate_0_to_1(data: Mapping[str, object]) -> Mapping[str, object]:
    """Stamp the version key; the pre-existing shape IS schema v1."""
    return {**data, SCHEMA_VERSION_KEY: 1}


# Ordered stepwise migrations: key N upgrades a document from schema N to
# N+1. Add entries here (and bump RESUME_SCHEMA_VERSION) when the document
# shape changes; never edit an applied step.
_MIGRATIONS: dict[int, _Migration] = {
    LEGACY_SCHEMA_VERSION: _migrate_0_to_1,
}


def schema_version_of(data: Mapping[str, object]) -> int:
    """Read a document's declared schema version (legacy when absent)."""
    raw = data.get(SCHEMA_VERSION_KEY)
    if raw is None:
        return LEGACY_SCHEMA_VERSION
    if isinstance(raw, bool):
        raise DomainValidationError("schema_version must be an integer")
    try:
        version = int(str(raw))
    except ValueError as exc:
        raise DomainValidationError("schema_version must be an integer") from exc
    if version < 0:
        raise DomainValidationError("schema_version must be non-negative")
    return version


def migrate_resume_document(data: Mapping[str, object]) -> dict[str, object]:
    """Upgrade ``data`` to ``RESUME_SCHEMA_VERSION`` stepwise.

    Returns a new dict; the input is never mutated. Raises
    ``DomainValidationError`` when the document declares a schema newer
    than this build supports — fail closed rather than misrender.
    """
    version = schema_version_of(data)
    if version > RESUME_SCHEMA_VERSION:
        raise DomainValidationError(
            f"resume document schema_version {version} is newer than "
            f"supported version {RESUME_SCHEMA_VERSION}"
        )
    current: Mapping[str, object] = data
    while version < RESUME_SCHEMA_VERSION:
        step = _MIGRATIONS.get(version)
        if step is None:
            raise DomainValidationError(
                f"no migration registered for resume schema version {version}"
            )
        current = step(current)
        next_version = schema_version_of(current)
        if next_version <= version:
            # A step that failed to advance the version would loop forever.
            raise DomainValidationError("resume schema migration did not advance")
        version = next_version
    return dict(current)
