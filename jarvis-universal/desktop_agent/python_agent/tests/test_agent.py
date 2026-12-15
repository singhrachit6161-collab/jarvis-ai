"""Unit tests for the desktop agent: calculator safety, intent routing, local API security, permissions.

Run:  python -m pytest -q tests      (no Ollama, microphone or server needed)
"""

import os
import types

os.environ.setdefault("JARVIS_DRY_RUN", "1")

import pytest
from fastapi.testclient import TestClient

from core.calculator import CalcError, evaluate, find_expression
from core.intent_router import route


@pytest.mark.parametrize("text,value", [
    ("what is 6 times 7", 42), ("17 x 23", 391), ("12 guna 8 kitna hota hai", 96), ("what is 15% of 2400", 360),
    ("calculate 250 plus 17%", 292.5), ("(3+4)*2.5", 17.5), ("Reply briefly: what is 6 times 7?", 42),
])
def test_calculator(text, value):
    assert evaluate(find_expression(text)) == value


@pytest.mark.parametrize("expr", ["__import__('os')", "().__class__", "2**1000000", "1/0", "open('x')", "a+1"])
def test_calculator_blocks(expr):
    with pytest.raises(CalcError):
        evaluate(expr)


@pytest.mark.parametrize("text", ["I have 2 cats and 3 dogs", "what is the capital of France", "mere paas 2 kutte aur 3 billi"])
def test_not_maths(text):
    i = route(text)
    assert i is None or i.tool != "calculate"


def test_routes():
    assert route("Chrome kholo").tool == "open_app"
    assert route("what time is it").tool == "get_datetime"
    assert route("Hey Jarvis, remember that my sister lives in Pune").tool == "remember"
    assert route("what's on my screen?").tool == "look_at_screen"
    assert route("screen pe kya dikh raha hai").tool == "look_at_screen"


def test_look_at_screen_needs_confirmation():
    from unittest.mock import MagicMock as M
    from app.config import Settings
    from core.builtin_tools import build_registry
    from core.tool_registry import Risk
    reg = build_registry(settings=Settings(), memory=M(), weather=M(), search=M(), monitor=M(), launcher=M(),
                         files=M(), keyboard=M(), system=M(), browser=M())
    assert reg.get("look_at_screen").risk == Risk.CONFIRM


# ---------------- local API ----------------
class _Provider:
    def health(self):
        return True, "ok"


def _app(tmp_path):
    from agent.local_api import create_app
    from app.config import Settings
    from core.permissions import PermissionManager

    settings = Settings()
    perms = PermissionManager(settings.automation, tmp_path / "actions.log")
    engine = types.SimpleNamespace(provider=_Provider(), cancel=lambda: None)
    core = types.SimpleNamespace(settings=settings, permissions=perms, engine=engine, monitor=None)
    link = types.SimpleNamespace(paired=False, user_id=None, connected=False, last_error="")
    return create_app(core, link, None, "s3cret-token", "windows"), perms


def test_local_api_requires_token(tmp_path):
    app, _ = _app(tmp_path)
    c = TestClient(app)
    assert c.get("/health").status_code == 401
    assert c.get("/health", headers={"Authorization": "Bearer wrong"}).status_code == 401
    ok = {"Authorization": "Bearer s3cret-token"}
    assert c.get("/health", headers=ok | {"Origin": "https://evil.example"}).status_code == 403
    h = c.get("/health", headers=ok).json()
    assert h["brain_ready"] and h["automation"] and not h["paired"]
    # no CORS headers are ever sent, so browsers cannot read responses
    assert "access-control-allow-origin" not in c.get("/health", headers=ok).headers


def test_local_api_stop_and_resume(tmp_path):
    app, perms = _app(tmp_path)
    c = TestClient(app)
    ok = {"Authorization": "Bearer s3cret-token"}
    assert c.post("/stop", headers=ok).json() == {"stopped": True}
    assert perms.stopped
    c.post("/resume", headers=ok)
    assert not perms.stopped
    assert "EMERGENCY_STOP" in (tmp_path / "actions.log").read_text()
    assert c.post("/voice/listen", headers=ok, json={}).status_code == 503   # no voice engine in this test


def test_pair_validates_input(tmp_path):
    app, _ = _app(tmp_path)
    c = TestClient(app)
    r = c.post("/pair", headers={"Authorization": "Bearer s3cret-token"},
               json={"server_url": "file:///etc/passwd", "access_token": "x" * 20})
    assert r.status_code == 422


# ---------------- auto mode ----------------
def _perm_setup(tmp_path, **auto):
    from app.config import Settings
    from core.permissions import PermissionManager
    from core.tool_registry import Risk, Tool, ToolRegistry

    s = Settings().automation
    for k, v in auto.items():
        setattr(s, k, v)
    asked = []
    perms = PermissionManager(s, tmp_path / "actions.log", confirm=lambda t, a, summ: asked.append(t.name) or False)
    reg = ToolRegistry()
    obj = {"type": "object", "properties": {}, "required": []}
    for name, risk, cat in [("open_thing", Risk.LOW, "automation"), ("type_text", Risk.CONFIRM, "keyboard"),
                            ("play_youtube", Risk.CONFIRM, "browser"), ("delete_file", Risk.DANGEROUS, "files"),
                            ("power", Risk.DANGEROUS, "system")]:
        reg.register(Tool(name=name, description=name, parameters=obj, handler=lambda: "done", risk=risk, category=cat))
    return perms, reg, asked


def test_auto_mode_off_asks_for_confirm_actions(tmp_path):
    from core.tool_registry import ToolError
    perms, reg, asked = _perm_setup(tmp_path, allow_keyboard_mouse=True)
    assert perms.run(reg, "open_thing", {}) == "done"          # LOW never asks
    with pytest.raises(ToolError):
        perms.run(reg, "play_youtube", {})
    assert asked == ["play_youtube"]


def test_auto_mode_runs_confirm_actions_but_never_dangerous(tmp_path):
    from core.tool_registry import ToolError
    perms, reg, asked = _perm_setup(tmp_path, auto_mode=True)   # keyboard switch itself still off
    assert perms.run(reg, "type_text", {}) == "done"
    assert perms.run(reg, "play_youtube", {}) == "done"
    assert asked == []
    for dangerous in ("delete_file", "power"):
        with pytest.raises(ToolError):
            perms.run(reg, dangerous, {})
    assert asked == ["delete_file", "power"]                     # still asked, and refused here
    log = (tmp_path / "actions.log").read_text()
    assert log.count('"auto-approved"') == 2 and log.count('"denied"') == 2


def test_auto_mode_remote_needs_its_own_switch(tmp_path):
    from core.tool_registry import ToolError
    perms, reg, asked = _perm_setup(tmp_path, auto_mode=True)
    with pytest.raises(ToolError):
        perms.run(reg, "play_youtube", {}, origin="remote")
    assert asked == ["play_youtube"]
    perms.settings.auto_mode_remote = True
    assert perms.run(reg, "play_youtube", {}, origin="remote") == "done"


def test_auto_mode_respects_emergency_stop_and_master_switch(tmp_path):
    from core.tool_registry import ToolError
    perms, reg, _ = _perm_setup(tmp_path, auto_mode=True)
    perms.emergency_stop()
    with pytest.raises(ToolError, match="Emergency stop"):
        perms.run(reg, "type_text", {})
    perms.reset_stop()
    perms.settings.enabled = False
    with pytest.raises(ToolError, match="turned off"):
        perms.run(reg, "type_text", {})


def test_auto_mode_endpoint(tmp_path, monkeypatch):
    import app.config
    monkeypatch.setattr(app.config, "save_settings", lambda *a, **k: None)
    app_, perms = _app(tmp_path)
    c = TestClient(app_)
    ok = {"Authorization": "Bearer s3cret-token"}
    assert c.get("/health", headers=ok).json()["auto_mode"] is False
    assert c.post("/auto-mode", headers=ok, json={"enabled": True}).json() == {"auto_mode": True, "auto_mode_remote": False}
    assert c.post("/auto-mode", headers=ok, json={"enabled": True, "remote": True}).json()["auto_mode_remote"] is True
    # turning auto mode off also turns off the remote part
    assert c.post("/auto-mode", headers=ok, json={"enabled": False, "remote": True}).json() == {"auto_mode": False, "auto_mode_remote": False}
    assert c.post("/auto-mode", json={"enabled": True}).status_code == 401
