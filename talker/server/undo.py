"""Undo for the last change (0.16). Every tool run passes through mac_actions.run, which lets wrap() look at it:
for a change, wrap() reads what is there before (the volume level, whether Wi-Fi was on), lets the tool run, and if
it worked, journals how to put it back. "Undo" or "undo that" reverses the newest entry and says so in one short
sentence. Some changes can't be taken back (mail that was sent, a note that was made); they are journalled too, so
"undo" says so instead of quietly undoing something older.
Journal: ~/.ultron/undo.jsonl, the last KEEP entries; entries older than MAX_AGE are ignored.
A reversal asks first (tools.approve) when the original change asked first, and deleting a reminder always asks;
"Always allow" never covers undo, since the same words undo different things each time.
Also the "delete a reminder" tool (unremind), whose undo puts the reminder back with the same title and due time."""
import json
import os
import re
import shutil
import threading
import time
from pathlib import Path

import mac_actions as M

JOURNAL = Path(os.getenv("ULTRON_STATE_DIR", Path.home() / ".ultron")) / "undo.jsonl"
KEEP = 20
MAX_AGE = 6 * 3600  # "undo" means something just done, not last week
_lock = threading.Lock()
FAILED = re.compile(r"\b(can'?t|couldn'?t|failed|didn'?t|isn'?t|not available|no \w+ found|not built)\b", re.I)


def _tools():
    import tools  # tools.py imports this module, so not at the top
    return tools


def ok(result):
    """A tool's spoken result reads as a success (tools speak their failures: "Wi-Fi didn't change", "Can't ...")."""
    return bool(result) and not FAILED.search(result) and not result.startswith("That failed")


# ---------- the journal ----------
def _load():
    try:
        return [json.loads(l) for l in JOURNAL.read_text().splitlines() if l.strip()]
    except (OSError, ValueError):
        return []


def _save(entries):
    JOURNAL.parent.mkdir(parents=True, exist_ok=True)
    tmp = JOURNAL.with_suffix(".tmp")
    tmp.write_text("".join(json.dumps(e) + "\n" for e in entries[-KEEP:]))
    tmp.replace(JOURNAL)


def record(action, value, undo, what, back="", asked=False, never=""):
    """Journal one change. undo: how to reverse it ({"kind": ...}), or None with `never` saying why it can't be."""
    e = {"ts": time.time(), "action": action, "value": str(value)[:200], "what": what, "undo": undo,
         "back": back, "asked": bool(asked), "never": never}
    with _lock:
        _save(_load() + [e])


def last():
    """The newest entry still young enough to undo, or None."""
    with _lock:
        es = _load()
    return es[-1] if es and time.time() - es[-1].get("ts", 0) < MAX_AGE else None


def _pop():
    with _lock:
        _save(_load()[:-1])


# ---------- what each change tool needs to be put back ----------
def _num(out):
    m = re.search(r"(\d+(?:\.\d+)?)", out or "")
    return float(m.group(1)) if m else None


def _volume(v, run):
    if v == "check":
        return run(v), None
    okv, level = M._osa("output volume of (get volume settings)")
    _, muted = M._osa("output muted of (get volume settings)")
    r = run(v)
    if not ok(r):
        return r, None
    if v in ("mute", "unmute"):
        if (muted == "true") == (v == "mute"):
            return r, None  # nothing changed
        back = "unmute" if v == "mute" else "mute"
        return r, (_tool("volume", back), "the mute" if v == "mute" else "the unmute", "Sound back on." if v == "mute" else "Muted again.")
    if not (okv and level.isdigit()):
        return r, None
    return r, (_tool("volume", level), "the volume change", f"Volume back to {level}.")


def _brightness(v, run):
    if v == "check":
        return run(v), None
    okb, out = M._sh(M.BRIGHTNESS)
    cur = _num(out) if okb else None
    r = run(v)
    if not ok(r) or cur is None:
        return r, None
    level = str(round(cur * 100))
    return r, (_tool("brightness", level), "the brightness change", f"Brightness back to {level}.")


def _appearance(v, run):
    okd, dark = M._osa('tell application "System Events" to tell appearance preferences to get dark mode')
    r = run(v)
    if not ok(r) or not okd or dark not in ("true", "false") or (v != "toggle" and (v == "dark") == (dark == "true")):
        return r, None
    was = "dark" if dark == "true" else "light"
    return r, (_tool("appearance", was), "the appearance change", f"Back to {was} mode.")


def _switch(label):
    """Wi-Fi, Bluetooth, Night Shift: read the state first (the tool's own status line), put that back."""
    def rule(v, run):
        if v == "status":
            return run(v), None
        name = run.__name__
        before = _tools_fn(name)("status")
        was = "on" if re.search(r"\bis on\b", before) else "off" if re.search(r"\bis off\b", before) else None
        r = run(v)
        if not ok(r) or not was or was == v:
            return r, None
        return r, (_tool(name, was), f"turning {label} {v}", f"{label} back {was}.")
    return rule


def _keylight(v, run):
    if v == "status":
        return run(v), None
    cur = _num(_tools_fn("keylight")("status"))
    r = run(v)
    if not ok(r) or cur is None:
        return r, None
    return r, (_tool("keylight", str(int(cur))), "the keyboard light change", f"Keyboard light back to {int(cur)}%.")


def _focus(v, run):
    r = run(v)  # macOS has no way to read Focus here, so "back" is the opposite of what was set
    if r not in ("Focus on.", "Focus off."):
        return r, None
    other = "off" if v == "on" else "on"
    return r, (_tool("focus", other), f"turning Focus {v}", f"Focus back {other}.")


def _quit(v, run):
    r = run(v)
    if not r.startswith("Quit "):
        return r, None
    return r, ({"kind": "open", "app": v}, f"quitting {v}", f"Reopened {v}.")


def _remind(v, run):
    r = run(v)
    for head in ("Reminder set: ", "Added to your reminders: "):
        if r.startswith(head):
            title = r[len(head):].rstrip(".")
            title = title.rsplit(", ", 1)[0] if head.startswith("Reminder set") else title
            return r, ({"kind": "unremind", "title": title}, f"the reminder {title}", f"Deleted the reminder {title}.")
    return r, None


def _move(v, run):
    """A future file-move tool, value 'from|to': moves it back."""
    src, _, dst = v.partition("|")
    r = run(v)
    if not ok(r) or not dst:
        return r, None
    return r, ({"kind": "move", "src": src, "dst": dst}, f"moving {os.path.basename(src)}",
               f"Moved {os.path.basename(src)} back.")


def _never(why, test=lambda v, r: True):
    """A change that can't be taken back: journalled so "undo" says so instead of undoing something older."""
    def rule(v, run):
        r = run(v)
        if not ok(r) or not test(v, r):
            return r, None
        return r, (None, "", why(v) if callable(why) else why)
    return rule


RULES = {
    "volume": _volume, "brightness": _brightness, "appearance": _appearance,
    "wifi": _switch("Wi-Fi"), "bluetooth": _switch("Bluetooth"), "nightshift": _switch("Night Shift"),
    "keylight": _keylight, "focus": _focus, "quit": _quit, "remind": _remind, "move": _move,
    "note": _never(lambda v: ("I can't delete notes safely, so the note " + v.split("|")[1] + " is still there."
                              if v.startswith("new|") else "I can't take text back out of a note safely."),
                   lambda v, r: v.split("|")[0] in ("new", "append")),
    "sendmail": _never("Mail can't be unsent once it's gone.", lambda v, r: r.startswith("Sent to")),
    "app": _never("I can't undo clicks or typing in other apps. Try Command Z in that app.",
                  lambda v, r: v.split(" ")[0] in ("click", "type", "key")),
    "forget": _never("What I forgot is gone. Tell me again and I'll remember it."),
}


def _tool(name, value):
    return {"kind": "tool", "tool": name, "value": value}


def _tools_fn(name):
    return M._RUN[name] if name in M._RUN else M.EXTRA[name][1]


def wrap(action, value, fn):
    """mac_actions.run's hook: fn, journalled when it is a change. My own bookkeeping never breaks the tool."""
    rule = RULES.get(action)
    if not rule:
        return fn
    box = {}

    def run(v):
        box["ran"] = True
        box["r"] = fn(v)
        return box["r"]
    run.__name__ = action

    def journalled(v):
        try:
            r, change = rule(v, run)
        except Exception:
            if "r" in box:
                return box["r"]  # the tool ran; only the journalling failed
            if box.get("ran"):
                raise  # the tool itself failed: mac_actions.run speaks it
            return fn(v)  # reading the state before failed: run it, unjournalled
        if change:
            undo, what, back = change
            asked = M.needs_ask(action, v)
            if undo is None:
                record(action, v, None, what, never=back, asked=asked)
            else:
                record(action, v, undo, what, back=back, asked=asked or undo["kind"] == "unremind")
        return r
    return journalled


# ---------- putting it back ----------
def _reverse(u):
    """(worked, what the Mac said)."""
    t = _tools()
    kind = u["kind"]
    if kind == "tool":  # straight to the tool, not mac_actions.run: a reversal isn't a new change to journal
        r = _tools_fn(u["tool"])(u["value"])
        return ok(r), r
    if kind == "open":
        r = M._open(u["app"])
        return r.startswith("Opening"), r
    if kind == "unremind":
        good, out = t.ctl("unremind", u["title"])
        return good, out or "Couldn't delete the reminder."
    if kind == "remind":
        link = u.get("notes", "") if str(u.get("notes", "")).startswith("http") else ""
        good, out = t.ctl("remind", u["title"], u.get("due", ""), *([link] if link else []))
        return good, out or "Couldn't put the reminder back."
    if kind == "move":
        if not os.path.exists(u["dst"]) or os.path.exists(u["src"]):
            return False, "The file isn't where I moved it any more."
        shutil.move(u["dst"], u["src"])
        return True, ""
    return False, "I don't know how to undo that."


def asks(v):
    """The undo asks first when the change it reverses asked first, or when it deletes a reminder."""
    e = last()
    return bool(e and not e.get("never") and e.get("asked"))


def run(v):
    """The undo tool: reverse the newest change, in one short sentence."""
    e = last()
    if not e:
        return "There's nothing recent to undo."
    _pop()
    if e.get("never"):
        return e["never"]
    try:
        good, said = _reverse(e["undo"])
    except Exception as ex:
        good, said = False, f"That failed: {str(ex)[:80]}"
    return e["back"] if good else f"I couldn't undo {e['what']}. {said}"


# ---------- deleting a reminder (asks first; undo puts it back) ----------
def unremind(title):
    good, out = _tools().ctl("unremind", title)
    if not good:
        return out or "Couldn't delete the reminder."
    try:
        r = json.loads(out)
    except ValueError:
        return "Couldn't delete the reminder."
    name = r.get("title") or title
    record("unremind", title, {"kind": "remind", "title": name, "due": r.get("due", ""), "notes": r.get("notes", "")},
           f"deleting the reminder {name}", back=f"The reminder {name} is back.", asked=True)
    return f"Deleted the reminder {name}."


PHRASES = [(r"undo(?: (?:that|it|this|the last (?:thing|change|action|one)|what you (?:just )?did|your last change))?|"
            r"(?:take|put) (?:that|it) back|reverse (?:that|the last change)|change it back|put it back(?: the way it was)?", "last")]
UNREMIND = [(r"(?:delete|remove|cancel) (?:the |my )?reminder (?:to |about |for |called |that says )?(.{2,80}?)", 1),
            (r"(?:delete|remove|cancel) (?:the |my )?(.{2,60}?) reminder", 1)]
HELP = "undo (reverses the last change: volume, brightness, Wi-Fi, Bluetooth, a quit app, a reminder...)"
UNREMIND_HELP = "unremind <reminder title> (deletes a reminder; asks first)"


if __name__ == "__main__":  # self-check: no Mac; osascript, the brightness helper and ultronctl are faked
    import tempfile
    os.environ["ULTRON_STATE_DIR"] = tempfile.mkdtemp()
    import tools  # registers everything, this module among them (as "undo", not "__main__")
    import undo as U
    assert U.JOURNAL.parent == Path(os.environ["ULTRON_STATE_DIR"]), U.JOURNAL

    mac = {"volume": 40, "muted": False, "bright": 0.7, "wifi": "On", "bt": "on", "dark": True}
    ran = []

    def osa(script):
        ran.append(script)
        if script == "output volume of (get volume settings)":
            return True, str(mac["volume"])
        if script == "output muted of (get volume settings)":
            return True, "true" if mac["muted"] else "false"
        if m := re.match(r"set volume output volume (\d+)", script):
            mac["volume"] = int(m.group(1))
            return True, ""
        if "set volume output muted" in script:
            mac["muted"] = "true" in script
            return True, ""
        if "get dark mode" in script:
            return True, "true" if mac["dark"] else "false"
        if "set dark mode to" in script:
            mac["dark"] = "true" in script if "not" not in script else not mac["dark"]
            return True, ""
        if "make new note" in script:
            return True, ""
        if "is running" in script:
            return True, "true"
        if "to quit" in script:
            return True, ""
        return False, ""

    def sh(*cmd):
        ran.append(cmd)
        if cmd[0] == M.BRIGHTNESS:
            if len(cmd) > 1:
                mac["bright"] = float(cmd[1])
            return True, f"{mac['bright']:.2f}"
        if cmd[:2] == ("open", "-a"):
            return True, ""
        return False, ""
    M._osa, M._sh = osa, sh

    def tsh(*cmd, timeout=10):
        if cmd[0] == "networksetup" and cmd[1] == "-listallhardwareports":
            return True, "Hardware Port: Wi-Fi\nDevice: en0"
        if cmd[0] == "networksetup" and cmd[1] == "-getairportpower":
            return True, f"Wi-Fi Power (en0): {mac['wifi']}"
        if cmd[0] == "networksetup" and cmd[1] == "-setairportpower":
            mac["wifi"] = cmd[3].capitalize()
            return True, ""
        return False, ""
    tools.sh = tsh
    tools.osa = lambda s, timeout=15: osa(s)
    reminders = []

    def ctl(*a, timeout=70):
        ran.append(a)
        if a[0] == "bluetooth":
            if a[1] == "status":
                return True, f"Bluetooth is {mac['bt']}."
            mac["bt"] = a[1]
            return True, f"Bluetooth {a[1]}."
        if a[0] == "remind":
            reminders.append({"title": a[1], "due": a[2] if len(a) > 2 else ""})
            return True, "ok"
        if a[0] == "unremind":
            r = next((r for r in reminders if r["title"].lower() == a[1].lower()), None)
            if not r:
                return False, f"No reminder called {a[1]}."
            reminders.remove(r)
            return True, json.dumps({"title": r["title"], "due": r["due"], "notes": ""})
        return False, "no"
    tools.ctl = ctl

    # Phrases
    for said in ("undo", "undo that", "Undo the last change.", "put it back", "change it back", "take that back"):
        assert M.parse_quick(said) == ("undo", "last"), (said, M.parse_quick(said))
    for said, want in {"delete the reminder to buy milk": ("unremind", "buy milk"), "remove my buy milk reminder": ("unremind", "buy milk"),
                       "delete the weather routine": ("routine", "delete weather"), "undo my homework": None}.items():
        assert M.parse_quick(said) == want, (said, M.parse_quick(said))
    assert M.parse_marker("undo last") == ("undo", "last") and not M.valid("undo", "everything")
    assert tools._remember_key("undo", "last") is None and tools._remember_key("unremind", "buy milk") is None  # always asks

    assert M.run("undo", "last") == "There's nothing recent to undo."
    # Volume: back to the level before, whether the change was a number or "up".
    assert M.run("volume", "70") == "Volume 70." and M.run("volume", "check") == "Volume 70."
    assert not M.needs_ask("undo", "last") and M.run("undo", "last") == "Volume back to 40." and mac["volume"] == 40
    M.run("volume", "mute")
    assert mac["muted"] and M.run("undo", "last") == "Sound back on." and not mac["muted"]
    M.run("brightness", "20")
    assert mac["bright"] == 0.2 and M.run("undo", "last") == "Brightness back to 70." and mac["bright"] == 0.7
    M.run("appearance", "light")
    assert not mac["dark"] and M.run("undo", "last") == "Back to dark mode." and mac["dark"]
    # Wi-Fi off asked first, so undoing it asks too; turning it on that was already on is no change.
    assert M.run("wifi", "on") == "Wi-Fi on." and M.run("undo", "last") == "There's nothing recent to undo."
    assert M.run("wifi", "off") == "Wi-Fi off." and M.needs_ask("undo", "last")
    assert M.run("undo", "last") == "Wi-Fi back on." and mac["wifi"] == "On"
    M.run("bluetooth", "off")
    assert M.run("undo", "last") == "Bluetooth back on." and mac["bt"] == "on"
    # A quit app opens again (asks first, as the quit did).
    assert M.run("quit", "Safari") == "Quit Safari." and M.needs_ask("undo", "last")
    ran.clear()
    assert M.run("undo", "last") == "Reopened Safari." and ("open", "-a", "Safari") in ran
    # A reminder added is deleted (asks); a reminder deleted comes back with the same title and due time.
    assert M.run("remind", "buy milk") == "Added to your reminders: Buy milk." and M.needs_ask("undo", "last")
    assert M.run("undo", "last") == "Deleted the reminder Buy milk." and reminders == []
    reminders.append({"title": "Pay rent", "due": "2026-10-27T09:00:00Z"})
    assert M.needs_ask("unremind", "pay rent") and M.run("unremind", "pay rent") == "Deleted the reminder Pay rent." and not reminders
    assert M.needs_ask("undo", "last") and M.run("undo", "last") == "The reminder Pay rent is back."
    assert reminders == [{"title": "Pay rent", "due": "2026-10-27T09:00:00Z"}], reminders
    # Can't be undone: said so, and the next "undo" goes on to the change before.
    M.run("volume", "55")
    assert M.run("note", "new|groceries|milk") == "Note groceries made."
    assert M.run("undo", "last") == "I can't delete notes safely, so the note groceries is still there."
    tools.osa = lambda s, timeout=15: (True, "")
    U._tools_fn("sendmail")  # registered
    M.EXTRA["sendmail"] = (M.EXTRA["sendmail"][0], lambda v: "Sent to Sam.", M.EXTRA["sendmail"][2])
    M.run("sendmail", "sam@example.com|Hi|Hello")
    assert M.run("undo", "last") == "Mail can't be unsent once it's gone."
    assert M.run("undo", "last") == "Volume back to 40."
    # A failed change journals nothing; a failed reversal says so.
    M.EXTRA["quit"] = (M.EXTRA["quit"][0], lambda v: f"{v} didn't quit. It may be asking to save something.", M.EXTRA["quit"][2])
    M.run("quit", "Pages")
    assert M.run("undo", "last") == "There's nothing recent to undo."
    M.run("remind", "call mum")
    reminders.clear()
    assert M.run("undo", "last") == "I couldn't undo the reminder Call mum. No reminder called Call mum."
    # Bookkeeping that breaks never breaks the tool.
    M._osa = lambda s: (_ for _ in ()).throw(RuntimeError("boom")) if "output muted" in s else osa(s)
    assert M.run("volume", "30") == "Volume 30."
    M._osa = osa
    # Old entries are ignored; only the last KEEP are kept.
    for i in range(KEEP + 5):
        M.run("volume", str(i))
    assert len(U._load()) == KEEP
    es = U._load()
    es[-1]["ts"] -= MAX_AGE + 1
    U._save(es)
    assert U.last() is None and M.run("undo", "last") == "There's nothing recent to undo."
    # A file moved by a future move tool goes back.
    d = Path(tempfile.mkdtemp())
    (d / "a.txt").write_text("x")
    M.register("move", lambda v: "|" in v, lambda v: (shutil.move(*v.split("|")), "Moved.")[1])
    M.run("move", f"{d}/a.txt|{d}/b.txt")
    assert (d / "b.txt").exists() and M.run("undo", "last") == "Moved a.txt back." and (d / "a.txt").exists()
    print("undo check ok")
