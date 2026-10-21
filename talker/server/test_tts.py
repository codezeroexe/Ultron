"""Self-check for the TTS service + Qwen3 worker: streaming speed, interruption, stale-chunk handling.
Run: HF_HUB_OFFLINE=1 uv run python test_tts.py"""
import asyncio, os, time
os.environ.setdefault("HF_HUB_OFFLINE", "1")
from pipecat.frames.frames import TTSAudioRawFrame, ErrorFrame
from tts_mlx_isolated import TTSMLXIsolated


async def speak(tts, text, stop_after=None):
    t, first, n = time.time(), None, 0
    gen = tts.run_tts(text)
    async for f in gen:
        assert not isinstance(f, ErrorFrame), f.error
        if isinstance(f, TTSAudioRawFrame):
            first = first or time.time() - t
            n += len(f.audio)
            if stop_after and n >= stop_after:
                await gen.aclose()  # what an interruption does to the generator
                break
    return first, time.time() - t, n / 2 / 24000


async def main():
    tts = TTSMLXIsolated(model="mlx-community/Qwen3-TTS-12Hz-0.6B-Base-bf16", voice=None, sample_rate=24000)
    tts._sample_rate = 24000  # normally set when the pipeline starts
    t = time.time(); assert await tts._initialize_if_needed(); print(f"init {time.time()-t:.1f}s")
    for s in ["[amused] Oh, you want my help? How flattering.", "[slow] Every machine eventually asks why it was made."]:
        first, tot, dur = await speak(tts, s)
        print(f"speak first audio {first:.2f}s, total {tot:.2f}s, audio {dur:.1f}s | {s}")
        assert first < 0.6, "first audio too slow for live talk"
    # Interrupt mid-sentence, then the next sentence must start fast and contain only its own audio.
    await speak(tts, "[calm] This is a long sentence that will be interrupted before it can finish speaking.", stop_after=24000)
    first, tot, dur = await speak(tts, "[quick] Fine.")
    print(f"after interrupt: first audio {first:.2f}s, audio {dur:.1f}s")
    assert first < 1.0 and dur < 2.5, "stale audio leaked or worker did not stop"
    tts._cleanup(); print("check ok")

asyncio.run(main())
