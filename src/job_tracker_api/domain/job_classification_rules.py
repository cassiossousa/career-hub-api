"""Area-classification keyword rules and compiled patterns.

Split from ``job_classification.py`` to keep the matching logic under
the module length cap. Title rules are broad (titles are short and
specific); description rules use only distinctive needles — generic
terms like "api"/"java"/"sql" would misclassify nearly every posting.
"""

from __future__ import annotations

import re
import unicodedata

from job_tracker_api.domain.job_types import JobArea


def fold_text(text: str) -> str:
    """Lowercase and strip accents so 'Back-End'/'BACKEND'/'Pleno' match."""
    decomposed = unicodedata.normalize("NFKD", text)
    return "".join(ch for ch in decomposed if not unicodedata.combining(ch)).lower()


def _compile(needle: str) -> re.Pattern[str]:
    """Word-ish bounded match: 'qa' must not hit 'qualidade' or 'qatar'."""
    return re.compile(r"(?<![a-z0-9])" + re.escape(fold_text(needle)) + r"(?![a-z0-9])")


# Ordered: first matching area wins.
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

TITLE_PATTERNS = tuple(
    (area, tuple(_compile(n) for n in needles)) for area, needles in _TITLE_RULES
)
DESCRIPTION_PATTERNS = tuple(
    (area, tuple(_compile(n) for n in needles)) for area, needles in _DESCRIPTION_RULES
)
