# JARVIS: Universal Personal AI Assistant

One assistant across your Windows PC, laptop, Android phone and iPhone. Conversations, memories, preferences
and tasks are shared through your own server, and devices can send each other commands, for example
"open YouTube on my laptop" from your phone. Every command is checked by the receiving device and needs
your confirmation when it is sensitive.

- **Free core.** The local brain is Ollama (Qwen3). Speech runs locally with faster-whisper and Piper. Gemini, Groq and
  OpenRouter are optional fallbacks, and each has a free tier.
- **Hindi and English.** Hindi, English and Hinglish are detected and answered in the same language, by text or voice.
- **Your data.** Data lives in PostgreSQL on your own PC (or optionally Supabase), with row-level security, so each user can only ever read their own rows. `backup_db.bat` backs it up.
  Memory can be viewed, deleted, cleared and exported from the app.

```
            ┌──────────── Flutter apps (shared jarvis_core package) ─────────────┐
            │  Windows/Linux desktop        Android              iOS             │
            │  orb · tray · hotkey      bubble · tile ·      Siri · widgets ·    │
            │                           share · service      share · push        │
            └──────┬──────────────────────────┬────────────────────┬────────────┘
   127.0.0.1 + token│                HTTPS + WebSocket (JWT / device token)
            ┌──────▼────────┐        ┌──────▼───────────────────────▼──────┐
            │ Desktop agent │◄─WSS──►│ FastAPI backend                     │──► Ollama / Gemini /
            │ Ollama brain  │        │ auth · devices · memory · tasks ·   │    Groq / OpenRouter
            │ voice · auto- │        │ chat orchestration · realtime hub   │
            │ mation · logs │        └──────────────┬──────────────────────┘
            └───────────────┘                       │ RLS (role "authenticated")
                                         PostgreSQL (this PC) or Supabase
```

## Folders

| Path | What it is |
|---|---|
| `backend/fastapi` | Server: auth (Supabase or local), devices, WebSocket hub, shared memory, tasks, AI orchestration with provider fallback, APNs push |
| `database/migrations` | PostgreSQL schema with row-level security (`000` is only for a plain local PostgreSQL) |
| `desktop_agent/python_agent` | Windows agent: local brain (Ollama), automation tools, voice (Whisper, Piper, wake word, VAD), screen understanding, loopback API for the desktop app |
| `desktop/flutter_app` | Desktop app (Windows/Linux): floating always-on-top orb, tray icon, Ctrl+Alt+J hotkey |
| `mobile/flutter_app` | Android and iOS app, with native modules in `android/app/src/main/kotlin` and `ios/` |
| `shared/jarvis_core` | Dart package shared by all apps: API client, realtime, state, futuristic UI |
| `shared/api_contracts` | `openapi.json` (generated) and `websocket.md` |
| `shared/models` | JSON Schemas of the shared records and events |
| `scripts` | `setup_env.py`, `apply_migrations.py`, `export_openapi.py` |
| `tests` | End-to-end test: phone → server → PC agent |
| `docs` | [INSTALL](docs/INSTALL.md) · [ARCHITECTURE](docs/ARCHITECTURE.md) · [SECURITY](docs/SECURITY.md) · [PERMISSIONS & COSTS](docs/PERMISSIONS_AND_COSTS.md) · [iOS setup](docs/IOS_SETUP.md) |

## Quick start (Windows)

```bat
setup_windows.bat                 :: checks PostgreSQL, Python packages, .env with generated secrets, database tables; asks before big downloads
run_backend.bat                   :: the server on http://127.0.0.1:8000  (add "lan" to reach it from your phone on home Wi-Fi)
run_desktop.bat                   :: desktop agent + desktop app
build_android.bat https://your-server        :: Android APK
backup_db.bat                     :: back up the database (backup_db.bat restore FILE to restore)
```

Full instructions, the SDKs you need and model sizes are in [docs/INSTALL.md](docs/INSTALL.md).

## Feature status

| Area | Status |
|---|---|
| Auth (Supabase Auth or local), device registration, revocation, refresh tokens | Done, tested |
| Shared memory, conversations, preferences, tasks, activity log, export, clear history | Done, tested (RLS isolation test) |
| AI orchestration: Ollama → Gemini → Groq → OpenRouter fallback, tools, memory, summaries | Done, tested (live Ollama, Gemini fallback) |
| Cross-device commands over WebSocket: online + authenticated + authorized checks, local confirmation | Done, tested end to end |
| Emergency stop on all devices, automation off switch, audit logs | Done, tested |
| Desktop agent: apps, websites, folders, file search, volume, brightness, keyboard, browser automation, screenshots, system monitor | Done (stages 1–3) |
| Voice: faster-whisper STT, Piper TTS (English and Hindi voices), VAD, push-to-talk, "Hey JARVIS" wake word, interruption, speed | Done, tested with synthesized audio |
| Screen understanding with a local vision model | Done, tested |
| Desktop app: orb, tray, hotkey, pairing with the agent | Done, tested on Linux. Windows build needs a Windows PC |
| Android: bubble, Quick Settings tile, notification actions, foreground service, share sheet, optional accessibility | Done; APK builds; Dart logic tested. Not yet run on a device |
| Android "Hey JARVIS" (always listening, also with the phone locked; on-device openWakeWord, off by default) | Done; detector matches the Python original exactly on test clips; APK builds. Not yet run on a device |
| iOS: Siri Shortcuts / App Intents, widgets, share extension, push | Code written. Building needs a Mac with Xcode (see docs/IOS_SETUP.md) |
