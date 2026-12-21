"""Banned-typography validation for portfolio content.

AI giveaway characters are rejected on the write path only; reads keep
tolerating legacy stored content. Lives outside ``portfolio.py`` to keep
that module under the length gate.
"""

from __future__ import annotations

import re
from collections.abc import Iterator, Mapping
from typing import TYPE_CHECKING

from job_tracker_api.domain.validation import DomainValidationError

if TYPE_CHECKING:
    from job_tracker_api.domain.portfolio import PortfolioContent

# AI-typography giveaways banned from stored portfolio prose: dash
# codepoints U+2010-U+2015, ellipsis U+2026, curly quotes U+2018/U+2019/
# U+201C/U+201D. Content uses plain "-" and straight quotes only;
# accented letters stay legal for pt-BR text.
BANNED_TYPOGRAPHY = re.compile(r"[\u2010-\u2015\u2026\u2018\u2019\u201C\u201D]")


def _content_children(node: object, trail: str) -> Iterator[tuple[object, str]]:
    if isinstance(node, Mapping):
        for key, item in node.items():
            yield item, f"{trail}.{key}" if trail else str(key)
    elif isinstance(node, list):
        for index, item in enumerate(node):
            yield item, f"{trail}[{index}]"


def _iter_content_text(value: object, trail: str = "") -> Iterator[tuple[str, str]]:
    stack = [(value, trail)]
    while stack:
        node, node_trail = stack.pop()
        if isinstance(node, str):
            yield node_trail, node
        else:
            stack.extend(_content_children(node, node_trail))


def assert_no_banned_typography(content: PortfolioContent) -> None:
    """Reject AI-typography giveaways anywhere in portfolio text."""
    for trail, text in _iter_content_text(content.to_dict()):
        match = BANNED_TYPOGRAPHY.search(text)
        if match is None:
            continue
        code = f"U+{ord(match[0]):04X}"
        raise DomainValidationError(f"{trail or 'content'} contains banned typography {code}")
