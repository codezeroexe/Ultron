// Ultron orb: point sphere, cube core, sparks, task mode, bloom, at a detail level (0 mini .. 1 full). 2D canvas.
// ---------- orb renderer (concept 5: point sphere, cube core, sparks, task mode) ----------
const PAL=["#E24B4A","#F09595","#A32D2D","#FCEBEB"],AMB=["#EF9F27","#FAC775","#FAEEDA"];
const MOOD={calm:{sp:1,rip:1,spark:1},cold:{sp:.45,rip:.55,spark:.4},amused:{sp:1.6,rip:1.5,spark:1.8}};
function fib(n){const a=[],g=Math.PI*(3-Math.sqrt(5));for(let i=0;i<n;i++){const y=1-2*(i+.5)/n,r=Math.sqrt(1-y*y);a.push([Math.cos(i*g)*r,y,Math.sin(i*g)*r])}return a}
const OUT=fib(1500),INN=fib(420);
const V=[[-1,-1,-1],[1,-1,-1],[1,1,-1],[-1,1,-1],[-1,-1,1],[1,-1,1],[1,1,1],[-1,1,1]],E=[[0,1],[1,2],[2,3],[3,0],[4,5],[5,6],[6,7],[7,4],[0,4],[1,5],[2,6],[3,7]];
function rot(p,ay,ax,az=0){let[a,b,c]=p;let c1=Math.cos(ay),s1=Math.sin(ay);[a,c]=[a*c1+c*s1,-a*s1+c*c1];let c2=Math.cos(ax),s2=Math.sin(ax);[b,c]=[b*c2-c*s2,b*s2+c*c2];let c3=Math.cos(az),s3=Math.sin(az);[a,b]=[a*c3-b*s3,a*s3+b*c3];return[a,b,c]}
// Points in an order where any first N are spread evenly over the sphere (bit-reversed index),
// so a lower detail level is a subset of the full orb's points.
const RANK = (() => { const n = OUT.length, r = [];
  for (let i = 0; i < n; i++) { let v = 0, x = i; for (let b = 0; b < 11; b++) { v = (v << 1) | (x & 1); x >>= 1; } r.push([v, i]); }
  r.sort((a, b) => a[0] - b[0]); const rank = new Array(n); r.forEach(([, i], k) => rank[i] = k); return rank; })();
const clamp = v => Math.max(0, Math.min(1, v));

/** Orb with a detail level d: 0 = mini (the 120 pt corner bubble), 1 = full detail.
 *  draw(t) paints its own canvas at this.detail; render() paints anywhere (the app's morph uses it). */
class Orb {
  constructor(cv, scale) { this.cv = cv; this.S = scale; this.detail = 1; this.ext = null; this.state = "idle"; this.mood = "calm"; this.approval = false; this.env = 0; this.envS = 0; this.envT = 0; this.energy = .1;
    this.task = 0; this.think = 0; this.appr = 0; this.prog = 0; this.sparks = [];
    this.off = document.createElement("canvas"); this.x = this.off.getContext("2d");
    this.lo = document.createElement("canvas"); this.lx = this.lo.getContext("2d");
    this.sats = [0, 1, 2].map(i => ({ tilt: [.9, -.6, .2][i], ph: i * 2.09, sp: [1.1, .8, 1.4][i] }));
    this.streams = Array.from({ length: 50 }, () => ({ a: Math.random() * 6.283, r: Math.random(), s: .4 + Math.random() * .8 })); }
  step(t) { const k = Math.min(4, this.lt == null ? 1 : (t - this.lt) * 60); this.lt = t; const isT = this.state === "task";
    const ease = (v, to, r) => v + (to - v) * Math.min(1, r * k);
    this.energy = ease(this.energy, { speak: 1, listen: .45, think: .55, task: .6 }[this.state] ?? .12, .04);
    this.think = ease(this.think, this.state === "think" ? 1 : 0, .08); this.appr = ease(this.appr, this.approval ? 1 : 0, .06); this.task = ease(this.task, isT ? 1 : 0, .05);
    if (this.ext != null) { const g = this.state === "speak" ? Math.min(1, this.ext * 1.6) : this.state === "listen" ? Math.min(.4, this.ext) : 0;
      this.env += (g - this.env) * Math.min(1, (g > this.env ? .45 : .18) * k); }
    else if ((this.envT -= k / 60) <= 0) { this.envT = .07 + Math.random() * .16; this.env = this.state === "speak" ? .25 + Math.random() * .75 : this.state === "listen" ? .08 + Math.random() * .2 : isT ? .15 : .03; }
    this.envS = ease(this.envS, this.env, .3); this.k = k; }
  resize() {}  // kept for the page: render() sizes its own buffers
  draw(t) { this.step(t); const c = this.cv, x = c.getContext("2d"); x.clearRect(0, 0, c.width, c.height); this.render(x, t, c.width / 2, c.height / 2, c.width * this.S, this.detail); }
  /** Draw centred at (cx, cy) with sphere radius R onto ctx. */
  render(ctx, t, cx, cy, R, d) {
    const L = (a, b) => a + (b - a) * d, k = this.k || 1, m = MOOD[this.mood], isT = this.state === "task", p = PAL;
    const S = Math.ceil(R * 4.4); if (this.off.width !== S) { this.off.width = this.off.height = S; this.lo.width = this.lo.height = Math.max(8, Math.round(S / 4)); }
    const x = this.x, c = S / 2, K = this.think, T = this.task, A = this.appr;
    const e = L(this.envS, this.env) * this.energy;  // the mini uses the smoothed voice level: big shapes look jumpy otherwise
    x.clearRect(0, 0, S, S); x.globalCompositeOperation = "lighter";
    let g = x.createRadialGradient(c, c, R * .2, c, c, R * 1.9); g.addColorStop(0, (isT ? AMB[0] : p[0]) + "38"); g.addColorStop(1, "transparent"); x.fillStyle = g; x.fillRect(0, 0, S, S);
    const sp = m.sp * (.4 + this.energy) * (1 + K * 1.4), ay = t * .3 * sp, ax = .35 + Math.sin(t * .3) * .12, scanY = Math.sin(t * 1.6) * 1.1;
    const breathe = (1 + Math.sin(t * 1.2) * L(.02, .015) + e * L(.09, .07)) * (1 - K * (.05 + Math.sin(t * 5) * .015));
    const n = L(260, OUT.length), unit = R * L(1 / 30, 1 / 112), round = unit > 1.6, pts = [];
    if (d > .02) for (const q of INN) { const r = rot([q[0] * R * .62, q[1] * R * .62, q[2] * R * .62], -ay * 1.6, ax + .4); pts.push([r[0], r[1], r[2], 0, 1, 0, d]); }
    OUT.forEach((q, i) => { const a = clamp((n - RANK[i]) / 90 + 1); if (!a) return;
      const n1 = Math.sin(q[0] * 2 + t * 2.2 * m.rip) * Math.sin(q[1] * 2.5 - t * 1.8 * m.rip);
      const n2 = Math.sin(q[0] * 4 + t * 3 * m.rip) * Math.sin(q[1] * 5 - t * 2.4 * m.rip) * Math.sin(q[2] * 3 + t * 1.7);
      const nz = n1 + (n2 - n1) * d, rr = R * breathe * (1 + nz * L(.2, .24) * e * m.rip), r = rot([q[0] * rr, q[1] * rr, q[2] * rr], ay, ax);
      pts.push([r[0], r[1], r[2], nz, 0, Math.exp(-((q[1] - scanY) ** 2) / L(.02, .004)) * T, a]); });
    if (this.state === "speak" && d > .3 && Math.random() < e * .9 * m.spark * k) for (let j = 0; j < 1 + Math.floor(e * 4 * m.spark); j++)
      this.sparks.push({ q: OUT[Math.floor(Math.random() * OUT.length)], ay, ax, d: 1.02, v: .006 + Math.random() * .012 * e, life: 1 });
    this.sparks = this.sparks.filter(s => (s.life -= .018 * k) > 0); pts.sort((a, b) => a[2] - b[2]);
    const dot = q => { const dep = (q[2] / R + 1) / 2;
      if (q[4]) { x.globalAlpha = (.12 + dep * .4) * q[6]; x.fillStyle = p[1]; const s = 1.4 * R / 112; x.fillRect(c + q[0] - s / 2, c + q[1] - s / 2, s, s); return; }
      const hot = q[3] * e > .22, band = q[5] > .3; x.globalAlpha = (band ? .95 : .1 + dep * .7) * q[6];
      x.fillStyle = band ? AMB[1] : hot ? p[3] : dep > .6 ? p[1] : p[0]; const s = (band ? 2.6 : hot ? 2.4 : .8 + dep * 1.5) * unit;
      if (round) { x.beginPath(); x.arc(c + q[0], c + q[1], s / 2, 0, 6.283); x.fill(); } else x.fillRect(c + q[0] - s / 2, c + q[1] - s / 2, s, s); };
    pts.filter(q => q[2] < 0).forEach(dot);
    const cs = R * L(.27, .24) * (1 + e * .35 + T * .1), cr = t * (.6 + T * 1.2 + K * 2.4) * m.sp;
    g = x.createRadialGradient(c, c, 0, c, c, cs * 2.6); g.addColorStop(0, K > .3 ? "#FFFFFF" : p[3] + "cc"); g.addColorStop(.35, (isT ? AMB[0] : p[0]) + "88"); g.addColorStop(1, "transparent");
    x.globalAlpha = 1; x.fillStyle = g; x.beginPath(); x.arc(c, c, cs * 2.6, 0, 6.283); x.fill();
    const cube = (size, a1, a2, a3, col, w, al, lit) => { const v = V.map(q => rot([q[0] * size, q[1] * size, q[2] * size], a1, a2, a3));
      E.forEach(([i, j], n) => { const on = lit != null && n < lit; x.strokeStyle = on ? AMB[1] : col; x.lineWidth = on ? w * 1.5 : w;
        x.globalAlpha = (on ? .95 : al * (.55 + .45 * ((v[i][2] + v[j][2]) / (4 * size) + .5))); x.beginPath(); x.moveTo(c + v[i][0], c + v[i][1]); x.lineTo(c + v[j][0], c + v[j][1]); x.stroke(); }); };
    const lit = isT ? Math.min(12, Math.floor(this.prog * 12)) : null, w = R * L(1 / 38, 1.6 / 112);
    cube(cs, cr, cr * .7 + .6, cr * .3, isT ? AMB[0] : p[0], w, .95, lit);
    if (d > .02) cube(cs * .5, -cr * 1.4, -cr + .3, .4, p[3], R / 112, .7 * d, null);
    pts.filter(q => q[2] >= 0).forEach(dot);
    this.sparks.forEach(s => { s.d += s.v * k; const r = rot([s.q[0] * R * s.d, s.q[1] * R * s.d, s.q[2] * R * s.d], s.ay, s.ax); if (r[2] < -R * .3) return;
      x.globalAlpha = s.life * .9 * clamp((d - .3) / .4); x.fillStyle = s.life > .6 ? p[3] : p[1]; const z = (1 + s.life * 1.6) * R / 112; x.fillRect(c + r[0] - z / 2, c + r[1] - z / 2, z, z); });
    if (T > .02) {
      if (d > .02) this.streams.forEach(s => { s.r += .006 * s.s * k; if (s.r > 1) { s.r = 0; s.a = Math.random() * 6.283; } const rr = R * .25 + s.r * R * 1.3, a = s.a + s.r * 2.2;
        x.globalAlpha = T * d * (1 - s.r) * .9; x.fillStyle = AMB[1]; const z = 2 * R / 112; x.fillRect(c + Math.cos(a) * rr - z / 2, c + Math.sin(a) * rr * .9 - z / 2, z, z); });
      this.sats.forEach((s, i) => { const vis = i ? d : 1; if (vis < .02) return; const a = t * s.sp * m.sp + s.ph, q = rot([Math.cos(a) * R * 1.38, 0, Math.sin(a) * R * 1.38], 0, s.tilt);
        x.globalAlpha = T * vis * (q[2] > 0 ? 1 : .45); x.fillStyle = AMB[i ? 0 : 1]; x.beginPath(); x.arc(c + q[0], c + q[1], R * L(1 / 11, 4 / 112), 0, 6.283); x.fill(); }); }
    if (A > .02) { const pulse = .55 + .45 * Math.sin(t * 3), N = 7; x.strokeStyle = "#CFE6FF"; x.fillStyle = "#EAF4FF"; x.lineWidth = R * L(1 / 45, 1.2 / 112);
      for (let i = 0; i < N; i++) { const vis = i % 3 === 0 ? 1 : d; if (vis < .02) continue; const fx = (i - 3) / 3 * .8, sx = c + fx * R * breathe, sy = c - Math.sqrt(1 - fx * fx) * R * breathe;
        x.globalAlpha = A * vis * (.25 + .5 * pulse); x.beginPath(); x.moveTo(sx, 0); x.lineTo(sx, sy); x.stroke();
        x.globalAlpha = A * vis * (.6 + .4 * pulse); x.beginPath(); x.arc(sx, sy, R * L(1 / 16, 2.2 / 112), 0, 6.283); x.fill(); } }
    x.globalAlpha = 1; x.globalCompositeOperation = "source-over";
    // compose: halo, glass rim, the drawing, two bloom passes, highlight (as Orb.compose)
    const r = R * breathe, c0 = isT ? [239, 159, 39] : [226, 75, 74], col = c0.map((v, i) => Math.round(v + ([190, 220, 255][i] - v) * A * .6)), rgba = a => `rgba(${col[0]},${col[1]},${col[2]},${a})`;
    ctx.save(); ctx.globalCompositeOperation = "lighter";
    g = ctx.createRadialGradient(cx, cy, r * .6, cx, cy, r * 1.75); g.addColorStop(0, rgba(.16 + e * .18)); g.addColorStop(.5, rgba(.08 + e * .1)); g.addColorStop(1, rgba(0)); ctx.fillStyle = g; ctx.fillRect(cx - r * 2, cy - r * 2, r * 4, r * 4);
    g = ctx.createRadialGradient(cx - r * .25, cy - r * .3, r * .05, cx, cy, r * 1.02); g.addColorStop(0, rgba(.10)); g.addColorStop(.7, rgba(.05)); g.addColorStop(.93, rgba(L(.4, .28) + e * .2)); g.addColorStop(1, rgba(0));
    ctx.fillStyle = g; ctx.beginPath(); ctx.arc(cx, cy, r * 1.02, 0, 6.283); ctx.fill();
    ctx.drawImage(this.off, cx - c, cy - c);
    const lx = this.lx, Lw = this.lo.width;
    for (const [blur, al] of [[3, .45 + e * .35], [9, .35 + e * .3]]) { lx.clearRect(0, 0, Lw, Lw); lx.filter = `blur(${Math.max(1, blur * Lw / 225)}px)`; lx.drawImage(this.off, 0, 0, Lw, Lw); lx.filter = "none";
      ctx.globalAlpha = al * L(1.15, 1); ctx.drawImage(this.lo, cx - c, cy - c, S, S); }
    ctx.globalAlpha = 1; g = ctx.createRadialGradient(cx - r * .38, cy - r * .45, 0, cx - r * .38, cy - r * .45, r * .45); g.addColorStop(0, "rgba(255,255,255,.22)"); g.addColorStop(1, "rgba(255,255,255,0)");
    ctx.fillStyle = g; ctx.beginPath(); ctx.ellipse(cx - r * .38, cy - r * .45, r * .42, r * .3, -.6, 0, 6.283); ctx.fill(); ctx.restore(); }
}

