"""Apply-form domain types: extracted fields, proposed answers, ATS gateway.

An ATS application form is reduced to ``ApplyFormField`` rows; the answer
resolver proposes a ``ProposedAnswer`` per field with provenance
(fact/resume/cover-letter/manual). ``AtsGateway`` is the protocol the
service uses to inspect forms — implementations live in
``infrastructure/ats/``. Submission is always manual: no gateway method
posts to an ATS. See ``.agents/context/0029-apply-runs.md`` and
``.agents/context/0032-manual-submit.md``.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from typing import Protocol
from urllib.parse import urlparse

from job_tracker_api.domain.validation import (
    DomainValidationError,
    clean_optional_text,
    clean_text,
)

APPLY_FORM_KEY_MAX_LENGTH = 200
APPLY_FORM_LABEL_MAX_LENGTH = 300
APPLY_FORM_MAX_OPTIONS = 100
APPLY_FORM_OPTION_MAX_LENGTH = 200
APPLY_MAX_FIELDS = 200
APPLY_MAX_ANSWERS = 200
ANSWER_VALUE_MAX_LENGTH = 2000
CONFIDENCE_MIN = 0.0
CONFIDENCE_MAX = 1.0


class ApplyFormFieldKind(StrEnum):
    """Input control kinds an ATS application form can present."""

    TEXT = "text"
    TEXTAREA = "textarea"
    SELECT = "select"
    MULTISELECT = "multiselect"
    FILE = "file"
    BOOLEAN = "boolean"
    DATE = "date"
    UNKNOWN = "unknown"


class ApplyAnswerSource(StrEnum):
    """Where a proposed answer value came from."""

    FACT = "fact"
    RESUME = "resume"
    JOB = "job"
    COVER_LETTER = "cover_letter"
    AI = "ai"
    TEMPLATE = "template"
    MANUAL = "manual"
    NONE = "none"


def clean_form_field_texts(key: str, label: str) -> tuple[str, str]:
    """Shared key/label cleaning for form-field-like records."""
    return (
        clean_text(key, field="field key", max_length=APPLY_FORM_KEY_MAX_LENGTH),
        clean_text(label, field="field label", max_length=APPLY_FORM_LABEL_MAX_LENGTH),
    )


@dataclass(frozen=True, slots=True)
class ApplyFormField:
    """One question/control extracted from an ATS application form."""

    key: str
    label: str
    kind: ApplyFormFieldKind = ApplyFormFieldKind.TEXT
    required: bool = False
    options: tuple[str, ...] = ()
    section: str | None = None

    def __post_init__(self) -> None:
        key, label = clean_form_field_texts(self.key, self.label)
        object.__setattr__(self, "key", key)
        object.__setattr__(self, "label", label)
        if not isinstance(self.kind, ApplyFormFieldKind):
            object.__setattr__(self, "kind", ApplyFormFieldKind(self.kind))
        if len(self.options) > APPLY_FORM_MAX_OPTIONS:
            raise DomainValidationError(
                f"field options must have at most {APPLY_FORM_MAX_OPTIONS} entries"
            )
        object.__setattr__(
            self,
            "options",
            tuple(
                clean_text(option, field="field option", max_length=APPLY_FORM_OPTION_MAX_LENGTH)
                for option in self.options
            ),
        )
        object.__setattr__(
            self,
            "section",
            clean_optional_text(
                self.section, field="field section", max_length=APPLY_FORM_LABEL_MAX_LENGTH
            ),
        )


@dataclass(frozen=True, slots=True)
class ProposedAnswer:
    """One proposed value for a form field, with provenance."""

    value: str
    source: ApplyAnswerSource = ApplyAnswerSource.NONE
    confidence: float = 1.0

    def __post_init__(self) -> None:
        object.__setattr__(
            self,
            "value",
            clean_text(self.value, field="answer value", max_length=ANSWER_VALUE_MAX_LENGTH),
        )
        if not isinstance(self.source, ApplyAnswerSource):
            object.__setattr__(self, "source", ApplyAnswerSource(self.source))
        if (
            isinstance(self.confidence, bool)
            or not CONFIDENCE_MIN <= self.confidence <= CONFIDENCE_MAX
        ):
            raise DomainValidationError("confidence must be between 0 and 1")


@dataclass(frozen=True, slots=True)
class AtsInspection:
    """Result of fetching an ATS application form."""

    fields: tuple[ApplyFormField, ...]

    def __post_init__(self) -> None:
        if len(self.fields) > APPLY_MAX_FIELDS:
            raise DomainValidationError(
                f"inspection returned too many fields (max {APPLY_MAX_FIELDS})"
            )


class ApplyProvider(StrEnum):
    """Detected applicant-tracking system behind a job URL."""

    GREENHOUSE = "greenhouse"
    LEVER = "lever"
    ASHBY = "ashby"
    WORKABLE = "workable"
    SMARTRECRUITERS = "smartrecruiters"
    SOLIDES = "solides"
    GENERIC = "generic"
    UNKNOWN = "unknown"


_PROVIDER_HOSTS: tuple[tuple[str, ApplyProvider], ...] = (
    ("greenhouse.io", ApplyProvider.GREENHOUSE),
    ("lever.co", ApplyProvider.LEVER),
    ("ashbyhq.com", ApplyProvider.ASHBY),
    ("workable.com", ApplyProvider.WORKABLE),
    ("smartrecruiters.com", ApplyProvider.SMARTRECRUITERS),
    # Covers ``*.vagas.solides.com.br`` job pages and ``perfil.vagas.solides.com.br``.
    ("solides.com.br", ApplyProvider.SOLIDES),
)


def detect_provider(url: str) -> ApplyProvider:
    """Map a job URL host to an ATS provider; ``UNKNOWN`` when unrecognized."""
    host = urlparse(url).netloc.lower()
    for suffix, provider in _PROVIDER_HOSTS:
        if host == suffix or host.endswith(f".{suffix}"):
            return provider
    return ApplyProvider.UNKNOWN


class AtsGateway(Protocol):
    """Provider adapters: inspect application forms.

    Implementations live in ``infrastructure/ats/`` and are wired by
    ``services/factory.py``; the service only sees this protocol.
    There is intentionally no ``submit`` — applications are always
    submitted by the human on the employer's site.
    """

    def inspect(self, provider: ApplyProvider, url: str) -> AtsInspection:
        """Fetch the application form fields for ``url``."""
        ...
