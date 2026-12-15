# Realtime protocol — `wss://<server>/v1/ws`

All messages are JSON objects with a `type`. HTTP endpoints are described in `openapi.json`
(regenerate with `python scripts/export_openapi.py`).

## Handshake

| Direction | Message |
|---|---|
| client → server (first message, within 10 s) | `{"type":"auth","token":"<access token or jdt_ device token>","device_id":"<uuid, apps only>"}` |
| server → client | `{"type":"ready","user_id":"…","device_id":"…","online":["<device id>", …]}` |
| server → client on failure | `{"type":"error","error":"…"}`, then the socket closes |

Apps authenticate with the user's access token plus their registered `device_id`. PC agents use their device token.
A revoked device is refused.

## Client → server

| `type` | Fields | Effect |
|---|---|---|
| `ping` | — | answered with `{"type":"pong"}` |
| `status` | `status`: flat object (≤ 20 numbers, strings or booleans: battery, cpu, …) | saved on the device and sent to the user's other devices as `device.status` |

Everything else (task progress, messages, memory) goes through HTTP, so it is authorised and audited in one place.

## Server → client events

| `type` | Payload | When |
|---|---|---|
| `device.status` | `device_id`, `online`, optional `status` | a device connects, disconnects or reports status |
| `message.new` | `message` (Message) | a message is stored in any conversation |
| `conversation.updated` | `conversation`, or `deleted: id`, or `cleared: true` | a conversation is created, renamed, deleted, or history is cleared |
| `memory.changed` | `action: "added"` + `memory`, or `action: "deleted"` + `id` | memory edits |
| `preferences.changed` | `key`, `value` | a preference changes |
| `task.new` | `task` (Task) | **to the target device only**: a command or note to run now |
| `task.updated` | `task` (Task) | any task status change, to all of the user's devices |
| `device.revoked` | `device_id` | a device was removed |
| `stop` | `from_device` | emergency stop: stop speaking, cancel AI turns, block automation |
| `revoked` | `reason` | sent to the revoked device just before its socket closes (code 4003) |

## Running a command (target device)

1. Receive `task.new` with `task.kind == "command"`, `task.payload = {"action": "...", "args": {...}}`.
2. Check its own allowlist, the argument rules, the automation switch and the stop flag. Ask the person if the action is sensitive.
3. Report progress with `PATCH /v1/tasks/{id}` and body `{"status": "running" | "awaiting_confirmation" | "done" | "failed" | "rejected", "result": "…"}`.
   Only the target device may report on a command. A finished task cannot change again.

The sender's `run_on_device` call waits up to `REMOTE_COMMAND_WAIT` seconds for a final status. Commands are only
created when the target is online at that moment.
