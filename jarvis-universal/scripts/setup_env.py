"""Create backend/fastapi/.env from .env.example: generates secrets locally and asks for the database.
Secrets are written only to the .env file (never printed). Re-running keeps existing values."""

from __future__ import annotations

import re
import secrets
import sys
from pathlib import Path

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
        print("  1) Supabase (recommended): paste the connection string from Supabase > Project Settings > Database")
        print("  2) Local PostgreSQL on this PC")
        choice = input("Choose 1 or 2 [2]: ").strip() or "2"
        if choice == "1":
            url = input("Supabase connection string (postgresql://...): ").strip()
            ref = re.search(r"([a-z0-9]{20})\.supabase\.co|postgres\.([a-z0-9]{20})", url)
            values["DATABASE_URL"] = url
            values["AUTH_MODE"] = "supabase"
            project = (ref[1] or ref[2]) if ref else input("Supabase project ref (the xxxx in xxxx.supabase.co): ").strip()
            values["SUPABASE_URL"] = f"https://{project}.supabase.co"
            values["SUPABASE_ANON_KEY"] = input("Supabase publishable (anon) key: ").strip()
        else:
            pw = input("Local PostgreSQL password for user 'postgres': ").strip()
            values["DATABASE_URL"] = f"postgresql://postgres:{pw}@localhost:5432/jarvis" if pw else \
                "postgresql://postgres@localhost:5432/jarvis"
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
