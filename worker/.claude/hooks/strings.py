#!/usr/bin/env python3
"""Strings: approval gate for every tool call the Claude worker makes (PreToolUse hook).

Allowlist only. A call runs without asking only if it is on the safe list below (read-only commands), or if it is
a kind the user chose "Always allow" for (only a few low-risk kinds can be remembered; deleting, writing, moving,
sending and settings never are). Everything else shows a macOS dialog; only a click on Allow lets it run.
No answer, a timeout, a crash or STRINGS_NO_DIALOG=1 all mean deny.
Every decision is appended to ~/.strings/log.jsonl.
"""
import json
import os
import re
import shlex
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

WORKSPACE = (Path(__file__).resolve().parents[2] / "files").resolve()  # worker/files: free to write here
LOG = Path.home() / ".strings" / "log.jsonl"
MEMORY = Path(os.environ.get("STRINGS_MEMORY", Path.home() / ".strings" / "always.json"))  # kinds the user said "Always allow" to
DIALOG_SECS = 120

# WebFetch is not here: a worker fooled by injected text could leak file contents inside a URL.
SAFE_TOOLS = {"Read", "Glob", "Grep", "WebSearch", "TodoWrite", "Task", "Agent", "ToolSearch"}  # ToolSearch only loads tool definitions
SAFE_BASH = {"ls", "pwd", "date", "cal", "whoami", "echo", "head", "tail", "wc", "file", "which",
             "uname", "sw_vers", "uptime", "df", "du", "mdfind", "grep", "cat",
             # read-only file and device checks
             "stat", "mdls", "basename", "dirname", "realpath", "id", "hostname", "ps", "vm_stat", "find",
             "pmset", "system_profiler", "sysctl", "diskutil", "networksetup", "defaults", "top", "ioreg"}
# Programs that are read-only only with some arguments: a check per program returns True when the args are safe.
_FIND_BAD = {"-exec", "-execdir", "-ok", "-okdir", "-delete", "-fprint", "-fprint0", "-fprintf", "-fls"}
ARG_CHECK = {
    "find": lambda a: not (_FIND_BAD & set(a)),
    "pmset": lambda a: a[:1] == ["-g"],  # pmset -g [batt|ps|...]: read only; anything else changes power settings
    "sysctl": lambda a: not any(x.startswith("-w") or "=" in x for x in a),
    "diskutil": lambda a: a[:1] in (["list"], ["info"]),
    "networksetup": lambda a: bool(a) and (a[0].startswith("-get") or a[0].startswith("-list")),
    "defaults": lambda a: a[:1] == ["read"],
    "top": lambda a: "-l" in a,  # top -l 1: one snapshot, then exits
}
SHELL_META = re.compile(r"[;&|<>$`(){}\\\n*?~!#]")  # no chaining, redirects, expansion or globbing
# Quoted text is passed to the program as is. Single quotes are always literal; double quotes are literal when they
# hold no $, ` or \. Only such quoted parts may contain * or ? (e.g. find -name '*.dmg'); unquoted they would glob.
QUOTED = re.compile(r"'[^']*'|\"[^\"$`\\]*\"")

# Kinds that can be remembered with "Always allow". Key: what is remembered.
def memory_key(tool, inp):
    """The remembered kind for this call, or None if this kind must always ask."""
    if tool == "WebFetch":
        m = re.match(r"https?://([^/:?#]+)", inp.get("url", ""))
        return f"WebFetch {m.group(1).lower()}" if m else None  # per site
    if tool == "Bash":
        cmd = inp.get("command", "")
        if SHELL_META.search(QUOTED.sub("", cmd)):
            return None
        try:
            words = shlex.split(cmd)
        except ValueError:
            return None
        if words[:1] == ["open"] and "-n" not in words:
            return "Bash open"  # opening apps, files and folders
    return None


def remembered(key):
    try:
        return key in json.loads(MEMORY.read_text())
    except (OSError, ValueError):
        return False


def remember(key):
    try:
        keys = set(json.loads(MEMORY.read_text()))
    except (OSError, ValueError):
        keys = set()
    keys.add(key)
    MEMORY.parent.mkdir(exist_ok=True)
    MEMORY.write_text(json.dumps(sorted(keys), indent=1))
SAFE_MCP_VERBS = ("get_", "list_", "search_", "read_", "query_", "find_", "create_draft")


# Ultron's own state: memory, phone-approval topics, "Always allow" lists. A unit never reads it unasked: the phone
# topic in it could be used to answer approvals, and memory is the user's private profile.
PRIVATE = [Path.home() / ".ultron", Path.home() / ".strings"]
PRIVATE_WORD = re.compile(r"(^|[/~\s'\"=])\.(ultron|strings)(\b|/)")
# ---- 0.18 messages ----
# The Messages history (chat.db, attachments) is the user's private conversations: a unit reads it only when asked.
PRIVATE.append(Path.home() / "Library" / "Messages")
PRIVATE_WORD = re.compile(PRIVATE_WORD.pattern + r"|Library/Messages(\b|/|$)|chat\.db\b", re.I)
# ---- end 0.18 ----


def private(inp):
    """True when any part of the call names Ultron's own state (by name, or a path that resolves inside it)."""
    for v in (inp or {}).values():
        if not isinstance(v, str):
            continue
        if PRIVATE_WORD.search(v):
            return True
        if v.startswith(("/", "~")):
            real = Path(os.path.realpath(Path(v).expanduser()))
            if any(real == p or p in real.parents for p in PRIVATE):
                return True
    return False


def safe(tool, inp):
    """Return a reason string if the call is safe to run unasked, else None."""
    if private(inp):
        return None  # always asks; the user sees exactly what it wants to read
    if tool in SAFE_TOOLS:
        return "read-only tool"
    if tool in ("Write", "Edit", "MultiEdit", "NotebookEdit"):
        path = Path(inp.get("file_path") or inp.get("notebook_path") or "/").expanduser()
        real = Path(os.path.realpath(path))
        if real == WORKSPACE or WORKSPACE in real.parents:
            return "write inside workspace"
        return None
    if tool == "Bash":
        cmd = inp.get("command", "")
        if SHELL_META.search(QUOTED.sub("", cmd)):
            return None
        try:
            words = shlex.split(cmd)
        except ValueError:
            return None
        if not words or words[0] not in SAFE_BASH:
            return None
        check = ARG_CHECK.get(words[0])
        return "safe command" if check is None or check(words[1:]) else None
    if tool.startswith("mcp__"):
        verb = tool.split("__")[-1]
        return "read-only connector call" if verb.startswith(SAFE_MCP_VERBS) else None
    return None


def unit_name():
    """The unit running this call (Unit 7, Squad 3, Legion 1), set by the talker in ULTRON_UNIT. Wording only:
    anything that doesn't look like a unit name falls back to "Ultron"."""
    name = os.environ.get("ULTRON_UNIT", "")
    return name if re.fullmatch(r"(Unit|Squad|Legion) \d{1,4}", name) else "Ultron"


APP = os.environ.get("STRINGS_APP", "http://127.0.0.1:7860")  # the Ultron server; the request shows in the orb bubble
FALLBACK = "fallback"
_NET = urllib.request.build_opener(urllib.request.ProxyHandler({}))  # localhost only: never through a proxy


def ask_app(tool, inp, can_remember):
    """Ask in the Ultron app. "once", "always", None (deny), or FALLBACK when the app isn't there (then the dialog).
    The hook can only ask and read the answer; approving needs a token that only the page receives."""
    body = json.dumps({"unit": unit_name(), "tool": tool, "input": inp, "can_remember": can_remember}).encode()
    try:
        req = urllib.request.Request(APP + "/api/gate/ask", body, {"Content-Type": "application/json"})
        rid = json.load(_NET.open(req, timeout=3))["id"]
    except (OSError, ValueError, KeyError, TypeError):  # server down, no page (503), bad reply
        return FALLBACK
    end = time.monotonic() + DIALOG_SECS + 10
    while time.monotonic() < end:
        time.sleep(0.4)
        try:
            answer = json.load(_NET.open(f"{APP}/api/gate/answer?id={rid}", timeout=3))["answer"]
        except (OSError, ValueError, KeyError, TypeError):
            return None  # it was asked in the app; an error now means no
        if answer is not None:
            return "always" if answer == "always" and can_remember else "once" if answer in ("once", "always") else None
    return None


def ask_user(tool, inp, can_remember=False):
    """Ask the user: in the Ultron app if it's up, else a dialog. Returns "once", "always" or None (deny).
    "always" only when can_remember."""
    if os.environ.get("STRINGS_NO_DIALOG") == "1":
        return None
    answer = ask_app(tool, inp, can_remember)
    if answer != FALLBACK:
        return answer
    detail = json.dumps(inp, indent=1)[:600]
    text = f"{unit_name()} requests permission to run {tool}:\n\n{detail}\n\nApprove only if you asked for this."
    script = [
        "on run argv",
        f'display dialog (item 1 of argv) with title "Strings" buttons '
        + ('{"Deny", "Allow once", "Always allow"}' if can_remember else '{"Deny", "Allow"}')
        + f' default button "Deny" cancel button "Deny" with icon caution giving up after {DIALOG_SECS}',
        "end run",
    ]
    args = ["osascript"] + [a for line in script for a in ("-e", line)] + [text]  # text passed as data, never as code
    try:
        out = subprocess.run(args, capture_output=True, text=True, timeout=DIALOG_SECS + 10).stdout
    except subprocess.TimeoutExpired:
        return None
    if "gave up:true" in out:
        return None
    if can_remember and "button returned:Always allow" in out:
        return "always"
    return "once" if re.search(r"button returned:Allow( once)?(,|$)", out.strip()) else None


def log(entry):
    LOG.parent.mkdir(exist_ok=True)
    with LOG.open("a") as f:
        f.write(json.dumps(entry) + "\n")


def decide(call):
    tool, inp = call.get("tool_name", ""), call.get("tool_input") or {}
    reason, key = safe(tool, inp), memory_key(tool, inp)
    if reason:
        decision = "allow"
    elif key and remembered(key):
        decision, reason = "allow", f"always allowed by the user ({key})"
    elif answer := ask_user(tool, inp, can_remember=bool(key)):
        decision, reason = "allow", "approved by user" + (", always" if answer == "always" else "")
        if answer == "always":
            remember(key)
    else:
        decision, reason = "deny", f"{unit_name()} stood down: not on the safe list and not approved by the user"
    log({"ts": time.strftime("%Y-%m-%dT%H:%M:%S"), "unit": unit_name(), "tool": tool, "input": json.dumps(inp)[:500],
         "decision": decision, "reason": reason})
    return decision, reason


def main():
    try:
        decision, reason = decide(json.load(sys.stdin))
    except Exception as e:  # any bug in the gate blocks the call
        decision, reason = "deny", f"Strings error: {e}"
    print(json.dumps({"hookSpecificOutput": {
        "hookEventName": "PreToolUse", "permissionDecision": decision, "permissionDecisionReason": reason}}))


if __name__ == "__main__":
    main()
