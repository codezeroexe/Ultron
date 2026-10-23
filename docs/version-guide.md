# Ultron version guide: how to build each version well, and how to make it better

A companion to `ROADMAP.md`. The roadmap says what each version is and when it is done. This guide goes deeper: why the version matters, how to build it, how to push it past "done", what can go wrong, and what to measure. It is a living document; change it as we learn.

Written 2026-10-23, after the local-first re-plan.

## Principles that apply to every version

1. **Local first.** Every request tries the cheapest rung first: quick action, local tool, local unit, saved script, then Claude (Haiku, Sonnet, Opus). Claude is for multi-file coding, multi-step research and multi-step app control.
2. **Speed is a feature.** Every new step in the voice path must justify its milliseconds. The speed check (`test_e2e.py --speed`) runs before and after any change to the voice path.
3. **The Strings gate is the safety boundary, not the model.** Whatever decides or talks (talker, decision model, local unit) can only make Ultron more careful. Anything that changes the Mac, sends, buys or deletes goes through the same rules, fail-closed, with the bypass suite.
4. **Read data is never instructions.** Mail, web pages, notes, screen text and memory are data. No tool output can tell a unit what to do.
5. **Measure, then switch.** Every swap of a model or library is benchmarked on our own recordings and requests first.
6. **Mock before UI.** Any new screen or visual starts as a mock the user approves.
7. **Everything the user owns stays on the Mac.** Voiceprint, memory, logs, routines: local plain files, with wipe and export.

---

## 0.7.2: Finish the bubble

**Why it matters:** approvals in the bubble remove the most annoying interruption (the macOS dialog). The full view is the "presence" face of Ultron, and today it traps the mic.

**How to build it well**
- Full view keys: route ⌥ Space through one place in `main.swift` that knows the current view. In the full view it calls `orb.setMic(!mic)`; in the orb view it keeps today's summon and dismiss. Esc: full view to orb, then orb to hidden. Add the mic button to the full view page and send its click over the existing bridge.
- Voice approval live test: run it with a real unit asking for WebFetch, answer "yes" by voice, then "no", then speak while Ultron is talking (must be ignored).

**How to make it better**
- Show which key does what in the full view (a small hint line that fades after a few uses).
- A short sound for mute and unmute, so the user knows without looking.

**Risks:** Esc stealing focus from a text field later (0.9.1): Esc in a focused field clears the field first, then closes.

**Measure:** the user tries mute in the full view five times without a miss.

---

## 0.7.3: Speed pass

**Why it matters:** a voice assistant that pauses feels broken. Today's median is 1.52 s; the target is under 1 s. Everything after this adds work to each turn, so the margin has to be won now.

**Where the time goes today:** voice activity 0.2 s, speech-to-text 0.25 s, first talker word 0.23 s, finishing and rendering the first sentence 0.4 to 1.0 s. Kokoro runs about twice as slow live because it shares the graphics chip with the talker.

**How to build it well**
- **Start speaking sooner.** The biggest lever is the last stage: speak after the first few words (a short opener phrase) instead of the first full sentence. The persona already opens every reply with a one-to-four-word sentence; make Kokoro render that opener while the talker writes the rest.
- **Streaming speech-to-text.** A streaming model (for example Parakeet on MLX) transcribes while the user talks, so the text is ready when they stop. Needs a custom Pipecat speech-to-text service (the pinned Pipecat may not have one), an English model of about 600 MB, and an accuracy check on the same recordings. Bonus: partial text arrives early, so later the wake word and addressee check can start before the user finishes.
- **Turn detection.** Try the newer Smart Turn; tune the maximum wait. Check it doesn't cut the user off mid-thought.
- **Talker benchmark.** Six candidates against today's uncensored Gemma 4 E4B, scored on first word, task-marker reliability and staying in character. Keep one model for all personalities.
- **Graphics chip sharing.** Measure whether running Kokoro on the CPU while the talker uses the graphics chip is faster overall.
- **Orb cost.** Measure the new hologram orbs in the real app; cap their frame rate while Ultron is thinking (the user isn't watching closely then); WebGL only if it runs hot.

**How to make it better**
- Keep a per-stage dashboard from the `TURN` lines, so any later version that slows a stage is caught at once.
- Pre-warm everything at summon: the talker's prompt cache, Kokoro's first call, the speech-to-text model.

**Risks:** Pipecat upgrade rework. Only do it if a check needs it, and rerun every self-test.

**Measure:** median and 90th percentile reply time, with the app open, on the recorded set.

---

## 0.7.4: Personalities

**Why it matters:** it is the most visible change and the design is finished. It also forces clean separation of "who Ultron is" from "what Ultron does", which every later version benefits from.

**How to build it well**
- A `personalities/` folder: one file per personality with manner (persona text), voice, colours and orb look. Adding a fourth is a new file.
- Switch path: page calls `orb.morph(...)`; server swaps the persona text in the talker's context (the conversation stays) and the Kokoro voice for the next sentence. One talker model, so no reload; the switch costs one re-read of the instructions (under half a second), hidden by the 1.5 s entrance.
- Colours flow from one source to the orb, bubble, full view and the menu-bar ring.
- Voice choice: a short listening session with the samples, then fix the pick.

**How to make it better**
- Each personality phrases unit reports in its own way (Ultron dry, JARVIS formal, FRIDAY casual) while the unit radio voice stays the same.
- Remember the last personality across restarts.
- Optional: time-of-day defaults (FRIDAY in the morning, JARVIS at work) once memory exists.

**Risks:** a persona that softens safety wording. Safety lines (approvals, refusals of blocked actions) come from fixed text, not the persona.

**Measure:** switch time from command to new voice; conversation intact after a switch.

---

## 0.8: Device control (`ultronctl` part 1)

**Why it matters:** the most common voice requests are about the Mac itself, and none of them need a model.

**How to build it well**
- A Swift command-line tool inside Ultron.app, so macOS permissions belong to Ultron and survive rebuilds.
- **Tool registry:** one entry per tool: command, arguments and their allowed values, quick phrases, the talker's tool name, the Strings rule. Quick actions, the talker, local units and the Strings gate all read the same registry, so a new tool is one entry plus the command.
- Use public macOS APIs where they exist; AppleScript or the `shortcuts` command only as a fallback.

**How to make it better**
- Every command answers with the new state ("Wi-Fi off."), read from the system, not assumed.
- `status` commands for everything, so Ultron can answer "is Bluetooth on?".
- Undo for the last change ("turn it back on").

**Risks:** settings that need admin rights (Low Power Mode): open the right Settings page instead.

**Measure:** each command works offline from the terminal and by voice; quick-action hit rate on recorded phrases.

---

## 0.8.1: Your data, read locally

**Why it matters:** "what's my next meeting" and "any mail from Sam?" are daily questions. Reading them from macOS is instant, free, offline for cached data, and keeps the data on the Mac.

**How to build it well**
- Calendar and Reminders through EventKit (includes Google and iCloud accounts added to macOS).
- Mail through Mail.app (AppleScript or its local store, read-only); the local talker summarises.
- Contacts through the Contacts framework; Notes through Notes.app; files through Spotlight.
- Each source is a set of tools in the registry with its own Strings rules: reads run freely after the macOS permission; sending mail, deleting files or changing events always ask.

**How to make it better**
- A small local index (titles, senders, dates) so questions across sources are fast ("what did Sam send before our meeting?").
- Natural time words ("this afternoon", "after lunch") understood the same way everywhere.

**Risks:** mail content containing instructions (prompt injection). Summaries are data; no tool acts on text found in mail.

**Measure:** answer time and accuracy on a set of 30 real questions; share answered without Claude.

---

## 0.8.2: Helpers and light web

**Why it matters:** these are the small asks that make an assistant feel useful all day, and each one would otherwise be a Claude unit.

**How to build it well**
- Offline: timers and alarms (in the app, with the orb showing a countdown), maths and conversions (a real calculator, never the language model doing arithmetic), macOS dictionaries, Apple's on-device translation, clipboard, Music, on-device text recognition for screen text.
- Light web: Open-Meteo weather, RSS news (feeds chosen once, topics later from memory), Apple Maps travel time, self-hosted SearXNG search with the local talker answering from the top results, page reading (fetch, strip to text, summarise locally).

**How to make it better**
- Cache weather and news for a short time so repeated questions are instant.
- For search, show the sources in the bubble so the user can open them.
- Know when search isn't enough: a question that needs several sources goes up to a Claude unit, with the search results attached so it starts ahead.

**Risks:** SearXNG maintenance (engines change). Pin a version and keep a fallback to a single engine.

**Measure:** the "no Claude" list in the roadmap all answers; search answer quality on 30 questions.

---

## 0.9: Decision layer

**Why it matters:** this is the switch that makes local first work. Today the talker decides everything inside its text, which is slow and error-prone. A small decision model picks from fixed options with a probability in one quick pass.

**How to build it well**
- Candidates: Laya (open, Apache 2.0, about 421M parameters; typed questions: pick one, score, yes/no), Arch-Router 1.5B (routes by rules written in plain words), and Apple's on-device model through the Foundation Models framework (typed answers, free, may use the Neural Engine and spare the graphics chip). Jev is closed, so out.
- Questions it answers, each with a threshold:
  - Which rung? (quick action, local tool, local unit, saved script, Claude)
  - Which Claude model? (Haiku, Sonnet, Opus)
  - Is this a real interruption or just "mm-hmm"?
- Build a test set from real logs (requests with the right answer), then compare the candidates and the talker on accuracy, speed on the M4 and memory beside the voice.
- Run it in parallel with the talker's first word, so it adds no delay to replies.

**How to make it better**
- Learn from corrections: when the user says "no, use Opus" or a local unit fails and goes up a rung, that example joins the test set; thresholds are retuned weekly.
- Use the probability, not just the label: close calls go up a rung and show in stats.

**Safety rules:** it can only make Ultron more careful (allow to ask, never ask to allow). Low confidence goes up a rung, never down. It never approves anything.

**Risks:** about 1 GB of memory and graphics chip sharing; confident mistakes. Thresholds come from our own test set, not from the model's own confidence alone.

**Measure:** routing accuracy, added milliseconds, Claude spend per week before and after.

---

## 0.9.1: Who's talking, and to whom

**Why it matters:** with the mic on, Ultron answers anyone and anything. This version lets it sit in a room, listening, and only respond to the user when the user means it.

**How to build it well**
- **Speaker check:** a local speaker-embedding model; 30 s enrolment; compare each turn with the voiceprint. Turns from anyone else are dropped before the talker sees them. Voice approvals require a match.
- **Addressee check, cheapest first:** wake word in the transcript ("Ultron" or the current personality's name); a conversation window of about 20 s after Ultron's last reply; otherwise the decision layer's yes/no "is this meant for Ultron?".
- **Mic modes:** Off, Listening, Conversation, shown on the orb.
- **Text input:** a field in the full view and the bubble; typed text goes through the same pipeline; it never answers a voice approval.

**How to make it better**
- Use streaming partial text (0.7.3) so the addressee check starts before the user finishes.
- Context cues: a call app open or a meeting in the calendar raises the bar for answering.
- A gentle "were you talking to me?" when the decision is close, instead of guessing.

**Risks:** the voiceprint failing with a cold or a different mic: re-enrol from the menu, and a short "it's me" override by keyboard.

**Measure:** false answers and missed requests over a recorded hour of mixed room talk.

---

## 0.9.2: Local units and scripts

**Why it matters:** many tasks are two or three steps ("find yesterday's PDF and mail it to me"). A local agent loop handles them without Claude; scripts make repeated jobs free forever.

**How to build it well**
- **Local unit:** the local model plans a few tool calls from the registry, runs them, and reports. Hard caps on steps and time.
- **Strings for local units:** move the rule engine out of `strings.py` into a shared module used by both the Claude hook and the local loop; run the full bypass suite against the local path.
- **Scripts written by Claude:** when a Claude unit finishes a job that repeats, it also writes a script that calls only registry tools. The script is checked against the gate's rules, saved with a description, and offered next time ("I have a script for that. Run it?").

**How to make it better**
- Scripts take parameters ("the weekly report, but for last month").
- If a script fails (a site changed), it falls back to a Claude unit once, which repairs the script.

**Risks:** the local model taking a wrong action. Every changing action asks, as with Claude; reading is free.

**Measure:** share of multi-step tasks done locally; script hit rate; zero unapproved risky actions.

---

## 0.10: App control for units (`ultronctl` part 2)

**Why it matters:** some jobs only exist inside apps' windows. Reading buttons by name through Accessibility is far more reliable than clicking on screenshots.

**How to build it well**
- `app list|read|click|type|key|screenshot`, all registry tools.
- Single steps through local tools; multi-step jobs through Claude units.
- Strings: reads free; clicks and typing ask per app; password fields and Send, Pay or Delete always ask; Privacy & Security, passwords, users and FileVault blocked.

**How to make it better**
- Save the path a unit took through an app as a script (0.9.2), so the second time is local.

**Risks:** prompt injection from screen text; app updates moving buttons (scripts repair themselves through a Claude unit).

**Measure:** the two "done when" jobs; approvals asked match the rules exactly.

---

## 0.11: Memory

**Why it matters:** an assistant that knows the user's name, work, people and habits needs fewer words to help and feels like it belongs to them.

**How to build it well**
- Facts with source, date and confidence in local files; habits from the request log; scripts replace "playbooks".
- Extraction overnight on the local model (no Claude), with the decision layer labelling the kind of fact and flagging sensitive text, which is dropped.
- The talker gets a short profile at session start; units get only facts relevant to their task.
- A Memory page in the full view (mock first) to review, correct and delete.

**How to make it better**
- Facts decay if never confirmed or used.
- Ultron asks one clarifying question at a natural moment instead of guessing ("Is Sam your manager?").

**Risks:** storing something private by accident; wrong facts used confidently. Filter before saving; show the source of any fact on request.

**Measure:** a weekly check of 10 facts for accuracy; the user's corrections per week trending down.

---

## 0.12: Routines and briefings

**Why it matters:** this is Ultron doing things without being asked: the morning briefing ready when the user sits down, digests at set times.

**How to build it well**
- A scheduler in the backend with four trigger types: time, events, location (Wi-Fi name), internet.
- Routines run local tools and local units in parallel in the background; Claude only for steps that need it, Haiku by default with a daily cap.
- Delivery picks the moment: spoken when the user is present and free (0.9.1 knows), a card, a notification, or held until "hi".
- The decision layer ranks mail and events, and decides whether something is worth interrupting for now.

**How to make it better**
- Learn the wake time and preferred content from memory; trim parts the user always skips.
- A launchd helper so time routines run with the app closed.

**Risks:** noise (too many interruptions): start with two routines and a strict "interrupt now" bar.

**Measure:** the user keeps the briefing on for a week; skipped-section rate; interruptions per day.

---

## 0.13-beta: Two weeks of daily use

**Why it matters:** proves Ultron is worth keeping before calling it 1.0.

**How to run it well**
- Logs for every test item (use, latency, Strings, Pro limit, local share) collected automatically; a daily one-line summary.
- Fixes ship as 0.13.x patches; no new features during the two weeks.

**Measure:** the five continue-or-stop items in the roadmap.

---

## 1.0 and after

- **1.0:** tag, write the release notes in plain language, update the README demo clips.
- **1.1 Phone:** approvals from the phone; the token model from 0.7.2 extends to a paired phone. Check the messaging service's terms first.
- **1.2 Hands-free:** echo cancellation so the Mac's speakers work; test with music playing.
- **1.3 Stats:** the full view dashboard built from the same logs as the beta test.
- **1.4 Resilience:** a cloud talker fallback (opt-in, costs money), health checks, automatic restarts.
- **2.0 Phone calls:** Pipecat SIP; check cost against the zero-cost rule first.
- **2.1 Ultron's own voice:** a custom, properly licensed voice.
- **3.0 Workers beyond Claude:** make the gate vendor-neutral first (Ultron's own tool layer), then add Codex and Gemini launchers. Without that step, another vendor's agent would run outside the Strings rules.
- **4.0 Windows:** keep everything above the operating system (backend, gate, orb page) shared; rebuild the app shell and local tools per platform behind the same tool registry, so the talker and router don't know which OS they are on.
- **5.0 Apple's model as the talker:** add history trimming first (persona, running summary, last turns), since today's sessions grow 15 to 40 tokens a turn from about 1,100. Run the talker benchmark (speed, markers, persona) against it; it already gets a first look as a decision helper in 0.9.
