# Native recreation: rebuilding Ultron's parts in Rust and Swift

A future add-on track, not scheduled. It lists every part of Ultron that could be rewritten as native code, what each would become, what it gains, and the order that makes sense. Written 2026-10-23 for later work; update it as the code changes.

## Why, honestly
- **Speed of replies barely changes.** The heavy work already runs in native code on the graphics chip: Whisper and Kokoro on MLX, the talker on llama.cpp. Python only passes audio and text between them (tens of milliseconds a turn). Replies get faster through the speed pass (0.7.3), not through a rewrite.
- **What a native rebuild does give:**
  - one app with no Python setup inside (easy to share, quick to start);
  - steadier audio under load;
  - less CPU and graphics chip use (the orb above all);
  - a single core that can also run on Windows (4.0);
  - one safety engine shared by every kind of worker (3.0).
- **What stays:** the models (Whisper or Parakeet, the talker, Kokoro, Silero, Smart Turn). Recreating them would take huge data and compute. Their engines and everything around them can be native.

## Language choice
- **Swift** for anything that only makes sense on the Mac: the app, the orb drawing, `ultronctl`, macOS data. Apple maintains MLX for Swift, so Whisper and Kokoro could stay on MLX.
- **Rust** for the core that should also run on Windows: the voice pipeline, the Strings gate engine, the unit launcher, memory and routines. Rust has mature ONNX (`ort`), whisper.cpp (`whisper-rs`) and async (`tokio`) libraries.
- Rust and Swift talk through a small C interface or a local socket.

## Inventory: today's parts and their native versions

| # | Part today | Lines | Native version | Language | Gain |
|---|---|---|---|---|---|
| N1 | Orb drawing: `ui/orb.js` (Canvas 2D in a web view), about 42% of a CPU core when visible (measured in 0.6) | 418 | Metal renderer in the app: the same shapes (sphere, holograms, units, entrances) drawn on the graphics chip directly | Swift + Metal | **Largest real performance win**; frees the chip for the voice |
| N2 | Full view and bubble UI: `ui/index.html` in a web view, `Bubble.swift` | 429 + 357 | SwiftUI views; the bubble is already native | Swift | No web view at all; less memory |
| N3 | Voice pipeline: Pipecat (Python) in `bot.py` | 387 | Rust pipeline: frames flowing through steps (mic, voice detection, turn detection, speech-to-text, talker, voice, speaker), with interruption frames that clear the queue | Rust | Steadier audio, no Python, portable |
| N4 | Audio in and out: WebRTC between the page and the server | (in Pipecat) | Direct Mac audio (Core Audio) inside the app; WebRTC only exists today because the orb is a web page | Swift or Rust | Simpler, lower delay, no browser stack |
| N5 | Voice and turn detection: Silero VAD, Smart Turn | (in Pipecat) | Same models through ONNX Runtime | Rust (`ort`) | Native, small |
| N6 | Speech-to-text: Whisper on MLX (Python) | (in `bot.py`) | whisper.cpp with Metal (`whisper-rs`), Parakeet through ONNX, or MLX Swift | Rust or Swift | Native; benchmark against today's 0.25 s |
| N7 | Voice: Kokoro on MLX in `kokoro_worker.py`, `tts_mlx_isolated.py`, `prosody.py` | 227 + 190 + 94 | Kokoro ONNX in Rust, or Kokoro on MLX Swift; prosody and the unit radio filter ported | Rust or Swift | One process instead of a worker subprocess |
| N8 | Talker link and task markers: `taskmarker.py` (control words, markers, voice approvals, mac messages) | 577 | Rust module in the pipeline; same rules, same self-tests | Rust | Part of the core |
| N9 | Talker engine: llama-server (llama.cpp) | n/a | Keep, already C++; optionally linked directly instead of over HTTP | (C++) | Small; mostly fewer processes |
| N10 | Strings gate rules: `worker/.claude/hooks/strings.py` | 210 | Rust library with a tiny command-line wrapper for Claude Code's hook; used directly by local units and other workers; the bypass suite ported case for case | Rust | One safety core for every worker (Claude, local, Codex, Gemini) |
| N11 | Approvals server: `gate.py` (requests, tokens, expiry, voice answers) | 157 | Rust module in the core | Rust | One process |
| N12 | Unit launcher and tiers: `tasks.py`, `worker/ask.sh` | 191 + 14 | Rust module: launches workers, step and time caps, usage counting, offline check | Rust | One process; vendor adapters for 3.0 |
| N13 | Quick actions: `mac_actions.py` (AppleScript and shell) | 279 | `ultronctl` commands (already planned in 0.8) | Swift | Faster, proper permissions |
| N14 | Backend launcher: `Backend.swift`, `run.sh` | 142 + 44 | Gone: the core runs inside the app | Swift | No child processes to babysit |
| N15 | Local tools, decision layer, memory, routines (planned) | n/a | Built native from the start: tools in Swift, decision model through ONNX, memory and routines in Rust | Swift / Rust | No rewrite later |
| N16 | Tests: `test_e2e.py`, `test_voice.py`, `test_tts.py`, `worker/test_strings.py` | 200 + | Ported with each part; the bypass suite first | Rust / Swift | Same guarantees |

Already native: the menu-bar app shell (`main.swift`, `Hotkey.swift`, `Orb.swift` window handling, `Bubble.swift`).

## Order (each step ships on its own)
1. **N1 native orb (Metal).** Biggest gain, smallest risk; can come earlier than the rest, even during the speed pass if the orb's cost hurts.
2. **N10 Strings gate as a Rust library.** Safety core first; the bypass suite must pass case for case before anything uses it.
3. **N13 `ultronctl`** (already planned in 0.8, Swift).
4. **N11, N12 approvals and unit launcher in Rust.**
5. **N3 to N8 the Rust voice pipeline**, with N4 direct audio. Run old and new side by side on the recorded speed set; switch only when the new one is as good on every check (speed, interruptions, captions in sync, unit voice).
6. **N2, N14** native views and one app bundle; Python and the web view are gone.
7. With 4.0: the same Rust core on Windows behind a Windows shell.

## Rules for the rewrite
- Same behaviour first, improvements after: each part is a like-for-like port with its tests, then tuned.
- The Strings gate stays fail-closed throughout; no step ships while any bypass case fails.
- Credit what the design came from (Pipecat's frame pipeline, the upstream voice agent), as in the README.
- Measure before and after every step: reply time, CPU and graphics chip use, memory.

## Rough effort
- N1: one to two weeks.
- N10 to N13: a few weeks together.
- N3 to N8: one to two months, mostly testing voice behaviour.
- N2, N14: a few weeks.
