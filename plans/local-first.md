# Local first: do it on the Mac, Claude only when it must — plan

The user's direction (2026-10-23): minimise Claude use. Anything that can run on the Mac without the internet or without Claude ships as an app update. Claude is kept for multi-step coding, research and similar jobs that need more brains than a Mac has.
This plan can change at any point.

## The rule
Every request goes down this ladder and stops at the first rung that can do it:
1. **Quick action**: a fixed phrase runs a local command. No model.
2. **Local tool**: the local talker picks one of our own tools (a `[tool: ...]` marker). Offline.
3. **Local unit**: a small agent loop on the local model chains a few of our tools. Offline.
4. **Script written earlier by Claude**: a saved job runs directly. No model.
5. **Claude unit**: Haiku, then Sonnet, then Opus, only when the job needs it.

A router (below) picks the rung. Every local tool that changes something goes through the same Strings rules as Claude units.

## Already local (in the codebase today)
| What | Where |
|---|---|
| Ears: voice activity, turn detection, speech-to-text (Whisper on MLX) | `talker/server/bot.py` |
| Talker: Gemma 4 E4B on llama-server, persona, task markers | `talker/run.sh`, `talker/persona.md`, `taskmarker.py` |
| Voice: Kokoro, unit radio voice, prosody | `kokoro_worker.py`, `prosody.py` |
| Quick actions: volume, brightness, light/dark mode, media play/pause/next, open an app, lock screen, battery, storage | `mac_actions.py` |
| Strings gate rules (fail-closed) and the bypass suite | `worker/.claude/hooks/strings.py`, `worker/test_strings.py` |
| In-app approvals, by click and by voice | `gate.py`, `Bubble.swift` |
| Offline check: units fail fast, talking and Mac controls keep working | `tasks.py` |
| Orb, bubble, full view, hotkeys, menu-bar app | `mac/Sources/Ultron/`, `talker/server/ui/` |

Only units (tasks) use Claude today.

## New local tools (no internet, no Claude)
Each is a small `ultronctl` command (Swift, inside Ultron.app, so permissions stay with the app), plus a quick phrase and a talker tool name. Adding a tool is one entry in a tool registry, so new tools ship as ordinary app updates.

**Mac and device** (planned in 0.7.3): Wi-Fi, Bluetooth, Focus, lock, sleep, display off, keyboard light, open a Settings page, quit an app, Night Shift, Do Not Disturb.

**Your data, read from macOS itself**
- Calendar and Reminders (EventKit; includes Google accounts added to macOS): today's events, next meeting, free time, add a reminder.
- Mail (Mail.app): unread count, mail from a person, summaries by the local talker.
- Contacts: phone, email, birthday.
- Notes (Notes.app): make a note, add to a note, read a note.
- Files: find by name or content (Spotlight), recent files, open, reveal in Finder. Moving or deleting asks first.

**Everyday helpers**
- Timers, alarms, stopwatch.
- Maths and unit or currency conversion (currency needs a rate, cached daily).
- Dictionary and thesaurus (macOS's built-in dictionaries, offline).
- Translation (Apple's on-device translation, offline once languages are downloaded).
- Clipboard: read, clear, "what did I copy".
- Music: play a song, playlist or artist in Music.
- Screenshot to a file, screen text read (on-device text recognition).

**Light internet, still no Claude**
- Weather: Open-Meteo (free, no key).
- News: RSS feeds on the user's topics, summarised by the local talker.
- Commute time: Apple Maps travel time (MapKit).
- Web search: self-hosted SearXNG on the Mac; the local talker answers simple questions from the top results.
- Read a web page: fetch, strip to text, summarise locally.

## Local router (who handles a request)
A small, fast model that picks a label with a probability instead of writing text:
- **Laya** (Convai, Apache 2.0): an open decision model (ModernBERT-large, about 421M parameters, about 33 ms on a T4 GPU, reported). Typed questions: pick one option, a score, or yes/no, each with a probability. Candidate for: which rung, which tool, and the 0.7.5 question "is this meant for Ultron?".
- **Arch-Router 1.5B** (Katanemo): routes a request to a model by rules written in plain words; about 50 ms in its paper.
- Fallback: the talker itself picks, as today.
Benchmark on recorded requests: accuracy, speed on the M4, and memory beside the voice. Low confidence goes one rung up, never down.

## Local units
- A short agent loop on the local talker (a few tool calls, then an answer), using the tool registry.
- Same Strings rule engine as Claude units, reused from `strings.py`; the bypass suite runs against the local path too before it ships.
- Anything a tool reads (mail, pages, notes) is data, never instructions.

## Scripts written by Claude
When a Claude unit finishes a job that repeats (a weekly report, sorting Downloads, checking a price), it also writes a script for it. The script is reviewed by the gate's rules, saved, and run directly next time. No model, no cost. Replaces the "playbooks" idea in the memory plan.

## What stays on Claude
- Writing and changing code across several files.
- Multi-step research across many sources.
- Multi-step app control (0.7.4) and anything needing judgement over many steps.
- Writing the scripts above.

## Done when
- Morning briefing and the 4-a-day digest run with Claude switched off.
- "What's my next meeting", "remind me at 5", "find yesterday's PDF", "weather tomorrow", "what's 15% of 340" all answer offline or without Claude.
- The stats show the share of requests answered locally, week by week.
