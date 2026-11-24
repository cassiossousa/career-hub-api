"""Deterministic job-area classification from posting text.

Scrapers rarely emit a structured ``area``; without one every ingested
job lands on ``JobArea.OTHER`` and fails any area whitelist. This module
classifies area from the title first (broad keywords, including generic
"developer" -> FULLSTACK and management titles) and falls back to the
description with a narrower set of distinctive tech needles — generic
terms like "api"/"java"/"sql" would misclassify nearly every posting.
Pure stdlib, no clock; identical inputs always produce the same area.
"""

from __future__ import annotations

import re
import unicodedata

from job_tracker_api.domain.job_types import JobArea


def _fold(text: str) -> str:
    """Lowercase and strip accents so 'Back-End'/'BACKEND'/'Pleno' match."""
    decomposed = unicodedata.normalize("NFKD", text)
    return "".join(ch for ch in decomposed if not unicodedata.combining(ch)).lower()


def _compile(needle: str) -> re.Pattern[str]:
    """Word-ish bounded match: 'qa' must not hit 'qualidade' or 'qatar'."""
    return re.compile(r"(?<![a-z0-9])" + re.escape(_fold(needle)) + r"(?![a-z0-9])")


# Ordered: first matching area wins. Title pass is broad — titles are
# short and specific, so generic needles are safe there.
_TITLE_RULES: tuple[tuple[JobArea, tuple[str, ...]], ...] = (
    (
        JobArea.MOBILE,
        ("android", "ios", "mobile", "flutter", "react native", "swift", "kotlin", "xamarin"),
    ),
    (JobArea.QA, ("qa", "quality assurance", "sdet", "testador", "analista de teste")),
    (
        JobArea.DEVOPS,
        (
            "devops",
            "devsecops",
            "sre",
            "site reliability",
            "cloud",
            "aws",
            "azure",
            "gcp",
            "kubernetes",
            "k8s",
            "docker",
            "terraform",
            "infraestrutura",
            "platform engineer",
        ),
    ),
    (
        JobArea.DATA,
        (
            "data",
            "dados",
            "analytics",
            "analista de dados",
            "cientista de dados",
            "data scientist",
            "data engineer",
            "business intelligence",
            "machine learning",
            "sql",
            "dbt",
            "etl",
        ),
    ),
    (
        JobArea.FRONTEND,
        (
            "frontend",
            "front-end",
            "front end",
            "react",
            "vue",
            "angular",
            "svelte",
            "html",
            "css",
            "javascript",
            "typescript",
            "next.js",
            "nuxt",
        ),
    ),
    (JobArea.FULLSTACK, ("fullstack", "full-stack", "full stack")),
    (
        JobArea.BACKEND,
        (
            "backend",
            "back-end",
            "back end",
            "desenvolvimento back",
            ".net",
            "java",
            "python",
            "node",
            "node.js",
            "golang",
            "rust",
            "c#",
            "php",
            "ruby",
            "laravel",
            "spring",
            "django",
            "flask",
            "api",
            "servidor",
        ),
    ),
    # Generic software titles land on FULLSTACK — the closest "unspecified
    # software role" bucket — so tech postings are not dumped into OTHER.
    (
        JobArea.FULLSTACK,
        (
            "desenvolvedor",
            "developer",
            "software engineer",
            "engenheiro de software",
            "programador",
        ),
    ),
    (
        JobArea.MANAGEMENT,
        (
            "gerente",
            "gestor",
            "coordenador",
            "product owner",
            "product manager",
            "scrum master",
            "engineering manager",
            "tech lead",
            "lider de",
            "head de",
        ),
    ),
)

# Description pass: only distinctive needles. Incidental mentions of
# "java"/"api"/"sql"/"dados" appear in almost every posting body.
_DESCRIPTION_RULES: tuple[tuple[JobArea, tuple[str, ...]], ...] = (
    (
        JobArea.MOBILE,
        ("android", "ios", "flutter", "react native", "swift", "kotlin", "xamarin"),
    ),
    (JobArea.QA, ("quality assurance", "sdet", "automacao de testes", "testes automatizados")),
    (
        JobArea.DEVOPS,
        (
            "devops",
            "kubernetes",
            "k8s",
            "docker",
            "terraform",
            "aws",
            "azure",
            "site reliability",
        ),
    ),
    (
        JobArea.DATA,
        (
            "data scientist",
            "data engineer",
            "machine learning",
            "business intelligence",
            "analytics engineer",
            "dbt",
        ),
    ),
    (
        JobArea.FRONTEND,
        (
            "frontend",
            "front-end",
            "front end",
            "react",
            "vue",
            "angular",
            "svelte",
            "javascript",
            "typescript",
            "next.js",
            "nuxt",
        ),
    ),
    (JobArea.FULLSTACK, ("fullstack", "full-stack", "full stack")),
    (
        JobArea.BACKEND,
        (
            "backend",
            "back-end",
            "back end",
            ".net",
            "golang",
            "rust",
            "c#",
            "laravel",
            "spring framework",
            "django",
            "flask",
            "node.js",
        ),
    ),
)

_TITLE_PATTERNS = tuple(
    (area, tuple(_compile(n) for n in needles)) for area, needles in _TITLE_RULES
)
_DESCRIPTION_PATTERNS = tuple(
    (area, tuple(_compile(n) for n in needles)) for area, needles in _DESCRIPTION_RULES
)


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
    folded_title = _fold(title)
    area = _first_match(folded_title, _TITLE_PATTERNS)
    if area is not None:
        return area
    folded_body = _fold(f"{title} {description}")
    return _first_match(folded_body, _DESCRIPTION_PATTERNS) or JobArea.OTHER
