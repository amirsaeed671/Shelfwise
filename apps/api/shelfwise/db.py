"""Postgres connection pool (psycopg 3) with pgvector types registered."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any, cast

import psycopg
from pgvector.psycopg import register_vector
from psycopg.rows import DictRow, dict_row
from psycopg_pool import ConnectionPool

from shelfwise.config import get_settings

_pool: ConnectionPool[Any] | None = None


def _configure(conn: psycopg.Connection[Any]) -> None:
    register_vector(conn)


def get_pool() -> ConnectionPool[Any]:
    global _pool
    if _pool is None:
        _pool = ConnectionPool(
            get_settings().database_url,
            min_size=1,
            max_size=10,
            configure=_configure,
            kwargs={"row_factory": dict_row, "autocommit": True},
            open=True,
        )
    return _pool


@contextmanager
def connection() -> Iterator[psycopg.Connection[DictRow]]:
    with get_pool().connection() as conn:
        yield cast("psycopg.Connection[DictRow]", conn)


def close_pool() -> None:
    global _pool
    if _pool is not None:
        _pool.close()
        _pool = None
