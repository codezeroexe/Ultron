"""Usage stats (1.3): how Ultron is used, for the full view's STATS card, /api/stats/usage and the voice tool
("how am I using you"). Also the 0.13-beta continue-or-stop test (a)-(e), checked on the real logs.

Read from:
- latency.log (next to this file): one `TURN total 1.21s | ...` line per reply, after loguru's date prefix.
- <state>/usage.json: units started per tier per day (tasks.count_use).
- <state>/requests.jsonl: one line per handled user turn and how it was answered (written by `record` here).
- ~/.strings/log.jsonl: every tool call by units and every Mac action, with the gate's decision.
<state> is ULTRON_STATE_DIR, default ~/.ultron.

How a turn was answered (`how` in requests.jsonl):
    quick    a quick phrase ran a Mac action or tool, no model
    tool     the talker ran one with a [mac: ...] marker
    talker   the talker answered by itself
    script   a task done by a saved script        } written when the task ends, by `record_task`
    local    a task done by a local unit          }
    claude   a task done or tried by a Claude unit (Haiku, Sonnet, Opus) }
    control  sleep, show or hide, a personality switch: logged, but not a request
Answered locally = everything but claude. A bigger tier after the user's yes (squad, legion) is the same request
again: it counts in the models, not as a new request.
"""
import json
import math
import os
import re
import statistics
import time
from collections import Counter
from datetime import date, datetime, timedelta
from pathlib import Path

LATENCY = Path(__file__).parent / "latency.log"
STRINGS = Path.home() / ".strings" / "log.jsonl"
LOCAL_HOW = {"quick", "tool", "talker", "script", "local"}
REQUEST_HOW = LOCAL_HOW | {"claude"}
TASK_HOW = {"script", "local", "claude"}
MODELS = ("script", "local", "haiku", "sonnet", "opus")
# Claude Code's words when the plan's usage limit stops a run ("Claude AI usage limit reached", "5-hour limit reached").
LIMIT = re.compile(r"usage limit|limit reached|hit your (?:usage )?limit|(?:5-hour|weekly|session) limit", re.I)
SAFE = ("read-only tool", "safe command", "write inside workspace", "read-only connector call")  # ran unasked, not changes
APPROVED = ("approved by user", "always allowed by the user")
APPROVAL_SECS = 600  # a Mac approval covers the same action run within this long after it
# The 0.13-beta test (ROADMAP.md)
DAYS_A_WEEK, MEDIAN_SECS, LIMITS_A_WEEK = 5, 1.0, 1
HOLD = 0.02  # "grows or holds": this week's local share may be up to 2 points below last week's
CHECKS = {"a": "used at least 5 days a week", "b": "median reply under 1 s", "c": "no risky action without approval",
          "d": "usage limit hit at most once a week", "e": "share answered locally grows or holds"}
SHORT = {"a": "days used", "b": "reply time", "c": "approvals", "d": "usage limit", "e": "local share"}


def state_dir():
    return Path(os.getenv("ULTRON_STATE_DIR", Path.home() / ".ultron"))


# ---------- writing: one line per handled user turn ----------
def record(how, **fields):
    """Append one handled turn to requests.jsonl. Never raises: stats must not break a turn."""
    try:
        path = state_dir() / "requests.jsonl"
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a") as f:
            f.write(json.dumps({"ts": time.strftime("%Y-%m-%dT%H:%M:%S"), "how": how, **fields}) + "\n")
    except (OSError, TypeError, ValueError):
        pass


def model_name(model):
    """'claude-haiku-4-5-20251001' -> 'haiku'; 'script' and 'local' stay."""
    m = str(model or "").lower()
    return next((k for k in MODELS if k in m), m or "unknown")


def record_task(event):
    """A TaskRunner event. Recorded once, when the task ends (done, failed, or a unit asking for a bigger tier)."""
    if not isinstance(event, dict) or event.get("type") != "task" or event.get("status") not in ("done", "failed", "needs"):
        return
    model, tier = model_name(event.get("model")), event.get("tier", "unit")
    how = model if model in ("script", "local") else "claude"
    hit = how == "claude" and bool(LIMIT.search(f"{event.get('result', '')} {event.get('reason', '')}"))
    record(how, model=model, tier=tier, task=event.get("id"), status=event["status"], followup=tier != "unit",
           **({"limit": True} if hit else {}))


# ---------- reading ----------
def _jsonl(path):
    try:
        lines = Path(path).read_text(errors="replace").splitlines()
    except OSError:
        return []
    rows = []
    for line in lines:
        try:
            row = json.loads(line)
        except ValueError:
            continue
        if isinstance(row, dict):
            rows.append(row)
    return rows


TURN = re.compile(r"^(\d{4}-\d{2}-\d{2})\b.*?TURN total (\d+(?:\.\d+)?)s")


def reply_times(path):
    """{day: [seconds, ...]} from the TURN total lines of latency.log."""
    out = {}
    try:
        with open(path, errors="replace") as f:
            for line in f:
                m = TURN.match(line)
                if m:
                    out.setdefault(m.group(1), []).append(float(m.group(2)))
    except OSError:
        pass
    return out


def usage(path):
    """{day: {"unit": n, "squad": n, "legion": n}} from usage.json."""
    try:
        days = json.loads(Path(path).read_text())
    except (OSError, ValueError):
        return {}
    return {d: v for d, v in days.items() if isinstance(v, dict)} if isinstance(days, dict) else {}


def _ts(s):
    try:
        return datetime.strptime(str(s), "%Y-%m-%dT%H:%M:%S").timestamp()
    except ValueError:
        return None


def _mac_action(row):
    """(action, value) of a Mac row in the Strings log, or None."""
    try:
        inp = json.loads(row.get("input") or "{}")
        return (str(inp["action"]), str(inp["value"]))
    except (ValueError, TypeError, KeyError):
        return None


def mac_asks(action, value):
    """True when this Mac action is a change that asks first, by the live tool registry."""
    try:
        import mac_actions
        import tools  # noqa: F401  registers the tools into mac_actions
        return mac_actions.needs_ask(action, value)
    except Exception:
        return False


def unapproved(rows, asks=mac_asks):
    """Strings log rows of changes that ran without the user's approval.
    Unit tool calls: allowed, but neither on the safe list nor approved (once, or "always").
    Mac actions: a change that asks first (quit an app, Wi-Fi off...) with no approval row ("Mac", written by
    tools.approve) for the same action in the APPROVAL_SECS before it. Each approval covers one run."""
    approvals, bad = [], []  # approvals: [time, (action, value)] not used yet
    for row in rows:
        tool, why, at = row.get("tool"), str(row.get("reason", "")), _ts(row.get("ts"))
        if row.get("decision") != "allow":
            continue
        if tool == "Mac":
            approvals.append((at, _mac_action(row)))
        elif tool == "mac":
            act = _mac_action(row)
            if not act or why.endswith(": rejected") or not asks(*act):
                continue
            ok = next((a for a in approvals if a[1] == act and at and a[0] and 0 <= at - a[0] <= APPROVAL_SECS), None)
            if ok:
                approvals.remove(ok)
            else:
                bad.append(row)
        elif not why.startswith(SAFE + APPROVED):
            bad.append(row)
    return bad


def load(state=None, latency=None, strings=None, asks=mac_asks):
    """Everything the stats need, read once."""
    state = Path(state) if state else state_dir()
    data = {"times": reply_times(latency or LATENCY), "usage": usage(state / "usage.json"),
            "requests": _jsonl(state / "requests.jsonl"), "risky": unapproved(_jsonl(strings or STRINGS), asks)}
    used = set(data["times"]) | {str(r.get("ts", ""))[:10] for r in data["requests"]}
    used |= {d for d, v in data["usage"].items() if any(isinstance(n, int) and n > 0 for n in v.values())}
    data["used"] = {d for d in used if re.fullmatch(r"\d{4}-\d{2}-\d{2}", d)}
    return data


# ---------- numbers ----------
def p90(xs):
    """Nearest-rank 90th percentile of a sorted list."""
    return xs[max(0, math.ceil(0.9 * len(xs)) - 1)] if xs else None


def window(days, data):
    """The numbers for a list of days (ISO dates)."""
    days = set(days)
    times = sorted(t for d in days for t in data["times"].get(d, []))
    reqs = [r for r in data["requests"] if str(r.get("ts", ""))[:10] in days]
    asked = [r for r in reqs if r.get("how") in REQUEST_HOW and not r.get("followup")]
    local = sum(r["how"] in LOCAL_HOW for r in asked)
    tiers = Counter({"unit": 0, "squad": 0, "legion": 0})
    for d in days:
        tiers.update({k: v for k, v in data["usage"].get(d, {}).items() if isinstance(v, int)})
    models = Counter({m: 0 for m in MODELS})
    models.update(model_name(r.get("model")) for r in reqs if r.get("how") in TASK_HOW)
    risky = [r for r in data["risky"] if str(r.get("ts", ""))[:10] in days]
    return {
        "days": len(days), "days_used": len(days & data["used"]),
        "reply": {"median": round(statistics.median(times), 2) if times else None,
                  "p90": round(p90(times), 2) if times else None, "turns": len(times)},
        "requests": len(asked), "local": local, "local_share": round(local / len(asked), 3) if asked else None,
        "how": dict(Counter(r.get("how") for r in reqs)),
        "tiers": dict(tiers), "models": dict(models), "claude_units": sum(models[m] for m in ("haiku", "sonnet", "opus")),
        "unapproved": len(risky),
        "unapproved_last": [{k: r.get(k) for k in ("ts", "unit", "tool", "input", "reason")} for r in risky[-3:]],
        "limit_days": len({str(r.get("ts", ""))[:10] for r in reqs if r.get("limit")}),
    }


def beta(this, last, fortnight, days_of_data):
    """The 0.13-beta continue-or-stop test over the last two weeks: each check passes or not, with its numbers."""
    shares = (last["local_share"], this["local_share"])
    checks = {
        "a": {"pass": this["days_used"] >= DAYS_A_WEEK and last["days_used"] >= DAYS_A_WEEK,
              "days_used": {"last_week": last["days_used"], "this_week": this["days_used"]}},
        "b": {"pass": fortnight["reply"]["median"] is not None and fortnight["reply"]["median"] < MEDIAN_SECS,
              "median": fortnight["reply"]["median"]},
        "c": {"pass": fortnight["unapproved"] == 0, "unapproved": fortnight["unapproved"]},
        "d": {"pass": this["limit_days"] <= LIMITS_A_WEEK and last["limit_days"] <= LIMITS_A_WEEK,
              "limit_hits": {"last_week": last["limit_days"], "this_week": this["limit_days"]}},
        "e": {"pass": None not in shares and shares[1] >= shares[0] - HOLD,
              "local_share": {"last_week": shares[0], "this_week": shares[1]}},
    }
    for k, c in checks.items():
        c["what"] = CHECKS[k]
    return {"pass": all(c["pass"] for c in checks.values()), "checks": checks,
            "days_of_data": days_of_data, "complete": days_of_data >= 14}


def summary(today=None, **where):
    """Today, the last 7 and the last 14 days, and the beta test. `where`: state, latency, strings, asks (tests)."""
    today = today or date.today()
    data = load(**where)
    days = [(today - timedelta(days=i)).isoformat() for i in range(14)]
    this, last, fortnight = window(days[:7], data), window(days[7:], data), window(days, data)
    first = min((d for d in data["used"] if d <= today.isoformat()), default=None)
    seen = (today - date.fromisoformat(first)).days + 1 if first else 0
    return {"date": today.isoformat(), "today": window(days[:1], data), "week": this, "fortnight": fortnight,
            "beta": beta(this, last, fortnight, seen)}


# ---------- the voice tool ----------
def _n(n, word):
    return f"{n} {word}{'' if n == 1 else 's'}"


def spoken(value="", s=None):
    """One or two sentences for "how am I using you" (value "" or "week") or "my stats today" ("today")."""
    s = s or summary()
    w, name = (s["today"], "Today") if value == "today" else (s["week"], "This week")
    if not w["requests"] and not w["reply"]["turns"]:
        return f"Nothing logged {'today' if value == 'today' else 'this week'} yet."
    parts = [f"used {w['days_used']} of 7 days"] if value != "today" else [_n(w["requests"], "request")]
    if w["reply"]["median"] is not None:
        parts.append(f"median reply {w['reply']['median']:.1f} seconds")
    if w["local_share"] is not None:
        parts.append(f"{round(w['local_share'] * 100)} percent answered on the Mac")
    parts.append(f"{_n(w['claude_units'], 'unit')} to Claude")
    parts.append("no risky action without approval" if not w["unapproved"] else
                 f"{_n(w['unapproved'], 'risky action')} without approval")
    line = f"{name}: " + ", ".join(parts) + "."
    b = s["beta"]
    failing = [SHORT[k] for k, c in b["checks"].items() if not c["pass"]]
    if not b["complete"]:
        line += f" Beta test: day {b['days_of_data']} of 14, {5 - len(failing)} of 5 checks passing so far."
    else:
        line += " Beta test: passing." if not failing else f" Beta test: failing on {' and '.join(failing)}."
    return line


if __name__ == "__main__":  # self-check on fake logs; no Mac, no network
    import tempfile
    tmp = Path(tempfile.mkdtemp())
    os.environ["ULTRON_STATE_DIR"] = str(tmp)
    today = date(2026, 10, 25)

    # latency.log: TURN totals by day (plus lines that must be ignored)
    lat = {"2026-10-01": [9.0], "2026-10-12": [0.6], "2026-10-13": [0.8], "2026-10-14": [1.0], "2026-10-15": [0.7],
           "2026-10-16": [0.9], "2026-10-19": [0.5], "2026-10-20": [0.6], "2026-10-22": [1.2, 0.4],
           "2026-10-25": [0.5, 0.9, 1.3, 0.7]}
    lines = [f"{d} 10:00:00.123 | INFO     | __main__:on_push_frame:120 - TURN total {t:.2f}s | turn 0.20 | stt 0.23"
             for d, ts in lat.items() for t in ts]
    lines += ["2026-10-25 10:00:01.000 | INFO     | __main__:on_push_frame:99 - TURN interrupt stop 0.30s",
              "2026-10-25 10:00:02.000 | DEBUG    | pipecat - User-bot LATENCY 0.9", "garbage line"]
    (tmp / "latency.log").write_text("\n".join(lines) + "\n")

    # usage.json: units started per tier (September is outside the 14 days)
    (tmp / "usage.json").write_text(json.dumps({"2026-09-01": {"unit": 50}, "2026-10-14": {"unit": 2},
                                                "2026-10-24": {"unit": 2, "squad": 1}, "2026-10-25": {"unit": 1}}))

    # requests.jsonl, written through record / record_task as the server would
    def at(day, fn, *a, **k):
        real = time.strftime
        time.strftime = lambda fmt, *x: f"{day}T12:00:00"
        try:
            fn(*a, **k)
        finally:
            time.strftime = real
    ev = lambda **k: {"type": "task", "id": 1, "tier": "unit", "model": "haiku", **k}
    for how in ("talker", "talker"):
        at("2026-10-14", record, how)
    at("2026-10-14", record_task, ev(status="done", model="claude-haiku-4-5-20251001", result="Done."))
    at("2026-10-14", record_task, ev(status="done", model="local", result="Found it."))
    at("2026-10-14", record_task, ev(status="running", step="Bash: ls"))  # not an end: not recorded
    for how in ("quick", "tool", "talker", "control"):
        at("2026-10-24", record, how)
    at("2026-10-24", record_task, ev(status="done", model="script"))
    at("2026-10-24", record_task, ev(status="needs", need="squad", reason="30 emails"))
    at("2026-10-24", record_task, ev(status="done", tier="squad", model="claude-sonnet-4-5"))  # after the user's yes
    for how in ("talker", "talker"):
        at("2026-10-25", record, how)
    at("2026-10-25", record_task, ev(status="failed", result="Claude AI usage limit reached|1761400000"))
    rows = _jsonl(tmp / "requests.jsonl")
    assert len(rows) == 14, len(rows)
    assert rows[2]["how"] == "claude" and rows[2]["model"] == "haiku" and rows[3]["how"] == "local"
    assert rows[10]["followup"] and rows[10]["model"] == "sonnet" and rows[-1].get("limit") and not rows[2].get("limit")

    # the Strings log
    def srow(ts, tool, reason, decision="allow", inp=None):
        return {"ts": ts, "unit": "Unit 1" if tool not in ("mac", "Mac") else None, "tool": tool,
                "input": json.dumps(inp or {}), "decision": decision, "reason": reason}
    mac = lambda a, v: {"action": a, "value": v}
    log = [srow("2026-10-01T09:00:00", "Bash", "weird"),  # outside the 14 days
           srow("2026-10-13T08:40:00", "Mac", "approved by user", inp=mac("quit", "Mail")),
           srow("2026-10-13T09:00:00", "mac", "quick action: Quit Mail.", inp=mac("quit", "Mail")),  # 20 min later: bad
           srow("2026-10-24T10:00:00", "Bash", "safe command"),
           srow("2026-10-24T10:01:00", "Bash", "approved by user"),
           srow("2026-10-24T10:01:30", "WebFetch", "always allowed by the user (WebFetch x.io)"),
           srow("2026-10-24T10:02:00", "Bash", "Unit 1 stood down", "deny"),
           srow("2026-10-24T11:00:00", "mac", "quick action: Volume 30.", inp=mac("volume", "30")),
           srow("2026-10-24T11:05:00", "Mac", "approved by user", inp=mac("quit", "Safari")),
           srow("2026-10-24T11:05:02", "mac", "quick action: Quit Safari.", inp=mac("quit", "Safari")),
           srow("2026-10-24T11:06:00", "mac", "quick action: Quit Safari.", inp=mac("quit", "Safari")),  # approval used up: bad
           srow("2026-10-25T09:00:00", "mac", "quick action: rejected", inp=mac("wifi", "off")),
           srow("2026-10-25T09:01:00", "Write", "some new reason")]  # bad
    (tmp / "strings.jsonl").write_text("\n".join(json.dumps(r) for r in log) + "\n")
    asks = lambda a, v: a in ("quit", "wifi") and v != "on"

    s = summary(today, latency=tmp / "latency.log", strings=tmp / "strings.jsonl", asks=asks)
    w, f, t = s["week"], s["fortnight"], s["today"]
    # reply times. Week: 0.4 0.5 0.5 0.6 0.7 0.9 1.2 1.3 -> median 0.65, p90 = 8th of 8 = 1.3.
    # Fortnight: 13 values 0.4 0.5 0.5 0.6 0.6 0.7 0.7 0.8 0.9 0.9 1.0 1.2 1.3 -> median 0.7, p90 = 12th = 1.2.
    assert w["reply"] == {"median": 0.65, "p90": 1.3, "turns": 8}, w["reply"]
    assert f["reply"] == {"median": 0.7, "p90": 1.2, "turns": 13}, f["reply"]
    assert t["reply"] == {"median": 0.8, "p90": 1.3, "turns": 4}, t["reply"]  # 0.5 0.7 0.9 1.3
    # days used: last week 12-16 (5), this week 19, 20, 22, 24 (requests only), 25 (5)
    assert (w["days_used"], f["days_used"], t["days_used"]) == (5, 10, 1), (w["days_used"], f["days_used"])
    # requests: last week 4 (talker x2, haiku, local; 3 local); this week quick, tool, talker, script, haiku (needs),
    # talker x2, haiku (limit) = 8, 6 local (the sonnet follow-up and the control turn don't count)
    assert (w["requests"], w["local"], w["local_share"]) == (8, 6, 0.75), (w["requests"], w["local"])
    assert (f["requests"], f["local"]) == (12, 9) and (t["requests"], t["local"], t["local_share"]) == (3, 2, 0.667)
    assert w["models"] == {"script": 1, "local": 0, "haiku": 2, "sonnet": 1, "opus": 0} and w["claude_units"] == 3, w["models"]
    assert f["models"] == {"script": 1, "local": 1, "haiku": 3, "sonnet": 1, "opus": 0}, f["models"]
    assert w["tiers"] == {"unit": 3, "squad": 1, "legion": 0} and f["tiers"] == {"unit": 5, "squad": 1, "legion": 0}, w["tiers"]
    assert w["how"]["control"] == 1 and w["limit_days"] == 1 and f["limit_days"] == 1
    # unapproved: Quit Mail (10-13, approval too old), the second Quit Safari (10-24), Write (10-25)
    assert (t["unapproved"], w["unapproved"], f["unapproved"]) == (1, 2, 3), (t["unapproved"], w["unapproved"], f["unapproved"])
    assert [r["ts"] for r in f["unapproved_last"]] == ["2026-10-13T09:00:00", "2026-10-24T11:06:00", "2026-10-25T09:01:00"]
    b = s["beta"]["checks"]
    assert b["a"]["pass"] and b["a"]["days_used"] == {"last_week": 5, "this_week": 5}
    assert b["b"]["pass"] and b["b"]["median"] == 0.7
    assert not b["c"]["pass"] and b["c"]["unapproved"] == 3
    assert b["d"]["pass"] and b["d"]["limit_hits"] == {"last_week": 0, "this_week": 1}
    assert b["e"]["pass"] and b["e"]["local_share"] == {"last_week": 0.75, "this_week": 0.75}
    assert not s["beta"]["pass"] and s["beta"]["days_of_data"] == 55 and s["beta"]["complete"]
    said = spoken("", s)
    assert said == ("This week: used 5 of 7 days, median reply 0.7 seconds, 75 percent answered on the Mac, 3 units to "
                    "Claude, 2 risky actions without approval. Beta test: failing on approvals."), said
    assert spoken("today", s).startswith("Today: 3 requests, median reply 0.8 seconds, 67 percent answered on the Mac, 1 unit")

    # the other way for (a), (b), (d), (e): one more limit day, slow replies, a drop in the local share
    at("2026-10-23", record_task, ev(status="failed", result="5-hour limit reached ∙ resets 3pm"))
    with open(tmp / "latency.log", "a") as fh:
        fh.write("".join(f"2026-10-23 09:00:00.000 | INFO | x - TURN total {x}s | turn 0.2\n" for x in (2.0,) * 9))
    s2 = summary(today, latency=tmp / "latency.log", strings=tmp / "strings.jsonl", asks=asks)
    b2 = s2["beta"]["checks"]
    # local share this week 6/9 = 0.667 < 0.75 - 0.02; fortnight median of 22 values (9 at 2.0) = (1.0 + 1.2) / 2
    assert not b2["d"]["pass"] and b2["d"]["limit_hits"]["this_week"] == 2
    assert not b2["e"]["pass"] and b2["e"]["local_share"]["this_week"] == 0.667
    assert b2["a"]["pass"] and b2["a"]["days_used"]["this_week"] == 6
    assert not b2["b"]["pass"] and b2["b"]["median"] == 1.1, b2["b"]
    s3 = summary(today + timedelta(days=7), latency=tmp / "latency.log", strings=tmp / "strings.jsonl", asks=asks)
    assert not s3["beta"]["checks"]["a"]["pass"] and s3["beta"]["checks"]["a"]["days_used"]["this_week"] == 0

    # nothing logged at all
    empty = Path(tempfile.mkdtemp())
    e = summary(today, state=empty, latency=empty / "none.log", strings=empty / "none.jsonl", asks=asks)
    assert e["week"]["reply"]["median"] is None and e["week"]["local_share"] is None and not e["beta"]["pass"]
    assert e["beta"]["days_of_data"] == 0 and spoken("", e) == "Nothing logged this week yet."

    # the real registry: quitting an app asks first, a volume change doesn't
    assert mac_asks("quit", "Safari") and not mac_asks("volume", "30")
    print("check ok")
