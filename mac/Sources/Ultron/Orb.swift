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
    /// Just shrunk with Esc: the orb keeps focus for a few seconds so a second Esc can hide Ultron.
    var escArmed = false
    var onEscape: (() -> Void)?
    override var canBecomeKey: Bool { full || escArmed }
    override var canBecomeMain: Bool { false }
    override func sendEvent(_ e: NSEvent) {
        if full || escArmed, e.type == .keyDown, e.keyCode == 53 { onEscape?(); return }  // Esc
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
    // ---- 0.15 notch ----
    /// Set while Ultron lives in the notch (Notch.swift): the same web view sits in the notch's panel instead.
    private(set) var notch: NotchController?
    private var pageURL: URL { notch == nil ? Self.page : URL(string: "http://localhost:7860/ui/?shell=notch")! }
    /// The panel that takes Esc: the notch's in the notch, else the orb's.
    private var keyPanel: OrbPanel { notch?.panel ?? panel }
    // ---- end 0.15 notch ----
    static let orbSize = NSSize(width: 120, height: 120)
    static let margin: CGFloat = 16

    private(set) var page = PageState()
    /// The personality the page reports (0.7.4), the list for the menu, and its accent colour for the menu-bar ring.
    private(set) var personality = "ultron", accent: NSColor?
    private(set) var personalities: [(id: String, name: String)] = []
    /// 0.9.1: "addressed" (answer only when meant for Ultron) or "always".
    private(set) var listenMode = "addressed"
    var onState: (() -> Void)?
    /// Caption / approval messages from the page, for the bubble.
    var onBubble: (([String: Any]) -> Void)?

    let panel: OrbPanel
    private let web: WKWebView
    private let glass = NSGlassEffectView()  // background only; the page sits above it, so the glass can morph freely
    private let container = NSView()
    /// Our own dark tint over the glass. The glass's tintColor only shows while the window has keyboard focus,
    /// so the orb flipped between dark and light; this layer looks the same either way.
    private let dim = NSView()
    /// A frosted layer under the glass: Liquid Glass alone blurs the desktop only lightly.
    private let frost = NSVisualEffectView()
    private let drag = ClickView()
    private let close = NSButton()
    private let quit = NSButton()
    private var full = false
    private var morph: (from: NSRect, to: NSRect, r0: CGFloat, r1: CGFloat, t0: CFTimeInterval, dur: Double)?
    private var link: CADisplayLink?
    /// Orb corner: bottom right (default) or top right, chosen in the menu.
    var atTop = UserDefaults.standard.bool(forKey: "orbAtTop") {
        didSet { UserDefaults.standard.set(atTop, forKey: "orbAtTop"); if !full && morph == nil { settle(orbFrame()) } }
    }

    var visible: Bool { notch?.summoned ?? panel.isVisible }  // 0.15: the notch panel never leaves the screen
    var isFull: Bool { full }

    override init() {
        let cfg = WKWebViewConfiguration()
        cfg.mediaTypesRequiringUserActionForPlayback = []
        cfg.preferences.inactiveSchedulingPolicy = .none  // keep JS/audio/WebRTC alive while hidden
        web = FirstClickWebView(frame: .zero, configuration: cfg)  // 0.15: the notch's buttons work on the first click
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

        panel.appearance = NSAppearance(named: .darkAqua)
        panel.contentView = container
        glass.cornerRadius = Self.orbSize.width / 2
        dim.wantsLayer = true
        // Pure black, not grey, over the frost. Tune with: defaults write dev.ultron.app glassDim 0.6
        let darkness = UserDefaults.standard.object(forKey: "glassDim") as? Double ?? 0.52
        dim.layer?.backgroundColor = NSColor(calibratedWhite: 0, alpha: darkness).cgColor
        frost.material = .hudWindow
        frost.blendingMode = .behindWindow
        frost.state = .active  // same look focused or not
        frost.alphaValue = 0.9  // a little less frosting (the material's blur radius is fixed)
        frost.wantsLayer = true
        frost.layer?.masksToBounds = true
        web.wantsLayer = true
        web.layer?.masksToBounds = true
        for v in [frost, glass, dim, web, drag] as [NSView] { container.addSubview(v) }

        // Close button for full mode (top left, like a window's close button): shrinks back to the orb.
        close.image = NSImage(systemSymbolName: "xmark.circle.fill", accessibilityDescription: "Close")
        close.isBordered = false
        close.imageScaling = .scaleProportionallyUpOrDown
        close.contentTintColor = .secondaryLabelColor
        close.frame = NSRect(x: 18, y: 0, width: 22, height: 22)
        close.isHidden = true
        container.addSubview(close)
        // Close Ultron (next to it): quits the app, which stops the backend too.
        quit.image = NSImage(systemSymbolName: "power.circle.fill", accessibilityDescription: "Close Ultron")
        quit.toolTip = "Close Ultron"
        quit.isBordered = false
        quit.imageScaling = .scaleProportionallyUpOrDown
        quit.contentTintColor = .secondaryLabelColor
        quit.frame = NSRect(x: 48, y: 0, width: 22, height: 22)
        quit.isHidden = true
        quit.target = NSApp
        quit.action = #selector(NSApplication.terminate(_:))
        container.addSubview(quit)
        super.init()
        close.target = self
        close.action = #selector(closeFull)
        web.configuration.userContentController.add(self, name: "ultron")
        web.uiDelegate = self
        web.navigationDelegate = self
        panel.onEscape = { [weak self] in self?.escape() }
        drag.onClick = { [weak self] in self?.setMode(full: true) }
        panel.delegate = self
        settle(orbFrame())
        // Switching to another app shrinks the full view back to the orb.
        NSWorkspace.shared.notificationCenter.addObserver(forName: NSWorkspace.didActivateApplicationNotification,
                                                          object: nil, queue: .main) { [weak self] n in
            let app = n.userInfo?[NSWorkspace.applicationUserInfoKey] as? NSRunningApplication
            if self?.full == true, app?.processIdentifier != getpid() { self?.setMode(full: false) }
        }
        // Test hook for scripts: distributed notification dev.ultron.mode, object "full", "orb", "show" or "hide",
        // or "caption:<text>" to show a caption in the bubble (display only; approvals never come this way).
        DistributedNotificationCenter.default().addObserver(forName: Notification.Name("dev.ultron.mode"), object: nil,
                                                            queue: .main) { [weak self] n in
            switch n.object as? String {
            case "show": self?.show()
            case "hide": self?.hide()
            case let m? where m.hasPrefix("caption:"):
                self?.onBubble?(["type": "caption", "text": String(m.dropFirst(8)), "dur": 3, "unit": false])
            case let m: self?.setMode(full: m == "full")
            }
        }
        UNUserNotificationCenter.current().requestAuthorization(options: [.alert, .sound]) { _, _ in }
    }

    private func screenFrame() -> NSRect { (NSScreen.main ?? NSScreen.screens[0]).visibleFrame }

    private func orbFrame() -> NSRect {
        let v = screenFrame(), s = Self.orbSize, m = Self.margin
        return NSRect(x: v.maxX - s.width - m, y: atTop ? v.maxY - s.height - m : v.minY + m, width: s.width, height: s.height)
    }

    @objc private func closeFull() { setMode(full: false) }

    /// Esc in the full view: back to the orb, which stays focused for 4 s. Esc again in that time: hide Ultron, mic off.
    private var escTimer: Timer?
    private func escape() {
        if full {
            keyPanel.escArmed = true
            setMode(full: false)
            escTimer?.invalidate()
            escTimer = Timer.scheduledTimer(withTimeInterval: 4, repeats: false) { [weak self] _ in self?.disarmEsc() }
        } else {
            setMic(false)
            hide()
        }
    }
    private func disarmEsc() {
        escTimer?.invalidate()
        escTimer = nil
        keyPanel.escArmed = false
        if !full && keyPanel.isKeyWindow { keyPanel.resignKey() }  // the orb never keeps focus
    }

    // Full view lost focus (clicked elsewhere, another app): back to the orb.
    func windowDidResignKey(_ n: Notification) {
        keyPanel.escArmed = false
        if full { setMode(full: false) }
    }

    func load() { web.load(URLRequest(url: pageURL)) }

    func show() { js("ultron.setVisible(true)"); if let n = notch { n.summoned = true } else { panel.orderFrontRegardless() } }
    func hide() { disarmEsc(); setMode(full: false); panel.orderOut(nil); notch?.summoned = false; js("ultron.setVisible(false)") }  // hidden orb draws nothing

    // ---- 0.15 notch ----
    /// Menu "Where Ultron lives": move the one web view between the corner orb and the notch, and reload the page
    /// in the matching shell (the reload re-applies mic and visibility in didFinish).
    func live(inNotch on: Bool) {
        guard on != (notch != nil) else { return }
        let wasVisible = visible
        hide()
        if on {
            let n = NotchController(web: web)  // takes the web view
            n.onEscape = { [weak self] in self?.escape() }
            n.onResignKey = { [weak self] in
                guard let self else { return }
                self.keyPanel.escArmed = false
                if self.full { self.setMode(full: false) }
            }
            notch = n
        } else {
            notch?.close()
            notch = nil
            container.addSubview(web, positioned: .below, relativeTo: drag)
            settle(orbFrame())
        }
        load()
        if wasVisible { show() }
    }
    // ---- end 0.15 notch ----

    /// Steady state: the panel at `frame`, every layer filling it.
    private func settle(_ frame: NSRect) {
        panel.setFrame(frame, display: true)
        let b = container.bounds
        for v in [frost, glass, dim, web, drag] as [NSView] { v.frame = b }
        let r = full ? 18 : Self.orbSize.width / 2
        glass.cornerRadius = r
        dim.layer?.cornerRadius = r
        frost.layer?.cornerRadius = r
        web.layer?.cornerRadius = r
        close.setFrameOrigin(NSPoint(x: 18, y: b.height - 40))
        quit.setFrameOrigin(NSPoint(x: 46, y: b.height - 40))
    }

    /// Grow the orb into the full view or shrink it back. The glass morphs (frame and corner radius, one step
    /// per display frame). The page stays at full-screen size during the morph (never resized frame by frame,
    /// which looked choppy) and draws the orb moving and gaining detail inside the same moving glass shape.
    func setMode(full f: Bool) {
        if let n = notch {  // 0.15: the notch grows into the full view itself
            guard f != full else { return }
            full = f
            n.setFull(f)
            return
        }
        guard f != full || !panel.isVisible else { return }
        full = f
        panel.full = f
        drag.isHidden = f
        close.isHidden = true
        quit.isHidden = true
        let screen = screenFrame()
        let to = f ? screen : orbFrame()
        let from = glass.frame.offsetBy(dx: panel.frame.minX, dy: panel.frame.minY)  // where the glass is now
        // The panel covers the screen during the morph; the glass moves inside it.
        panel.hasShadow = false
        panel.ignoresMouseEvents = true
        panel.level = .statusBar
        panel.setFrame(screen, display: false)
        let local = { (r: NSRect) in r.offsetBy(dx: -screen.minX, dy: -screen.minY) }
        glass.frame = local(from)
        dim.frame = glass.frame
        frost.frame = glass.frame
        web.alphaValue = 1
        let dur = f ? 0.46 : 0.38
        let o = orbFrame()  // the corner bubble in page pixels (top-left origin)
        if f { web.frame = local(o) }  // keep the page where it is on screen until it grows
        let rect = "{x:\(o.minX - screen.minX),y:\(screen.maxY - o.maxY),w:\(o.width),h:\(o.height)}"
        web.evaluateJavaScript("window.ultron && ultron.morph(\(f), \(rect), \(dur))") { [self] _, _ in
            // Growing: make the page full size now; it starts drawing the morph once it sees the new size.
            if f && full { web.frame = local(screen); web.layer?.cornerRadius = 18 }
        }
        panel.orderFrontRegardless()
        morph = (local(from), local(to), glass.cornerRadius, f ? 18 : Self.orbSize.width / 2, CACurrentMediaTime(), dur)
        if link == nil {
            link = container.displayLink(target: self, selector: #selector(tick))
            link?.add(to: .main, forMode: .common)
        }
    }

    @objc private func tick() {
        guard let m = morph else { return }
        let t = min(1, (CACurrentMediaTime() - m.t0) / m.dur)
        let p = CGFloat(Self.ease(t))
        let mix = { (a: CGFloat, b: CGFloat) in a + (b - a) * p }
        glass.frame = NSRect(x: mix(m.from.minX, m.to.minX), y: mix(m.from.minY, m.to.minY),
                             width: mix(m.from.width, m.to.width), height: mix(m.from.height, m.to.height))
        glass.cornerRadius = mix(m.r0, m.r1)
        dim.frame = glass.frame
        dim.layer?.cornerRadius = glass.cornerRadius
        frost.frame = glass.frame
        frost.layer?.cornerRadius = glass.cornerRadius
        guard t >= 1 else { return }
        morph = nil
        link?.invalidate()
        link = nil
        settle(m.to.offsetBy(dx: panel.frame.minX, dy: panel.frame.minY))
        js("ultron.setMode('\(full ? "full" : "orb")')")  // ends the page's morph
        panel.level = full ? .floating : .statusBar
        panel.ignoresMouseEvents = false
        panel.hasShadow = true
        // The shadow is traced from the window's pixels: retrace it once the new shape is drawn, or the old
        // shape's shadow lingers under the orb.
        panel.invalidateShadow()
        DispatchQueue.main.asyncAfter(deadline: .now() + 0.15) { [weak self] in self?.panel.invalidateShadow() }
        close.isHidden = !full
        quit.isHidden = !full
        if full { panel.makeKey() } else if panel.isKeyWindow && !panel.escArmed { panel.resignKey() }  // the orb never keeps focus (except right after Esc)
    }

    /// cubic-bezier(0.32, 0.72, 0, 1): quick start, long soft landing.
    private static func ease(_ t: Double) -> Double {
        let (x1, y1, x2, y2) = (0.32, 0.72, 0.0, 1.0)
        func bez(_ u: Double, _ a: Double, _ b: Double) -> Double { 3 * (1 - u) * (1 - u) * u * a + 3 * (1 - u) * u * u * b + u * u * u }
        var u = t
        for _ in 0..<8 {  // Newton: find u with x(u) = t
            let dx = 3 * (1 - u) * (1 - u) * x1 + 6 * (1 - u) * u * (x2 - x1) + 3 * u * u * (1 - x2)
            if abs(dx) < 1e-6 { break }
            u = min(1, max(0, u - (bez(u, x1, x2) - t) / dx))
        }
        return bez(u, y1, y2)
    }

    func setMic(_ on: Bool) {
        page.mic = on  // optimistic; the page confirms with a `state` message
        js("ultron.setMic(\(on))")
        onState?()
    }

    func setListen(_ mode: String) { listenMode = mode; js("ultron.setListen('\(mode == "always" ? "always" : "addressed")')") }

    /// Menu pick: the page asks the server, which switches every session and answers with the new look.
    func setPersonality(_ id: String) {
        let q = String(data: (try? JSONEncoder().encode(id)) ?? Data(), encoding: .utf8) ?? "\"\""
        js("ultron.setPersonality(\(q))")
    }

    /// The user clicked in the native bubble: the page posts the decision with its token.
    func answer(_ id: String, _ answer: String) {
        let q = { (s: String) in String(data: (try? JSONEncoder().encode(s)) ?? Data(), encoding: .utf8) ?? "\"\"" }
        js("ultron.answer(\(q(id)), \(q(answer)))")
    }

    private func js(_ code: String) { web.evaluateJavaScript("window.ultron && \(code)", completionHandler: nil) }

    // Page just (re)loaded: it starts in orb mode with the mic off, so re-apply ours.
    func webView(_ w: WKWebView, didFinish n: WKNavigation!) {
        if full { js("ultron.setMode('full')") }
        js("ultron.setVisible(\(visible))")
        notch?.pageLoaded()  // 0.15: the notch size, so the page can lay itself out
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
        case "caption", "approval", "approval_done": if notch == nil || type == "approval_done" { onBubble?(msg) }  // 0.15: the notch shows its own
        case "notch": notch?.want(msg)  // 0.15: the page's compact view changed size
        case "listen":
            listenMode = msg["mode"] as? String ?? listenMode
        case "personality":
            personality = msg["id"] as? String ?? personality
            if let all = msg["all"] as? [[String: Any]] {
                personalities = all.compactMap { p in (p["id"] as? String).map { (id: $0, name: p["name"] as? String ?? $0) } }
            }
            if let h = (msg["accent"] as? String)?.dropFirst(), let v = UInt32(h, radix: 16) {
                accent = NSColor(srgbRed: CGFloat(v >> 16 & 255) / 255, green: CGFloat(v >> 8 & 255) / 255, blue: CGFloat(v & 255) / 255, alpha: 1)
            }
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
