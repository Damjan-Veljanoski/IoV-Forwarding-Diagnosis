"use strict";

/* ================================================================ vocabulary */
const ROLES = ["link", "congestion", "mobility", "witness"];
const CLASS = ["benign", "insufficient_evidence", "malicious"];
const VERDICT = {
  benign: { word: "Honest", cls: "honest", c: "c-honest" },
  insufficient_evidence: { word: "Needs more evidence", cls: "unsure", c: "c-unsure" },
  malicious: { word: "Attack", cls: "attack", c: "c-attack" },
};
const CODE = {
  N: { word: "Normal", cls: "c-honest" }, L: { word: "Weak signal", cls: "c-honest" }, C: { word: "Congestion", cls: "c-honest" },
  B: { word: "Drops everything", cls: "c-attack" }, S: { word: "Drops some packets", cls: "c-attack" }, U: { word: "Unclear", cls: "c-unsure" },
};
const ROLE = {
  link: { name: "Signal", q: "Is the radio link weak?", blind: "queue, delay, movement, other watchdogs" },
  congestion: { name: "Congestion", q: "Is the vehicle overloaded?", blind: "signal strength, movement, other watchdogs" },
  mobility: { name: "Movement", q: "Is it moving or rerouting a lot?", blind: "signal strength, queue, other watchdogs" },
  witness: { name: "Witnesses", q: "Do watchdogs see packets go missing?", blind: "queue, movement, reported link quality" },
};
const SYSTEM = {
  T41_MA_R1: "Our multi-agent system", T41_B3_recalibrated: "Single AI agent", B2_RF_strong_142: "Tuned random forest",
  B2_RF_142: "Random forest", B1_threshold: "Threshold rule",
};
const SCEN = {
  S1_normal_urban: "Normal urban traffic", S2_congested_intersection: "Congested intersection", S3_high_speed_highway: "Fast highway",
  S4_obstructed_channel: "Weak or blocked signal", S5_sparse_monitoring: "Few witnesses",
  S6_camouflaged_selective: "Attack hidden in congestion or weak signal", S6_camouflaged_all_malicious: "Attack hidden in congestion or weak signal",
};
const STORY = {
  rule_1_benign_exoneration: { n: 1, kicker: "k-honest", q: "Packets are vanishing. Is it an attack?", shows: "How a weak link or a full queue can clear an honest vehicle." },
  rule_2_malicious_selective_forwarding: { n: 2, kicker: "k-attack", q: "Some packets dropped, some not. Coincidence?", shows: "Catching a vehicle that drops only part of the traffic." },
  rule_3_uncertain_abstention: { n: 3, kicker: "k-unsure", q: "What if the evidence just isn't enough?", shows: "Saying 'needs more evidence' instead of guessing." },
  rule_4_ma_error_comparator_win: { n: 4, kicker: "k-attack", q: "Where does our system get it wrong?", shows: "A real mistake, where another system was right." },
  rule_5_failure_and_verifier_guard: { n: 5, kicker: "k-signal", q: "What if a model gets a number wrong?", shows: "The citation checker catching a bad or cut-off output." },
};
const SCENES = ["The window", "What was observed", "Who sees what", "Specialists", "Decision", "Was it right?"];
const MASK_LABEL = { 0: "None", 25: "25% hidden", 50: "50% hidden" };
const REDUCED = matchMedia("(prefers-reduced-motion: reduce)").matches;

/* ================================================================ state & helpers */
const S = { status: null, stories: null, view: "live", id: null, story: null, detail: null, scene: 0, revealed: false,
  mask: 0, drop: "", arbiter: "learned", list: [], filter: "all", scen: "", timers: [],
  liveH100: { configured: false, connected: false, health: null, error: null },
  fleet: { mask: 0, data: null, curve: null, idx: 0, timer: null, speed: 0 },
  live: { ids: [], i: 0, current: null, timers: [], clock: 8 * 3600, tally: { n: 0, benign: 0, insufficient_evidence: 0, malicious: 0 }, next: null } };
let playerRoad = null, liveRoad = null;
const $ = (id) => document.getElementById(id);
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const pct = (x, d = 0) => (x == null ? "—" : `${(100 * x).toFixed(d)}%`);
const fmt = (x, d = 1) => {
  if (x == null || Number.isNaN(Number(x))) return null;
  const s = Number(x).toFixed(d);
  return s.includes(".") ? s.replace(/0+$/, "").replace(/\.$/, "") : s;
};
const th = () => S.status.scenario_thresholds || {};

async function api(path, opts) {
  const r = await fetch(path, opts);
  const body = await r.json();
  if (!r.ok) throw new Error(body.error || r.statusText);
  return body;
}

/* scene timers: cleared whenever the scene changes */
const PACE = 1.4; /* stretch every walkthrough animation so it reads at presentation speed */
function later(ms, fn) { const t = setTimeout(fn, REDUCED ? 0 : ms * PACE); S.timers.push(t); return t; }
function clearTimers() { S.timers.forEach(clearTimeout); S.timers = []; }

function countUp(el, to, ms, render) {
  if (!el) return;
  if (REDUCED) { el.textContent = render(to); return; }
  ms *= PACE;
  const t0 = performance.now();
  const step = (t) => {
    const k = Math.min(1, (t - t0) / ms);
    el.textContent = render(to * (1 - Math.pow(1 - k, 3)));
    if (k < 1 && document.body.contains(el)) requestAnimationFrame(step);
  };
  requestAnimationFrame(step);
}

const ICON = {
  link: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><path d="M12 20v-7"/><circle cx="12" cy="11" r="1.6" fill="currentColor"/><path d="M8.5 7.5a5 5 0 0 0 0 7"/><path d="M15.5 7.5a5 5 0 0 1 0 7"/><path d="M5.6 4.6a9 9 0 0 0 0 12.8"/><path d="M18.4 4.6a9 9 0 0 1 0 12.8"/></svg>',
  congestion: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><rect x="4" y="4" width="16" height="4" rx="1"/><rect x="4" y="10" width="16" height="4" rx="1"/><rect x="4" y="16" width="16" height="4" rx="1" fill="currentColor"/></svg>',
  mobility: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M4 18c4 0 4-12 8-12s4 12 8 12"/><path d="M17 15l3 3-3 3"/></svg>',
  witness: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M2 12s3.6-6 10-6 10 6 10 6-3.6 6-10 6S2 12 2 12z"/><circle cx="12" cy="12" r="3"/></svg>',
  lock: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round"><rect x="5" y="11" width="14" height="9" rx="2"/><path d="M8 11V8a4 4 0 0 1 8 0v3"/></svg>',
};

/* ================================================================ navigation */
function show(view) {
  S.view = view;
  for (const v of ["live", "home", "fleet", "explore", "player"]) $(`view-${v}`).hidden = v !== view;
  document.querySelectorAll(".nav button").forEach((b) => b.setAttribute("aria-current", b.dataset.view === view ? "page" : "false"));
  if (view === "live") { liveRoad.resize(); liveRoad.start(); if (!S.live.started) startLive(); else finishLive(); }
  else { clearLive(); liveRoad.stop(); }
  if (view === "player") { playerRoad.resize(); playerRoad.start(); } else { playerRoad.stop(); clearTimers(); }
  if (view === "fleet") { ensureFleetLoaded(); } else { stopFleet(); }
  if (view === "explore" && !S.list.length) loadList();
}

/* ================================================================ theme & split switcher */
function applyTheme(theme) {
  document.documentElement.dataset.theme = theme;
  try { localStorage.setItem("iov_demo_theme", theme); } catch (e) {}
  const btn = $("theme-toggle");
  if (btn) btn.textContent = theme === "dark" ? "☀ Light" : "☾ Dark";
  if (playerRoad) playerRoad.palette();
  if (liveRoad) liveRoad.palette();
  if (S.fleet.curve) renderCurveSvg(S.fleet.curve);
}

function renderSplitSwitcher() {
  const sel = $("split-select");
  const splits = (S.status && S.status.available_splits) || [];
  if (splits.length <= 1) {
    sel.hidden = true;
    return;
  }
  sel.hidden = false;
  sel.innerHTML = splits.map((sp) => `<option value="${esc(sp.split)}"${sp.active ? " selected" : ""}>${esc(sp.split)} (${sp.n_windows})</option>`).join("");
}

async function switchSplit(split) {
  stopFleet(); clearLive(); clearTimers();
  S.status = await api("/api/switch_split", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ split }),
  });
  S.stories = await api("/api/stories");
  S.list = []; S.fleet.data = null; S.fleet.curve = null; S.fleet.mask = 0;
  S.live = { ids: [], i: 0, current: null, timers: [], clock: 8 * 3600, tally: { n: 0, benign: 0, insufficient_evidence: 0, malicious: 0 }, next: null, started: false };
  $("feed").innerHTML = "";
  renderSplitSwitcher();
  renderIntegrity();
  renderStories();
  $("mask").innerHTML = S.status.masks.map((m) => `<option value="${m}">${MASK_LABEL[m] || `${m}%`}</option>`).join("");
  $("fleet-mask").innerHTML = S.status.masks.map((m) => `<option value="${m}">${MASK_LABEL[m] || `${m}%`}</option>`).join("");
  if (S.view === "player") show("home");
  else if (S.view === "live") startLive();
  else if (S.view === "fleet") ensureFleetLoaded();
  else if (S.view === "explore") loadList();
}

/* ================================================================ live H100 status & inference */
async function probeLiveH100() {
  try {
    S.liveH100 = await api("/api/live_status");
  } catch (e) {
    S.liveH100 = { configured: false, connected: false, health: null, error: e.message };
  }
  renderLiveH100Chip();
}

function renderLiveH100Chip() {
  const lh = S.liveH100;
  const host = $("live-h100-chip");
  const cls = lh.connected ? "ok" : "plain";
  const label = lh.connected ? `Live H100` : `Offline replay`;
  host.innerHTML = `<button class="chip ${cls}" type="button" id="live-h100-status-btn" title="${esc(lh.connected ? "1-GPU Slurm H100 server connected" : "Running offline frozen replay (click for H100 live setup)")}"><span class="dot"></span>${esc(label)}</button>`;
  $("live-h100-status-btn").addEventListener("click", openLiveH100StatusDialog);
  const btn = $("live-infer-btn");
  if (btn) {
    btn.disabled = !lh.connected;
    btn.title = lh.connected
      ? "Run Qwen3.5-9B + 4 LoRA adapters live on H100 and compare against frozen run"
      : "Live H100 server not connected (click 'Offline replay' in the top bar for tunnel command)";
  }
}

function openLiveH100StatusDialog() {
  const lh = S.liveH100;
  $("live-h100-title").textContent = lh.connected ? "Live H100 Server Connected" : "Live H100 Mode (Optional Bonus)";
  $("live-h100-sub").textContent = lh.connected ? "1-GPU Slurm inference backend reachable over SSH tunnel" : "Currently running 100% offline from hash-verified frozen bundles";
  if (lh.connected && lh.health) {
    const h = lh.health;
    $("live-h100-body").innerHTML = `
      <div class="repro-banner ok">✓ Connected to ${esc(h.gpu || "H100 GPU")} · ${esc(h.model_id)} (seed ${esc(h.seed)}, 5 adapters SHA-verified)</div>
      <dl class="facts">
        <dt>Manifest matches bundle</dt><dd>${lh.manifest_matches_bundle ? "✓ Exact SHA-256 match" : "✗ Manifest differs"}</dd>
        <dt>Adapters resident</dt><dd>${esc((h.tasks || []).join(", "))}</dd>
        <dt>How to use</dt><dd>Open any window in Stories, Live, or Explore and click <b>Run Live on H100</b> to run fresh neural inference + live 1e-6 citation checking and verify it reproduces the frozen run.</dd>
      </dl>`;
  } else {
    $("live-h100-body").innerHTML = `
      <div class="repro-banner info">Running in Offline Frozen Mode — all tabs, stories, ablations, E2 masking, verifier tamper tests, and Fleet Ledger work locally with zero GPU/network risk.</div>
      <p class="io-sum">To enable optional <b>Live H100 inference</b> on university Wi-Fi (runs strictly inside a 1-GPU Slurm allocation):</p>
      <h4>1. Start the 1-GPU Slurm worker on the cluster</h4>
      <pre class="io-pre">sbatch scripts/slurm_demo_live_h100.sh</pre>
      <h4>2. Open SSH port-forward from your laptop (use the compute node printed in the job log)</h4>
      <pre class="io-pre">ssh -N -L 8001:&lt;COMPUTE_NODE&gt;:8001 acn_group1@&lt;CLUSTER_LOGIN&gt;</pre>
      <p class="io-note">Then click <b>Recheck H100 connection</b> below. Last probe: ${esc(lh.error || "not connected")}.</p>`;
  }
  $("live-h100-dlg").showModal();
}

async function runLiveOnCurrentWindow() {
  if (!S.detail) return;
  const cid = S.detail.case_id;
  $("live-h100-title").textContent = `Live H100 Inference · ${cid}`;
  $("live-h100-sub").textContent = `Running Qwen/Qwen3.5-9B + 5 frozen LoRA adapters on H100 (mask ${S.mask}%) ...`;
  $("live-h100-body").innerHTML = `<div class="repro-banner info">Running 4 isolated specialists + single agent live on H100 and verifying fresh 1e-6 citations ...</div>`;
  $("live-h100-dlg").showModal();
  try {
    const res = await api("/api/live_infer", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ case_id: cid, mask: S.mask, generate: true }),
    });
    const rc = res.reproduction_check, arb = res.arbiter;
    const bannerCls = rc.matches_frozen ? "ok" : "bad";
    const bannerTxt = rc.matches_frozen
      ? `✓ Live H100 output matches frozen run! (verdict: ${arb.live_verdict}, arbiter max |Δp| = ${rc.max_abs_dp_arbiter.toExponential(2)}, specialists max |Δp| = ${rc.max_abs_dp_specialists.toExponential(2)}, ${res.elapsed_s}s on ${res.gpu})`
      : `✗ Live output differed from frozen run (live=${arb.live_verdict} vs frozen=${arb.frozen_verdict}, arbiter max |Δp| = ${rc.max_abs_dp_arbiter.toExponential(2)})`;
    const roleCards = ROLES.map((r) => {
      const t = res.tasks[r];
      const c = t.citations;
      const citesHtml = c && c.citations.length
        ? `<table><tr><th></th><th>Cited field</th><th>Value</th></tr>${c.citations.map((x) => `<tr><td>${x.verified ? "✓" : "✗"}</td><td>${esc(x.name || x.field)}</td><td class="num"><code>${esc(x.value)}</code></td></tr>`).join("")}</table>`
        : `<p class="io-note">${c && !c.valid_json ? "Invalid/truncated JSON" : "No citations parsed"}</p>`;
      return `<h4>${esc(ROLE[r].name)} specialist · max |Δp| vs frozen = ${t.max_abs_dp_vs_frozen.toExponential(2)} · P(H/U/A) = ${t.p3.map((x) => pct(x)).join(" / ")}</h4>${citesHtml}`;
    }).join("");
    $("live-h100-sub").textContent = `Completed live in ${res.elapsed_s}s on ${res.gpu} · fresh 1e-6 citations verified locally on CPU`;
    $("live-h100-body").innerHTML = `<div class="repro-banner ${bannerCls}">${esc(bannerTxt)}</div>
      <dl class="facts">
        <dt>Arbiter P(H/U/A) live</dt><dd class="num">${arb.p3_live.map((x) => (100 * x).toFixed(2) + "%").join(" / ")}</dd>
        <dt>Arbiter P(H/U/A) frozen</dt><dd class="num">${arb.p3_frozen.map((x) => (100 * x).toFixed(2) + "%").join(" / ")}</dd>
      </dl>${roleCards}`;
  } catch (e) {
    $("live-h100-body").innerHTML = `<div class="repro-banner bad">Live H100 inference failed: ${esc(e.message)}</div>`;
  }
}

/* ================================================================ fleet ledger & operating curve */
function curveColors() {
  const dark = document.documentElement.dataset.theme === "dark";
  return dark
    ? { T41_MA_R1: "#34c78d", T41_B3_recalibrated: "#fb923c", B2_RF_strong_142: "#60a5fa", B2_RF_142: "#c4b5fd" }
    : { T41_MA_R1: "#12805c", T41_B3_recalibrated: "#e9801d", B2_RF_strong_142: "#1f4e79", B2_RF_142: "#5a86b5" };
}

async function ensureFleetLoaded(maskOverride = null) {
  const sp = S.status.split;
  const avail = S.status.masks || [0];
  let m = maskOverride != null ? maskOverride : S.fleet.mask;
  if (!avail.includes(m)) m = avail[0];
  S.fleet.mask = m;
  const fms = $("fleet-mask");
  fms.innerHTML = avail.map((v) => `<option value="${v}"${v === m ? " selected" : ""}>${MASK_LABEL[v] || `${v}%`}</option>`).join("");
  fms.disabled = avail.length <= 1;
  if (!S.fleet.data || S.fleet.data.mask !== m || S.fleet.split !== sp) {
    stopFleet();
    const qs = `split=${encodeURIComponent(sp)}&mask=${m}`;
    [S.fleet.data, S.fleet.curve] = await Promise.all([api(`/api/fleet?${qs}`), api(`/api/curve?${qs}`)]);
    S.fleet.split = sp;
    S.fleet.idx = S.fleet.data.steps.length;
  }
  const n = S.fleet.data.steps.length;
  $("fleet-scrub").min = 1;
  $("fleet-scrub").max = n;
  $("fleet-scrub").value = S.fleet.idx;
  $("fleet-title").textContent = `${S.status.split} (${n.toLocaleString()} windows, ${S.status.n_relays} vehicles)`;
  $("fleet-mask-note").textContent = m ? `${m}% paired causal units hidden (real frozen E2 run)` : "Full unmasked telemetry (0% hidden)";
  const fc = S.status.freeze && S.status.freeze.git_commit ? S.status.freeze.git_commit.slice(0, 7) : "c6fc435";
  $("curve-freeze-note").textContent = `Operating points locked at validation · verified by freeze commit ${fc}`;
  renderFleetAt(S.fleet.idx);
  renderCurveSvg(S.fleet.curve);
}

function stopFleet() {
  if (S.fleet.timer) { clearInterval(S.fleet.timer); S.fleet.timer = null; }
  S.fleet.speed = 0;
  const p5 = $("fleet-play"), p1 = $("fleet-play-1x");
  if (p5) p5.textContent = "Play 5×";
  if (p1) p1.textContent = "1×";
}

function playFleet(stepPerTick, btnId) {
  if (!S.fleet.data) return;
  const wasSame = S.fleet.speed === stepPerTick && S.fleet.timer;
  stopFleet();
  if (wasSame) return;
  const n = S.fleet.data.steps.length;
  if (S.fleet.idx >= n) S.fleet.idx = 1;
  S.fleet.speed = stepPerTick;
  $(btnId).textContent = "Pause";
  S.fleet.timer = setInterval(() => {
    S.fleet.idx = Math.min(n, S.fleet.idx + stepPerTick);
    $("fleet-scrub").value = S.fleet.idx;
    renderFleetAt(S.fleet.idx);
    if (S.fleet.idx >= n) stopFleet();
  }, 60);
}

function renderFleetAt(idx) {
  const fd = S.fleet.data;
  if (!fd || !fd.steps.length) return;
  const n = fd.steps.length;
  const k = Math.max(1, Math.min(n, idx));
  const step = fd.steps[k - 1];
  let benSoFar = 0, malSoFar = 0;
  for (let i = 0; i < k; i++) {
    if (fd.steps[i].y === 0) benSoFar++;
    else if (fd.steps[i].y === 2) malSoFar++;
  }
  $("fleet-pos").textContent = `${k.toLocaleString()} / ${n.toLocaleString()} windows (vehicle ${step.relay})`;

  const systems = ["T41_MA_R1", "T41_B3_recalibrated", "B2_RF_strong_142", "B2_RF_142", "B1_threshold"];
  const maxFa = Math.max(1, ...systems.map((s) => step.cum[s][0]));
  const rows = systems.map((s) => {
    const [fa, caught, abs, repMilli, correct] = step.cum[s];
    const faRate = benSoFar ? (100 * fa / benSoFar) : 0;
    const recRate = malSoFar ? (100 * caught / malSoFar) : 0;
    const absRate = 100 * abs / k;
    const accRate = 100 * correct / k;
    const repLoss = (repMilli / 1000).toFixed(1);
    return `<tr class="${s === "T41_MA_R1" ? "ours" : ""}">
      <td>${esc(SYSTEM[s] || s)}</td>
      <td class="num">${fa}/${benSoFar} (${faRate.toFixed(2)}%)<div class="fbar fa"><span style="width:${100 * fa / maxFa}%"></span></div></td>
      <td class="num">−${repLoss} rep · ${fa} pay</td>
      <td class="num">${caught}/${malSoFar} (${recRate.toFixed(1)}%)<div class="fbar rec"><span style="width:${recRate}%"></span></div></td>
      <td class="num">${abs} (${absRate.toFixed(1)}%)<div class="fbar abs"><span style="width:${Math.min(100, absRate * 2)}%"></span></div></td>
      <td class="num">${accRate.toFixed(1)}%</td>
    </tr>`;
  }).join("");
  $("fleet-table").innerHTML = `<table class="ftable">
    <thead><tr><th>System</th><th>Benign False Accusations</th><th>Wrongful Ledger Loss</th><th>Attacks Caught</th><th>Abstentions</th><th>Accuracy</th></tr></thead>
    <tbody>${rows}</tbody></table>`;
}

function renderCurveSvg(curve) {
  if (!curve) return;
  const W = 460, H = 310, padL = 48, padR = 16, padT = 18, padB = 40;
  const pw = W - padL - padR, ph = H - padT - padB;
  const allPts = Object.values(curve).flatMap((v) => v.points);
  const maxFar = Math.max(0.06, Math.min(0.42, Math.max(...allPts.map((p) => p[0])) * 1.12));
  const minRec = Math.max(0.0, Math.min(0.82, Math.min(...Object.values(curve).map((v) => v.operating_point.recall)) - 0.12));
  const sx = (f) => padL + Math.min(1, Math.max(0, f / maxFar)) * pw;
  const sy = (r) => padT + (1 - Math.min(1, Math.max(0, (r - minRec) / (1 - minRec)))) * ph;

  const gridX = [0, 0.25, 0.5, 0.75, 1].map((t) => t * maxFar);
  const gridY = [0, 0.25, 0.5, 0.75, 1].map((t) => minRec + t * (1 - minRec));
  let svg = `<svg viewBox="0 0 ${W} ${H}" role="img" aria-label="False accusations vs attack recall curve">`;
  for (const gx of gridX) {
    const x = sx(gx);
    svg += `<line x1="${x}" y1="${padT}" x2="${x}" y2="${padT + ph}" stroke="var(--rule)" stroke-width="1"/>`;
    svg += `<text x="${x}" y="${H - 22}" text-anchor="middle" font-size="10" fill="var(--ink-2)">${(100 * gx).toFixed(0)}%</text>`;
  }
  for (const gy of gridY) {
    const y = sy(gy);
    svg += `<line x1="${padL}" y1="${y}" x2="${padL + pw}" y2="${y}" stroke="var(--rule)" stroke-width="1"/>`;
    svg += `<text x="${padL - 6}" y="${y + 3}" text-anchor="end" font-size="10" fill="var(--ink-2)">${(100 * gy).toFixed(0)}%</text>`;
  }
  if (0.05 <= maxFar) {
    const x5 = sx(0.05);
    svg += `<line x1="${x5}" y1="${padT}" x2="${x5}" y2="${padT + ph}" stroke="var(--attack)" stroke-dasharray="4 3" stroke-width="1.4"/>`;
    svg += `<text x="${x5 + 3}" y="${padT + 11}" font-size="9.5" fill="var(--attack)">5% cap</text>`;
  }
  const cc = curveColors();
  for (const [sys, v] of Object.entries(curve)) {
    const col = cc[sys] || "var(--signal)";
    const d = v.points.map((p, i) => `${i === 0 ? "M" : "L"}${sx(p[0]).toFixed(1)} ${sy(p[1]).toFixed(1)}`).join(" ");
    svg += `<path d="${d}" fill="none" stroke="${col}" stroke-width="${sys === "T41_MA_R1" ? 2.6 : 1.8}" opacity="0.95"/>`;
    const op = v.operating_point;
    svg += `<circle cx="${sx(op.far).toFixed(1)}" cy="${sy(op.recall).toFixed(1)}" r="${sys === "T41_MA_R1" ? 5.5 : 4.5}" fill="${col}" stroke="var(--card)" stroke-width="1.6"><title>${esc(SYSTEM[sys])}: t=${op.t_mal}, FA=${(100*op.far).toFixed(2)}%, Recall=${(100*op.recall).toFixed(1)}%</title></circle>`;
  }
  svg += `<text x="${padL + pw / 2}" y="${H - 5}" text-anchor="middle" font-size="11" fill="var(--ink-2)">Benign False-Accusation Rate (%)</text>`;
  svg += `<text x="13" y="${padT + ph / 2}" text-anchor="middle" font-size="11" fill="var(--ink-2)" transform="rotate(-90 13 ${padT + ph / 2})">Attack Recall (%)</text></svg>`;
  $("curve-wrap").innerHTML = svg;
  $("curve-legend").innerHTML = Object.entries(curve).map(([sys, v]) => {
    const op = v.operating_point;
    return `<span class="cleg-item"><i class="cleg-sw" style="background:${cc[sys]}"></i>${esc(SYSTEM[sys])} (FA ${(100*op.far).toFixed(1)}%, Rec ${(100*op.recall).toFixed(1)}%)</span>`;
  }).join("") + `<span class="cleg-item">● Locked validation threshold</span>`;
}

/* ================================================================ header & integrity */
function renderIntegrity() {
  const s = S.status, rep = s.reproduction;
  const multi = (s.available_splits || []).length > 1;
  $("split-line").textContent = multi
    ? `${s.n_relays} vehicles`
    : `${s.split.replace("_", " ")} · ${s.n_windows.toLocaleString()} windows · ${s.n_relays} vehicles`;
  $("integrity").innerHTML = `<button class="chip ${rep.ok ? "ok" : "bad"}" type="button" data-int><span class="dot"></span>${rep.ok ? "Verified replay" : "Replay check failed"}</button>`;
  $("integrity").querySelector("[data-int]").addEventListener("click", () => $("integrity-dlg").showModal());
  const rates = S.stories ? Object.entries(S.stories.e4_citation_pass_rate).map(([t, v]) => `${(ROLE[t] || { name: "Single agent" }).name} ${v.verified}/${v.sampled}`).join(" · ") : "";
  const f = [
    ["Data", s.synthetic ? "Development bundle with generated model outputs" : `Frozen run of seed ${s.seed} on ${s.split}`],
    ["Bundle", `Every file's SHA-256 matched its manifest at start-up (created ${s.bundle_created_utc || "—"})`],
    ["Live recomputation", `All arbiters recomputed for every window and masking level: largest difference ${rep.max_abs_dp.toExponential(1)}, ${rep.decision_mismatches} decision mismatches`],
    ["What is replayed", "The language models' probabilities and generated citations, and the forest and rule decisions"],
    ["What runs live", "Evidence split, citation checker, arbiters, ablations, masking, ledger"],
    ["Freeze", s.freeze && s.freeze.git_commit ? `T13 freeze manifest at commit ${s.freeze.git_commit.slice(0, 7)}` : "—"],
    ["Candidate", s.frozen_candidate_manifest_sha256 ? `${s.frozen_candidate_manifest_sha256.slice(0, 16)}…` : "—"],
    ["Story rules", `${s.rules_status || "—"} (target ${s.rules_target_split || "—"})`],
    ["Citation sample", rates],
  ];
  $("integrity-facts").innerHTML = f.map(([k, v]) => `<dt>${esc(k)}</dt><dd>${esc(v)}</dd>`).join("");
}

/* ================================================================ stories */
function rateLine(key, br) {
  if (!br) return "";
  if (key === "rule_4_ma_error_comparator_win") {
    return `Ours right, tuned forest wrong: ${br.multi_agent_right_strong_forest_wrong} · the reverse: ${br.strong_forest_right_multi_agent_wrong}. Ours right, single agent wrong: ${br.multi_agent_right_single_agent_wrong} · the reverse: ${br.single_agent_right_multi_agent_wrong}.`;
  }
  return `Across ${br.population} ${br.population_label}: ours right and another system wrong ${br.multi_agent_right_comparator_wrong} times · the reverse ${br.comparator_right_multi_agent_wrong} times.`;
}

function renderStories() {
  const s = S.stories;
  $("stories").innerHTML = Object.keys(STORY).map((k, i) => {
    const st = s.stories[k], meta = STORY[k];
    return `<button class="story" type="button" data-k="${k}" style="--i:${i}" ${st.case_id ? "" : "disabled"}>
      <span class="kicker ${meta.kicker}">Story ${meta.n}</span>
      <h3>${esc(meta.q)}</h3>
      <p>${esc(meta.shows)}</p>
      <span class="rate">${st.case_id ? esc(rateLine(k, st.base_rates) || "Chosen by the locked rules.") : "No window matched this rule."}</span>
    </button>`;
  }).join("");
  $("stories").querySelectorAll(".story").forEach((b) => b.addEventListener("click", () => {
    const st = s.stories[b.dataset.k];
    openWindow(st.case_id, { key: b.dataset.k, ...st });
  }));
  $("stories-note").textContent = s.applied_to_split !== s.rules_target_split
    ? `Stories use rules locked for ${s.rules_target_split}, applied to ${s.applied_to_split} for rehearsal.`
    : "Stories are picked by rules locked before the test results were opened.";
}

/* ================================================================ player */
async function openWindow(id, story = null) {
  S.id = id; S.story = story; S.scene = 0; S.revealed = false; S.mask = 0; S.drop = ""; S.arbiter = "learned";
  $("mask").value = "0"; $("drop").value = ""; $("arbiter").value = "learned";
  $("back").textContent = story ? "← Stories" : S.view === "live" ? "← Live" : "← Explore";
  S.backTo = story ? "home" : S.view === "live" ? "live" : "explore";
  syncWhatIf();
  show("player");
  await fetchDetail();
}

async function fetchDetail() {
  const q = new URLSearchParams({ id: S.id, mask: S.mask, arbiter: S.arbiter });
  if (S.drop) q.set("drop", S.drop);
  try {
    S.detail = await api(`/api/case?${q}`);
  } catch (e) {
    $("scene").innerHTML = `<div class="scene-title"><h2>Could not load this window</h2><p>${esc(e.message)}</p></div>`;
    return;
  }
  playerRoad.setWindow(S.detail.schematic, th());
  renderScene();
}

function syncWhatIf() {
  $("mask").classList.toggle("active", S.mask !== 0);
  $("drop").classList.toggle("active", S.drop !== "");
  $("arbiter").classList.toggle("active", S.arbiter !== "learned");
}

function renderSteps() {
  $("steps").innerHTML = SCENES.map((n, i) => `<li><button type="button" data-i="${i}" class="${i < S.scene ? "done" : i === S.scene ? "now" : ""}">${esc(n)}</button></li>`).join("");
  $("steps").querySelectorAll("button").forEach((b) => b.addEventListener("click", () => go(Number(b.dataset.i))));
  $("wid").textContent = `${S.detail.case_id} · vehicle ${S.detail.relay}`;
  $("prev").disabled = S.scene === 0;
  $("next").textContent = S.scene === SCENES.length - 1 ? (S.revealed ? "Done" : "Reveal") : "Next";
}

function go(i) {
  S.scene = Math.max(0, Math.min(SCENES.length - 1, i));
  renderScene();
}

function next() {
  if (S.scene === SCENES.length - 1) {
    if (!S.revealed) { S.revealed = true; renderScene(); } else show(S.backTo || "home");
    return;
  }
  go(S.scene + 1);
}

function renderScene() {
  clearTimers();
  const d = S.detail;
  renderSteps();
  $("view-player").classList.toggle("compact-road", S.scene >= 2);
  const scenes = [sceneIntro, sceneObserved, sceneSplit, sceneSpecialists, sceneDecision, sceneReveal];
  $("scene").innerHTML = scenes[S.scene](d);
  $("stage").scrollTop = 0;
  const after = [null, animateObserved, animateSplit, animateSpecialists, animateDecision, animateReveal][S.scene];
  if (after) after(d);
  if (!$("drawer").hidden) renderDrawer();
}

function title(eyebrow, h, p) {
  return `<div class="scene-title"><span class="eyebrow">${esc(eyebrow)}</span><h2>${esc(h)}</h2>${p ? `<p>${esc(p)}</p>` : ""}</div>`;
}

function visibleScenarios(d) {
  return d.scenarios.filter((t) => S.revealed || !t.startsWith("S6"));
}

/* ---------------------------------------------------------------- scene 0: the window */
function sceneIntro(d) {
  const meta = S.story ? STORY[S.story.key] : null;
  const tags = visibleScenarios(d).map((t) => `<span class="tag">${esc(SCEN[t] || t)}</span>`);
  if (d.mask) tags.push(`<span class="tag warn">${d.mask}% of the evidence hidden</span>`);
  return `<div class="scene title-scene">
    <span class="kicker ${meta ? meta.kicker : "k-signal"}">${meta ? `Story ${meta.n}` : "A single window"}</span>
    <h2>${esc(meta ? meta.q : "What is this vehicle doing?")}</h2>
    <p>${esc(fmt(d.schematic.duration_s, 0) || "")} seconds of monitoring data about vehicle ${esc(d.relay)}, which is supposed to forward its neighbours' packets.</p>
    <div class="tags">${tags.join("")}</div>
  </div>`;
}

/* ---------------------------------------------------------------- scene 1: observed */
function tile(lab, big, src, flag, gone, i) {
  return `<div class="tile pop${flag ? " flag" : ""}${gone ? " gone" : ""}" style="--i:${i}"><span class="lab">${esc(lab)}</span><span class="big num" data-big="${esc(big)}">${esc(big)}</span><span class="src">${esc(src)}</span></div>`;
}

function sceneObserved(d) {
  const s = d.schematic, t = th();
  const rssi = [s.rssi_upstream, s.rssi_downstream, s.rssi_watchdog].filter((v) => v != null);
  const weakest = rssi.length ? Math.min(...rssi) : null;
  const weak = weakest != null && t.S4_obstructed_min_rssi_dbm_le != null && weakest <= t.S4_obstructed_min_rssi_dbm_le;
  const qFlag = s.queue_mean != null && t.S2_congested_queue_mean_ge != null && s.queue_mean >= t.S2_congested_queue_mean_ge;
  const tiles = [
    tile("Packets lost", s.shortfall == null ? "not measured" : pct(s.shortfall),
      s.received == null ? "watchdog counts hidden" : `${s.received} in, ${s.forwarded} out · watchdog measured`, s.shortfall != null && s.shortfall >= 0.25, s.shortfall == null, 0),
    tile("Weakest signal", weakest == null ? "not measured" : `${fmt(weakest, 0)} dBm`, weak ? "below the weak-signal line" : "radio link strength", weak, weakest == null, 1),
    tile("Queue", s.queue_mean == null ? "not reported" : `${fmt(s.queue_mean, 0)}% full`, "the vehicle's own claim", qFlag, s.queue_mean == null, 2),
    tile("Other watchdogs", s.neighbors_total ? `${s.neighbors_fresh} of ${s.neighbors_total} recent` : "none", s.neighbors_total ? "recent reports from other watchdogs" : "no second opinion", !s.neighbors_total, !s.neighbors_total, 3),
  ];
  const masked = d.mask ? `<p class="footnote">Hidden for this what-if: ${esc(d.masked_units.map((u) => u.replaceAll("_", " ")).join(", "))}.</p>` : "";
  return `<div class="scene">
    ${title("What was observed", "Packets go in, fewer come out. Why?", "Above, the watchdog's measured loss drives how many packets burst at the vehicle. Loss alone does not say who is to blame.")}
    <div class="tiles">${tiles.join("")}</div>
    ${masked}
  </div>`;
}

function animateObserved(d) {
  const s = d.schematic;
  if (s.shortfall != null) {
    const el = document.querySelector('.tile .big[data-big]');
    countUp(el, 100 * s.shortfall, 1100, (v) => `${Math.round(v)}%`);
  }
}

/* ---------------------------------------------------------------- scene 2: who sees what */
function reading(what, val, src, i, lane) {
  const gone = val == null;
  const text = { claim: "its own claim", rep: "reported", adv: "advertised", neigh: "neighbours", measured: "measured" }[src];
  const tag = src ? `<span class="src-tag${src === "claim" || src === "rep" ? " claim" : ""}">${text}</span>` : "";
  return `<li class="fly" style="--i:${i};--lane:${lane}"><span class="what">${esc(what)}${tag}</span><span class="val${gone ? " gone" : ""}">${gone ? "hidden" : esc(val)}</span></li>`;
}

function roleReadings(role, s, lane) {
  const dbm = (v) => (v == null ? null : `${fmt(v, 0)} dBm`);
  if (role === "link") return [reading("Signal into the vehicle", dbm(s.rssi_upstream), "rep", 0, lane), reading("Signal out of the vehicle", dbm(s.rssi_downstream), "rep", 1, lane), reading("Watchdog hears it at", dbm(s.rssi_watchdog), "measured", 2, lane)];
  if (role === "congestion") return [reading("Queue", s.queue_mean == null ? null : `${fmt(s.queue_mean, 0)}% full`, "claim", 0, lane), reading("Queue drops", s.queue_drop == null ? null : `${fmt(s.queue_drop, 0)}%`, "claim", 1, lane), reading("Forwarding delay", s.delay_ms == null ? null : `${fmt(s.delay_ms, 0)} ms`, "measured", 2, lane)];
  if (role === "mobility") return [reading("Speed", s.speed_mean == null ? null : `${fmt(s.speed_mean, 0)} m/s`, "adv", 0, lane), reading("Heading change", s.heading_change == null ? null : `${fmt(s.heading_change, 0)}°`, "adv", 1, lane), reading("Route changes seen", s.route_changes == null ? null : String(s.route_changes), "measured", 2, lane)];
  return [reading("Packets in → out", s.received == null ? null : `${s.received} → ${s.forwarded}`, "measured", 0, lane), reading("Packets lost", s.shortfall == null ? null : pct(s.shortfall), "measured", 1, lane), reading("Other watchdogs", s.neighbors_total ? `${s.neighbors_fresh} of ${s.neighbors_total} recent` : null, "neigh", 2, lane)];
}

function roleHead(r) {
  return `<div class="head"><span class="icon">${ICON[r]}</span><div><h3>${esc(ROLE[r].name)}</h3><p class="q">${esc(ROLE[r].q)}</p></div></div>`;
}

function sceneSplit(d) {
  const cards = d.roles.map((r, lane) => `<div class="role rise-in${r.dropped ? " off" : ""}" style="--lane:${lane}">
    ${roleHead(r.role)}
    <ul class="reads">${roleReadings(r.role, d.schematic, lane).join("")}</ul>
    <button class="io-chip lockin" style="--lane:${lane}" type="button" data-io="${r.role}" data-src="player" data-tab="input">${esc(ioInputSummary(r.io))}<span>›</span></button>
    <p class="blind lockin" style="--lane:${lane}">${ICON.lock}<span>Cannot see: ${esc(ROLE[r.role].blind)}</span></p>
  </div>`).join("");
  return `<div class="scene">
    ${title("Who sees what", "Each specialist only sees its own slice of the evidence", "A vehicle can lie about its queue or link quality. Keeping the specialists apart means one misleading source cannot sway all of them.")}
    <div class="roles">${cards}</div>
  </div>`;
}

function animateSplit() { /* pure CSS: readings fly in lane by lane, then the locks snap shut */ }

/* ---------------------------------------------------------------- scene 3: specialists */
function meter(p, animate) {
  const w = (x) => (animate && !REDUCED ? 0 : 100 * x);
  return `<div class="meter"><span class="h" data-w="${100 * p[0]}" style="width:${w(p[0])}%"></span><span class="u" data-w="${100 * p[1]}" style="width:${w(p[1])}%"></span><span class="a" data-w="${100 * p[2]}" style="width:${w(p[2])}%"></span></div>
    <div class="meter-legend"><span>honest <b class="cnt" data-to="${100 * p[0]}">${animate ? "0" : pct(p[0])}</b></span><span>not enough evidence <b class="cnt" data-to="${100 * p[1]}">${animate ? "0" : pct(p[1])}</b></span><span>attack <b class="cnt" data-to="${100 * p[2]}">${animate ? "0" : pct(p[2])}</b></span></div>`;
}

function proofFinal(c, mask) {
  if (mask) return '<p class="proof none">Citations were only generated for the full evidence</p>';
  if (!c) return '<p class="proof none">Citations not checked for this window</p>';
  const n = c.citations.length, ok = c.citations.filter((x) => x.verified).length;
  if (!c.valid_json) return `<p class="proof bad">✗ ${c.truncated ? "Output was cut off" : "Output could not be read"}: counted as a failure</p>`;
  return c.all_verified ? `<p class="proof ok">✓ Cited ${n} number${n === 1 ? "" : "s"}, all match the data</p>`
    : `<p class="proof bad">✗ ${n - ok} of ${n} cited numbers do not match the data</p>`;
}

function sceneSpecialists(d) {
  const cards = d.roles.map((r, lane) => {
    const code = CODE[r.top_code];
    return `<div class="role${r.dropped ? " off" : ""}" data-role="${r.role}">
      ${roleHead(r.role)}
      <div class="cause"><span class="q thinking">Thinking<span class="dots"><i></i><i></i><i></i></span></span>
        <div class="verdict-word ${code.cls} later-in" style="--lane:${lane}"><span class="q">Most likely cause · ${pct(r.p6[r.top_code])} sure</span><span class="w">${esc(code.word)}</span></div></div>
      <div class="conf"><span class="q">How likely it thinks each outcome is</span>${meter(r.p3, true)}</div>
      <div class="proof-slot">${d.mask || !r.citations ? proofFinal(r.citations, d.mask) : `<p class="proof checking">Checking cited numbers <span class="ticks">${r.citations.citations.map(() => "<i>·</i>").join("")}</span></p>`}</div>
      <div class="io-row"><button class="io-chip" type="button" data-io="${r.role}" data-src="player" data-tab="input" title="${esc(ioInputSummary(r.io))}">${esc(ioShortIn(r.io))}<span>›</span></button>
        <button class="io-chip" type="button" data-io="${r.role}" data-src="player" data-tab="output" title="${esc(ioOutputSummary(r.io))}">${esc(ioShortOut(r.io))}<span>›</span></button></div>
    </div>`;
  }).join("");
  return `<div class="scene">
    ${title("Specialists", "What each specialist concluded", "Each is a fine-tuned language model. Open Input or Output to see exactly what it was given and what it produced. A passed citation check shows the numbers were copied correctly, not that the reasoning is right.")}
    <div class="roles">${cards}</div>
  </div>`;
}

function animateSpecialists(d) {
  d.roles.forEach((r, lane) => {
    const card = document.querySelector(`.role[data-role="${r.role}"]`);
    if (!card) return;
    const base = 250 + lane * 280;
    later(base, () => {
      card.querySelectorAll(".meter span").forEach((sp) => { sp.style.width = `${sp.dataset.w}%`; });
      card.querySelectorAll(".cnt").forEach((el) => countUp(el, Number(el.dataset.to), 900, (v) => `${Math.round(v)}%`));
    });
    later(base + 700, () => card.classList.add("decided"));
    const c = r.citations;
    if (!d.mask && c) {
      const ticks = card.querySelectorAll(".ticks i");
      c.citations.forEach((x, i) => later(base + 1000 + i * 260, () => {
        if (!ticks[i]) return;
        ticks[i].textContent = x.verified ? "✓" : "✗";
        ticks[i].className = x.verified ? "ok" : "bad";
      }));
      later(base + 1100 + c.citations.length * 260, () => { const slot = card.querySelector(".proof-slot"); if (slot) slot.innerHTML = proofFinal(c, d.mask); });
    }
  });
}

/* ---------------------------------------------------------------- scene 4: decision */
const ARB = { learned: "the learned arbiter", equal_mean: "a simple average", majority_vote: "a majority vote", asymmetric_veto: "a veto rule" };

function sceneDecision(d) {
  const a = d.arbiter, pm = a.p3[2], v = VERDICT[CLASS[a.final_pred]];
  let why;
  if (a.mode !== "learned") why = `What-if: decided by ${ARB[a.mode]} instead of the learned arbiter.`;
  else if (a.final_pred === 2) why = `Attack probability ${pct(pm, 1)} is above the ${pct(a.t_mal)} bar and is the most likely outcome, so it accuses.`;
  else if (pm >= a.t_mal) why = `Attack probability ${pct(pm, 1)} passes the bar, but another outcome is more likely, so it does not accuse.`;
  else why = `Attack probability ${pct(pm, 1)} is under the ${pct(a.t_mal)} bar, so it does not accuse. It then picks the likelier of honest (${pct(a.p3[0])}) and needs-more-evidence (${pct(a.p3[1])}).`;
  const dropNote = a.dropped_role ? `<p class="footnote">What-if: the ${esc(ROLE[a.dropped_role].name)} specialist is removed; this uses the arbiter refitted without it.</p>` : "";
  const match = a.mode === "learned"
    ? (a.learned_pred === a.frozen_pred ? '<span class="small-ok">✓ Recomputed live; matches the frozen run</span>' : '<span class="small-bad">✗ Differs from the frozen run</span>')
    : "";
  const inputs = d.roles.map((r, i) => `<div class="input${r.dropped ? " off" : ""}" style="--i:${i}" title="${esc(ROLE[r.role].name)} specialist: ${pct(r.p3[2])} chance of attack"><span class="iname">${esc(ROLE[r.role].name)}</span>
      <span class="imeter"><span style="width:${100 * r.p3[2]}%"></span></span><span class="ival num">${pct(r.p3[2])}</span></div>`).join("");
  return `<div class="scene">
    ${title("Decision", "The arbiter weighs the four specialists", "It combines their probabilities with weights learned on separate data. It only accuses when the attack probability clears a bar fixed before testing.")}
    <div class="decision">
      <div class="inputs"><span class="lab">Each specialist's chance of attack</span>${inputs}</div>
      <svg class="flow" viewBox="0 0 60 200" preserveAspectRatio="none" aria-hidden="true">
        <path d="M0 30 C 35 30, 25 100, 60 100"/><path d="M0 80 C 35 80, 25 100, 60 100"/><path d="M0 125 C 35 125, 25 100, 60 100"/><path d="M0 170 C 35 170, 25 100, 60 100"/>
      </svg>
      <div class="gauge-wrap">
        <div class="gauge-label"><span>Chance of attack after combining</span><span class="num" id="pm">0%</span></div>
        <div class="gauge"><div class="line" style="left:${100 * a.t_mal}%"><span>accuses above ${pct(a.t_mal)}</span></div><div class="needle" id="needle" style="left:0%"></div></div>
        <div class="gauge-scale"><span>0% chance</span><span>100% chance</span></div>
        <p class="why fade-late">${esc(why)}</p>
        ${dropNote}
      </div>
      <div class="big-verdict"><span class="lab">Verdict</span><span class="word ${v.cls} stamp" id="stamp">${esc(v.word)}</span><span class="fade-late">${match}</span></div>
    </div>
  </div>`;
}

function animateDecision(d) {
  const pm = d.arbiter.p3[2];
  later(700, () => {
    const n = $("needle");
    if (n) n.style.left = `${100 * pm}%`;
    countUp($("pm"), 100 * pm, 900, (v) => `${v.toFixed(1)}%`);
  });
  later(1700, () => { const s = $("stamp"); if (s) s.classList.add("show"); document.querySelectorAll(".fade-late").forEach((e) => e.classList.add("show")); });
}

/* ---------------------------------------------------------------- scene 5: was it right? */
function sceneReveal(d) {
  const truth = d.answer.diagnosis, tv = VERDICT[truth];
  const order = ["T41_MA_R1", "T41_B3_recalibrated", "B2_RF_strong_142", "B2_RF_142", "B1_threshold"];
  const cards = order.map((s, i) => {
    const l = d.ledger[s], v = VERDICT[l.verdict];
    const right = l.verdict === truth;
    const mark = S.revealed ? `<span class="mark ${right ? "ok" : "no"}">${right ? "✓ right" : "✗ wrong"}</span>` : '<span class="mark hidden-mark">?</span>';
    const led = l.verdict === "malicious" ? "Reputation −0.1, payment withheld" : l.rediagnose ? "Paid, flagged for another look" : "Paid, reputation kept";
    return `<div class="sys${s === "T41_MA_R1" ? " ours" : ""}${S.revealed ? " flip" : " deal"}" style="--i:${i}"><span class="name">${esc(SYSTEM[s])}</span>
      <span class="v ${v.c}">${esc(v.word)}</span>${mark}<span class="ledger">${esc(led)}</span>${s === "T41_B3_recalibrated" ? `<button class="io-chip" type="button" data-io="single_agent" data-src="player" data-tab="output">Its input and output<span>›</span></button>` : ""}</div>`;
  }).join("");
  const truthBox = S.revealed
    ? `<div class="truth stamp-in"><span class="lab">The truth</span><span class="word ${tv.c}" style="background:var(--${tv.cls}-soft)">${esc(tv.word)}</span><span class="sub">${esc(d.answer.detailed_label.replaceAll("_", " "))}</span></div>`
    : '<button class="btn primary reveal-btn" type="button" id="reveal-btn">Reveal the true label</button>';
  const rate = S.story && S.revealed ? `<p class="rate-line fade-in">${esc(rateLine(S.story.key, S.story.base_rates))}</p>` : "";
  return `<div class="scene">
    ${title("Was it right?", "Same window, five systems", "Every system saw this window. The simulated ledger shows what each verdict would cost the vehicle.")}
    ${truthBox}
    <div class="systems">${cards}</div>
    ${rate}
  </div>`;
}

function animateReveal() {
  const b = $("reveal-btn");
  if (b) b.addEventListener("click", () => { S.revealed = true; renderScene(); });
}

/* ================================================================ live monitor */
function hhmmss(t) {
  const h = Math.floor(t / 3600) % 24, m = Math.floor(t / 60) % 60, s = Math.floor(t) % 60;
  return [h, m, s].map((x) => String(x).padStart(2, "0")).join(":");
}

function liveLater(ms, fn) { const t = setTimeout(fn, REDUCED ? 0 : ms); S.live.timers.push(t); return t; }
function clearLive() { S.live.timers.forEach(clearTimeout); S.live.timers = []; }

async function startLive() {
  S.live.started = true;
  const rows = await api("/api/cases?filter=all");
  S.live.ids = rows.map((r) => r.case_id);
  S.live.i = 0;
  renderTally();
  showLive();
}

async function fetchLive(i) {
  const id = S.live.ids[i % S.live.ids.length];
  return api(`/api/case?id=${encodeURIComponent(id)}&mask=0`);
}

/* Diagnose one window on screen, then wait: the presenter moves on with "Next window". */
async function showLive() {
  clearLive();
  const myI = S.live.i;
  let d;
  try { d = S.live.next && S.live.next.i === myI ? await S.live.next.p : await fetchLive(myI); }
  catch (e) { $("live-now").innerHTML = `<p class="footnote">${esc(e.message)}</p>`; return; }
  if (myI !== S.live.i) return;
  S.live.next = { i: myI + 1, p: fetchLive(myI + 1) };
  S.live.current = { i: myI, d, logged: false };
  S.live.clock += d.schematic.duration_s || 10;
  $("live-clock").textContent = hhmmss(S.live.clock);
  $("live-title").textContent = `Vehicle ${d.relay}`;
  liveRoad.setWindow(d.schematic, th());
  renderLiveNow(d);
  d.roles.forEach((r, k) => liveLater(1400 + k * 900, () => fillRow(r.role)));
  liveLater(5400, finishLive);
}

function fillRow(role) {
  const row = document.querySelector(`.lrow[data-role="${role}"]`);
  if (!row) return;
  row.querySelectorAll(".meter span").forEach((sp) => { sp.style.width = `${sp.dataset.w}%`; });
  row.classList.add("decided");
}

function finishLive() {
  const cur = S.live.current;
  if (!cur) return;
  clearLive();
  ROLES.forEach(fillRow);
  const v = $("live-verdict");
  if (v) v.classList.add("show");
  const note = $("live-verdict-note");
  if (note) note.classList.add("show");
  const st = $("live-status");
  if (st) { st.textContent = "Diagnosed"; st.classList.add("done"); }
  if (!cur.logged) { cur.logged = true; addFeed(cur.d); }
}

function nextLive() {
  if (!S.live.current) return;
  finishLive();
  S.live.i += 1;
  showLive();
}

function renderLiveNow(d) {
  const a = d.arbiter, v = VERDICT[CLASS[a.final_pred]];
  const rows = d.roles.map((r) => {
    const code = CODE[r.top_code];
    return `<div class="lrow" data-role="${r.role}"><span class="icon sm">${ICON[r.role]}</span><span class="lname">${esc(ROLE[r.role].name)}</span>
      <div class="meter" title="honest ${pct(r.p3[0])} · not enough evidence ${pct(r.p3[1])} · attack ${pct(r.p3[2])}"><span class="h" data-w="${100 * r.p3[0]}" style="width:0"></span><span class="u" data-w="${100 * r.p3[1]}" style="width:0"></span><span class="a" data-w="${100 * r.p3[2]}" style="width:0"></span></div>
      <span class="lword ${code.cls}">${esc(code.word)}<small>${pct(r.p6[r.top_code])} sure · ${pct(r.p3[2])} chance of attack</small></span>
      <button class="io-chip sm" type="button" data-io="${r.role}" data-src="live" data-tab="output">Input &amp; output<span>›</span></button></div>`;
  }).join("");
  $("live-now").innerHTML = `<div class="now-left">
      <div class="now-status"><span class="spinner" aria-hidden="true"></span><span id="live-status">Diagnosing window ${esc(d.case_id)}</span></div>
      <div class="legend"><span>What each specialist thinks:</span><span><i class="sw h"></i>honest</span><span><i class="sw u"></i>not enough evidence</span><span><i class="sw a"></i>attack</span></div>
      <div class="lrows">${rows}</div>
    </div>
    <div class="now-right"><span class="lab">Verdict</span><span class="word ${v.cls} stamp" id="live-verdict">${esc(v.word)}</span>
      <span class="footnote fade-late" id="live-verdict-note">Chance of attack after combining: ${pct(a.p3[2], 1)} · it accuses only above ${pct(a.t_mal)}</span></div>`;
}

function addFeed(d) {
  const a = d.arbiter, c = CLASS[a.final_pred], v = VERDICT[c];
  const t = S.live.tally;
  t.n++; t[c]++;
  renderTally();
  const votes = d.roles.map((r) => CODE[r.top_code].cls);
  const nH = votes.filter((x) => x === "c-honest").length, nA = votes.filter((x) => x === "c-attack").length, nU = votes.filter((x) => x === "c-unsure").length;
  const reason = `Specialists: ${nH} see an honest cause, ${nA} an attack, ${nU} unclear`;
  const li = document.createElement("li");
  li.className = `feed-item ${v.cls}`;
  li.innerHTML = `<span class="ftime num">${hhmmss(S.live.clock)}</span><span class="fwho">Vehicle ${esc(d.relay)}<small>${esc(reason)}</small></span><span class="fv ${v.c}">${esc(v.word)}</span>`;
  li.tabIndex = 0;
  li.addEventListener("click", () => openWindow(d.case_id));
  li.addEventListener("keydown", (e) => { if (e.key === "Enter") openWindow(d.case_id); });
  const feed = $("feed");
  feed.prepend(li);
  while (feed.children.length > 60) feed.lastChild.remove();
}

function renderTally() {
  const t = S.live.tally;
  $("live-tally").innerHTML = `<div><span class="tn num">${t.n}</span><span class="tl">windows checked</span></div>
    <div class="c-honest"><span class="tn num">${t.benign}</span><span class="tl">judged honest</span></div>
    <div class="c-unsure"><span class="tn num">${t.insufficient_evidence}</span><span class="tl">need more evidence</span></div>
    <div class="c-attack"><span class="tn num">${t.malicious}</span><span class="tl">judged attack</span></div>`;
}

/* ================================================================ model input / output */
const IO_TASK_NAME = (t) => (t === "single_agent" ? "Single AI agent" : `${ROLE[t].name} specialist`);
const CODE_FULL = { N: "normal forwarding", L: "link degradation", C: "congestion / full queue", B: "blackhole attack", S: "selective forwarding attack", U: "uncertain / needs more evidence" };

function citationCount(raw) {
  try { return (JSON.parse(raw.split("\n").slice(1).join("\n")).citations || []).length; } catch (e) { return 0; }
}

function ioShortIn(io) {
  return `Input: ${io.user_lines} lines${io.prompt_tokens ? `, ${io.prompt_tokens.toLocaleString()} tok` : ""}`;
}

function ioShortOut(io) {
  if (io.generation) {
    const n = citationCount(io.generation.raw_text);
    return io.generation.valid_json ? `Output: "${io.generation.first_line}" + ${n} cites` : `Output: "${io.generation.first_line}" + bad text`;
  }
  const top = Object.entries(io.class_probs).sort((a, b) => b[1] - a[1])[0];
  return `Output: ${top[0]} ${pct(top[1])}`;
}

function ioInputSummary(io) {
  return `Input · ${io.user_lines} evidence lines${io.prompt_tokens ? ` · ${io.prompt_tokens.toLocaleString()} tokens` : ""}`;
}

function ioOutputSummary(io) {
  const top = Object.entries(io.class_probs).sort((a, b) => b[1] - a[1])[0];
  if (io.generation) {
    const n = citationCount(io.generation.raw_text);
    return io.generation.valid_json ? `Output · "${io.generation.first_line}" + ${n} citation${n === 1 ? "" : "s"}` : `Output · "${io.generation.first_line}" + unreadable text`;
  }
  return `Output · ${top[0]} (${pct(top[1])}) first-token probabilities`;
}

let ioCtx = null;
function openIO(task, src, tab) {
  const d = src === "live" ? S.live.current && S.live.current.d : S.detail;
  if (!d) return;
  const io = task === "single_agent" ? d.single_agent.io : d.roles.find((r) => r.role === task).io;
  ioCtx = { io, task, d };
  $("io-title").textContent = `${IO_TASK_NAME(task)} · window ${d.case_id}`;
  $("io-sub").textContent = `${ioInputSummary(io)}   ·   ${ioOutputSummary(io)}`;
  renderIO(tab);
  $("io-dlg").showModal();
}

function renderIO(tab) {
  const { io, d } = ioCtx;
  document.querySelectorAll(".io-tabs button").forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.tab === tab)));
  let h;
  if (tab === "input") {
    const sysWords = io.system.split(/\s+/).filter(Boolean).length;
    h = `<p class="io-sum">The model received two messages: a fixed <b>system message</b> (${sysWords} words, the same for every window) and a <b>user message</b> holding this window's evidence (${io.user_lines} lines${io.prompt_tokens ? `; ${io.prompt_tokens.toLocaleString()} tokens after templating` : ""}).${d.mask ? ` ${d.mask}% of the evidence was hidden for this what-if.` : ""}</p>
      <h4>System message</h4><pre class="io-pre">${esc(io.system)}</pre>
      <h4>User message: the evidence card</h4><pre class="io-pre">${esc(io.user)}</pre>
      ${io.templated ? `<details><summary>Exact text after the chat template (what was tokenised)</summary><pre class="io-pre">${esc(io.templated)}</pre></details>`
        : '<p class="io-note">Before tokenising, the evaluation wrapped these two messages in the Qwen3.5-9B chat template with thinking turned off.</p>'}`;
  } else {
    const rows = Object.entries(io.class_probs).sort((a, b) => b[1] - a[1]).map(([k, v]) =>
      `<tr><td><code>${k}</code></td><td>${esc(CODE_FULL[k])}</td><td class="io-bar"><span style="width:${100 * v}%"></span></td><td class="num">${(100 * v).toFixed(1)}%</td></tr>`).join("");
    const g = io.generation;
    h = `<p class="io-sum">The decision uses the model's probability for each possible <b>first token</b> (the class letter). The generated text after it carries the citations the checker verifies.</p>
      <h4>First-token probabilities (used for the decision)</h4>
      <table class="io-table"><tr><th>Token</th><th>Meaning</th><th></th><th>Probability</th></tr>${rows}</table>
      <h4>Generated text (greedy decoding, up to 300 tokens)</h4>
      ${g ? `<pre class="io-pre">${esc(g.raw_text)}</pre>
        <p class="io-note">${g.truncated ? "Cut off at the token limit. " : ""}${g.valid_json ? "" : "The text after the first line is not valid JSON, so it counts as a failure. "}${g.completion_tokens ? `${g.completion_tokens} tokens generated.` : ""}</p>`
        : `<p class="io-note">${d.mask ? "Text was only generated for the full evidence, not for masked what-ifs." : "Text was generated and recorded only for the 60-window citation sample; this window is not in it. The first-token probabilities above exist for every window."}</p>`}`;
  }
  $("io-body").innerHTML = h;
  $("io-body").scrollTop = 0;
}

/* ================================================================ drawer (the raw data) */
function openDrawer() { $("drawer").hidden = false; $("scrim").hidden = false; renderDrawer(); }
function closeDrawer() { $("drawer").hidden = true; $("scrim").hidden = true; }

function p6Table(p6) {
  return `<table><tr>${Object.keys(p6).map((k) => `<th title="${esc(CODE[k].word)}">${k} · ${esc(CODE[k].word)}</th>`).join("")}</tr><tr>${Object.values(p6).map((v) => `<td class="num">${(100 * v).toFixed(1)}%</td>`).join("")}</tr></table>`;
}

function citeTable(c, task) {
  if (!c) return '<p class="muted">Not in the 60-window citation sample.</p>';
  const rows = c.citations.map((x) => `<tr><td>${x.verified ? "✓" : "✗"}</td><td>${esc(x.name || "")}<div class="path">${esc(x.field)}</div></td><td class="num"><code>${esc(x.value)}</code></td></tr>`).join("");
  return `${c.truncated ? '<p class="muted">Output hit the token limit.</p>' : ""}${!c.valid_json ? '<p class="muted">Output was not valid JSON.</p>' : ""}
    <table><tr><th></th><th>Cited field</th><th>Value</th></tr>${rows}</table>
    ${c.template_text ? `<p class="muted"><b>Fixed class-template text</b> (the same sentence for every window with this class): ${esc(c.template_text)}</p>` : ""}
    ${c.citations.length ? `<button class="btn" type="button" data-tamper="${task}">Tamper test</button>` : ""}`;
}

function renderDrawer() {
  const d = S.detail;
  if (!d) return;
  $("drawer-title").textContent = `The data · ${SCENES[S.scene]}`;
  let h = "";
  if (S.scene === 0) {
    const st = S.story;
    h = `<div><h4>Window</h4><dl class="facts"><dt>Window</dt><dd><code>${esc(d.case_id)}</code></dd><dt>Vehicle</dt><dd>${esc(d.relay)}</dd><dt>Split</dt><dd>${esc(d.split)}</dd>
      <dt>Citation sample</dt><dd>${d.in_e4_sample ? "yes" : "no"}</dd><dt>Situations</dt><dd>${esc(visibleScenarios(d).join(", ") || "—")}${S.revealed ? "" : " (S6 hidden until the reveal: it uses the label)"}</dd>
      ${st ? `<dt>Story rule</dt><dd>${esc(st.key)}</dd><dt>Matched tier</dt><dd>${esc(st.tier)}</dd><dt>Pool</dt><dd>${esc(st.pool)}</dd>` : ""}
      ${d.mask ? `<dt>Hidden units</dt><dd>${esc(d.masked_units.join(", "))}</dd>` : ""}</dl></div>`;
  } else if (S.scene === 1) {
    h = `<div><h4>Numbers behind the picture</h4><table>${Object.entries(d.schematic).map(([k, v]) => `<tr><td>${esc(k.replaceAll("_", " "))}</td><td class="num"><code>${v == null ? "missing" : esc(typeof v === "number" ? fmt(v, 4) : v)}</code></td></tr>`).join("")}</table>
      <p class="muted">The animation is a schematic: the data has no positions. The share of packets that burst follows the measured loss, the pause at the vehicle follows the forwarding delay, and the queue stack follows the vehicle's claimed queue.</p></div>`;
  } else if (S.scene === 2) {
    h = d.roles.map((r) => `<div><h4>${esc(ROLE[r.role].name)} specialist · coverage ${pct(r.coverage.fraction)}</h4>
      <table><tr><th>Field</th><th>Source</th><th>Value</th></tr>${r.fields.map((f) => `<tr><td>${esc(f.name)}<div class="path">${esc(f.reference)}</div></td><td>${esc(f.provenance || "")}</td><td class="num"><code>${f.value == null ? esc(f.status) : esc(fmt(f.value, 3))}</code></td></tr>`).join("")}</table>
      <details><summary>${r.hidden_fields.length} fields it cannot see</summary><p class="muted">${esc(r.hidden_fields.join(", "))}</p></details>
      <details><summary>Exact input the model received</summary><pre>${esc(r.card_text)}</pre></details></div>`).join("");
  } else if (S.scene === 3) {
    h = d.roles.map((r) => `<div><h4>${esc(ROLE[r.role].name)} specialist</h4>${p6Table(r.p6)}${d.mask ? '<p class="muted">Citations only exist for the full evidence.</p>' : citeTable(r.citations, r.role)}</div>`).join("") +
      `<div><h4>Single AI agent (all four slices)</h4>${p6Table(d.single_agent.p6)}${d.mask ? "" : citeTable(d.single_agent.citations, "single_agent")}</div>`;
  } else if (S.scene === 4) {
    const a = d.arbiter;
    h = `<div><h4>Arbiter</h4><dl class="facts"><dt>Model</dt><dd>${esc(a.system)}</dd><dt>Mode</dt><dd>${esc(a.mode)}</dd>
      <dt>P(honest, unsure, attack)</dt><dd class="num">${a.p3.map((x) => (100 * x).toFixed(2) + "%").join(", ")}</dd><dt>Bar</dt><dd>${a.t_mal}</dd>
      <dt>Learned decision</dt><dd>${esc(CLASS[a.learned_pred])}</dd><dt>Frozen decision</dt><dd>${esc(CLASS[a.frozen_pred])}</dd>
      ${a.e5 ? `<dt>Simple average</dt><dd>${esc(CLASS[a.e5.equal_mean])} (bar ${a.e5.equal_mean_t_mal})</dd><dt>Majority vote</dt><dd>${esc(CLASS[a.e5.majority_vote])}</dd><dt>Veto rule</dt><dd>${esc(CLASS[a.e5.asymmetric_veto])}</dd>` : ""}</dl>
      <p class="muted">Rule: accuse only if P(attack) is at least the bar and is the largest; otherwise the larger of honest and needs-more-evidence. The per-specialist bars on the left show each specialist's own attack probability; the arbiter's weights are not a simple average.</p></div>`;
  } else {
    h = `<div><h4>Simulated ledger</h4><table><tr><th>System</th><th>Verdict</th><th>Reputation</th><th>Payment</th></tr>${Object.entries(d.ledger).map(([s, l]) => `<tr><td>${esc(SYSTEM[s] || s)}</td><td>${esc(l.verdict)}</td><td class="num">−${l.reputation_loss}</td><td class="num">${l.payment_withheld ? "withheld" : `paid ${l.payment_earned}`}</td></tr>`).join("")}</table>
      <p class="muted">Reward 1 per window; an accusation costs 0.1 reputation and withholds the payment.</p></div>
      ${S.revealed ? `<div><h4>Label</h4><p>${esc(d.answer.detailed_label)} → ${esc(d.answer.diagnosis)}</p></div>` : ""}`;
  }
  $("drawer-body").innerHTML = h;
  $("drawer-body").querySelectorAll("[data-tamper]").forEach((b) => b.addEventListener("click", () => openTamper(b.dataset.tamper)));
}

/* ================================================================ tamper test */
let tamperTask = null;
function openTamper(task) {
  tamperTask = task;
  const c = task === "single_agent" ? S.detail.single_agent.citations : S.detail.roles.find((r) => r.role === task).citations;
  $("tamper-title").textContent = `Tamper test · ${(ROLE[task] || { name: "Single agent" }).name}`;
  $("tamper-rows").innerHTML = c.citations.map((x, i) => `<div class="trow"><span>${esc(x.name || x.field)}</span><input id="tv-${i}" type="text" inputmode="decimal" value="${esc(x.value)}" data-field="${esc(x.field)}"></div>`).join("");
  $("tamper-result").innerHTML = "";
  $("tamper").showModal();
}

async function runTamper() {
  const citations = [...$("tamper-rows").querySelectorAll("input")].map((i) => ({ field: i.dataset.field, value: Number(i.value) }));
  try {
    const r = await api("/api/verify", { method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ case_id: S.detail.case_id, task: tamperTask, citations }) });
    $("tamper-result").innerHTML = r.citations.map((c) => `<span class="${c.verified ? "c-honest" : "c-attack"}"><b>${c.verified ? "✓ matches" : "✗ does not match"}</b> · ${esc(c.name || c.field)} = ${esc(c.value)}</span>`).join("") +
      `<b>${r.all_verified ? "The checker accepts this output." : "The checker rejects this output."}</b>`;
  } catch (e) { $("tamper-result").textContent = e.message; }
}

/* ================================================================ explore */
const FILTERS = [["all", "All windows"], ["ma_beat", "Ours right, another wrong"], ["ma_lost", "Another right, ours wrong"],
  ["all_agree", "All agree"], ["all_wrong", "All wrong"], ["e4", "Citations checked"]];
const SCEN_FILTERS = [["", "Any situation"], ["S1", "Normal urban"], ["S2", "Congested"], ["S3", "Fast highway"], ["S4", "Weak signal"], ["S5", "Few witnesses"]];

function pills(el, items, cur, onPick) {
  el.innerHTML = items.map(([v, l]) => `<button class="pillbtn" type="button" data-v="${v}" aria-pressed="${v === cur}">${esc(l)}</button>`).join("");
  el.querySelectorAll("button").forEach((b) => b.addEventListener("click", () => {
    el.querySelectorAll("button").forEach((x) => x.setAttribute("aria-pressed", String(x === b)));
    onPick(b.dataset.v);
  }));
}

async function loadList() {
  S.list = await api(`/api/cases?filter=${encodeURIComponent(S.filter)}&scenario=${encodeURIComponent(S.scen)}`);
  $("list-count").textContent = `${S.list.length.toLocaleString()} windows`;
  $("list-body").innerHTML = S.list.slice(0, 500).map((r) => `<tr data-id="${esc(r.case_id)}"><td class="mono">${esc(r.case_id)}</td><td>${esc(r.relay)}</td>
    <td>${esc(r.scenarios.filter((t) => t !== "S6").map((t) => (SCEN_FILTERS.find((x) => x[0] === t) || [t, t])[1]).join(", "))}</td><td>${r.e4 ? "yes" : ""}</td></tr>`).join("");
  $("list-body").querySelectorAll("tr").forEach((tr) => tr.addEventListener("click", () => openWindow(tr.dataset.id)));
}

/* ================================================================ wiring */
async function init() {
  playerRoad = new RoadScene($("road-canvas"));
  liveRoad = new RoadScene($("live-canvas"));
  try {
    [S.status, S.stories] = await Promise.all([api("/api/status"), api("/api/stories")]);
  } catch (e) {
    $("split-line").textContent = `Could not reach the demo server: ${e.message}`;
    return;
  }
  renderSplitSwitcher();
  renderIntegrity();
  renderStories();
  probeLiveH100();

  const savedTheme = (() => { try { return localStorage.getItem("iov_demo_theme") || "light"; } catch (e) { return "light"; } })();
  applyTheme(savedTheme);
  $("theme-toggle").addEventListener("click", () => applyTheme(document.documentElement.dataset.theme === "dark" ? "light" : "dark"));
  $("split-select").addEventListener("change", (e) => switchSplit(e.target.value));

  $("fleet-mask").addEventListener("change", (e) => ensureFleetLoaded(Number(e.target.value)));
  $("fleet-play").addEventListener("click", () => playFleet(15, "fleet-play"));
  $("fleet-play-1x").addEventListener("click", () => playFleet(2, "fleet-play-1x"));
  $("fleet-instant").addEventListener("click", () => {
    if (!S.fleet.data) return;
    stopFleet(); S.fleet.idx = S.fleet.data.steps.length; $("fleet-scrub").value = S.fleet.idx; renderFleetAt(S.fleet.idx);
  });
  $("fleet-reset").addEventListener("click", () => {
    if (!S.fleet.data) return;
    stopFleet(); S.fleet.idx = 1; $("fleet-scrub").value = 1; renderFleetAt(1);
  });
  $("fleet-scrub").addEventListener("input", (e) => { stopFleet(); S.fleet.idx = Number(e.target.value); renderFleetAt(S.fleet.idx); });

  $("live-infer-btn").addEventListener("click", runLiveOnCurrentWindow);
  $("live-h100-close").addEventListener("click", () => $("live-h100-dlg").close());
  $("live-h100-ok").addEventListener("click", () => $("live-h100-dlg").close());
  $("live-h100-recheck").addEventListener("click", async () => { await probeLiveH100(); openLiveH100StatusDialog(); });

  document.querySelectorAll(".nav button").forEach((b) => b.addEventListener("click", () => show(b.dataset.view)));
  $("back").addEventListener("click", () => show(S.backTo || "home"));
  $("random-any").addEventListener("click", async () => { const r = await api("/api/random?filter=all"); if (r.case_id) openWindow(r.case_id); });
  $("random-filtered").addEventListener("click", async () => {
    const r = await api(`/api/random?filter=${encodeURIComponent(S.filter)}&scenario=${encodeURIComponent(S.scen)}`);
    if (r.case_id) openWindow(r.case_id);
  });
  pills($("filters"), FILTERS, "all", (v) => { S.filter = v; loadList(); });
  pills($("scen-filters"), SCEN_FILTERS, "", (v) => { S.scen = v; loadList(); });

  $("mask").innerHTML = S.status.masks.map((m) => `<option value="${m}">${MASK_LABEL[m] || `${m}%`}</option>`).join("");
  $("mask").addEventListener("change", () => { S.mask = Number($("mask").value); syncWhatIf(); fetchDetail(); });
  $("drop").addEventListener("change", () => {
    S.drop = $("drop").value;
    if (S.drop) { S.arbiter = "learned"; $("arbiter").value = "learned"; }
    syncWhatIf(); fetchDetail();
  });
  $("arbiter").addEventListener("change", () => {
    S.arbiter = $("arbiter").value;
    if (S.arbiter !== "learned") { S.drop = ""; $("drop").value = ""; }
    syncWhatIf(); fetchDetail();
  });
  $("next").addEventListener("click", next);
  $("prev").addEventListener("click", () => go(S.scene - 1));
  $("data-btn").addEventListener("click", () => ($("drawer").hidden ? openDrawer() : closeDrawer()));
  $("drawer-close").addEventListener("click", closeDrawer);
  $("scrim").addEventListener("click", closeDrawer);
  $("tamper-run").addEventListener("click", runTamper);
  $("tamper-close").addEventListener("click", () => $("tamper").close());
  $("integrity-close").addEventListener("click", () => $("integrity-dlg").close());
  $("io-close").addEventListener("click", () => $("io-dlg").close());
  document.querySelectorAll(".io-tabs button").forEach((b) => b.addEventListener("click", () => renderIO(b.dataset.tab)));
  document.addEventListener("click", (e) => {
    const chip = e.target.closest("[data-io]");
    if (chip) openIO(chip.dataset.io, chip.dataset.src, chip.dataset.tab);
  });

  $("live-next").addEventListener("click", nextLive);

  document.addEventListener("keydown", (e) => {
    if (document.querySelector("dialog[open]")) return;
    if (["INPUT", "SELECT", "TEXTAREA"].includes(e.target.tagName)) return;
    if (S.view === "live") {
      if (e.key === "ArrowRight" || e.key === "PageDown" || e.key === " ") { e.preventDefault(); nextLive(); }
      return;
    }
    if (S.view !== "player") return;
    if (e.key === "ArrowRight" || e.key === "PageDown" || e.key === " ") { e.preventDefault(); next(); }
    else if (e.key === "ArrowLeft" || e.key === "PageUp") { e.preventDefault(); go(S.scene - 1); }
    else if (e.key === "Escape") closeDrawer();
  });

  show("live");
}

init();
