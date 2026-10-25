"""Decision layer benchmark (0.9): accuracy and speed of router.py on labelled examples, against the running
talker model. Add real cases from your logs to CASES as you find them.
    uv run python router_bench.py                    the default backend (ULTRON_ROUTER, llama unless set)
    uv run python router_bench.py --backend fm       Apple's on-device model (0.19, needs mac/build.sh)
    uv run python router_bench.py --compare          both on the same cases, then a side-by-side table
    add --powermetrics to --compare for system power per backend (run `sudo -v` first); --fake for a dry run, no Mac
Apple's model is kept for a job only where it wins: as accurate or better, and faster or cheaper on power."""
import re
import statistics
import subprocess
import sys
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
    if wrong:
        print("\n".join(wrong))
    return ok, len(cases), statistics.median(times)


JOBS = [("addressed (drops only a confident no)", ADDRESSED, lambda t: router.addressed(t)[0]),
        ("addressed, raw yes/no", ADDRESSED, lambda t: router.yes_no(router.ADDRESSED, t)[0]),
        ("job size (heavy only when sure)", TIERS, lambda t: router.tier(t)[0])]


def run_all(backend):
    router.BACKEND = backend
    print(f"--- backend: {backend}")
    if backend == "fm":
        import fm
        if not fm.available():
            print("Apple's model isn't available here: " + str((fm._server.status or {}).get("reason", "ultronctl fm didn't start")))
            return None
    return [run(name, cases, fn) for name, cases, fn in JOBS]


# ---- 0.19 power: optional, system-wide, through powermetrics (needs sudo) ----
# Apple's model runs in a system process, not in Ultron's, so Activity Monitor's Energy column for Ultron would miss
# it; powermetrics measures the whole Mac, so run this with little else going on and compare the two backends.
POWER = re.compile(r"^(CPU|GPU|ANE) Power:\s*([\d.]+)\s*mW", re.M)


def power_start():
    try:
        return subprocess.Popen(["sudo", "-n", "powermetrics", "--samplers", "cpu_power,gpu_power,ane_power", "-i", "500"],
                                stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
    except OSError:
        return None


def power_stop(p):
    """{'CPU': mean mW, 'GPU': ..., 'ANE': ...} over the run, or {} when powermetrics couldn't run."""
    if not p:
        return {}
    p.terminate()
    try:
        text = p.communicate(timeout=5)[0]
    except subprocess.TimeoutExpired:
        p.kill()
        return {}
    got = {}
    for k, v in POWER.findall(text or ""):
        got.setdefault(k, []).append(float(v))
    return {k: statistics.mean(v) for k, v in got.items()}


ENERGY_NOTE = """Energy: a script can't read it per process without sudo. Either
  - rerun with --powermetrics after `sudo -v` (system-wide CPU, GPU and Neural Engine power during each backend's run), or
  - open Activity Monitor, Energy tab, and watch llama-server (llama) and the model's system process (fm: look for
    one that wakes while this runs, its name varies by macOS build) while each backend runs."""


def compare(power=False):
    rows = {}
    for b in ("llama", "fm"):
        p = power_start() if power else None
        res = run_all(b)
        pw = power_stop(p)
        if res:
            rows[b] = (res, pw)
    print("\n--- side by side (right / cases, median ms)")
    for i, (name, _, _) in enumerate(JOBS):
        cells = [f"{b}: {rows[b][0][i][0]}/{rows[b][0][i][1]}, {rows[b][0][i][2]:.0f} ms" for b in rows]
        print(f"{name}\n    " + "    ".join(cells))
    for b, (_, pw) in rows.items():
        if pw:
            print(f"power while {b} ran: " + ", ".join(f"{k} {v:.0f} mW" for k, v in sorted(pw.items())))
    if power and not any(pw for _, pw in rows.values()):
        print("powermetrics gave nothing (did `sudo -v` run first?).")
    if not power or not any(pw for _, pw in rows.values()):
        print(ENERGY_NOTE)
    print("Keep fm for a job only if it is right as often or more, and faster or lighter on power (ROADMAP 0.19).")


def fake():
    """A dry run with no Mac: a canned llama and the fake `ultronctl fm serve`."""
    import fm
    fm._server = fm.Server(fm.fake_command())
    router._ask_llama = lambda prompt, n, timeout=2.0: {L: (0.9 if L == "A" else 0.1 / (n - 1)) for L in "ABC"[:n]}


if __name__ == "__main__":
    args = sys.argv[1:]
    if "--fake" in args:
        fake()
    if "--compare" in args:
        compare(power="--powermetrics" in args)
    else:
        run_all(args[args.index("--backend") + 1] if "--backend" in args else router.BACKEND)
