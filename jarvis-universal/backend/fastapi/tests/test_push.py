"""iOS push: token registration rules and the APNs request (Apple's server is replaced by a mock transport)."""

import json

import httpx
import jwt
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec

TOKEN = "ab" * 32


def _device(client, h, name, platform="ios"):
    r = client.post("/v1/devices", headers=h, json={"name": name, "platform": platform})
    assert r.status_code == 200, r.text
    return r.json()["device"]["id"]


def test_push_token_rules(client, user):
    h = user["h"]
    phone = _device(client, h, "iPhone")
    laptop = _device(client, h, "Laptop", "windows")
    ph = h | {"X-Device-Id": phone}
    assert client.patch(f"/v1/devices/{phone}", headers=ph, json={"push_token": "not-hex"}).status_code == 422
    # another device of the same user cannot set this phone's token
    assert client.patch(f"/v1/devices/{phone}", headers=h | {"X-Device-Id": laptop},
                        json={"push_token": TOKEN}).status_code == 403
    r = client.patch(f"/v1/devices/{phone}", headers=ph, json={"push_token": TOKEN})
    assert r.status_code == 200 and "push_token" not in r.json()
    assert all("push_token" not in d for d in client.get("/v1/devices", headers=ph).json())


def test_offline_note_is_pushed(client, user, tmp_path, monkeypatch):
    from app.config import settings
    from app.services import push

    key = ec.generate_private_key(ec.SECP256R1())
    pem = key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption())
    (tmp_path / "AuthKey.p8").write_bytes(pem)
    monkeypatch.setattr(settings, "apns_key_file", str(tmp_path / "AuthKey.p8"))
    monkeypatch.setattr(settings, "apns_key_id", "KEY1234567")
    monkeypatch.setattr(settings, "apns_team_id", "TEAM123456")
    monkeypatch.setattr(settings, "apns_topic", "ai.jarvis.jarvisMobile")
    monkeypatch.setattr(push, "_jwt_cache", None)

    sent = []
    answer = {"status": 200}

    def apple(request: httpx.Request) -> httpx.Response:
        sent.append(request)
        if answer["status"] == 200:
            return httpx.Response(200)
        return httpx.Response(answer["status"], json={"reason": "Unregistered"})

    monkeypatch.setattr(push, "_client", httpx.AsyncClient(transport=httpx.MockTransport(apple)))

    h = user["h"]
    phone = _device(client, h, "iPhone")
    laptop = _device(client, h, "Laptop", "windows")
    client.patch(f"/v1/devices/{phone}", headers=h | {"X-Device-Id": phone}, json={"push_token": TOKEN})

    r = client.post("/v1/tasks", headers=h | {"X-Device-Id": laptop},
                    json={"kind": "notify", "title": "Buy milk", "body": "On the way home", "target_device": phone})
    assert r.status_code == 200, r.text
    assert len(sent) == 1
    req = sent[0]
    assert req.url.path == f"/3/device/{TOKEN}" and req.url.host == "api.sandbox.push.apple.com"
    assert req.headers["apns-topic"] == "ai.jarvis.jarvisMobile"
    tok = req.headers["authorization"].split()[1]
    assert jwt.get_unverified_header(tok)["kid"] == "KEY1234567"
    claims = jwt.decode(tok, key.public_key(), algorithms=["ES256"])
    assert claims["iss"] == "TEAM123456"
    body = json.loads(req.content)
    assert body["aps"]["alert"] == {"title": "Buy milk", "body": "On the way home"} and body["task_id"] == r.json()["id"]

    # Apple says the token is dead: it is removed, and no further pushes are attempted.
    answer["status"] = 410
    client.post("/v1/tasks", headers=h | {"X-Device-Id": laptop},
                json={"kind": "notify", "title": "Second", "target_device": phone})
    client.post("/v1/tasks", headers=h | {"X-Device-Id": laptop},
                json={"kind": "notify", "title": "Third", "target_device": phone})
    assert len(sent) == 2
