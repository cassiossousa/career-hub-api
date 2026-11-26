"""Greenhouse job-board API adapter.

Public endpoints (no auth):
- inspect: ``GET boards-api.greenhouse.io/v1/boards/{board}/jobs/{id}?questions=true``
- submit:  ``POST boards-api.greenhouse.io/v1/boards/{board}/jobs/{id}`` multipart

Job URLs look like ``https://boards.greenhouse.io/{board}/jobs/{id}`` (also
``job-boards.greenhouse.io`` and ``boards.eu.greenhouse.io``).
"""

from __future__ import annotations

from collections.abc import Mapping
from urllib.parse import urlparse

import httpx

from job_tracker_api.domain.apply_forms import (
    ApplyFormField,
    ApplyFormFieldKind,
    AtsFile,
    AtsInspection,
    AtsSubmitResult,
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


def _options(raw_values: object) -> tuple[str, ...]:
    if not isinstance(raw_values, list):
        return ()
    options: list[str] = []
    for item in raw_values[:_MAX_OPTIONS]:
        if isinstance(item, dict):
            label = item.get("label") or item.get("value")
            if label is not None:
                options.append(str(label))
        elif item is not None:
            options.append(str(item))
    return tuple(options)


def _fields_from_questions(payload: object) -> tuple[ApplyFormField, ...]:
    if not isinstance(payload, dict):
        raise AtsFetchError("greenhouse inspect returned a non-object payload")
    questions = payload.get("questions")
    if not isinstance(questions, list):
        return ()
    fields: list[ApplyFormField] = []
    for q_index, question in enumerate(questions):
        if not isinstance(question, dict):
            continue
        label = str(question.get("label") or f"Question {q_index + 1}")
        required = bool(question.get("required"))
        raw_fields = question.get("fields")
        if not isinstance(raw_fields, list) or not raw_fields:
            fields.append(
                ApplyFormField(
                    key=f"question_{q_index}",
                    label=label,
                    kind=ApplyFormFieldKind.TEXT,
                    required=required,
                )
            )
            continue
        for f_index, raw in enumerate(raw_fields):
            if not isinstance(raw, dict):
                continue
            name = raw.get("name")
            key = str(name) if name else f"question_{q_index}_{f_index}"
            fields.append(
                ApplyFormField(
                    key=key,
                    label=label,
                    kind=_field_kind(raw.get("type")),
                    required=required,
                    options=_options(raw.get("values")),
                )
            )
    return tuple(fields[:200])


def inspect(client: PoliteHttpClient, url: str) -> AtsInspection:
    """Fetch the Greenhouse application form for ``url``."""
    board, job_id = job_coords(url)
    try:
        payload = client.get_json(f"{_api_url(board, job_id)}?questions=true")
    except FetchError as exc:
        raise AtsFetchError(f"greenhouse inspect failed: {exc}") from exc
    return AtsInspection(fields=_fields_from_questions(payload))


def submit(
    client: PoliteHttpClient,
    url: str,
    *,
    answers: Mapping[str, str],
    files: Mapping[str, AtsFile],
) -> AtsSubmitResult:
    """Submit the application as multipart form data.

    Answer values matching a generated file name become file parts; every
    other answer is a regular form field.
    """
    board, job_id = job_coords(url)
    form: dict[str, str] = {}
    multipart_files: dict[str, tuple[str, str, bytes]] = {}
    for key, value in answers.items():
        attachment = files.get(value)
        if attachment is not None:
            multipart_files[key] = (
                attachment.filename,
                attachment.content_type,
                attachment.data,
            )
        else:
            form[key] = value
    try:
        response = client.post_multipart(_api_url(board, job_id), form=form, files=multipart_files)
    except FetchError as exc:
        raise AtsFetchError(f"greenhouse submit failed: {exc}") from exc
    return AtsSubmitResult(submitted=True, confirmation=_confirmation(response))


def _confirmation(response: httpx.Response) -> str | None:
    try:
        payload = response.json()
    except ValueError:
        return f"HTTP {response.status_code}"
    if isinstance(payload, dict):
        for key in ("message", "status", "confirmation"):
            value = payload.get(key)
            if isinstance(value, str) and value:
                return value[:200]
    return f"HTTP {response.status_code}"
