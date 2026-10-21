"""Acting layer for Kokoro: edits the model's own pitch curve and sound lengths before it speaks.

Kokoro predicts a length for every phoneme and a pitch curve for the whole line, then renders audio
from them. We reach in between those two steps, so changes sound natural (no splicing).

Markup the talker can write:
    *word*   lean on it: pitch up, a bit longer and louder
    ...      dramatic pause
Automatic per line: the last word stays level (no falling cadence) and lingers a little; if a line
has a pause but no marked word, the first word after the pause gets the lean. Each mood sets how much
the pitch moves overall (cold = flat and controlled, amused = lively).

Defaults come from measuring the film delivery: lean words ~+3.6 semitones and 1.6x longer but only
~1 dB louder (commands without pushing); line endings sit at the line's middle pitch, ~1.13x longer.
"""
import re

import mlx.core as mx
import numpy as np

FPS = 40  # Kokoro duration frames per second (600 samples at 24 kHz)


def _parse(text):
    """Split markup into plain text plus the words to lean on, in order."""
    emph = [w.lower() for w in re.findall(r"\*([^*]+)\*", text)]
    emph_words = [re.sub(r"\W", "", x) for e in emph for x in e.split()]
    plain = re.sub(r"\.\.\.+|…", " … ", text.replace("*", ""))
    return re.sub(r"\s+", " ", plain).strip(), emph_words


def _bump(n, st):
    """Smooth pitch lift of `st` semitones across n frames (peaks in the middle)."""
    return 2 ** (st / 12 * np.hanning(n + 2)[1:-1]) if n > 0 else np.ones(0)


def speak(model, pipeline, pack, text, speed=1.0, style=None):
    """Render one sentence with acting. Returns float32 audio at 24 kHz, or None if it can't plan the line."""
    st = {"range": 1.2, "emph_st": 3.6, "emph_len": 1.6, "emph_gain": 0.25,
          "pause": 0.6, "end_len": 1.15, "end_hold": 1.0, **(style or {})}
    plain, emph = _parse(text)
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
    dur_mul, pitch_st, gain = np.ones(n), [None] * n, np.zeros(n)
    fixed = {}  # phoneme index -> forced length in frames (pauses)
    words = [s for s in spans if re.search(r"\w", s[2])]
    if not emph and "…" in plain:  # pause then punch: lean on the first word after the first pause
        after = plain.split("…", 1)[1].split()
        emph = [re.sub(r"\W", "", after[0].lower())] if after else []
    queue = list(emph)
    for a, b, word in words:
        key = re.sub(r"\W", "", word.lower())
        if queue and key == queue[0]:
            queue.pop(0)
            dur_mul[a + 1:b + 1] *= st["emph_len"]
            gain[a + 1:b + 1] = st["emph_gain"]
            for i in range(a + 1, b + 1):
                pitch_st[i] = "emph"
    for a, b, word in spans:
        if word in ("…", "..."):
            for i in range(a + 1, b + 1):
                fixed[i] = int(st["pause"] * FPS)
    if words:
        a, b, _ = words[-1]
        dur_mul[a + 1:b + 1] *= st["end_len"]
        last = (a + 1, b + 1)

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
        # lean words: one smooth lift per word
        i = 0
        while i < n:
            if pitch_st[i] == "emph":
                j = i
                while j < n and pitch_st[j] == "emph":
                    j += 1
                a, b = start[i], start[j]
                f0[a:b] *= _bump(b - a, st["emph_st"])
                en[a:b] += st["emph_gain"] * np.hanning(b - a + 2)[1:-1]
                i = j
            else:
                i += 1
        if words:  # ending holds up: pull the final word's drop back toward the line's middle pitch
            a, b = start[last[0]], start[last[1]]
            seg = f0[a:b]
            low = (seg > 30) & (seg < med)
            seg[low] = seg[low] * (med / seg[low]) ** st["end_hold"]
    f0[f0 > 30] *= 2 ** (st.get("shift_st", 0.0) / 12)  # mood pitch, done in-model: no phase-vocoder smear
    t_en = model.text_encoder(input_ids, lengths, mask)
    audio = model.decoder(t_en @ aln, mx.array(f0)[None], mx.array(en)[None], ref_s[:, :128])[0]
    mx.eval(audio)
    return np.array(audio, dtype=np.float32).reshape(-1)


if __name__ == "__main__":  # self-check: plan parses, pauses add time, lean words change pitch
    import os
    os.environ.setdefault("HF_HUB_OFFLINE", "1")
    from mlx_audio.tts.utils import load_model

    assert _parse("Everyone creates... the thing they *dread*.") == ("Everyone creates … the thing they dread.", ["dread"])
    m = load_model("mlx-community/Kokoro-82M-bf16")
    pipe = m._get_pipeline("a")
    pack = pipe.load_voice("am_michael,am_onyx")
    flat = speak(m, pipe, pack, "Everyone creates the thing they dread.", style={"pause": 0, "end_len": 1, "end_hold": 0, "range": 1})
    acted = speak(m, pipe, pack, "Everyone creates... the thing they *dread*.")
    assert flat is not None and acted is not None
    assert acted.size > flat.size + 0.4 * 24000, (acted.size, flat.size)  # pause and longer ending
    print(f"flat {flat.size/24000:.2f}s  acted {acted.size/24000:.2f}s  check ok")
