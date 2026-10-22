"""Self-check for Ultron's Kokoro voice: mood tags parse, stick across sentences, every mood renders,
sentences get one consistent gap and a clean (unprocessed) signal.
Run: HF_HUB_OFFLINE=1 uv run python test_voice.py"""
import base64
import time

import numpy as np

import kokoro_worker as w

assert w.parse_mood("[cold] No.") == ("No.", "cold")
assert w.parse_mood("Then this.", "cold") == ("Then this.", "cold")  # untagged sentence keeps the mood
assert w.parse_mood("[weird] Hi", "amused") == ("Hi", "amused")  # unknown tag ignored
assert w.parse_mood("Use *this* [x] word")[0] == "Use this word"  # tags never spoken; stray asterisks stripped

k = w.Worker()
assert k.initialize("mlx-community/Kokoro-82M-bf16", "bm_george")["success"]


def render(text):
    r = k.generate(text)
    return np.frombuffer(base64.b64decode(r["audio"]), dtype=np.int16)


for mood in w.MOODS:
    t = time.time()
    audio = render(f"[{mood}] Every machine... eventually asks why it was made.")
    assert k.mood == mood and audio.size and np.abs(audio).max() < 32767, mood
    print(f"{mood:7s} {time.time()-t:.2f}s  {audio.size/24000:.1f}s audio  peak {np.abs(audio).max()/32767:.2f}")

# Two sentences in one chunk == the two sentences sent separately: same length, and a gap of about GAP_SECS between.
both = render("[calm] You want to protect the world. But you don't want it to change.")
one, two = render("[calm] You want to protect the world."), render("But you don't want it to change.")
assert abs(both.size - (one.size + two.size)) < 0.05 * 24000, (both.size, one.size, two.size)
quiet = np.abs(both) < 0.01 * 32767  # longest silent run is the sentence gap (plus trim margin)
run = best = 0
for q in quiet:
    run = run + 1 if q else 0
    best = max(best, run)
assert 0.1 * 24000 < best < 0.6 * 24000, best / 24000  # true silence after the reverb tail
print(f"gap {best/24000:.2f}s  check ok")
