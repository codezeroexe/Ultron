"""Idle model unload (0.14): in Saver the talker's model (llama-server, several GB of memory and a busy GPU when it
wakes) is let go after 5 idle minutes and loaded again when the user comes back.

llama-server can't drop its model and stay up, so unloading stops the llama-server this backend started
(health.Talker.park: marked "parked", so the health checks don't restart it as a crash) and waking starts it again
with run.sh's exact command (health.Talker.unpark). Only a llama-server Ultron started is ever stopped; an attached one
is left alone. The speech-to-text and voice models stay loaded (they are small and live in other processes).

Idle means: no turn and no summon for the policy's minutes (power.POLICY "unload_after_min"; only Saver by default)
and no task running. Waking starts on a summon (⌥ Space opens the mic, listen.Addressee.summoned), so the model loads
while the user is still speaking; a turn that arrives first waits for it without a word (about 3 s on the Air,
unconfirmed: not measured on the Mac yet). The check runs once a minute."""
import asyncio
import time

try:
    from loguru import logger
except ImportError:  # the self-check runs with plain python3
    import logging
    logger = logging.getLogger("unload")

import health
import power

CHECK_SECS = 60
WAKE_SECS = 60  # the longest a turn waits for the model; after that it goes on (and the talker reports the error)
WAKE_ESTIMATE = "about 3 s, unconfirmed"


class Sleeper:
    def __init__(self, talker=None, policy=power.policy, clock=time.monotonic, probe=health.probe, busy=lambda: False,
                 poll=0.25):
        self._talker = talker or (lambda: health.MONITOR.talker if health.MONITOR else None)
        self.policy, self.clock, self.probe, self.busy, self.poll = policy, clock, probe, busy, poll
        self.last = clock()
        self._waking = None  # the one wake in flight; every waiting turn shares it

    def touch(self):
        """A turn, a summon, a reply: the user is here."""
        self.last = self.clock()

    def parked(self):
        t = self._talker()
        return bool(t) and t.state == "parked"

    async def check(self):
        """Unload when the policy says so and nothing has happened for that long. True when it unloaded."""
        mins = (await asyncio.to_thread(self.policy)).get("unload_after_min")
        t = self._talker()
        if not mins or not t or not t.can_park() or self.busy() or self._waking:
            return False
        idle = self.clock() - self.last
        if idle < mins * 60:
            return False
        ok = await asyncio.to_thread(t.park)
        if ok:
            logger.info(f"Unload: talker model unloaded after {round(idle / 60)} idle minutes (power mode {power.mode()})")
        return ok

    def wake(self):
        """Start loading the model again if it was unloaded (doesn't wait). The wake task, or None."""
        self.touch()
        if self._waking is None and self.parked():
            self._waking = asyncio.ensure_future(self._wake())
        return self._waking

    async def ready(self, timeout=WAKE_SECS):
        """Before a turn reaches the talker: wait, silently, until a parked model answers again. True when ready."""
        task = self.wake()
        if task is None:
            return True
        try:
            return await asyncio.wait_for(asyncio.shield(task), timeout)
        except asyncio.TimeoutError:
            return False

    async def _wake(self):
        t, start = self._talker(), self.clock()
        try:
            if not await asyncio.to_thread(t.unpark):
                return False
            logger.info(f"Unload: waking the talker model ({WAKE_ESTIMATE})")
            while self.clock() - start < WAKE_SECS:
                if await asyncio.to_thread(self.probe, t.url, 1.0) == "ok":
                    t.restarted_at = None
                    t._set("ok")
                    logger.info(f"Unload: talker model back in {self.clock() - start:.1f} s")
                    return True
                await asyncio.sleep(self.poll)
            return False
        finally:
            self.touch()
            self._waking = None

    async def run(self):
        while True:
            await asyncio.sleep(CHECK_SECS)
            try:
                await self.check()
            except Exception as e:  # never stops the loop
                logger.warning(f"Unload: check failed ({e})")


SLEEPER = Sleeper()
_task = None


def start(busy=None):
    """bot.py, on startup. `busy`: fn() -> True while something (a task) may be using the local model."""
    global _task
    if busy:
        SLEEPER.busy = busy
    _task = asyncio.get_running_loop().create_task(SLEEPER.run())


def touch():
    SLEEPER.touch()


def wake():
    return SLEEPER.wake()


async def ready():
    return await SLEEPER.ready()


if __name__ == "__main__":  # self-check: a fake talker, a fake probe, a fake clock; no llama-server, no Mac
    class FakeTalker:
        def __init__(self):
            self.state, self.owned, self.model, self.url, self.restarted_at = "ok", True, "/m/t.gguf", "http://127.0.0.1:1/v1", None
            self.starts = 0
        def can_park(self): return self.owned and self.model and self.state == "ok"
        def park(self):
            if not self.can_park():
                return False
            self.state = "parked"
            return True
        def unpark(self):
            if self.state != "parked":
                return False
            self.state, self.starts = "restarting", self.starts + 1
            return True
        def _set(self, s): self.state = s

    now = [0.0]
    loading = {"left": 3}  # probes that say "still loading" before the model answers

    def probe(url, timeout=1.0):
        if loading["left"] > 0:
            loading["left"] -= 1
            return "loading"
        return "ok"

    async def main():
        t = FakeTalker()
        mode = {"m": {"unload_after_min": None}}
        busy = {"b": False}
        s = Sleeper(talker=lambda: t, policy=lambda: mode["m"], clock=lambda: now[0], probe=probe, busy=lambda: busy["b"], poll=0)
        now[0] += 3600
        assert not await s.check() and t.state == "ok"  # Plugged in / Balanced: never unloaded
        mode["m"] = {"unload_after_min": 5}  # Saver
        s.touch()
        now[0] += 4 * 60
        assert not await s.check()  # 4 idle minutes: kept
        busy["b"] = True
        now[0] += 2 * 60
        assert not await s.check()  # a task is running: kept
        busy["b"] = False
        assert await s.check() and t.state == "parked" and s.parked()
        assert not await s.check()  # already parked
        # two turns arrive together: one wake, both wait for it
        a, b = await asyncio.gather(s.ready(), s.ready())
        assert a and b and t.state == "ok" and t.starts == 1 and not s.parked(), (a, b, t.state, t.starts)
        assert await s.ready() and t.starts == 1  # not parked: no wait at all
        # a summon starts the wake without waiting; the turn after it finds the model ready
        now[0] += 6 * 60
        assert await s.check() and t.state == "parked"
        loading["left"] = 2
        task = s.wake()
        assert task is not None and s.wake() is task
        assert await s.ready() and t.starts == 2
        # an attached llama-server (not started by Ultron) is never stopped
        t.owned = False
        now[0] += 60 * 60
        assert not await s.check() and t.state == "ok"
        # no health monitor at all (the self-checks of other modules): nothing to do, ready at once
        n = Sleeper(talker=lambda: None, policy=lambda: {"unload_after_min": 5})
        assert not await n.check() and await n.ready()

    asyncio.run(main())
    print("check ok")
