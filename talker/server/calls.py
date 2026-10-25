"""Quiet in calls (0.14): while another app uses the mic or the camera (a FaceTime, Zoom, Teams or Meet call),
Ultron doesn't start talking on its own. Routines, briefings, the digest and timers become a notification (routines
also hold the line for later, as when the user is away); an answer to something the user just asked is still spoken.

How a call is seen: `ultronctl inuse` (mac/tools/ultronctl.swift) prints one line, for example
    mic=1 camera=0 apps=us.zoom.xos,dev.ultron.app
    mic    the default input device is running somewhere (CoreAudio kAudioDevicePropertyDeviceIsRunningSomewhere)
    camera the default camera is in use by another app (AVCaptureDevice.isInUseByAnotherApplication)
    apps   the processes capturing audio input (CoreAudio's process list, macOS 14 and later)
"?" means the Mac couldn't say. The rules, most certain first:
    1. the camera is in use: a call (Ultron never uses the camera)
    2. the app list is known: a call when an app other than Ultron (and the WebKit helper that captures for Ultron's
       page) is capturing audio
    3. no app list: the mic running counts only while Ultron's own mic is off (muted, asleep, no page connected);
       with Ultron's mic on, the mic flag can't tell Ultron from a call
Limits: a call in Safari (Meet in a Safari tab) captures through the same WebKit helper as Ultron's page, so while
Ultron's own mic is on it is only seen by the camera; a system feature that holds the mic open (Voice Control,
dictation) can read as a call; Continuity Camera and second cameras aren't checked.

Polling: only when Ultron has something to say on its own, and never more than once a minute (the answer is
cached for 60 s). Nothing runs in the background."""
import os
import subprocess
import threading
import time
from pathlib import Path

try:
    from loguru import logger
except ImportError:  # the self-check runs with plain python3
    import logging
    logger = logging.getLogger("calls")

CTL = str(Path(__file__).resolve().parents[2] / "mac" / "build" / "ultronctl")
MIN_GAP = 60  # seconds: ultronctl inuse runs at most once a minute
OWN = {"dev.ultron.app", "com.apple.WebKit.GPU", "com.apple.WebKit.WebContent"}  # Ultron and its page's capture
NAMES = {"us.zoom.xos": "Zoom", "com.apple.FaceTime": "FaceTime", "com.microsoft.teams2": "Teams",
         "com.microsoft.teams": "Teams", "com.tinyspeck.slackmacgap": "Slack", "com.google.Chrome": "Chrome",
         "com.cisco.webexmeetingsapp": "Webex", "com.hnc.Discord": "Discord", "org.mozilla.firefox": "Firefox",
         "com.microsoft.edgemac": "Edge", "net.whatsapp.WhatsApp": "WhatsApp", "com.skype.skype": "Skype"}


def parse(out):
    """'mic=1 camera=0 apps=a,b' -> {"mic": True, "camera": False, "apps": ["a", "b"]}; None or [] when unknown/none."""
    d = dict(p.split("=", 1) for p in (out or "").split() if "=" in p)
    flag = lambda k: {"1": True, "0": False}.get(d.get(k, "?"))
    apps = d.get("apps", "?")
    return {"mic": flag("mic"), "camera": flag("camera"),
            "apps": None if apps == "?" else [a for a in apps.split(",") if a]}


def _name(app):
    return NAMES.get(app) or (app.rsplit(".", 1)[-1] if "." in app else app)


def decide(d, own_mic):
    """(in a call, why). `own_mic`: Ultron's own mic is capturing (True), off (False) or unknown (None)."""
    if d is None:
        return False, "can't tell (ultronctl inuse didn't answer)"
    if d["camera"]:
        return True, "the camera is in use"
    if d["apps"] is not None:
        others = [a for a in d["apps"] if a not in OWN and not a.startswith("com.apple.WebKit.")]
        if others:
            return True, f"{_name(others[0])} is using the mic"
        return False, "no other app is using the mic"
    if d["mic"] and own_mic is False:
        return True, "another app is using the mic"
    if d["mic"]:
        return False, "the mic is on, but my own mic is on too, so I can't tell"
    return False, "the mic and camera are free"


class Calls:
    def __init__(self, run=subprocess.run, clock=time.monotonic, ctl=CTL, exists=os.path.exists):
        self.run, self.clock, self.ctl, self.exists = run, clock, ctl, exists
        self.own_mic = None  # the page reports it (POST /api/power {"mic": ...}); bot.py also says False with no page
        self.last, self._at = (False, "not checked yet"), None
        self._lock = threading.Lock()

    def _read(self):
        if not self.exists(self.ctl):
            return None
        try:
            p = self.run([self.ctl, "inuse"], capture_output=True, text=True, timeout=5)
        except (OSError, subprocess.TimeoutExpired):
            return None
        return parse(p.stdout) if p.returncode == 0 else None

    def check(self):
        """(in a call, why), from cache when under a minute old. Blocking (runs ultronctl): call off the event loop."""
        with self._lock:
            if self._at is None or self.clock() - self._at >= MIN_GAP:
                was = self.last[0]
                self.last, self._at = decide(self._read(), self.own_mic), self.clock()
                if self.last[0] != was:
                    logger.info(f"Calls: {'in a call, holding proactive speech' if self.last[0] else 'call over'} ({self.last[1]})")
            return self.last

    def in_call(self):
        return self.check()[0]

    def report(self):
        """For /api/power: the last answer, without running anything."""
        return {"in_call": self.last[0], "why": self.last[1], "own_mic": self.own_mic,
                "checked": round(self.clock() - self._at) if self._at is not None else None}


CALLS = Calls()


def in_call():
    return CALLS.in_call()


def quiet_busy(busy):
    """Wrap routines' ENV.busy (fn(now) -> True / False / None): in a call counts as busy, so a routine's line becomes
    a notification and is held, and held lines wait. The call check runs only when the routine has something to say."""
    def wrapped(now):
        b = busy(now)
        if b is True:
            return True
        return True if in_call() else b
    return wrapped


def quiet_announce(announce):
    """Wrap helpers.announce (a timer or alarm said out loud): in a call it stays quiet; the timer's sound and its
    notification still come (helpers plays them anyway)."""
    def wrapped(text):
        if in_call():
            logger.info(f"Calls: in a call, not saying: {text!r}")
            return None
        return announce(text)
    return wrapped


if __name__ == "__main__":  # self-check: fake ultronctl output and a fake clock; no Mac
    assert parse("mic=1 camera=0") == {"mic": True, "camera": False, "apps": None}
    assert parse("mic=0 camera=? apps=") == {"mic": False, "camera": None, "apps": []}
    assert parse("mic=1 camera=0 apps=us.zoom.xos,dev.ultron.app")["apps"] == ["us.zoom.xos", "dev.ultron.app"]
    assert parse("") == {"mic": None, "camera": None, "apps": None}

    cases = [  # (ultronctl line, Ultron's own mic, in a call?)
        ("mic=0 camera=0 apps=", True, False),
        ("mic=1 camera=0 apps=dev.ultron.app", True, False),  # only Ultron itself
        ("mic=1 camera=0 apps=com.apple.WebKit.GPU", True, False),  # Ultron's page capturing through WebKit
        ("mic=1 camera=0 apps=com.apple.WebKit.GPU,us.zoom.xos", True, True),  # Zoom too
        ("mic=1 camera=0 apps=com.apple.FaceTime", False, True),
        ("mic=0 camera=1 apps=", None, True),  # the camera alone
        ("mic=1 camera=0", False, True),  # no app list (older macOS): Ultron's mic is off, so someone else
        ("mic=1 camera=0", True, False),  # no app list, Ultron's mic on: can't tell, so not a call
        ("mic=1 camera=?", None, False),  # unknown own mic: the careful side is "not a call"
        ("mic=0 camera=0", False, False),
    ]
    for line, own, want in cases:
        got = decide(parse(line), own)
        assert got[0] is want, (line, own, got)
    assert decide(parse("mic=1 camera=0 apps=us.zoom.xos"), True)[1] == "Zoom is using the mic"
    assert decide(None, False) == (False, "can't tell (ultronctl inuse didn't answer)")

    # at most once a minute, and nothing at all until something asks
    now, runs, world = [0.0], [], {"out": "mic=1 camera=0 apps=com.apple.FaceTime"}

    def fake_run(cmd, **kw):
        runs.append(cmd)
        return subprocess.CompletedProcess(cmd, 0, world["out"], "")

    c = Calls(run=fake_run, clock=lambda: now[0], ctl="/x/ultronctl", exists=lambda p: True)
    assert runs == [] and c.report()["checked"] is None
    assert c.in_call() and runs == [["/x/ultronctl", "inuse"]]
    world["out"] = "mic=0 camera=0 apps="
    now[0] += 30
    assert c.in_call() and len(runs) == 1  # cached
    now[0] += 30
    assert not c.in_call() and len(runs) == 2
    assert not Calls(run=fake_run, ctl="/missing", exists=lambda p: False).in_call() and len(runs) == 2  # not built: never a call

    # the wrappers: routines' busy() and the timer announcement
    CALLS = c
    world["out"], now[0] = "mic=1 camera=0 apps=us.zoom.xos", now[0] + 60
    assert quiet_busy(lambda now: False)(None) is True and quiet_busy(lambda now: None)(None) is True
    said = []
    assert quiet_announce(said.append)("Timer done.") is None and said == []
    world["out"], now[0] = "mic=0 camera=0 apps=", now[0] + 60
    assert quiet_busy(lambda now: False)(None) is False and quiet_busy(lambda now: None)(None) is None
    quiet_announce(said.append)("Timer done.")
    assert said == ["Timer done."]
    calls_before = len(runs)
    assert quiet_busy(lambda now: True)(None) is True and len(runs) == calls_before  # already busy: no check needed
    print("check ok")
