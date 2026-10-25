#!/usr/bin/env python3
"""
Standalone Kokoro TTS worker process.

This worker runs in complete isolation to avoid Metal threading conflicts.
It communicates via JSON over stdin/stdout.

Usage:
    python kokoro_worker.py

Commands:
    {"cmd": "init", "model": "mlx-community/Kokoro-82M-bf16", "voice": "af_heart"}
    {"cmd": "generate", "text": "Hello world"}
"""

import re
import sys
import json
import base64
import traceback
import numpy as np
import prosody
from scipy.signal import butter, lfilter, sosfilt

# Clean, unprocessed voice: no pitch shift, reverb, doubling or saturation. Only a light presence lift
# and a fixed loudness. Depth comes from the voice choice and a tiny in-model pitch drop (prosody.py).
SR = 24000
PRESENCE = 0.15  # 1-4 kHz lift (fraction added); consonant clarity
GAIN = 2.5  # fixed for every sentence (Kokoro peaks ~0.25)
PEAK = 0.95  # only ever scales down, to stay clear of clipping
DEPTH_ST = -0.7  # whole-voice pitch offset, in the model
GAP_SECS = 0.55  # space after every sentence (reverb tail rings in the first TAIL_SECS, then true silence for caption sync)
_PRESENCE = butter(2, [1000, 4000], "bandpass", fs=SR, output="sos")
_FADE = int(SR * 0.005)

# Light "machine" colour, kept low so words stay clear. Either can be 0.
ROBOT = 0.2  # level of a detuned, slightly delayed double plus a faint metallic ring
ROOM = 0.2  # level of a short reverb that ducks while words are spoken and rings in the gaps
TAIL_SECS = 0.4  # reverb ring after the last word; counted inside the sentence gap
DUCK = 0.4  # how much the reverb drops while words are spoken (0 = never, 1 = fully)
DECAY = 0.8  # reverb comb feedback; higher rings longer
_ROOM_BAND = butter(2, [300, 3500], "bandpass", fs=SR, output="sos")  # no boomy lows in the reverb
_ENV = butter(2, 8, "lowpass", fs=SR, output="sos")

# Mood tag at the start of a reply: speed only (delivery is monotone). A sentence without a tag keeps the
# previous mood (Pipecat sends one sentence at a time), so speed only shifts between replies.
MOODS = {"calm": 1.0, "slow": 1.0, "cold": 1.0, "amused": 1.0, "quick": 1.0, "unit": 1.0}  # no emotion: tags parse, delivery never changes
TAG = re.compile(r"\[(\w+)\]\s*")
RANGE = 0.85  # pitch movement slightly under natural
SENT = re.compile(r"(?<=[.!?])\s+(?=\S)")


# [unit] voice: a different speaker from Ultron, through a radio. Its own Kokoro voice (female, crisp), a little
# higher and flatter, band-passed like a radio, ring-modulated and lightly bit-crushed, then levelled up so it is
# not quieter than Ultron. A 0.5 s pause follows so Ultron's reply starts clearly after it.
UNIT_VOICE = "af_nova"
UNIT_ST = 2.0  # pitch up, semitones
UNIT_RANGE = 0.4  # flatter pitch movement
UNIT_RING_HZ, UNIT_RING = 140.0, 0.5  # ring-mod carrier and wet level
UNIT_CRUSH = 0.25  # share of the 6-bit crushed signal
UNIT_PEAK = 0.95  # level after processing
UNIT_GAP = 0.5  # seconds of silence before Ultron speaks
_UNIT_BP = butter(2, [450, 3400], "bandpass", fs=SR, output="sos")


def unit_voice(x):
    """Post-process for the unit voice: radio band, ring modulation, a little bit-crush, then level it up."""
    x = sosfilt(_UNIT_BP, x)
    ring = x * np.sin(2 * np.pi * UNIT_RING_HZ * np.arange(len(x)) / SR)
    x = (1 - UNIT_RING) * x + UNIT_RING * ring
    x = (1 - UNIT_CRUSH) * x + UNIT_CRUSH * np.round(x * 32) / 32
    peak = np.max(np.abs(x)) or 1.0
    return (x * (UNIT_PEAK / peak)).astype(np.float32)


def parse_mood(text, current="calm"):
    """Return (speakable text, mood name). Unknown or missing tag keeps `current`; tags are never spoken."""
    m = TAG.match(text.strip())
    mood = m.group(1).lower() if m and m.group(1).lower() in MOODS else current
    return TAG.sub("", text).replace("_", " ").replace("*", "").strip(), mood


def trim(x, thr=0.01, keep=int(SR * 0.02)):
    """Cut leading/trailing near-silence so the gap between sentences is exactly GAP_SECS."""
    idx = np.flatnonzero(np.abs(x) > thr)
    if not idx.size:
        return x
    return x[max(0, idx[0] - keep):idx[-1] + 1 + keep]


def _comb(x, ms, g):
    d = int(SR * ms / 1000)
    a = np.zeros(d + 1)
    a[0], a[d] = 1.0, -g
    return lfilter([1.0], a, x)


def _room(x):
    """Small Schroeder reverb (4 combs, 2 allpasses), band-limited."""
    wet = sum(_comb(x, ms, DECAY) for ms in (29.7, 37.1, 41.1, 43.7)) / 4
    for ms, g in ((5.0, 0.7), (1.7, 0.7)):
        d = int(SR * ms / 1000)
        b = np.zeros(d + 1); b[0], b[d] = -g, 1.0
        a = np.zeros(d + 1); a[0], a[d] = 1.0, -g
        wet = lfilter(b, a, wet)
    return sosfilt(_ROOM_BAND, wet)


def shape(audio, robot=None, room=None):
    robot, room = ROBOT if robot is None else robot, ROOM if room is None else room
    x = audio.astype(np.float32)
    if room:
        x = np.concatenate([x, np.zeros(int(SR * TAIL_SECS), np.float32)])
    if robot:
        r = 2 ** (8 / 1200)  # +8 cents
        dbl = np.interp(np.arange(len(x)) * r, np.arange(len(x)), x, right=0.0)
        d = int(SR * 0.010)
        x = x + robot * np.concatenate([np.zeros(d), dbl[:-d]])
        x = x + 0.4 * robot * (_comb(x, 5.0, 0.55) - x)
    if room:
        env = np.abs(sosfilt(_ENV, np.abs(x)))
        duck = 1 - DUCK * np.clip(env / (0.5 * env.max() + 1e-9), 0, 1)
        x = x + room * 3 * _room(x) * duck
    y = x + PRESENCE * sosfilt(_PRESENCE, x)
    y = y * GAIN
    y *= min(1.0, PEAK / (np.abs(y).max() + 1e-9))
    n = min(_FADE, len(y))
    y[:n] *= np.linspace(0, 1, n)
    t = int(SR * TAIL_SECS) if room else n
    y[-t:] *= np.linspace(1, 0, t)
    return y.astype(np.float32)


# Add logging to worker
import logging
logging.basicConfig(level=logging.INFO, format='WORKER: %(message)s')

try:
    import mlx.core as mx
    from mlx_audio.tts.utils import load_model
    MLX_AVAILABLE = True
except ImportError:
    MLX_AVAILABLE = False


class Worker:
    def __init__(self):
        self.model = None
        self.voice = None
        self.mood = "calm"
        
    def initialize(self, model_name, voice, depth=DEPTH_ST):
        if not MLX_AVAILABLE:
            return {"error": "MLX not available"}
        try:
            self.model = load_model(model_name)
            self.unit_pipe = self.model._get_pipeline(UNIT_VOICE[0])
            self.unit_pack = self.unit_pipe.load_voice(UNIT_VOICE)  # units keep their voice whatever the personality
            self.set_voice(voice, depth)
            # Test generation to ensure everything works
            warm = list(self.model.generate(text="test", voice=voice, speed=1.0, lang_code=voice[0]))
            prosody.speak(self.model, self.pipe, self.pack, "Ready... now.")  # warm the prosody path too
            return {"success": True}
        except Exception as e:
            return {"error": str(e)}
    
    def set_voice(self, voice, depth=DEPTH_ST):
        """Personality switch: the next sentence uses this voice and pitch offset (semitones; Ultron's is lowered).
        The voice prefix is the language: "a" US, "b" British."""
        self.voice, self.depth = voice, depth
        self.pipe = self.model._get_pipeline(voice[0])
        self.pack = self.pipe.load_voice(voice)

    def generate(self, text):
        try:
            if not self.model:
                return {"error": "Not initialized"}
            
            tag = TAG.match(text.strip())
            unit = bool(tag) and tag.group(1).lower() == "unit"  # this line only
            text, mood = parse_mood(text, self.mood)
            if not unit:
                self.mood = mood
            speed = MOODS[mood]
            style = {"range": UNIT_RANGE, "shift_st": UNIT_ST} if unit else {"range": RANGE, "shift_st": self.depth}
            sentences = [t for t in SENT.split(text) if re.search(r"\w", t)]
            if not sentences:
                return {"error": "No audio"}
            gap = np.zeros(int(SR * max(0.0, GAP_SECS - (TAIL_SECS if ROOM else 0))), dtype=np.float32)  # tail rings inside the gap
            parts = []  # gap goes after each sentence, so Pipecat chunks and in-chunk sentences space alike
            for i, sent in enumerate(sentences):
                try:
                    audio = prosody.speak(self.model, self.unit_pipe if unit else self.pipe, self.unit_pack if unit else self.pack, sent, speed, style)
                except Exception:
                    audio = None  # e.g. a phoneme set prosody can't plan: the plain path below
                if audio is None:  # prosody could not plan it: plain Kokoro. Voice prefix is the language code: "b" British.
                    audio = np.concatenate([np.array(r.audio, copy=True).reshape(-1) for r in
                                            self.model.generate(text=sent, voice=UNIT_VOICE if unit else self.voice, speed=speed,
                                                                            lang_code=(UNIT_VOICE if unit else self.voice)[0])] or [np.zeros(0)])
                if not audio.size or np.max(np.abs(audio)) < 1e-6:
                    continue
                audio = trim(audio)
                if unit:  # no room tail; the pause sits between the callout and Ultron's reply
                    parts += [unit_voice(shape(audio, robot=0, room=0)), np.zeros(int(SR * UNIT_GAP), np.float32)]
                else:
                    parts += [shape(audio), gap]
            if not parts:
                return {"error": "No audio"}
            audio_int16 = (np.concatenate(parts) * 32767).astype(np.int16)
            return {"success": True, "audio": base64.b64encode(audio_int16.tobytes()).decode()}
        except Exception as e:
            import traceback
            return {"error": f"{str(e)}\n{traceback.format_exc()}"}


def main():
    """Main worker loop - reads commands from stdin, writes responses to stdout."""
    worker = Worker()
    
    for line in sys.stdin:
        try:
            req = json.loads(line.strip())
            if req["cmd"] == "init":
                resp = worker.initialize(req["model"], req["voice"], req.get("depth", DEPTH_ST))
            elif req["cmd"] == "generate":
                resp = worker.generate(req["text"])
                resp["id"] = req.get("id")
            elif req["cmd"] == "voice":
                try:
                    worker.set_voice(req["voice"], req.get("depth", DEPTH_ST))
                except Exception as e:  # no reply line: the service reads replies only for init and generate
                    print(f"voice {req['voice']!r} failed: {e}", file=sys.stderr, flush=True)
                continue
            elif req["cmd"] == "stop":
                continue  # not streaming, nothing to stop
            else:
                resp = {"error": "Unknown command"}
            print(json.dumps(resp), flush=True)
        except Exception as e:
            print(json.dumps({"error": str(e)}), flush=True)


if __name__ == "__main__":
    main()