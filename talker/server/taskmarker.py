"""Sits between the talker LLM and TTS. Pulls [task: ...] markers out of the talker's reply (so they're
never spoken), starts the task, and feeds the result back when the conversation has a gap.
Also sends mood and task events to the browser over RTVI."""
import asyncio

from loguru import logger

from pipecat.frames.frames import (BotStartedSpeakingFrame, BotStoppedSpeakingFrame, LLMFullResponseEndFrame,
                                   LLMMessagesAppendFrame, LLMTextFrame, UserStartedSpeakingFrame,
                                   UserStoppedSpeakingFrame)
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

    async def _report(self, event):
        waited = 0
        for _ in range(150):  # wait for a gap in the conversation, at most 30 s
            if not (self.bot_speaking or self.user_speaking):
                break
            await asyncio.sleep(0.2)
            waited += 0.2
        logger.info(f"Task {event['id']} report after {waited:.1f}s wait (bot={self.bot_speaking} user={self.user_speaking})")
        await asyncio.sleep(0.4)
        await self.queue([LLMMessagesAppendFrame([{"role": "user", "content": report_message(event)}], run_llm=True)])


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
    print("check ok")
