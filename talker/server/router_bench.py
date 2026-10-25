"""Decision layer benchmark (0.9): accuracy and speed of router.py on labelled examples, against the running
talker model. Add real cases from your logs to CASES as you find them.
    uv run python router_bench.py"""
import statistics
import time

import router

ADDRESSED = [  # (what was heard, meant for the assistant?)
    ("what's the weather tomorrow", True), ("set a timer for ten minutes", True), ("can you check my email", True),
    ("how long will it take to get to the airport", True), ("tell me a joke", True), ("turn off the wifi", True),
    ("what did you just say", True), ("remind me to call mum at six", True), ("open spotify", True),
    ("is it going to rain", True), ("what's my next meeting", True), ("thanks that's all", True),
    ("I told my brother the movie was boring", False), ("mum, dinner's ready", False), ("no I'll be there in ten minutes", False),
    ("yeah he said the same thing yesterday", False), ("hello? can you hear me? I'm on the train", False),
    ("and then she just walked out of the meeting", False), ("pass me the remote", False),
    ("I think we should go to the beach on saturday", False), ("okay team let's start the standup", False),
    ("haha that's so funny", False), ("can you pick up milk on your way home", False), ("did you feed the cat", False)]
TIERS = [("find the biggest file in my downloads", "unit"), ("what's the latest news about apple", "unit"),
         ("list the apps open right now", "unit"), ("summarise this one web page", "unit"),
         ("compare the prices of three laptops across five shops", "squad"), ("read my last 30 emails and sort them", "squad"),
         ("rewrite my whole website in a different framework", "legion"), ("research and write a 20 page report on battery tech", "legion")]


def run(name, cases, fn):
    ok, times, wrong = 0, [], []
    for text, want in cases:
        t = time.monotonic()
        got = fn(text)
        times.append((time.monotonic() - t) * 1000)
        ok += got == want
        if got != want:
            wrong.append(f"    {text!r}: got {got}, want {want}")
    print(f"{name}: {ok}/{len(cases)} right, median {statistics.median(times):.0f} ms, max {max(times):.0f} ms")
    print("\n".join(wrong))
    return ok, len(cases)


if __name__ == "__main__":
    run("addressed (drops only a confident no)", ADDRESSED, lambda t: router.addressed(t)[0])
    run("addressed, raw yes/no", ADDRESSED, lambda t: router.yes_no(router.ADDRESSED, t)[0])
    run("job size (heavy only when sure)", TIERS, lambda t: router.tier(t)[0])
