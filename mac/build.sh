#!/bin/sh
# Build mac/build/Ultron.app with Command Line Tools only (no Xcode).
set -e
cd "$(dirname "$0")"
REPO="$(cd .. && pwd)"
swift build -c release
mkdir -p build
swiftc -O tools/brightness.swift -o build/ultron-brightness  # used by the backend's quick actions
APP=build/Ultron.app
rm -rf "$APP"
mkdir -p "$APP/Contents/MacOS"
cp "$(swift build -c release --show-bin-path)/Ultron" "$APP/Contents/MacOS/Ultron"
cat > "$APP/Contents/Info.plist" <<PLIST
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>CFBundleIdentifier</key><string>dev.ultron.app</string>
  <key>CFBundleName</key><string>Ultron</string>
  <key>CFBundleDisplayName</key><string>Ultron</string>
  <key>CFBundleExecutable</key><string>Ultron</string>
  <key>CFBundlePackageType</key><string>APPL</string>
  <key>CFBundleShortVersionString</key><string>0.6.0</string>
  <key>CFBundleVersion</key><string>1</string>
  <key>LSMinimumSystemVersion</key><string>26.0</string>
  <key>LSUIElement</key><true/>
  <key>NSPrincipalClass</key><string>NSApplication</string>
  <key>NSMicrophoneUsageDescription</key><string>Ultron listens to your voice when the mic is on.</string>
  <key>UltronRepoPath</key><string>$REPO</string>
</dict>
</plist>
PLIST
plutil -lint "$APP/Contents/Info.plist"
codesign -s - --force "$APP"
echo "$PWD/$APP"
