"""Pop-time propagation for the Lever apply-form parser.

``_QuestionParser.handle_endtag`` (``leverparse``) pops closed elements and
delegates here so each module stays under the 240-line gate. Functions take
the parser to reach its stack, current section, and collected items.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from typing import TYPE_CHECKING, NotRequired, TypedDict

from job_tracker_api.domain.apply_forms import (
    APPLY_FORM_MAX_OPTIONS,
    ApplyFormField,
    ApplyFormFieldKind,
)


class _Control(TypedDict):
    name: str
    kind: ApplyFormFieldKind
    required: bool
    options: NotRequired[tuple[str, ...]]


class _Frame:
    """One open element on the parser stack."""

    __slots__ = ("classes", "control", "kind", "offset", "options", "tag", "text", "value")

    def __init__(
        self,
        tag: str,
        classes: frozenset[str],
        kind: str,
        offset: int,
    ) -> None:
        self.tag = tag
        self.classes = classes
        self.kind = kind
        self.offset = offset
        self.text: list[str] = []
        self.control: _Control | None = None
        self.options: list[str] = []
        self.value: str | None = None


_FORM_TITLE = "submit your application"
_EEO_SECTION = "Equal opportunity"

if TYPE_CHECKING:
    from job_tracker_api.infrastructure.ats.leverparse import _QuestionParser


def _clean_text(raw: list[str]) -> str:
    return re.sub(r"\s+", " ", "".join(raw)).strip().strip("✱* ")


def _propagate_option(parser: _QuestionParser, frame: _Frame) -> None:
    if not frame.text:
        return
    select = parser.enclosing("select")
    # Empty-value options are placeholders ("Select ...").
    if select is not None and frame.value != "":
        select.options.append(_clean_text(frame.text))


def _propagate_select(parser: _QuestionParser, frame: _Frame) -> None:
    if frame.control is None:
        return
    options = tuple(o for o in frame.options if o)
    if options:
        frame.control["options"] = options


def _propagate_label(parser: _QuestionParser, frame: _Frame) -> None:
    if not frame.text:
        return
    question = parser.enclosing("question")
    if question is not None and not "".join(question.text).strip():
        question.text.append(_clean_text(frame.text))


def _propagate_field(parser: _QuestionParser, frame: _Frame) -> None:
    if frame.control is None:
        return
    question = parser.enclosing("question")
    if question is not None and question.control is None:
        question.control = frame.control


def _propagate_heading(parser: _QuestionParser, frame: _Frame) -> None:
    if frame.text:
        _set_section(parser, _clean_text(frame.text))


def _set_section(parser: _QuestionParser, text: str) -> None:
    lowered = text.lower()
    if lowered == _FORM_TITLE:
        parser.section = None
        return
    if any("eeo-section" in frame.classes for frame in parser.stack):
        parser.section = _EEO_SECTION
        return
    parser.section = text


def _emit_question(parser: _QuestionParser, question: _Frame) -> None:
    control = question.control
    label = "".join(question.text).strip()
    if control is None or not label:
        return
    options = tuple(control.get("options", ()))
    parser.items.append(
        (
            question.offset,
            ApplyFormField(
                key=str(control["name"]),
                label=label[:300],
                kind=control["kind"],
                required=bool(control["required"]),
                options=options[:APPLY_FORM_MAX_OPTIONS],
                section=parser.section,
            ),
        )
    )


def propagate(parser: _QuestionParser, popped: list[_Frame]) -> None:
    """Route each popped frame to its propagator, innermost last."""
    handlers: dict[str, Callable[[_QuestionParser, _Frame], None]] = {
        "option": _propagate_option,
        "select": _propagate_select,
        "label": _propagate_label,
        "field": _propagate_field,
        "h4": _propagate_heading,
        "question": _emit_question,
    }
    for frame in popped:
        handler = handlers.get(frame.kind)
        if handler is not None:
            handler(parser, frame)
