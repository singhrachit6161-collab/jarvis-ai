"""Backend configuration. Everything comes from environment variables (or a .env file): nothing is hardcoded."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parents[1] / ".env")


def _env(name: str, default: str = "") -> str:
    return os.environ.get(name, default).strip()


def _list(name: str, default: str) -> list[str]:
    return [x.strip() for x in _env(name, default).split(",") if x.strip()]


@dataclass
class Settings:
    database_url: str = field(default_factory=lambda: _env("DATABASE_URL", "postgresql://postgres@localhost:54322/postgres"))
    # "supabase": users sign in with Supabase Auth (the backend proxies it, so clients hold no Supabase keys).
    # "local": the backend stores bcrypt password hashes itself (for development or a fully self-hosted setup).
    auth_mode: str = field(default_factory=lambda: _env("AUTH_MODE", "local"))
    supabase_url: str = field(default_factory=lambda: _env("SUPABASE_URL").rstrip("/"))
    supabase_anon_key: str = field(default_factory=lambda: _env("SUPABASE_ANON_KEY"))
    supabase_jwt_secret: str = field(default_factory=lambda: _env("SUPABASE_JWT_SECRET"))  # legacy HS256 projects only
    local_jwt_secret: str = field(default_factory=lambda: _env("JARVIS_JWT_SECRET"))
    encryption_key: str = field(default_factory=lambda: _env("JARVIS_ENCRYPTION_KEY"))
    cors_origins: list[str] = field(default_factory=lambda: _list("CORS_ORIGINS", "*"))

    # AI providers. Server-wide keys are optional; users can also store their own (encrypted) keys.
    provider_order: list[str] = field(default_factory=lambda: _list("AI_PROVIDER_ORDER", "ollama,gemini,groq,openrouter"))
    ollama_host: str = field(default_factory=lambda: _env("OLLAMA_HOST", "http://localhost:11434").rstrip("/"))
    ollama_model: str = field(default_factory=lambda: _env("OLLAMA_MODEL", "qwen3:4b"))
    gemini_model: str = field(default_factory=lambda: _env("GEMINI_MODEL", "gemini-2.5-flash"))
    groq_model: str = field(default_factory=lambda: _env("GROQ_MODEL", "qwen/qwen3-32b"))
    openrouter_model: str = field(default_factory=lambda: _env("OPENROUTER_MODEL", "qwen/qwen3-235b-a22b"))
    ai_timeout: float = field(default_factory=lambda: float(_env("AI_TIMEOUT", "120")))
    max_tokens: int = field(default_factory=lambda: int(_env("AI_MAX_TOKENS", "2048")))
    context_messages: int = field(default_factory=lambda: int(_env("AI_CONTEXT_MESSAGES", "16")))
    summarize_after: int = field(default_factory=lambda: int(_env("AI_SUMMARIZE_AFTER", "30")))
    default_city: str = field(default_factory=lambda: _env("DEFAULT_CITY", "New Delhi"))
    remote_command_wait: float = field(default_factory=lambda: float(_env("REMOTE_COMMAND_WAIT", "25")))

    # Optional iOS push (Apple Developer Program membership needed): token-based APNs auth with a .p8 key.
    apns_key_file: str = field(default_factory=lambda: _env("APNS_KEY_FILE"))
    apns_key_id: str = field(default_factory=lambda: _env("APNS_KEY_ID"))
    apns_team_id: str = field(default_factory=lambda: _env("APNS_TEAM_ID"))
    apns_topic: str = field(default_factory=lambda: _env("APNS_TOPIC", "ai.jarvis.jarvisMobile"))
    apns_sandbox: bool = field(default_factory=lambda: _env("APNS_SANDBOX", "true").lower() == "true")

    def server_key(self, provider: str) -> str:
        return _env({"gemini": "GEMINI_API_KEY", "groq": "GROQ_API_KEY", "openrouter": "OPENROUTER_API_KEY"}.get(provider, ""))

    def validate(self) -> list[str]:
        problems = []
        if self.auth_mode not in ("local", "supabase"):
            problems.append("AUTH_MODE must be 'local' or 'supabase'.")
        if self.auth_mode == "local" and len(self.local_jwt_secret) < 32:
            problems.append("JARVIS_JWT_SECRET must be set (at least 32 characters) in local auth mode.")
        if self.auth_mode == "supabase" and not (self.supabase_url and self.supabase_anon_key):
            problems.append("SUPABASE_URL and SUPABASE_ANON_KEY are required in supabase auth mode.")
        if not self.encryption_key:
            problems.append("JARVIS_ENCRYPTION_KEY is not set: users cannot store their own cloud AI keys.")
        return problems


settings = Settings()
