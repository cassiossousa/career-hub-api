"""README parsing + repo normalization for the GitHub projects feed.

Pure functions ported 1:1 from career-hub's ``githubMapper.ts`` /
``sync-github-projects.mjs``: YAML frontmatter overrides ``##`` section
extraction which overrides repo-metadata fallbacks. See
``.agents/context/0041-public-github-projects.md``.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass

import yaml

from job_tracker_api.domain.github_projects import NON_TECH_TOPICS, GithubProject, GithubRepo
from job_tracker_api.infrastructure.logging import get_logger

logger = get_logger(__name__)

_SECTION_RE_TEMPLATE = r"##\s+{title}[\s\S]*?(?=\n##\s|$)"
_BULLET_RE = re.compile(r"^- (.*)", re.MULTILINE)
_FRONTMATTER_RE = re.compile(r"\A---[ \t]*\r?\n(.*?)\r?\n---[ \t]*\r?\n?", re.DOTALL)
_HEADING_RE = re.compile(r"^#\s")
_MD_LINK_RE = re.compile(r"\[[^\]]*\]\(([^)]*)\)")
# README locale switchers ("[English](README.md) | [Português](README.pt-BR.md)")
# are navigation, not prose — every link target is a README variant and no
# other text remains once links are removed.
_README_LINK_RE = re.compile(r"readme", re.IGNORECASE)


def _frontmatter(text: str, repo_name: str | None = None) -> tuple[Mapping[str, object], str]:
    """Split a leading ``---`` YAML block; returns (data, remaining markdown)."""
    match = _FRONTMATTER_RE.match(text)
    if match is None:
        return {}, text
    try:
        data = yaml.safe_load(match.group(1))
    except yaml.YAMLError as exc:
        logger.warning(
            "README frontmatter failed YAML parsing; falling back to sections/repo metadata",
            repo_name=repo_name,
            error=str(exc),
        )
        data = None
    if not isinstance(data, dict):
        if data is not None:
            logger.warning(
                "README frontmatter is not a mapping; ignoring it",
                repo_name=repo_name,
            )
        data = {}
    return data, text[match.end() :]


def _section(content: str, title: str) -> str | None:
    match = re.search(_SECTION_RE_TEMPLATE.format(title=re.escape(title)), content, re.IGNORECASE)
    return match.group(0) if match else None


def _bullets(section: str | None) -> tuple[str, ...] | None:
    if section is None:
        return None
    items = tuple(match.group(1).strip() for match in _BULLET_RE.finditer(section))
    return items or None


def _technologies_from_section(section: str | None) -> tuple[str, ...] | None:
    bullets = _bullets(section)
    if bullets is None:
        return None
    cleaned = tuple(re.sub(r"\*\*", "", line).split(":", 1)[0].strip() for line in bullets)
    return cleaned or None


def _remove_top_heading(markdown: str) -> str:
    lines = markdown.split("\n")
    i = 0
    while i < len(lines) and lines[i].strip() == "":
        i += 1
    if i < len(lines) and _HEADING_RE.match(lines[i].lstrip("\ufeff")):
        del lines[i]
    return "\n".join(lines).strip()


def _is_locale_switcher(line: str) -> bool:
    targets = _MD_LINK_RE.findall(line)
    if not targets or not all(_README_LINK_RE.search(target) for target in targets):
        return False
    remainder = _MD_LINK_RE.sub("", line)
    return not remainder.replace("|", "").strip()


def _description(content: str) -> str | None:
    for line in content.split("\n"):
        trimmed = line.strip()
        if not trimmed:
            continue
        if trimmed.startswith("## "):
            break
        if trimmed.startswith("# ") or _is_locale_switcher(trimmed):
            continue
        return trimmed
    return None


def _str_field(data: Mapping[str, object], key: str) -> str | None:
    value = data.get(key)
    return value if isinstance(value, str) else None


def _str_list_field(data: Mapping[str, object], key: str) -> tuple[str, ...] | None:
    value = data.get(key)
    if isinstance(value, list) and all(isinstance(item, str) for item in value):
        return tuple(value)
    return None


def _bool_field(data: Mapping[str, object], key: str) -> bool | None:
    value = data.get(key)
    return value if isinstance(value, bool) else None


@dataclass(frozen=True, slots=True)
class ParsedReadme:
    title: str | None = None
    demo: str | None = None
    description: str | None = None
    technologies: tuple[str, ...] | None = None
    summary: tuple[str, ...] | None = None
    highlights: tuple[str, ...] | None = None
    category: str | None = None
    featured: bool | None = None


def parse_readme(readme: str | None, repo_name: str | None = None) -> ParsedReadme:
    """Port of ``parseReadme`` in githubMapper.ts.

    ``??`` semantics are preserved: an explicit frontmatter value — even an
    empty list — wins over section extraction. ``repo_name`` only labels
    warnings when frontmatter parsing fails.
    """
    if not readme:
        return ParsedReadme()
    data, raw_content = _frontmatter(readme, repo_name)
    content = _remove_top_heading(raw_content.strip())

    def pick(key: str, fallback: tuple[str, ...] | None) -> tuple[str, ...] | None:
        value = _str_list_field(data, key)
        return value if value is not None else fallback

    tech_section = _section(content, "Tech Stack")
    return ParsedReadme(
        title=_str_field(data, "title"),
        demo=_str_field(data, "demo"),
        description=_description(content),
        technologies=pick("technologies", _technologies_from_section(tech_section)),
        summary=pick("summary", _bullets(_section(content, "Project Summary"))),
        highlights=pick("highlights", _bullets(_section(content, "Architecture Highlights"))),
        category=_str_field(data, "category"),
        featured=_bool_field(data, "featured"),
    )


def readme_declared_locales(
    readme: str | None, repo_name: str | None = None
) -> dict[str, str] | None:
    """Frontmatter ``locales:`` map (locale -> README path), or None.

    Lets a README declare its localized variants explicitly, e.g.::

        locales:
          pt-BR: docs/README.pt.md

    A present-but-malformed value returns None so callers fall back to the
    ``README.<locale>.md`` filename convention.
    """
    if not readme:
        return None
    data, _ = _frontmatter(readme, repo_name)
    value = data.get("locales")
    if not isinstance(value, dict):
        return None
    items = {
        key: item for key, item in value.items() if isinstance(key, str) and isinstance(item, str)
    }
    return items or None


def _extract_stack(repo: GithubRepo) -> tuple[str, ...]:
    stack: list[str] = []
    if repo.language:
        stack.append(repo.language)
    stack.extend(topic for topic in repo.topics if topic not in NON_TECH_TOPICS)
    return tuple(dict.fromkeys(stack))


def _coalesce[T](value: T | None, fallback: T) -> T:
    return fallback if value is None else value


def _strip_or_none(value: str | None) -> str | None:
    return value.strip() if value else None


def _present_or_none(value: str | None) -> str | None:
    return value or None


def _repo_description(repo: GithubRepo) -> str:
    return repo.description or ""


def _merge_localized(base: ParsedReadme, localized: ParsedReadme) -> ParsedReadme:
    """Overlay localized editorial fields; repo facts stay locale-neutral.

    ``title``/``description``/``summary``/``highlights`` resolve per locale
    with per-field fallback to the base README; ``demo``/``technologies``/
    ``category``/``featured`` always come from the base parse.
    """
    return ParsedReadme(
        title=_coalesce(localized.title, base.title),
        demo=base.demo,
        description=_coalesce(localized.description, base.description),
        technologies=base.technologies,
        summary=_coalesce(localized.summary, base.summary),
        highlights=_coalesce(localized.highlights, base.highlights),
        category=base.category,
        featured=base.featured,
    )


def normalize_repo(
    repo: GithubRepo, readme: str | None, localized_readme: str | None = None
) -> GithubProject:
    """Port of ``normalizeGithubRepo`` in githubMapper.ts.

    ``localized_readme`` (e.g. ``README.pt-BR.md``) overlays the editorial
    fields of the base parse; absent fields fall back per-field.
    """
    parsed = parse_readme(readme, repo_name=repo.name)
    if localized_readme:
        parsed = _merge_localized(parsed, parse_readme(localized_readme, repo_name=repo.name))
    homepage = _strip_or_none(repo.homepage)
    return GithubProject(
        slug=repo.name,
        title=_coalesce(parsed.title, repo.name),
        description=_coalesce(parsed.description, _repo_description(repo)),
        repo_url=repo.html_url,
        demo_url=_coalesce(parsed.demo, _present_or_none(homepage)),
        stars=repo.stargazers_count or None,
        technologies=_coalesce(parsed.technologies, _extract_stack(repo)),
        summary=_coalesce(parsed.summary, ()),
        highlights=_coalesce(parsed.highlights, ()),
        topics=repo.topics,
        category=parsed.category,
        featured=_coalesce(parsed.featured, repo.is_featured),
    )
