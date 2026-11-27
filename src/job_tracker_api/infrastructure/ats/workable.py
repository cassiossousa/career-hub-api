"""Workable application-form adapter (inspect only).

Public endpoint (no auth):
- inspect: ``GET apply.workable.com/api/v1/jobs/{shortcode}/form``

Job URLs look like ``https://apply.workable.com/{account}/j/{shortcode}/``
(short links ``https://apply.workable.com/j/{shortcode}`` redirect to the
account form). Submission is not possible over plain HTTP — the hosted
form runs a Cloudflare Turnstile check — so reviewed runs park at
``needs_human`` after approval. See ADR 0030.
"""

from __future__ import annotations

from collections.abc import Mapping
from urllib.parse import urlparse

from job_tracker_api.domain.apply_forms import (
    APPLY_MAX_FIELDS,
    ApplyFormField,
    ApplyFormFieldKind,
    AtsInspection,
)
from job_tracker_api.domain.apply_runs import AtsFetchError, AtsUnsupportedError
from job_tracker_api.infrastructure.ingestion_http import FetchError, PoliteHttpClient

_API_HOST = "apply.workable.com"
_MAX_OPTIONS = 100
_GROUP_TYPES = ("group", "complex")
_TEXT_TYPES = ("text", "string", "email", "phone", "number", "url", "location")


def shortcode(url: str) -> str:
    """Extract the posting shortcode from a Workable job URL."""
    parsed = urlparse(url)
    if parsed.netloc.lower() != _API_HOST:
        raise AtsUnsupportedError(f"not a Workable job URL: {url}")
    parts = [part for part in parsed.path.split("/") if part]
    for index, part in enumerate(parts[:-1]):
        if part == "j":
            return parts[index + 1]
    raise AtsUnsupportedError(f"cannot parse Workable job URL: {url}")


def _kind(raw: Mapping[str, object]) -> ApplyFormFieldKind:
    field_type = str(raw.get("type") or "").lower()
    if "file" in field_type:
        return ApplyFormFieldKind.FILE
    if "boolean" in field_type:
        return ApplyFormFieldKind.BOOLEAN
    if "date" in field_type:
        return ApplyFormFieldKind.DATE
    if any(t in field_type for t in ("paragraph", "free_text", "textarea")):
        return ApplyFormFieldKind.TEXTAREA
    if "dropdown" in field_type or "select" in field_type:
        return ApplyFormFieldKind.SELECT
    if "multiple" in field_type or "multi" in field_type:
        if raw.get("singleOption"):
            return ApplyFormFieldKind.SELECT
        return ApplyFormFieldKind.MULTISELECT
    if field_type in _TEXT_TYPES or not field_type:
        return ApplyFormFieldKind.TEXT
    return ApplyFormFieldKind.UNKNOWN


def _options(raw: Mapping[str, object]) -> tuple[str, ...]:
    options = raw.get("options")
    if not isinstance(options, list):
        return ()
    values: list[str] = []
    for item in options[:_MAX_OPTIONS]:
        if isinstance(item, dict):
            value = item.get("value") or item.get("name")
            if value is not None:
                values.append(str(value))
        elif item is not None:
            values.append(str(item))
    return tuple(values)


def _key(raw: Mapping[str, object], prefix: str) -> str:
    field_id = raw.get("id")
    return f"{prefix}{field_id}" if field_id is not None else f"{prefix}field"


def _walk(
    raw_fields: object,
    *,
    section: str | None,
    prefix: str,
    ancestors_required: bool,
    out: list[ApplyFormField],
) -> None:
    if not isinstance(raw_fields, list):
        return
    for raw in raw_fields:
        if not isinstance(raw, dict) or len(out) >= APPLY_MAX_FIELDS:
            continue
        field_type = str(raw.get("type") or "").lower()
        required = ancestors_required and bool(raw.get("required"))
        if field_type in _GROUP_TYPES:
            group_label = raw.get("label")
            child_section = (
                f"{section} / {group_label}" if section and group_label else section or group_label
            )
            child_section = str(child_section) if child_section is not None else None
            _walk(
                raw.get("fields"),
                section=child_section,
                prefix=f"{_key(raw, '')}.",
                ancestors_required=required,
                out=out,
            )
            continue
        key = _key(raw, prefix)
        label = raw.get("label")
        label_text = str(label).strip() if label is not None else ""
        out.append(
            ApplyFormField(
                key=key,
                label=label_text or key,
                kind=_kind(raw),
                required=required,
                options=_options(raw),
                section=section,
            )
        )


def _fields_from_sections(payload: object) -> tuple[ApplyFormField, ...]:
    if not isinstance(payload, list):
        raise AtsFetchError("workable inspect returned a non-list payload")
    fields: list[ApplyFormField] = []
    for section in payload:
        if not isinstance(section, dict):
            continue
        name = section.get("name")
        _walk(
            section.get("fields"),
            section=str(name) if name is not None else None,
            prefix="",
            ancestors_required=True,
            out=fields,
        )
    return tuple(fields[:APPLY_MAX_FIELDS])


def inspect(client: PoliteHttpClient, url: str) -> AtsInspection:
    """Fetch the Workable application form for ``url``."""
    code = shortcode(url)
    try:
        payload = client.get_json(f"https://{_API_HOST}/api/v1/jobs/{code}/form")
    except FetchError as exc:
        raise AtsFetchError(f"workable inspect failed: {exc}") from exc
    return AtsInspection(fields=_fields_from_sections(payload))
