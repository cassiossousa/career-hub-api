"""Browser-extension fill types: the plan payload and progress reports.

The fill extension drives the employer's application form in the user's
own browser — it never submits. ``ApplyFillPlan`` is what the API hands
the extension (or a human doing copy-paste) before filling starts:
the run, the resolved apply URL, and a flat canonical-slot value map.
``FillReport`` is the progress document the extension posts back as it
walks the wizard, stored under ``apply_runs.result.fillReport``.
See ``.agents/context/0039-apply-fill-extension.md``.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field

from job_tracker_api.domain.apply_forms import (
    clean_form_field_texts,
)
from job_tracker_api.domain.apply_runs import ApplyRun
from job_tracker_api.domain.validation import (
    DomainValidationError,
    clean_optional_text,
)

FILL_REPORT_MAX_FIELDS = 200
FILL_FIELD_REASON_MAX_LENGTH = 300
FILL_BLOCKER_MAX_LENGTH = 500
FILL_URL_MAX_LENGTH = 2000
FILL_MAX_PAGES = 100


@dataclass(frozen=True, slots=True)
class FillFieldReport:
    """Outcome for one form field the extension attempted."""

    key: str
    label: str
    reason: str | None = None

    def __post_init__(self) -> None:
        key, label = clean_form_field_texts(self.key, self.label)
        object.__setattr__(self, "key", key)
        object.__setattr__(self, "label", label)
        object.__setattr__(
            self,
            "reason",
            clean_optional_text(
                self.reason, field="missed reason", max_length=FILL_FIELD_REASON_MAX_LENGTH
            ),
        )

    def to_json(self) -> dict[str, object]:
        payload: dict[str, object] = {"key": self.key, "label": self.label}
        if self.reason is not None:
            payload["reason"] = self.reason
        return payload


@dataclass(frozen=True, slots=True)
class FillReport:
    """Extension progress: which fields were filled vs left for the human."""

    filled: tuple[FillFieldReport, ...] = ()
    missed: tuple[FillFieldReport, ...] = ()
    done: bool = False
    blocker: str | None = None
    page_count: int = 0
    current_url: str | None = None

    def __post_init__(self) -> None:
        if len(self.filled) + len(self.missed) > FILL_REPORT_MAX_FIELDS:
            raise DomainValidationError(
                f"fill report must cover at most {FILL_REPORT_MAX_FIELDS} fields"
            )
        if isinstance(self.page_count, bool) or not 0 <= self.page_count <= FILL_MAX_PAGES:
            raise DomainValidationError(f"page_count must be between 0 and {FILL_MAX_PAGES}")
        object.__setattr__(
            self,
            "blocker",
            clean_optional_text(self.blocker, field="blocker", max_length=FILL_BLOCKER_MAX_LENGTH),
        )
        object.__setattr__(
            self,
            "current_url",
            clean_optional_text(
                self.current_url, field="current_url", max_length=FILL_URL_MAX_LENGTH
            ),
        )

    def to_json(self) -> dict[str, object]:
        return {
            "filled": [item.to_json() for item in self.filled],
            "missed": [item.to_json() for item in self.missed],
            "done": self.done,
            "blocker": self.blocker,
            "pageCount": self.page_count,
            "currentUrl": self.current_url,
        }


@dataclass(frozen=True, slots=True)
class ApplyFillPlan:
    """Everything a fill consumer needs for one run.

    ``slots`` maps canonical slot names (``first_name``, ``email``, …) to
    resolved values; ``run.form_fields``/``run.proposed_answers`` carry the
    inspected-form view used for copy-paste review.
    """

    run: ApplyRun
    apply_url: str
    slots: Mapping[str, str] = field(default_factory=dict)
