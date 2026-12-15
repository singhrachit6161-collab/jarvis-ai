"""Back up or restore the JARVIS database (DATABASE_URL in backend/fastapi/.env) with PostgreSQL's own tools.

    python scripts/backup_db.py                 -> backups/jarvis-YYYYMMDD-HHMMSS.dump
    python scripts/backup_db.py --keep 10       -> also delete all but the newest 10 backups
    python scripts/backup_db.py --restore FILE  -> replace the database contents with FILE (asks first)

The password is passed to pg_dump/pg_restore in the PGPASSWORD environment variable, never on the command line.
Stop run_backend.bat before restoring.
"""

from __future__ import annotations

import argparse
import datetime as dt
import glob
import os
import shutil
import subprocess
import sys
from pathlib import Path
from urllib.parse import unquote, urlsplit, urlunsplit

ROOT = Path(__file__).resolve().parents[1]
ENV = ROOT / "backend" / "fastapi" / ".env"
BACKUPS = ROOT / "backups"


def database_url() -> str:
    url = os.environ.get("DATABASE_URL", "")
    if not url and ENV.exists():
        for line in ENV.read_text(encoding="utf-8").splitlines():
            if line.startswith("DATABASE_URL="):
                url = line.split("=", 1)[1].strip()
    if not url:
        sys.exit("DATABASE_URL not found. Run scripts/setup_env.py first.")
    return url


def split_password(url: str) -> tuple[str, str]:
    """Return (url without password, password)."""
    u = urlsplit(url)
    if u.password is None:
        return url, ""
    netloc = (u.username or "") + "@" + u.hostname + (f":{u.port}" if u.port else "")
    return urlunsplit((u.scheme, netloc, u.path, u.query, u.fragment)), unquote(u.password)


def find_tool(name: str) -> str:
    found = shutil.which(name)
    if found:
        return found
    # The Windows installer does not add PostgreSQL to PATH.
    for base in (os.environ.get("ProgramFiles", r"C:\Program Files"), os.environ.get("ProgramW6432", "")):
        hits = sorted(glob.glob(os.path.join(base, "PostgreSQL", "*", "bin", name + ".exe")),
                      key=lambda p: int(Path(p).parents[1].name) if Path(p).parents[1].name.isdigit() else 0)
        if hits:
            return hits[-1]
    sys.exit(f"{name} was not found. Install PostgreSQL (it includes {name}) or add its bin folder to PATH.")


def run(tool: str, args: list[str], password: str) -> None:
    env = dict(os.environ)
    if password:
        env["PGPASSWORD"] = password
    res = subprocess.run([find_tool(tool), *args], env=env)
    if res.returncode != 0:
        sys.exit(f"{tool} failed (exit code {res.returncode}).")


def backup(keep: int | None) -> Path:
    url, pw = split_password(database_url())
    BACKUPS.mkdir(exist_ok=True)
    out = BACKUPS / f"jarvis-{dt.datetime.now():%Y%m%d-%H%M%S}.dump"
    run("pg_dump", ["--format=custom", "--no-owner", "--file", str(out), "--dbname", url], pw)
    try:
        out.chmod(0o600)
    except OSError:
        pass
    print(f"Backup written: {out} ({out.stat().st_size // 1024} KB). It contains your conversations and memories: keep it private.")
    if keep:
        for old in sorted(BACKUPS.glob("jarvis-*.dump"))[:-keep]:
            old.unlink()
            print(f"Deleted old backup {old.name}")
    return out


def restore(file: str, yes: bool) -> None:
    path = Path(file)
    if not path.is_file():
        sys.exit(f"No such file: {path}")
    url, pw = split_password(database_url())
    if not yes:
        answer = input(f"This REPLACES everything in the JARVIS database with {path.name}. Type RESTORE to continue: ")
        if answer.strip() != "RESTORE":
            sys.exit("Cancelled.")
    run("pg_restore", ["--clean", "--if-exists", "--no-owner", "--single-transaction", "--dbname", url, str(path)], pw)
    print("Restored. Start run_backend.bat again.")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--keep", type=int, help="keep only the newest N backups")
    ap.add_argument("--restore", metavar="FILE")
    ap.add_argument("--yes", action="store_true", help="restore without asking")
    a = ap.parse_args()
    if a.restore:
        restore(a.restore, a.yes)
    else:
        backup(a.keep)


if __name__ == "__main__":
    main()
