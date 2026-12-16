"""Streaming parser for standard Lever apply-form questions.

Collects ``.application-question`` blocks (resume, name, email, EEO selects,
consent excluded) into ``(offset, ApplyFormField)`` items. Custom ``cards[]``
questions are skipped here — the ``baseTemplate`` JSON pass in ``lever``
covers them. Pop-time propagation lives in ``leveremit``.
"""

from __future__ import annotations

import re
from html.parser import HTMLParser

from job_tracker_api.domain.apply_forms import (
    ApplyFormField,
    ApplyFormFieldKind,
)
from job_tracker_api.infrastructure.ats import leveremit
from job_tracker_api.infrastructure.ats.leveremit import _Control, _Frame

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
                leveremit.propagate(self, popped)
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
