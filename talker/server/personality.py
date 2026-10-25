"""Personalities (0.7.4): who is talking. Each talker/personalities/<id>.md is a small header (name, voice, pitch,
colours) and the character text; talker/rules.md is what every personality shares (units, Mac controls,
reports, safety), so a manner never changes how approvals are handled. A switch swaps the character text in the
talker's context and the voice; the conversation stays. Adding a personality is a new file."""
import os
import re
from pathlib import Path

DIR = Path(__file__).parent.parent / "personalities"
RULES = Path(__file__).parent.parent / "rules.md"
STATE = Path(os.getenv("ULTRON_STATE_DIR", Path.home() / ".ultron")) / "personality"  # last one, across restarts


def _load():
    out = {}
    for f in sorted(DIR.glob("*.md")):
        head, _, body = f.read_text().removeprefix("---\n").partition("\n---\n")
        p = dict(line.split(": ", 1) for line in head.splitlines() if ": " in line)
        p["pal"], p["amb"] = p["pal"].split(), p["amb"].split()
        p["depth"] = float(p.get("depth", 0))  # voice pitch offset in semitones
        out[f.stem] = {"id": f.stem, **p, "character": body.strip()}
    return out


ALL = _load()
_rules = "\n".join(l for l in RULES.read_text().splitlines() if not l.startswith("# ")).strip()
if os.getenv("ULTRON_VOICE"):
    ALL["ultron"]["voice"] = os.environ["ULTRON_VOICE"]  # the old override still picks Ultron's voice


def current():
    try:
        p = STATE.read_text().strip()
    except OSError:
        p = ""
    return p if p in ALL else "ultron"


def prompt(pid):
    """The talker's instructions for this personality."""
    import tools  # the registered commands, listed for the talker (lazy: tools imports the Mac helpers)
    return ALL[pid]["character"] + "\n\n" + _rules + "\n" + tools.talker_help()


def public(pid):
    """What the page needs: name, colours, look (the orb's look is named after the id)."""
    return {k: v for k, v in ALL[pid].items() if k != "character"}


listeners = set()  # one async callback per connected session: apply a switch there


async def switch(pid):
    """Make `pid` the personality everywhere. False for an unknown id."""
    if pid not in ALL:
        return False
    STATE.parent.mkdir(parents=True, exist_ok=True)
    STATE.write_text(pid)
    for cb in list(listeners):
        await cb(pid)
    return True


# "switch to JARVIS", "JARVIS mode", "let me talk to Friday", "bring back Ultron": whole utterance only.
_NAME = r"(ultron|jarvis|j\.?a\.?r\.?v\.?i\.?s\.?|friday|f\.?r\.?i\.?d\.?a\.?y\.?)"
_LEAD = r"^\W*((ok(ay)?|hey|yo)\W+)?(" + _NAME + r"\W+)?(((can|could|would|will) you|can i|could i)\W+)?(please\W+)?"
SWITCH = re.compile(_LEAD + r"(switch( (it |me |you ))?( over| back)? to|change( it)? to|go to|bring( back)?|bring in|put|"
                    r"(let me )?(talk|speak) to|i want|give me|turn into|become)\W+" + _NAME +
                    r"(\W+(back|on|mode|please|now|instead|again))*\W*$|"
                    r"^\W*" + _NAME + r"\W+mode(\W+(please|now))*\W*$", re.I)


def parse_switch(text):
    """The personality id a whole-utterance switch command names, or None."""
    m = SWITCH.match((text or "").strip())
    if not m:
        return None
    name = re.findall(_NAME, m.group(0), re.I)[-1]  # the last name is the target ("hey jarvis, switch to friday")
    return re.sub(r"\W", "", name).lower()


if __name__ == "__main__":  # self-check
    assert set(ALL) >= {"ultron", "jarvis", "friday"}, ALL.keys()
    for pid, p in ALL.items():
        assert p["voice"] and len(p["pal"]) == 4 and len(p["amb"]) == 3, pid
        assert "[task:" in prompt(pid) and "[mac:" in prompt(pid) and "# " not in prompt(pid)[:2], pid
    for said, want in [("switch to JARVIS", "jarvis"), ("Switch to J.A.R.V.I.S.", "jarvis"), ("Friday mode.", "friday"),
                       ("bring back Ultron", "ultron"), ("let me talk to Friday please", "friday"), ("ok switch to friday", "friday"),
                       ("put JARVIS on", "jarvis"), ("I want Friday.", "friday"), ("Hey JARVIS, switch to Friday.", "friday"),
                       ("Can you switch to Friday?", "friday"), ("Jarvis, can you switch over to Friday mode please", "friday"),
                       ("Can I talk to Ultron?", "ultron"), ("Switch back to Ultron again.", "ultron")]:
        assert parse_switch(said) == want, (said, parse_switch(said))
    for said in ["what day is friday", "switch to dark mode", "tell jarvis I said hi", "", "is friday a holiday"]:
        assert parse_switch(said) is None, said
    print("check ok")
