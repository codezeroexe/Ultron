"""Routines (0.12): jobs that start themselves. A routine has a trigger (a time or an event), an action, a daily cap,
and can be paused. Saved in ~/.ultron/routines.json, plain JSON the user can read and edit; the scheduler's own
bookkeeping (unlock times, the prepared briefing, held messages, Wi-Fi seen) is in ~/.ultron/routines-state.json.

Triggers, as written in the file:
    daily 08:00 | weekdays 08:00 | weekends 10:00 | mon,fri 17:00 | daily 09:00,12:30   (several times a day)
    every 2h | every 3h from 08:30                                                       (every N hours)
    on first_unlock | on unlock | on wake | on connection_back | on unit_done | on meeting_starts | on turn
    on wifi:<network name> | on wifi:home | on wifi:work      (home and work are learned, or set by voice)
    on first_unlock|turn                                      (any of several events)
Actions: {"kind": "briefing", "what": "morning" | "digest"}, {"kind": "tool", "tool": "weather", "value": "today"}
(one registry tool), {"kind": "say", "text": "..."}, {"kind": "unit", "brief": "..."} (TASKS.start).

Read-only by default: a tool that asks first (mac_actions.needs_ask) waits for the user's OK (tools.approve); no
answer means it doesn't run, and with nobody at the Mac the request waits for the next session. Unit briefs get a
read-only note, and units still go through the Strings gate. Making a routine that sends units, and deleting one,
ask first too.

The Scheduler (started by bot.py) checks time triggers every minute, polls the Wi-Fi network and the internet every
two minutes, and takes events from /api/event (the Mac app: unlock, wake) and from the server (a unit finished, the
user spoke). Speaking, notifying and starting units go through ENV, which bot.py fills in. Things said while nobody
is there are held (with a macOS notification) and said at the next session or turn.

Voice control is the registry tool "routine" (TOOLS below, added to tools.TOOLS): "every weekday at 8 tell me the
weather", "when I get home tell me tomorrow's first meeting", "list my routines", "pause the weather routine",
"give me my briefing", "turn off the morning briefing", "this is my home Wi-Fi"."""
import asyncio
import difflib
import json
import os
import re
import subprocess
import threading
from datetime import datetime, timedelta
from pathlib import Path

import briefing
import mac_actions as M
import when

try:
    from loguru import logger
except ImportError:  # the phrase checks (test_tools.py) run with plain python3
    import logging
    logger = logging.getLogger("routines")

DAY_START = 4  # a day runs from 4:00 to 4:00, so a late night still belongs to the day before
MORNING = (4, 14)  # the morning briefing is only given between these hours
PREP = (7, 0)  # when the briefing is prepared, until the usual first unlock is known (then 30 minutes before it)
POLL_SECS = 120  # Wi-Fi and internet checks
HOLD_HOURS = 12  # held messages older than this are dropped
FRESH_HOURS = 4  # a prepared briefing older than this is made again before it is said
UNIT_CAP, OTHER_CAP = 3, 24  # runs a day: units cost Claude use, the rest is local
EVENTS = ("first_unlock", "unlock", "wake", "connection_back", "unit_done", "meeting_starts", "turn")
WEEK = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]
READ_ONLY = ("(A routine started this job and nobody is watching: only look things up and report. Change, send or "
             "delete nothing; if the job needs a change, say what you would change.) ")
BUILTIN = [
    {"name": "morning briefing", "trigger": "on first_unlock|turn", "action": {"kind": "briefing", "what": "morning"}, "cap": 1},
    {"name": "digest", "trigger": "daily 09:00,12:30,16:00,19:00", "action": {"kind": "briefing", "what": "digest"}, "cap": 6},
]
ALIASES = {"briefing": "morning briefing", "morning": "morning briefing", "daily briefing": "morning briefing",
           "mail digest": "digest", "mail and calendar digest": "digest", "calendar digest": "digest", "email digest": "digest"}


# ---------- files ----------
_LOCK = threading.RLock()  # the scheduler and the voice tool (on a thread) both write


def _dir():
    return Path(os.getenv("ULTRON_STATE_DIR", Path.home() / ".ultron"))


def _read(name, default):
    try:
        return json.loads((_dir() / name).read_text())
    except (OSError, ValueError):
        return default


def _write(name, data):
    d = _dir()
    d.mkdir(parents=True, exist_ok=True)
    tmp = d / (name + ".tmp")
    tmp.write_text(json.dumps(data, indent=1))
    tmp.replace(d / name)


def load():
    """Every routine, the built-in ones first added if missing. Entries that don't parse are skipped."""
    with _LOCK:
        rs = _read("routines.json", [])
        rs = [r for r in rs if isinstance(r, dict) and r.get("name") and parse_spec(r.get("trigger")) and isinstance(r.get("action"), dict)] \
            if isinstance(rs, list) else []
        have = {r["name"] for r in rs}
        for b in BUILTIN:
            if b["name"] not in have:
                rs.append({**b, "action": dict(b["action"]), "builtin": True, "enabled": True, "last_run": None, "runs": {}})
        return rs


def save(rs):
    with _LOCK:
        _write("routines.json", rs)


def change(name, fn):
    """Load, apply fn(routine) to the one called name (fn returns False to delete it), save."""
    with _LOCK:
        rs, out = load(), []
        for r in rs:
            if r["name"] == name and fn(r) is False:
                continue
            out.append(r)
        save(out)


def state():
    with _LOCK:
        s = _read("routines-state.json", {})
        return s if isinstance(s, dict) else {}


def set_state(**kv):
    with _LOCK:
        s = state()
        s.update(kv)
        _write("routines-state.json", s)


def day(now):
    """The routine day: before 4 am still counts as the day before."""
    return str((now - timedelta(hours=DAY_START)).date())


# ---------- triggers ----------
_TIMES = r"\d{2}:\d{2}(?:,\d{2}:\d{2})*"
_DAYLIST = r"(?:mon|tue|wed|thu|fri|sat|sun)(?:,(?:mon|tue|wed|thu|fri|sat|sun))*"


def parse_spec(s):
    """A trigger string -> {'kind': 'time', 'days', 'times'} | {'kind': 'every', 'hours', 'from'} |
    {'kind': 'event', 'events'}; None if it isn't one."""
    s = (s or "").strip() if isinstance(s, str) else ""
    m = re.fullmatch(rf"(daily|weekdays|weekends|{_DAYLIST}) ({_TIMES})", s)
    if m:
        days = {"daily": list(range(7)), "weekdays": list(range(5)), "weekends": [5, 6]}.get(m.group(1)) \
            or sorted({WEEK.index(d) for d in m.group(1).split(",")})
        times = [tuple(int(x) for x in t.split(":")) for t in m.group(2).split(",")]
        return {"kind": "time", "days": days, "times": times} if all(h < 24 and mi < 60 for h, mi in times) else None
    m = re.fullmatch(r"every (\d{1,2})h(?: from (\d{2}):(\d{2}))?", s)
    if m and 1 <= int(m.group(1)) <= 24 and int(m.group(2) or 0) < 24 and int(m.group(3) or 0) < 60:
        return {"kind": "every", "hours": int(m.group(1)), "from": (int(m.group(2) or 0), int(m.group(3) or 0))}
    m = re.fullmatch(r"on ([^|]+(?:\|[^|]+)*)", s)
    if m:
        evs = [e.strip() for e in m.group(1).split("|")]
        if all(e in EVENTS or (e.startswith("wifi:") and 0 < len(e) - 5 <= 60) for e in evs):
            return {"kind": "event", "events": evs}
    return None


def _fires_at(p, t):
    if p["kind"] == "time":
        return t.weekday() in p["days"] and (t.hour, t.minute) in p["times"]
    h0, m0 = p["from"]
    return t.minute == m0 and (t.hour - h0) % p["hours"] == 0


def fires_between(trigger, prev, now):
    """True when a time trigger falls in the minutes after prev, up to and including now (at most 3 hours back, so
    a Mac that slept all night doesn't run a day's worth at once)."""
    p = parse_spec(trigger)
    if not p or p["kind"] == "event":
        return False
    end = now.replace(second=0, microsecond=0)
    t = max(prev.replace(second=0, microsecond=0) + timedelta(minutes=1), end - timedelta(hours=3))
    while t <= end:
        if _fires_at(p, t):
            return True
        t += timedelta(minutes=1)
    return False


def event_matches(trigger, event, places=None):
    """Does this event start this routine? 'wifi:home' and 'wifi:work' mean the learned networks."""
    p = parse_spec(trigger)
    if not p or p["kind"] != "event":
        return False
    for e in p["events"]:
        if e == event and not e.startswith("wifi:"):
            return True
        if e.startswith("wifi:") and event.startswith("wifi:"):
            want = e[5:]
            if want.lower() in ("home", "work"):
                want = (places or {}).get(want.lower())
            if want and want.lower() == event[5:].lower():
                return True
    return False


# ---------- spoken recurrence -> trigger ----------
_DAY = r"(?:mon|tues|wednes|thurs|fri|satur|sun)days?"
_DAYS = rf"{_DAY}(?:(?:,| and|, and|,and) {_DAY})*"
_DAYP = r"(?:mon|tues|wednes|thurs|fri|satur|sun)days"  # without "every", only "Fridays" repeats ("on Friday" is once)
_DAYSP = rf"{_DAYP}(?:(?:,| and|, and|,and) {_DAYP})*"
_CLOCK = r"\d{1,2}(?:[:. ]\d{2})?(?:\s*(?:[ap]\.? ?m\.?|o'?clock))?|noon|midday|midnight"
_PART = r"morning|afternoon|evening|night"
PARTS = {"morning": 8, "afternoon": 15, "evening": 18, "night": 21}
_TIME_TRIG = (rf"(?:(?:at|around) (?P<t0>{_CLOCK}) )?"
              rf"(?:(?:every|each) (?P<every>day|{_PART}|weekday|week day|working day|work day|weekend|{_DAYS})s?|daily|"
              rf"(?:on )?(?P<on>weekdays|weekends|{_DAYSP}))"
              rf"(?: (?:in the )?(?P<part>{_PART}))?(?: (?:at|around) (?P<t>{_CLOCK})(?: (?:in the )?(?P<part2>{_PART}))?)?")
_WORDNUM = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "eight": 8, "twelve": 12}
_EVERY_N = rf"every (?P<n>\d{{1,2}}|{'|'.join(_WORDNUM)}) hours?|every hour|hourly"
_W = r"when(?:ever)?|as soon as|once"
_EVENT_TRIG = [
    (rf"(?:{_W}) i (?:get|come|arrive|am|'m|reach) (?:back )?home|(?:{_W}) i'?m (?:back )?home", "on wifi:home"),
    (rf"(?:{_W}) i (?:get|arrive|am|'m) (?:to|at|in) (?:work|the office)|(?:{_W}) i'?m at work", "on wifi:work"),
    (rf"(?:{_W}) i (?:join|connect to|get on) (?:the |my )?(?P<net>[\w .'\-]{{1,40}}?) (?:wi-?fi|network)", "on wifi:{net}"),
    (r"(?:whenever|every time) i unlock (?:my |the )?(?:mac|computer|laptop|screen)", "on unlock"),
    (rf"(?:{_W}) i (?:first )?(?:unlock|open|log into|log in to) (?:my |the )?(?:mac|computer|laptop|screen)"
     r"(?: in the morning| for the first time(?: (?:each|every|in the) (?:day|morning))?)?|first thing(?: in the morning)?|"
     r"when i start my day", "on first_unlock"),
    (rf"(?:{_W}) (?:my |the )?(?:mac|computer|laptop) wakes(?: up)?|(?:{_W}) i wake (?:up )?(?:my |the )?(?:mac|computer|laptop)(?: up)?",
     "on wake"),
    (rf"(?:{_W}) (?:the |my )?(?:internet|connection|wi-?fi|network) (?:comes|is|gets) back(?: on| up)?|"
     rf"(?:{_W}) (?:i'?m|i am|we'?re|we are|i get|we get) back online", "on connection_back"),
    (rf"(?:{_W}) (?:a |any |each |my )?(?:unit|task|job)s? (?:finishes|is done|completes|ends)", "on unit_done"),
    (rf"(?:{_W}) (?:a |each |every |my )?(?:meeting|event|call) (?:starts|begins)|at the start of (?:each|every) meeting",
     "on meeting_starts"),
]


def _hm(t, part=""):
    """'8', '7 30', '5 pm', 'noon' -> (hour, minute). A bare hour from 1 to 6 is the afternoon ('at 5' is 5 pm),
    unless the morning is said."""
    t = re.sub(r"\b([ap])\s*\.?\s*m\b\.?", r"\1m", (t or "").lower().strip())
    t = re.sub(r"^(\d{1,2}) (\d{2})\b", r"\1:\2", t)
    if t in ("noon", "midday"):
        return 12, 0
    if t == "midnight":
        return 0, 0
    c = when._clock(t)
    if not c:
        return None
    h, mi, sure = c
    if not sure and h < 12 and (part in ("afternoon", "evening", "night") or (not part and 1 <= h <= 6)):
        h += 12
    return h, mi


def _time_spec(m):
    g = m.groupdict()
    word = (g.get("every") or g.get("on") or "day").lower()
    part = (g.get("part") or g.get("part2") or (word if word in PARTS else "")).lower()
    if word in ("day", *PARTS) or m.group(0).lower().startswith("daily"):
        days = "daily"
    elif "weekday" in word or "week day" in word or "work" in word:
        days = "weekdays"
    elif "weekend" in word:
        days = "weekends"
    else:
        days = ",".join(sorted({d.lower()[:3] for d in re.findall(_DAY, word, re.I)}, key=WEEK.index))
    t = g.get("t") or g.get("t0")
    hm = _hm(t, part) if t else (PARTS[part], 0) if part else (9, 0)
    return f"{days} {hm[0]:02d}:{hm[1]:02d}" if hm else None


def _spec(m, rx_spec=None):
    if rx_spec is None:  # a time trigger
        if m.groupdict().get("n") is not None or re.match(r"every hour|hourly", m.group(0), re.I):
            n = m.group("n") if m.groupdict().get("n") else "1"
            n = int(n) if n.isdigit() else _WORDNUM[n.lower()]
            return f"every {n}h" if 1 <= n <= 24 else None
        return _time_spec(m)
    return rx_spec.replace("{net}", (m.groupdict().get("net") or "").strip())


_TRIGS = [(_EVERY_N, None), (_TIME_TRIG, None)] + _EVENT_TRIG


def parse_trigger(text):
    """The trigger at the start or the end of a sentence -> (spec, the rest), else None."""
    t = text.strip()
    for rx, spec in _TRIGS:  # at the start: "every weekday at 8 tell me the weather"
        m = re.match(rf"(?:{rx})(?=$|[\s,])", t, re.I)
        if m and (s := _spec(m, spec)) and parse_spec(s):
            rest = re.sub(r"^[\s,]*(?:then\s+)?", "", t[m.end():])
            if rest:
                return s, rest
    for rx, spec in _TRIGS:  # at the end: "tell me the weather every weekday at 8"
        m = re.search(rf"(?:^|\s)((?:{rx}))\s*$", t, re.I)
        if m and m.start(1) > 0:
            inner = re.fullmatch(rf"(?:{rx})", m.group(1), re.I)
            if inner and (s := _spec(inner, spec)) and parse_spec(s):
                return s, t[:m.start(1)].rstrip(" ,")
    return None


# ---------- spoken action -> action ----------
def parse_action(text):
    """What the routine does: the briefing, the digest, a line to say, one registry tool, or else a unit's job."""
    t = re.sub(r"^(?:then |and |please |,\s*)+", "", text.strip(" ,.?!"), flags=re.I).strip()
    if not t or len(t) > 300:
        return None
    low = t.lower()
    if re.fullmatch(r"(?:give me |read me |tell me |say |do |run |play )?(?:my |the )?(?:morning |daily )?briefing|brief me", low):
        return {"kind": "briefing", "what": "morning"}
    if re.fullmatch(r"(?:give me |read me |tell me |do |run )?(?:my |the )?(?:mail (?:and calendar )?|email |calendar )?digest", low):
        return {"kind": "briefing", "what": "digest"}
    if (m := re.fullmatch(r"remind me (?:to |about |of )?(.+)", t, re.I)):
        return {"kind": "say", "text": f"Reminder: {m.group(1)}."}
    if (m := re.fullmatch(r"say (.+)", t, re.I)):
        return {"kind": "say", "text": m.group(1)[:1].upper() + m.group(1)[1:] + "."}
    if re.fullmatch(r"(?:tell me |give me |read me |what'?s |what is )?(?:about )?(?:my |the )?(?:tomorrow'?s first (?:meeting|event|appointment)|"
                    r"first (?:meeting|event|appointment) (?:of |for )?tomorrow)", low):
        return {"kind": "tool", "tool": "calendar", "value": "tomorrow"}  # the list starts with the first one
    core = re.sub(r"^(?:tell me|give me|read me|let me know|show me|check)\s+(?:about\s+|on\s+)?", "", t, flags=re.I)
    for cand in (core, "what's " + core, "check " + core, t, "what's on " + core):  # core first: "tell me the news" is no topic
        q = M.parse_quick(cand)
        if q and q[0] != "routine":
            return {"kind": "tool", "tool": q[0], "value": q[1]}
    if len(core.split()) < 2:
        return None
    return {"kind": "unit", "brief": t[:1].upper() + t[1:]}


def parse_new(text):
    """'every weekday at 8 tell me the weather' -> {'trigger': 'weekdays 08:00', 'action': {...}}, else None."""
    t = re.sub(r"^(?:(?:set up|make|create|add|start) (?:a |me a )?(?:new )?routine(?: (?:to|that|where|so that))?:?\s+)", "",
               (text or "").strip(), flags=re.I)
    found = parse_trigger(t)
    if not found:
        return None
    spec, rest = found
    act = parse_action(rest)
    return {"trigger": spec, "action": act} if act else None


# ---------- spoken descriptions ----------
_EVENT_SAID = {"first_unlock": "at your first unlock of the day", "unlock": "whenever you unlock the Mac", "wake": "when the Mac wakes",
               "connection_back": "when the internet comes back", "unit_done": "when a unit finishes",
               "meeting_starts": "when a meeting starts", "turn": "when you first talk to me", "wifi:home": "when you get home",
               "wifi:work": "when you get to work"}
_DAY_SAID = {"daily": "every day", "weekdays": "every weekday", "weekends": "at weekends"}
_FULL = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]


def _clock(h, mi):
    return datetime(2000, 1, 1, h, mi).strftime("%I:%M %p").lstrip("0").replace(":00 ", " ")


def _and(xs):
    xs = list(xs)
    return xs[0] if len(xs) == 1 else ", ".join(xs[:-1]) + " and " + xs[-1]


def say_trigger(spec):
    p = parse_spec(spec)
    if not p:
        return "never"
    if p["kind"] == "every":
        return "every hour" if p["hours"] == 1 else f"every {p['hours']} hours"
    if p["kind"] == "event":
        return " or ".join(_EVENT_SAID.get(e) or f"when you join the {e[5:]} Wi-Fi" for e in p["events"])
    word = spec.split()[0]
    days = _DAY_SAID.get(word) or "every " + _and(_FULL[WEEK.index(d)] for d in word.split(","))
    return f"{days} at {_and(_clock(h, mi) for h, mi in p['times'])}"


_TOOL_SAID = {"weather": "tell you the weather", "news": "read the headlines", "calendar": "tell you what's on your calendar",
              "mail": "check your mail", "reminders": "read your reminders", "eta": "tell you the travel time"}


def say_action(a):
    k = a.get("kind")
    if k == "briefing":
        return "give you the morning briefing" if a.get("what") == "morning" else "give you the mail and calendar digest"
    if k == "say":
        return f"say: {a.get('text', '')}"
    if k == "tool":
        return _TOOL_SAID.get(a["tool"]) or f"run {a['tool']} {a['value']}".strip()
    return "send a unit to " + a.get("brief", "")[:1].lower() + a.get("brief", "")[1:]


def _name_for(a, taken):
    stop = {"tell", "me", "what", "the", "my", "a", "an", "i", "to", "give", "read", "about", "is", "are", "how", "of", "this",
            "that", "and", "for", "find", "check", "out"}
    k = a["kind"]
    base = {"briefing": "briefing" if a.get("what") == "morning" else "digest", "say": "reminder"}.get(k) \
        or (a["tool"] if k == "tool" else " ".join([w for w in re.findall(r"[a-z']+", a["brief"].lower()) if w not in stop][:2]) or "unit")
    name, i = base, 2
    while name in taken:
        name, i = f"{base} {i}", i + 1
    return name


def find(name, rs=None):
    """The routine the user means by name: exact, an alias, a part of the name, or a close match."""
    rs = load() if rs is None else rs
    n = re.sub(r"^(?:the|my)\s+|\s+routine$", "", (name or "").lower().strip())
    n = ALIASES.get(n, n)
    names = [r["name"] for r in rs]
    hit = n if n in names else next((x for x in names if n and (n in x or x in n)), None) \
        or next(iter(difflib.get_close_matches(n, names, 1, 0.6)), None)
    return next((r for r in rs if r["name"] == hit), None)


def _named(name):
    """The routine with exactly this name, or None."""
    return next((r for r in load() if r["name"] == name), None)


# ---------- the places the Mac goes (Wi-Fi) ----------
def current_network():
    """The Wi-Fi network's name, or None. Newer macOS may hide the name from networksetup; ipconfig is tried next."""
    import tools
    dev = tools._wifi_dev()
    ok, out = tools.sh("networksetup", "-getairportnetwork", dev)
    m = re.search(r"Current Wi-Fi Network: (.+)", out) if ok else None
    if m:
        return m.group(1).strip()
    ok, out = tools.sh("ipconfig", "getsummary", dev)
    m = re.search(r"^\s*SSID : (.+)$", out, re.M) if ok else None
    name = m.group(1).strip() if m else None
    return name if name and "redacted" not in name else None


def learn_wifi(net, now):
    """Count the nights (10 pm to 6 am) and weekday working hours each network is seen, for home and work."""
    w = state().get("wifi", {})
    kind = "nights" if now.hour >= 22 or now.hour < 6 else "workdays" if now.weekday() < 5 and 10 <= now.hour < 16 else None
    if not kind:
        return
    days = w.setdefault(kind, {}).setdefault(net, [])
    if day(now) not in days:
        days.append(day(now))
        w[kind][net] = days[-30:]
        set_state(wifi=w)


def places():
    """{'home': network, 'work': network}: what the user said, else the network seen on the most nights (2 or
    more), and for work the most weekdays (3 or more)."""
    w = state().get("wifi", {})
    out = {}
    for kind, key, least in (("nights", "home", 2), ("workdays", "work", 3)):
        if w.get(key):
            out[key] = w[key]
            continue
        counts = {n: len(d) for n, d in w.get(kind, {}).items() if n != out.get("home")}
        best = max(counts, key=counts.get, default=None)
        if best and counts[best] >= least:
            out[key] = best
    return out


async def online(timeout=2.0):
    """The internet answers (a TCP connect to a public DNS server)."""
    for host in ("1.1.1.1", "8.8.8.8"):
        try:
            _, w = await asyncio.wait_for(asyncio.open_connection(host, 443), timeout)
            w.close()
            return True
        except (OSError, asyncio.TimeoutError):
            pass
    return False


def notify(text):
    """A macOS notification (nothing on other systems)."""
    s = '"' + text[:240].replace("\\", "\\\\").replace('"', '\\"') + '"'
    try:
        subprocess.Popen(["osascript", "-e", f'display notification {s} with title "Ultron"'],
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except OSError:
        pass


async def _approve(action, value):
    import tools
    return await tools.approve(action, value, unit="Routine")


class Env:
    """How routines reach the user. bot.py sets speak, present and start_unit; the self-check fakes all of it."""

    def __init__(self):
        self.speak = None  # async fn(text) -> True when said in a connected session
        self.present = lambda: False  # a session (the app's page) is connected
        self.start_unit = None  # fn(brief) -> task id
        self.approve = _approve  # async fn(action, value) -> True to go ahead
        self.run_tool = M.run  # fn(action, value) -> the spoken line
        self.notify = notify
        self.busy = briefing.busy  # fn(now) -> True (meeting, Focus), False, None (can't tell)
        self.network = current_network
        self.online = online
        self.events = None  # fn(now) -> today's calendar events (None: the Mac's calendar)
        self.sources = None  # briefing sources (None: the real tools)

    def briefing_sources(self):
        return self.sources or briefing.tool_sources(self.run_tool)


ENV = Env()


# ---------- the scheduler ----------
class Scheduler:
    def __init__(self, env=None, clock=datetime.now):
        self.env, self.clock = env or ENV, clock
        self.jobs = set()  # running fire() calls; an approval can wait two minutes, so they don't block the loop
        self.own_units = set()  # units routines started: their end doesn't count as a unit_done event
        self.seen_at, self.polled, self.was_online = {}, False, None
        self.meetings, self.meetings_at = [], None
        self.task = None

    def start(self):
        if self.task is None:
            self.task = asyncio.create_task(self.run())

    def _spawn(self, coro):
        t = asyncio.create_task(coro)
        self.jobs.add(t)
        t.add_done_callback(self.jobs.discard)

    async def settle(self):
        """Wait for every started job (the self-check uses it)."""
        while self.jobs:
            await asyncio.gather(*list(self.jobs), return_exceptions=True)

    async def run(self):
        prev, last_poll = self.clock() - timedelta(minutes=1), None
        while True:
            now = self.clock()
            try:
                await self.tick(prev, now)
                if last_poll is None or (now - last_poll).total_seconds() >= POLL_SECS - 5:
                    last_poll = now
                    await self.poll(now)
            except Exception as e:  # a routine's failure never stops the scheduler
                logger.warning(f"routines: {e}")
            prev = now
            await asyncio.sleep(max(5.0, 60.5 - self.clock().second))  # just after the next minute

    async def tick(self, prev, now):
        """Once a minute: time triggers, the briefing made ahead, meetings starting."""
        stamp = now.strftime("%Y-%m-%dT%H:%M")
        rs = load()
        for r in rs:
            if r.get("enabled", True) and (r.get("last_run") or "")[:16] != stamp and fires_between(r["trigger"], prev, now):
                self._spawn(self.fire(r, now, "time"))
        if any(r.get("enabled", True) and r["name"] == "morning briefing" for r in rs):
            await self.prepare(now)
        if any(r.get("enabled", True) and event_matches(r["trigger"], "meeting_starts") for r in rs):
            await self._meetings(prev, now)

    async def _meetings(self, prev, now):
        if self.meetings_at is None or now - self.meetings_at > timedelta(minutes=10) or self.meetings_at.date() != now.date():
            try:
                self.meetings = await asyncio.to_thread(self.env.events or briefing.today_events, now)
            except Exception:
                self.meetings = []
            self.meetings_at = now
        if any(not e.get("allDay") and prev < e["start"] <= now for e in self.meetings):
            await self.event("meeting_starts", now)

    async def poll(self, now):
        """Every two minutes: a Wi-Fi network joined (not seen for half an hour) and the internet coming back."""
        net = await asyncio.to_thread(self.env.network)
        if net:
            learn_wifi(net, now)
            if self.polled and now - self.seen_at.get(net, datetime.min) > timedelta(minutes=30):
                await self.event("wifi:" + net, now)
            self.seen_at[net] = now
        up = await self.env.online()
        if self.was_online is False and up:
            await self.event("connection_back", now)
        self.was_online, self.polled = up, True

    def _first_unlock(self, now):
        """True for the first unlock of the day (and records its time, to learn when the user starts the day)."""
        unlocks = state().get("unlocks", {})
        if day(now) in unlocks:
            return False
        unlocks[day(now)] = now.strftime("%H:%M")
        set_state(unlocks=dict(sorted(unlocks.items())[-21:]))
        return True

    async def event(self, name, now=None):
        """An event: from the Mac app (unlock, wake), the server (unit_done, turn) or the polls (wifi, connection)."""
        now = now or self.clock()
        names = [name]
        if name in ("unlock", "first_unlock"):
            names = ["unlock"] + (["first_unlock"] if self._first_unlock(now) else [])
        if name == "turn":
            await self.deliver_held(now)
        (logger.debug if name == "turn" else logger.info)(f"routines: event {', '.join(names)}")
        pl = places()
        for r in load():
            if r.get("enabled", True) and any(event_matches(r["trigger"], n, pl) for n in names):
                self._spawn(self.fire(r, now, name))

    def task_event(self, event):
        """bot.py passes every task event; a unit the user started finishing is the unit_done event."""
        if event.get("status") in ("done", "failed") and event.get("id") not in self.own_units:
            self._spawn(self.event("unit_done"))

    async def session_ready(self):
        """A page connected: say what was held."""
        self._spawn(self.deliver_held(self.clock()))

    async def fire(self, r, now, why=""):
        """Run one routine, within its daily cap. Only runs that did something count."""
        r = _named(r["name"])  # the latest copy: it may have been paused or deleted a moment ago
        if not r or not r.get("enabled", True):
            return None
        d, cap = day(now), r.get("cap")
        if not isinstance(cap, int) or cap < 1:  # the file is the user's to edit: a bad cap means the default
            cap = UNIT_CAP if r["action"].get("kind") == "unit" else OTHER_CAP
        runs = r["runs"].get(d, 0) if isinstance(r.get("runs"), dict) and isinstance(r["runs"].get(d, 0), int) else 0
        if runs >= cap:
            logger.info(f"routines: {r['name']} hit its cap of {cap} today")
            return "capped"
        try:
            did = await self.act(r, now)
        except Exception as e:
            logger.warning(f"routines: {r['name']} failed: {e}")
            did = None
        if did in ("spoken", "notified", "held", "unit"):
            def mark(x):
                x["last_run"], x["runs"], x["last_result"] = now.strftime("%Y-%m-%dT%H:%M"), {d: runs + 1}, did
            change(r["name"], mark)
            logger.info(f"routines: {r['name']} ran ({why}): {did}")
        return did

    async def act(self, r, now, asked=False):
        a = r["action"]
        k = a.get("kind")
        if k == "briefing":
            return await (self.morning(now) if a.get("what") == "morning" else self.digest(now))
        if k == "say":
            return await self.deliver(a["text"], r["name"], now)
        if k == "tool":
            tool, value = a.get("tool"), str(a.get("value", ""))
            if tool == "routine" or not M.valid(tool, value):
                return None
            if M.needs_ask(tool, value) and not asked:
                if not self.env.present():  # nobody to ask: wait for the next session
                    self._hold({"kind": "ask", "routine": r["name"]}, now)
                    self.env.notify(f"The {r['name']} routine is waiting for your OK.")
                    return "waiting"
                if not await self.env.approve(tool, value):
                    logger.info(f"routines: {r['name']}: {tool} {value} not approved, nothing ran")
                    return "not approved"
            line = await asyncio.to_thread(self.env.run_tool, tool, value)
            return await self.deliver(line, r["name"], now)
        if k == "unit" and self.env.start_unit and a.get("brief"):
            self.own_units.add(self.env.start_unit(READ_ONLY + a["brief"]))
            return "unit"  # its report reaches the user like any unit's (spoken, or held until a session)
        return None

    # ----- delivery -----
    async def deliver(self, text, what, now, hold=True, careful=False):
        """Say it when the user is at the Mac and not busy; else a notification, and (hold) keep it for later.
        careful: say it only when sure the user isn't in a meeting or a Focus (the digest)."""
        if self.env.present():
            b = await asyncio.to_thread(self.env.busy, now)
            if (b is False or (b is None and not careful)) and await self._say(text):
                return "spoken"
        self.env.notify(text)
        if hold:
            self._hold({"kind": "say", "text": text, "what": what}, now)
            return "held"
        return "notified"

    async def _say(self, text):
        return bool(self.env.speak) and bool(await self.env.speak("[calm] " + text))

    def _hold(self, item, now):
        with _LOCK:
            held = [h for h in state().get("held", []) if not (h.get("what") and h.get("what") == item.get("what"))
                    and not (h.get("routine") and h.get("routine") == item.get("routine"))]
            set_state(held=(held + [{**item, "at": now.strftime("%Y-%m-%dT%H:%M")}])[-10:])

    async def deliver_held(self, now):
        """Say what was held (and ask what waits for an OK), when someone is there and not busy."""
        if not self.env.present() or not state().get("held"):
            return
        if await asyncio.to_thread(self.env.busy, now) is True:
            return
        with _LOCK:  # taken before saying (no await in between), so a second turn doesn't say it twice
            fresh = [h for h in state().get("held", []) if now - datetime.fromisoformat(h["at"]) < timedelta(hours=HOLD_HOURS)]
            set_state(held=[])
        for h in fresh:
            if h["kind"] == "ask":
                r = _named(h["routine"])
                if r and r.get("enabled", True):
                    self._spawn(self._ask_then_run(r, now))
            elif not await self._say(h["text"]):
                self._hold(h, datetime.fromisoformat(h["at"]))

    async def _ask_then_run(self, r, now):
        a = r["action"]
        if await self.env.approve(a["tool"], str(a["value"])):
            await self.act(r, now, asked=True)

    # ----- the morning briefing -----
    def prep_time(self):
        """30 minutes before the usual first unlock (the median of the last three weeks), else 7:00."""
        times = sorted(int(t[:2]) * 60 + int(t[3:]) for t in state().get("unlocks", {}).values())
        if len(times) < 3:
            return PREP
        m = min(max(times[len(times) // 2] - 30, MORNING[0] * 60 + 30), 11 * 60)
        return m // 60, m % 60

    async def prepare(self, now, force=False):
        """Make today's briefing ahead of time, so it is ready at the first unlock."""
        b = state().get("briefing", {})
        if b.get("day") == day(now) and b.get("text") and not force:
            return
        if not force and not (self.prep_time() <= (now.hour, now.minute) and now.hour < MORNING[1]):
            return
        text = await asyncio.to_thread(briefing.morning, self.env.briefing_sources(), now)
        b = state().get("briefing", {})
        if b.get("day") == day(now) and b.get("done"):
            return
        set_state(briefing={"day": day(now), "text": text, "made": now.strftime("%Y-%m-%dT%H:%M"), "done": False})

    async def morning(self, now):
        """Give today's briefing once: at the first unlock or the first turn, in the morning hours."""
        b = state().get("briefing", {})
        if b.get("day") == day(now) and b.get("done"):
            return None
        if not MORNING[0] <= now.hour < MORNING[1]:
            return None
        made = datetime.fromisoformat(b["made"]) if b.get("day") == day(now) and b.get("text") else None
        if not made or now - made > timedelta(hours=FRESH_HOURS):
            await self.prepare(now, force=True)
        b = state().get("briefing", {})
        if b.get("done"):
            return None
        set_state(briefing={**b, "done": True})  # before saying it: an unlock and a turn at once give it once
        return await self.deliver(b["text"], "briefing", now)

    async def digest(self, now):
        """The mail and calendar digest: only when something is new, never spoken in a meeting or a Focus."""
        text, seen = await asyncio.to_thread(briefing.digest, self.env.briefing_sources(), state().get("digest", {}), now)
        set_state(digest=seen)
        if not text:
            return "nothing new"
        return await self.deliver(text, "digest", now, hold=False, careful=True)


SCHED = Scheduler()


# ---------- voice control (the registry tool "routine") ----------
VERBS = {"remove": "delete", "cancel": "delete", "stop": "pause", "unpause": "resume", "restart": "resume"}


def _times(text):
    """'9, 1 and 5' -> [(9, 0), (13, 0), (17, 0)]."""
    found = re.findall(r"\d{1,2}(?:[:. ]\d{2})?(?:\s*[ap]\.? ?m\.?)?|noon|midday", (text or "").lower())
    hms = [_hm(f) for f in found]
    return sorted(set(hms)) if found and all(hms) and len(hms) <= 8 else None


def valid(v):
    verb, _, rest = (v or "").partition(" ")
    verb = VERBS.get(verb, verb)
    if verb == "new":
        return parse_new(rest) is not None
    if verb in ("list", "briefing", "digest"):
        return not rest
    if verb in ("pause", "resume", "delete", "off", "on"):
        return 0 < len(rest) <= 60
    if verb == "wifi":
        return rest in ("home", "work")
    if verb == "times":
        return bool(_times(rest))
    return False


def run(v):
    """The registry tool. Returns one short spoken line."""
    verb, _, rest = v.partition(" ")
    verb = VERBS.get(verb, verb)
    now = datetime.now()
    if verb == "new":
        new = parse_new(rest)
        with _LOCK:
            rs = load()
            name = _name_for(new["action"], {r["name"] for r in rs})
            cap = UNIT_CAP if new["action"]["kind"] == "unit" else OTHER_CAP
            save(rs + [{"name": name, **new, "enabled": True, "cap": cap, "last_run": None, "runs": {}}])
        line = f"Done: the {name} routine. {say_trigger(new['trigger'])[:1].upper()}{say_trigger(new['trigger'])[1:]}, I'll {say_action(new['action'])}."
        for key in ("home", "work"):
            if f"wifi:{key}" in new["trigger"] and key not in places():
                line += (f" I don't know your {key} Wi-Fi yet: say 'this is my {key} Wi-Fi' when you're there"
                         + (", or I'll learn it from where the Mac spends the night." if key == "home" else "."))
        return line
    if verb == "list":
        rs = load()
        bits = [f"{r['name']}, {say_trigger(r['trigger'])}" + ("" if r.get("enabled", True) else ", paused") for r in rs[:5]]
        more = f"; and {len(rs) - 5} more" if len(rs) > 5 else ""
        return f"{len(rs)} routine{'s' * (len(rs) != 1)}: " + "; ".join(bits) + more + "."
    if verb in ("pause", "resume", "delete", "off", "on"):
        r = find(rest)
        if not r:
            return f"I don't have a routine called {rest}."
        if verb == "delete" and r.get("builtin"):
            verb = "off"
            note = f"The {r['name']} is built in, so I've turned it off instead."
        else:
            note = None
        on = verb in ("resume", "on")
        change(r["name"], lambda x: False if verb == "delete" else x.update(enabled=on))
        return note or ("Deleted the " + r["name"] + " routine." if verb == "delete" else
                        f"The {r['name']} is {'back on' if on else 'off'}." if r.get("builtin") else
                        f"{'Resumed' if on else 'Paused'} the {r['name']} routine.")
    if verb == "briefing":
        text = briefing.morning(ENV.briefing_sources(), now)
        if MORNING[0] <= now.hour < MORNING[1]:  # asked for it: don't give it again at the next unlock
            set_state(briefing={"day": day(now), "text": text, "made": now.strftime("%Y-%m-%dT%H:%M"), "done": True})
        return text
    if verb == "digest":
        text, seen = briefing.digest(ENV.briefing_sources(), state().get("digest", {}), now)
        set_state(digest=seen)
        return text or "Nothing new since the last digest."
    if verb == "wifi":
        net = ENV.network()
        if not net:
            return "I can't see a Wi-Fi network name right now."
        w = state().get("wifi", {})
        w[rest] = net
        set_state(wifi=w)
        return f"Got it: {net} is {rest}."
    if verb == "times":
        hms = _times(rest)
        spec = "daily " + ",".join(f"{h:02d}:{mi:02d}" for h, mi in hms)
        change("digest", lambda x: x.update(trigger=spec))
        return f"The digest is now {say_trigger(spec)}."
    return "Can't do that."


def asks(v):
    """Deleting a routine asks first, and so does making one that sends units (it spends Claude use on its own, and a
    local unit or the talker could otherwise set one up)."""
    if v.startswith(("delete ", "remove ", "cancel ")):
        return True
    new = parse_new(v[4:]) if v.startswith("new ") else None
    return bool(new) and new["action"]["kind"] == "unit"


_ROUTINE = r"(?:the |my )?((?:morning |daily )?briefing|(?:mail (?:and calendar )?|email |calendar )?digest)"
_STARTS = rf"(?:every|each|daily|hourly|on (?:weekdays|weekends|{_DAYP})|weekdays|weekends|{_DAYP}|when(?:ever)?|every time|first thing|as soon as|once i|at \d)"
TOOLS = [
    ("routine", valid, run,
     [(rf"(?:(?:set up|make|create|add|start) (?:a |me a )?(?:new )?routine(?: (?:to|that|where|so that))? )?({_STARTS}\b.+)", "new {1}"),
      (r"((?:tell|give|read|show) me .+? (?:every|each|daily|on weekdays|on weekends|when(?:ever)? (?:i|the|my|a)) .+)", "new {1}"),
      (r"(?:list|what are|show me|read me|tell me|read) (?:all )?(?:of )?my routines|(?:what|which) routines (?:do i have|are (?:there|set up))|"
       r"my routines", "list"),
      (r"(pause|resume|delete|remove|stop|unpause|restart|cancel) (?:the |my )?(.{2,40}?) routine", "{1} {2}"),
      (rf"(pause|resume|delete|remove|stop|unpause|restart|cancel) {_ROUTINE}", "{1} {2}"),
      (rf"(?:turn|switch) (off|on) {_ROUTINE}", "{1} {2}"),
      (rf"(?:turn|switch) {_ROUTINE} (off|on)", "{2} {1}"),
      (r"(?:give me|read me|tell me|what'?s|what is|i want|let'?s (?:have|hear)|can i (?:have|get)|play) (?:my |the |today'?s |this morning'?s )?"
       r"(?:morning |daily )?briefing|(?:my )?(?:morning )?briefing|brief me", "briefing"),
      (r"(?:give me|read me|tell me|what'?s in) (?:my |the )?(?:mail (?:and calendar )?|email )?digest", "digest"),
      (r"this is (?:my )?(home|work) (?:wi-?fi|network)|(?:this|the current) (?:wi-?fi|network) is (?:my )?(home|work)", "wifi {0}"),
      (r"(?:set|change|move) (?:the |my )?(?:mail (?:and calendar )?)?digest(?: times)? to (.+)", "times {1}")],
     asks,
     "routine new <every weekday at 8 tell me the weather> | routine list | routine pause|resume|delete <name> | routine briefing"),
]


if __name__ == "__main__":  # self-check with a fake clock, fake tools and a temporary state folder: no Mac, no network
    import sys
    import tempfile
    os.environ["ULTRON_STATE_DIR"] = tempfile.mkdtemp()
    sys.modules.setdefault("routines", sys.modules["__main__"])  # tools.py imports this module by name
    import tools  # registers every tool, this one too

    # recurrence and action parsing
    cases = {"every weekday at 8 tell me the weather": ("weekdays 08:00", {"kind": "tool", "tool": "weather", "value": "today"}),
             "tell me the news every day at 7 30 am": ("daily 07:30", {"kind": "tool", "tool": "news", "value": ""}),
             "every friday at 5 remind me to send the timesheet": ("fri 17:00", {"kind": "say", "text": "Reminder: send the timesheet."}),
             "on fridays at 6 say weekend": ("fri 18:00", {"kind": "say", "text": "Weekend."}),
             "every monday and thursday at 9 check my email": ("mon,thu 09:00", {"kind": "tool", "tool": "mail", "value": "unread"}),
             "on weekends at 10 give me my briefing": ("weekends 10:00", {"kind": "briefing", "what": "morning"}),
             "every morning tell me the weather": ("daily 08:00", {"kind": "tool", "tool": "weather", "value": "today"}),
             "every evening at 9 tell me tomorrow's weather": ("daily 21:00", {"kind": "tool", "tool": "weather", "value": "tomorrow"}),
             "at 6 pm every day tell me the headlines": ("daily 18:00", {"kind": "tool", "tool": "news", "value": ""}),
             "every 2 hours check my email": ("every 2h", {"kind": "tool", "tool": "mail", "value": "unread"}),
             "every hour tell me the weather": ("every 1h", {"kind": "tool", "tool": "weather", "value": "today"}),
             "when I get home tell me tomorrow's first meeting": ("on wifi:home", {"kind": "tool", "tool": "calendar", "value": "tomorrow"}),
             "when I get to work tell me my calendar": ("on wifi:work", {"kind": "tool", "tool": "calendar", "value": "today"}),
             "when I join the Starbucks wifi tell me the weather": ("on wifi:Starbucks", {"kind": "tool", "tool": "weather", "value": "today"}),
             "when my mac wakes up tell me the weather": ("on wake", {"kind": "tool", "tool": "weather", "value": "today"}),
             "when I first unlock my mac give me my briefing": ("on first_unlock", {"kind": "briefing", "what": "morning"}),
             "when the internet comes back check my email": ("on connection_back", {"kind": "tool", "tool": "mail", "value": "unread"}),
             "when a meeting starts say good luck": ("on meeting_starts", {"kind": "say", "text": "Good luck."}),
             "every Friday at 5 tell me what I finished this week": ("fri 17:00", {"kind": "unit", "brief": "Tell me what I finished this week"}),
             "set up a routine to every day at noon tell me the weather": ("daily 12:00", {"kind": "tool", "tool": "weather", "value": "today"}),
             "every day at 8 turn off the wifi": ("daily 08:00", {"kind": "tool", "tool": "wifi", "value": "off"})}
    for said, (spec, act) in cases.items():
        got = parse_new(said)
        assert got == {"trigger": spec, "action": act}, (said, got)
    for said in ["every time I open Safari it crashes", "when I was young I lived in Kochi", "when is my next meeting",
                 "every day", "tell me the weather", "on friday tell me the weather", "every weekday at 8", "on monday", "every 30 hours check my mail"]:
        assert parse_new(said) is None, (said, parse_new(said))
    assert _hm("5") == (17, 0) and _hm("8") == (8, 0) and _hm("7 30") == (7, 30) and _hm("6 a m") == (6, 0) and _hm("12") == (12, 0)
    assert _hm("9", "evening") == (21, 0) and _hm("noon") == (12, 0) and _hm("17:45") == (17, 45)
    assert say_trigger("weekdays 08:00") == "every weekday at 8 AM" and say_trigger("mon,fri 17:30") == "every Monday and Friday at 5:30 PM"
    assert say_trigger("daily 09:00,12:30,16:00,19:00") == "every day at 9 AM, 12:30 PM, 4 PM and 7 PM"
    assert say_trigger("on first_unlock|turn") == "at your first unlock of the day or when you first talk to me"
    assert say_trigger("every 3h") == "every 3 hours" and say_trigger("on wifi:Cafe") == "when you join the Cafe Wi-Fi"
    assert parse_spec("daily 25:00") is None and parse_spec("on lunch") is None and parse_spec("every 0h") is None and parse_spec("mon 08:00")

    # trigger matching with a fake clock
    mon8 = datetime(2026, 10, 26, 8, 0)  # a Monday
    assert fires_between("weekdays 08:00", mon8 - timedelta(minutes=1), mon8)
    assert not fires_between("weekdays 08:00", mon8, mon8 + timedelta(minutes=1))  # once only
    assert not fires_between("weekdays 08:00", mon8 - timedelta(days=2, minutes=1), mon8 - timedelta(days=2))  # Saturday
    assert fires_between("weekdays 08:00", mon8 - timedelta(minutes=10), mon8 + timedelta(minutes=5))  # a late tick catches up
    assert not fires_between("weekdays 08:00", mon8 - timedelta(hours=9), mon8 + timedelta(hours=4))  # not after 3 hours asleep
    assert fires_between("every 3h from 08:30", mon8, mon8.replace(hour=11, minute=30)) \
        and not fires_between("every 3h from 08:30", mon8.replace(minute=30), mon8.replace(hour=11, minute=29))
    assert fires_between("sat,sun 10:00", datetime(2026, 10, 25, 9, 59), datetime(2026, 10, 25, 10, 0))
    assert event_matches("on first_unlock|turn", "turn") and not event_matches("on first_unlock", "wake")
    assert event_matches("on wifi:home", "wifi:HomeNet", {"home": "HomeNet"}) and not event_matches("on wifi:home", "wifi:home", {})
    assert event_matches("on wifi:Cafe", "wifi:cafe") and not fires_between("on wake", mon8, mon8)

    # home learned from the nights
    for d in (1, 2):
        learn_wifi("HomeNet", datetime(2026, 10, 20 + d, 23, 0))
        learn_wifi("OfficeNet", datetime(2026, 10, 20 + d, 11, 0))
    learn_wifi("OfficeNet", datetime(2026, 10, 23, 11, 0))
    assert places() == {"home": "HomeNet", "work": "OfficeNet"}, places()

    # the scheduler, with fake tools and a fake user
    spoken, notes, ran, units, asked = [], [], [], [], []
    canned = {("weather", "today"): "Today: sunny, 20 to 28 degrees.", ("calendar", "tomorrow"): "2 things tomorrow: Review at 9 AM; Gym at 6 PM.",
              ("quit", "Safari"): "Quit Safari.", ("mail", "unread"): "No unread mail."}
    env = Env()
    env.present = lambda: who["here"]
    async def speak(text):
        if who["here"]:
            spoken.append(text)
        return who["here"]
    env.speak = speak
    env.notify = notes.append
    env.run_tool = lambda a, v: ran.append((a, v)) or canned.get((a, v), f"{a} {v} ran.")
    env.start_unit = lambda brief: units.append(brief) or len(units)
    async def approve(a, v):
        asked.append((a, v))
        return who["yes"]
    env.approve = approve
    env.busy = lambda now: who["busy"]
    env.network = lambda: who["net"]
    async def up():
        return who["online"]
    env.online = up
    env.events = lambda now: []
    env.sources = {"weather": lambda: "Today: sunny, 20 to 28 degrees.", "calendar": lambda: "1 thing today: Standup at 9 AM.",
                   "mail": lambda: "2 unread. Hello from Ana; Invoice from Bob.", "next": lambda: "Next: Standup, 9 AM, in 30 minutes."}
    who = {"here": True, "yes": False, "busy": False, "net": "HomeNet", "online": True}
    ENV.sources, ENV.network = env.sources, env.network  # the voice tool uses the module's ENV
    S = Scheduler(env)

    async def check():
        def reset():
            for x in (spoken, notes, ran, units, asked):
                x.clear()
        # made by voice, runs on its trigger
        assert M.parse_quick("every weekday at 8 tell me the weather") == ("routine", "new every weekday at 8 tell me the weather")
        line = M.run("routine", "new every weekday at 8 tell me the weather")
        assert line == "Done: the weather routine. Every weekday at 8 AM, I'll tell you the weather.", line
        await S.tick(mon8 - timedelta(minutes=1), mon8.replace(hour=7, minute=59))
        await S.settle()
        assert ran == [] and spoken == []
        await S.tick(mon8 - timedelta(minutes=1), mon8)
        await S.settle()
        assert spoken == ["[calm] Today: sunny, 20 to 28 degrees."], spoken
        assert find("weather")["runs"] == {"2026-10-26": 1} and find("weather")["last_run"] == "2026-10-26T08:00"
        await S.tick(mon8 - timedelta(minutes=1), mon8)  # the same minute again: not twice
        await S.settle()
        assert len(spoken) == 1
        reset()
        # daily cap
        change("weather", lambda r: r.update(cap=1, trigger="every 1h"))
        assert await S.fire(find("weather"), mon8.replace(hour=9)) == "capped" and ran == []
        change("weather", lambda r: r.update(cap=24, trigger="weekdays 08:00"))
        # pause, resume, delete by voice
        assert M.parse_quick("pause the weather routine") == ("routine", "pause weather")
        assert M.run("routine", "pause weather") == "Paused the weather routine." and not find("weather")["enabled"]
        assert await S.fire(find("weather"), mon8) is None and ran == []
        assert M.run("routine", "resume weather") == "Resumed the weather routine." and find("weather")["enabled"]
        assert "weather, every weekday at 8 AM" in M.run("routine", "list"), M.run("routine", "list")
        assert M.needs_ask("routine", "delete weather") and not M.needs_ask("routine", "pause weather")
        assert M.needs_ask("routine", "new every Friday at 5 tell me what I finished this week")
        assert not M.needs_ask("routine", "new every weekday at 8 tell me the weather")
        assert M.run("routine", "delete weather") == "Deleted the weather routine." and find("weather") is None
        assert await S.fire({"name": "weather"}, mon8) is None and ran == []  # deleted a moment ago: it doesn't run
        assert M.run("routine", "delete morning briefing") == "The morning briefing is built in, so I've turned it off instead."
        assert M.run("routine", "on morning briefing") == "The morning briefing is back on." and find("briefing")["enabled"]
        assert M.run("routine", "pause the kettle") == "I don't have a routine called the kettle."
        # a tool that asks first: no yes, no action; nobody there, it waits for the next session
        M.run("routine", "new every day at 6 pm quit Safari")
        q = find("quit")
        assert q["action"] == {"kind": "tool", "tool": "quit", "value": "Safari"}, q
        who["yes"] = False
        assert await S.fire(q, mon8.replace(hour=18)) == "not approved" and asked == [("quit", "Safari")] and ran == []
        who["yes"] = True
        assert await S.fire(q, mon8.replace(hour=18)) == "spoken" and ran == [("quit", "Safari")]
        reset()
        who["here"] = False
        assert await S.fire(q, mon8.replace(hour=18, minute=1)) == "waiting" and asked == [] and ran == []
        assert notes == ["The quit routine is waiting for your OK."]
        who["here"], who["yes"] = True, False
        await S.session_ready()
        await S.settle()
        assert asked == [("quit", "Safari")] and ran == [], (asked, ran)  # asked again, said no: nothing ran
        M.run("routine", "delete quit")
        reset()
        # a unit job: read-only note, own units don't count as unit_done
        M.run("routine", "new every Friday at 5 tell me what I finished this week")
        fri = datetime(2026, 10, 30, 17, 0)
        await S.tick(fri - timedelta(minutes=1), fri)
        await S.settle()
        assert units == [READ_ONLY + "Tell me what I finished this week"], units
        M.run("routine", "new when a unit finishes say a unit is back")
        S.task_event({"id": 1, "status": "done"})
        await S.settle()
        assert spoken == [], spoken
        S.task_event({"id": 99, "status": "done"})
        await S.settle()
        assert spoken == ["[calm] A unit is back."], spoken
        reset()
        # the morning briefing: prepared ahead, given at the first unlock, once
        tue = datetime(2026, 10, 27, 6, 0)
        await S.tick(tue - timedelta(minutes=1), tue)
        assert state().get("briefing", {}).get("day") != day(tue)  # not before 7:00
        tue7 = tue.replace(hour=7)
        await S.tick(tue7 - timedelta(minutes=1), tue7)
        await S.settle()
        b = state()["briefing"]
        assert b["day"] == "2026-10-27" and not b["done"] and b["text"].startswith("Good morning. Today: sunny"), b
        assert "2 unread emails, from Ana and Bob." in b["text"], b["text"]
        await S.event("unlock", tue7.replace(minute=40))
        await S.settle()
        assert spoken == ["[calm] " + b["text"]], spoken
        await S.event("unlock", tue7.replace(minute=50))
        await S.event("turn", tue7.replace(minute=55))
        await S.settle()
        assert len(spoken) == 1, spoken  # once a day
        assert state()["unlocks"] == {"2026-10-27": "07:40"}
        reset()
        # nobody there: held with a notification, said at the next session
        wed = datetime(2026, 10, 28, 7, 45)
        who["here"] = False
        await S.event("first_unlock", wed)
        await S.settle()
        assert spoken == [] and len(notes) == 1 and notes[0].startswith("Good morning."), notes
        assert [h["what"] for h in state()["held"]] == ["briefing"]
        who["here"] = True
        await S.session_ready()
        await S.settle()
        assert len(spoken) == 1 and spoken[0].startswith("[calm] Good morning.") and state()["held"] == []
        reset()
        # the first turn of the day gives it when there was no unlock event
        thu = datetime(2026, 10, 29, 8, 10)
        await S.event("turn", thu)
        await S.settle()
        assert len(spoken) == 1 and spoken[0].startswith("[calm] Good morning."), spoken
        await S.event("turn", thu.replace(hour=15))
        await S.event("turn", datetime(2026, 10, 30, 15, 0))  # the afternoon: too late for a morning briefing
        await S.settle()
        assert len(spoken) == 1
        reset()
        # "give me my briefing" now, and "turn off the morning briefing"
        assert M.parse_quick("give me my briefing") == ("routine", "briefing")
        assert "Today: sunny, 20 to 28 degrees." in M.run("routine", "briefing")
        assert M.parse_quick("turn off the morning briefing") == ("routine", "off morning briefing")
        assert M.run("routine", "off morning briefing") == "The morning briefing is off."
        await S.event("first_unlock", datetime(2026, 10, 31, 7, 30))
        await S.settle()
        assert spoken == [] and notes == []
        M.run("routine", "on morning briefing")
        assert S.prep_time() == (7, 10), S.prep_time()  # learned: 30 minutes before the usual first unlock (7:40)
        # the digest: only when something is new, never spoken in a meeting
        sat9 = datetime(2026, 10, 31, 9, 0)
        await S.tick(sat9 - timedelta(minutes=1), sat9)
        await S.settle()
        assert spoken == ["[calm] New mail from Ana and Bob. Next: Standup, 9 AM, in 30 minutes."], spoken
        await S.tick(sat9.replace(hour=12, minute=29), sat9.replace(hour=12, minute=30))
        await S.settle()
        assert len(spoken) == 1 and notes == []  # nothing new: silent
        env.sources["mail"] = lambda: "3 unread. Lunch? from Cy; Hello from Ana; Invoice from Bob."
        who["busy"] = True
        await S.tick(sat9.replace(hour=15, minute=59), sat9.replace(hour=16))
        await S.settle()
        assert len(spoken) == 1 and notes == ["New mail from Cy: Lunch?."], (spoken, notes)
        env.sources["mail"] = lambda: "4 unread. Re: from Di; Lunch? from Cy; Hello from Ana."
        who["busy"] = None  # can't tell: the digest notifies rather than speak
        await S.tick(sat9.replace(hour=18, minute=59), sat9.replace(hour=19))
        await S.settle()
        assert len(spoken) == 1 and notes[-1] == "New mail from Di: Re:.", notes
        who["busy"] = False
        assert M.run("routine", "times 8, 1 and 6") == "The digest is now every day at 8 AM, 1 PM and 6 PM."
        reset()
        # Wi-Fi and the internet: arriving home and the connection coming back
        M.run("routine", "new when I get home tell me tomorrow's first meeting")
        who["net"], who["online"] = None, False
        await S.poll(sat9.replace(hour=17))
        who["net"], who["online"] = "HomeNet", True
        await S.poll(sat9.replace(hour=17, minute=2))
        await S.settle()
        assert spoken == ["[calm] 2 things tomorrow: Review at 9 AM; Gym at 6 PM."], spoken
        await S.poll(sat9.replace(hour=17, minute=4))  # still home: no second arrival
        await S.settle()
        assert len(spoken) == 1
        assert M.run("routine", "wifi home") == "Got it: HomeNet is home."
        M.run("routine", "new when the internet comes back say back online")
        who["online"] = False
        await S.poll(sat9.replace(hour=17, minute=6))
        who["online"] = True
        await S.poll(sat9.replace(hour=17, minute=8))
        await S.settle()
        assert spoken[1:] == ["[calm] Back online."], spoken
        # a meeting starting
        M.run("routine", "new when a meeting starts say good luck")
        env.events = lambda now: [{"title": "Call", "start": sat9.replace(hour=20), "end": sat9.replace(hour=21), "allDay": False}]
        await S.tick(sat9.replace(hour=19, minute=59), sat9.replace(hour=20))
        await S.settle()
        assert spoken[-1] == "[calm] Good luck.", spoken
        # a broken file never stops the scheduler
        (_dir() / "routines.json").write_text("{not json")
        assert [r["name"] for r in load()] == ["morning briefing", "digest"]
        print("check ok")

    asyncio.run(check())
