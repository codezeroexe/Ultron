"""Background tasks for the talker: each task is one run of the Claude worker (worker/ask.sh).

The talker keeps talking while tasks run. Progress and results go to `on_event(dict)`:
    {"type": "task", "id": 1, "status": "running", "brief": "...", "step": "Bash: ls ~/Downloads"}
    {"type": "task", "id": 1, "status": "done" | "failed", "brief": "...", "result": "..."}
    {"type": "task", "id": 1, "status": "needs", "brief": "...", "need": "squad", "reason": "..."}
Every event also carries "tier", "name" (Unit 1, Squad 2, Legion 3) and "model".

Tiers keep usage low: every task starts as a Haiku unit. A unit that judges a task too heavy answers
"NEEDS: squad|legion - reason" instead of doing it, and the bigger tier only runs after the user says yes.
"""
import asyncio
import json
import os
import re
from pathlib import Path

from loguru import logger

import memory  # 0.11: facts that touch the job go into the brief
import place

ASK = Path(__file__).resolve().parents[2] / "worker" / "ask.sh"
# tier -> model, max agent turns, time limit (s), subagents allowed
TIERS = {
    "unit": ("haiku", 15, 180, False),
    "squad": ("sonnet", 40, 600, True),
    "legion": ("opus", 80, 1200, True),
}
LOCAL = os.getenv("ULTRON_LOCAL", "1") != "0"  # 0.9.2 local units and scripts first; ULTRON_LOCAL=0 always sends Claude
# {"2026-10-22": {"unit": 3, ...}, ...}: the full view's status bar and the 1.3 stats (the last KEEP_DAYS days)
USAGE = Path(os.getenv("ULTRON_STATE_DIR", Path.home() / ".ultron")) / "usage.json"
KEEP_DAYS = 60


def usage_today():
    from datetime import date
    try:
        return {"unit": 0, "squad": 0, "legion": 0, **json.loads(USAGE.read_text()).get(str(date.today()), {})}
    except (OSError, ValueError):
        return {"unit": 0, "squad": 0, "legion": 0}


def count_use(tier):
    from datetime import date
    today = usage_today()
    today[tier] = today.get(tier, 0) + 1
    try:
        days = json.loads(USAGE.read_text())
        days = days if isinstance(days, dict) else {}
    except (OSError, ValueError):
        days = {}
    days[str(date.today())] = today
    try:
        USAGE.parent.mkdir(parents=True, exist_ok=True)
        USAGE.write_text(json.dumps(dict(sorted(days.items())[-KEEP_DAYS:])))  # ISO dates sort by time
    except OSError:
        pass


NEEDS = re.compile(r"^\W*NEEDS:\s*(squad|legion)\b\W*(.*)", re.I | re.S)


def parse_needs(result):
    """'NEEDS: squad - reason' -> ('squad', 'reason'), else None."""
    m = NEEDS.match(result or "")
    return (m.group(1).lower(), m.group(2).strip() or "it needs more compute") if m else None


def step_label(block):
    """Short human label for one tool call, for the UI."""
    name, inp = block.get("name", "tool"), block.get("input") or {}
    detail = inp.get("command") or inp.get("query") or inp.get("url") or inp.get("file_path") or inp.get("pattern") or ""
    detail = str(detail).replace(str(Path.home()), "~").splitlines()[0] if detail else ""
    short = name.split("__")[-1]
    return f"{short}: {detail}"[:60] if detail else short


OFFLINE = "Offline: no internet connection, so Claude can't be reached and no unit went out."


async def online(host="api.anthropic.com", timeout=2.0):
    """True if Claude's API answers a TCP connect within `timeout` seconds."""
    try:
        _, w = await asyncio.wait_for(asyncio.open_connection(host, 443), timeout)
        w.close()
        return True
    except (OSError, asyncio.TimeoutError):
        return False


class TaskRunner:
    def __init__(self, on_event):
        self.on_event = on_event
        self.next_id = 1
        self.running = {}  # id -> asyncio.Task

    def start(self, brief, tier="unit"):
        tid, self.next_id = self.next_id, self.next_id + 1
        count_use(tier)
        self.running[tid] = asyncio.create_task(self._run(tid, brief, tier))
        return tid

    async def _run(self, tid, brief, tier):
        model, turns, limit, agents = TIERS[tier]
        base = {"type": "task", "id": tid, "brief": brief, "tier": tier, "name": f"{tier.title()} {tid}", "model": model}
        if tier == "unit" and LOCAL and await self._local(tid, brief, base):  # 0.9.2: a script or a local unit did it
            return
        if not await online():  # units need Claude; talking and Mac controls work offline
            self.running.pop(tid, None)
            await self.on_event({**base, "status": "failed", "result": OFFLINE})
            return
        await self.on_event({**base, "status": "running", "step": "starting"})
        env = {**os.environ, "ULTRON_OUT": "stream-json", "ULTRON_MODEL": model, "ULTRON_TURNS": str(turns),
               "ULTRON_UNIT": base["name"]}  # the Strings dialog names the unit asking
        if not agents:
            env["ULTRON_NO_AGENTS"] = "1"
        proc = await asyncio.create_subprocess_exec(
            str(ASK), brief + place.brief_note() + memory.brief_note(brief), stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL, env=env)
        result, ok, used = "The worker stopped without a report.", False, model
        try:
            async with asyncio.timeout(limit):
                async for line in proc.stdout:
                    try:
                        msg = json.loads(line)
                    except ValueError:
                        continue
                    if msg.get("type") == "system" and msg.get("model"):
                        used = msg["model"]
                    elif msg.get("type") == "assistant":
                        for block in msg.get("message", {}).get("content", []):
                            if block.get("type") == "tool_use":
                                await self.on_event({**base, "status": "running", "step": step_label(block)})
                    elif msg.get("type") == "result":
                        result = (msg.get("result") or "").strip() or result
                        ok = not msg.get("is_error")
                        if msg.get("subtype") == "error_max_turns":
                            result, ok = f"It hit its step limit ({turns} steps) before finishing.", False
                await proc.wait()
        except TimeoutError:
            proc.kill()
            result, ok = f"The task took longer than {limit // 60} minutes and was stopped.", False
        except asyncio.CancelledError:
            proc.kill()
            raise
        finally:
            self.running.pop(tid, None)
        logger.info(f"Task {tid} {tier} ran on {used}: {'ok' if ok else 'failed'}")
        need = parse_needs(result) if ok else None
        if need and TIERS[need[0]][0] != model:
            await self.on_event({**base, "model": used, "status": "needs", "need": need[0], "reason": need[1]})
        else:
            await self.on_event({**base, "model": used, "status": "done" if ok else "failed", "result": result})

    async def _local(self, tid, brief, base):
        """A saved script, else a local unit when the decision layer is sure the tools cover the job. True when done
        here; False hands the job to a Claude unit (also offline: then the Claude path says it's offline)."""
        import local
        who = {"model": base["model"]}
        async def step(s):
            await self.on_event({**base, **who, "status": "running", "step": s})
        try:
            script = local.find(brief)
            if script:
                who["model"] = "script"
                await self.on_event({**base, "model": "script", "status": "running", "step": "saved script"})
                ok, report = await local.run_script(script, step, base["name"])
                if ok:
                    self.running.pop(tid, None)
                    await self.on_event({**base, "model": "script", "status": "done", "result": report})
                    return True
                logger.info(f"Task {tid}: script failed ({report}), trying again")
            fits, p = await asyncio.to_thread(local.fits, brief)
            logger.info(f"Task {tid}: local tools {'cover' if fits else 'do not cover'} it (p={p:.2f})")
            if not fits:
                return False
            who["model"] = "local"
            await self.on_event({**base, "model": "local", "status": "running", "step": "local unit"})
            ok, report, steps = await local.run_unit(brief, step, base["name"])
            if not ok:
                logger.info(f"Task {tid}: local unit gave up ({report}) after {len(steps)} steps, Claude takes it")
                return False
            if local.save(brief, steps):
                logger.info(f"Task {tid}: saved as a script ({len(steps)} steps)")
            self.running.pop(tid, None)
            await self.on_event({**base, "model": "local", "status": "done", "result": report})
            return True
        except Exception as e:
            logger.warning(f"Task {tid}: local path failed ({e}), Claude takes it")
            return False

    def cancel_all(self):
        for t in self.running.values():
            t.cancel()


def report_message(event):
    """The message the talker gets when a task ends."""
    if event["status"] == "needs":
        size = "a squad (more compute)" if event["need"] == "squad" else "the full Legion (heavy compute)"
        return (f"TASK REPORT (task {event['id']}, needs approval): {event['name']} did not start the job. "
                f"It says this needs {size}: {event['reason']}\n\n"
                "(Instruction, not from the user: tell the user in one or two short sentences, in character, and ask whether "
                f"to authorize it. If and only if the user then clearly says yes, add [approve: {event['id']}] at the end of "
                "your reply. Never add it on your own. No task marker.)")
    return (f"TASK REPORT (task {event['id']}, {event['status']}): {event['result']}\n\n"
            "(Instruction, not from the user: tell the user this result now in one or two short sentences, in character, "
            "keeping the key facts: names, numbers, what was denied. Don't add facts that aren't in the report. No task marker.)")


if __name__ == "__main__":  # self-check: offline parsing, then one real, safe task through the worker and the Strings gate
    import sys
    assert parse_needs("NEEDS: squad - comparing 30 emails") == ("squad", "comparing 30 emails")
    assert parse_needs("needs: Legion — big refactor") == ("legion", "big refactor")
    assert parse_needs("NEEDS: squad") == ("squad", "it needs more compute")
    assert parse_needs("The biggest file is x. It needs: nothing.") is None
    assert parse_needs("") is None
    assert all(TIERS[t][0] for t in ("unit", "squad", "legion")) and TIERS["unit"] == ("haiku", 15, 180, False)
    msg = report_message({"id": 2, "status": "needs", "name": "Unit 2", "need": "squad", "reason": "big"})
    assert "[approve: 2]" in msg and "squad" in msg
    if "--offline" in sys.argv:
        print("check ok (offline)")
        sys.exit()

    async def main():
        events = []

        async def on_event(e):
            events.append(e)
            print(e)

        runner = TaskRunner(on_event)
        runner.start("What is today's date? Run the date command once.")
        while runner.running:
            await asyncio.sleep(0.5)
        assert events[-1]["status"] == "done", events[-1]
        assert any(e.get("step", "").startswith("Bash") for e in events), "expected a Bash step"
        assert "2026" in events[-1]["result"], events[-1]["result"]
        assert "haiku" in events[-1]["model"], events[-1]["model"]  # cheapest tier unless the user approves more
        print("check ok")

    asyncio.run(main())
