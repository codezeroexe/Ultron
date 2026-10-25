"""Quick Mac actions: a fixed allowlist, no free-form shell. Every action is a fixed argument list run with
subprocess (never shell=True, 3 s timeout), returns a 2-5 word spoken confirmation and is logged to the Strings
log (~/.strings/log.jsonl) as tool "mac".
Actions (action, value): volume N|up|down|mute|unmute|check, brightness N|up|down|check (N 0..100),
appearance dark|light|toggle, media play|pause|next|previous, open <app name>, screen off, battery check,
storage check.
More actions (device control, your data, helpers) come from tools.py through register(); they are the same to
quick phrases, the talker's [mac: ...] marker and the Strings log."""
import json
import re
import shutil
import subprocess
import time
from pathlib import Path

LOG = Path.home() / ".strings" / "log.jsonl"
BRIGHTNESS = str(Path(__file__).resolve().parents[2] / "mac" / "build" / "ultron-brightness")  # built by mac/build.sh
STEP = 10  # volume step in percent; brightness steps by 0.1
APP = re.compile(r"^[A-Za-z0-9][A-Za-z0-9 .\-]{0,40}$")


def _sh(*cmd):
    """Run a fixed argument list; returns (ok, stdout)."""
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=3)
        return p.returncode == 0, p.stdout.strip()
    except (subprocess.TimeoutExpired, OSError):
        return False, ""


def _osa(script):
    return _sh("osascript", "-e", script)


def _log(action, value, result):
    try:
        LOG.parent.mkdir(exist_ok=True)
        with LOG.open("a") as f:
            f.write(json.dumps({"ts": time.strftime("%Y-%m-%dT%H:%M:%S"), "tool": "mac",
                                "input": json.dumps({"action": action, "value": value}),
                                "decision": "allow", "reason": f"quick action: {result}"}) + "\n")
    except OSError:
        pass


def _volume(v):
    ok, out = _osa("output volume of (get volume settings)")
    cur = int(out) if ok and out.isdigit() else None
    if v == "check":
        return f"Volume {cur}." if cur is not None else "Can't read volume."
    if v == "mute" or v == "unmute":
        ok, _ = _osa(f"set volume output muted {'true' if v == 'mute' else 'false'}")
        return ("Muted." if v == "mute" else "Unmuted.") if ok else "Volume failed."
    if v in ("up", "down"):
        if cur is None:
            return "Can't read volume."
        v = max(0, min(100, cur + (STEP if v == "up" else -STEP)))
    ok, _ = _osa(f"set volume output volume {int(v)}")
    ok2, out = _osa("output volume of (get volume settings)")  # read it back
    if not (ok and ok2 and out.isdigit()):
        return "Volume failed."
    return f"Volume {out}." if abs(int(out) - int(v)) <= 2 else f"Volume didn't change, still {out}."


def _brightness(v):
    ok, out = _sh(BRIGHTNESS)
    m = re.match(r"\s*([0-9.]+)", out) if ok else None
    cur = float(m.group(1)) if m else None
    if v == "check":
        return f"Brightness {round(cur * 100)}." if cur is not None else "Can't read brightness."
    if v in ("up", "down"):
        if cur is None:
            return "Can't read brightness."
        level = max(0.0, min(1.0, cur + (0.1 if v == "up" else -0.1)))
    else:
        level = int(v) / 100
    ok, _ = _sh(BRIGHTNESS, f"{level:.2f}")
    ok2, out = _sh(BRIGHTNESS)  # read it back: only report what the display really shows
    m = re.match(r"\s*([0-9.]+)", out) if ok and ok2 else None
    if not m:
        return "Brightness failed."
    now = round(float(m.group(1)) * 100)
    return f"Brightness {now}." if abs(now - round(level * 100)) <= 2 else f"Brightness didn't change, still {now}."


def _appearance(v):
    to = {"dark": "true", "light": "false", "toggle": "not dark mode"}[v]
    ok, _ = _osa(f'tell application "System Events" to tell appearance preferences to set dark mode to {to}')
    return {"dark": "Dark mode.", "light": "Light mode.", "toggle": "Switched."}[v] if ok else "Appearance failed."


def _media(v):
    for app in ("Spotify", "Music"):
        ok, out = _osa(f'application "{app}" is running')
        if ok and out == "true":
            cmd = {"play": "play", "pause": "pause", "next": "next track", "previous": "previous track"}[v]
            ok, _ = _osa(f'tell application "{app}" to {cmd}')
            return {"play": "Playing.", "pause": "Paused.", "next": "Next.", "previous": "Previous."}[v] if ok else "Media failed."
    return "No player running."


def _open(name):
    ok, _ = _sh("open", "-a", name)
    return f"Opening {name}." if ok else f"Can't find {name}."


def _screen(_):
    ok, _ = _sh("pmset", "displaysleepnow")
    return "Screen off." if ok else "Screen failed."


def _battery(_):
    ok, out = _sh("pmset", "-g", "batt")
    m = re.search(r"(\d+)%;\s*([\w ]+?);", out) if ok else None
    if not m:
        return "No battery reading." if ok else "Battery check failed."
    state = {"charging": "charging", "discharging": "on battery", "charged": "full", "finishing charge": "almost full",
             "AC attached": "plugged in"}.get(m.group(2).strip(), m.group(2).strip())
    return f"Battery {m.group(1)}%, {state}."


def _storage(_):
    try:
        u = shutil.disk_usage("/")
    except OSError:
        return "Storage check failed."
    return f"{u.free / 1e9:.0f} gigs free of {u.total / 1e9:.0f}."


def valid(action, value):
    """True only for an action and value on the allowlist."""
    value = str(value)
    if action in EXTRA:
        return bool(EXTRA[action][0](value))
    if action in ("volume", "brightness"):
        return value in ("up", "down", "check") or (action == "volume" and value in ("mute", "unmute")) or \
            (value.isdigit() and 0 <= int(value) <= 100)
    if action == "open":
        return bool(APP.match(value))
    return value in {"appearance": ("dark", "light", "toggle"), "media": ("play", "pause", "next", "previous"),
                     "screen": ("off",), "battery": ("check",), "storage": ("check",)}.get(action, ())


# Registered by tools.py: action -> (valid(value) -> bool, run(value) -> spoken line, asks(value) -> bool)
EXTRA = {}
EXTRA_RULES = []  # (compiled whole-utterance regex, (action, value or group number)), tried before "open <app>"
WRAP = []  # ---- 0.16 undo ---- wrap(action, value, fn) -> fn, applied to every run (undo.py records reversals)


def register(action, valid_fn, run_fn, rules=(), asks=lambda v: False):
    EXTRA[action] = (valid_fn, run_fn, asks)
    EXTRA_RULES.extend((re.compile(_PRE + "(?:" + r + ")" + _POST, re.I), a) for r, a in rules)


def needs_ask(action, value):
    """True when the action changes something the user should approve first (Strings)."""
    return action in EXTRA and EXTRA[action][2](str(value))


_RUN = {"volume": _volume, "brightness": _brightness, "appearance": _appearance, "media": _media,
        "open": _open, "screen": _screen, "battery": _battery, "storage": _storage}


def run(action, value):
    """Execute one allowlisted action; returns the spoken confirmation (or a short failure line)."""
    if not valid(action, value):
        _log(action, value, "rejected")
        return "Can't do that."
    try:
        fn = _RUN[action] if action in _RUN else EXTRA[action][1]
        for w in WRAP:  # ---- 0.16 undo ---- (undo.py journals how to reverse a change)
            fn = w(action, str(value), fn)
        result = fn(str(value))
    except Exception as e:  # a tool's own failure is a spoken line, never a crash of the turn
        result = f"That failed: {str(e)[:80]}"
    _log(action, str(value), result)
    return result


# ---- parsing ----
_PRE = r"^(?:(?:ok(?:ay)?|alright|so|and|hey|ultron|please|could you|can you|would you|will you|i want you to|just)\W+)*"
_POST = r"(?:\W+(?:now|please|ultron|for me|a (?:little )?bit|a little|some|more|then))*$"
_N = r"(\d{1,3})(?:\s*(?:%|percent))?"
_UP, _DOWN = r"(?:up|higher|louder|more)", r"(?:down|lower|quieter|less)"
_RULES = [  # (regex, (action, value)); a group number as value means "the captured text"
    (rf"(?:set |change |turn |put )?(?:the )?(?:volume|sound)(?: level)?(?: to| at)? {_N}", ("volume", 1)),
    (rf"(?:turn |make |put )?(?:the )?(?:volume|sound) {_UP}", ("volume", "up")),
    (rf"(?:turn |make |put )?(?:the )?(?:volume|sound) {_DOWN}", ("volume", "down")),
    (rf"(?:turn|make|put) it {_UP}|louder", ("volume", "up")),
    (rf"(?:turn|make|put) it {_DOWN}|quieter", ("volume", "down")),
    (r"mute(?: (?:it|the sound|the volume|the audio))?", ("volume", "mute")),
    (r"un ?mute(?: (?:it|the sound|the volume|the audio))?", ("volume", "unmute")),
    (r"(?:what(?:'s| is) )?(?:the )?(?:current )?volume(?: level)?|check (?:the )?volume|how loud is it", ("volume", "check")),
    (r"(?:turn on |switch to |go to |enable |use )?dark (?:mode|appearance|theme)|go dark mode", ("appearance", "dark")),
    (r"(?:turn on |switch to |go to |enable |use )?light (?:mode|appearance|theme)|go light mode", ("appearance", "light")),
    (r"(?:toggle|switch|flip) (?:the )?(?:dark mode|appearance|theme|dark light mode)", ("appearance", "toggle")),
    (rf"(?:set |change |turn |put )?(?:the )?(?:screen |display )?brightness(?: level)?(?: to| at)? {_N}", ("brightness", 1)),
    (r"(?:turn|bring|put) up (?:the )?(?:volume|sound)|(?:increase|raise|boost) (?:the )?(?:volume|sound)", ("volume", "up")),
    (r"(?:turn|bring|put) down (?:the )?(?:volume|sound)|(?:decrease|reduce|lower) (?:the )?(?:volume|sound)", ("volume", "down")),
    (r"(?:turn|bring|put) up (?:the )?(?:screen |display )?brightness|(?:increase|raise|boost) (?:the )?(?:screen |display )?brightness|"
     r"(?:make )?(?:the )?(?:screen|display) brighter", ("brightness", "up")),
    (r"(?:turn|bring|put) down (?:the )?(?:screen |display )?brightness|(?:decrease|reduce|lower|dim) (?:the )?(?:screen |display )?brightness|"
     r"dim (?:the )?(?:screen|display)|(?:make )?(?:the )?(?:screen|display) dimmer|it'?s too bright(?: in here)?", ("brightness", "down")),
    (rf"(?:turn |make |put )?(?:the )?(?:screen |display )?brightness {_UP}|brighter|(?:turn|make|put) it brighter", ("brightness", "up")),
    (rf"(?:turn |make |put )?(?:the )?(?:screen |display )?brightness {_DOWN}|dimmer|(?:turn|make|put) it dimmer", ("brightness", "down")),
    (r"(?:what(?:'s| is) )?(?:the )?(?:current )?brightness(?: level)?|check (?:the )?brightness", ("brightness", "check")),
    (r"play|resume|play (?:the )?(?:music|song|track)|resume (?:the )?(?:music|song|track)", ("media", "play")),
    (r"pause|pause (?:the )?(?:music|song|track|playback)", ("media", "pause")),
    (r"(?:next|skip)(?: (?:song|track|one))?|skip (?:this )?(?:song|track)", ("media", "next")),
    (r"previous(?: (?:song|track|one))?|last (?:song|track)", ("media", "previous")),
    (r"(?:turn (?:off|the (?:screen|display) off)|switch off|sleep|put to sleep) (?:the )?(?:screen|display)(?: off)?|"
     r"turn (?:the )?(?:screen|display) off|(?:screen|display) off", ("screen", "off")),
    (r"(?:check |what(?:'s| is) )?(?:my |the )?(?:battery|battery (?:level|status|percentage|life))(?: at)?|"
     r"how much battery(?: (?:do i have|is left|left))?|(?:am i|is it) charging", ("battery", "check")),
    (r"(?:check )?(?:how much )?(?:free |disk |storage )+space(?: (?:do i have|i have|is left|left|free))?|"
     r"(?:check |what(?:'s| is) )?(?:my |the )?(?:storage|disk space|free space)(?: left)?|how full is (?:my |the )?(?:disk|drive|mac)",
     ("storage", "check")),
]
_RULES = [(re.compile(_PRE + "(?:" + r + ")" + _POST, re.I), a) for r, a in _RULES]
_OPEN = re.compile(_PRE + r"(?:open|launch|start)(?: up)? (?:the )?(?:app )?([A-Za-z0-9][A-Za-z0-9 .\-]{0,40}?)(?: app)?" + _POST, re.I)
_NOT_APP = {"a", "an", "my", "this", "that", "it", "some", "up", "the", "new", "another", "one"}


# Follow-ups that only make sense right after a volume or brightness action: "turn it to 70", "more", "lower".
# STT often hears "turn it to" as "turn into".
_FOLLOW_N = re.compile(_PRE + rf"(?:(?:turn|set|put|make|change|bring)(?: it| that)?(?: to| into| at)?|to|into|make it) {_N}" + _POST, re.I)
_FOLLOW_UP = re.compile(_PRE + rf"(?:(?:turn|make|put|bring) it )?{_UP}|(?:turn|make|put|bring) it brighter|brighter|louder|increase it|raise it" + _POST, re.I)
_FOLLOW_DOWN = re.compile(_PRE + rf"(?:(?:turn|make|put|bring) it )?{_DOWN}|(?:turn|make|put|bring) it dimmer|dimmer|quieter|reduce it|lower it|decrease it" + _POST, re.I)


def parse_quick(text, last=None):
    """Whole-utterance Mac command -> (action, value), else None. Never matches a sentence that merely
    contains a command word. `last` is "volume" or "brightness" when the previous action (a moment ago) was
    one of them; then follow-ups like "turn it to 70" or "lower" apply to it."""
    t = re.sub(r"(\d)\s*%", r"\1 percent", (text or "").strip())
    t = re.sub(r"[.,!?;:]+", " ", t)
    t = re.sub(r"\s+", " ", t).strip()
    if not t:
        return None
    if last in ("volume", "brightness"):
        m = _FOLLOW_N.match(t)
        if m and valid(last, m.group(1)):
            return last, m.group(1)
        if _FOLLOW_UP.match(t):
            return last, "up"
        if _FOLLOW_DOWN.match(t):
            return last, "down"
    for rx, (action, value) in _RULES:
        m = rx.match(t)
        if m:
            value = next(g for g in m.groups() if g) if isinstance(value, int) else value
            return (action, value) if valid(action, value) else None
    for rx, (action, value) in EXTRA_RULES:
        m = rx.match(t)
        if m:
            first = next((g for g in m.groups() if g), "")
            if isinstance(value, int):  # a group number; 0: the first group that matched
                value = m.group(value) if value else first
            elif "{" in value:  # a template: {0} the first group that matched, {n} group n
                value = value.replace("{0}", first)
                value = re.sub(r"\{(\d)\}", lambda g: m.group(int(g.group(1))) or "", value)
            value = (value or "").strip()
            if valid(action, value):
                return action, value
    m = _OPEN.match(t)
    if m:
        name = m.group(1).strip()
        words = name.lower().split()
        if words and len(words) <= 3 and words[0] not in _NOT_APP and APP.match(name):
            return "open", name
    return None


_WORDS = {"dark": ("appearance", "dark"), "light": ("appearance", "light"), "toggle": ("appearance", "toggle"),
          "play": ("media", "play"), "pause": ("media", "pause"), "next": ("media", "next"),
          "previous": ("media", "previous"), "screen off": ("screen", "off"),
          "battery": ("battery", "check"), "battery check": ("battery", "check"),
          "storage": ("storage", "check"), "storage check": ("storage", "check")}


def parse_marker(s):
    """The talker's [mac: ...] content -> (action, value) or None. Exact marker words first, then the
    natural-language parser as a fallback."""
    s = (s or "").strip()
    low = s.lower()
    if low in _WORDS:
        return _WORDS[low]
    m = re.match(r"(volume|brightness) (\S+)$", low)
    if m and valid(m.group(1), m.group(2)):
        return m.group(1), m.group(2)
    m = re.match(r"open (.+)$", s, re.I)
    if m and valid("open", m.group(1).strip()):
        return "open", m.group(1).strip()
    m = re.match(r"([a-z][\w-]*)\s*(.*)$", s, re.I)  # registered: "<action> <value>", e.g. "wifi off", "timer 10 minutes"
    if m and m.group(1).lower() in EXTRA and valid(m.group(1).lower(), m.group(2).strip()):
        return m.group(1).lower(), m.group(2).strip()
    return parse_quick(s)


if __name__ == "__main__":  # parser self-check only; never touches the Mac
    yes = {"volume 30": ("volume", "30"), "set the volume to 30": ("volume", "30"), "volume 50 percent": ("volume", "50"),
           "volume up": ("volume", "up"), "turn it down": ("volume", "down"), "mute": ("volume", "mute"),
           "unmute": ("volume", "unmute"), "dark mode": ("appearance", "dark"), "light mode": ("appearance", "light"),
           "Switch to dark mode, please.": ("appearance", "dark"), "toggle dark mode": ("appearance", "toggle"),
           "brightness up": ("brightness", "up"), "brightness 50 percent": ("brightness", "50"),
           "make it brighter": ("brightness", "up"), "pause": ("media", "pause"), "play": ("media", "play"),
           "next song": ("media", "next"), "skip": ("media", "next"), "previous track": ("media", "previous"),
           "open Safari": ("open", "Safari"), "Launch spotify.": ("open", "spotify"), "open the Activity Monitor app": ("open", "Activity Monitor"),
           "turn off the screen": ("screen", "off"), "what's the volume": ("volume", "check")}
    for said, want in yes.items():
        assert parse_quick(said) == want, (said, parse_quick(said))
    for said in ["how do I open a terminal", "pause the download in my browser", "open a terminal", "play me a joke",
                 "turn the volume of the tv down in the living room", "open up", "what's the weather", "next week", "",
                 "set a timer for 30", "I like dark mode", "skip the intro and tell me a story", "start a new project"]:
        assert parse_quick(said) is None, (said, parse_quick(said))
    assert parse_marker("brightness up") == ("brightness", "up") and parse_marker("volume 20") == ("volume", "20")
    assert parse_marker("open Safari") == ("open", "Safari") and parse_marker("dark") == ("appearance", "dark")
    assert parse_marker("volume 300") is None and parse_marker("rm -rf /") is None and parse_marker("open ../x;ls") is None
    assert not valid("open", "a;b") and not valid("shell", "ls") and not valid("volume", "101")
    print("mac_actions check ok")
