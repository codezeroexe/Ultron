// Ultron orb: point sphere, cube core, sparks, task mode, bloom, at a detail level (0 mini .. 1 full). 2D canvas.
// ---------- orb renderer (concept 5: point sphere, cube core, sparks, task mode) ----------
const PAL=["#E24B4A","#F09595","#A32D2D","#FCEBEB"],AMB=["#EF9F27","#FAC775","#FAEEDA"];
const MOOD={calm:{sp:1,rip:1,spark:1},cold:{sp:.45,rip:.55,spark:.4},amused:{sp:1.6,rip:1.5,spark:1.8}};
function fib(n){const a=[],g=Math.PI*(3-Math.sqrt(5));for(let i=0;i<n;i++){const y=1-2*(i+.5)/n,r=Math.sqrt(1-y*y);a.push([Math.cos(i*g)*r,y,Math.sin(i*g)*r])}return a}
const OUT=fib(1500),INN=fib(420);
const V=[[-1,-1,-1],[1,-1,-1],[1,1,-1],[-1,1,-1],[-1,-1,1],[1,-1,1],[1,1,1],[-1,1,1]],E=[[0,1],[1,2],[2,3],[3,0],[4,5],[5,6],[6,7],[7,4],[0,4],[1,5],[2,6],[3,7]];
const OV=[[1,0,0],[-1,0,0],[0,1.25,0],[0,-1.25,0],[0,0,1],[0,0,-1]],OE=[[0,2],[0,3],[0,4],[0,5],[1,2],[1,3],[1,4],[1,5],[2,4],[4,3],[3,5],[5,2]];
const IV=(()=>{const f=(1+Math.sqrt(5))/2,v=[];for(const a of[-1,1])for(const b of[-1,1])v.push([0,a,b*f],[a,b*f,0],[b*f,0,a]);return v.map(q=>q.map(c=>c/Math.hypot(...q)*1.2))})(),
  IE=(()=>{const e=[];for(let i=0;i<12;i++)for(let j=i+1;j<12;j++)if(Math.hypot(IV[i][0]-IV[j][0],IV[i][1]-IV[j][1],IV[i][2]-IV[j][2])<1.3)e.push([i,j]);return e})();
const SV=[[1,1,1],[1,-1,-1],[-1,1,-1],[-1,-1,1],[-1,-1,-1],[-1,1,1],[1,-1,1],[1,1,-1]],SE=[[0,1],[0,2],[0,3],[1,2],[1,3],[2,3],[4,5],[4,6],[4,7],[5,6],[5,7],[6,7]];
// personality presets: shell = how the dots are arranged, core = the shape in the middle
const LOOKS={ultron:{shell:"sphere",core:"holoUltron"},jarvis:{shell:"sphere",core:"holoJarvis"},friday:{shell:"sphere",core:"gyro"}};  // personality looks, chosen in mock-orb-holo.html
const rgb=h=>{const n=parseInt(h.slice(1),16);return[n>>16,n>>8&255,n&255]};
function rot(p,ay,ax,az=0){let[a,b,c]=p;let c1=Math.cos(ay),s1=Math.sin(ay);[a,c]=[a*c1+c*s1,-a*s1+c*c1];let c2=Math.cos(ax),s2=Math.sin(ax);[b,c]=[b*c2-c*s2,b*s2+c*c2];let c3=Math.cos(az),s3=Math.sin(az);[a,b]=[a*c3-b*s3,a*s3+b*c3];return[a,b,c]}
// Points in an order where any first N are spread evenly over the sphere (bit-reversed index),
// so a lower detail level is a subset of the full orb's points.
const RANK = (() => { const n = OUT.length, r = [];
  for (let i = 0; i < n; i++) { let v = 0, x = i; for (let b = 0; b < 11; b++) { v = (v << 1) | (x & 1); x >>= 1; } r.push([v, i]); }
  r.sort((a, b) => a[0] - b[0]); const rank = new Array(n); r.forEach(([, i], k) => rank[i] = k); return rank; })();
const clamp = v => Math.max(0, Math.min(1, v));
// grey-blend a #rrggbb colour by m (0 = same, 1 = grey)
const tint = (h, m) => { const n = parseInt(h.slice(1), 16); let r = n >> 16, g = n >> 8 & 255, b = n & 255; const l = (r * .3 + g * .59 + b * .11) * .85;
  r = Math.round(r + (l - r) * m); g = Math.round(g + (l - g) * m); b = Math.round(b + (l - b) * m); return "#" + ((1 << 24) | (r << 16) | (g << 8) | b).toString(16).slice(1); };
const hashId = str => { let h = 2166136261; for (let i = 0; i < str.length; i++) h = Math.imul(h ^ str.charCodeAt(i), 16777619); return h >>> 0; };
// scatter positions and stagger per point, for the summon effect
const SC = new Float32Array(OUT.length * 3), SG = new Float32Array(OUT.length);
for (let i = 0; i < OUT.length; i++) { const a = Math.random() * 6.283, z = Math.random() * 2 - 1, r = Math.sqrt(1 - z * z), m = .8 + Math.random(); SC[i * 3] = Math.cos(a) * r * m; SC[i * 3 + 1] = z * m; SC[i * 3 + 2] = Math.sin(a) * r * m; SG[i] = Math.random() * .4; }

/** Orb with a detail level d: 0 = mini (the 120 pt corner bubble), 1 = full detail.
 *  draw(t) paints its own canvas at this.detail; render() paints anywhere (the app's morph uses it). */

// personality entrances. x: target ctx (lighter), mo.A old orb, mo.B new orb, u 0..1, P0/P1 old/new palettes
const e3 = u => 1 - (1 - u) ** 3, io = u => u < .5 ? 4 * u ** 3 : 1 - (-2 * u + 2) ** 3 / 2, hh = n => { const v = Math.sin(n * 12.9898 + 78.233) * 43758.5453; return v - Math.floor(v); };
const FX = {
  // Ultron: a hostile takeover. The old orb tears into slices, red lightning crawls over it, static, then Ultron snaps together.
  glitch(x, mo, u, t, W, H, R, P0, P1) { const cx = W / 2, cy = H / 2, top = cy - R * 1.7, bh = R * 3.4 / 20, sd = Math.floor(t * 24), out = clamp(u / .5), inn = clamp((u - .38) / .55);
    if (out < 1) for (let i = 0; i < 20; i++) { const y = top + bh * i, big = hh(sd * 3 + i) > .6, off = (hh(sd * 7 + i) - .5) * R * (big ? 1.4 : .25) * out * out;
      x.globalAlpha = (1 - out) * (hh(sd * 5 + i) < out * .5 ? .15 : 1); x.drawImage(mo.A, 0, y, W, bh + 1, off, y, W, bh + 1); }
    const nl = Math.round(12 * Math.sin(Math.PI * clamp(u / .75)));  // lightning
    for (let k = 0; k < nl; k++) { const a0 = hh(k * 3.7 + Math.floor(t * 8)) * 6.283, len = R * (.6 + hh(k * 1.3) * .9); x.beginPath(); x.moveTo(cx, cy); let px = cx, py = cy;
      for (let s2 = 1; s2 <= 9; s2++) { const a = a0 + (hh(sd * 11 + k * 9 + s2) - .5) * 1.1, r = len * s2 / 9; px = cx + Math.cos(a) * r; py = cy + Math.sin(a) * r; x.lineTo(px, py); }
      for (const [col, lw, al] of [[P1[0], R / 45, .35], [P1[1], R / 110, .9], [P1[3], R / 260, 1]]) { x.strokeStyle = col; x.lineWidth = lw; x.globalAlpha = al; x.stroke(); } }
    const st = u > .28 && u < .72 ? Math.sin(Math.PI * (u - .28) / .44) : 0;  // static
    for (let k = 0; k < 260 * st; k++) { const a = hh(sd * 13 + k) * 6.283, r = Math.sqrt(hh(sd * 17 + k * 3)) * R * 1.15; x.globalAlpha = st * (.3 + .6 * hh(k + sd)); x.fillStyle = k % 3 ? P1[1] : P1[3]; x.fillRect(cx + Math.cos(a) * r, cy + Math.sin(a) * r, R / (20 + 40 * hh(k * 7)), R / 140 + 1); }
    if (inn > 0) { for (let i = 0; i < 20; i++) { const y = top + bh * i, sn = clamp(inn * 1.7 - hh(i * 5.1) * .7); if (sn <= 0) continue; const off = (1 - sn) ** 2 * (hh(i * 9 + sd) - .5) * R * 1.6;
        x.globalAlpha = sn * (hh(sd * 5 + i) < .3 * (1 - sn) ? .25 : 1); x.drawImage(mo.B, 0, y, W, bh + 1, off, y, W, bh + 1); }
      const sp = (1 - inn) * R * .07; if (sp > .5) { x.globalAlpha = .35 * (1 - inn); x.drawImage(mo.B, -sp, 0); x.drawImage(mo.B, sp, 0); } } },
  // JARVIS: a boot sequence. A scan line sweeps down, rewriting the old orb as JARVIS, while a HUD ring draws on with a sync counter.
  scan(x, mo, u, t, W, H, R, P0, P1) { const cx = W / 2, cy = H / 2, top = cy - R * 1.15, bot = cy + R * 1.15, e = io(clamp(u / .72)), ly = top + (bot - top) * e;
    x.save(); x.beginPath(); x.rect(0, ly, W, H); x.clip(); x.globalAlpha = 1 - clamp((u - .6) / .2); x.drawImage(mo.A, 0, 0); x.restore();
    x.save(); x.beginPath(); x.rect(0, 0, W, ly); x.clip(); x.globalAlpha = 1; x.drawImage(mo.B, 0, 0); x.restore();
    const on = clamp(1 - (u - .72) / .12); if (on > 0) { const ch = Math.sqrt(Math.max(0, (R * 1.3) ** 2 - (ly - cy) ** 2)) + R * .12, x0 = cx - ch, x1 = cx + ch;
      const g = x.createLinearGradient(0, ly - R * .5, 0, ly); g.addColorStop(0, "transparent"); g.addColorStop(1, P1[0] + "66"); x.globalAlpha = on; x.fillStyle = g; x.fillRect(x0, ly - R * .5, x1 - x0, R * .5);
      x.strokeStyle = P1[1]; x.lineWidth = 1; x.globalAlpha = on * .35; x.beginPath(); for (let gx = cx - Math.floor(ch / (R / 9)) * R / 9; gx <= x1; gx += R / 9) { x.moveTo(gx, ly - R * .5); x.lineTo(gx, ly); } x.stroke();
      x.strokeStyle = P1[3]; x.lineWidth = R / 70; x.globalAlpha = on; x.beginPath(); x.moveTo(x0, ly); x.lineTo(x1, ly); x.stroke();
      x.lineWidth = R / 110; x.beginPath(); for (const ex of [x0, x1]) { const dx = ex < cx ? 1 : -1; x.moveTo(ex + dx * R * .1, ly - R * .07); x.lineTo(ex, ly - R * .07); x.lineTo(ex, ly + R * .07); x.lineTo(ex + dx * R * .1, ly + R * .07); } x.stroke(); }
    const rv = e3(clamp(u / .8)), ra = R * 1.28, fo = 1 - clamp((u - .82) / .18); if (fo > 0) { x.globalAlpha = fo * .9; x.strokeStyle = P1[1]; x.lineWidth = R / 90; x.beginPath(); x.arc(cx, cy, ra, -1.571, -1.571 + rv * 6.283); x.stroke();
      x.lineWidth = R / 160; x.beginPath(); for (let k = 0; k < 60 * rv; k++) { const a = -1.571 + k / 60 * 6.283, l = k % 5 ? R * .04 : R * .09; x.moveTo(cx + Math.cos(a) * ra, cy + Math.sin(a) * ra); x.lineTo(cx + Math.cos(a) * (ra + l), cy + Math.sin(a) * (ra + l)); } x.stroke();
      const ha = -1.571 + rv * 6.283; x.fillStyle = P1[3]; x.beginPath(); x.arc(cx + Math.cos(ha) * ra, cy + Math.sin(ha) * ra, R / 40, 0, 6.283); x.fill();
      x.font = `500 ${Math.round(R / 7.5)}px "JetBrains Mono", ui-monospace, monospace`; x.textAlign = "left"; x.fillStyle = P1[1]; x.fillText(`SYNC ${String(Math.round(rv * 100)).padStart(3, " ")}%`, cx + ra * .78, cy - ra * .86); }
    if (u > .75) { const f = clamp((u - .75) / .25); x.globalAlpha = (1 - f) * .7; x.strokeStyle = P1[3]; x.lineWidth = R / 80 * (1 - f) + 1; x.beginPath(); x.arc(cx, cy, R * (1 + .7 * e3(f)), 0, 6.283); x.stroke(); } },
  // FRIDAY: a swarm. The old orb breaks into particles that spiral into a vortex, change colour, and settle into FRIDAY's sphere.
  swarm(x, mo, u, t, W, H, R, P0, P1) { const cx = W / 2, cy = H / 2;
    if (!mo.ps) { const sz = Math.ceil(R * 3.2), ox = Math.round(cx - sz / 2), oy = Math.round(cy - sz / 2), pick = (cv, n) => { const d = cv.getContext("2d").getImageData(ox, oy, sz, sz).data, out = [];
        for (let k = 0; out.length < n && k < n * 40; k++) { const px = Math.floor(Math.random() * sz), py = Math.floor(Math.random() * sz), i = (py * sz + px) * 4; if (d[i] + d[i + 1] + d[i + 2] > 300) out.push([ox + px - cx, oy + py - cy, d[i], d[i + 1], d[i + 2]]); } return out; };
      const A = pick(mo.A, 700), B = pick(mo.B, 700), n = Math.min(A.length, B.length);
      mo.ps = Array.from({ length: n }, (_, k) => ({ a: A[k], b: B[k], dl: Math.random() * .15, sp: .7 + Math.random() * .6 })); }
    x.globalAlpha = 1 - clamp(u / .15); x.drawImage(mo.A, 0, 0); x.globalAlpha = clamp((u - .72) / .28); x.drawImage(mo.B, 0, 0);
    const pf = 1 - clamp((u - .82) / .18), z = R / 55;
    for (const q of mo.ps) { const v = clamp((u - q.dl) / .85), m = io(v), r0 = Math.hypot(q.a[0], q.a[1]), a0 = Math.atan2(q.a[1], q.a[0]), r1 = Math.hypot(q.b[0], q.b[1]), a1 = Math.atan2(q.b[1], q.b[0]) + 6.283 * 1.5 * q.sp;
      const pu = Math.sin(Math.PI * v), rr = (r0 + (r1 - r0) * m) * (1 - .45 * pu) + R * .25 * pu * q.sp, cm = clamp((v - .25) / .4), col = [0, 1, 2].map(i => Math.round(q.a[2 + i] + (q.b[2 + i] - q.a[2 + i]) * cm));
      x.fillStyle = `rgb(${col})`;
      for (let tr = 0; tr < 3; tr++) { const aa = a0 + (a1 - a0) * Math.max(0, m - tr * .025); x.globalAlpha = pf * (tr ? .35 / tr : .95); x.beginPath(); x.arc(cx + Math.cos(aa) * rr, cy + Math.sin(aa) * rr, z * (1 - tr * .25) * (1 + pu * .6), 0, 6.283); x.fill(); } } },
};
class Orb {
  constructor(cv, scale) { this.cv = cv; this.S = scale; this.detail = 1; this.ext = null; this.state = "idle"; this.mood = "calm"; this.approval = false; this.env = 0; this.envS = 0; this.envT = 0; this.energy = .1;
    this.task = 0; this.think = 0; this.appr = 0; this.prog = 0; this.sparks = [];
    this.units = []; this.muted = false; this.disconnected = false;  // units: [{id, status}]; see render()
    this.us = new Map(); this.seen = new Set(); this.pm = new Float32Array(OUT.length); this.pk = new Uint8Array(OUT.length); this.pd = new Float32Array(OUT.length);
    this.idl = 0; this.mu = 0; this.di = 0; this.ru = 0; this.PAL = PAL; this.AMB = AMB; this.shell = "sphere"; this.core = "cube"; this.pp = PAL; this.aa = AMB; this.cm = 0; this.toff = 0; this.ft = null; this.fe = null; this.sumT = null; this.sumReq = false; this._m = { sp: 1, rip: 1, spark: 1 };
    this.off = document.createElement("canvas"); this.x = this.off.getContext("2d");
    this.lo = document.createElement("canvas"); this.lx = this.lo.getContext("2d");
    this.sats = [0, 1, 2].map(i => ({ tilt: [.9, -.6, .2][i], ph: i * 2.09, sp: [1.1, .8, 1.4][i] }));
    this.streams = Array.from({ length: 50 }, () => ({ a: Math.random() * 6.283, r: Math.random(), s: .4 + Math.random() * .8 })); }
  step(t) { const k = Math.min(4, this.lt == null ? 1 : (t - this.lt) * 60); this.lt = t; const isT = this.state === "task";
    const ease = (v, to, r) => v + (to - v) * Math.min(1, r * k);
    this.energy = ease(this.energy, { speak: 1, listen: .45, think: .55, task: .6 }[this.state] ?? .12, .04);
    this.think = ease(this.think, this.state === "think" ? 1 : 0, .08); this.appr = ease(this.appr, this.approval ? 1 : 0, .06); this.task = ease(this.task, isT ? 1 : 0, .05);
    let run = 0; for (let i = 0; i < this.units.length; i++) if (this.units[i].status === "running") run = 1;
    this.ru = ease(this.ru, run, .06); this.idl = ease(this.idl, this.state === "idle" && !this.approval ? 1 : 0, .04);
    this.mu = ease(this.mu, this.muted ? 1 : 0, .1); this.di = ease(this.di, this.disconnected ? 1 : 0, .1);
    if (this.ext != null) { const g = this.state === "speak" ? Math.min(1, this.ext * 1.6) : this.state === "listen" ? Math.min(.4, this.ext) : 0;
      this.env += (g - this.env) * Math.min(1, (g > this.env ? .45 : .18) * k); }
    else if ((this.envT -= k / 60) <= 0) { this.envT = .07 + Math.random() * .16; this.env = this.state === "speak" ? .25 + Math.random() * .75 : this.state === "listen" ? .08 + Math.random() * .2 : isT ? .15 : .03; }
    this.envS = ease(this.envS, this.env, .3); this.k = k; }
  /** One-shot assemble effect: points fly in to their places, core fades up (~0.5 s). */
  summon() { this.sumReq = true; }
  /** Colour scheme: pal = 4 main colours (base, light, dark, near-white), amb = 3 unit colours (base, light, pale). */
  /** look: a preset name (ultron, jarvis, friday) or {shell, core}. */
  theme(pal, amb, look = "ultron") { const l = typeof look === "string" ? LOOKS[look] || LOOKS.ultron : look;
    this.PAL = pal; this.AMB = amb; this.shell = l.shell || "sphere"; this.core = l.core || "cube"; this.cm = -1; }
  // keep per-unit animation state in step with this.units (same id = same state)
  _sync(t, L) { const us = this.us, seen = this.seen; seen.clear();
    for (let i = 0; i < this.units.length; i++) { const u = this.units[i]; seen.add(u.id); let s = us.get(u.id);
      if (!s) { s = this._mk(u.id, t, u.status); us.set(u.id, s); }
      else if (s.st !== u.status) { s.st = u.status; s.ts = t; s.gone = false; } }
    for (const id of us.keys()) if (!seen.has(id)) us.delete(id); }
  _mk(id, t, st) { const used = new Set(); for (const o of this.us.values()) used.add(o.slot); const h = hashId(String(id)); let slot = h % 12; for (let i = 0; i < 12 && used.has(slot); i++) slot = (slot + 1) % 12;
    const y = (((slot * .618034) % 1) * 2 - 1) * .75, a = slot * 2.39996, r = Math.sqrt(1 - y * y), dir = [Math.cos(a) * r, y, Math.sin(a) * r];
    const ix = [], dt = []; OUT.forEach((q, i) => { const dp = q[0] * dir[0] + q[1] * dir[1] + q[2] * dir[2]; if (dp > .7) { ix.push(i); dt.push(dp); } });
    return { id, st, t0: t, ts: t, slot, idx: Uint16Array.from(ix), dots: Float32Array.from(dt), tilt: ((h >> 3) % 100 / 100 - .5) * 1.8, tz: ((h >> 11) % 100 / 100 - .5) * .8,
      ph: (h % 628) / 100, sp: .8 + (h >> 7) % 70 / 100, a: (h % 628) / 100, spd: 1, gone: false, vis: 1, al: 1 }; }
  // where a shell point sits: [x, y, z, radius factor]. Unit patches keep the plain sphere.
  _shell(q, t, L, i) { const sh = this.shell; if (sh === "sphere") return [q[0], q[1], q[2], 1];
    const T2 = 6.283, lon = Math.atan2(q[2], q[0]), rxz = Math.sqrt(1 - q[1] * q[1]);
    const atLon = (a, y) => { const r = Math.sqrt(1 - y * y); return [Math.cos(a) * r, y, Math.sin(a) * r, 1]; };
    const lat = () => { const B = L(4, 7), ys = Math.max(-.97, Math.min(.97, Math.round(q[1] * B) / B)), k = Math.sqrt(1 - ys * ys) / Math.max(.05, rxz); return [q[0] * k, ys, q[2] * k, 1]; };
    if (sh === "flow") return [q[0], q[1], q[2], 1 + .17 * Math.sin(lon * 3 + t * 1.3) * Math.cos(q[1] * 2.2 - t * .9)];
    if (sh === "rings") return lat();
    if (sh === "grid") { const B = L(4, 7), M = Math.round(L(6, 12)), ys = Math.round(q[1] * B) / B, ls = Math.round(lon / (T2 / M)) * (T2 / M);
      return Math.abs(q[1] - ys) * B < Math.abs(lon - ls) / (T2 / M) * .9 ? lat() : atLon(ls, q[1]); }  // nearer line wins, in line spacings
    if (sh === "spiral") { const A = Math.round(L(4, 6)), tw = 5, ph = Math.round((lon + tw * q[1] + t * .4) / (T2 / A)) * (T2 / A); return atLon(ph - tw * q[1] - t * .4, q[1]); }
    if (sh === "sparks") { const k = i % 3, tl = [[.9, .2], [-.7, 1.1], [.2, -1.0]][k], a = lon + t * (.9 + k * .35) * (k % 2 ? -1 : 1), rr = .88 + .24 * (q[1] + 1) / 2;
      const v = rot([Math.cos(a) * rr, 0, Math.sin(a) * rr], 0, tl[0], tl[1]); return [v[0], v[1], v[2], 1]; }  // Mystic Arts: sparks spinning on three tilted rings
    if (sh === "filaments") { const M = Math.round(L(8, 16)), ls = Math.round(lon / (T2 / M)) * (T2 / M); return atLon(ls + .55 * Math.sin(q[1] * 3 + t * 1.2 + ls * 2), q[1]); }  // Mind Stone: bending strands of energy
    if (sh === "kinetic") { const w = (t * .6) % 1.6 - .3, dd = Math.acos(Math.max(-1, Math.min(1, q[1]))) / Math.PI; return [q[0], q[1], q[2], 1 + .15 * Math.exp(-((dd - w) ** 2) / .004)]; }  // Vibranium: a shockwave sweeping pole to pole
    if (sh === "saturn") { if (Math.abs(q[1]) < .38) { const rr = 1.08 + (q[1] + .38) / .76 * .42; return [Math.cos(lon + t * .15) * rr, 0, Math.sin(lon + t * .15) * rr, 1]; }
      return [q[0] * .62, q[1] * .62, q[2] * .62, 1]; }
    return [q[0], q[1], q[2], 1]; }
  // Hologram structures in unit-sphere coordinates, made once. hr(n): repeatable random in [0, 1).
  _holoBuild(kind) { const hr = n => { const v = Math.sin(n * 12.9898 + 78.233) * 43758.5453; return v - Math.floor(v); };
    const sph = (lon, lat, r) => [Math.cos(lat) * Math.cos(lon) * r, Math.sin(lat) * r, Math.cos(lat) * Math.sin(lon) * r];
    if (kind === "holoJarvisFilm") {  // film JARVIS: nested open shells with circuit-board traces (Age of Ultron, 0:01-0:15)
      const shells = [[.46, .30], [.72, -.19], [1, .12]].map(([r, sp], s) => {
        const arcs = []; for (let k = 0; k < 7; k++) { const lat = -1.2 + 2.4 * (k + .5) / 7; let a = hr(s * 50 + k) * 6.283;
          for (let n = 0; n < 3; n++) { const len = .6 + hr(s * 70 + k * 5 + n) * 1.1; arcs.push({ lat, a0: a, a1: a + len }); a += len + .25 + hr(s * 90 + k * 3 + n) * .6; } }
        const mer = Array.from({ length: 6 }, (_, k) => ({ lon: k / 6 * 3.1416 + hr(s * 30 + k) * .3, b0: -1.3 + hr(s * 40 + k) * .6, b1: .7 + hr(s * 45 + k) * .6 }));
        const traces = Array.from({ length: s === 2 ? 70 : 34 }, (_, k) => { let lon = hr(s * 300 + k * 1.3) * 6.283, lat = (hr(s * 400 + k * 2.1) - .5) * 2.4; const pts = [[lon, lat]], chips = [];
          for (let st = 0; st < 2 + Math.floor(hr(s * 500 + k) * 4); st++) { const mv = (hr(s * 600 + k * 9 + st) - .5) * .6; if (st % 2) lat = Math.max(-1.35, Math.min(1.35, lat + mv)); else lon += mv;
            pts.push([lon, lat]); if (hr(s * 700 + k * 3 + st) > .7) chips.push([lon, lat, .025 + hr(s * 800 + k + st) * .035]); }
          return { pts, chips }; });
        return { r, sp, arcs, mer, traces }; });
      return { shells };
    }
    if (kind === "holoUltronFilm") {  // film Ultron/Mind Stone: a churning lumpy membrane, a nucleus with radiating filaments (0:10-0:38)
      const rings = Array.from({ length: 26 }, (_, k) => ({ a: hr(k * 1.9) * 6.283, b: hr(k * 2.7) * 3.1416, sh: .55 + hr(k * 3.3) * .5 }));
      const fibers = Array.from({ length: 48 }, (_, k) => { const z = hr(k * 4.1) * 2 - 1, a = hr(k * 5.3) * 6.283, rr = Math.sqrt(1 - z * z);
        return { d: [Math.cos(a) * rr, z, Math.sin(a) * rr], ph: hr(k * 6.7) * 10, br: .35 + hr(k * 7.9) * .3, bd: (hr(k * 8.3) - .5) * 1.4 }; });
      const glyphs = Array.from({ length: 150 }, (_, k) => ({ v: [hr(k * 1.1) - .5, hr(k * 2.2) - .5, hr(k * 3.3) - .5].map(u => u * 1.6), ph: hr(k * 4.4) * 6.283, w: 1 + hr(k * 5.5) * 2.5 }));
      const needles = Array.from({ length: 12 }, (_, k) => ({ a: hr(k * 6.6) * 3.1416, o: (hr(k * 7.7) - .5) * 1.2, ph: hr(k * 8.8) * 6.283 }));
      const tendrils = Array.from({ length: 7 }, (_, k) => ({ a: hr(k * 9.9) * 6.283, ph: hr(k * 10.1) * 6.283, len: .3 + hr(k * 11.3) * .25 }));
      return { rings, fibers, glyphs, needles, tendrils, hr };
    }
    if (kind === "holoJarvis") {
      const rings = Array.from({ length: 8 }, (_, k) => { const segs = []; let a = hr(k * 7) * 6.283;
        while (segs.length < 5) { const len = .5 + hr(k * 31 + segs.length) * 1.2; segs.push([a, a + len]); a += len + .15 + hr(k * 13 + segs.length) * .5; }
        return { t0: hr(k * 3) * 3.14, t1: hr(k * 5) * 3.14, sp: (.15 + hr(k * 11) * .4) * (k % 2 ? -1 : 1), r: .78 + hr(k * 17) * .24, segs, w: k < 2 ? 1.6 : 1 }; });
      const traces = Array.from({ length: 150 }, (_, k) => { let lon = hr(k * 1.3) * 6.283, lat = (hr(k * 2.1) - .5) * 2.6; const r = .5 + hr(k * 3.7) * .5, pts = [sph(lon, lat, r)];
        const steps = 3 + Math.floor(hr(k * 4.9) * 5);
        for (let s = 0; s < steps; s++) { const dl = (s % 2 ? 0 : 1), mv = (hr(k * 9 + s) - .5) * .7;
          for (let u = 1; u <= 3; u++) { if (dl) lon += mv / 3; else lat = Math.max(-1.4, Math.min(1.4, lat + mv / 3)); pts.push(sph(lon, lat, r)); } }
        return { pts, ph: hr(k * 6.1), sp: .15 + hr(k * 8.3) * .35, fl: hr(k * 5.5) * 6.283 }; });
      const spokes = Array.from({ length: 22 }, (_, k) => ({ d: sph(hr(k * 2.7) * 6.283, (hr(k * 3.3) - .5) * 2.8, 1), len: .7 + hr(k * 4.1) * .3 }));
      return { rings, traces, spokes };
    }
    // holoUltron: crumpled crystalline shells, nerve fibres from the centre, drifting data fragments
    const V = fib(64), nb = [];
    V.forEach((a, i) => V.map((b, j) => [j, a[0] * b[0] + a[1] * b[1] + a[2] * b[2]]).filter(([j]) => j !== i).sort((u, v) => v[1] - u[1]).slice(0, 4).forEach(([j]) => { if (i < j) nb.push([i, j]); }));
    const fibers = Array.from({ length: 64 }, (_, k) => ({ d: V[Math.floor(hr(k * 3.1) * V.length)].map((c, n) => c + (hr(k * 7 + n) - .5) * .5), ph: hr(k * 2.3) * 10, len: .65 + hr(k * 5.9) * .35 }));
    const CL = [[.6, .3], [2.4, -.5], [3.9, .7], [5.2, -.2]];  // dust clumps: [lon, lat]
    const dust = Array.from({ length: 460 }, (_, k) => { const cl = k % 9 < 5 ? CL[k % 4] : null;
      return cl ? { lon: cl[0] + (hr(k * 1.7) - .5) * .9, lat: cl[1] + (hr(k * 2.9) - .5) * .6, r: 1.02 + hr(k * 4.3) * .4, sp: .12 + hr(k * 6.7) * .1, z: hr(k * 9.1), streak: true }
        : { lon: hr(k * 1.7) * 6.283, lat: (hr(k * 2.9) - .5) * 2.4, r: 1.0 + hr(k * 4.3) * .55, sp: (hr(k * 6.7) - .5) * .5, z: hr(k * 9.1), frag: k % 8 === 0 }; });
    const F3 = fib(300), hair = Array.from({ length: 300 }, (_, k) => { const v = F3[k], a = [hr(k * 3.3) - .5, hr(k * 4.4) - .5, hr(k * 5.5) - .5], tg = [v[1] * a[2] - v[2] * a[1], v[2] * a[0] - v[0] * a[2], v[0] * a[1] - v[1] * a[0]], tl = Math.hypot(...tg) || 1;
      return { v, tg: tg.map(u => u / tl), len: .06 + hr(k * 6.1) * .14, sh: k % 3, ph: hr(k * 7.7) * 10 }; });
    return { V, nb, fibers, dust, hair, hr };
  }
  // a unit in hologram style: Ultron a spinning crystal shard on a flickering nerve, JARVIS a ringed node on a data trace
  _unitGlyph(x, c, R, L, t, s, ang, rad, col, al, sr, p) {
    const at = a => rot([Math.cos(a) * rad, 0, Math.sin(a) * rad], 0, s.tilt, s.tz), q = at(ang), fa = al * (q[2] > 0 ? 1 : .5), lw = R / 240 * L(2.2, 1) * 1.2;
    const hr = n => { const v = Math.sin(n * 12.9898 + 78.233) * 43758.5453; return v - Math.floor(v); }, X = c + q[0], Y = c + q[1];
    x.strokeStyle = col; x.fillStyle = col; x.lineWidth = lw;
    if (this.core.startsWith("holoUltron")) {
      const sd = Math.floor(t * 7 + s.ph * 9), ux = q[0], uy = q[1]; x.globalAlpha = fa * .45; x.beginPath(); x.moveTo(c + ux * .3, c + uy * .3);
      for (let u = 1; u <= 5; u++) { const f = .3 + .7 * u / 5, j = u < 5 ? (hr(sd + u * 3.7) - .5) * R * .07 : 0; x.lineTo(c + ux * f - uy / rad * j, c + uy * f + ux / rad * j); }
      x.stroke(); const v = OV.map(o => rot([o[0] * sr * 2.2, o[1] * sr * 2.2, o[2] * sr * 2.2], t * 1.4 + s.ph, .5, t * .6));
      x.globalAlpha = fa; x.beginPath(); OE.forEach(([i, j]) => { x.moveTo(X + v[i][0], Y + v[i][1]); x.lineTo(X + v[j][0], Y + v[j][1]); }); x.stroke();
      x.globalAlpha = fa * .9; x.fillStyle = p[3]; x.fillRect(X - lw, Y - lw, lw * 2, lw * 2);
    } else if (this.core === "gyro") {  // FRIDAY: a tiny gyroscope with a short comet trail
      for (let u = 1; u <= 4; u++) { const w = at(ang - u * .1); x.globalAlpha = fa * .3 * (1 - u / 5); x.beginPath(); x.arc(c + w[0], c + w[1], sr * .5, 0, 6.283); x.fill(); }
      x.globalAlpha = fa; for (const [k2, rr] of [[1, 2], [-1.3, 1.5]]) { x.beginPath(); x.ellipse(X, Y, sr * rr, sr * rr * Math.abs(Math.cos(t * 2 * k2 + s.ph)) + lw * .5, t * k2 + s.ph, 0, 6.283); x.stroke(); }
      x.beginPath(); x.arc(X, Y, sr * .5, 0, 6.283); x.fill();
    } else {
      x.globalAlpha = fa * .35; x.beginPath(); for (let u = 0; u <= 16; u++) { const w = at(ang - u / 16 * .9); u ? x.lineTo(c + w[0], c + w[1]) : x.moveTo(c + w[0], c + w[1]); } x.stroke();
      const n = Math.hypot(q[0], q[1]) || 1; x.globalAlpha = fa * .5; x.setLineDash([lw * 3, lw * 3]); x.beginPath(); x.moveTo(c + q[0] / n * R, c + q[1] / n * R); x.lineTo(X, Y); x.stroke();
      x.lineDashOffset = -t * 20 * lw; x.globalAlpha = fa * .8; x.beginPath(); x.arc(X, Y, sr * 2, 0, 6.283); x.stroke(); x.setLineDash([]); x.lineDashOffset = 0;
      x.globalAlpha = fa; x.beginPath(); x.arc(X, Y, sr * 1.1, 0, 6.283); x.stroke(); x.beginPath(); x.arc(X, Y, sr * .45, 0, 6.283); x.fill();
    } }
  resize() {}  // kept for the page: render() sizes its own buffers
  /** Switch personality with that personality's own entrance: Ultron glitches in, JARVIS boots up, FRIDAY swarms in. */
  morph(pal, amb, look) { const o = new Orb(document.createElement("canvas"), this.S); o.theme(pal, amb, look);
    const fx = o.core.startsWith("holoUltron") ? "glitch" : o.core.startsWith("holoJarvis") ? "scan" : "swarm"; this.mo = { o, fx, t0: null, D: fx === "swarm" ? 1.9 : 1.6 }; }
  draw(t) { this.step(t); const c = this.cv, x = c.getContext("2d"), W = c.width, H = c.height, R = W * this.S; x.clearRect(0, 0, W, H);
    const mo = this.mo; if (!mo) return this.render(x, t, W / 2, H / 2, R, this.detail);
    if (mo.t0 == null) { mo.t0 = t; mo.A = document.createElement("canvas"); mo.B = document.createElement("canvas"); }
    const u = clamp((t - mo.t0) / mo.D), o = mo.o;
    for (const k of ["state", "env", "energy", "mood", "approval", "units", "muted", "prog", "detail", "disconnected"]) o[k] = this[k];
    o.step(t); for (const cv of [mo.A, mo.B]) if (cv.width !== W || cv.height !== H) { cv.width = W; cv.height = H; }
    const a = mo.A.getContext("2d"), b = mo.B.getContext("2d"); a.clearRect(0, 0, W, H); b.clearRect(0, 0, W, H);
    if (u < .9) this.render(a, t, W / 2, H / 2, R, this.detail); o.render(b, t, W / 2, H / 2, R, this.detail);
    x.save(); x.globalCompositeOperation = "lighter"; FX[mo.fx](x, mo, u, t, W, H, R, this.PAL, o.PAL); x.restore();
    if (u >= 1) { const cv = this.cv; Object.assign(this, o); this.cv = cv; this.mo = null; } }
  /** Draw centred at (cx, cy) with sphere radius R onto ctx. */
  render(ctx, t, cx, cy, R0, d) {
    // disconnected: freeze the clock, so the last pose stays; resume without a jump
    if (this.disconnected) { if (this.ft == null) this.ft = t; } else if (this.ft != null) { this.toff += t - this.ft; this.ft = null; }
    t = (this.ft ?? t) - this.toff;
    if (this.sumReq) { this.sumT = t; this.sumReq = false; }
    const sp0 = this.sumT == null ? 1 : clamp((t - this.sumT) / .55), se = 1 - (1 - sp0) ** 3;  // summon progress, eased
    const L = (a, b) => a + (b - a) * d, k = this.disconnected ? 0 : (this.k || 1), isT = this.state === "task", gl = this.core.startsWith("holo") || this.core === "gyro", tc = isT, mu = this.mu, ct = Math.max(mu * .7, this.di);
    const m0 = MOOD[this.mood], m = this._m; m.sp = m0.sp; m.rip = m0.rip * (1 - mu); m.spark = m0.spark;
    if (Math.abs(ct - this.cm) > .004) { this.cm = ct; this.pp = this.PAL.map(h => tint(h, ct)); this.aa = this.AMB.map(h => tint(h, ct)); }
    const p = this.pp, am = this.aa, R = R0 * (1 - .15 * this.idl), dim = (1 - .45 * this.idl) * (1 - .4 * this.di);
    const S = Math.ceil(R0 * 4.4); if (this.off.width !== S) { this.off.width = this.off.height = S; this.lo.width = this.lo.height = Math.max(8, Math.round(S / 4)); }
    const x = this.x, c = S / 2, K = this.think, T = this.task, A = this.appr, Ts = this.units.length ? this.ru : T, pulse = .55 + .45 * Math.sin(t * 3);
    let e = L(this.envS, this.env) * this.energy * (1 - mu * .7);  // the mini uses the smoothed voice level: big shapes look jumpy otherwise
    if (this.disconnected) { if (this.fe == null) this.fe = e; e = this.fe; } else this.fe = null;
    // unit patches: which points are in which unit's cap (membership precomputed per unit)
    this._sync(t); const pm = this.pm, pk = this.pk, pd = this.pd, us = this.us; pm.fill(0); pk.fill(0); pd.fill(0);
    let j = 0; for (const s of us.values()) { if (s.gone) continue;
      const sc = t - s.ts, ap = clamp((t - s.t0) / .5), st = s.st; let capK = ap * ap * (3 - 2 * ap), al = ap, kind = 1, pdv = 0;
      if (st === "needs") kind = 2;
      else if (st === "done") { const f = clamp((sc - .25) / .8); if (sc > 1.05) { s.gone = true; continue; } kind = sc < .25 ? 5 : 3; capK = 1 - f * f * (3 - 2 * f); al = 1; }
      else if (st === "failed") { if (sc > 1.1) { s.gone = true; continue; } kind = 4; capK = 1; al = 1 - clamp(sc); pdv = sc; }
      s.vis = j++ < 3 ? 1 : d; s.al = al; if (s.vis < .02 || capK < .01) continue;  // mini: at most 3 patches
      const cs = 1 - (1 - L(.62, .76)) * capK, v = al * s.vis; for (let q = 0; q < s.idx.length; q++) if (s.dots[q] > cs) { const i = s.idx[q]; pm[i] = v; pk[i] = kind; pd[i] = pdv; } }
    if (gl) { pm.fill(0); pk.fill(0); pd.fill(0); }
    x.clearRect(0, 0, S, S); x.globalCompositeOperation = "lighter";
    let g = x.createRadialGradient(c, c, R * .2, c, c, R * 1.9); g.addColorStop(0, (tc ? am[0] : p[0]) + "38"); g.addColorStop(1, "transparent"); x.fillStyle = g; x.fillRect(0, 0, S, S);
    const sp = m.sp * (.4 + this.energy) * (1 + K * 1.4), ay = t * .3 * sp, ax = .35 + Math.sin(t * .3) * .12, scanY = Math.sin(t * 1.6) * 1.1;
    const breathe = (1 + Math.sin(t * 1.2) * L(.02, .015) + e * L(.09, .07)) * (1 - K * (.05 + Math.sin(t * 5) * .015));
    const n = L(260, OUT.length), unit = R * L(1 / 30, 1 / 112), round = unit > 1.6, pts = [];
    const holo = this.core.startsWith("holo");
    if (d > .02 && !holo) for (const q of INN) { const r = rot([q[0] * R * .62, q[1] * R * .62, q[2] * R * .62], -ay * 1.6, ax + .4); pts.push([r[0], r[1], r[2], 0, 1, 0, d * se]); }
    OUT.forEach((q, i) => { const a = clamp((n - RANK[i]) / 90 + 1); if (!a || holo) return;
      const n1 = Math.sin(q[0] * 2 + t * 2.2 * m.rip) * Math.sin(q[1] * 2.5 - t * 1.8 * m.rip);
      const n2 = Math.sin(q[0] * 4 + t * 3 * m.rip) * Math.sin(q[1] * 5 - t * 2.4 * m.rip) * Math.sin(q[2] * 3 + t * 1.7);
      const kd = pk[i], f = kd === 4 ? 1 + Math.min(1, pd[i]) * .5 : 1;  // failed points drift outward
      const [qx, qy, qz, fl] = kd ? [q[0], q[1], q[2], 1] : this._shell(q, t, L, i);
      const nz = n1 + (n2 - n1) * d, rr = R * breathe * f * fl * (1 + nz * L(.2, .24) * e * m.rip), r = rot([qx * rr, qy * rr, qz * rr], ay, ax);
      if (kd === 4 && pd[i] < .3) r[0] += Math.sin(Math.floor(t * 24) * 7.7 + Math.floor(r[1] / (R * .12))) * R * .07;  // glitch: a few frames of sideways tearing
      let aa = a;
      if (sp0 < 1) { const u = clamp(sp0 * 1.4 - SG[i]), w = 1 - (1 - u) ** 3; r[0] = SC[i * 3] * R * 2.2 + (r[0] - SC[i * 3] * R * 2.2) * w; r[1] = SC[i * 3 + 1] * R * 2.2 + (r[1] - SC[i * 3 + 1] * R * 2.2) * w; r[2] = SC[i * 3 + 2] * R * 2.2 + (r[2] - SC[i * 3 + 2] * R * 2.2) * w; aa *= .3 + .7 * w; }
      pts.push([r[0], r[1], r[2], nz, 0, Math.exp(-((q[1] - scanY) ** 2) / L(.02, .004)) * T, aa, kd, pm[i]]); });
    if (this.state === "speak" && !this.disconnected && d > .3 && Math.random() < e * .9 * m.spark * k) for (let j = 0; j < 1 + Math.floor(e * 4 * m.spark); j++)
      this.sparks.push({ q: OUT[Math.floor(Math.random() * OUT.length)], ay, ax, d: 1.02, v: .006 + Math.random() * .012 * e, life: 1 });
    this.sparks = this.sparks.filter(s => (s.life -= .018 * k) > 0); pts.sort((a, b) => a[2] - b[2]);
    const dot = q => { const dep = clamp((q[2] / R + 1) / 2);  // points can sit outside R (idle shrink, failed patches drifting off)
      if (q[4]) { x.globalAlpha = (.12 + dep * .4) * q[6]; x.fillStyle = p[1]; const s = 1.4 * R / 112; x.fillRect(c + q[0] - s / 2, c + q[1] - s / 2, s, s); return; }
      const kd = q[7]; let s;
      if (kd) { x.globalAlpha = Math.min(1, (.7 + dep * .3) * q[6] * q[8] * (kd === 2 ? .7 + .3 * pulse : kd === 5 ? 1.3 : 1));
        x.fillStyle = kd === 1 ? (dep > .35 ? am[1] : am[0]) : kd === 2 ? (dep > .5 ? "#EAF4FF" : "#CFE6FF") : kd === 5 ? "#FFFFFF" : kd === 3 ? am[2] : "#8C8C92"; s = (1.9 + dep * 1.8) * unit * (kd === 5 ? 1.25 : 1) * (holo ? .5 : 1); }
      else { const hot = q[3] * e > .22, band = q[5] > .3; x.globalAlpha = (band ? .95 : .1 + dep * .7) * q[6];
        x.fillStyle = band ? am[1] : hot ? p[3] : dep > .6 ? p[1] : p[0]; s = (band ? 2.6 : hot ? 2.4 : .8 + dep * 1.5) * unit; }
      if (round) { x.beginPath(); x.arc(c + q[0], c + q[1], s / 2, 0, 6.283); x.fill(); } else x.fillRect(c + q[0] - s / 2, c + q[1] - s / 2, s, s); };
    pts.filter(q => q[2] < 0).forEach(dot);
    const cs = R * L(.27, .24) * (1 + e * .35 + T * .1), cr = t * (.6 + T * 1.2 + K * 2.4) * m.sp;
    g = x.createRadialGradient(c, c, 0, c, c, cs * 2.6); g.addColorStop(0, K > .3 ? "#FFFFFF" : p[3] + "cc"); g.addColorStop(.35, (tc ? am[0] : p[0]) + "88"); g.addColorStop(1, "transparent");
    x.globalAlpha = se * (holo ? .3 : 1); x.fillStyle = g; x.beginPath(); x.arc(c, c, cs * (holo ? 1.6 : 2.6), 0, 6.283); x.fill();
    const cube = (size, a1, a2, a3, col, w, al, lit) => { const v = V.map(q => rot([q[0] * size, q[1] * size, q[2] * size], a1, a2, a3));
      E.forEach(([i, j], n) => { const on = lit != null && n < lit; x.strokeStyle = on ? am[1] : col; x.lineWidth = on ? w * 1.5 : w;
        x.globalAlpha = se * (on ? .95 : al * (.55 + .45 * ((v[i][2] + v[j][2]) / (4 * size) + .5))); x.beginPath(); x.moveTo(c + v[i][0], c + v[i][1]); x.lineTo(c + v[j][0], c + v[j][1]); x.stroke(); }); };
    const lit = null, w = R * L(1 / 38, 1.6 / 112);
    const wire = (VS, ES, size, a1, a2, a3, col, lw, al, lit) => { const v = VS.map(q => rot([q[0] * size, q[1] * size, q[2] * size], a1, a2, a3));
      ES.forEach(([i, j], n) => { const on = lit != null && n < lit; x.strokeStyle = on ? am[1] : col; x.lineWidth = on ? lw * 1.5 : lw;
        x.globalAlpha = se * (on ? .95 : al * (.55 + .45 * ((v[i][2] + v[j][2]) / (4 * size) + .5))); x.beginPath(); x.moveTo(c + v[i][0], c + v[i][1]); x.lineTo(c + v[j][0], c + v[j][1]); x.stroke(); }); };
    const ring = (size, a1, a2, col, lw, al, from = 0, to = 6.283) => { x.strokeStyle = col; x.lineWidth = lw; x.beginPath();
      for (let i = 0; i <= 48; i++) { const a = from + (to - from) * i / 48, q = rot([Math.cos(a) * size, Math.sin(a) * size, 0], a1, a2);
        x.globalAlpha = se * al * (.5 + .5 * clamp(q[2] / size * .5 + .5)); i ? x.lineTo(c + q[0], c + q[1]) : x.moveTo(c + q[0], c + q[1]); } x.stroke(); };
    const co = this.core, main = tc ? am[0] : p[0];
    const circ = (rad, al, lw, col) => { x.globalAlpha = se * al; x.strokeStyle = col; x.lineWidth = lw; x.beginPath(); x.arc(c, c, rad, 0, 6.283); x.stroke(); };
    const poly = (n, rad, a0, col, al, lw) => { x.globalAlpha = se * al; x.strokeStyle = col; x.lineWidth = lw; x.beginPath();
      for (let i = 0; i <= n; i++) { const a = a0 + i / n * 6.283; i ? x.lineTo(c + Math.cos(a) * rad, c + Math.sin(a) * rad) : x.moveTo(c + Math.cos(a) * rad, c + Math.sin(a) * rad); } x.stroke(); };
    const arcLit = rad => { if (!lit) return; x.strokeStyle = am[1]; x.lineWidth = w * 1.6; x.globalAlpha = se * .95; x.beginPath(); x.arc(c, c, rad, -1.57, -1.57 + lit / 12 * 6.283); x.stroke(); };
    if (co === "gyro") {  // gyroscope: rings turning on different axes, a lit arc while a task runs
      ring(cs * 1.7, cr, .5, main, w, .95); ring(cs * 2.15, -cr * .8 + 1.6, cr * .6, p[1], w * .8, .8);
      ring(cs * 1.2, cr * 1.6, -cr, p[3], R / 112 * L(2, 1), .8);
      if (lit) ring(cs * 1.4, 0, 1.2, am[1], w * 1.5, .95, -1.57, -1.57 + lit / 12 * 6.283);
    } else if (co === "octa") {  // octahedron, an inner one counter-turning
      wire(OV, OE, cs * 1.45, cr, .4, Math.sin(cr) * .3, main, w, .95, lit);
      if (d > .02) wire(OV, OE, cs * .7, -cr * 1.4, .3, .2, p[3], R / 112, .7 * d, null);
    } else if (co === "icosa") {
      wire(IV, IE, cs * 1.25, cr * .8, cr * .5 + .4, 0, main, w, .9, lit);
      if (d > .02) wire(OV, OE, cs * .55, -cr * 1.3, .3, .2, p[3], R / 112, .7 * d, null);
    } else if (co === "star") {  // two interlocked tetrahedra
      wire(SV, SE, cs * .95, cr, cr * .6 + .5, cr * .2, main, w, .95, lit);
      if (d > .02) cube(cs * .35, -cr * 1.5, -cr + .3, .4, p[3], R / 112, .7 * d, null);
    } else if (co === "reactor") {  // faces you, like an arc reactor: rings, ticks and a turning triangle
      x.lineWidth = w; x.strokeStyle = main;
      for (const [rad, al, dash, sp] of [[cs * .62, .95, 0, 0], [cs * 1.15, .85, 1, 1], [cs * 1.65, .55, 0, 0]]) {
        x.globalAlpha = se * al; x.setLineDash(dash ? [rad * .35, rad * .18] : []); x.lineDashOffset = -t * 30 * sp * m.sp * (R / 112); x.beginPath(); x.arc(c, c, rad, 0, 6.283); x.stroke(); }
      x.setLineDash([]); const tr = cs * 1.0, ta = -cr * .35 - 1.57; x.globalAlpha = se * .9; x.strokeStyle = p[3]; x.beginPath();
      for (let i = 0; i <= 3; i++) { const a = ta + i * 2.094; i ? x.lineTo(c + Math.cos(a) * tr, c + Math.sin(a) * tr) : x.moveTo(c + Math.cos(a) * tr, c + Math.sin(a) * tr); } x.stroke();
      if (lit) { x.strokeStyle = am[1]; x.lineWidth = w * 1.6; x.globalAlpha = se * .95; x.beginPath(); x.arc(c, c, cs * 1.95, -1.57, -1.57 + lit / 12 * 6.283); x.stroke(); }
    } else if (co === "holoJarvis") {  // JARVIS: a gold hologram of partial rings, spokes and circuit traces with data pulses
      const H = this._holo && this._holo.k === co ? this._holo : (this._holo = { k: co, ...this._holoBuild(co) }), gy = ay * .5, gx = ax * .8, lw = R / 230 * L(2.2, 1);
      const P = v => rot([v[0] * R, v[1] * R, v[2] * R], gy, gx), dep = z => clamp(z / R * .5 + .5);
      H.spokes.forEach(s => { const a = P(s.d.map(v => v * .14)), b = P(s.d.map(v => v * s.len * (.85 + e * .2)));
        x.globalAlpha = se * (.12 + .25 * dep(b[2])); x.strokeStyle = p[0]; x.lineWidth = lw; x.beginPath(); x.moveTo(c + a[0], c + a[1]); x.lineTo(c + b[0], c + b[1]); x.stroke(); });
      H.rings.forEach((g, k) => { const spin = t * g.sp * (1 + K * 2.5) * m.sp; x.strokeStyle = k < 2 ? p[1] : p[0]; x.lineWidth = lw * g.w * (k < 2 ? 1.4 : 1);
        for (const [a0, a1] of g.segs) { x.beginPath(); for (let u = 0; u <= 24; u++) { const a = a0 + (a1 - a0) * u / 24 + spin, q = rot(rot([Math.cos(a) * g.r * R, 0, Math.sin(a) * g.r * R], 0, g.t0, g.t1), gy, gx);
          if (!u) { x.globalAlpha = se * (.25 + .6 * dep(q[2])); x.moveTo(c + q[0], c + q[1]); } else x.lineTo(c + q[0], c + q[1]); } x.stroke(); } });
      const nT = Math.round(L(28, H.traces.length));
      for (let k = 0; k < nT; k++) { const tr = H.traces[k], pts = tr.pts.map(P), fl = .55 + .45 * Math.sin(t * 2.3 + tr.fl);
        x.globalAlpha = se * (.25 + .55 * dep(pts[0][2])) * fl * (1 + e * .6); x.strokeStyle = p[1]; x.lineWidth = lw; x.beginPath();
        pts.forEach((q, u) => u ? x.lineTo(c + q[0], c + q[1]) : x.moveTo(c + q[0], c + q[1])); x.stroke();
        x.fillStyle = p[3]; for (const q of [pts[0], pts[pts.length - 1]]) { const z = lw * 2.4; x.fillRect(c + q[0] - z / 2, c + q[1] - z / 2, z, z); }
        const f = (t * tr.sp * (1 + e * 2) + tr.ph) % 1, q = pts[Math.min(pts.length - 1, Math.floor(f * pts.length))], z = lw * (1.5 + e * 1.8);
        x.globalAlpha = se * .9 * dep(q[2]); x.beginPath(); x.arc(c + q[0], c + q[1], z, 0, 6.283); x.fill(); }
      circ(R * .99, .22, lw, p[0]); circ(R * .15, .95, lw * 2.2, p[3]); x.setLineDash([R * .03, R * .02]); x.lineDashOffset = -t * R * .05; circ(R * .22, .7, lw * 1.2, p[1]); x.setLineDash([]);
      circ(R * .3, .35, lw, p[0]); arcLit(R * .36);
    } else if (co === "holoJarvisFilm") {  // film JARVIS: nested see-through shells turning at their own speeds about the vertical axis, PCB traces, a stream off one side, no flicker
      const H = this._holo && this._holo.k === co ? this._holo : (this._holo = { k: co, ...this._holoBuild(co) }), lw = R / 230 * L(2.2, 1), tx = .28, dep = z => clamp(z / R * .5 + .5);
      const br = (.9 + .1 * Math.sin(t * 6.283 * .22)) * (1 + e * .25), sk = m.sp * (1 + K * 2.2);  // slow breathing (< 0.6 Hz), thinking spins faster
      const S2 = (lon, lat, r, a) => rot([Math.cos(lat) * Math.cos(lon) * r * R, Math.sin(lat) * r * R, Math.cos(lat) * Math.sin(lon) * r * R], a, tx);
      H.shells.forEach((sh, s) => { const a = t * sh.sp * sk, wt = [.55, .75, 1][s] * br;
        x.strokeStyle = s === 2 ? p[1] : p[0]; x.lineWidth = lw * (s === 2 ? 1.2 : 1);
        for (const g of sh.arcs) { const q0 = S2(g.a0, g.lat, sh.r, a); x.globalAlpha = se * wt * (.12 + .55 * dep(q0[2])); x.beginPath();
          for (let u = 0; u <= 16; u++) { const q = S2(g.a0 + (g.a1 - g.a0) * u / 16, g.lat, sh.r, a); u ? x.lineTo(c + q[0], c + q[1]) : x.moveTo(c + q[0], c + q[1]); } x.stroke(); }
        if (d > .3) for (const g of sh.mer) { const q0 = S2(g.lon, 0, sh.r, a); x.globalAlpha = se * wt * (.08 + .35 * dep(q0[2])); x.beginPath();
          for (let u = 0; u <= 16; u++) { const q = S2(g.lon, g.b0 + (g.b1 - g.b0) * u / 16, sh.r, a); u ? x.lineTo(c + q[0], c + q[1]) : x.moveTo(c + q[0], c + q[1]); } x.stroke(); }
        const nT = Math.round(L(sh.traces.length * .3, sh.traces.length)); x.lineWidth = lw * .9;
        for (let k = 0; k < nT; k++) { const tr = sh.traces[k], pts = tr.pts.map(([lo, la]) => S2(lo, la, sh.r * 1.005, a)), al = se * wt * (.1 + .75 * dep(pts[0][2]));
          x.globalAlpha = al; x.strokeStyle = p[1]; x.beginPath(); pts.forEach((q, u) => u ? x.lineTo(c + q[0], c + q[1]) : x.moveTo(c + q[0], c + q[1])); x.stroke();
          x.fillStyle = p[3]; const z = lw * 2; for (const q of [pts[0], pts[pts.length - 1]]) x.fillRect(c + q[0] - z / 2, c + q[1] - z / 2, z, z);
          if (d > .3) for (const [lo, la, cz] of tr.chips) { const q = S2(lo, la, sh.r, a), w2 = cz * R * .55 * (.4 + .6 * dep(q[2])); x.strokeStyle = p[3]; x.globalAlpha = al * .8; x.strokeRect(c + q[0] - w2, c + q[1] - w2 * .6, w2 * 2, w2 * 1.2); } } });
      // the stream: parallel arcs leaving the left side, data flowing outward along them
      const nS = Math.round(L(5, 11)); x.lineWidth = lw; x.setLineDash([R * .06, R * .03]); x.lineDashOffset = t * R * .08;
      for (let i = 0; i < nS; i++) { const yy = (i / (nS - 1) - .5) * .5 + .05, x0 = -Math.sqrt(1 - yy * yy) * R * .98; x.beginPath();
        for (let u = 0; u <= 20; u++) { const f = u / 20, X = x0 - f * R * (.45 + .1 * Math.sin(i * 1.7)), Y = yy * R * (1 + f * .25) - f * f * R * .06; u ? x.lineTo(c + X, c + Y) : x.moveTo(c + X, c + Y); }
        const g2 = x.createLinearGradient(c + x0, 0, c + x0 - R * .55, 0); g2.addColorStop(0, p[1]); g2.addColorStop(1, "transparent"); x.strokeStyle = g2; x.globalAlpha = se * .8 * br; x.stroke(); }
      x.setLineDash([]);
      // front spiral curl and a bright rim
      x.strokeStyle = p[3]; x.lineWidth = lw * 1.3; x.globalAlpha = se * .85 * br; x.beginPath();
      for (let u = 0; u <= 90; u++) { const f = u / 90, a = f * 12.566 + t * .3 * sk, r = R * (.05 + .3 * f); u ? x.lineTo(c + Math.cos(a) * r, c + Math.sin(a) * r * .9) : x.moveTo(c + Math.cos(a) * r, c + Math.sin(a) * r * .9); } x.stroke();
      circ(R * 1.0, .35 * br, lw * 3, p[1]); circ(R * 1.0, .6 * br, lw, p[3]); circ(R * .1, .9, lw * 2, p[3]); arcLit(R * .36);
    } else if (co === "holoUltronFilm") {  // film Ultron: a lumpy membrane that churns like smoke (no spin), a nucleus that throbs ~1 Hz, filaments that re-route
      const H = this._holo && this._holo.k === co ? this._holo : (this._holo = { k: co, ...this._holoBuild(co) }), hr = H.hr, lw = R / 240 * L(2.2, 1), dep = z => clamp(z / R * .5 + .5);
      const tc2 = t * m.sp * (1 + K * 1.5) * (1 + e * .6), hb = Math.sin(t * 6.283) ** 2, amp = .26 + e * .1;  // churn clock, heartbeat (1 Hz)
      const N = (v, tt) => .5 * Math.sin(2.1 * v[0] + 1.3 * tt + Math.sin(1.7 * v[1] - .9 * tt)) + .3 * Math.sin(2.9 * v[1] - 1.1 * tt + 1.3 * v[2]) + .2 * Math.sin(3.7 * v[2] + 2.3 * v[0] + .7 * tt) + .08 * Math.sin(7 * v[0] + 5 * v[1] + 2 * tt);
      const rad = v => .78 + amp * N(v, tc2 * .6) + .1 * Math.sin(3 * v[0] + 2 * v[1] + tc2 * .25) * Math.sin(2 * v[2] - v[1] - tc2 * .2) + .015 * hb, V3 = v => rot([v[0] * R, v[1] * R, v[2] * R], .25, .2);
      const nuc = [0, .2, .1];
      // membrane: many differently tilted loops on the displaced surface
      const nR = Math.round(L(9, H.rings.length));
      for (let k = 0; k < nR; k++) { const g = H.rings[k], pts = [];
        for (let u = 0; u <= 84; u++) { const a = u / 84 * 6.283, dv = rot([Math.cos(a), Math.sin(a), 0], g.a, g.b), r = rad(dv) * (k % 3 ? 1 : .86); pts.push(V3(dv.map(c2 => c2 * r))); }
        x.lineWidth = lw * (k % 4 ? .8 : 1.2); x.strokeStyle = k % 4 ? p[0] : p[1];
        for (let u = 0; u < 84; u += 7) { x.globalAlpha = se * g.sh * (.12 + .6 * dep(pts[u + 3][2])); x.beginPath(); x.moveTo(c + pts[u][0], c + pts[u][1]); for (let v = u + 1; v <= u + 7; v++) x.lineTo(c + pts[v][0], c + pts[v][1]); x.stroke(); } }
      // tendrils crawling out past the edge
      if (d > .3) H.tendrils.forEach(td => { x.beginPath(); for (let u = 0; u <= 14; u++) { const f = u / 14, a = td.a + .35 * Math.sin(f * 4 + tc2 * .8 + td.ph), dv = [Math.cos(a), Math.sin(a) * .9, .3 * Math.sin(f * 3 + td.ph)], r = rad(dv) + f * td.len, q = V3(dv.map(c2 => c2 * r)); u ? x.lineTo(c + q[0], c + q[1]) : x.moveTo(c + q[0], c + q[1]); }
        x.globalAlpha = se * .35; x.strokeStyle = p[1]; x.lineWidth = lw * .8; x.stroke(); });
      // long straight light needles
      if (d > .3) H.needles.forEach(nd => { const a = nd.a + Math.sin(tc2 * .2 + nd.ph) * .15, cx2 = Math.cos(a + 1.57) * nd.o * R * .5, cy2 = Math.sin(a + 1.57) * nd.o * R * .5, l = R * .85;
        x.globalAlpha = se * (.1 + .12 * Math.sin(tc2 * .5 + nd.ph)); x.strokeStyle = p[1]; x.lineWidth = lw * .6; x.beginPath(); x.moveTo(c + cx2 - Math.cos(a) * l, c + cy2 - Math.sin(a) * l); x.lineTo(c + cx2 + Math.cos(a) * l, c + cy2 + Math.sin(a) * l); x.stroke(); });
      // filaments from the nucleus to the membrane; each re-routes by blending between two random paths
      const nF = Math.round(L(18, H.fibers.length));
      for (let k = 0; k < nF; k++) { const f = H.fibers[k], ph = tc2 * .5 + f.ph, s0 = Math.floor(ph), bl = ph - s0, sm = bl * bl * (3 - 2 * bl), end = rad(f.d) * .97, path = [];
        for (let u = 0; u <= 8; u++) { const fr = u / 8, jt = u && u < 8 ? ((hr(s0 * 13 + k * 7 + u) - .5) * (1 - sm) + (hr((s0 + 1) * 13 + k * 7 + u) - .5) * sm) * .22 * (1 + K) : 0;
          path.push(V3([nuc[0] + (f.d[0] * end - nuc[0]) * fr + jt * f.d[1], nuc[1] + (f.d[1] * end - nuc[1]) * fr - jt * f.d[0], nuc[2] + (f.d[2] * end - nuc[2]) * fr + jt])); }
        const fl = .55 + .45 * Math.sin(t * 2.1 + f.ph * 3);
        x.globalAlpha = se * (.2 + .55 * fl) * (1 + e * .6) * (.4 + .6 * dep(path[8][2])); x.strokeStyle = k % 4 ? p[1] : p[3]; x.lineWidth = lw * (k % 4 ? .9 : 1.4);
        x.beginPath(); path.forEach((q, u) => u ? x.lineTo(c + q[0], c + q[1]) : x.moveTo(c + q[0], c + q[1])); x.stroke();
        if (d > .3) { const m0 = Math.floor(8 * f.br), b0 = path[m0], bd = [f.d[0] + f.bd * f.d[1], f.d[1] - f.bd * f.d[0], f.d[2]], bq = V3(bd.map(c2 => c2 * end * .8));
          x.globalAlpha *= .6; x.lineWidth = lw * .7; x.beginPath(); x.moveTo(c + b0[0], c + b0[1]); x.lineTo(c + (b0[0] + bq[0]) / 2 + (hr(s0 + k) - .5) * R * .05, c + (b0[1] + bq[1]) / 2); x.lineTo(c + bq[0], c + bq[1]); x.stroke(); } }
      // data glyphs drifting with the churn
      const nG = Math.round(L(40, H.glyphs.length)); x.fillStyle = p[1];
      for (let k = 0; k < nG; k++) { const gq = H.glyphs[k], v = [gq.v[0] + .08 * Math.sin(tc2 * .4 + gq.ph), gq.v[1] + .08 * Math.cos(tc2 * .33 + gq.ph), gq.v[2]], n = Math.hypot(...v) || 1, rr = Math.min(n, rad(v.map(u => u / n)) * .95), q = V3(v.map(u => u / n * rr));
        x.globalAlpha = se * (.15 + .5 * dep(q[2])); const z = lw * gq.w; x.fillRect(c + q[0] - z, c + q[1] - z * .4, z * 2, z * .8); }
      // nucleus: a soft heartbeat with a little sparkle
      const nq = V3(nuc), nr = R * (.055 + .02 * hb + e * .04);
      let g3 = x.createRadialGradient(c + nq[0], c + nq[1], 0, c + nq[0], c + nq[1], nr * 2.6); g3.addColorStop(0, "#FFFFFF"); g3.addColorStop(.25, p[3]); g3.addColorStop(.55, p[0] + "88"); g3.addColorStop(1, "transparent");
      x.globalAlpha = se * (.7 + .3 * hb); x.fillStyle = g3; x.beginPath(); x.arc(c + nq[0], c + nq[1], nr * 2.6, 0, 6.283); x.fill();
      if (d > .3) for (let k = 0; k < 10; k++) { const a = Math.random() * 6.283, r = Math.random() * nr * 1.6, z = lw * (1 + Math.random() * 2); x.globalAlpha = se * Math.random() * .8; x.fillStyle = "#FFFFFF"; x.fillRect(c + nq[0] + Math.cos(a) * r, c + nq[1] + Math.sin(a) * r, z, z); }
      arcLit(R * .3);
    } else if (co === "holoUltron") {  // Ultron: a crumpled crystalline mind, nerve fibres flickering out from a bright centre
      const H = this._holo && this._holo.k === co ? this._holo : (this._holo = { k: co, ...this._holoBuild(co) }), hr = H.hr, lw = R / 240 * L(2.2, 1), dep = z => clamp(z / R * .5 + .5);
      H.dust.forEach((p0, k) => { if (d < .5 && k % 3) return; const lon = p0.lon + t * p0.sp * m.sp, q = rot([Math.cos(p0.lat) * Math.cos(lon) * p0.r * R, Math.sin(p0.lat) * p0.r * R, Math.cos(p0.lat) * Math.sin(lon) * p0.r * R], ay * .3, ax);
        x.globalAlpha = se * (.15 + .5 * dep(q[2])) * (.5 + p0.z * .5); x.fillStyle = p0.z > .7 ? p[3] : p[1];
        if (p0.streak) { const w = rot([Math.cos(p0.lat) * Math.cos(lon - .07) * p0.r * R, Math.sin(p0.lat) * p0.r * R, Math.cos(p0.lat) * Math.sin(lon - .07) * p0.r * R], ay * .3, ax);
          x.strokeStyle = p0.z > .7 ? p[3] : p[1]; x.lineWidth = lw * .8; x.beginPath(); x.moveTo(c + q[0], c + q[1]); x.lineTo(c + w[0], c + w[1]); x.stroke(); }
        else if (p0.frag) { x.strokeStyle = p[1]; x.lineWidth = lw; x.beginPath(); x.moveTo(c + q[0], c + q[1]); x.lineTo(c + q[0] + R * .05, c + q[1] - R * .02); x.lineTo(c + q[0] + R * .02, c + q[1] + R * .04); x.closePath(); x.stroke(); }
        else { const z = lw * (1.2 + p0.z * 1.5); x.fillRect(c + q[0] - z / 2, c + q[1] - z / 2, z, z); } });
      [[.95, 1, p[1], .8], [.68, -1.4, p[0], .6], [1.12, .6, p[1], .3]].forEach(([sc, dir, col, al], sh) => {
        const pos = H.V.map((v, i) => { const n = Math.sin(i * 1.7 + t * .9 + sh) * Math.sin(i * .7 - t * 1.3), k2 = sc * (1 + .13 * n + e * .1 * Math.sin(i * 3 + t * 9)); return rot([v[0] * k2 * R, v[1] * k2 * R, v[2] * k2 * R], ay * dir * (1 + K * 2), ax + sh * .5); });
        x.strokeStyle = col; x.lineWidth = lw; H.nb.forEach(([i, j]) => { x.globalAlpha = se * al * (.18 + .7 * dep((pos[i][2] + pos[j][2]) / 2)); x.beginPath(); x.moveTo(c + pos[i][0], c + pos[i][1]); x.lineTo(c + pos[j][0], c + pos[j][1]); x.stroke(); });
        x.fillStyle = p[3]; pos.forEach(q => { const z = lw * 2.2; x.globalAlpha = se * al * dep(q[2]); x.fillRect(c + q[0] - z / 2, c + q[1] - z / 2, z, z); }); });
      const SH = [[.95, 1], [.68, -1.4], [1.12, .6]]; x.lineWidth = lw * .8;
      H.hair.forEach((h, k) => { if (d < .5 && k % 3) return; const [sc, dir] = SH[h.sh], kk = sc * R * (1 + .1 * Math.sin(k * 1.3 + t * .9) + e * .08 * Math.sin(k * 3 + t * 9)), fl = .5 + .5 * Math.sin(t * 2.3 + h.ph);
        const A2 = rot(h.v.map(u => u * kk), ay * dir * (1 + K * 2), ax + h.sh * .5), B2 = rot(h.v.map((u, i) => (u + h.tg[i] * h.len) * kk), ay * dir * (1 + K * 2), ax + h.sh * .5);
        x.globalAlpha = se * (.08 + .5 * fl) * (.25 + .75 * dep(A2[2])); x.strokeStyle = k % 5 ? p[1] : p[3]; x.beginPath(); x.moveTo(c + A2[0], c + A2[1]); x.lineTo(c + B2[0], c + B2[1]); x.stroke(); });
      H.fibers.forEach((f, k) => { const seed = Math.floor(t * 1.6 + f.ph), fl = clamp(Math.sin((t * 1.6 + f.ph) * 3.14)), segs = 7; x.beginPath();
        for (let u = 0; u <= segs; u++) { const fr = u / segs, j = u && u < segs ? (hr(seed * 13 + k * 7 + u) - .5) * .16 * (1 + K) : 0, v = f.d.map((c2, n) => c2 * fr * f.len + (n === 1 ? j : j * (n ? -1 : 1)) * fr);
          const q = rot([v[0] * R, v[1] * R, v[2] * R], ay * .7, ax); u ? x.lineTo(c + q[0], c + q[1]) : x.moveTo(c + q[0], c + q[1]); }
        x.globalAlpha = se * (.2 + .7 * fl) * (1 + e * .5); x.strokeStyle = k % 3 ? p[1] : p[3]; x.lineWidth = lw * (k % 3 ? 1 : 1.5); x.stroke(); });
      x.strokeStyle = p[3]; x.lineWidth = lw * 1.5; x.globalAlpha = se * .9; const fs = R * (.16 + e * .08);
      x.beginPath(); x.moveTo(c - fs, c); x.lineTo(c + fs, c); x.moveTo(c, c - fs); x.lineTo(c, c + fs); x.stroke(); arcLit(R * .3);
    } else if (co === "holoFriday") {  // FRIDAY: a waveform globe: every latitude line is a sound wave, with ribbons of light wrapped round
      const lw = R / 240 * L(2.2, 1), dep = z => clamp(z / R * .5 + .5), nL = Math.round(L(7, 15)), amp = .035 + e * .11 + K * .02;
      for (let k = 0; k < nL; k++) { const lat = -1.25 + 2.5 * (k + .5) / nL, rl = Math.cos(lat), y0 = Math.sin(lat), pts = [];
        for (let u = 0; u <= 96; u++) { const a = u / 96 * 6.283, wv = Math.sin(a * 6 + t * 3.1 + k * .9) * .6 + Math.sin(a * 11 - t * 4.7 + k) * .4, rr = rl * (1 + amp * wv * (.6 + .4 * Math.sin(k + t)));
          pts.push(rot([Math.cos(a) * rr * R, y0 * R, Math.sin(a) * rr * R], ay * .7, ax)); }
        x.lineWidth = lw * (k % 4 ? 1 : 1.5); x.strokeStyle = k % 4 ? p[1] : p[3];
        for (let u = 0; u < 96; u += 6) { x.beginPath(); x.moveTo(c + pts[u][0], c + pts[u][1]); for (let v = u + 1; v <= u + 6; v++) x.lineTo(c + pts[v][0], c + pts[v][1]);
          x.globalAlpha = se * (.12 + .7 * dep(pts[u + 3][2])); x.stroke(); }
        if (k % 3 === 0) { const u = Math.floor(((t * .35 + k * .17) % 1) * 96), q = pts[u]; x.globalAlpha = se * dep(q[2]); x.fillStyle = p[3]; x.beginPath(); x.arc(c + q[0], c + q[1], lw * (2 + e * 2), 0, 6.283); x.fill(); } }
      for (let b = 0; b < 3; b++) for (let l = 0; l < 3; l++) { const tl = b * 1.05 + .4, sp = t * (.35 + b * .12) * (b % 2 ? -1 : 1), rr = 1.08 + b * .07 + l * .025; x.beginPath();
        for (let u = 0; u <= 80; u++) { const a = u / 80 * 6.283, q = rot(rot([Math.cos(a + sp) * rr * R, Math.sin(a * 3 + sp * 2 + b) * R * (.06 + l * .02), Math.sin(a + sp) * rr * R], 0, tl, b * .9), ay * .3, ax);
          if (!u) x.moveTo(c + q[0], c + q[1]); else x.lineTo(c + q[0], c + q[1]); }
        x.globalAlpha = se * (l === 1 ? .55 : .25); x.strokeStyle = b === 1 ? am[1] : p[l === 1 ? 3 : 1]; x.lineWidth = lw * (l === 1 ? 1.3 : .8); x.stroke(); }
      circ(R * .12, .9, lw * 2, p[3]); arcLit(R * .3);
    } else if (co === "mandala") {  // Mystic Arts: a spinning sling-ring mandala that faces you
      circ(cs * 2.1, .7, w * .8, main); circ(cs * 1.85, .5, w * .5, p[1]); circ(cs * .55, .9, w, p[3]);
      for (let i = 0; i < 36; i++) { const a = i / 36 * 6.283 + cr * .25, z = (i % 3 ? 1 : 2.2) * R / 112; x.globalAlpha = se * .85; x.fillStyle = p[1]; x.fillRect(c + Math.cos(a) * cs * 1.97 - z / 2, c + Math.sin(a) * cs * 1.97 - z / 2, z, z); }
      poly(4, cs * 1.6, cr * .4, main, .95, w); poly(4, cs * 1.6, cr * .4 + .785, main, .95, w); poly(3, cs * 1.05, -cr * .7, p[3], .8, w * .8); poly(3, cs * 1.05, -cr * .7 + 1.047, p[3], .8, w * .8);
      arcLit(cs * 2.3);
    } else if (co === "gem") {  // Mind Stone: a faceted gem, lit facets turning
      const GF = [[2, 0, 4], [2, 4, 1], [2, 1, 5], [2, 5, 0], [3, 4, 0], [3, 1, 4], [3, 5, 1], [3, 0, 5]], v = OV.map(q => rot([q[0] * cs * 1.3, q[1] * cs * 1.3, q[2] * cs * 1.3], cr * .6, .35, 0));
      GF.map(f => [f, (v[f[0]][2] + v[f[1]][2] + v[f[2]][2]) / 3]).sort((a, b) => a[1] - b[1]).forEach(([f, z]) => { const [A, B, C] = f.map(k => v[k]), nz = (B[0] - A[0]) * (C[1] - A[1]) - (B[1] - A[1]) * (C[0] - A[0]);
        x.beginPath(); x.moveTo(c + A[0], c + A[1]); x.lineTo(c + B[0], c + B[1]); x.lineTo(c + C[0], c + C[1]); x.closePath();
        x.globalAlpha = se * (.18 + .4 * clamp(z / cs * .5 + .5)); x.fillStyle = nz > 0 ? p[1] : p[0]; x.fill(); x.globalAlpha = se * .85; x.strokeStyle = p[3]; x.lineWidth = w * .7; x.stroke(); });
      arcLit(cs * 2);
    } else if (co === "hypercube") {  // Tesseract: a 4D cube turning through itself
      const a = cr * .7, b = cr * .45, v = [];
      for (let i = 0; i < 16; i++) { const X = i & 1 ? 1 : -1, Y = i & 2 ? 1 : -1, Z = i & 4 ? 1 : -1, W = i & 8 ? 1 : -1;
        const x1 = X * Math.cos(a) - W * Math.sin(a), w1 = X * Math.sin(a) + W * Math.cos(a), y1 = Y * Math.cos(b) - w1 * Math.sin(b), w2 = Y * Math.sin(b) + w1 * Math.cos(b), k = 2.7 / (2.4 - w2) * cs;
        v.push(rot([x1 * k, y1 * k, Z * k], cr * .3, .5, 0)); }
      for (let i = 0; i < 16; i++) for (let bit = 1; bit < 16; bit <<= 1) { const j = i ^ bit; if (j < i) continue; const inner = (i & 8) && (j & 8);
        x.strokeStyle = bit === 8 ? p[1] : inner ? p[3] : main; x.lineWidth = w * (bit === 8 ? .6 : .9); x.globalAlpha = se * (bit === 8 ? .5 : .9);
        x.beginPath(); x.moveTo(c + v[i][0], c + v[i][1]); x.lineTo(c + v[j][0], c + v[j][1]); x.stroke(); }
      arcLit(cs * 2.2);
    } else if (co === "arc") {  // Arc reactor: ten coils around a bright ring; coils light up as a task progresses
      circ(cs * 2.05, .8, w, p[1]); circ(cs * 1.25, .9, w * .8, main); circ(cs * .62, .95, w, p[3]);
      for (let i = 0; i < 10; i++) { const a0 = i / 10 * 6.283 + .1 + cr * .05, a1 = a0 + .628 - .2, on = lit != null && i < lit * 10 / 12;
        x.beginPath(); x.arc(c, c, cs * 1.9, a0, a1); x.arc(c, c, cs * 1.38, a1, a0, true); x.closePath();
        x.globalAlpha = se * (on ? .9 : .3 + .12 * Math.sin(t * 3 + i)); x.fillStyle = on ? am[1] : p[1]; x.fill(); x.globalAlpha = se * .8; x.strokeStyle = p[3]; x.lineWidth = w * .5; x.stroke(); }
    } else if (co === "kinetic") {  // Vibranium: shockwave rings leaving a hexagonal core
      for (let k = 0; k < 3; k++) { const ph = (t * .6 + k / 3) % 1; ring(cs * (.7 + ph * 2.1), .3, 1.25, k ? p[1] : main, w * (1 - ph * .6), (1 - ph) * .9); }
      poly(6, cs * 1.35, cr * .25, main, .95, w); poly(6, cs * .8, -cr * .4, p[3], .85, w * .8); poly(6, cs * 1.75, -cr * .12, p[1], .5, w * .5);
      arcLit(cs * 2.2);
    } else if (co === "eye") {  // Time Stone: the Eye of Agamotto, its rings turning like a clock
      const ew = cs * 2.1, eh = cs * .95; x.globalAlpha = se * .9; x.strokeStyle = main; x.lineWidth = w;
      x.beginPath(); x.moveTo(c - ew, c); x.quadraticCurveTo(c, c - eh * 2, c + ew, c); x.quadraticCurveTo(c, c + eh * 2, c - ew, c); x.stroke();
      for (let k = 0; k < 3; k++) { const rad = cs * (.42 + .26 * k), dir = k % 2 ? -1 : 1; x.strokeStyle = k === 1 ? p[3] : p[1]; x.lineWidth = w * (k === 1 ? 1 : .7); x.globalAlpha = se * .9;
        for (let g = 0; g < 4 + k; g++) { const a0 = g / (4 + k) * 6.283 + cr * dir * (1 + k * .4); x.beginPath(); x.arc(c, c, rad, a0, a0 + 6.283 / (4 + k) * .72); x.stroke(); } }
      arcLit(cs * 2.3);
    } else {
      cube(cs, cr, cr * .7 + .6, cr * .3, main, w, .95, lit);
      if (d > .02) cube(cs * .5, -cr * 1.4, -cr + .3, .4, p[3], R / 112, .7 * d, null);
    }
    pts.filter(q => q[2] >= 0).forEach(dot);
    this.sparks.forEach(s => { s.d += s.v * k; const r = rot([s.q[0] * R * s.d, s.q[1] * R * s.d, s.q[2] * R * s.d], s.ay, s.ax); if (r[2] < -R * .3) return;
      x.globalAlpha = s.life * .9 * clamp((d - .3) / .4); x.fillStyle = s.life > .6 ? p[3] : p[1]; const z = (1 + s.life * 1.6) * R / 112; x.fillRect(c + r[0] - z / 2, c + r[1] - z / 2, z, z); });
    if (!gl && Ts > .02 && d > .02) this.streams.forEach(s => { s.r += .006 * s.s * k; if (s.r > 1) { s.r = 0; s.a = Math.random() * 6.283; } const rr = R * .25 + s.r * R * 1.3, a = s.a + s.r * 2.2;
      x.globalAlpha = Ts * d * (1 - s.r) * .9; x.fillStyle = am[1]; const z = 2 * R / 112; x.fillRect(c + Math.cos(a) * rr - z / 2, c + Math.sin(a) * rr * .9 - z / 2, z, z); });
    if (this.units.length) { const sr = R * L(1 / 11, 4 / 112);  // one satellite per unit
      for (const s of us.values()) { if (s.gone || s.vis < .02) continue;
        const sc = t - s.ts, st = s.st; s.spd += ((st === "running" ? 1 : st === "needs" ? .06 : st === "failed" ? .3 : 1) - s.spd) * Math.min(1, .08 * k); s.a += k / 60 * s.sp * s.spd * m.sp;
        let rad = R * 1.38, al = s.vis * clamp((t - s.t0) / .4), ang = s.a, col = am[0], tr = 1;
        if (st === "done") { const f = clamp((sc - .25) / .8); rad *= (1 - f) * (1 - f); ang += f * f * 7; al *= 1 - f * .4; col = am[1]; }
        else if (st === "failed") { const f = clamp(sc); al *= 1 - f; rad *= 1 + f * .25; col = "#8C8C92"; tr = 0; }
        else if (st === "needs") { col = "#CFE6FF"; tr = 0; }
        if (al < .01) continue;
        if (st === "needs") { const hl = clamp(sc / .4) * al; x.fillStyle = "#CFE6FF"; const q = rot([Math.cos(ang) * rad, 0, Math.sin(ang) * rad], 0, s.tilt, s.tz); x.globalAlpha = hl * (.12 + .15 * pulse); x.beginPath(); x.arc(c + q[0], c + q[1], sr * 3, 0, 6.283); x.fill(); }
        if (gl) { if (st === "running") col = p[1]; else if (st === "done") col = p[3]; this._unitGlyph(x, c, R, L, t, s, ang, rad, col, al, sr, p); continue; }
        x.fillStyle = col;
        for (let u = tr ? 3 : 0; u >= 0; u--) { const q = rot([Math.cos(ang - u * .13) * rad, 0, Math.sin(ang - u * .13) * rad], 0, s.tilt, s.tz);  // u>0: trail
          x.globalAlpha = al * (q[2] > 0 ? 1 : .45) * (u ? .45 * (1 - u / 4) : 1); x.beginPath(); x.arc(c + q[0], c + q[1], sr * (1 - u * .18), 0, 6.283); x.fill(); } } }
    else if (T > .02) this.sats.forEach((s, i) => { const vis = i ? d : 1; if (vis < .02) return; const a = t * s.sp * m.sp + s.ph, q = rot([Math.cos(a) * R * 1.38, 0, Math.sin(a) * R * 1.38], 0, s.tilt);
      if (gl) return this._unitGlyph(x, c, R, L, t, { ph: s.ph, tilt: s.tilt, tz: 0 }, a, R * 1.38, i ? p[1] : p[3], T * vis, R * L(1 / 11, 4 / 112) * .7, p);
      x.globalAlpha = T * vis * (q[2] > 0 ? 1 : .45); x.fillStyle = am[i ? 0 : 1]; x.beginPath(); x.arc(c + q[0], c + q[1], R * L(1 / 11, 4 / 112), 0, 6.283); x.fill(); });
    if (A > .02) { const N = 7; x.strokeStyle = "#CFE6FF"; x.fillStyle = "#EAF4FF"; x.lineWidth = R * L(1 / 45, 1.2 / 112);
      for (let i = 0; i < N; i++) { const vis = i % 3 === 0 ? 1 : d; if (vis < .02) continue; const fx = (i - 3) / 3 * .8, sx = c + fx * R * breathe, sy = c - Math.sqrt(1 - fx * fx) * R * breathe;
        x.globalAlpha = A * vis * (.25 + .5 * pulse); x.beginPath(); x.moveTo(sx, 0); x.lineTo(sx, sy); x.stroke();
        x.globalAlpha = A * vis * (.6 + .4 * pulse); x.beginPath(); x.arc(sx, sy, R * L(1 / 16, 2.2 / 112), 0, 6.283); x.fill(); } }
    x.globalAlpha = 1; x.globalCompositeOperation = "source-over";
    // compose: halo, glass rim, the drawing, two bloom passes, highlight (as Orb.compose)
    const r = R * breathe, c0 = rgb(tc ? this.AMB[0] : this.PAL[0]), col0 = c0.map((v, i) => v + ([190, 220, 255][i] - v) * A * .6), gy = (col0[0] * .3 + col0[1] * .59 + col0[2] * .11) * .85,
      col = col0.map(v => Math.round(v + (gy - v) * ct)), rgba = a => `rgba(${col[0]},${col[1]},${col[2]},${a})`;
    ctx.save(); ctx.globalCompositeOperation = "lighter";
    g = ctx.createRadialGradient(cx, cy, r * .6, cx, cy, r * 1.75); g.addColorStop(0, rgba((.16 + e * .18) * dim)); g.addColorStop(.5, rgba((.08 + e * .1) * dim)); g.addColorStop(1, rgba(0)); ctx.fillStyle = g; ctx.fillRect(cx - r * 2, cy - r * 2, r * 4, r * 4);
    if (!holo) { g = ctx.createRadialGradient(cx - r * .25, cy - r * .3, r * .05, cx, cy, r * 1.02); g.addColorStop(0, rgba(.10)); g.addColorStop(.7, rgba(.05)); g.addColorStop(.93, rgba(L(.4, .28) + e * .2)); g.addColorStop(1, rgba(0));
    ctx.fillStyle = g; ctx.beginPath(); ctx.arc(cx, cy, r * 1.02, 0, 6.283); ctx.fill(); }
    ctx.drawImage(this.off, cx - c, cy - c);
    const lx = this.lx, Lw = this.lo.width;
    for (const [blur, al] of [[3, .45 + e * .35], [9, .35 + e * .3]]) { lx.clearRect(0, 0, Lw, Lw); lx.filter = `blur(${Math.max(1, blur * Lw / 225)}px)`; lx.drawImage(this.off, 0, 0, Lw, Lw); lx.filter = "none";
      ctx.globalAlpha = al * L(1.15, 1) * dim; ctx.drawImage(this.lo, cx - c, cy - c, S, S); }
    ctx.globalAlpha = 1; if (!holo) { g = ctx.createRadialGradient(cx - r * .38, cy - r * .45, 0, cx - r * .38, cy - r * .45, r * .45); g.addColorStop(0, "rgba(255,255,255,.22)"); g.addColorStop(1, "rgba(255,255,255,0)");
    ctx.fillStyle = g; ctx.beginPath(); ctx.ellipse(cx - r * .38, cy - r * .45, r * .42, r * .3, -.6, 0, 6.283); ctx.fill(); }
    if (mu > .02) { ctx.globalAlpha = mu * .3; ctx.strokeStyle = "#A0A0A4"; ctx.lineWidth = Math.max(1, R / L(30, 60)); ctx.beginPath(); ctx.arc(cx, cy, r * 1.08, 0, 6.283); ctx.stroke(); }  // muted: faint ring
    ctx.restore(); }
}
