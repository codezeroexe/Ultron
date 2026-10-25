"""Approvals on the phone (1.1), through ntfy (https://ntfy.sh or a self-hosted server; the free public one needs no
account). Off until the user sets it up ("set up my phone", or POST /api/phone).

Setup makes two random, hard-to-guess topics, kept in ~/.ultron/phone.json: `ask`, which the phone subscribes to in
the ntfy app, and `reply`, which the Mac listens on. On a public server anyone who knows a topic name can read it, so
the ask topic is the secret: keep it to yourself, and say "new phone topic" if it gets out.

When an approval (gate.py) has waited AFTER seconds with no answer from the page, it goes to the ask topic with
buttons (Allow once, Always allow when allowed, Deny). Each button POSTs to the reply topic: the request id, the
answer and a one-time code made for that request only (never the page token, nothing else secret). The Mac reads the
reply topic (ntfy JSON stream, reconnecting with backoff) and answers with gate.decide(..., by="phone") when the code
matches. A code works once and ends with its request; a request the page already answered ignores the phone.
"""
import asyncio
import json
import os
import secrets
import threading
import time
import urllib.parse
import urllib.request
from pathlib import Path

import gate

try:
    from loguru import logger
except ImportError:  # the self-check runs on plain python3
    import logging
    logger = logging.getLogger("phone")

FILE = Path(os.getenv("ULTRON_STATE_DIR", Path.home() / ".ultron")) / "phone.json"
DEFAULT_SERVER = "https://ntfy.sh"
AFTER = 20  # seconds with no answer on the Mac before the phone gets the request
LABELS = {"once": "Allow once", "always": "Always allow", "deny": "Deny"}
MAX_BACKOFF = 60

CODES = {}  # request id -> {"code", "at"} while the request is on the phone
LOOP = None  # the server's event loop (start)
_TASKS = set()
_stop = threading.Event()
_thread = None


# ---------- setup ----------
def load():
    try:
        d = json.loads(FILE.read_text())
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def save(cfg):
    FILE.parent.mkdir(parents=True, exist_ok=True)
    FILE.write_text(json.dumps(cfg, indent=1))
    try:
        FILE.chmod(0o600)
    except OSError:
        pass


def server(cfg=None):
    cfg = load() if cfg is None else cfg
    return (os.getenv("ULTRON_NTFY_URL") or cfg.get("server") or DEFAULT_SERVER).rstrip("/")


def new_topics():
    """Two topic names, 144 random bits each (ntfy topics: letters, digits, - and _)."""
    return {"ask": "ultron-" + secrets.token_urlsafe(18), "reply": "ultron-" + secrets.token_urlsafe(18)}


def is_on(cfg=None):
    cfg = load() if cfg is None else cfg
    return bool(cfg.get("on") and cfg.get("ask") and cfg.get("reply"))


def turn_on(new=False):
    """Make the topics the first time (or new ones), switch on, start listening. Returns the settings."""
    cfg = load()
    if new or not (cfg.get("ask") and cfg.get("reply")):
        cfg.update(new_topics())
    cfg["on"], cfg["server"] = True, server(cfg)
    save(cfg)
    _listen_start(cfg)
    return cfg


def turn_off():
    cfg = load()
    cfg["on"] = False
    save(cfg)
    _stop.set()
    CODES.clear()
    return cfg


def status():
    """For /api/phone and the page. The reply topic and the codes are never in it."""
    cfg = load()
    srv = server(cfg)
    out = {"on": is_on(cfg), "set_up": bool(cfg.get("ask")), "server": srv, "after": after(cfg)}
    if cfg.get("ask"):
        out.update(ask=cfg["ask"], link=f"{srv}/{cfg['ask']}")
    return out


def after(cfg=None):
    cfg = load() if cfg is None else cfg
    try:
        return float(os.getenv("ULTRON_PHONE_AFTER") or cfg.get("after", AFTER))
    except ValueError:
        return AFTER


def subscribe_line(cfg):
    where = "" if server(cfg) == DEFAULT_SERVER else f" on the server {server(cfg)}"
    return f"Phone approvals: in the ntfy app, subscribe to {cfg['ask']}{where}."


def command(v):
    """The registry tool: 'on', 'off', 'status', 'new'. One spoken sentence; the topic itself goes on screen."""
    if v == "status":
        s = status()
        if not s["set_up"]:
            return "Phone approvals aren't set up. Say set up my phone."
        show(load())
        return ("Phone approvals are on. The topic is in the full view." if s["on"]
                else "Phone approvals are off. Say phone approvals on.")
    if v == "off":
        turn_off()
        return "Phone approvals are off."
    cfg = turn_on(new=(v == "new"))
    show(cfg)
    return (f"Phone approvals are on{' with a new topic' if v == 'new' else ''}. In the ntfy app, subscribe to the "
            f"topic in the full view. Anything I can't get an answer to here goes to your phone after {after(cfg):.0f} seconds.")


def show(cfg):
    """The subscribe line in the full view (a Mac chip), through the pages' RTVI channel."""
    if not (LOOP and gate.send and cfg.get("ask")):
        return
    msg = {"type": "mac", "action": "phone", "value": "", "result": subscribe_line(cfg)}
    asyncio.run_coroutine_threadsafe(gate.send(msg), LOOP)


# ---------- out to the phone ----------
def payload(rid, q, code, cfg):
    """The ntfy JSON publish body for one request. Holds the one-time code, never the page token."""
    url = f"{server(cfg)}/{cfg['reply']}"
    answers = ("once", "always", "deny") if q.get("can_remember") else ("once", "deny")
    actions = [{"action": "http", "label": LABELS[a], "url": url, "method": "POST", "clear": True,
                "body": json.dumps({"id": rid, "answer": a, "code": code})} for a in answers]
    detail = str(q.get("detail", ""))
    detail = detail if len(detail) <= 160 else detail[:157] + "..."
    return {"topic": cfg["ask"], "title": f"{q.get('unit', 'Ultron')}: {q.get('what', 'Approval')}",
            "message": f"{detail}\nNo answer in {gate.EXPIRES // 60} minutes means no.", "priority": 4,
            "tags": ["lock"], "actions": actions}


def _headers():
    tok = os.getenv("ULTRON_NTFY_TOKEN")  # self-hosted servers with access control; only the Mac sends it
    return {"Authorization": f"Bearer {tok}"} if tok else {}


def post(body, cfg):
    """Publish (blocking; run in a thread). True when the server took it."""
    req = urllib.request.Request(server(cfg) + "/", json.dumps(body).encode(), {"Content-Type": "application/json", **_headers()})
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            return 200 <= r.status < 300
    except OSError as e:
        logger.warning(f"Phone: publish failed: {e}")
        return False


def _open(rid):
    q = gate.REQUESTS.get(rid)
    return q if q and q["answer"] is None and time.monotonic() - q["at"] <= gate.EXPIRES else None


async def to_phone(rid, wait=None):
    """Wait, then send the request to the phone if it is still open."""
    cfg = load()
    await asyncio.sleep(after(cfg) if wait is None else wait)
    q = _open(rid)
    if not q or not is_on(cfg):
        return False
    code = secrets.token_urlsafe(16)  # 128 bits, for this request only
    CODES[rid] = {"code": code, "at": q["at"]}
    ok = await asyncio.to_thread(post, payload(rid, q, code, cfg), cfg)
    logger.info(f"Phone: request {rid} ({q['unit']}: {q['what']}) {'sent' if ok else 'not sent'}")
    return ok


def watch(event, rid):
    """gate.WATCHERS entry: in the loop, never blocks."""
    if event == "done":
        CODES.pop(rid, None)  # a code ends with its request
    elif event == "ask" and is_on():
        t = asyncio.get_running_loop().create_task(to_phone(rid))
        _TASKS.add(t)
        t.add_done_callback(_TASKS.discard)


# ---------- back from the phone ----------
def parse_reply(text):
    """A reply topic message -> (id, answer, code), or None."""
    try:
        d = json.loads(text)
    except (TypeError, ValueError):
        return None
    if not isinstance(d, dict):
        return None
    rid, answer, code = d.get("id"), d.get("answer"), d.get("code")
    if not all(isinstance(x, str) and 0 < len(x) <= 64 for x in (rid, answer, code)) or answer not in LABELS:
        return None
    return rid, answer, code


async def handle(text):
    """One message from the reply topic. 'ok', or why not: 'bad', 'unknown', 'code', 'expired', 'answered'."""
    got = parse_reply(text)
    if not got:
        return "bad"
    rid, answer, code = got
    entry = CODES.get(rid)
    if not entry:
        return "unknown"  # never sent to the phone, already used, or ended
    if not secrets.compare_digest(code, entry["code"]):
        return "code"
    del CODES[rid]  # one use
    if time.monotonic() - entry["at"] > gate.EXPIRES:
        return "expired"
    q = gate.REQUESTS.get(rid)
    if not q or q["answer"] is not None:
        return "answered"  # the page (or voice, or the timeout) got there first
    why = await gate.decide(rid, q["token"], answer, by="phone")
    logger.info(f"Phone: request {rid} answered {answer} from the phone ({why})")
    return why


def stream(url, timeout=90):
    """Lines of the ntfy JSON stream (blocking). ntfy sends a keepalive every 45 s, so a silent minute means a dead line."""
    req = urllib.request.Request(url, headers=_headers())
    with urllib.request.urlopen(req, timeout=timeout) as r:
        for line in r:
            yield line.decode("utf-8", "replace")


def listen(url_for, on_message, stop, open_stream=stream, wait=None):
    """Read the reply topic until stop is set; reconnect with backoff (1, 2, 4 ... 60 s, back to 1 once connected).
    url_for(since) builds the URL; since is the last message id, so nothing sent during a reconnect is lost."""
    wait = wait or stop.wait
    backoff, since = 1, str(int(time.time()))
    while not stop.is_set():
        try:
            for line in open_stream(url_for(since)):
                if stop.is_set():
                    return
                try:
                    ev = json.loads(line)
                except ValueError:
                    continue
                if ev.get("event") == "open":
                    backoff = 1
                elif ev.get("event") == "message":
                    since = ev.get("id") or since
                    on_message(ev.get("message", ""))
        except Exception as e:  # network errors, a server restart, a bad reply: try again later
            logger.warning(f"Phone: reply stream dropped ({e}); again in {backoff} s")
        if stop.is_set():
            return
        wait(backoff)
        backoff = min(backoff * 2, MAX_BACKOFF)


def _listen_start(cfg):
    """(Re)start the reply listener thread for these settings."""
    global _stop, _thread
    _stop.set()
    if LOOP is None:
        return  # not in the server (start() runs it later)
    _stop = stop = threading.Event()
    base = f"{server(cfg)}/{cfg['reply']}/json"
    url_for = lambda since: base + "?" + urllib.parse.urlencode({"since": since})
    on_message = lambda text: asyncio.run_coroutine_threadsafe(handle(text), LOOP)
    _thread = threading.Thread(target=listen, args=(url_for, on_message, stop), daemon=True, name="phone")
    _thread.start()


def start():
    """In the server's loop at startup (bot.py): watch the gate, and listen if phone approvals are on."""
    global LOOP
    LOOP = asyncio.get_running_loop()
    if watch not in gate.WATCHERS:
        gate.WATCHERS.append(watch)
    cfg = load()
    if is_on(cfg):
        _listen_start(cfg)
        logger.info(f"Phone approvals on ({server(cfg)})")


if __name__ == "__main__":  # self-check: no network, no Mac
    import tempfile

    FILE = Path(tempfile.mkdtemp()) / "phone.json"
    os.environ.pop("ULTRON_NTFY_URL", None)
    os.environ.pop("ULTRON_PHONE_AFTER", None)
    started = []
    _listen_start = lambda cfg: started.append(cfg["reply"])

    # setup: topics made once, kept, different, hard to guess; off until set up
    assert not is_on() and status() == {"on": False, "set_up": False, "server": DEFAULT_SERVER, "after": AFTER}
    assert command("status").startswith("Phone approvals aren't set up")
    cfg = turn_on()
    a, r = cfg["ask"], cfg["reply"]
    assert a != r and len(a) == len(r) == 31 and all(c.isalnum() or c in "-_" for c in a + r), cfg
    assert json.loads(FILE.read_text())["ask"] == a and is_on() and started == [r]
    assert turn_on()["ask"] == a  # set up again: same topics
    assert status()["link"] == f"https://ntfy.sh/{a}" and r not in json.dumps(status())
    assert turn_on(new=True)["ask"] != a
    turn_off()
    assert not is_on() and load()["ask"] and command("status") == "Phone approvals are off. Say phone approvals on."
    assert command("on").startswith("Phone approvals are on.") and is_on()
    os.environ["ULTRON_NTFY_URL"] = "https://ntfy.example.org/"
    assert server() == "https://ntfy.example.org" and "on the server https://ntfy.example.org" in subscribe_line(load())
    del os.environ["ULTRON_NTFY_URL"]
    cfg = load()

    async def check():
        pages = []

        async def fake_send(d):
            pages.append(d)
            return True

        gate.send = fake_send
        gate.WATCHERS.append(watch)
        os.environ["ULTRON_PHONE_AFTER"] = "3600"  # the watcher's own sends wait; to_phone(wait=0) sends now
        sent = []
        globals()["post"] = lambda body, cfg: sent.append(body) or True

        # the payload: buttons, the code, no page token
        rid = await gate.ask("Unit 7", "Bash", {"command": "rm -rf build"}, False)
        token = gate.REQUESTS[rid]["token"]
        assert await to_phone(rid, wait=0)
        body, code = sent[-1], CODES[rid]["code"]
        assert body["topic"] == cfg["ask"] and body["title"] == "Unit 7: Run a command" and "Bash rm -rf build" in body["message"]
        assert [x["label"] for x in body["actions"]] == ["Allow once", "Deny"]  # no Always when it can't be remembered
        assert all(x["action"] == "http" and x["method"] == "POST" and x["url"] == f"https://ntfy.sh/{cfg['reply']}"
                   for x in body["actions"])
        assert json.loads(body["actions"][0]["body"]) == {"id": rid, "answer": "once", "code": code}
        assert token not in json.dumps(body) and code != token

        # replies: parsing, wrong code, right code once, reuse
        assert parse_reply("hello") is None and parse_reply('{"id": "x", "answer": "maybe", "code": "c"}') is None
        assert parse_reply('["x"]') is None and parse_reply('{"id": 1, "answer": "once", "code": "c"}') is None
        assert await handle("not json") == "bad"
        assert await handle(json.dumps({"id": rid, "answer": "once", "code": "x" * 22})) == "code"
        assert await handle(json.dumps({"id": "0" * 16, "answer": "once", "code": code})) == "unknown"
        reply = json.dumps({"id": rid, "answer": "once", "code": code})
        assert await handle(reply) == "ok" and await gate.result(rid) == "once" and gate.REQUESTS[rid]["by"] == "phone"
        assert pages[-1] == {"type": "approval_done", "id": rid, "answer": "once", "by": "phone"}
        assert await handle(reply) == "unknown"  # used

        # Always allow only when it can be remembered
        rid = await gate.ask("Unit 8", "WebFetch", {"url": "https://example.com/a"}, True)
        assert await to_phone(rid, wait=0)
        assert [x["label"] for x in sent[-1]["actions"]] == ["Allow once", "Always allow", "Deny"]
        code = CODES[rid]["code"]
        assert await handle(json.dumps({"id": rid, "answer": "always", "code": code})) == "ok" and await gate.result(rid) == "always"

        # answered on the page first: the phone is ignored, and its code ends with the request
        rid = await gate.ask("Unit 9", "Bash", {"command": "mv a b"}, False)
        assert await to_phone(rid, wait=0)
        code = CODES[rid]["code"]
        assert await gate.decide(rid, gate.REQUESTS[rid]["token"], "deny") == "ok"
        assert rid not in CODES and await handle(json.dumps({"id": rid, "answer": "once", "code": code})) == "unknown"
        assert await gate.result(rid) == "deny"
        CODES[rid] = {"code": code, "at": gate.REQUESTS[rid]["at"]}  # even if a code were still about
        assert await handle(json.dumps({"id": rid, "answer": "once", "code": code})) == "answered" and await gate.result(rid) == "deny"

        # answered before the wait was over: nothing goes to the phone
        n = len(sent)
        rid = await gate.ask("Unit 10", "Bash", {"command": "touch x"}, False)
        later = asyncio.create_task(to_phone(rid, wait=0.05))
        await gate.decide(rid, gate.REQUESTS[rid]["token"], "once")
        assert not await later and len(sent) == n and rid not in CODES

        # expiry: an old code is refused, and a request that timed out is never sent
        rid = await gate.ask("Unit 11", "Bash", {"command": "touch y"}, False)
        assert await to_phone(rid, wait=0)
        code = CODES[rid]["code"]
        gate.REQUESTS[rid]["at"] -= gate.EXPIRES + 1
        CODES[rid]["at"] -= gate.EXPIRES + 1
        assert await handle(json.dumps({"id": rid, "answer": "once", "code": code})) == "expired"
        assert await gate.result(rid) == "timeout" and rid not in CODES
        rid = await gate.ask("Unit 12", "Bash", {"command": "touch z"}, False)
        gate.REQUESTS[rid]["at"] -= gate.EXPIRES + 1
        assert not await to_phone(rid, wait=0)

        # the gate's watcher: off means nothing is scheduled; on schedules the send
        for t in list(_TASKS):
            t.cancel()
        await asyncio.gather(*_TASKS, return_exceptions=True)
        await asyncio.sleep(0)
        turn_off()
        rid = await gate.ask("Unit 13", "Bash", {"command": "ls x"}, False)
        assert not _TASKS
        turn_on()
        os.environ["ULTRON_PHONE_AFTER"] = "0"
        n = len(sent)
        rid = await gate.ask("Unit 14", "Bash", {"command": "ls y"}, False)
        assert len(_TASKS) == 1
        await asyncio.gather(*_TASKS)
        assert len(sent) == n + 1 and sent[-1]["title"] == "Unit 14: Run a command" and rid in CODES
        del os.environ["ULTRON_PHONE_AFTER"]

        # a detail is kept short
        q = {"unit": "Unit 1", "what": "Run a command", "detail": "Bash " + "x" * 400, "can_remember": False}
        assert len(payload("r", q, "c", load())["message"].split("\n")[0]) == 160

    asyncio.run(check())

    # reconnect: errors back off 1, 2, 4; a connection that opens resets it; since follows the last message id
    stop, waits, urls, got = threading.Event(), [], [], []
    runs = iter([OSError("down"), OSError("down"), OSError("down"),
                 ['{"event":"open"}', '{"event":"keepalive"}', "junk",
                  '{"event":"message","id":"m1","message":"one"}', '{"event":"message","id":"m2","message":"two"}'],
                 OSError("reset"),
                 ['{"event":"open"}', '{"event":"message","id":"m3","message":"three"}']])

    def fake_stream(url):
        urls.append(url)
        r = next(runs, None)
        if r is None:
            stop.set()
            return iter(())
        if isinstance(r, Exception):
            raise r
        return iter(r)

    listen(lambda since: f"https://ntfy.sh/reply/json?since={since}", got.append, stop, fake_stream, waits.append)
    assert got == ["one", "two", "three"], got
    assert waits == [1, 2, 4, 1, 2, 1], waits  # an open resets the backoff
    assert urls[3].endswith(urls[0].split("since=")[1]) and urls[4].endswith("since=m2") and urls[6].endswith("since=m3"), urls
    waits.clear()
    stop2 = threading.Event()
    listen(lambda s: "u", got.append, stop2, lambda u: (_ for _ in ()).throw(OSError("x")),
           lambda s: waits.append(s) or (len(waits) >= 8 and stop2.set()))
    assert waits == [1, 2, 4, 8, 16, 32, 60, 60], waits  # capped
    print("check ok")
