"""End-to-end checks without a human, against the running bot over WebRTC.
Task: a fake client speaks a recorded request, then waits for the task to start, finish and be reported back.
    uv run python test_e2e.py path/to/request.wav [seconds]
Speed: speaks five questions (macOS `say`), cutting in on one reply, then checks latency.log:
median reply under LIMIT s, and Ultron's audio stops within 0.3 s when talked over.
    uv run python test_e2e.py --speed [limit]
Personality: says "Switch to JARVIS." and a question; checks the switch, that nothing is said for it, and a reply, then
switches back to the personality that was on.
    uv run python test_e2e.py --personality
Listening (0.9.1): in "answer only when addressed" mode, room talk gets no answer, "Ultron, ..." does, and typed
text goes in like speech.
    uv run python test_e2e.py --listen"""
import asyncio
import json
import sys
import time
import urllib.request
import uuid
from pathlib import Path

from aiortc import RTCPeerConnection, RTCSessionDescription
from aiortc.contrib.media import MediaBlackhole, MediaPlayer


async def main(wav, secs, check=True):
    pc = RTCPeerConnection()
    dc = pc.createDataChannel("chat", ordered=True)
    pc.addTrack(MediaPlayer(wav).audio)
    sink = MediaBlackhole()
    pc.on("track", lambda track: (sink.addTrack(track), asyncio.ensure_future(sink.start())))
    seen, t0 = [], time.time()

    @dc.on("open")
    def on_open():
        dc.send(json.dumps({"label": "rtvi-ai", "type": "client-ready", "id": str(uuid.uuid4()),
                            "data": {"version": "1.0.0", "about": {"library": "e2e-test"}}}))

        async def ping():
            while dc.readyState == "open":
                dc.send(f"ping: {time.time()}")
                await asyncio.sleep(1)
        asyncio.ensure_future(ping())

    @dc.on("message")
    def on_message(raw):
        m = json.loads(raw)
        kind = m.get("type")
        if kind in ("user-transcription", "bot-tts-text", "server-message"):
            d = m.get("data", {})
            if kind == "user-transcription" and not d.get("final"):
                return
            seen.append((kind, d))
            print(f"{time.time() - t0:5.1f}s {kind}: {json.dumps(d)[:160]}")

    await pc.setLocalDescription(await pc.createOffer())
    body = json.dumps({"sdp": pc.localDescription.sdp, "type": "offer"}).encode()
    answer = json.load(urllib.request.urlopen(urllib.request.Request(
        "http://localhost:7860/api/offer", body, {"Content-Type": "application/json"})))
    await pc.setRemoteDescription(RTCSessionDescription(answer["sdp"], answer["type"]))

    deadline = time.time() + secs
    while time.time() < deadline:
        await asyncio.sleep(1)
        tasks = [d for k, d in seen if k == "server-message" and d.get("type") == "task"]
        done = [d for d in tasks if d["status"] in ("done", "failed")]
        if done and any(k == "bot-tts-text" for k, d in seen[seen.index(("server-message", done[-1])):]):
            await asyncio.sleep(4)  # let the spoken report finish
            break
    await pc.close()
    if not check:
        return seen

    tasks = [d for k, d in seen if k == "server-message" and d.get("type") == "task"]
    assert any(k == "user-transcription" for k, _ in seen), "bot never heard the request"
    assert tasks, "no task started"
    assert any(d["status"] == "done" for d in tasks), "task never finished"
    report_idx = next(i for i, (k, d) in enumerate(seen) if k == "server-message" and d.get("status") == "done")
    assert any(k == "bot-tts-text" for k, _ in seen[report_idx:]), "talker never reported the result"
    assert not any("task:" in d.get("text", "") for k, d in seen if k == "bot-tts-text"), "marker was spoken"
    print("check ok")


QUESTIONS = ["How are you doing today?", "What do you think about humans?", "Give me one tip to stay focused.",
             "Why is the sky blue?", "Tell me a short joke."]
CUT_IN = 1  # this question's reply gets talked over: the next question starts 2.5 s after it, mid-reply
LOG = Path(__file__).parent / "latency.log"


def phrases_wav(path, phrases, gaps):
    """Each phrase spoken by macOS `say`, followed by its gap in seconds (room for the reply)."""
    import subprocess, tempfile, wave
    out = wave.open(str(path), "wb")
    out.setnchannels(1), out.setsampwidth(2), out.setframerate(16000)
    out.writeframes(b"\0\0" * 16000 * 3)
    with tempfile.TemporaryDirectory() as d:
        for i, (q, gap) in enumerate(zip(phrases, gaps)):
            if q:  # an empty phrase is just its gap
                f = f"{d}/q{i}.wav"
                subprocess.run(["say", "-o", f, "--data-format=LEI16@16000", q], check=True)
                w = wave.open(f)
                out.writeframes(w.readframes(w.getnframes()))
            out.writeframes(b"\0\0" * int(16000 * gap))
    out.close()


def speed_wav(path):
    """The questions, each followed by room for the reply; one gap is short so the next question interrupts."""
    phrases_wav(path, QUESTIONS, [2.5 if i == CUT_IN else 9 for i in range(len(QUESTIONS))])


API = "http://localhost:7860/api/personality"


async def listen_check():
    import tempfile
    base = "http://localhost:7860/api"
    was = json.load(urllib.request.urlopen(base + "/listen"))["mode"]
    urllib.request.urlopen(urllib.request.Request(base + "/listen/addressed", b"", method="POST"))

    async def typed_later():
        await asyncio.sleep(30)
        urllib.request.urlopen(urllib.request.Request(base + "/say", json.dumps({"text": "What is twelve times seven?"}).encode(),
                                                      {"Content-Type": "application/json"}))
    try:
        with tempfile.NamedTemporaryFile(suffix=".wav") as f:
            # 25 s of quiet first, so the conversation window from the summon has closed
            phrases_wav(f.name, ["", "I told my brother the movie was really boring.", "Ultron, what day is it today?"], [22, 9, 9])
            typer = asyncio.ensure_future(typed_later())
            seen = await main(f.name, 52, check=False)
            await typer
    finally:
        urllib.request.urlopen(urllib.request.Request(f"{base}/listen/{was}", b"", method="POST"))
    ignored = [d["text"] for k, d in seen if k == "server-message" and d.get("type") == "ignored"]
    heard = [d["text"] for k, d in seen if k == "user-transcription"]
    spoken = " ".join(d["text"] for k, d in seen if k == "bot-tts-text")
    assert any("brother" in t for t in ignored), f"room talk was not dropped: ignored={ignored} heard={heard}"
    assert any("day" in t.lower() for t in heard), f"the addressed question was not heard: {heard}"
    assert spoken, "no answer to the addressed question"
    assert "84" in spoken or "eighty" in spoken.lower(), f"typed maths not answered: {spoken!r}"
    print(f"check ok (dropped {len(ignored)}, mode back to {was})")


async def personality_check():
    import tempfile
    was = json.load(urllib.request.urlopen(API))["current"]["id"]
    bad = json.load(urllib.request.urlopen(urllib.request.Request(API + "/nobody", b"", method="POST")))
    assert bad["ok"] is False, bad
    try:
        with tempfile.NamedTemporaryFile(suffix=".wav") as f:
            phrases_wav(f.name, ["Switch to JARVIS.", "How are you today?"], [6, 9])
            seen = await main(f.name, 26, check=False)
        assert json.load(urllib.request.urlopen(API))["current"]["id"] == "jarvis", "server did not switch"
    finally:
        urllib.request.urlopen(urllib.request.Request(f"{API}/{was}", b"", method="POST"))
    switches = [d for k, d in seen if k == "server-message" and d.get("type") == "personality"]
    spoken = [d["text"] for k, d in seen if k == "bot-tts-text"]
    assert switches and switches[0]["id"] == "jarvis", f"no switch message: {switches}"
    assert not any("switch" in t.lower() or "jarvis" in t.lower() for t in spoken), f"the switch was announced: {spoken}"
    heard = [d["text"] for k, d in seen if k == "user-transcription"]
    assert any("how are you" in t.lower() for t in heard), f"the question was not heard: {heard}"
    assert spoken, "no reply after the switch"
    print(f"check ok (switched back to {was})")


async def speed(limit):
    import re, statistics, tempfile
    start = LOG.stat().st_size if LOG.exists() else 0
    with tempfile.NamedTemporaryFile(suffix=".wav") as f:
        speed_wav(f.name)
        try:
            await main(f.name, 60)
        except AssertionError:
            pass  # no task expected here; the task checks don't apply
    lines = LOG.read_bytes()[start:].decode(errors="replace").splitlines()  # start is in bytes; the log has emoji
    totals = [float(m.group(1)) for l in lines if (m := re.search(r"TURN total ([\d.]+)s", l))]
    cuts = [float(m.group(1)) for l in lines if (m := re.search(r"TURN interrupt stop ([\d.]+)s", l))]
    print("reply times:", totals, "| interrupt stops:", cuts)
    assert len(totals) >= len(QUESTIONS) - 1, f"only {len(totals)} replies timed"
    med = statistics.median(totals)
    assert med <= limit, f"median reply {med:.2f}s is over {limit}s"
    assert cuts and max(cuts) <= 0.3, f"talking over Ultron didn't stop him within 0.3 s: {cuts}"
    print(f"check ok (median {med:.2f}s)")


if __name__ == "__main__":
    if sys.argv[1] == "--listen":
        asyncio.run(listen_check())
    elif sys.argv[1] == "--personality":
        asyncio.run(personality_check())
    elif sys.argv[1] == "--speed":
        asyncio.run(speed(float(sys.argv[2]) if len(sys.argv) > 2 else 2.0))
    else:
        asyncio.run(main(sys.argv[1], float(sys.argv[2]) if len(sys.argv) > 2 else 150))
