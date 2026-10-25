"""Where the user is (automatic): the Mac app asks macOS for the location, names the place and posts it to
/api/location. Saved in ~/.ultron/location.json; the talker's instructions and every unit's brief mention it, so
weather and local questions need no city."""
import json
import os
import time
from pathlib import Path

FILE = Path(os.getenv("ULTRON_STATE_DIR", Path.home() / ".ultron")) / "location.json"


def get():
    try:
        return json.loads(FILE.read_text())
    except (OSError, ValueError):
        return {}


def save(d):
    keep = {k: d[k] for k in ("city", "region", "country", "lat", "lon", "tz") if d.get(k) not in (None, "")}
    keep["at"] = time.strftime("%Y-%m-%d %H:%M")
    FILE.parent.mkdir(parents=True, exist_ok=True)
    FILE.write_text(json.dumps(keep))
    return keep


def name(d=None):
    """'Kochi, Kerala, India', or '' when unknown."""
    d = get() if d is None else d
    return ", ".join(dict.fromkeys(d[k] for k in ("city", "region", "country") if d.get(k)))


def line():
    """A sentence for the talker's instructions."""
    n, d = name(), get()
    if not n:
        return "The user's location is not known yet; for weather or local questions ask which city."
    at = f" (coordinates {d['lat']:.2f}, {d['lon']:.2f})" if isinstance(d.get("lat"), (int, float)) and isinstance(d.get("lon"), (int, float)) else ""
    return (f"The user is in {n}{at}, from the Mac's location. Use it for weather, time and anything local; "
            "never ask for their city.")


def brief_note():
    """Appended to a unit's brief."""
    n = name()
    return f" (The user is in {n}.)" if n else ""


if __name__ == "__main__":  # self-check
    import tempfile
    FILE = Path(tempfile.mkdtemp()) / "location.json"
    assert name() == "" and "not known" in line() and brief_note() == ""
    save({"city": "Kochi", "region": "Kerala", "country": "India", "lat": 9.93, "lon": 76.26, "junk": 1})
    assert name() == "Kochi, Kerala, India" and "junk" not in get(), get()
    assert "Kochi, Kerala, India (coordinates 9.93, 76.26)" in line() and brief_note() == " (The user is in Kochi, Kerala, India.)"
    save({"city": "Singapore", "region": "Singapore", "country": "Singapore"})
    assert name() == "Singapore", name()
    print("check ok")
