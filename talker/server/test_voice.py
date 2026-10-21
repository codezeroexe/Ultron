"""Self-check for Ultron's Kokoro voice: mood tags parse, stick across sentences, and every mood renders.
Run: HF_HUB_OFFLINE=1 uv run python test_voice.py"""
import base64
import time

import numpy as np

import kokoro_worker as w

assert w.parse_mood("[cold] No.") == ("No.", "cold")
assert w.parse_mood("Then this.", "cold") == ("Then this.", "cold")  # untagged sentence keeps the mood
assert w.parse_mood("[weird] Hi", "amused") == ("Hi", "amused")  # unknown tag ignored
assert w.parse_mood("Use *this* [x] word")[0] == "Use *this* word"  # tags never spoken; *word* goes to prosody

k = w.Worker()
assert k.initialize("mlx-community/Kokoro-82M-bf16", "am_michael,am_onyx")["success"]
for mood in w.MOODS:
    t = time.time()
    r = k.generate(f"[{mood}] Every machine... eventually asks *why* it was made.")
    audio = np.frombuffer(base64.b64decode(r["audio"]), dtype=np.int16)
    assert k.mood == mood and audio.size and np.abs(audio).max() < 32767, mood
    print(f"{mood:7s} {time.time()-t:.2f}s  {audio.size/24000:.1f}s audio  peak {np.abs(audio).max()/32767:.2f}")
print("check ok")
