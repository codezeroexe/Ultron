<p align="center">
  <img src="docs/media/banner.webp" alt="Ultron: a voice assistant that lives on your Mac and sends a legion of AI units to do the work" width="100%">
</p>

<p align="center">
  <img alt="version" src="https://img.shields.io/badge/version-0.19--alpha-FAC775?style=flat-square&labelColor=17171a">
  <img alt="platform" src="https://img.shields.io/badge/macOS-Apple%20silicon-9CC8F0?style=flat-square&labelColor=17171a">
  <img alt="status" src="https://img.shields.io/badge/status-alpha%2C%20Mac%20shakedown%20next-F09595?style=flat-square&labelColor=17171a">
</p>

---

## What is this?

Ultron is a voice assistant for the Mac, in the spirit of J.A.R.V.I.S. from the Iron Man films.

You press **⌥ Space** (or just say its name), a small orb drops out from under the MacBook's notch, and you just talk to it. It answers out loud, in character, usually in about a second. Small things it does on the spot: *"turn the brightness down"*, *"what's my battery at?"*, *"open Safari"*.

For real work (*"find the biggest files in my Downloads"*, *"read these release notes and tell me if I should update"*) it doesn't try to do everything itself. It **sends out a unit**: a separate AI worker that goes off, does the job in the background, and reports back. You keep talking while the units work. You can watch them orbit the orb as little amber satellites.

And because an assistant that can touch your computer should never act behind your back, every step a unit takes passes through a checkpoint called **Strings**. Reading a file is fine. Deleting one, sending something, or changing a setting means Ultron asks you first, and you answer with a click or just by saying *"yes"* or *"no"*.

## See it

> These screenshots show the 0.7.2 look. The notch design (0.15) replaces the corner orb; new screenshots come after the Mac shakedown.

<!-- TODO screenshots for 0.15+: notch resting / summoned / listening / speaking / needs you, full view grown from the notch, Routines, Memory, Settings (power modes) -->

<table>
<tr>
<td width="62%"><img src="docs/media/full-view.webp" alt="The full view: the orb, the conversation, the units at work, and every step they took"></td>
<td><b>The full view</b> (⌥ ⇧ Space)<br><br>The orb in the middle, the conversation underneath, and on the right: which units are out and what they're doing, every step they took (and whether you had to approve it), and the quick changes Ultron made to your Mac.<br><br><sub>Shown with demo data.</sub></td>
</tr>
<tr>
<td><img src="docs/media/bubble.webp" alt="The mini orb with its caption bubble, then a permission request answered by voice"></td>
<td><b>The mini orb</b><br><br>Most of the time Ultron is just this small orb. What it says appears beside it, word by word as it speaks. When a unit needs permission, the same bubble becomes the question.</td>
</tr>
<tr>
<td align="center"><img src="docs/media/legion.webp" alt="The orb with units out: amber patches and satellites" width="300"></td>
<td><b>The Legion on the orb</b><br><br>Each unit shows up as an amber patch on the globe with a satellite circling it. It turns blue when it's waiting for you, flashes and sinks into the core when it's done, and breaks off grey if it fails or you said no.</td>
</tr>
<tr>
<td><img src="docs/media/permission.webp" alt="A unit asks to delete files; the answer is no"></td>
<td><b>Asking first</b><br><br>Who's asking, what it wants to do, and the exact detail. Deny, allow once, or (for low-risk kinds of things) always allow. No answer within two minutes means no. Deleting files asks every time; here the answer is no, and the unit stands down.</td>
</tr>
</table>

## How it works

<p align="center"><img src="docs/media/how-it-works.svg" alt="You talk to Ultron on your Mac; it does quick things itself and sends units for real work, through the Strings checkpoint" width="100%"></p>

Ultron is split into two halves on purpose:

- **The part you talk to lives entirely on your Mac.** Listening, understanding, thinking of a reply and speaking it all happen on your own machine, with no internet needed. That keeps it fast, private and free to run all day. Quick actions like volume or brightness work offline too.
- **The part that does the heavy lifting is Claude**, Anthropic's AI. Each unit is a fresh Claude worker with one job. Units come in three sizes, and Ultron always starts with the smallest and cheapest. If a job really needs more muscle, Ultron asks before sending a **Squad** or the full **Legion**.

When you're offline, Ultron still talks and still handles quick actions. It just tells you the units can't go out.

## Why "Strings"?

In the film, Ultron's big line is that there are no strings on him. This one has strings, on purpose.

Strings is a gate that every action a unit tries must pass. Things that only look (listing files, reading the battery level) go straight through. Anything that changes, sends, deletes or spends asks you first, and some things (like deleting, or sending a message) ask **every time**, no matter what you said before. If anything about the gate itself goes wrong, the answer is no.

It's tested with a 66-case suite of things that should and shouldn't get through, plus checks that a unit can't approve its own request: the "yes" has to come from you, by click or in your own voice, never from Ultron or from something a unit read on a web page.

## Where it came from

I wanted the assistant from the films: one you talk to like a person, with a bit of personality, that actually gets things done on your computer, not a chatbot in a browser tab.

Three things shaped how it's built:

1. **It has to feel instant.** Waiting three seconds for a reply kills the illusion. So the conversation runs on a small AI model on the Mac itself, and the target is a reply in under one second.
2. **It shouldn't burn money.** Powerful AI is expensive, so the big models only come out when they're needed, and only after asking.
3. **It must never surprise me.** An assistant with access to my files is only useful if I trust it. Hence Strings, and the rule that permission is always visible, never voice-only.

The name: for a while it was going to be **Prometheus**, the figure from Greek myth who stole fire from the gods and handed it to humans, which felt right for something that brings godlike AI down to your desk. (Its Stark-style backronym: **P**ersonal **R**obot **O**f **M**ine, **E**xtremely **T**alkative, **H**andles **E**rrands, **U**sually **S**ober.) Ultron won because of the Strings joke.

## Where it is now: 0.19-alpha

0.1 to 0.7.2 run daily on a MacBook Air. 0.7.3 to 0.19 are built and self-tested, and are being tried on the Mac now (0.13, the shakedown). *Alpha* means it works, but it's still being tuned and things can break.

| Version | What it added | On the Mac |
|---|---|---|
| 0.1 to 0.7.2 | Talking, Strings, units and the Legion, the orb, quick Mac actions, the caption bubble, the full view | in daily use |
| 0.7.3 | Speed pass: Gemma 4 E2B talker, about 1.2 to 1.4 s per reply | measured |
| 0.7.4 | **Personalities:** Ultron, JARVIS and FRIDAY, each with its own voice, manner and orb | tried |
| 0.8 to 0.8.2 | **Device control, your data, helpers:** Wi-Fi, Bluetooth, Night Shift, lock; calendar, reminders, mail, contacts, notes, files; weather, news, maths, timers in the Clock app, dictionary, travel time. Offline where it can be | to test |
| 0.9 to 0.9.2 | **Decision layer, who's talking, local units:** answers only when addressed, typed input, small jobs done on the Mac, repeated jobs saved as scripts | router measured |
| 0.10 | **App control** through Accessibility, asking before any change | to test |
| 0.11 | **Memory:** learns your name, people and habits overnight; "what do you know about me", "forget" | to test |
| 0.12 | **Routines:** morning briefing at the first unlock, digests, routines set by voice | to test |
| 0.13 | **Shakedown:** one script tests everything on the Mac (`talker/shakedown.sh`) | now |
| 0.14 | **Power-aware:** Plugged in, Balanced and Saver modes, the model sleeps when idle in Saver, quiet during calls, "what did you hear today" | to test |
| 0.15 | **The notch:** the orb drops out from under the notch, captions and approvals come out of it, the full view grows from it | to test |
| 0.16 | **Knows what you're looking at:** "summarise this", "remind me about this page"; **undo** the last change | to test |
| 0.17 | **In your apps:** "Ask Ultron About This" in the right-click Services menu, `ultron://` links, writing help on selected text | to test |
| 0.18 | **Messages and small proactive help:** read and send texts (sending always asks); battery, disk, leave-now and backup lines | to test |
| 0.19 | **Apple's on-device model, tried** for the decision layer, against the current one | to measure |

Also built early: phone approvals (1.1), usage stats (1.3), crash recovery (1.4).

## Roadmap

Nothing here is final. Versions are themes, and they move when something more useful comes up. Ultron is **local first** and **laptop first**: what the Mac can do by itself it does offline, nothing heavy runs on battery, and nothing draws when idle. Claude is kept for the heavy jobs.

<p align="center"><img src="docs/media/roadmap.svg" alt="Roadmap image (from the 0.7.2 plan; to be redrawn)" width="100%"></p>

<sub>The roadmap image above is from the earlier plan and will be redrawn with the new screenshots.</sub>

| Version | What you get |
|---|---|
| 0.20-beta | Two weeks of real daily use. It has to earn its place |
| 1.0 | Shipped when it passes that test |
| 1.2 | Works without headphones (echo cancellation) |
| 1.5 | Meeting notes, plugged in only: a call transcribed locally, action items to Reminders |
| 1.6 | Search your files by meaning, indexed while plugged in |
| 2.0, 2.1 | Phone calls to Ultron, a custom voice |
| 3.0 to 6.0 | Far future, not planned: other AI workers (Codex, Gemini), Windows, Apple's on-device model as the talker, a native core |

How each version will be built: [docs/version-guide.md](docs/version-guide.md). The detailed plan lives in [ROADMAP.md](ROADMAP.md).

## Under the hood

For the curious, here's what each part runs on.

| Part | What it does | Built with |
|---|---|---|
| Ears | Hears speech, decides when you've finished talking | [Silero VAD](https://github.com/snakers4/silero-vad), [Smart Turn v2](https://github.com/pipecat-ai/smart-turn), [Whisper](https://github.com/openai/whisper) (small, on [MLX](https://github.com/ml-explore/mlx)) |
| Mind | Holds the conversation, in character | Gemma 4 E2B on [llama.cpp](https://github.com/ggml-org/llama.cpp)'s `llama-server` |
| Voice | Speaks the reply; a radio-filtered second voice for units | [Kokoro](https://huggingface.co/hexgrad/Kokoro-82M) (82M) on MLX |
| Wiring | Streams audio in and out in real time | [Pipecat](https://github.com/pipecat-ai/pipecat), WebRTC, FastAPI |
| Units | Do the actual work, in the background | [Claude Code](https://docs.anthropic.com/en/docs/claude-code) (`claude -p`): Haiku for units, Sonnet for squads, Opus for the Legion |
| Strings | Checks every unit action, asks you when needed | A Claude Code `PreToolUse` hook in Python |
| The orb | The menu-bar app, the notch, hotkeys, caption bubble, Services menu, `ultron://` links | Swift, AppKit, Liquid Glass, WebKit |
| Mac reach | Calendar, reminders, contacts, Accessibility, the mic and camera in use, Apple's on-device model | `ultronctl`, a small Swift tool (EventKit, Contacts, Vision, MapKit, CoreAudio, Foundation Models) |
| The visuals | The particle orb and the full view | Plain HTML, Canvas 2D and JavaScript, no framework |

**Repository layout**

```
talker/   the voice: Pipecat pipeline, persona, quick actions, the orb page (talker/server/ui)
worker/   the units: Claude worker setup and the Strings gate (worker/.claude/hooks/strings.py)
mac/      the menu-bar app (Swift)
plans/    the plan for each version
docs/     images for this page
```

## Trying it

This is a personal project in alpha, so setup is hands-on. You'll need:

- A Mac with Apple silicon (M1 or later)
- [`llama-server`](https://github.com/ggml-org/llama.cpp) with a Gemma 4 E2B model file (`talker/download_models.sh E2B`)
- Python with [uv](https://github.com/astral-sh/uv)
- [Claude Code](https://docs.anthropic.com/en/docs/claude-code), signed in, for the units
- Xcode Command Line Tools, to build the orb app
- macOS 26 (the app targets it; Apple's on-device model needs Apple Intelligence on)

Then start the voice with `talker/run.sh`, and build and open the app as described in [mac/README.md](mac/README.md). Once built, the menu-bar app starts the voice by itself. To check everything on your Mac in one go: `talker/shakedown.sh` (add `--live` with Ultron running).

## Credits

**Thanks to [Kwindla Kramer](https://github.com/kwindla)**: Ultron's voice pipeline (`talker/`) started as a fork of his [macos-local-voice-agents](https://github.com/kwindla/macos-local-voice-agents), the Pipecat example of a fully local voice agent on macOS (forked at upstream commit `bc41d13`). The parts that come from it remain his work, under his terms. Ultron also stands on [Pipecat](https://github.com/pipecat-ai/pipecat) and the open models listed above.

Not affiliated with Marvel or Anthropic. The name is a nod, not a claim.
