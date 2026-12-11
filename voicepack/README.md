# Voice pack: Shanthan's robot vacuum, in Ultron's voice

Scaffolding to turn 22 short lines into the numbered sound files a Dreame robot vacuum plays for each event
(`0.wav`, `7.wav` … `200.wav`), spoken in Ultron's own voice from this repo, then zipped.

| File | What it is |
|---|---|
| `lines.csv` | The 22 lines: `number`, `event` (when the robot plays it), `line` (the unhinged one, used by default) and `tame` (the original suggestion). Edit freely; leave a line empty to skip it. |
| `make_pack.py` | Speaks each line, cleans it up, writes `build/wav/<number>.wav` and `build/shanthan-voice-pack.zip`. |
| `engines.py` | The voices: `kokoro` (Ultron's live voice), `qwen` (the cloned voice), `kokoro-torch` (Windows), `tone` (placeholder). |
| `audio.py` | Clean-up to the robot's spec: mono, 24 kHz 16-bit WAV, under 0.2 s of silence each end, peak at -1 dB, length check. |
| `takes/` | Put `<number>.wav` here (a better take, or a recording) to use it instead of generating that line. |
| `test_pack.py` | Dry run with placeholder tones; no model needed. |

Duplicate numbers (10 to 137, 12 to 143 and so on) are not made here; whoever loads the pack copies them.

## On the Mac (Apple silicon)

Uses the talker's own env, so nothing new to install. From the repo root:

```sh
cd talker/server
uv run python ../../voicepack/make_pack.py              # Ultron's live voice (Kokoro, am_michael + am_onyx)
uv run python ../../voicepack/make_pack.py --only 40,98 # redo two lines, keep the rest
uv run python ../../voicepack/make_pack.py --column tame
```

Add `HF_HUB_OFFLINE=1` in front once the Kokoro model is cached (it is if Ultron has run). The voice is exactly
the one he talks in: same blend, same calm-delivery layer (`...` becomes a pause), same light robot and room colour.
`ULTRON_VOICE=bm_george uv run ...` tries another Kokoro voice.

The cloned voice (from `talker/tts/ref_v1d.wav`, Qwen3-TTS) is richer and too slow for live talk, but fine here:

```sh
(cd ../tts && uv sync)   # once
uv run python ../../voicepack/make_pack.py --engine qwen
```

## On Windows

```powershell
py -3.12 -m venv .venv
.venv\Scripts\pip install -r voicepack\requirements-windows.txt
.venv\Scripts\python voicepack\make_pack.py --engine kokoro-torch
```

This is the same Kokoro voices on PyTorch with the same robot and room colour, minus the small in-model pitch
drop and the `...` pause timing (those need MLX). If some words come out wrong, installing
[espeak-ng](https://github.com/espeak-ng/espeak-ng/releases) may help.

## Check the pipeline without a voice

```sh
python voicepack/test_pack.py    # needs only numpy and scipy
```

## Reading the output

Each line prints its length, peak, silence at each end and a status: `ok` (1-5 s), `short` (under 1 s),
`long` (5-7 s, allowed) or `TOO LONG` (over 7 s, left out of the zip; shorten the line or its `...` pauses).
`build/raw/` keeps the untouched engine output for comparison. Send `build/shanthan-voice-pack.zip`.
