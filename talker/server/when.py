"""Spoken times -> datetimes, the same everywhere (reminders, alarms, the calendar).
parse("at 5") -> today 17:00 if the morning is over, else 05:00 ... never in the past for a bare time.
Durations: duration("10 minutes") -> seconds."""
import re
from datetime import datetime, timedelta

_NUM = {"a": 1, "an": 1, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9,
        "ten": 10, "eleven": 11, "twelve": 12, "fifteen": 15, "twenty": 20, "thirty": 30, "forty": 40, "forty five": 45,
        "half an": 0.5, "half a": 0.5, "a couple of": 2, "couple of": 2, "a few": 3}
_UNIT = {"second": 1, "sec": 1, "minute": 60, "min": 60, "hour": 3600, "hr": 3600, "day": 86400}
_DUR = re.compile(r"(\d+(?:\.\d+)?|" + "|".join(sorted(_NUM, key=len, reverse=True)) + r")\s*(seconds?|secs?|minutes?|mins?|hours?|hrs?|days?)", re.I)
_WEEK = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]
_PART = {"morning": 9, "noon": 12, "midday": 12, "afternoon": 15, "evening": 18, "tonight": 20, "night": 20}


def duration(text):
    """'10 minutes', 'an hour and a half', '1 hour 30 minutes', '90 seconds' -> seconds, or None."""
    t = (text or "").lower().replace("-", " ")
    total, found = 0.0, False
    for n, u in _DUR.findall(t):
        total += (float(n) if n[0].isdigit() else _NUM[n]) * _UNIT[u.rstrip("s") if u.rstrip("s") in _UNIT else u[:3]]
        found = True
    if found and "and a half" in t:
        last = _DUR.findall(t)[-1][1]
        total += _UNIT[last.rstrip("s") if last.rstrip("s") in _UNIT else last[:3]] / 2
    return int(total) if found and total > 0 else None


def _clock(t):
    """'5', '5 pm', '5:30', '17:30', '5.30 pm' -> (hour, minute, has_ampm) or None."""
    m = re.search(r"\b(\d{1,2})(?:[:.](\d{2}))?\s*(a\.?m\.?|p\.?m\.?|o'?clock)?(?!\s*(?:minutes?|mins?|hours?|seconds?|days?))\b", t)
    if not m:
        return None
    h, mi, ap = int(m.group(1)), int(m.group(2) or 0), (m.group(3) or "").replace(".", "").lower()
    if h > 23 or mi > 59:
        return None
    if ap == "pm" and h < 12:
        h += 12
    if ap == "am" and h == 12:
        h = 0
    return h, mi, ap in ("am", "pm") or h > 12 or h == 0


def parse(text, now=None):
    """A spoken time ('at 5', 'in 10 minutes', 'tomorrow at 9 am', 'friday afternoon', 'tonight') -> datetime or None."""
    now = now or datetime.now()
    t = (text or "").lower().strip()
    if re.search(r"\bin\b", t) and (s := duration(t)):
        return now + timedelta(seconds=s)
    day = now.date()
    if "day after tomorrow" in t:
        day += timedelta(days=2)
    elif "tomorrow" in t:
        day += timedelta(days=1)
    else:
        for i, w in enumerate(_WEEK):
            if re.search(rf"\b{w}\b", t):
                ahead = (i - now.weekday()) % 7 or (7 if "next" in t else 0)
                day += timedelta(days=ahead)
                break
    explicit_day = day != now.date() or any(w in t for w in ("today", "tonight"))
    c = _clock(t.replace("noon", "12 pm").replace("midnight", "12 am"))
    part = next((h for p, h in _PART.items() if re.search(rf"\b{p}\b", t)), None)
    if c:
        h, mi, sure = c
        if not sure and part is not None and part >= 12 and h < 12:
            h += 12  # "at 5 this evening"
        at = datetime.combine(day, datetime.min.time()).replace(hour=h, minute=mi)
        if explicit_day:
            return at
        # A bare time is the next one to come: "at 5" said at 2 pm is 5 pm, "at 1" then is 1 am tonight.
        tries = [at + timedelta(hours=k) for k in ((0, 12, 24, 36) if not sure else (0, 24))]
        return next(x for x in tries if x > now)
    if part is not None:
        at = datetime.combine(day, datetime.min.time()).replace(hour=part)
        return at if at > now or explicit_day else at + timedelta(days=1)
    if day != now.date():
        return datetime.combine(day, datetime.min.time()).replace(hour=9)  # "tomorrow": the morning
    return None


def say(at, now=None):
    """'5:30 PM', 'tomorrow at 9 AM', 'Friday at 3 PM'."""
    now = now or datetime.now()
    clock = at.strftime("%I:%M %p").lstrip("0").replace(":00 ", " ")
    if at.date() == now.date():
        return clock
    if at.date() == (now + timedelta(days=1)).date():
        return f"tomorrow at {clock}"
    if (at.date() - now.date()).days < 7:
        return f"{at:%A} at {clock}"
    return f"{at:%B} {at.day} at {clock}"


if __name__ == "__main__":  # self-check
    now = datetime(2026, 10, 25, 14, 0)  # a Sunday, 2 pm
    cases = {"at 5": datetime(2026, 10, 25, 17, 0), "at 5 pm": datetime(2026, 10, 25, 17, 0), "at 9 am": datetime(2026, 10, 26, 9, 0),
             "at 17:30": datetime(2026, 10, 25, 17, 30), "in 10 minutes": datetime(2026, 10, 25, 14, 10),
             "in an hour": datetime(2026, 10, 25, 15, 0), "in half an hour": datetime(2026, 10, 25, 14, 30),
             "tomorrow at 9": datetime(2026, 10, 26, 9, 0), "tomorrow": datetime(2026, 10, 26, 9, 0),
             "friday afternoon": datetime(2026, 10, 30, 15, 0), "tonight": datetime(2026, 10, 25, 20, 0),
             "at 5 this evening": datetime(2026, 10, 25, 17, 0), "at noon": datetime(2026, 10, 26, 12, 0),
             "monday at 10 am": datetime(2026, 10, 26, 10, 0), "at 1": datetime(2026, 10, 26, 1, 0)}
    for t, want in cases.items():
        assert parse(t, now) == want, (t, parse(t, now), want)
    assert parse("buy milk", now) is None
    assert duration("10 minutes") == 600 and duration("1 hour 30 minutes") == 5400 and duration("an hour and a half") == 5400
    assert duration("90 seconds") == 90 and duration("five minutes") == 300 and duration("milk") is None
    assert say(datetime(2026, 10, 25, 17, 30), now) == "5:30 PM" and say(datetime(2026, 10, 26, 9, 0), now) == "tomorrow at 9 AM"
    print("check ok")
