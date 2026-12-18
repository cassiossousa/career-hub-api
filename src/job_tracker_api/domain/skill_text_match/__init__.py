"""Deterministic skill-phrase matcher over resume text.

Compiles the technical-skill catalog (canonical ``name`` plus every per-locale
``labels`` value) into phrase matchers and scans Work Experience / Projects
text for whole-token/phrase occurrences. Matching is case-insensitive and
punctuation-aware: ``Node.js``, ``C#``, ``C++``, ``.NET`` and ``CI/CD`` are
single tokens, while ``Java`` never matches inside ``JavaScript``.

Design notes:

- Tokens split on whitespace and edge punctuation; ``-`` is a separator so
  ``full-stack`` and ``full stack`` normalize identically. Internal ``.``,
  ``#``, ``+``, ``/``, ``@``, ``_`` are preserved.
- Matching consumes tokens left-to-right, longest phrase first, so
  ``Spring Boot`` does not also credit a separate ``Spring`` skill.
- A single-token phrase that starts with ``.`` also matches a token ending
  with it, so ``.NET`` credits ``ASP.NET``.
- The matcher input is a flat list of phrases per skill, so a future
  ``aliases`` catalog column slots in without call-site changes.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass, field

from job_tracker_api.domain.skills import TechnicalSkill

# Anything except whitespace and edge punctuation forms a token. ``-`` and the
# dashes are separators; tech punctuation (``. # + / @ _ ~``) stays internal.
_TOKEN_RE = re.compile("[^\\s\"'\\u201c\\u201d\\u2018\\u2019()\\[\\]{}<>,;:!?*`~\\u2014\\u2013-]+")


def _tokenize(text: str) -> list[str]:
    tokens: list[str] = []
    for raw in _TOKEN_RE.findall(text):
        token = raw.rstrip(".").casefold()
        if token:
            tokens.append(token)
    return tokens


def _phrase_tokens(phrase: str) -> tuple[str, ...]:
    return tuple(_tokenize(phrase))


@dataclass(frozen=True, slots=True)
class _PhraseEntry:
    """One normalized phrase mapped to catalog positions it evidences."""

    tokens: tuple[str, ...]
    positions: tuple[int, ...]


@dataclass(frozen=True, slots=True)
class SkillPhraseMatcher:
    """Compiled catalog matcher; ``match`` returns evidenced skills in order."""

    _order: tuple[TechnicalSkill, ...] = field(repr=False)
    _by_first_token: dict[str, tuple[_PhraseEntry, ...]] = field(repr=False)
    _dot_entries: tuple[_PhraseEntry, ...] = field(repr=False)

    def match(self, text: str) -> tuple[TechnicalSkill, ...]:
        """Return catalog skills evidenced by ``text``, in catalog order."""
        tokens = _tokenize(text)
        hits: set[int] = set()
        index = 0
        while index < len(tokens):
            entry, consumed = self._match_at(tokens, index)
            if entry is not None:
                hits.update(entry.positions)
            index += consumed
        return tuple(skill for position, skill in enumerate(self._order) if position in hits)

    def _match_at(self, tokens: list[str], index: int) -> tuple[_PhraseEntry | None, int]:
        """Longest phrase match at ``index``; ``(None, 1)`` advances one token."""
        for entry in self._by_first_token.get(tokens[index], ()):
            if self._entry_matches(entry, tokens, index):
                return entry, len(entry.tokens)
        for entry in self._dot_entries:
            if tokens[index].endswith(entry.tokens[0]):
                return entry, 1
        return None, 1

    @staticmethod
    def _entry_matches(entry: _PhraseEntry, tokens: list[str], index: int) -> bool:
        if index + len(entry.tokens) > len(tokens):
            return False
        return tuple(tokens[index : index + len(entry.tokens)]) == entry.tokens


def _collect_phrases(
    ordered: tuple[TechnicalSkill, ...],
) -> dict[tuple[str, ...], set[int]]:
    """Map each normalized phrase to the catalog positions it evidences."""
    positions = {id(skill): index for index, skill in enumerate(ordered)}
    phrases: dict[tuple[str, ...], set[int]] = {}
    for skill in ordered:
        seen: set[tuple[str, ...]] = set()
        for surface in (skill.name, *skill.labels.values()):
            tokens = _phrase_tokens(surface)
            if not tokens or tokens in seen:
                continue
            seen.add(tokens)
            phrases.setdefault(tokens, set()).add(positions[id(skill)])
    return phrases


def _bucket_entries(
    phrases: dict[tuple[str, ...], set[int]],
) -> tuple[dict[str, list[_PhraseEntry]], list[_PhraseEntry]]:
    """Split phrases into first-token buckets and dot-suffix entries."""
    by_first: dict[str, list[_PhraseEntry]] = {}
    dot_entries: list[_PhraseEntry] = []
    for tokens, hit_positions in phrases.items():
        entry = _PhraseEntry(tokens=tokens, positions=tuple(sorted(hit_positions)))
        if len(tokens) == 1 and tokens[0].startswith("."):
            dot_entries.append(entry)
        else:
            by_first.setdefault(tokens[0], []).append(entry)
    return by_first, dot_entries


def compile_skill_matcher(skills: Iterable[TechnicalSkill]) -> SkillPhraseMatcher:
    """Compile catalog skills into a phrase matcher.

    Each skill contributes its canonical ``name`` plus every per-locale
    ``labels`` value as match phrases. Skills with no usable phrase are
    silently unmatchable.
    """
    ordered = tuple(skills)
    by_first, dot_entries = _bucket_entries(_collect_phrases(ordered))
    # Longest phrases first so "Spring Boot" wins over "Spring" at a position.
    frozen = {
        first: tuple(sorted(entries, key=lambda e: len(e.tokens), reverse=True))
        for first, entries in by_first.items()
    }
    return SkillPhraseMatcher(
        _order=ordered,
        _by_first_token=frozen,
        _dot_entries=tuple(dot_entries),
    )
