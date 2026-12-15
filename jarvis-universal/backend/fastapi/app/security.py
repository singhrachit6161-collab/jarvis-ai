"""Tokens, password hashing, device tokens and encryption of stored secrets."""

from __future__ import annotations

import base64
import hashlib
import re
import secrets
import time
from dataclasses import dataclass
from functools import lru_cache

import bcrypt
import jwt
from cryptography.fernet import Fernet, InvalidToken

from app.config import settings

ACCESS_TTL = 3600
REFRESH_TTL = 30 * 24 * 3600
DEVICE_TOKEN_PREFIX = "jdt_"


class AuthError(Exception):
    pass


@dataclass
class Principal:
    user_id: str
    email: str | None = None
    device_id: str | None = None      # set when the caller is a registered device
    via_device_token: bool = False


# ---------- user JWTs ----------
def issue_local_tokens(user_id: str, email: str) -> dict:
    now = int(time.time())
    base = {"sub": user_id, "email": email, "aud": "authenticated", "iss": "jarvis-local", "iat": now}
    access = jwt.encode({**base, "role": "authenticated", "exp": now + ACCESS_TTL}, settings.local_jwt_secret, "HS256")
    refresh = jwt.encode({**base, "typ": "refresh", "exp": now + REFRESH_TTL}, settings.local_jwt_secret, "HS256")
    return {"access_token": access, "refresh_token": refresh, "expires_in": ACCESS_TTL,
            "user": {"id": user_id, "email": email}}


def decode_local_refresh(token: str) -> dict:
    try:
        claims = jwt.decode(token, settings.local_jwt_secret, ["HS256"], audience="authenticated", issuer="jarvis-local")
    except jwt.PyJWTError as e:
        raise AuthError("Invalid refresh token.") from e
    if claims.get("typ") != "refresh":
        raise AuthError("Not a refresh token.")
    return claims


@lru_cache(maxsize=1)
def _jwks() -> jwt.PyJWKClient:
    return jwt.PyJWKClient(f"{settings.supabase_url}/auth/v1/.well-known/jwks.json", cache_keys=True, lifespan=3600)


def verify_access_token(token: str) -> Principal:
    try:
        if settings.auth_mode == "local":
            claims = jwt.decode(token, settings.local_jwt_secret, ["HS256"], audience="authenticated", issuer="jarvis-local")
            if claims.get("typ") == "refresh":
                raise AuthError("Refresh token used as access token.")
        elif settings.supabase_jwt_secret:          # legacy symmetric Supabase projects
            claims = jwt.decode(token, settings.supabase_jwt_secret, ["HS256"], audience="authenticated")
        else:                                       # current Supabase projects: asymmetric keys published as JWKS
            key = _jwks().get_signing_key_from_jwt(token)
            claims = jwt.decode(token, key.key, ["RS256", "ES256"], audience="authenticated")
    except jwt.PyJWTError as e:
        raise AuthError("Invalid or expired token.") from e
    if not claims.get("sub"):
        raise AuthError("Token has no subject.")
    return Principal(user_id=claims["sub"], email=claims.get("email"))


# ---------- passwords (local auth mode) ----------
def hash_password(pw: str) -> str:
    return bcrypt.hashpw(pw.encode()[:72], bcrypt.gensalt()).decode()


def check_password(pw: str, hashed: str) -> bool:
    try:
        return bcrypt.checkpw(pw.encode()[:72], hashed.encode())
    except ValueError:
        return False


def password_problem(pw: str) -> str | None:
    if len(pw) < 8:
        return "Password must be at least 8 characters."
    if pw.isdigit() or pw.isalpha():
        return "Password must mix letters and numbers or symbols."
    return None


EMAIL_RE = re.compile(r"^[^@\s]{1,64}@[^@\s]{1,255}\.[A-Za-z]{2,}$")


# ---------- device tokens ----------
def new_device_token() -> tuple[str, str]:
    token = DEVICE_TOKEN_PREFIX + secrets.token_urlsafe(32)
    return token, hash_device_token(token)


def hash_device_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


# ---------- encryption for stored user secrets ----------
def _fernet() -> Fernet:
    if not settings.encryption_key:
        raise AuthError("Server has no JARVIS_ENCRYPTION_KEY; cannot store secrets.")
    key = settings.encryption_key.encode()
    try:
        return Fernet(key)
    except ValueError:
        # Accept any passphrase by deriving a Fernet key from it.
        return Fernet(base64.urlsafe_b64encode(hashlib.sha256(key).digest()))


def encrypt(text: str) -> str:
    return _fernet().encrypt(text.encode()).decode()


def decrypt(token: str) -> str | None:
    try:
        return _fernet().decrypt(token.encode()).decode()
    except (InvalidToken, AuthError):
        return None


# ---------- secret detection: never store passwords or keys in AI memory ----------
_SECRET_PATTERNS = [
    re.compile(r"\b(password|passwd|pwd|passcode|pin|otp|cvv|api[_ -]?key|secret|token)\b", re.I),
    re.compile(r"(पासवर्ड|पिन|ओटीपी)"),
    re.compile(r"\bsk[-_][A-Za-z0-9_-]{16,}"),
    re.compile(r"\bAIza[0-9A-Za-z_-]{30,}"),
    re.compile(r"\bAQ\.[0-9A-Za-z_-]{30,}"),
    re.compile(r"\bgh[pousr]_[A-Za-z0-9]{30,}"),
    re.compile(r"\bgsk_[A-Za-z0-9]{30,}"),
    re.compile(r"\b(?:\d[ -]?){13,19}\b"),
]


def contains_secret(text: str) -> bool:
    return any(p.search(text) for p in _SECRET_PATTERNS)
