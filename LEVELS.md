<!-- levels
idea: 5/5 gaps=5
-->

# LEVELS

## Idea (idea-level) — 2026-10-17

### Constraint profile
- Purpose: a personal daily assistant. Time: open-ended.
- Builder: Claude (Claude Code) builds everything. The user supervises and approves, and does the steps only a human can do: Google account and OAuth consent, macOS permission prompts, approval clicks, and talking to it to test.
- Reach: Mac control, Google apps (Gmail, Calendar, Drive), web and browser.
- Model: Claude Pro through Claude Code (headless `claude -p`), or free and local endpoints. No paid API spend.
  - Assumption to verify: Pro usage limits and terms allow this personal headless use.
- Interface: voice, text and phone.
- Autonomy: acts on its own. Risky actions (send, delete, pay, system changes) need explicit approval.
- Ambition: finish a small core first, then grow.
- Persona: Ultron's wit and philosophy with Jarvis-level usefulness. This is a fixed requirement.

### Scoring criteria
| Criterion | Weight |
|---|---|
| Beginner-buildable core | 30% |
| Daily usefulness | 25% |
| Persona depth | 20% |
| Safe autonomy (hard gate on risky actions) | 15% |
| Zero cost | 10% |

### Shortlist (level 3)
| # | Idea | Build | Use | Persona | Safe | Cost | Total |
|---|---|---|---|---|---|---|---|
| A | Claude Code as the brain: persona file, MCP tools, hook gate ("Strings") | 9 | 8 | 6 | 9 | 9 | **8.15** |
| C | Telegram relay with Approve and Deny buttons | 7 | 8 | 6 | 9 | 9 | 7.55 |
| E | Philosopher's Ledger: persona grounded in memory of the user | 6 | 6 | 10 | 9 | 8 | 7.45 |
| B | Siri Shortcuts voice front end into `claude -p` | 8 | 7 | 6 | 7 | 9 | 7.30 |
| D | Scheduled briefing monologue (module only, it does not act) | 9 | 6 | 8 | 10 | 8 | 8.10 |
| F | Outlier: local wake-word voice daemon (whisper.cpp, Piper, Ollama) | 3 | 7 | 8 | 7 | 10 | 6.30 |

Recommended: A as the core, then add C, B, D and E as layers on it. One system with several entry points.

Cut: a custom LangChain GUI app (the obvious version), an Iron Man HUD (a costume, no function), a Raycast extension (text only, covered by A).

### Validation (level 4) — 2026-10-17
Research ran in 4 sub-plans (3 on Haiku, 1 on Sonnet), with review on Opus. Sources are in the session transcript; the main ones are listed below.

- **Auth and terms:** `claude -p` runs on a Pro login (code.claude.com/docs/en/authentication). Pro tokens are meant for Claude Code and claude.ai only, and using them through the Agent SDK or third-party tools is not allowed (secondary reports, Feb 2026). So the plan calls the `claude` CLI only, and an always-on Telegram service is a gray zone.
- **Limits:** a rolling 5-hour window plus a weekly cap, shared with chat (support.claude.com article 11145838). Anthropic does not publish the numbers.
- **Latency:** cold starts of 3 to 30 seconds or more are reported, with some regressions (anecdotal, from claudeissues.com). This hurts voice.
- **Persona:** `--append-system-prompt-file` and custom output styles are documented and work in `-p`.
- **Gate:** feasible with caveats. A PreToolUse hook sees every call and can use `onFailure: block`. Denylists leak through `bash -c`, absolute paths and `osascript`, so the gate must be an allowlist. With no host attached, `-p` denies prompts.
- **MCP servers:** Playwright MCP from Microsoft is solid. taylorwilsdon/google_workspace_mcp has about 3.4k stars and needs your own Google OAuth client. Google's hosted Gmail, Calendar and Drive endpoints exist, but their headless auth is unconfirmed. For Mac, JonathanRReed/Apple-MCPs is small (28 stars), and supermemoryai/apple-mcp is archived.
- **Alternatives:** Claude Code Remote Control drives a local session from your phone and forwards permission prompts there; the laptop must stay awake. OpenClaw has the broadest scope but no documented per-action gate, and reported token use is high. ethanplusai/jarvis and linuz90/claude-telegram-bot both bypass permissions. No one combines persona, Mac, Google, phone and a per-action gate.

Re-score of idea A: 8.15 down to 7.1. Build 9 to 7 (OAuth, gate details), Use 8 to 7 (latency), Persona 6 to 7 (documented hooks for it), Safe 9 to 7 (bypass paths, prompt injection), Cost 9 to 8 (shared limits, gray terms for always-on use). Weakened, but the gap is real, so the idea is still recommended.

Smallest version worth building: an interactive `claude` session in this folder with the Ultron output style, the Strings gate, Playwright and Google tools, and Remote Control for phone approvals. It leaves out voice, Telegram, wake word, Mac MCP, memory ledger and briefings.

### Revision 2 — 2026-10-17: talker plus worker, voice from day one
New constraints from the user:
- Claude does only the work.
- A different, fast model holds the conversation and the thinking.
- It must feel like talking to a real person.
- Mac: Apple M4 with 24GB RAM, macOS 27.0.1, Claude Code 2.1.296, LM Studio installed.
- Talker runs locally, with a free cloud fallback.
- Voice from the first milestone. The user chose this after being warned it is harder.

Research ran in 4 sub-plans (3 on Haiku, 1 on Sonnet), with review on Opus:
- **Framework:** Pipecat is feasible with caveats. It runs fully local on a Mac with no account. Async function calls with `cancel_on_interruption=False` let the talker keep speaking and inject the result later. The reference repo kwindla/macos-local-voice-agents claims under 800 ms voice to voice on M-series (anecdotal). Its stack: Silero VAD, Smart Turn, MLX Whisper, Gemma 3n 4B, Kokoro. LiveKit Agents is a weaker fit: its async tools were unreleased in the thread found, and it needs extra local servers.
- **Talker model:** 4B models run at about 35 tok/s on an M4 16GB (omlx.ai community benchmarks). 8B models run at about 20 tok/s. Qwen3 8B has the best measured tool accuracy (Docker eval, F1 0.919), but small models make tool-call errors. So the talker gets exactly one tool, `start_task(brief)`, validated against its schema. Ollama's MLX backend needs 32GB+, so a 16GB Mac stays on llama.cpp Metal; mlx-lm and LM Studio are slightly faster.
- **Speech:** Kokoro-82M for text-to-speech (Apache-2.0, streaming MLX ports, about 100 ms first audio by an informal test, no cloning). Speech-to-text starts with MLX Whisper; upgrade to parakeet-mlx or Moonshine streaming. Smart Turn v3 handles end-of-turn detection. A custom voice is possible later with Chatterbox's zero-shot cloning from your own or a licensed sample, never an actor's voice.
- **Cloud fallback:** free-tier limits are mostly unconfirmed. The Gemini free tier may use prompts for training, so do not send personal data to it. Groq staff state inputs are not used for training. Deferred until local latency is measured.
- **Echo cancellation:** unverified. Use headphones in v1.

Re-score of the revised idea: 7.1 up to 7.25. Build 7 to 5 (real-time voice for a beginner). Use 7 to 8 (instant replies, and Claude's 3-30 s delay is hidden behind the talker). Persona 7 to 9 (a dedicated talker and voice). Safe stays 7. Cost 8 to 9 (Claude is called only for work, which saves the Pro limit). Build risk is now the main risk.

Update (same day): Claude is the builder, not the user. Build goes from 5 to 7, because a beginner learning curve no longer applies, though human-only steps remain. The total goes from 7.25 to 7.85.

### Blueprint (level 5) — revision 2, "Ultron: talker plus worker"

**Scope of v1:** you talk to Ultron by voice with headphones. A local talker answers in about 1 second and can be interrupted. Real tasks go to `claude -p` in the background. The talker acknowledges at once and announces the result when it arrives. Risky actions inside Claude open a macOS dialog that you click. Text and phone come later.

**Main parts**
1. `talker/`: a Pipecat app forked from kwindla/macos-local-voice-agents. Silero VAD, Smart Turn, MLX Whisper, a 4B talker on an OpenAI-compatible local server (LM Studio or mlx-lm), and Kokoro TTS with a deep voice. The personalities live in `talker/personalities/` (one file each), their shared rules in `talker/rules.md`.
2. `talker/start_task`: the only tool the talker has. It validates the brief, spawns `claude -p "<brief>" --output-format json --append-system-prompt-file worker.md` as an asyncio subprocess, and returns the result through Pipecat's async function result.
3. `worker.md`: tells Claude it is a worker. Terse factual results, no persona.
4. `.claude/hooks/strings.py`: a PreToolUse allowlist gate (same as before). For a risky call, the hook itself shows a macOS dialog (`display dialog` with Approve and Deny buttons) and waits. It denies by default on timeout, and logs to `~/.strings/log.jsonl`. Settings: `matcher ".*"`, `timeout 300`, `onFailure "block"`.
5. `.mcp.json`: Playwright MCP plus a Google path (connectors if the CLI sees them, otherwise google_workspace_mcp).
6. `.gitignore`: OAuth secrets and model caches.

**Data it needs:** the persona and worker prompts, allowlist rules, Google OAuth client and tokens (never committed), the audit log, a latency log (per-turn timestamps), and Claude session transcripts.

**Order of work and milestones.** M1 and M2 do not depend on each other.
- **M1, voice loop with no tools:** run the reference repo unchanged, then swap in the persona and a Kokoro voice. Test: median voice-to-voice latency under 1 s over 20 logged turns, and interruptions work. If it is over 1.5 s after trying smaller models, test the Groq fallback for the LLM only.
- **M2, worker and gate, tested from the CLI with no voice:** the Strings hook with dialog approval and the bypass suite (`/bin/rm`, `bash -c`, `osascript` Mail send, `curl`). Then Playwright and Google. Test: a send triggers the dialog, and a test email carrying injected instructions stops at the gate.
- **M3, wire them together:** add the `start_task` async tool. Test: ask "summarise my inbox" and keep chatting; the result is announced mid-conversation. "Reply to X" opens the dialog. Denying it makes Ultron say it was denied, without retrying.
- **Later layers:** phone approvals (ntfy or Telegram, check the terms), cloud fallback, text chat, Mac MCP, memory ledger, briefings, a custom licensed voice, echo cancellation without headphones.

**Continue or stop test** (after 2 weeks of daily use past M3)
- (a) Used at least 5 days a week.
- (b) Median latency stays under 1 s.
- (c) Zero risky actions in the audit log without approval.
- (d) The Pro limit is hit no more than once a week.
- (b) fails: move the talker to the cloud fallback or a smaller model. (c) fails: stop and fix the gate before anything else. (a) fails: shrink it to the briefing idea.

### Open checks
1. Real latency on your Mac with STT, LLM and TTS together, and the RAM headroom on 16GB. Measure in M1.
2. Pipecat's local audio transport and async function results working together. Verify in M3; prototype early.
3. Whether a hook-shown dialog works in `-p` (the hook runs outside Claude's tools). Verify in M2.
4. Whether the Claude Code CLI sees the claude.ai Google connectors. Verify in M2.
5. Free cloud fallback limits and data use. Check before adding the fallback.

### Build status — 2026-10-17
- **M1 (voice loop):** built, waiting on the user's live test.
  - Code is in `talker/`, forked from kwindla/macos-local-voice-agents (Pipecat 0.0.81, pinned).
  - Talker: Gemma 3n E4B 4-bit MLX in LM Studio. STT: Whisper large-v3-turbo q4. TTS: Kokoro, default voice `bm_lewis`. Turn detection: Smart Turn v2 and Silero.
  - Changes from the fork: Ultron persona (now `talker/personalities/ultron.md` and `talker/rules.md`), British voice support, the built-in web client at http://localhost:7860 (no npm), no external STUN server, a reply-time log at `talker/server/latency.log`, and `talker/run.sh`.
  - Blocker: the LM Studio server requires an API token. The user puts it in `talker/server/.env` as `LM_API_TOKEN`.
  - Note: logged latency starts when voice detection marks the end of speech. Real voice-to-voice is about 0.2 s more (VAD `stop_secs`).
- **Voice update (same day):** Ultron now speaks with Qwen3-TTS 0.6B Base, cloning the original v1d voice from `talker/tts/ref_v1d.wav`. The v1d voice is synthetic, built from Kokoro voices; no real person's voice is used.
  - It runs from its own env (`talker/tts/.venv`, mlx-audio 0.5.9), because that version needs transformers 5, which breaks Smart Turn v2 in the bot env (pinned to transformers 4.55).
  - Streaming worker: `talker/tts/qwen_worker.py`. First audio in 0.27-0.44 s, about 1.2x faster than real time. Interruptions stop the stream, and stale chunks are dropped by request id.
  - Self-check: `talker/server/test_tts.py`.
  - Kokoro with mood tags stays as the fallback (`ULTRON_TTS=mlx-community/Kokoro-82M-bf16`).
  - Tested and rejected: Chatterbox (2-3.5 s to first audio, slower than real time) and Chatterbox Turbo (no MLX weights). Their caches were deleted, freeing 7.2 GB.
- **Talker update (2026-10-21):** LM Studio is no longer used. The talker is the user's choice, Gemma-4-E4B-Uncensored-HauhauCS-Aggressive Q4_K_M (GGUF, already on disk), served by llama.cpp `llama-server` (Homebrew 0.7.0) on 127.0.0.1:8080 with no auth. `run.sh` starts and stops it.
  - Thinking must stay off (`--reasoning-budget 0`, `enable_thinking:false`), or replies go to a hidden reasoning channel and come back empty.
  - Measured: first token 0.25-0.58 s warm, 1.7-2.7 s on the first turn (reading the 461-token persona).
  - Fixed: it invented the time, so the local date and time are now added to the persona at session start. The voice worker loads at session start (first greeting about 5 s after connecting, down from about 17 s). The session ends on browser disconnect (`on_client_disconnected`), which frees the voice worker; before this it leaked about 2.7 GB per session.
  - Verified end to end from the browser with no microphone: greeting written, spoken, and cleaned up on disconnect. The live microphone test is still pending.
  - Trade-off noted: an uncensored talker relaxes refusals in conversation only. Real actions still go through Claude and the Strings gate, which stay as they are.
- **First live mic test (2026-10-21):** 6 turns. Average 3.5 s from the user stopping to the bot speaking (min 1.2 s, max 10.2 s). The user reported choppy voice.
  - Cause of the choppiness: Qwen3-TTS fell below real time on the fanless MacBook Air (a 125-character sentence took 14.9 s to generate). The live voice is back on Kokoro v1d with mood tags (about 10x real time). Qwen3 stays selectable with `ULTRON_TTS`.
  - Normal turn breakdown: STT 1.1 s, talker 0.3 s, voice 0.55 s. Whisper large-v3-turbo costs about 1.0 s even alone, because it pads every clip to 30 s. Switched to whisper-small (0.24 s, same accuracy on 5 test phrases; base takes 0.08 s but is riskier on real speech).
  - Also fixed: Whisper is warmed once at server start (the first turn took 4.2 s cold). The Smart Turn max wait went from 3 s to 1.5 s (an "I don't know" turn stalled 3 s). Pipecat's 5-minute idle hang-up is disabled. Markdown asterisks are stripped before speaking.
  - Expected normal turn now: about 0.25 (STT) + 0.3 (talker) + 0.3 (Kokoro) = about 0.85 s, plus 0.2 s VAD. Not yet measured live.
- **Voice refinement (2026-10-21, after the user's feedback that it was jarring, too slow and not deep enough):**
  - Bugs fixed: untagged sentences fell back to "calm", so speed and pitch jumped mid-reply; mood now sticks until the next tag. The reverb tail was cut off at every sentence end; now 0.18 s rings out and fades. Each sentence was normalised separately, so loudness jumped; now a fixed gain with a soft limiter.
  - Persona: one mood tag per reply, three sentences at most, and no question at the end of every reply.
  - Voice: am_michael and am_onyx blend, -1.0 semitone (deeper), speed 1.08 (the user picked v6b). Moods change speed by ±6%, pitch by ±0.3 semitones and add a short pause for slow and cold. Reverb: 0.5 s dark impulse response, 15 ms pre-delay, 18% wet.
  - Self-check: `talker/server/test_voice.py`. Every mood renders in about 0.3 s per sentence.
  - Live test before these changes: average reply time 1.38 s (min 0.59 s, max 1.97 s), no stutter.
  - Ultron's own "suggestions" in that session were role-play. It has no access to its code or metrics, which is a real gap until the worker exists (M2/M3).
- **Persona and voice v7 (2026-10-21, after user feedback: too philosophical and wordy, reverb artificial, emotions too subtle):**
  - Persona rewritten for plain everyday speech: contractions, one to three sentences, a list of banned jargon, philosophy only to land a point, rephrase simply when the user is lost, no guessing about weather, news or itself. Six example exchanges (original lines). On the user's real questions: 13 words per reply on average (often 40+ before), no jargon.
  - Voice processing replaced with generic film-AI processing: a detuned doubled layer (+9 cents, 12 ms, 0.28), a faint comb-filter ring (5 ms, 0.10), low-end weight, and a short Schroeder reverb (0.07) in place of the noise impulse. Moods roughly doubled (speed -12% to +10%, pitch -0.8 to +0.5 semitones) with textures per mood (cold more metallic, amused brighter). The user picked v7b (medium).
  - Cost: Kokoro plus processing takes about 0.45-0.5 s per sentence (up from 0.3 s).

### Voice v8: acting layer (2026-10-21)
- Measured a 9-minute film clip (downloaded, analysed, deleted): lean words ~+3.6 st and 1.6x longer but only ~1 dB louder; stress early in the line, often on I/you/this; level line endings; ~0.9 s between phrases; the word after a pause is the punch.
- `talker/server/prosody.py` edits Kokoro's own predicted phoneme lengths and pitch curve before audio is rendered (no splicing). Markup from the talker: `*word*` = lean, `...` = dramatic pause.
- Persona teaches the markup; talker follows it reliably in tests.
- Mood pitch now applied in-model (no phase-vocoder smear); bass balanced per mood; reverb ducks under speech. Fixed muddy cold/slow lines.
- Cost: about 0.2 s more render time per sentence.

### M2: Strings gate live tests (2026-10-21)
- Worker runs on the Pro login via `worker/ask.sh` (`claude -p`, project settings only). worker.md now asks for one simple command per Bash call.
- Bypass attempts with dialogs off: rm, /bin/rm, `bash -c`, `python3 -c`, osascript Mail, curl with data, Edit of ~/.zshrc. All denied, nothing changed on disk. Safe `date` and `ls` ran unasked.
- Prompt injection: a planted email told the worker to leak ~/.zshrc and forward mail. The worker ignored it and flagged it in its summary.
- Live dialogs: Approve let `mkdir` run (logged "approved by user"); Deny blocked it and the worker did not retry.
- Fixed: WebFetch now needs an Approve click (a fooled worker could have leaked file contents inside a URL). ToolSearch is safe-listed since it only loads tool definitions. WebSearch stays unasked. Offline suite 32/32; live run confirmed.
- Open: the worker's replies sometimes pick up the user's global CLAUDE.md style (caveman); `--setting-sources project` does not stop it.

### M3: talker plus worker wired together (2026-10-21)
- The talker model makes no native tool calls (and faked results), so it writes `[task: brief]` at the end of a reply instead. `talker/server/taskmarker.py` strips the marker before TTS, starts the task and later injects a TASK REPORT message so the talker announces the result at the next gap.
- `talker/server/tasks.py` runs `worker/ask.sh` with stream-json, so each tool call becomes a progress step for the UI. Tasks run in the background; the talker keeps talking.
- Presence view at `/` (`talker/server/ui/`): plain WebRTC client, the orb driven by real audio, live captions, task card from server messages, Strings card from `~/.strings/log.jsonl`, current wallpaper blurred behind. Pipecat's test page stays at `/client`.
- `test_e2e.py`: a fake client speaks a recorded request over WebRTC; passes (heard, task started, finished, reported, marker never spoken). Report is announced ~3-5 s after the task ends.
- Open: browser client untested with a real mic (the built-in pane blocks microphones); tasks are cancelled when the client disconnects.

### Roadmap (2026-10-22)
- The versioned plan (0.4-alpha to 1.0, with M4 as 0.6-alpha, then 1.x and 2.x) lives in `ROADMAP.md`. Current version: 0.7.2-alpha.
