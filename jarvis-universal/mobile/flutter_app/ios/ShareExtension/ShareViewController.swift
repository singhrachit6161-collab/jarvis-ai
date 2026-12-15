import UIKit
import UniformTypeIdentifiers

/// "Share > JARVIS": takes shared text or a link, hands it to the JARVIS app through the App Group,
/// and tells the user it is ready. The extension never talks to the network and holds no credentials;
/// the app sends it (with the user's session) the next time it is opened.
class ShareViewController: UIViewController {
    override func viewDidAppear(_ animated: Bool) {
        super.viewDidAppear(animated)
        Task { await collect() }
    }

    private func collect() async {
        var parts: [String] = []
        let items = (extensionContext?.inputItems as? [NSExtensionItem]) ?? []
        for item in items {
            if let t = item.attributedContentText?.string, !t.isEmpty { parts.append(t) }
            for provider in item.attachments ?? [] {
                if provider.hasItemConformingToTypeIdentifier(UTType.url.identifier),
                   let url = try? await provider.loadItem(forTypeIdentifier: UTType.url.identifier) as? URL {
                    parts.append(url.absoluteString)
                } else if provider.hasItemConformingToTypeIdentifier(UTType.plainText.identifier),
                          let text = try? await provider.loadItem(forTypeIdentifier: UTType.plainText.identifier) as? String {
                    parts.append(text)
                }
            }
        }
        let text = parts.joined(separator: "\n").trimmingCharacters(in: .whitespacesAndNewlines)
        await MainActor.run { finish(text: text) }
    }

    private func finish(text: String) {
        guard !text.isEmpty else {
            extensionContext?.cancelRequest(withError: NSError(domain: "JARVIS", code: 1))
            return
        }
        JarvisShared.enqueue(["action": "share", "text": String(text.prefix(8000))])
        let alert = UIAlertController(title: "Sent to JARVIS",
                                      message: "Open JARVIS to see the answer.", preferredStyle: .alert)
        alert.addAction(UIAlertAction(title: "OK", style: .default) { _ in
            self.extensionContext?.completeRequest(returningItems: nil)
        })
        present(alert, animated: true)
    }
}
