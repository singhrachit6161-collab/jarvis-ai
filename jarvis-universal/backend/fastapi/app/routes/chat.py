"""Chat endpoint: streams the reply as Server-Sent Events over a POST request."""

from __future__ import annotations

from fastapi import APIRouter, Depends
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from app.ai import orchestrator
from app.deps import current_principal
from app.security import Principal

router = APIRouter(prefix="/v1", tags=["ai"])


class ChatIn(BaseModel):
    text: str = Field(min_length=1, max_length=8000)
    conversation_id: str | None = None
    timezone: str = Field(default="Asia/Kolkata", max_length=64)
    language: str | None = Field(default=None, pattern="^(en|hi)$")


@router.post("/chat")
async def chat(body: ChatIn, p: Principal = Depends(current_principal)) -> StreamingResponse:
    async def gen():
        try:
            async for ev in orchestrator.chat(p, body.text, body.conversation_id, body.timezone, body.language):
                yield orchestrator.sse(ev)
        except Exception as e:  # noqa: BLE001 - surface the failure to the client instead of a dropped stream
            yield orchestrator.sse({"type": "error", "error": f"Server error: {type(e).__name__}"})
            raise
    return StreamingResponse(gen(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


@router.get("/ai/providers")
async def providers(p: Principal = Depends(current_principal)) -> list[dict]:
    return await orchestrator.provider_status(p)
