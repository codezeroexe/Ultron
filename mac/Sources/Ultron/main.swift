import AppKit
import ServiceManagement

final class AppDelegate: NSObject, NSApplicationDelegate, NSMenuDelegate {
    let backend = Backend()
    let orb = OrbController()
    lazy var bubble = BubbleController(orb: orb)
    let locator = Locator()
    let events = SystemEvents()  // 0.12: unlock and wake, for routines
    let apps = AppsBridge()  // 0.17: the Services menu and ultron:// links (Apps.swift)
    let item = NSStatusBar.system.statusItem(withLength: NSStatusItem.squareLength)
    let menu = NSMenu()
    var talk, presence, corner, captions, mute, restart, startStop, login, persona, addressed: NSMenuItem!
    var home: NSMenuItem!  // 0.15: "Where Ultron lives": Notch / Floating orb

    // ---- 0.17 apps: links are handled from before launch finishes, so a link that launched the app is caught ----
    func applicationWillFinishLaunching(_ n: Notification) { apps.installLinks() }

    func applicationDidFinishLaunching(_ n: Notification) {
        menu.delegate = self
        func add(_ title: String, _ sel: Selector, _ key: String = "") -> NSMenuItem {
            let i = NSMenuItem(title: title, action: sel, keyEquivalent: key)
            i.target = self; menu.addItem(i); return i
        }
        talk = add("Mic: ⌥ Space", #selector(noop))
        _ = add("Full view: ⌥ ⇧ Space", #selector(noop)).isEnabled = false  // the hotkey is the only way to turn the mic on
        talk.isEnabled = false
        presence = add("Show presence", #selector(togglePanel))
        // ---- 0.15 notch ----
        home = add("Where Ultron lives", #selector(noop))
        home.submenu = NSMenu()
        for (title, tag) in [("Notch", 1), ("Floating orb", 0)] {
            let i = NSMenuItem(title: title, action: #selector(pickHome(_:)), keyEquivalent: "")
            i.target = self; i.tag = tag
            home.submenu?.addItem(i)
        }
        // ---- end 0.15 notch ----
        corner = add("Orb at top", #selector(toggleCorner))
        captions = add("Show captions", #selector(toggleCaptions))
        mute = add("Mute", #selector(muteMic))
        addressed = add("Answer only when addressed", #selector(toggleAddressed))
        persona = add("Personality", #selector(noop))
        persona.submenu = NSMenu()
        menu.addItem(.separator())
        restart = add("Restart Ultron", #selector(restartBackend))
        startStop = add("Stop Ultron", #selector(toggleBackend))
        _ = add("Open log", #selector(openLog))
        login = add("Start at login", #selector(toggleLogin))
        menu.addItem(.separator())
        add("Close Ultron", #selector(NSApplication.terminate(_:)), "q").target = NSApp  // NSApp, not self: self has no terminate, so the item was greyed out
        item.menu = menu

        let hk = Hotkey.register()
        for (name, st) in [("⌥ Space", hk.talk), ("⌥ ⇧ Space", hk.expand)] {
            backend.note(st == noErr ? "hotkey \(name) registered" : "hotkey \(name) NOT registered (status \(st)): another app holds it")
        }
        setUpHotkey()

        bubble.onAnswer = { [orb] id, a in orb.answer(id, a) }
        orb.onBubble = { [bubble] m in bubble.handle(m) }
        orb.onState = { [weak self] in self?.refreshIcon(); self?.hideWhenDone() }
        backend.onChange = { [weak self] in self?.refreshIcon() }
        backend.onReady = { [orb, locator, apps] in orb.load(); locator.resend(); apps.backendReady() }
        locator.log = { [backend] s in backend.note(s) }
        locator.start()
        events.log = { [backend] s in backend.note(s) }
        events.start()
        // ---- 0.17 apps: Services ("Ask Ultron About This", "Remind Me About This") and ultron:// links ----
        apps.log = { [backend] s in backend.note(s) }
        apps.onShow = { [orb] in if !orb.visible { orb.show() } }
        apps.onFull = { [orb] in if !orb.visible { orb.show() }; if !orb.isFull { orb.setMode(full: true) } }
        NSApp.servicesProvider = apps
        NSUpdateDynamicServices()
        // ---- end 0.17 apps ----
        refreshIcon()
        orb.live(inNotch: NotchController.preferred)  // 0.15: before the page first loads
        backend.start()  // the orb stays hidden until ⌥ Space summons it
    }

    // ⌥ Space summons Ultron: the orb appears and the mic turns on. A tap while it is up dismisses it: mic off,
    // orb gone. Held down it is push-to-talk: on release the mic turns off and the orb leaves once Ultron has
    // finished answering. In the full view it only mutes and unmutes (held: push-to-talk) and the view stays open;
    // Esc goes back to the orb.
    var micWasOnAtPress = false
    var fullAtPress = false
    var leaveAfterReply = false
    var leaveTimer: Timer?
    func setUpHotkey() {
        Hotkey.onPress = { [self] in
            fullAtPress = orb.isFull && orb.visible
            micWasOnAtPress = orb.page.mic && orb.visible
            leaveAfterReply = false
            leaveTimer?.invalidate()
            if fullAtPress { orb.setMic(!micWasOnAtPress) }
            else if !micWasOnAtPress { orb.show(); orb.setMic(true) }
        }
        Hotkey.onRelease = { [self] held in
            if fullAtPress { if !micWasOnAtPress && held >= 0.3 { orb.setMic(false) } }
            else if micWasOnAtPress { orb.setMic(false); orb.hide() }
            else if held >= 0.3 { orb.setMic(false); leaveAfterReply = true; hideWhenDone() }
        }
        // ⌥ ⇧ Space: full view, or back to the orb. Summons Ultron first if it is away.
        Hotkey.onExpand = { [self] in
            leaveAfterReply = false
            if !orb.visible { orb.show(); orb.setMic(true) }
            orb.setMode(full: !orb.isFull)
        }
    }

    /// After push-to-talk: hide the orb once Ultron is quiet for 3 s (not while it speaks, thinks or waits on you).
    func hideWhenDone() {
        guard leaveAfterReply else { return }
        leaveTimer?.invalidate()
        let p = orb.page
        guard !p.mic, p.state == "idle" || p.state == "listen", p.awaiting == 0, !orb.isFull else { return }
        leaveTimer = Timer.scheduledTimer(withTimeInterval: 3, repeats: false) { [weak self] _ in
            guard let self, self.leaveAfterReply else { return }
            self.leaveAfterReply = false
            self.orb.hide()
        }
    }

    func applicationWillTerminate(_ n: Notification) { backend.note("app quitting"); backend.stop() }

    // MARK: actions
    @objc func noop() {}
    @objc func toggleCaptions() {
        UserDefaults.standard.set(!(UserDefaults.standard.object(forKey: "showCaptions") as? Bool ?? true), forKey: "showCaptions")
        bubble.captionsChanged()
    }
    @objc func muteMic() { orb.setMic(false) }
    @objc func toggleAddressed() { orb.setListen(orb.listenMode == "always" ? "addressed" : "always") }
    @objc func pickPersonality(_ i: NSMenuItem) { if let id = i.representedObject as? String { orb.setPersonality(id) } }
    @objc func toggleCorner() { orb.atTop.toggle() }
    @objc func pickHome(_ i: NSMenuItem) { NotchController.preferred = i.tag == 1; orb.live(inNotch: i.tag == 1) }  // 0.15
    @objc func togglePanel() { orb.visible ? orb.hide() : orb.show() }
    @objc func restartBackend() { backend.note("menu: Restart Ultron"); backend.owned ? backend.restart() : orb.load() }  // attached: only reload
    @objc func toggleBackend() {
        backend.note("menu: \(startStop.title)")
        backend.status == .stopped || backend.status == .failed ? backend.start() : backend.stop()
    }
    @objc func openLog() { NSWorkspace.shared.open(Backend.logURL) }
    @objc func toggleLogin() {
        let s = SMAppService.mainApp
        try? (s.status == .enabled ? s.unregister() : s.register())
    }

    func menuNeedsUpdate(_ m: NSMenu) {
        presence.title = orb.visible ? "Hide" : "Show presence"
        corner.state = orb.atTop ? .on : .off
        corner.isEnabled = orb.notch == nil  // 0.15: the corner only matters for the floating orb
        for i in home.submenu?.items ?? [] { i.state = (i.tag == 1) == (orb.notch != nil) ? .on : .off }
        captions.state = (UserDefaults.standard.object(forKey: "showCaptions") as? Bool ?? true) ? .on : .off
        mute.isEnabled = orb.page.mic
        addressed.state = orb.listenMode == "always" ? .off : .on
        persona.submenu?.removeAllItems()
        for p in orb.personalities {
            let i = NSMenuItem(title: p.name, action: #selector(pickPersonality(_:)), keyEquivalent: "")
            i.target = self; i.representedObject = p.id; i.state = p.id == orb.personality ? .on : .off
            persona.submenu?.addItem(i)
        }
        persona.isEnabled = !orb.personalities.isEmpty  // filled in once the page has loaded
        talk.title = orb.page.mic ? "Mic on (⌥ Space)" : "Mic off: ⌥ Space to talk"
        login.state = SMAppService.mainApp.status == .enabled ? .on : .off
        let down = backend.status == .stopped || backend.status == .failed
        startStop.title = down ? "Start Ultron" : "Stop Ultron"
        startStop.isEnabled = backend.status != .attached  // never stop a backend someone else runs
        restart.title = backend.status == .failed ? "Ultron stopped: Restart" : "Restart Ultron"
    }

    // MARK: status icon
    func refreshIcon() {
        let b = backend.status, p = orb.page
        let stopped = b == .stopped || b == .failed
        let dot: NSColor? = p.awaiting > 0 ? .systemBlue : nil
        let units = stopped ? 0 : p.running  // units out: their number sits inside the ring
        let filled = p.mic
        let img = NSImage(size: NSSize(width: 18, height: 18), flipped: false) { r in
            let ring = NSBezierPath(ovalIn: r.insetBy(dx: 3.5, dy: 3.5))
            ring.lineWidth = 1.6
            NSColor.labelColor.setStroke(); NSColor.labelColor.setFill()
            (self.orb.accent ?? .labelColor).setStroke()  // the ring takes the personality's colour
            ring.stroke()
            NSColor.labelColor.setStroke()
            if filled && !stopped { ring.fill() }
            if units > 0 {
                let attrs: [NSAttributedString.Key: Any] = [.font: NSFont.monospacedDigitSystemFont(ofSize: 8.5, weight: .bold),
                    .foregroundColor: filled ? NSColor.windowBackgroundColor : NSColor.labelColor]
                let str = NSAttributedString(string: units > 9 ? "9+" : "\(units)", attributes: attrs), sz = str.size()
                str.draw(at: NSPoint(x: r.midX - sz.width / 2, y: r.midY - sz.height / 2))
            }
            if stopped {
                let s = NSBezierPath()
                s.move(to: NSPoint(x: 3, y: 3)); s.line(to: NSPoint(x: 15, y: 15))
                s.lineWidth = 1.6; s.stroke()
            } else if let dot {
                dot.setFill()
                NSBezierPath(ovalIn: NSRect(x: 11, y: 11, width: 6, height: 6)).fill()
            }
            return true
        }
        item.button?.image = img
        item.button?.toolTip = stopped ? "Ultron stopped" : units > 0 ? "Ultron: \(units) unit\(units == 1 ? "" : "s") out" : "Ultron"
    }
}

let app = NSApplication.shared
let delegate = AppDelegate()
app.delegate = delegate
app.setActivationPolicy(.accessory)
app.run()
