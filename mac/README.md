# Ultron for Mac

Menu-bar app: a floating glass orb over the Ultron page, plus owner of the backend.

Build (Command Line Tools only): `./build.sh`, then `open build/Ultron.app`.
The repo path is baked in at build time (Info.plist `UltronRepoPath`); override with
`defaults write dev.ultron.app repoPath /path/to/Ultron`.
Rebuild only when Swift changes. UI (reload) and Python (restart) changes need no rebuild.
macOS asks for the microphone again after every rebuild (ad-hoc signature).

Launch starts `talker/run.sh` (or attaches if localhost:7860 already answers; an attached backend is never stopped).
Log: `~/Library/Logs/Ultron/backend.log`. Quit stops the backend.

- **Option+Space**: tap toggles the mic, hold = mic only while held.
- **Talk**: toggle the mic. **Mute**: mic off.
- **Show presence / Hide**: show or hide the orb. Click the orb to expand, Esc to shrink; drag to move.
- **Restart Ultron**: restart the backend (reload the page when attached).
- **Start / Stop Ultron**: manage the backend (disabled when attached).
- **Open log**, **Start at login**, **Quit**.

Icon: hollow ring idle, filled listening, amber dot task running, blue dot awaiting approval, slashed stopped.
