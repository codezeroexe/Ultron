"""Sits between the talker LLM and TTS. Pulls [task: ...] markers out of the talker's reply (so they're
never spoken), starts the task, and feeds the result back when the conversation has a gap.
Also sends mood and task events to the browser over RTVI."""
import asyncio

from loguru import logger

from pipecat.frames.frames import (BotStartedSpeakingFrame, BotStoppedSpeakingFrame, LLMFullResponseEndFrame,
                                   LLMMessagesAppendFrame, LLMTextFrame, StartInterruptionFrame,
                                   UserStartedSpeakingFrame, UserStoppedSpeakingFrame)
from pipecat.processors.frame_processor import FrameDirection, FrameProcessor
from pipecat.processors.frameworks.rtvi import RTVIServerMessageFrame

from tasks import report_message

MOODS = {"calm", "slow", "cold", "amused", "quick"}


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
            elif kind == "task" and value and self.runner:
                tid = self.runner.start(value)
                # The marker never reaches the saved reply, so note it for the talker's memory.
                await self.queue([LLMMessagesAppendFrame(
                    [{"role": "user", "content": f"(Note, not from the user: you started task {tid}: {value})"}],
                    run_llm=False)])

    async def _ui(self, data):
        if self.queue:
            await self.queue([RTVIServerMessageFrame(data=data)])

    async def on_task_event(self, event):
        await self._ui(event)
        if event["status"] in ("done", "failed"):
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
    print("check ok")
