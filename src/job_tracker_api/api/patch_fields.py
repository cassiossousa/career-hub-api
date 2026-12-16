"""PATCH-body → domain-patch kwargs translation.

Nullable columns clear through ``clear_*`` flags: an explicit JSON ``null``
(``null_clears``) or a blank string (``blank_fields``) removes the value and
sets the flag, matching the domain patch contract where ``None`` means
"unchanged".
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping


def _is_none(value: object) -> bool:
    return value is None


def _is_blank(value: object) -> bool:
    return value is None or (isinstance(value, str) and not value.strip())


def _clear_when(
    data: dict[str, object],
    name: str,
    flag: str,
    should_clear: Callable[[object], bool],
) -> None:
    if name in data and should_clear(data[name]):
        del data[name]
        data[flag] = True


def apply_patch_clears(
    data: dict[str, object],
    *,
    null_clears: Mapping[str, str],
    blank_fields: Iterable[str],
) -> None:
    """Rewrite ``data`` (set PATCH fields) for the domain patch contract.

    ``null_clears`` maps a field name to its ``clear_*`` flag for fields
    cleared by explicit JSON null; ``blank_fields`` names string fields
    cleared by null *or* a blank/whitespace value.
    """
    for name, flag in null_clears.items():
        _clear_when(data, name, flag, _is_none)
    for name in blank_fields:
        _clear_when(data, name, f"clear_{name}", _is_blank)
