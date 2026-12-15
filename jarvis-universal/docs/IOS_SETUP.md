# iOS setup (needs a Mac with Xcode 15+)

The Runner app target is already configured:
- App Intents (Siri / Shortcuts) in `ios/Runner/JarvisIntents.swift`;
- the URL scheme `jarvis://`, microphone and speech strings, App Group and push entitlements;
- iOS 16 minimum.

The **widget** and **share extension** source files are in the repo, but their Xcode targets have to be created once,
because Xcode generates signing and target settings that can't be written reliably by hand.

## 1. Open and sign

```bash
cd jarvis-universal/mobile/flutter_app
flutter pub get
open ios/Runner.xcworkspace
```

1. Select **Runner → Signing & Capabilities**. Choose your Team, and change the bundle id if `ai.jarvis.jarvisMobile` is taken.
2. Check that **App Groups** lists `group.ai.jarvis.mobile` (rename it in all three `.entitlements` files and in
   `JarvisShared.swift` if you change it) and that **Push Notifications** is present.

## 2. Widget target

1. **File → New → Target → Widget Extension**. Name it `JarvisWidget`. Untick *Include Configuration App Intent* and *Live Activity*.
2. Delete the Swift files Xcode generated in the new group. Then **Add Files…** and add `ios/JarvisWidget/JarvisWidget.swift`
   and `ios/JarvisWidget/Info.plist`, with the JarvisWidget target ticked.
3. Select `ios/Runner/JarvisShared.swift`. In the File Inspector, tick **JarvisWidget** under *Target Membership*.
4. JarvisWidget → Signing & Capabilities → **+ App Groups** → `group.ai.jarvis.mobile`
   (or set *Code Signing Entitlements* to `JarvisWidget/JarvisWidget.entitlements`).
5. Set the target's *iOS Deployment Target* to 16.0.

## 3. Share extension target

1. **File → New → Target → Share Extension**. Name it `ShareExtension`.
2. Replace the generated `ShareViewController.swift` and `Info.plist` with the ones in `ios/ShareExtension/`. Delete `MainInterface.storyboard`.
3. Tick **ShareExtension** in the Target Membership of `JarvisShared.swift`.
4. Add the App Group `group.ai.jarvis.mobile`, and set the deployment target to 16.0.

## 4. Build

```bash
flutter build ios --dart-define=JARVIS_SERVER=https://jarvis.example.com
```

or press Run in Xcode with your iPhone connected.

## 5. Push notifications (optional, paid developer account)

1. developer.apple.com → Keys → **+** → enable *Apple Push Notifications service*, then download `AuthKey_XXXX.p8`.
2. On the server, set these in `backend/fastapi/.env`:
   `APNS_KEY_FILE=/path/AuthKey_XXXX.p8`, `APNS_KEY_ID`, `APNS_TEAM_ID`, `APNS_TOPIC=<bundle id>`,
   `APNS_SANDBOX=true` for Xcode builds and `false` for TestFlight and the App Store.
3. For App Store builds, change `aps-environment` in `Runner.entitlements` to `production`.

The app registers its push token after sign-in. Notes sent to the iPhone while it is offline then arrive as notifications.

## What each piece does

| Piece | How it reaches the app |
|---|---|
| "Hey Siri, talk to JARVIS" / "Ask JARVIS …" / "Stop JARVIS" | App Intent → App Group queue → app opens → `jarvis/actions` event |
| Home or Lock Screen widget | `jarvis://listen` link |
| Share → JARVIS | share extension → App Group queue; the app sends it to JARVIS when opened |
| Push | APNs → notification; the app catches up on tasks when opened |
