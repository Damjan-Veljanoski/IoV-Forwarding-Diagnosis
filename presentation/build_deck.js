// Builds presentation/IoV_Forwarding_Diagnosis_Final.pptx, the final-project slides.
// Every number comes from the frozen results in artifacts/results_t17/tables (seed 41 unless
// stated) or the final report; see presentation/README.md for the source of each slide.
//
//   cd presentation && npm install && node build_deck.js
//
const path = require("path");
const pptxgen = require("pptxgenjs");
const JSZip = require("jszip");
const React = require("react");
const ReactDOMServer = require("react-dom/server");
const sharp = require("sharp");
const fa = require("react-icons/fa");

const OUT = path.join(__dirname, "IoV_Forwarding_Diagnosis_Final.pptx");

// ---------- palette (also written into the theme) ----------
const P = {
  navy: "16243A", ink: "1F2933", muted: "5B6B7B", line: "D5DCE4", light: "EEF2F6", white: "FFFFFF",
  ma: "0B6E99",        // the multi-agent system
  benign: "2A9D8F", insuff: "E09F3E", mal: "C8414F",
  b3: "5F7389", b2s: "93A3B4", b2p: "C2CCD6", b1: "DCE2E8",
  ice: "CFE3EE",
};
const THEME = {
  name: "IoV Diagnosis", headFontFace: "Cambria", bodyFontFace: "Calibri",
  colors: { dk1: P.ink, lt1: P.white, dk2: P.navy, lt2: P.light, accent1: P.ma, accent2: P.benign,
    accent3: P.insuff, accent4: P.mal, accent5: P.b3, accent6: P.b2s, hlink: P.ma, folHlink: P.b3 },
};
const HEAD = THEME.headFontFace, BODY = THEME.bodyFontFace;
const W = 13.333, H = 7.5, M = 0.6;

// ---------- helpers ----------
async function icon(name, color, size = 256) {
  const svg = ReactDOMServer.renderToStaticMarkup(React.createElement(fa[name], { color: "#" + color, size: String(size) }));
  const buf = await sharp(Buffer.from(svg)).png().toBuffer();
  return "image/png;base64," + buf.toString("base64");
}
const shadow = () => ({ type: "outer", color: "1F2933", blur: 6, offset: 1.5, angle: 90, opacity: 0.12 });

function card(s, x, y, w, h, opts = {}) {
  s.addShape("roundRect", { x, y, w, h, rectRadius: 0.08, fill: { color: opts.fill || P.white },
    line: { color: opts.line || P.line, width: opts.lineW || 0.75 }, shadow: opts.noShadow ? undefined : shadow(),
    objectName: opts.name || "card" });
}
async function badge(s, name, x, y, d, bg, fg = P.white) {
  s.addShape("ellipse", { x, y, w: d, h: d, fill: { color: bg }, line: { color: bg }, objectName: "icon circle" });
  const pad = d * 0.24;
  s.addImage({ data: await icon(name, fg), x: x + pad, y: y + pad, w: d - 2 * pad, h: d - 2 * pad, altText: name });
}
function text(s, t, o) {
  s.addText(t, Object.assign({ isTextBox: true, fontFace: BODY, color: P.ink, fontSize: 14, margin: 0, valign: "top" }, o));
}
function pill(s, label, x, y, w, color, h = 0.36, fs = 12) {
  s.addShape("roundRect", { x, y, w, h, rectRadius: h / 2, fill: { color }, line: { color }, objectName: "pill " + label });
  text(s, label, { x, y, w, h, fontSize: fs, bold: true, color: P.white, align: "center", valign: "middle" });
}
function arrow(s, x1, y1, x2, y2, color = P.muted, dash) {
  s.addShape("line", { x: x1, y: y1, w: x2 - x1, h: y2 - y1, line: { color, width: 1.75, endArrowType: "triangle", dashType: dash } });
}
function bullets(items, fs = 14, color = P.ink) {
  return items.map((t, i) => ({ text: t, options: { bullet: { indent: 14 }, fontSize: fs, color, paraSpaceAfter: 6, breakLine: i < items.length - 1 } }));
}
const chartText = {
  catAxisLabelFontFace: BODY, valAxisLabelFontFace: BODY, dataLabelFontFace: BODY, legendFontFace: BODY, titleFontFace: BODY,
  catAxisLabelColor: P.muted, valAxisLabelColor: P.muted, dataLabelColor: P.ink, titleColor: P.ink,
  catAxisLabelFontSize: 12, valAxisLabelFontSize: 11, dataLabelFontSize: 11, legendFontSize: 12, titleFontSize: 14,
  valGridLine: { color: "E3E8EE", size: 0.75 }, catGridLine: { style: "none" },
  catAxisLineShow: true, catAxisLineColor: P.line, valAxisLineShow: false,
};
const tableHeader = (cells) => cells.map((t) => ({ text: t, options: { bold: true, color: P.white, fill: { color: P.navy }, fontSize: 12 } }));

// ---------- build ----------
async function build() {
  const pres = new pptxgen();
  pres.layout = "LAYOUT_WIDE";
  pres.title = "Agentic AI-Based Forwarding Diagnosis in Crowdsourced IoV Networks";
  pres.subject = "COSC 630/788 final project, Track 1: Collaborative Diagnosis Agents";
  pres.author = "Mohammad Mohammad, Osama Hussein, Damjan Veljanoski";
  pres.theme = { headFontFace: HEAD, bodyFontFace: BODY };

  pres.defineSlideMaster({
    title: "Content", background: { color: P.white },
    objects: [
      { text: { text: "Forwarding diagnosis in IoV  ·  COSC 630/788 final project", options: { x: M, y: 7.0, w: 8, h: 0.3, fontFace: BODY, fontSize: 10, color: P.muted, margin: 0 } } },
      { placeholder: { options: { name: "title", type: "title", x: M, y: 0.38, w: W - 2 * M, h: 0.85, fontFace: HEAD, fontSize: 30, bold: true, color: P.navy, valign: "middle", align: "left", margin: 0 }, text: "" } },
    ],
    slideNumber: { x: W - M - 0.6, y: 7.0, w: 0.6, h: 0.3, fontFace: BODY, fontSize: 10, color: P.muted, align: "right" },
  });
  pres.defineSlideMaster({
    title: "Dark", background: { color: P.navy },
    objects: [
      { placeholder: { options: { name: "title", type: "title", x: M, y: 1.55, w: 8.3, h: 2.0, fontFace: HEAD, fontSize: 40, bold: true, color: P.white, valign: "bottom", align: "left", margin: 0 }, text: "" } },
    ],
  });
  pres.defineSlideMaster({
    title: "Closing", background: { color: P.navy },
    objects: [
      { placeholder: { options: { name: "title", type: "title", x: M, y: 0.9, w: 8.3, h: 1.0, fontFace: HEAD, fontSize: 40, bold: true, color: P.white, valign: "middle", align: "left", margin: 0 }, text: "" } },
    ],
  });

  // ===== 1. Title =====
  pres.addSection({ title: "Problem" });
  let s = pres.addSlide({ masterName: "Dark", sectionTitle: "Problem" });
  s.addText("Agentic AI-Based Forwarding Diagnosis in Crowdsourced IoV Networks", { placeholder: "title" });
  text(s, "Final project  ·  Track 1: Collaborative Diagnosis Agents", { x: M, y: 3.75, w: 8.3, h: 0.45, fontSize: 20, color: P.ice });
  text(s, "Mohammad Mohammad  ·  Osama Hussein  ·  Damjan Veljanoski", { x: M, y: 4.55, w: 8.3, h: 0.4, fontSize: 16, color: P.white });
  text(s, "COSC 630/788: Advanced Computer Networks  ·  Khalifa University  ·  December 2026", { x: M, y: 5.0, w: 8.3, h: 0.4, fontSize: 14, color: "AFC2D3" });
  // motif: a relay chain with the suspect in the middle
  const cy = 2.9;
  s.addShape("line", { x: 9.6, y: cy + 0.4, w: 3.0, h: 0, line: { color: "4E6A88", width: 2, dashType: "dash" } });
  await badge(s, "FaCarSide", 9.25, cy, 0.8, "2B4766");
  await badge(s, "FaQuestion", 10.7, cy - 0.15, 1.1, P.insuff);
  await badge(s, "FaCarSide", 12.25, cy, 0.8, "2B4766");
  pill(s, "benign", 9.25, 4.45, 1.15, P.benign, 0.34, 11);
  pill(s, "insufficient", 10.5, 4.45, 1.3, P.insuff, 0.34, 11);
  pill(s, "malicious", 11.9, 4.45, 1.15, P.mal, 0.34, 11);
  s.addNotes("We built and evaluated a team of AI agents that decides whether a vehicle that fails to forward packets is attacking or just unlucky, and that is allowed to say it cannot tell. This deck reports the final, frozen system and its sealed test results.");

  // ===== 2. Problem =====
  s = pres.addSlide({ masterName: "Content", sectionTitle: "Problem" });
  s.addText("Packet loss alone cannot tell an attack from bad luck", { placeholder: "title" });
  const cols = [
    { name: "Benign", color: P.benign, ic: "FaCheck", items: ["Normal forwarding", "Link degradation: weak or obstructed radio", "Congestion: the relay's queue is full"], labels: "honest_normal · honest_link_degradation · honest_congestion_full_queue" },
    { name: "Insufficient evidence", color: P.insuff, ic: "FaQuestion", items: ["Evidence too thin or conflicting to decide", "No penalty; the relay is re-diagnosed in the next window"], labels: "uncertain_needs_more_evidence" },
    { name: "Malicious", color: P.mal, ic: "FaBan", items: ["Blackhole: drops (nearly) every packet", "Selective forwarding: drops a subset, which looks like a weak link"], labels: "malicious_blackhole · malicious_selective_forwarding" },
  ];
  for (let i = 0; i < 3; i++) {
    const c = cols[i], x = M + i * 4.13, y = 1.5, w = 3.83, h = 3.55;
    card(s, x, y, w, h);
    await badge(s, c.ic, x + 0.3, y + 0.3, 0.62, c.color);
    text(s, c.name, { x: x + 1.05, y: y + 0.3, w: w - 1.2, h: 0.62, fontSize: 20, bold: true, color: c.color, valign: "middle", fontFace: HEAD });
    text(s, bullets(c.items, 15), { x: x + 0.3, y: y + 1.15, w: w - 0.6, h: 1.6 });
    text(s, c.labels, { x: x + 0.3, y: y + h - 0.7, w: w - 0.6, h: 0.5, fontSize: 10, color: P.muted, fontFace: "Courier New", valign: "bottom" });
  }
  card(s, M, 5.35, W - 2 * M, 1.3, { fill: P.light, line: P.light, noShadow: true });
  await badge(s, "FaExclamationTriangle", M + 0.3, 5.62, 0.75, P.mal);
  text(s, [{ text: "A wrong “malicious” verdict hurts an honest vehicle:", options: { bold: true, breakLine: true } },
    { text: "it loses reputation and payment and may stop relaying. A loss threshold cannot separate these cases.", options: {} }],
    { x: M + 1.3, y: 5.55, w: 6.35, h: 0.9, fontSize: 15, valign: "middle" });
  text(s, "17.9%", { x: 8.45, y: 5.45, w: 2.05, h: 1.1, fontSize: 40, bold: true, color: P.mal, valign: "middle", fontFace: HEAD });
  text(s, "of selective forwarders caught by a tuned loss-threshold watchdog (B1, relay_test)", { x: 10.6, y: 5.5, w: 2.1, h: 1.0, fontSize: 12, color: P.muted, valign: "middle" });
  s.addNotes("The course dataset has six behaviours, which we map to three verdicts. The hard pair is selective forwarding versus an honest weak link: both show partial loss. A tuned threshold watchdog catches only 17.9% of selective forwarders on relay_test (Table 3b, per-behaviour accuracy).");

  // ===== 3. Answer up front =====
  s = pres.addSlide({ masterName: "Content", sectionTitle: "Problem" });
  s.addText("The answer: best in distribution, most cautious under shift", { placeholder: "title" });
  const stats = [
    { big: "0.941", color: P.ma, label: "Macro-F1 on unseen relays", sub: "relay_test, mean of 3 training seeds. Highest of all methods (B3 0.938, B2-Strong 0.930)." },
    { big: "13.2%", color: P.benign, label: "honest relays wrongly accused under severe shift", sub: "case_heldout_test. Lowest of all methods (baselines 17.0% to 23.8%)." },
    { big: "8.4%", color: P.insuff, label: "honest relays wrongly accused with half the evidence hidden", sub: "relay_test, 50% of evidence masked. Lowest of the learned models (B2-Strong 13.9%, B3 10.9%)." },
  ];
  for (let i = 0; i < 3; i++) {
    const c = stats[i], x = M + i * 4.13, y = 1.5, w = 3.83, h = 3.55;
    card(s, x, y, w, h);
    text(s, c.big, { x: x + 0.3, y: y + 0.3, w: w - 0.6, h: 1.1, fontSize: 54, bold: true, color: c.color, fontFace: HEAD, valign: "middle" });
    text(s, c.label, { x: x + 0.3, y: y + 1.5, w: w - 0.6, h: 0.8, fontSize: 17, bold: true });
    text(s, c.sub, { x: x + 0.3, y: y + 2.35, w: w - 0.6, h: 1.0, fontSize: 13, color: P.muted });
  }
  card(s, M, 5.35, W - 2 * M, 1.3, { fill: P.light, line: P.light, noShadow: true });
  text(s, [{ text: "Why the split: ", options: { bold: true } }, { text: "each specialist sees only its own evidence. That keeps a single bad reading from fooling all four, but on shifted data the isolated specialists lose calibration, so the system abstains more and catches fewer attacks." }],
    { x: M + 0.35, y: 5.45, w: W - 2 * M - 0.7, h: 1.1, fontSize: 15, valign: "middle" });
  s.addNotes("Bottom line first. In distribution the multi-agent system is the most accurate method, by a small margin. Under distribution shift it accuses the fewest honest relays but loses accuracy. With half the evidence hidden it abstains rather than accusing. Sources: Table 1, Table 2a, Table 4.");

  // ===== 4. Architecture =====
  pres.addSection({ title: "System" });
  s = pres.addSlide({ masterName: "Content", sectionTitle: "System" });
  s.addText("What we built: four isolated specialists, one learned arbiter", { placeholder: "title" });
  const top = 1.55, bh = 3.15, mid = top + bh / 2;
  card(s, M, top, 2.2, bh);
  await badge(s, "FaDatabase", M + 0.25, top + 0.25, 0.6, P.navy);
  text(s, "Monitoring window", { x: M + 0.25, y: top + 0.95, w: 1.8, h: 0.4, fontSize: 15, bold: true });
  text(s, bullets(["One relay, one window", "18 allowlisted observable fields", "Labels and relay IDs removed", "Missing values kept as missing"], 12), { x: M + 0.25, y: top + 1.4, w: 1.85, h: 1.7 });
  const spec = [["FaSignal", "Link"], ["FaTrafficLight", "Congestion"], ["FaRoute", "Mobility"], ["FaEye", "Witness"]];
  const sx = 3.3, sw = 3.0, sh = 0.64, sg = 0.19;
  text(s, "4 evidence tools, one slice each", { x: sx, y: top - 0.38, w: sw, h: 0.3, fontSize: 11, color: P.muted, italic: true });
  for (let i = 0; i < 4; i++) {
    const y = top + i * (sh + sg) + 0.02;
    card(s, sx, y, sw, sh, { noShadow: true, fill: "F6F9FB" });
    await badge(s, spec[i][0], sx + 0.12, y + 0.1, 0.44, P.ma);
    text(s, [{ text: spec[i][1] + " specialist", options: { bold: true, breakLine: true, fontSize: 13 } }, { text: "Qwen3.5-9B + own LoRA adapter", options: { fontSize: 11, color: P.muted } }],
      { x: sx + 0.7, y, w: sw - 0.8, h: sh, valign: "middle" });
  }
  arrow(s, M + 2.2, mid, sx - 0.05, mid);
  const ax = 6.95, aw = 2.6;
  card(s, ax, top, aw, bh);
  await badge(s, "FaBalanceScale", ax + 0.25, top + 0.25, 0.6, P.navy);
  text(s, "Learned arbiter", { x: ax + 0.25, y: top + 0.95, w: aw - 0.4, h: 0.4, fontSize: 15, bold: true });
  text(s, bullets(["Logistic regression on the 4 × 6 behaviour probabilities", "Accuses only if P(malicious) ≥ t_mal and malicious is the top class"], 12), { x: ax + 0.25, y: top + 1.4, w: aw - 0.4, h: 1.7 });
  arrow(s, sx + sw, mid, ax - 0.05, mid);
  const vx = 10.2, vw = W - M - vx;
  card(s, vx, top, vw, bh);
  text(s, "Verdict", { x: vx + 0.25, y: top + 0.25, w: vw - 0.5, h: 0.4, fontSize: 15, bold: true });
  pill(s, "benign", vx + 0.25, top + 0.8, vw - 0.5, P.benign);
  pill(s, "insufficient evidence", vx + 0.25, top + 1.28, vw - 0.5, P.insuff);
  pill(s, "malicious", vx + 0.25, top + 1.76, vw - 0.5, P.mal);
  text(s, "→ mock ledger updates reputation and payment", { x: vx + 0.25, y: top + 2.3, w: vw - 0.5, h: 0.7, fontSize: 12, color: P.muted });
  arrow(s, ax + aw, mid, vx - 0.05, mid);
  // verifier
  const vy = 5.25;
  card(s, sx, vy, ax + aw - sx, 1.35, { fill: "F6F9FB" });
  await badge(s, "FaCheckDouble", sx + 0.2, vy + 0.33, 0.68, P.benign);
  text(s, [{ text: "Deterministic verifier  ", options: { bold: true } },
    { text: "Every number a specialist cites must exist in its own evidence view and match the data to 1e-6. Malformed or truncated output is rejected and logged." }],
    { x: sx + 1.1, y: vy + 0.15, w: ax + aw - sx - 1.3, h: 1.05, fontSize: 13, valign: "middle" });
  arrow(s, sx + 1.5, top + 4 * (sh + sg) - sg + 0.02, sx + 1.5, vy - 0.03, P.benign, "dash");
  card(s, vx, vy, vw, 1.35, { fill: P.light, line: P.light, noShadow: true });
  text(s, [{ text: "Pruned before freeze", options: { bold: true, breakLine: true } }, { text: "debate round and re-query loop: built and tested, no measured gain" }],
    { x: vx + 0.2, y: vy + 0.12, w: vw - 0.4, h: 1.1, fontSize: 12, color: P.muted, valign: "middle" });
  s.addNotes("Evidence flows left to right. Four tools each project only one slice of the 18 allowed fields. Each specialist is the same base model with its own LoRA adapter. A logistic arbiter combines their probabilities and applies the accusation gate. In parallel, a rule-based verifier checks every cited number. Debate and re-query were implemented, measured in development and removed because they did not help.");

  // ===== 5. Specialists =====
  s = pres.addSlide({ masterName: "Content", sectionTitle: "System" });
  s.addText("Each specialist answers one question from its own evidence", { placeholder: "title" });
  const sp = [
    { ic: "FaSignal", name: "Link", q: "Is the radio link too weak?", sees: ["Upstream and downstream RSSI reported by nodes", "RSSI measured by the watchdog"], prov: "reported + measured" },
    { ic: "FaTrafficLight", name: "Congestion", q: "Is the relay overloaded?", sees: ["Queue occupancy and queue drop %", "Forwarding delay"], prov: "queue values are the relay's own claim" },
    { ic: "FaRoute", name: "Mobility", q: "Did movement break the route?", sees: ["Speed and heading", "Route changes"], prov: "speed and heading are advertised by the relay" },
    { ic: "FaEye", name: "Witness", q: "Did monitors see packets go missing?", sees: ["Packets overheard received vs forwarded", "Neighbour monitor reports"], prov: "watchdog and neighbour observations" },
  ];
  for (let i = 0; i < 4; i++) {
    const c = sp[i], w = 2.85, x = M + i * (w + 0.243), y = 1.5, h = 3.85;
    card(s, x, y, w, h);
    await badge(s, c.ic, x + 0.25, y + 0.25, 0.62, P.ma);
    text(s, c.name, { x: x + 1.0, y: y + 0.25, w: w - 1.1, h: 0.62, fontSize: 20, bold: true, color: P.ma, fontFace: HEAD, valign: "middle" });
    text(s, c.q, { x: x + 0.25, y: y + 1.05, w: w - 0.5, h: 0.65, fontSize: 15, bold: true });
    text(s, "Sees", { x: x + 0.25, y: y + 1.8, w: w - 0.5, h: 0.3, fontSize: 11, bold: true, color: P.muted });
    text(s, bullets(c.sees, 13), { x: x + 0.25, y: y + 2.1, w: w - 0.5, h: 1.1 });
    text(s, c.prov, { x: x + 0.25, y: y + h - 0.6, w: w - 0.5, h: 0.45, fontSize: 11, italic: true, color: P.muted, valign: "bottom" });
  }
  card(s, M, 5.6, W - 2 * M, 1.05, { fill: P.light, line: P.light, noShadow: true });
  text(s, [{ text: "All four also see ", options: {} }, { text: "the observed shortfall and their own evidence coverage", options: { bold: true } },
    { text: ". Each outputs a probability over the six behaviours plus JSON citations. No specialist sees another’s fields, so one false self-report cannot sway all four." }],
    { x: M + 0.35, y: 5.65, w: W - 2 * M - 0.7, h: 0.95, fontSize: 14, valign: "middle" });
  s.addNotes("Provenance matters: queue occupancy is the relay's own claim, while overheard packet counts and route changes are watchdog observations. Every specialist is Qwen3.5-9B with its own bf16 LoRA adapter (rank 16, alpha 32), fine-tuned on 142 training relays. The output is the probability of the first token over six behaviour codes, N, L, C, B, S, U, plus a citation block.");

  // ===== 6. Decision rule & ledger =====
  s = pres.addSlide({ masterName: "Content", sectionTitle: "System" });
  s.addText("How a verdict is reached, and what it costs the relay", { placeholder: "title" });
  const steps = [
    ["1", "Collect", "4 specialists × 6 behaviour probabilities, plus their logs = 48 features"],
    ["2", "Combine", "L2-regularised multinomial logistic regression, fitted on 35 held-out calibration relays (1,253 windows) → P(benign), P(insufficient), P(malicious)"],
  ];
  for (let i = 0; i < 2; i++) {
    const y = 1.5 + i * 1.2;
    await badge(s, i === 0 ? "FaLayerGroup" : "FaBalanceScale", M, y + 0.1, 0.62, P.ma);
    text(s, [{ text: steps[i][1], options: { bold: true, breakLine: true, fontSize: 16 } }, { text: steps[i][2], options: { fontSize: 13, color: P.muted } }],
      { x: M + 0.85, y, w: 6.2, h: 1.05, valign: "middle" });
  }
  s.addShape("roundRect", { x: M, y: 4.0, w: 7.05, h: 2.65, rectRadius: 0.08, fill: { color: P.navy }, line: { color: P.navy }, objectName: "decision rule" });
  text(s, "3   Decide", { x: M + 0.3, y: 4.15, w: 6.5, h: 0.4, fontSize: 16, bold: true, color: P.white });
  text(s, [{ text: "malicious", options: { bold: true, color: "F2A3AC" } }, { text: "  only if  P(malicious) ≥ t_mal  and  malicious is the most likely class", options: { color: P.white, breakLine: true } },
    { text: "otherwise ", options: { color: P.white } }, { text: "benign", options: { bold: true, color: "8FD3C9" } }, { text: " or ", options: { color: P.white } }, { text: "insufficient evidence", options: { bold: true, color: "F3CD8C" } }, { text: ", whichever is more likely", options: { color: P.white } }],
    { x: M + 0.3, y: 4.6, w: 6.5, h: 0.95, fontSize: 15, fontFace: BODY });
  text(s, "t_mal was locked on relay_validation under a false-accusation cap of 5%: 0.40 / 0.41 / 0.50 for seeds 41 / 42 / 43.", { x: M + 0.3, y: 5.65, w: 6.5, h: 0.8, fontSize: 13, color: "AFC2D3" });
  // ledger
  const lx = 8.15, lw = W - M - lx;
  card(s, lx, 1.5, lw, 5.15);
  await badge(s, "FaCoins", lx + 0.25, 1.72, 0.55, P.navy);
  text(s, "Mock ledger", { x: lx + 0.95, y: 1.72, w: lw - 1.1, h: 0.55, fontSize: 17, bold: true, valign: "middle" });
  const led = [["malicious", P.mal, "−0.1 reputation (capped at 1.0 per relay) and 1.0 payment withheld"],
    ["benign", P.benign, "paid in full"], ["insufficient", P.insuff, "paid, no penalty, re-diagnosed next window"]];
  for (let i = 0; i < 3; i++) {
    const y = 2.55 + i * 0.95;
    pill(s, led[i][0], lx + 0.25, y, 1.45, led[i][1], 0.36, 12);
    text(s, led[i][2], { x: lx + 1.85, y: y - 0.06, w: lw - 2.05, h: 0.8, fontSize: 13 });
  }
  text(s, "Scoring: “insufficient” on an honest relay is not a false accusation; on an attacker it counts as a missed attack.", { x: lx + 0.25, y: 5.45, w: lw - 0.5, h: 1.0, fontSize: 12, italic: true, color: P.muted });
  s.addNotes("The arbiter is learned, not hand-weighted. The accusation threshold was chosen on validation under a false-accusation cap fixed in advance at 5%. Abstaining is cheap for honest relays and expensive for us, because an abstention on an attacker counts as a miss.");

  // ===== 7. The model in equations =====
  // Replaced the "changes from the proposal" table on 7 Dec at the operator's request; that content
  // is now in this slide's notes and in refinements.md. Formulas checked against
  // scripts/t41_train_cal.py (LoRA, loss), scripts/t41_fit_arbiters.py (48 features, arbiter,
  // decision rule, t_mal selection) and scripts/t41_views.py (1e-6 verifier).
  s = pres.addSlide({ masterName: "Content", sectionTitle: "System" });
  s.addText("The model in equations: from evidence to verdict", { placeholder: "title" });
  const cell = (t, o = {}) => ({ text: t, options: Object.assign({ fontSize: 12, color: P.ink, valign: "middle" }, o) });
  const MATH = "Cambria Math";
  // An equation is a list of runs: "text" (normal), ["text", "sub"] or ["text", "sup"].
  const eqRuns = (parts, fs, color = P.ink) => parts.map((p) => {
    const [t, mode] = Array.isArray(p) ? p : [p, ""];
    return { text: t, options: { fontFace: MATH, fontSize: fs, color, subscript: mode === "sub", superscript: mode === "sup" } };
  });
  // Left: the six behaviour codes and how they group into verdicts.
  const cw = 3.55;
  card(s, M, 1.45, cw, 5.3);
  text(s, "Behaviour codes", { x: M + 0.25, y: 1.6, w: cw - 0.5, h: 0.4, fontSize: 16, bold: true });
  const codes = [["N", "Normal forwarding", "benign", P.benign], ["L", "Link degradation", "benign", P.benign], ["C", "Congestion", "benign", P.benign],
    ["U", "Uncertain", "insufficient", P.insuff], ["B", "Blackhole", "malicious", P.mal], ["S", "Selective forwarding", "malicious", P.mal]];
  codes.forEach(([c, name, verdict, col], i) => {
    const y = 2.15 + i * 0.47;
    s.addShape("roundRect", { x: M + 0.25, y, w: 0.42, h: 0.36, rectRadius: 0.06, fill: { color: col }, line: { color: col }, objectName: "code " + c });
    text(s, c, { x: M + 0.25, y, w: 0.42, h: 0.36, fontSize: 14, bold: true, color: P.white, align: "center", valign: "middle" });
    text(s, [{ text: name, options: { breakLine: true, fontSize: 12.5 } }, { text: verdict, options: { fontSize: 10.5, color: col, bold: true } }],
      { x: M + 0.8, y: y - 0.05, w: cw - 1.0, h: 0.46, valign: "middle" });
  });
  s.addShape("line", { x: M + 0.25, y: 5.05, w: cw - 0.5, h: 0, line: { color: P.line, width: 0.75 } });
  const groups = [
    [["P(benign) = P(N) + P(L) + P(C)"], P.benign], [["P(insufficient) = P(U)"], P.insuff], [["P(malicious) = P(B) + P(S)"], P.mal]];
  text(s, groups.flatMap(([parts, col], i) => eqRuns(parts, 12.5, col).map((r, j, a) => (j === a.length - 1 && i < groups.length - 1 ? { text: r.text, options: Object.assign({}, r.options, { breakLine: true }) } : r))),
    { x: M + 0.25, y: 5.15, w: cw - 0.4, h: 1.0, paraSpaceAfter: 4 });
  text(s, "Used to read one specialist on its own; the arbiter (right) takes all six.", { x: M + 0.25, y: 6.12, w: cw - 0.45, h: 0.5, fontSize: 10.5, italic: true, color: P.muted });
  // Right: one row per stage.
  const ex = M + cw + 0.3, labW = 1.85, eqX = ex + 0.55 + labW, eqW = W - M - eqX;
  const stages = [
    ["Specialist adapter", "LoRA",
      ["W′ = W + (α / r) · B A"],
      "W frozen; only B (d×r) and A (r×d) are trained · r = 16, α = 32 · on the q, k, v, o, gate, up and down projections"],
    ["Specialist output", "per role i",
      ["P", ["i", "sub"], "(c) = exp(z", ["c", "sub"], ") / Σ", ["c′∈𝒞", "sub"], " exp(z", ["c′", "sub"], ")     𝒞 = {N, L, C, B, S, U}"],
      "z = first-token logits of the six codes · trained with ℒ = CE(code) + 0.2 · CE(citation tokens)"],
    ["Arbiter", "learned",
      ["s", ["k", "sub"], " = b", ["k", "sub"], " + Σ", ["j=1..48", "sub"], " w", ["kj", "sub"], " x", ["j", "sub"], "     P(k) = exp(s", ["k", "sub"], ") / Σ", ["m", "sub"], " exp(s", ["m", "sub"], ")"],
      "x = [P(c), ln P(c)] for 4 roles × 6 codes = 48 inputs · k ∈ {benign, insufficient, malicious} · 144 weights + 3 biases, L2, fit on 35 calibration relays"],
    ["Decision", "accusation gate",
      ["malicious  ⇔  P(mal) ≥ t", ["mal", "sub"], "  ∧  P(mal) = max", ["k", "sub"], " P(k)"],
      "otherwise the larger of P(benign), P(insufficient) · the threshold maximises macro-F1 with ≤ 5% of honest windows accused (relay_validation) → 0.40 / 0.41 / 0.50"],
  ];
  const rowH = 1.06;
  for (let i = 0; i < stages.length; i++) {
    const [lab, sub, eq, def] = stages[i];
    const y = 1.45 + i * rowH;
    s.addShape("ellipse", { x: ex, y: y + 0.05, w: 0.4, h: 0.4, fill: { color: P.ma }, line: { color: P.ma }, objectName: "step " + (i + 1) });
    text(s, String(i + 1), { x: ex, y: y + 0.05, w: 0.4, h: 0.4, fontSize: 14, bold: true, color: P.white, align: "center", valign: "middle" });
    text(s, [{ text: lab, options: { bold: true, breakLine: true, fontSize: 14.5 } }, { text: sub, options: { fontSize: 11.5, color: P.muted } }],
      { x: ex + 0.55, y: y + 0.02, w: labW, h: 0.6 });
    text(s, eqRuns(eq, 17, P.navy), { x: eqX, y, w: eqW, h: 0.46, valign: "middle" });
    text(s, def, { x: eqX, y: y + 0.48, w: eqW, h: 0.5, fontSize: 11.5, color: P.muted });
    s.addShape("line", { x: ex, y: y + rowH - 0.04, w: W - M - ex, h: 0, line: { color: P.line, width: 0.75 } });
  }
  // Bottom: the two checks used everywhere in evaluation.
  const by = 1.45 + stages.length * rowH + 0.05, half = (W - M - ex - 0.2) * 0.38;
  s.addShape("roundRect", { x: ex, y: by, w: W - M - ex, h: 6.75 - by, rectRadius: 0.08, fill: { color: P.light }, line: { color: P.light }, objectName: "checks" });
  text(s, [{ text: "Citation check", options: { bold: true, fontSize: 13, breakLine: true } },
    ...eqRuns(["|v", ["cited", "sub"], " − v", ["data", "sub"], "| ≤ 10", ["−6", "sup"]], 16, P.navy)],
    { x: ex + 0.2, y: by + 0.12, w: half - 0.1, h: 0.8 });
  text(s, [{ text: "Score", options: { bold: true, fontSize: 13, breakLine: true } },
    ...eqRuns(["Macro-F1 = (1/3) Σ", ["k", "sub"], " 2TP", ["k", "sub"], " / (2TP", ["k", "sub"], " + FP", ["k", "sub"], " + FN", ["k", "sub"], ")"], 16, P.navy)],
    { x: ex + 0.2 + half + 0.1, y: by + 0.12, w: W - M - ex - half - 0.5, h: 0.8 });
  s.addNotes(
    "Codes: N, L and C are benign behaviours, U is insufficient evidence, B and S are attacks. " +
    "1) Each specialist is the frozen Qwen3.5-9B plus a rank-16 LoRA update with alpha 32, so the update is scaled by 2. " +
    "2) It is trained so that its first output token is one of the six codes, plus 0.2 times the loss on its citation tokens; P is the softmax over just those six token scores. " +
    "3) The arbiter standardises 48 inputs, the six probabilities and their logs for each specialist, and fits a three-class L2 logistic regression on the 35 calibration relays (1,253 windows). " +
    "4) It accuses only when P(malicious) clears t_mal and is the top class. t_mal was searched from 0.25 to 0.85 in steps of 0.01 on relay_validation, keeping false accusations at or below 5%. " +
    "5) Every cited number must match the specialist's own evidence to 1e-6. " +
    "Changes from the Assignment 2 proposal (previously their own slide): fine-tuned specialists instead of zero-shot (zero-shot collaboration 0.56 vs 0.93 for the forest on 300 windows); " +
    "learned arbiter instead of hand-set weights (best fixed-rule macro-F1 0.883); debate and re-query removed (+0.0001 F1, 26 fixed and 26 broken); " +
    "3 training seeds on 2x H100 NVL instead of 5 inference repeats; course partitions with relay_train split into 142 training and 35 calibration relays. The optional Gemma cross-model check (E7) was not run.");

  // ===== 8. Evaluation protocol =====
  pres.addSection({ title: "Evaluation" });
  s = pres.addSlide({ masterName: "Content", sectionTitle: "Evaluation" });
  s.addText("Evaluation: everything frozen before a test split was opened", { placeholder: "title" });
  const prow = (a, b, c, d, hl) => [cell(a, { bold: true, fontFace: "Courier New", fontSize: 11 }), cell(b), cell(c, { align: "right" }), cell(d, { align: "right" })].map((x) => { if (hl) x.options.fill = { color: "F3F7FA" }; return x; });
  s.addTable([
    tableHeader(["Partition", "Role", "Windows", "Relays"]),
    prow("relay_train", "Fine-tuning and forest fitting", "5,055", "142"),
    prow("relay_train", "Arbiter calibration (Cal_R)", "1,253", "35"),
    prow("relay_validation", "Threshold selection", "1,322", "35"),
    prow("relay_test", "Main sealed test (in distribution)", "1,370", "38", true),
    prow("easy_test", "Sealed challenge (clean)", "500", "219", true),
    prow("hard_stress_test", "Sealed challenge (shifted)", "1,000", "245", true),
    prow("case_heldout_test", "Sealed challenge (shifted)", "500", "211", true),
  ], { x: M, y: 1.45, w: 6.6, colW: [2.05, 2.85, 0.9, 0.8], rowH: 0.42, fontFace: BODY, border: { type: "solid", color: P.line, pt: 0.75 }, margin: [0.04, 0.1, 0.04, 0.1] });
  const bx = 7.6, bw = W - M - bx;
  text(s, "Compared against", { x: bx, y: 1.45, w: bw, h: 0.4, fontSize: 16, bold: true });
  const base = [[P.b1, "B1", "Threshold watchdog: accuse when shortfall > 0.73"], [P.b2s, "B2", "Random forests on the same 18 fields: Plain (43 features) and Strong (220 features, 4,000 trees)"], [P.b3, "B3", "Single LLM agent: same base model and seeds, all four views in one prompt, same calibration"]];
  for (let i = 0; i < 3; i++) {
    const y = 2.0 + i * 0.95;
    s.addShape("roundRect", { x: bx, y, w: 0.7, h: 0.5, rectRadius: 0.08, fill: { color: base[i][0] }, line: { color: base[i][0] } });
    text(s, base[i][1], { x: bx, y, w: 0.7, h: 0.5, fontSize: 14, bold: true, align: "center", valign: "middle", color: i === 0 ? P.ink : P.white });
    text(s, base[i][2], { x: bx + 0.9, y: y - 0.05, w: bw - 0.9, h: 0.85, fontSize: 13 });
  }
  card(s, M, 5.15, W - 2 * M, 1.5, { fill: P.light, line: P.light, noShadow: true });
  await badge(s, "FaLock", M + 0.3, 5.45, 0.85, P.navy);
  text(s, [{ text: "Hash-locked freeze, then one sealed run. ", options: { bold: true } },
    { text: "Models, thresholds, the decision rule and the demo case-selection rules were committed first. All four test splits were then scored once: 6,110 test-window inferences, 0 execution failures (Slurm job 1036, 2× H100 NVL, 2 h 9 min)." }],
    { x: M + 1.45, y: 5.25, w: W - 2 * M - 1.75, h: 1.3, fontSize: 14, valign: "middle" });
  s.addNotes("Training, calibration and threshold selection each use different relays, so no relay leaks between stages. relay_test is scored for all three seeds; the challenge splits for the primary seed 41, fixed in advance. 6,110 = 3 x 1,370 + 500 + 1,000 + 500.");

  // ===== 9. In-distribution results =====
  s = pres.addSlide({ masterName: "Content", sectionTitle: "Evaluation" });
  s.addText("On unseen relays, the multi-agent system is the most accurate", { placeholder: "title" });
  s.addChart(pres.charts.BAR, [{ name: "Macro-F1", labels: ["B1 threshold", "B2-Plain RF", "B2-Strong RF", "B3 single agent", "MA multi-agent"], values: [0.4765, 0.9331, 0.9303, 0.9375, 0.9399] }],
    Object.assign({}, chartText, { x: M, y: 1.4, w: 7.4, h: 5.2, barDir: "bar", chartColors: [P.b1, P.b2p, P.b2s, P.b3, P.ma], showValue: true, dataLabelFormatCode: "0.000",
      dataLabelPosition: "outEnd", valAxisMinVal: 0, valAxisMaxVal: 1, valAxisMajorUnit: 0.2, valAxisLabelFormatCode: "0.0", showLegend: false,
      showTitle: true, title: "Macro-F1, relay_test (1,370 windows, 38 relays, seed 41)", barGapWidthPct: 45 }));
  const kx = 8.45, kw = W - M - kx;
  const kp = [["0.9407 ± 0.0033", "mean over seeds 41/42/43; beats both forests on 3 of 3 seeds"], ["1.88%", "honest windows accused (13/691), under the 5% cap like every learned model"], ["4.70%", "uncertain windows accused (11/234), tied lowest"]];
  for (let i = 0; i < 3; i++) {
    const y = 1.5 + i * 1.4;
    text(s, kp[i][0], { x: kx, y, w: kw, h: 0.55, fontSize: 26, bold: true, color: P.ma, fontFace: HEAD });
    text(s, kp[i][1], { x: kx, y: y + 0.55, w: kw, h: 0.7, fontSize: 13, color: P.ink });
  }
  card(s, kx, 5.7, kw, 0.95, { fill: P.light, line: P.light, noShadow: true });
  text(s, "Margins are small: at matched attack recall, false-accusation differences vs B2-Strong have 95% CIs that cross zero.", { x: kx + 0.2, y: 5.75, w: kw - 0.4, h: 0.85, fontSize: 12, color: P.muted, valign: "middle" });
  s.addNotes("Sealed main test (Table 1). MA has the highest Macro-F1, 0.9399 on seed 41 and 0.9407 averaged. B3 at 0.9375 is close and wins on seed 42. The honest reading: a small but consistent edge, not a significant reduction in false accusations (Table 7b).");

  // ===== 10. Distribution shift =====
  s = pres.addSlide({ masterName: "Content", sectionTitle: "Evaluation" });
  s.addText("Under shift, accuracy drops but honest relays stay safer", { placeholder: "title" });
  const splits = ["relay_test", "easy_test", "hard_stress", "case_heldout"];
  const shiftOpts = (title, fmt, max, unit) => Object.assign({}, chartText, { barDir: "col", barGrouping: "clustered", chartColors: [P.b2s, P.b3, P.ma], showValue: true, dataLabelFontSize: 10,
    dataLabelFormatCode: fmt, dataLabelPosition: "outEnd", valAxisMinVal: 0, valAxisMaxVal: max, valAxisMajorUnit: unit, valAxisLabelFormatCode: fmt === "0.00" ? "0.0" : "0",
    showLegend: true, legendPos: "b", showTitle: true, title, barGapWidthPct: 60 });
  s.addChart(pres.charts.BAR, [
    { name: "B2-Strong RF", labels: splits, values: [0.9303, 0.8948, 0.7972, 0.7405] },
    { name: "B3 single agent", labels: splits, values: [0.9375, 0.9191, 0.7183, 0.7033] },
    { name: "MA multi-agent", labels: splits, values: [0.9399, 0.9233, 0.6948, 0.6276] },
  ], Object.assign(shiftOpts("Macro-F1 (higher is better)", "0.00", 1, 0.2), { x: M, y: 1.4, w: 5.95, h: 4.3 }));
  s.addChart(pres.charts.BAR, [
    { name: "B2-Strong RF", labels: splits, values: [1.74, 3.60, 6.44, 18.72] },
    { name: "B3 single agent", labels: splits, values: [1.74, 4.40, 7.56, 17.02] },
    { name: "MA multi-agent", labels: splits, values: [1.88, 3.60, 6.44, 13.19] },
  ], Object.assign(shiftOpts("Honest windows accused, % (lower is better)", "0.0", 20, 5), { x: M + 6.2, y: 1.4, w: 5.95, h: 4.3 }));
  card(s, M, 5.85, W - 2 * M, 0.8, { fill: P.light, line: P.light, noShadow: true });
  text(s, [{ text: "case_heldout_test: ", options: { bold: true } }, { text: "MA accuses 13.2% of honest windows vs 18.7% for B2-Strong, but it abstains on 43% of windows and catches 42.9% of attacks (B2-Strong 61.2%)." }],
    { x: M + 0.3, y: 5.9, w: W - 2 * M - 0.6, h: 0.7, fontSize: 14, valign: "middle" });
  s.addNotes("All four test splits, seed 41, same locked thresholds (Table 2a). MA leads on the two in-distribution splits. On the shifted splits it falls behind the strong forest on Macro-F1, while having the lowest or tied-lowest honest-relay accusation rate. The cost is lower attack recall.");

  // ===== 11. Masking =====
  s = pres.addSlide({ masterName: "Content", sectionTitle: "Evaluation" });
  s.addText("With half the evidence hidden, it abstains instead of guessing", { placeholder: "title" });
  const masks = ["0%", "25%", "50%"];
  const lineOpts = (title, max, unit) => Object.assign({}, chartText, { chartColors: [P.b2p, P.b2s, P.b3, P.ma], lineSize: 2.5, lineDataSymbol: "circle", lineDataSymbolSize: 7,
    showValue: false, valAxisMinVal: 0, valAxisMaxVal: max, valAxisMajorUnit: unit, valAxisLabelFormatCode: "0", showLegend: true, legendPos: "b", showTitle: true, title,
    catAxisTitle: "evidence hidden", showCatAxisTitle: true, catAxisTitleFontSize: 11, catAxisTitleColor: P.muted, catAxisTitleFontFace: BODY });
  s.addChart(pres.charts.LINE, [
    { name: "B2-Plain RF", labels: masks, values: [1.45, 4.34, 10.27] },
    { name: "B2-Strong RF", labels: masks, values: [1.74, 3.91, 13.89] },
    { name: "B3 single agent", labels: masks, values: [1.74, 4.63, 10.85] },
    { name: "MA multi-agent", labels: masks, values: [1.88, 3.62, 8.39] },
  ], Object.assign(lineOpts("Honest windows accused, %", 15, 5), { x: M, y: 1.4, w: 5.95, h: 4.3 }));
  s.addChart(pres.charts.LINE, [
    { name: "B2-Plain RF", labels: masks, values: [14.89, 14.89, 14.16] },
    { name: "B2-Strong RF", labels: masks, values: [14.45, 14.89, 13.94] },
    { name: "B3 single agent", labels: masks, values: [15.04, 14.89, 13.80] },
    { name: "MA multi-agent", labels: masks, values: [15.69, 18.54, 29.71] },
  ], Object.assign(lineOpts("Windows answered “insufficient evidence”, %", 35, 5), { x: M + 6.2, y: 1.4, w: 5.95, h: 4.3 }));
  card(s, M, 5.85, W - 2 * M, 0.8, { fill: P.light, line: P.light, noShadow: true });
  text(s, [{ text: "At 50%: ", options: { bold: true } }, { text: "8.4% honest windows accused vs 13.9% for B2-Strong (40% fewer). The cost: attack recall 70.1% vs 93.0%, and the lowest learned-model Macro-F1 (0.66). At 25%, MA beats both forests (0.873 vs 0.847)." }],
    { x: M + 0.3, y: 5.9, w: W - 2 * M - 0.6, h: 0.7, fontSize: 14, valign: "middle" });
  s.addNotes("E2 on relay_test, seed 41: the same seeded masks hide 0%, 25% or 50% of the 12 causal evidence units for every method (Table 4). The baselines keep abstention flat and start accusing. MA nearly doubles its abstentions, which is the behaviour the proposal hypothesised.");

  // ===== 12. Ablations =====
  s = pres.addSlide({ masterName: "Content", sectionTitle: "Evaluation" });
  s.addText("What each component contributes", { placeholder: "title" });
  s.addChart(pres.charts.BAR, [{ name: "Macro-F1", labels: ["Learned arbiter", "Equal-weight mean", "Majority vote", "Proposal-style veto"], values: [0.9407, 0.8682, 0.7693, 0.6480] }],
    Object.assign({}, chartText, { x: M, y: 1.4, w: 6.4, h: 5.25, barDir: "bar", chartColors: [P.ma, P.b2s, P.b2s, P.b2s], showValue: true, dataLabelFormatCode: "0.000",
      dataLabelPosition: "outEnd", valAxisMinVal: 0, valAxisMaxVal: 1, valAxisMajorUnit: 0.2, valAxisLabelFormatCode: "0.0", showLegend: false,
      showTitle: true, title: "E5: same four specialists, different arbiter (relay_test, 3-seed mean)", barGapWidthPct: 45 }));
  const ab = [
    ["FaUsers", "E3 · remove one specialist", "In distribution every role helps (congestion most: −0.13 F1). On case_heldout_test, removing link raises F1 by +0.042: isolated roles miscalibrate under shift."],
    ["FaCheckDouble", "E4 · citation verifier", "1,796 of 1,800 test generations cite exact values (99.78%). The 4 failures (3 truncated witness outputs) were caught and logged. It checks copying, not reasoning."],
    ["FaRandom", "E6 · debate round", "+0.0001 F1 in development (26 fixed, 26 broken), so it was removed before the freeze."],
  ];
  for (let i = 0; i < 3; i++) {
    const x = 7.35, y = 1.45 + i * 1.77, w = W - M - x, h = 1.57;
    card(s, x, y, w, h);
    await badge(s, ab[i][0], x + 0.2, y + 0.22, 0.55, P.ma);
    text(s, ab[i][1], { x: x + 0.95, y: y + 0.18, w: w - 1.1, h: 0.4, fontSize: 15, bold: true });
    text(s, ab[i][2], { x: x + 0.95, y: y + 0.58, w: w - 1.15, h: 0.95, fontSize: 12, color: P.ink });
  }
  s.addNotes("E5 (Table 5c): the learned arbiter is worth 0.07 to 0.29 Macro-F1 over unlearned combiners; the proposal-style veto almost never accuses (0.14% false accusations) but catches only about 60% of attacks. E3 (Table 5a) is the mechanism behind the shift result. E4 (Table 5b): 4 failures = 3 witness truncations at the 300-token limit plus 1 mobility failure.");

  // ===== 13. Worked case =====
  s = pres.addSlide({ masterName: "Content", sectionTitle: "Evaluation" });
  s.addText("One case end to end: an honest relay cleared", { placeholder: "title" });
  card(s, M, 1.45, 3.9, 5.2);
  text(s, "MEDIUM_03328 · relay N73", { x: M + 0.25, y: 1.6, w: 3.4, h: 0.35, fontSize: 12, fontFace: "Courier New", color: P.muted });
  text(s, "Truth: honest link degradation", { x: M + 0.25, y: 1.95, w: 3.4, h: 0.4, fontSize: 15, bold: true });
  const ev = [["60.3%", "packets not forwarded"], ["−80.8 dBm", "mean upstream RSSI (weak)"], ["16.7 m/s", "speed, 4 route changes"], ["40.7%", "queue occupancy (relay’s claim)"], ["1", "fresh neighbour report"]];
  for (let i = 0; i < ev.length; i++) {
    const y = 2.5 + i * 0.72;
    text(s, ev[i][0], { x: M + 0.25, y, w: 1.55, h: 0.6, fontSize: 18, bold: true, color: P.navy, valign: "middle" });
    text(s, ev[i][1], { x: M + 1.85, y, w: 1.9, h: 0.6, fontSize: 12, color: P.muted, valign: "middle" });
  }
  const roles = ["Link", "Congestion", "Mobility", "Witness"];
  s.addChart(pres.charts.BAR, [
    { name: "P(benign)", labels: roles, values: [0.466, 0.819, 0.479, 0.686] },
    { name: "P(insufficient)", labels: roles, values: [0.171, 0.030, 0.174, 0.073] },
    { name: "P(malicious)", labels: roles, values: [0.363, 0.151, 0.347, 0.240] },
  ], Object.assign({}, chartText, { x: 4.75, y: 1.4, w: 4.6, h: 4.1, barDir: "bar", barGrouping: "percentStacked", chartColors: [P.benign, P.insuff, P.mal],
    showValue: true, dataLabelPosition: "ctr", dataLabelFormatCode: '[<0.1]"";0.00', dataLabelColor: P.white, valAxisHidden: true, valGridLine: { style: "none" },
    showLegend: true, legendPos: "b", showTitle: true, title: "Specialist probabilities", catAxisOrientation: "maxMin", barGapWidthPct: 40 }));
  text(s, "12 of 12 cited values verified to 1e-6", { x: 4.85, y: 5.6, w: 4.4, h: 0.35, fontSize: 12, italic: true, color: P.muted });
  const ox = 9.6, ow = W - M - ox;
  card(s, ox, 1.45, ow, 2.45);
  text(s, "MA verdict", { x: ox + 0.25, y: 1.6, w: ow - 0.5, h: 0.35, fontSize: 13, bold: true, color: P.muted });
  pill(s, "benign", ox + 0.25, 2.05, ow - 0.5, P.benign, 0.45, 15);
  text(s, "Paid; no reputation lost. B3 also benign.", { x: ox + 0.25, y: 2.65, w: ow - 0.5, h: 1.1, fontSize: 13 });
  card(s, ox, 4.05, ow, 2.6);
  text(s, "B2-Strong verdict", { x: ox + 0.25, y: 4.2, w: ow - 0.5, h: 0.35, fontSize: 13, bold: true, color: P.muted });
  pill(s, "malicious", ox + 0.25, 4.65, ow - 0.5, P.mal, 0.45, 15);
  text(s, "Wrongful −0.1 reputation and 1 payment withheld.", { x: ox + 0.25, y: 5.25, w: ow - 0.5, h: 1.2, fontSize: 13 });
  text(s, "Not cherry-picked: cases were chosen by rules committed before test outputs were opened. Across relay_test, MA is right where B2-Strong is wrong on 35 windows; the reverse holds on 25.", { x: 4.85, y: 5.95, w: 4.5, h: 0.75, fontSize: 11, color: P.muted });
  s.addNotes("Pre-registered worked trace, rule 1. Heavy loss plus one neighbour confirming it would trip a loss-based detector, but the upstream link is below the -79.2 dBm obstruction cutoff and the relay is moving fast. All four specialists lean benign; the arbiter returns benign. The deck's companion demo also shows a case where MA is wrong and the forests are right (MEDIUM_03607).");

  // ===== 14. Cost & limitations =====
  pres.addSection({ title: "Close" });
  s = pres.addSlide({ masterName: "Content", sectionTitle: "Close" });
  s.addText("Cost and limitations", { placeholder: "title" });
  s.addTable([
    tableHeader(["Method", "Model calls / window", "Time / window", "Training (1 seed)"]),
    [cell("B2-Strong RF", { bold: true }), cell("0", { align: "center" }), cell("~0.008 s CPU", { align: "center" }), cell("~35 s CPU", { align: "center" })],
    [cell("B3 single agent", { bold: true }), cell("1", { align: "center" }), cell("0.151 s GPU", { align: "center" }), cell("3.43 GPU-h", { align: "center" })],
    [cell("MA multi-agent", { bold: true, color: P.ma }), cell("4", { align: "center" }), cell("0.187 s GPU", { align: "center" }), cell("4.78 GPU-h", { align: "center" })],
  ], { x: M, y: 1.45, w: 6.3, colW: [1.8, 1.5, 1.5, 1.5], rowH: [0.55, 0.5, 0.5, 0.5], fontFace: BODY, border: { type: "solid", color: P.line, pt: 0.75 }, margin: [0.05, 0.1, 0.05, 0.1] });
  text(s, "Measured on 2× H100 NVL, relay_test, seed 41. Training time includes calibration. No paid APIs. Serving four 9B adapters needs about 20 GiB of GPU memory at the RSU.", { x: M, y: 3.65, w: 6.3, h: 0.9, fontSize: 12, color: P.muted });
  await badge(s, "FaServer", M, 4.75, 0.7, P.navy);
  text(s, [{ text: "Where it fits", options: { bold: true, breakLine: true } }, { text: "RSU or edge deployments where auditable evidence and few false accusations matter more than millisecond CPU inference." }],
    { x: M + 0.95, y: 4.65, w: 5.35, h: 1.6, fontSize: 14 });
  const lx2 = 7.4, lw2 = W - M - lx2;
  card(s, lx2, 1.45, lw2, 5.2);
  text(s, "Limitations", { x: lx2 + 0.3, y: 1.6, w: lw2 - 0.6, h: 0.45, fontSize: 17, bold: true });
  text(s, bullets([
    "Isolated specialists miscalibrate under distribution shift (E3).",
    "The dataset has no mobility-loss label and no packet-level timing or packet types, so packet matching was not possible.",
    "Reputation and payment come from a simulated ledger, not a blockchain.",
    "E4 verifies exact citation of values, not the quality of the reasoning.",
    "Validation results are optimistic: failure analysis on validation informed development (Amendment 1). Claims rest on the sealed test splits.",
  ], 15), { x: lx2 + 0.3, y: 2.2, w: lw2 - 0.6, h: 4.3 });
  s.addNotes("Cost from Table 7a. MA is 1.24 times slower than B3 per window and far heavier than a CPU forest. Generating the citation JSON adds about 5 s per specialist in eager mode; verdicts only need the first-token probabilities.");

  // ===== 15. Demo =====
  s = pres.addSlide({ masterName: "Content", sectionTitle: "Close" });
  s.addText("Live demo: replaying the sealed test, window by window", { placeholder: "title" });
  const dm = [
    ["FaPlay", "Replay", "Step through all four sealed test splits. Watch the four specialists feed the arbiter, then reveal the true label."],
    ["FaFlask", "Stories", "The five pre-selected cases, with what-ifs: hide 25% or 50% of evidence, remove a specialist, swap the arbiter, tamper with a citation."],
    ["FaMicrochip", "Live mode (optional)", "Runs all four adapters on one H100 in about 0.28 s per window, including a sandbox for custom sensor readings."],
  ];
  for (let i = 0; i < 3; i++) {
    const x = M + i * 4.13, y = 1.5, w = 3.83, h = 3.6;
    card(s, x, y, w, h);
    await badge(s, dm[i][0], x + 0.3, y + 0.3, 0.75, P.ma);
    text(s, dm[i][1], { x: x + 0.3, y: y + 1.25, w: w - 0.6, h: 0.5, fontSize: 20, bold: true, fontFace: HEAD, color: P.navy });
    text(s, dm[i][2], { x: x + 0.3, y: y + 1.85, w: w - 0.6, h: 1.6, fontSize: 14 });
  }
  card(s, M, 5.35, W - 2 * M, 1.3, { fill: P.light, line: P.light, noShadow: true });
  await badge(s, "FaShieldAlt", M + 0.3, 5.6, 0.8, P.navy);
  text(s, "On start-up the app recomputes every arbiter decision from exported parameters and checks it against the frozen output: zero mismatches required. It runs locally on 127.0.0.1, needs no GPU for replay, and keeps labels hidden until you reveal them.",
    { x: M + 1.4, y: 5.45, w: W - 2 * M - 1.7, h: 1.1, fontSize: 14, valign: "middle" });
  s.addNotes("Run: python scripts/run_demo.py --bundle-dir artifacts/local/demo_bundle/seed_41 (see demo/README.md). Suggested walk-through: Stories, case 1 (honest relay cleared), then case 4 (MA wrong, forests right), then the 50% masking toggle.");

  // ===== 16. Closing =====
  s = pres.addSlide({ masterName: "Closing", sectionTitle: "Close" });
  s.addText("Takeaways", { placeholder: "title" });
  const tk = [["FaCheck", P.benign, "Highest accuracy on unseen relays (Macro-F1 0.941), with the fewest uncertain windows accused."],
    ["FaShieldAlt", P.insuff, "With missing evidence or under shift it abstains rather than accuse: lowest honest-relay accusations on case_heldout_test (13.2%) and at 50% masking (8.4%)."],
    ["FaSearch", P.mal, "Role isolation is a trade-off: under shift the isolated specialists lose calibration, and random forests stay more accurate there."]];
  for (let i = 0; i < 3; i++) {
    const y = 2.35 + i * 1.3;
    await badge(s, tk[i][0], M, y, 0.75, tk[i][1]);
    text(s, tk[i][2], { x: M + 1.05, y: y - 0.1, w: 7.6, h: 0.95, fontSize: 18, color: P.white, valign: "middle" });
  }
  s.addShape("line", { x: 9.35, y: 2.35, w: 0, h: 3.55, line: { color: "3A5270", width: 1 } });
  text(s, "Questions?", { x: 9.7, y: 3.6, w: 3.0, h: 1.0, fontSize: 36, bold: true, color: P.white, fontFace: HEAD, valign: "middle" });
  s.addNotes("Close on the three takeaways, then open the demo or take questions.");

  await pres.writeFile({ fileName: OUT });
  await applyThemeColors(OUT);
  console.log("wrote", OUT);
}

// Write the palette into the theme so edits in PowerPoint pick up the same colours.
async function applyThemeColors(file) {
  const fs = require("fs");
  const zip = await JSZip.loadAsync(fs.readFileSync(file));
  const c = THEME.colors;
  const slot = (tag, hex) => `<a:${tag}><a:srgbClr val="${hex}"/></a:${tag}>`;
  const scheme = `<a:clrScheme name="${THEME.name}">` + slot("dk1", c.dk1) + slot("lt1", c.lt1) + slot("dk2", c.dk2) + slot("lt2", c.lt2) +
    ["accent1", "accent2", "accent3", "accent4", "accent5", "accent6", "hlink", "folHlink"].map((k) => slot(k, c[k])).join("") + "</a:clrScheme>";
  for (const name of Object.keys(zip.files).filter((n) => /^ppt\/theme\/theme\d+\.xml$/.test(n))) {
    const xml = await zip.file(name).async("string");
    zip.file(name, xml.replace(/<a:clrScheme[\s\S]*?<\/a:clrScheme>/, scheme));
  }
  // Drop bare folder entries (they break cloud co-editing). zip.remove() would also delete the
  // folder's files, so delete the entry itself.
  for (const [name, entry] of Object.entries(zip.files)) if (entry.dir) delete zip.files[name];
  fs.writeFileSync(file, await zip.generateAsync({ type: "nodebuffer", compression: "DEFLATE" }));
}

build().catch((e) => { console.error(e); process.exit(1); });
