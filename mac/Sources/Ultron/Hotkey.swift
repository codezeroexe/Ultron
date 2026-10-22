import Carbon

/// Global hotkeys via Carbon (no Accessibility permission needed).
/// ⌥ Space: `onPress` on key down, `onRelease(held)` on key up (`held` = seconds down).
/// ⌥ ⇧ Space: `onExpand` on key down.
final class Hotkey {
    static var onPress: (() -> Void)?
    static var onRelease: ((TimeInterval) -> Void)?
    static var onExpand: (() -> Void)?
    fileprivate static var pressedAt: Date?

    /// Returns the Carbon status for each key: noErr, or eventHotKeyExistsErr when another app (e.g. ChatGPT)
    /// already holds it.
    static func register() -> (talk: OSStatus, expand: OSStatus) {
        var specs = [
            EventTypeSpec(eventClass: OSType(kEventClassKeyboard), eventKind: UInt32(kEventHotKeyPressed)),
            EventTypeSpec(eventClass: OSType(kEventClassKeyboard), eventKind: UInt32(kEventHotKeyReleased)),
        ]
        InstallEventHandler(GetApplicationEventTarget(), { _, event, _ in
            var id = EventHotKeyID()
            GetEventParameter(event, EventParamName(kEventParamDirectObject), EventParamType(typeEventHotKeyID), nil,
                              MemoryLayout<EventHotKeyID>.size, nil, &id)
            let pressed = GetEventKind(event) == UInt32(kEventHotKeyPressed)
            if id.id == 2 {
                if pressed { Hotkey.onExpand?() }
            } else if pressed {
                guard Hotkey.pressedAt == nil else { return noErr }
                Hotkey.pressedAt = Date()
                Hotkey.onPress?()
            } else if let t = Hotkey.pressedAt {
                Hotkey.pressedAt = nil
                Hotkey.onRelease?(Date().timeIntervalSince(t))
            }
            return noErr
        }, 2, &specs, nil, nil)
        var talk: EventHotKeyRef?, expand: EventHotKeyRef?
        let sig = OSType(0x554C5452)
        return (RegisterEventHotKey(UInt32(kVK_Space), UInt32(optionKey), EventHotKeyID(signature: sig, id: 1),
                                    GetApplicationEventTarget(), 0, &talk),
                RegisterEventHotKey(UInt32(kVK_Space), UInt32(optionKey | shiftKey), EventHotKeyID(signature: sig, id: 2),
                                    GetApplicationEventTarget(), 0, &expand))
    }
}
