# JARVIS for Windows (Flutter)

The desktop app: orb UI, chat, memory, devices, settings, and the system tray with a global hotkey.
It works with the **desktop agent** (`desktop_agent/python_agent`), which does the local AI, voice and automation,
over a loopback API secured with a token. The app never runs automation itself.

```bash
flutter pub get
flutter run -d windows --dart-define=JARVIS_SERVER=http://127.0.0.1:8000
flutter build windows --release --dart-define=JARVIS_SERVER=https://jarvis.example.com
```

Or run `run_desktop.bat` from the project root, which starts the agent too.
Shared UI and logic live in `shared/jarvis_core`; Windows-specific code is in `lib/desktop_bridge.dart`.
Needs Visual Studio 2022 with "Desktop development with C++" (see `docs/INSTALL.md`).
