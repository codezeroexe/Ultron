"""End-to-end check without a human: a fake client speaks a recorded request to the running bot over WebRTC,
then waits for the task to start, finish and be reported back.
Run with Ultron running: uv run python test_e2e.py path/to/request.wav [seconds]"""
import asyncio
import json
import sys
import time
import urllib.request
import uuid

from aiortc import RTCPeerConnection, RTCSessionDescription
from aiortc.contrib.media import MediaBlackhole, MediaPlayer


async def main(wav, secs):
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

    tasks = [d for k, d in seen if k == "server-message" and d.get("type") == "task"]
    assert any(k == "user-transcription" for k, _ in seen), "bot never heard the request"
    assert tasks, "no task started"
    assert any(d["status"] == "done" for d in tasks), "task never finished"
    report_idx = next(i for i, (k, d) in enumerate(seen) if k == "server-message" and d.get("status") == "done")
    assert any(k == "bot-tts-text" for k, _ in seen[report_idx:]), "talker never reported the result"
    assert not any("task:" in d.get("text", "") for k, d in seen if k == "bot-tts-text"), "marker was spoken"
    print("check ok")


if __name__ == "__main__":
    asyncio.run(main(sys.argv[1], float(sys.argv[2]) if len(sys.argv) > 2 else 150))
