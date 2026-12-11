#!/usr/bin/env python3
"""Dry run of the whole pipeline with the placeholder tone engine. No model, runs anywhere.

    python test_pack.py

Checks: all 22 clips land in the zip as <number>.wav, each is mono 16-bit 24 kHz, peaks at -1 dB without
clipping, has under 0.2 s of silence at each end, an empty line is skipped, a clip over 7 s is left out,
and a take in takes/ is used in place of generating.
"""
import csv
import tempfile
import wave
import zipfile
from pathlib import Path

import numpy as np

import audio
import make_pack

HERE = Path(__file__).resolve().parent


def check_clip(data_path, n):
    with wave.open(str(data_path)) as w:
        assert (w.getnchannels(), w.getsampwidth(), w.getframerate()) == (1, 2, 24000), (n, w.getparams())
    x, sr = audio.read_wav(data_path)
    r = audio.measure(x, sr)
    assert -1.2 < r.peak_db <= -0.9, (n, r.peak_db)
    assert r.lead < 0.2 and r.trail < 0.2, (n, r.lead, r.trail)
    assert r.seconds <= audio.HARD_MAX, (n, r.seconds)
    return r


def main():
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        # 1. The real lines file: every clip made and zipped.
        assert make_pack.main(["--engine", "tone", "--out", str(tmp / "a"), "--takes", str(tmp / "none")]) == 0
        z = zipfile.ZipFile(tmp / "a" / "shanthan-voice-pack.zip")
        names = sorted(z.namelist(), key=lambda s: int(s.split(".")[0]))
        assert names == [f"{n}.wav" for n in make_pack.EXPECTED], names
        z.extractall(tmp / "a" / "unzipped")
        lens = [check_clip(tmp / "a" / "unzipped" / f, f).seconds for f in names]
        print(f"22 clips ok: {min(lens):.1f}-{max(lens):.1f} s, zip {(tmp / 'a' / 'shanthan-voice-pack.zip').stat().st_size // 1024} KB")

        # 2. Edge cases: an empty line, a line too long for 7 s, and a take that overrides the engine.
        rows = list(csv.DictReader(open(HERE / "lines.csv", newline="", encoding="utf-8")))
        rows[1]["line"] = ""                       # 7: skipped
        rows[2]["line"] = " ".join(["word"] * 30)  # 9: ~10 s of tone, left out
        lines = tmp / "lines.csv"
        with open(lines, "w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, rows[0].keys())
            w.writeheader()
            w.writerows(rows)
        takes = tmp / "takes"
        takes.mkdir()
        sr = 48000
        t = np.arange(sr * 2) / sr
        take = np.concatenate([np.zeros(sr), 0.1 * np.sin(2 * np.pi * 330 * t), np.zeros(sr)])
        audio.write_wav(takes / "40.wav", take, sr)
        make_pack.main(["--engine", "tone", "--out", str(tmp / "b"), "--lines", str(lines), "--takes", str(takes)])
        names = zipfile.ZipFile(tmp / "b" / "shanthan-voice-pack.zip").namelist()
        assert "7.wav" not in names and "9.wav" not in names and len(names) == 20, names
        r = check_clip(tmp / "b" / "wav" / "40.wav", 40)
        assert 1.9 < r.seconds < 2.4, r.seconds  # the 2 s take, trimmed from 4 s
        print("edge cases ok: empty line skipped, over-7 s line left out, take used")
    print("dry run passed")


if __name__ == "__main__":
    main()
