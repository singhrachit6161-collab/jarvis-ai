# Architecture

## Components

**Backend (`backend/fastapi`)**: the only thing the apps talk to.
- `routes/auth.py`: sign up, sign in, refresh and profile. Proxies Supabase Auth, or uses local bcrypt + HS256 JWT.
- `routes/devices.py`: register a device (the agent gets a one-time device token), list, rename, revoke.
- `routes/ws.py` + `hub.py`: the WebSocket at `/v1/ws`. Tracks which devices are online, fans out events, and routes commands.
- `routes/data.py`: conversations, messages, memories, preferences, tasks, activity, export, secrets, emergency stop.
- `routes/chat.py` + `ai/`: `POST /v1/chat` streams Server-Sent Events. `orchestrator.py` builds the context
  (summary, recent history, matching memories, the user's devices and their actions, a language rule), then runs the
  tool loop over `providers.py`. Every provider uses the OpenAI-compatible API (Ollama, Gemini, Groq, OpenRouter), with
  fallback when one fails before streaming starts.
- `services/push.py`: APNs for offline iPhones.

**Database (`database/migrations`)**: schema `jarvis` with tables `profiles`, `devices`, `conversations`, `messages`,
`memories` (full-text index), `preferences`, `tasks`, `activity_log`, `user_secrets` and `local_credentials`. RLS policies
restrict every table to `auth.uid()`.

**Desktop agent (`desktop_agent/python_agent`)**
- `core/`: intent router (fast path for common English, Hindi and Hinglish commands), AI engine with tool loop,
  tool registry with risk levels, permission manager (validation, confirmation, emergency stop, logging), calculator.
- `automation/` and `services/`: apps, browser, files, keyboard and mouse, system controls, monitor, weather, search, screen vision.
- `voice/`: microphone capture with energy VAD, faster-whisper, Piper with English and Hindi voices, openWakeWord, interruptible playback.
- `agent/cloud_link.py`: device-token WebSocket to the server. Runs allowed remote commands through the permission
  manager, shares memories, syncs local-brain conversations, and honours stop and revocation.
- `agent/local_api.py`: loopback API for the desktop app (`/health /chat /voice/* /stop /pair …`).

**Apps (`shared/jarvis_core` + desktop + mobile)**
- `JarvisController`: session, device registration, realtime events, chat (cloud or local brain), voice, and incoming commands
  (automation switch → capability check → `PlatformBridge.runCommand` with a confirmation callback).
- `PlatformBridge` is implemented per app (`DesktopBridge`, `MobileBridge`), keeping native code out of the shared core.
- Native modules: Kotlin services in `mobile/flutter_app/android/app/src/main/kotlin/ai/jarvis/jarvis_mobile/`, and Swift in
  `mobile/flutter_app/ios/` (App Intents, WidgetKit, share extension), behind the same two channels
  `jarvis/native` and `jarvis/actions`.

## Flows

**Chat on the phone**: `POST /v1/chat` → orchestrator → provider (Ollama first) → tokens stream back over SSE →
messages are stored → `message.new` goes to the user's other devices, which update their open conversation.

**Chat on the PC with the local brain**: desktop app → agent `/chat` → Ollama with local tools → the exchange is
synced to `/v1/conversations/{id}/messages`, so the phone sees it too.

**"Open YouTube on my laptop" from the phone**: the AI calls `run_on_device` → the server checks the target
(owner, not revoked, online, capability) → creates the task → `task.new` goes to the laptop's agent → the agent validates
and asks if needed → it reports `running`, `awaiting_confirmation`, then `done` or `rejected` → the AI tells the user.

**Emergency stop**: any device → `POST /v1/emergency-stop` → queued commands are cancelled → `stop` goes to every
connection → agents set their stop flag and cancel the AI turn, and apps stop speaking.

## Realtime events

See `shared/api_contracts/websocket.md` and `shared/models/jarvis.schema.json`.
