import AppKit
import CoreLocation

/// Where the user is, for weather and local questions: asks macOS once for permission, then for the location at
/// launch and every 3 hours, names the place (Apple's reverse geocoder) and posts it to the backend.
final class Locator: NSObject, CLLocationManagerDelegate {
    private let manager = CLLocationManager()
    private let geocoder = CLGeocoder()
    private var place: [String: Any]?
    private var timer: Timer?
    var log: ((String) -> Void)?

    func start() {
        manager.delegate = self
        manager.desiredAccuracy = kCLLocationAccuracyKilometer  // a city is enough
        timer = Timer.scheduledTimer(withTimeInterval: 3 * 3600, repeats: true) { [weak self] _ in self?.request() }
        request()
    }

    private func request() {
        if manager.authorizationStatus == .notDetermined { manager.requestWhenInUseAuthorization() } else { manager.requestLocation() }
    }

    /// The backend just came up (or restarted): give it the last place again.
    func resend() { if let p = place { post(p) } }

    func locationManagerDidChangeAuthorization(_ m: CLLocationManager) {
        switch m.authorizationStatus {
        case .notDetermined: break
        case .denied, .restricted: log?("location: permission denied (System Settings > Privacy & Security > Location Services)")
        default: m.requestLocation()
        }
    }

    func locationManager(_ m: CLLocationManager, didUpdateLocations locations: [CLLocation]) {
        guard let loc = locations.last else { return }
        geocoder.reverseGeocodeLocation(loc) { [weak self] marks, _ in
            let p = marks?.first
            let d: [String: Any] = ["city": p?.locality ?? "", "region": p?.administrativeArea ?? "", "country": p?.country ?? "",
                                    "lat": loc.coordinate.latitude, "lon": loc.coordinate.longitude, "tz": TimeZone.current.identifier]
            DispatchQueue.main.async { self?.place = d; self?.post(d) }
        }
    }

    func locationManager(_ m: CLLocationManager, didFailWithError e: Error) { log?("location: \(e.localizedDescription)") }

    private func post(_ d: [String: Any]) {
        var r = URLRequest(url: URL(string: "http://localhost:7860/api/location")!)
        r.httpMethod = "POST"
        r.setValue("application/json", forHTTPHeaderField: "Content-Type")
        r.httpBody = try? JSONSerialization.data(withJSONObject: d)
        URLSession.shared.dataTask(with: r) { [weak self] _, resp, _ in
            let ok = (resp as? HTTPURLResponse)?.statusCode == 200
            DispatchQueue.main.async { self?.log?(ok ? "location sent: \(d["city"] ?? "")" : "location: backend not reachable, will resend when it is up") }
        }.resume()
    }
}
