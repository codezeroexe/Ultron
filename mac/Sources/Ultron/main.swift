import AppKit
import ServiceManagement

final class AppDelegate: NSObject, NSApplicationDelegate, NSMenuDelegate {
    let backend = Backend()
    let orb = OrbController()
    let item = NSStatusBar.system.statusItem(withLength: NSStatusItem.squareLength)
    let menu = NSMenu()
    var talk, presence, corner, mute, restart, startStop, login: NSMenuItem!

    func applicationDidFinishLaunching(_ n: Notification) {
        menu.delegate = self
        func add(_ title: String, _ sel: Selector, _ key: String = "") -> NSMenuItem {
            let i = NSMenuItem(title: title, action: sel, keyEquivalent: key)
            i.target = self; menu.addItem(i); return i
        }
        talk = add("Mic: ⌥ Space", #selector(noop))  // the hotkey is the only way to turn the mic on
        talk.isEnabled = false
        presence = add("Show presence", #selector(togglePanel))
        corner = add("Orb at top", #selector(toggleCorner))
        mute = add("Mute", #selector(muteMic))
        menu.addItem(.separator())
        restart = add("Restart Ultron", #selector(restartBackend))
        startStop = add("Stop Ultron", #selector(toggleBackend))
        _ = add("Open log", #selector(openLog))
        login = add("Start at login", #selector(toggleLogin))
        menu.addItem(.separator())
        _ = add("Close Ultron", #selector(NSApplication.terminate(_:)), "q")
        item.menu = menu

        let hk = Hotkey.register()
        backend.note(hk == noErr ? "hotkey ⌥ Space registered" : "hotkey ⌥ Space NOT registered (status \(hk)): another app holds it")
        setUpHotkey()

        orb.onState = { [weak self] in self?.refreshIcon() }
        backend.onChange = { [weak self] in self?.refreshIcon() }
        backend.onReady = { [orb] in orb.load() }
        refreshIcon()
        orb.show()
        backend.start()
    }

    // A tap while the mic was already on turns it off (press itself only ever turns it on).
    var micWasOnAtPress = false
    func setUpHotkey() {
        Hotkey.onPress = { [self] in
            micWasOnAtPress = orb.page.mic && orb.visible
            orb.show()  // always summon the orb, wherever the user is
            if !micWasOnAtPress { orb.setMic(true) }
        }
        Hotkey.onRelease = { [self] held in
            if held >= 0.3 || micWasOnAtPress { orb.setMic(false) }
        }
    }

    func applicationWillTerminate(_ n: Notification) { backend.note("app quitting"); backend.stop() }

    // MARK: actions
    @objc func noop() {}
    @objc func muteMic() { orb.setMic(false) }
    @objc func toggleCorner() { orb.atTop.toggle() }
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
        mute.isEnabled = orb.page.mic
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
        let dot: NSColor? = p.awaiting > 0 ? .systemBlue : (p.running > 0 ? .systemOrange : nil)
        let filled = p.mic
        let img = NSImage(size: NSSize(width: 18, height: 18), flipped: false) { r in
            let ring = NSBezierPath(ovalIn: r.insetBy(dx: 3.5, dy: 3.5))
            ring.lineWidth = 1.6
            NSColor.labelColor.setStroke(); NSColor.labelColor.setFill()
            ring.stroke()
            if filled && !stopped { ring.fill() }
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
        item.button?.toolTip = stopped ? "Ultron stopped" : "Ultron"
    }
}

let app = NSApplication.shared
let delegate = AppDelegate()
app.delegate = delegate
app.setActivationPolicy(.accessory)
app.run()
