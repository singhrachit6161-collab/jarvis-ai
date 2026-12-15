"""AI tests use a real provider. They are skipped when none is reachable (set TEST_AI_PROVIDERS / OLLAMA_HOST)."""
import json

import httpx
import pytest


def _ollama_up() -> bool:
    import os
    try:
        tags = httpx.get(os.environ.get("OLLAMA_HOST", "http://localhost:11434") + "/api/tags", timeout=3).json()
        return any(m["name"].startswith(os.environ["OLLAMA_MODEL"]) for m in tags.get("models", []))
    except Exception:
        return False


def _chat(client, h, text, cid=None):
    events = []
    with client.stream("POST", "/v1/chat", json={"text": text, "conversation_id": cid}, headers=h) as r:
        assert r.status_code == 200
        for line in r.iter_lines():
            if line.startswith("data:"):
                events.append(json.loads(line[5:]))
    return events


def test_no_provider_gives_clear_error(client, user):
    client.put("/v1/preferences/ai.provider_order", json={"value": ["groq"]}, headers=user["h"])  # no key -> skipped
    ev = _chat(client, user["h"], "hello")
    assert ev[-1]["type"] == "error" and "No AI provider" in ev[-1]["error"]


@pytest.mark.skipif(not _ollama_up(), reason="Ollama with the test model is not running")
def test_chat_streams_uses_memory_and_tools(client, user):
    h = user["h"]
    client.post("/v1/memories", json={"content": "The user's sister lives in Pune."}, headers=h)
    ev = _chat(client, h, "Where does my sister live? Answer in one short sentence.")
    done = ev[-1]
    assert done["type"] == "done", ev
    assert any(e["type"] == "token" for e in ev)
    assert "pune" in done["text"].lower()
    cid = done["conversation_id"]
    ev2 = _chat(client, h, "What is the time right now? Use your tool.", cid)
    assert ev2[-1]["type"] == "done"
    assert any(e["type"] == "tool" and e["name"] == "get_datetime" for e in ev2), ev2
    msgs = client.get(f"/v1/conversations/{cid}/messages", headers=h).json()
    assert len(msgs) == 4
