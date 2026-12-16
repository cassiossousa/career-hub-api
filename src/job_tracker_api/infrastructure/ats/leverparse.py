"""Streaming parser for standard Lever apply-form questions.

Collects ``.application-question`` blocks (resume, name, email, EEO selects,
consent excluded) into ``(offset, ApplyFormField)`` items. Custom ``cards[]``
questions are skipped here — the ``baseTemplate`` JSON pass in ``lever``
covers them. Pop-time propagation lives in this module: ``handle_endtag``
pops closed elements and routes each frame to its propagator.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from html.parser import HTMLParser
from typing import NotRequired, TypedDict

from job_tracker_api.domain.apply_forms import (
    APPLY_FORM_MAX_OPTIONS,
    ApplyFormField,
    ApplyFormFieldKind,
)

_VOID_TAGS = frozenset(
    (
        "area",
        "base",
        "br",
        "col",
        "embed",
        "hr",
        "img",
        "input",
        "link",
        "meta",
        "source",
        "track",
        "wbr",
    )
)
_SKIP_INPUT_TYPES = frozenset({"hidden", "submit", "button", "image", "reset"})

_FORM_TITLE = "submit your application"
_EEO_SECTION = "Equal opportunity"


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


def _line_offsets(text: str) -> list[int]:
    offsets = [0]
    for match in re.finditer("\n", text):
        offsets.append(match.end())
    return offsets


class _QuestionParser(HTMLParser):
    """Collects standard Lever questions (``.application-question`` blocks).

    Card questions are skipped — their ``cards[...]`` controls are covered
    by the ``baseTemplate`` JSON pass. Consent blocks carry no
    ``.application-label`` and are skipped for the same reason.
    """

    def __init__(self, line_offsets: list[int]) -> None:
        super().__init__(convert_charrefs=True)
        self._line_offsets = line_offsets
        self.stack: list[_Frame] = []
        self.section: str | None = None
        self.items: list[tuple[int, ApplyFormField]] = []

    # -- stack helpers -------------------------------------------------

    def _position(self) -> int:
        lineno, col = self.getpos()
        index = lineno - 1
        base = self._line_offsets[index] if index < len(self._line_offsets) else 0
        return base + col

    def enclosing(self, kind: str) -> _Frame | None:
        for frame in reversed(self.stack):
            if frame.kind == kind:
                return frame
        return None

    def _in_question(self) -> bool:
        return self.enclosing("question") is not None

    def _push(self, tag: str, classes: frozenset[str], kind: str, offset: int) -> _Frame:
        frame = _Frame(tag, classes, kind, offset)
        self.stack.append(frame)
        return frame

    # -- HTMLParser callbacks -------------------------------------------

    @staticmethod
    def _marker_kind(classes: frozenset[str]) -> str | None:
        if "application-label" in classes:
            return "label"
        if "application-field" in classes:
            return "field"
        return None

    @classmethod
    def _class_kind(cls, tag: str, classes: frozenset[str], data_qa: str) -> str | None:
        """Frame kind for class-driven containers (question/label/field/h4)."""
        if tag == "h4":
            return "other" if "card-name" in data_qa else "h4"
        if "application-question" in classes and tag in {"li", "div"}:
            return "question"
        return cls._marker_kind(classes)

    def _option_parent_is_select(self) -> bool:
        return bool(self.stack) and self.stack[-1].kind == "select"

    def _control_kind(self, tag: str) -> str | None:
        """Frame kind for select/option controls nested in a question."""
        if tag == "select" and self._in_question():
            return "select"
        if tag == "option" and self._option_parent_is_select():
            return "option"
        return None

    def _prime_control(self, frame: _Frame, kind: str, attrs: dict[str, str | None]) -> None:
        if kind == "select":
            self._control_for_select(frame, attrs)
        elif kind == "option":
            frame.value = attrs.get("value")

    def _push_fallback(
        self,
        tag: str,
        classes: frozenset[str],
        offset: int,
        attrs: dict[str, str | None],
    ) -> None:
        if tag in {"input", "textarea"} and self._in_question():
            self._maybe_control(tag, attrs)
            if tag == "textarea":
                self._push(tag, classes, "other", offset)
        elif tag not in _VOID_TAGS:
            self._push(tag, classes, "other", offset)

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attr_map = dict(attrs)
        raw_class = attr_map.get("class") or ""
        classes = frozenset(raw_class.split())
        offset = self._position()
        kind = self._class_kind(tag, classes, attr_map.get("data-qa") or "")
        if kind is None:
            kind = self._control_kind(tag)
        if kind is not None:
            frame = self._push(tag, classes, kind, offset)
            self._prime_control(frame, kind, attr_map)
        else:
            self._push_fallback(tag, classes, offset, attr_map)

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self.handle_starttag(tag, attrs)
        self.handle_endtag(tag)

    def handle_endtag(self, tag: str) -> None:
        for index in range(len(self.stack) - 1, -1, -1):
            if self.stack[index].tag == tag:
                popped = self.stack[index:]
                del self.stack[index:]
                propagate(self, popped)
                return

    def handle_data(self, data: str) -> None:
        for frame in reversed(self.stack):
            if frame.kind in {"label", "h4", "option"}:
                frame.text.append(data)
                return

    # -- control capture -------------------------------------------------

    def _field_frame(self) -> _Frame | None:
        field = self.enclosing("field")
        question = self.enclosing("question")
        if field is None or question is None:
            return None
        return field

    def _register_control(
        self, frame: _Frame, name: str, kind: ApplyFormFieldKind, required: bool
    ) -> None:
        frame.control = _Control(name=name, kind=kind, required=required)

    @staticmethod
    def _input_kind(tag: str, input_type: str) -> ApplyFormFieldKind:
        if input_type == "file":
            return ApplyFormFieldKind.FILE
        if input_type == "checkbox":
            return ApplyFormFieldKind.BOOLEAN
        return ApplyFormFieldKind.TEXTAREA if tag == "textarea" else ApplyFormFieldKind.TEXT

    @staticmethod
    def _control_name(attrs: dict[str, str | None]) -> str | None:
        name = attrs.get("name")
        if not name or name.startswith("cards["):
            return None
        return name

    def _maybe_control(self, tag: str, attrs: dict[str, str | None]) -> None:
        name = self._control_name(attrs)
        if name is None:
            return
        input_type = (attrs.get("type") or "text").lower()
        if input_type in _SKIP_INPUT_TYPES:
            return
        field = self._field_frame()
        if field is None or field.control is not None:
            return
        kind = self._input_kind(tag, input_type)
        self._register_control(field, name, kind, "required" in attrs)

    def _control_for_select(self, select_frame: _Frame, attrs: dict[str, str | None]) -> None:
        name = attrs.get("name")
        if not name or name.startswith("cards["):
            return
        field = self._field_frame()
        if field is None or field.control is not None:
            return
        self._register_control(select_frame, name, ApplyFormFieldKind.SELECT, "required" in attrs)
        field.control = select_frame.control


# -- pop-time propagation -------------------------------------------------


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
