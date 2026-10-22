"""Sits between the talker LLM and TTS. Pulls [task: ...] markers out of the talker's reply (so they're
never spoken), starts the task, and feeds the result back when the conversation has a gap.
Also sends mood and task events to the browser over RTVI."""
import asyncio
import re
import time

from loguru import logger

from pipecat.frames.frames import (BotStartedSpeakingFrame, BotStoppedSpeakingFrame, LLMFullResponseEndFrame,
                                   LLMMessagesAppendFrame, LLMTextFrame, StartInterruptionFrame,
                                   UserStartedSpeakingFrame, UserStoppedSpeakingFrame)
from pipecat.processors.frame_processor import FrameDirection, FrameProcessor
from pipecat.processors.frameworks.rtvi import RTVIServerMessageFrame

from tasks import report_message

MOODS = {"calm", "slow", "cold", "amused", "quick"}
PARK_SECS = 120  # an unanswered request for a bigger tier expires after this
YES = re.compile(r"\b(yes|yeah|yep|yup|sure|ok(ay)?|go ahead|do it|approved?|authori[sz]ed?|send (it|them|a squad|the legion)|proceed)\b", re.I)
NO = re.compile(r"\b(no|nope|don'?t|do not|not|stop|cancel|wait|never)\b", re.I)


def user_said_yes(text):
    """The approval guard: a clear yes with no no. The talker's [approve] marker only counts when this holds."""
    return bool(text and YES.search(text) and not NO.search(text))


def last_user_words(messages):
    """The user's own last utterance, skipping notes and reports this code injected."""
    for m in reversed(messages):
        c = m.get("content")
        if m.get("role") == "user" and isinstance(c, str) and not c.startswith(("(Note", "TASK REPORT")):
            return c
    return ""


class MarkerFilter:
    """Character-level filter: returns speakable text and collects bracket contents. Survives markers split
    across streamed chunks."""

    def __init__(self):
        self.buf = None  # text inside an open "[", or None

    def feed(self, text):
        out, found = "", []
        for ch in text:
            if self.buf is None:
                if ch == "[":
                    self.buf = ""
                else:
                    out += ch
            elif ch == "]":
                content, self.buf = self.buf.strip(), None
                if content.lower().startswith("task:"):
                    found.append(("task", content[5:].strip()))
                elif content.lower().startswith("approve:"):
                    found.append(("approve", content[8:].strip()))
                else:
                    out += f"[{content}]"  # mood tags go on to TTS, which uses and strips them
                    if content.lower() in MOODS:
                        found.append(("mood", content.lower()))
            else:
                self.buf += ch
                if len(self.buf) > 600:  # never a marker; give it back
                    out, self.buf = out + "[" + self.buf, None
        return out, found

    def end(self):
        """Reply finished. An unclosed task marker (reply cut off) still counts; other text is returned."""
        buf, self.buf = self.buf, None
        if buf is None:
            return "", []
        if buf.strip().lower().startswith("task:"):
            return "", [("task", buf.strip()[5:].strip())]
        return "[" + buf, []


class TaskMarker(FrameProcessor):
    def __init__(self):
        super().__init__()
        self.filter = MarkerFilter()
        self.runner = None  # TaskRunner, set by bot.py
        self.context = None  # LLM context, set by bot.py; read for the approval guard
        self.parked = {}  # task id -> (needs event, time parked): waiting for the user's yes
        self.queue = None  # PipelineTask.queue_frames, set by bot.py
        self.bot_speaking = self.user_speaking = False
        self.spoke, self.cut = asyncio.Event(), asyncio.Event()  # since the last report run: bot spoke / run interrupted

    async def process_frame(self, frame, direction):
        await super().process_frame(frame, direction)
        if isinstance(frame, LLMTextFrame):
            text, found = self.filter.feed(frame.text)
            await self._handle(found)
            if text:
                await self.push_frame(LLMTextFrame(text), direction)
            return
        if isinstance(frame, LLMFullResponseEndFrame):
            text, found = self.filter.end()
            await self._handle(found)
            if text:
                await self.push_frame(LLMTextFrame(text), direction)
        elif isinstance(frame, BotStartedSpeakingFrame):
            self.bot_speaking = True
            self.spoke.set()
        elif isinstance(frame, StartInterruptionFrame):
            self.cut.set()
        elif isinstance(frame, BotStoppedSpeakingFrame):
            self.bot_speaking = False
        elif isinstance(frame, UserStartedSpeakingFrame):
            self.user_speaking = True
        elif isinstance(frame, UserStoppedSpeakingFrame):
            self.user_speaking = False
        await self.push_frame(frame, direction)

    async def _handle(self, found):
        for kind, value in found:
            if kind == "mood":
                await self._ui({"type": "mood", "mood": value})
            elif kind == "approve":
                await self._approve(value)
            elif kind == "task" and value and self.runner:
                tid = self.runner.start(value)
                # The marker never reaches the saved reply, so note it for the talker's memory.
                await self.queue([LLMMessagesAppendFrame(
                    [{"role": "user", "content": f"(Note, not from the user: you started task {tid}: {value})"}],
                    run_llm=False)])

    async def _approve(self, value):
        """Run a parked task on the bigger tier, but only if the user themself just said yes."""
        tid = int(value) if value.isdigit() else None
        ev, at = self.parked.get(tid, (None, 0))
        if not ev or time.monotonic() - at > PARK_SECS:
            logger.info(f"Approve {value!r} ignored: nothing parked")
            return
        said = last_user_words(self.context.get_messages()) if self.context else ""
        if not user_said_yes(said):
            logger.warning(f"Approve {tid} ignored: the user's last words were not a clear yes ({said!r})")
            return
        del self.parked[tid]
        new = self.runner.start(ev["brief"], ev["need"])
        logger.info(f"Task {tid} approved for {ev['need']} as task {new}")
        await self._ui({**ev, "status": "approved"})

    async def _ui(self, data):
        if self.queue:
            await self.queue([RTVIServerMessageFrame(data=data)])

    async def on_task_event(self, event):
        await self._ui(event)
        if event["status"] == "needs":
            self.parked[event["id"]] = (event, time.monotonic())
        if event["status"] in ("done", "failed", "needs"):
            asyncio.create_task(self._report(event))

    async def _quiet(self, settle=0.8, limit=30):
        """Wait until neither side has spoken for `settle` s (at most `limit` s); returns the seconds waited."""
        waited = quiet = 0
        while quiet < settle and waited < limit:
            quiet = 0 if (self.bot_speaking or self.user_speaking) else quiet + 0.1
            await asyncio.sleep(0.1)
            waited += 0.1
        return waited

    async def _report(self, event, tries=5, timeout=15):
        """Have the talker announce the result in a quiet moment. Room noise or the user cutting in can interrupt
        the run before a word is spoken; the report is still in the context then, so just run the LLM again."""
        messages = [{"role": "user", "content": report_message(event)}]
        for attempt in range(tries):
            waited = await self._quiet()
            logger.info(f"Task {event['id']} report try {attempt + 1} after {waited:.1f}s wait "
                        f"(bot={self.bot_speaking} user={self.user_speaking})")
            self.spoke.clear()
            self.cut.clear()
            await self.queue([LLMMessagesAppendFrame(messages, run_llm=True)])
            messages = []  # already in the context; a retry only re-runs the LLM
            waiters = [asyncio.ensure_future(e.wait()) for e in (self.spoke, self.cut)]
            await asyncio.wait(waiters, timeout=timeout, return_when=asyncio.FIRST_COMPLETED)
            for w in waiters:
                w.cancel()
            if self.spoke.is_set() or not self.cut.is_set():
                return  # (partly) spoken, or the LLM said nothing: don't repeat it
            logger.info(f"Task {event['id']} report interrupted before any speech, will retry")


if __name__ == "__main__":  # self-check for the marker filter
    f = MarkerFilter()
    chunks = ["[quick] On", " it. [ta", "sk: Find the big", "gest file in ~/Downloads.]", ""]
    out, found = "", []
    for c in chunks:
        o, fd = f.feed(c)
        out, found = out + o, found + fd
    assert out == "[quick] On it. ", repr(out)
    assert found == [("mood", "quick"), ("task", "Find the biggest file in ~/Downloads.")], found
    o, fd = f.feed("[cold] Fine. [task: cut off mid")
    o2, fd2 = f.end()
    assert o == "[cold] Fine. " and fd2 == [("task", "cut off mid")], (o, fd2)
    o, fd = f.feed("a [note] b")
    assert o == "a [note] b" and fd == [], o

    async def report_check():  # report is retried after an interruption, and not repeated once spoken
        tm, sent = TaskMarker(), []

        async def queue(frames):
            sent.append(frames[0])
            if len(sent) == 1:  # first run: a user cuts in before anything is spoken
                tm.user_speaking = True
                tm.cut.set()
                asyncio.get_running_loop().call_later(0.3, setattr, tm, "user_speaking", False)
            elif len(sent) == 2:  # retry: the bot speaks
                tm.spoke.set()

        tm.queue = queue
        await tm._report({"id": 1, "status": "done", "result": "x"})
        assert len(sent) == 2, len(sent)
        assert sent[0].messages and not sent[1].messages and sent[1].run_llm  # retry doesn't duplicate the report

    asyncio.run(report_check())

    # Approval guard: [approve: N] only runs a parked task when the user's own last words are a clear yes.
    for said, ok in [("yes", True), ("Yeah, go ahead.", True), ("authorize it", True), ("no", False),
                     ("don't do that", False), ("yes, actually no wait", False), ("what's the weather", False), ("", False)]:
        assert user_said_yes(said) == ok, said
    msgs = [{"role": "user", "content": "yes"}, {"role": "user", "content": "TASK REPORT (task 1, needs approval): x"}]
    assert last_user_words(msgs) == "yes"

    async def approve_check():
        class Ctx:
            msgs = []
            def get_messages(self): return self.msgs
        class Runner:
            started = []
            def start(self, brief, tier="unit"): self.started.append((brief, tier)); return 9
        async def queue(frames): pass
        tm, ctx, runner = TaskMarker(), Ctx(), Runner()
        tm.context, tm.runner, tm.queue = ctx, runner, queue
        ev = {"type": "task", "id": 3, "brief": "refactor", "status": "needs", "need": "squad", "reason": "big",
              "tier": "unit", "name": "Unit 3", "model": "haiku"}
        tm.parked[3] = (ev, time.monotonic())
        ctx.msgs = [{"role": "user", "content": "no, leave it"}]
        await tm._handle([("approve", "3")])  # the talker approves on its own: ignored
        assert runner.started == [] and 3 in tm.parked
        ctx.msgs = [{"role": "user", "content": "Yes, send a squad."}]
        await tm._handle([("approve", "4")])  # wrong id: ignored
        assert runner.started == []
        await tm._handle([("approve", "3")])
        assert runner.started == [("refactor", "squad")] and 3 not in tm.parked
        await tm._handle([("approve", "3")])  # one yes runs it once
        assert len(runner.started) == 1

    asyncio.run(approve_check())
    f = MarkerFilter()
    assert f.feed("[calm] Done. [approve: 3]") == ("[calm] Done. ", [("mood", "calm"), ("approve", "3")])
    print("check ok")
