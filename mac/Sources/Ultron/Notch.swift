import AppKit
import QuartzCore
import WebKit

/// 0.15: Ultron lives in the notch. A Liquid Glass shape sits exactly over the camera housing and grows out of it: a small
/// orb drops out under it when summoned, it widens for the mic level, captions and approvals, and it opens down into
/// the full view. The page inside is the same web view the corner orb uses (one connection, one mic), loaded with
/// `?shell=notch`; the page says what size it wants and this file animates the shape to that size.
/// Screens without a notch get a pill at the top centre instead.
final class NotchController: NSObject, NSWindowDelegate {
    /// The menu setting "Where Ultron lives". Default: the notch on Macs that have one, the corner orb otherwise.
    static var preferred: Bool {
        get {
            if let s = UserDefaults.standard.string(forKey: "ultronHome") { return s == "notch" }
            return NSScreen.screens.contains { $0.safeAreaInsets.top > 0 }
        }
        set { UserDefaults.standard.set(newValue ? "notch" : "orb", forKey: "ultronHome") }
    }

    let panel: OrbPanel  // the same panel class as the orb: key only in the full view (or right after Esc)
    var onEscape: (() -> Void)?
    var onResignKey: (() -> Void)?
    /// Summoned with ⌥ Space (the page draws the orb); false at rest. The panel itself never leaves the screen.
    var summoned = false
    private(set) var full = false

    private let web: WKWebView
    private let shape = NSView()
    /// Liquid Glass behind the page, with a black fade over it (FadeView). No frost layer under it, so the glass's own
    /// refraction shows; the glass gets the shape's rounded corners, so its edges bend the light too.
    /// and a dark tint that looks the same focused or not. The shape's layer clips all three to its outline.
    private var real = true  // a notch (square top corners) or the pill
    private let glass = NSGlassEffectView()
    private let dim = FadeView()
    /// The page's compact view: size and bottom corner radius in points, whether it takes clicks, whether it shows.
    private var want = NotchWant(w: 180, h: 32, r: 10, click: false, show: false)
    private var anim: (from: NSRect, to: NSRect, r0: CGFloat, r1: CGFloat, t0: CFTimeInterval, dur: Double, back: Bool)?
    private var link: CADisplayLink?
    private var backToOrb = false  // shrinking out of the full view: the page goes compact once the shape has landed
    private var sent = ""  // the notch size last told to the page

    init(web: WKWebView) {
        self.web = web
        panel = OrbPanel(contentRect: NSRect(x: 0, y: 0, width: 180, height: 32),
                         styleMask: [.borderless, .nonactivatingPanel], backing: .buffered, defer: false)
        super.init()
        panel.isOpaque = false
        panel.backgroundColor = .clear
        panel.hasShadow = false
        panel.level = NSWindow.Level(rawValue: NSWindow.Level.statusBar.rawValue + 1)  // above the menu bar
        panel.collectionBehavior = [.canJoinAllSpaces, .fullScreenAuxiliary, .stationary]
        panel.hidesOnDeactivate = false
        panel.isReleasedWhenClosed = false
        panel.appearance = NSAppearance(named: .darkAqua)
        panel.ignoresMouseEvents = true  // at rest clicks go to whatever is under the notch
        panel.delegate = self
        panel.onEscape = { [weak self] in self?.onEscape?() }
        let root = NSView()
        panel.contentView = root
        shape.wantsLayer = true
        shape.layer?.masksToBounds = true  // clips the glass and the page to the shape while it grows
        root.addSubview(shape)
        // Black at the top (it joins the camera housing) fading into the glass at the bottom, like Siri's panel.
        // How much black is left at the bottom (0 = clear glass): defaults write dev.ultron.app glassDim 0.2
        dim.bottom = CGFloat(UserDefaults.standard.object(forKey: "glassDim") as? Double ?? 0)
        shape.layer?.borderWidth = 1  // a thin light rim, as on Apple's glass
        shape.layer?.borderColor = NSColor(white: 1, alpha: 0.16).cgColor
        shape.addSubview(glass)  // sized by fitGlass on every frame of a move
        dim.frame = shape.bounds
        dim.autoresizingMask = [.width, .height]  // follows the shape as it grows
        shape.addSubview(dim)
        web.removeFromSuperview()
        shape.addSubview(web)  // above the glass
        let g = Self.geometry()
        want = NotchWant(w: g.rect.width, h: g.rect.height, r: 10, click: false, show: false)
        corners(real: g.real)
        let r = compactRect()
        panel.setFrame(r, display: false)
        shape.frame = NSRect(origin: .zero, size: r.size)
        fitGlass(want.r)
        web.frame = shape.bounds
        shape.isHidden = true  // resting: nothing draws
        panel.orderFrontRegardless()
        NotificationCenter.default.addObserver(self, selector: #selector(screensChanged),
                                               name: NSApplication.didChangeScreenParametersNotification, object: nil)
    }

    /// Back to the corner orb: the panel goes away and the web view is handed back.
    func close() {
        NotificationCenter.default.removeObserver(self)
        link?.invalidate()
        link = nil
        anim = nil
        panel.orderOut(nil)
        web.removeFromSuperview()
    }

    // MARK: geometry

    static func screen() -> NSScreen { NSScreen.main ?? NSScreen.screens[0] }

    /// The camera housing in screen coordinates, from the areas macOS reports on either side of it. Without a notch:
    /// a 180-point slot as tall as the menu bar, at the top centre (the pill).
    static func geometry(_ s: NSScreen = screen()) -> (rect: NSRect, real: Bool) {
        let f = s.frame, top = s.safeAreaInsets.top
        let left: NSRect? = s.auxiliaryTopLeftArea, right: NSRect? = s.auxiliaryTopRightArea
        if top > 0, let l = left, let r = right, l.width > 0, r.width > 0 {
            let w = f.width - l.width - r.width  // widths only, so it holds whichever origin the areas use
            if w > 40 { return (NSRect(x: f.minX + l.width, y: f.maxY - top, width: w, height: top), true) }
        }
        let bar = f.maxY - s.visibleFrame.maxY
        let h = bar > 10 ? bar : 24  // menu bar hidden (full-screen app, auto-hide): its usual height
        return (NSRect(x: f.midX - 90, y: f.maxY - h, width: 180, height: h), false)
    }

    /// Notch: only the bottom corners round (it hangs from the screen edge). Pill: all four.
    private func corners(real: Bool) {
        self.real = real
        shape.layer?.maskedCorners = real ? [.layerMinXMinYCorner, .layerMaxXMinYCorner]
                                          : [.layerMinXMinYCorner, .layerMaxXMinYCorner, .layerMinXMaxYCorner, .layerMaxXMaxYCorner]
    }

    private func compactRect() -> NSRect {
        let g = Self.geometry(), f = Self.screen().frame
        let top = g.real ? f.maxY : f.maxY - 4  // the pill floats just below the screen edge
        return NSRect(x: (g.rect.midX - want.w / 2).rounded(), y: top - want.h, width: want.w, height: want.h)
    }

    /// The full view: the current layout, hanging from the top of the screen down to the Dock.
    private func fullRect() -> NSRect {
        let s = Self.screen(), f = s.frame, v = s.visibleFrame
        return NSRect(x: v.minX + 8, y: v.minY + 8, width: v.width - 16, height: f.maxY - v.minY - 8)
    }

    /// Tell the page the notch size (it lays itself out around it). Only when it changed.
    private func sendGeometry() {
        let g = Self.geometry()
        let s = "{w:\(Int(g.rect.width)),h:\(Int(g.rect.height)),real:\(g.real)}"
        guard s != sent else { return }
        sent = s
        corners(real: g.real)
        web.evaluateJavaScript("window.ultron && ultron.notch && ultron.notch(\(s))", completionHandler: nil)
    }

    @objc private func screensChanged() { sendGeometry(); layout(dur: 0) }

    // MARK: page -> shape

    func pageLoaded() { sent = ""; sendGeometry() }

    /// {type: "notch", w, h, r, click, show}: the page's compact view changed size.
    func want(_ m: [String: Any]) {
        let n = { (k: String, d: CGFloat) in CGFloat((m[k] as? NSNumber)?.doubleValue ?? Double(d)) }
        let next = NotchWant(w: max(40, n("w", want.w)), h: max(10, n("h", want.h)), r: n("r", want.r),
                        click: m["click"] as? Bool ?? false, show: m["show"] as? Bool ?? false)
        guard next != want else { return }
        want = next
        sendGeometry()  // the main screen may have changed since
        if !full { layout(dur: 0.34) }
    }

    /// ⌥ ⇧ Space: grow down into the full view, or fold back up into the notch.
    func setFull(_ f: Bool) {
        guard f != full else { return }
        full = f
        panel.full = f
        if f {
            backToOrb = false
            web.evaluateJavaScript("window.ultron && ultron.setMode('full')", completionHandler: nil)  // revealed as the shape grows
        } else {
            backToOrb = true
        }
        layout(dur: f ? 0.45 : 0.38)
    }

    // MARK: animation

    /// Where the shape is now, in screen coordinates.
    private func shapeOnScreen() -> NSRect { shape.frame.offsetBy(dx: panel.frame.minX, dy: panel.frame.minY) }

    /// Move the shape to the size the state asks for. During the move the panel covers both shapes and lets clicks
    /// through; the page keeps the bigger of the two sizes, pinned top centre, and the shape clips it.
    private func layout(dur: Double) {
        let to = full ? fullRect() : compactRect(), r1 = full ? 18 : want.r
        let from = shapeOnScreen(), showing = full || want.show
        if shape.isHidden && !showing || dur == 0 {  // nothing on screen to animate from (or a screen change)
            link?.invalidate()
            link = nil
            anim = nil
            shape.layer?.cornerRadius = r1
            shape.frame = NSRect(origin: .zero, size: to.size)
            land(to)
            return
        }
        if anim == nil && from == to && shape.layer?.cornerRadius == r1 { land(to); return }
        shape.isHidden = false
        let stage = from.union(to).insetBy(dx: -24, dy: -24)  // room for the small overshoot
        let local = { (r: NSRect) in r.offsetBy(dx: -stage.minX, dy: -stage.minY) }
        panel.ignoresMouseEvents = true
        panel.setFrame(stage, display: false)
        let size = NSSize(width: max(from.width, to.width), height: max(from.height, to.height))
        if web.frame.size != size { web.setFrameSize(size) }
        anim = (local(from), local(to), shape.layer?.cornerRadius ?? r1, r1, CACurrentMediaTime(), dur, !full && !backToOrb)
        draw(local(from), shape.layer?.cornerRadius ?? r1)
        if link == nil {
            link = panel.contentView?.displayLink(target: self, selector: #selector(tick))
            link?.add(to: .main, forMode: .common)
        }
    }

    private func draw(_ r: NSRect, _ radius: CGFloat) {
        shape.frame = r
        shape.layer?.cornerRadius = radius
        fitGlass(radius)
        let s = web.frame.size
        web.setFrameOrigin(NSPoint(x: ((r.width - s.width) / 2).rounded(), y: r.height - s.height))  // top centre
    }

    @objc private func tick() {
        guard let a = anim else { return }
        let t = min(1, (CACurrentMediaTime() - a.t0) / a.dur)
        let p = CGFloat(a.back ? Self.backOut(t) : Self.cubicOut(t))
        let mix = { (x: CGFloat, y: CGFloat) in x + (y - x) * p }
        draw(NSRect(x: mix(a.from.minX, a.to.minX), y: mix(a.from.minY, a.to.minY),
                    width: mix(a.from.width, a.to.width), height: mix(a.from.height, a.to.height)), max(0, mix(a.r0, a.r1)))
        guard t >= 1 else { return }
        anim = nil
        link?.invalidate()
        link = nil
        land(a.to.offsetBy(dx: panel.frame.minX, dy: panel.frame.minY))
    }

    /// Steady state: the panel is exactly the shape, the page fills it, and clicks pass through unless it asks.
    private func land(_ r: NSRect) {
        panel.setFrame(r, display: true)
        shape.frame = NSRect(origin: .zero, size: r.size)
        shape.layer?.cornerRadius = full ? 18 : want.r
        fitGlass(full ? 18 : want.r)
        web.frame = shape.bounds
        shape.isHidden = !full && !want.show  // resting: nothing draws
        panel.ignoresMouseEvents = !full && !want.click
        if backToOrb && !full {
            backToOrb = false
            web.evaluateJavaScript("window.ultron && ultron.setMode('orb')", completionHandler: nil)
        }
        if full { panel.makeKey() } else if panel.isKeyWindow && !panel.escArmed { panel.resignKey() }
    }

    /// The glass takes the shape's radius, so its rim refracts. Its corner radius rounds all four corners, so under the
    /// notch it reaches past the top edge by one radius: the shape clips the top corners off and leaves them square.
    private func fitGlass(_ radius: CGFloat) {
        let b = shape.bounds
        glass.cornerRadius = radius
        glass.frame = real ? NSRect(x: 0, y: 0, width: b.width, height: b.height + radius) : b
    }

    /// Quick start, soft landing (the full view).
    private static func cubicOut(_ t: Double) -> Double { 1 - pow(1 - t, 3) }
    /// A small overshoot, so the orb drops out under the notch like Face ID's.
    private static func backOut(_ t: Double) -> Double { let c = 1.2, u = t - 1; return 1 + (c + 1) * u * u * u + c * u * u }

    func windowDidResignKey(_ n: Notification) { onResignKey?() }
}

/// The tint over the glass: opaque black at the top, fading to `bottom` (0 = clear glass) at the bottom edge.
final class FadeView: NSView {
    var bottom: CGFloat = 0 { didSet { needsDisplay = true } }
    override func setFrameSize(_ s: NSSize) { super.setFrameSize(s); needsDisplay = true }
    override func draw(_ dirtyRect: NSRect) {
        // angle 90: the first colour at the bottom, the last at the top
        let g = NSGradient(colors: [NSColor(white: 0, alpha: bottom), NSColor(white: 0, alpha: min(1, bottom + 0.3)),
                                    NSColor(white: 0, alpha: 0.85), NSColor(white: 0, alpha: 1)],
                           atLocations: [0, 0.45, 0.8, 1], colorSpace: .sRGB)
        g?.draw(in: bounds, angle: 90)
    }
}

/// What the page asks of the notch (see NotchController.want).
struct NotchWant: Equatable {
    var w, h, r: CGFloat
    var click, show: Bool
}

/// The page's buttons in the notch must work on the first click, while Ultron is not the active app.
final class FirstClickWebView: WKWebView {
    override func acceptsFirstMouse(for event: NSEvent?) -> Bool { true }
}
