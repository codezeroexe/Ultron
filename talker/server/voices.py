"""Listen to voices for a personality and pick one (0.7.4). Renders a few of its lines in every candidate Kokoro
voice, through the same worker and pitch as Ultron's real speech, and plays them one by one (macOS afplay).
    uv run python voices.py jarvis            the candidates for JARVIS
    uv run python voices.py friday af_bella   just one voice (a blend works too: "af_heart,af_bella")
Put the pick in talker/personalities/<id>.md (voice: ...), then restart Ultron.
Files are kept in talker/samples/voices/ (not in git)."""
import base64
import subprocess
import sys
import wave
from pathlib import Path

import kokoro_worker
import personality

CANDIDATES = {
    "jarvis": ["bm_george", "bm_fable", "bm_lewis", "bm_daniel", "am_michael", "am_eric"],
    "friday": ["af_heart", "af_bella", "af_nicole", "af_sarah", "af_aoede", "af_kore", "bf_alice", "bf_lily"],
    "ultron": ["am_michael,am_onyx", "am_onyx", "am_fenrir", "am_adam"],
}
LINES = {
    "jarvis": "[calm] Of course. I've sent a unit to tidy your Downloads. It could use a little attention.",
    "friday": "[quick] On it. Sent a unit to check your Downloads. Honestly, it's a bit of a mess in there.",
    "ultron": "[cold] Sending a unit. Your Downloads folder is a museum of bad decisions.",
}
OUT = Path(__file__).parent.parent / "samples" / "voices"


def main(pid, only=None):
    p = personality.ALL[pid]
    w = kokoro_worker.Worker()
    voices = [only] if only else CANDIDATES.get(pid, [p["voice"]])
    r = w.initialize("mlx-community/Kokoro-82M-bf16", voices[0], p["depth"])
    if not r.get("success"):
        sys.exit(f"Kokoro failed to load: {r.get('error')}")
    OUT.mkdir(parents=True, exist_ok=True)
    text = LINES.get(pid, "[calm] Of course. I sent a unit to check your Downloads.")
    for i, v in enumerate(voices, 1):
        w.set_voice(v, p["depth"])
        r = w.generate(text)
        if not r.get("success"):
            print(f"{i}. {v}: failed ({r.get('error', '')[:80]})")
            continue
        f = OUT / f"{pid}-{v.replace(',', '+')}.wav"
        with wave.open(str(f), "wb") as out:
            out.setnchannels(1), out.setsampwidth(2), out.setframerate(24000)
            out.writeframes(base64.b64decode(r["audio"]))
        print(f"{i}. {v}{'   <- current' if v == p['voice'] else ''}", flush=True)
        subprocess.run(["afplay", str(f)])


if __name__ == "__main__":
    if len(sys.argv) < 2 or sys.argv[1] not in personality.ALL:
        sys.exit(__doc__)
    main(sys.argv[1], sys.argv[2] if len(sys.argv) > 2 else None)
