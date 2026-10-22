"""Calm-delivery layer for Kokoro: edits the model's own pitch curve and sound lengths before it speaks.

Monotone, clear: no lean words, no held endings. Sentences end with their natural fall. What remains:
    ...      short pause
    range    scales the pitch movement of the whole line (<1 = flatter than natural)
    shift_st small in-model pitch offset (no phase-vocoder smear)
"""
import re

import mlx.core as mx
import numpy as np

FPS = 40  # Kokoro duration frames per second (600 samples at 24 kHz)


def _parse(text):
    """Plain text with '...' turned into a pause token; any stray asterisks dropped."""
    plain = re.sub(r"\.\.\.+|…", " … ", text.replace("*", ""))
    return re.sub(r"\s+", " ", plain).strip()


def speak(model, pipeline, pack, text, speed=1.0, style=None):
    """Render one sentence with acting. Returns float32 audio at 24 kHz, or None if it can't plan the line."""
    st = {"range": 0.85, "pause": 0.3, **(style or {})}
    plain = _parse(text)
    _, tokens = pipeline.g2p(plain)
    ps, spans, cursor = "", [], 0  # spans: (phoneme start, end, token text) for each token
    for t in tokens:
        p = t.phonemes or ""
        spans.append((cursor, cursor + len(p), t.text))
        ps += p + (" " if t.whitespace else "")
        cursor = len(ps)
    ps = ps.strip()
    ids = [model.vocab.get(c) for c in ps]
    if not ps or None in ids or len(ps) > 500:
        return None  # unknown symbol or too long: caller falls back to the plain path

    # Per-phoneme plan. Index 0 is the start token, so phoneme i is at i + 1.
    n = len(ps) + 2
    dur_mul = np.ones(n)
    fixed = {}  # phoneme index -> forced length in frames (pauses)
    for a, b, word in spans:
        if word in ("…", "..."):
            for i in range(a + 1, b + 1):
                fixed[i] = int(st["pause"] * FPS)

    # Model forward pass (same as KokoroModel.__call__), with the plan applied.
    ref_s = pack[len(ps) - 1]
    input_ids = mx.array([[0, *ids, 0]])
    lengths = mx.array([n])
    mask = mx.zeros((1, n), dtype=mx.bool_)
    bert, _ = model.bert(input_ids, attention_mask=(~mask).astype(mx.int32))
    d_en = model.bert_encoder(bert).transpose(0, 2, 1)
    s = ref_s[:, 128:]
    d = model.predictor.text_encoder(d_en, s, lengths, mask)
    x, _ = model.predictor.lstm(d)
    dur = np.array(mx.sigmoid(model.predictor.duration_proj(x)).sum(axis=-1)[0]) / speed * dur_mul
    for i, f in fixed.items():
        dur[i] = max(dur[i], f)
    dur = np.clip(np.round(dur), 1, None).astype(np.int32)
    idx = np.repeat(np.arange(n), dur)
    aln = np.zeros((n, idx.size), dtype=np.float32)
    aln[idx, np.arange(idx.size)] = 1
    aln = mx.array(aln)[None]
    F0, N = model.predictor.F0Ntrain(d.transpose(0, 2, 1) @ aln, s)

    # Pitch curve is at 2x the frame rate. Edit it in numpy.
    f0, en = np.array(F0[0]), np.array(N[0])
    start = np.concatenate([[0], np.cumsum(dur)]) * 2  # phoneme i covers f0[start[i]:start[i+1]]
    voiced = f0 > 30
    if voiced.sum() > 5:
        med = np.median(f0[voiced])
        f0[voiced] = med * (f0[voiced] / med) ** st["range"]  # widen or flatten the whole line
    f0[f0 > 30] *= 2 ** (st.get("shift_st", 0.0) / 12)  # mood pitch, done in-model: no phase-vocoder smear
    t_en = model.text_encoder(input_ids, lengths, mask)
    audio = model.decoder(t_en @ aln, mx.array(f0)[None], mx.array(en)[None], ref_s[:, :128])[0]
    mx.eval(audio)
    return np.array(audio, dtype=np.float32).reshape(-1)


if __name__ == "__main__":  # self-check: markup parses, pauses add time
    import os
    os.environ.setdefault("HF_HUB_OFFLINE", "1")
    from mlx_audio.tts.utils import load_model

    assert _parse("Everyone creates... the *thing* they dread.") == "Everyone creates … the thing they dread."
    m = load_model("mlx-community/Kokoro-82M-bf16")
    pipe = m._get_pipeline("b")
    pack = pipe.load_voice("bm_george")
    flat = speak(m, pipe, pack, "Everyone creates the thing they dread.", style={"pause": 0})
    paused = speak(m, pipe, pack, "Everyone creates... the thing they dread.", style={"pause": 0.5})
    assert flat is not None and paused is not None
    assert paused.size > flat.size + 0.3 * 24000, (paused.size, flat.size)
    print(f"flat {flat.size/24000:.2f}s  paused {paused.size/24000:.2f}s  check ok")
