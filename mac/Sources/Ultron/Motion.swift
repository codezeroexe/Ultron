import QuartzCore

/// The motion system: every animation in the app uses these, and the page's CSS has the same values
/// (--fast, --std, --large, --glass, --fade in talker/server/ui/index.html), so the two never drift apart.
///   fast      taps, hover, text appearing in the pill
///   standard  the pill, the bubble, the resting dot, the edge glow
///   large     the orb growing into the full view and back
///   glass     anything that changes size or position: quick start, long soft landing
///   fade      opacity only
enum Motion {
    static let fast = 0.18
    static let standard = 0.32
    static let large = 0.46
    static let glass = CAMediaTimingFunction(controlPoints: 0.32, 0.72, 0, 1)
    static let fade = CAMediaTimingFunction(controlPoints: 0.4, 0, 0.2, 1)
}
