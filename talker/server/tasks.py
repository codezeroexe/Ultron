"""Background tasks for the talker: each task is one run of the Claude worker (worker/ask.sh).

The talker keeps talking while tasks run. Progress and results go to `on_event(dict)`:
    {"type": "task", "id": 1, "status": "running", "brief": "...", "step": "Bash: ls ~/Downloads"}
    {"type": "task", "id": 1, "status": "done" | "failed", "brief": "...", "result": "..."}
"""
import asyncio
import json
import os
from pathlib import Path

ASK = Path(__file__).resolve().parents[2] / "worker" / "ask.sh"
TIMEOUT = 600  # ponytail: one fixed limit; per-task limits if long jobs (big downloads) ever need them


def step_label(block):
    """Short human label for one tool call, for the UI."""
    name, inp = block.get("name", "tool"), block.get("input") or {}
    detail = inp.get("command") or inp.get("query") or inp.get("url") or inp.get("file_path") or inp.get("pattern") or ""
    detail = str(detail).replace(str(Path.home()), "~").splitlines()[0] if detail else ""
    short = name.split("__")[-1]
    return f"{short}: {detail}"[:60] if detail else short


class TaskRunner:
    def __init__(self, on_event):
        self.on_event = on_event
        self.next_id = 1
        self.running = {}  # id -> asyncio.Task

    def start(self, brief):
        tid, self.next_id = self.next_id, self.next_id + 1
        self.running[tid] = asyncio.create_task(self._run(tid, brief))
        return tid

    async def _run(self, tid, brief):
        base = {"type": "task", "id": tid, "brief": brief}
        await self.on_event({**base, "status": "running", "step": "starting"})
        proc = await asyncio.create_subprocess_exec(
            str(ASK), brief, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL,
            env={**os.environ, "ULTRON_OUT": "stream-json"})
        result, ok = "The worker stopped without a report.", False
        try:
            async with asyncio.timeout(TIMEOUT):
                async for line in proc.stdout:
                    try:
                        msg = json.loads(line)
                    except ValueError:
                        continue
                    if msg.get("type") == "assistant":
                        for block in msg.get("message", {}).get("content", []):
                            if block.get("type") == "tool_use":
                                await self.on_event({**base, "status": "running", "step": step_label(block)})
                    elif msg.get("type") == "result":
                        result = (msg.get("result") or "").strip() or result
                        ok = not msg.get("is_error")
                await proc.wait()
        except TimeoutError:
            proc.kill()
            result, ok = f"The task took longer than {TIMEOUT // 60} minutes and was stopped.", False
        except asyncio.CancelledError:
            proc.kill()
            raise
        finally:
            self.running.pop(tid, None)
        await self.on_event({**base, "status": "done" if ok else "failed", "result": result})

    def cancel_all(self):
        for t in self.running.values():
            t.cancel()


def report_message(event):
    """The message the talker gets when a task ends."""
    return (f"TASK REPORT (task {event['id']}, {event['status']}): {event['result']}\n\n"
            "(Instruction, not from the user: tell the user this result now in one or two short sentences, in character, "
            "keeping the key facts: names, numbers, what was denied. Don't add facts that aren't in the report. No task marker.)")


if __name__ == "__main__":  # self-check: runs one real, safe task through the worker and the Strings gate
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
        print("check ok")

    asyncio.run(main())
