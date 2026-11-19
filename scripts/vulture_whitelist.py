"""Vulture whitelist: names that look unused but are consumed dynamically.

Framework entrypoints, pydantic/SQLAlchemy magic attributes, and ``__main__``
guards are referenced by name at runtime, not by static import.
"""

from __future__ import annotations

# FastAPI/Starlette/pydantic/SQLAlchemy magic attributes and decorators.
_ = (
    "model_config",
    "field_serializer",
    "field_validator",
    "model_validator",
    "serialization_alias",
    "app.state",
    "__table_args__",
    "__tablename__",
    "metadata",
    "registry",
    "mapped_column",
)
