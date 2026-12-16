"""Equivalence families for match scoring.

Job requirements name technology *families* — "bancos de dados
relacionais (SQL) e não relacionais (NoSQL)", "frameworks Java como
Spring" — while candidate evidence names concrete products
(PostgreSQL, MongoDB, DynamoDB). ``FAMILIES`` groups canonical tokens
into disjoint sets so a requirement token counts as covered when the
candidate evidences any family member. Families must stay disjoint:
MongoDB evidence must never satisfy a relational-SQL requirement.

Members are canonical tokens (post-alias, post-stem, post-phrase-fusion);
single-word surfaces only — multi-word skills already fuse to a single
canonical id upstream.
"""

from __future__ import annotations

from collections.abc import Mapping
from functools import cache

# Relational (SQL) database systems.
RELATIONAL_DATABASE_FAMILY = frozenset(
    {
        "sql",
        "postgresql",
        "mysql",
        "mariadb",
        "oracle",
        "sqlite",
        "sqlserver",
        "mssql",
        "db2",
        "relational",
    }
)

# Non-relational (NoSQL) database systems.
NON_RELATIONAL_DATABASE_FAMILY = frozenset(
    {
        "nosql",
        "mongodb",
        "mongo",
        "dynamodb",
        "dynamo",
        "redis",
        "elasticsearch",
        "cassandra",
        "couchbase",
        "couchdb",
        "firestore",
        "neo4j",
        "arangodb",
        "rethinkdb",
        "hbase",
        "hive",
    }
)

FAMILIES: tuple[frozenset[str], ...] = (
    RELATIONAL_DATABASE_FAMILY,
    NON_RELATIONAL_DATABASE_FAMILY,
)


@cache
def _member_index() -> Mapping[str, frozenset[str]]:
    """token -> the other members of its family (empty for non-family)."""
    index: dict[str, frozenset[str]] = {}
    for family in FAMILIES:
        for member in family:
            index[member] = family - {member}
    return index


def family_members(token: str) -> frozenset[str]:
    """Other canonical tokens equivalent to ``token``, or empty."""
    return _member_index().get(token, frozenset())
