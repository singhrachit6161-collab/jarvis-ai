"""Create backend/fastapi/.env from .env.example: generates secrets locally and asks for the database.
Secrets are written only to the .env file (never printed). Re-running keeps existing values."""

from __future__ import annotations

import getpass
import re
import secrets
import sys
from pathlib import Path
from urllib.parse import quote

ROOT = Path(__file__).resolve().parents[1]
EXAMPLE = ROOT / ".env.example"
TARGET = ROOT / "backend" / "fastapi" / ".env"


def read(path: Path) -> dict[str, str]:
    out = {}
    if path.exists():
        for line in path.read_text(encoding="utf-8").splitlines():
            m = re.match(r"^([A-Z0-9_]+)=(.*)$", line)
            if m:
                out[m[1]] = m[2]
    return out


def local_url(host: str, port: str, password: str, name: str = "jarvis", user: str = "postgres") -> str:
    auth = f"{user}:" + quote(password, safe="") if password else user
    return f"postgresql://{auth}@{host}:{port}/{name}"


def can_connect(url: str) -> str | None:
    """Try the server's maintenance database; returns an error message or None."""
    try:
        import asyncio
        import asyncpg
    except ImportError:
        return None  # checked later by apply_migrations.py
    async def probe() -> None:
        conn = await asyncpg.connect(url.rsplit("/", 1)[0] + "/postgres", timeout=8)
        await conn.close()
    try:
        asyncio.run(probe())
        return None
    except Exception as e:  # noqa: BLE001 - shown to the user
        return f"{type(e).__name__}: {e}"


def ask_local_url() -> str:
    print("PostgreSQL must be installed and running on this PC (see docs/INSTALL.md).")
    host = input("Host [localhost]: ").strip() or "localhost"
    port = input("Port [5432]: ").strip() or "5432"
    for _ in range(3):
        pw = getpass.getpass("Password of the PostgreSQL user 'postgres' (not shown): ")
        url = local_url(host, port, pw)
        err = can_connect(url)
        if err is None:
            print("Connected to PostgreSQL.")
            return url
        print(f"Could not connect: {err}")
    sys.exit("Giving up. Check that PostgreSQL is running and the password is right, then run this again.")


def main() -> None:
    existing = read(TARGET)
    values = dict(existing)
    if not values.get("JARVIS_JWT_SECRET"):
        values["JARVIS_JWT_SECRET"] = secrets.token_urlsafe(48)
    if not values.get("JARVIS_ENCRYPTION_KEY"):
        from cryptography.fernet import Fernet
        values["JARVIS_ENCRYPTION_KEY"] = Fernet.generate_key().decode()

    if not existing.get("DATABASE_URL") or "YOUR_" in existing.get("DATABASE_URL", ""):
        print("\nDatabase")
        print("  1) PostgreSQL on this PC (default; your data stays on this computer)")
        print("  2) Supabase: paste the connection string from Supabase > Project Settings > Database")
        choice = input("Choose 1 or 2 [1]: ").strip() or "1"
        if choice == "2":
            url = input("Supabase connection string (postgresql://...): ").strip()
            ref = re.search(r"([a-z0-9]{20})\.supabase\.co|postgres\.([a-z0-9]{20})", url)
            values["DATABASE_URL"] = url
            values["AUTH_MODE"] = "supabase"
            project = (ref[1] or ref[2]) if ref else input("Supabase project ref (the xxxx in xxxx.supabase.co): ").strip()
            values["SUPABASE_URL"] = f"https://{project}.supabase.co"
            values["SUPABASE_ANON_KEY"] = input("Supabase publishable (anon) key: ").strip()
        else:
            values["DATABASE_URL"] = ask_local_url()
            values["AUTH_MODE"] = "local"

    lines = []
    for line in EXAMPLE.read_text(encoding="utf-8").splitlines():
        m = re.match(r"^([A-Z0-9_]+)=(.*)$", line)
        lines.append(f"{m[1]}={values[m[1]]}" if m and m[1] in values else line)
    TARGET.write_text("\n".join(lines) + "\n", encoding="utf-8")
    try:
        TARGET.chmod(0o600)
    except OSError:
        pass
    print(f"\nWrote {TARGET.relative_to(ROOT)} (secrets generated locally; keep this file private).")
    print("Optional: add GEMINI_API_KEY / GROQ_API_KEY / OPENROUTER_API_KEY there for cloud fallback,")
    print("or let each user add their own key in the app's Settings.")


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        sys.exit(1)
