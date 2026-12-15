"""Apply database/migrations/*.sql to DATABASE_URL (from backend/fastapi/.env). Migrations are idempotent.

On Supabase the 000 stub is skipped (Supabase already provides the auth schema and roles).
For a local PostgreSQL the database is created if it does not exist.
"""

from __future__ import annotations

import asyncio
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend" / "fastapi"))


async def main() -> None:
    from dotenv import load_dotenv
    load_dotenv(ROOT / "backend" / "fastapi" / ".env")
    import asyncpg

    url = os.environ.get("DATABASE_URL", "")
    if not url:
        sys.exit("DATABASE_URL is not set. Run scripts/setup_env.py first.")
    try:
        conn = await asyncpg.connect(url, statement_cache_size=0)
    except asyncpg.InvalidCatalogNameError:
        base, name = url.rsplit("/", 1)
        admin = await asyncpg.connect(base + "/postgres")
        await admin.execute(f'create database "{name.split("?")[0]}"')
        await admin.close()
        print(f"Created database {name}")
        conn = await asyncpg.connect(url, statement_cache_size=0)
    try:
        is_supabase = await conn.fetchval(
            "select exists(select 1 from pg_namespace where nspname = 'auth') "
            "and exists(select 1 from pg_roles where rolname = 'supabase_admin')")
        for f in sorted((ROOT / "database" / "migrations").glob("*.sql")):
            if f.name.startswith("000_") and is_supabase:
                print(f"skip  {f.name} (Supabase provides auth)")
                continue
            await conn.execute(f.read_text(encoding="utf-8"))
            print(f"ok    {f.name}")
    finally:
        await conn.close()


if __name__ == "__main__":
    asyncio.run(main())
