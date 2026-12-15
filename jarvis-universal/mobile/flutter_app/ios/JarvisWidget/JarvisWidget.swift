import SwiftUI
import WidgetKit

// Home Screen (small / medium) and Lock Screen (circular / rectangular / inline) widgets.
// Tapping opens jarvis://listen. The medium and rectangular widgets show JARVIS's last reply,
// which the app writes to the shared App Group after each answer.

struct JarvisEntry: TimelineEntry {
    let date: Date
    let lastReply: String
}

struct JarvisProvider: TimelineProvider {
    func placeholder(in context: Context) -> JarvisEntry { JarvisEntry(date: Date(), lastReply: "All systems online.") }
    func getSnapshot(in context: Context, completion: @escaping (JarvisEntry) -> Void) {
        completion(JarvisEntry(date: Date(), lastReply: JarvisShared.lastReply))
    }
    func getTimeline(in context: Context, completion: @escaping (Timeline<JarvisEntry>) -> Void) {
        // Reloaded by the app (WidgetCenter.reloadAllTimelines) whenever there is a new reply.
        completion(Timeline(entries: [JarvisEntry(date: Date(), lastReply: JarvisShared.lastReply)], policy: .never))
    }
}

private let cyan = Color(red: 0.13, green: 0.83, blue: 0.93)

struct Orb: View {
    var size: CGFloat
    var body: some View {
        ZStack {
            Circle().stroke(cyan.opacity(0.35), lineWidth: size * 0.06)
            Circle().stroke(cyan, style: StrokeStyle(lineWidth: size * 0.05, dash: [size * 0.12, size * 0.08]))
                .padding(size * 0.12)
            Circle().fill(RadialGradient(colors: [.white, cyan, cyan.opacity(0.2)], center: .center,
                                         startRadius: 0, endRadius: size * 0.22))
                .padding(size * 0.28)
        }
        .frame(width: size, height: size)
    }
}

struct JarvisWidgetView: View {
    @Environment(\.widgetFamily) var family
    let entry: JarvisEntry

    var body: some View {
        switch family {
        case .accessoryCircular:
            ZStack { AccessoryWidgetBackground(); Image(systemName: "waveform.circle.fill").font(.title) }
        case .accessoryInline:
            Label("Ask JARVIS", systemImage: "waveform")
        case .accessoryRectangular:
            VStack(alignment: .leading) {
                Label("JARVIS", systemImage: "waveform").font(.headline)
                Text(entry.lastReply).font(.caption).lineLimit(2)
            }
        case .systemMedium:
            HStack(spacing: 14) {
                Orb(size: 74)
                VStack(alignment: .leading, spacing: 6) {
                    Text("JARVIS").font(.system(.headline, design: .rounded)).foregroundColor(cyan)
                    Text(entry.lastReply).font(.footnote).foregroundColor(.white.opacity(0.85)).lineLimit(4)
                }
                Spacer(minLength: 0)
            }
        default:
            VStack(spacing: 8) {
                Orb(size: 70)
                Text("Tap to talk").font(.caption).foregroundColor(cyan)
            }
        }
    }
}

struct JarvisWidget: Widget {
    var body: some WidgetConfiguration {
        StaticConfiguration(kind: "JarvisWidget", provider: JarvisProvider()) { entry in
            if #available(iOS 17.0, *) {
                JarvisWidgetView(entry: entry)
                    .containerBackground(for: .widget) { Color(red: 0.02, green: 0.04, blue: 0.08) }
                    .widgetURL(URL(string: "jarvis://listen"))
            } else {
                JarvisWidgetView(entry: entry)
                    .padding()
                    .background(Color(red: 0.02, green: 0.04, blue: 0.08))
                    .widgetURL(URL(string: "jarvis://listen"))
            }
        }
        .configurationDisplayName("JARVIS")
        .description("Tap to talk to JARVIS and see its latest reply.")
        .supportedFamilies(supportedFamilies)
    }

    private var supportedFamilies: [WidgetFamily] {
        if #available(iOS 16.0, *) {
            return [.systemSmall, .systemMedium, .accessoryCircular, .accessoryRectangular, .accessoryInline]
        }
        return [.systemSmall, .systemMedium]
    }
}

@main
struct JarvisWidgetBundle: WidgetBundle {
    var body: some Widget { JarvisWidget() }
}
