import argparse
from datetime import datetime
import asyncio
import os
import sys
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Dict

# Add local pipecat to Python path
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "pipecat", "src"))

import uvicorn
from dotenv import load_dotenv
from fastapi import BackgroundTasks, FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
import json
import subprocess
import time
from pipecat_ai_small_webrtc_prebuilt.frontend import SmallWebRTCPrebuiltUI
from pipecat.observers.loggers.user_bot_latency_log_observer import UserBotLatencyLogObserver
from pipecat.observers.base_observer import BaseObserver
from pipecat.frames.frames import (BotStartedSpeakingFrame, BotStoppedSpeakingFrame, LLMTextFrame, TranscriptionFrame, TTSAudioRawFrame, TTSSpeakFrame,
                                   UserStartedSpeakingFrame, UserStoppedSpeakingFrame, VADUserStoppedSpeakingFrame)
from loguru import logger
from pipecat.utils.time import time_now_iso8601

from pipecat.audio.turn.smart_turn.base_smart_turn import SmartTurnParams
from pipecat.audio.turn.smart_turn.local_smart_turn_v2 import LocalSmartTurnAnalyzerV2
from pipecat.audio.vad.silero import SileroVADAnalyzer
from pipecat.audio.vad.vad_analyzer import VADParams
from pipecat.pipeline.pipeline import Pipeline
from pipecat.pipeline.runner import PipelineRunner
from pipecat.pipeline.task import PipelineParams, PipelineTask
from pipecat.processors.aggregators.openai_llm_context import OpenAILLMContext
from pipecat.services.openai.llm import OpenAILLMService

from pipecat.services.whisper.stt import WhisperSTTServiceMLX, MLXModel
from parakeet_stt import ParakeetSTTServiceMLX
from pipecat.transports.base_transport import TransportParams
from pipecat.processors.frameworks.rtvi import RTVIConfig, RTVIObserver, RTVIProcessor, RTVIServerMessageFrame
from pipecat.transports.network.small_webrtc import SmallWebRTCTransport
from pipecat.transports.network.webrtc_connection import IceServer, SmallWebRTCConnection
from pipecat.processors.aggregators.llm_response import LLMUserAggregatorParams

from tts_mlx_isolated import TTSMLXIsolated
from tasks import TaskRunner, usage_today
import gate
from taskmarker import ControlWords, TaskMarker
from listen import Addressee
import listen
import helpers
import personality
import place
import memory  # 0.11: what Ultron knows about the user
from turnlog import TurnLog
import health  # 1.4 resilience
import stats as usage_stats  # 1.3 stats (not `stats`: that name is the /api/stats route below)

load_dotenv(override=True)

app = FastAPI()

pcs_map: Dict[str, SmallWebRTCConnection] = {}

# Browser and bot are on the same machine, so no STUN server is needed.
ice_servers = []


TTS_MODEL = os.getenv("ULTRON_TTS", "mlx-community/Kokoro-82M-bf16")  # v1d + mood tags; Qwen3 clone was too slow on the Air (choppy)
# Whisper small: 0.24 s/turn vs 1.0 s for large-v3-turbo, same accuracy in tests. Streamed Parakeet
# (ULTRON_STT=mlx-community/parakeet-tdt-0.6b-v3) gives live words but misheard the user's voice (2026-10-25).
STT_MODEL = os.getenv("ULTRON_STT", "mlx-community/whisper-small-mlx")
PARAKEET = "parakeet" in STT_MODEL.lower()
VAD_STOP = 0.2  # silence before VAD calls the end of speech
LLM_URL = os.getenv("ULTRON_LLM_URL", "http://127.0.0.1:8080/v1")  # llama-server started by run.sh

# Reply-time log: one line per turn, user stopped speaking -> bot started speaking, plus a per-stage TURN line.
logger.add(Path(__file__).parent / "latency.log", filter=lambda r: "LATENCY" in r["message"] or r["message"].startswith("TURN"), level="DEBUG")


def instructions(pid):
    # ponytail: time is fixed at session start (or the last personality switch); add a clock tool for long sessions
    known = memory.profile()  # 0.11: the most useful facts, about 300 words; empty until something is learned
    return (personality.prompt(pid) + "\n" + place.line() + (f"\n\n{known}\n" if known else "")
            + f"\nThe current local date and time is {datetime.now():%A %d %B %Y, %H:%M}.")


class StageTimer(BaseObserver):
    """One TURN line per reply: where the time between the user going quiet and Ultron's first sound goes.
    end = last VAD speech end (VAD fires stop_secs after real silence) · turn = Smart Turn decided ·
    stt = transcript ready · llm = first talker token · tts = first audio rendered · out = audio starts playing."""

    def __init__(self, vad_stop_secs):
        super().__init__()
        self.vad_stop_secs, self.seen, self.t = vad_stop_secs, set(), {}
        self.bot_speaking, self.cut_at = False, None

    async def on_push_frame(self, data):
        f, now = data.frame, time.monotonic()
        if f.id in self.seen:  # observers see a frame at every hop; keep the first
            return
        self.seen.add(f.id)
        if len(self.seen) > 5000:
            self.seen.clear()
        t = self.t
        if isinstance(f, VADUserStoppedSpeakingFrame):
            t.clear()
            t["end"] = now - self.vad_stop_secs
        elif isinstance(f, UserStartedSpeakingFrame):
            t.clear()
            if self.bot_speaking:
                self.cut_at = now  # user talked over Ultron: time until his audio stops
        elif isinstance(f, BotStoppedSpeakingFrame):
            self.bot_speaking = False
            if self.cut_at:
                logger.info(f"TURN interrupt stop {now - self.cut_at:.2f}s")
                self.cut_at = None
        elif isinstance(f, UserStoppedSpeakingFrame) and "end" in t:
            t["turn"] = now
        elif isinstance(f, TranscriptionFrame) and "turn" in t and "stt" not in t:
            t["stt"] = now
        elif isinstance(f, LLMTextFrame) and "stt" in t and "llm" not in t:
            t["llm"] = now
        elif isinstance(f, TTSAudioRawFrame) and "llm" in t and "tts" not in t:
            t["tts"] = now
        elif isinstance(f, BotStartedSpeakingFrame) and not self.bot_speaking and "tts" not in t:
            self.bot_speaking = True
        elif isinstance(f, BotStartedSpeakingFrame) and "tts" in t:
            self.bot_speaking = True
            t["out"] = now
            keys, prev, parts = ["end", "turn", "stt", "llm", "tts", "out"], t["end"], []
            for k in keys[1:]:
                parts.append(f"{k} {t[k] - prev:.2f}")
                prev = t[k]
            logger.info(f"TURN total {t['out'] - t['end']:.2f}s | " + " | ".join(parts))
            t.clear()


SESSIONS = []  # TaskMarker of each connected page, newest last
REFRESH = set()  # per session: rebuild the talker's instructions (the location changed)
PENDING = []  # task results that ended while no page was connected; reported to the next session


async def route_task_event(event):
    """Send a task event to the session that started the task, else the newest session, else keep the result."""
    usage_stats.record_task(event)  # 1.3: one requests.jsonl line when a task ends (script, local or Claude)
    routines.SCHED.task_event(event)  # 0.12: a unit finishing can start a routine
    owner = next((m for m in SESSIONS if event["id"] in m.mine), SESSIONS[-1] if SESSIONS else None)
    if owner:
        await owner.on_task_event(event)
    elif event["status"] in ("done", "failed", "needs"):
        PENDING.append(event)


async def send_pages(data):
    """An RTVI server message to every connected page. False when none is connected."""
    live = [m for m in SESSIONS if m.queue]
    for m in live:
        await m._ui(data)
    return bool(live)


gate.send = send_pages
LOOP = None  # the server's event loop, for timers that fire on their own thread


@app.on_event("startup")
async def _keep_loop():
    global LOOP
    LOOP = asyncio.get_running_loop()


MEMORY_TASK = None  # 0.11: overnight learning, once a day plus a catch-up at startup


@app.on_event("startup")
async def _memory_nightly():
    global MEMORY_TASK
    MEMORY_TASK = asyncio.create_task(memory.nightly())


async def say_everywhere(text):
    """A timer or alarm went off: say it in every connected session (a sound and a notification play anyway)."""
    for m in SESSIONS:
        if m.queue:
            await m.queue([TTSSpeakFrame(text)])


helpers.announce = lambda text: LOOP and asyncio.run_coroutine_threadsafe(say_everywhere(text), LOOP)
TASKS = TaskRunner(route_task_event)  # server-wide: a closed or reloaded page no longer cancels tasks


async def run_bot(webrtc_connection):
    transport = SmallWebRTCTransport(
        webrtc_connection=webrtc_connection,
        params=TransportParams(
            audio_in_enabled=True,
            audio_out_enabled=True,
            vad_analyzer=SileroVADAnalyzer(params=VADParams(stop_secs=VAD_STOP)),
            turn_analyzer=LocalSmartTurnAnalyzerV2(
                smart_turn_model_path="",  # Download from HuggingFace
                # Max silence when Smart Turn thinks you are mid-sentence (default 3 s felt like a stall; 1.5 s still added
                # whole seconds to some live turns).
                params=SmartTurnParams(stop_secs=1.0),
            ),
        ),
    )

    stt = ParakeetSTTServiceMLX(model=STT_MODEL) if PARAKEET else WhisperSTTServiceMLX(model=STT_MODEL)

    who = personality.current()
    tts = TTSMLXIsolated(model=TTS_MODEL, voice=personality.ALL[who]["voice"], sample_rate=24000)
    tts.set_voice(personality.ALL[who]["voice"], personality.ALL[who]["depth"])
    # tts = TTSMLXIsolated(model="Marvis-AI/marvis-tts-250m-v0.1", voice=None)
    health.watch_tts(tts)  # 1.4: /api/health reports this session's TTS worker

    # 1.4: the local llama-server (no key, one model: the name is ignored), or the cloud fallback when it is set up
    # and the local talker is down or the Mac is on battery below 20% (health.talker_for_session logs the choice).
    talker = await health.talker_for_session(LLM_URL)
    llm = OpenAILLMService(
        api_key=talker["key"],
        model=talker["model"],
        # model="google/gemma-3-12b",  # Medium-sized model. Uses ~8.5GB of RAM.
        # model="mlx-community/Qwen3-235B-A22B-Instruct-2507-3bit-DWQ", # Large model. Uses ~110GB of RAM!
        base_url=talker["url"],
        max_tokens=300,
    )

    context = OpenAILLMContext(
        [
            {
                "role": "user",
                # ponytail: time is fixed at session start; add a clock tool if sessions run for hours
                "content": instructions(who),
            }
        ],
    )
    context_aggregator = llm.create_context_aggregator(
        context,
        # Whisper local service isn't streaming, so it delivers the full text all at
        # once, after the UserStoppedSpeaking frame. Set aggregation_timeout to a
        # a de minimus value since we don't expect any transcript aggregation to be
        # necessary.
        user_params=LLMUserAggregatorParams(aggregation_timeout=0.05),
    )

    #
    # RTVI events for Pipecat client UI
    #
    rtvi = RTVIProcessor(config=RTVIConfig(config=[]))

    # Background tasks: the talker writes [task: ...]; the marker starts a Claude worker run and reports back.
    # The runner is server-wide, so tasks outlive the page that started them.
    marker = TaskMarker()
    marker.runner = TASKS
    SESSIONS.append(marker)
    marker.context = context  # read-only: the approval guard checks the user's own last words

    addressee = Addressee(context)
    turns = TurnLog()  # 0.11: each finished turn goes to ~/.ultron/conversations/ for memory
    pipeline = Pipeline(
        [
            transport.input(),
            stt,
            rtvi,
            addressee,  # 0.9.1: Listening mode drops turns not meant for Ultron
            turns.ear,  # 0.11: the user's words, for the conversation log
            ControlWords(),
            context_aggregator.user(),
            llm,
            marker,
            turns,  # 0.11: Ultron's reply and any tool that ran, for the conversation log
            tts,
            transport.output(),
            context_aggregator.assistant(),
        ]
    )

    task = PipelineTask(
        pipeline,
        params=PipelineParams(
            enable_metrics=True,
            enable_usage_metrics=True,
        ),
        observers=[RTVIObserver(rtvi), UserBotLatencyLogObserver(), StageTimer(VAD_STOP), RoutineTurns()],
        idle_timeout_secs=None,  # an assistant left open shouldn't hang up after 5 min of silence
    )

    marker.queue = task.queue_frames

    async def apply_personality(pid):
        """A switch from any page, the menu or by voice: new instructions and voice, same conversation."""
        msgs = context.get_messages()
        msgs[0] = {**msgs[0], "content": instructions(pid)}
        context.set_messages(msgs)
        tts.set_voice(personality.ALL[pid]["voice"], personality.ALL[pid]["depth"])
        # No spoken line: the entrance, the chirp and the new voice on the next reply say it (user, 2026-10-25).
        await task.queue_frames([RTVIServerMessageFrame(data={"type": "personality", **personality.public(pid)})])

    personality.listeners.add(apply_personality)

    async def refresh_instructions():
        """The location changed: same personality, new location line."""
        msgs = context.get_messages()
        msgs[0] = {**msgs[0], "content": instructions(personality.current())}
        context.set_messages(msgs)

    REFRESH.add(refresh_instructions)

    @rtvi.event_handler("on_client_ready")
    async def on_client_ready(rtvi):
        await rtvi.set_bot_ready()
        # No spoken greeting: the page's summon animation and chirp say Ultron is on.
        while PENDING:  # results that finished while no page was connected: report them in this session
            await marker.on_task_event(PENDING.pop(0))
        await routines.SCHED.session_ready()  # 0.12: say what routines held while no page was connected

    # SmallWebRTC's event is on_client_disconnected; ending the task frees the session's TTS worker.
    @transport.event_handler("on_client_disconnected")
    async def on_client_disconnected(transport, client):
        logger.info("Client disconnected, ending session (its tasks keep running)")
        if marker in SESSIONS:
            SESSIONS.remove(marker)
        personality.listeners.discard(apply_personality)
        listen.ACTIVE.discard(addressee)
        REFRESH.discard(refresh_instructions)
        turns.flush()  # 0.11: a turn still open is logged
        health.unwatch_tts(tts)
        await task.cancel()

    runner = PipelineRunner(handle_sigint=False)

    await runner.run(task)


app.mount("/client", SmallWebRTCPrebuiltUI)  # Pipecat's test page, kept as a fallback
@app.middleware("http")
async def ui_no_cache(request, call_next):
    """The page and orb.js change between versions; make the app's web view revalidate them (cheap, ETag)."""
    resp = await call_next(request)
    if request.url.path.startswith("/ui"):
        resp.headers["Cache-Control"] = "no-cache"
    return resp


app.mount("/ui", StaticFiles(directory=Path(__file__).parent / "ui", html=True), name="ui")  # presence view


@app.get("/", include_in_schema=False)
async def root():
    return RedirectResponse(url="/ui/")


@app.get("/api/strings", include_in_schema=False)
async def strings_log():
    """Last five Strings gate decisions, newest first, for the presence view."""
    log = Path.home() / ".strings" / "log.jsonl"
    if not log.exists():
        return []
    rows = [json.loads(line) for line in log.read_text().splitlines()[-5:] if line.strip()]
    return [{"tool": r["tool"], "decision": r["decision"], "reason": r["reason"]} for r in reversed(rows)]


LOCAL = ("127.0.0.1", "::1", "localhost")


@app.post("/api/gate/ask", include_in_schema=False)
async def gate_ask(body: dict, request: Request):
    """The Strings hook asks the app first. 503: no page connected, the hook shows the macOS dialog instead."""
    if request.client is None or request.client.host not in LOCAL:
        return JSONResponse({"error": "local only"}, 403)
    unit = body.get("unit") if isinstance(body.get("unit"), str) else "Ultron"
    rid = await gate.ask(unit[:20], str(body.get("tool", ""))[:40], body.get("input"), bool(body.get("can_remember")))
    return {"id": rid} if rid else JSONResponse({"error": "no page"}, 503)


@app.get("/api/gate/answer", include_in_schema=False)
async def gate_answer(id: str, request: Request):
    if request.client is None or request.client.host not in LOCAL:
        return JSONResponse({"error": "local only"}, 403)
    return {"answer": await gate.result(id)}


@app.post("/api/gate/decide", include_in_schema=False)
async def gate_decide(body: dict):
    """A click in the page or the native bubble. Needs the token only the page received."""
    why = await gate.decide(body.get("id"), body.get("token"), body.get("answer"))
    return {"ok": True} if why == "ok" else JSONResponse({"error": why}, 403 if why == "token" else 404 if why == "unknown" else 400)


# ---------- 1.1 phone approvals (ntfy, see phone.py) ----------
import phone  # noqa: E402


@app.on_event("startup")
async def _phone_start():
    phone.start()  # watches the gate; listens for the phone's answers if phone approvals are on


@app.get("/api/phone", include_in_schema=False)
async def get_phone(request: Request):
    """Whether phone approvals are on, and the ask topic to subscribe to in the ntfy app. Local only."""
    if request.client is None or request.client.host not in LOCAL:
        return JSONResponse({"error": "local only"}, 403)
    return phone.status()


@app.post("/api/phone", include_in_schema=False)
async def set_phone(body: dict, request: Request):
    """{"state": "on" | "off" | "new"}: "on" makes the topics the first time, "new" replaces them. Local only."""
    if request.client is None or request.client.host not in LOCAL:
        return JSONResponse({"error": "local only"}, 403)
    state = body.get("state")
    if state not in ("on", "off", "new"):
        return JSONResponse({"error": "state is on, off or new"}, 400)
    if state == "off":
        phone.turn_off()
    else:
        phone.show(phone.turn_on(new=state == "new"))
    return phone.status()
# ---------- end 1.1 phone ----------


@app.get("/api/stats", include_in_schema=False)
async def stats():
    """Today's unit use and median reply time, for the full view's status bar."""
    log, day, times = Path(__file__).parent / "latency.log", f"{datetime.now():%Y-%m-%d}", []
    if log.exists():
        for line in log.read_text().splitlines()[-2000:]:
            if line.startswith(day) and "TURN total " in line:
                try:
                    times.append(float(line.split("TURN total ")[1].split("s")[0]))
                except ValueError:
                    pass
    times.sort()
    return {"today": usage_today(), "reply_median": round(times[len(times) // 2], 2) if times else None}


# ---- 1.3 stats and 1.4 health ----
@app.get("/api/stats/usage", include_in_schema=False)
async def stats_usage():
    """Today, the last 7 and 14 days, and the 0.13-beta checks (a)-(e), for the full view's STATS card."""
    return await asyncio.to_thread(usage_stats.summary)


@app.get("/api/health", include_in_schema=False)
async def get_health():
    """Each part's state (talker, TTS, Claude worker, server, battery) and the talker fallback."""
    return health.report()


@app.on_event("startup")
async def _health_start():
    health.start(LLM_URL)


@app.on_event("shutdown")
async def _health_stop():
    health.stop()


@app.get("/api/personality", include_in_schema=False)
async def get_personality():
    """The current personality and the list, for the page and the menu."""
    return {"current": personality.public(personality.current()), "all": [personality.public(p) for p in personality.ALL]}


@app.post("/api/personality/{pid}", include_in_schema=False)
async def set_personality(pid: str):
    """Switch (menu, page, scripts): every connected session changes voice and manner."""
    if not await personality.switch(pid):
        return {"ok": False, "error": f"unknown personality {pid!r}"}
    return {"ok": True, "current": personality.public(pid)}


@app.post("/api/location", include_in_schema=False)
async def set_location(d: dict):
    """The Mac app's location (city, region, country, lat, lon): saved and put in every session's instructions."""
    saved = place.save(d)
    for cb in list(REFRESH):
        await cb()
    logger.info(f"Location: {place.name(saved) or 'unknown'}")
    return {"ok": True, "location": saved}


@app.get("/api/location", include_in_schema=False)
async def get_location():
    return {"location": place.get(), "name": place.name()}


# ---------- 0.12 routines and briefings (routines.py, briefing.py) ----------
import routines


class RoutineTurns(BaseObserver):
    """After each of the user's turns that reaches Ultron (past the Listening check), once the reply is said, tell
    the scheduler: the first turn of the day brings the morning briefing, and anything held is said then."""

    def __init__(self):
        super().__init__()
        self.replied, self.waiting = asyncio.Event(), None

    async def on_push_frame(self, data):
        if isinstance(data.frame, TranscriptionFrame) and isinstance(data.source, Addressee):
            self.replied.clear()
            if not (self.waiting and not self.waiting.done()):
                self.waiting = asyncio.create_task(self._after_reply())
        elif isinstance(data.frame, BotStoppedSpeakingFrame):
            self.replied.set()

    async def _after_reply(self):
        try:
            await asyncio.wait_for(self.replied.wait(), 10)
        except asyncio.TimeoutError:
            pass
        await routines.SCHED.event("turn")


async def routine_speak(text):
    """A routine's line, said in every connected session in a quiet moment. False when none is connected."""
    live = [m for m in SESSIONS if m.queue]
    for m in live:
        await m._quiet()
        await m.queue([TTSSpeakFrame(text)])
    return bool(live)


routines.ENV.speak = routine_speak
routines.ENV.present = lambda: any(m.queue for m in SESSIONS)
routines.ENV.start_unit = lambda brief: TASKS.start(brief)


@app.on_event("startup")
async def _start_routines():
    routines.SCHED.start()  # time triggers each minute, Wi-Fi and internet every two minutes


@app.post("/api/event", include_in_schema=False)
async def routine_event(d: dict, request: Request):
    """The Mac app reports unlock and wake (mac/Sources/Ultron/Events.swift); routines on those events run."""
    if request.client is None or request.client.host not in LOCAL:
        return JSONResponse({"error": "local only"}, 403)
    name = str(d.get("event", ""))
    if name not in routines.EVENTS and not (name.startswith("wifi:") and 5 < len(name) <= 65 and "|" not in name):
        return JSONResponse({"error": "unknown event"}, 400)
    await routines.SCHED.event(name)
    return {"ok": True}


@app.get("/api/routines", include_in_schema=False)
async def get_routines():
    """Every routine, for the full view."""
    return [{"name": r["name"], "when": routines.say_trigger(r["trigger"]), "does": routines.say_action(r["action"]),
             "enabled": r.get("enabled", True), "last_run": r.get("last_run")} for r in routines.load()]
# ---------- end of 0.12 ----------

# ---- 0.18 proactive ----
import proactive  # lines go out through routines.SCHED.deliver (spoken in a session, else a notification)


@app.on_event("startup")
async def _start_proactive():
    proactive.HELPER.start()  # battery every 5 min, disk hourly, backup daily, leave-now only on days with a placed event
# ---- end 0.18 ----

# ---- 0.14 power: power modes, idle unload, quiet in calls, privacy log ----
import calls  # noqa: E402
import power  # noqa: E402
import privacy  # noqa: E402
import unload  # noqa: E402

# Quiet in calls: routines and timers don't speak while another app uses the mic or camera (answers still do).
routines.ENV.busy = calls.quiet_busy(routines.ENV.busy)
helpers.announce = calls.quiet_announce(helpers.announce)
proactive.quiet = calls.in_call


@app.on_event("startup")
async def _start_unload():
    unload.start(busy=lambda: bool(TASKS.running))  # a running unit may be using the local model: never unload then


@app.get("/api/power", include_in_schema=False)
async def power_get():
    r = await asyncio.to_thread(power.report)
    return {**r, "policy": power.policy()}


@app.post("/api/power", include_in_schema=False)
async def power_post(d: dict, request: Request):
    """{"event": "changed"} from the app (power source or Low Power Mode changed), or {"mode": saver|balanced|plugged|auto}."""
    if request.client is None or request.client.host not in LOCAL:
        return JSONResponse({"error": "local only"}, 403)
    if d.get("event") == "changed":
        power.POWER.event()
    mode = d.get("mode")
    if mode is not None:
        if mode not in power.PINS:
            return JSONResponse({"ok": False, "error": "unknown mode"}, 400)
        await asyncio.to_thread(power.POWER.set_pin, mode)
    return {"ok": True, **(await asyncio.to_thread(power.report))}


@app.get("/api/privacy/today", include_in_schema=False)
async def privacy_today(request: Request):
    if request.client is None or request.client.host not in LOCAL:
        return JSONResponse({"error": "local only"}, 403)
    return await asyncio.to_thread(privacy.summary)


@app.delete("/api/privacy/today", include_in_schema=False)
async def privacy_delete(request: Request):
    """Asks first, like the voice command (never "Always allow")."""
    if request.client is None or request.client.host not in LOCAL:
        return JSONResponse({"error": "local only"}, 403)
    if not await tools.approve("privacy", "delete"):
        return {"ok": False, "said": "Left it."}
    return {"ok": True, "said": await asyncio.to_thread(privacy.say_delete)}
# ---- end 0.14 power ----

# ---- orb UI: tap the orb while Ultron speaks to stop him ----
@app.post("/api/interrupt", include_in_schema=False)
async def interrupt(request: Request):
    if request.client is None or request.client.host not in LOCAL:
        return JSONResponse({"error": "local only"}, 403)
    live = [m for m in SESSIONS if m.queue]
    return {"ok": bool(live) and await live[-1].interrupt()}
# ---- end orb UI ----


@app.post("/api/say", include_in_schema=False)
async def say(d: dict):
    """Typed text (full view): goes in as the user's turn in the newest session, like speech. Never answers a voice
    approval."""
    text = str(d.get("text", "")).strip()[:1000]
    live = [m for m in SESSIONS if m.queue]
    if not text or not live:
        return {"ok": False, "error": "nothing typed" if not text else "no session"}
    await live[-1].queue([TranscriptionFrame(text, "typed", time_now_iso8601())])
    return {"ok": True}


# ---- 0.17 apps: the Services menu and ultron:// links (apps.py; the app side is mac/Sources/Ultron/Apps.swift) ----
import apps  # noqa: E402
import mac_actions  # noqa: E402
import tools  # noqa: E402
from pipecat.frames.frames import LLMMessagesAppendFrame  # noqa: E402

LINKS = apps.Throttle(3.0)  # any web page can open an ultron:// link: one every 3 s at most
OWN_PAGE = ("http://localhost:7860", "http://127.0.0.1:7860")


def from_app(request):
    """The Mac app (its requests carry no Origin) or this server's own page. A web page's request carries its Origin,
    so a page in the browser can't use these routes even with the Mac's address."""
    if request.client is None or request.client.host not in LOCAL:
        return False
    origin = request.headers.get("origin")
    return origin is None or origin in OWN_PAGE


async def newest_session(wait=15.0):
    """The newest connected session. Waits a little: a link can launch the app, and the page connects later."""
    end = time.monotonic() + wait
    while True:
        live = [m for m in SESSIONS if m.queue]
        if live or time.monotonic() >= end:
            return live[-1] if live else None
        await asyncio.sleep(0.5)


async def _ask_now(m, note):
    await m._quiet()  # not over Ultron's own sentence
    await m.queue([LLMMessagesAppendFrame([{"role": "user", "content": note}], run_llm=True)])


async def ask_shared(text, source):
    """Shared text goes to the talker as data (apps.wrap), never as the user's words: it skips the quick commands,
    can't answer an approval, and every change in the reply asks first (taskmarker.shared_turn)."""
    note = apps.wrap(text, source)
    if not note:
        return JSONResponse({"ok": False, "error": "nothing to ask about"}, 400)
    m = await newest_session()
    if not m:
        return JSONResponse({"ok": False, "error": "no session"}, 503)
    logger.info(f"Shared text from {source}: {len(text)} characters")
    asyncio.create_task(_ask_now(m, note))
    return {"ok": True}


async def say_or_notify(text):
    if not await routine_speak("[calm] " + text):
        routines.notify(text)


@app.post("/api/ask", include_in_schema=False)
async def ask(d: dict, request: Request):
    """{text, source}: "services" (Ask Ultron About This) or "link". The text is data for the talker."""
    if not from_app(request):
        return JSONResponse({"error": "local only"}, 403)
    source = str(d.get("source", ""))
    if source not in apps.SOURCES:
        return JSONResponse({"ok": False, "error": "unknown source"}, 400)
    if source == "link" and not LINKS.allow():
        return JSONResponse({"ok": False, "error": "too many links"}, 429)
    return await ask_shared(str(d.get("text", "")), source)


@app.post("/api/link", include_in_schema=False)
async def open_link(d: dict, request: Request):
    """{url}: an ultron:// link the app received. ask: answered as data; brief: the briefing (read-only); routine:
    runs only after the user says yes (never "Always allow"); show: the app opens the full view itself."""
    if not from_app(request):
        return JSONResponse({"error": "local only"}, 403)
    found = apps.parse_link(d.get("url", ""))
    if not found:
        return JSONResponse({"ok": False, "error": "unknown link"}, 400)
    kind, arg = found
    if kind == "show":
        return {"ok": True}
    if not LINKS.allow():
        return JSONResponse({"ok": False, "error": "too many links"}, 429)
    if kind == "ask":
        return await ask_shared(arg, "link")
    if kind == "brief":
        async def brief():
            await say_or_notify(await asyncio.to_thread(mac_actions.run, "routine", "briefing"))
        asyncio.create_task(brief())
        return {"ok": True}
    r = routines.find(arg)
    if not r:
        return JSONResponse({"ok": False, "error": "no such routine"}, 404)
    async def run_routine():
        if await tools.approve("link", f"run the {r['name']} routine"):  # "link" is never remembered
            await routines.SCHED.fire(r, datetime.now(), "link")
    asyncio.create_task(run_routine())
    return {"ok": True, "asking": True}


@app.post("/api/remind", include_in_schema=False)
async def remind_this(d: dict, request: Request):
    """{text, source: "services"}: Remind Me About This. The user picked it from the menu, so it doesn't ask; links
    can't add reminders. The title is the text's first line, never parsed for a time (it is data)."""
    if not from_app(request):
        return JSONResponse({"error": "local only"}, 403)
    if d.get("source") != "services":
        return JSONResponse({"ok": False, "error": "unknown source"}, 400)
    title = apps.reminder_title(d.get("text", ""))
    if not title:
        return JSONResponse({"ok": False, "error": "no text"}, 400)
    ok, out = await asyncio.to_thread(tools.ctl, "remind", title)
    asyncio.create_task(say_or_notify("Added it to your reminders." if ok else (out or "Couldn't add the reminder.")))
    return {"ok": ok}
# ---- end 0.17 apps ----


@app.post("/api/listen/open", include_in_schema=False)
async def listen_open():
    """The page turned the mic on: the user summoned Ultron, so the next turns need no name."""
    for a in list(listen.ACTIVE):
        await a.summoned()
    return {"ok": True}


@app.get("/api/listen", include_in_schema=False)
async def get_listen():
    return {"mode": listen.mode()}


@app.post("/api/listen/{m}", include_in_schema=False)
async def set_listen(m: str):
    """'addressed': answer only when meant for Ultron (name, follow-ups, or the decision layer); 'always': every turn."""
    if m not in ("addressed", "always"):
        return {"ok": False}
    listen.set_mode(m)
    return {"ok": True, "mode": m}


@app.get("/api/wallpaper", include_in_schema=False)
async def wallpaper():
    """The current desktop picture, blurred behind the presence view. Read live, never copied into the repo."""
    out = subprocess.run(["osascript", "-e", 'tell application "System Events" to get picture of desktop 1'],
                         capture_output=True, text=True, timeout=5).stdout.strip()
    return FileResponse(out) if out and Path(out).is_file() else RedirectResponse("/ui/")


@app.post("/api/offer")
async def offer(request: dict, background_tasks: BackgroundTasks):
    pc_id = request.get("pc_id")

    if pc_id and pc_id in pcs_map:
        pipecat_connection = pcs_map[pc_id]
        logger.info(f"Reusing existing connection for pc_id: {pc_id}")
        await pipecat_connection.renegotiate(
            sdp=request["sdp"],
            type=request["type"],
            restart_pc=request.get("restart_pc", False),
        )
    else:
        pipecat_connection = SmallWebRTCConnection(ice_servers)
        await pipecat_connection.initialize(sdp=request["sdp"], type=request["type"])

        @pipecat_connection.event_handler("closed")
        async def handle_disconnected(webrtc_connection: SmallWebRTCConnection):
            logger.info(f"Discarding peer connection for pc_id: {webrtc_connection.pc_id}")
            pcs_map.pop(webrtc_connection.pc_id, None)

        # Run example function with SmallWebRTC transport arguments.
        background_tasks.add_task(run_bot, pipecat_connection)

    answer = pipecat_connection.get_answer()
    # Updating the peer connection inside the map
    pcs_map[answer["pc_id"]] = pipecat_connection

    return answer


@asynccontextmanager
async def lifespan(app: FastAPI):
    yield  # Run app
    coros = [pc.disconnect() for pc in pcs_map.values()]
    await asyncio.gather(*coros)
    pcs_map.clear()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Pipecat Bot Runner")
    parser.add_argument(
        "--host", default="localhost", help="Host for HTTP server (default: localhost)"
    )
    parser.add_argument(
        "--port", type=int, default=7860, help="Port for HTTP server (default: 7860)"
    )
    args = parser.parse_args()

    # Load speech-to-text once per server, not on the first sentence of each session (first turn took ~4 s).
    import numpy as np

    if PARAKEET:
        import parakeet_stt
        parakeet_stt.warm(STT_MODEL)
    else:
        import mlx_whisper
        mlx_whisper.transcribe(np.zeros(16000, dtype=np.float32), path_or_hf_repo=STT_MODEL)
    # Warm the talker: llama-server keeps the processed prompt, so the persona is read once here instead of on the
    # first turn of each session (the first reply's llm stage took about 3 s, later ones about 0.2 s).
    import json, urllib.request
    try:
        warm = json.dumps({"model": "ultron", "max_tokens": 1, "messages": [{"role": "user", "content": personality.prompt(personality.current())}]})
        urllib.request.urlopen(urllib.request.Request(LLM_URL + "/chat/completions", warm.encode(),
                                                      {"Content-Type": "application/json"}), timeout=60).read()
    except Exception as e:
        logger.warning(f"Talker warm-up failed ({e}); the first reply will be slower")
    # A connected page would hold a graceful shutdown open forever; 2 s is enough to finish in-flight requests.
    uvicorn.run(app, host=args.host, port=args.port, timeout_graceful_shutdown=2)
