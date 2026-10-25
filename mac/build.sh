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
  <key>NSLocationUsageDescription</key><string>Ultron uses your city for weather and local questions.</string>
  <key>NSLocationWhenInUseUsageDescription</key><string>Ultron uses your city for weather and local questions.</string>
  <key>UltronRepoPath</key><string>$REPO</string>
</dict>
</plist>
PLIST
plutil -lint "$APP/Contents/Info.plist"
# Sign with the local identity when it exists, so macOS keeps the mic permission across rebuilds (an ad-hoc
# signature changes every build, and macOS treats each build as a new app). Create it once: see README in mac/.
ID="Ultron Local Signing"
if security find-identity -p codesigning | grep -q "\"$ID\""; then
  codesign -s "$ID" --force "$APP"
else
  echo "warning: no '$ID' identity, signing ad-hoc (macOS will ask for the mic again)"
  codesign -s - --force "$APP"
fi
echo "$PWD/$APP"
