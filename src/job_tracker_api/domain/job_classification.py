"""Deterministic job-area classification from posting text.

Scrapers rarely emit a structured ``area``; without one every ingested
job lands on ``JobArea.OTHER`` and fails any area whitelist. This module
classifies area from the title first (broad keywords, including generic
"developer" -> FULLSTACK and management titles) and falls back to the
description with a narrower set of distinctive tech needles — generic
terms like "api"/"java"/"sql" would misclassify nearly every posting.
Pure stdlib, no clock; identical inputs always produce the same area.
Keyword rules live in ``job_classification_rules``.
"""

from __future__ import annotations

import re

from job_tracker_api.domain.job_classification_rules import (
    DESCRIPTION_PATTERNS,
    TITLE_PATTERNS,
    fold_text,
)
from job_tracker_api.domain.job_types import JobArea


def _first_match(
    text: str, rules: tuple[tuple[JobArea, tuple[re.Pattern[str], ...]], ...]
) -> JobArea | None:
    for area, patterns in rules:
        if any(pattern.search(text) for pattern in patterns):
            return area
    return None


def classify_area(title: str, description: str = "") -> JobArea:
    """Classify a posting's area; ``OTHER`` when nothing matches.

    Title rules run first on the folded title; when they find nothing the
    narrower description rules scan the folded title+description body.
    """
    folded_title = fold_text(title)
    area = _first_match(folded_title, TITLE_PATTERNS)
    if area is not None:
        return area
    folded_body = fold_text(f"{title} {description}")
    return _first_match(folded_body, DESCRIPTION_PATTERNS) or JobArea.OTHER
