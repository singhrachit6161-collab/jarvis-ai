"""Sign-up, sign-in and token refresh.

Clients only ever talk to this backend. In `supabase` mode the backend forwards to Supabase Auth (GoTrue),
so no Supabase key ships inside the apps; in `local` mode it manages bcrypt password hashes itself.
"""

from __future__ import annotations

import httpx
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from app import db
from app.config import settings
from app.deps import audit, current_principal
from app.security import (
    EMAIL_RE, AuthError, Principal, check_password, decode_local_refresh, hash_password,
    issue_local_tokens, password_problem,
)

router = APIRouter(prefix="/v1/auth", tags=["auth"])


class Credentials(BaseModel):
    email: str = Field(max_length=320)
    password: str = Field(min_length=1, max_length=200)
    display_name: str | None = Field(default=None, max_length=60)


class Refresh(BaseModel):
    refresh_token: str = Field(max_length=4096)


def _clean_email(email: str) -> str:
    email = email.strip().lower()
    if not EMAIL_RE.match(email):
        raise HTTPException(400, "Enter a valid email address.")
    return email


async def _gotrue(path: str, body: dict) -> dict:
    async with httpx.AsyncClient(timeout=20) as c:
        r = await c.post(f"{settings.supabase_url}/auth/v1/{path}", json=body,
                         headers={"apikey": settings.supabase_anon_key, "Content-Type": "application/json"})
    data = r.json() if r.content else {}
    if r.status_code >= 400:
        msg = data.get("msg") or data.get("error_description") or data.get("message") or "Authentication failed."
        raise HTTPException(400 if r.status_code < 500 else 502, msg)
    return data


def _session(data: dict) -> dict:
    user = data.get("user") or {}
    return {"access_token": data["access_token"], "refresh_token": data["refresh_token"],
            "expires_in": data.get("expires_in", 3600), "user": {"id": user.get("id"), "email": user.get("email")}}


@router.post("/signup")
async def signup(body: Credentials) -> dict:
    email = _clean_email(body.email)
    if problem := password_problem(body.password):
        raise HTTPException(400, problem)
    meta = {"display_name": body.display_name} if body.display_name else {}

    if settings.auth_mode == "supabase":
        data = await _gotrue("signup", {"email": email, "password": body.password, "data": meta})
        if "access_token" not in data:
            return {"confirmation_required": True,
                    "message": "Check your email to confirm the account, then sign in."}
        return _session(data)

    async with db.system_tx() as conn:
        if await conn.fetchval("select 1 from auth.users where email = $1", email):
            raise HTTPException(409, "An account with this email already exists.")
        uid = await conn.fetchval(
            "insert into auth.users(email, raw_user_meta_data) values ($1, $2) returning id", email, meta)
        await conn.execute("insert into jarvis.local_credentials(user_id, password_hash) values ($1, $2)",
                           uid, hash_password(body.password))
    await audit(str(uid), None, "auth.signup")
    return issue_local_tokens(str(uid), email)


@router.post("/login")
async def login(body: Credentials) -> dict:
    email = _clean_email(body.email)
    if settings.auth_mode == "supabase":
        return _session(await _gotrue("token?grant_type=password", {"email": email, "password": body.password}))

    async with db.system_tx() as conn:
        r = await conn.fetchrow(
            "select u.id, c.password_hash from auth.users u join jarvis.local_credentials c on c.user_id = u.id "
            "where u.email = $1", email)
    if not r or not check_password(body.password, r["password_hash"]):
        raise HTTPException(401, "Wrong email or password.")
    await audit(str(r["id"]), None, "auth.login")
    return issue_local_tokens(str(r["id"]), email)


@router.post("/refresh")
async def refresh(body: Refresh) -> dict:
    if settings.auth_mode == "supabase":
        return _session(await _gotrue("token?grant_type=refresh_token", {"refresh_token": body.refresh_token}))
    try:
        claims = decode_local_refresh(body.refresh_token)
    except AuthError as e:
        raise HTTPException(401, str(e)) from e
    async with db.system_tx() as conn:
        if not await conn.fetchval("select 1 from auth.users where id = $1::uuid", claims["sub"]):
            raise HTTPException(401, "Account no longer exists.")
    return issue_local_tokens(claims["sub"], claims.get("email", ""))


@router.get("/me")
async def me(p: Principal = Depends(current_principal)) -> dict:
    async with db.user_tx(p.user_id) as conn:
        prof = db.row(await conn.fetchrow("select display_name, language, created_at from jarvis.profiles where id = $1::uuid",
                                          p.user_id))
    return {"id": p.user_id, "email": p.email, "device_id": p.device_id, "profile": prof}


class ProfileUpdate(BaseModel):
    display_name: str | None = Field(default=None, min_length=1, max_length=60)
    language: str | None = Field(default=None, pattern="^(auto|en|hi)$")


@router.patch("/me")
async def update_me(body: ProfileUpdate, p: Principal = Depends(current_principal)) -> dict:
    async with db.user_tx(p.user_id) as conn:
        r = await conn.fetchrow(
            "update jarvis.profiles set display_name = coalesce($2, display_name), language = coalesce($3, language) "
            "where id = $1::uuid returning display_name, language", p.user_id, body.display_name, body.language)
    return db.row(r) or {}
