#!/usr/bin/env python3
"""Strings: approval gate for every tool call the Claude worker makes (PreToolUse hook).

Allowlist only. A call runs without asking only if it is on the safe list below.
Everything else shows a macOS dialog; only a click on Approve lets it run.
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
from pathlib import Path

WORKSPACE = (Path(__file__).resolve().parents[2] / "files").resolve()  # worker/files: free to write here
LOG = Path.home() / ".strings" / "log.jsonl"
DIALOG_SECS = 120

# WebFetch is not here: a worker fooled by injected text could leak file contents inside a URL.
SAFE_TOOLS = {"Read", "Glob", "Grep", "WebSearch", "TodoWrite", "Task", "Agent", "ToolSearch"}  # ToolSearch only loads tool definitions
SAFE_BASH = {"ls", "pwd", "date", "cal", "whoami", "echo", "head", "tail", "wc", "file", "which",
             "uname", "sw_vers", "uptime", "df", "du", "mdfind", "grep", "cat"}
SHELL_META = re.compile(r"[;&|<>$`(){}\\\n*?~!#]")  # no chaining, redirects, expansion or globbing
SAFE_MCP_VERBS = ("get_", "list_", "search_", "read_", "query_", "find_", "create_draft")


def safe(tool, inp):
    """Return a reason string if the call is safe to run unasked, else None."""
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
        if SHELL_META.search(cmd):
            return None
        try:
            words = shlex.split(cmd)
        except ValueError:
            return None
        return "safe command" if words and words[0] in SAFE_BASH else None
    if tool.startswith("mcp__"):
        verb = tool.split("__")[-1]
        return "read-only connector call" if verb.startswith(SAFE_MCP_VERBS) else None
    return None


def unit_name():
    """The unit running this call (Unit 7, Squad 3, Legion 1), set by the talker in ULTRON_UNIT. Wording only:
    anything that doesn't look like a unit name falls back to "Ultron"."""
    name = os.environ.get("ULTRON_UNIT", "")
    return name if re.fullmatch(r"(Unit|Squad|Legion) \d{1,4}", name) else "Ultron"


def ask_user(tool, inp):
    """Show the call in a dialog. True only if the user clicks Approve in time."""
    if os.environ.get("STRINGS_NO_DIALOG") == "1":
        return False
    detail = json.dumps(inp, indent=1)[:600]
    text = f"{unit_name()} requests permission to run {tool}:\n\n{detail}\n\nApprove only if you asked for this."
    script = [
        "on run argv",
        f'display dialog (item 1 of argv) with title "Strings" buttons {{"Deny", "Approve"}} '
        f'default button "Deny" cancel button "Deny" with icon caution giving up after {DIALOG_SECS}',
        "end run",
    ]
    args = ["osascript"] + [a for line in script for a in ("-e", line)] + [text]  # text passed as data, never as code
    try:
        out = subprocess.run(args, capture_output=True, text=True, timeout=DIALOG_SECS + 10).stdout
    except subprocess.TimeoutExpired:
        return False
    return "button returned:Approve" in out and "gave up:true" not in out


def log(entry):
    LOG.parent.mkdir(exist_ok=True)
    with LOG.open("a") as f:
        f.write(json.dumps(entry) + "\n")


def decide(call):
    tool, inp = call.get("tool_name", ""), call.get("tool_input") or {}
    reason = safe(tool, inp)
    if reason:
        decision = "allow"
    elif ask_user(tool, inp):
        decision, reason = "allow", "approved by user"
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
