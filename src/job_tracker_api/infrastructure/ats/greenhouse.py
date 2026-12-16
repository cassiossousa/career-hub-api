"""Greenhouse job-board API adapter (inspect only).

Public endpoint (no auth):
- inspect: ``GET boards-api.greenhouse.io/v1/boards/{board}/jobs/{id}?questions=true``

Submission is always manual on the employer's site — this adapter never
POSTs. Job URLs look like ``https://boards.greenhouse.io/{board}/jobs/{id}``
(also ``job-boards.greenhouse.io`` and ``boards.eu.greenhouse.io``).
"""

from __future__ import annotations

from urllib.parse import urlparse

from job_tracker_api.domain.apply_forms import (
    ApplyFormField,
    ApplyFormFieldKind,
    AtsInspection,
)
from job_tracker_api.domain.apply_runs import AtsFetchError, AtsUnsupportedError
from job_tracker_api.infrastructure.ingestion_http import FetchError, PoliteHttpClient

_API_HOST = "boards-api.greenhouse.io"
_JOB_HOSTS = ("boards.greenhouse.io", "job-boards.greenhouse.io", "boards.eu.greenhouse.io")
_MAX_OPTIONS = 100

_FIELD_TYPES: tuple[tuple[str, ApplyFormFieldKind], ...] = (
    ("file", ApplyFormFieldKind.FILE),
    ("date", ApplyFormFieldKind.DATE),
    ("multi_value_multi_select", ApplyFormFieldKind.MULTISELECT),
    ("multi_value_single_select", ApplyFormFieldKind.SELECT),
    ("select", ApplyFormFieldKind.SELECT),
    ("checkbox", ApplyFormFieldKind.BOOLEAN),
    ("textarea", ApplyFormFieldKind.TEXTAREA),
    ("text", ApplyFormFieldKind.TEXT),
)


def job_coords(url: str) -> tuple[str, str]:
    """Extract ``(board, job_id)`` from a Greenhouse job URL."""
    parsed = urlparse(url)
    host = parsed.netloc.lower()
    if not any(host == h or host.endswith(f".{h}") for h in _JOB_HOSTS):
        raise AtsUnsupportedError(f"not a Greenhouse job URL: {url}")
    parts = [part for part in parsed.path.split("/") if part]
    if len(parts) < 3 or parts[1] != "jobs":
        raise AtsUnsupportedError(f"cannot parse Greenhouse job URL: {url}")
    return parts[0], parts[2]


def _api_url(board: str, job_id: str) -> str:
    return f"https://{_API_HOST}/v1/boards/{board}/jobs/{job_id}"


def _field_kind(raw_type: object) -> ApplyFormFieldKind:
    text = str(raw_type or "").lower()
    for needle, kind in _FIELD_TYPES:
        if needle in text:
            return kind
    return ApplyFormFieldKind.UNKNOWN


def _option_label(item: object) -> str | None:
    if isinstance(item, dict):
        label = item.get("label") or item.get("value")
        return str(label) if label is not None else None
    return str(item) if item is not None else None


def _options(raw_values: object) -> tuple[str, ...]:
    if not isinstance(raw_values, list):
        return ()
    return tuple(
        label for item in raw_values[:_MAX_OPTIONS] if (label := _option_label(item)) is not None
    )


def _subfield(
    raw: dict[str, object],
    *,
    label: str,
    required: bool,
    fallback_key: str,
) -> ApplyFormField:
    name = raw.get("name")
    key = str(name) if name else fallback_key
    return ApplyFormField(
        key=key,
        label=label,
        kind=_field_kind(raw.get("type")),
        required=required,
        options=_options(raw.get("values")),
    )


def _question_fields(question: dict[str, object], q_index: int) -> list[ApplyFormField]:
    label = str(question.get("label") or f"Question {q_index + 1}")
    required = bool(question.get("required"))
    raw_fields = question.get("fields")
    if not isinstance(raw_fields, list) or not raw_fields:
        return [
            ApplyFormField(
                key=f"question_{q_index}",
                label=label,
                kind=ApplyFormFieldKind.TEXT,
                required=required,
            )
        ]
    return [
        _subfield(raw, label=label, required=required, fallback_key=f"question_{q_index}_{f_index}")
        for f_index, raw in enumerate(raw_fields)
        if isinstance(raw, dict)
    ]


def _fields_from_questions(payload: object) -> tuple[ApplyFormField, ...]:
    if not isinstance(payload, dict):
        raise AtsFetchError("greenhouse inspect returned a non-object payload")
    questions = payload.get("questions")
    if not isinstance(questions, list):
        return ()
    fields = [
        field
        for q_index, question in enumerate(questions)
        if isinstance(question, dict)
        for field in _question_fields(question, q_index)
    ]
    return tuple(fields[:200])


def inspect(client: PoliteHttpClient, url: str) -> AtsInspection:
    """Fetch the Greenhouse application form for ``url``."""
    board, job_id = job_coords(url)
    try:
        payload = client.get_json(f"{_api_url(board, job_id)}?questions=true")
    except FetchError as exc:
        raise AtsFetchError(f"greenhouse inspect failed: {exc}") from exc
    return AtsInspection(fields=_fields_from_questions(payload))
