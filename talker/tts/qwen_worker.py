#!/usr/bin/env python3
"""
Streaming Qwen3-TTS worker. Clones Ultron's voice from ref_v1d.wav.

Runs in its own env (talker/tts/.venv) and talks JSON lines over stdin/stdout:
    {"cmd": "init", "model": "mlx-community/Qwen3-TTS-12Hz-0.6B-Base-bf16"}
        -> {"success": true, "sample_rate": 24000}
    {"cmd": "generate", "id": 7, "text": "[cold] Hello."}
        -> {"id": 7, "chunk": "<base64 int16 pcm>"} ... then {"id": 7, "success": true}
    {"cmd": "stop"}   (sent mid-generation on interruption; ends the current stream)
"""

import base64
import json
import os
import re
import select
import sys
from pathlib import Path

# stdout carries the JSON protocol only; library prints (even at import) go to stderr.
PROTOCOL = sys.stdout
sys.stdout = sys.stderr

import numpy as np
from mlx_audio.tts.utils import load_model

HERE = Path(__file__).parent
REF_AUDIO = str(HERE / "ref_v1d.wav")
REF_TEXT = (HERE / "ref_v1d.txt").read_text().strip()
STREAM_INTERVAL = 0.3  # seconds of audio per chunk; smaller = earlier first audio
TAG = re.compile(r"\[(\w+)\]\s*")  # mood tags from the talker; this voice ignores them, never speak them


class Lines:
    """Unbuffered stdin line reader, so select() can peek for "stop" between chunks."""

    def __init__(self):
        self.fd = sys.stdin.fileno()
        self.buf = b""

    def ready(self):
        return b"\n" in self.buf or bool(select.select([self.fd], [], [], 0)[0])

    def read(self):
        while b"\n" not in self.buf:
            data = os.read(self.fd, 65536)
            if not data:
                return None
            self.buf += data
        line, self.buf = self.buf.split(b"\n", 1)
        return json.loads(line)


def send(obj):
    PROTOCOL.write(json.dumps(obj) + "\n")
    PROTOCOL.flush()


def pcm(audio):
    audio = np.clip(np.array(audio, dtype=np.float32).reshape(-1), -1.0, 1.0)
    return base64.b64encode((audio * 32767).astype(np.int16).tobytes()).decode()


def main():
    lines, model, pending = Lines(), None, None
    while True:
        req = pending or lines.read()
        pending = None
        if req is None:
            return
        try:
            if req["cmd"] == "init":
                model = load_model(req["model"])
                for _ in model.generate(text="Ready.", ref_audio=REF_AUDIO, ref_text=REF_TEXT):
                    pass  # warm-up
                send({"success": True, "sample_rate": model.sample_rate})
            elif req["cmd"] == "generate":
                text = TAG.sub("", req["text"]).replace("*", "").replace("_", " ").strip()  # talker sometimes emits markdown
                if text:
                    for r in model.generate(text=text, ref_audio=REF_AUDIO, ref_text=REF_TEXT,
                                            stream=True, streaming_interval=STREAM_INTERVAL):
                        send({"id": req["id"], "chunk": pcm(r.audio)})
                        if lines.ready():
                            nxt = lines.read()
                            if nxt and nxt["cmd"] != "stop":
                                pending = nxt  # a new request arrived; handle it after ending this one
                            break
                send({"id": req["id"], "success": True})
            elif req["cmd"] != "stop":
                send({"error": f"unknown command {req['cmd']}"})
        except Exception as e:
            send({"id": req.get("id"), "error": str(e)})


if __name__ == "__main__":
    main()
