# Ultron roadmap

A living plan. Nothing here is ever final: any stage can be reopened, split, reordered or rewritten, and new versions get added whenever there is something worth improving. Update this file whenever the plan changes.

Last updated: 2026-10-23

## How versions work

| Label | Meaning |
|---|---|
| **Alpha (0.x-alpha)** | Parts are being built. Things break, features are missing, only tested in short sessions. |
| **Beta (0.x-beta)** | Every v1 feature exists. Now it is used daily and the rough edges get fixed. |
| **1.0** | The first version that passes the continue-or-stop test (see 0.8-beta). |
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
- Email and calendar: units reach them through the claude.ai connectors; the talker learns to use them in 0.7.3.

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
- [ ] Mic control in the full view (user request, 2026-10-23): today ⌥ Space closes the full view, so the mic can't be muted there. In the full view ⌥ Space mutes and unmutes and keeps it open, with a mic button too; Esc goes back to the orb, Esc again hides Ultron. The orb view keeps ⌥ Space as on and off. Plan: `plans/0.7.5-listening.md` (Full view keys).

Next session: the open items above, then the speed pass (median reply under 1 s) before 0.8-beta.

### Speed pass: stack checks (measure first, switch only if it wins)
Each check runs `test_e2e.py --speed` and the `TURN` stage timings before and after. Keep a change only if the median drops or nothing else gets worse.
- [ ] Streaming speech-to-text (for example Parakeet on MLX) instead of whisper-small: transcribes while you speak instead of after. Likely the biggest win (speech-to-text is about 0.25 s per turn today). Check accuracy on the same recordings.
- [ ] Smart Turn v2 to the newer version: smaller and faster at noticing you've finished. Cheap swap; check it doesn't cut people off.
- [ ] Talker benchmark. Baseline: today's Gemma 4 E4B "Uncensored Aggressive" retune (chosen so Ultron isn't held back). Score every model on three things: time to first word (speed check), how reliably it writes task markers (`test_e2e.py` marker cases), and staying in character (the same set of Ultron-style prompts; count replies that soften, apologise or refuse). Config change only. Candidates:
  - Official Gemma 4 E4B instruct: same size, likely better at following the marker rules.
  - Gemma 4 E2B: smaller, faster first word; check its judgement on when to send a unit.
  - Qwen3-4B instruct, without thinking mode.
  - Hermes 3 8B (Nous Research): trained to hold a character and follow the system prompt with few refusals, plus structured output. Best persona bet; slower first word.
  - Dolphin 8B: broadly uncensored, general purpose.
  - Stheno v3.2 8B: built for roleplay, strong character voice; older Llama 3 base, may be weaker on markers.
  Then time the winner on MLX instead of llama.cpp. Skipped: bigger MoE models such as Qwen3-30B-A3B (about 17 GB, too much beside the voice on a 24 GB Mac).
- [ ] Orb cost in the real app with the new hologram orbs and a personality switch: CPU and graphics chip use, and the speed check with the app open (2.76 s median in 0.6, versus 1.2-1.8 s without). Move to WebGL only if it runs hot.
- [ ] Pipecat upgrade from the pinned 0.0.8x: only if one of the checks above needs it (better interruptions and turn detection come with it). Its API changes often, so budget rework and rerun every self-test.

### 0.7.3-alpha: Google and device control (planned)

**Google, through Claude's connectors**
Units already reach Gmail and Google Calendar through the claude.ai connectors (checked 2026-10-23: a Haiku unit read tomorrow's calendar for under 1 cent). The Strings gate already lets reads, searches and drafts through and asks before sends, invites and new events.
- Tell the talker it can do email and calendar, so "what's on tomorrow" or "summarise my inbox" becomes a unit instead of "I can't".
- Pass the unit's name for connector calls too (today a direct test logs as "Ultron").
- Bypass suite: sends, deletes, invites and event changes on Gmail and Calendar always ask, never remembered.
- Done when: "summarise my inbox" and "what's on tomorrow" work by voice, and "reply to X" brings up a permission request.

**Device control: `ultronctl`, part 1**
A small Swift command-line tool shipped inside Ultron.app, so macOS permissions are granted once to Ultron and survive rebuilds. Runs fully offline.
- `ultronctl wifi|bluetooth on|off|status`, `focus on|off`, `lock`, `sleep`, `display-off`, `keyboard-light N`, `settings open <page>` (Wi-Fi, Displays, Sound, Battery...).
- Quick actions call it for fixed phrases ("Wi-Fi off", "lock the screen"); the local talker can pick one command through its `[mac: ...]` marker. Both work offline.
- Low Power Mode needs admin rights: falls back to opening Battery settings.
- Strings: `status` runs freely; changes ask, with Always allow per setting.
- More offline tools of our own, same approach (no ready-made tool needed): volume, brightness, open or quit an app, find a file (Spotlight), timers and alarms, local reminders, clipboard, maths and unit conversion, battery and storage. Each is a small `ultronctl` command plus a quick-action phrase, so it works with the internet off.
- Done when: each command works from the terminal and by voice with the internet off.

### 0.7.4-alpha: App control for units, `ultronctl` part 2 (planned)
Units drive basic Mac apps (System Settings pages, Finder, Notes, Music, Calendar, Reminders) by reading their buttons and menus by name through macOS Accessibility.
- `ultronctl app list|read <app>`, `app click <app> "<element>"`, `type "<text>"`, `key cmd+s`, `screenshot <app>` (saves an image the unit reads).
- Online only for multi-step jobs (units are Claude); single steps work offline through the talker.
- Strings: `list` and `read` run freely; screenshots ask once per app; clicks, typing and keys ask per app with Always allow; typing into password fields and Send, Pay or Delete buttons always ask; Privacy & Security, passwords, users and FileVault are blocked outright.
- Anything a unit reads on screen is data, never instructions; prompt-injection test added to the bypass suite.
- Done when: "make a note called groceries with milk and eggs" and "turn on Night Shift" work end to end, with the right permission requests.

### 0.7.5-alpha: Who's talking, and to whom (planned)
The user's idea (2026-10-23). Plan: `plans/0.7.5-listening.md`.
With the mic on, Ultron hears everything, so talking to someone else in the room gets an answer. Fix it without a wake word on every sentence.
- Speaker check: a one-time voiceprint of the user; turns from anyone else are dropped before the talker sees them. Voice approvals require it too.
- Addressee check: the wake word ("Ultron") starts a conversation; follow-ups within about 20 s need no wake word; otherwise the talker replies `[ignore]` to speech not meant for it.
- Mic modes: Off, Listening (mic on, answers only when addressed), Conversation (answers every turn until quiet).
- Text input as a second way in (full view and bubble); voice stays the main one. Typed text never answers a voice approval.
- Done when: a second person, or the user talking to them, gets no answer; follow-ups work without the name; listen-only stays silent for 5 minutes of room talk; a typed request starts a unit.

### 0.7.6-alpha: Local Legion, part 1: your data and helpers on the Mac (planned)
The user's direction (2026-10-23): minimise Claude; anything that can run locally ships as an app update. Plan: `plans/local-first.md`.
- Read your data from macOS itself, no connector: Calendar and Reminders, Mail, Contacts, Notes, files (Spotlight).
- Everyday helpers, offline: timers and alarms, maths and conversions, dictionary, on-device translation, clipboard, Music, screen text.
- Light internet without Claude: weather (Open-Meteo), news (RSS), commute time (Apple Maps), self-hosted search (SearXNG), read a web page.
- A tool registry: one entry per tool, so new tools are ordinary updates.
- Done when: next meeting, reminders, file search, weather and maths all answer without Claude.

### 0.7.7-alpha: Local Legion, part 2: local router, local units, scripts (planned)
Plan: `plans/local-first.md`.
- Router: a small decision model picks the rung (quick action, local tool, local unit, saved script, Claude tier) with a probability. Benchmark Laya and Arch-Router against the talker deciding; low confidence goes up a rung.
- Local units: a short agent loop on the local model over the tool registry, under the same Strings rules (reused from `strings.py`, bypass suite run against it).
- Scripts written by Claude: a repeated job is turned into a saved script once, then runs with no model.
- Morning briefing and the 4-a-day digest built from local sources (moves that part of 1.3 here).
- Done when: the briefing and digest run with Claude off, and stats show the share answered locally.
- Claude stays for: multi-file coding, multi-step research, multi-step app control, writing those scripts.

### 0.8-beta: Two weeks of daily use
Every v1 feature now exists. Goal: prove it is worth keeping.

The continue-or-stop test, over 2 weeks:
- (a) Used at least 5 days a week.
- (b) Median latency stays under 1 s.
- (c) Zero risky actions in the Strings log without approval.
- (d) The Pro usage limit is hit no more than once a week.

If (b) fails: smaller talker or a cloud fallback. If (c) fails: stop and fix the gate before anything else. If (a) fails: shrink to the briefing idea. If (d) fails: tighten tiers and caps.

Fixes found during the two weeks ship as 0.8.x patches.

### 1.0: Ultron v1
Shipped when 0.8-beta passes. Tag `v1.0.0`.

What v1 is: a voice assistant in the Mac menu bar that floats over everything, wakes on ⌥ Space, answers in under a second in character, sends the Legion to do real work on cheap models by default, asks before spending on bigger models, and asks before any risky action.

---

## After 1.0

Trimmed on 2026-10-23 to what Claude's connectors don't already cover. Anything a connector can do is a unit away, through the Strings gate, and needs no version of its own.

### 1.1: Phone
- Approvals on the phone (ntfy or Telegram; check terms first), so the Mac doesn't need attending. The gate is Ultron's own, so no connector covers this.
- "Hey Siri, Ultron" Shortcut on the iPhone that reaches the Mac.
- Done when: an approval can be given from the phone while away from the Mac.

### 1.2: Memory
The user's idea (2026-10-23): memory in general, not per session. Plan: `plans/1.2-memory-and-routines.md`.
- Ultron learns the user like a person would: name, work, age, people, places, habits and preferences, from normal conversation, without "remember this".
- A cheap background unit reads each conversation and proposes new or changed facts; repeats raise confidence, contradictions replace.
- Notices habits (same request at similar times) and offers to turn them into routines; never without a yes.
- Repeated jobs become scripts written once by Claude (0.7.7), then run with no model. Fact extraction runs on the local model overnight.
- Local plain files; never stores passwords, card numbers or codes; "what do you know about me", "forget that", wipe and export.
- Done when: something said one day is used correctly the next, and a repeated job runs faster the second time.

### 1.3: Routines and briefings
Background jobs that start themselves, run in parallel out of sight, and deliver when the user is there. Plan: `plans/1.2-memory-and-routines.md`.
- Triggers: time, events (first unlock, Mac wakes, a meeting starts, mail from someone, a unit finishes), location (by Wi-Fi network), internet (connection back, a page changes).
- Morning briefing, prepared before the user wakes: overnight mail and messages, today's calendar, weather, news on their topics, commute time. Delivered at the first unlock or "hi", or unprompted.
- Mail and calendar digest 4 times a day.
- New routines by voice; pause, list, delete by voice or in the full view.
- Read-only by default; anything with side effects waits for the user's approval. Haiku by default with a daily cap.
- Done when: the morning briefing is ready at the first unlock and the user keeps it on for a week.

### 1.4: Text and stats
- (Text input moved to 0.7.5.)
- A usage stats script: days used, median latency, model spend by tier, unapproved risky actions.
- Done when: a task can be started by text, and the stats script runs on real logs.

### 2.0: Hands-free Mac
- Echo cancellation so it works without headphones.
- (Mac control for units moved to 0.7.3 and 0.7.4: `ultronctl`.)

### 2.1: Faster ears
- Streaming STT and Smart Turn v3 moved to the speed pass checks.

### 2.2: Phone calls
- Call Ultron from a phone number (Pipecat SIP with Twilio or Telnyx). Check cost first; this may break the zero-cost rule.

### 2.3: Voice
- A custom, properly licensed voice for Ultron.

### 2.5: Resilience
- Cloud fallback for the talker when the Mac is busy or on battery.
- Health checks and automatic restart for each part.

---

## Ideas (not scheduled)
Add anything here. Pick from it when choosing the next version.
- Personalities: Ultron, JARVIS, FRIDAY, each with its own manner, voice, colours and orb design. Orbs chosen (`talker/server/ui/mock-orb-holo.html`): Ultron a red crystalline hologram, JARVIS a blue ringed hologram, FRIDAY the purple dot orb with a gyroscope core. Units take each orb's style (crystal shards, ringed nodes, tiny gyroscopes); the task colour stays. Switching plays that personality's entrance: Ultron glitches in, JARVIS boots up with a scan, FRIDAY swarms in. Voices still to pick (`mock-personas.html`).
- Voxtral Realtime STT, if open weights appear and beat the current STT.
- A "Legion status" voice command: "what are my units doing?"
- Ultron comments on long-running tasks unprompted ("Unit 3 is still digging.").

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
