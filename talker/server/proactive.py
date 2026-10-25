"""Small proactive help (0.18): a short line only when it matters, each at most once per condition per day.

    Battery low      under 20% on battery (again under 10%), naming the app using the most processor
                     ("Battery at 18%. Google Chrome is using the most power.")    checked every 5 minutes
    Disk nearly full under 10 GB or 5% free on /, with what could be cleared (Downloads, caches, the Trash)
                                                                                  checked every hour
    Leave now        a timed event today with a place: said once now >= start - travel time - 5 minutes
                     (travel time from ultronctl eta, as the eta tool uses)        today's events read every hour,
                     travel time every 10 minutes, and only while such an event starts within 2 hours
    Backup old       the latest Time Machine backup is over 7 days old            checked once a day; nothing at
                     all when Time Machine isn't set up

Laptop rules: one asyncio loop that sleeps until the next check is due; every check is one short command (pmset,
df, tmutil, ultronctl), and the slower ones (du, eta) run only when the condition already holds. Nothing is held
for later: while the user is in a call or a Focus (quiet(), and the routines' busy check) a line waits for the next
check, and is dropped once the condition has passed. Lines go out through the routines' delivery (spoken in a
connected session, else a macOS notification). "Proactive help off/on" by voice; the setting and what was said
today are kept in ~/.ultron/proactive.json."""
import asyncio
import json
import os
import re
import subprocess
from datetime import datetime, timedelta
from pathlib import Path

try:
    from loguru import logger
except ImportError:  # the phrase checks (test_tools.py) run with plain python3
    import logging
    logger = logging.getLogger("proactive")

BATTERY_LOW, BATTERY_VERY_LOW = 20, 10
DISK_GB, DISK_SHARE = 10, 0.05
BACKUP_DAYS = 7
LEAVE_WINDOW = timedelta(hours=2)
LEAVE_SPARE = timedelta(minutes=5)
EVERY = {"battery": timedelta(minutes=5), "disk": timedelta(hours=1), "backup": timedelta(hours=24),
         "events": timedelta(hours=1), "leave": timedelta(minutes=10)}
HOME = str(Path.home())
CLEARABLE = [("Downloads", f"{HOME}/Downloads"), ("caches", f"{HOME}/Library/Caches"), ("the Trash", f"{HOME}/.Trash")]


def quiet():
    """True while the user shouldn't be interrupted (in a call). 0.14 replaces this with its call detection:
    proactive.quiet = <fn>. Looked up at each check, so replacing it later works."""
    return False


def sh(*cmd, timeout=10):
    """A fixed argument list, never a shell. (ok, stdout)."""
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        return p.returncode == 0, (p.stdout or p.stderr).strip()
    except (subprocess.TimeoutExpired, OSError):
        return False, ""


# ---------- the checks: each returns (condition key, line) or None ----------
def battery(run=sh):
    ok, out = run("pmset", "-g", "batt")
    m = re.search(r"(\d+)%;\s*([\w ]+?);", out) if ok else None
    if not m or "Battery Power" not in out or m.group(2).strip() != "discharging":
        return None
    pct = int(m.group(1))
    if pct >= BATTERY_LOW:
        return None
    key = "battery very low" if pct < BATTERY_VERY_LOW else "battery low"
    app = top_app(run)
    return key, f"Battery at {pct}%." + (f" {app} is using the most power." if app else "")


def app_name(comm):
    """The app a process belongs to: 'Google Chrome' for any path inside Google Chrome.app, else the file name."""
    m = re.search(r"/([^/]+)\.app/", comm + "/")
    return m.group(1) if m else os.path.basename(comm)


NOT_APPS = {"kernel_task", "WindowServer", "ps", "top", "launchd", "mds", "mds_stores", "mdworker_shared", "python3",
            "Python", "llama-server"}  # the system's own work, and Ultron's (it can't name itself as the culprit)


def top_app(run=sh, least=10.0):
    """The app using the most processor right now, its helpers added together (Chrome's renderers count as
    Chrome). '' when nothing uses much. One `ps` call: processor share is the cheap stand-in for energy."""
    ok, out = run("ps", "-Ao", "%cpu=,comm=")
    use = {}
    for line in out.splitlines() if ok else []:
        m = re.match(r"\s*([\d.]+)\s+(.+)$", line)
        if m:
            name = app_name(m.group(2).strip())
            use[name] = use.get(name, 0.0) + float(m.group(1))
    best = max(((v, k) for k, v in use.items() if k not in NOT_APPS and k != "Ultron"), default=(0.0, ""))
    return best[1] if best[0] >= least else ""


def _gb(kb):
    return f"{kb / 1e6:.0f} GB" if kb >= 1e6 else f"{kb / 1e3:.0f} MB"


def disk(run=sh):
    ok, out = run("df", "-k", "/")
    rows = out.splitlines() if ok else []
    parts = rows[-1].split() if len(rows) >= 2 else []
    try:
        total, free = int(parts[1]), int(parts[3])  # 1K-blocks, Used, Available
    except (IndexError, ValueError):
        return None
    if not (free < DISK_GB * 1e6 or (total and free / total < DISK_SHARE)):
        return None
    sizes = []
    for label, path in CLEARABLE:
        ok, out = run("du", "-sk", path, timeout=20)  # du prints the total even when a folder inside can't be read
        m = re.match(r"(\d+)", out.splitlines()[-1]) if out else None
        if m and int(m.group(1)) >= 1e6:
            sizes.append((int(m.group(1)), label))
    sizes.sort(reverse=True)
    clear = " and ".join(f"{label} has {_gb(kb)}" for kb, label in sizes[:2])
    return "disk", f"Disk nearly full: {_gb(free)} free." + (f" {clear[0].upper() + clear[1:]}." if clear else "")


def backup_age(run=sh, now=None, plist="/Library/Preferences/com.apple.TimeMachine.plist"):
    """Days since the latest Time Machine backup, or None when Time Machine isn't set up or can't be read."""
    now = now or datetime.now()
    ok, out = run("tmutil", "latestbackup")
    m = re.search(r"(\d{4}-\d{2}-\d{2})-(\d{6})", out) if ok else None
    latest = datetime.strptime(m.group(1) + m.group(2), "%Y-%m-%d%H%M%S") if m else None
    if latest is None:  # the backup disk isn't connected: the last date macOS recorded, if it can be read
        try:
            import plistlib
            with open(plist, "rb") as f:
                p = plistlib.load(f)
            dates = [d for dest in p.get("Destinations", []) for d in dest.get("SnapshotDates", []) if isinstance(d, datetime)]
            latest = max(dates).astimezone().replace(tzinfo=None) if dates and max(dates).tzinfo else (max(dates) if dates else None)
        except Exception:  # missing, unreadable or a different layout: unknown
            latest = None
    return None if latest is None else (now - latest).days


def backup(run=sh, now=None):
    days = backup_age(run, now)
    if days is None or days <= BACKUP_DAYS:
        return None
    return "backup", f"Your last Time Machine backup was {days} days ago."


def leave(events, travel, now):
    """(key, line, next check time) for the first event with a place that needs leaving now, else (None, None,
    when to look again: 10 minutes, or the moment to leave if that is sooner)."""
    nxt = now + EVERY["leave"]
    for e in events:
        if e.get("allDay") or not e.get("location") or not (now < e["start"] <= now + LEAVE_WINDOW):
            continue
        secs = travel(e["location"])
        if secs is None:
            continue
        go = e["start"] - timedelta(seconds=secs) - LEAVE_SPARE
        if now >= go:
            mins = max(1, round(secs / 60))
            key = f"leave {e['title']} {e['start']:%H:%M}"
            return key, f"Time to leave for {e['title']} at {e['location']}: about {mins} minutes by car.", nxt
        nxt = min(nxt, go)
    return None, None, nxt


def has_place(events, now):
    return any(not e.get("allDay") and e.get("location") and e["start"] > now for e in events)


# ---------- the Mac (filled in on first use; the self-check fakes these) ----------
def today_events(now):
    import briefing
    return briefing.today_events(now)


def travel_secs(dest):
    """Seconds by car from here to a place (ultronctl eta), or None."""
    import place
    import tools
    p = place.get()
    if not isinstance(p.get("lat"), (int, float)):
        return None
    ok, out = tools.ctl("eta", str(p["lat"]), str(p["lon"]), dest, timeout=30)
    try:
        return int(json.loads(out)["secs"]) if ok else None
    except (ValueError, KeyError, TypeError):
        return None


async def deliver(text, now):
    """Through the routines' delivery: spoken when the user is at the Mac, else a notification. Never held."""
    import routines
    return await routines.SCHED.deliver(text, "proactive", now, hold=False)


def busy(now):
    import briefing
    return briefing.busy(now)


# ---------- state ----------
def _file():
    return Path(os.getenv("ULTRON_STATE_DIR", Path.home() / ".ultron")) / "proactive.json"


def load():
    try:
        s = json.loads(_file().read_text())
        return s if isinstance(s, dict) else {}
    except (OSError, ValueError):
        return {}


def save(s):
    f = _file()
    f.parent.mkdir(parents=True, exist_ok=True)
    tmp = f.with_suffix(".tmp")
    tmp.write_text(json.dumps(s, indent=1))
    tmp.replace(f)


def enabled():
    return load().get("enabled", True)


# ---------- the loop ----------
class Helper:
    def __init__(self, run=sh, clock=datetime.now, events=None, travel=None, send=None, is_busy=None):
        self.run, self.clock = run, clock
        self.events_fn, self.travel = events or today_events, travel or travel_secs
        self.send, self.is_busy = send or deliver, is_busy or busy
        self.due = {}  # check -> next time it runs
        self.events, self.events_day = [], None
        self.task = None

    def start(self):
        if self.task is None:
            self.task = asyncio.create_task(self.loop())

    async def loop(self):
        while True:
            try:
                await self.tick(self.clock())
            except Exception as e:  # a failed check never stops the others
                logger.warning(f"proactive: {e}")
            wait = (min(self.due.values()) - self.clock()).total_seconds() if self.due else 60
            await asyncio.sleep(min(max(wait, 30), 600))

    def _is_due(self, name, now):
        return now >= self.due.get(name, now)

    async def tick(self, now):
        if not enabled():
            self.due = {k: now + timedelta(minutes=10) for k in EVERY}  # off: only look at the setting now and then
            return
        for name, check in (("battery", battery), ("disk", disk), ("backup", lambda run: backup(run, now))):
            if self._is_due(name, now):
                self.due[name] = now + EVERY[name]
                hit = await asyncio.to_thread(check, self.run)
                if hit:
                    await self.say(*hit, now)
        if self._is_due("events", now) or self.events_day != now.date():
            self.due["events"] = now + EVERY["events"]
            try:
                self.events = await asyncio.to_thread(self.events_fn, now)
            except Exception:
                self.events = []
            self.events_day = now.date()
        if not has_place(self.events, now):
            self.due.pop("leave", None)  # no event with a place today: no travel lookups at all
        elif self._is_due("leave", now):
            evs = [e for e in self.events if f"leave {e['title']} {e['start']:%H:%M}" not in self._said(now)]
            key, line, nxt = await asyncio.to_thread(leave, evs, self.travel, now)
            self.due["leave"] = nxt
            if key:
                await self.say(key, line, now)

    def _said(self, now):
        s = load().get("said", {})
        return s.get(str(now.date()), []) if isinstance(s, dict) else []

    async def say(self, key, line, now):
        """Once per condition per day; while the user is in a call or a Focus it waits for the next check."""
        if key in self._said(now):
            return False
        if quiet() or await asyncio.to_thread(self.is_busy, now) is True:
            self.due[key.split()[0]] = min(self.due.get(key.split()[0], now), now + timedelta(minutes=5))
            return False
        s = load()
        day = str(now.date())
        s["said"] = {day: s.get("said", {}).get(day, []) + [key]}  # only today's: yesterday's are dropped
        save(s)
        logger.info(f"proactive: {key}")
        await self.send(line, now)
        return True


HELPER = Helper()


# ---------- voice: "proactive help off|on|status" (the registry tool "proactive") ----------
def command(v):
    s = load()
    if v == "status":
        return "Proactive help is on." if s.get("enabled", True) else "Proactive help is off."
    s["enabled"] = v == "on"
    save(s)
    return ("Proactive help on. I'll speak up about battery, disk space, leaving for events and backups."
            if v == "on" else "Proactive help off.")


if __name__ == "__main__":  # self-check on faked pmset, ps, df, du, tmutil and events: no Mac needed
    import tempfile
    os.environ["ULTRON_STATE_DIR"] = tempfile.mkdtemp()
    BATT = ("Now drawing from 'Battery Power'\n -InternalBattery-0 (id=1234)\t18%; discharging; 2:10 remaining present: true")
    PS = ("  45.0 /Applications/Google Chrome.app/Contents/Frameworks/Google Chrome Framework.framework/Helpers/"
          "Google Chrome Helper (Renderer).app/Contents/MacOS/Google Chrome Helper (Renderer)\n"
          "  20.0 /Applications/Google Chrome.app/Contents/MacOS/Google Chrome\n"
          "  50.0 /System/Library/Frameworks/x/kernel_task\n  30.0 /Applications/Slack.app/Contents/MacOS/Slack\n"
          "   3.0 /usr/sbin/ps")
    DF = "Filesystem 1024-blocks Used Available Capacity iused ifree %iused Mounted on\n/dev/disk3s1s1 494384795 480000000 6000000 99% 1 2 0% /"
    DU = {f"{HOME}/Downloads": "12500000\t/Users/x/Downloads", f"{HOME}/Library/Caches": "3200000\t/Users/x/Library/Caches",
          f"{HOME}/.Trash": "du: /Users/x/.Trash: Operation not permitted\n400\t/Users/x/.Trash"}
    sys = {"pmset": BATT, "ps": PS, "df": DF, "tmutil": "/Volumes/Backup/Backups.backupdb/Mac/2026-10-14-093000"}
    ran = []

    def fake(*cmd, timeout=10):
        ran.append(cmd[0])
        if cmd[0] == "du":
            return True, DU[cmd[2]]
        return (cmd[0] in sys), sys.get(cmd[0], "")

    assert battery(fake) == ("battery low", "Battery at 18%. Google Chrome is using the most power."), battery(fake)
    assert app_name("/Applications/Slack.app/Contents/MacOS/Slack") == "Slack" and app_name("/usr/sbin/ps") == "ps"
    sys["pmset"] = BATT.replace("18%", "7%")
    assert battery(fake)[0] == "battery very low"
    sys["pmset"] = BATT.replace("'Battery Power'", "'AC Power'").replace("discharging", "charging")
    assert battery(fake) is None  # plugged in: nothing
    sys["pmset"] = BATT.replace("18%", "45%")
    assert battery(fake) is None
    sys["ps"] = "  2.0 /Applications/Notes.app/Contents/MacOS/Notes"
    sys["pmset"] = BATT
    assert battery(fake) == ("battery low", "Battery at 18%.")  # nothing busy: no app is blamed
    sys["ps"] = PS

    assert disk(fake) == ("disk", "Disk nearly full: 6 GB free. Downloads has 12 GB and caches has 3 GB."), disk(fake)
    sys["df"] = DF.replace(" 6000000 ", " 90000000 ")
    ran.clear()
    assert disk(fake) is None and "du" not in ran  # plenty free: du never runs
    sys["df"] = DF

    now = datetime(2026, 10, 25, 9, 0)
    assert backup(fake, now) == ("backup", "Your last Time Machine backup was 10 days ago.")
    sys["tmutil"] = "/Volumes/.timemachine/ABC/2026-10-23-120000.backup/2026-10-23-120000.backup"
    assert backup(fake, now) is None  # two days: fine
    sys.pop("tmutil")
    assert backup_age(fake, now, plist="/nonexistent") is None and backup(fake, now) is None  # not set up: silent

    evs = [{"title": "Lunch with Sam", "start": now + timedelta(minutes=50), "end": now + timedelta(hours=2), "allDay": False,
            "location": "Cafe Lucia"},
           {"title": "Standup", "start": now + timedelta(minutes=20), "end": now + timedelta(minutes=35), "allDay": False, "location": ""}]
    asked = []
    trav = lambda dest: asked.append(dest) or 25 * 60
    k, line, nxt = leave(evs, trav, now)
    assert k is None and nxt == now + timedelta(minutes=10), (k, nxt)  # leave at 9:20: travel looked up again in 10 minutes
    assert leave(evs, trav, now + timedelta(minutes=12))[2] == now + timedelta(minutes=20)  # then exactly at the moment to leave
    k, line, _ = leave(evs, trav, now + timedelta(minutes=20))
    assert k == "leave Lunch with Sam 09:50" and line == "Time to leave for Lunch with Sam at Cafe Lucia: about 25 minutes by car.", line
    assert asked == ["Cafe Lucia"] * 3  # the event without a place is never looked up

    # the loop: once per condition per day, held while busy or quiet, off by voice
    said, state = [], {"busy": False, "t": now}

    async def send(line, when):
        said.append(line)

    async def main():
        global quiet
        h = Helper(run=fake, clock=lambda: state["t"], events=lambda n: evs, travel=lambda d: 25 * 60, send=send,
                   is_busy=lambda n: state["busy"])
        await h.tick(now)
        assert said == ["Battery at 18%. Google Chrome is using the most power.",
                        "Disk nearly full: 6 GB free. Downloads has 12 GB and caches has 3 GB."], said
        assert h.due["leave"] == now + timedelta(minutes=10) and h.due["battery"] == now + timedelta(minutes=5)
        ran.clear()
        await h.tick(now + timedelta(minutes=1))
        assert ran == [], ran  # nothing due a minute later: no commands at all
        await h.tick(now + timedelta(minutes=5))
        assert len(said) == 2 and "pmset" in ran  # checked again, but already said today
        state["busy"] = True
        await h.tick(now + timedelta(minutes=20))
        assert len(said) == 2 and h.due["leave"] <= now + timedelta(minutes=25)  # in a Focus: held, looked at again soon
        state["busy"] = False
        quiet = lambda: True  # 0.14's call detection plugged in
        await h.tick(now + timedelta(minutes=25))
        assert len(said) == 2
        quiet = lambda: False
        await h.tick(now + timedelta(minutes=30))
        assert said[-1].startswith("Time to leave for Lunch with Sam"), said
        await h.tick(now + timedelta(minutes=40))
        assert len(said) == 3  # said once
        tomorrow = now + timedelta(days=1)
        await h.tick(tomorrow)
        assert said[-2:] == said[:2], said  # a new day: battery and disk may be said again
        assert command("off") == "Proactive help off." and not enabled() and command("status") == "Proactive help is off."
        ran.clear()
        await h.tick(tomorrow + timedelta(hours=2))
        assert ran == [] and len(said) == 5  # off: nothing runs
        assert command("on").startswith("Proactive help on") and enabled()
        # no event with a place today: the travel time is never looked up
        h2 = Helper(run=fake, events=lambda n: evs[1:], travel=lambda d: 1 / 0, send=send, is_busy=lambda n: False)
        await h2.tick(tomorrow + timedelta(hours=3))
        assert "leave" not in h2.due
    asyncio.run(main())
    print("proactive check ok")
