"""Helpers that need no Claude (0.8.2): weather (Open-Meteo, free, no key), news (RSS), maths and conversions
(a real calculator, never the language model), timers and alarms. Every function returns one short sentence to
speak. Registered as tools in tools.py."""
import ast
import json
import math
import operator
import re
import subprocess
import threading
import time
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime

import place
import when

UA = {"User-Agent": "Ultron/0.8 (personal voice assistant)"}
_cache = {}  # url -> (time, data): repeated questions are instant


def _get(url, ttl=600, timeout=6):
    hit = _cache.get(url)
    if hit and time.time() - hit[0] < ttl:
        return hit[1]
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=timeout) as r:
        data = r.read()
    _cache[url] = (time.time(), data)
    return data


# ---------- weather ----------
WMO = {0: "clear", 1: "mostly clear", 2: "partly cloudy", 3: "cloudy", 45: "foggy", 48: "foggy", 51: "light drizzle",
       53: "drizzle", 55: "heavy drizzle", 56: "freezing drizzle", 57: "freezing drizzle", 61: "light rain", 63: "rain",
       65: "heavy rain", 66: "freezing rain", 67: "freezing rain", 71: "light snow", 73: "snow", 75: "heavy snow",
       77: "snow grains", 80: "light showers", 81: "showers", 82: "heavy showers", 85: "snow showers", 86: "snow showers",
       95: "thunderstorms", 96: "thunderstorms with hail", 99: "thunderstorms with hail"}


def _where(city):
    """(lat, lon, name) for a named city (Open-Meteo geocoding), else the user's own location."""
    if city:
        d = json.loads(_get("https://geocoding-api.open-meteo.com/v1/search?count=1&name=" + urllib.parse.quote(city), ttl=86400))
        r = (d.get("results") or [None])[0]
        if not r:
            raise LookupError(f"I can't find a place called {city}.")
        return r["latitude"], r["longitude"], r["name"]
    p = place.get()
    if not isinstance(p.get("lat"), (int, float)):
        raise LookupError("I don't know where you are yet. Allow Location for Ultron in System Settings.")
    return p["lat"], p["lon"], p.get("city") or "here"


def weather(value):
    """value: 'now' | 'today' | 'tomorrow' | 'week', optionally '|<city>'."""
    when_, _, city = (value or "today").partition("|")
    try:
        lat, lon, name = _where(city.strip())
        q = urllib.parse.urlencode({"latitude": lat, "longitude": lon, "timezone": "auto", "forecast_days": 7,
                                    "current": "temperature_2m,apparent_temperature,weather_code,precipitation",
                                    "daily": "weather_code,temperature_2m_max,temperature_2m_min,precipitation_probability_max"})
        d = json.loads(_get("https://api.open-meteo.com/v1/forecast?" + q))
    except LookupError as e:
        return str(e)
    except (OSError, ValueError):
        return "I can't reach the weather service right now."
    here = "" if not city else f" in {name}"
    day = d["daily"]
    if when_ == "now":
        c = d["current"]
        feel = f", feels like {round(c['apparent_temperature'])}" if abs(c["apparent_temperature"] - c["temperature_2m"]) >= 3 else ""
        return f"{round(c['temperature_2m'])} degrees{here} and {WMO.get(c['weather_code'], 'unsettled')}{feel}."
    if when_ == "week":
        lo, hi = round(min(day["temperature_2m_min"])), round(max(day["temperature_2m_max"]))
        wet = [datetime.fromisoformat(t).strftime("%A") for t, p in zip(day["time"], day["precipitation_probability_max"]) if (p or 0) >= 60]
        rain = f" Rain likely on {', '.join(wet[:3])}." if wet else " No real rain expected."
        return f"This week{here}: {lo} to {hi} degrees.{rain}"
    i = 1 if when_ == "tomorrow" else 0
    label = "Tomorrow" if i else "Today"
    rain = day["precipitation_probability_max"][i] or 0
    r = f", {rain}% chance of rain" if rain >= 20 else ""
    return (f"{label}{here}: {WMO.get(day['weather_code'][i], 'unsettled')}, {round(day['temperature_2m_min'][i])} to "
            f"{round(day['temperature_2m_max'][i])} degrees{r}.")


# ---------- news ----------
FEEDS = {"": "https://feeds.bbci.co.uk/news/rss.xml", "world": "https://feeds.bbci.co.uk/news/world/rss.xml",
         "tech": "https://feeds.bbci.co.uk/news/technology/rss.xml", "technology": "https://feeds.bbci.co.uk/news/technology/rss.xml",
         "business": "https://feeds.bbci.co.uk/news/business/rss.xml", "science": "https://feeds.bbci.co.uk/news/science_and_environment/rss.xml",
         "sport": "https://feeds.bbci.co.uk/sport/rss.xml", "sports": "https://feeds.bbci.co.uk/sport/rss.xml"}


def news(value):
    """value: '' for the top headlines, or a topic ('tech', 'Apple', 'the election')."""
    topic = re.sub(r"^(the|about|on)\s+", "", (value or "").strip().lower())
    url = FEEDS.get(topic) or "https://news.google.com/rss/search?hl=en&q=" + urllib.parse.quote(topic)
    try:
        items = ET.fromstring(_get(url, ttl=900)).findall("./channel/item")
    except (OSError, ET.ParseError):
        return "I can't reach the news right now."
    titles = []
    for it in items:
        t = re.sub(r"\s+-\s+[^-]{2,40}$", "", (it.findtext("title") or "").strip())  # Google News adds " - Source"
        if t and t not in titles:
            titles.append(t)
        if len(titles) == 3:
            break
    if not titles:
        return f"No news about {topic} right now." if topic else "No headlines right now."
    head = f"On {value.strip()}: " if topic and topic not in FEEDS else "Top stories: "
    return head + " ... ".join(t.rstrip(".") + "." for t in titles)


# ---------- maths and conversions ----------
_OPS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv,
        ast.Pow: operator.pow, ast.Mod: operator.mod, ast.USub: operator.neg, ast.UAdd: operator.pos, ast.FloorDiv: operator.floordiv}
_FN = {"sqrt": math.sqrt, "sin": lambda x: math.sin(math.radians(x)), "cos": lambda x: math.cos(math.radians(x)),
       "tan": lambda x: math.tan(math.radians(x)), "log": math.log10, "ln": math.log, "abs": abs, "round": round}
_WORDS = [(r"\bdivided by\b|\bover\b", "/"), (r"\btimes\b|\bmultiplied by\b|\bx\b", "*"), (r"\bplus\b|\band\b", "+"),
          (r"\bminus\b|\bless\b", "-"), (r"\bto the power of\b|\braised to\b", "**"), (r"\bsquared\b", "**2"), (r"\bcubed\b", "**3"),
          (r"\bsquare root of\b", "sqrt "), (r"\bmod(ulo)?\b", "%"), (r"\bpi\b", str(math.pi))]


def _eval(node):
    if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
        return node.value
    if isinstance(node, ast.BinOp) and type(node.op) in _OPS:
        a, b = _eval(node.left), _eval(node.right)
        if isinstance(node.op, ast.Pow) and abs(b) > 100:
            raise ValueError("too big")
        return _OPS[type(node.op)](a, b)
    if isinstance(node, ast.UnaryOp) and type(node.op) in _OPS:
        return _OPS[type(node.op)](_eval(node.operand))
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in _FN and len(node.args) == 1:
        return _FN[node.func.id](_eval(node.args[0]))
    raise ValueError("not maths")


def _num(x):
    if isinstance(x, float) and (abs(x) >= 1e15 or x != x):
        return f"{x:.4g}"
    x = round(x, 6) if isinstance(x, float) else x
    s = f"{x:,.6f}".rstrip("0").rstrip(".") if isinstance(x, float) else f"{x:,}"
    return s


def calc_value(text):
    """The spoken expression's value, or None if it isn't plain maths."""
    t = (text or "").lower().strip().rstrip("?.!").replace(",", "")
    t = re.sub(r"^(what'?s|what is|calculate|compute|how much is|work out)\s+", "", t)
    m = re.fullmatch(r"(\d+(?:\.\d+)?)\s*(?:%|percent) of (\d+(?:\.\d+)?)", t)
    if m:
        return float(m.group(1)) * float(m.group(2)) / 100
    for rx, rep in _WORDS:
        t = re.sub(rx, f" {rep} ", t)
    t = re.sub(r"sqrt\s+(\d+(?:\.\d+)?)", r"sqrt(\1)", t)
    if not re.search(r"\d", t) or not re.fullmatch(r"[\d\s.+\-*/%()a-z]*", t) or re.search(r"[a-z]{2,}", re.sub(r"\b(sqrt|sin|cos|tan|log|ln|abs|round)\b", "", t)):
        return None
    if not re.search(r"[+\-*/%]|sqrt|sin|cos|tan|log|ln", t):
        return None  # a bare number is not a sum
    try:
        return _eval(ast.parse(t.replace("^", "**").strip(), mode="eval").body)
    except (SyntaxError, ValueError, ZeroDivisionError, OverflowError, TypeError):
        return None


def calc(value):
    v = calc_value(value)
    return "That isn't something I can calculate." if v is None else f"{_num(v)}."


# unit -> (dimension, factor to the base unit); temperature is special
_U = {}
for names, dim, f in [
        (("m", "meter", "meters", "metre", "metres"), "len", 1), (("km", "kilometer", "kilometers", "kilometre", "kilometres"), "len", 1000),
        (("cm", "centimeter", "centimeters", "centimetre", "centimetres"), "len", .01), (("mm", "millimeter", "millimeters"), "len", .001),
        (("mile", "miles", "mi"), "len", 1609.344), (("foot", "feet", "ft"), "len", .3048), (("inch", "inches", "in"), "len", .0254),
        (("yard", "yards", "yd"), "len", .9144),
        (("kg", "kilo", "kilos", "kilogram", "kilograms"), "mass", 1), (("g", "gram", "grams"), "mass", .001),
        (("lb", "lbs", "pound", "pounds"), "mass", .45359237), (("oz", "ounce", "ounces"), "mass", .028349523125),
        (("stone", "stones"), "mass", 6.35029318), (("ton", "tons", "tonne", "tonnes"), "mass", 1000),
        (("l", "liter", "liters", "litre", "litres"), "vol", 1), (("ml", "milliliter", "milliliters", "millilitre", "millilitres"), "vol", .001),
        (("gallon", "gallons"), "vol", 3.785411784), (("cup", "cups"), "vol", .2365882365), (("pint", "pints"), "vol", .473176473),
        (("kmh", "kph", "km/h", "kilometers per hour", "kilometres per hour"), "speed", 1 / 3.6), (("mph", "miles per hour"), "speed", .44704),
        (("mps", "m/s", "meters per second"), "speed", 1),
        (("second", "seconds", "sec", "secs"), "time", 1), (("minute", "minutes", "min", "mins"), "time", 60),
        (("hour", "hours", "hr", "hrs"), "time", 3600), (("day", "days"), "time", 86400), (("week", "weeks"), "time", 604800),
        (("kb", "kilobyte", "kilobytes"), "data", 1e3), (("mb", "megabyte", "megabytes"), "data", 1e6),
        (("gb", "gigabyte", "gigabytes"), "data", 1e9), (("tb", "terabyte", "terabytes"), "data", 1e12)]:
    for n in names:
        _U[n] = (dim, f)
_TEMP = {"c": "C", "celsius": "C", "centigrade": "C", "degrees celsius": "C", "f": "F", "fahrenheit": "F", "degrees fahrenheit": "F",
         "k": "K", "kelvin": "K"}
_CONV = re.compile(r"^(?:convert |what'?s |what is |how much is )?(-?\d+(?:\.\d+)?)\s*([a-z/ ]+?)\s+(?:to|in|into|as)\s+([a-z/ ]+?)\??$", re.I)
_HOWMANY = re.compile(r"^how many ([a-z/ ]+?) (?:are )?(?:in|is) (-?\d+(?:\.\d+)?)\s*([a-z/ ]+?)\??$", re.I)


def _temp(x, a, b):
    c = x if a == "C" else (x - 32) * 5 / 9 if a == "F" else x - 273.15
    return c if b == "C" else c * 9 / 5 + 32 if b == "F" else c + 273.15


def convert_value(text):
    """(number, from, to, result) for '5 miles to km' / 'how many grams in a pound', else None."""
    t = (text or "").lower().strip().rstrip("?.!").replace(",", "").replace(" a ", " 1 ")
    t = re.sub(r"\bdegrees? (?=celsius|fahrenheit|kelvin)", "", t)
    m = _CONV.match(t)
    if m:
        x, a, b = float(m.group(1)), m.group(2).strip(), m.group(3).strip()
    elif (m := _HOWMANY.match(t)):
        b, x, a = m.group(1).strip(), float(m.group(2)), m.group(3).strip()
    else:
        return None
    if a in _TEMP and b in _TEMP:
        return x, a, b, _temp(x, _TEMP[a], _TEMP[b])
    if a in _U and b in _U and _U[a][0] == _U[b][0]:
        return x, a, b, x * _U[a][1] / _U[b][1]
    return None


def convert(value):
    r = convert_value(value)
    if not r:
        return "I can't convert that."
    x, a, b, y = r
    unit = lambda u: ("degrees " + {"C": "Celsius", "F": "Fahrenheit", "K": "Kelvin"}[_TEMP[u]]) if u in _TEMP else u
    return f"{_num(x)} {unit(a)} is {_num(round(y, 2) if abs(y) >= 1 else round(y, 4))} {unit(b)}."


# ---------- timers and alarms ----------
announce = None  # fn(text): speak in the app (set by bot.py); a sound and a notification always play too
_timers = {}  # id -> (threading.Timer, due epoch, label)
_ids = iter(range(1, 10 ** 6))
# ---- 0.15 notch ----
on_timers = None  # fn(count): Ultron's own timers changed (set by bot.py; the notch shows an amber dot while any run)


def _timers_changed():
    if on_timers:
        on_timers(len(_timers))
# ---- end 0.15 notch ----


def _ring(tid, label):
    _timers.pop(tid, None)
    _timers_changed()
    subprocess.Popen(["afplay", "/System/Library/Sounds/Glass.aiff"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    subprocess.Popen(["osascript", "-e", f'display notification "{label}" with title "Ultron"'],
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    if announce:
        announce(f"[quick] {label}")


def _start(secs, label):
    tid = next(_ids)
    t = threading.Timer(secs, _ring, (tid, label))
    t.daemon = True
    _timers[tid] = (t, time.time() + secs, label)
    t.start()
    _timers_changed()
    return tid


def _left(secs):
    secs = int(secs)
    h, m, s = secs // 3600, secs % 3600 // 60, secs % 60
    parts = [f"{h} hour{'s' * (h != 1)}"] * bool(h) + [f"{m} minute{'s' * (m != 1)}"] * bool(m) + [f"{s} second{'s' * (s != 1)}"] * bool(s and not h)
    return " and ".join(parts) or "no time"


# The Mac's own Clock app: its Shortcuts actions (Start Timer, Create Alarm) can't be called directly, but a shortcut
# the user adds once can. With "Ultron Timer" (input: seconds) or "Ultron Alarm" (input: a time like 07:30) in
# Shortcuts, Clock runs and rings it, and it shows in the menu bar; without them Ultron keeps its own timer.
CLOCK = {"timer": "Ultron Timer", "alarm": "Ultron Alarm"}


def _clock(kind, value):
    """Run the user's Clock shortcut with `value` as input. True when it ran."""
    import tempfile
    name = CLOCK[kind]
    try:
        names = subprocess.run(["shortcuts", "list"], capture_output=True, text=True, timeout=5).stdout.splitlines()
        if name not in names:
            return False
        with tempfile.NamedTemporaryFile("w", suffix=".txt", delete=False) as f:
            f.write(str(value))
        return subprocess.run(["shortcuts", "run", name, "-i", f.name], capture_output=True, timeout=20).returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


def timer(value):
    """value: a duration ('10 minutes'), 'status' or 'cancel'."""
    v = (value or "").strip().lower()
    if v == "cancel":
        if not _timers:
            return "No timer running."
        for t, _, _ in _timers.values():
            t.cancel()
        n = len(_timers)
        _timers.clear()
        _timers_changed()
        return "Timer cancelled." if n == 1 else f"{n} timers cancelled."
    if v == "status":
        if not _timers:
            return "No timer running."
        due = sorted(d for _, d, _ in _timers.values())
        return f"{_left(due[0] - time.time())} left." + (f" {len(due) - 1} more after that." if len(due) > 1 else "")
    secs = when.duration(v)
    if not secs:
        return "How long?"
    if _clock("timer", secs):
        return f"Timer set for {_left(secs)}, in Clock."
    _start(secs, "Timer done.")
    return f"Timer set for {_left(secs)}."


def alarm(value):
    at = when.parse((value or "").strip())
    if not at:
        return "When?"
    if _clock("alarm", at.strftime("%H:%M")):
        return f"Alarm set for {when.say(at)}, in Clock."
    _start((at - datetime.now()).total_seconds(), f"Alarm. It's {when.say(at)}.")
    return f"Alarm set for {when.say(at)}."


if __name__ == "__main__":  # self-check, no network
    for t, want in [("2 plus 2", 4), ("what's 15 percent of 80", 12), ("12 times 7", 84), ("100 divided by 8", 12.5),
                    ("2 to the power of 10", 1024), ("square root of 144", 12), ("(3 + 4) * 2", 14), ("7 squared", 49), ("10 minus 3", 7)]:
        assert calc_value(t) == want, (t, calc_value(t))
    for t in ["what is the capital of france", "what's 5", "how are you", "open safari", "2 cats", "import os"]:
        assert calc_value(t) is None, t
    assert calc("12 times 7") == "84." and calc("1 divided by 3") == "0.333333."
    assert convert("5 miles to km") == "5 miles is 8.05 km." and convert("100 fahrenheit to celsius") == "100 degrees Fahrenheit is 37.78 degrees Celsius."
    assert convert("how many grams in a pound") == "1 pound is 453.59 grams.", convert("how many grams in a pound")
    assert convert_value("5 apples to oranges") is None and convert_value("5 kg to km") is None
    rang = []
    announce = rang.append
    assert timer("status") == "No timer running." and timer("banana") == "How long?"
    import helpers as H  # the timer callbacks run in this module's namespace when imported; use it directly
    H.announce, H._ring.__globals__["subprocess"].Popen = rang.append, lambda *a, **k: None
    clock_runs = []
    H._clock = lambda kind, v: clock_runs.append((kind, v)) or True  # the user has the Clock shortcuts
    assert H.timer("10 minutes") == "Timer set for 10 minutes, in Clock." and clock_runs == [("timer", 600)]
    assert H.alarm("tomorrow at 7 am") == "Alarm set for tomorrow at 7 AM, in Clock." and clock_runs[-1] == ("alarm", "07:00")
    H._clock = lambda kind, v: False  # no Clock shortcuts: Ultron's own timer
    assert H.timer("1 second") == "Timer set for 1 second." and "left" in H.timer("status")
    time.sleep(1.3)
    assert rang == ["[quick] Timer done."], rang
    counts = []
    H.on_timers = counts.append  # 0.15: the notch's dot hears every change
    assert H.timer("10 minutes") == "Timer set for 10 minutes." and H.timer("cancel") == "Timer cancelled."
    assert counts == [1, 0], counts
    H.on_timers = None
    assert _left(5400) == "1 hour and 30 minutes" and _left(90) == "1 minute and 30 seconds"
    # weather and news parsing on sample responses (the real services need the internet)
    import tempfile
    place.FILE = __import__("pathlib").Path(tempfile.mkdtemp()) / "location.json"
    assert weather("today").startswith("I don't know where you are")
    place.save({"city": "Kochi", "country": "India", "lat": 9.93, "lon": 76.26})
    days = ["2026-10-25", "2026-10-26", "2026-10-27", "2026-10-28", "2026-10-29", "2026-10-30", "2026-10-31"]
    fake = {"current": {"temperature_2m": 29.4, "apparent_temperature": 34.0, "weather_code": 2, "precipitation": 0},
            "daily": {"time": days, "weather_code": [61, 3, 0, 0, 80, 95, 1], "temperature_2m_max": [31, 30, 32, 33, 31, 29, 30],
                      "temperature_2m_min": [24, 24, 25, 25, 24, 23, 24], "precipitation_probability_max": [70, 10, 0, 5, 65, 90, 15]}}
    rss = b"<rss><channel><item><title>Big story - BBC</title></item><item><title>Second story</title></item><item><title>Third</title></item><item><title>Fourth</title></item></channel></rss>"
    _get = lambda url, ttl=600, timeout=6: json.dumps(fake).encode() if "open-meteo" in url and "geocoding" not in url else \
        json.dumps({"results": [{"latitude": 51.5, "longitude": -0.12, "name": "London"}]}).encode() if "geocoding" in url else rss
    assert weather("now") == "29 degrees and partly cloudy, feels like 34.", weather("now")
    assert weather("today") == "Today: light rain, 24 to 31 degrees, 70% chance of rain.", weather("today")
    assert weather("tomorrow") == "Tomorrow: cloudy, 24 to 30 degrees.", weather("tomorrow")
    assert weather("week") == "This week: 23 to 33 degrees. Rain likely on Sunday, Thursday, Friday.", weather("week")
    assert weather("today|London").startswith("Today in London:"), weather("today|London")
    assert news("") == "Top stories: Big story. ... Second story. ... Third.", news("")
    assert news("Apple") == "On Apple: Big story. ... Second story. ... Third.", news("Apple")
    print("check ok")
