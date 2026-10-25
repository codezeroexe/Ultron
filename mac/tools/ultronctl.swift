// ultronctl: the Mac controls and local data reads that need macOS frameworks (0.8, 0.8.1, 0.8.2).
// Built by mac/build.sh into build/ultronctl. The backend runs it as a child of Ultron.app, so macOS asks for
// each permission (Calendar, Reminders, Contacts) once, for Ultron.
// Prints one line: a short spoken sentence, or JSON for the data reads. Exit 1 on failure (the line says why).
//   bluetooth on|off|status        nightshift on|off|status        keylight 0-100|status        lock
//   events <from ISO> <to ISO>     reminders                       remind <title> [due ISO]
//   contact <name>                 define <word>                   ocr <image path>
//   eta <lat> <lon> <destination>
import AppKit
import Contacts
import CoreServices
import EventKit
import Foundation
import MapKit
import Vision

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
    var granted: Bool?
    if type == .event { store.requestFullAccessToEvents { ok, _ in granted = ok } }
    else { store.requestFullAccessToReminders { ok, _ in granted = ok } }
    return wait(60) { granted != nil } && granted == true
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
    var items: [EKReminder]?
    store.fetchReminders(matching: store.predicateForIncompleteReminders(withDueDateStarting: nil, ending: nil, calendars: nil)) { items = $0 }
    guard wait(15, { items != nil }) else { fail("Reminders didn't answer.") }
    json((items ?? []).prefix(50).map { r -> [String: Any] in
        let due = r.dueDateComponents.flatMap { Calendar.current.date(from: $0) }
        return ["title": r.title ?? "", "due": due.map { iso.string(from: $0) } ?? "", "list": r.calendar.title]
    })
}

func remind(_ title: String, _ due: String?) -> Never {
    guard access(.reminder) else { fail("No reminders access. Allow Ultron in System Settings, Privacy and Security, Reminders.") }
    guard let list = store.defaultCalendarForNewReminders() else { fail("No reminders list found.") }
    let r = EKReminder(eventStore: store)
    r.title = title
    r.calendar = list
    if let s = due, let d = date(s) {
        r.dueDateComponents = Calendar.current.dateComponents([.year, .month, .day, .hour, .minute], from: d)
        r.addAlarm(EKAlarm(absoluteDate: d))
    }
    do { try store.save(r, commit: true) } catch { fail("Couldn't save the reminder.") }
    out("ok")
}

// MARK: contacts, dictionary, screen text, travel time
func contact(_ name: String) -> Never {
    let cs = CNContactStore()
    var granted: Bool?
    cs.requestAccess(for: .contacts) { ok, _ in granted = ok }
    guard wait(60, { granted != nil }), granted == true else { fail("No contacts access. Allow Ultron in System Settings, Privacy and Security, Contacts.") }
    let keys = [CNContactGivenNameKey, CNContactFamilyNameKey, CNContactPhoneNumbersKey, CNContactEmailAddressesKey, CNContactOrganizationNameKey] as [CNKeyDescriptor]
    let found = (try? cs.unifiedContacts(matching: CNContact.predicateForContacts(matchingName: name), keysToFetch: keys)) ?? []
    json(found.prefix(5).map { c -> [String: Any] in ["name": "\(c.givenName) \(c.familyName)".trimmingCharacters(in: .whitespaces),
                                     "org": c.organizationName,
                                     "phones": c.phoneNumbers.map { $0.value.stringValue },
                                     "emails": c.emailAddresses.map { $0.value as String }] })
}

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
    var item: MKMapItem?, searched = false
    MKLocalSearch(request: s).start { r, _ in item = r?.mapItems.first; searched = true }
    guard wait(15, { searched }), let to = item else { fail("Can't find \(dest).") }
    let d = MKDirections.Request()
    d.source = MKMapItem(placemark: MKPlacemark(coordinate: CLLocationCoordinate2D(latitude: lat, longitude: lon)))
    d.destination = to
    d.transportType = .automobile
    var secs: Double?, done = false
    MKDirections(request: d).calculateETA { r, _ in secs = r?.expectedTravelTime; done = true }
    guard wait(15, { done }), let t = secs else { fail("No route to \(to.name ?? dest).") }
    json(["name": to.name ?? dest, "secs": Int(t)] as [String: Any])
}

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
case "remind" where a.count >= 2: remind(a[1], a.count > 2 ? a[2] : nil)
case "contact" where a.count == 2: contact(a[1])
case "define" where a.count == 2: define(a[1])
case "ocr" where a.count == 2: ocr(a[1])
case "eta" where a.count == 4: if let la = Double(a[1]), let lo = Double(a[2]) { eta(la, lo, a[3]) } else { fail("Bad coordinates.") }
default: fail("usage: ultronctl bluetooth|nightshift on|off|status, keylight N|status, lock, events FROM TO, reminders, remind TITLE [DUE], contact NAME, define WORD, ocr PATH, eta LAT LON PLACE")
}
