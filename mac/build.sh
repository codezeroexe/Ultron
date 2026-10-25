#!/bin/sh
# Build mac/build/Ultron.app with Command Line Tools only (no Xcode).
set -e
cd "$(dirname "$0")"
REPO="$(cd .. && pwd)"
swift build -c release
mkdir -p build
swiftc -O tools/brightness.swift -o build/ultron-brightness  # used by the backend's quick actions
swiftc -O tools/ultronctl.swift -o build/ultronctl  # device control and local data (0.8-0.8.2); run by the backend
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
  <key>NSCalendarsFullAccessUsageDescription</key><string>Ultron reads your calendar to answer questions like "what's my next meeting".</string>
  <key>NSRemindersFullAccessUsageDescription</key><string>Ultron reads and adds reminders when you ask.</string>
  <key>NSContactsUsageDescription</key><string>Ultron looks up a contact's number or email when you ask.</string>
  <key>NSAppleEventsUsageDescription</key><string>Ultron reads Mail and Notes, sends the messages you approve, and controls apps when you ask.</string>
  <key>NSBluetoothAlwaysUsageDescription</key><string>Ultron turns Bluetooth on and off when you ask.</string>
  <!-- 0.17 apps: right-click Services on selected text, and ultron:// links (mac/Sources/Ultron/Apps.swift) -->
  <key>NSServices</key>
  <array>
    <dict>
      <key>NSMenuItem</key><dict><key>default</key><string>Ask Ultron About This</string></dict>
      <key>NSMessage</key><string>askAboutThis</string>
      <key>NSPortName</key><string>Ultron</string>
      <key>NSSendTypes</key><array><string>NSStringPboardType</string><string>public.utf8-plain-text</string></array>
      <key>NSRequiredContext</key><dict/>
    </dict>
    <dict>
      <key>NSMenuItem</key><dict><key>default</key><string>Remind Me About This</string></dict>
      <key>NSMessage</key><string>remindAboutThis</string>
      <key>NSPortName</key><string>Ultron</string>
      <key>NSSendTypes</key><array><string>NSStringPboardType</string><string>public.utf8-plain-text</string></array>
      <key>NSRequiredContext</key><dict/>
    </dict>
  </array>
  <key>CFBundleURLTypes</key>
  <array>
    <dict>
      <key>CFBundleURLName</key><string>dev.ultron.app.link</string>
      <key>CFBundleURLSchemes</key><array><string>ultron</string></array>
    </dict>
  </array>
  <!-- end of 0.17 apps -->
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
# 0.17: tell macOS about the Services and the ultron:// scheme now, not at the next login.
/System/Library/Frameworks/CoreServices.framework/Frameworks/LaunchServices.framework/Support/lsregister -f "$APP" 2>/dev/null || true
/System/Library/CoreServices/pbs -update 2>/dev/null || true
echo "$PWD/$APP"
