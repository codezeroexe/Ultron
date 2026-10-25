import AppKit
import QuartzCore

/// A soft glow around the screen's edges while Ultron is listening, so it's obvious it can hear you. One still
/// layer in a click-through window: nothing redraws while it's on; it fades in and out with Core Animation.
/// Menu: "Glow while listening" (on by default).
final class EdgeGlow {
    static var enabled: Bool {
        get { UserDefaults.standard.object(forKey: "edgeGlow") as? Bool ?? true }
        set { UserDefaults.standard.set(newValue, forKey: "edgeGlow") }
    }

    private var panel: NSPanel?
    private let ring = CAShapeLayer()
    private var on = false

    /// Show or hide it, in the personality's colour.
    func set(_ want: Bool, color: NSColor?) {
        let want = want && Self.enabled
        if want { build(); tint(color) }
        guard want != on, let p = panel else { return }
        on = want
        if want { p.orderFrontRegardless() }
        let fade = CABasicAnimation(keyPath: "opacity")
        fade.fromValue = ring.presentation()?.opacity ?? ring.opacity
        fade.toValue = want ? 1 : 0
        fade.duration = Motion.standard
        fade.timingFunction = Motion.fade
        ring.opacity = want ? 1 : 0
        ring.add(fade, forKey: "fade")
        if !want {
            DispatchQueue.main.asyncAfter(deadline: .now() + Motion.standard + 0.05) { [weak self] in
                if self?.on == false { self?.panel?.orderOut(nil) }  // gone: the window server has nothing to composite
            }
        }
    }

    private func tint(_ c: NSColor?) {
        let col = (c ?? NSColor(srgbRed: 0.94, green: 0.58, blue: 0.58, alpha: 1)).cgColor
        ring.strokeColor = col
        ring.shadowColor = col
    }

    /// One window over the main screen, rebuilt only when the screen changed.
    private func build() {
        let s = NSScreen.main ?? NSScreen.screens[0]
        if let p = panel, p.frame == s.frame { return }
        let p = panel ?? NSPanel(contentRect: s.frame, styleMask: [.borderless, .nonactivatingPanel], backing: .buffered, defer: false)
        p.setFrame(s.frame, display: false)
        p.isOpaque = false
        p.backgroundColor = .clear
        p.hasShadow = false
        p.ignoresMouseEvents = true
        p.level = NSWindow.Level(rawValue: NSWindow.Level.statusBar.rawValue - 1)  // under the orb, over apps
        p.collectionBehavior = [.canJoinAllSpaces, .fullScreenAuxiliary, .stationary, .ignoresCycle]
        let v = NSView(frame: NSRect(origin: .zero, size: s.frame.size))
        v.wantsLayer = true
        p.contentView = v
        ring.removeFromSuperlayer()
        ring.frame = v.bounds
        ring.path = CGPath(roundedRect: v.bounds.insetBy(dx: 1.5, dy: 1.5), cornerWidth: 12, cornerHeight: 12, transform: nil)
        ring.fillColor = nil
        ring.lineWidth = 3
        ring.shadowRadius = 18
        ring.shadowOpacity = 1
        ring.shadowOffset = .zero
        ring.opacity = on ? 1 : 0
        v.layer?.addSublayer(ring)
        panel = p
    }
}
