#!/usr/bin/env python3
"""Shared AST import helpers for the architecture gate scripts."""

from __future__ import annotations

import ast


def _is_type_checking_test(test: ast.expr) -> bool:
    if isinstance(test, ast.Name):
        return test.id == "TYPE_CHECKING"
    return isinstance(test, ast.Attribute) and test.attr == "TYPE_CHECKING"


def _type_checking_node_ids(tree: ast.AST) -> set[int]:
    """Ids of nodes inside `if TYPE_CHECKING:` blocks (type-only imports)."""
    skip: set[int] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.If) and _is_type_checking_test(node.test):
            for sub in ast.walk(node):
                skip.add(id(sub))
    return skip


def module_imports(tree: ast.AST) -> list[str]:
    """Runtime-imported module names, skipping ``TYPE_CHECKING`` blocks."""
    type_only = _type_checking_node_ids(tree)
    modules: list[str] = []
    for node in ast.walk(tree):
        if id(node) in type_only:
            continue
        if isinstance(node, ast.Import):
            modules.extend(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            modules.append(node.module)
    return modules
