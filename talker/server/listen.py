"""Who Ultron answers (0.9.1): in Listening mode a turn is answered only when it is meant for Ultron. Cheapest
check first: any personality's name in the words (the wake word), then the conversation window (about 20 s after
Ultron last spoke, or after a turn that was for it), then the decision layer's "is this meant for the assistant?".
A turn that fails is dropped before the talker sees it; the page is told ("ignored"). A pending approval, typed
text and Conversation mode always pass. Mode in ~/.ultron/listen: "addressed" (default) or "always".
Not here yet: the speaker check (a voiceprint, so other people's voices are dropped)."""
import asyncio
import os
import re
import time
from pathlib import Path

from loguru import logger

from pipecat.frames.frames import BotStartedSpeakingFrame, BotStoppedSpeakingFrame, TranscriptionFrame
from pipecat.processors.frame_processor import FrameProcessor
from pipecat.processors.frameworks.rtvi import RTVIServerMessageFrame

import gate
import router

WINDOW = 20.0  # seconds of follow-ups without the name
FILE = Path(os.getenv("ULTRON_STATE_DIR", Path.home() / ".ultron")) / "listen"
WAKE = re.compile(r"\b(ultron|jarvis|friday)\b", re.I)
ACTIVE = set()  # every session's Addressee; the mic turning on (the user summoned Ultron) opens their windows


def mode():
    try:
        m = FILE.read_text().strip()
    except OSError:
        m = ""
    return m if m in ("addressed", "always") else "addressed"


def set_mode(m):
    FILE.parent.mkdir(parents=True, exist_ok=True)
    FILE.write_text(m)


class Addressee(FrameProcessor):
    """Sits right after speech-to-text: drops turns not meant for Ultron (Listening mode)."""

    def __init__(self, context=None):
        super().__init__()
        self.context = context  # read for Ultron's last reply, as context for the decision
        self.speaking, self.until = False, 0.0
        self.state = None  # "conversation" / "listening", as last sent to the page
        self._close = None
        ACTIVE.add(self)

    async def _show(self, state):
        if state != self.state:
            self.state = state
            await self.push_frame(RTVIServerMessageFrame(data={"type": "listen", "state": state, "mode": mode()}))

    def _open(self):
        """Follow-ups need no name for WINDOW seconds; then back to Listening."""
        self.until = time.monotonic() + WINDOW
        if self._close:
            self._close.cancel()
        self._close = asyncio.get_running_loop().call_later(WINDOW + 0.1, lambda: asyncio.ensure_future(self._expire()))

    async def _expire(self):
        if not self.speaking and time.monotonic() >= self.until:
            await self._show("listening")

    async def summoned(self):
        """The user turned the mic on (⌥ Space, a click): the next turns are for Ultron."""
        self._open()
        await self._show("conversation")

    def _last_reply(self):
        for m in reversed(self.context.get_messages() if self.context else []):
            if m.get("role") == "assistant" and isinstance(m.get("content"), str):
                return m["content"][-200:]
        return ""

    async def process_frame(self, frame, direction):
        await super().process_frame(frame, direction)
        if isinstance(frame, BotStartedSpeakingFrame):
            self.speaking = True
            await self._show("conversation")
        elif isinstance(frame, BotStoppedSpeakingFrame):
            self.speaking = False
            self._open()
        if not isinstance(frame, TranscriptionFrame):
            return await self.push_frame(frame, direction)
        text = frame.text.strip()
        why = ("always" if mode() == "always" else "typed" if frame.user_id == "typed" else "approval" if gate.pending()
               else "name" if WAKE.search(text) else "window" if self.speaking or time.monotonic() < self.until else None)
        if why is None:
            ok, p = await asyncio.to_thread(router.addressed, text, self._last_reply())
            why = f"decided p={p:.2f}" if ok else None
            if not ok:
                logger.info(f"Not for Ultron (p={p:.2f}), dropped: {text!r}")
                await self.push_frame(RTVIServerMessageFrame(data={"type": "ignored", "text": text, "p": round(p, 2)}))
                return
        logger.debug(f"Addressed ({why}): {text!r}")
        self._open()
        await self._show("conversation")
        await self.push_frame(frame, direction)


if __name__ == "__main__":  # self-check with fake frames and a fake decision
    import tempfile
    from pipecat.processors.frame_processor import FrameDirection
    FILE = Path(tempfile.mkdtemp()) / "listen"
    WINDOW = 0.3

    async def main():
        a, out = Addressee(), []
        async def push(f, d=None): out.append(f)
        a.push_frame = push
        decided = []
        router.addressed = lambda text, recent="": (decided.append(text) or ("telly" not in text), 0.9)
        heard = lambda: [f.text for f in out if isinstance(f, TranscriptionFrame)]
        say = lambda t, who="u": a.process_frame(TranscriptionFrame(t, who, "now"), FrameDirection.DOWNSTREAM)
        await say("I watched it on the telly")             # no name, no window: the decision says no
        await say("Ultron, what's the time")                # the name
        await say("and tomorrow's weather")                 # inside the window: no name needed
        await asyncio.sleep(0.45)
        await say("so anyway the telly was on")             # window closed: decided, dropped
        await say("typed telly question", "typed")          # typed: always passes
        gate.REQUESTS["x"] = {"answer": None, "at": time.monotonic()}
        await say("yes")                                     # an approval is up: passes for the voice answer
        gate.REQUESTS.clear()
        await asyncio.sleep(0.45)
        await a.summoned()
        await say("open the telly app")                     # just summoned: window open
        set_mode("always")
        await asyncio.sleep(0.45)
        await say("the telly again")                         # Conversation mode: everything
        assert heard() == ["Ultron, what's the time", "and tomorrow's weather", "typed telly question", "yes", "open the telly app",
                           "the telly again"], heard()
        assert decided == ["I watched it on the telly", "so anyway the telly was on"], decided
        ign = [f.data["text"] for f in out if isinstance(f, RTVIServerMessageFrame) and f.data["type"] == "ignored"]
        assert ign == ["I watched it on the telly", "so anyway the telly was on"], ign
    asyncio.run(main())
    print("check ok")
