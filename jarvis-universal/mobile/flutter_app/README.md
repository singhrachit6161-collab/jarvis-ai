# JARVIS for Android and iPhone (Flutter)

Chat, voice (on-device speech recognition and TTS, Hindi and English), shared memory, devices and remote commands.

Native modules:
- `android/app/src/main/kotlin/ai/jarvis/jarvis_mobile/`: foreground service with notification actions, floating bubble,
  Quick Settings tile, share target, and an optional accessibility service (with consent).
- `ios/`: Siri / App Intents, widgets, share extension and push notifications.
  See `docs/IOS_SETUP.md` for the two Xcode targets to add.

Both platforms use the channels `jarvis/native` (methods) and `jarvis/actions` (events). Dart code is in `lib/native_bridge.dart` and `lib/mobile_bridge.dart`.

```bash
flutter pub get
flutter run --dart-define=JARVIS_SERVER=http://<pc-lan-ip>:8000        # debug build: http allowed
flutter build apk --release --dart-define=JARVIS_SERVER=https://jarvis.example.com
```

`build_android.bat` in the project root wraps the release build. Permissions are explained in `docs/PERMISSIONS_AND_COSTS.md`.
