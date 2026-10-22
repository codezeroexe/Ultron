# Ultron for Mac

Menu-bar app: a floating glass orb over the Ultron page, plus owner of the backend.

Build (Command Line Tools only): `./build.sh`, then `open build/Ultron.app`.
The repo path is baked in at build time (Info.plist `UltronRepoPath`); override with
`defaults write dev.ultron.app repoPath /path/to/Ultron`.
Rebuild only when Swift changes. UI (reload) and Python (restart) changes need no rebuild.
Builds are signed with a local self-signed identity, "Ultron Local Signing", so macOS keeps the microphone
permission across rebuilds. Without it, build.sh falls back to an ad-hoc signature and macOS asks again each time.
Create it once (10 years, login keychain; the first build asks to use the key: Always Allow):

```bash
printf '[req]\ndistinguished_name=dn\nprompt=no\nx509_extensions=ext\n[dn]\nCN=Ultron Local Signing\n[ext]\nbasicConstraints=critical,CA:false\nkeyUsage=critical,digitalSignature\nextendedKeyUsage=critical,codeSigning\n' > /tmp/u.cfg
openssl req -x509 -newkey rsa:2048 -nodes -keyout /tmp/u.key -out /tmp/u.pem -days 3650 -config /tmp/u.cfg
openssl pkcs12 -export -inkey /tmp/u.key -in /tmp/u.pem -name "Ultron Local Signing" -out /tmp/u.p12 -passout pass:x
security import /tmp/u.p12 -k ~/Library/Keychains/login.keychain-db -P x -T /usr/bin/codesign && rm /tmp/u.key /tmp/u.p12
# Trust it for code signing only (asks for your password). Without this, macOS still asks for the mic after
# every rebuild: it remembers permissions per build for apps signed by an untrusted certificate.
security add-trusted-cert -r trustRoot -p codeSign -k ~/Library/Keychains/login.keychain-db /tmp/u.pem
```

Launch starts `talker/run.sh` (or attaches if localhost:7860 already answers; an attached backend is never stopped).
Log: `~/Library/Logs/Ultron/backend.log`. Quit stops the backend.

- **Option+Space**: summons Ultron (orb appears, mic on); a tap while it is up dismisses it. Hold for push-to-talk:
  the mic turns off on release and the orb leaves after the reply.
- **Option+Shift+Space**: full view and back.
- **Mute**: mic off.
- **Show presence / Hide**: show or hide the orb. Click the orb to expand, Esc to shrink. The orb is pinned to a
  corner (bottom right, or top right with "Orb at top").
- **Restart Ultron**: restart the backend (reload the page when attached).
- **Start / Stop Ultron**: manage the backend (disabled when attached).
- **Open log**, **Start at login**, **Quit**.

Icon: hollow ring idle, filled listening, the number of units out inside the ring, blue dot awaiting approval, slashed stopped.
