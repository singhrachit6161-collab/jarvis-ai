"""Postgres access. User queries run as role `authenticated` with the user's id in the JWT claims,
so the database's row-level security policies apply to every request, not just the app's own checks."""

from __future__ import annotations

import json
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import asyncpg

_pool: asyncpg.Pool | None = None


async def _init_conn(conn: asyncpg.Connection) -> None:
    await conn.set_type_codec("jsonb", encoder=json.dumps, decoder=json.loads, schema="pg_catalog")
    await conn.set_type_codec("json", encoder=json.dumps, decoder=json.loads, schema="pg_catalog")


async def connect(dsn: str) -> None:
    global _pool
    # statement_cache_size=0 keeps it compatible with Supabase's transaction pooler (pgbouncer).
    _pool = await asyncpg.create_pool(dsn, min_size=1, max_size=10, init=_init_conn, statement_cache_size=0)


async def close() -> None:
    global _pool
    if _pool:
        await _pool.close()
        _pool = None


def pool() -> asyncpg.Pool:
    if _pool is None:
        raise RuntimeError("Database is not connected.")
    return _pool


@asynccontextmanager
async def user_tx(user_id: str) -> AsyncIterator[asyncpg.Connection]:
    """A transaction restricted by RLS to one user's rows."""
    async with pool().acquire() as conn, conn.transaction():
        await conn.execute("set local role authenticated")
        await conn.execute("select set_config('request.jwt.claims', $1, true)",
                           json.dumps({"sub": str(user_id), "role": "authenticated"}))
        yield conn


@asynccontextmanager
async def system_tx() -> AsyncIterator[asyncpg.Connection]:
    """Owner connection for things no user may do directly: token lookups, auth, encrypted secrets."""
    async with pool().acquire() as conn, conn.transaction():
        yield conn


def row(r: asyncpg.Record | None) -> dict | None:
    return None if r is None else {k: _plain(v) for k, v in r.items()}


def rows(rs: list[asyncpg.Record]) -> list[dict]:
    return [row(r) for r in rs]  # type: ignore[misc]


def _plain(v):
    import datetime as dt
    import uuid
    if isinstance(v, uuid.UUID):
        return str(v)
    if isinstance(v, dt.datetime):
        return v.isoformat()
    return v
