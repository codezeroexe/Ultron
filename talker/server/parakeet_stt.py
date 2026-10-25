"""Parakeet speech-to-text on MLX (0.7.3 speed pass), a drop-in for WhisperSTTServiceMLX.
Like Whisper here it transcribes each utterance once the user has stopped (not streaming yet). Compare the `stt`
stage in latency.log against Whisper first, and stream only if it still matters.
Select it with ULTRON_STT=mlx-community/parakeet-tdt-0.6b-v3 (any name containing "parakeet")."""
import asyncio
import io
import wave

import numpy as np
from loguru import logger

from pipecat.frames.frames import ErrorFrame, TranscriptionFrame
from pipecat.services.stt_service import SegmentedSTTService
from pipecat.transcriptions.language import Language
from pipecat.utils.time import time_now_iso8601

_models = {}


def load(name):
    """Load once per server (the first load downloads the model)."""
    if name not in _models:
        from parakeet_mlx import from_pretrained
        _models[name] = from_pretrained(name)
    return _models[name]


def transcribe(name, audio):
    """16 kHz mono float32 samples -> text."""
    import mlx.core as mx
    from parakeet_mlx.audio import get_logmel
    model = load(name)
    if len(audio) < model.preprocessor_config.hop_length:
        return ""
    mel = get_logmel(mx.array(audio), model.preprocessor_config)  # float32, as parakeet_mlx.load_audio returns (bfloat16 breaks its STFT)
    return model.generate(mel)[0].text.strip()


class ParakeetSTTServiceMLX(SegmentedSTTService):
    def __init__(self, *, model, **kwargs):
        super().__init__(**kwargs)
        self.set_model_name(model)

    async def run_stt(self, audio: bytes):
        try:
            await self.start_processing_metrics()
            await self.start_ttfb_metrics()
            with wave.open(io.BytesIO(audio)) as w:  # SegmentedSTTService hands over a whole WAV file
                rate, pcm = w.getframerate(), w.readframes(w.getnframes())
            samples = np.frombuffer(pcm, dtype=np.int16).astype(np.float32) / 32768.0
            if rate != 16000:  # the pipeline runs at 16 kHz; resample just in case
                samples = np.interp(np.arange(0, len(samples), rate / 16000), np.arange(len(samples)), samples).astype(np.float32)
            text = await asyncio.to_thread(transcribe, self.model_name, samples)
            await self.stop_ttfb_metrics()
            await self.stop_processing_metrics()
            if text:
                logger.debug(f"Transcription: [{text}]")
                yield TranscriptionFrame(text, self._user_id, time_now_iso8601(), Language.EN)
        except Exception as e:
            logger.exception(f"Parakeet transcription error: {e}")
            yield ErrorFrame(f"Parakeet transcription error: {e}")
