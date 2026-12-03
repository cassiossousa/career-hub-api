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


_KIND_RULES: tuple[tuple[str, ApplyFormFieldKind], ...] = (
    ("file", ApplyFormFieldKind.FILE),
    ("boolean", ApplyFormFieldKind.BOOLEAN),
    ("date", ApplyFormFieldKind.DATE),
    ("paragraph", ApplyFormFieldKind.TEXTAREA),
    ("free_text", ApplyFormFieldKind.TEXTAREA),
    ("textarea", ApplyFormFieldKind.TEXTAREA),
    ("dropdown", ApplyFormFieldKind.SELECT),
    ("select", ApplyFormFieldKind.SELECT),
)


def _fallback_kind(raw: Mapping[str, object], field_type: str) -> ApplyFormFieldKind:
    if "multiple" in field_type or "multi" in field_type:
        if raw.get("singleOption"):
            return ApplyFormFieldKind.SELECT
        return ApplyFormFieldKind.MULTISELECT
    if field_type in _TEXT_TYPES or not field_type:
        return ApplyFormFieldKind.TEXT
    return ApplyFormFieldKind.UNKNOWN


def _kind(raw: Mapping[str, object]) -> ApplyFormFieldKind:
    field_type = str(raw.get("type") or "").lower()
    for needle, kind in _KIND_RULES:
        if needle in field_type:
            return kind
    return _fallback_kind(raw, field_type)


def _option_label(item: object) -> str | None:
    if isinstance(item, dict):
        value = item.get("value") or item.get("name")
        return str(value) if value is not None else None
    return str(item) if item is not None else None


def _options(raw: Mapping[str, object]) -> tuple[str, ...]:
    options = raw.get("options")
    if not isinstance(options, list):
        return ()
    return tuple(
        label for item in options[:_MAX_OPTIONS] if (label := _option_label(item)) is not None
    )


def _key(raw: Mapping[str, object], prefix: str) -> str:
    field_id = raw.get("id")
    return f"{prefix}{field_id}" if field_id is not None else f"{prefix}field"


def _child_section(raw: Mapping[str, object], section: str | None) -> str | None:
    group_label = raw.get("label")
    combined = f"{section} / {group_label}" if section and group_label else section or group_label
    return str(combined) if combined is not None else None


def _leaf_field(
    raw: Mapping[str, object],
    *,
    section: str | None,
    prefix: str,
    required: bool,
) -> ApplyFormField:
    key = _key(raw, prefix)
    label = raw.get("label")
    label_text = str(label).strip() if label is not None else ""
    return ApplyFormField(
        key=key,
        label=label_text or key,
        kind=_kind(raw),
        required=required,
        options=_options(raw),
        section=section,
    )


class _FieldWalker:
    """Depth-first collector for Workable's nested group/field payloads."""

    def __init__(self) -> None:
        self.fields: list[ApplyFormField] = []

    def walk(
        self,
        raw_fields: object,
        *,
        section: str | None,
        prefix: str,
        ancestors_required: bool,
    ) -> None:
        if not isinstance(raw_fields, list):
            return
        for raw in raw_fields:
            if not isinstance(raw, dict) or len(self.fields) >= APPLY_MAX_FIELDS:
                continue
            self._walk_item(
                raw, section=section, prefix=prefix, ancestors_required=ancestors_required
            )

    def _walk_item(
        self,
        raw: dict[str, object],
        *,
        section: str | None,
        prefix: str,
        ancestors_required: bool,
    ) -> None:
        field_type = str(raw.get("type") or "").lower()
        required = ancestors_required and bool(raw.get("required"))
        if field_type in _GROUP_TYPES:
            self.walk(
                raw.get("fields"),
                section=_child_section(raw, section),
                prefix=f"{_key(raw, '')}.",
                ancestors_required=required,
            )
            return
        self.fields.append(_leaf_field(raw, section=section, prefix=prefix, required=required))


def _fields_from_sections(payload: object) -> tuple[ApplyFormField, ...]:
    if not isinstance(payload, list):
        raise AtsFetchError("workable inspect returned a non-list payload")
    walker = _FieldWalker()
    for section in payload:
        if not isinstance(section, dict):
            continue
        name = section.get("name")
        walker.walk(
            section.get("fields"),
            section=str(name) if name is not None else None,
            prefix="",
            ancestors_required=True,
        )
    return tuple(walker.fields[:APPLY_MAX_FIELDS])


def inspect(client: PoliteHttpClient, url: str) -> AtsInspection:
    """Fetch the Workable application form for ``url``."""
    code = shortcode(url)
    try:
        payload = client.get_json(f"https://{_API_HOST}/api/v1/jobs/{code}/form")
    except FetchError as exc:
        raise AtsFetchError(f"workable inspect failed: {exc}") from exc
    return AtsInspection(fields=_fields_from_sections(payload))
