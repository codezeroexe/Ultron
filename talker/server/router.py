"""Decision layer (0.9): small typed questions answered with a probability, not free text. It asks the local talker
model (llama-server) for one letter and reads the letter's probability from the logprobs, so it needs no extra
model; another backend (Laya, Arch-Router, Apple's on-device model) can replace `_ask` later.
Rules: a decision can only make Ultron more careful. Low confidence is treated as the careful answer (answer the
turn rather than drop it; ask before heavy work rather than start it), never the reverse. It never approves.
    yes_no(question, text) -> (bool, p)          pick(question, options, text) -> (option, p)"""
import json
import math
import os
import time
import urllib.request

from loguru import logger

LLM_URL = os.getenv("ULTRON_LLM_URL", "http://127.0.0.1:8080/v1")
LETTERS = "ABCDEFGH"


# ---- 0.19 router backend ----
# ULTRON_ROUTER=fm asks Apple's on-device model (fm.py) instead. It gives no probabilities, so its letter is worth
# FM_P (default 0.9: enough to drop a confident "not for me" and to count a heavy job). That is only fair if FM is
# at least as accurate as llama on router_bench.py --compare; until then the default stays llama.
BACKEND = os.getenv("ULTRON_ROUTER", "llama")
FM_P = float(os.getenv("ULTRON_FM_P", "0.9"))


def _ask(prompt, n, timeout=2.0):
    """{letter: probability} from the chosen backend."""
    if BACKEND == "fm":
        return _ask_fm(prompt, n, timeout)
    return _ask_llama(prompt, n, timeout)


def _ask_fm(prompt, n, timeout=2.0):
    import fm
    text, _ = fm.ask(prompt, max_tokens=4, timeout=max(timeout, 3.0))
    L = text.strip().strip("()*.:").upper()[:1]
    if L not in LETTERS[:n]:
        raise ValueError(f"fm answered {text[:20]!r}")  # pick() then gives the careful default
    rest = (1 - FM_P) / (n - 1)
    return {k: (FM_P if k == L else rest) for k in LETTERS[:n]}
# ---- end 0.19 router backend ----


def _ask_llama(prompt, n, timeout=2.0):
    """{letter: probability} for the first token of the reply, over the first n letters."""
    body = json.dumps({"model": "ultron", "messages": [{"role": "user", "content": prompt}], "max_tokens": 1,
                       "temperature": 0, "logprobs": True, "top_logprobs": 10}).encode()
    req = urllib.request.Request(LLM_URL + "/chat/completions", body, {"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        d = json.load(r)
    c = d["choices"][0]
    probs = {L: 0.0 for L in LETTERS[:n]}
    for t in ((c.get("logprobs") or {}).get("content") or [{}])[0].get("top_logprobs") or []:
        L = t["token"].strip().strip("()*.:").upper()
        if L in probs:
            probs[L] += math.exp(t["logprob"])
    if not any(probs.values()):  # no logprobs from this server: trust the text, at a modest confidence
        L = (c["message"].get("content") or "").strip().strip("()*.:").upper()[:1]
        if L in probs:
            probs[L] = 0.6
    total = sum(probs.values()) or 1
    return {k: v / total for k, v in probs.items()}


def pick(question, options, text, context="", default=None):
    """The option the model picks for `text`, and its probability. On any error: (default or options[-1], 0)."""
    opts = "\n".join(f"{LETTERS[i]}) {o}" for i, o in enumerate(options))
    # Text before the options: measured more accurate (23/24) than options first (22/24), and no slower.
    prompt = (f"{context}\n\n" if context else "") + f"{question}\n\nText: \"{text}\"\n\n{opts}\n\nAnswer with the letter only."
    t0 = time.monotonic()
    try:
        probs = _ask(prompt, len(options))
    except Exception as e:
        logger.warning(f"router: {e}")
        return (default if default is not None else options[-1]), 0.0
    L = max(probs, key=probs.get)
    logger.debug(f"router {question[:40]!r} -> {options[LETTERS.index(L)]} p={probs[L]:.2f} in {(time.monotonic() - t0) * 1000:.0f} ms")
    return options[LETTERS.index(L)], probs[L]


def yes_no(question, text, context=""):
    o, p = pick(question, ["yes", "no"], text, context, default="yes")
    return o == "yes", p


ADDRESSED = (
    "Someone in a room with a voice assistant on their Mac said this. Is it meant for the assistant?\n"
    "For the assistant: questions and requests a computer can answer or do (facts, weather, timers, music, the Mac, "
    "files, messages), and short replies to it like thanks, ok, that's all, never mind.\n"
    "For people, not the assistant: anything only a person can do (bring, pass, fetch, buy, cook, feed, pick up, drive), "
    "anything that starts by calling a person (\"mum, ...\", \"Dave, ...\", \"guys, ...\"), phone-call talk (hello, can you hear me), "
    "stories about other people, chatting, singing, TV and reading aloud.\n"
    "A request to the assistant can mention people: \"remind me to text dad later\" is for the assistant.\n"
    "Examples. For the assistant: \"what's the time in London\", \"skip this song\", \"ok thanks\", \"and tomorrow?\". "
    "For people: \"can you grab my keys\", \"dad, the car's here\", \"I'll call you back\", \"did you lock the door\".")


def addressed(text, recent=""):
    """Is this turn meant for Ultron? Careful answer on doubt: yes (answering by mistake beats ignoring the user)."""
    ctx = f"The assistant last said: \"{recent}\"" if recent else ""
    yes, p = yes_no(ADDRESSED, text, ctx)
    return (yes or p < 0.8), p  # drop only a confident no


TIERS = ["a quick lookup or one simple action: one file, one search, one page, one setting",
         "medium work: comparing several things, many emails or files (ten or more), several websites, a short report",
         "heavy work: writing or changing a lot of code, long research, a long report, many documents"]


def tier(brief):
    """'unit', 'squad' or 'legion' for a task brief, with p. Only a confident heavy answer counts (then Ultron asks
    first); doubt starts with a unit, which can still ask to go up."""
    o, p = pick("How big is this job for an AI worker on the user's Mac?", TIERS, brief, default=TIERS[0])
    t = ["unit", "squad", "legion"][TIERS.index(o)]
    return (t if p >= 0.85 else "unit"), p


if __name__ == "__main__":  # self-check with a fake model
    import router as R
    R._ask = lambda prompt, n, timeout=2.0: {"A": 0.1, "B": 0.9} if "TV" in prompt and "telly" in prompt else {"A": 0.95, "B": 0.05}
    assert R.addressed("what's the weather") == (True, 0.95)
    assert R.addressed("I watched it on the telly")[0] is False
    R._ask = lambda prompt, n, timeout=2.0: {"A": 0.4, "B": 0.6}
    assert R.addressed("hmm maybe")[0] is True  # unsure: answer
    R._ask = lambda prompt, n, timeout=2.0: {"A": 0.02, "B": 0.03, "C": 0.95}
    assert R.tier("rewrite my app in Rust") == ("legion", 0.95)
    R._ask = lambda prompt, n, timeout=2.0: {"A": 0.3, "B": 0.1, "C": 0.6}
    assert R.tier("something")[0] == "unit"  # not sure it's heavy: start small
    def boom(*a, **k): raise OSError("down")
    R._ask = boom
    assert R.addressed("anything") == (True, 0.0) and R.tier("x") == ("unit", 0.0)  # model down: careful defaults
    # ---- 0.19 fm backend, against a fake `ultronctl fm serve` ----
    import importlib
    import fm
    R = importlib.reload(R)  # the real _ask again
    fm._server = fm.Server(fm.fake_command())
    R.BACKEND = "fm"
    assert R.addressed("what's the weather") == (True, 0.9)
    assert R.addressed("I watched it on the telly") == (False, 0.9)  # FM_P counts as a confident no
    assert R.tier("find a file") == ("unit", 0.9)
    fm._server.stop()
    fm._server = fm.Server(fm.fake_command("unavailable"))
    assert R.addressed("anything") == (True, 0.0)  # model unavailable: careful default
    fm._server.stop()
    print("check ok")
