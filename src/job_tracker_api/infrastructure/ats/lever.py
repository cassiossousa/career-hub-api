"""Lever apply-form adapter (inspect only).

Lever's postings API does not expose application questions, so inspection
fetches the server-rendered apply page
``https://jobs.lever.co/{site}/{id}/apply``. Two sources are combined:

- Custom "cards" ship their full schema in hidden
  ``cards[{id}][baseTemplate]`` JSON inputs — field type, question text,
  required flag, and option lists — mapped to ``cards[{id}][field{N}]``
  keys that match the rendered control ``name`` attributes.
- Standard questions (resume, name, email, EEO selects, …) are
  ``application-question`` blocks parsed by ``leverparse``; pop-time
  propagation lives in ``leveremit``.

Submission is always manual on the employer's site — this adapter never
POSTs. See ADR 0030.
"""

from __future__ import annotations

import html
import json
import re
from typing import NamedTuple
from urllib.parse import urlparse

from job_tracker_api.domain.apply_forms import (
    APPLY_FORM_MAX_OPTIONS,
    APPLY_MAX_FIELDS,
    ApplyFormField,
    ApplyFormFieldKind,
    AtsInspection,
)
from job_tracker_api.domain.apply_runs import AtsFetchError, AtsUnsupportedError
from job_tracker_api.infrastructure.ats.leverparse import _line_offsets, _QuestionParser
from job_tracker_api.infrastructure.ingestion_http import FetchError, PoliteHttpClient

_HOST_SUFFIX = ".lever.co"

_CARD_INPUT_RE = re.compile(r"<input\b[^>]*>", re.IGNORECASE)
_NAME_RE = re.compile(r'\bname="([^"]+)"')
_VALUE_RE = re.compile(r'\bvalue="([^"]*)"')
_BASE_TEMPLATE_RE = re.compile(r"^cards\[([0-9a-fA-F-]{36})\]\[baseTemplate\]$")

_CARD_KINDS: dict[str, ApplyFormFieldKind] = {
    "dropdown": ApplyFormFieldKind.SELECT,
    "multiple-choice": ApplyFormFieldKind.SELECT,
    "multiple-select": ApplyFormFieldKind.MULTISELECT,
    "textarea": ApplyFormFieldKind.TEXTAREA,
    "file": ApplyFormFieldKind.FILE,
    "date": ApplyFormFieldKind.DATE,
    "checkbox": ApplyFormFieldKind.BOOLEAN,
    "text": ApplyFormFieldKind.TEXT,
    "number": ApplyFormFieldKind.TEXT,
    "phone": ApplyFormFieldKind.TEXT,
    "email": ApplyFormFieldKind.TEXT,
    "url": ApplyFormFieldKind.TEXT,
    "linkedin": ApplyFormFieldKind.TEXT,
    "website": ApplyFormFieldKind.TEXT,
    "location": ApplyFormFieldKind.TEXT,
}


def apply_page_url(url: str) -> str:
    """Return the ``/apply`` form URL for a Lever posting or apply URL."""
    parsed = urlparse(url)
    host = parsed.netloc.lower()
    if not (host == "lever.co" or host.endswith(_HOST_SUFFIX)):
        raise AtsUnsupportedError(f"not a Lever job URL: {url}")
    segments = [segment for segment in parsed.path.split("/") if segment]
    if len(segments) < 2:
        raise AtsUnsupportedError(f"cannot parse Lever job URL: {url}")
    site, posting = segments[0], segments[1]
    return f"https://{host}/{site}/{posting}/apply"


def _option_texts(raw_options: object) -> tuple[str, ...]:
    if not isinstance(raw_options, list):
        return ()
    texts: list[str] = []
    for item in raw_options[:APPLY_FORM_MAX_OPTIONS]:
        text = item.get("text") if isinstance(item, dict) else item
        if text is not None:
            texts.append(str(text))
    return tuple(texts)


class _CardSpec(NamedTuple):
    card_id: str
    title: str
    fields: tuple[object, ...]


def _card_spec(payload: object) -> _CardSpec | None:
    """Validate a ``baseTemplate`` payload into a card spec."""
    if not isinstance(payload, dict):
        return None
    card_id = str(payload.get("id") or "")
    raw_fields = payload.get("fields")
    if not card_id or not isinstance(raw_fields, list):
        return None
    return _CardSpec(card_id, str(payload.get("text") or "").strip(), tuple(raw_fields))


def _card_kind(raw: dict[object, object]) -> ApplyFormFieldKind:
    return _CARD_KINDS.get(str(raw.get("type") or "").lower(), ApplyFormFieldKind.UNKNOWN)


def _card_field(
    raw: object, spec: _CardSpec, offset: int, index: int
) -> tuple[int, ApplyFormField] | None:
    if not isinstance(raw, dict):
        return None
    field_text = str(raw.get("text") or "").strip()
    section = spec.title if spec.title.lower() != field_text.lower() else None
    return (
        offset,
        ApplyFormField(
            key=f"cards[{spec.card_id}][field{index}]",
            label=field_text or f"cards[{spec.card_id}][field{index}]",
            kind=_card_kind(raw),
            required=bool(raw.get("required")),
            options=_option_texts(raw.get("options")),
            section=section or None,
        ),
    )


def _card_fields(payload: object, offset: int) -> list[tuple[int, ApplyFormField]]:
    """Map one ``baseTemplate`` card JSON to ApplyFormField rows."""
    spec = _card_spec(payload)
    if spec is None:
        return []
    out: list[tuple[int, ApplyFormField]] = []
    for index, raw in enumerate(spec.fields):
        mapped = _card_field(raw, spec, offset, index)
        if mapped is not None:
            out.append(mapped)
        if len(out) >= APPLY_MAX_FIELDS:
            break
    return out


def _template_payload(tag: str) -> object | None:
    """Decode the JSON schema carried by a ``baseTemplate`` hidden input."""
    name_match = _NAME_RE.search(tag)
    value_match = _VALUE_RE.search(tag)
    if name_match is None or value_match is None:
        return None
    if _BASE_TEMPLATE_RE.match(name_match.group(1)) is None:
        return None
    try:
        payload: object = json.loads(html.unescape(value_match.group(1)))
    except json.JSONDecodeError:
        return None
    return payload


def _card_template_fields(html_text: str) -> list[tuple[int, ApplyFormField]]:
    """Extract card schemas from hidden ``baseTemplate`` JSON inputs."""
    fields: list[tuple[int, ApplyFormField]] = []
    for match in _CARD_INPUT_RE.finditer(html_text):
        payload = _template_payload(match.group(0))
        if payload is None:
            continue
        fields.extend(_card_fields(payload, match.start()))
        if len(fields) >= APPLY_MAX_FIELDS:
            break
    return fields[:APPLY_MAX_FIELDS]


def _fields_from_html(html_text: str) -> tuple[ApplyFormField, ...]:
    parser = _QuestionParser(_line_offsets(html_text))
    parser.feed(html_text)
    parser.close()
    items = sorted(parser.items + _card_template_fields(html_text), key=lambda item: item[0])
    return tuple(field for _, field in items[:APPLY_MAX_FIELDS])


def inspect(client: PoliteHttpClient, url: str) -> AtsInspection:
    """Fetch the Lever application form for ``url``."""
    try:
        html_text = client.get_text(apply_page_url(url))
    except FetchError as exc:
        raise AtsFetchError(f"lever inspect failed: {exc}") from exc
    return AtsInspection(fields=_fields_from_html(html_text))
