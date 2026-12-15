import Flutter
import UIKit
import UserNotifications
#if canImport(WidgetKit)
import WidgetKit
#endif

/// iOS side of the channels the Dart code uses (same names as Android):
///   EventChannel  "jarvis/actions" - Siri / Shortcuts, widgets, share extension, URL scheme, push token
///   MethodChannel "jarvis/native"  - updateWidget(text), registerPush()
final class JarvisNative: NSObject, FlutterStreamHandler {
    static let shared = JarvisNative()
    private var sink: FlutterEventSink?
    private var pending: [[String: String]] = []

    func attach(messenger: FlutterBinaryMessenger) {
        FlutterEventChannel(name: "jarvis/actions", binaryMessenger: messenger).setStreamHandler(self)
        FlutterMethodChannel(name: "jarvis/native", binaryMessenger: messenger).setMethodCallHandler { call, result in
            switch call.method {
            case "updateWidget":
                let text = (call.arguments as? [String: Any])?["text"] as? String ?? ""
                JarvisShared.setLastReply(text)
                #if canImport(WidgetKit)
                if #available(iOS 14.0, *) { WidgetCenter.shared.reloadAllTimelines() }
                #endif
                result(true)
            case "registerPush":
                UNUserNotificationCenter.current().requestAuthorization(options: [.alert, .sound, .badge]) { granted, _ in
                    DispatchQueue.main.async {
                        if granted { UIApplication.shared.registerForRemoteNotifications() }
                        result(granted)
                    }
                }
            default:
                result(FlutterMethodNotImplemented)
            }
        }
    }

    /// Deliver an action to Flutter now, or when it starts listening.
    func emit(_ action: [String: String]) {
        if let sink = sink { sink(action) } else { pending.append(action) }
    }

    /// Actions queued by App Intents, widgets or the share extension while the app was closed.
    func flushShared() {
        JarvisShared.drain().forEach(emit)
    }

    func onListen(withArguments arguments: Any?, eventSink events: @escaping FlutterEventSink) -> FlutterError? {
        sink = events
        pending.forEach { events($0) }
        pending.removeAll()
        flushShared()
        return nil
    }

    func onCancel(withArguments arguments: Any?) -> FlutterError? {
        sink = nil
        return nil
    }
}
