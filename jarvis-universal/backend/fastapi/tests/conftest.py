"""Integration tests run against a real Postgres. Set TEST_DATABASE_ADMIN_URL (default: local dev cluster).
The `jarvis_test` database is recreated from the migrations for every test session."""

import os
import secrets
import subprocess
from pathlib import Path

import pytest

ADMIN = os.environ.get("TEST_DATABASE_ADMIN_URL", "postgresql://postgres@localhost:54322/postgres")
TEST_DB = ADMIN.rsplit("/", 1)[0] + "/jarvis_test"
MIGRATIONS = Path(__file__).resolve().parents[3] / "database" / "migrations"

os.environ.update({
    "DATABASE_URL": TEST_DB, "AUTH_MODE": "local", "JARVIS_JWT_SECRET": secrets.token_urlsafe(48),
    "JARVIS_ENCRYPTION_KEY": secrets.token_urlsafe(32), "AI_PROVIDER_ORDER": os.environ.get("TEST_AI_PROVIDERS", "ollama"),
    "OLLAMA_MODEL": os.environ.get("TEST_OLLAMA_MODEL", "qwen3:4b"), "REMOTE_COMMAND_WAIT": "5",
})


def _psql(url: str, *args: str) -> None:
    subprocess.run(["psql", "-v", "ON_ERROR_STOP=1", "-q", url, *args], check=True, capture_output=True)


def pytest_sessionstart(session):
    try:
        _psql(ADMIN, "-c", "drop database if exists jarvis_test with (force)", "-c", "create database jarvis_test")
    except (subprocess.CalledProcessError, FileNotFoundError) as e:
        pytest.exit(f"Postgres not reachable for tests ({ADMIN}): {e}", returncode=2)
    for f in sorted(MIGRATIONS.glob("*.sql")):
        _psql(TEST_DB, "-f", str(f))


@pytest.fixture(scope="session")
def client():
    from fastapi.testclient import TestClient
    from app.main import app
    with TestClient(app) as c:
        yield c


def _signup(client, email: str) -> dict:
    r = client.post("/v1/auth/signup", json={"email": email, "password": "Jarvis#2026", "display_name": "Tony"})
    assert r.status_code == 200, r.text
    return r.json()


@pytest.fixture
def user(client):
    s = _signup(client, f"u{secrets.token_hex(4)}@example.com")
    return {"session": s, "h": {"Authorization": f"Bearer {s['access_token']}"}}


@pytest.fixture
def other_user(client):
    s = _signup(client, f"o{secrets.token_hex(4)}@example.com")
    return {"session": s, "h": {"Authorization": f"Bearer {s['access_token']}"}}
