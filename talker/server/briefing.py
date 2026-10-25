"""The morning briefing and the mail and calendar digest (0.12). Both are built from the local tools only (calendar,
reminders, mail, weather, news, travel time), each run like a quick command, then cut down to a short spoken
summary. This module only makes the text; when and where it is said is routines.py.
    morning(sources, now) -> 3 to 6 short sentences
    digest(sources, seen, now) -> (text, or None when nothing is new; what was seen, for next time)
    busy(now) -> True (a meeting now, or a Focus on), False, or None when neither can be read
`sources` maps a name to a function that returns the tool's spoken sentence; tool_sources() gives the real ones,
the self-check passes canned ones."""
import json
import re
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from pathlib import Path

import when

FOCUS = Path.home() / "Library" / "DoNotDisturb" / "DB" / "Assertions.json"  # set while a Focus is turned on
FAILED = re.compile(r"^(can'?t|i can'?t|couldn'?t|that failed|my mac helper|i don'?t know where|no route|timed out|"
                    r"nothing like that|how long|when\?)", re.I)


def tool_sources(run=None):
    """The real sources: each runs one registry tool (mac_actions.run) and returns its sentence."""
    if run is None:
        import mac_actions
        run = mac_actions.run
    return {"weather": lambda: run("weather", "today"), "calendar": lambda: run("calendar", "today"),
            "reminders": lambda: run("reminders", ""), "mail": lambda: run("mail", "unread"),
            "news": lambda: run("news", ""), "commute": lambda: commute(run), "next": lambda: run("calendar", "next")}


def today_events(now=None):
    """Today's calendar events from the Mac (ultronctl), as dicts with title, start, end, allDay, location."""
    import tools
    now = now or datetime.now()
    day0 = now.replace(hour=0, minute=0, second=0, microsecond=0)
    return tools._events(day0, day0 + timedelta(days=1))


def commute(run, events=None, now=None):
    """Travel time to the next event today that has a place, as one sentence; '' when there is none."""
    now = now or datetime.now()
    evs = events(now) if events else today_events(now)
    e = next((e for e in evs if not e.get("allDay") and e.get("location") and e["start"] > now), None)
    if not e:
        return ""
    eta = run("eta", e["location"])
    if not eta.startswith("About "):
        return ""  # no route, no location permission...: say nothing rather than an error
    return f"For {e['title']} at {when.say(e['start'], now)}, it's {eta[0].lower()}{eta[1:]}"


def _gather(sources, names):
    """Run the named sources at once (mail can take seconds); a failure is just a missing piece."""
    def one(n):
        try:
            return (sources[n]() or "").strip() if n in sources else ""
        except Exception:
            return ""
    with ThreadPoolExecutor(max_workers=len(names)) as ex:
        return dict(zip(names, ex.map(one, names)))


def _ok(s):
    return bool(s) and not FAILED.search(s) and "Allow Ultron" not in s and "isn't built" not in s


def _end(s):
    s = s.strip()
    return s if s[-1:] in ".!?" else s + "."


def _mail(s):
    """'2 unread. Your order shipped from Amazon; Dinner? from Sam Lee.' -> (2, [('Amazon', 'Your order shipped'), ...])."""
    m = re.match(r"(\d+) unread\.\s*(.*)$", s or "", re.S)
    if not m:
        return (0, []) if (s or "").startswith("No unread") else (None, [])
    items = []
    for part in re.split(r";\s+", m.group(2).rstrip(".")):
        if " from " in part:
            subject, sender = part.rsplit(" from ", 1)
            items.append((sender.strip(), subject.strip()))
    return int(m.group(1)), items


def _names(items):
    who = list(dict.fromkeys(s for s, _ in items))
    return who[0] if len(who) == 1 else ", ".join(who[:-1]) + " and " + who[-1]


def _pieces(got):
    """Each tool's sentence, cut to one short spoken sentence, or left out."""
    out = {}
    if _ok(got.get("weather")):
        out["weather"] = _end(got["weather"])
    cal = got.get("calendar", "")
    if _ok(cal):
        out["calendar"] = "Nothing on your calendar today." if cal.startswith("Nothing") else _end(cal)
    if _ok(got.get("commute")):
        out["commute"] = _end(got["commute"])
    rem = got.get("reminders", "")
    if _ok(rem) and not rem.startswith(("Nothing due", "No reminders")):
        out["reminders"] = "Reminders: " + _end(rem[0].lower() + rem[1:])
    n, items = _mail(got.get("mail", ""))
    if n == 0:
        out["mail"] = "No unread mail."
    elif n:
        out["mail"] = f"{n} unread email{'s' * (n != 1)}" + (f", from {_names(items)}." if items else ".")
    news = got.get("news", "")
    if _ok(news) and ":" in news:
        heads = [h.strip().rstrip(".") for h in news.split(":", 1)[1].split(" ... ") if h.strip()][:2]
        if heads:
            out["news"] = "In the news: " + (" and ".join(heads) if len(heads) < 3 else heads[0]) + "."
    return out


ORDER = ["weather", "calendar", "commute", "reminders", "mail", "news"]  # the order they are said in
DROP = ["news", "mail", "reminders", "weather"]  # left out first when there are too many


def morning(sources, now=None):
    """The briefing: a greeting and at most five pieces, so 3 to 6 sentences. Only what the tools really said."""
    now = now or datetime.now()
    got = _gather(sources, [n for n in ORDER if n in sources])
    pieces = _pieces(got)
    if pieces.get("mail") == "No unread mail." and len(pieces) > 5:
        del pieces["mail"]
    for n in DROP:
        if len(pieces) <= 5:
            break
        pieces.pop(n, None)
    hello = "Good morning." if now.hour < 12 else "Good afternoon." if now.hour < 17 else "Good evening."
    if not pieces:
        return hello + " I couldn't reach your calendar, mail or the weather just now."
    if len(pieces) == 1:  # keep it at three sentences or more when there is little to say
        pieces["calm"] = "That's all for now."
    return " ".join([hello] + [pieces[n] for n in ORDER + ["calm"] if n in pieces])


def digest(sources, seen=None, now=None):
    """New mail since the last digest and a meeting coming up soon. (text or None, seen for next time).
    Says nothing when nothing changed, so it never interrupts for old news."""
    now = now or datetime.now()
    seen = dict(seen or {})
    got = _gather(sources, [n for n in ("mail", "next") if n in sources])
    parts = []
    n, items = _mail(got.get("mail", ""))
    if n is not None:
        keys = [f"{s}|{t}" for s, t in items]
        new = [it for it, k in zip(items, keys) if k not in seen.get("mail", [])]
        if new:
            parts.append(f"New mail from {_names(new)}" + (f": {new[0][1]}." if len(new) == 1 else "."))
        elif n > seen.get("count", 0):
            parts.append(f"{n} unread emails now.")
        seen["mail"] = (keys + [k for k in seen.get("mail", []) if k not in keys])[:30]
        seen["count"] = n
    nxt = got.get("next", "")
    if _ok(nxt) and nxt.startswith("Next: ") and ", in " in nxt:  # only meetings within two hours say "in ..."
        key = nxt.split(", in ")[0]
        if key != seen.get("next"):
            parts.append(_end(nxt))
            seen["next"] = key
    seen["at"] = now.strftime("%Y-%m-%dT%H:%M")
    return (" ".join(parts) or None), seen


def in_meeting(now, events=None):
    """True when a timed calendar event is on now; None when the calendar can't be read."""
    try:
        evs = events(now) if events else today_events(now)
    except Exception:
        return None
    return any(not e.get("allDay") and e["start"] <= now < e["end"] for e in evs)


def focus_on(path=None):
    """True while a Focus (Do Not Disturb, Work...) is on, from macOS's own record; None when it can't be read.
    Only Focus turned on by hand or by Shortcuts shows here, not one on a schedule."""
    try:
        d = json.loads(Path(path or FOCUS).read_text())
    except (OSError, ValueError):
        return None
    return any(rec.get("storeAssertionRecords") for rec in d.get("data", []) if isinstance(rec, dict))


def busy(now=None, events=None, focus=None):
    """The user shouldn't be spoken to: a meeting now or a Focus on. None when neither can be read."""
    now = now or datetime.now()
    a, b = in_meeting(now, events), (focus() if focus else focus_on())
    if a or b:
        return True
    return None if a is None and b is None else False


if __name__ == "__main__":  # self-check on canned tool sentences: no Mac, no network
    import tempfile
    now = datetime(2026, 10, 26, 7, 30)  # a Monday morning
    canned = {"weather": "Today: light rain, 24 to 31 degrees, 70% chance of rain.",
              "calendar": "3 things today: Standup at 9 AM; Lunch with Sam at 1 PM; Gym at 6 PM.",
              "reminders": "1 due today, 1 overdue: Pay rent.",
              "mail": "2 unread. Your order shipped from Amazon; Dinner? from Sam Lee.",
              "news": "Top stories: Big story. ... Second story. ... Third.",
              "commute": "For Lunch with Sam at 1 PM, it's about 25 minutes by car to Cafe Lucia."}
    src = {k: (lambda v=v: v) for k, v in canned.items()}
    text = morning(src, now)
    sentences = [s for s in re.split(r"(?<=[.!?])\s+(?=[A-Z0-9])", text) if s]
    assert text.startswith("Good morning. Today: light rain") and "3 things today" in text, text
    assert "2 unread emails, from Amazon and Sam Lee." in text and "Pay rent" in text and "about 25 minutes by car" in text, text
    assert "In the news" not in text, text  # six pieces: the news is left out to keep it to six sentences
    assert 3 <= len(sentences) <= 6, (len(sentences), sentences)
    # failures and empty answers are left out, never read out
    src2 = {"weather": lambda: "I can't reach the weather service right now.", "calendar": lambda: "Nothing else on your calendar today.",
            "reminders": lambda: "Nothing due today. 3 open reminders in all.", "mail": lambda: "No unread mail.",
            "news": lambda: "Top stories: Big story. ... Second story. ... Third.", "commute": lambda: "",
            "boom": lambda: 1 / 0}
    t2 = morning(src2, now)
    assert t2 == "Good morning. Nothing on your calendar today. No unread mail. In the news: Big story and Second story.", t2
    t3 = morning({"calendar": lambda: 1 / 0, "mail": lambda: "Can't read Mail. Allow Ultron to control Mail."}, now)
    assert t3.startswith("Good morning. I couldn't reach"), t3
    assert morning({"weather": lambda: canned["weather"]}, now.replace(hour=15)).startswith("Good afternoon. Today:")
    assert len(re.findall(r"[.!?](?:\s|$)", morning({"weather": lambda: canned["weather"]}, now))) == 3
    # commute: the first event with a place, only when a route was found
    evs = [{"title": "Standup", "start": now + timedelta(hours=1), "end": now + timedelta(hours=2), "allDay": False, "location": ""},
           {"title": "Lunch", "start": now + timedelta(hours=5), "end": now + timedelta(hours=6), "allDay": False, "location": "Cafe Lucia"}]
    run = lambda a, v: "About 25 minutes by car to Cafe Lucia." if (a, v) == ("eta", "Cafe Lucia") else "?"
    assert commute(run, lambda n: evs, now) == "For Lunch at 12:30 PM, it's about 25 minutes by car to Cafe Lucia.", commute(run, lambda n: evs, now)
    assert commute(lambda a, v: "No route to Cafe Lucia.", lambda n: evs, now) == ""
    # digest: speaks only about what is new
    d = {"mail": lambda: "2 unread. Your order shipped from Amazon; Dinner? from Sam Lee.",
         "next": lambda: "Next: Standup, 9 AM, in 30 minutes, Room 2."}
    text, seen = digest(d, {}, now)
    assert text == "New mail from Amazon and Sam Lee. Next: Standup, 9 AM, in 30 minutes, Room 2.", text
    assert digest(d, seen, now)[0] is None  # nothing new: silent
    d["mail"] = lambda: "3 unread. Lunch? from Ana; Your order shipped from Amazon; Dinner? from Sam Lee."
    assert digest(d, seen, now)[0] == "New mail from Ana: Lunch?.", digest(d, seen, now)
    d2 = {"mail": lambda: "No unread mail.", "next": lambda: "Next: Review, tomorrow at 9 AM."}
    assert digest(d2, {}, now)[0] is None  # a meeting tomorrow is not news for a digest
    # busy: a meeting now or a Focus on; unknown when neither can be read
    meet = [{"title": "Call", "start": now - timedelta(minutes=5), "end": now + timedelta(minutes=25), "allDay": False}]
    assert busy(now, lambda n: meet, lambda: None) is True
    assert busy(now, lambda n: [], lambda: False) is False and busy(now, lambda n: [], lambda: None) is False
    assert busy(now, lambda n: 1 / 0, lambda: None) is None and busy(now, lambda n: 1 / 0, lambda: True) is True
    f = Path(tempfile.mkdtemp()) / "Assertions.json"
    assert focus_on(f) is None
    f.write_text(json.dumps({"data": [{"storeAssertionRecords": [{"assertionDetails": {"assertionDetailsModeIdentifier": "work"}}]}]}))
    assert focus_on(f) is True
    f.write_text(json.dumps({"data": [{}]}))
    assert focus_on(f) is False
    print("check ok")
