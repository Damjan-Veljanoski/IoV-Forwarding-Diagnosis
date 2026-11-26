"use strict";

/* A living road: a canvas scene driven by one window's measured values.
   Packets hop sender -> vehicle under inspection -> receiver; the share that is dropped follows the
   watchdog's measured loss, the hold time at the vehicle follows the forwarding delay, the queue stack
   follows the vehicle's claimed queue, weak or hidden links flicker or go grey, and watchdogs ping.
   It is a schematic: the data has no positions. */
class RoadScene {
  constructor(canvas) {
    this.c = canvas;
    this.ctx = canvas.getContext("2d");
    this.s = null;
    this.th = {};
    this.raf = null;
    this.reduced = matchMedia("(prefers-reduced-motion: reduce)").matches;
    this.packets = [];
    this.bits = [];
    this.rings = [];
    this.scroll = 0;
    this.clock = 0;
    this.palette();
    this.ro = new ResizeObserver(() => this.resize());
    this.ro.observe(canvas);
    this.resize();
  }

  palette() {
    const cs = getComputedStyle(document.documentElement);
    const g = (n, fb) => cs.getPropertyValue(n).trim() || fb;
    this.C = { paper: g("--paper", "#f3f4f1"), card: g("--card", "#ffffff"), ink: g("--ink", "#101828"), ink2: g("--ink-2", "#475467"), ink3: g("--ink-3", "#98a2b3"), rule: g("--rule", "#e4e7ec"),
      signal: g("--signal", "#2347d6"), inspect: g("--inspect", "#e9a23b"), honest: g("--honest", "#12805c"), unsure: g("--unsure", "#b25e09"), attack: g("--attack", "#c4320a"),
      roadFill: g("--road-fill", "#e7e9e4"), roadDash: g("--road-dash", "#ffffff") };
    if (this.s) this.draw();
  }

  resize() {
    const r = this.c.getBoundingClientRect();
    if (!r.width || !r.height) return;
    const dpr = Math.min(window.devicePixelRatio || 1, 2);
    this.W = r.width;
    this.H = r.height;
    this.c.width = Math.round(this.W * dpr);
    this.c.height = Math.round(this.H * dpr);
    this.ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    if (this.s) this.draw();
  }

  setWindow(s, thresholds) {
    this.s = s;
    this.th = thresholds || {};
    this.packets = [];
    this.bits = [];
    this.rings = [];
    this.dropAcc = 0.5;
    this.spawnAcc = 0.8;
    this.counts = { in: 0, out: 0, lost: 0 };
    if (!this.W) this.resize();
    if (this.reduced || !this.raf) this.draw();
  }

  start() {
    if (this.raf) return;
    if (this.reduced) { this.draw(); return; }
    let last = performance.now();
    const loop = (t) => {
      const dt = Math.min(0.05, (t - last) / 1000);
      last = t;
      this.update(dt);
      this.draw();
      this.raf = requestAnimationFrame(loop);
    };
    this.raf = requestAnimationFrame(loop);
  }

  stop() { if (this.raf) cancelAnimationFrame(this.raf); this.raf = null; }

  /* ---------------------------------------------------------------- geometry */
  geo() {
    const W = this.W, H = this.H;
    const carW = Math.max(46, Math.min(110, W * 0.08, H * 0.4));
    const carH = carW * 0.42;
    const fs = Math.max(11, Math.min(15, H / 16, W / 80));
    const base = H - carH * 0.2 - fs - 10;
    const top = base - carH * 1.6;
    return {
      W, H, carW, carH, base, top, fs,
      sx: W * 0.14, rx: W * 0.5, dx: W * 0.86,
      arcH: Math.max(18, Math.min(80, (top - 30) * 0.7)),
      wd: { x: Math.max(30, W * 0.05), y: Math.max(36, Math.min(70, H * 0.2)) },
      roadTop: top + carH * 0.55,
    };
  }

  weak(v) { return v != null && this.th.S4_obstructed_min_rssi_dbm_le != null && v <= this.th.S4_obstructed_min_rssi_dbm_le; }

  bez(p0, c, p1, t) {
    const u = 1 - t;
    return { x: u * u * p0.x + 2 * u * t * c.x + t * t * p1.x, y: u * u * p0.y + 2 * u * t * c.y + t * t * p1.y };
  }

  /* ---------------------------------------------------------------- simulation */
  update(dt) {
    const s = this.s;
    if (!s) return;
    const G = this.geo();
    this.clock += dt;
    const speed = s.speed_mean == null ? 8 : s.speed_mean;
    this.scroll += (10 + speed * 3) * dt;

    // spawn packets at the sender
    this.spawnAcc += dt * 1.8;
    while (this.spawnAcc >= 1) {
      this.spawnAcc -= 1;
      this.packets.push({ leg: 0, p: 0, hold: 0, wob: Math.random() * 6.28 });
    }
    const loss = s.shortfall;
    const holdT = s.delay_ms == null ? 0.12 : Math.max(0.06, Math.min(0.7, s.delay_ms / 300));
    for (const k of this.packets) {
      if (k.leg === 0) {
        k.p += dt / 1.9;
        if (k.p >= 1) { k.leg = 1; k.p = 0; k.hold = holdT; this.counts.in++; }
      } else if (k.leg === 1) {
        k.hold -= dt;
        if (k.hold <= 0) {
          let drop = false;
          if (loss != null) { this.dropAcc += loss; if (this.dropAcc >= 1) { this.dropAcc -= 1; drop = true; } }
          if (drop) {
            k.dead = true;
            this.counts.lost++;
            for (let i = 0; i < 7; i++) {
              const a = Math.PI * (0.15 + 0.7 * Math.random());
              this.bits.push({ x: G.rx, y: G.top - 8, vx: Math.cos(a) * (40 + 60 * Math.random()) * (Math.random() < 0.5 ? -1 : 1), vy: -Math.sin(a) * (60 + 60 * Math.random()), life: 0.9 });
            }
          } else { k.leg = 2; k.p = 0; }
        }
      } else if (k.leg === 2) {
        k.p += dt / 1.9;
        if (k.p >= 1) { k.dead = true; this.counts.out++; this.rings.push({ x: G.dx, y: G.top - 4, r: 4, life: 0.5, col: this.C.signal }); }
      }
    }
    this.packets = this.packets.filter((k) => !k.dead);
    for (const b of this.bits) { b.vy += 260 * dt; b.x += b.vx * dt; b.y += b.vy * dt; b.life -= dt; }
    this.bits = this.bits.filter((b) => b.life > 0);

    // watchdog pings
    this.pingAcc = (this.pingAcc || 0) + dt;
    if (this.pingAcc > 2.4) {
      this.pingAcc = 0;
      this.rings.push({ x: G.wd.x, y: G.wd.y, r: 6, life: 1.1, col: this.C.signal, big: true });
      const fresh = s.neighbors_fresh || 0;
      for (let i = 0; i < Math.min(fresh, 5); i++) {
        const p = this.nbPos(G, i);
        this.rings.push({ x: p.x, y: p.y, r: 4, life: 1.0, col: this.C.ink2, big: true, delay: 0.2 * (i + 1) });
      }
    }
    for (const r of this.rings) {
      if (r.delay > 0) { r.delay -= dt; continue; }
      r.r += (r.big ? 46 : 30) * dt;
      r.life -= dt;
    }
    this.rings = this.rings.filter((r) => r.life > 0);
  }

  nbPos(G, i) { return { x: G.W * (0.94 - i * 0.05), y: G.wd.y }; }

  /* ---------------------------------------------------------------- drawing */
  draw() {
    const ctx = this.ctx, s = this.s;
    if (!this.W || !s) return;
    const G = this.geo(), C = this.C;
    ctx.clearRect(0, 0, G.W, G.H);

    // schematic lane band (no ambient non-telemetry traffic)
    const rTop = G.roadTop, rBot = G.base + G.carH * 0.35;
    ctx.fillStyle = C.roadFill;
    this.round(0, rTop, G.W, rBot - rTop, 0); ctx.fill();
    const mid = rTop + (G.base - G.carH * 0.6 - rTop) * 0.55;
    ctx.strokeStyle = C.roadDash; ctx.lineWidth = 3; ctx.setLineDash([26, 22]);
    ctx.lineDashOffset = this.scroll;
    ctx.beginPath(); ctx.moveTo(0, mid); ctx.lineTo(G.W, mid); ctx.stroke();
    ctx.setLineDash([]);

    // links
    const p0 = { x: G.sx, y: G.top }, p1 = { x: G.rx, y: G.top }, p2 = { x: G.dx, y: G.top };
    const c01 = { x: (G.sx + G.rx) / 2, y: G.top - G.arcH }, c12 = { x: (G.rx + G.dx) / 2, y: G.top - G.arcH };
    this.link(p0, c01, p1, s.rssi_upstream);
    this.link(p1, c12, p2, s.rssi_downstream);

    // watchdogs
    const fresh = s.neighbors_fresh || 0, total = s.neighbors_total || 0;
    ctx.setLineDash([3, 5]); ctx.strokeStyle = C.signal; ctx.globalAlpha = 0.5; ctx.lineWidth = 1.5;
    ctx.beginPath(); ctx.moveTo(G.wd.x, G.wd.y); ctx.lineTo(G.rx, G.top - G.carH * 0.4); ctx.stroke();
    for (let i = 0; i < Math.min(total, 5); i++) {
      const p = this.nbPos(G, i);
      ctx.strokeStyle = i < fresh ? C.ink3 : C.rule;
      ctx.beginPath(); ctx.moveTo(p.x, p.y); ctx.lineTo(G.rx, G.top - G.carH * 0.4); ctx.stroke();
    }
    ctx.setLineDash([]); ctx.globalAlpha = 1;
    for (const r of this.rings) {
      if (r.delay > 0) continue;
      ctx.globalAlpha = Math.max(0, r.life) * 0.7;
      ctx.strokeStyle = r.col; ctx.lineWidth = 2;
      ctx.beginPath(); ctx.arc(r.x, r.y, r.r, 0, Math.PI * 2); ctx.stroke();
    }
    ctx.globalAlpha = 1;
    const compact = G.H < 130;
    this.tower(G.wd.x, compact ? 18 : G.wd.y, C.signal, true, compact ? null : "Watchdog", compact ? 0.65 : 1);
    for (let i = 0; i < Math.min(total, 5); i++) {
      const p = this.nbPos(G, i);
      this.tower(p.x, compact ? 18 : p.y, i < fresh ? C.ink2 : C.ink3, i < fresh, null, compact ? 0.55 : 0.7);
    }
    if (compact) {
      this.text(total ? `${fresh}/${total} recent watchdogs` : "no other watchdogs", G.W * 0.94 - Math.min(total, 5) * G.W * 0.05 - 10, 21, 11, total ? C.ink2 : C.unsure, "right", 600);
    } else {
      this.text(total ? `${total} other watchdog report${total === 1 ? "" : "s"} · ${fresh} recent` : "no other watchdog reports", G.W * 0.94 + 14, G.wd.y + 30, G.fs - 1, total ? C.ink2 : C.unsure, "right", 600);
    }

    // cars
    const bob = (ph) => (this.reduced ? 0 : Math.sin(this.clock * 3 + ph) * 1.6);
    this.car(G.sx, G.base + bob(0), G.carW, C.card, C.ink3, false);
    this.car(G.dx, G.base + bob(2), G.carW, C.card, C.ink3, false);
    // halo + relay
    ctx.fillStyle = "rgba(233,162,59,0.18)";
    ctx.beginPath(); ctx.ellipse(G.rx, G.base - G.carH * 0.55, G.carW * 0.8, G.carH * 1.25, 0, 0, Math.PI * 2); ctx.fill();
    this.car(G.rx, G.base + bob(1), G.carW, C.inspect, "#b9770e", true);

    // queue stack (right of relay) & speed readout (left of relay)
    this.queue(G);
    this.speedBadge(G, compact);

    // packets
    for (const k of this.packets) {
      let p;
      if (k.leg === 0) p = this.bez(p0, c01, p1, k.p);
      else if (k.leg === 1) p = { x: G.rx + Math.sin(k.wob + this.clock * 12) * 3, y: G.top - 10 };
      else p = this.bez(p1, c12, p2, k.p);
      if (k.leg !== 1 && ((k.leg === 0 && this.weak(s.rssi_upstream)) || (k.leg === 2 && this.weak(s.rssi_downstream)))) {
        p.y += Math.sin(this.clock * 18 + k.wob) * 3;
      }
      ctx.fillStyle = s.shortfall == null ? C.ink3 : C.signal;
      ctx.beginPath(); ctx.arc(p.x, p.y, 5, 0, Math.PI * 2); ctx.fill();
    }
    for (const b of this.bits) {
      ctx.globalAlpha = Math.max(0, b.life);
      ctx.fillStyle = C.attack;
      ctx.beginPath(); ctx.arc(b.x, b.y, 3, 0, Math.PI * 2); ctx.fill();
    }
    ctx.globalAlpha = 1;

    // labels
    const fs = G.fs, ly = G.base + G.carH * 0.2 + fs + 4;
    this.text("Sender", G.sx, ly, fs, C.ink2, "center", 600);
    this.text("Under inspection", G.rx, ly, fs + 1, C.ink, "center", 700);
    this.text("Receiver", G.dx, ly, fs, C.ink2, "center", 600);
    const io = s.received == null ? "Watchdog packet counts hidden"
      : compact
        ? `Watchdog: ${s.received} → ${s.forwarded}${s.shortfall == null ? "" : ` (${Math.round(100 * s.shortfall)}% lost)`}`
        : `Watchdog counted ${s.received} packets in, ${s.forwarded} out${s.shortfall == null ? "" : ` · ${Math.round(100 * s.shortfall)}% lost`}`;
    this.text(io, G.wd.x + (compact ? 16 : 22), compact ? 21 : G.wd.y + 5, compact ? 11 : fs, C.signal, "left", 700);
    const lab = (name, v) => (v == null ? `${name}: hidden` : `${name} ${Math.round(v)} dBm${this.weak(v) ? " · weak" : ""}`);
    const ay = G.top - G.arcH * 0.5 - (compact ? 2 : 6);
    this.text(lab("signal in", s.rssi_upstream), (G.sx + G.rx) / 2, ay, compact ? 10.5 : fs, s.rssi_upstream == null ? C.ink3 : this.weak(s.rssi_upstream) ? C.unsure : C.ink2, "center", 600);
    this.text(lab("signal out", s.rssi_downstream), (G.rx + G.dx) / 2, ay, compact ? 10.5 : fs, s.rssi_downstream == null ? C.ink3 : this.weak(s.rssi_downstream) ? C.unsure : C.ink2, "center", 600);
    if (!compact) this.text("Schematic only: the data has no positions.", G.W / 2, 13, 10, C.ink3, "center", 500);
  }

  link(a, c, b, rssi) {
    const ctx = this.ctx, C = this.C;
    const weak = this.weak(rssi);
    ctx.lineWidth = 2.5;
    ctx.strokeStyle = rssi == null ? C.ink3 : weak ? C.unsure : C.rule;
    if (rssi == null) ctx.setLineDash([6, 6]);
    else if (weak) { ctx.setLineDash([10, 5]); ctx.lineDashOffset = -this.clock * 30; ctx.globalAlpha = 0.55 + 0.45 * Math.abs(Math.sin(this.clock * 7)); }
    ctx.beginPath(); ctx.moveTo(a.x, a.y); ctx.quadraticCurveTo(c.x, c.y, b.x, b.y); ctx.stroke();
    ctx.setLineDash([]); ctx.globalAlpha = 1;
  }

  queue(G) {
    const ctx = this.ctx, C = this.C, s = this.s;
    const n = 8, bw = Math.max(8, G.carW * 0.13), bh = Math.max(4, G.carW * 0.06), x = G.rx + G.carW * 0.62, y0 = G.base - 2;
    const lx = x + bw + 6, lyq = y0 - n * (bh + 2) / 2;
    if (s.queue_mean == null) { this.text("queue not reported", lx, lyq + 4, G.fs - 1, C.ink3, "left", 600); return; }
    const filled = Math.round((Math.max(0, Math.min(100, s.queue_mean)) / 100) * n);
    const bad = this.th.S2_congested_queue_mean_ge != null && s.queue_mean >= this.th.S2_congested_queue_mean_ge;
    for (let i = 0; i < n; i++) {
      const on = i < filled;
      ctx.globalAlpha = on && bad && !this.reduced ? 0.65 + 0.35 * Math.abs(Math.sin(this.clock * 4 + i * 0.4)) : 1;
      ctx.fillStyle = on ? (bad ? C.attack : C.ink2) : C.card;
      ctx.strokeStyle = C.rule;
      this.round(x, y0 - (i + 1) * (bh + 2), bw, bh, 2); ctx.fill(); ctx.stroke();
    }
    ctx.globalAlpha = 1;
    this.text(`queue ${Math.round(s.queue_mean)}% full`, lx, lyq - 2, G.fs - 1, bad ? C.attack : C.ink2, "left", 700);
    this.text("vehicle's own claim", lx, lyq + G.fs - 1, G.fs - 3, C.ink3, "left", 500);
  }

  speedBadge(G, compact) {
    const C = this.C, s = this.s;
    const rx = G.rx - G.carW * 0.68;
    const ly = G.base - G.carH * 0.55;
    if (s.speed_mean == null) {
      this.text("speed hidden", rx, ly, G.fs - 1, C.ink3, "right", 600);
      return;
    }
    const kmh = Math.round(s.speed_mean * 3.6);
    const ms = Math.round(s.speed_mean);
    const fast = this.th.S3_high_speed_mean_mps_ge != null && s.speed_mean >= this.th.S3_high_speed_mean_mps_ge;
    const col = fast ? C.unsure : C.ink2;
    this.text(compact ? `${kmh} km/h` : `${kmh} km/h (${ms} m/s)`, rx, ly - 2, G.fs - 1, col, "right", 700);
    if (!compact) this.text(fast ? "high-speed · advertised" : "advertised speed", rx, ly + G.fs - 1, G.fs - 3, C.ink3, "right", 500);
  }

  car(x, base, w, fill, stroke, accent) {
    const ctx = this.ctx, h = w * 0.42;
    ctx.lineWidth = 2; ctx.fillStyle = fill; ctx.strokeStyle = stroke;
    this.round(x - w * 0.28, base - h * 1.55, w * 0.56, h * 0.75, h * 0.25); ctx.fill(); ctx.stroke();
    this.round(x - w / 2, base - h, w, h * 0.85, h * 0.35); ctx.fill(); ctx.stroke();
    if (accent) { ctx.fillStyle = "rgba(255,255,255,0.55)"; this.round(x - w * 0.2, base - h * 1.42, w * 0.4, h * 0.42, h * 0.12); ctx.fill(); }
    const r = h * 0.3;
    for (const wx of [x - w * 0.28, x + w * 0.28]) {
      ctx.fillStyle = this.C.ink; ctx.beginPath(); ctx.arc(wx, base - h * 0.12, r, 0, Math.PI * 2); ctx.fill();
      const a = this.scroll / r;
      ctx.strokeStyle = this.C.card; ctx.lineWidth = 1.5;
      ctx.beginPath(); ctx.moveTo(wx - Math.cos(a) * r * 0.6, base - h * 0.12 - Math.sin(a) * r * 0.6); ctx.lineTo(wx + Math.cos(a) * r * 0.6, base - h * 0.12 + Math.sin(a) * r * 0.6); ctx.stroke();
    }
  }

  tower(x, y, col, on, label, scale = 1) {
    const ctx = this.ctx;
    ctx.strokeStyle = col; ctx.fillStyle = this.C.card; ctx.lineWidth = 2;
    if (!on) ctx.setLineDash([4, 3]);
    ctx.beginPath(); ctx.arc(x, y, 13 * scale, 0, Math.PI * 2); ctx.fill(); ctx.stroke();
    ctx.setLineDash([]);
    ctx.beginPath(); ctx.ellipse(x, y, 7 * scale, 4.2 * scale, 0, 0, Math.PI * 2); ctx.stroke();
    ctx.fillStyle = col; ctx.beginPath(); ctx.arc(x, y, 2.2 * scale, 0, Math.PI * 2); ctx.fill();
    if (label) this.text(label, x, y - 19 * scale, 12, col, "center", 700);
  }

  round(x, y, w, h, r) {
    const ctx = this.ctx;
    ctx.beginPath();
    ctx.moveTo(x + r, y); ctx.arcTo(x + w, y, x + w, y + h, r); ctx.arcTo(x + w, y + h, x, y + h, r);
    ctx.arcTo(x, y + h, x, y, r); ctx.arcTo(x, y, x + w, y, r); ctx.closePath();
  }

  text(t, x, y, size, col, align, weight) {
    const ctx = this.ctx;
    ctx.font = `${weight || 500} ${size}px "Segoe UI Variable Text", "Segoe UI", system-ui, sans-serif`;
    ctx.fillStyle = col; ctx.textAlign = align || "left"; ctx.textBaseline = "alphabetic";
    ctx.fillText(t, x, y);
  }
}
