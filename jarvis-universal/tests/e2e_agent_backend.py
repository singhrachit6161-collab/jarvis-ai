"""End-to-end: phone (user JWT + app device) -> backend -> desktop agent, plus the agent's local API.

Prerequisites: backend running (JARVIS_SERVER, default http://127.0.0.1:8000, AUTH_MODE=local for signup),
desktop agent running unpaired with JARVIS_DRY_RUN=1 and JARVIS_AUTO_CONFIRM=deny, keyboard automation enabled,
Ollama running with the agent's model. AGENT_CONFIG points to the agent's agent.json.

  python tests/e2e_agent_backend.py
"""
import json, os, time, uuid, httpx

B = os.environ.get("JARVIS_SERVER", "http://127.0.0.1:8000")
cfg = json.load(open(os.environ.get("AGENT_CONFIG", os.path.expanduser("~/.config/jarvis/agent.json"))))
A = f"http://127.0.0.1:{cfg['port']}"
AH = {"Authorization": f"Bearer {cfg['token']}"}

_results = []

def check(name, cond, extra=""):
    _results.append(bool(cond))
    print(("PASS " if cond else "FAIL ") + name, extra)

# local API auth
check("agent rejects no token", httpx.get(f"{A}/health").status_code == 401)
check("agent rejects wrong token", httpx.get(f"{A}/health", headers={"Authorization": "Bearer nope"}).status_code == 401)
check("agent rejects foreign origin", httpx.get(f"{A}/health", headers=AH | {"Origin": "https://evil.example"}).status_code == 403)
h = httpx.get(f"{A}/health", headers=AH).json()
check("health", h["ok"] and not h["paired"], f"brain_ready={h['brain_ready']}")

# user + phone device
email = f"e2e{uuid.uuid4().hex[:6]}@example.com"
tok = httpx.post(f"{B}/v1/auth/signup", json={"email": email, "password": "Str0ng-pass!", "name": "Tester"}).json()["access_token"]
UH = {"Authorization": f"Bearer {tok}"}
phone = httpx.post(f"{B}/v1/devices", headers=UH, json={"name": "Pixel", "platform": "android", "kind": "app", "capabilities": ["notify"]}).json()
PH = UH | {"X-Device-Id": phone["device"]["id"]}

# pair via local API (what the desktop app does)
r = httpx.post(f"{A}/pair", headers=AH, json={"server_url": B, "access_token": tok, "device_name": "Test PC"}, timeout=30)
check("pair", r.status_code == 200, r.text[:120])
time.sleep(3)
h = httpx.get(f"{A}/health", headers=AH).json()
check("cloud connected", h["cloud_connected"], h.get("cloud_error"))
devs = httpx.get(f"{B}/v1/devices", headers=PH).json()
pc = next(d for d in devs if d["kind"] == "agent")
check("agent online with capabilities", pc["online"] and "system_status" in pc["capabilities"] and "delete_file" not in pc["capabilities"], pc["capabilities"])

def command(action, args=None, wait=40):
    t = httpx.post(f"{B}/v1/tasks", headers=PH, json={"kind": "command", "target_device": pc["id"], "title": action,
                                                     "action": action, "args": args or {}})
    if t.status_code >= 400:
        return t.status_code, t.json().get("detail")
    tid = t.json()["id"]
    end = time.time() + wait
    while time.time() < end:
        task = next(x for x in httpx.get(f"{B}/v1/tasks", headers=PH).json() if x["id"] == tid)
        if task["status"] in ("done", "failed", "rejected", "cancelled"):
            return task["status"], task["result"]
        time.sleep(0.5)
    return "timeout", None

st, res = command("system_status")
check("remote system_status runs", st == "done" and "CPU" in (res or ""), (res or "")[:100])
st, res = command("press_shortcut", {"action": "copy"})
check("confirm-required action denied locally", st == "rejected" and "approve" in (res or "").lower(), res)
st, res = command("delete_file", {"path": "/tmp/x"})
check("local-only action refused", st in (400, 403, 409, "rejected"), res)
st, res = command("run_shell", {"cmd": "rm -rf /"})
check("arbitrary shell refused", st in (400, 403, 409, "rejected"), res)

# local brain chat via agent, synced to cloud history
conv = None
text = ""
with httpx.stream("POST", f"{A}/chat", headers=AH, json={"text": "Reply with one short sentence: what is 6 times 7?"}, timeout=180) as s:
    for line in s.iter_lines():
        if line.startswith("data:"):
            ev = json.loads(line[5:])
            if ev["type"] == "done":
                conv, text = ev["conversation_id"], ev["text"]
            if ev["type"] == "error":
                text = "ERROR " + ev["error"]
check("local chat", "42" in text or "forty-two" in text.lower(), text[:100])
msgs = httpx.get(f"{B}/v1/conversations/{conv}/messages", headers=PH).json() if conv else []
check("local chat synced to cloud", len(msgs) == 2, len(msgs))

# emergency stop from phone reaches PC
httpx.post(f"{B}/v1/emergency-stop", headers=PH)
time.sleep(1.5)
check("emergency stop reached agent", httpx.get(f"{A}/health", headers=AH).json()["stopped"])
st, res = command("system_status")
check("commands blocked while stopped", st == "rejected", res)
httpx.post(f"{A}/resume", headers=AH)

# revoke PC from phone -> agent unpairs
httpx.delete(f"{B}/v1/devices/{pc['id']}", headers=PH)
time.sleep(2)
h = httpx.get(f"{A}/health", headers=AH).json()
check("revocation unpairs agent", not h["paired"] and not h["cloud_connected"])
st, res = command("system_status")
check("revoked device gets no commands", st in (400, 403, 404, 409), res)

import sys
sys.exit(0 if all(_results) else 1)
