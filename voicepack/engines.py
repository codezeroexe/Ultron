"""Voice engines for the voice pack. Each one turns a line of text into (float32 audio, sample rate).

    kokoro        Ultron's live voice: the talker's own Kokoro worker (MLX, Apple silicon only), with the same
                  voice blend, calm-delivery layer and machine colour he uses in conversation.
    qwen          The cloned voice from talker/tts/ref_v1d.wav (Qwen3-TTS on MLX). Too slow for live talk on the
                  Air, but fine here since nothing is real time. Needs the talker/tts env.
    kokoro-torch  For Windows/Linux: the same Kokoro voices on PyTorch (pip package `kokoro`), with the same
                  machine colour but without the in-model pitch drop (that part needs MLX).
    tone          Placeholder beeps, no model. Proves the pipeline end to end.
"""
import base64
import json
import os
import subprocess
import sys
import types
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
SERVER = ROOT / "talker" / "server"
TTS_ENV = ROOT / "talker" / "tts"

KOKORO_MODEL = os.getenv("ULTRON_TTS_KOKORO", "mlx-community/Kokoro-82M-bf16")
VOICE = os.getenv("ULTRON_VOICE", "am_michael,am_onyx")  # same default as talker/server/bot.py
QWEN_MODEL = os.getenv("ULTRON_TTS_QWEN", "mlx-community/Qwen3-TTS-12Hz-0.6B-Base-bf16")


def _import_kokoro_worker(stub_prosody=False):
    """Import talker/server/kokoro_worker.py. On machines without MLX, prosody.py can't import, so a stub stands
    in for it; kokoro_worker only calls prosody inside the MLX path, never in shape()."""
    if str(SERVER) not in sys.path:
        sys.path.insert(0, str(SERVER))
    if stub_prosody and "prosody" not in sys.modules:
        sys.modules["prosody"] = types.ModuleType("prosody")
    import kokoro_worker
    return kokoro_worker


class Kokoro:
    """Ultron's live voice, unchanged: kokoro_worker.Worker does the prosody and the shaping."""
    name = "kokoro"

    def start(self):
        kw = _import_kokoro_worker()
        if not kw.MLX_AVAILABLE:
            raise RuntimeError("MLX not available: the kokoro engine needs an Apple silicon Mac "
                               "(run from talker/server with `uv run`). On Windows use --engine kokoro-torch.")
        self.sr = kw.SR
        self.w = kw.Worker()
        r = self.w.initialize(KOKORO_MODEL, VOICE)
        if "error" in r:
            raise RuntimeError(r["error"])

    def say(self, text):
        self.w.mood = "calm"
        r = self.w.generate(text)
        if "error" in r:
            raise RuntimeError(r["error"])
        pcm = np.frombuffer(base64.b64decode(r["audio"]), np.int16).astype(np.float32) / 32767
        return pcm, self.sr

    def close(self):
        pass


class Qwen:
    """The ref_v1d.wav clone, through talker/tts/qwen_worker.py's JSON-lines protocol."""
    name = "qwen"

    def start(self):
        py = TTS_ENV / ".venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
        if not py.exists():
            raise RuntimeError(f"No env at {py}. Run `uv sync` in talker/tts first.")
        self.p = subprocess.Popen([str(py), str(TTS_ENV / "qwen_worker.py")], stdin=subprocess.PIPE,
                                  stdout=subprocess.PIPE, text=True)
        self._send({"cmd": "init", "model": QWEN_MODEL})
        r = self._recv()
        if not r.get("success"):
            raise RuntimeError(r.get("error", r))
        self.sr, self.n = r["sample_rate"], 0

    def _send(self, obj):
        self.p.stdin.write(json.dumps(obj) + "\n")
        self.p.stdin.flush()

    def _recv(self):
        line = self.p.stdout.readline()
        if not line:
            raise RuntimeError("qwen worker exited")
        return json.loads(line)

    def say(self, text):
        self.n += 1
        self._send({"cmd": "generate", "id": self.n, "text": text})
        chunks = []
        while True:
            r = self._recv()
            if "error" in r:
                raise RuntimeError(r["error"])
            if "chunk" in r:
                chunks.append(np.frombuffer(base64.b64decode(r["chunk"]), np.int16))
            elif r.get("success"):
                break
        return np.concatenate(chunks).astype(np.float32) / 32767 if chunks else np.zeros(0, np.float32), self.sr

    def close(self):
        if getattr(self, "p", None):
            self.p.stdin.close()
            self.p.wait(timeout=10)


class KokoroTorch:
    """Windows/Linux: hexgrad's PyTorch Kokoro with the same voices, then Ultron's machine colour (shape()).
    Untested from here; see README."""
    name = "kokoro-torch"

    def start(self):
        from kokoro import KPipeline  # pip install kokoro
        self.kw = _import_kokoro_worker(stub_prosody=True)
        self.sr = self.kw.SR
        self.pipe = KPipeline(lang_code=VOICE[0])  # "a" American, "b" British, as in the voice name

    def say(self, text):
        text, _ = self.kw.parse_mood(text)
        gap = np.zeros(int(self.sr * 0.15), np.float32)
        parts = []
        for r in self.pipe(text, voice=VOICE, speed=1.0):
            a = r.audio.detach().cpu().numpy() if hasattr(r.audio, "detach") else np.asarray(r.audio)
            parts += [self.kw.shape(self.kw.trim(a.reshape(-1).astype(np.float32))), gap]
        if not parts:
            raise RuntimeError("no audio")
        return np.concatenate(parts), self.sr

    def close(self):
        pass


class Tone:
    """Placeholder: stereo 44.1 kHz beeps with 0.5 s of silence at each end, so the dry run exercises the
    down-mix, resample and trim. Length follows the word count (~0.35 s a word), like speech would."""
    name = "tone"
    sr = 44100

    def start(self):
        pass

    def say(self, text):
        words = max(1, len(text.split()))
        t = np.arange(int(self.sr * 0.35 * words)) / self.sr
        f = 220 + 40 * (np.floor(t / 0.35) % 4)  # a note per "word"
        x = 0.3 * np.sin(2 * np.pi * f * t) * (0.6 + 0.4 * np.sin(2 * np.pi * 3 * t) ** 2)
        x = np.concatenate([np.zeros(self.sr // 2), x, np.zeros(self.sr // 2)]).astype(np.float32)
        return np.stack([x, 0.8 * x], axis=1), self.sr

    def close(self):
        pass


ENGINES = {e.name: e for e in (Kokoro, Qwen, KokoroTorch, Tone)}


def default_engine():
    import platform
    return "kokoro" if sys.platform == "darwin" and platform.machine() == "arm64" else "kokoro-torch"
