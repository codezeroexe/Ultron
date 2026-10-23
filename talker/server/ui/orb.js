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
const LOOKS={ultron:{shell:"sphere",core:"cube"},jarvis:{shell:"rings",core:"gyro"},friday:{shell:"flow",core:"octa"}};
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
  _shell(q, t, L) { const sh = this.shell; if (sh === "sphere") return [q[0], q[1], q[2], 1];
    const T2 = 6.283, lon = Math.atan2(q[2], q[0]), rxz = Math.sqrt(1 - q[1] * q[1]);
    const atLon = (a, y) => { const r = Math.sqrt(1 - y * y); return [Math.cos(a) * r, y, Math.sin(a) * r, 1]; };
    const lat = () => { const B = L(4, 7), ys = Math.max(-.97, Math.min(.97, Math.round(q[1] * B) / B)), k = Math.sqrt(1 - ys * ys) / Math.max(.05, rxz); return [q[0] * k, ys, q[2] * k, 1]; };
    if (sh === "flow") return [q[0], q[1], q[2], 1 + .17 * Math.sin(lon * 3 + t * 1.3) * Math.cos(q[1] * 2.2 - t * .9)];
    if (sh === "rings") return lat();
    if (sh === "grid") { const B = L(4, 7), M = Math.round(L(6, 12)), ys = Math.round(q[1] * B) / B, ls = Math.round(lon / (T2 / M)) * (T2 / M);
      return Math.abs(q[1] - ys) * B < Math.abs(lon - ls) / (T2 / M) * .9 ? lat() : atLon(ls, q[1]); }  // nearer line wins, in line spacings
    if (sh === "spiral") { const A = Math.round(L(4, 6)), tw = 5, ph = Math.round((lon + tw * q[1] + t * .4) / (T2 / A)) * (T2 / A); return atLon(ph - tw * q[1] - t * .4, q[1]); }
    if (sh === "saturn") { if (Math.abs(q[1]) < .38) { const rr = 1.08 + (q[1] + .38) / .76 * .42; return [Math.cos(lon + t * .15) * rr, 0, Math.sin(lon + t * .15) * rr, 1]; }
      return [q[0] * .62, q[1] * .62, q[2] * .62, 1]; }
    return [q[0], q[1], q[2], 1]; }
  resize() {}  // kept for the page: render() sizes its own buffers
  draw(t) { this.step(t); const c = this.cv, x = c.getContext("2d"); x.clearRect(0, 0, c.width, c.height); this.render(x, t, c.width / 2, c.height / 2, c.width * this.S, this.detail); }
  /** Draw centred at (cx, cy) with sphere radius R onto ctx. */
  render(ctx, t, cx, cy, R0, d) {
    // disconnected: freeze the clock, so the last pose stays; resume without a jump
    if (this.disconnected) { if (this.ft == null) this.ft = t; } else if (this.ft != null) { this.toff += t - this.ft; this.ft = null; }
    t = (this.ft ?? t) - this.toff;
    if (this.sumReq) { this.sumT = t; this.sumReq = false; }
    const sp0 = this.sumT == null ? 1 : clamp((t - this.sumT) / .55), se = 1 - (1 - sp0) ** 3;  // summon progress, eased
    const L = (a, b) => a + (b - a) * d, k = this.disconnected ? 0 : (this.k || 1), isT = this.state === "task", mu = this.mu, ct = Math.max(mu * .7, this.di);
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
    x.clearRect(0, 0, S, S); x.globalCompositeOperation = "lighter";
    let g = x.createRadialGradient(c, c, R * .2, c, c, R * 1.9); g.addColorStop(0, (isT ? am[0] : p[0]) + "38"); g.addColorStop(1, "transparent"); x.fillStyle = g; x.fillRect(0, 0, S, S);
    const sp = m.sp * (.4 + this.energy) * (1 + K * 1.4), ay = t * .3 * sp, ax = .35 + Math.sin(t * .3) * .12, scanY = Math.sin(t * 1.6) * 1.1;
    const breathe = (1 + Math.sin(t * 1.2) * L(.02, .015) + e * L(.09, .07)) * (1 - K * (.05 + Math.sin(t * 5) * .015));
    const n = L(260, OUT.length), unit = R * L(1 / 30, 1 / 112), round = unit > 1.6, pts = [];
    if (d > .02) for (const q of INN) { const r = rot([q[0] * R * .62, q[1] * R * .62, q[2] * R * .62], -ay * 1.6, ax + .4); pts.push([r[0], r[1], r[2], 0, 1, 0, d * se]); }
    OUT.forEach((q, i) => { const a = clamp((n - RANK[i]) / 90 + 1); if (!a) return;
      const n1 = Math.sin(q[0] * 2 + t * 2.2 * m.rip) * Math.sin(q[1] * 2.5 - t * 1.8 * m.rip);
      const n2 = Math.sin(q[0] * 4 + t * 3 * m.rip) * Math.sin(q[1] * 5 - t * 2.4 * m.rip) * Math.sin(q[2] * 3 + t * 1.7);
      const kd = pk[i], f = kd === 4 ? 1 + Math.min(1, pd[i]) * .5 : 1;  // failed points drift outward
      const [qx, qy, qz, fl] = kd ? [q[0], q[1], q[2], 1] : this._shell(q, t, L);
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
        x.fillStyle = kd === 1 ? (dep > .35 ? am[1] : am[0]) : kd === 2 ? (dep > .5 ? "#EAF4FF" : "#CFE6FF") : kd === 5 ? "#FFFFFF" : kd === 3 ? am[2] : "#8C8C92"; s = (1.9 + dep * 1.8) * unit * (kd === 5 ? 1.25 : 1); }
      else { const hot = q[3] * e > .22, band = q[5] > .3; x.globalAlpha = (band ? .95 : .1 + dep * .7) * q[6];
        x.fillStyle = band ? am[1] : hot ? p[3] : dep > .6 ? p[1] : p[0]; s = (band ? 2.6 : hot ? 2.4 : .8 + dep * 1.5) * unit; }
      if (round) { x.beginPath(); x.arc(c + q[0], c + q[1], s / 2, 0, 6.283); x.fill(); } else x.fillRect(c + q[0] - s / 2, c + q[1] - s / 2, s, s); };
    pts.filter(q => q[2] < 0).forEach(dot);
    const cs = R * L(.27, .24) * (1 + e * .35 + T * .1), cr = t * (.6 + T * 1.2 + K * 2.4) * m.sp;
    g = x.createRadialGradient(c, c, 0, c, c, cs * 2.6); g.addColorStop(0, K > .3 ? "#FFFFFF" : p[3] + "cc"); g.addColorStop(.35, (isT ? am[0] : p[0]) + "88"); g.addColorStop(1, "transparent");
    x.globalAlpha = se; x.fillStyle = g; x.beginPath(); x.arc(c, c, cs * 2.6, 0, 6.283); x.fill();
    const cube = (size, a1, a2, a3, col, w, al, lit) => { const v = V.map(q => rot([q[0] * size, q[1] * size, q[2] * size], a1, a2, a3));
      E.forEach(([i, j], n) => { const on = lit != null && n < lit; x.strokeStyle = on ? am[1] : col; x.lineWidth = on ? w * 1.5 : w;
        x.globalAlpha = se * (on ? .95 : al * (.55 + .45 * ((v[i][2] + v[j][2]) / (4 * size) + .5))); x.beginPath(); x.moveTo(c + v[i][0], c + v[i][1]); x.lineTo(c + v[j][0], c + v[j][1]); x.stroke(); }); };
    const lit = isT ? Math.min(12, Math.floor(this.prog * 12)) : null, w = R * L(1 / 38, 1.6 / 112);
    const wire = (VS, ES, size, a1, a2, a3, col, lw, al, lit) => { const v = VS.map(q => rot([q[0] * size, q[1] * size, q[2] * size], a1, a2, a3));
      ES.forEach(([i, j], n) => { const on = lit != null && n < lit; x.strokeStyle = on ? am[1] : col; x.lineWidth = on ? lw * 1.5 : lw;
        x.globalAlpha = se * (on ? .95 : al * (.55 + .45 * ((v[i][2] + v[j][2]) / (4 * size) + .5))); x.beginPath(); x.moveTo(c + v[i][0], c + v[i][1]); x.lineTo(c + v[j][0], c + v[j][1]); x.stroke(); }); };
    const ring = (size, a1, a2, col, lw, al, from = 0, to = 6.283) => { x.strokeStyle = col; x.lineWidth = lw; x.beginPath();
      for (let i = 0; i <= 48; i++) { const a = from + (to - from) * i / 48, q = rot([Math.cos(a) * size, Math.sin(a) * size, 0], a1, a2);
        x.globalAlpha = se * al * (.5 + .5 * clamp(q[2] / size * .5 + .5)); i ? x.lineTo(c + q[0], c + q[1]) : x.moveTo(c + q[0], c + q[1]); } x.stroke(); };
    const co = this.core, main = isT ? am[0] : p[0];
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
    } else {
      cube(cs, cr, cr * .7 + .6, cr * .3, main, w, .95, lit);
      if (d > .02) cube(cs * .5, -cr * 1.4, -cr + .3, .4, p[3], R / 112, .7 * d, null);
    }
    pts.filter(q => q[2] >= 0).forEach(dot);
    this.sparks.forEach(s => { s.d += s.v * k; const r = rot([s.q[0] * R * s.d, s.q[1] * R * s.d, s.q[2] * R * s.d], s.ay, s.ax); if (r[2] < -R * .3) return;
      x.globalAlpha = s.life * .9 * clamp((d - .3) / .4); x.fillStyle = s.life > .6 ? p[3] : p[1]; const z = (1 + s.life * 1.6) * R / 112; x.fillRect(c + r[0] - z / 2, c + r[1] - z / 2, z, z); });
    if (Ts > .02 && d > .02) this.streams.forEach(s => { s.r += .006 * s.s * k; if (s.r > 1) { s.r = 0; s.a = Math.random() * 6.283; } const rr = R * .25 + s.r * R * 1.3, a = s.a + s.r * 2.2;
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
        x.fillStyle = col;
        for (let u = tr ? 3 : 0; u >= 0; u--) { const q = rot([Math.cos(ang - u * .13) * rad, 0, Math.sin(ang - u * .13) * rad], 0, s.tilt, s.tz);  // u>0: trail
          x.globalAlpha = al * (q[2] > 0 ? 1 : .45) * (u ? .45 * (1 - u / 4) : 1); x.beginPath(); x.arc(c + q[0], c + q[1], sr * (1 - u * .18), 0, 6.283); x.fill(); } } }
    else if (T > .02) this.sats.forEach((s, i) => { const vis = i ? d : 1; if (vis < .02) return; const a = t * s.sp * m.sp + s.ph, q = rot([Math.cos(a) * R * 1.38, 0, Math.sin(a) * R * 1.38], 0, s.tilt);
      x.globalAlpha = T * vis * (q[2] > 0 ? 1 : .45); x.fillStyle = am[i ? 0 : 1]; x.beginPath(); x.arc(c + q[0], c + q[1], R * L(1 / 11, 4 / 112), 0, 6.283); x.fill(); });
    if (A > .02) { const N = 7; x.strokeStyle = "#CFE6FF"; x.fillStyle = "#EAF4FF"; x.lineWidth = R * L(1 / 45, 1.2 / 112);
      for (let i = 0; i < N; i++) { const vis = i % 3 === 0 ? 1 : d; if (vis < .02) continue; const fx = (i - 3) / 3 * .8, sx = c + fx * R * breathe, sy = c - Math.sqrt(1 - fx * fx) * R * breathe;
        x.globalAlpha = A * vis * (.25 + .5 * pulse); x.beginPath(); x.moveTo(sx, 0); x.lineTo(sx, sy); x.stroke();
        x.globalAlpha = A * vis * (.6 + .4 * pulse); x.beginPath(); x.arc(sx, sy, R * L(1 / 16, 2.2 / 112), 0, 6.283); x.fill(); } }
    x.globalAlpha = 1; x.globalCompositeOperation = "source-over";
    // compose: halo, glass rim, the drawing, two bloom passes, highlight (as Orb.compose)
    const r = R * breathe, c0 = rgb(isT ? this.AMB[0] : this.PAL[0]), col0 = c0.map((v, i) => v + ([190, 220, 255][i] - v) * A * .6), gy = (col0[0] * .3 + col0[1] * .59 + col0[2] * .11) * .85,
      col = col0.map(v => Math.round(v + (gy - v) * ct)), rgba = a => `rgba(${col[0]},${col[1]},${col[2]},${a})`;
    ctx.save(); ctx.globalCompositeOperation = "lighter";
    g = ctx.createRadialGradient(cx, cy, r * .6, cx, cy, r * 1.75); g.addColorStop(0, rgba((.16 + e * .18) * dim)); g.addColorStop(.5, rgba((.08 + e * .1) * dim)); g.addColorStop(1, rgba(0)); ctx.fillStyle = g; ctx.fillRect(cx - r * 2, cy - r * 2, r * 4, r * 4);
    g = ctx.createRadialGradient(cx - r * .25, cy - r * .3, r * .05, cx, cy, r * 1.02); g.addColorStop(0, rgba(.10)); g.addColorStop(.7, rgba(.05)); g.addColorStop(.93, rgba(L(.4, .28) + e * .2)); g.addColorStop(1, rgba(0));
    ctx.fillStyle = g; ctx.beginPath(); ctx.arc(cx, cy, r * 1.02, 0, 6.283); ctx.fill();
    ctx.drawImage(this.off, cx - c, cy - c);
    const lx = this.lx, Lw = this.lo.width;
    for (const [blur, al] of [[3, .45 + e * .35], [9, .35 + e * .3]]) { lx.clearRect(0, 0, Lw, Lw); lx.filter = `blur(${Math.max(1, blur * Lw / 225)}px)`; lx.drawImage(this.off, 0, 0, Lw, Lw); lx.filter = "none";
      ctx.globalAlpha = al * L(1.15, 1) * dim; ctx.drawImage(this.lo, cx - c, cy - c, S, S); }
    ctx.globalAlpha = 1; g = ctx.createRadialGradient(cx - r * .38, cy - r * .45, 0, cx - r * .38, cy - r * .45, r * .45); g.addColorStop(0, "rgba(255,255,255,.22)"); g.addColorStop(1, "rgba(255,255,255,0)");
    ctx.fillStyle = g; ctx.beginPath(); ctx.ellipse(cx - r * .38, cy - r * .45, r * .42, r * .3, -.6, 0, 6.283); ctx.fill();
    if (mu > .02) { ctx.globalAlpha = mu * .3; ctx.strokeStyle = "#A0A0A4"; ctx.lineWidth = Math.max(1, R / L(30, 60)); ctx.beginPath(); ctx.arc(cx, cy, r * 1.08, 0, 6.283); ctx.stroke(); }  // muted: faint ring
    ctx.restore(); }
}
