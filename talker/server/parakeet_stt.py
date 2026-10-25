"""Parakeet speech-to-text on MLX (0.7.3 speed pass), a drop-in for WhisperSTTServiceMLX.
Select it with ULTRON_STT=mlx-community/parakeet-tdt-0.6b-v3 (any name containing "parakeet").

Streaming (default): the utterance is fed to Parakeet in CHUNK_SECS pieces while the user speaks, so their words
are known as they talk: each piece sends the words so far as an interim transcript (live captions in the full
view), and when they stop only the last piece is left to transcribe. ULTRON_STT_STREAM=0 transcribes the whole utterance after it
ends instead (measured 2026-10-25: 0.23 s, the same as Whisper).
ULTRON_STT_CONTEXT="left,right" sets the attention window in encoder frames (80 ms each). Parakeet re-encodes the
right window on every piece, so a large right window (the library default is 256, about 20 s) makes the last
piece cost as much as the whole utterance; a small one is faster and may mishear more. Check accuracy."""
import asyncio
import io
import os
import wave
from concurrent.futures import ThreadPoolExecutor

import numpy as np
from loguru import logger

from pipecat.frames.frames import ErrorFrame, InterimTranscriptionFrame, TranscriptionFrame
from pipecat.services.stt_service import SegmentedSTTService
from pipecat.transcriptions.language import Language
from pipecat.utils.time import time_now_iso8601

CHUNK_SECS = 0.4
CONTEXT = tuple(int(x) for x in os.getenv("ULTRON_STT_CONTEXT", "256,16").split(","))
STREAM = os.getenv("ULTRON_STT_STREAM", "1") != "0"

_models = {}
_mlx = ThreadPoolExecutor(1)  # every MLX call on one thread, in order


def _run(fn, *args):
    return asyncio.get_running_loop().run_in_executor(_mlx, fn, *args)


def load(name):
    """Load once per server (the first load downloads the model)."""
    if name not in _models:
        from parakeet_mlx import from_pretrained
        _models[name] = from_pretrained(name)
    return _models[name]


def transcribe(name, audio):
    """16 kHz mono float32 samples -> text, the whole utterance at once."""
    import mlx.core as mx
    from parakeet_mlx.audio import get_logmel
    model = load(name)
    if len(audio) < model.preprocessor_config.hop_length:
        return ""
    mel = get_logmel(mx.array(audio), model.preprocessor_config)  # float32, as parakeet_mlx.load_audio returns (bfloat16 breaks its STFT)
    return model.generate(mel)[0].text.strip()


def open_stream(name, context=CONTEXT):
    s = load(name).transcribe_stream(context_size=context)
    s.__enter__()  # switches the model to local attention until close_stream
    return s


def feed(stream, audio):
    """Adds audio, returns the words so far."""
    import mlx.core as mx
    if len(audio):
        stream.add_audio(mx.array(audio))
    return stream.result.text.strip()


def close_stream(stream):
    text = stream.result.text.strip()
    stream.__exit__(None, None, None)
    return text


def warm(name):
    """Load the model and run both paths once, so the first turn doesn't pay for it."""
    transcribe(name, np.zeros(16000, dtype=np.float32))
    if STREAM:
        s = open_stream(name)
        feed(s, np.zeros(16000, dtype=np.float32))
        close_stream(s)


def _samples(pcm, rate):
    """16-bit PCM bytes -> 16 kHz float32 samples."""
    s = np.frombuffer(pcm, dtype=np.int16).astype(np.float32) / 32768.0
    if rate != 16000:  # the pipeline runs at 16 kHz; resample just in case
        s = np.interp(np.arange(0, len(s), rate / 16000), np.arange(len(s)), s).astype(np.float32)
    return s


class ParakeetSTTServiceMLX(SegmentedSTTService):
    def __init__(self, *, model, stream=STREAM, **kwargs):
        super().__init__(**kwargs)
        self.set_model_name(model)
        self._streaming = stream
        self._stream = None  # open StreamingParakeet while the user speaks
        self._fed = 0  # bytes of _audio_buffer already fed to it
        self._feeder = None
        self._partial = ""  # words so far in this utterance, as last sent

    # --- streaming: feed while the user speaks, finish when they stop ---
    async def _handle_user_started_speaking(self, frame):
        await super()._handle_user_started_speaking(frame)
        if frame.emulated or not self._streaming:
            return
        await self._drop_stream()
        try:
            self._stream = await _run(open_stream, self.model_name)
        except Exception as e:
            logger.exception(f"Parakeet stream failed to open, this turn is transcribed whole: {e}")
            return
        self._fed, self._partial = 0, ""  # the buffer starts with up to 1 s from before VAD fired: fed too
        self._feeder = asyncio.create_task(self._feed_loop())

    async def _feed_loop(self):
        step = int(self.sample_rate * 2 * CHUNK_SECS)
        while True:
            await asyncio.sleep(CHUNK_SECS / 2)
            if len(self._audio_buffer) - self._fed >= step:
                text = await self._feed_new()
                if text and text != self._partial:
                    self._partial = text
                    await self.push_frame(InterimTranscriptionFrame(text, self._user_id, time_now_iso8601(), Language.EN))

    async def _feed_new(self):
        pcm = bytes(self._audio_buffer[self._fed:])
        self._fed += len(pcm)
        return await _run(feed, self._stream, _samples(pcm, self.sample_rate))

    async def _stop_feeder(self):
        """A piece already handed to the MLX thread still runs before anything queued after it."""
        if self._feeder:
            self._feeder.cancel()
            try:
                await self._feeder
            except asyncio.CancelledError:
                pass
            self._feeder = None

    async def _drop_stream(self):
        await self._stop_feeder()
        if self._stream:
            s, self._stream = self._stream, None
            await _run(close_stream, s)

    async def _handle_user_stopped_speaking(self, frame):
        if frame.emulated or not self._stream:
            return await super()._handle_user_stopped_speaking(frame)
        self._user_speaking = False
        await self.process_generator(self._finish())
        self._audio_buffer.clear()

    async def _finish(self):
        try:
            await self.start_processing_metrics()
            await self.start_ttfb_metrics()
            await self._stop_feeder()
            await self._feed_new()
            s, self._stream = self._stream, None
            text = await _run(close_stream, s)
            await self.stop_ttfb_metrics()
            await self.stop_processing_metrics()
            if text:
                logger.debug(f"Transcription (streamed): [{text}]")
                yield TranscriptionFrame(text, self._user_id, time_now_iso8601(), Language.EN)
        except Exception as e:
            logger.exception(f"Parakeet transcription error: {e}")
            yield ErrorFrame(f"Parakeet transcription error: {e}")

    # --- whole utterance (ULTRON_STT_STREAM=0, or the stream failed to open) ---
    async def run_stt(self, audio: bytes):
        try:
            await self.start_processing_metrics()
            await self.start_ttfb_metrics()
            with wave.open(io.BytesIO(audio)) as w:  # SegmentedSTTService hands over a whole WAV file
                samples = _samples(w.readframes(w.getnframes()), w.getframerate())
            text = await _run(transcribe, self.model_name, samples)
            await self.stop_ttfb_metrics()
            await self.stop_processing_metrics()
            if text:
                logger.debug(f"Transcription: [{text}]")
                yield TranscriptionFrame(text, self._user_id, time_now_iso8601(), Language.EN)
        except Exception as e:
            logger.exception(f"Parakeet transcription error: {e}")
            yield ErrorFrame(f"Parakeet transcription error: {e}")
