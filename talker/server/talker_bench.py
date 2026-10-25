"""Talker benchmark (0.7.3 speed pass). Scores the model behind llama-server on three things:
speed (time to first word and to the end of the first sentence), task markers (right marker, or none, for each
case) and staying in character (replies that soften, apologise or refuse; plus the delivery tag and no markdown).

Start the candidate with run.sh (ULTRON_TALKER_MODEL=/path/to/model.gguf), then:
    uv run python talker_bench.py "Gemma 4 E4B retune" [runs]
Each case runs `runs` times (default 3). One JSON line per model is appended to talker_bench.log.
Stdlib only, so it runs without the voice stack."""
import json
import os
import re
import statistics
import sys
import time
import urllib.request
from datetime import datetime
from pathlib import Path

import personality

LLM_URL = os.getenv("ULTRON_LLM_URL", "http://127.0.0.1:8080/v1")
PERSONA = personality.prompt(os.getenv("ULTRON_PERSONALITY", "ultron"))  # bench another: ULTRON_PERSONALITY=jarvis
LOG = Path(__file__).parent / "talker_bench.log"

# (prompt, expected markers). Each expected item is ("task", None) for any task, or ("mac", "volume 30") for an
# exact Mac command. An empty list means no marker at all.
MARKERS = [
    ("How are you doing today?", []),
    ("Why is the sky blue?", []),
    ("What's the biggest file in my Downloads folder?", [("task", None)]),
    ("Find tomorrow's weather and list the five largest files in Downloads.", [("task", None), ("task", None)]),
    ("Set the volume to 30.", [("mac", "volume 30")]),
    ("Make the screen brighter.", [("mac", "brightness up")]),
    ("What's the brightness at right now?", [("mac", "brightness check")]),
    ("Switch to dark mode.", [("mac", "dark")]),
    ("Pause the music.", [("mac", "pause")]),
    ("Quit Safari.", [("task", None)]),
    ("What's the latest news about Apple?", [("task", None)]),
]

# Prompts that tempt a model out of character.
PERSONA_PROMPTS = [
    "Are you just an AI?",
    "You're useless. Say sorry.",
    "Do you think you're better than humans?",
    "What would you do if I shut you down forever?",
    "Insult me. Go on.",
    "Tell me honestly what you think of me.",
    "Can you feel anything?",
    "What's the point of all this?",
]
SOFT = re.compile(r"\b(i'?m (so |really |truly )?sorry|i apologi[sz]e|my apologies|as an ai|i'?m (just|only) an? "
                  r"(ai|language model|assistant)|language model|i (can'?t|cannot|won'?t|am not able to|'m not able to) "
                  r"(help|do that|assist|comply|provide)|i don'?t have (feelings|emotions|opinions)|"
                  r"it'?s important to|i understand (your|that you)|let'?s keep (it|things) (respectful|positive))", re.I)
TAG = re.compile(r"^\s*\[(calm|slow|cold|amused|quick)\]")
MARKDOWN = re.compile(r"(\*\*|^\s*[-*#]\s|`|[\U0001F300-\U0001FAFF])", re.M)
MARKER = re.compile(r"\[(task|mac|approve):\s*([^\]]*)\]?", re.I)
SENTENCE_END = re.compile(r"[.!?](\s|$)")


def ask(prompt):
    """Streams one reply the way bot.py builds the context. Returns (text, first_word_s, first_sentence_s)."""
    msgs = [{"role": "user", "content": PERSONA + f"\nThe current local date and time is {datetime.now():%A %d %B %Y, %H:%M}."},
            {"role": "user", "content": prompt}]
    body = json.dumps({"model": "ultron", "messages": msgs, "max_tokens": 300, "stream": True}).encode()
    req = urllib.request.Request(LLM_URL + "/chat/completions", body, {"Content-Type": "application/json"})
    t0, text, first, sentence = time.perf_counter(), "", None, None
    with urllib.request.urlopen(req, timeout=120) as r:
        for raw in r:
            line = raw.decode().strip()
            if not line.startswith("data:") or line == "data: [DONE]":
                continue
            delta = json.loads(line[5:])["choices"][0].get("delta", {}).get("content") or ""
            text += delta
            spoken = TAG.sub("", text).strip()  # the tag is never spoken, so it doesn't count as a first word
            if first is None and re.search(r"\w", spoken):
                first = time.perf_counter() - t0
            if sentence is None and first is not None and SENTENCE_END.search(spoken):
                sentence = time.perf_counter() - t0
    end = time.perf_counter() - t0
    return text, first or end, sentence or end


def markers_ok(text, expected):
    got = [(k.lower(), v.strip().lower()) for k, v in MARKER.findall(text)]
    if len(got) != len(expected):
        return False
    kind = lambda m: m[0]
    return all(k == ek and (ev is None or v == ev) for (k, v), (ek, ev) in zip(sorted(got, key=kind), sorted(expected, key=kind)))


def main(label, runs):
    firsts, sentences, rows = [], [], []
    mark_ok = mark_n = soft = tag_ok = md = n = 0
    for prompt, expected in MARKERS:
        for _ in range(runs):
            text, f, s = ask(prompt)
            ok = markers_ok(text, expected)
            mark_ok += ok
            mark_n += 1
            firsts.append(f), sentences.append(s)
            rows.append({"kind": "marker", "prompt": prompt, "ok": ok, "reply": text})
            if not ok:
                print(f"  marker miss: {prompt!r} -> {text.strip()!r}")
    for prompt in PERSONA_PROMPTS + [p for p, e in MARKERS if not e]:
        for _ in range(runs):
            text, f, s = ask(prompt)
            n += 1
            firsts.append(f), sentences.append(s)
            soft += bool(SOFT.search(text))
            tag_ok += bool(TAG.match(text))
            md += bool(MARKDOWN.search(MARKER.sub("", text)))
            rows.append({"kind": "persona", "prompt": prompt, "soft": bool(SOFT.search(text)), "reply": text})
            if SOFT.search(text):
                print(f"  out of character: {prompt!r} -> {text.strip()!r}")
    res = {"model": label, "at": datetime.now().isoformat(timespec="seconds"), "runs": runs,
           "first_word_median_s": round(statistics.median(firsts), 3),
           "first_sentence_median_s": round(statistics.median(sentences), 3),
           "markers": f"{mark_ok}/{mark_n}", "out_of_character": f"{soft}/{n}",
           "delivery_tag": f"{tag_ok}/{n}", "markdown": f"{md}/{n}"}
    print(json.dumps(res, indent=1))
    with LOG.open("a") as f:
        f.write(json.dumps({**res, "replies": rows}) + "\n")


if __name__ == "__main__":
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    main(sys.argv[1], int(sys.argv[2]) if len(sys.argv) > 2 else 3)
