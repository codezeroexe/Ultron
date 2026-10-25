"""Power modes (0.14): Ultron follows the battery by itself, so a MacBook on battery isn't drained by an assistant.

Modes (the Settings board's wording):
    Plugged in  everything loaded, full orb motion; overnight memory learning and heavy routines run here
    Balanced    on battery: models stay loaded while you use the Mac, the orb is still when resting
    Saver       on battery under 30% or in Low Power Mode: listens only on ⌥ Space (no room listening), the talker
                model unloads after 5 idle minutes (about 3 s to wake, unconfirmed), no orb motion

The state is read cheaply and rarely: `pmset -g batt` (charge, AC or battery) and `pmset -g` (the lowpowermode line),
cached for a minute and read only when something asks. The Mac app can say "something changed" with
POST /api/power {"event": "changed"}, which drops the cache. The user can pin a mode ("power mode saver", "power mode
auto", or POST /api/power {"mode": ...}); the pin lives in ~/.ultron/power. Overnight jobs look at the real power
source, not the pin: they run only on AC power, never on battery, whatever the mode says.
Stdlib only; the self-check fakes pmset."""
import os
import re
import subprocess
import threading
import time
from pathlib import Path

try:
    from loguru import logger
except ImportError:  # the self-check runs with plain python3
    import logging
    logger = logging.getLogger("power")

CACHE_SECS = 60  # pmset is read at most once a minute
LOW = 30  # percent: below this on battery is Saver
MODES = ("plugged", "balanced", "saver")
PINS = MODES + ("auto",)
NAMES = {"plugged": "Plugged in", "balanced": "Balanced", "saver": "Saver"}
# Balanced keeps the models loaded (the Settings board: "models loaded while you use the Mac"). Set
# ULTRON_BALANCED_UNLOAD_MIN (for example 30) to unload after that many idle minutes on battery too.
_BAL = os.getenv("ULTRON_BALANCED_UNLOAD_MIN", "").strip()
BALANCED_UNLOAD = int(_BAL) if _BAL.isdigit() and int(_BAL) > 0 else None
SAVER_UNLOAD = 5

# What each mode allows. orb: "full" (moves at rest), "active" (still when resting), "none" (no motion at all).
POLICY = {
    "plugged": {"room_listening": True, "unload_after_min": None, "orb": "full"},
    "balanced": {"room_listening": True, "unload_after_min": BALANCED_UNLOAD, "orb": "active"},
    "saver": {"room_listening": False, "unload_after_min": SAVER_UNLOAD, "orb": "none"},
}


def parse_batt(out):
    """`pmset -g batt` -> {"battery": bool, "percent": int | None, "on_battery": bool}. A desktop Mac (no battery line)
    reads as plugged in."""
    out = out or ""
    m = re.search(r"(\d{1,3})%", out)
    return {"battery": bool(m), "percent": int(m.group(1)) if m else None, "on_battery": "'Battery Power'" in out}


def parse_low(out):
    """`pmset -g` -> True when Low Power Mode is on. macOS prints "lowpowermode 1"; some Macs with an Energy Mode
    setting print "powermode 1" for Low Power instead (0 automatic, 2 high). None when neither line is there."""
    m = re.search(r"^\s*lowpowermode\s+(\d)", out or "", re.M)
    if m:
        return m.group(1) == "1"
    m = re.search(r"^\s*powermode\s+(\d)", out or "", re.M)
    return m.group(1) == "1" if m else None


def _pmset(run, *args):
    try:
        return run(["pmset", "-g", *args], capture_output=True, text=True, timeout=3).stdout or ""
    except (OSError, subprocess.TimeoutExpired):
        return ""


def auto_mode(s):
    """The mode the battery calls for. Low Power Mode is Saver even on AC: the user asked the Mac to save power."""
    if s.get("low_power"):
        return "saver", "Low Power Mode is on"
    if not s.get("battery") or not s.get("on_battery"):
        return "plugged", "on AC power" if s.get("battery") else "no battery (or not a Mac)"
    if s.get("percent") is not None and s["percent"] < LOW:
        return "saver", f"on battery at {s['percent']}%"
    return "balanced", f"on battery at {s['percent']}%"


class Power:
    def __init__(self, file=None, run=subprocess.run, clock=time.monotonic):
        self.file = Path(file) if file else Path(os.getenv("ULTRON_STATE_DIR", Path.home() / ".ultron")) / "power"
        self.run, self.clock = run, clock
        self._state, self._at, self._mode = None, None, None
        self._lock = threading.Lock()  # read from the event loop and from worker threads
        self.listeners = []  # fn(report) on a mode change (bot.py tells the pages)

    def state(self, fresh=False):
        """The battery and Low Power Mode, from cache when it is under a minute old."""
        with self._lock:
            if fresh or self._state is None or self.clock() - self._at >= CACHE_SECS:
                s = parse_batt(_pmset(self.run, "batt"))
                s["low_power"] = bool(parse_low(_pmset(self.run)))
                self._state, self._at = s, self.clock()
            s = dict(self._state)
        self._changed()
        return s

    def pin(self):
        try:
            p = self.file.read_text().strip()
        except OSError:
            p = ""
        return p if p in MODES else None

    def set_pin(self, m):
        """'saver', 'balanced', 'plugged', or 'auto' (follow the battery again)."""
        if m not in PINS:
            raise ValueError(m)
        self.file.parent.mkdir(parents=True, exist_ok=True)
        self.file.write_text(m)
        self._changed()

    def event(self):
        """The Mac app says the power source or Low Power Mode changed: read again now."""
        return self.report(fresh=True)

    def mode_why(self, fresh=False):
        s = self.state(fresh)
        p = self.pin()
        return (p, "you asked for it") if p else auto_mode(s)

    def mode(self):
        return self.mode_why()[0]

    def policy(self):
        return dict(POLICY[self.mode()])

    def on_power(self):
        """For overnight and heavy jobs: really on AC (never on battery, whatever the mode) and not in Saver."""
        s = self.state()
        return not (s.get("battery") and s.get("on_battery")) and self.mode() != "saver"

    def report(self, fresh=False):
        m, why = self.mode_why(fresh)
        s = self.state()
        return {"mode": m, "name": NAMES[m], "why": why, "pinned": self.pin() is not None, "battery": s,
                "policy": POLICY[m], "on_power": self.on_power()}

    def _changed(self):
        """Tell the listeners once when the mode moves (from a pmset read or a pin)."""
        if self._state is None:
            return
        p = self.pin()
        m = p or auto_mode(self._state)[0]
        if m == self._mode:
            return
        first, self._mode = self._mode is None, m
        if first:
            return
        logger.info(f"Power: mode is now {NAMES[m]}")
        for fn in list(self.listeners):
            try:
                fn(m)
            except Exception as e:
                logger.warning(f"Power: a listener failed ({e})")


POWER = Power()


def mode():
    return POWER.mode()


def policy():
    return POWER.policy()


def on_power():
    return POWER.on_power()


def report(fresh=False):
    return POWER.report(fresh)


# ---------- the voice tool (tools.py, block "0.14 power") ----------
def say(v):
    """'status', or a mode to pin: 'saver', 'balanced', 'plugged', 'auto'."""
    if v != "status":
        POWER.set_pin(v)
    r = POWER.report()
    b = r["battery"]
    where = (f"on battery at {b['percent']}%" if b.get("on_battery") else "plugged in") if b.get("battery") else "plugged in"
    if v == "status":
        return f"{r['name']} mode, {'because you set it' if r['pinned'] else 'following the battery'}. You're {where}."
    if v == "auto":
        return f"Power mode follows the battery again. {r['name']} right now, you're {where}."
    if v == "saver":
        return "Saver mode. I'll only listen when you press Option Space, and my model sleeps after five idle minutes."
    if v == "balanced":
        return "Balanced mode."
    return "Full power mode."


if __name__ == "__main__":  # self-check: fake pmset, temp state dir, a fake clock
    import tempfile

    AC = "Now drawing from 'AC Power'\n -InternalBattery-0 (id=4653155)\t100%; charged; 0:00 remaining present: true\n"
    BATT = "Now drawing from 'Battery Power'\n -InternalBattery-0 (id=4653155)\t{p}%; discharging; 3:10 remaining present: true\n"
    DESK = "Now drawing from 'AC Power'\n"
    G = "System-wide power settings:\nCurrently in use:\n standby              1\n lowpowermode         {lp}\n sleep                1\n"
    G_ENERGY = "Currently in use:\n powermode            {lp}\n sleep                1\n"
    world = {"batt": AC, "g": G.format(lp=0)}
    calls = []

    def fake_run(cmd, **kw):
        calls.append(cmd)
        return subprocess.CompletedProcess(cmd, 0, world["batt"] if cmd[-1] == "batt" else world["g"], "")

    now = [0.0]
    p = Power(Path(tempfile.mkdtemp()) / "power", run=fake_run, clock=lambda: now[0])
    seen = []
    p.listeners.append(seen.append)

    assert p.mode() == "plugged" and p.policy()["orb"] == "full" and p.on_power()
    assert len(calls) == 2
    p.mode(), p.policy(), p.report()
    assert len(calls) == 2  # cached: pmset is not read again within the minute
    world["batt"] = BATT.format(p=87)
    assert p.mode() == "plugged"  # still the cached state
    now[0] += CACHE_SECS
    assert p.mode() == "balanced" and len(calls) == 4 and not p.on_power()
    assert p.policy() == {"room_listening": True, "unload_after_min": BALANCED_UNLOAD, "orb": "active"}
    world["batt"] = BATT.format(p=29)
    assert p.event()["mode"] == "saver"  # the app's event reads again at once
    pol = p.policy()
    assert pol["room_listening"] is False and pol["unload_after_min"] == 5 and pol["orb"] == "none"
    assert seen == ["balanced", "saver"], seen
    world["batt"], world["g"] = AC, G.format(lp=1)
    r = p.report(fresh=True)
    assert r["mode"] == "saver" and r["why"] == "Low Power Mode is on" and not r["on_power"]  # Low Power Mode, even on AC
    world["g"] = G_ENERGY.format(lp=1)
    assert p.report(fresh=True)["mode"] == "saver"  # the Energy Mode wording
    world["g"] = G_ENERGY.format(lp=2)
    assert p.report(fresh=True)["mode"] == "plugged"  # High Power is not Low Power
    world["batt"] = DESK
    assert p.report(fresh=True)["why"] == "no battery (or not a Mac)" and p.on_power()

    # the user's pin, by voice
    world["batt"] = BATT.format(p=60)
    p.state(fresh=True)
    global_power = POWER
    POWER = p  # say() uses the module's POWER
    assert say("saver").startswith("Saver mode.") and p.mode() == "saver" and p.report()["pinned"]
    assert say("status") == "Saver mode, because you set it. You're on battery at 60%.", say("status")
    say("plugged")
    assert p.mode() == "plugged" and not p.on_power()  # pinned to full power, but overnight jobs still wait for AC
    assert say("auto") == "Power mode follows the battery again. Balanced right now, you're on battery at 60%.", say("auto")
    assert say("status").startswith("Balanced mode, following the battery.")
    try:
        p.set_pin("turbo")
        raise AssertionError("bad pin accepted")
    except ValueError:
        pass
    POWER = global_power

    # parsers on odd input; no pmset at all (not a Mac) reads as plugged in
    assert parse_batt("") == {"battery": False, "percent": None, "on_battery": False} and parse_low("") is None
    def no_pmset(cmd, **kw): raise FileNotFoundError("pmset")
    q = Power(Path(tempfile.mkdtemp()) / "power", run=no_pmset)
    assert q.mode() == "plugged" and q.on_power()
    print("check ok")
