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
  liveMode: false,
  live: { ids: [], i: 0, current: null, timers: [], next: null, showTruth: true, revealThis: false, reqSeq: 0 } };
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
  for (const v of ["live", "home", "explore", "player"]) $(`view-${v}`).hidden = v !== view;
  document.querySelectorAll(".nav button").forEach((b) => b.setAttribute("aria-current", b.dataset.view === view ? "page" : "false"));
  if (view === "live") { liveRoad.resize(); liveRoad.start(); if (!S.live.started) startLive(); else finishLive(); }
  else { clearLive(); liveRoad.stop(); }
  if (view === "player") { playerRoad.resize(); playerRoad.start(); } else { playerRoad.stop(); clearTimers(); }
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
  clearLive(); clearTimers();
  S.status = await api("/api/switch_split", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ split }),
  });
  S.stories = await api("/api/stories");
  S.list = [];
  S.live = { ids: [], i: 0, current: null, timers: [], next: null, started: false, showTruth: S.live.showTruth, revealThis: false, reqSeq: (S.live.reqSeq || 0) + 1 };
  renderSplitSwitcher();
  renderIntegrity();
  renderStories();
  syncMaskControl();
  if (S.view === "player") show("home");
  else if (S.view === "live") startLive();
  else if (S.view === "explore") loadList();
}

/* ================================================================ live H100 status & inference */
async function probeLiveH100() {
  const wasConnected = Boolean(S.liveH100 && S.liveH100.connected);
  try {
    S.liveH100 = await api("/api/live_status");
  } catch (e) {
    S.liveH100 = { configured: false, connected: false, health: null, error: e.message };
  }
  if (S.liveH100.connected && !wasConnected) {
    S.liveMode = true;
  } else if (!S.liveH100.connected) {
    S.liveMode = false;
  }
  renderLiveH100Chip();
  syncLiveEyebrow();
  if (S.liveMode && S.view === "live" && S.live.current && !S.live.current.d.liveMeta) {
    showLive();
  }
}

function setLiveMode(on) {
  if (on && !S.liveH100.connected) {
    openLiveH100StatusDialog();
    return;
  }
  S.liveMode = Boolean(on);
  renderLiveH100Chip();
  syncLiveEyebrow();
  if (S.view === "live" && S.live.started) showLive();
  else if (S.view === "player" && S.detail) fetchDetail();
}

function syncMaskControl() {
  const masks = (S.status && S.status.masks) || [0];
  $("mask").innerHTML = masks.map((m) => `<option value="${m}">${MASK_LABEL[m] || `${m}%`}</option>`).join("");
  const wrap = $("mask-wrap");
  if (wrap) wrap.hidden = masks.length <= 1;
}

function syncLiveEyebrow() {
  const eb = $("live-eyebrow");
  if (!eb) return;
  if (S.liveMode && S.liveH100.connected) {
    const gpu = (S.liveH100.health && S.liveH100.health.gpu) || "H100 GPU";
    eb.innerHTML = `<span class="live-dot"></span>Live GPU inference · Qwen3.5-9B + 4 LoRA adapters (${esc(gpu)})`;
  } else {
    eb.textContent = "Window replay · saved test run";
  }
}

function renderLiveH100Chip() {
  const lh = S.liveH100;
  const host = $("live-h100-chip");
  if (lh.connected) {
    const gpu = (lh.health && lh.health.gpu) || "H100";
    host.innerHTML = `<div class="mode-pill" role="group" aria-label="Inference mode">
      <button type="button" id="mode-offline-btn" aria-pressed="${!S.liveMode}" title="Replay saved test outputs locally on CPU">Offline replay</button>
      <button type="button" id="mode-live-btn" class="live-on" aria-pressed="${S.liveMode}" title="Run Qwen3.5-9B + 4 LoRA adapters live on ${esc(gpu)}"><span class="live-dot"></span>Live H100</button>
    </div>`;
    $("mode-offline-btn").addEventListener("click", () => setLiveMode(false));
    $("mode-live-btn").addEventListener("click", () => setLiveMode(true));
  } else {
    host.innerHTML = `<button class="chip plain" type="button" id="live-h100-status-btn" title="Running offline replay (click for H100 live setup)"><span class="dot"></span>Offline replay</button>`;
    $("live-h100-status-btn").addEventListener("click", openLiveH100StatusDialog);
  }
  const btn = $("live-infer-btn");
  if (btn) {
    btn.disabled = !lh.connected;
    btn.textContent = S.liveMode ? "Re-run Live on H100" : "Run Live on H100";
    btn.title = lh.connected
      ? "Run Qwen3.5-9B + LoRA adapters live on H100 (~0.4s) and update this window"
      : "Live H100 server not connected (click 'Offline replay' in the top bar for tunnel command)";
  }
  const newBtn = $("new-window-btn");
  if (newBtn) {
    newBtn.title = lh.connected
      ? "Build a brand-new custom window and diagnose it live on H100 (~0.3 s)"
      : "Requires Live H100 connection to diagnose brand-new custom windows";
  }
}

function applyLiveOverlay(d, res) {
  for (const r of d.roles) {
    const t = res.tasks[r.role];
    if (!t) continue;
    r.p6 = t.probs;
    r.p3 = t.p3;
    r.top_code = Object.entries(t.probs).sort((a, b) => b[1] - a[1])[0][0];
    r.io.class_probs = t.probs;
    r.io.live = true;
    r.live_max_dp = t.max_abs_dp_vs_frozen;
  }
  if (res.tasks.single_agent && d.single_agent) {
    const st = res.tasks.single_agent;
    d.single_agent.p6 = st.probs;
    d.single_agent.p3 = st.p3;
    d.single_agent.io.class_probs = st.probs;
    d.single_agent.io.live = true;
  }
  if (res.arbiter) {
    d.arbiter.p3 = res.arbiter.p3_live;
    if (d.arbiter.mode === "learned" && !d.arbiter.dropped_role) {
      d.arbiter.final_pred = res.arbiter.live_pred;
      d.arbiter.learned_pred = res.arbiter.live_pred;
    }
  }
  d.liveMeta = {
    gpu: res.gpu,
    elapsed_s: res.elapsed_s,
    matches_frozen: res.reproduction_check.matches_frozen,
    decision_matches: res.reproduction_check.decision_matches_frozen,
    max_abs_dp_arbiter: res.reproduction_check.max_abs_dp_arbiter,
  };
}

function openLiveH100StatusDialog() {
  const lh = S.liveH100;
  $("live-h100-title").textContent = lh.connected ? "Live H100 Server Connected" : "Live H100 Mode (Optional Bonus)";
  $("live-h100-sub").textContent = lh.connected ? "1-GPU Slurm inference backend reachable over SSH tunnel" : "Currently running 100% offline from saved test outputs";
  if (lh.connected && lh.health) {
    const h = lh.health;
    $("live-h100-body").innerHTML = `
      <div class="repro-banner ok">✓ Connected to ${esc(h.gpu || "H100 GPU")} · ${esc(h.model_id)} (seed ${esc(h.seed)}, 5 adapters SHA-verified)</div>
      <dl class="facts">
        <dt>Manifest matches bundle</dt><dd>${lh.manifest_matches_bundle ? "✓ Exact SHA-256 match" : "✗ Manifest differs"}</dd>
        <dt>Adapters resident</dt><dd>${esc((h.tasks || []).join(", "))}</dd>
        <dt>How to use</dt><dd>Toggle <b>Live H100</b> in the top bar to run every Replay window live on the GPU (~0.3s), or click <b>Generate live on H100</b> inside any specialist's Output tab for live citation verification.</dd>
      </dl>`;
  } else {
    $("live-h100-body").innerHTML = `
      <div class="repro-banner info">Running in Offline Mode — all tabs, stories, ablations, E2 masking, and verifier tamper tests work locally with zero GPU/network risk.</div>
      <p class="io-sum">To enable optional <b>Live H100 inference</b> on university Wi-Fi (runs strictly inside a 1-GPU Slurm allocation):</p>
      <h4>1. Start the 1-GPU Slurm worker on the cluster</h4>
      <pre class="io-pre">sbatch scripts/slurm_demo_live_h100.sh</pre>
      <h4>2. Open SSH port-forward from your laptop (use the compute node printed in the job log)</h4>
      <pre class="io-pre">ssh -N -L 8001:&lt;COMPUTE_NODE&gt;:8001 &lt;USER&gt;@&lt;CLUSTER_LOGIN&gt;</pre>
      <p class="io-note">Then click <b>Recheck H100 connection</b> below. Last probe: ${esc(lh.error || "not connected")}.</p>`;
  }
  $("live-h100-dlg").showModal();
}

async function runLiveInPlayer() {
  if (!S.detail || !S.liveH100.connected) return;
  const btn = $("live-infer-btn");
  const prevTxt = btn.textContent;
  btn.disabled = true;
  btn.textContent = "Running on H100…";
  try {
    const res = await api("/api/live_infer", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ case_id: S.detail.case_id, mask: S.mask, split: S.status && S.status.split, generate: false }),
    });
    applyLiveOverlay(S.detail, res);
    renderScene();
    btn.textContent = `✓ Live ${res.elapsed_s.toFixed(2)}s`;
    setTimeout(() => { btn.textContent = S.liveMode ? "Re-run Live on H100" : "Run Live on H100"; }, 2500);
  } catch (e) {
    btn.textContent = prevTxt;
    openLiveH100StatusDialog();
  } finally {
    btn.disabled = !S.liveH100.connected;
  }
}

/* ================================================================ header */
function renderIntegrity() {
  const s = S.status;
  const multi = (s.available_splits || []).length > 1;
  $("split-line").textContent = multi
    ? `${s.n_relays} vehicles`
    : `${s.split.replace("_", " ")} · ${s.n_windows.toLocaleString()} windows · ${s.n_relays} vehicles`;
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
  $("back").textContent = story ? "← Stories" : S.view === "live" ? "← Replay" : "← Explore";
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
  if (role === "mobility") return [reading("Speed", s.speed_mean == null ? null : `${Math.round(s.speed_mean * 3.6)} km/h (${fmt(s.speed_mean, 0)} m/s)`, "adv", 0, lane), reading("Heading change", s.heading_change == null ? null : `${fmt(s.heading_change, 0)}°`, "adv", 1, lane), reading("Route changes seen", s.route_changes == null ? null : String(s.route_changes), "measured", 2, lane)];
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
    ? (a.learned_pred === a.frozen_pred ? '<span class="small-ok">✓ Recomputed live; matches saved decision</span>' : '<span class="small-bad">✗ Differs from saved decision</span>')
    : "";
  const inputs = d.roles.map((r, i) => `<div class="input${r.dropped ? " off" : ""}" style="--i:${i}" title="${esc(ROLE[r.role].name)} specialist: ${pct(r.p3[2])} chance of attack"><span class="iname">${esc(ROLE[r.role].name)}</span>
      <span class="imeter"><span style="width:${100 * r.p3[2]}%"></span></span><span class="ival num">${pct(r.p3[2])}</span></div>`).join("");
  return `<div class="scene">
    ${title("Decision", "The logistic arbiter combines the four specialists", "A multinomial logistic regression classifier (trained on held-out calibration relays) weighs all four specialists' probabilities — not a simple majority vote. It accuses only when combined Attack probability reaches the bar and is the highest outcome.")}
    <div class="decision">
      <div class="inputs"><span class="lab">Each specialist's attack prob</span>${inputs}</div>
      <svg class="flow" viewBox="0 0 60 200" preserveAspectRatio="none" aria-hidden="true">
        <path d="M0 30 C 35 30, 25 100, 60 100"/><path d="M0 80 C 35 80, 25 100, 60 100"/><path d="M0 125 C 35 125, 25 100, 60 100"/><path d="M0 170 C 35 170, 25 100, 60 100"/>
      </svg>
      <div class="gauge-wrap">
        <div class="meter-legend"><span>Combined: honest <b>${pct(a.p3[0])}</b></span><span>unsure <b>${pct(a.p3[1])}</b></span><span>attack <b>${pct(a.p3[2])}</b></span></div>
        <div class="gauge-label"><span>Attack probability vs. ${pct(a.t_mal)} accusation bar</span><span class="num" id="pm">0%</span></div>
        <div class="gauge"><div class="line" style="left:${100 * a.t_mal}%"><span>accuses ≥ ${pct(a.t_mal)}</span></div><div class="needle" id="needle" style="left:0%"></div></div>
        <div class="gauge-scale"><span>0% (safe)</span><span>100% (attack)</span></div>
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

/* ================================================================ window replay */
function liveLater(ms, fn) { const t = setTimeout(fn, REDUCED ? 0 : ms); S.live.timers.push(t); return t; }
function clearLive() { S.live.timers.forEach(clearTimeout); S.live.timers = []; }

async function startLive() {
  S.live.started = true;
  const rows = await api("/api/cases?filter=all");
  S.live.ids = rows.map((r) => r.case_id);
  S.live.i = 0;
  showLive();
}

async function fetchLive(i) {
  const n = S.live.ids.length;
  const idx = ((i % n) + n) % n;
  const id = S.live.ids[idx];
  const sp = S.status && S.status.split ? `&split=${encodeURIComponent(S.status.split)}` : "";
  return api(`/api/case?id=${encodeURIComponent(id)}&mask=0${sp}`);
}

/* Replay one recorded window on screen (live on H100 when Live mode is active). */
async function showLive() {
  clearLive();
  const n = S.live.ids.length;
  if (!n) return;
  const myI = ((S.live.i % n) + n) % n;
  S.live.i = myI;
  S.live.revealThis = false;
  const seq = (S.live.reqSeq = (S.live.reqSeq || 0) + 1);
  const sp = S.status && S.status.split;
  let d;
  try { d = (S.live.next && S.live.next.i === myI && S.live.next.sp === sp ? await S.live.next.p : null) || await fetchLive(myI); }
  catch (e) { $("live-now").innerHTML = `<p class="footnote">${esc(e.message)}</p>`; return; }
  if (!d || seq !== S.live.reqSeq || (S.status && S.status.split !== sp)) return;
  const nextI = (myI + 1) % n;
  S.live.next = { i: nextI, sp, p: fetchLive(nextI).catch(() => null) };
  S.live.current = { i: myI, d };
  $("live-pos").textContent = `${myI + 1} / ${n.toLocaleString()}`;
  $("live-title").textContent = `Vehicle ${d.relay} · ${d.case_id}`;
  liveRoad.setWindow(d.schematic, th());
  syncLiveEyebrow();

  if (S.liveMode && S.liveH100.connected) {
    renderLiveNow(d, true);
    try {
      const liveRes = await api("/api/live_infer", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ case_id: d.case_id, mask: 0, split: sp, generate: false, tasks: ROLES }),
      });
      if (seq !== S.live.reqSeq) return;
      applyLiveOverlay(d, liveRes);
      renderLiveNow(d, false);
      liveLater(40, () => ROLES.forEach(fillRow));
      liveLater(160, fillCombine);
      liveLater(340, finishLive);
    } catch (e) {
      if (seq !== S.live.reqSeq) return;
      d.liveError = e.message;
      renderLiveNow(d, false);
      d.roles.forEach((r, k) => liveLater(140 + k * 120, () => fillRow(r.role)));
      liveLater(580, fillCombine);
      liveLater(880, finishLive);
    }
    return;
  }

  renderLiveNow(d, false);
  d.roles.forEach((r, k) => liveLater(140 + k * 120, () => fillRow(r.role)));
  liveLater(580, fillCombine);
  liveLater(880, finishLive);
}

function fillRow(role) {
  const row = document.querySelector(`.lrow[data-role="${role}"]`);
  if (!row) return;
  row.querySelectorAll(".meter span").forEach((sp) => { sp.style.width = `${sp.dataset.w}%`; });
  row.classList.add("decided");
}

function fillCombine() {
  const cur = S.live.current;
  if (!cur) return;
  const a = cur.d.arbiter;
  const cm = $("live-comb-meter");
  if (cm) cm.querySelectorAll("span").forEach((sp) => { sp.style.width = `${sp.dataset.w}%`; });
  const needle = $("live-needle");
  if (needle) needle.style.left = `${100 * a.p3[2]}%`;
  const pm = $("live-pm");
  if (pm) pm.textContent = pct(a.p3[2], 1);
}

function finishLive() {
  const cur = S.live.current;
  if (!cur) return;
  clearLive();
  ROLES.forEach(fillRow);
  fillCombine();
  const v = $("live-verdict");
  if (v) v.classList.add("show");
  const tb = $("live-truth-box");
  if (tb) tb.classList.add("show");
  const why = $("live-comb-why");
  if (why) why.classList.add("show");
  const bar = document.querySelector(".now-status");
  if (bar) bar.classList.add("done");
  const st = $("live-status");
  if (st) {
    const lm = cur.d.liveMeta;
    if (lm) {
      if (lm.custom) {
        st.textContent = `Custom window · Live on ${lm.gpu} in ${lm.elapsed_s.toFixed(2)} s`;
      } else {
        const mTxt = lm.decision_matches ? "matches saved verdict" : "differs from saved verdict";
        st.textContent = `Live on ${lm.gpu} in ${lm.elapsed_s.toFixed(2)} s · ${mTxt} (max |Δp| ${lm.max_abs_dp_arbiter.toFixed(3)})`;
      }
    } else if (cur.d.liveError) {
      st.textContent = `Live H100 unavailable (${cur.d.liveError}) · showing saved replay`;
    } else {
      st.textContent = `Diagnosed ${cur.d.case_id} · measured H100 forward time 0.19 s`;
    }
  }
}

function nextLive() {
  if (!S.live.ids.length) return;
  S.live.i = (S.live.i + 1) % S.live.ids.length;
  showLive();
}

function prevLive() {
  if (!S.live.ids.length) return;
  S.live.i = (S.live.i - 1 + S.live.ids.length) % S.live.ids.length;
  showLive();
}

function renderLiveTruthHtml(d) {
  if (d.custom || !d.answer) {
    return `<span class="lab">Ground truth</span><span class="truth-detail">Brand-new custom window (unlabeled)</span><button class="btn" type="button" id="live-edit-custom">Edit inputs</button>`;
  }
  const a = d.arbiter;
  const predCls = CLASS[a.final_pred];
  const truth = d.answer.diagnosis;
  const tv = VERDICT[truth];
  const right = predCls === truth;
  if (!S.live.showTruth && !S.live.revealThis) {
    return `<span class="lab">True label</span><button class="btn" type="button" id="live-reveal-one">Reveal true label</button>`;
  }
  return `<span class="lab">True label</span>
    <div class="truth-row">
      <span class="truth-pill ${tv.cls}">${esc(tv.word)}</span>
      <span class="truth-match ${right ? "ok" : "no"}">${right ? "✓ Correct" : "✗ Wrong"}</span>
    </div>
    <span class="truth-detail">${esc(d.answer.detailed_label.replaceAll("_", " "))}</span>`;
}

function refreshLiveTruthBox() {
  const cur = S.live.current;
  const box = $("live-truth-box");
  if (!cur || !box) return;
  box.innerHTML = renderLiveTruthHtml(cur.d);
  const btn = $("live-reveal-one");
  if (btn) btn.addEventListener("click", () => { S.live.revealThis = true; refreshLiveTruthBox(); });
  const editBtn = $("live-edit-custom");
  if (editBtn) editBtn.addEventListener("click", openCustomDialog);
}

function renderLiveNow(d, awaitingGpu = false) {
  const a = d.arbiter, pm = a.p3[2], v = VERDICT[CLASS[a.final_pred]];
  let why;
  if (a.final_pred === 2) why = `${pct(pm, 1)} ≥ ${pct(a.t_mal)} bar and top class → Accuses.`;
  else if (pm >= a.t_mal) why = `${pct(pm, 1)} ≥ ${pct(a.t_mal)} bar, but another class is higher → Does not accuse.`;
  else why = `${pct(pm, 1)} < ${pct(a.t_mal)} bar → Safe; picks top of Honest (${pct(a.p3[0])}) / Unsure (${pct(a.p3[1])}).`;
  const gpuName = (S.liveH100.health && S.liveH100.health.gpu) || "H100 GPU";
  const statusMsg = awaitingGpu ? `Running 4 specialists live on ${gpuName}…` : `Replaying window ${d.case_id}`;
  const rows = d.roles.map((r) => {
    const code = CODE[r.top_code];
    return `<div class="lrow" data-role="${r.role}"><span class="icon sm">${ICON[r.role]}</span><span class="lname">${esc(ROLE[r.role].name)}</span>
      <div class="meter" title="honest ${pct(r.p3[0])} · not enough evidence ${pct(r.p3[1])} · attack ${pct(r.p3[2])}"><span class="h" data-w="${100 * r.p3[0]}" style="width:0"></span><span class="u" data-w="${100 * r.p3[1]}" style="width:0"></span><span class="a" data-w="${100 * r.p3[2]}" style="width:0"></span></div>
      <span class="lword ${code.cls}">${esc(code.word)}<small>${pct(r.p6[r.top_code])} sure · ${pct(r.p3[2])} attack</small></span>
      <button class="io-chip sm" type="button" data-io="${r.role}" data-src="live" data-tab="output">Input &amp; output<span>›</span></button></div>`;
  }).join("");
  $("live-now").innerHTML = `<div class="now-left">
      <div class="now-status"><span class="spinner" aria-hidden="true"></span><span class="check-ok" aria-hidden="true">✓</span><span id="live-status">${esc(statusMsg)}</span></div>
      <div class="legend"><span>4 isolated specialists:</span><span><i class="sw h"></i>honest</span><span><i class="sw u"></i>not enough evidence</span><span><i class="sw a"></i>attack</span></div>
      <div class="lrows">${rows}</div>
    </div>
    <svg class="flow" viewBox="0 0 60 158" preserveAspectRatio="none" aria-hidden="true">
      <path d="M0 17 C 34 17, 26 79, 60 79"/><path d="M0 58 C 34 58, 26 79, 60 79"/><path d="M0 99 C 34 99, 26 79, 60 79"/><path d="M0 141 C 34 141, 26 79, 60 79"/>
    </svg>
    <div class="now-combine">
      <span class="lab">Logistic Arbiter</span>
      <span class="comb-sub">Multinomial logistic regression combining all 4 specialists (not majority vote)</span>
      <div class="meter" id="live-comb-meter" title="Combined: honest ${pct(a.p3[0], 1)} · unsure ${pct(a.p3[1], 1)} · attack ${pct(a.p3[2], 1)}">
        <span class="h" data-w="${100 * a.p3[0]}" style="width:0"></span><span class="u" data-w="${100 * a.p3[1]}" style="width:0"></span><span class="a" data-w="${100 * a.p3[2]}" style="width:0"></span>
      </div>
      <div class="meter-legend"><span>honest <b>${pct(a.p3[0])}</b></span><span>unsure <b>${pct(a.p3[1])}</b></span><span>attack <b>${pct(a.p3[2])}</b></span></div>
      <div class="gauge-label"><span>Attack prob vs. ${pct(a.t_mal)} bar</span><span class="num" id="live-pm">0%</span></div>
      <div class="gauge"><div class="line" style="left:${100 * a.t_mal}%"><span>accuses ≥ ${pct(a.t_mal)}</span></div><div class="needle" id="live-needle" style="left:0%"></div></div>
      <p class="comb-why fade-late${a.final_pred === 2 ? " accuse" : ""}" id="live-comb-why">${esc(why)}</p>
    </div>
    <div class="now-right">
      <div class="now-block">
        <span class="lab">Model verdict</span>
        <span class="word ${v.cls} stamp" id="live-verdict">${esc(v.word)}</span>
      </div>
      <div class="now-block fade-late" id="live-truth-box">${renderLiveTruthHtml(d)}</div>
    </div>`;
  const btn = $("live-reveal-one");
  if (btn) btn.addEventListener("click", () => { S.live.revealThis = true; refreshLiveTruthBox(); });
  const editBtn = $("live-edit-custom");
  if (editBtn) editBtn.addEventListener("click", openCustomDialog);
}

/* ================================================================ custom new window */
const CUSTOM_PRESETS = [
  { name: "Weak signal (honest)", spec: { received: 100, forwarded: 45, rssi_upstream: -95, rssi_downstream: -93, rssi_watchdog: -92, queue_mean: 20, queue_drop: 1, delay_ms: 40, speed_kmh: 45, heading_change: 10, route_changes: 0, neighbors_total: 3, neighbors_fresh: 3, neighbor_loss_pct: 55 } },
  { name: "Congested queue (honest)", spec: { received: 100, forwarded: 38, rssi_upstream: -64, rssi_downstream: -62, rssi_watchdog: -65, queue_mean: 96, queue_drop: 58, delay_ms: 220, speed_kmh: 18, heading_change: 8, route_changes: 0, neighbors_total: 3, neighbors_fresh: 3, neighbor_loss_pct: 60 } },
  { name: "Selective drop (attack)", spec: { received: 100, forwarded: 55, rssi_upstream: -61, rssi_downstream: -63, rssi_watchdog: -62, queue_mean: 15, queue_drop: 1, delay_ms: 32, speed_kmh: 50, heading_change: 12, route_changes: 0, neighbors_total: 3, neighbors_fresh: 3, neighbor_loss_pct: 45 } },
  { name: "Blackhole (attack)", spec: { received: 100, forwarded: 2, rssi_upstream: -60, rssi_downstream: -61, rssi_watchdog: -60, queue_mean: 12, queue_drop: 0, delay_ms: 28, speed_kmh: 45, heading_change: 10, route_changes: 0, neighbors_total: 3, neighbors_fresh: 3, neighbor_loss_pct: 98 } },
  { name: "Sparse / unclear", spec: { received: 60, forwarded: 30, rssi_upstream: -77, rssi_downstream: -76, rssi_watchdog: -78, queue_mean: null, queue_drop: null, delay_ms: null, speed_kmh: 60, heading_change: 25, route_changes: 1, neighbors_total: 0, neighbors_fresh: 0, neighbor_loss_pct: 0 } },
];
let customSeq = 1;

function fillCustomForm(sp) {
  $("cw-recv").value = sp.received ?? 100;
  $("cw-fwd").value = sp.forwarded ?? 45;
  $("cw-nb").value = sp.neighbors_total ?? 3;
  $("cw-nbf").value = sp.neighbors_fresh ?? sp.neighbors_total ?? 3;
  $("cw-nbl").value = sp.neighbor_loss_pct ?? (sp.received ? Math.round(100 * (1 - (sp.forwarded ?? 0) / sp.received)) : 0);
  const linkMiss = sp.rssi_upstream == null && sp.rssi_downstream == null && sp.rssi_watchdog == null;
  $("cw-link-miss").checked = linkMiss;
  $("cw-ru").value = sp.rssi_upstream ?? -65;
  $("cw-rd").value = sp.rssi_downstream ?? -65;
  $("cw-rw").value = sp.rssi_watchdog ?? -65;
  const congMiss = sp.queue_mean == null && sp.queue_drop == null && sp.delay_ms == null;
  $("cw-cong-miss").checked = congMiss;
  $("cw-q").value = sp.queue_mean ?? 20;
  $("cw-qd").value = sp.queue_drop ?? 2;
  $("cw-del").value = sp.delay_ms ?? 35;
  const mobMiss = sp.speed_kmh == null && sp.heading_change == null && sp.route_changes == null;
  $("cw-mob-miss").checked = mobMiss;
  $("cw-spd").value = sp.speed_kmh ?? 45;
  $("cw-hdg").value = sp.heading_change ?? 12;
  $("cw-rc").value = sp.route_changes ?? 0;
}

function readCustomForm() {
  const num = (id) => { const v = Number($(id).value); return Number.isFinite(v) ? v : null; };
  const linkMiss = $("cw-link-miss").checked;
  const congMiss = $("cw-cong-miss").checked;
  const mobMiss = $("cw-mob-miss").checked;
  return {
    case_id: `CUSTOM_${String(customSeq).padStart(3, "0")}`,
    duration_s: 30,
    received: num("cw-recv"),
    forwarded: num("cw-fwd"),
    neighbors_total: num("cw-nb"),
    neighbors_fresh: num("cw-nbf"),
    neighbor_loss_pct: num("cw-nbl"),
    rssi_upstream: linkMiss ? null : num("cw-ru"),
    rssi_downstream: linkMiss ? null : num("cw-rd"),
    rssi_watchdog: linkMiss ? null : num("cw-rw"),
    queue_mean: congMiss ? null : num("cw-q"),
    queue_drop: congMiss ? null : num("cw-qd"),
    delay_ms: congMiss ? null : num("cw-del"),
    speed_kmh: mobMiss ? null : num("cw-spd"),
    heading_change: mobMiss ? null : num("cw-hdg"),
    route_changes: mobMiss ? null : num("cw-rc"),
  };
}

function openCustomDialog() {
  $("custom-presets").innerHTML = CUSTOM_PRESETS.map((p, i) => `<button class="pillbtn" type="button" data-cp="${i}">${esc(p.name)}</button>`).join("");
  $("custom-presets").querySelectorAll("button").forEach((b) => b.addEventListener("click", () => fillCustomForm(CUSTOM_PRESETS[Number(b.dataset.cp)].spec)));
  const connected = Boolean(S.liveH100 && S.liveH100.connected);
  $("custom-run").disabled = !connected;
  $("custom-note").textContent = connected
    ? "Live H100 connected — builds a contract-validated window, splits it across the 4 isolated specialists, and runs Qwen3.5-9B + LoRA + the logistic arbiter live."
    : "Connect Live H100 to diagnose brand-new custom windows (pre-saved test splits have no cached outputs for custom inputs).";
  if (S.live.current && S.live.current.d && S.live.current.d.custom_spec) {
    fillCustomForm(S.live.current.d.custom_spec);
  }
  $("custom-dlg").showModal();
}

function copyCurrentToCustomForm() {
  const cur = S.live.current && S.live.current.d;
  if (!cur) return;
  const s = cur.schematic;
  fillCustomForm({
    received: s.received,
    forwarded: s.forwarded,
    rssi_upstream: s.rssi_upstream != null ? Math.round(s.rssi_upstream) : null,
    rssi_downstream: s.rssi_downstream != null ? Math.round(s.rssi_downstream) : null,
    rssi_watchdog: s.rssi_watchdog != null ? Math.round(s.rssi_watchdog) : null,
    queue_mean: s.queue_mean != null ? Math.round(s.queue_mean) : null,
    queue_drop: s.queue_drop != null ? Math.round(s.queue_drop) : null,
    delay_ms: s.delay_ms != null ? Math.round(s.delay_ms) : null,
    speed_kmh: s.speed_mean != null ? Math.round(s.speed_mean * 3.6) : null,
    heading_change: s.heading_change != null ? Math.round(s.heading_change) : null,
    route_changes: s.route_changes,
    neighbors_total: s.neighbors_total ?? 0,
    neighbors_fresh: s.neighbors_fresh ?? 0,
    neighbor_loss_pct: s.shortfall != null ? Math.round(100 * s.shortfall) : 0,
  });
}

async function runCustomWindow() {
  if (!S.liveH100.connected) return;
  const spec = readCustomForm();
  const btn = $("custom-run");
  btn.disabled = true;
  btn.textContent = "Running on H100…";
  try {
    const d = await api("/api/custom_infer", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ spec, generate: false, tasks: ROLES }),
    });
    customSeq += 1;
    $("custom-dlg").close();
    clearLive();
    S.live.reqSeq = (S.live.reqSeq || 0) + 1;
    S.live.current = { i: S.live.i, d };
    $("live-pos").textContent = "Custom";
    $("live-title").textContent = `Custom vehicle · ${d.case_id}`;
    liveRoad.setWindow(d.schematic, th());
    syncLiveEyebrow();
    renderLiveNow(d, false);
    liveLater(40, () => ROLES.forEach(fillRow));
    liveLater(160, fillCombine);
    liveLater(340, finishLive);
  } catch (e) {
    $("custom-note").textContent = `Live H100 error: ${e.message}`;
  } finally {
    btn.disabled = !S.liveH100.connected;
    btn.textContent = "Diagnose live on H100 (~0.3 s)";
  }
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
    const g = io.liveGeneration || io.generation;
    const lc = io.liveCitations;
    const liveTag = io.live ? ' <span class="live-badge"><span class="live-dot"></span>Live H100</span>' : "";
    const genBar = S.liveH100.connected
      ? `<div class="io-gen-bar"><span class="io-note">${io.liveGeneration ? `Generated live on H100 (${io.liveGenSec}s) · ${lc && lc.all_verified ? "all citations verified to 1e-6" : "checked to 1e-6"}` : "Want to see live greedy text + 1e-6 citation checking for this specialist?"}</span><button class="btn live-h100-btn" type="button" id="io-live-gen-btn">${io.liveGeneration ? "Re-generate live (~6 s)" : "Generate live on H100 (~6 s)"}</button></div>`
      : "";
    const citeHtml = lc && lc.citations && lc.citations.length
      ? `<h4>Live 1e-6 citation verification</h4><table class="cite-list"><tr><th></th><th>Cited field</th><th>Value</th></tr>${lc.citations.map((x) => `<tr><td class="${x.verified ? "c-honest" : "c-attack"}"><b>${x.verified ? "✓" : "✗"}</b></td><td>${esc(x.name || x.field)}</td><td class="num"><code>${esc(x.value)}</code></td></tr>`).join("")}</table>`
      : "";
    const probsOrdered = {};
    for (const k of ["N", "L", "C", "B", "S", "U"]) {
      if (io.class_probs && Object.prototype.hasOwnProperty.call(io.class_probs, k)) {
        probsOrdered[k] = Number(io.class_probs[k]);
      }
    }
    const rawProbsText = JSON.stringify(probsOrdered);
    const livePayload = io.livePayload || (io.live ? {
      gpu: (d.liveMeta && d.liveMeta.gpu) || "NVIDIA H100 NVL",
      case_id: d.case_id,
      task: ioCtx.task,
      probs: probsOrdered,
      raw_text: g ? g.raw_text : null,
      valid_json: g ? Boolean(g.valid_json) : null,
      truncated: g ? Boolean(g.truncated) : null,
      all_verified_1e6: lc ? Boolean(lc.all_verified) : null,
    } : null);
    const rawPayloadHtml = livePayload
      ? `<details style="margin-top:10px;"><summary>Raw live H100 JSON payload (probs + raw_text + metadata)</summary><pre class="io-pre">${esc(JSON.stringify(livePayload, null, 2))}</pre></details>`
      : "";
    h = `<p class="io-sum">The decision uses the model's probability for each possible <b>first token</b> (the class letter). The generated text after it carries the citations the checker verifies.</p>
      <h4>First-token probabilities (used for the decision)${liveTag}</h4>
      <table class="io-table"><tr><th>Token</th><th>Meaning</th><th></th><th>Probability</th></tr>${rows}</table>
      <h4>Raw token-0 softmax output (exact 6-decimal probs)</h4>
      <pre class="io-pre">${esc(rawProbsText)}</pre>
      <h4>Generated text (raw_text · greedy decoding, up to 300 tokens)</h4>
      ${genBar}
      ${g ? `<pre class="io-pre">${esc(g.raw_text)}</pre>
        <p class="io-note">${g.truncated ? "Cut off at the token limit. " : ""}${g.valid_json ? "" : "The text after the first line is not valid JSON, so it counts as a failure. "}${g.completion_tokens ? `${g.completion_tokens} tokens generated.` : ""}</p>${citeHtml}`
        : `<p class="io-note">${d.mask ? "Text was only recorded for the full evidence." : "Text was only pre-recorded for the 60-window citation sample. First-token probabilities above exist for every window."}</p>`}${rawPayloadHtml}`;
  }
  $("io-body").innerHTML = h;
  $("io-body").scrollTop = 0;
  const genBtn = $("io-live-gen-btn");
  if (genBtn) genBtn.addEventListener("click", generateLiveForIO);
}

async function generateLiveForIO() {
  if (!ioCtx || !S.liveH100.connected) return;
  const { io, task, d } = ioCtx;
  const btn = $("io-live-gen-btn");
  if (btn) { btn.disabled = true; btn.textContent = "Generating on H100…"; }
  try {
    let t = null, elapsed = 0, rawRes = null;
    if (d.custom && d.custom_spec) {
      const res = await api("/api/custom_infer", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ spec: d.custom_spec, generate: true, tasks: [task] }),
      });
      rawRes = res;
      const rObj = res.roles.find((x) => x.role === task);
      elapsed = (res.liveMeta && res.liveMeta.elapsed_s) || 0;
      if (rObj) t = { probs: rObj.p6, citations: rObj.citations };
    } else {
      const res = await api("/api/live_infer", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ case_id: d.case_id, mask: d.mask || 0, split: S.status && S.status.split, generate: true, tasks: [task] }),
      });
      rawRes = res;
      t = res.tasks[task];
      elapsed = res.elapsed_s || 0;
    }
    if (t) {
      io.class_probs = t.probs;
      io.live = true;
      io.livePayload = {
        gpu: (rawRes && (rawRes.gpu || (rawRes.liveMeta && rawRes.liveMeta.gpu))) || "NVIDIA H100 NVL",
        case_id: d.case_id,
        task,
        elapsed_s: Number(elapsed),
        prompt_tokens: t.prompt_tokens || io.prompt_tokens || null,
        max_abs_dp_vs_frozen: t.max_abs_dp_vs_frozen != null ? t.max_abs_dp_vs_frozen : null,
        probs: t.probs,
        raw_text: t.citations ? t.citations.raw_text : null,
        completion_tokens: t.citations ? t.citations.completion_tokens : null,
        valid_json: t.citations ? Boolean(t.citations.valid_json) : null,
        truncated: t.citations ? Boolean(t.citations.truncated) : null,
        all_verified_1e6: t.citations ? Boolean(t.citations.all_verified) : null,
      };
      if (t.citations) {
        io.liveGeneration = {
          raw_text: t.citations.raw_text,
          first_line: t.citations.first_line,
          valid_json: t.citations.valid_json,
          truncated: t.citations.truncated,
          completion_tokens: t.citations.completion_tokens,
        };
        io.liveCitations = t.citations;
        io.liveGenSec = Number(elapsed).toFixed(1);
      }
    }
    renderIO("output");
  } catch (e) {
    if (btn) { btn.disabled = false; btn.textContent = `Error: ${e.message}`; }
  }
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
      <dt>Learned decision</dt><dd>${esc(CLASS[a.learned_pred])}</dd><dt>Saved decision</dt><dd>${esc(CLASS[a.frozen_pred])}</dd>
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

  $("live-infer-btn").addEventListener("click", runLiveInPlayer);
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

  syncMaskControl();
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
  $("live-prev").addEventListener("click", prevLive);
  $("live-open-player").addEventListener("click", () => {
    if (!S.live.current) return;
    if (S.live.current.d.custom) openCustomDialog();
    else openWindow(S.live.current.d.case_id);
  });
  $("new-window-btn").addEventListener("click", openCustomDialog);
  $("custom-close").addEventListener("click", () => $("custom-dlg").close());
  $("custom-cancel").addEventListener("click", () => $("custom-dlg").close());
  $("custom-from-cur").addEventListener("click", copyCurrentToCustomForm);
  $("custom-run").addEventListener("click", runCustomWindow);
  $("live-truth-toggle").addEventListener("click", () => {
    S.live.showTruth = !S.live.showTruth;
    const btn = $("live-truth-toggle");
    btn.setAttribute("aria-pressed", String(S.live.showTruth));
    btn.textContent = S.live.showTruth ? "Truth: Shown" : "Truth: Hidden";
    refreshLiveTruthBox();
  });

  document.addEventListener("keydown", (e) => {
    if (document.querySelector("dialog[open]")) return;
    if (["INPUT", "SELECT", "TEXTAREA"].includes(e.target.tagName)) return;
    if (S.view === "live") {
      if (e.key === "ArrowRight" || e.key === "PageDown" || e.key === " ") { e.preventDefault(); nextLive(); }
      else if (e.key === "ArrowLeft" || e.key === "PageUp") { e.preventDefault(); prevLive(); }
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
