# Security model

## Identities

| Who | Credential | Stored |
|---|---|---|
| User | Supabase Auth (or local bcrypt) access + refresh token | OS secure storage (Keychain / Android Keystore / Windows Credential Locker) via `flutter_secure_storage` |
| App device | the user's JWT + `X-Device-Id` header, checked against the user's non-revoked devices | — |
| PC agent | its own device token `jdt_…`; the server keeps only its SHA-256 | Windows Credential Manager (`keyring`) |
| Desktop app ↔ agent | random token in `%APPDATA%\JARVIS\agent.json` (owner-only), loopback `127.0.0.1` only | regenerated each agent start |

The backend runs every user query as the Postgres role `authenticated` with the user's id in
`request.jwt.claims`, so **row-level security** decides what is visible, not application code. `user_secrets` has no
policies at all: clients can never read it, and the server decrypts keys only when calling an AI provider.

## Remote commands

A command from one device to another runs only if **all** of these hold:

1. the sender is authenticated, and the target belongs to the same user and is not revoked (server);
2. the target is **online** right now on the WebSocket hub (server), so commands are never queued for later;
3. the target advertises the action in its capabilities (server and target);
4. the action is on the target's allowlist and its arguments pass validation (target);
5. the target's automation switch is on and no emergency stop is active (target);
6. sensitive actions are **confirmed by the person at the target device** (dialog; no answer within 60 s counts as no).

Local-only actions are never accepted remotely: deleting files, power actions, and anything that installs software,
sends messages, purchases or changes security settings. There is **no shell tool**, so AI-generated shell commands
cannot run. The desktop calculator parses arithmetic with `ast` and never uses `eval`.

## Kill switches

- **Emergency stop** (desktop header, phone notification, Siri "Stop JARVIS", or the agent's `/stop`): cancels every
  queued command and stops automation on every connected device.
- **Automation off** per device: the device rejects every command.
- **Revoke a device** (Devices → ⋮ → Remove): its token stops working at once, its open connection is closed, and its
  pending commands are cancelled. A PC that was offline forgets its token the next time it is refused.

## Audit

- Server: `jarvis.activity_log` is append-only for users (sign-ins, devices, commands, memory, emergency stops). Shown in Settings → Activity.
- PC: `logs/actions.log` records every tool call with its arguments and outcome, including denied ones.

## Secrets

- No keys in source code. Server keys come from `backend/fastapi/.env`, created by `scripts/setup_env.py` and git-ignored.
- Apps never receive AI provider keys or Supabase keys. The server proxies auth and AI.
- Keys a user adds in Settings are encrypted with Fernet (`JARVIS_ENCRYPTION_KEY`) and can be listed by name only.
- Memory refuses passwords, PINs, API keys, card numbers and similar ("I don't store passwords, keys or other secrets.").

## Transport

- Release Android builds allow HTTPS only. Cleartext is enabled in debug builds for local testing.
- `run_backend.bat lan` warns that it serves plain HTTP. Use HTTPS (Caddy, Cloudflare Tunnel or Tailscale) beyond a trusted home network.
- WebSocket auth is sent in the first message, not in the URL, so tokens never appear in access logs.
- The agent's loopback API sends no CORS headers and rejects browser origins (protects against DNS rebinding and drive-by requests).

## Rotating keys

If an API key was ever pasted into a chat, email or ticket, rotate it at the provider and put the new key only in
`backend/fastapi/.env`, or in the app's Settings → AI keys.
