"""JARVIS Universal backend: auth, shared memory and conversations, devices, real-time sync and AI orchestration.

Run:  uvicorn app.main:app --host 0.0.0.0 --port 8000
"""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager

import asyncpg
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app import db
from app.config import settings
from app.routes import auth, chat, data, devices, ws

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("jarvis")


@asynccontextmanager
async def lifespan(_: FastAPI):
    for problem in settings.validate():
        log.warning("CONFIG: %s", problem)
    if settings.auth_mode == "local" and len(settings.local_jwt_secret) < 32:
        raise RuntimeError("Refusing to start: set JARVIS_JWT_SECRET (32+ random characters). See .env.example.")
    await db.connect(settings.database_url)
    yield
    await db.close()


app = FastAPI(title="JARVIS Universal API", version="1.0.0", lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=settings.cors_origins, allow_methods=["*"],
                   allow_headers=["Authorization", "Content-Type", "X-Device-Id"])

for r in (auth.router, devices.router, data.router, chat.router, ws.router):
    app.include_router(r)


@app.exception_handler(ValueError)
@app.exception_handler(asyncpg.exceptions.DataError)
@app.exception_handler(asyncpg.exceptions.InvalidTextRepresentationError)
async def value_error(_: Request, exc: Exception) -> JSONResponse:
    # Mostly malformed UUIDs in paths; never leak internals.
    return JSONResponse({"detail": "Invalid request value."}, status_code=400)


@app.get("/health")
async def health() -> dict:
    try:
        async with db.system_tx() as conn:
            await conn.fetchval("select 1")
        database = "ok"
    except Exception as e:  # noqa: BLE001
        database = f"error: {type(e).__name__}"
    return {"status": "ok" if database == "ok" else "degraded", "database": database, "auth_mode": settings.auth_mode}
