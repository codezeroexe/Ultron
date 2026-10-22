import AppKit
import QuartzCore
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

/// Thin overlay over the orb: a click expands. The orb stays pinned to its corner (no dragging).
final class ClickView: NSView {
    var onClick: (() -> Void)?
    override func acceptsFirstMouse(for event: NSEvent?) -> Bool { true }
    override func mouseDown(with e: NSEvent) {}
    override func mouseUp(with e: NSEvent) { onClick?() }
}

final class OrbController: NSObject, WKScriptMessageHandler, WKUIDelegate, WKNavigationDelegate, NSWindowDelegate {
    static let page = URL(string: "http://localhost:7860/ui/?shell=mac")!
    static let orbSize = NSSize(width: 120, height: 120)
    static let margin: CGFloat = 16

    private(set) var page = PageState()
    var onState: (() -> Void)?

    let panel: OrbPanel
    private let web: WKWebView
    private let glass: NSView
    private let drag = ClickView()
    private let close = NSButton()
    private let quit = NSButton()
    private var full = false
    /// Orb corner: bottom right (default) or top right, chosen in the menu.
    var atTop = UserDefaults.standard.bool(forKey: "orbAtTop") {
        didSet { UserDefaults.standard.set(atTop, forKey: "orbAtTop"); if !full { panel.setFrame(orbFrame(), display: true) } }
    }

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

        // Close button for full mode (top left, like a window's close button): shrinks back to the orb.
        close.image = NSImage(systemSymbolName: "xmark.circle.fill", accessibilityDescription: "Close")
        close.isBordered = false
        close.imageScaling = .scaleProportionallyUpOrDown
        close.contentTintColor = .secondaryLabelColor
        close.frame = NSRect(x: 18, y: 0, width: 22, height: 22)
        close.autoresizingMask = [.maxXMargin, .minYMargin]
        close.isHidden = true
        glass.addSubview(close)
        // Close Ultron (next to it): quits the app, which stops the backend too.
        quit.image = NSImage(systemSymbolName: "power.circle.fill", accessibilityDescription: "Close Ultron")
        quit.toolTip = "Close Ultron"
        quit.isBordered = false
        quit.imageScaling = .scaleProportionallyUpOrDown
        quit.contentTintColor = .secondaryLabelColor
        quit.frame = NSRect(x: 48, y: 0, width: 22, height: 22)
        quit.autoresizingMask = [.maxXMargin, .minYMargin]
        quit.isHidden = true
        quit.target = NSApp
        quit.action = #selector(NSApplication.terminate(_:))
        glass.addSubview(quit)
        super.init()
        close.target = self
        close.action = #selector(closeFull)
        web.configuration.userContentController.add(self, name: "ultron")
        web.uiDelegate = self
        web.navigationDelegate = self
        panel.onEscape = { [weak self] in self?.setMode(full: false) }
        drag.onClick = { [weak self] in self?.setMode(full: true) }
        panel.delegate = self
        panel.setFrame(orbFrame(), display: false)
        // Switching to another app shrinks the full view back to the orb.
        NSWorkspace.shared.notificationCenter.addObserver(forName: NSWorkspace.didActivateApplicationNotification,
                                                          object: nil, queue: .main) { [weak self] n in
            let app = n.userInfo?[NSWorkspace.applicationUserInfoKey] as? NSRunningApplication
            if self?.full == true, app?.processIdentifier != getpid() { self?.setMode(full: false) }
        }
        UNUserNotificationCenter.current().requestAuthorization(options: [.alert, .sound]) { _, _ in }
    }

    private func screenFrame() -> NSRect { (NSScreen.main ?? NSScreen.screens[0]).visibleFrame }

    private func orbFrame() -> NSRect {
        let v = screenFrame(), s = Self.orbSize, m = Self.margin
        return NSRect(x: v.maxX - s.width - m, y: atTop ? v.maxY - s.height - m : v.minY + m, width: s.width, height: s.height)
    }

    @objc private func closeFull() { setMode(full: false) }

    // Full view lost focus (clicked elsewhere, another app): back to the orb.
    func windowDidResignKey(_ n: Notification) { if full { setMode(full: false) } }

    func load() { web.load(URLRequest(url: Self.page)) }

    func show() { js("ultron.setVisible(true)"); panel.orderFrontRegardless() }
    func hide() { setMode(full: false); panel.orderOut(nil); js("ultron.setVisible(false)") }  // hidden orb draws nothing

    func setMode(full f: Bool) {
        guard f != full || !panel.isVisible else { return }
        full = f
        panel.full = f
        drag.isHidden = f
        close.isHidden = !f
        quit.isHidden = !f
        // Full mode fills the screen (menu bar and Dock stay visible); the orb sits in its corner.
        let frame = f ? screenFrame() : orbFrame()
        // Fade, swap, fade back: resizing a live web page frame by frame looked choppy.
        NSAnimationContext.runAnimationGroup({ c in
            c.duration = 0.12
            panel.animator().alphaValue = 0
        }, completionHandler: { [self] in
            panel.setFrame(frame, display: true)
            close.setFrameOrigin(NSPoint(x: 18, y: frame.height - 40))
            quit.setFrameOrigin(NSPoint(x: 48, y: frame.height - 40))
            panel.level = f ? .floating : .statusBar
            (glass as? NSGlassEffectView)?.cornerRadius = f ? 18 : Self.orbSize.width / 2
            js("ultron.setMode('\(f ? "full" : "orb")')")
            panel.orderFrontRegardless()
            if f { panel.makeKey() }
            NSAnimationContext.runAnimationGroup { c in
                c.duration = 0.22
                c.timingFunction = CAMediaTimingFunction(name: .easeOut)
                panel.animator().alphaValue = 1
            }
        })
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
