import Foundation

/// Shared between the app, the widget, the share extension and App Intents through an App Group.
/// Add this file to every one of those targets (see docs/IOS_SETUP.md).
/// It only holds UI hand-offs (pending actions, the last reply for the widget), never tokens or secrets.
enum JarvisShared {
    static let appGroup = "group.ai.jarvis.mobile"
    static let pendingKey = "jarvis.pending_actions"
    static let lastReplyKey = "jarvis.last_reply"
    static let lastReplyAtKey = "jarvis.last_reply_at"

    static var defaults: UserDefaults { UserDefaults(suiteName: appGroup) ?? .standard }

    /// Queue an action for the Flutter app: ["action": "listen" | "open" | "stop" | "share" | "ask", "text": ...]
    static func enqueue(_ action: [String: String]) {
        var list = defaults.array(forKey: pendingKey) as? [[String: String]] ?? []
        list.append(action)
        defaults.set(Array(list.suffix(10)), forKey: pendingKey)
    }

    static func drain() -> [[String: String]] {
        let list = defaults.array(forKey: pendingKey) as? [[String: String]] ?? []
        defaults.removeObject(forKey: pendingKey)
        return list
    }

    static func setLastReply(_ text: String) {
        defaults.set(String(text.prefix(300)), forKey: lastReplyKey)
        defaults.set(Date(), forKey: lastReplyAtKey)
    }

    static var lastReply: String { defaults.string(forKey: lastReplyKey) ?? "Tap to talk to JARVIS" }

    /// jarvis://listen, jarvis://open, jarvis://stop, jarvis://ask?text=...
    static func action(from url: URL) -> [String: String]? {
        guard url.scheme == "jarvis", let host = url.host else { return nil }
        switch host {
        case "listen", "open", "stop", "share":
            return ["action": host]
        case "ask":
            let text = URLComponents(url: url, resolvingAgainstBaseURL: false)?
                .queryItems?.first(where: { $0.name == "text" })?.value ?? ""
            return text.isEmpty ? ["action": "listen"] : ["action": "share", "text": String(text.prefix(8000))]
        default:
            return nil
        }
    }
}
