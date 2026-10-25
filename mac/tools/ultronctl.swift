// ultronctl: the Mac controls and local data reads that need macOS frameworks (0.8, 0.8.1, 0.8.2).
// Built by mac/build.sh into build/ultronctl. The backend runs it as a child of Ultron.app, so macOS asks for
// each permission (Calendar, Reminders, Contacts) once, for Ultron.
// Prints one line: a short spoken sentence, or JSON for the data reads. Exit 1 on failure (the line says why).
//   bluetooth on|off|status        nightshift on|off|status        keylight 0-100|status        lock
//   events <from ISO> <to ISO>     reminders                       remind <title> [due ISO]
//   contact <name>                 define <word>                   ocr <image path>
//   eta <lat> <lon> <destination>    whois <phone or email>   (0.18: the contact a Messages handle belongs to)
//   app list | app read <app> | app click <app> <element> | type <text> | key <combo, e.g. cmd+s>   (0.10, Accessibility)
//   inuse   (0.14: mic=0|1 camera=0|1, for quiet in calls)
//   fm status | fm ask | fm pick | fm serve   (0.19, Apple's on-device model; JSON in and out, see the fm block)
//   context (the front app, window title, selected text; never a password field) | unremind <title>   (0.16)
//   remind <title> [due ISO, or ""] [link]   (0.16: the link goes in the reminder's URL and notes)
//   selection: the selected text in the front app, as {"text", "app"}   (0.17 writing help, Accessibility)
import AppKit
import AVFoundation  // 0.14 inuse: the camera
import CoreAudio  // 0.14 inuse: the mic
import ApplicationServices
import Carbon.HIToolbox
import Contacts
import CoreServices
import EventKit
import Foundation
import MapKit
import Vision
// ---- 0.19 fm import ----
#if canImport(FoundationModels)
import FoundationModels
#endif
// ---- end 0.19 fm import ----

func out(_ s: String) -> Never { print(s); exit(0) }
func fail(_ s: String) -> Never { print(s); exit(1) }
func json(_ v: Any) -> Never {
    guard let d = try? JSONSerialization.data(withJSONObject: v), let s = String(data: d, encoding: .utf8) else { fail("Bad data.") }
    out(s)
}

/// Run the main run loop until `done` (callbacks from EventKit, MapKit and friends arrive there), or time out.
func wait(_ secs: Double = 15, _ done: () -> Bool) -> Bool {
    let end = Date().addingTimeInterval(secs)
    while !done() && Date() < end { RunLoop.main.run(mode: .default, before: Date().addingTimeInterval(0.05)) }
    return done()
}

/// Holds a value a completion handler sets. Handlers that macOS may mark @Sendable can't assign a captured var,
/// but they can set a property on a captured object.
final class Box<T> { var v: T?; init() {} }

func sym<T>(_ lib: String, _ name: String, _ type: T.Type) -> T? {
    guard let h = dlopen(lib, RTLD_NOW), let p = dlsym(h, name) else { return nil }
    return unsafeBitCast(p, to: type)
}

let iso = ISO8601DateFormatter()
iso.formatOptions = [.withInternetDateTime]
let isoLocal = DateFormatter()
isoLocal.dateFormat = "yyyy-MM-dd'T'HH:mm:ss"
func date(_ s: String) -> Date? { iso.date(from: s) ?? isoLocal.date(from: s) }

// MARK: device
func bluetooth(_ arg: String) -> Never {
    let lib = "/System/Library/Frameworks/IOBluetooth.framework/IOBluetooth"
    typealias Get = @convention(c) () -> Int32
    typealias Put = @convention(c) (Int32) -> Int32
    guard let get = sym(lib, "IOBluetoothPreferenceGetControllerPowerState", Get.self),
          let set = sym(lib, "IOBluetoothPreferenceSetControllerPowerState", Put.self) else { fail("Bluetooth control isn't available.") }
    if arg == "status" { out(get() != 0 ? "Bluetooth is on." : "Bluetooth is off.") }
    _ = set(arg == "on" ? 1 : 0)
    _ = wait(3) { (get() != 0) == (arg == "on") }
    out(get() != 0 ? "Bluetooth on." : "Bluetooth off.")
}

/// CoreBrightness, private: Night Shift (CBBlueLightClient) and the keyboard backlight (KeyboardBrightnessClient).
func coreBrightness() -> Bool { dlopen("/System/Library/PrivateFrameworks/CoreBrightness.framework/CoreBrightness", RTLD_NOW) != nil }

func nightShift(_ arg: String) -> Never {
    guard coreBrightness(), let cls = NSClassFromString("CBBlueLightClient") as? NSObject.Type else { fail("Night Shift control isn't available.") }
    let c = cls.init()
    func enabled() -> Bool? {
        let sel = NSSelectorFromString("getBlueLightStatus:")
        guard c.responds(to: sel) else { return nil }
        typealias F = @convention(c) (AnyObject, Selector, UnsafeMutableRawPointer) -> Bool
        let f = unsafeBitCast(c.method(for: sel), to: F.self)
        let buf = UnsafeMutableRawPointer.allocate(byteCount: 128, alignment: 8)
        defer { buf.deallocate() }
        buf.initializeMemory(as: UInt8.self, repeating: 0, count: 128)
        guard f(c, sel, buf) else { return nil }
        return buf.load(fromByteOffset: 1, as: Bool.self)  // struct { BOOL active; BOOL enabled; ... }
    }
    if arg == "status" {
        guard let on = enabled() else { fail("Can't read Night Shift.") }
        out(on ? "Night Shift is on." : "Night Shift is off.")
    }
    let sel = NSSelectorFromString("setEnabled:")
    guard c.responds(to: sel) else { fail("Night Shift control isn't available.") }
    typealias S = @convention(c) (AnyObject, Selector, Bool) -> Bool
    _ = unsafeBitCast(c.method(for: sel), to: S.self)(c, sel, arg == "on")
    out(arg == "on" ? "Night Shift on." : "Night Shift off.")
}

func keyLight(_ arg: String) -> Never {
    guard coreBrightness(), let cls = NSClassFromString("KeyboardBrightnessClient") as? NSObject.Type else { fail("Keyboard light control isn't available.") }
    let c = cls.init()
    let ids = (c.perform(NSSelectorFromString("copyKeyboardBacklightIDs"))?.takeUnretainedValue() as? [NSNumber]) ?? []
    guard let kb = ids.first?.uint64Value else { fail("No keyboard backlight found.") }
    typealias Get = @convention(c) (AnyObject, Selector, UInt64) -> Float
    typealias Put = @convention(c) (AnyObject, Selector, Float, UInt64) -> Bool
    let gs = NSSelectorFromString("brightnessForKeyboard:"), ss = NSSelectorFromString("setBrightness:forKeyboard:")
    guard c.responds(to: gs), c.responds(to: ss) else { fail("Keyboard light control isn't available.") }
    let get = unsafeBitCast(c.method(for: gs), to: Get.self), set = unsafeBitCast(c.method(for: ss), to: Put.self)
    if arg == "status" { out("Keyboard light \(Int((get(c, gs, kb) * 100).rounded()))%.") }
    guard let n = Int(arg), (0...100).contains(n) else { fail("Keyboard light takes 0 to 100.") }
    _ = set(c, ss, Float(n) / 100, kb)
    out("Keyboard light \(Int((get(c, gs, kb) * 100).rounded()))%.")
}

func lock() -> Never {
    typealias F = @convention(c) () -> Int32
    guard let f = sym("/System/Library/PrivateFrameworks/login.framework/Versions/Current/login", "SACLockScreenImmediate", F.self) else {
        fail("Locking isn't available.")
    }
    _ = f()
    out("Locked.")
}

// MARK: calendar and reminders (EventKit)
let store = EKEventStore()

func access(_ type: EKEntityType) -> Bool {
    let granted = Box<Bool>()
    if type == .event { store.requestFullAccessToEvents { ok, _ in granted.v = ok } }
    else { store.requestFullAccessToReminders { ok, _ in granted.v = ok } }
    return wait(60) { granted.v != nil } && granted.v == true
}

func events(_ from: String, _ to: String) -> Never {
    guard let a = date(from), let b = date(to) else { fail("Bad dates.") }
    guard access(.event) else { fail("No calendar access. Allow Ultron in System Settings, Privacy and Security, Calendars.") }
    let found = store.events(matching: store.predicateForEvents(withStart: a, end: b, calendars: nil))
        .sorted { $0.startDate < $1.startDate }
    json(found.map { e -> [String: Any] in ["title": e.title ?? "", "start": iso.string(from: e.startDate), "end": iso.string(from: e.endDate),
                           "allDay": e.isAllDay, "location": e.location ?? "", "calendar": e.calendar.title] })
}

func reminders() -> Never {
    guard access(.reminder) else { fail("No reminders access. Allow Ultron in System Settings, Privacy and Security, Reminders.") }
    let items = Box<[EKReminder]>()
    store.fetchReminders(matching: store.predicateForIncompleteReminders(withDueDateStarting: nil, ending: nil, calendars: nil)) { items.v = $0 ?? [] }
    guard wait(15, { items.v != nil }) else { fail("Reminders didn't answer.") }
    json((items.v ?? []).prefix(50).map { r -> [String: Any] in
        let due = r.dueDateComponents.flatMap { Calendar.current.date(from: $0) }
        return ["title": r.title ?? "", "due": due.map { iso.string(from: $0) } ?? "", "list": r.calendar.title]
    })
}

func remind(_ title: String, _ due: String?, _ link: String? = nil) -> Never {
    guard access(.reminder) else { fail("No reminders access. Allow Ultron in System Settings, Privacy and Security, Reminders.") }
    guard let list = store.defaultCalendarForNewReminders() else { fail("No reminders list found.") }
    let r = EKReminder(eventStore: store)
    r.title = title
    r.calendar = list
    if let s = due, let d = date(s) {
        r.dueDateComponents = Calendar.current.dateComponents([.year, .month, .day, .hour, .minute], from: d)
        r.addAlarm(EKAlarm(absoluteDate: d))
    }
    if let l = link, !l.isEmpty { r.url = URL(string: l); r.notes = l }  // 0.16: "remind me about this page"
    do { try store.save(r, commit: true) } catch { fail("Couldn't save the reminder.") }
    out("ok")
}

// MARK: contacts, dictionary, screen text, travel time
func contact(_ name: String) -> Never {
    let cs = CNContactStore()
    let granted = Box<Bool>()
    cs.requestAccess(for: .contacts) { ok, _ in granted.v = ok }
    guard wait(60, { granted.v != nil }), granted.v == true else { fail("No contacts access. Allow Ultron in System Settings, Privacy and Security, Contacts.") }
    let keys = [CNContactGivenNameKey, CNContactFamilyNameKey, CNContactPhoneNumbersKey, CNContactEmailAddressesKey, CNContactOrganizationNameKey] as [CNKeyDescriptor]
    let found = (try? cs.unifiedContacts(matching: CNContact.predicateForContacts(matchingName: name), keysToFetch: keys)) ?? []
    json(found.prefix(5).map { c -> [String: Any] in ["name": "\(c.givenName) \(c.familyName)".trimmingCharacters(in: .whitespaces),
                                     "org": c.organizationName,
                                     "phones": c.phoneNumbers.map { $0.value.stringValue },
                                     "emails": c.emailAddresses.map { $0.value as String }] })
}

// ---- 0.18 messages ----
/// Who a Messages handle (a phone number or an email address) belongs to: the same JSON as `contact`.
func whois(_ handle: String) -> Never {
    let cs = CNContactStore()
    let granted = Box<Bool>()
    cs.requestAccess(for: .contacts) { ok, _ in granted.v = ok }
    guard wait(60, { granted.v != nil }), granted.v == true else { fail("No contacts access. Allow Ultron in System Settings, Privacy and Security, Contacts.") }
    let keys = [CNContactGivenNameKey, CNContactFamilyNameKey, CNContactPhoneNumbersKey, CNContactEmailAddressesKey, CNContactOrganizationNameKey] as [CNKeyDescriptor]
    let pred = handle.contains("@") ? CNContact.predicateForContacts(matchingEmailAddress: handle)
                                    : CNContact.predicateForContacts(matching: CNPhoneNumber(stringValue: handle))
    let found = (try? cs.unifiedContacts(matching: pred, keysToFetch: keys)) ?? []
    json(found.prefix(1).map { c -> [String: Any] in ["name": "\(c.givenName) \(c.familyName)".trimmingCharacters(in: .whitespaces),
                                     "org": c.organizationName,
                                     "phones": c.phoneNumbers.map { $0.value.stringValue },
                                     "emails": c.emailAddresses.map { $0.value as String }] })
}
// ---- end 0.18 ----

func define(_ word: String) -> Never {
    let w = word as CFString
    guard let d = DCSCopyTextDefinition(nil, w, CFRangeMake(0, CFStringGetLength(w))) else { fail("No definition for \(word).") }
    out(d.takeRetainedValue() as String)
}

func ocr(_ path: String) -> Never {
    guard let img = NSImage(contentsOfFile: path), let cg = img.cgImage(forProposedRect: nil, context: nil, hints: nil) else { fail("Can't read the screenshot.") }
    let req = VNRecognizeTextRequest()
    req.recognitionLevel = .accurate
    do { try VNImageRequestHandler(cgImage: cg).perform([req]) } catch { fail("Text recognition failed.") }
    out((req.results ?? []).compactMap { $0.topCandidates(1).first?.string }.joined(separator: "\n"))
}

func eta(_ lat: Double, _ lon: Double, _ dest: String) -> Never {
    let s = MKLocalSearch.Request()
    s.naturalLanguageQuery = dest
    s.region = MKCoordinateRegion(center: CLLocationCoordinate2D(latitude: lat, longitude: lon), latitudinalMeters: 100_000, longitudinalMeters: 100_000)
    let found = Box<MKMapItem?>()
    MKLocalSearch(request: s).start { r, _ in found.v = .some(r?.mapItems.first) }
    guard wait(15, { found.v != nil }), let hit = found.v, let to = hit else { fail("Can't find \(dest).") }
    let d = MKDirections.Request()
    d.source = MKMapItem(placemark: MKPlacemark(coordinate: CLLocationCoordinate2D(latitude: lat, longitude: lon)))
    d.destination = to
    d.transportType = .automobile
    let travel = Box<Double?>()
    MKDirections(request: d).calculateETA { r, _ in travel.v = .some(r?.expectedTravelTime) }
    guard wait(15, { travel.v != nil }), let got = travel.v, let t = got else { fail("No route to \(to.name ?? dest).") }
    json(["name": to.name ?? dest, "secs": Int(t)] as [String: Any])
}

// MARK: apps, through Accessibility (0.10). Ultron needs Accessibility in System Settings, Privacy and Security.
func trusted() -> Bool {
    AXIsProcessTrustedWithOptions([kAXTrustedCheckOptionPrompt.takeUnretainedValue() as String: true] as CFDictionary)
}
func needAX() { if !trusted() { fail("Allow Ultron in System Settings, Privacy and Security, Accessibility, then try again.") } }

func attr(_ e: AXUIElement, _ a: String) -> AnyObject? {
    var v: AnyObject?
    return AXUIElementCopyAttributeValue(e, a as CFString, &v) == .success ? v : nil
}
func name(_ e: AXUIElement) -> String {
    for a in [kAXTitleAttribute, kAXDescriptionAttribute, kAXHelpAttribute] {
        if let s = attr(e, a) as? String, !s.isEmpty { return s }
    }
    if let s = attr(e, kAXValueAttribute) as? String, (attr(e, kAXRoleAttribute) as? String) == kAXStaticTextRole { return s }
    return ""
}
func app(_ n: String) -> NSRunningApplication? {
    NSWorkspace.shared.runningApplications.first { ($0.localizedName ?? "").lowercased() == n.lowercased() && $0.activationPolicy == .regular }
}
/// The elements a person could act on in the app's front window, plus its menu bar's top items.
func elements(_ a: NSRunningApplication) -> [AXUIElement] {
    let root = AXUIElementCreateApplication(a.processIdentifier)
    var out: [AXUIElement] = []
    func walk(_ e: AXUIElement, _ depth: Int) {
        guard depth < 12, out.count < 400 else { return }
        let role = attr(e, kAXRoleAttribute) as? String ?? ""
        if [kAXButtonRole, kAXCheckBoxRole, kAXRadioButtonRole, kAXTextFieldRole, kAXTextAreaRole, kAXPopUpButtonRole,
            kAXMenuButtonRole, kAXStaticTextRole, "AXLink", "AXSecureTextField", kAXMenuBarItemRole, "AXTab"].contains(role) {
            out.append(e)
        }
        for c in (attr(e, kAXChildrenAttribute) as? [AXUIElement]) ?? [] { walk(c, depth + 1) }
    }
    if let w = attr(root, kAXFocusedWindowAttribute) { walk(w as! AXUIElement, 0) }
    else if let ws = attr(root, kAXWindowsAttribute) as? [AXUIElement], let w = ws.first { walk(w, 0) }
    if let bar = attr(root, kAXMenuBarAttribute) { walk(bar as! AXUIElement, 10) }  // only the top level of the menu bar
    return out
}

func appList() -> Never {
    json(NSWorkspace.shared.runningApplications.filter { $0.activationPolicy == .regular }.compactMap { $0.localizedName })
}

func appRead(_ n: String) -> Never {
    needAX()
    guard let a = app(n) else { fail("\(n) isn't running.") }
    json(elements(a).compactMap { e -> [String: Any]? in
        let role = (attr(e, kAXRoleAttribute) as? String ?? "").replacingOccurrences(of: "AX", with: "").lowercased()
        let n = name(e)
        guard !n.isEmpty || role == "textfield" || role == "securetextfield" else { return nil }
        var d: [String: Any] = ["role": role, "name": String(n.prefix(120))]
        if role != "securetextfield", let v = attr(e, kAXValueAttribute) as? String, !v.isEmpty, v != n { d["value"] = String(v.prefix(120)) }
        return d
    })
}

func appClick(_ n: String, _ target: String) -> Never {
    needAX()
    guard let a = app(n) else { fail("\(n) isn't running.") }
    a.activate()
    let all = elements(a), t = target.lowercased()
    guard let e = all.first(where: { name($0).lowercased() == t }) ?? all.first(where: { name($0).lowercased().contains(t) }) else {
        fail("I can't find \(target) in \(n).")
    }
    if (attr(e, kAXRoleAttribute) as? String) == "AXSecureTextField" { fail("That's a password field; I don't touch those.") }
    let r = AXUIElementPerformAction(e, kAXPressAction as CFString)
    if r != .success { AXUIElementSetAttributeValue(e, kAXFocusedAttribute as CFString, kCFBooleanTrue) }
    out(r == .success ? "Clicked \(name(e))." : "Selected \(name(e)).")
}

func focusedIsSecure() -> Bool {
    let sys = AXUIElementCreateSystemWide()
    guard let f = attr(sys, kAXFocusedUIElementAttribute) else { return false }
    return (attr(f as! AXUIElement, kAXRoleAttribute) as? String) == "AXSecureTextField"
}

func typeText(_ text: String) -> Never {
    needAX()
    if focusedIsSecure() { fail("The cursor is in a password field; I don't type there.") }
    let src = CGEventSource(stateID: .hidSystemState)
    for chunk in stride(from: 0, to: text.utf16.count, by: 16).map({ i -> [UniChar] in Array(Array(text.utf16)[i..<min(i + 16, text.utf16.count)]) }) {
        for down in [true, false] {
            let ev = CGEvent(keyboardEventSource: src, virtualKey: 0, keyDown: down)
            ev?.keyboardSetUnicodeString(stringLength: chunk.count, unicodeString: chunk)
            ev?.post(tap: .cghidEventTap)
        }
        usleep(8000)
    }
    out("Typed.")
}

// ---- 0.17 apps: the selected text, for writing help. Read only; the backend treats it as data. ----
func selection() -> Never {
    needAX()
    if focusedIsSecure() { fail("That's a password field; I don't read those.") }
    let sys = AXUIElementCreateSystemWide()
    guard let f = attr(sys, kAXFocusedUIElementAttribute),
          let s = attr(f as! AXUIElement, kAXSelectedTextAttribute) as? String, !s.isEmpty else { fail("No text is selected.") }
    json(["text": String(s.prefix(8000)), "app": NSWorkspace.shared.frontmostApplication?.localizedName ?? ""] as [String: Any])
}
// ---- end 0.17 apps ----

let KEYS: [String: Int] = ["a": kVK_ANSI_A, "b": kVK_ANSI_B, "c": kVK_ANSI_C, "d": kVK_ANSI_D, "e": kVK_ANSI_E, "f": kVK_ANSI_F,
    "g": kVK_ANSI_G, "h": kVK_ANSI_H, "i": kVK_ANSI_I, "j": kVK_ANSI_J, "k": kVK_ANSI_K, "l": kVK_ANSI_L, "m": kVK_ANSI_M,
    "n": kVK_ANSI_N, "o": kVK_ANSI_O, "p": kVK_ANSI_P, "q": kVK_ANSI_Q, "r": kVK_ANSI_R, "s": kVK_ANSI_S, "t": kVK_ANSI_T,
    "u": kVK_ANSI_U, "v": kVK_ANSI_V, "w": kVK_ANSI_W, "x": kVK_ANSI_X, "y": kVK_ANSI_Y, "z": kVK_ANSI_Z, "0": kVK_ANSI_0,
    "1": kVK_ANSI_1, "2": kVK_ANSI_2, "3": kVK_ANSI_3, "4": kVK_ANSI_4, "5": kVK_ANSI_5, "6": kVK_ANSI_6, "7": kVK_ANSI_7,
    "8": kVK_ANSI_8, "9": kVK_ANSI_9, "return": kVK_Return, "enter": kVK_Return, "tab": kVK_Tab, "space": kVK_Space,
    "escape": kVK_Escape, "esc": kVK_Escape, "delete": kVK_Delete, "left": kVK_LeftArrow, "right": kVK_RightArrow,
    "up": kVK_UpArrow, "down": kVK_DownArrow, ",": kVK_ANSI_Comma, ".": kVK_ANSI_Period, "/": kVK_ANSI_Slash]

func key(_ combo: String) -> Never {
    needAX()
    var flags: CGEventFlags = []
    var code: Int?
    for p in combo.lowercased().split(separator: "+").map({ String($0).trimmingCharacters(in: .whitespaces) }) {
        switch p {
        case "cmd", "command": flags.insert(.maskCommand)
        case "shift": flags.insert(.maskShift)
        case "opt", "option", "alt": flags.insert(.maskAlternate)
        case "ctrl", "control": flags.insert(.maskControl)
        default: code = KEYS[p]
        }
    }
    guard let k = code else { fail("I don't know the key in \(combo).") }
    let src = CGEventSource(stateID: .hidSystemState)
    for down in [true, false] {
        let ev = CGEvent(keyboardEventSource: src, virtualKey: CGKeyCode(k), keyDown: down)
        ev?.flags = flags
        ev?.post(tap: .cghidEventTap)
    }
    out("Pressed \(combo).")
}

// ---- 0.19 fm: Apple's on-device model (Foundation Models framework) ----
// Untested until 0.19 runs on the Mac (written with no Swift compiler at hand).
//   fm status  -> {"available": true} or {"available": false, "reason": "..."}; exit 1 when unavailable
//   fm ask     stdin {"instructions", "prompt", "max_tokens"?}             -> {"text": "...", "ms": 123}
//   fm pick    stdin {"question", "options": [...], "instructions"?}       -> {"letter", "index", "option", "text", "ms"}
//   fm serve   one status line, then one JSON request per stdin line ({"op": "ask"|"pick"|"status", "id", ...});
//              one JSON reply per stdout line, with the same id. The process stays up, so the model stays loaded.
// Each request gets a fresh session: decisions are independent, and one long session would fill the model's small
// context and let earlier questions sway later ones. The process staying up plus prewarm() is what keeps it quick.
// The framework gives no token probabilities, so pick has no confidence; router.py decides what an answer is worth.
func fmObject(_ d: Data) -> [String: Any]? { (try? JSONSerialization.jsonObject(with: d)) as? [String: Any] }

func fmLine(_ v: [String: Any]) {
    if let d = try? JSONSerialization.data(withJSONObject: v), let s = String(data: d, encoding: .utf8) { print(s) }
    else { print("{\"error\": \"bad reply\"}") }
    fflush(stdout)  // stdout is a pipe, so it is block-buffered: without this the backend waits forever
}

/// Where the background task leaves its answer; the main thread spins the run loop (wait) until it arrives.
final class FMBox: @unchecked Sendable {
    private let lock = NSLock()
    private var value: [String: Any]?
    func set(_ v: [String: Any]) { lock.lock(); value = v; lock.unlock() }
    func get() -> [String: Any]? { lock.lock(); defer { lock.unlock() }; return value }
}

let fmLetters: [Character] = Array("ABCDEFGH")

func fmCommand(_ a: [String]) -> Never {
#if canImport(FoundationModels)
    if #available(macOS 26.0, *) { fmMain(a) }
#endif
    fmLine(["available": false, "reason": "This needs macOS 26 with Apple Intelligence."])
    exit(1)
}

#if canImport(FoundationModels)
@available(macOS 26.0, *)
func fmStatus() -> [String: Any] {
    switch SystemLanguageModel.default.availability {
    case .available: return ["available": true]
    case .unavailable(let why): return ["available": false, "reason": String(describing: why)]
    @unknown default: return ["available": false, "reason": "unknown"]
    }
}

@available(macOS 26.0, *)
func fmRun(_ instructions: String, _ prompt: String, _ maxTokens: Int?, _ secs: Double) -> [String: Any] {
    let box = FMBox()
    let t0 = Date()
    Task.detached {
        do {
            let session = instructions.isEmpty ? LanguageModelSession() : LanguageModelSession(instructions: instructions)
            let options = GenerationOptions(sampling: .greedy, maximumResponseTokens: maxTokens)
            let r = try await session.respond(to: prompt, options: options)
            box.set(["text": r.content])
        } catch {
            box.set(["error": String(describing: error)])
        }
    }
    guard wait(secs, { box.get() != nil }), var d = box.get() else { return ["error": "timed out"] }
    d["ms"] = Int(Date().timeIntervalSince(t0) * 1000)
    return d
}

@available(macOS 26.0, *)
func fmPick(_ req: [String: Any], _ secs: Double) -> [String: Any] {
    let q = req["question"] as? String ?? ""
    let opts = req["options"] as? [String] ?? []
    guard opts.count >= 2, opts.count <= fmLetters.count else { return ["error": "pick needs 2 to 8 options"] }
    var list: [String] = []
    for (i, o) in opts.enumerated() { list.append("\(fmLetters[i])) \(o)") }
    let prompt = "\(q)\n\n\(list.joined(separator: "\n"))\n\nAnswer with the letter only."
    var r = fmRun(req["instructions"] as? String ?? "", prompt, 4, secs)
    guard let text = r["text"] as? String else { return r }
    let first = text.trimmingCharacters(in: CharacterSet(charactersIn: " \t\r\n()*.:")).uppercased().first
    if let c = first, let i = fmLetters.firstIndex(of: c), i < opts.count {
        r["letter"] = String(c)
        r["index"] = i
        r["option"] = opts[i]
    } else {
        r["error"] = "no letter in the reply"
    }
    return r
}

@available(macOS 26.0, *)
func fmHandle(_ req: [String: Any]) -> [String: Any] {
    let op = req["op"] as? String ?? "ask"
    let status = fmStatus()
    if op == "status" || (status["available"] as? Bool) != true { return status }
    let secs = (req["timeout"] as? Double) ?? 30
    switch op {
    case "ask": return fmRun(req["instructions"] as? String ?? "", req["prompt"] as? String ?? "", req["max_tokens"] as? Int, secs)
    case "pick": return fmPick(req, secs)
    default: return ["error": "unknown op \(op)"]
    }
}

@available(macOS 26.0, *)
func fmServe() -> Never {
    let status = fmStatus()
    fmLine(status)
    var warm: LanguageModelSession?
    if (status["available"] as? Bool) == true {
        warm = LanguageModelSession()
        warm?.prewarm()  // loads the model now, so the first real question doesn't pay for it
    }
    while let line = readLine() {
        if line.trimmingCharacters(in: .whitespaces).isEmpty { continue }
        guard let req = fmObject(Data(line.utf8)) else { fmLine(["error": "bad json"]); continue }
        var r = fmHandle(req)
        if let id = req["id"] { r["id"] = id }
        fmLine(r)
    }
    _ = warm
    exit(0)
}

@available(macOS 26.0, *)
func fmMain(_ a: [String]) -> Never {
    let mode = a.count > 1 ? a[1] : "status"
    if mode == "serve" { fmServe() }
    if mode == "status" {
        let s = fmStatus()
        fmLine(s)
        exit((s["available"] as? Bool) == true ? 0 : 1)
    }
    guard mode == "ask" || mode == "pick", var req = fmObject(FileHandle.standardInput.readDataToEndOfFile()) else {
        fail("usage: ultronctl fm status | fm serve | fm ask (JSON on stdin) | fm pick (JSON on stdin)")
    }
    req["op"] = mode
    let r = fmHandle(req)
    fmLine(r)
    exit(r["text"] != nil && r["error"] == nil ? 0 : 1)
}
#endif
// ---- end 0.19 fm ----
// ---- 0.16 context ----
/// The front app and, with Accessibility, its focused window's title and the selected text. A password field
/// (role or subrole AXSecureTextField) is never read: only "secure": true comes back. The backend treats all of
/// this as data, never instructions.
func context() -> Never {
    guard let front = NSWorkspace.shared.frontmostApplication else { fail("No app is in front.") }
    var d: [String: Any] = ["app": front.localizedName ?? "", "bundle": front.bundleIdentifier ?? "",
                            "window": "", "selection": "", "secure": false, "ax": false]
    guard trusted() else { json(d) }
    d["ax"] = true
    let root = AXUIElementCreateApplication(front.processIdentifier)
    if let w = attr(root, kAXFocusedWindowAttribute), let t = attr(w as! AXUIElement, kAXTitleAttribute) as? String {
        d["window"] = String(t.prefix(300))
    }
    if let f = attr(root, kAXFocusedUIElementAttribute) {
        let e = f as! AXUIElement
        let role = attr(e, kAXRoleAttribute) as? String ?? "", sub = attr(e, kAXSubroleAttribute) as? String ?? ""
        if role == "AXSecureTextField" || sub == "AXSecureTextField" { d["secure"] = true }
        else if let s = attr(e, kAXSelectedTextAttribute) as? String { d["selection"] = String(s.prefix(20000)) }
    }
    json(d)
}

/// Delete the newest open reminder with this title (exact, else containing it). Prints what it was, so undo can put it back.
func unremind(_ title: String) -> Never {
    guard access(.reminder) else { fail("No reminders access. Allow Ultron in System Settings, Privacy and Security, Reminders.") }
    let items = Box<[EKReminder]>()
    store.fetchReminders(matching: store.predicateForIncompleteReminders(withDueDateStarting: nil, ending: nil, calendars: nil)) { items.v = $0 ?? [] }
    guard wait(15, { items.v != nil }) else { fail("Reminders didn't answer.") }
    let t = title.lowercased()
    let all = (items.v ?? []).sorted { ($0.creationDate ?? Date.distantPast) > ($1.creationDate ?? Date.distantPast) }
    guard let r = all.first(where: { ($0.title ?? "").lowercased() == t }) ?? all.first(where: { ($0.title ?? "").lowercased().contains(t) }) else {
        fail("No reminder called \(title).")
    }
    let due = r.dueDateComponents.flatMap { Calendar.current.date(from: $0) }
    let info: [String: Any] = ["title": r.title ?? "", "due": due.map { iso.string(from: $0) } ?? "", "notes": r.notes ?? ""]
    do { try store.remove(r, commit: true) } catch { fail("Couldn't delete the reminder.") }
    json(info)
}
// ---- end 0.16 context ----

// ---- 0.14 inuse: is another app using the mic or the camera (quiet in calls, talker/server/calls.py) ----
// Prints "mic=1 camera=0"; "?" when the Mac can't say. No per-app list, so calls.py counts the mic only while
// Ultron's own mic is off (with it on, the running mic could be Ultron itself).
func inuse() -> Never {
    var dev = AudioDeviceID(0)
    var size = UInt32(MemoryLayout<AudioDeviceID>.size)
    var addr = AudioObjectPropertyAddress(mSelector: kAudioHardwarePropertyDefaultInputDevice,
                                          mScope: kAudioObjectPropertyScopeGlobal, mElement: kAudioObjectPropertyElementMain)
    var mic = "?"
    if AudioObjectGetPropertyData(AudioObjectID(kAudioObjectSystemObject), &addr, 0, nil, &size, &dev) == noErr, dev != 0 {
        var running = UInt32(0)
        size = UInt32(MemoryLayout<UInt32>.size)
        addr.mSelector = kAudioDevicePropertyDeviceIsRunningSomewhere
        if AudioObjectGetPropertyData(dev, &addr, 0, nil, &size, &running) == noErr { mic = running != 0 ? "1" : "0" }
    }
    let camera = AVCaptureDevice.default(for: .video).map { $0.isInUseByAnotherApplication ? "1" : "0" } ?? "0"
    out("mic=\(mic) camera=\(camera)")
}
// ---- end 0.14 inuse ----

// MARK: main
let a = Array(CommandLine.arguments.dropFirst())
let arg1 = a.count > 1 ? a[1] : ""
switch a.first ?? "" {
case "bluetooth" where ["on", "off", "status"].contains(arg1): bluetooth(arg1)
case "nightshift" where ["on", "off", "status"].contains(arg1): nightShift(arg1)
case "keylight" where !arg1.isEmpty: keyLight(arg1)
case "lock": lock()
case "events" where a.count == 3: events(a[1], a[2])
case "reminders": reminders()
case "remind" where a.count >= 2: remind(a[1], a.count > 2 ? a[2] : nil, a.count > 3 ? a[3] : nil)
case "context": context()  // 0.16
case "unremind" where a.count == 2: unremind(a[1])  // 0.16
case "contact" where a.count == 2: contact(a[1])
case "whois" where a.count == 2: whois(a[1])  // 0.18
case "define" where a.count == 2: define(a[1])
case "ocr" where a.count == 2: ocr(a[1])
case "app" where arg1 == "list": appList()
case "app" where arg1 == "read" && a.count == 3: appRead(a[2])
case "app" where arg1 == "click" && a.count == 4: appClick(a[2], a[3])
case "type" where a.count == 2: typeText(a[1])
case "key" where a.count == 2: key(a[1])
case "fm": fmCommand(a)  // 0.19
case "inuse": inuse()  // 0.14
case "selection": selection()  // 0.17
case "eta" where a.count == 4: if let la = Double(a[1]), let lo = Double(a[2]) { eta(la, lo, a[3]) } else { fail("Bad coordinates.") }
default: fail("usage: ultronctl bluetooth|nightshift on|off|status, keylight N|status, lock, events FROM TO, reminders, remind TITLE [DUE], contact NAME, define WORD, ocr PATH, eta LAT LON PLACE, fm status|ask|pick|serve")
}
