"""Clean-up for one voice-pack clip, to the robot vacuum's spec.

Spec (from the Shanthan voice pack brief):
    mono, 22-24 kHz WAV, under 0.2 s of silence at each end, peaks around -1 dB without clipping,
    1-5 s ideal, 7 s at most.

Only numpy and scipy, so it runs anywhere (Mac, Windows, Linux).
"""
import wave
from dataclasses import dataclass
from math import gcd

import numpy as np
from scipy.signal import resample_poly

RATE = 24000          # output sample rate (the robot plays at 16 kHz; 22-24 kHz is plenty)
PEAK_DB = -1.0        # target peak, dBFS
EDGE_PAD = 0.05       # silence kept before the first and after the last sound, seconds (spec: under 0.2)
FLOOR_DB = -45.0      # below this (relative to the clip's peak) counts as silence when trimming
WIN = 0.01            # trim detector window, seconds
FADE = 0.005          # fade in/out so the cut never clicks, seconds
IDEAL_MAX, HARD_MAX = 5.0, 7.0


@dataclass
class Report:
    seconds: float
    peak_db: float
    lead: float   # silence at the start after trimming, seconds
    trail: float  # silence at the end after trimming, seconds

    @property
    def status(self):
        if self.seconds > HARD_MAX:
            return "TOO LONG"
        if self.seconds > IDEAL_MAX:
            return "long"
        if self.seconds < 1.0:
            return "short"
        return "ok"


def to_mono(x):
    x = np.asarray(x, dtype=np.float32)
    return x.mean(axis=1) if x.ndim == 2 else x.reshape(-1)


def resample(x, sr, rate=RATE):
    if sr == rate:
        return x
    g = gcd(int(sr), int(rate))
    return resample_poly(x, rate // g, int(sr) // g).astype(np.float32)


def _edges(x, sr, floor_db=FLOOR_DB):
    """First and last sample of sound, using a short RMS window so a lone click doesn't count."""
    n = max(1, int(sr * WIN))
    rms = np.sqrt(np.convolve(x * x, np.ones(n) / n, mode="same"))
    thr = (np.abs(x).max() + 1e-12) * 10 ** (floor_db / 20)
    idx = np.flatnonzero(rms > thr)
    return (int(idx[0]), int(idx[-1]) + 1) if idx.size else (0, len(x))


def trim(x, sr, pad=EDGE_PAD):
    a, b = _edges(x, sr)
    p = int(sr * pad)
    y = x[max(0, a - p):min(len(x), b + p)].copy()
    f = min(int(sr * FADE), len(y) // 2)
    if f:
        y[:f] *= np.linspace(0, 1, f)
        y[-f:] *= np.linspace(1, 0, f)
    return y


def normalise(x, peak_db=PEAK_DB):
    peak = np.abs(x).max()
    if peak < 1e-6:
        raise ValueError("clip is silent")
    return (x * (10 ** (peak_db / 20) / peak)).astype(np.float32)


def process(audio, sr, rate=RATE):
    """Raw audio (any channels, any rate, float) -> cleaned mono float32 at `rate`, plus a report."""
    x = to_mono(audio)
    x = x - x.mean()  # DC offset would throw off the peak
    x = resample(x, sr, rate)
    x = normalise(trim(x, rate))
    return x, measure(x, rate)


def measure(x, rate):
    a, b = _edges(x, rate)
    peak = np.abs(x).max()
    return Report(len(x) / rate, 20 * np.log10(peak + 1e-12), a / rate, (len(x) - b) / rate)


def write_wav(path, x, rate=RATE):
    """16-bit PCM mono WAV. Rounded, then clipped, so -1 dB never wraps."""
    pcm = np.clip(np.round(x * 32767), -32768, 32767).astype("<i2")
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(pcm.tobytes())


def read_wav(path):
    """PCM WAV (16, 24 or 32-bit int) -> (float32 array, shape (n,) or (n, ch), sample rate)."""
    with wave.open(str(path), "rb") as w:
        ch, width, sr, n = w.getnchannels(), w.getsampwidth(), w.getframerate(), w.getnframes()
        raw = w.readframes(n)
    if width == 2:
        x = np.frombuffer(raw, "<i2").astype(np.float32) / 32768
    elif width == 3:
        b = np.frombuffer(raw, np.uint8).reshape(-1, 3)
        v = (b[:, 0].astype(np.int32) | (b[:, 1].astype(np.int32) << 8) | (b[:, 2].astype(np.int32) << 16))
        x = (np.where(v >= 1 << 23, v - (1 << 24), v)).astype(np.float32) / (1 << 23)
    elif width == 4:
        x = np.frombuffer(raw, "<i4").astype(np.float32) / (1 << 31)
    else:
        raise ValueError(f"{path}: {width * 8}-bit WAV not supported; export 16-bit")
    return (x.reshape(-1, ch) if ch > 1 else x), sr
