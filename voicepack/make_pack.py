#!/usr/bin/env python3
"""Make the Shanthan robot-vacuum voice pack in Ultron's voice.

Reads lines.csv (number, event, line, tame), speaks each line with a voice engine, cleans each clip to the
robot's spec (mono, 24 kHz, trimmed, -1 dB peak) and zips them as 0.wav, 7.wav ... 200.wav.

    python make_pack.py                     # every line, default engine (kokoro on a Mac, kokoro-torch elsewhere)
    python make_pack.py --only 40,98        # redo just these; the zip still gets every clip already made
    python make_pack.py --column tame       # use the tamer alternates
    python make_pack.py --engine tone       # placeholder beeps, to check the pipeline

A take in takes/<number>.wav is used instead of generating that line. Empty lines are skipped (the robot keeps
its current voice for those). Clips over 7 s are left out of the zip and reported. Duplicate numbers
(10 to 137 and so on) are not made here; the receiving side copies them.
"""
import argparse
import csv
import sys
import traceback
import zipfile
from pathlib import Path

import audio
from engines import ENGINES, default_engine

HERE = Path(__file__).resolve().parent
EXPECTED = [0, 7, 9, 10, 11, 12, 13, 14, 18, 20, 30, 31, 40, 41, 45, 56, 57, 69, 98, 110, 149, 200]


def load_lines(path, column):
    rows = list(csv.DictReader(open(path, newline="", encoding="utf-8")))
    if not rows or column not in rows[0]:
        sys.exit(f"{path}: no '{column}' column")
    seen, out = set(), []
    for r in rows:
        n = int(r["number"])
        if n in seen:
            sys.exit(f"{path}: number {n} appears twice")
        seen.add(n)
        out.append((n, r.get("event", ""), (r[column] or "").strip()))
    extra, missing = seen - set(EXPECTED), set(EXPECTED) - seen
    if extra:
        print(f"note: numbers not in the brief: {sorted(extra)}")
    if missing:
        print(f"note: brief numbers with no row (robot keeps its current voice): {sorted(missing)}")
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--engine", choices=sorted(ENGINES), default=default_engine())
    ap.add_argument("--lines", type=Path, default=HERE / "lines.csv")
    ap.add_argument("--column", default="line", help="which text column to speak (line or tame)")
    ap.add_argument("--only", help="comma-separated numbers to (re)make, e.g. 40,98")
    ap.add_argument("--takes", type=Path, default=HERE / "takes")
    ap.add_argument("--out", type=Path, default=HERE / "build")
    ap.add_argument("--rate", type=int, default=audio.RATE, help="output sample rate (16000 or more)")
    ap.add_argument("--zip", default="shanthan-voice-pack.zip")
    a = ap.parse_args(argv)

    if a.rate < 16000:
        sys.exit("--rate must be 16000 or more")
    lines = load_lines(a.lines, a.column)
    only = {int(x) for x in a.only.split(",")} if a.only else None
    raw_dir, wav_dir = a.out / "raw", a.out / "wav"
    raw_dir.mkdir(parents=True, exist_ok=True)
    wav_dir.mkdir(parents=True, exist_ok=True)

    todo = [(n, e, t) for n, e, t in lines if only is None or n in only]
    need_engine = any(t and not (a.takes / f"{n}.wav").exists() for n, _, t in todo)
    engine = None
    if need_engine:
        engine = ENGINES[a.engine]()
        print(f"Loading the {a.engine} voice...")
        engine.start()

    failed = []
    try:
        for n, event, text in todo:
            if not text:
                print(f"{n:>4}  skipped (no line)")
                (wav_dir / f"{n}.wav").unlink(missing_ok=True)
                continue
            take = a.takes / f"{n}.wav"
            try:
                if take.exists():
                    x, sr = audio.read_wav(take)
                    src = "take"
                else:
                    x, sr = engine.say(text)
                    audio.write_wav(raw_dir / f"{n}.wav", audio.to_mono(x), sr)  # untouched, for comparison
                    src = a.engine
                y, rep = audio.process(x, sr, a.rate)
                audio.write_wav(wav_dir / f"{n}.wav", y, a.rate)
                print(f"{n:>4}  {rep.seconds:4.1f}s  peak {rep.peak_db:5.1f} dB  edges {rep.lead:.2f}/{rep.trail:.2f}s"
                      f"  {rep.status:<8} [{src}]  {text}")
            except Exception as e:
                failed.append(n)
                print(f"{n:>4}  FAILED: {e}")
                traceback.print_exc(limit=1)
    finally:
        if engine:
            engine.close()

    # Zip every finished clip for a row that has a line (also ones made on earlier runs), at the zip's top level.
    packed, too_long = [], []
    zpath = a.out / a.zip
    with zipfile.ZipFile(zpath, "w", zipfile.ZIP_DEFLATED) as z:
        for n, _, text in lines:
            f = wav_dir / f"{n}.wav"
            if not text or not f.exists():
                continue
            x, sr = audio.read_wav(f)
            if len(x) / sr > audio.HARD_MAX:
                too_long.append(n)
                continue
            z.write(f, f"{n}.wav")
            packed.append(n)
    absent = [n for n, _, t in lines if n not in packed]
    print(f"\n{zpath}  ({zpath.stat().st_size // 1024} KB): {len(packed)} of {len(lines)} clips")
    if too_long:
        print(f"left out, over {audio.HARD_MAX:.0f} s (shorten the line or the pauses): {too_long}")
    if failed:
        print(f"failed this run: {failed}")
    if absent:
        print(f"not in the zip (robot keeps its current voice): {absent}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
