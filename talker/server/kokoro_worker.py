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
import librosa
from scipy.signal import butter, lfilter, sosfilt

# Ultron voice shaping: deeper, a doubled detuned layer, a faint metallic ring, low-end weight and a
# short smooth tail. Generic "film AI" processing; the voice itself is the original Kokoro v1d blend.
SPEED = 1.08  # user picked 1.08 (sample v6b)
PITCH_STEPS = -1.0
SR = 24000
FX = {
    "double": 0.28,  # level of the detuned, delayed second voice
    "double_ms": 12.0,
    "double_cents": 9.0,
    "metal": 0.10,  # comb-filter ring
    "metal_ms": 5.0,
    "weight": 0.35,  # low-end boost below ~180 Hz
    "tail": 0.07,  # smooth reverb level
    "clarity": 0.25,  # consonant lift
    "gain": 2.0,  # same level for every sentence; soft-limited, never normalised per sentence
}
TAIL_SECS = 0.18  # reverb that rings out past the last word, faded
_LOW = butter(2, 180, "lowpass", fs=SR, output="sos")
_HIGH = butter(2, 2500, "highpass", fs=SR, output="sos")
_DARK = butter(2, 3000, "lowpass", fs=SR, output="sos")
_FADE = int(SR * 0.005)

# Mood tag at the start of a reply: speed, pitch offset (semitones), pause before (s), FX overrides.
# A sentence without a tag keeps the previous mood (Pipecat sends one sentence at a time),
# so delivery only shifts between replies, never mid-reply.
MOODS = {
    "calm": (SPEED, 0.0, 0.0, {}),
    "slow": (SPEED * 0.88, -0.5, 0.2, {"tail": 0.1}),
    "cold": (SPEED * 0.92, -0.8, 0.12, {"metal": 0.2, "double": 0.38, "tail": 0.04}),
    "amused": (SPEED * 1.05, 0.5, 0.0, {"clarity": 0.4}),
    "quick": (SPEED * 1.1, 0.2, 0.0, {"tail": 0.04}),
}
TAG = re.compile(r"\[(\w+)\]\s*")


def parse_mood(text, current="calm"):
    """Return (speakable text, mood name). Unknown or missing tag keeps `current`; tags are never spoken."""
    m = TAG.match(text.strip())
    mood = m.group(1).lower() if m and m.group(1).lower() in MOODS else current
    return TAG.sub("", text).replace("*", "").replace("_", " ").strip(), mood  # talker sometimes emits markdown


def _comb(x, ms, g):
    d = int(SR * ms / 1000)
    a = np.zeros(d + 1)
    a[0], a[d] = 1.0, -g
    return lfilter([1.0], a, x)


def _smooth_tail(x):
    """Small Schroeder reverb: parallel combs then allpasses. Smoother than a noise impulse."""
    wet = sum(_comb(x, ms, 0.72) for ms in (29.7, 37.1, 41.1, 43.7)) / 4
    for ms, g in ((5.0, 0.7), (1.7, 0.7)):
        d = int(SR * ms / 1000)
        b = np.zeros(d + 1); b[0], b[d] = -g, 1.0
        a = np.zeros(d + 1); a[0], a[d] = 1.0, -g
        wet = lfilter(b, a, wet)
    return sosfilt(_DARK, wet)


def shape(audio, extra_steps=0.0, fx=None):
    f = {**FX, **(fx or {})}
    x = librosa.effects.pitch_shift(audio.astype(np.float32), sr=SR, n_steps=PITCH_STEPS + extra_steps, res_type="soxr_vhq")
    x = np.concatenate([x, np.zeros(int(SR * TAIL_SECS), dtype=x.dtype)])
    # doubled voice: slightly detuned (resampled) and delayed
    ratio = 2 ** (f["double_cents"] / 1200)
    dbl = np.interp(np.arange(len(x)) * ratio, np.arange(len(x)), x, right=0.0)
    d = int(SR * f["double_ms"] / 1000)
    dbl = np.concatenate([np.zeros(d), dbl[:-d]])
    y = x + f["double"] * dbl
    y = y + f["metal"] * (_comb(y, f["metal_ms"], 0.6) - y)
    y = y + f["weight"] * sosfilt(_LOW, y) + f["clarity"] * sosfilt(_HIGH, y)
    y = y + f["tail"] * _smooth_tail(y) * 3
    y[:_FADE] *= np.linspace(0, 1, _FADE)
    tail = int(SR * TAIL_SECS)
    y[-tail:] *= np.linspace(1, 0, tail)
    return np.tanh(f["gain"] * y).astype(np.float32)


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
        
    def initialize(self, model_name, voice):
        if not MLX_AVAILABLE:
            return {"error": "MLX not available"}
        try:
            self.model = load_model(model_name)
            self.voice = voice
            # Test generation to ensure everything works
            warm = list(self.model.generate(text="test", voice=voice, speed=SPEED, lang_code=voice[0]))
            shape(np.array(warm[0].audio))  # first pitch shift is slow; pay it at startup
            return {"success": True}
        except Exception as e:
            return {"error": str(e)}
    
    def generate(self, text):
        try:
            if not self.model:
                return {"error": "Not initialized"}
            
            text, self.mood = parse_mood(text, self.mood)
            speed, extra_steps, pause, fx = MOODS[self.mood]
            if not text:
                return {"error": "No audio"}
            segments = []
            # Kokoro voice prefix is the language code: "a" American, "b" British, ...
            for result in self.model.generate(text=text, voice=self.voice, speed=speed, lang_code=self.voice[0]):
                # Convert MLX array to numpy immediately
                audio_data = np.array(result.audio, copy=True)
                print(f"Generated segment shape: {audio_data.shape}, min: {audio_data.min():.4f}, max: {audio_data.max():.4f}", file=sys.stderr)
                segments.append(audio_data)
            
            if not segments:
                return {"error": "No audio"}
                
            # Concatenate all segments
            if len(segments) == 1:
                audio = segments[0]
            else:
                audio = np.concatenate(segments, axis=0)
            
            print(f"Final audio shape: {audio.shape}, min: {audio.min():.4f}, max: {audio.max():.4f}", file=sys.stderr)
            
            # Check if audio is silent
            if np.max(np.abs(audio)) < 1e-6:
                return {"error": "Generated audio is silent"}
            
            audio = shape(audio, extra_steps, fx)
            if pause:
                audio = np.concatenate([np.zeros(int(SR * pause), dtype=audio.dtype), audio])

            # Convert to 16-bit PCM
            audio_int16 = (audio * 32767).astype(np.int16)
            audio_b64 = base64.b64encode(audio_int16.tobytes()).decode()
            
            return {"success": True, "audio": audio_b64}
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
                resp = worker.initialize(req["model"], req["voice"])
            elif req["cmd"] == "generate":
                resp = worker.generate(req["text"])
                resp["id"] = req.get("id")
            elif req["cmd"] == "stop":
                continue  # not streaming, nothing to stop
            else:
                resp = {"error": "Unknown command"}
            print(json.dumps(resp), flush=True)
        except Exception as e:
            print(json.dumps({"error": str(e)}), flush=True)


if __name__ == "__main__":
    main()