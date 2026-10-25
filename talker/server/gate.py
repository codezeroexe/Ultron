"""In-app approvals for the Strings gate.

The gate hook (worker/.claude/hooks/strings.py) asks here first; the request goes to the page as an RTVI
`approval` message carrying a random token. Only the page gets the token (over the WebRTC data channel),
and `decide` needs it, so a unit's own process can't approve itself over localhost HTTP.
The user answers with a click (page or native bubble) or by voice (see `voice`, called with the user's
own transcription only). No answer before `expires` means deny.
"""
import re
import secrets
import time

EXPIRES = 120  # seconds; matches the hook's own wait
ANSWERS = ("once", "always", "deny")
KEEP = 300  # finished requests stay this long so the hook can still read the answer

REQUESTS = {}  # id -> dict(unit, tool, input, can_remember, token, at, answer, by)
send = None  # async fn(data): sends an RTVI server message to every connected page; set by bot.py
WATCHERS = []  # fn(event, rid): "ask" when a request is up, "done" when it ends. Run in the loop; must not block (phone.py)

# The user's whole utterance, while a request is up. Whole sentence only, so "no idea, keep going" is not an answer.
_T = r"\W*(please\W*)?(ultron\W*)?$"
V_ALWAYS = re.compile(r"^\W*(always( allow( it)?)?|allow( it)? always|always,? yes|yes,? always)" + _T, re.I)
V_ONCE = re.compile(r"^\W*(yes|yeah|yep|yup|allow( it)?( once)?|approved?|ok(ay)?|go ahead|do it|just once|once)" + _T, re.I)
V_DENY = re.compile(r"^\W*(no|nope|nah|deny( it)?|denied|don'?t|do not|stop|cancel|stand down|no way)" + _T, re.I)

TOOLS = {"Mac": "Change something on the Mac", "Bash": "Run a command", "WebFetch": "Read a web page", "WebSearch": "Search the web", "Write": "Write a file",
         "Edit": "Edit a file", "MultiEdit": "Edit a file", "NotebookEdit": "Edit a notebook", "Read": "Read a file",
         "Task": "Start a helper", "Agent": "Start a helper"}


def describe(tool, inp):
    """What the unit wants, in plain words, and the detail line (truncated)."""
    inp = inp if isinstance(inp, dict) else {}
    main = inp.get("command") or inp.get("url") or inp.get("file_path") or inp.get("query") or inp.get("prompt") or ""
    if not main and inp:
        main = " ".join(f"{k}={v}" for k, v in inp.items())
    return TOOLS.get(tool, f"Use {tool}"), f"{tool} {str(main)}"[:400]


def _clean(now):
    for rid in [r for r, q in REQUESTS.items() if now - q["at"] > EXPIRES + KEEP]:
        del REQUESTS[rid]


def pending():
    return [rid for rid, q in REQUESTS.items() if q["answer"] is None]


async def ask(unit, tool, inp, can_remember):
    """Post a request to the pages. Returns its id, or None when no page is connected (hook falls back)."""
    if send is None:
        return None
    now = time.monotonic()
    _clean(now)
    rid, token = secrets.token_hex(8), secrets.token_hex(16)  # token: 128 bits
    what, detail = describe(tool, inp)
    REQUESTS[rid] = {"unit": unit, "tool": tool, "can_remember": bool(can_remember), "token": token, "at": now,
                     "answer": None, "by": None, "what": what, "detail": detail}
    sent = await send({"type": "approval", "id": rid, "token": token, "unit": unit, "what": what, "detail": detail,
                       "can_remember": bool(can_remember), "expires": EXPIRES})
    if not sent:
        del REQUESTS[rid]
        return None
    _tell("ask", rid)
    return rid


def _tell(event, rid):
    for fn in WATCHERS:
        try:
            fn(event, rid)
        except Exception:  # a watcher's bug never breaks an approval
            pass


async def _finish(rid, answer, by):
    q = REQUESTS[rid]
    q["answer"], q["by"] = answer, by
    _tell("done", rid)
    if send:
        await send({"type": "approval_done", "id": rid, "answer": answer, "by": by})


async def decide(rid, token, answer, by="click"):
    """A click from the page. 'ok', or why not: 'unknown', 'token', 'answer'."""
    q = REQUESTS.get(rid)
    if not q or q["answer"] is not None or time.monotonic() - q["at"] > EXPIRES:
        return "unknown"
    if not isinstance(token, str) or not secrets.compare_digest(token, q["token"]):
        return "token"
    if answer not in ANSWERS:
        return "answer"
    if answer == "always" and not q["can_remember"]:
        answer = "once"
    await _finish(rid, answer, by)
    return "ok"


async def result(rid):
    """What the hook polls: None while waiting, else once/always/deny/timeout."""
    q = REQUESTS.get(rid)
    if not q:
        return "deny"
    if q["answer"] is None and time.monotonic() - q["at"] > EXPIRES:
        await _finish(rid, "timeout", "timeout")
    return q["answer"]


def voice_answer(text):
    t = (text or "").strip()
    return "always" if V_ALWAYS.match(t) else "once" if V_ONCE.match(t) else "deny" if V_DENY.match(t) else None


async def voice(text):
    """The user's own transcription. Answers the oldest pending request if the whole utterance is an answer.
    Returns the answer it applied, or None (then the words go on to the talker as usual)."""
    open_ = [rid for rid in pending() if time.monotonic() - REQUESTS[rid]["at"] <= EXPIRES]
    answer = voice_answer(text) if open_ else None
    if not answer:
        return None
    rid = min(open_, key=lambda r: REQUESTS[r]["at"])
    if answer == "always" and not REQUESTS[rid]["can_remember"]:
        answer = "once"
    await _finish(rid, answer, "voice")
    return answer


if __name__ == "__main__":
    import asyncio

    async def check():
        global send
        out = []

        async def fake(d):
            out.append(d)
            return True

        assert await ask("Unit 1", "Bash", {"command": "rm x"}, False) is None  # no page: hook falls back
        send = fake
        rid = await ask("Unit 1", "Bash", {"command": "rm x"}, False)
        tok = out[-1]["token"]
        assert len(tok) == 32 and out[-1]["what"] == "Run a command" and out[-1]["detail"] == "Bash rm x"
        assert await result(rid) is None
        assert await decide(rid, "0" * 32, "once") == "token"  # a unit without the token can't approve
        assert await decide(rid, None, "once") == "token"
        assert await decide(rid, tok, "maybe") == "answer"
        assert await decide(rid, tok, "always") == "ok" and await result(rid) == "once"  # always not allowed here
        assert await decide(rid, tok, "deny") == "unknown"  # one answer only
        # voice: whole utterance, only while a request is up
        assert await voice("yes") is None
        a = await ask("Unit 2", "WebFetch", {"url": "https://x.io"}, True)
        b = await ask("Unit 3", "WebFetch", {"url": "https://y.io"}, True)
        for said in ("yes and also check mail", "no idea", "I said yes", "always remember this"):
            assert await voice(said) is None, said
        assert await voice("Always.") == "always" and await result(a) == "always"  # oldest first
        assert await voice("No.") == "deny" and await result(b) == "deny"
        assert voice_answer("Yes, please.") == "once" and voice_answer("Deny it.") == "deny" and voice_answer("Okay, Ultron.") == "once"
        # timeout means deny
        c = await ask("Unit 4", "Bash", {"command": "mv a b"}, False)
        REQUESTS[c]["at"] -= EXPIRES + 1
        assert await result(c) == "timeout" and await voice("yes") is None
        assert await result("nope") == "deny"
        assert out[-1] == {"type": "approval_done", "id": c, "answer": "timeout", "by": "timeout"}
        print("check ok")

    asyncio.run(check())
