"""Draw the README roadmap graphic (docs/media/roadmap.svg) from docs/roadmap.json.

Tick a version off: change its status in roadmap.json (done, now, next), then run
    python3 docs/media/src/roadmap.py
"""
import base64, json, math
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
DATA = json.loads((ROOT / "docs/roadmap.json").read_text())
FONTS = Path(__file__).parent / "fonts"
OUT = ROOT / "docs/media/roadmap.svg"

W, LANE_X, AX0, AX1, TOP, ROW = 1000, 44, 226, 960, 168, 112
RED, RED2, AMB, AMB2, INK = "#E24B4A", "#F09595", "#EFA63A", "#FAC775", "#F2EFE9"
MUTE, LINE, FAINT = "#8a847b", "#34353c", "#1c1d22"


def font(name, fam):
    b = base64.b64encode((FONTS / name).read_bytes()).decode()
    return f'@font-face{{font-family:"{fam}";src:url(data:font/woff2;base64,{b}) format("woff2")}}'


def diamond(x, y, r):
    return f"{x},{y - r} {x + r},{y} {x},{y + r} {x - r},{y}"


def wrap(t, n=12):
    lines = [""]
    for w in t.split():
        if lines[-1] and len(lines[-1]) + len(w) + 1 > n:
            lines.append(w)
        else:
            lines[-1] = (lines[-1] + " " + w).strip()
    return lines


phases = DATA["phases"]
items = [i for p in phases for i in p["items"]]
done_n, total = sum(i["status"] == "done" for i in items), len(items)
H = TOP + len(phases) * ROW + 44

o = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}" role="img" aria-label="Ultron roadmap: {done_n} of {total} versions shipped">']
o.append(f"""<defs><style>{font("michroma.woff2", "Michroma")}{font("jbmono.woff2", "JBM")}
.t{{font:400 19px Michroma,sans-serif;letter-spacing:.2em}} .k{{font:400 10.5px JBM,monospace;letter-spacing:.2em}}
.v{{font:400 11.5px Michroma,sans-serif;letter-spacing:.05em}} .n{{font:400 10.5px JBM,monospace}}
.ln{{font:400 11px Michroma,sans-serif;letter-spacing:.16em}}
@keyframes ring{{0%{{r:9px;opacity:.7}}100%{{r:19px;opacity:0}}}} .rg{{animation:ring 2.6s ease-out infinite}}
@keyframes sweep{{0%{{stroke-dashoffset:0}}100%{{stroke-dashoffset:-240}}}} .sw{{animation:sweep 3.2s linear infinite}}
</style>
<linearGradient id="bg" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#140c0d"/><stop offset=".35" stop-color="#0b0b0d"/><stop offset="1" stop-color="#08090b"/></linearGradient>
<linearGradient id="fade" x1="0" x2="1"><stop offset="0" stop-color="{RED}" stop-opacity="0"/><stop offset=".5" stop-color="{RED2}"/><stop offset="1" stop-color="{RED}" stop-opacity="0"/></linearGradient>
</defs>""")
o.append(f'<rect width="{W}" height="{H}" rx="14" fill="url(#bg)"/><rect x=".5" y=".5" width="{W - 1}" height="{H - 1}" rx="14" fill="none" stroke="#fff" stroke-opacity=".09"/>')
# corner brackets, HUD style
for cx, cy, sx, sy in [(18, 18, 1, 1), (W - 18, 18, -1, 1), (18, H - 18, 1, -1), (W - 18, H - 18, -1, -1)]:
    o.append(f'<path d="M{cx},{cy + 12 * sy} V{cy} H{cx + 12 * sx}" fill="none" stroke="{RED}" stroke-opacity=".55" stroke-width="1.2"/>')

# header: title, counts, overall progress as one segment per version
o.append(f'<text x="{LANE_X}" y="62" class="t" fill="{INK}">ROADMAP</text>')
o.append(f'<text x="{LANE_X}" y="86" class="k" fill="{MUTE}">ULTRON · LOCAL-FIRST VOICE ASSISTANT FOR MACOS</text>')
o.append(f'<text x="{AX1}" y="62" text-anchor="end" class="k" fill="{MUTE}"><tspan fill="{INK}" style="font-family:Michroma;font-size:15px;letter-spacing:.06em">{done_n}</tspan><tspan dx="6">/ {total} SHIPPED</tspan></text>')
seg_w = (AX1 - LANE_X) / total
for k, it in enumerate(items):
    x = LANE_X + k * seg_w
    col = RED if it["status"] == "done" else AMB if it["status"] == "now" else LINE
    o.append(f'<rect x="{x + 1:.1f}" y="106" width="{seg_w - 2:.1f}" height="4" rx="1" fill="{col}"/>')
o.append(f'<line x1="{LANE_X}" y1="130" x2="{AX1}" y2="130" stroke="#fff" stroke-opacity=".07"/>')

# lanes
for li, ph in enumerate(phases):
    y = TOP + li * ROW + 26
    st = [i["status"] for i in ph["items"]]
    acc = RED if all(s == "done" for s in st) else AMB if "now" in st else "#5b5c66" if not ph.get("far") else "#3e3f47"
    n_done = st.count("done")
    o.append(f'<rect x="{LANE_X}" y="{y - 24}" width="2" height="54" fill="{acc}"/>')
    o.append(f'<text x="{LANE_X + 14}" y="{y - 8}" class="ln" fill="{INK if not ph.get("far") else MUTE}">{ph["name"].upper()}</text>')
    o.append(f'<text x="{LANE_X + 14}" y="{y + 12}" class="k" fill="{MUTE}">{n_done}/{len(st)}{" · NOT PLANNED" if ph.get("far") else ""}</text>')
    # axis with ruler ticks
    dash = 'stroke-dasharray="2 5"' if ph.get("far") else ""
    o.append(f'<line x1="{AX0}" y1="{y}" x2="{AX1}" y2="{y}" stroke="{FAINT if ph.get("far") else LINE}" stroke-width="1" {dash}/>')
    for tx in range(AX0, AX1 + 1, 14):
        o.append(f'<line x1="{tx}" y1="{y - 3}" x2="{tx}" y2="{y - 1}" stroke="#fff" stroke-opacity=".08"/>')
    n = len(ph["items"])
    step = (AX1 - AX0) / max(8, max(len(q["items"]) for q in phases))  # same grid on every row
    xs = [AX0 + step * (k + .5) for k in range(n)]
    # completed run of the axis in red, with a slow light sweep
    last = max([k for k, s in enumerate(st) if s in ("done", "now")], default=-1)
    if last >= 0:
        xe = xs[last] if st[last] == "now" or last < n - 1 else AX1
        o.append(f'<line x1="{AX0}" y1="{y}" x2="{xe:.1f}" y2="{y}" stroke="{RED}" stroke-width="1.6"/>')
        o.append(f'<line x1="{AX0}" y1="{y}" x2="{xe:.1f}" y2="{y}" stroke="{RED2}" stroke-width="1.6" stroke-dasharray="40 200" class="sw"/>')
    for it, x in zip(ph["items"], xs):
        s, ms = it["status"], it.get("milestone")
        if s == "done":
            o.append(f'<polygon points="{diamond(x, y, 6)}" fill="{RED}"/><polygon points="{diamond(x, y, 10)}" fill="none" stroke="{RED}" stroke-opacity=".45"/>')
            vc, nc = RED2, "#cfc9bf"
        elif s == "now":
            p = max(0.0, min(1.0, it.get("progress", 0)))
            c = 2 * math.pi * 12
            o.append(f'<circle cx="{x:.1f}" cy="{y}" r="9" fill="none" stroke="{AMB}" class="rg"/>')
            o.append(f'<circle cx="{x:.1f}" cy="{y}" r="12" fill="#0b0b0d" stroke="#3a2c14" stroke-width="2"/>')
            o.append(f'<circle cx="{x:.1f}" cy="{y}" r="12" fill="none" stroke="{AMB2}" stroke-width="2" stroke-dasharray="{c * p:.1f} {c:.1f}" transform="rotate(-90 {x:.1f} {y})"/>')
            o.append(f'<polygon points="{diamond(x, y, 5)}" fill="{AMB2}"/>')
            o.append(f'<text x="{x:.1f}" y="{y - 22}" text-anchor="middle" class="k" fill="{AMB2}" style="font-size:9.5px">{round(p * 100)}%</text>')
            vc, nc = AMB2, INK
        elif ms:
            o.append(f'<polygon points="{diamond(x, y, 9)}" fill="#0b0b0d" stroke="{AMB2}" stroke-width="1.4"/><polygon points="{diamond(x, y, 4)}" fill="{AMB2}"/>')
            o.append(f'<polygon points="{diamond(x, y, 15)}" fill="none" stroke="{AMB2}" stroke-opacity=".35"/>')
            vc, nc = AMB2, "#cfc9bf"
        else:
            far = ph.get("far")
            o.append(f'<polygon points="{diamond(x, y, 6)}" fill="#0b0b0d" stroke="{"#45464f" if far else "#6b6c76"}" stroke-width="1.2"/>')
            vc, nc = ("#6f6b65", "#5f5b55") if far else ("#a39e95", "#7d7870")
        o.append(f'<text x="{x:.1f}" y="{y + 30}" text-anchor="middle" class="v" fill="{vc}">{it["v"]}</text>')
        for k, line in enumerate(wrap(it["name"])):
            o.append(f'<text x="{x:.1f}" y="{y + 46 + k * 13}" text-anchor="middle" class="n" fill="{nc}">{line}</text>')

# legend
lx, ly = AX1 - 340, H - 24
for k, (lab, kind) in enumerate([("SHIPPED", "done"), ("IN PROGRESS", "now"), ("PLANNED", "next")]):
    x = lx + k * 118
    if kind == "done":
        o.append(f'<polygon points="{diamond(x, ly - 4, 4.5)}" fill="{RED}"/>')
    elif kind == "now":
        o.append(f'<circle cx="{x}" cy="{ly - 4}" r="5" fill="none" stroke="{AMB2}" stroke-width="1.4"/>')
    else:
        o.append(f'<polygon points="{diamond(x, ly - 4, 4.5)}" fill="none" stroke="#6b6c76" stroke-width="1.2"/>')
    o.append(f'<text x="{x + 11}" y="{ly}" class="k" fill="{MUTE}" style="font-size:9.5px">{lab}</text>')
o.append(f'<text x="{LANE_X}" y="{ly}" class="k" fill="#5f5b55" style="font-size:9.5px">VERSIONS ARE THEMES, NOT PROMISES · DETAILS IN ROADMAP.MD</text>')
o.append("</svg>")
OUT.write_text("\n".join(o))
print(f"{OUT.relative_to(ROOT)}: {total} versions, {done_n} done, {OUT.stat().st_size // 1024} KB, {H}px tall")
