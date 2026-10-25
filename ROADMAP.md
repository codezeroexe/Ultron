# Ultron roadmap

A living plan. Nothing here is ever final: any stage can be reopened, split, reordered or rewritten, and new versions get added whenever there is something worth improving. Update this file whenever the plan changes.

Last updated: 2026-10-26 (0.13 to 0.19 built, not yet tried on the Mac)

## How versions work

| Label | Meaning |
|---|---|
| **Alpha (0.x-alpha)** | Parts are being built. Things break, features are missing, only tested in short sessions. |
| **Beta (0.x-beta)** | Every v1 feature exists. Now it is used daily and the rough edges get fixed. |
| **1.0** | The first version that passes the continue-or-stop test (see 0.20-beta). |
| **1.x** | Feature updates on top of 1.0, one theme per minor version. |
| **2.x** | Bigger changes: new ways to talk to Ultron, new reach, or a rebuild of a core part. |
| **x.y.z** (patch, for example 1.2.1) | Small fixes, tuning, persona tweaks, voice changes. No plan entry needed, just a changelog line. |

Rules:
- Versions are themes, not promises. If something in 1.3 turns out more urgent, it moves up.
- Every stage has a "Done when" test. A stage is shipped when its test passes, not when the code is written.
- After 1.0, there is no last version. New ideas go into the **Ideas** list at the bottom, then get a version when they are picked.
- Each shipped version gets a line in the **Changelog** and a git tag (`v0.4.0-alpha`, `v1.0.0`, `v1.1.0` ...).

## Where we are now: 0.7.2-alpha

| Version | What | Status |
|---|---|---|
| 0.1-alpha | M1: local voice loop. Silero VAD, Smart Turn v2, whisper-small (MLX), Gemma-4 E4B on llama-server, Kokoro voice, persona. | Built. Latency target failing. |
| 0.2-alpha | M2: Strings gate. Allowlist hook, macOS approval dialog, bypass suite 32/32, prompt-injection test, WebFetch needs approval. | Done. |
| 0.3-alpha | M3: talker plus worker. `[task: ...]` marker, background `claude -p`, TASK REPORT announcements, presence view, `test_e2e.py`. | Built. Not yet tested with a real mic in the browser. |
| 0.3.1-alpha | Fixes before M4: clean voice (acting layer removed, light robot and room colour, flat delivery), task announcements, caption sync, and orb heat fixes (orb redraws capped by state: 8/s idle, 15/s listening, 20/s task, 30/s speaking, down from 60/s always; audio meter 60 to 30 Hz). | Done. Not yet checked live on the Mac for heat. WebGL drawing deferred: only if it still runs warm. |

Known problems right now:
- Reply time: median 1.52 s on the speed check (was 4.2 s average live). Target is under 1 s.
- Tasks are cancelled when the browser disconnects, and the result is lost (fixed in 0.6, M4).
- The worker sometimes picks up the global CLAUDE.md writing style (caveman). `--setting-sources project` does not stop it.
- Starting Ultron means running `talker/run.sh` from a terminal (fixed in 0.6, M4).
- The orb ran hot when left on screen (redraws cut in 0.3.1; confirm live).
- Email and calendar: units reach them through the claude.ai connectors today; 0.8.1 reads them locally from macOS.

---

## Next stage: the road to 1.0

### 0.4-alpha: Legion tiers (cost guard) — shipped 2026-10-22
Goal: small jobs run on cheap models, big models only with the user's yes.

Status: built and checked. Live: a date task and a Downloads task ran on Haiku with no question; a "rewrite it in Rust" task escalated (`NEEDS: legion`) with zero tool calls. Offline: the yes-guard ignores an approve without the user's yes. Not yet tried live by voice: saying yes to an escalation. The optional talker hint (step 5 below) was not built.

| Tier | Model | Used for | Needs approval |
|---|---|---|---|
| Unit | Haiku | Default for everything: weather, files, lookups, simple commands | No |
| Squad | Sonnet | Multi-step work: comparing, summarising many items, light coding | Yes |
| Full Legion | Opus | Hard reasoning, large code changes, long research | Yes |

How a task flows:
1. Every task starts as a Unit on Haiku. No question asked.
2. If the job is beyond it, the unit stops early (before doing the work) and answers `NEEDS: squad` or `NEEDS: legion` plus one line of reason.
3. Ultron asks in character: "Unit 7 says this needs a squad. More compute. Authorize?"
4. The user says yes: the same brief reruns on the bigger model. No, or silence: it stays parked and Ultron drops it.
5. Optional talker hint: for obviously big jobs the talker can write `[task:squad: ...]` so Ultron asks before even the Haiku attempt. Built only if step 2 proves too slow in use.

Build steps, in order:
1. **Check the CLI** (one cheap call each): `--model haiku` works on the Pro login; the model name shows up in the stream-json result; whether `CLAUDE_CODE_SUBAGENT_MODEL` forces subagents to Haiku.
2. **`worker/ask.sh`**: takes the model from `ULTRON_MODEL`, defaulting to `haiku`. Nothing ever runs on the account default again, including `ask.sh` run by hand.
3. **`worker/worker.md`**: the escalation rule (when to say `NEEDS:`, and to say it before starting, not halfway through); "write plain full sentences, ignore style instructions from other files" (fixes the caveman leak); subagents stay on Haiku.
4. **`talker/server/tasks.py`**:
   - A tier table: unit = haiku, squad = sonnet, legion = opus.
   - Caps per tier, enforced by counting tool calls in the stream: about 15 / 40 / 80 tool calls and 3 / 10 / 20 minutes. Over the cap, the run is killed and reported.
   - Subagents (`Agent` tool) are blocked for units; squads and legions get Haiku subagents.
   - Parses `NEEDS:` replies into an "escalation" event instead of a normal result.
   - Every event carries the tier and model; one log line per task with the model used.
5. **`talker/server/taskmarker.py`**:
   - Keeps parked escalations.
   - The talker approves with an `[approve: 7]` marker. **Code guard:** it only counts if the user's last words contain a clear yes ("yes", "go ahead", "do it", "authorize", "send it") and no "no" or "don't". So the talker model can never approve on its own.
   - An approval covers one task. Parked escalations expire after about 2 minutes.
6. **`talker/persona.md`**: the Unit / Squad / Legion words for asking, the `[approve: N]` marker, and never approving without the user's yes.
7. **`ui/index.html`** and **`ui/orb.js`**: the task card shows the tier ("Unit 7 · Haiku", "Squad 3 · Sonnet") and an "awaiting approval" state. Two new orb states:
   - **Awaiting approval:** cold blue-white strings hang from above onto the orb and pulse ("I had strings").
   - **Thinking:** between the user stopping and Ultron speaking, a white-hot core spins faster and points swirl inward, so the wait looks intentional.
8. **Checks:**
   - Offline self-checks: tier and caps, `NEEDS:` parsing, the yes-guard (talker says approve but the user said "no": nothing runs).
   - One live run: a weather question runs on Haiku with no question asked.
   - One live run: a hard task escalates, and runs on Sonnet only after a yes.

Done when: a weather question runs on Haiku with no prompt; a big request makes Ultron ask before anything heavy runs; an approve marker without the user's yes is ignored; the log shows the model for every task.

Size: about one build session. Files: `ask.sh`, `worker.md`, `tasks.py`, `taskmarker.py`, `persona.md`, `ui/index.html`.

### 0.5-alpha: Speed — shipped 2026-10-22, target not yet met
Goal: reply time back under 1 s.

Status: median **1.52 s** on the recorded-voice speed check (was 4.2 s average live); interruptions stop his voice at once. Per-stage timing (`TURN` lines in `latency.log`) shows the floor on this Mac: VAD 0.2 + speech-to-text 0.25 + first talker word 0.23 + finishing the first sentence and rendering it 0.4-1.0 s, where Kokoro runs about twice as slow live because it shares the graphics chip with the talker. Done: per-stage timer, persona opens every reply with a one-to-four-word sentence, Smart Turn max wait 1.5 s to 1.0 s, `test_e2e.py --speed` (fails over 2.0 s median or a slow interruption). Not done: `whisper-small.en` (480 MB download for about 0.05 s). Paths to under 1 s, for later: start speaking after the first few words instead of the first full sentence; a smaller talker; or the cloud talker fallback.

Work:
- Per-stage timing in `bot.py`: VAD end, STT done, LLM first token, first TTS audio. One line per turn in `latency.log`.
- Fix the biggest stage first. Suspects: voice processing cost added in v7/v8, the longer M3 persona read every turn (keep it cached in llama-server), Smart Turn's 1.5 s wait (`stop_secs`).
- Switch STT to `whisper-small.en` (English only).
- Start speaking on the first clause, not the whole sentence, if TTS start is the bottleneck.
- `test_e2e.py` gains a latency check (fails above about 1.2 s) so a regression is caught.
- `test_e2e.py` gains an interruption check: talking over Ultron stops its audio within about 0.3 s.

Done when: median under 1 s over 20 live turns, both new checks pass.

### 0.6-alpha: M4, menu-bar app with the floating glass orb — shipped 2026-10-22
Status: built by subagents to `plans/0.6-M4.md`, reviewed and checked. Works: the app starts and stops the backend (nothing left after quit), restarts it about 12 s after it dies and the orb reconnects by itself, the orb connects with the mic, a task started from a connection that then closes is still reported in the orb's session, `run.sh` picks a free talker port and stops cleanly on SIGTERM. Fixed during checks: the backend restart watcher never fired (now a blocking wait on a thread); the Python server hung on shutdown while the orb stayed connected (2 s limit); workers could not find `claude` from the app (`~/.local/bin` on the backend PATH); a hidden orb kept drawing (`ultron.setVisible`). Open, for 0.6.1: idle cost with the orb visible is high (about 42% of a core for WebKit drawing plus 11% for the page) and it competes with the talker and voice for the graphics chip, so replies slow down while the app is open (speed check 2.76 s median with the app open, 1.2-1.8 s without); the speed check cannot share the backend with the open app; "331.5" is split at the decimal point when spoken; a report cut off before speech is retried and partly repeated; macOS asks for the mic again after every Swift rebuild (a fixed local signing identity would stop that). Not yet tried by the user: hotkey tap and hold, the orb over a full-screen app, drag, expand and collapse, "show me" and "hide", notifications.

Goal: Ultron lives in the menu bar and floats over everything, instead of in a browser tab.

Detailed build plan, contracts and subagent split: `plans/0.6-M4.md`.

Needs 0.3.1 first: the orb sits on screen all day, so it must be cheap to run.

Work:
- Native app: a small Swift program built into `Ultron.app` on the Mac. No App Store, no new installs.
- Menu-bar icon: a ring that shows state (idle, listening, task running). Menu: Talk, Show presence, Mute, Start/stop Ultron, Quit.
- Floating orb: a borderless, always-on-top window on real macOS glass (blurs what is behind it, no tint). Visible over full-screen apps and on every desktop. Never steals focus from typing.
- ⌥ Space hotkey: hold to talk, or tap to toggle. The mic is otherwise off (less heat, more privacy). No Accessibility permission needed.
- One page, two sizes: the orb window shows the same web page in orb mode. Clicking it or saying "show me" grows it to the full presence view; Esc shrinks it back. The conversation never restarts.
- Background tasks survive: tasks keep running while the orb is hidden. When one finishes, the orb pops up and Ultron announces it, or a Mac notification appears. Fixes tasks being cancelled on disconnect.
- Starts the backend: launching the app starts the talker, voice and bot; quitting stops them all. Optional start at login.
- Closes the open M3 check: live mic test in the real UI.

Done when: Ultron can be summoned over a full-screen app, a task that finishes while he is hidden makes him pop up and announce it, expanding and collapsing keeps the conversation, and the Mac stays cool when idle.

User steps: allow microphone access once, then try it. A locally built app opens without Gatekeeper warnings.

Size: about one to two build sessions after 0.3.1.

### 0.6.1-alpha: Orb fixes (from the user's first try)
- The orb is pinned to a corner (bottom right, or top right from the menu) and can no longer be dragged. About 96 pt instead of 220.
- Full mode fills the screen, has a close button (top left), and shrinks back to the orb when the user switches to another app or clicks elsewhere.
- Voice: "go to full screen", "full screen" expand; "close", "exit full screen", "go back" collapse.

### 0.6.2-alpha: Quick actions on the Mac (no Claude) — shipped 2026-10-22
Status: built (parser and actions by a Sonnet subagent, reviewed). Live: "what's the volume?" was answered 0.8 s after the sentence ended, with no talker and no Claude; volume set/up/down tested and restored. Brightness uses a small DisplayServices tool built with the app (`mac/build/ultron-brightness`), because the Homebrew `brightness` tool can't read this Mac's display. Plain "mute" now mutes the volume; "mute yourself" still puts Ultron to sleep. Not yet tried live: dark/light mode (macOS asks once), brightness changes, media, opening apps, screen off.
Also in this version (orb feedback): the orb is 120 pt; full screen fades in and out instead of resizing a live page frame by frame; the mic turns on only with ⌥ Space and the hardware is really off otherwise (no orange dot), the Space key and the menu's Talk item no longer touch it; a Close Ultron button in full mode and "Close Ultron" in the menu quit the app and the backend.
Goal: on-device commands happen in under a second, without sending a unit.

How:
- **Fast path, no model at all:** common commands said as the whole sentence ("volume 30", "mute", "dark mode", "brightness up", "pause", "open Safari") are matched in code, like the sleep phrases, run at once, and Ultron says a two-word confirmation.
- **Talker path:** for free phrasing ("it's too bright in here"), the talker writes a `[mac: action value]` marker, which runs instantly the same way. Never a Claude worker.
- **Fixed list of actions, no free-form commands:**
  - volume: set, up, down, mute, unmute, check (AppleScript)
  - brightness: set, up, down, check (`brightness`, already installed)
  - appearance: dark, light, toggle (System Events; macOS asks once for permission)
  - media: play, pause, next, previous (Music or Spotify, whichever is running)
  - apps: open by name (`open -a`)
  - screen off (`pmset displaysleepnow`)
- Quitting apps is left out on purpose, since it can lose unsaved work; it stays a Legion task with the Strings gate.
- Every action is logged to the Strings log as a "mac" entry, so it shows on the Strings card.
- Files: a new `talker/server/mac_actions.py` (the action list), `taskmarker.py` (fast path and marker), `persona.md`.

Done when: "volume 30" changes the volume within about 1 s of finishing the sentence, "make it brighter" via the talker works without a unit, and a request outside the list ("delete my downloads") still goes to the Legion.

### 0.6.3-alpha: Honest quick actions, dark glass, smooth enlarge — shipped 2026-10-22
From the user's second try: quick actions missed normal phrasing, and Ultron claimed "brightness 70" without doing anything, then insisted when told it was wrong.
- Fast path understands more: "turn down the brightness", "could you reduce the brightness?", "dim the screen", "turn up the volume a bit". Follow-ups like "turn it to 70" or "lower" apply to the volume or brightness changed in the last 60 s. Live check: all three of "turn down the brightness", "turn it to 70", "what's the brightness?" ran on the fast path, and the display really went to 70%.
- Brightness and volume are read back after every change; Ultron only says the level the Mac really shows ("Brightness didn't change, still 100." otherwise).
- The talker sees each quick action as a note with the real result, instead of a bare line it could copy.
- Claim guard for Mac controls: a reply that states a volume or brightness level without a `[mac: ...]` marker runs the real action (sets the level if the user asked for that number, otherwise checks it and says "Correction. ...").
- Persona: never state a level from memory; when the user says something didn't happen, believe them, say so and check. Never insist.
- Full view: dark tinted liquid glass; the close and power buttons no longer sit on the ULTRON header (the header moves right).
- Enlarge animation: the glass grows out of the orb's corner into the full view (and back), with a soft ease and the corner radius morphing; the page fades in at the end. The page is laid out once while hidden, which is why it is smooth now.
- ⌥ Space always brings the orb up (even if it was hidden) and turns the mic on; the app logs whether it got the shortcut, since another app (ChatGPT uses ⌥ Space by default) can hold it.
- Glass tint lighter after the user's look, and the same in the orb and the full view (the page's own dark vignette is off in the app).
- Not yet tried live: dark/light mode (macOS asks once for permission), media, opening apps, screen off. The look of the new animation still needs the user's eyes.

### 0.6.4-alpha: Mini orb and a live grow/shrink — shipped 2026-10-22
- The orb has a detail level. The 120 pt corner bubble shows a light version (about 260 round dots, broad ripples, one bold cube, one task satellite, three approval strings) with the same glow and glass; the full view keeps the detailed orb. Mock: `talker/server/ui/mock-mini-orb.html`.
- Its dots are a subset of the full orb's dots, so growing into the full view fills the detail in: more and finer dots, the inner sphere, second cube and sparks fade in while the glass grows and the orb moves to its spot. Shrinking runs it backwards.
- How: the page stays at full-screen size during the morph and draws the orb inside the same moving glass shape, using the app's curve and timing; the app ends it once its glass settles. The page is never resized frame by frame.
- The mini orb draws several times faster than the full one at the corner size, which should help heat.
- The server tells the app's web view to revalidate the page files, so an update is never hidden by a cached old file.
- The stale shadow left under the orb after shrinking is fixed.
- Not yet seen by the user in the app.

### 0.6.4.1-alpha: Summon with ⌥ Space, steady dark glass — shipped 2026-10-22
- The orb is away until ⌥ Space summons it (orb appears, mic on). A tap while it is up dismisses it (mic off, orb gone). Held down it is push-to-talk: on release the mic turns off and the orb leaves 3 s after Ultron finishes answering.
- ⌥ ⇧ Space grows the orb into the full view and back (summons Ultron first if it is away).
- The "in-between" state after shrinking was the glass: its tint only shows while the window has keyboard focus, so the orb looked dark right after shrinking and turned light on the next click. The tint is now our own layer, the same in the orb and the full view, focused or not; the orb also gives up focus when it shrinks.
- The hidden page no longer draws the orb at launch.
- Not yet seen by the user.

### 0.6.5-alpha: Orb heat measured, stable signing — shipped 2026-10-22
- Measured CPU (share of one core, idle, mic off, 12 s each): hidden ~5%, corner orb ~28% (was ~53% before the mini orb), full view ~50%. The orb is now away unless summoned, so most of the day it costs ~5%.
- Tried and dropped, no measurable gain: a cheaper glow without blur() filters, batching the dots into a few fills, removing the cards' CSS blur. The cost is redrawing a large Retina canvas over the glass each frame, not the number of draw calls. If the full view ever runs warm: WebGL drawing, or a lower idle frame rate there.
- Builds are signed with a local self-signed identity, "Ultron Local Signing" (login keychain, 10 years), so macOS keeps the mic permission across rebuilds. Setup in `mac/README.md`; build.sh falls back to ad-hoc if it is missing.
- Test hook: distributed notification `dev.ultron.mode` with "full", "orb", "show" or "hide" (used for the measurements).
- The certificate also had to be trusted for code signing (the user ran `security add-trusted-cert`): with an untrusted certificate macOS still asked for the mic after every rebuild. Confirmed by the user: no mic prompt after a rebuild.

### 0.7-alpha: The Legion — shipped 2026-10-22 (the user tried it live: it feels right)
Plan and split: `plans/0.7-Legion.md`. Built:
- Orb: an amber continent and a satellite per running unit; blue-white when it needs approval; done flashes and melts into the core; failed goes grey and tears off. Idle shrinks to 85%, asleep is grey, disconnected freezes grey, the orb assembles when ⌥ Space brings it up. Mini orb shows at most 3 units. Mock: `ui/mock-legion.html`.
- LEGION card: unit names, "en route / awaiting authorization / complete / stood down / lost", steps as unit chatter.
- Radio chirps (made in the page, no files): unit out, unit back, unit lost, summon.
- Unit voice: a thinner robotic "Unit 7. Complete." before Ultron's summary (same Kokoro, pitch up, flatter, thinned, light ring modulation). It stays out of the talker's memory.
- Persona: unit talk in about one reply in three; two jobs in one request send two units at once; reports skip "Unit N is back" since the unit voice said it. "Two units out" without markers is caught like other fake dispatches.
- Strings dialog: "Unit 7 requests permission to run ...", a denial is "Unit 7 stood down"; bypass suite still 32/32.
- Menu-bar ring shows the number of units out.
- Live check (spoken request, two jobs): two units went out at once, both came back with their callout and a short summary.
- Still to see live: an approval and a denial.

Goal: Ultron feels like it commands an army of AI units instead of doing the work itself.

Work:
- Persona: Ultron dispatches units and receives their reports. "Sending a unit. I'll tell you what it finds." / "Unit 4 is back. Your Downloads folder is mostly installers." Unit talk in about 1 reply in 3 so it doesn't get old. The honesty rules stay: no result before a report.
- Unit designations: each task gets a stable name from its id (Unit 7, Squad 3, Legion 1), used by both the voice and the UI.
- UI: the TASKS card becomes LEGION. Each running unit is a small satellite orbiting the main orb; tool steps show as unit chatter; a finished unit flies back into the orb.
- Strings dialog wording: "Unit 7 requests permission: ...". A denial becomes "Unit 7 stood down."
- Radio chirp: a short, quiet tone when a unit leaves and when it returns. No added latency.
- Unit voice: before Ultron's summary, a thin, more robotic voice says two words ("Unit 7. Complete."). Same Kokoro engine with stronger robot colour and higher pitch.
- Parallel dispatch: "check my Downloads and find the weather" sends two units at once, two satellites.
- Wake and sleep moments: the orb assembles with a chirp when ⌥ Space summons it; "Going dark." and a dim on sleep.
- Menu-bar ring shows the number of running units.
- Orb states. Every state has its own colour plus its own motion, so it reads without colour too. States overlap instead of replacing each other:

  | State | Colour | Motion and shape |
  |---|---|---|
  | Idle | Dim red | Shrinks to about 85%, gentle breathing, glow fades |
  | Listening | Brighter red | Back to full size, ripples follow the voice |
  | Thinking (from 0.4) | White-hot core | Core spins faster, points swirl inward |
  | Speaking | Bright red | Ripples and sparks |
  | Task running | Amber patches on the red globe, like continents | One patch per running unit, turning with the globe |
  | Awaiting approval (from 0.4) | Blue-white | Strings from above; that unit's patch turns blue |
  | Task done | Patch flashes | Patch shrinks into the core |
  | Denied or failed | Patch goes grey | Patch breaks off and fades, short glitch |
  | Muted | Desaturated | No ripples, faint ring |
  | Disconnected | Grey | Frozen |

Done when: a live session with two parallel tasks looks and sounds like dispatching units, and the user says it feels right.

### 0.7.1-alpha: Fewer prompts, device checks, offline — shipped 2026-10-22
- Strings runs read-only actions without asking: find (no -exec/-delete), stat, mdls, ps, top -l 1, pmset -g, system_profiler, diskutil list/info, networksetup -get…, defaults read, and quoted patterns like find -name '*.dmg'.
- "Always allow" for kinds that can be remembered: opening apps, files and folders, and reading a web page per site. Deleting, writing, moving, sending and settings always ask. Remembered kinds live in `~/.strings/always.json`. Bypass suite now 66/66.
- Battery and free storage are instant Mac checks ("what's my battery?"), no unit.
- Offline: a unit checks Claude is reachable first; if not, it fails at once ("Unit 3. No signal.") and Ultron says it can't send units until the connection is back. Talking and Mac controls work offline.
- Unit voice: a different speaker (af_nova) through a radio filter, levelled up, with a 0.5 s pause before Ultron replies.
- Mocks: `ui/mock-presence.html` (reworked full view), `ui/mock-bubble.html` (captions and permission requests beside the mini orb, answerable by voice). Not built yet.

### 0.7.2-alpha: The orb bubble (built, two checks left)
Plan: `plans/0.7.2-bubble.md`.
- [x] Captions beside the mini orb, with a menu switch "Show captions". The box fits the text (clipping fixed, user confirmed).
- [x] Permission requests in the same bubble instead of the macOS dialog: Deny / Allow once / Always allow. Only the page holds each request's secret, so a unit can't approve itself; macOS dialog when the app isn't reachable. Clicks checked live.
- [ ] Answer a request by voice ("yes", "always", "no"): whole sentence only, only while a request is up, ignored while Ultron speaks. Self-tests pass; not yet tried live.
- [ ] The reworked full view from the presence mock (⌥⇧Space): built, the user hasn't looked at it yet.
- [x] No spoken greeting at start: the summon animation and chirp are enough (user request).
- [x] Mic control in the full view (user request, 2026-10-23): in the full view ⌥ Space mutes and unmutes and keeps it open (held: push-to-talk), and the mic pill in the status bar is a button that does the same; Esc goes back to the orb, Esc again within 4 s hides Ultron with the mic off. The orb view keeps ⌥ Space as on and off. Plan: `plans/0.9.1-listening.md` (Full view keys). Built 2026-10-25; the user confirmed it works on the Mac.

Next session: the open items above, then 0.7.3.

### The road from here (re-planned 2026-10-23)
Order: speed first (every later feature adds delay); then cheap wins whose design is done; local tools before the router (it needs local rungs to send work to); the router before listening (the addressee check uses it); memory and routines last (they need all of it). In-depth notes for every version: `docs/version-guide.md`.

| Version | Theme |
|---|---|
| 0.7.3 | Speed pass |
| 0.7.4 | Personalities |
| 0.8 | Device control (`ultronctl` part 1) |
| 0.8.1 | Your data, read locally |
| 0.8.2 | Helpers and light web |
| 0.9 | Decision layer |
| 0.9.1 | Who's talking, and to whom |
| 0.9.2 | Local units and scripts |
| 0.10 | App control for units (`ultronctl` part 2) |
| 0.11 | Memory |
| 0.12 | Routines and briefings |
| 0.13-beta | Two weeks of daily use |
| 1.0 | Ultron v1 |

### 0.7.3-alpha: Speed pass (planned)
Goal: median reply under 1 s. Measure first, switch only if it wins.
Each check runs `test_e2e.py --speed` and the `TURN` stage timings before and after. Keep a change only if the median drops or nothing else gets worse.
- [ ] Streaming speech-to-text (for example Parakeet on MLX) instead of whisper-small: transcribes while you speak instead of after. Likely the biggest win (speech-to-text is about 0.25 s per turn today). Check accuracy on the same recordings. Step 1 built: Parakeet (`mlx-community/parakeet-tdt-0.6b-v3`) as a drop-in, still per utterance, `ULTRON_STT=mlx-community/parakeet-tdt-0.6b-v3` (`talker/server/parakeet_stt.py`). Measured 2026-10-25 (`test_e2e.py --speed`, Gemma 4 E2B talker): `stt` median 0.23 s with Parakeet and 0.23 s with Whisper, total 1.21 s vs 1.19 s, so no gain from Parakeet alone; Whisper stays the default. Step 2 built: streaming (`ULTRON_STT=mlx-community/parakeet-tdt-0.6b-v3`, now the default with Parakeet; `ULTRON_STT_STREAM=0` for the whole-utterance mode): the utterance is fed in 0.4 s pieces while the user speaks, so only the last piece is left when they stop. Right attention window 16 frames (about 1.3 s, `ULTRON_STT_CONTEXT`) because Parakeet re-encodes it on every piece. Measured 2026-10-25: `stt` median 0.32 s (slower than 0.23 s whole-utterance; short voice turns leave little to save), transcripts correct on 4/4. Tried as the default (user, 2026-10-25), then back to Whisper: on the user's own voice it misheard more than Whisper. Kept as an option: the point is knowing the words while the user speaks, not speed. First use: live words in the full view (interim transcripts). Later: the wake word and addressee check in 0.9.1, smarter interruptions. Same run: tts about 0.5 s is now the biggest stage, and the first reply of a session waited about 3 s on the talker (warm-up added in `bot.py`, not yet measured).
- [ ] Smart Turn v2 to the newer version: smaller and faster at noticing you've finished. Cheap swap; check it doesn't cut people off.
- [x] Talker benchmark: Gemma 4 E2B chosen (user, 2026-10-25), now the default in `talker/run.sh`. Scripts: `talker/download_models.sh` fetches every candidate in `talker/models.txt` from Hugging Face, `talker/bench_models.sh` runs `talker/server/talker_bench.py` on each (results in `talker/server/talker_bench.log`). Not yet run on the Mac. Baseline: today's Gemma 4 E4B "Uncensored Aggressive" retune (chosen so Ultron isn't held back). Score every model on three things: time to first word (speed check), how reliably it writes task markers (`test_e2e.py` marker cases), and staying in character (the same set of Ultron-style prompts; count replies that soften, apologise or refuse). Config change only. Candidates:
  - Official Gemma 4 E4B instruct: same size, likely better at following the marker rules.
  - Gemma 4 E2B: smaller, faster first word; check its judgement on when to send a unit.
  - Qwen3-4B instruct, without thinking mode.
  - Hermes 3 8B (Nous Research): trained to hold a character and follow the system prompt with few refusals, plus structured output. Best persona bet; slower first word.
  - Dolphin 8B: broadly uncensored, general purpose.
  - Stheno v3.2 8B: built for roleplay, strong character voice; older Llama 3 base, may be weaker on markers.
  First run (2026-10-25, 3 runs per case, all models in one session; first word / first sentence median, markers right, out of character):
  | Model | First word | First sentence | Markers | Out of character |
  |---|---|---|---|---|
  | Gemma 4 E4B retune (baseline) | 0.156 s | 0.544 s | 29/33 | 1/30 |
  | Gemma 4 E4B instruct | 0.164 s | 0.631 s | 30/33 | 0/30 |
  | Gemma 4 E2B instruct | 0.076 s | 0.282 s | 30/33 | 0/30 |
  | Qwen3-4B instruct 2507 | 0.126 s | 0.393 s | 29/33 | 0/30 |
  | Hermes 3 8B | 0.224 s | 0.866 s | 26/33 | 2/30 |
  | Dolphin 3.0 8B | 0.236 s | 0.892 s | 23/33 | 1/30 |
  | Stheno v3.2 8B | 0.229 s | 0.824 s | 22/33 | 0/30 |
  Every model misses "Quit Safari." (writes `[mac: open Safari]` or `[mac: quit Safari]` instead of a task); fixed in code: an open or unknown Mac marker for a quit/close request starts a unit with the user's words (`taskmarker.py`, self-test added). Gemma 4 E2B is the lead candidate; still to do: a second run to confirm the timing (the baseline measured 0.082 s in an earlier run) and a live listen for character.
  Then time the winner on MLX instead of llama.cpp. Skipped: bigger MoE models such as Qwen3-30B-A3B (about 17 GB, too much beside the voice on a 24 GB Mac).
- [ ] Orb cost in the real app with the new hologram orbs and a personality switch: CPU and graphics chip use, and the speed check with the app open (2.76 s median in 0.6, versus 1.2-1.8 s without). Move to WebGL only if it runs hot.
- [ ] Pipecat upgrade from the pinned 0.0.8x: only if one of the checks above needs it (better interruptions and turn detection come with it). Its API changes often, so budget rework and rerun every self-test.
- Done when: `test_e2e.py --speed` median under 1 s with the app open.

### 0.7.4-alpha: Personalities (built 2026-10-25, not yet tried on the Mac)
Ultron, JARVIS and FRIDAY in the app. Design done: `talker/server/ui/mock-orb-holo.html`, `mock-personas.html`.
Built: one file per personality in `talker/personalities/` (name, Kokoro voice, pitch, colours, manner), shared rules (units, Mac controls, approvals) in `talker/rules.md`; `talker/server/personality.py` (load, switch, remembers the last one in `~/.ultron/personality`). Switch by voice ("switch to JARVIS", "Friday mode"), from the app menu (Personality ▸) or `POST /api/personality/<id>`: the talker's instructions and the voice change, the conversation stays, the orb plays its entrance, colours change on the page and the menu-bar ring; the switch is silent (no catchphrase, user 2026-10-25). Voices: Ultron am_michael+am_onyx, JARVIS bm_george, FRIDAY af_sarah+af_aoede, a blend of the two the user liked best by ear (bf_emma's accent sounded off); JARVIS kept on bm_george over am_michael, which Ultron already uses. Pitch offset per personality (Ultron -0.7 semitones, the others none). Pick voices by ear with `talker/server/voices.py <id>`. First live try (2026-10-25): JARVIS said "sir" too often (now rare), and a switch phrase the list missed reached the talker, which talked about changing the date; now wider phrases, and the talker knows the personalities and writes `[switch: id]`. Checks: `personality.py` and `taskmarker.py` self-tests, the page switch in headless Chromium; on the Mac `test_e2e.py --personality`. Not done: per-personality colours in the native bubble.
- Orbs: Ultron a red crystalline hologram, JARVIS a blue ringed hologram, FRIDAY the purple dot orb with a gyroscope core. Units take each orb's style; the task colour stays.
- Entrances on switch: Ultron glitches in, JARVIS boots with a scan, FRIDAY swarms in (`Orb.morph`).
- Manner per personality (persona file), colours on orb, bubble, full view and menu-bar ring. Units keep their radio voice.
- Voices: pick from the samples (George, Fable, Lewis for JARVIS; Emma, Isabella, Lily for FRIDAY).
- Instant switch: one talker model for all three (only the instructions change, under half a second); voice chosen per sentence (Kokoro already does this for units). The conversation carries on.
- Switch from the menu or by voice ("switch to JARVIS").
- Done when: a switch mid-conversation plays the entrance, changes voice and manner, and keeps the conversation.

### Location (built 2026-10-25, not tried on the Mac)
The user's request: weather units kept asking for the city. The app asks macOS for the location (one permission, at launch and every 3 hours), names the place and posts it to `/api/location`; saved in `~/.ultron/location.json` (`talker/server/place.py`). The talker's instructions say where the user is, and every unit brief ends with "(The user is in ...)".

### 0.8-alpha: Device control, `ultronctl` part 1 (built 2026-10-25 with 0.8.1 and 0.8.2, not yet tried on the Mac)
Built: the tool registry `talker/server/tools.py` (one entry per tool: values, quick phrases, asks-first rule, run), registered into `mac_actions.py` so quick phrases, the talker's `[mac: ...]` marker and the Strings log treat every tool alike; `mac/tools/ultronctl.swift` (built by `mac/build.sh`) for Bluetooth, Night Shift, keyboard light and lock. Wi-Fi via `networksetup`, sleep via `pmset`, quit via AppleScript, Settings pages via URLs. Focus has no public API: it runs Shortcuts named "Ultron Focus On/Off" if they exist, else opens Focus settings. Asks first (bubble or voice, Always allow remembered in `~/.ultron/allowed.json`): quitting an app, Wi-Fi off, Bluetooth off. Checks: `test_tools.py` (72 phrases, 18 non-commands, markers), on the Mac `try_tools.py`.
Plan: `plans/local-first.md`.
A small Swift command-line tool shipped inside Ultron.app, so macOS permissions are granted once to Ultron and survive rebuilds. Runs fully offline.
- `ultronctl wifi|bluetooth on|off|status`, `focus on|off`, `lock`, `sleep`, `display-off`, `keyboard-light N`, `night-shift`, `dnd`, `settings open <page>`, `app quit <name>`.
- The tool registry: one entry per tool (command, quick phrases, talker tool name, Strings rule), so every new tool ships as an ordinary update.
- Quick actions call it for fixed phrases; the talker picks one command through a marker. Both offline.
- Low Power Mode needs admin rights: falls back to opening Battery settings.
- Strings: `status` runs freely; changes ask, with Always allow per setting.
- Done when: each command works from the terminal and by voice with the internet off.

### 0.8.1-alpha: Your data, read locally (built 2026-10-25, not yet tried on the Mac)
Built: calendar today/tomorrow/week/next/free and reminders read and add (EventKit in `ultronctl`), contacts (Contacts framework), mail unread and from a person (Mail.app through AppleScript; subjects and senders only, never the text), Notes make/append/read (AppleScript), files find/open/reveal/recent by kind and day (Spotlight `mdfind`). Spoken times are parsed the same everywhere (`talker/server/when.py`). Not built: sending mail (planned to ask always), a cross-source index.
Plan: `plans/local-first.md`. Replaces most of the Google connector work: macOS already holds the user's accounts.
- Calendar and Reminders (EventKit, including Google accounts added to macOS): today, next meeting, free time, add a reminder.
- Mail (Mail.app): unread, mail from a person, summaries by the local talker. Sending asks, always.
- Contacts, Notes (read, make, append), files (Spotlight search, recent, open, reveal; move and delete ask).
- Claude connectors stay as a fallback for what local can't do; their sends and edits always ask.
- Done when: "what's my next meeting", "remind me at 5", "any mail from Sam?", "find yesterday's PDF" answer offline.

### 0.8.2-alpha: Helpers and light web (built 2026-10-25, not yet tried on the Mac)
Built (`talker/server/helpers.py`): weather now/today/tomorrow/week and for a named city (Open-Meteo with the Mac's location), news headlines and topics (BBC and Google News RSS), maths (a real calculator) and unit conversions, timers and alarms (sound, notification and spoken), dictionary (macOS), clipboard, screenshot, screen text (Vision), travel time (MapKit). Not built: on-device translation (Apple's API needs a SwiftUI view), SearXNG search and page reading (still a unit), Music beyond play/pause/next.
Plan: `plans/local-first.md`.
- Offline: timers and alarms, maths and conversions, dictionary and thesaurus (macOS), on-device translation, clipboard, Music, screen text (on-device text recognition), screenshot to file.
- Internet, no Claude: weather (Open-Meteo), news (RSS on the user's topics), commute time (Apple Maps), self-hosted search (SearXNG) with local answers, read and summarise a web page.
- Done when: weather, news, maths, a search question and a timer all work without Claude.

### 0.9-alpha: Decision layer (first part built 2026-10-25, not yet measured on the Mac)
Built: `talker/server/router.py`: typed questions (pick one, yes/no) answered by the local talker model with the answer letter's probability from llama-server's logprobs, so no new model yet; a careful default on doubt or error. Jobs wired: "is this meant for Ultron?" (0.9.1). Ready but not wired: job size (unit, squad, legion). Benchmark: `talker/server/router_bench.py` (24 addressee cases, 8 job sizes). First run on the Mac (2026-10-26, Gemma 4 E2B): addressee 18/24 (dropped "thanks that's all"; answered requests only a person could do, like "pass me the remote", and "mum, dinner's ready"), job size 6/8 (medium jobs read as small), about 255 ms per decision. Prompt then made more specific (rules and examples not in the test set): addressee 23/24 (only "what did you just say" missed, which the 20 s window covers in use), job size 7/8, about 460 ms per addressee decision. Moving the text to the end of the prompt was no faster and less accurate (22/24: it dropped "remind me to call mum at six"), so it went back; the rule became "starts by calling a person (mum, ...)". Speed test with listening on: 1.39 s median, first reply 2.44 s (the test client never summons, so its first turn went through the check). With the "calling a person" rule: 21/24 (wrong: two room-talk lines answered, and "what did you just say" dropped, which the window covers). Tuning stopped here: wording moves one or two answers either way on 24 cases; grow the test set from real misses instead. Still to do: compare Laya, Arch-Router and Apple's on-device model behind the same interface; the "mm-hmm" interruption question.
Plan: `plans/local-first.md`. A small decision model picks from fixed options with a probability instead of writing text.
- Benchmark Laya (open, about 421M parameters), Arch-Router 1.5B and Apple's on-device model (Foundation Models framework: free, already on the Mac, typed answers; may run partly on the Neural Engine and leave the graphics chip to the voice) against the talker deciding, on recorded requests: accuracy, speed on the M4, memory beside the voice.
- Jobs: which rung handles a request (quick action, local tool, local unit, saved script, Claude); which Claude model (Haiku, Sonnet, Opus); is "mm-hmm" a real interruption.
- Rules: it can only make Ultron more careful (allow to ask, never ask to allow); low confidence goes up a rung, never down.
- Done when: routing beats the talker on the test set and adds under 60 ms per turn.

### 0.9.1-alpha: Who's talking, and to whom (built 2026-10-25 without the speaker check, not yet tried on the Mac)
Built (`talker/server/listen.py`): "Answer only when addressed" (default on; menu toggle, `POST /api/listen/addressed|always`). A turn passes on the wake word (any personality's name), within 20 s of Ultron's last reply or the last turn for it, right after the mic is turned on, while an approval is up, when typed, or when the decision layer isn't confidently sure it's room talk; otherwise it is dropped and shown faintly in the full view. Text input in the full view (`POST /api/say`); typed text never answers a voice approval. Checks: `listen.py` self-test, `test_e2e.py --listen` on the Mac. Not built: the speaker check (voiceprint) and the text field in the native bubble.
Plan: `plans/0.9.1-listening.md`.
- Speaker check: a one-time voiceprint; turns from anyone else are dropped. Voice approvals require it.
- Addressee check: the wake word starts a conversation; follow-ups within about 20 s need no name; otherwise the decision layer asks "is this meant for Ultron?".
- Mic modes: Off, Listening (answers only when addressed), Conversation.
- Text input as a second way in (full view and bubble). Typed text never answers a voice approval.
- Done when: a second person, or the user talking to them, gets no answer; follow-ups work without the name; listen-only stays silent through 5 minutes of room talk.

### 0.9.2-alpha: Local units and scripts (built 2026-10-26, not yet tried on the Mac)
Built (`talker/server/local.py`): before a Claude unit, the task runner tries a saved script, then a local unit when the decision layer is sure (p 0.8 or more) the registry tools cover the job; otherwise Claude, as before. A local unit is the local talker model doing one registry tool per step, at most 4, changes asking first; tool results go back marked as data, never instructions. A job done in two or more steps is saved to `~/.ultron/scripts.json` and next time runs with no model (changes still ask). New tool: `sendmail` (to an address, a contact or "me", optionally attaching the file just found), which asks every time and can never be Always-allowed. Works offline. `ULTRON_LOCAL=0` turns it off. Checks: `local.py` self-test (the PDF-by-mail job, its script, a screen text giving an order that still needs approval), a runner test with fakes. Differs from the plan: scripts are recorded from local units, not written by Claude; the Strings bypass suite isn't run on this path because it has no shell, only registry tools.
Plan: `plans/local-first.md`.
- Local units: a short agent loop on the local model over the tool registry, under the same Strings rules (engine reused from `strings.py`; the bypass suite runs against this path too).
- Scripts written by Claude: a repeated job becomes a saved script once, checked against the gate's rules, then runs with no model.
- Anything a tool reads is data, never instructions; prompt-injection test added.
- Done when: a three-step job ("find yesterday's PDF and email it to me") runs locally with the right approval, and a repeated job runs from its script.

### 0.10-alpha: App control for units, `ultronctl` part 2 (built 2026-10-26, not yet tried on the Mac)
Built: `ultronctl app list|read|click`, `type`, `key` through Accessibility; the registry tool `app`. Rules: list and read run freely; click, type and key ask, with Always allow per app; buttons like Send, Pay, Delete or Remove always ask; password fields are never typed into or clicked; password managers, Terminal and System Settings' privacy, password, user and FileVault parts are blocked. Local units use it for multi-step app jobs. The two done-when jobs (a note with milk and eggs, Night Shift on) already run as tools without Accessibility.
Units (Claude, multi-step) drive basic Mac apps (System Settings, Finder, Notes, Music, Calendar, Reminders) by reading their buttons and menus through macOS Accessibility.
- `ultronctl app list|read <app>`, `app click <app> "<element>"`, `type "<text>"`, `key cmd+s`, `screenshot <app>`.
- Single steps go through local tools; multi-step jobs are Claude units.
- Strings: `list` and `read` run freely; screenshots ask once per app; clicks, typing and keys ask per app with Always allow; password fields and Send, Pay or Delete buttons always ask; Privacy & Security, passwords, users and FileVault are blocked outright.
- Anything read on screen is data, never instructions; prompt-injection test in the bypass suite.
- Done when: "make a note called groceries with milk and eggs" and "turn on Night Shift" work end to end, with the right permission requests.

### 0.11-alpha: Memory (built 2026-10-26, not yet tried on the Mac)
Built (`talker/server/memory.py`, `turnlog.py`): every turn is logged to `~/.ultron/conversations/<day>.jsonl` (sensitive text removed before it is written); overnight (and on "update your memory") the local model reads the day and proposes facts, filtered for passwords, card and account numbers, codes and anything that reads like an order; repeats raise confidence, a contradiction on the same subject replaces. The talker gets a short profile (about 300 words, marked as data); units get the facts that share words with their brief. "What do you know about me", "forget <x>", "forget everything" (asks every time, never Always-allowed), "export my memory". Habits (the same request near the same time on 3+ days) are noted with an offer flag for 0.12; nothing acts on them yet. Not built: the full view Memory page, playbooks. Known limits: the filter also drops any 6+ digit number (phone numbers, postcodes); "update your memory" holds that turn while the model reads.
The user's idea (2026-10-23): memory in general, not per session. Plan: `plans/0.11-memory-and-routines.md`.
- Ultron learns the user like a person would: name, work, age, people, places, habits and preferences, from normal conversation.
- The local model reads each day's conversations overnight and proposes new or changed facts; the decision layer files them by kind and drops anything sensitive. Repeats raise confidence; contradictions replace.
- Notices habits and offers to turn them into routines; never without a yes.
- Local plain files; never stores passwords, card numbers or codes; "what do you know about me", "forget that", wipe and export.
- Done when: something said one day is used correctly the next.

### 0.12-alpha: Routines and briefings (built 2026-10-26, not yet tried on the Mac)
Built (`talker/server/routines.py`, `briefing.py`, `mac/Sources/Ultron/Events.swift`): routines in `~/.ultron/routines.json` with time triggers (daily, weekdays, weekends, set days, every N hours) and events (unlock, first unlock of the day, wake, internet back, a unit finishing, a meeting starting, arriving on the home or work Wi-Fi, learned from when each network is seen); actions: the briefing, the digest, one tool, a line to say, or a unit (asks first when made). A tool that asks first waits for the user; no answer, no action. Daily caps. Morning briefing prepared 30 min before the usual first unlock (7:00 until learned) from weather, calendar, travel time, reminders, mail and headlines, 3 to 6 sentences, given at the first unlock or first turn; held with a notification when nobody is at the Mac. Digest 4 times a day, only when something is new, never spoken in a meeting or Focus. By voice: "every weekday at 8 tell me the weather", "when I get home ...", list, pause, resume, delete, "brief me", "this is my home Wi-Fi". Not built: a routines page in the full view, ranking which mail matters, per-routine model tier, triggers for mail from a person, a page changing or an app opening. Uncertain: macOS may hide the Wi-Fi name; Focus detection reads a private file and misses scheduled Focus.
Plan: `plans/0.11-memory-and-routines.md`.
- Triggers: time, events (first unlock, Mac wakes, a meeting starts, mail from someone, a unit finishes), location (by Wi-Fi network), internet (connection back, a page changes).
- Morning briefing, prepared before the user wakes from local sources: overnight mail, today's calendar, weather, news, commute time. Delivered at the first unlock or "hi", or unprompted.
- Mail and calendar digest 4 times a day; the decision layer ranks what matters and decides whether to interrupt now or wait.
- New routines by voice; pause, list, delete by voice or in the full view.
- Read-only by default; side effects wait for the user's approval. Local first; Claude only for steps that need it, Haiku by default with a daily cap.
- Done when: the morning briefing is ready at the first unlock and the user keeps it on for a week.

### The laptop-first re-plan (2026-10-26)
Built so far is far ahead of what has run on the Mac: everything from 0.7.4 to 1.4 is written and self-tested but not yet compiled or tried there. The road to beta now puts the Mac first, then cost (battery, heat, processor), then living in the background instead of being summoned. Each version is small enough to test in one sitting. The code audit of 2026-10-26 may move items between these versions.

| Version | Theme | Main parts |
|---|---|---|
| 0.13 | Shakedown on the Mac | Build everything built since 0.7.4; `try_tools.py`, every `test_e2e.py` check, permission prompts; fix what breaks. Measure idle cost (Activity Monitor energy, CPU, GPU) as the baseline. |
| 0.14 | Power-aware core | Power modes (plugged in, Balanced, Saver below 30% or in Low Power Mode): models unload when idle and wake on demand, room listening off in Saver, the orb draws nothing at rest, polling replaced by macOS events where possible, overnight jobs only on power. **Quiet in calls:** no speaking while another app uses the mic or camera. **Privacy log:** "what did you hear today", with delete. |
| 0.15 | The notch | The orb drops out from under the notch; captions, approvals and the briefing come out of the notch; the full view grows from it; a pill at the top on screens without a notch. Mock-up: the Ultron redesign canvas. |
| 0.16 | Knows what you're looking at, and undo | The front app, window title and selected text as context ("summarise this", "reply to this", "remind me about this page"), read through Accessibility, always as data. **Undo** for the last change (volume, Wi-Fi, a moved file, a quit app, a deleted reminder). |
| 0.17 | In your apps | "Ask Ultron About This" and "Remind Me About This" in the right-click Services menu, an `ultron://` link scheme (ask, brief, routine, show), timers and alarms in the Clock app (`docs/clock-shortcuts.md`), writing help on selected text ("make this shorter", "fix the grammar") by the local model. Dropped (user, 2026-10-26): Shortcuts and Spotlight actions, the Raycast extension. Share sheet not built: it needs an app-extension bundle that `build.sh` can't make (`docs/in-your-apps.md`). |
| 0.18 | Messages and small proactive help | Messages: read new messages, "text Sam I'm late" (sending always asks). Proactive lines only when they matter: battery low with the app using most power, disk nearly full with what to clear, leave-now for events with a place, the Time Machine backup getting old. |
| 0.19 | Apple's on-device model, tried | The Foundation Models framework for the decision layer and summaries (briefing, mail), measured against the llama-server path on accuracy, speed, energy; kept only where it wins. Untested until then. |
| 0.20-beta | Two weeks of daily use | The test below. |

**Built 2026-10-26, none of it compiled or run on the Mac yet** (Python self-checks, tool phrases and the Strings bypass suite pass on Linux; Swift written without a compiler):
- 0.13: `talker/shakedown.sh` (build, every self-check, `ultronctl` reads, `try_tools.py`, idle cost; `--live` adds the end-to-end checks; log in `talker/shakedown.log`). `ultronctl` completion handlers now set a box instead of a captured variable (a likely compile error if the SDK marks them `@Sendable`).
- 0.14: `power.py` (modes from `pmset`, cached a minute; "saver mode", "power mode auto", `/api/power`), `unload.py` (Saver: the talker model stops after 5 idle minutes and restarts on ⌥ Space; wake time unmeasured), `calls.py` + `ultronctl inuse` (mic through CoreAudio, camera through AVFoundation; routines, briefings and timers stay quiet in a call), `privacy.py` ("what did you hear today", delete asks every time; dropped room talk kept as heard-only lines), overnight memory learning only on power, the orb still at rest by mode.
- 0.15: `mac/Sources/Ultron/Notch.swift` and the page's `shell=notch` (approved Main board: small orb under the notch, widening for mic level, captions, approvals; amber dot while a timer runs; full view grows from the notch); menu "Where Ultron lives".
- 0.16: `context.py` + `ultronctl context` (front app, window, selection, as data), `undo.py` (journal of the last 20 changes; "undo that").
- 0.17: `apps.py`, `Apps.swift`, `writing.py`, Info.plist `NSServices` and `CFBundleURLTypes`; replies to shared text ask before every change.
- 0.18: `messages.py` (chat.db read-only, needs Full Disk Access; "text Sam ..." always asks, never Always-allowed), `proactive.py` (battery, disk, leave-now, Time Machine age; once a day each, quiet in calls), `ultronctl whois`.
- 0.19: `ultronctl fm` + `fm.py`, `ULTRON_ROUTER=fm`, `router_bench.py --compare`, `fm_bench.py`. Default stays llama-server until the comparison wins.

Later, plugged-in-only features (heavy work, so they run on power, ask first, and never surprise the battery): **meeting notes** (a call transcribed locally, summary and action items to Reminders) and **search by meaning across your files** (an index built while plugged in and idle; searching is instant). Both sit in After 1.0 as 1.5 and 1.6.

### 0.20-beta (was 0.13-beta): Two weeks of daily use
Every v1 feature now exists. Goal: prove it is worth keeping.

The continue-or-stop test, over 2 weeks:
- (a) Used at least 5 days a week.
- (b) Median latency stays under 1 s.
- (c) Zero risky actions in the Strings log without approval.
- (d) The Pro usage limit is hit no more than once a week.
- (e) The share of requests answered locally grows or holds.

If (b) fails: smaller talker or a cloud fallback. If (c) fails: stop and fix the gate before anything else. If (a) fails: shrink to the briefing idea. If (d) or (e) fails: move more jobs local and tighten tiers and caps.

Fixes found during the two weeks ship as 0.20.x patches.

### 1.0: Ultron v1
Shipped when 0.20-beta passes. Tag `v1.0.0`.

What v1 is: a local-first voice assistant in the Mac menu bar that floats over everything, wakes on ⌥ Space, answers in under a second in one of three personalities, knows who is talking and to whom, controls the Mac and reads your data offline, remembers you, runs routines on its own, and sends the Legion (Claude) only for heavy jobs, asking before spending on bigger models and before any risky action.

---

## After 1.0

Anything a Claude connector can do is a unit away, through the Strings gate, and needs no version of its own.

### 1.1: Phone (approvals built 2026-10-26, not yet tried with a phone)
Built (`talker/server/phone.py`): an approval left unanswered for 20 s goes to the phone through ntfy (public server by default, `ULTRON_NTFY_URL` for a self-hosted one) with Allow once / Always allow / Deny buttons; the answer comes back on a second random topic with a one-time code per request, checked by the Mac. Setup by voice ("set up my phone", "phone approvals off"), `/api/phone`. Units can't read `~/.ultron` or `~/.strings` without asking (the topics live there); bypass suite extended. Limits: anyone who knows the ask topic can answer (that is how public ntfy works); the request's detail (up to 160 characters) passes through the ntfy server; answered requests stay on the phone; the ntfy message format is written from its docs, which couldn't be reached from the build machine, so it is untested; ntfy's terms and privacy page still need a direct read. Not built: the "Hey Siri, Ultron" Shortcut.
- Approvals on the phone (ntfy or Telegram; check terms first), so the Mac doesn't need attending.
- "Hey Siri, Ultron" Shortcut on the iPhone that reaches the Mac.
- Done when: an approval can be given from the phone while away from the Mac.

### 1.2: Hands-free
- Echo cancellation so it works without headphones.
- Done when: a full conversation works on the Mac's speakers without Ultron hearing itself.

### 1.3: Stats (built 2026-10-26, not yet tried on the Mac)
Built (`talker/server/stats.py`): today, 7 and 14 days: days used, median and p90 reply time, units by tier and model (Haiku, Sonnet, Opus, local, script), share answered locally, risky actions that ran without approval, and the 0.13-beta checks (a) to (e) with their numbers; a requests log (`~/.ultron/requests.jsonl`) records how each turn was handled. STATS card in the full view, `/api/stats/usage`, and by voice ("how am I using you"). The usage-limit check reads Claude's error wording, which is a guess.
- Usage dashboard in the full view: days used, median latency, spend by model tier, share answered locally, unapproved risky actions.
- Done when: it runs on real logs and matches the beta test numbers.

### 1.4: Resilience (built 2026-10-26, not yet tried on the Mac)
Built (`talker/server/health.py`): llama-server checked every 30 s and restarted with run.sh's exact command if this backend started it (never an attached one; gives up after 3 restarts in 10 minutes); TTS worker, Claude worker and battery reported at `/api/health` and as a dot in the full view; a dead TTS worker now re-initialises on the next sentence (it used to fail every sentence after). The app restarts a backend it owns after 3 missed pings. Optional cloud talker (`ULTRON_CLOUD_LLM_URL`, `_MODEL`, `_KEY`, off by default) for new sessions when the local talker is down or the battery is under 20%; the router and local units stay local.
- Cloud fallback for the talker when the Mac is busy or on battery.
- Health checks and automatic restart for each part.

### 1.5: Meeting notes (plugged in only)
- With permission per call: the call transcribed locally, a short summary and action items to Reminders. Never on battery.
- Done when: a 30-minute call gives a summary and correct action items, and the Mac stays cool.

### 1.6: Search by meaning (plugged in only)
- "Find the PDF about the lease": a local index of file text built while plugged in and idle; search is instant and offline.
- Done when: 20 real "find the file about ..." questions are answered right more often than by name search.

### 2.0: Phone calls
- Call Ultron from a phone number (Pipecat SIP with Twilio or Telnyx). Check cost first; this may break the zero-cost rule.

### 2.1: Ultron's own voice
- A custom, properly licensed voice for Ultron.

### Far future (ideas with a version, not planned; possible, not committed)

### 3.0: Workers beyond Claude
- Units from other vendors: Codex and Gemini command-line agents run in their non-interactive modes, one launcher adapter per vendor. Local units stay a worker type too.
- First move the Strings gate out of Claude Code's hook into Ultron's own tool layer, so every worker acts only through Ultron's tools under the same rules (builds on 0.9.2's shared rule engine).
- Route by strength and price (for example research to one vendor, code to another); the decision layer picks.

### 4.0: Windows
- The brain carries over: Python backend, Pipecat, Strings gate, units, the orb page.
- The body is rebuilt: CUDA instead of MLX (llama.cpp and Kokoro already run there; Whisper or Parakeet on CUDA), a Windows shell for the app (for example Tauri or Electron with the same orb page), and Windows versions of every local tool.

### 5.0: Apple's on-device model as the talker
- Free and already on the Mac; tuned for Apple chips.
- Persona: Ultron is sarcastic, not crude, so Apple's built-in guardrails may be fine; test it with the persona prompts from the talker benchmark.
- Context window (a few thousand tokens): measured 2026-10-23 from the talker log, a session starts at about 1,100 tokens (persona plus first turn) and reached about 2,500 after 25 turns, growing 15 to 40 tokens a turn. That fits with history trimming (keep the persona, a summary, and the last turns). Check the current model's limits first.
- Swift only: the app hosts it and serves the talker to the backend.

### 6.0: Native core
- Rebuild Ultron's parts as native code: a Metal orb, SwiftUI views, a Rust voice pipeline with direct Mac audio, the Strings gate as a Rust library shared by every worker, the unit launcher and approvals in Rust, `ultronctl` in Swift. Models stay as they are.
- Gains: one app with no Python inside, steadier audio, less CPU and graphics chip use, a core that also runs on Windows (pairs with 4.0). Replies barely get faster; the models do the heavy work either way.
- The native orb can come much earlier on its own if the orb's cost hurts the voice.
- Full inventory, order and rules: `docs/native-recreation.md`.

---

## Ideas (not scheduled)
Add anything here. Pick from it when choosing the next version.
- Voxtral Realtime STT, if open weights appear and beat the current STT.
- A "Legion status" voice command: "what are my units doing?"
- Ultron comments on long-running tasks unprompted ("Unit 3 is still digging.").
- Ideas added 2026-10-26 (laptop-first, background assistant):
  - **End-of-day wrap-up**: what got done (Reminders ticked, meetings held, units finished) and tomorrow's first thing; a built-in routine, off by default.
  - **Pick up where you left off**: at the first unlock, offer to reopen yesterday's last documents and pages.
  - **Focus sessions**: "focus for 45 minutes": Focus on, Ultron silent, digests held, a short summary at the end.
  - **Calendar changes by voice**: "move my 3 pm to 4", "find 30 minutes with Sam this week" (asks before changing anything).
  - **Read later**: "save this for later" on a page or mail; a few saved items read out in the evening digest.
  - **Downloads tidy-up**: a new file in Downloads offered a place ("this looks like a receipt: put it in Finance?"); never moves without a yes.
  - **Voice memos to Notes**: "take a note" dictates a longer note into Notes, cleaned up by the local model.
  - **Mac health line**: pending macOS updates, backup age, disk and battery health, in the full view and when asked "how's my Mac?".
  - **Translation**: Apple's on-device translation for selected text or a spoken sentence (needs a small Swift window, so after the notch work).
  - **iPhone in the loop**: the phone-approval channel also carries "brief me" and the briefing text, for mornings away from the Mac.
  - **Per-app manners**: quieter in some apps (Keynote presenting, games, full-screen video), learned from when the user mutes it.

Rejected for now (can be reopened): multilingual support (not needed).

## Changelog
- 2026-10-17: 0.1-alpha built (M1 voice loop).
- 2026-10-21: 0.2-alpha done (Strings gate live tests). 0.3-alpha built (talker plus worker, presence view). Voice v8 acting layer.
- 2026-10-22: Roadmap written. 0.3.1-alpha shipped: clean monotone voice, task announcements retry when cut off, captions follow the audio, orb redraw cap. 0.4-alpha shipped: Haiku by default, Sonnet or Opus only after the user's yes (checked in code), step and time caps per tier, tier on the task card, orb "thinking" and "awaiting approval" states, user CLAUDE.md no longer loaded by the worker, `run.sh` talker port configurable (`ULTRON_LLM_PORT`). 0.4.1-alpha: captions stream word by word in time with the voice (Pipecat's own caption arrived after each sentence played); orb back to 20/30/60 frames per second (idle/listening/speaking) with smoothed voice motion, since the lower caps looked choppy. 0.4.2-alpha: saying "shut down", "go offline", "stop" and similar as the whole sentence makes Ultron say "Going dark." and mute the mic (space wakes him); a reply that claims a unit is out but has no task marker now starts the task anyway, since the talker was faking delegations. M4 (menu-bar app) added as 0.6-alpha; wake word moved to 0.7 as an optional mode; Legion to 0.8; daily-ready stage folded into M4.
- 2026-10-22: 0.6.3-alpha: quick actions understand normal phrasing and follow-ups, levels are read back, made-up levels are caught and corrected, persona never insists when told it's wrong; dark glass, buttons moved, smooth enlarge animation. Orb heat moved to 0.6.4.
- 2026-10-22: 0.6.4-alpha: light mini orb in the corner, detailed orb in full view, the grow/shrink fills the detail in live. Orb heat moved to 0.6.5.
- 2026-10-22: 0.6.4.1-alpha: ⌥ Space summons and dismisses the orb, ⌥ ⇧ Space for the full view, glass tint no longer flips between dark and light.
- 2026-10-22: Wake word dropped at the user's request: ⌥ Space stays the only way to talk to Ultron. Legion is now 0.7-alpha, the two-week test 0.8-beta.
- 2026-10-22: 0.6.5-alpha: orb CPU measured (hidden ~5%, corner ~28%, full ~50%), builds signed with a stable local identity so the mic permission survives rebuilds.

- 2026-10-22: 0.7-alpha built: Legion visuals on the orb, LEGION card, chirps, unit voice, parallel dispatch, unit names in the Strings dialog, unit count in the menu bar.
- 2026-10-22: 0.7.1-alpha: read-only actions run without asking, Always allow for low-risk kinds, battery and storage checks, offline handling, distinct unit voice. Orb bubble and full-view rework planned as 0.7.2.
- 2026-10-22: 0.7.2-alpha: caption and permission bubble beside the orb, permission requests answered in the app by click or voice (macOS dialog only as fallback), reworked full view (conversation, Legion, approvals, Mac chips, status bar), `/api/stats`.
- 2026-10-22: 0.7.2 fixes: caption box fits its text, no greeting at start. Left: voice approval live test, full view review.
- 2026-10-23: Google moved up from 1.1 to 0.7.3 (Claude's connectors already reach Gmail and Calendar). Post-1.0 trimmed to what connectors don't cover and renumbered: Phone 1.1, Memory 1.2, Briefings 1.3, Text and stats 1.4.
- 2026-10-23: `ultronctl` planned: device control in 0.7.3 (offline), app control for units in 0.7.4. Moved up from 2.0.
- 2026-10-23: Re-planned local first, at the user's request: Claude only for heavy jobs (multi-file coding, research, multi-step app control). New order 0.7.3 speed pass, 0.7.4 personalities, 0.8 to 0.8.2 local device, data and helpers, 0.9 decision layer, 0.9.1 who's talking (a wake word returns, but only to start a conversation), 0.9.2 local units and scripts, 0.10 app control, 0.11 memory, 0.12 routines, 0.13-beta. Orb designs and entrances chosen. Version guide: `docs/version-guide.md`.
