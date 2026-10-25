"""The privacy log (0.14): "what did you hear today?" and "delete what you heard today".

Everything Ultron heard today is in ~/.ultron/conversations/YYYY-MM-DD.jsonl (memory.py): the turns meant for it
(turnlog.py) and, since 0.14, the words it heard and dropped (room talk, or anything but ⌥ Space in Saver),
marked heard_only by listen.py. Learning never reads the heard_only lines. This module only reads and deletes that
file; deleting asks first every time (tools.approve, never "Always allow": "privacy" is in tools.NEVER_REMEMBER).
Facts already learned from today stay in memory; "forget ..." removes those.
Voice: the registry tool "privacy" (tools.py block "0.14 power"). API: GET and DELETE /api/privacy/today (bot.py)."""
import re
from datetime import date, datetime

import memory

LAST = 3  # lines read out; the API returns a few more
API_LAST = 8


def _day(d=None):
    return d or f"{date.today()}"


def summary(day=None, last=API_LAST):
    """Today's counts and the last few lines, newest last (for the API and the full view)."""
    rows = memory.turns(_day(day), heard=True)
    heard = [r for r in rows if r.get("heard_only")]
    return {"day": _day(day), "total": len(rows), "for_ultron": len(rows) - len(heard), "heard_only": len(heard),
            "last": [{"time": r.get("time", "")[11:16], "text": r.get("user", ""), "heard_only": bool(r.get("heard_only")),
                      **({"reply": r.get("reply", "")} if not r.get("heard_only") else {})} for r in rows[-last:]],
            "file": str(memory.LOGS / f"{_day(day)}.jsonl")}


def _short(text, words=12):
    w = re.sub(r"\s+", " ", text or "").strip().split(" ")
    return " ".join(w[:words])  # cut short, without a marker: it is read aloud


def say_today(day=None):
    s = summary(day, LAST)
    if not s["total"]:
        return "I haven't kept anything from today."
    n = s["total"]
    parts = f"{s['for_ultron']} meant for me" + (f" and {s['heard_only']} I heard and ignored" if s["heard_only"] else "")
    last = "; ".join(f"at {x['time']}, {_short(x['text'])}" + (" (ignored)" if x["heard_only"] else "") for x in s["last"])
    return (f"Today I kept {n} line{'s' * (n != 1)}: {parts}. The last: {last}. "
            "Say delete what you heard today to remove them.")


def delete_today(day=None):
    """Deletes today's log. Asked first by the caller (the voice tool asks through tools.approve; the API needs
    confirm=yes from the page's own button)."""
    d = _day(day)
    learned = memory._read(memory.LEARNED, {}).get(d, 0)
    n = memory.delete_day(d)
    return n, learned


def say_delete(day=None):
    n, learned = delete_today(day)
    if not n:
        return "There was nothing from today to delete."
    tail = " Anything I had already learned from today stays in my memory; ask what I know about you to check." if learned else ""
    return f"Deleted {n} line{'s' * (n != 1)} from today.{tail}"


def run(v):
    return say_delete() if v == "delete" else say_today()


if __name__ == "__main__":  # self-check: a temp state dir, no Mac
    import tempfile
    memory._at(tempfile.mkdtemp())
    today = f"{date.today()}"
    assert say_today() == "I haven't kept anything from today." and say_delete() == "There was nothing from today to delete."
    t = lambda h, m: datetime.combine(date.today(), datetime.min.time()).replace(hour=h, minute=m)
    memory.log_turn("what's the weather", "Sunny, 24.", "ultron", "weather today", at=t(9, 0))
    memory.log_heard("did you feed the cat this morning or not", at=t(9, 5))
    memory.log_turn("Ultron, set a timer for ten minutes please, I have a long call coming up soon", "Timer set.", "ultron", at=t(9, 7))
    s = summary()
    assert (s["total"], s["for_ultron"], s["heard_only"]) == (3, 2, 1), s
    assert s["last"][1] == {"time": "09:05", "text": "did you feed the cat this morning or not", "heard_only": True}
    assert s["last"][0]["reply"] == "Sunny, 24."
    line = say_today()
    assert line.startswith("Today I kept 3 lines: 2 meant for me and 1 I heard and ignored. The last: at 09:00, what's the weather;"), line
    assert "feed the cat this morning or not (ignored)" in line and "ten minutes please, I have a long. Say" in line, line
    memory._write(memory.LEARNED, {today: 2})
    assert say_delete() == ("Deleted 3 lines from today. Anything I had already learned from today stays in my memory; "
                            "ask what I know about you to check.")
    assert summary()["total"] == 0 and memory._read(memory.LEARNED, {})[today] == 0
    print("check ok")
