import AppKit
import QuartzCore

private final class PillButton: NSButton {
    override func acceptsFirstMouse(for event: NSEvent?) -> Bool { true }
}

private final class FlippedView: NSView { override var isFlipped: Bool { true } }

private func hex(_ v: UInt32, _ a: CGFloat = 1) -> NSColor {
    NSColor(srgbRed: CGFloat(v >> 16 & 255) / 255, green: CGFloat(v >> 8 & 255) / 255, blue: CGFloat(v & 255) / 255, alpha: a)
}

/// The caption / permission bubble beside the mini orb: its own non-activating glass panel.
final class BubbleController: NSObject {
    private enum Mode { case none, caption, ask, result }
    private struct Ask { let id, unit, what, detail: String; let canRemember: Bool; let expires: Double; var shownAt: Date? }

    private static let ink = hex(0xf2efe9), dim = hex(0x8f8a82), soft = hex(0xc9c3b8), amber = hex(0xFAC775), blue = hex(0x9CC8F0)
    private static let radius: CGFloat = 18, innerMax: CGFloat = 300, capMax: CGFloat = 400, padX: CGFloat = 15, padY: CGFloat = 12, gap: CGFloat = 12

    var onAnswer: ((String, String) -> Void)?
    private let orb: OrbController
    private let panel: NSPanel
    private let container = NSView()
    private let frost = NSVisualEffectView()
    private let glass = NSGlassEffectView()
    private let dimView = NSView()
    private let content = FlippedView()
    private var observers: [Any] = []
    private var kvo: NSKeyValueObservation?

    private var mode = Mode.none
    private var size = NSSize(width: 180, height: 40)
    private var gen = 0  // bumped on every present: stale fade-out completions are ignored
    // caption
    private var last: String?  // previous non-unit line
    private var prev: String?
    private var words: [String] = []
    private var shown = 0
    private var isUnit = false
    private var capLabel: NSTextField?
    private var revealTimer: Timer?
    private var fadeTimer: Timer?
    // approvals
    private var asks: [Ask] = []
    private var pressed: String?
    private var btns: [String: PillButton] = [:]
    private var resultText = ""
    private var resultTimer: Timer?

    private var captionsOn: Bool { UserDefaults.standard.object(forKey: "showCaptions") as? Bool ?? true }

    init(orb: OrbController) {
        self.orb = orb
        panel = NSPanel(contentRect: NSRect(origin: .zero, size: size), styleMask: [.borderless, .nonactivatingPanel],
                        backing: .buffered, defer: false)
        super.init()
        panel.isOpaque = false
        panel.backgroundColor = .clear
        panel.hasShadow = true
        panel.level = .statusBar
        panel.collectionBehavior = [.canJoinAllSpaces, .fullScreenAuxiliary, .stationary]
        panel.hidesOnDeactivate = false
        panel.isReleasedWhenClosed = false
        panel.appearance = NSAppearance(named: .darkAqua)
        panel.ignoresMouseEvents = true
        panel.contentView = container

        glass.cornerRadius = Self.radius
        dimView.wantsLayer = true
        let darkness = UserDefaults.standard.object(forKey: "glassDim") as? Double ?? 0.52
        dimView.layer?.backgroundColor = NSColor(calibratedWhite: 0, alpha: darkness).cgColor
        dimView.layer?.cornerRadius = Self.radius
        frost.material = .hudWindow
        frost.blendingMode = .behindWindow
        frost.state = .active
        frost.alphaValue = 0.9
        frost.wantsLayer = true
        frost.layer?.masksToBounds = true
        frost.layer?.cornerRadius = Self.radius
        for v in [frost, glass, dimView, content] as [NSView] {
            v.frame = container.bounds
            v.autoresizingMask = [.width, .height]
            container.addSubview(v)
        }

        let nc = NotificationCenter.default
        for n in [NSWindow.didMoveNotification, NSWindow.didResizeNotification, NSWindow.didChangeOcclusionStateNotification] {
            observers.append(nc.addObserver(forName: n, object: orb.panel, queue: .main) { [weak self] _ in self?.place() })
        }
        kvo = orb.panel.observe(\.isVisible) { [weak self] _, _ in DispatchQueue.main.async { self?.place() } }
    }

    // MARK: messages from the page

    /// The personality's colour as a thin rim, like the orb's pill.
    func setAccent(_ c: NSColor?) {
        dimView.layer?.borderWidth = c == nil ? 0 : 1
        dimView.layer?.borderColor = c?.withAlphaComponent(0.4).cgColor
    }

    func handle(_ msg: [String: Any]) {
        switch msg["type"] as? String {
        case "caption":
            caption(msg["text"] as? String ?? "", dur: (msg["dur"] as? NSNumber)?.doubleValue ?? 2, unit: msg["unit"] as? Bool ?? false)
        case "approval":
            guard let id = msg["id"] as? String else { return }
            let a = Ask(id: id, unit: msg["unit"] as? String ?? "Unit", what: msg["what"] as? String ?? "",
                        detail: msg["detail"] as? String ?? "", canRemember: msg["can_remember"] as? Bool ?? false,
                        expires: (msg["expires"] as? NSNumber)?.doubleValue ?? 120, shownAt: nil)
            guard !asks.contains(where: { $0.id == id }) else { return }
            asks.append(a)
            // Safety net: the server normally sends approval_done(timeout); don't hang if it never does.
            DispatchQueue.main.asyncAfter(deadline: .now() + a.expires + 3) { [weak self] in self?.done(id, "timeout") }
            if mode != .ask && resultTimer == nil { showNextAsk() }
        case "approval_done":
            done(msg["id"] as? String ?? "", msg["answer"] as? String ?? "deny")
        default: break
        }
    }

    /// Menu switch changed.
    func captionsChanged() { if !captionsOn && mode == .caption { dismiss() } }

    // MARK: captions

    private func caption(_ text: String, dur: Double, unit: Bool) {
        guard captionsOn, mode != .ask, !text.isEmpty else { return }
        revealTimer?.invalidate(); fadeTimer?.invalidate(); resultTimer?.invalidate(); resultTimer = nil
        prev = unit ? nil : last
        last = unit ? nil : text
        isUnit = unit
        words = text.split(separator: " ").map(String.init)
        shown = unit ? words.count : 0
        mode = .caption
        present()
        let d = max(0.2, dur)
        if !unit, words.count > 1 {
            revealTimer = Timer.scheduledTimer(withTimeInterval: d / Double(words.count), repeats: true) { [weak self] t in
                guard let self else { t.invalidate(); return }
                self.shown += 1
                self.capLabel?.attributedStringValue = self.capString(self.shown)
                if self.shown >= self.words.count { t.invalidate() }
            }
            shown = 1
            capLabel?.attributedStringValue = capString(1)
        } else { shown = words.count; capLabel?.attributedStringValue = capString(shown) }
        fadeTimer = Timer.scheduledTimer(withTimeInterval: d + 4, repeats: false) { [weak self] _ in
            if self?.mode == .caption { self?.dismiss() }
        }
    }

    private func capFont() -> NSFont { .monospacedSystemFont(ofSize: isUnit ? 12.5 : 14.5, weight: isUnit ? .regular : .light) }

    private func capString(_ n: Int) -> NSAttributedString {
        let m = NSMutableAttributedString()
        let col = isUnit ? Self.amber : Self.ink
        for (i, w) in words.enumerated() {
            var a: [NSAttributedString.Key: Any] = [.font: capFont(), .foregroundColor: i < n ? col : col.withAlphaComponent(0)]
            if isUnit { a[.kern] = 0.72 }
            m.append(NSAttributedString(string: (i > 0 ? " " : "") + w, attributes: a))
        }
        return m
    }

    // MARK: approvals

    private func showNextAsk() {
        resultTimer?.invalidate(); resultTimer = nil; fadeTimer?.invalidate(); revealTimer?.invalidate()
        guard !asks.isEmpty else { dismiss(); return }
        asks[0].shownAt = asks[0].shownAt ?? Date()
        pressed = nil
        mode = .ask
        present()
    }

    private func done(_ id: String, _ answer: String) {
        guard let i = asks.firstIndex(where: { $0.id == id }) else { return }
        asks.remove(at: i)
        guard i == 0, mode == .ask else { return }
        resultText = ["once": "Allowed once.", "always": "Allowed, and always for this kind.", "deny": "Denied."][answer] ?? "No answer. Denied."
        mode = .result
        fadeTimer?.invalidate()
        present()
        resultTimer = Timer.scheduledTimer(withTimeInterval: asks.isEmpty ? 4 : 1.5, repeats: false) { [weak self] _ in
            guard let self else { return }
            self.resultTimer = nil
            if self.asks.isEmpty { if self.mode == .result { self.dismiss() } } else { self.showNextAsk() }
        }
    }

    @objc private func click(_ b: NSButton) {
        guard pressed == nil, let a = b.identifier?.rawValue, let ask = asks.first else { return }
        pressed = a
        for (k, v) in btns { v.isEnabled = false; if k == a { v.layer?.borderColor = Self.blue.cgColor; v.layer?.borderWidth = 2 } }
        onAnswer?(ask.id, a)
    }

    // MARK: layout

    private func text(_ s: String, size: CGFloat, weight: NSFont.Weight = .regular, color: NSColor, kern: CGFloat = 0) -> NSAttributedString {
        NSAttributedString(string: s, attributes: [.font: NSFont.monospacedSystemFont(ofSize: size, weight: weight),
                                                   .foregroundColor: color, .kern: kern])
    }

    /// Build the rows for the current mode, size the panel to fit.
    private func render() {
        content.subviews.forEach { $0.removeFromSuperview() }
        btns = [:]; capLabel = nil
        var rows: [(NSView?, CGFloat, CGFloat)] = []  // view, height, gap above
        var w: CGFloat = 150
        let maxW = mode == .caption ? Self.capMax : Self.innerMax
        @discardableResult
        func label(_ s: NSAttributedString, lines: Int = 0, gap g: CGFloat = 0) -> NSTextField {
            let f = NSTextField(labelWithAttributedString: s)
            f.maximumNumberOfLines = lines
            f.lineBreakMode = lines > 0 ? .byTruncatingTail : .byWordWrapping
            f.cell?.wraps = true
            f.cell?.truncatesLastVisibleLine = lines > 0
            // Widest line, measured the way the field draws it (cell insets included), so nothing wraps unexpectedly.
            let one = f.cell?.cellSize(forBounds: NSRect(x: 0, y: 0, width: 10000, height: 10000)).width ?? 0
            w = max(w, min(maxW, ceil(one)))
            rows.append((f, 0, g)); content.addSubview(f)
            return f
        }
        var bar: NSView?
        switch mode {
        case .caption:
            if let p = prev, (p.count + words.joined(separator: " ").count) < 260 { label(text(p, size: 12, color: Self.dim)) }
            capLabel = label(capString(words.count), gap: prev == nil ? 0 : 3)
            capLabel?.attributedStringValue = capString(shown)
        case .result:
            label(text(resultText, size: 13.5, color: Self.blue))
        case .ask:
            guard let a = asks.first else { return }
            w = Self.innerMax
            label(text("\(a.unit.uppercased()) REQUESTS PERMISSION", size: 11, weight: .medium, color: Self.blue, kern: 1.76))
            label(text(a.what, size: 13, color: Self.ink), gap: 3)
            if !a.detail.isEmpty { label(text(a.detail, size: 11.5, color: Self.dim), lines: 4, gap: 2) }
            let row = NSView()
            var x: CGFloat = 0
            var items = [("deny", "Deny"), ("once", "Allow once")]
            if a.canRemember { items.append(("always", "Always allow")) }
            for (k, title) in items {
                let yes = k == "once"
                let b = PillButton(title: "", target: self, action: #selector(click(_:)))
                b.identifier = NSUserInterfaceItemIdentifier(k)
                b.isBordered = false
                b.attributedTitle = text(title, size: 12, color: yes ? hex(0xE4F1FF) : Self.ink)
                b.wantsLayer = true
                b.layer?.cornerRadius = 12
                b.layer?.borderWidth = 1
                b.layer?.borderColor = (yes ? Self.blue.withAlphaComponent(0.5) : NSColor(white: 1, alpha: 0.16)).cgColor
                b.layer?.backgroundColor = (yes ? Self.blue.withAlphaComponent(0.18) : NSColor(white: 1, alpha: 0.07)).cgColor
                let bw = ceil(b.attributedTitle.size().width) + 22
                b.frame = NSRect(x: x, y: 0, width: bw, height: 24)
                x += bw + 6
                row.addSubview(b); btns[k] = b
            }
            content.addSubview(row); rows.append((row, 24, 10))
            let say = NSMutableAttributedString(attributedString: text("or say ", size: 11, color: Self.dim))
            for (i, s) in ["yes", "always", "no"].enumerated() {
                say.append(text(s, size: 11, weight: .medium, color: Self.soft))
                say.append(text(i == 0 ? ", " : i == 1 ? " or " : "", size: 11, color: Self.dim))
            }
            label(say, gap: 8)
            let track = NSView(); track.wantsLayer = true
            track.layer?.cornerRadius = 1; track.layer?.masksToBounds = true
            track.layer?.backgroundColor = NSColor(white: 1, alpha: 0.08).cgColor
            content.addSubview(track); rows.append((track, 2, 9)); bar = track
        case .none: return
        }
        var y = Self.padY
        for (v, h0, g) in rows {
            var h = h0
            if let f = v as? NSTextField {  // height for the final width, as drawn; detail capped at its line limit
                h = ceil(f.cell?.cellSize(forBounds: NSRect(x: 0, y: 0, width: w, height: 10000)).height ?? 16)
                if f.maximumNumberOfLines > 0, let font = f.attributedStringValue.attribute(.font, at: 0, effectiveRange: nil) as? NSFont {
                    h = min(h, ceil(font.ascender - font.descender + font.leading + 1) * CGFloat(f.maximumNumberOfLines) + 4)
                }
            }
            y += g
            v?.frame = NSRect(x: Self.padX, y: y, width: w, height: h)
            y += h
        }
        size = NSSize(width: w + 2 * Self.padX, height: y + Self.padY)
        if let track = bar, let a = asks.first { drain(track, a) }
    }

    /// Timer bar: scales from full to empty over the time left. One animation, no timer.
    private func drain(_ track: NSView, _ a: Ask) {
        let fill = CALayer()
        fill.anchorPoint = CGPoint(x: 0, y: 0.5)
        fill.frame = track.bounds
        fill.backgroundColor = Self.blue.cgColor
        track.layer?.addSublayer(fill)
        let left = max(0, a.expires - Date().timeIntervalSince(a.shownAt ?? Date()))
        let an = CABasicAnimation(keyPath: "transform.scale.x")
        an.fromValue = left > 0 ? left / a.expires : 0
        an.toValue = 0
        an.duration = left
        an.timingFunction = CAMediaTimingFunction(name: .linear)
        an.fillMode = .forwards
        an.isRemovedOnCompletion = false
        fill.add(an, forKey: "drain")
        fill.transform = CATransform3DMakeScale(0, 1, 1)
    }

    // MARK: placement

    private func present() {
        gen += 1
        render()
        panel.ignoresMouseEvents = mode != .ask
        place()
    }

    /// Hide with a fade; clears state.
    private func dismiss() {
        revealTimer?.invalidate(); fadeTimer?.invalidate(); resultTimer?.invalidate(); resultTimer = nil
        mode = .none
        gen += 1
        let g = gen
        guard panel.isVisible else { return }
        NSAnimationContext.runAnimationGroup({ c in c.duration = Motion.fast; c.timingFunction = Motion.fade; panel.animator().alphaValue = 0 }) { [weak self] in
            guard let self, self.gen == g else { return }
            self.panel.orderOut(nil); self.panel.alphaValue = 1
        }
    }

    /// Beside the orb (left, bottom aligned) or below it when the orb sits in the top half.
    private func place() {
        guard mode != .none else { return }
        let o = orb.panel.frame
        // During the full-view morph the orb panel covers the screen: stay hidden until it is orb-sized again.
        guard orb.visible, !orb.isFull, o.width < 700, o.height <= OrbController.orbSize.height + 1 else {  // the orb, its caption pill or its resting dot
            if panel.isVisible { panel.orderOut(nil); panel.alphaValue = 1 }
            return
        }
        let scr = (orb.panel.screen ?? NSScreen.main ?? NSScreen.screens[0]).visibleFrame
        var f = NSRect(origin: .zero, size: size)
        let top = o.midY > scr.midY, left = o.midX < scr.midX  // the orb can live in any corner
        f.origin = top ? NSPoint(x: left ? o.minX : o.maxX - size.width, y: o.minY - Self.gap - size.height)
                       : NSPoint(x: left ? o.maxX + Self.gap : o.minX - Self.gap - size.width, y: o.minY + 8)
        f.origin.x = min(max(f.origin.x, scr.minX + 8), scr.maxX - size.width - 8)
        f.origin.y = min(max(f.origin.y, scr.minY + 8), scr.maxY - size.height - 8)
        if !panel.isVisible {
            panel.alphaValue = 0
            panel.setFrame(top ? f.offsetBy(dx: 0, dy: 10) : f.offsetBy(dx: 10, dy: 0), display: true)
            panel.orderFrontRegardless()
            NSAnimationContext.runAnimationGroup { c in
                c.duration = Motion.standard
                c.timingFunction = Motion.glass
                panel.animator().alphaValue = 1
                panel.animator().setFrame(f, display: true)
            }
        } else {
            if panel.frame != f { panel.setFrame(f, display: true); panel.invalidateShadow() }
            if panel.alphaValue < 1 { NSAnimationContext.runAnimationGroup { c in c.duration = Motion.fast; c.timingFunction = Motion.fade; panel.animator().alphaValue = 1 } }
        }
    }
}
