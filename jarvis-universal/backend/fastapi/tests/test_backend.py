import pytest


def test_health(client):
    assert client.get("/health").json()["database"] == "ok"


def test_auth_flow(client):
    r = client.post("/v1/auth/signup", json={"email": "bad", "password": "x"})
    assert r.status_code == 400
    r = client.post("/v1/auth/signup", json={"email": "weak@example.com", "password": "12345678"})
    assert r.status_code == 400 and "mix" in r.json()["detail"]
    s = client.post("/v1/auth/signup", json={"email": "Tony@Example.com", "password": "Jarvis#2026"}).json()
    assert client.post("/v1/auth/signup", json={"email": "tony@example.com", "password": "Jarvis#2026"}).status_code == 409
    assert client.post("/v1/auth/login", json={"email": "tony@example.com", "password": "wrong-pass1"}).status_code == 401
    s2 = client.post("/v1/auth/login", json={"email": "tony@example.com", "password": "Jarvis#2026"}).json()
    me = client.get("/v1/auth/me", headers={"Authorization": f"Bearer {s2['access_token']}"}).json()
    assert me["id"] == s["user"]["id"] and me["profile"]["display_name"] == "tony"
    # refresh tokens cannot be used as access tokens, but can mint new ones
    assert client.get("/v1/auth/me", headers={"Authorization": f"Bearer {s2['refresh_token']}"}).status_code == 401
    s3 = client.post("/v1/auth/refresh", json={"refresh_token": s2["refresh_token"]}).json()
    assert client.get("/v1/auth/me", headers={"Authorization": f"Bearer {s3['access_token']}"}).status_code == 200
    assert client.get("/v1/auth/me").status_code == 401
    assert client.get("/v1/auth/me", headers={"Authorization": "Bearer garbage"}).status_code == 401


def test_memory_isolation_and_secret_filter(client, user, other_user):
    h, h2 = user["h"], other_user["h"]
    r = client.post("/v1/memories", json={"content": "My sister lives in Pune"}, headers=h)
    assert r.status_code == 200
    mid = r.json()["id"]
    assert client.post("/v1/memories", json={"content": "my wifi password is hunter22"}, headers=h).status_code == 400
    assert client.post("/v1/memories", json={"content": "key AIzaSyA1234567890abcdefghijklmnopqrstu"}, headers=h).status_code == 400
    found = client.get("/v1/memories", params={"q": "where does my sister live"}, headers=h).json()
    assert [m["content"] for m in found] == ["My sister lives in Pune"]
    assert client.get("/v1/memories", headers=h2).json() == []                 # RLS: other user sees nothing
    assert client.delete(f"/v1/memories/{mid}", headers=h2).json()["deleted"] == 0
    assert client.delete(f"/v1/memories/{mid}", headers=h).json()["deleted"] == 1


def test_preferences_and_secrets(client, user):
    h = user["h"]
    client.put("/v1/preferences/ai.provider_order", json={"value": ["gemini", "ollama"]}, headers=h)
    assert client.get("/v1/preferences", headers=h).json()["ai.provider_order"] == ["gemini", "ollama"]
    assert client.put("/v1/preferences/note", json={"value": "my password is abc"}, headers=h).status_code == 400
    assert client.put("/v1/secrets/gemini_api_key", json={"value": "test-key-not-real-123"}, headers=h).status_code == 200
    assert client.get("/v1/secrets", headers=h).json() == ["gemini_api_key"]
    export = client.get("/v1/export", headers=h).json()
    assert export["stored_key_names"] == ["gemini_api_key"] and "test-key" not in str(export)
    assert client.put("/v1/secrets/evil", json={"value": "x" * 10}, headers=h).status_code == 422


def _until(ws, kind, n=10):
    for _ in range(n):
        e = ws.receive_json()
        if e["type"] == kind:
            return e
    raise AssertionError(f"no {kind} event")


def _register(client, h, name, platform, kind="app", caps=()):
    r = client.post("/v1/devices", json={"name": name, "platform": platform, "kind": kind, "capabilities": list(caps)},
                    headers=h)
    assert r.status_code == 200, r.text
    return r.json()


def test_devices_ws_and_remote_commands(client, user, other_user):
    h = user["h"]
    phone = _register(client, h, "Pixel", "android", caps=["notify", "open_url"])
    laptop = _register(client, h, "Laptop", "windows", "agent", caps=["open_app", "open_website"])
    lt = {"Authorization": f"Bearer {laptop['device_token']}"}
    ph = {**h, "X-Device-Id": phone["device"]["id"]}
    lid = laptop["device"]["id"]

    # command to an offline device is refused
    cmd = {"kind": "command", "title": "Open Chrome", "target_device": lid, "action": "open_app", "args": {"name": "chrome"}}
    assert client.post("/v1/tasks", json=cmd, headers=ph).status_code == 409

    with client.websocket_connect("/v1/ws") as lws, client.websocket_connect("/v1/ws") as pws:
        lws.send_json({"type": "auth", "token": laptop["device_token"]})
        assert lws.receive_json()["type"] == "ready"
        pws.send_json({"type": "auth", "token": user["session"]["access_token"], "device_id": phone["device"]["id"]})
        ready = pws.receive_json()
        assert ready["type"] == "ready" and lid in ready["online"]
        assert lws.receive_json() == {"type": "device.status", "device_id": phone["device"]["id"], "online": True}

        devs = {d["name"]: d for d in client.get("/v1/devices", headers=ph).json()}
        assert devs["Laptop"]["online"] and devs["Pixel"]["this_device"]

        # action not declared by the target is refused
        assert client.post("/v1/tasks", json={**cmd, "action": "delete_file"}, headers=ph).status_code == 403
        # another user cannot target this device
        assert client.post("/v1/tasks", json=cmd, headers=other_user["h"]).status_code == 404

        task = client.post("/v1/tasks", json=cmd, headers=ph).json()
        assert task["status"] == "sent"
        ev = lws.receive_json()
        assert ev["type"] == "task.new" and ev["task"]["payload"] == {"action": "open_app", "args": {"name": "chrome"}}
        # only the target device can report results
        assert client.patch(f"/v1/tasks/{task['id']}", json={"status": "done"}, headers=ph).status_code == 403
        done = client.patch(f"/v1/tasks/{task['id']}", json={"status": "done", "result": "Opened chrome."}, headers=lt)
        assert done.json()["status"] == "done"
        types = set()
        for _ in range(3):
            e = pws.receive_json()
            types.add(e["type"])
            if e["type"] == "task.updated" and e["task"]["status"] == "done":
                break
        assert "task.updated" in types

        # status broadcast
        lws.send_json({"type": "status", "status": {"cpu": 12.5, "battery": 80}})
        while True:
            e = pws.receive_json()
            if e["type"] == "device.status" and e.get("status"):
                assert e["status"]["battery"] == 80
                break

        # emergency stop reaches every connection
        assert client.post("/v1/emergency-stop", headers=ph).json()["connections_notified"] == 2
        assert _until(lws, "stop")["type"] == "stop"

        # remote revocation closes the laptop's socket and kills its token
        assert client.delete(f"/v1/devices/{lid}", headers=ph).status_code == 200
        assert _until(lws, "revoked") == {"type": "revoked", "reason": "revoked"}
    assert client.get("/v1/tasks", headers=lt).status_code == 401
    acts = [a["action"] for a in client.get("/v1/activity", headers=h).json()]
    assert {"device.register", "command.sent", "command.finished", "emergency.stop", "device.revoke"} <= set(acts)


def test_ws_rejects_bad_auth(client):
    with client.websocket_connect("/v1/ws") as ws:
        ws.send_json({"type": "auth", "token": "jdt_nope"})
        assert ws.receive_json()["type"] == "error"


def test_conversations_sync_and_clear(client, user):
    h = user["h"]
    c = client.post("/v1/conversations", json={"title": "Plans"}, headers=h).json()
    client.post(f"/v1/conversations/{c['id']}/messages", json={"role": "user", "content": "hello"}, headers=h)
    client.post(f"/v1/conversations/{c['id']}/messages", json={"role": "assistant", "content": "Hi!"}, headers=h)
    msgs = client.get(f"/v1/conversations/{c['id']}/messages", headers=h).json()
    assert [m["content"] for m in msgs] == ["hello", "Hi!"]
    assert client.get(f"/v1/conversations/{c['id']}/messages", params={"after_id": msgs[0]["id"]}, headers=h).json()[0]["content"] == "Hi!"
    assert client.get("/v1/conversations", headers=h).json()[0]["message_count"] == 2
    assert client.get("/v1/conversations/not-a-uuid/messages", headers=h).status_code == 400
    assert client.delete("/v1/conversations", headers=h).json()["deleted"] == 1


def test_todo_tasks(client, user):
    h = user["h"]
    t = client.post("/v1/tasks", json={"kind": "todo", "title": "Buy milk"}, headers=h).json()
    assert t["status"] == "pending"
    assert client.patch(f"/v1/tasks/{t['id']}", json={"status": "done"}, headers=h).json()["status"] == "done"
    assert client.patch(f"/v1/tasks/{t['id']}", json={"status": "pending"}, headers=h).status_code == 409
