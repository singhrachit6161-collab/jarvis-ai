import AppIntents
import Foundation

// Siri & Shortcuts (iOS 16+). Each intent opens JARVIS and hands the request to the app, which then
// talks to your JARVIS server with your signed-in session. No request is executed silently.

@available(iOS 16.0, *)
struct AskJarvisIntent: AppIntent {
    static var title: LocalizedStringResource = "Ask JARVIS"
    static var description = IntentDescription("Send a question or request to JARVIS.")
    static var openAppWhenRun = true

    @Parameter(title: "Request", requestValueDialog: "What should I ask JARVIS?")
    var request: String

    func perform() async throws -> some IntentResult {
        JarvisShared.enqueue(["action": "share", "text": String(request.prefix(8000))])
        return .result()
    }
}

@available(iOS 16.0, *)
struct ListenIntent: AppIntent {
    static var title: LocalizedStringResource = "Talk to JARVIS"
    static var description = IntentDescription("Open JARVIS and start listening.")
    static var openAppWhenRun = true

    func perform() async throws -> some IntentResult {
        JarvisShared.enqueue(["action": "listen"])
        return .result()
    }
}

@available(iOS 16.0, *)
struct EmergencyStopIntent: AppIntent {
    static var title: LocalizedStringResource = "JARVIS emergency stop"
    static var description = IntentDescription("Stop all JARVIS automation on all your devices.")
    static var openAppWhenRun = true

    func perform() async throws -> some IntentResult {
        JarvisShared.enqueue(["action": "stop"])
        return .result()
    }
}

@available(iOS 16.0, *)
struct JarvisShortcuts: AppShortcutsProvider {
    static var appShortcuts: [AppShortcut] {
        AppShortcut(intent: ListenIntent(),
                    phrases: ["Talk to \(.applicationName)", "Hey \(.applicationName)", "Open \(.applicationName) voice"],
                    shortTitle: "Talk to JARVIS", systemImageName: "waveform.circle")
        AppShortcut(intent: AskJarvisIntent(),
                    phrases: ["Ask \(.applicationName)", "Ask \(.applicationName) something"],
                    shortTitle: "Ask JARVIS", systemImageName: "bubble.left.and.text.bubble.right")
        AppShortcut(intent: EmergencyStopIntent(),
                    phrases: ["Stop \(.applicationName)", "\(.applicationName) emergency stop"],
                    shortTitle: "Emergency stop", systemImageName: "stop.circle")
    }
}
