"""The conversation log (0.11): every finished turn goes to ~/.ultron/conversations/YYYY-MM-DD.jsonl (memory.log_turn),
so the overnight learning can read the day and habits can be noticed.
Two small processors share one TurnLog:
    TurnLog.ear  right after the Addressee: hears the user's words (only turns meant for Ultron)
    TurnLog      right after the TaskMarker: hears what Ultron says (talker text with markers removed, spoken lines
                 from quick actions) and which tool ran (the "mac" messages to the page)
A turn is written when the talker's reply ends, when a quick action's line is spoken, or when the next turn starts.
Replies with no user turn (task reports, timers) are not logged: they say nothing about the user."""
import re
import time

from pipecat.frames.frames import (LLMFullResponseEndFrame, LLMFullResponseStartFrame, LLMTextFrame, StartInterruptionFrame,
                                   TranscriptionFrame, TTSSpeakFrame)
from pipecat.processors.frame_processor import FrameProcessor
from pipecat.processors.frameworks.rtvi import RTVIServerMessageFrame

import memory
import personality

QUICK_SECS = 30  # a spoken line outside a talker reply belongs to the user's turn only this soon after it
TAG = re.compile(r"^\s*\[\w+\]\s*")  # "[quick] Volume 30." -> "Volume 30."


class _Ear(FrameProcessor):
    def __init__(self, log):
        super().__init__()
        self.log = log

    async def process_frame(self, frame, direction):
        await super().process_frame(frame, direction)
        if isinstance(frame, TranscriptionFrame) and frame.text.strip():
            self.log.heard(frame.text)
        await self.push_frame(frame, direction)


class TurnLog(FrameProcessor):
    def __init__(self, write=None):
        super().__init__()
        self.write = write or memory.log_turn
        self.ear = _Ear(self)
        self.user, self.at, self.reply, self.tool = None, 0.0, "", None
        self.in_reply = False  # between the talker's response start and end

    def heard(self, text):
        self.flush()  # the previous turn is over
        self.user, self.at, self.reply, self.tool = text.strip(), time.monotonic(), "", None

    def flush(self):
        """Write the open turn, if any (also called when the page disconnects)."""
        if self.user:
            try:
                self.write(self.user, re.sub(r"\s+", " ", self.reply).strip(), personality.current(), self.tool)
            except Exception:
                pass  # the log must never break a conversation
        self.user, self.reply, self.tool = None, "", None

    async def process_frame(self, frame, direction):
        await super().process_frame(frame, direction)
        if isinstance(frame, LLMFullResponseStartFrame):
            self.in_reply = True
        elif isinstance(frame, LLMTextFrame) and self.user:
            self.reply += frame.text  # streamed pieces: joined as they come
        elif isinstance(frame, LLMFullResponseEndFrame):
            self.in_reply = False
            self.flush()
        elif isinstance(frame, StartInterruptionFrame):
            self.in_reply = False  # the reply was cut; the turn is written when the next one starts
        elif isinstance(frame, RTVIServerMessageFrame) and isinstance(frame.data, dict) and frame.data.get("type") == "mac":
            if self.user and not self.tool:
                self.tool = f"{frame.data.get('action')} {frame.data.get('value', '')}".strip()
        elif isinstance(frame, TTSSpeakFrame) and self.user:
            if self.in_reply:
                self.reply += " " + TAG.sub("", frame.text)
            elif time.monotonic() - self.at < QUICK_SECS:  # a quick action's line: that is the whole reply
                self.reply += " " + TAG.sub("", frame.text)
                self.flush()
        await self.push_frame(frame, direction)


if __name__ == "__main__":  # self-check with fake frames
    import asyncio
    from pipecat.processors.frame_processor import FrameDirection

    async def main():
        rows = []
        log = TurnLog(write=lambda u, r, who, tool=None: rows.append((u, r, tool)))
        async def drop(f, d=None): pass
        log.push_frame = log.ear.push_frame = drop
        log._start_interruption = log.stop_all_metrics = lambda: drop(None)  # no running pipeline here
        down = FrameDirection.DOWNSTREAM
        async def user(t): await log.ear.process_frame(TranscriptionFrame(t, "u", "now"), down)
        async def bot(*frames):
            for f in frames:
                await log.process_frame(f, down)
        # a talker turn, with a marker that ran a tool and its spoken result
        await user("Hey Ultron, I'm Sree, how's the weather?")
        await bot(LLMFullResponseStartFrame(), LLMTextFrame("Nice to meet"), LLMTextFrame(" you, Sr"), LLMTextFrame("ee. Checking."),
                  RTVIServerMessageFrame(data={"type": "mac", "action": "weather", "value": "today", "result": "Sunny."}),
                  TTSSpeakFrame("[quick] Sunny, 24."), LLMFullResponseEndFrame())
        # a quick action (no talker): the spoken line ends the turn
        await user("volume 30")
        await bot(RTVIServerMessageFrame(data={"type": "mac", "action": "volume", "value": "30", "result": "Volume 30."}),
                  TTSSpeakFrame("[quick] Volume 30."))
        # a task report later: no user turn, not logged
        await bot(LLMFullResponseStartFrame(), LLMTextFrame("Unit 1 found it."), LLMFullResponseEndFrame())
        # an interrupted reply, written when the next turn starts; then a turn left open, written on disconnect
        await user("tell me a long story")
        await bot(LLMFullResponseStartFrame(), LLMTextFrame("Once upon"), StartInterruptionFrame())
        await user("switch to friday")
        log.flush()
        assert rows == [("Hey Ultron, I'm Sree, how's the weather?", "Nice to meet you, Sree. Checking. Sunny, 24.", "weather today"),
                        ("volume 30", "Volume 30.", "volume 30"), ("tell me a long story", "Once upon", None),
                        ("switch to friday", "", None)], rows

    asyncio.run(main())
    print("check ok")
