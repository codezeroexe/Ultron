import AppKit
import WebKit
import UserNotifications

struct PageState {
    var state = "idle"
    var mic = false
    var running = 0
    var awaiting = 0
    var connected = false
}

/// The floating glass panel with the web page inside, plus the page <-> app bridge.
final class OrbPanel: NSPanel {
    var full = false
    var onEscape: (() -> Void)?
    override var canBecomeKey: Bool { full }
    override var canBecomeMain: Bool { false }
    override func sendEvent(_ e: NSEvent) {
        if full, e.type == .keyDown, e.keyCode == 53 { onEscape?(); return }  // Esc
        super.sendEvent(e)
    }
}

/// Thin overlay over the orb: drag moves the panel, a click without movement expands.
final class DragView: NSView {
    var onClick: (() -> Void)?
    var onMoved: (() -> Void)?
    private var start = NSPoint.zero, origin = NSPoint.zero, moved = false
    override func acceptsFirstMouse(for event: NSEvent?) -> Bool { true }
    override func mouseDown(with e: NSEvent) {
        start = NSEvent.mouseLocation; origin = window?.frame.origin ?? .zero; moved = false
    }
    override func mouseDragged(with e: NSEvent) {
        let p = NSEvent.mouseLocation
        if abs(p.x - start.x) + abs(p.y - start.y) > 3 { moved = true }
        if moved { window?.setFrameOrigin(NSPoint(x: origin.x + p.x - start.x, y: origin.y + p.y - start.y)) }
    }
    override func mouseUp(with e: NSEvent) { moved ? onMoved?() : onClick?() }
}

final class OrbController: NSObject, WKScriptMessageHandler, WKUIDelegate, WKNavigationDelegate {
    static let page = URL(string: "http://localhost:7860/ui/?shell=mac")!
    static let orbSize = NSSize(width: 220, height: 220)
    static let fullSize = NSSize(width: 1100, height: 700)

    private(set) var page = PageState()
    var onState: (() -> Void)?

    let panel: OrbPanel
    private let web: WKWebView
    private let glass: NSView
    private let drag = DragView()
    private var full = false
    private var orbOrigin: NSPoint

    var visible: Bool { panel.isVisible }
    var isFull: Bool { full }

    override init() {
        let cfg = WKWebViewConfiguration()
        cfg.mediaTypesRequiringUserActionForPlayback = []
        cfg.preferences.inactiveSchedulingPolicy = .none  // keep JS/audio/WebRTC alive while hidden
        web = WKWebView(frame: .zero, configuration: cfg)
        web.setValue(false, forKey: "drawsBackground")

        panel = OrbPanel(contentRect: NSRect(origin: .zero, size: Self.orbSize),
                         styleMask: [.borderless, .nonactivatingPanel], backing: .buffered, defer: false)
        panel.isOpaque = false
        panel.backgroundColor = .clear
        panel.hasShadow = true
        panel.level = .statusBar
        panel.collectionBehavior = [.canJoinAllSpaces, .fullScreenAuxiliary, .stationary]
        panel.hidesOnDeactivate = false
        panel.isReleasedWhenClosed = false

        let g = NSGlassEffectView()
        g.cornerRadius = Self.orbSize.width / 2
        g.contentView = web
        glass = g
        panel.contentView = glass
        drag.frame = glass.bounds
        drag.autoresizingMask = [.width, .height]
        glass.addSubview(drag)

        if let s = UserDefaults.standard.string(forKey: "orbOrigin") {
            orbOrigin = NSPointFromString(s)
        } else {
            let v = (NSScreen.main ?? NSScreen.screens[0]).visibleFrame
            orbOrigin = NSPoint(x: v.maxX - Self.orbSize.width - 24, y: v.minY + 24)
        }
        super.init()
        web.configuration.userContentController.add(self, name: "ultron")
        web.uiDelegate = self
        web.navigationDelegate = self
        panel.onEscape = { [weak self] in self?.setMode(full: false) }
        drag.onClick = { [weak self] in self?.setMode(full: true) }
        drag.onMoved = { [weak self] in
            guard let self else { return }
            self.orbOrigin = self.panel.frame.origin
            UserDefaults.standard.set(NSStringFromPoint(self.orbOrigin), forKey: "orbOrigin")
        }
        panel.setFrame(NSRect(origin: orbOrigin, size: Self.orbSize), display: false)
        UNUserNotificationCenter.current().requestAuthorization(options: [.alert, .sound]) { _, _ in }
    }

    func load() { web.load(URLRequest(url: Self.page)) }

    func show() { js("ultron.setVisible(true)"); panel.orderFrontRegardless() }
    func hide() { setMode(full: false); panel.orderOut(nil); js("ultron.setVisible(false)") }  // hidden orb draws nothing

    func setMode(full f: Bool) {
        guard f != full || !panel.isVisible else { return }
        full = f
        panel.full = f
        drag.isHidden = f
        js("ultron.setMode('\(f ? "full" : "orb")')")
        var frame = NSRect(origin: orbOrigin, size: Self.orbSize)
        if f {
            let v = (panel.screen ?? NSScreen.main ?? NSScreen.screens[0]).visibleFrame
            frame = NSRect(x: v.midX - Self.fullSize.width / 2, y: v.midY - Self.fullSize.height / 2,
                           width: Self.fullSize.width, height: Self.fullSize.height)
        }
        (glass as? NSGlassEffectView)?.cornerRadius = f ? 28 : Self.orbSize.width / 2
        panel.orderFrontRegardless()
        if f { panel.makeKey() }
        NSAnimationContext.runAnimationGroup { c in
            c.duration = 0.25
            panel.animator().setFrame(frame, display: true)
        }
    }

    func setMic(_ on: Bool) {
        page.mic = on  // optimistic; the page confirms with a `state` message
        js("ultron.setMic(\(on))")
        onState?()
    }

    private func js(_ code: String) { web.evaluateJavaScript("window.ultron && \(code)", completionHandler: nil) }

    // Page just (re)loaded: it starts in orb mode with the mic off, so re-apply ours.
    func webView(_ w: WKWebView, didFinish n: WKNavigation!) {
        if full { js("ultron.setMode('full')") }
        page.mic = false
        onState?()
    }

    func webView(_ w: WKWebView, requestMediaCapturePermissionFor origin: WKSecurityOrigin,
                 initiatedByFrame frame: WKFrameInfo, type: WKMediaCaptureType,
                 decisionHandler: @escaping (WKPermissionDecision) -> Void) {
        decisionHandler(origin.host == "localhost" ? .grant : .deny)
    }

    func userContentController(_ c: WKUserContentController, didReceive m: WKScriptMessage) {
        guard let msg = m.body as? [String: Any], let type = msg["type"] as? String else { return }
        switch type {
        case "state":
            page = PageState(state: msg["state"] as? String ?? "idle", mic: msg["mic"] as? Bool ?? false,
                             running: msg["running"] as? Int ?? 0, awaiting: msg["awaiting"] as? Int ?? 0,
                             connected: msg["connected"] as? Bool ?? false)
            onState?()
        case "expand": setMode(full: true)
        case "collapse": setMode(full: false)
        case "taskDone", "attention":
            let name = msg["name"] as? String ?? "Task"
            let body = type == "taskDone" ? (msg["result"] as? String ?? msg["status"] as? String ?? "")
                                          : (msg["reason"] as? String ?? "Needs approval")
            if !visible {
                show()
                let n = UNMutableNotificationContent()
                n.title = type == "taskDone" ? "\(name) finished" : "\(name) needs you"
                n.body = String(body.prefix(200))
                UNUserNotificationCenter.current().add(UNNotificationRequest(identifier: UUID().uuidString,
                                                                             content: n, trigger: nil))
            }
        default: break
        }
    }
}
