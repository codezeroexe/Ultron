import AppKit

/// Tells the backend when the screen is unlocked or the Mac wakes, for routines (0.12): the first unlock of the day
/// brings the morning briefing. Every unlock is sent; the backend decides which one is the first of the day.
final class SystemEvents {
    private var observers: [NSObjectProtocol] = []
    var log: ((String) -> Void)?

    func start() {
        observers.append(DistributedNotificationCenter.default().addObserver(
            forName: Notification.Name("com.apple.screenIsUnlocked"), object: nil, queue: .main) { [weak self] _ in
            self?.post("unlock")
        })
        observers.append(NSWorkspace.shared.notificationCenter.addObserver(
            forName: NSWorkspace.didWakeNotification, object: nil, queue: .main) { [weak self] _ in
            self?.post("wake")
        })
    }

    private func post(_ event: String) {
        var r = URLRequest(url: URL(string: "http://localhost:7860/api/event")!)
        r.httpMethod = "POST"
        r.setValue("application/json", forHTTPHeaderField: "Content-Type")
        r.httpBody = try? JSONSerialization.data(withJSONObject: ["event": event])
        URLSession.shared.dataTask(with: r) { [weak self] _, resp, _ in
            let ok = (resp as? HTTPURLResponse)?.statusCode == 200
            DispatchQueue.main.async { self?.log?(ok ? "event sent: \(event)" : "event \(event): backend not reachable") }
        }.resume()
    }
}
