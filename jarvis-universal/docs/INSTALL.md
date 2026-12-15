# Installing JARVIS

## 1. What to install (SDKs and tools)

| Tool | Needed for | Size | Link |
|---|---|---|---|
| Python 3.12 (3.11 works) | server, desktop agent | 30 MB | python.org/downloads (tick *Add to PATH*) |
| PostgreSQL 16 or 17 (default), **or** a Supabase project | database | about 300 MB / none | postgresql.org/download/windows · supabase.com |
| Ollama | free local brain | 1 GB, plus models | ollama.com/download |
| Flutter SDK 3.3x+ | building the apps | 2.5 GB | docs.flutter.dev/get-started/install/windows |
| Visual Studio 2022 with *Desktop development with C++* | Windows desktop app | 7 GB | visualstudio.microsoft.com |
| Android Studio (or command-line tools + JDK 17) | Android app | 4 GB | developer.android.com/studio |
| macOS with Xcode 15+ | iOS app only | n/a | Mac App Store |

### Models (downloaded only when you choose to)

| Model | Size | Notes |
|---|---|---|
| `qwen3:4b` (Ollama) | 2.5 GB | default brain, needs 8 GB RAM or more (16 GB recommended) |
| `qwen3:1.7b` | 1.4 GB | for PCs with 8 GB RAM |
| `qwen3:8b` | 5.2 GB | better answers; a GPU with 8 GB+ VRAM recommended |
| `qwen3.5:2b` | 2.7 GB | can also read images ("what's on my screen"); or set a separate `vision_model` such as `qwen2.5vl:3b` |
| Whisper `small` (speech recognition) | 485 MB | `base` 145 MB is faster, `medium` 1.5 GB is more accurate |
| Piper voices, English + Hindi | 63 MB each | `install_models.py` |
| Chromium (Playwright) | 150 MB | only for browser automation |

The **Diagnostics** of the PC agent (`run_agent.py --status`) shows whether the brain is ready. Pick a
smaller model if replies are slow.

## 2. Windows: server, agent and desktop app

```bat
git clone https://github.com/<you>/jarvis-ai.git
cd jarvis-ai\jarvis-universal
setup_windows.bat
```

The setup script:
1. creates `backend\fastapi\.venv` and `desktop_agent\python_agent\.venv` and installs the packages;
2. checks that PostgreSQL is installed, then writes `backend\fastapi\.env` from `.env.example`. It generates `JARVIS_JWT_SECRET`
   and `JARVIS_ENCRYPTION_KEY`, asks for the `postgres` password (hidden), and tests the connection;
3. creates the `jarvis` database and its tables (`scripts\apply_migrations.py`; safe to run again);
4. **asks** before downloading the AI model, the voice models and Chromium.

Then:

```bat
run_backend.bat          :: server for this PC only
run_desktop.bat          :: agent + desktop app (builds the app the first time)
```

Sign up in the desktop app. It registers the PC and pairs the local agent automatically.

### The database: PostgreSQL on this PC (default)

Install PostgreSQL before running the setup: download it from postgresql.org/download/windows and keep port 5432.
Choose a password for the user `postgres`; the setup asks for it. Everything else is automatic. Sign-in is handled by
the JARVIS server (`AUTH_MODE=local`: bcrypt password hashes, signed tokens) and the tables use the same row-level
security as on Supabase.

Your data lives only on this PC, so:
- **Back it up.** `backup_db.bat` writes `backups\jarvis-<date>.dump` and keeps the newest 14.
  To run it daily: `schtasks /Create /SC DAILY /ST 21:00 /TN "JARVIS backup" /TR "C:\path\to\jarvis-universal\backup_db.bat"`.
  Copy backups to another drive; they contain your chats and memories.
- **Restore** with `backup_db.bat restore backups\jarvis-<date>.dump` after stopping `run_backend.bat`. It asks you to type RESTORE first.
- **Phones** reach the server only while this PC is on. At home use `run_backend.bat lan`. Away from home, use
  Tailscale or Cloudflare Tunnel (section 5). Never forward port 8000 on your router.

### Optional: Supabase instead

1. Create a project at supabase.com (the free plan allows 2 active projects).
2. In *Project Settings → Database*, copy the **Session pooler** connection string. Choose option 2 in `setup_env.py` and paste it.
3. In *Project Settings → API*, copy the **publishable (anon) key** for `SUPABASE_ANON_KEY`. It stays on the server.
4. `AUTH_MODE=supabase`: users sign up through Supabase Auth. The server proxies it, so the apps hold no Supabase key.
   If you want instant sign-in, turn off *Confirm email* under Authentication → Providers → Email.

## 3. Android

```bat
build_android.bat https://jarvis.example.com
:: for home testing against run_backend.bat lan:
build_android.bat http://192.168.1.20:8000 debug
```

Release builds only talk to HTTPS servers. To publish or keep stable updates, create a keystore (the command is
in `build_android.bat`) and `android\key.properties`.

On the phone, open **Settings → This phone** in JARVIS to switch on what you want:
- **Stay connected in the background:** a foreground service with *Ask*, *Emergency stop* and *Turn off* buttons.
- **Floating bubble:** needs "Display over other apps", which you grant in system settings.
- **Phone actions:** optional accessibility service. JARVIS explains what it does before you enable it.
- **Quick Settings tile:** add "JARVIS" in the Quick Settings editor.
- **Share → Ask JARVIS:** available in every app's share menu.

## 4. iOS

See [IOS_SETUP.md](IOS_SETUP.md). You need a Mac with Xcode, and the widget and share-extension targets
are added once in Xcode.

## 5. Running the server for all your devices

Phones outside your home network need the server on the internet over **HTTPS**. Any of these work:

- a small VPS running `uvicorn app.main:app` behind Caddy or nginx (automatic HTTPS);
- Cloudflare Tunnel (`cloudflared tunnel --url http://localhost:8000`) from your PC;
- Tailscale (devices on your tailnet reach the PC privately). Release Android builds need HTTPS:
  `tailscale serve --bg 8000` gives the PC an `https://<pc-name>.<tailnet>.ts.net` address to build the app with.

The server is stateless apart from the database, so it can be restarted at any time. With the database on your PC, a VPS
cannot reach it: use Cloudflare Tunnel or Tailscale from the PC instead, or move the database to Supabase.

## 6. Tests

```bash
# backend (needs PostgreSQL; set TEST_DATABASE_ADMIN_URL if not on localhost:54322)
cd backend/fastapi && python -m pytest -q tests
# desktop agent (no Ollama, microphone or server needed)
cd desktop_agent/python_agent && python -m pytest -q tests
# Flutter
cd shared/jarvis_core && flutter test
cd mobile/flutter_app && flutter test
# end to end: server + agent running (see the file's docstring)
python tests/e2e_agent_backend.py
```
