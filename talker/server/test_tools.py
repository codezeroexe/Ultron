"""Phrase checks for the tool registry (0.8 to 0.8.2): what the user says -> (tool, value), with no Mac touched.
Also checks that ordinary questions don't trigger a tool, and that the talker's [mac: ...] marker form parses.
    python3 test_tools.py"""
import mac_actions as M
import tools  # registers everything

YES = {
    # 0.8 device
    "turn off wifi": ("wifi", "off"), "Turn the Wi-Fi on.": ("wifi", "on"), "wifi off": ("wifi", "off"), "is the wifi on": ("wifi", "status"),
    "turn on bluetooth": ("bluetooth", "on"), "bluetooth off please": ("bluetooth", "off"), "is bluetooth on": ("bluetooth", "status"),
    "turn on night shift": ("nightshift", "on"), "night shift off": ("nightshift", "off"),
    "set the keyboard light to 50": ("keylight", "50"), "turn off the keyboard light": ("keylight", "off"),
    "turn on do not disturb": ("focus", "on"), "turn off focus": ("focus", "off"),
    "lock the screen": ("lock", ""), "lock my mac": ("lock", ""), "put the mac to sleep": ("sleepmac", ""),
    "open bluetooth settings": ("settings", "bluetooth"), "open system settings": ("settings", ""), "open battery settings": ("settings", "battery"),
    "quit Safari": ("quit", "Safari"), "close Notes": ("quit", "Notes"), "turn on low power mode": ("lowpower", "on"),
    # 0.8.1 your data
    "what's on my calendar today": ("calendar", "today"), "what's my next meeting": ("calendar", "next"),
    "what's on tomorrow": ("calendar", "tomorrow"), "am I free": ("calendar", "free"), "what's on my schedule this week": ("calendar", "week"),
    "remind me to call Sam at 5": ("remind", "call Sam at 5"), "add a reminder to buy milk": ("remind", "buy milk"),
    "what are my reminders": ("reminders", ""), "check my email": ("mail", "unread"), "any mail from Sam": ("mail", "from Sam"),
    "what's Sam's number": ("contact", "Sam"), "find my tax return file": ("files", "find tax return"),
    "show me yesterday's PDFs": ("files", "recent yesterday PDFs"), "recent screenshots": ("files", "recent week screenshots"),
    "make a note called groceries with milk and eggs": ("note", "new|groceries|milk and eggs"),
    "add bread to my groceries note": ("note", "append|groceries|bread"), "read my groceries note": ("note", "read|groceries"),
    # 0.8.2 helpers
    "what's the weather": ("weather", "today"), "what's the weather like tomorrow": ("weather", "tomorrow"),
    "will it rain today": ("weather", "today"), "do I need an umbrella": ("weather", "today"), "how cold is it outside": ("weather", "today"),
    "what's the weather in London": ("weather", "today|London"), "what's the forecast for this week": ("weather", "week"),
    "what's the news": ("news", ""), "headlines": ("news", ""), "news about Apple": ("news", "Apple"), "tech news": ("news", "tech"),
    "what's 15 times 7": ("calc", "what's 15 times 7"), "what is 2 plus 2": ("calc", "what is 2 plus 2"),
    "square root of 144": ("calc", "square root of 144"),
    "convert 5 miles to km": ("convert", "convert 5 miles to km"), "how many grams in a pound": ("convert", "how many grams in a pound"),
    "set a timer for 10 minutes": ("timer", "10 minutes"), "5 minute timer": ("timer", "5 minute"), "cancel the timer": ("timer", "cancel"),
    "how much time is left": ("timer", "status"), "set an alarm for 7 am": ("alarm", "7 am"), "wake me up at 6": ("alarm", "at 6"),
    "define serendipity": ("define", "serendipity"), "what does ephemeral mean": ("define", "ephemeral"),
    "what's on my clipboard": ("clipboard", ""), "take a screenshot": ("screenshot", ""), "what's on my screen": ("screentext", ""),
    "how long will it take to get to the airport": ("eta", "the airport"), "how far is Kochi airport": ("eta", "Kochi airport"),
    # 1.1 phone approvals
    "set up my phone": ("phone", "on"), "phone approvals on": ("phone", "on"), "turn off phone approvals": ("phone", "off"),
    "phone approvals off": ("phone", "off"), "phone approvals status": ("phone", "status"), "are phone approvals on": ("phone", "status"),
    "new phone topic": ("phone", "new"),
    # the first Mac actions still win
    "volume 30": ("volume", "30"), "dark mode": ("appearance", "dark"), "open Safari": ("open", "Safari"), "pause": ("media", "pause"),
}
NO = ["what is the capital of france", "how are you", "tell me a joke", "close the door", "what time is it in Tokyo",
      "why is the sky blue", "I like the weather in spring", "send an email to Sam", "delete my downloads", "go to sleep",
      "what's 5", "how long is a marathon", "find out who won the match", "what day is friday", "switch to jarvis",
      "turn into 70", "my wifi is slow", "the news was bad today",
      "where is my phone", "my phone is dead", "call my phone"]
MARKERS = {"wifi off": ("wifi", "off"), "weather tomorrow": ("weather", "tomorrow"), "timer 10 minutes": ("timer", "10 minutes"),
           "calendar next": ("calendar", "next"), "remind call Sam at 5": ("remind", "call Sam at 5"), "quit Safari": ("quit", "Safari"),
           "note new|groceries|milk": ("note", "new|groceries|milk"), "files recent yesterday pdf": ("files", "recent yesterday pdf"),
           "calc 12 times 7": ("calc", "12 times 7"), "volume 30": ("volume", "30"), "weather today|Paris": ("weather", "today|Paris")}

# 1.3 stats
YES.update({"how am I using you": ("stats", "week"), "show my stats": ("stats", "week"), "what are my stats": ("stats", "week"),
            "usage stats": ("stats", "week"), "how much have I used you this week": ("stats", "week"),
            "show my stats for today": ("stats", "today"), "how am I using you today": ("stats", "today")})
NO += ["what are stats", "tell me about statistics", "how do I use you to send email", "show me the stats of the match"]
MARKERS.update({"stats week": ("stats", "week"), "stats today": ("stats", "today")})

bad = []
for said, want in YES.items():
    got = M.parse_quick(said)
    if got != want:
        bad.append(f"  {said!r}: got {got}, want {want}")
for said in NO:
    got = M.parse_quick(said)
    if got and got[0] in [t[0] for t in tools.TOOLS]:
        bad.append(f"  {said!r} should not run a tool, got {got}")
for m, want in MARKERS.items():
    if M.parse_marker(m) != want:
        bad.append(f"  marker [mac: {m}]: got {M.parse_marker(m)}, want {want}")
assert M.needs_ask("quit", "Safari") and M.needs_ask("wifi", "off") and not M.needs_ask("wifi", "on") and not M.needs_ask("volume", "30")
assert "weather now|today|tomorrow|week" in tools.talker_help()
if bad:
    raise SystemExit("phrase check failed:\n" + "\n".join(bad))

# What the data tools say, on canned replies from ultronctl and osascript (no Mac needed).
import json
from datetime import datetime, timedelta
now = datetime.now().replace(microsecond=0)  # not rounded to the minute: the tool measures from the real now
local = lambda d: d.astimezone().isoformat()
evs = [{"title": "Standup", "start": local(now + timedelta(minutes=30)), "end": local(now + timedelta(minutes=45)), "allDay": False, "location": "", "calendar": "Work"},
       {"title": "Lunch with Sam", "start": local(now + timedelta(hours=3)), "end": local(now + timedelta(hours=4)), "allDay": False, "location": "Cafe", "calendar": "Home"}]
canned = {"events": json.dumps(evs), "reminders": json.dumps([{"title": "Pay rent", "due": local(now - timedelta(hours=1)), "list": "R"},
                                                               {"title": "Call mum", "due": "", "list": "R"}]),
          "contact": json.dumps([{"name": "Sam Lee", "org": "", "phones": ["+91 98765 43210"], "emails": ["sam@example.com"]}]),
          "remind": "ok"}
seen = []
tools.ctl = lambda *a, timeout=70: (seen.append(a) or True, canned[a[0]])
nxt = tools.calendar("next")
assert nxt.startswith("Next: Standup, ") and "in 30 minutes" in nxt, nxt
assert tools.calendar("free").startswith("You're free until "), tools.calendar("free")
assert tools.reminders("") == "1 due today, 1 overdue: Pay rent.", tools.reminders("")
assert tools.contact("Sam") == "Sam Lee: number +91 98765 43210, email sam@example.com.", tools.contact("Sam")
r = tools.remind("call Sam at 5")
assert r.startswith("Reminder set: Call Sam, ") and seen[-1][0] == "remind" and seen[-1][1] == "Call Sam" and len(seen[-1]) == 3, (r, seen[-1])
assert tools.remind("buy milk") == "Added to your reminders: Buy milk." and len(seen[-1]) == 2
tools.osa = lambda script, timeout=15: (True, "2\nAmazon | Your order shipped\nSam Lee | Dinner?")
assert tools.mail("unread") == "2 unread. Your order shipped from Amazon; Dinner? from Sam Lee.", tools.mail("unread")
tools.osa = lambda script, timeout=15: (True, "3\nDinner? | false\nPhotos | true\nHello | true")
assert tools.mail("from Sam") == "3 from Sam, 1 unread. The latest: Dinner?.", tools.mail("from Sam")
print(f"check ok ({len(YES)} phrases, {len(NO)} non-commands, {len(MARKERS)} markers)")

# 0.10 app control: what is blocked, what asks, what "Always allow" covers
v = M.valid
assert v("app", "list") and v("app", "read Notes") and v("app", "click Notes|New Note") and v("app", "type Notes|milk and eggs")
assert not v("app", "click Keychain Access|Unlock") and not v("app", "click System Settings|Privacy & Security")
assert not v("app", "type Terminal|rm -rf ~") and not v("app", "click Notes|")
assert not M.needs_ask("app", "read Notes") and M.needs_ask("app", "click Notes|New Note") and M.needs_ask("app", "key Notes|cmd+n")
assert tools._remember_key("app", "click Notes|New Note") == "app click Notes"  # Always allow: per app
assert tools._remember_key("app", "click Mail|Send") is None and tools._remember_key("sendmail", "me|x|y") is None  # always ask
assert tools._remember_key("quit", "Safari") == "quit Safari"
assert M.parse_marker("app click Notes|New Note") == ("app", "click Notes|New Note")
assert M.parse_marker("sendmail me|Hi|Here it is|last") == ("sendmail", "me|Hi|Here it is|last") and M.needs_ask("sendmail", "me|Hi|x")
print("app control and mail rules ok")

# 1.1 phone approvals: turning on (or a new topic) asks first; off and status don't
assert M.needs_ask("phone", "on") and M.needs_ask("phone", "new") and not M.needs_ask("phone", "off") and not M.needs_ask("phone", "status")
assert M.parse_marker("phone status") == ("phone", "status") and not M.valid("phone", "maybe")
print("phone rules ok")

# 0.11 memory: what the user says -> (tool, value); "forget everything" asks first and is never remembered
MEMORY = {"what do you know about me": ("memory", "show"), "What do you remember about me?": ("memory", "show"),
          "tell me what you know about me": ("memory", "show"), "export my memory": ("memory", "export"),
          "update your memory": ("memory", "learn"), "forget that I work at Acme": ("forget", "I work at Acme"),
          "forget my sister's name": ("forget", "my sister's name"), "Forget about my old job.": ("forget", "my old job"),
          "forget everything": ("forget", "everything"), "forget everything you know about me": ("forget", "everything"),
          "wipe your memory": ("forget", "everything")}
for said, want in MEMORY.items():
    assert M.parse_quick(said) == want, (said, M.parse_quick(said))
for said in ["forget it", "forget that", "forget about it", "never mind, forget it", "don't forget to buy milk", "forget to call mum",
             "I forgot my keys", "what do you know about mars"]:
    got = M.parse_quick(said)
    assert not got or got[0] not in ("memory", "forget"), (said, got)
assert M.parse_marker("forget I work at Acme") == ("forget", "I work at Acme") and M.parse_marker("memory show") == ("memory", "show")
assert M.needs_ask("forget", "everything") and not M.needs_ask("forget", "my old job") and not M.needs_ask("memory", "export")
assert tools._remember_key("forget", "everything") is None  # "Always allow" never covers wiping memory
print(f"memory phrases ok ({len(MEMORY)})")
# 0.12 routines: made, listed and changed by voice (routines.py has the scheduler's own checks)
R = {"every weekday at 8 tell me the weather": "new every weekday at 8 tell me the weather",
     "when I get home tell me tomorrow's first meeting": "new when I get home tell me tomorrow's first meeting",
     "Every day at 7, tell me the news.": "new Every day at 7 tell me the news",
     "tell me the weather every weekday at 8": "new tell me the weather every weekday at 8",
     "set up a routine every Friday at 5 tell me what I finished this week": "new every Friday at 5 tell me what I finished this week",
     "list my routines": "list", "what routines do I have": "list", "pause the weather routine": "pause weather",
     "resume the weather routine": "resume weather", "delete the weather routine": "delete weather", "stop the news routine": "stop news",
     "give me my briefing": "briefing", "brief me": "briefing", "turn off the morning briefing": "off morning briefing",
     "turn the digest off": "off digest", "pause the morning briefing": "pause morning briefing",
     "this is my home wifi": "wifi home", "set the digest times to 9, 1 and 5": "times 9 1 and 5"}
bad = [f"  {s!r}: got {M.parse_quick(s)}, want ('routine', {v!r})" for s, v in R.items() if M.parse_quick(s) != ("routine", v)]
# Not routines: a one-off question, or a sentence that only starts like one, still goes where it went before.
for s, want in {"when is my next meeting": ("calendar", "next"), "what's the news": ("news", ""), "pause the music": ("media", "pause"),
                "remind me to call Sam at 5": ("remind", "call Sam at 5"), "every time I open Safari it crashes": None,
                "when I was young I lived in Kochi": None, "on friday tell me the weather": None}.items():
    if M.parse_quick(s) != want:
        bad.append(f"  {s!r}: got {M.parse_quick(s)}, want {want}")
assert M.needs_ask("routine", "delete weather") and not M.needs_ask("routine", "pause weather") and "routine list" in tools.talker_help()
if bad:
    raise SystemExit("routine phrase check failed:\n" + "\n".join(bad))
print(f"routine phrases ok ({len(R)} phrases)")

# ---- 0.18 messages ----
MSG = {"any new messages": ("messages", "new"), "do I have any new messages": ("messages", "new"), "check my messages": ("messages", "new"),
       "any unread texts": ("messages", "new"), "did anyone text me": ("messages", "new"), "read my messages": ("messages", "read"),
       "read me my texts": ("messages", "read"), "messages from Sam": ("messages", "from Sam"),
       "any messages from Sam Lee": ("messages", "from Sam Lee"), "read my messages from Mum": ("messages", "from Mum"),
       "did Sam text me": ("messages", "from Sam"), "text Sam I'm running late": ("sendmessage", "Sam|I'm running late"),
       "Text Sam, I'm running late.": ("sendmessage", "Sam|I'm running late"),
       "text Sam Lee saying I'll be there at 6": ("sendmessage", "Sam Lee|I'll be there at 6"),
       "send a message to Mum saying on my way": ("sendmessage", "Mum|on my way"),
       "send a text to Sam see you soon": ("sendmessage", "Sam|see you soon"), "message Priya call me": ("sendmessage", "Priya|call me"),
       "proactive help off": ("proactive", "off"), "turn off proactive help": ("proactive", "off"),
       "proactive help on": ("proactive", "on"), "is proactive help on": ("proactive", "status")}
for said, want in MSG.items():
    assert M.parse_quick(said) == want, (said, M.parse_quick(said))
for said in ["text me when it's done", "text messages are annoying", "message", "check my email", "any new mail",
             "send an email to Sam", "what's Sam's number", "texting is hard", "I got a message"]:
    got = M.parse_quick(said)
    assert not got or got[0] not in ("sendmessage", "messages"), (said, got)
assert M.parse_quick("check my email") == ("mail", "unread")  # mail still reaches mail
assert M.needs_ask("sendmessage", "Sam|hi") and not M.needs_ask("messages", "new") and not M.needs_ask("proactive", "off")
assert tools._remember_key("sendmessage", "Sam|hi") is None  # "Always allow" can never cover sending a text
assert M.parse_marker("sendmessage Sam|I'm late") == ("sendmessage", "Sam|I'm late") and M.parse_marker("messages from Sam") == ("messages", "from Sam")
assert not M.valid("sendmessage", "Sam|") and not M.valid("sendmessage", "Sam|a|b")
# The approval shows the resolved recipient and the exact text; even an "always" answer covers this one send only.
import asyncio
import tempfile
from pathlib import Path
import gate
import messages
tools.ctl = lambda *a, timeout=70: (True, json.dumps([{"name": "Sam Lee", "phones": ["+91 98765 43210"], "emails": []}]))
messages._RESOLVED.clear()
asked_for = []


async def _fake_ask(unit, tool, inp, can_remember):
    asked_for.append((inp["command"], can_remember))
    return "r1"


async def _fake_result(rid):
    return "always"


_saved = gate.ask, gate.result, tools.ALLOWED
gate.ask, gate.result, tools.ALLOWED = _fake_ask, _fake_result, Path(tempfile.mkdtemp()) / "allowed.json"
tools.M.LOG = Path(tempfile.mkdtemp()) / "log.jsonl"  # the approval row goes to a scratch Strings log
assert asyncio.run(tools.approve("sendmessage", "Sam|I'm running late"))
assert asked_for == [("Send a message to Sam Lee (+91 98765 43210): “I'm running late”", False)], asked_for
assert asyncio.run(tools.approve("sendmessage", "Sam|I'm running late")) and len(asked_for) == 2  # asked again
assert not tools.ALLOWED.exists()
gate.ask, gate.result, tools.ALLOWED = _saved
print(f"messages and proactive phrases ok ({len(MSG)})")
# ---- end 0.18 ----
# ---- 0.16 context ----
# What's on screen, and undo (context.py and undo.py have their own checks with a faked Mac).
C16 = {"summarise this": ("context", "summarise"), "what's this": ("context", "what"), "reply to this email": ("context", "reply"),
       "explain this": ("context", "explain"), "remind me about this page": ("context", "remind|"),
       "remind me about this page at 5": ("context", "remind|at 5"), "undo": ("undo", "last"), "undo that": ("undo", "last"),
       "delete the reminder to buy milk": ("unremind", "buy milk"),
       "remind me to buy milk": ("remind", "buy milk"), "what does ephemeral mean": ("define", "ephemeral")}
bad = [f"  {s!r}: got {M.parse_quick(s)}, want {w}" for s, w in C16.items() if M.parse_quick(s) != w]
for s in ("explain that", "what does that mean", "summarise", "undo my homework", "delete my downloads"):
    if (got := M.parse_quick(s)) and got[0] in ("context", "undo", "unremind"):
        bad.append(f"  {s!r} should not run context or undo, got {got}")
if bad:
    raise SystemExit("0.16 phrase check failed:\n" + "\n".join(bad))
assert M.needs_ask("unremind", "buy milk") and not M.needs_ask("context", "summarise")
assert tools._remember_key("undo", "last") is None and tools._remember_key("unremind", "x") is None
assert "context summarise" in tools.talker_help() and "undo" in tools.talker_help() and M.WRAP
print(f"context and undo phrases ok ({len(C16)})")
# ---- 0.17 apps: writing help on the selected text ----
W = {"make this shorter": "shorter", "shorten this": "shorter", "fix the grammar": "grammar", "fix the spelling in this": "grammar",
     "proofread this": "grammar", "make this more formal": "formal", "can you make this more casual please": "casual",
     "simplify this": "simpler", "rewrite this": "rewrite", "rephrase the selection": "rewrite",
     "make the clipboard shorter": "shorter|clipboard", "fix the grammar on the clipboard": "grammar|clipboard",
     "rewrite the clipboard": "rewrite|clipboard", "replace the selection": "replace", "put it in place": "replace"}
bad = [f"  {s!r}: got {M.parse_quick(s)}, want ('writing', {v!r})" for s, v in W.items() if M.parse_quick(s) != ("writing", v)]
for s in ["make it shorter", "fix my car", "rewrite history", "what is the text", "put it in the fridge", "replace the battery"]:
    if (got := M.parse_quick(s)) and got[0] == "writing":
        bad.append(f"  {s!r} should not be writing help, got {got}")
assert M.needs_ask("writing", "replace") and not M.needs_ask("writing", "grammar") and tools._remember_key("writing", "replace") is None
assert tools._remember_key("shared", "lock ") is None and tools._remember_key("link", "run the news routine") is None
assert M.parse_marker("writing formal|clipboard") == ("writing", "formal|clipboard") and "writing shorter" in tools.talker_help()
if bad:
    raise SystemExit("writing phrase check failed:\n" + "\n".join(bad))
print(f"writing phrases ok ({len(W)} phrases)")
# ---- end 0.17 apps ----
# ---- 0.14 power ----
P14 = {"saver mode": ("power", "saver"), "switch to balanced mode": ("power", "balanced"), "power mode auto": ("power", "auto"),
       "full power mode": ("power", "plugged"), "what is the power mode": ("power", "status"),
       "what did you hear today": ("privacy", "today"), "delete what you heard today": ("privacy", "delete")}
bad = [f"  {s!r}: got {M.parse_quick(s)}, want {w}" for s, w in P14.items() if M.parse_quick(s) != w]
if bad:
    raise SystemExit("0.14 phrase check failed:\n" + "\n".join(bad))
assert M.needs_ask("privacy", "delete") and not M.needs_ask("privacy", "today") and not M.needs_ask("power", "saver")
assert tools._remember_key("privacy", "delete") is None  # deleting the privacy log asks every time
print(f"power and privacy phrases ok ({len(P14)})")
# ---- end 0.14 power ----
