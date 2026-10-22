import Carbon

/// Global Option+Space via Carbon (needs no Accessibility permission).
/// Calls `onPress` on key down and `onRelease(held)` on key up, `held` = seconds down.
final class Hotkey {
    static var onPress: (() -> Void)?
    static var onRelease: ((TimeInterval) -> Void)?
    fileprivate static var pressedAt: Date?

    /// Returns the Carbon status: noErr, or eventHotKeyExistsErr when another app (e.g. ChatGPT) holds ⌥ Space.
    @discardableResult static func register() -> OSStatus {
        var specs = [
            EventTypeSpec(eventClass: OSType(kEventClassKeyboard), eventKind: UInt32(kEventHotKeyPressed)),
            EventTypeSpec(eventClass: OSType(kEventClassKeyboard), eventKind: UInt32(kEventHotKeyReleased)),
        ]
        InstallEventHandler(GetApplicationEventTarget(), { _, event, _ in
            if GetEventKind(event) == UInt32(kEventHotKeyPressed) {
                guard Hotkey.pressedAt == nil else { return noErr }
                Hotkey.pressedAt = Date()
                Hotkey.onPress?()
            } else if let t = Hotkey.pressedAt {
                Hotkey.pressedAt = nil
                Hotkey.onRelease?(Date().timeIntervalSince(t))
            }
            return noErr
        }, 2, &specs, nil, nil)
        var ref: EventHotKeyRef?
        return RegisterEventHotKey(UInt32(kVK_Space), UInt32(optionKey), EventHotKeyID(signature: 0x554C5452, id: 1),
                                   GetApplicationEventTarget(), 0, &ref)
    }
}
