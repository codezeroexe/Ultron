"""Health checks and restarts (1.4): every 30 s, is each part of Ultron up? Shown at /api/health and as a dot in the
full view's status bar.

Parts:
- talker: llama-server, started by run.sh. It answers GET /health with 200, or 503 while it loads the model. If it
  stops answering and this backend started it (run.sh exports ULTRON_LLAMA_OWNED=1), it is started again with
  run.sh's command line; at most 3 restarts in 10 minutes, then it gives up. A llama-server someone else runs
  (attached) is never touched.
- tts: each session's Kokoro worker process. A dead worker starts again on the session's next sentence
  (tts_mlx_isolated); here it is only reported.
- worker: the Claude worker (worker/ask.sh): the claude command is installed and Claude's API is reachable.
- server: this Pipecat server; if /api/health answers, it is up. The Mac app (Backend.swift) restarts it.
- battery: the Mac's charge (pmset), for the fallback.

Cloud fallback for the talker, off unless ULTRON_CLOUD_LLM_URL and ULTRON_CLOUD_LLM_MODEL are set (and
ULTRON_CLOUD_LLM_KEY when the endpoint needs one; any OpenAI-compatible endpoint): a new session talks to the
cloud talker when the local one is not answering or the Mac is on battery below 20%. It is logged every time.
A session keeps the talker it started with.
"""
import asyncio
import os
import re
import shutil
import signal
import subprocess
import time
import urllib.error
import urllib.request
from pathlib import Path
from urllib.parse import urlparse

try:
    from loguru import logger
except ImportError:  # the self-check runs with plain python3 too
    import logging
    logging.basicConfig(level=logging.INFO)
    logger = logging.getLogger("health")

HERE = Path(__file__).parent
INTERVAL = 30  # seconds between checks
PROBE_SECS = 3  # a /health answer takes milliseconds; this is generous
RETRY_SECS = 2  # a failed probe is tried once more before the talker counts as down
LOAD_SECS = 180  # a restarted llama-server may take this long to load the model
MAX_RESTARTS, RESTART_WINDOW = 3, 600
LOW_BATTERY = 20  # percent
_NET = urllib.request.build_opener(urllib.request.ProxyHandler({}))  # localhost: never through a proxy


def probe(url, timeout=PROBE_SECS):
    """llama-server at `url` (…/v1 or the bare host): "ok", "loading" (503 while the model loads) or "down"."""
    base = url.rstrip("/")
    base = base[:-3] if base.endswith("/v1") else base
    try:
        with _NET.open(base + "/health", timeout=timeout) as r:
            return "ok" if r.status == 200 else "down"
    except urllib.error.HTTPError as e:
        return "loading" if e.code == 503 else "down"
    except (OSError, ValueError):
        return "down"


def llama_cmd(model, port):
    """The talker's command line. Keep in step with run.sh (the self-check compares them)."""
    return ["llama-server", "-m", str(model), "--host", "127.0.0.1", "--port", str(port), "-ngl", "99", "-c", "8192",
            "-fa", "on", "--jinja", "--reasoning-budget", "0", "--chat-template-kwargs", '{"enable_thinking":false}']


def spawn(cmd):
    """Start llama-server in this process group (the Mac app's stop ends it with the rest), logging like run.sh."""
    log = open(HERE / "llama-server.log", "a")
    try:
        return subprocess.Popen(cmd, stdout=log, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL)
    finally:
        log.close()


def is_llama(pid):
    """True when process `pid` is a llama-server (never kill a reused pid)."""
    try:
        out = subprocess.run(["ps", "-p", str(pid), "-o", "comm="], capture_output=True, text=True, timeout=3).stdout
    except (OSError, subprocess.TimeoutExpired):
        return False
    return "llama" in out


def _gone(pid):
    try:
        os.waitpid(pid, os.WNOHANG)  # reap it if it is our own child
    except ChildProcessError:
        pass
    try:
        os.kill(pid, 0)
        return False
    except ProcessLookupError:
        return True
    except PermissionError:
        return False


def stop_pid(pid, wait=5.0):
    """SIGTERM, then SIGKILL after `wait` seconds."""
    try:
        os.kill(pid, signal.SIGTERM)
    except (ProcessLookupError, PermissionError):
        return
    end = time.monotonic() + wait
    while time.monotonic() < end:
        if _gone(pid):
            return
        time.sleep(0.1)
    try:
        os.kill(pid, signal.SIGKILL)
    except (ProcessLookupError, PermissionError):
        pass
    _gone(pid)


class Talker:
    """llama-server's state: unknown, ok, starting (loading the model), down, restarting, gave up."""

    def __init__(self, url, owned=None, pid=None, model=None, spawn=spawn, probe=probe, is_llama=is_llama,
                 clock=time.monotonic, retry_secs=RETRY_SECS):
        self.url = url
        self.owned = os.getenv("ULTRON_LLAMA_OWNED") == "1" if owned is None else owned
        self.pid = pid if pid is not None else int(os.getenv("ULTRON_LLAMA_PID") or 0) or None  # run.sh's llama-server
        self.model = model or os.getenv("ULTRON_LLAMA_MODEL")
        self.spawn, self.probe, self.is_llama, self.clock, self.retry_secs = spawn, probe, is_llama, clock, retry_secs
        self.state, self.detail, self.since = "unknown", "", clock()
        self.restarts, self.restarted_at, self.proc = [], None, None

    def _set(self, state, detail=""):
        if state != self.state:
            (logger.info if state in ("ok", "starting") else logger.warning)(
                f"Health: talker {self.state} -> {state}" + (f" ({detail})" if detail else ""))
            self.since = self.clock()
        self.state, self.detail = state, detail

    def _alive(self):
        return self.proc is None or self.proc.poll() is None

    async def check(self):
        if self.state == "parked":  # 0.14: stopped on purpose (idle in Saver), not a crash
            return
        got = await asyncio.to_thread(self.probe, self.url)
        if got == "down":  # a blip is not an outage
            await asyncio.sleep(self.retry_secs)
            got = await asyncio.to_thread(self.probe, self.url)
        if self.state == "parked":  # parked while the probe ran
            return
        now = self.clock()
        if got == "ok":
            self.restarted_at = None
            return self._set("ok")
        if got == "loading":
            return self._set("starting", "loading the model")
        if self.restarted_at is not None and now - self.restarted_at < LOAD_SECS and self._alive():
            return self._set("restarting", "started again, loading the model")
        if not self.owned:
            return self._set("down", "not answering; not started by Ultron, so left alone")
        if not self.model:
            return self._set("down", "not answering; model path unknown, can't restart")
        self.restarts = [t for t in self.restarts if now - t < RESTART_WINDOW]
        if len(self.restarts) >= MAX_RESTARTS:
            return self._set("gave up", f"{MAX_RESTARTS} restarts in {RESTART_WINDOW // 60} minutes; restart Ultron")
        self.restarts.append(now)
        ok = await asyncio.to_thread(self._restart)
        self.restarted_at = now
        self._set("restarting", f"restart {len(self.restarts)} of {MAX_RESTARTS}") if ok else \
            self._set("down", "llama-server would not start; see llama-server.log")

    def _restart(self):
        """Stop the old llama-server (only one this backend started), then start a new one on the same port."""
        port = urlparse(self.url).port or 8080
        logger.warning(f"Health: talker not answering on port {port}, restarting llama-server")
        self._stop()
        try:
            self.proc = self.spawn(llama_cmd(self.model, port))
            return True
        except OSError as e:
            logger.error(f"Health: could not start llama-server: {e}")
            self.proc = None
            return False

    def _stop(self):
        """End the llama-server: the one this module started, else run.sh's (checked to really be llama-server)."""
        if self.proc and self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.wait(5)
            except subprocess.TimeoutExpired:
                self.proc.kill()
        elif self.pid and self.is_llama(self.pid):
            stop_pid(self.pid)
        self.pid = None

    # ---- 0.14 power: idle unload (unload.py) ----
    # llama-server can't drop its model and keep running, so "unload" stops the process this backend owns. The state
    # "parked" tells check() it was stopped on purpose: no restart, no restart counted. unpark() starts it again with
    # run.sh's command; check() then treats it as a restart that is loading the model.
    def can_park(self):
        return bool(self.owned and self.model) and self.state == "ok"

    def park(self):
        if not self.can_park():
            return False
        self._set("parked", "stopped while idle to save power; starts again on the next turn")  # before stopping
        self._stop()
        return True

    def unpark(self):
        if self.state != "parked":
            return False
        port = urlparse(self.url).port or 8080
        try:
            self.proc = self.spawn(llama_cmd(self.model, port))
        except OSError as e:
            logger.error(f"Health: could not start llama-server again: {e}")
            self.proc = None
            self._set("down", "llama-server would not start; see llama-server.log")
            return False
        self.restarted_at = self.clock()
        self._set("restarting", "waking the model after an idle unload")
        return True
    # ---- end 0.14 power ----

    def close(self):
        """Server shutdown: end the llama-server this module started (run.sh ends its own)."""
        if self.proc and self.proc.poll() is None:
            self.proc.terminate()

    def report(self):
        return {"state": self.state, "detail": self.detail, "for": round(self.clock() - self.since),
                "owned": self.owned, "url": self.url}


# ---------- the other parts ----------
TTS = set()  # each live session's TTS service (tts_mlx_isolated.TTSMLXIsolated)


def watch_tts(tts):
    TTS.add(tts)


def unwatch_tts(tts):
    TTS.discard(tts)


def tts_state(services):
    """(state, detail) for the sessions' TTS workers."""
    services = list(services)
    if not services:
        return "idle", "no session"
    dead = sum(1 for t in services if not t.alive())
    n = f"{len(services)} session{'s' if len(services) > 1 else ''}"
    return ("ok", n) if not dead else ("restarting", f"{dead} of {n}: the worker starts again on the next sentence")


async def worker_state(which=shutil.which, online=None):
    """(state, detail) for the Claude worker."""
    if not which("claude"):
        return "missing", "the claude command is not installed or not on PATH"
    if online is None:
        from tasks import online
    if not await online():
        return "offline", "Claude can't be reached; talking and Mac controls still work"
    return "ok", ""


def battery(run=subprocess.run):
    """{"percent": 85, "on_battery": True}, or None (no battery, not a Mac)."""
    try:
        out = run(["pmset", "-g", "batt"], capture_output=True, text=True, timeout=3).stdout
    except (OSError, subprocess.TimeoutExpired):
        return None
    m = re.search(r"(\d{1,3})%", out or "")
    return {"percent": int(m.group(1)), "on_battery": "Battery Power" in out} if m else None


# ---------- cloud fallback ----------
def cloud():
    """The cloud talker's settings, or None when the fallback is off."""
    url, model = os.getenv("ULTRON_CLOUD_LLM_URL", "").strip(), os.getenv("ULTRON_CLOUD_LLM_MODEL", "").strip()
    if not (url and model):
        return None
    return {"where": "cloud", "url": url, "key": os.getenv("ULTRON_CLOUD_LLM_KEY", "").strip() or "none", "model": model}


def local(url):
    return {"where": "local", "url": url, "key": "none", "model": "ultron"}  # llama-server: no key, one model


def choose(local_state, batt, cloud_cfg, local_cfg):
    """(talker settings, why the cloud): the cloud only when it is set up and the local talker can't answer now or
    the Mac is on battery below LOW_BATTERY percent."""
    if not cloud_cfg:
        return local_cfg, ""
    if local_state != "ok":
        return cloud_cfg, f"the local talker is {local_state}"
    if batt and batt["on_battery"] and batt["percent"] < LOW_BATTERY:
        return cloud_cfg, f"on battery at {batt['percent']}%"
    return local_cfg, ""


LAST = {}  # the last session's choice, for /api/health


async def talker_for_session(local_url, probe=probe, battery=battery):
    """The talker a new session uses. With the fallback off, the local one, no checks at all."""
    cloud_cfg, local_cfg = cloud(), local(local_url)
    if not cloud_cfg:
        return local_cfg
    state = await asyncio.to_thread(probe, local_url, 1.5)
    batt = await asyncio.to_thread(battery)
    cfg, why = choose(state, batt, cloud_cfg, local_cfg)
    if why:
        logger.warning(f"Talker for this session: the cloud fallback at {urlparse(cfg['url']).hostname}, model "
                       f"{cfg['model']} ({why}). Unset ULTRON_CLOUD_LLM_URL to turn the fallback off.")
    else:
        logger.info("Talker for this session: local (cloud fallback set up, not needed)")
    LAST.clear()
    LAST.update({"where": cfg["where"], "why": why, "at": time.strftime("%H:%M")})
    return cfg


# ---------- the loop ----------
class Monitor:
    def __init__(self, talker, interval=INTERVAL, worker=worker_state, battery=battery):
        self.talker, self.interval, self._worker, self._battery = talker, interval, worker, battery
        self.worker, self.batt, self.checked, self.started = ("unknown", ""), None, None, time.time()

    async def check_once(self):
        await self.talker.check()
        self.worker = await self._worker()
        self.batt = await asyncio.to_thread(self._battery)
        self.checked = time.time()

    async def run(self):
        while True:
            try:
                await self.check_once()
            except Exception as e:  # a check must never stop the loop
                logger.warning(f"Health check failed: {e}")
            await asyncio.sleep(self.interval)

    def report(self):
        tts, tts_detail = tts_state(TTS)
        talker = self.talker.report()
        parts = {"talker": talker, "tts": {"state": tts, "detail": tts_detail},
                 "worker": {"state": self.worker[0], "detail": self.worker[1]},
                 "server": {"state": "ok", "detail": f"up {round((time.time() - self.started) / 60)} min"},
                 "battery": self.batt}
        ok = talker["state"] in ("ok", "parked") and tts in ("ok", "idle") and self.worker[0] == "ok"
        return {"ok": ok, "parts": parts, "fallback": {"on": cloud() is not None, "last_session": dict(LAST)},
                "checked": round(time.time() - self.checked) if self.checked else None}


MONITOR = None
_task = None


def start(llm_url):
    """Start the checks (bot.py, on server startup)."""
    global MONITOR, _task
    MONITOR = Monitor(Talker(llm_url))
    _task = asyncio.get_running_loop().create_task(MONITOR.run())
    t = MONITOR.talker
    logger.info(f"Health checks every {INTERVAL} s; talker {'started by Ultron (restarts allowed)' if t.owned else 'attached (never restarted)'}"
                f"; cloud fallback {'on' if cloud() else 'off'}")


def stop():
    if _task:
        _task.cancel()
    if MONITOR:
        MONITOR.talker.close()


def report():
    return MONITOR.report() if MONITOR else {"ok": False, "parts": {}, "fallback": {"on": cloud() is not None}, "checked": None}


if __name__ == "__main__":  # self-check: a fake llama-server on localhost, fake processes, no Mac, no network
    import http.server
    import shlex
    import threading

    # run.sh starts llama-server with the same flags as llama_cmd
    run_sh = (HERE.parent / "run.sh").read_text().replace("\\\n", " ")
    line = next(ln for ln in run_sh.splitlines() if ln.strip().startswith("llama-server "))
    words = shlex.split(line.split(">")[0])
    assert words == llama_cmd("$TALKER_MODEL", "$PORT"), (words, llama_cmd("$TALKER_MODEL", "$PORT"))
    assert "ULTRON_LLAMA_OWNED=1" in run_sh and "ULTRON_LLAMA_OWNED=0" in run_sh

    mode = {"code": 200}

    class Fake(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(mode["code"] if self.path == "/health" else 404)
            self.end_headers()
            self.wfile.write(b'{"status":"ok"}')

        def log_message(self, *a):
            pass

    class Server:
        def __init__(self, port=0):
            self.http = http.server.ThreadingHTTPServer(("127.0.0.1", port), Fake)
            self.port = self.http.server_address[1]
            threading.Thread(target=self.http.serve_forever, daemon=True).start()

        def close(self):
            self.http.shutdown()
            self.http.server_close()

    class Proc:  # a fake llama-server process
        def __init__(self, alive=True): self.alive = alive
        def poll(self): return None if self.alive else 1
        def terminate(self): self.alive = False
        def wait(self, t=None): return 1
        def kill(self): self.alive = False

    srv = Server()
    url = f"http://127.0.0.1:{srv.port}/v1"
    assert probe(url) == "ok"
    now = [1000.0]
    clock = lambda: now[0]
    spawned = []

    async def transitions():
        global srv
        old = subprocess.Popen(["sleep", "60"])  # stands in for run.sh's llama-server
        t = Talker(url, owned=True, pid=old.pid, model="/m/talker.gguf", clock=clock, retry_secs=0, is_llama=lambda p: True,
                   spawn=lambda cmd: spawned.append(cmd) or Proc())
        await t.check()
        assert t.state == "ok" and not spawned
        mode["code"] = 503
        await t.check()
        assert t.state == "starting" and not spawned  # loading the model is not down
        mode["code"] = 200
        srv.close()  # the talker stops answering
        await t.check()
        assert t.state == "restarting" and len(spawned) == 1 and old.poll() is not None, (t.state, spawned)  # old one stopped
        assert spawned[0] == llama_cmd("/m/talker.gguf", srv.port)
        now[0] += 30
        await t.check()
        assert t.state == "restarting" and len(spawned) == 1  # still loading: no second restart
        srv = Server(srv.port)  # the new llama-server is up
        now[0] += 30
        await t.check()
        assert t.state == "ok" and t.restarted_at is None
        # It keeps dying: three restarts in ten minutes, then it gives up.
        srv.close()
        t.spawn = lambda cmd: spawned.append(cmd) or Proc(alive=False)
        for n in (2, 3):
            now[0] += 30
            await t.check()
            assert t.state == "restarting" and len(spawned) == n, (n, t.state, len(spawned))
        now[0] += 30
        await t.check()
        assert t.state == "gave up" and len(spawned) == 3
        now[0] += RESTART_WINDOW
        await t.check()
        assert t.state == "restarting" and len(spawned) == 4  # the window passed: it tries again
        # Someone else's llama-server: reported, never restarted.
        a = Talker(url, owned=False, clock=clock, retry_secs=0, spawn=lambda cmd: spawned.append(cmd) or Proc())
        await a.check()
        assert a.state == "down" and "left alone" in a.detail and len(spawned) == 4

        # 0.14: parked on purpose (idle unload): stopped, never restarted by the checks, started again by unpark()
        srv = Server(srv.port)
        p = Talker(url, owned=True, model="/m/talker.gguf", clock=clock, retry_secs=0,
                   spawn=lambda cmd: spawned.append(cmd) or Proc())
        p.proc = Proc()
        assert not p.park()  # state unknown: only an answering talker is parked
        await p.check()
        assert p.can_park() and p.park() and p.state == "parked" and not p.proc.alive
        srv.close()
        now[0] += 30
        await p.check()
        assert p.state == "parked" and len(spawned) == 4 and not p.restarts  # no restart, none counted
        assert not a.park()  # someone else's llama-server is never stopped
        assert p.unpark() and p.state == "restarting" and len(spawned) == 5 and spawned[-1] == llama_cmd("/m/talker.gguf", srv.port)
        await p.check()
        assert p.state == "restarting" and len(spawned) == 5  # loading: no second start

        # TTS workers, the worker, the report
        class Tts:
            def __init__(self, ok): self.ok = ok
            def alive(self): return self.ok
        assert tts_state([]) == ("idle", "no session") and tts_state([Tts(True)]) == ("ok", "1 session")
        assert tts_state([Tts(True), Tts(False)])[0] == "restarting"

        async def yes(): return True
        async def no(): return False
        assert await worker_state(lambda c: None) == ("missing", "the claude command is not installed or not on PATH")
        assert (await worker_state(lambda c: "/bin/claude", no))[0] == "offline"
        assert await worker_state(lambda c: "/bin/claude", yes) == ("ok", "")
        m = Monitor(a, worker=lambda: worker_state(lambda c: "/bin/claude", yes), battery=lambda: {"percent": 50, "on_battery": False})
        await m.check_once()
        r = m.report()
        assert not r["ok"] and r["parts"]["talker"]["state"] == "down" and r["parts"]["worker"]["state"] == "ok", r
        srv = Server(srv.port)
        await m.check_once()
        assert m.report()["ok"] and m.report()["parts"]["battery"] == {"percent": 50, "on_battery": False}

        # the fallback choice
        for k in ("ULTRON_CLOUD_LLM_URL", "ULTRON_CLOUD_LLM_MODEL", "ULTRON_CLOUD_LLM_KEY"):
            os.environ.pop(k, None)
        boom = lambda *a: (_ for _ in ()).throw(AssertionError("no checks when the fallback is off"))
        assert (await talker_for_session(url, probe=boom, battery=boom))["where"] == "local"
        os.environ.update(ULTRON_CLOUD_LLM_URL="https://llm.example.com/v1", ULTRON_CLOUD_LLM_MODEL="small-fast",
                          ULTRON_CLOUD_LLM_KEY="k")
        c, l = cloud(), local(url)
        assert c == {"where": "cloud", "url": "https://llm.example.com/v1", "key": "k", "model": "small-fast"}
        assert choose("ok", None, c, l) == (l, "") and choose("ok", {"percent": 80, "on_battery": True}, c, l) == (l, "")
        assert choose("ok", {"percent": 19, "on_battery": False}, c, l) == (l, "")  # charging
        assert choose("ok", {"percent": 19, "on_battery": True}, c, l) == (c, "on battery at 19%")
        assert choose("down", None, c, l) == (c, "the local talker is down") and choose("down", None, None, l) == (l, "")
        got = await talker_for_session(url, battery=lambda: {"percent": 90, "on_battery": True})
        assert got["where"] == "local" and LAST["where"] == "local"
        srv.close()
        got = await talker_for_session(url, battery=lambda: None)
        assert got["where"] == "cloud" and LAST["why"] == "the local talker is down"
        os.environ.pop("ULTRON_CLOUD_LLM_MODEL")
        assert cloud() is None  # a URL without a model: off

    asyncio.run(transitions())
    out = "Now drawing from 'Battery Power'\n -InternalBattery-0 (id=1234)\t15%; discharging; 1:02 remaining present: true\n"
    assert battery(lambda *a, **k: subprocess.CompletedProcess(a, 0, out, "")) == {"percent": 15, "on_battery": True}
    assert battery(lambda *a, **k: subprocess.CompletedProcess(a, 0, "Now drawing from 'AC Power'\n", "")) is None
    print("check ok")
