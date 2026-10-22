// swift-tools-version:6.2
import PackageDescription

let package = Package(
    name: "Ultron",
    platforms: [.macOS("26.0")],
    targets: [
        .executableTarget(
            name: "Ultron",
            swiftSettings: [.swiftLanguageMode(.v5)],
            linkerSettings: [
                .linkedFramework("AppKit"), .linkedFramework("WebKit"), .linkedFramework("Carbon"),
                .linkedFramework("UserNotifications"), .linkedFramework("ServiceManagement"),
            ]
        )
    ]
)
