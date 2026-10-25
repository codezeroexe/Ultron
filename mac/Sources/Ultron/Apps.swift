import AppKit
import Carbon

/// Ultron in other apps (0.17): the right-click Services menu ("Ask Ultron About This", "Remind Me About This") and
/// ultron:// links. Both only pass text to the backend (talker/server/apps.py, routes in bot.py), which treats it as
/// data: a link can ask or brief, and a routine from a link waits for the user's yes. Services are declared in
/// Info.plist by build.sh (NSServices, CFBundleURLTypes); macOS calls the methods below by those names.
/// Anything that arrives before the backend is up waits for it (a link can launch the app).
final class AppsBridge: NSObject {
    var log: ((String) -> Void)?
    /// Show the orb, so the answer is seen; and open the full view (ultron://show).
    var onShow: (() -> Void)?
    var onFull: (() -> Void)?
    private var ready = false
    private var waiting: [() -> Void] = []

    /// Called before launch finishes, so a link that launched the app is caught.
    func installLinks() {
        NSAppleEventManager.shared().setEventHandler(self, andSelector: #selector(handleURL(_:withReply:)),
            forEventClass: AEEventClass(kInternetEventClass), andEventID: AEEventID(kAEGetURL))
    }

    /// The backend answered its first ping: send what waited.
    func backendReady() {
        ready = true
        let w = waiting
        waiting = []
        w.forEach { $0() }
    }

    private func whenReady(_ f: @escaping () -> Void) { if ready { f() } else { waiting.append(f) } }

    // MARK: Services (NSMessage names in Info.plist: askAboutThis, remindAboutThis)
    @objc func askAboutThis(_ pboard: NSPasteboard, userData: String?, error: AutoreleasingUnsafeMutablePointer<NSString>) {
        guard let text = Self.text(pboard) else { return }
        whenReady { [self] in
            onShow?()
            post("/api/ask", ["text": text, "source": "services"])
        }
    }

    @objc func remindAboutThis(_ pboard: NSPasteboard, userData: String?, error: AutoreleasingUnsafeMutablePointer<NSString>) {
        guard let text = Self.text(pboard) else { return }
        whenReady { [self] in post("/api/remind", ["text": text, "source": "services"]) }
    }

    private static func text(_ pboard: NSPasteboard) -> String? {
        guard let s = pboard.string(forType: .string)?.trimmingCharacters(in: .whitespacesAndNewlines), !s.isEmpty else { return nil }
        return String(s.prefix(4000))
    }

    // MARK: ultron:// links. The backend parses them (apps.parse_link); only "show" is handled here.
    @objc func handleURL(_ event: NSAppleEventDescriptor, withReply reply: NSAppleEventDescriptor) {
        guard let s = event.paramDescriptor(forKeyword: AEKeyword(keyDirectObject))?.stringValue,
              s.lowercased().hasPrefix("ultron:"), s.count <= 5000 else { return }
        let host = URLComponents(string: s)?.host?.lowercased()
        log?("link: \(host ?? "?")")  // not the whole link: it can carry text
        whenReady { [self] in
            if host == "show" { onFull?(); return }
            onShow?()
            post("/api/link", ["url": s])
        }
    }

    private func post(_ path: String, _ body: [String: Any]) {
        guard let url = URL(string: "http://localhost:7860" + path) else { return }
        var r = URLRequest(url: url)
        r.httpMethod = "POST"
        r.timeoutInterval = 30  // /api/ask waits up to 15 s for the page to connect
        r.setValue("application/json", forHTTPHeaderField: "Content-Type")
        r.httpBody = try? JSONSerialization.data(withJSONObject: body)
        URLSession.shared.dataTask(with: r) { [weak self] _, resp, _ in
            let code = (resp as? HTTPURLResponse)?.statusCode ?? 0
            DispatchQueue.main.async { self?.log?(code == 200 ? "\(path) sent" : "\(path): status \(code)") }
        }.resume()
    }
}
