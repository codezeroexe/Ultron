#
# Process-isolated MLX TTS service
# Uses a separate process to avoid Metal threading conflicts on Apple Silicon.
# Qwen3-TTS runs from its own env (talker/tts/.venv) because it needs newer packages than the bot.
#

import asyncio
import base64
import itertools
import json
import queue
import subprocess
import sys
import threading
from pathlib import Path
from typing import AsyncGenerator, Optional

from loguru import logger

from pipecat.frames.frames import (
    ErrorFrame,
    Frame,
    TTSAudioRawFrame,
    TTSStartedFrame,
    TTSStoppedFrame,
)
from pipecat.processors.frameworks.rtvi import RTVIServerMessageFrame
from pipecat.services.tts_service import TTSService
from pipecat.utils.tracing.service_decorators import traced_tts

HERE = Path(__file__).parent
TTS_ENV = HERE.parent / "tts"
INIT_TIMEOUT = 120.0  # model load + warm-up
CHUNK_TIMEOUT = 30.0  # max wait between streamed chunks


class TTSMLXIsolated(TTSService):
    """TTS in a worker subprocess. Workers reply with JSON lines; streaming workers send many "chunk" lines."""

    def __init__(
        self,
        *,
        model: str = "mlx-community/Kokoro-82M-bf16",
        voice: Optional[str] = "af_heart",
        sample_rate: int = 24000,
        **kwargs,
    ):
        super().__init__(sample_rate=sample_rate, **kwargs)
        self._model_name = model
        self._voice = voice
        self._depth = None  # pitch offset in semitones for the voice; None: the worker's default
        self._process = None
        self._lines: "queue.Queue[Optional[dict]]" = queue.Queue()
        self._ids = itertools.count(1)
        self._initialized = False
        self._settings = {"model": model, "voice": voice, "sample_rate": sample_rate}

    def _worker_cmd(self) -> list:
        if "Qwen3-TTS" in self._model_name:
            return [str(TTS_ENV / ".venv" / "bin" / "python"), str(TTS_ENV / "qwen_worker.py")]
        script = "marvis_worker.py" if self._model_name.startswith("Marvis-AI") else "kokoro_worker.py"
        return [sys.executable, str(HERE / script)]

    def _start_worker(self):
        cmd = self._worker_cmd()
        self._process = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
        self._lines = queue.Queue()
        threading.Thread(target=self._pump, args=(self._process, self._lines), daemon=True).start()
        logger.info(f"Started TTS worker {cmd[-1]} (pid {self._process.pid})")

    @staticmethod
    def _pump(process, lines):
        """Reader thread: worker stdout lines -> queue. None marks worker exit."""
        for line in process.stdout:
            try:
                lines.put(json.loads(line))
            except json.JSONDecodeError:
                logger.warning(f"TTS worker non-JSON output: {line.strip()[:200]}")
        lines.put(None)

    def _write(self, command: dict):
        if not self._process or self._process.poll() is not None:
            self._start_worker()
        self._process.stdin.write(json.dumps(command) + "\n")
        self._process.stdin.flush()

    async def _read(self, timeout: float) -> dict:
        # Poll instead of a blocking get in a thread: a cancelled read must not swallow the next message.
        loop = asyncio.get_running_loop()
        deadline = loop.time() + timeout
        while True:
            try:
                msg = self._lines.get_nowait()
                break
            except queue.Empty:
                if loop.time() > deadline:
                    raise RuntimeError(f"TTS worker silent for {timeout:.0f}s")
                await asyncio.sleep(0.005)
        if msg is None:
            raise RuntimeError("TTS worker exited")
        return msg

    def alive(self) -> bool:
        """The worker process is running (health.py reports it; a dead one starts again on the next sentence)."""
        return bool(self._process and self._process.poll() is None)

    async def _initialize_if_needed(self) -> bool:
        if self._initialized and self.alive():
            return True
        if self._initialized:  # the worker died: the new one needs its model and voice again, not just _write's restart
            logger.warning("TTS worker exited; starting a new one for this sentence")
            self._initialized = False
        try:
            self._write({"cmd": "init", "model": self._model_name, "voice": self._voice,
                         **({"depth": self._depth} if self._depth is not None else {})})
            result = await self._read(INIT_TIMEOUT)
        except Exception as e:
            result = {"error": str(e)}
        if not result.get("success"):
            logger.error(f"TTS worker init failed: {result.get('error')}")
            return False
        if result.get("sample_rate") and result["sample_rate"] != self.sample_rate:
            logger.warning(f"TTS worker sample rate {result['sample_rate']} != service {self.sample_rate}")
        self._initialized = True
        logger.info(f"TTS worker ready: {self._model_name}")
        return True

    def set_voice(self, voice, depth=None):
        """Personality switch: the worker uses this voice from the next sentence; a new worker starts with it."""
        self._voice, self._depth = voice, depth
        self._settings["voice"] = voice
        if self._initialized and self._process and self._process.poll() is None and "kokoro" in self._worker_cmd()[-1]:
            self._write({"cmd": "voice", "voice": voice, **({"depth": depth} if depth is not None else {})})

    def can_generate_metrics(self) -> bool:
        return True

    @traced_tts
    async def run_tts(self, text: str) -> AsyncGenerator[Frame, None]:
        logger.debug(f"{self}: Generating TTS [{text}]")
        req_id = next(self._ids)
        captioned = False
        try:
            await self.start_ttfb_metrics()
            await self.start_tts_usage_metrics(text)
            yield TTSStartedFrame()

            if not await self._initialize_if_needed():
                raise RuntimeError("Failed to initialize TTS worker")

            self._write({"cmd": "generate", "id": req_id, "text": text})
            while True:
                msg = await self._read(CHUNK_TIMEOUT)
                if msg.get("id", req_id) != req_id:
                    continue  # leftover from an interrupted sentence
                if "error" in msg:
                    raise RuntimeError(f"Audio generation failed: {msg['error']}")
                audio = msg.get("chunk") or msg.get("audio")
                if audio:
                    await self.stop_ttfb_metrics()
                    audio_bytes = base64.b64decode(audio)
                    if not captioned:
                        # Pipecat's own caption (bot-tts-text) is sent after the sentence has played. Send the text and
                        # its length now, ahead of playback; the page reveals it word by word when the audio starts.
                        captioned = True
                        await self.push_frame(RTVIServerMessageFrame(data={
                            "type": "caption", "text": text, "dur": round(len(audio_bytes) / 2 / self.sample_rate, 2)}))
                    for i in range(0, len(audio_bytes), self.chunk_size):
                        yield TTSAudioRawFrame(audio_bytes[i : i + self.chunk_size], self.sample_rate, 1)
                if msg.get("success"):
                    break
        except (GeneratorExit, asyncio.CancelledError):
            self._stop_stream()  # interrupted: no yielding allowed here
            raise
        except Exception as e:
            logger.error(f"Error in run_tts: {e}")
            self._stop_stream()
            yield ErrorFrame(error=str(e))
        logger.debug(f"{self}: Finished TTS [{text}]")
        await self.stop_ttfb_metrics()
        yield TTSStoppedFrame()

    def _stop_stream(self):
        """End the worker's current stream early; its leftover chunks are dropped by id."""
        if self._process and self._process.poll() is None:
            try:
                self._write({"cmd": "stop"})
            except Exception:
                pass

    def _cleanup(self):
        if self._process:
            try:
                self._process.terminate()
                self._process.wait(timeout=5)
            except Exception:
                self._process.kill()
            self._process = None

    async def start(self, frame):
        await super().start(frame)
        await self._initialize_if_needed()  # load the voice at session start, not on the first sentence

    async def cleanup(self):
        await super().cleanup()
        self._cleanup()  # one worker per session; free its memory when the session ends
