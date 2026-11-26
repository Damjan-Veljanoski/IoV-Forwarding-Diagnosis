"""Build the single-column COSC 630/788 Final Project Report (HTML + PDF).

Reads the five publication figures from the submitted code archive
(release/IoV_Forwarding_Diagnosis_Submission.zip, results/figures/), so the report shows exactly
the figures the archive ships, with the same display names. Embeds them as base64 data URIs
alongside a vector SVG architecture diagram, writes paper/final_report.html, and renders
paper/COSC630_Final_Report.pdf via headless Microsoft Edge / Chrome.
"""

from __future__ import annotations

import base64
from pathlib import Path
import subprocess
import sys
import zipfile

ROOT = Path(__file__).resolve().parents[1]
SUBMISSION_ZIP = ROOT / "release" / "IoV_Forwarding_Diagnosis_Submission.zip"
FIG_MEMBER = "IoV_Forwarding_Diagnosis_Submission/results/figures/{name}"
OUT_DIR = ROOT / "paper"
HTML_PATH = OUT_DIR / "final_report.html"
PDF_PATH = OUT_DIR / "COSC630_Final_Report.pdf"


def img_data_uri(name: str) -> str:
    if not SUBMISSION_ZIP.is_file():
        raise FileNotFoundError(f"Missing submission archive (build it with scripts/build_submission_zip.py): {SUBMISSION_ZIP}")
    with zipfile.ZipFile(SUBMISSION_ZIP) as zf:
        try:
            data = zf.read(FIG_MEMBER.format(name=name))
        except KeyError:
            raise FileNotFoundError(f"Missing figure in submission archive: {name}") from None
    b64 = base64.b64encode(data).decode("ascii")
    return f"data:image/png;base64,{b64}"


ARCH_SVG = """
<svg viewBox="0 0 820 358" width="100%" xmlns="http://www.w3.org/2000/svg" style="display:block;margin:0 auto;max-width:760px;">
  <defs>
    <marker id="arr" viewBox="0 0 10 10" refX="8.5" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse">
      <path d="M 0 1 L 10 5 L 0 9 z" fill="#475467"/>
    </marker>
    <marker id="arr-teal" viewBox="0 0 10 10" refX="8.5" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse">
      <path d="M 0 1 L 10 5 L 0 9 z" fill="#0f5c5c"/>
    </marker>
    <marker id="arr-purp" viewBox="0 0 10 10" refX="8.5" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse">
      <path d="M 0 1 L 10 5 L 0 9 z" fill="#4f46a5"/>
    </marker>
  </defs>

  <!-- Stage 1: Raw Input & Contract -->
  <rect x="115" y="6" width="590" height="44" rx="7" fill="#f8fafc" stroke="#334155" stroke-width="1.4"/>
  <text x="410" y="24" text-anchor="middle" font-family="Segoe UI, Arial, sans-serif" font-size="11.5" font-weight="700" fill="#0f172a">
    Observable Telemetry Window (Relay r, Window t) — 18 Allowlisted Paths
  </text>
  <text x="410" y="40" text-anchor="middle" font-family="Segoe UI, Arial, sans-serif" font-size="9.2" fill="#475467">
    Strict allowlist projection (DATA_CONTRACT.md) · Labels &amp; metadata excluded · Explicit missingness &amp; provenance
  </text>

  <!-- Fan-out arrows to 4 tools -->
  <path d="M 320 50 L 105 78" fill="none" stroke="#475467" stroke-width="1.3" marker-end="url(#arr)"/>
  <path d="M 380 50 L 308 78" fill="none" stroke="#475467" stroke-width="1.3" marker-end="url(#arr)"/>
  <path d="M 440 50 L 512 78" fill="none" stroke="#475467" stroke-width="1.3" marker-end="url(#arr)"/>
  <path d="M 500 50 L 715 78" fill="none" stroke="#475467" stroke-width="1.3" marker-end="url(#arr)"/>

  <!-- Stage 2: 4 Role-Isolated Evidence Tools + LoRA Specialists -->
  <!-- Link -->
  <rect x="14" y="80" width="182" height="84" rx="7" fill="#eef7f6" stroke="#0f5c5c" stroke-width="1.4"/>
  <text x="105" y="98" text-anchor="middle" font-family="Segoe UI, Arial, sans-serif" font-size="11" font-weight="700" fill="#0f5c5c">Link Specialist (LoRA)</text>
  <text x="105" y="113" text-anchor="middle" font-family="Segoe UI, Arial, sans-serif" font-size="9.2" fill="#334155">Tool: inspect_link(case)</text>
  <text x="105" y="127" text-anchor="middle" font-family="Segoe UI, Arial, sans-serif" font-size="8.8" fill="#475467">RSSI up/down/watchdog + loss</text>
  <rect x="28" y="137" width="154" height="18" rx="4" fill="#ffffff" stroke="#99d5cf" stroke-width="0.9"/>
  <text x="105" y="149" text-anchor="middle" font-family="Consolas, monospace" font-size="8.5" fill="#0f5c5c">p6(N,L,C,B,S,U) + cites</text>

  <!-- Congestion -->
  <rect x="217" y="80" width="182" height="84" rx="7" fill="#eef7f6" stroke="#0f5c5c" stroke-width="1.4"/>
  <text x="308" y="98" text-anchor="middle" font-family="Segoe UI, Arial, sans-serif" font-size="11" font-weight="700" fill="#0f5c5c">Congestion Specialist</text>
  <text x="308" y="113" text-anchor="middle" font-family="Segoe UI, Arial, sans-serif" font-size="9.2" fill="#334155">Tool: inspect_congestion(case)</text>
  <text x="308" y="127" text-anchor="middle" font-family="Segoe UI, Arial, sans-serif" font-size="8.8" fill="#475467">Queue claim, drops, delay + loss</text>
  <rect x="231" y="137" width="154" height="18" rx="4" fill="#ffffff" stroke="#99d5cf" stroke-width="0.9"/>
  <text x="308" y="149" text-anchor="middle" font-family="Consolas, monospace" font-size="8.5" fill="#0f5c5c">p6(N,L,C,B,S,U) + cites</text>

  <!-- Mobility -->
  <rect x="421" y="80" width="182" height="84" rx="7" fill="#eef7f6" stroke="#0f5c5c" stroke-width="1.4"/>
  <text x="512" y="98" text-anchor="middle" font-family="Segoe UI, Arial, sans-serif" font-size="11" font-weight="700" fill="#0f5c5c">Mobility Specialist</text>
  <text x="512" y="113" text-anchor="middle" font-family="Segoe UI, Arial, sans-serif" font-size="9.2" fill="#334155">Tool: inspect_mobility(case)</text>
  <text x="512" y="127" text-anchor="middle" font-family="Segoe UI, Arial, sans-serif" font-size="8.8" fill="#475467">Speed, heading, route changes</text>
  <rect x="435" y="137" width="154" height="18" rx="4" fill="#ffffff" stroke="#99d5cf" stroke-width="0.9"/>
  <text x="512" y="149" text-anchor="middle" font-family="Consolas, monospace" font-size="8.5" fill="#0f5c5c">p6(N,L,C,B,S,U) + cites</text>

  <!-- Witness -->
  <rect x="624" y="80" width="182" height="84" rx="7" fill="#eef7f6" stroke="#0f5c5c" stroke-width="1.4"/>
  <text x="715" y="98" text-anchor="middle" font-family="Segoe UI, Arial, sans-serif" font-size="11" font-weight="700" fill="#0f5c5c">Witness Specialist</text>
  <text x="715" y="113" text-anchor="middle" font-family="Segoe UI, Arial, sans-serif" font-size="9.2" fill="#334155">Tool: inspect_witness(case)</text>
  <text x="715" y="127" text-anchor="middle" font-family="Segoe UI, Arial, sans-serif" font-size="8.8" fill="#475467">Watchdog &amp; neighbor reports</text>
  <rect x="638" y="137" width="154" height="18" rx="4" fill="#ffffff" stroke="#99d5cf" stroke-width="0.9"/>
  <text x="715" y="149" text-anchor="middle" font-family="Consolas, monospace" font-size="8.5" fill="#0f5c5c">p6(N,L,C,B,S,U) + cites</text>

  <!-- Isolation dashed dividers -->
  <line x1="206" y1="84" x2="206" y2="160" stroke="#cbd5e1" stroke-width="1" stroke-dasharray="3,3"/>
  <line x1="410" y1="84" x2="410" y2="160" stroke="#cbd5e1" stroke-width="1" stroke-dasharray="3,3"/>
  <line x1="613" y1="84" x2="613" y2="160" stroke="#cbd5e1" stroke-width="1" stroke-dasharray="3,3"/>

  <!-- Arrows down to Arbiter (left/center) and Verifier (right) -->
  <path d="M 105 164 L 220 198" fill="none" stroke="#0f5c5c" stroke-width="1.3" marker-end="url(#arr-teal)"/>
  <path d="M 308 164 L 270 198" fill="none" stroke="#0f5c5c" stroke-width="1.3" marker-end="url(#arr-teal)"/>
  <path d="M 512 164 L 325 198" fill="none" stroke="#0f5c5c" stroke-width="1.3" marker-end="url(#arr-teal)"/>
  <path d="M 715 164 L 385 198" fill="none" stroke="#0f5c5c" stroke-width="1.3" marker-end="url(#arr-teal)"/>

  <!-- Dashed arrows to Provenance Verifier -->
  <path d="M 715 164 L 665 198" fill="none" stroke="#4f46a5" stroke-width="1.2" stroke-dasharray="4,3" marker-end="url(#arr-purp)"/>
  <path d="M 512 164 L 610 198" fill="none" stroke="#4f46a5" stroke-width="1.2" stroke-dasharray="4,3" marker-end="url(#arr-purp)"/>

  <!-- Stage 3A: Multinomial Logistic Arbiter -->
  <rect x="16" y="200" width="484" height="66" rx="7" fill="#eef2ff" stroke="#4f46a5" stroke-width="1.4"/>
  <text x="258" y="218" text-anchor="middle" font-family="Segoe UI, Arial, sans-serif" font-size="11.2" font-weight="700" fill="#312e81">
    Multinomial Logistic Arbiter (fitted on Cal_R) + Asymmetric FAR Gate
  </text>
  <text x="258" y="234" text-anchor="middle" font-family="Segoe UI, Arial, sans-serif" font-size="9.0" fill="#334155">
    48 features (4 × [p6, log p6]) → StandardScaler + L2 LogisticRegression fitted on 35 Cal_R relays
  </text>
  <text x="258" y="249" text-anchor="middle" font-family="Segoe UI, Arial, sans-serif" font-size="9.0" fill="#334155">
    Accuse iff P(malicious) ≥ t_mal (locked on relay_validation at FAR ≤ 5%) AND argmax = malicious
  </text>

  <!-- Stage 3B: Deterministic Provenance Verifier -->
  <rect x="520" y="200" width="284" height="66" rx="7" fill="#fdf4ff" stroke="#7e22ce" stroke-width="1.4"/>
  <text x="662" y="218" text-anchor="middle" font-family="Segoe UI, Arial, sans-serif" font-size="11" font-weight="700" fill="#581c87">
    Deterministic 1e-6 Verifier (E4)
  </text>
  <text x="662" y="234" text-anchor="middle" font-family="Segoe UI, Arial, sans-serif" font-size="9.0" fill="#334155">
    Checks JSON parse, own-view path existence,
  </text>
  <text x="662" y="248" text-anchor="middle" font-family="Segoe UI, Arial, sans-serif" font-size="9.0" fill="#334155">
    and |cited − observed| ≤ 1e-6 (rejects truncations)
  </text>

  <!-- Arrows to Stage 4: Verdict & MockLedger -->
  <path d="M 258 266 L 258 294" fill="none" stroke="#4f46a5" stroke-width="1.4" marker-end="url(#arr-purp)"/>
  <path d="M 662 266 L 662 294" fill="none" stroke="#7e22ce" stroke-width="1.2" stroke-dasharray="4,3" marker-end="url(#arr-purp)"/>

  <!-- Stage 4A: Final Diagnosis + MockLedger -->
  <rect x="16" y="296" width="484" height="54" rx="7" fill="#fff7ed" stroke="#c2410c" stroke-width="1.4"/>
  <text x="258" y="313" text-anchor="middle" font-family="Segoe UI, Arial, sans-serif" font-size="10.8" font-weight="700" fill="#9a3412">
    Final Verdict ∈ {benign, insufficient_evidence, malicious} → MockLedger
  </text>
  <text x="258" y="329" text-anchor="middle" font-family="Segoe UI, Arial, sans-serif" font-size="8.4" fill="#431407">
    malicious: −0.1 rep (cap 1.0/relay) &amp; withhold 1.0 pay · benign: paid · insufficient_evidence: paid + re-diagnose flag
  </text>
  <text x="258" y="342" text-anchor="middle" font-family="Segoe UI, Arial, sans-serif" font-size="8.0" fill="#7c2d12">
    (Round-2 debate evaluated in development, E6: +0.0001 F1 [−0.0050, +0.0052], 26 repaired / 26 spoiled → pruned before freeze)
  </text>

  <!-- Stage 4B: Traceable Output Record -->
  <rect x="520" y="296" width="284" height="54" rx="7" fill="#f8fafc" stroke="#475467" stroke-width="1.3"/>
  <text x="662" y="315" text-anchor="middle" font-family="Segoe UI, Arial, sans-serif" font-size="10.8" font-weight="700" fill="#0f172a">
    Audit Trace Record (JSONL)
  </text>
  <text x="662" y="331" text-anchor="middle" font-family="Segoe UI, Arial, sans-serif" font-size="9" fill="#475467">
    Verdict, calibrated p3, verified citations,
  </text>
  <text x="662" y="343" text-anchor="middle" font-family="Segoe UI, Arial, sans-serif" font-size="9" fill="#475467">
    role disagreement, runtime &amp; execution status
  </text>
</svg>
"""


def build_html() -> str:
    fig1 = img_data_uri("fig1_split_regime_comparison.png")
    fig2 = img_data_uri("fig2_e2_masking_tradeoff.png")
    fig3 = img_data_uri("fig3_e3_role_and_e5_arbiter_ablations.png")
    fig4 = img_data_uri("fig4_e8_scenarios_and_ledger.png")
    fig5 = img_data_uri("fig5_far_recall_operating_curves.png")

    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>Agentic AI-Based Forwarding Diagnosis in Crowdsourced IoV Networks — Final Report</title>
<style>
  @page {{
    size: A4 portrait;
    margin: 18mm 18mm 20mm 18mm;
    @bottom-left {{
      content: "COSC 630/788 · Advanced Computer Networks · Track 1 Final Report";
      font-family: "Segoe UI", Arial, sans-serif;
      font-size: 8.5pt;
      color: #64748b;
    }}
    @bottom-right {{
      content: "Page " counter(page) " of " counter(pages);
      font-family: "Segoe UI", Arial, sans-serif;
      font-size: 8.5pt;
      color: #64748b;
    }}
  }}
  @page :first {{
    @bottom-left {{ content: none; }}
    @bottom-right {{ content: none; }}
  }}
  * {{ box-sizing: border-box; }}
  body {{
    font-family: "Segoe UI", "Calibri", Arial, sans-serif;
    font-size: 9.7pt;
    line-height: 1.48;
    color: #1e293b;
    margin: 0;
    padding: 0;
  }}
  /* Title Page */
  .title-page {{
    page-break-after: always;
    display: flex;
    flex-direction: column;
    justify-content: space-between;
    min-height: 252mm;
    padding: 14mm 4mm 6mm 4mm;
    text-align: center;
  }}
  .tp-top {{
    margin-top: 8mm;
  }}
  .tp-course {{
    font-size: 11pt;
    color: #475467;
    letter-spacing: 0.03em;
    margin-bottom: 4px;
  }}
  .tp-subcourse {{
    font-size: 10.5pt;
    color: #64748b;
    margin-bottom: 18mm;
  }}
  .tp-title {{
    font-size: 23pt;
    font-weight: 800;
    color: #0f172a;
    line-height: 1.18;
    margin: 0 auto 7mm auto;
    max-width: 155mm;
  }}
  .tp-track {{
    font-size: 12.5pt;
    font-weight: 600;
    color: #0f5c5c;
    margin-bottom: 16mm;
  }}
  .tp-table {{
    margin: 0 auto 14mm auto;
    border-collapse: collapse;
    width: 105mm;
    font-size: 10pt;
  }}
  .tp-table th {{
    background: #f1f5f9;
    color: #0f172a;
    font-weight: 700;
    border: 1px solid #cbd5e1;
    padding: 7px 12px;
    text-align: left;
  }}
  .tp-table td {{
    border: 1px solid #cbd5e1;
    padding: 7px 12px;
    text-align: left;
  }}
  .tp-abstract {{
    text-align: left;
    background: #f8fafc;
    border: 1px solid #cbd5e1;
    border-left: 4px solid #0f5c5c;
    border-radius: 5px;
    padding: 11px 14px;
    margin: 6mm auto 10mm auto;
    font-size: 9.2pt;
    line-height: 1.46;
  }}
  .tp-abstract h3 {{
    margin: 0 0 5px 0;
    font-size: 10pt;
    color: #0f5c5c;
    text-transform: uppercase;
    letter-spacing: 0.05em;
  }}
  .tp-meta {{
    font-size: 9.2pt;
    color: #475467;
    margin-top: 6mm;
  }}

  /* Headings */
  h1 {{
    font-size: 14pt;
    font-weight: 800;
    color: #0f172a;
    border-bottom: 1.6px solid #0f5c5c;
    padding-bottom: 3px;
    margin: 18px 0 8px 0;
    page-break-after: avoid;
    break-after: avoid;
  }}
  h2 {{
    font-size: 11.2pt;
    font-weight: 700;
    color: #0f5c5c;
    margin: 13px 0 5px 0;
    page-break-after: avoid;
    break-after: avoid;
  }}
  h3 {{
    font-size: 10pt;
    font-weight: 700;
    color: #1e293b;
    margin: 9px 0 3px 0;
    page-break-after: avoid;
    break-after: avoid;
  }}
  p {{
    margin: 0 0 7px 0;
    text-align: justify;
  }}
  ul, ol {{
    margin: 3px 0 8px 0;
    padding-left: 18px;
  }}
  li {{
    margin-bottom: 3.5px;
    text-align: justify;
  }}
  code {{
    font-family: "Cascadia Mono", Consolas, monospace;
    font-size: 8.4pt;
    background: #f1f5f9;
    padding: 0.5px 3.5px;
    border-radius: 3px;
    color: #0f172a;
  }}

  /* Callout boxes */
  .callout {{
    background: #f8fafc;
    border: 1px solid #cbd5e1;
    border-left: 3.5px solid #1f4e79;
    border-radius: 4px;
    padding: 8px 11px;
    margin: 9px 0;
    font-size: 9.2pt;
    break-inside: avoid;
  }}
  .callout.teal {{ border-left-color: #0f5c5c; background: #f2fafa; }}
  .callout.amber {{ border-left-color: #b45309; background: #fffbeb; }}
  .callout strong.label {{ color: #0f172a; }}

  /* Tables */
  table.data {{
    width: 100%;
    border-collapse: collapse;
    margin: 7px 0 11px 0;
    font-size: 8.0pt;
    line-height: 1.32;
    break-inside: avoid;
  }}
  table.data.tight {{
    font-size: 7.5pt;
    line-height: 1.28;
  }}
  table.data.breakable {{
    break-inside: auto;
  }}
  table.data.breakable tr {{
    break-inside: avoid;
  }}
  table.data thead {{
    display: table-header-group;
  }}
  table.data th {{
    background: #1e3a5f;
    color: #ffffff;
    font-weight: 700;
    padding: 5px 5.5px;
    border: 1px solid #1e3a5f;
    text-align: left;
    vertical-align: bottom;
  }}
  table.data th code {{
    background: rgba(255, 255, 255, 0.16);
    color: #ffffff;
  }}
  table.data td {{
    padding: 4.2px 5.5px;
    border: 1px solid #cbd5e1;
    vertical-align: top;
  }}
  table.data tbody tr:nth-child(even) {{
    background: #f8fafc;
  }}
  table.data tr.hl {{
    background: #e6f4f1 !important;
    font-weight: 600;
  }}
  table.data tr.sep td {{
    border-top: 1.6px solid #64748b;
  }}
  .num {{
    text-align: right;
    font-variant-numeric: tabular-nums;
    white-space: nowrap;
  }}
  .ctr {{ text-align: center; }}
  .cap {{
    font-size: 8.6pt;
    color: #334155;
    margin: 8px 0 3px 0;
    page-break-after: avoid;
    break-after: avoid;
  }}
  .cap strong {{ color: #0f172a; }}
  .tnote {{
    font-size: 7.9pt;
    color: #475467;
    margin: -6px 0 10px 0;
    line-height: 1.35;
  }}

  /* Figures */
  figure {{
    margin: 10px 0 12px 0;
    padding: 8px 10px 6px 10px;
    border: 1px solid #e2e8f0;
    border-radius: 6px;
    background: #ffffff;
    break-inside: avoid;
  }}
  figure img {{
    display: block;
    width: 100%;
    height: auto;
    margin: 0 auto;
  }}
  figure img.narrow {{
    width: 82%;
  }}
  figcaption {{
    font-size: 8.4pt;
    color: #334155;
    margin-top: 6px;
    line-height: 1.38;
    text-align: justify;
  }}
  figcaption strong {{ color: #0f172a; }}

  /* Case Study Cards */
  .case-card {{
    border: 1px solid #cbd5e1;
    border-radius: 6px;
    padding: 8px 11px;
    margin: 8px 0;
    background: #ffffff;
    break-inside: avoid;
  }}
  .case-head {{
    display: flex;
    justify-content: space-between;
    align-items: center;
    gap: 10px;
    border-bottom: 1px solid #e2e8f0;
    padding-bottom: 4px;
    margin-bottom: 5px;
  }}
  .case-title {{
    font-size: 9.4pt;
    font-weight: 700;
    color: #0f172a;
  }}
  .badge {{
    font-size: 7.6pt;
    font-weight: 700;
    padding: 2px 8px;
    border-radius: 999px;
    white-space: nowrap;
    flex-shrink: 0;
  }}
  .b-ok {{ background: #dcfce7; color: #166534; }}
  .b-atk {{ background: #fee2e2; color: #991b1b; }}
  .b-uns {{ background: #fef3c7; color: #92400e; }}
  .b-err {{ background: #ede9fe; color: #5b21b6; }}
  .case-meta {{
    font-size: 8.3pt;
    color: #475467;
    margin-bottom: 4px;
    font-family: "Cascadia Mono", Consolas, monospace;
  }}
  .case-body {{
    font-size: 8.9pt;
    line-height: 1.42;
  }}
  .case-body p {{ margin: 0 0 4px 0; }}
  .case-body p:last-child {{ margin-bottom: 0; }}

  /* Equation block */
  .eq {{
    background: #f8fafc;
    border: 1px solid #e2e8f0;
    border-radius: 4px;
    padding: 6px 12px;
    margin: 6px 0 8px 0;
    font-family: "Cambria Math", "Times New Roman", Georgia, serif;
    font-size: 9.8pt;
    text-align: center;
    break-inside: avoid;
  }}

  /* References */
  ol.refs {{
    font-size: 8.2pt;
    line-height: 1.38;
    padding-left: 22px;
    margin: 4px 0 0 0;
  }}
  ol.refs li {{
    margin-bottom: 3.5px;
    text-align: left;
  }}

  .page-break {{ page-break-before: always; break-before: page; }}
  td.placeholder {{ background: #fef3c7; color: #92400e; font-style: italic; text-align: center; }}
</style>
</head>
<body>

<!-- ========================================================= TITLE PAGE -->
<section class="title-page">
  <div class="tp-top">
    <div class="tp-course">Khalifa University · COSC 630/788: Advanced Computer Networks</div>
    <div class="tp-subcourse">Final Course Project Report</div>
    <div class="tp-title">Agentic AI-Based Forwarding Diagnosis in Crowdsourced IoV Networks</div>
    <div class="tp-track">Track 1: Collaborative Diagnosis Agents</div>

    <table class="tp-table">
      <thead>
        <tr><th>Group Member</th><th>Student ID</th></tr>
      </thead>
      <tbody>
        <tr><td>Mohammad Mohammad</td><td>100069919</td></tr>
        <tr><td>Osama Hussein</td><td>100069874</td></tr>
        <tr><td>Damjan Veljanoski</td><td>100070132</td></tr>
      </tbody>
    </table>

    <div class="tp-abstract">
      <h3>Abstract</h3>
      <p style="margin:0;">
        In crowdsourced Internet of Vehicles (IoV) networks, vehicles earn reputation and payment for relaying neighbors' packets. Packet loss caused by wireless link degradation, queue overflow, mobility, or sparse watchdog visibility can look like deliberate blackhole or selective-forwarding attacks, so loss-threshold sanctions can unfairly penalize honest relays. Following our Assignment 2 Track 1 proposal, we implement and evaluate a role-isolated collaborative multi-agent diagnosis pipeline (MA): four fine-tuned <code>Qwen/Qwen3.5-9B</code> (<code>bf16</code> LoRA) specialists&mdash;<em>link</em>, <em>congestion</em>, <em>mobility</em>, and <em>witness</em>&mdash;each limited to its own slice of an 18-path observable allowlist, a deterministic <code>1e-6</code> own-view citation verifier, a multinomial logistic arbiter fitted on held-out calibration relays (<code>Cal_R</code>) with a validation-locked false-accusation gate (FAR &le; 5%), and a mock reputation/payment ledger.
        After freezing the configuration in hash-locked manifests, we evaluate every system once on four sealed test partitions (6,110 test inferences across three independent training seeds on 2&times; NVIDIA H100 NVL, zero execution failures) against a threshold watchdog (B1), plain and hardened Random Forests (B2-Plain, B2-Strong), and a recalibrated single-agent LLM on the same base model (B3).
        The results split by regime. On in-distribution unseen relays (<code>relay_test</code>, 1,370 windows, 38 relays), MA has the highest 3-seed mean Macro-F1 (<strong>0.9407 &plusmn; 0.0033</strong>; 94.96% accuracy, 1.88% benign false accusations, and 4.70% accusations of uncertain windows, tied lowest with B2-Summary), beating both Random Forests on 3/3 seeds (0.9303 / 0.9331) and B3 on average (0.9375); it also leads on <code>easy_test</code> (0.9233 vs. 0.8948 for B2-Strong, 95% CI [+0.0012, +0.0558]). Exact <code>1e-6</code> provenance checks pass on <strong>1,796/1,800 (99.78%)</strong> test generations, and replacing the learned arbiter with unlearned rules lowers Macro-F1 by 0.073&ndash;0.293 (E5).
        Under severe distribution shift (<code>hard_stress_test</code>, <code>case_heldout_test</code>), MA abstains more and accuses fewer honest relays: it has the lowest benign false-accusation rate of all methods on <code>case_heldout_test</code> (<strong>13.19%</strong> vs. 17.02%&ndash;23.83%) and the lowest among learned models at 50% evidence masking (<strong>8.39%</strong> vs. 13.89% for B2-Strong, with abstention doubling to 29.7%), but trails the Random Forests in Macro-F1 (0.6948 vs. 0.7972; 0.6276 vs. 0.7405). Our pre-registered pooled superiority rules therefore return <strong>Not_supported</strong> (pooled &Delta;F1 on the three non-saturated test splits = &minus;0.0564 vs. B2-Strong, &minus;0.0209 vs. B3). Role-removal ablations (E3) point to the cause: every specialist helps in-distribution, but under shift the isolated specialists, which lack cross-channel context, produce miscalibrated outputs (dropping <em>link</em> improves <code>case_heldout_test</code> F1 by +0.0417).
      </p>
    </div>
  </div>

  <div class="tp-meta">
    Pre-test freeze: <code>results/freeze/freeze_manifest.json</code> · Sealed test run: Slurm Job <code>1036</code> · November 2026
  </div>
</section>

<!-- ========================================================= 1. INTRODUCTION -->
<h1>1. Introduction</h1>
<p>
  Crowdsourced Internet of Vehicles (IoV) networks rely on participating vehicles to relay packets across multi-hop paths in exchange for reputation credit or payment. When a relay's observed forwarding rate drops, a roadside unit (RSU) or edge monitor faces an attribution problem rather than a simple anomaly-detection problem: deliberate attacks—such as <em>blackhole</em> dropping (discarding nearly all forwarded traffic) or <em>selective forwarding</em> (discarding a targeted subset)—produce observable packet shortfalls that look superficially identical to benign wireless link obstruction, congested queues, rapid vehicle mobility, or limited watchdog overhearing visibility [1], [5], [9]. Accusing an honest vehicle based on packet loss alone directly reduces its reputation, withholds earned rewards, and discourages cooperative participation across the vehicular fleet. Conversely, over-lenient detection permits stealthy attackers to exploit congested or noisy channels.
</p>
<p>
  In our Assignment 2 proposal (Track 1: <em>Collaborative Diagnosis Agents</em>), we framed forwarding diagnosis as a three-class evidence-attribution problem over <code>{{benign, insufficient_evidence, malicious}}</code>, driven by four role-isolated specialist agents (<em>link</em>, <em>congestion</em>, <em>mobility</em>, and <em>witness</em>), deterministic evidence verification, an asymmetric false-accusation safeguard, and an idempotent mock reputation/payment ledger. This report documents the full implementation, empirical evolution from the proposal, frozen multi-partition evaluation, component ablations, and worked case traces of that system on the course-supplied IoV monitoring dataset.
</p>
<p>
  Following our proposal, our empirical investigation directly answers three research questions:
</p>
<ul>
  <li><strong>RQ1 (Diagnosis quality &amp; fairness):</strong> Does role-isolated collaborative multi-agent diagnosis classify forwarding behavior more accurately, and with fewer false accusations, than a threshold watchdog (<code>B1</code>), supervised Random Forests (<code>B2</code>), and a matched single-LLM agent (<code>B3</code>)?</li>
  <li><strong>RQ2 (Partial evidence &amp; distribution shift):</strong> How does each method degrade as evidence is systematically masked (<code>E2</code>: 0%, 25%, 50%) and under out-of-distribution challenge splits (<code>hard_stress_test</code>, <code>case_heldout_test</code>)?</li>
  <li><strong>RQ3 (Component contributions &amp; cost):</strong> What do individual specialist roles (<code>E3</code>), exact <code>1e-6</code> provenance verification (<code>E4</code>), learned arbitration (<code>E5</code>), and bounded debate (<code>E6</code>) contribute, and at what computational cost?</li>
</ul>

<div class="callout teal">
  <strong class="label">Summary of Empirical Contributions.</strong>
  (1) We deliver a complete, contract-enforced Track 1 collaborative diagnosis pipeline—including strict 18-path observable allowlisting, four role-isolated <code>Qwen3.5-9B</code> LoRA specialists, deterministic <code>1e-6</code> citation verification, a calibration-fitted multinomial logistic arbiter with a locked FAR &le; 5% gate, and an interactive replay/live-H100 demonstration tool.
  (2) We document every evidence-driven engineering refinement from our Assignment 2 proposal (Section 3.1), including why zero-shot prompting and fixed-rule scoring hit a mathematical ceiling (0.8832) and why Round-2 debate was empirically pruned after yielding +0.0001 F1.
  (3) Under a cryptographically frozen, single-shot sealed test protocol across 6,110 test windows and three independent training seeds, we establish an honest <strong>ID-vs-OOD regime finding</strong>: role-isolated multi-agent collaboration achieves the highest Macro-F1 in-distribution (<code>0.9407</code> on <code>relay_test</code>, <code>0.9233</code> on <code>easy_test</code>) and the strongest benign false-accusation protection under 50% missingness (<code>8.39%</code>) and severe OOD shift (<code>13.19%</code>), while losing overall pooled F1 to full-context Random Forests due to isolated-specialist OOD miscalibration—resulting in an honest <code>Not_supported</code> verdict on our pre-registered pooled superiority rule.
</div>

<!-- ========================================================= 2. LITERATURE -->
<h1>2. Concise Literature Comparison</h1>
<p>
  Forwarding misbehavior detection in mobile and vehicular ad-hoc networks spans five lines of research. Classical overhearing schemes such as Watchdog/Pathrater [1], CONFIDANT [2], CORE [3], and collaborative vehicular blackhole/grayhole detectors [4] link observed forwarding rates to routing exclusion or reputation, but Watchdog itself notes that collisions and buffer overload can masquerade as misbehavior [1]. CORE [3] introduces neutral ratings under insufficient observations, yet provides no explicit causal attribution across benign network impairments.
</p>
<p>
  Cross-layer and statistical discriminators narrow this ambiguity: Shu and Krunz [5] separate channel errors from intentional dropping via packet-loss correlation and cryptographic auditing; Baiad et al. [6] combine PHY/MAC/network cues against QoS-OLSR blackholes; and SVM-CASE [7] fuses channel load, velocity, and neighbor observations via Dempster–Shafer theory. Blockchain-based IoV trust and incentive frameworks [8]–[10] connect monitoring outputs directly to economic rewards and blacklisting—Kudva et al. [9], for example, count un-overheard cached packets as dropped—showing why uncalibrated observation assumptions propagate directly into unfair economic sanctions.
</p>
<p>
  Machine-learning vehicular misbehavior benchmarks (VeReMi [11], [12]) and recent federated MLP, GMM/VAE, and Transformer-SHAP detectors [13]–[15] primarily target message falsification rather than multi-cause forwarding attribution under explicit abstention; post-hoc SHAP attributions [15] describe feature influence without verifying numeric claims against telemetry. Finally, recent agentic network-management frameworks such as Confucius [16] and QoEReasoner [17] pair specialized tools, stateful orchestration, and deterministic verification for operational RAN/network diagnosis, while general LLM literature proposes multi-agent debate [18], ReAct [19], and Chain-of-Verification [20]. Table 1 updates our Assignment 2 literature comparison with the actual implemented properties and empirical trade-offs measured in this project.
</p>

<div class="cap"><strong>Table 1.</strong> Concise comparison of representative approaches and the implemented Track 1 system (updated from Assignment 2).</div>
<table class="data tight">
  <thead>
    <tr>
      <th style="width:15%;">Work</th>
      <th style="width:6%;">Year</th>
      <th style="width:16%;">Approach</th>
      <th style="width:16%;">Benign Causes</th>
      <th style="width:15%;">Partial Evidence</th>
      <th style="width:14%;">Verification / Explainability</th>
      <th style="width:18%;">Measured / Known Limitation</th>
    </tr>
  </thead>
  <tbody>
    <tr><td>Watchdog/Pathrater [1]</td><td class="ctr">2000</td><td>Overhearing; failure counters</td><td>Collisions noted; overload flagged</td><td>Partly (repeated checks)</td><td>Partly (counters)</td><td>Unheard forwarding remains ambiguous</td></tr>
    <tr><td>CORE [3]</td><td class="ctr">2002</td><td>Collaborative reputation</td><td>Transient link breaks; energy</td><td>Yes (neutral rating)</td><td>Partly (reputation)</td><td>No explicit causal attribution</td></tr>
    <tr><td>Shu–Krunz [5]</td><td class="ctr">2015</td><td>Loss-correlation + crypto audit</td><td>Link errors only</td><td>No (full bitmaps)</td><td>Partly (auditable stats)</td><td>Narrower benign-loss model</td></tr>
    <tr><td>SVM-CASE [7]</td><td class="ctr">2015</td><td>Context SVM + Dempster–Shafer</td><td>Load, velocity, channel</td><td>Partly (neighbor fusion)</td><td>No (classifier output)</td><td>No explicit abstaining verdict</td></tr>
    <tr><td>Blockchain trust [9]</td><td class="ctr">2021</td><td>Neighbor monitoring + chain</td><td>None in drop attribution</td><td>Partly (aggregation)</td><td>Partly (trust scores)</td><td>Unheard packets counted as dropped</td></tr>
    <tr><td>Fed. GMM/VAE [14]</td><td class="ctr">2025</td><td>Unsupervised anomaly detection</td><td>No forwarding-loss model</td><td>No</td><td>No</td><td>Message falsification; no abstention</td></tr>
    <tr><td>Transformer-SHAP [15]</td><td class="ctr">2025</td><td>Supervised IDS + SHAP</td><td>No forwarding-loss model</td><td>Not reported</td><td>Yes (SHAP values)</td><td>Feature attribution &ne; verified claims</td></tr>
    <tr><td>Confucius [16]</td><td class="ctr">2025</td><td>Multi-agent LLM ops</td><td>Operational tools</td><td>Partly (follow-up queries)</td><td>Yes (tool traces)</td><td>No vehicular relay-sanction task</td></tr>
    <tr><td>QoEReasoner [17]</td><td class="ctr">2026</td><td>Grounded RAN agentic planner</td><td>Interference, coverage, load</td><td>Partly (missing vs. contrary)</td><td>Yes (grounded reports)</td><td>RAN diagnosis; preprint</td></tr>
    <tr class="hl">
      <td><strong>This work (MA)</strong></td>
      <td class="ctr"><strong>2026</strong></td>
      <td><strong>4 role-isolated LoRA LLMs + Cal_R logistic arbiter + 1e-6 verifier</strong></td>
      <td><strong>Link, congestion, mobility*, witness visibility</strong></td>
      <td><strong>Yes (explicit missingness + abstention; doubles at 50% mask)</strong></td>
      <td><strong>Yes (99.78% 1e-6 own-view citation verification)</strong></td>
      <td><strong>Strong ID F1 (0.9407) &amp; lowest OOD/50%-mask FA, but isolated roles miscalibrate under OOD shift</strong></td>
    </tr>
  </tbody>
</table>
<p class="tnote">*Mobility evidence is explicitly modeled by a dedicated specialist, although the supplied dataset contains no ground-truth mobility-loss label (Section 8).</p>

<!-- ========================================================= 3. PROPOSED SOLUTION -->
<h1>3. Proposed Solution and Changes from Assignment 2</h1>

<h2>3.1 Material Changes from the Assignment 2 Proposal</h2>
<p>
  Every deviation from our Assignment 2 proposal was recorded in the project's design log when it was made, and was motivated by development experiments on <code>relay_train</code> (and, under Protocol Amendment 1, by failure analysis on <code>relay_validation</code>). Table 2 summarizes the six material changes and the measured evidence behind each decision.
</p>

<div class="cap"><strong>Table 2.</strong> Material architectural and methodological changes from Assignment 2, with empirical justification.</div>
<table class="data tight breakable">
  <thead>
    <tr>
      <th style="width:17%;">Component</th>
      <th style="width:24%;">Assignment 2 Proposal</th>
      <th style="width:28%;">Implemented Final System (MA)</th>
      <th style="width:31%;">Empirical Reason &amp; Evidence</th>
    </tr>
  </thead>
  <tbody>
    <tr>
      <td><strong>Specialist inference &amp; representation</strong></td>
      <td>Zero-shot <code>qwen3.5:9b</code> via Ollama (<code>Q4_K_M</code>) outputting discrete single-cause JSON scores gated by hand-tuned direction rules.</td>
      <td>Native PyTorch <code>bf16</code> LoRA (<code>r=16, &alpha;=32</code>) per specialist on H100 outputting token-0 6-way regime log-probabilities (<code>N/L/C/B/S/U</code>) jointly with JSON own-view citations (<code>1.0&middot;CE_6way + 0.2&middot;CE_LM</code>).</td>
      <td>Zero-shot collaborative scored <code>0.562</code> on 300 development check windows vs. <code>B2</code> <code>0.928</code>; an exact ceiling audit proved the fixed-rule + witness-gate discrete target space caps Macro-F1 at <code>0.8832</code> (below <code>B2</code> <code>0.8976</code>). A first QLoRA+GGUF trial also suffered export drift (<code>65/108</code> agreement). Native <code>bf16</code> LoRA eliminated export drift and raised development Macro-F1 to <code>0.928</code>.</td>
    </tr>
    <tr>
      <td><strong>Arbiter &amp; direct-dropping gate</strong></td>
      <td>Hand-weighted formula <code>w<sub>i</sub> = c<sub>i</sub>&middot;v<sub>i</sub>&middot;&kappa;<sub>i</sub></code> with an asymmetric rule and hard 2-monitor witness gate.</td>
      <td>L2-regularized multinomial logistic regression over all 4 specialists' probabilities &amp; log-probabilities (48 features) fitted on 35 disjoint <code>Cal_R</code> relays, plus a validation-locked malicious threshold <code>t_mal</code> (FAR &le; 5%).</td>
      <td>Only 23–25% of windows contain &ge;2 fresh neighbor reports, and the dataset lacks packet-level loss timing and types. In sealed <code>E5</code> testing (Table 12), the unlearned proposal-style veto scores <code>0.6480</code> (&minus;0.2927 F1 below the learned arbiter's <code>0.9407</code>).</td>
    </tr>
    <tr>
      <td><strong>Debate round (<code>E6</code>) &amp; correction loop</strong></td>
      <td>One verifier-triggered re-query per agent and one close-margin debate round (<code>|S(mal) &minus; max S(ben)| &lt; 0.15</code>).</td>
      <td>Correction loop and bounded debate implemented and tested in <code>iov_diagnosis/</code> and evaluated in development; <strong>pruned</strong> from the frozen MA.</td>
      <td>In development evaluation (3,247 <code>relay_train</code> check-half windows), a conditional Round-2 cross-role adjudicator triggered on <code>6.62%</code> of cases and yielded <code>+0.0001</code> F1 (95% CI [<code>&minus;0.0050, +0.0052</code>]; 26 repaired, 26 spoiled). Similarly, structured <code>CITABLE_EXACT</code> cards drove <code>1e-6</code> verification to 99.78%, making re-queries redundant.</td>
    </tr>
    <tr>
      <td><strong>Evidence contract &amp; missingness</strong></td>
      <td>Category-level mapping deferred until dataset release; loss summary includes rate, timing, and packet types.</td>
      <td>Strict 18-path observable allowlist (<code>configs/evidence_contract.json</code>) projecting raw JSON into four role views with explicit <code>missing/null/partial</code> flags and provenance tags.</td>
      <td>Loss timing and affected packet types are absent in the supplied schema; the allowlist mechanically strips ground truth, session IDs, and relay IDs before any model call.</td>
    </tr>
    <tr>
      <td><strong>Repetitions &amp; baselines</strong></td>
      <td>Five inference repeats on local RTX 5070; single plain RF (<code>B2</code>) and zero-shot single LLM (<code>B3</code>); optional <code>E7</code> Gemma 4 12B.</td>
      <td>Three independent LoRA training seeds (<code>41/42/43</code>) on H100; plain (43-feat), summary-matched (104-feat), and hardened 220-feat 20-seed B2-Strong; symmetric <code>Cal_R</code>-recalibrated B3; <code>E7</code> deferred as optional.</td>
      <td>Greedy/logprob <code>bf16</code> inference is deterministic, so training-seed repetitions capture real stochastic variation. Hardened B2-Strong and symmetrically recalibrated B3 prevent unfair baseline comparisons.</td>
    </tr>
    <tr>
      <td><strong>Split governance</strong></td>
      <td>Use <code>relay_validation</code> strictly once for threshold tuning.</td>
      <td>Protocol Amendment 1: allowed validation pass-1 failure analysis to inform development; final candidate frozen before opening any test split.</td>
      <td>Validation pass 1 revealed severe zero-shot selective-forwarding misses (42/212); all four test splits (<code>relay_test</code>, <code>easy</code>, <code>hard_stress</code>, <code>case_heldout</code>) remained cryptographically untouched until Job <code>1036</code>.</td>
    </tr>
  </tbody>
</table>

<h2>3.2 System Architecture and Evidence Isolation</h2>
<p>
  Figure 1 depicts the implemented MA architecture. Each diagnosis case corresponds to a single relay <em>r</em> over one monitoring window <em>t</em>. Before any specialist runs, <code>project_evidence()</code> rebuilds only the 18 allowlisted observable paths defined in <code>configs/evidence_contract.json</code>, discarding ground-truth labels, relay names, and arbitrary nested keys. Provenance is preserved explicitly so models can distinguish <em>watchdog-measured</em> quantities (packets overheard, forwarding delay, route changes, watchdog RSSI, and neighbor monitor reports anonymized to <code>monitor_1</code>, <code>monitor_2</code>, &hellip;) from <em>relay self-reported</em> claims (queue occupancy, queue drop percentage) and <em>protocol-advertised</em> kinematics (speed, heading). Missing, null, empty, or out-of-window series remain explicitly marked rather than zero-filled.
</p>

<figure>
  {ARCH_SVG}
  <figcaption><strong>Figure 1.</strong> Implemented MA collaborative diagnosis architecture. Four role-isolated evidence tools feed four independent fine-tuned <code>Qwen/Qwen3.5-9B</code> (<code>bf16</code> LoRA) specialists whose 6-way token-0 distributions are fused by a multinomial logistic arbiter fitted on <code>Cal_R</code> under a locked FAR &le; 5% gate. In parallel, a deterministic verifier checks every generated JSON citation against each specialist's own evidence slice to <code>1e-6</code> tolerance.</figcaption>
</figure>

<p>
  Four callable evidence tools—<code>inspect_link</code>, <code>inspect_congestion</code>, <code>inspect_mobility</code>, and <code>inspect_witness</code>—each construct a strictly isolated view containing only that role's evidence slice plus the shared local observed shortfall fraction and role coverage &kappa;. Each specialist receives a structured evidence card containing within-window series statistics (mean, standard deviation, quartiles, slope, max step, raw sample list) and an explicit <code>CITABLE_EXACT</code> block formatted to 6 decimal places. Crucially, no benign specialist can see another benign channel's measurements or neighbor watchdog counts, preventing a misleading self-reported field (e.g., a fabricated queue reading) from corrupting all four diagnoses simultaneously.
</p>

<h2>3.3 Operational Workflow Decisions and Bounded Reliability</h2>
<p>
  Our implementation separates autonomous/operational workflow control from static prompt chaining through five explicit, auditable mechanisms:
</p>
<ol>
  <li><strong>Tool-mediated evidence partitioning &amp; coverage accounting:</strong> Each specialist invokes a bounded, deterministic Python tool (<code>iov_diagnosis/evidence.py</code>) restricted to documented allowlisted fields, separating observed facts (<code>CITABLE_EXACT</code>) from model-inferred probabilities and class-scoped rationale text.</li>
  <li><strong>Deterministic own-view provenance verification &amp; rejection:</strong> Every generated specialist report is parsed by a strict JSON/numeric verifier (<code>scripts/role_views.py</code>) enforcing three conditions: valid JSON syntax, citation path membership inside that specialist's own view, and numerical agreement within <code>1e-6</code>. Truncated or malformed generations (such as witness truncation at the 300-token ceiling) are deterministically rejected and logged as verification failures rather than silently accepted.</li>
  <li><strong>Asymmetric accusation gate &amp; adaptive abstention:</strong> Instead of taking an unconstrained <code>argmax</code>, the arbiter enforces an asymmetric safety gate tuned on <code>relay_validation</code> under a pre-fixed false-accusation cap (FAR &le; 5%). When evidence is conflicting or partial, the pipeline outputs <code>insufficient_evidence</code>, which triggers an operational <code>rediagnose = True</code> flag in the downstream <code>MockLedger</code> without penalizing the relay.</li>
  <li><strong>Empirical evaluation and pruning of adaptive loops:</strong> Both verifier-triggered re-queries and close-margin debate were implemented and benchmarked (<code>iov_diagnosis/workflow.py</code>, development evaluation). Because structured <code>CITABLE_EXACT</code> inputs drove verification pass rates to 99.78% and Round-2 cross-role adjudication gave no net accuracy gain (+0.0001 F1, 26 repaired / 26 spoiled) at extra latency, pruning both loops for MA was a measured engineering decision rather than an unexamined omission.</li>
  <li><strong>Operational reliability &amp; cryptographic freeze:</strong> Generation is strictly bounded (<code>max_new_tokens = 300</code>, deterministic greedy/logprob decoding, zero external API credentials). Every inference batch verifies SHA-256 digests of the dataset archive, scripts, configs, LoRA adapter directories, and locked thresholds prior to execution, recording execution failures separately alongside all test windows (<code>0/6,110</code> failures across the sealed test suite).</li>
</ol>

<h2>3.4 Decision Logic, Label Mapping, and Mock Ledger</h2>
<p>
  <strong>Label aggregation.</strong> The supplied dataset provides six fine-grained behaviors, mapped deterministically via <code>configs/label_mapping.json</code> to the three operational diagnoses:
  <code>honest_normal</code>, <code>honest_link_degradation</code>, and <code>honest_congestion_full_queue</code> &rarr; <strong><code>benign</code></strong>;
  <code>malicious_blackhole</code> and <code>malicious_selective_forwarding</code> &rarr; <strong><code>malicious</code></strong>; and
  <code>uncertain_needs_more_evidence</code> &rarr; <strong><code>insufficient_evidence</code></strong>.
</p>
<p>
  <strong>Multinomial logistic arbitration &amp; asymmetric threshold rule.</strong> Each specialist <em>r</em> &isin; {{link, congestion, mobility, witness}} emits a 6-way token-0 probability vector <em>p</em><sub>6</sub><sup>(<em>r</em>)</sup> over regime codes <code>{{N, L, C, B, S, U}}</code> (corresponding to the six detailed behaviors). Stacking probabilities and clipped log-probabilities across all four roles produces a 48-dimensional feature vector <em>z</em> &isin; &Ropf;<sup>48</sup>. A <code>StandardScaler</code> + L2-regularized multinomial <code>LogisticRegression</code> model—fitted exclusively on the 35 disjoint calibration relays <code>Cal_R</code> (1,253 windows), with regularization <em>C</em> selected via relay-grouped cross-validation inside <code>Cal_R</code>—maps <em>z</em> to 3-class probabilities <em>P</em> = (<em>p</em><sub>B</sub>, <em>p</em><sub>I</sub>, <em>p</em><sub>M</sub>). The final verdict applies the validation-locked accusation cutoff <em>t</em><sub>mal</sub> (<code>0.40</code>, <code>0.41</code>, and <code>0.50</code> for seeds 41, 42, and 43):
</p>
<div class="eq">
  &ycirc; = <strong>malicious</strong> &nbsp;if&nbsp; (<em>p</em><sub>M</sub> &ge; <em>t</em><sub>mal</sub> &nbsp;&and;&nbsp; <em>p</em><sub>M</sub> = max(<em>p</em><sub>B</sub>, <em>p</em><sub>I</sub>, <em>p</em><sub>M</sub>)); &nbsp;&nbsp;else&nbsp;&nbsp; &ycirc; = argmax<sub><em>c</em> &isin; {{benign, insufficient}}</sub> <em>p<sub>c</sub></em>.
</div>
<p>
  <strong>Confidence.</strong> Each diagnosis carries the arbiter's three class probabilities as its confidence. They are the output of a logistic model fitted on <code>Cal_R</code>; we do not treat them as calibrated probabilities on new relays, and the shifted test splits (Section 5.2) show that they are not.
</p>
<p>
  <strong>Conservative handling of <code>insufficient_evidence</code> and Mock Ledger.</strong> In all metrics, predicting <code>insufficient_evidence</code> on a truly benign window is <em>not</em> counted as a false accusation, whereas predicting <code>insufficient_evidence</code> on a truly malicious window <em>is</em> counted as a missed detection (lowering attack recall), preventing trivial abstention from gaming fairness. Because <code>insufficient_evidence</code> is also a ground-truth label in the dataset, Macro-F1 is computed uniformly across all three labeled classes (<code>benign</code>, <code>insufficient_evidence</code>, <code>malicious</code>), and we report both overall accuracy and <em>decided accuracy</em> (accuracy restricted to non-abstaining predictions) alongside coverage. Downstream economic harm is measured by an idempotent Python <code>MockLedger</code> (reward = 1.0 unit/window; malicious verdict deducts 0.1 reputation capped at 1.0/relay and withholds 1.0 payment unit; <code>insufficient_evidence</code> imposes no penalty and flags the relay for next-window re-diagnosis). Wrongful reputation loss and withheld payment on truly benign relays are reported separately in their native units. Execution failures are counted separately and every test window stays in the denominators: a failed window would score as wrong in every metric (none occurred: <code>0/6,110</code>).
</p>

<!-- ========================================================= 4. EXPERIMENTAL SETUP -->
<h1>4. Dataset and Experimental Setup</h1>

<h2>4.1 Partitions, Relay-Grouped Leakage Prevention, and Freeze Protocol</h2>
<p>
  All six course-supplied partitions reside in <code>relay-split-v1.zip</code> (per-member SHA-256 hashes in <code>results/freeze/freeze_manifest.json</code>). To prevent any relay-level leakage between training, arbiter calibration, threshold selection, and final testing, we partition the 177 training relays in <code>relay_train</code> (6,308 windows) by <code>monitored_node</code> (seed 630, recorded in <code>results/calibration/split_manifest.json</code>) into <strong>142 LoRA training relays (<code>Train_R</code>, 5,055 windows)</strong> and <strong>35 untouched calibration relays (<code>Cal_R</code>, 1,253 windows)</strong>. Table 3 summarizes every partition.
</p>

<div class="cap"><strong>Table 3.</strong> Dataset partitions, relay grouping, class distributions, and protocol roles.</div>
<table class="data tight">
  <thead>
    <tr>
      <th>Partition</th>
      <th>Protocol Role</th>
      <th class="num">Windows</th>
      <th class="num">Relays</th>
      <th class="num">Benign</th>
      <th class="num">Insuff.</th>
      <th class="num">Malicious</th>
      <th>Evaluation Usage</th>
    </tr>
  </thead>
  <tbody>
    <tr><td><code>relay_train</code> (<code>Train_R</code>)</td><td>Model fitting</td><td class="num">5,055</td><td class="num">142</td><td class="num">2,510</td><td class="num">834</td><td class="num">1,711</td><td>LoRA specialist/B3 training, B2 RF fitting, S1–S6 quantiles</td></tr>
    <tr><td><code>relay_train</code> (<code>Cal_R</code>)</td><td>Arbiter calibration</td><td class="num">1,253</td><td class="num">35</td><td class="num">619</td><td class="num">212</td><td class="num">422</td><td>Logistic arbiter &amp; B3 recalibrator fitting; B2-Strong HP pick</td></tr>
    <tr><td><code>relay_validation</code></td><td>Dev selection (Amend. 1)</td><td class="num">1,322</td><td class="num">35</td><td class="num">680</td><td class="num">220</td><td class="num">422</td><td>Threshold <code>t_mal</code> search under FAR &le; 5% (Pass 2, Jobs 1022–1024)</td></tr>
    <tr class="hl"><td><code>relay_test</code></td><td><strong>Sealed main test (ID)</strong></td><td class="num"><strong>1,370</strong></td><td class="num"><strong>38</strong></td><td class="num"><strong>691</strong></td><td class="num"><strong>234</strong></td><td class="num"><strong>445</strong></td><td><strong>3 seeds (41/42/43): E1, E3, E4, E5, E8 + s41 E2 masking</strong></td></tr>
    <tr><td><code>easy_test</code></td><td>Sealed challenge (clean)</td><td class="num">500</td><td class="num">219</td><td class="num">250</td><td class="num">80</td><td class="num">170</td><td>Primary seed 41: E1, E3, E4, E8</td></tr>
    <tr><td><code>hard_stress_test</code></td><td>Sealed challenge (OOD)</td><td class="num">1,000</td><td class="num">245</td><td class="num">450</td><td class="num">210</td><td class="num">340</td><td>Primary seed 41: E1, E3, E4, E8</td></tr>
    <tr><td><code>case_heldout_test</code></td><td>Sealed challenge (OOD)</td><td class="num">500</td><td class="num">211</td><td class="num">235</td><td class="num">95</td><td class="num">170</td><td>Primary seed 41: E1, E3, E4, E8</td></tr>
  </tbody>
</table>

<p>
  <strong>Pre-test freeze &amp; pre-registered decision rules.</strong> Prior to opening any test split, we committed the freeze manifest (<code>results/freeze/freeze_manifest.json</code>), deterministic case-selection rules (<code>configs/demo_case_rules.json</code>), and <code>configs/experiment_plan_relay.json</code>, locking: (i) primary seed <code>41</code> fixed in advance; (ii) <code>threshold_mode = fixed_from_json</code>; and (iii) a three-tier verdict rule requiring MA to win (&Delta;F1 &gt; +0.002) on &ge;3 of 4 non-saturated splits (<code>relay_validation</code>, <code>relay_test</code>, <code>hard_stress_test</code>, <code>case_heldout_test</code>) and on 3/3 seeds on both <code>relay_validation</code> and <code>relay_test</code>, with pooled relay-clustered bootstrap 95% CI excluding zero for a <code>Supported</code> verdict. All test partitions were evaluated once in a single Slurm batch (<code>Job 1036</code>, 2&times; NVIDIA H100 NVL, wall time <code>02:08:36</code>).
</p>

<h2>4.2 Baselines, Training Settings, and Statistical Protocol</h2>
<ul>
  <li><strong>B1 Threshold Watchdog (B1):</strong> Deterministic non-agentic rule flagging a relay as malicious whenever local observed shortfall exceeds a validation-tuned cutoff (<code>0.73</code> under FAR &le; 5%); outputs <code>insufficient_evidence</code> only when shortfall is unavailable/undefined.</li>
  <li><strong>B2 Random Forest Baselines:</strong> All trained strictly on the same 18 allowlisted observable paths with training-fitted median imputation and missingness indicators: (a) B2-Plain (plain 43-feature proposal RF, 142 relays); (b) B2-Summary (104-feature summary-matched RF); (c) <strong>B2-Strong</strong> (hardened primary RF comparator: 220 engineered features across 20-seed ensemble = 4,000 trees, hyperparameter <code>max_features = 0.3</code> selected strictly on <code>Cal_R</code>); plus 177-relay continuity controls (B2-Plain (177 relays), B2-Strong (177 relays)).</li>
  <li><strong>B3 Single-Agent LLM (B3):</strong> Same base model (<code>Qwen/Qwen3.5-9B</code>, <code>bf16</code> LoRA, identical seeds <code>41/42/43</code>, 4 epochs, lr <code>2e-4</code>, batch 16) receiving the union of all four role views in a single prompt call, paired with a symmetric <code>Cal_R</code> multinomial logistic recalibrator and validation-locked <code>t_mal</code> (<code>0.46 / 0.49 / 0.62</code>) so collaboration/isolation—not post-hoc calibration—is isolated fairly.</li>
  <li><strong>Multi-Agent System (MA):</strong> Four independent role-isolated <code>Qwen/Qwen3.5-9B</code> LoRA adapters (same hyperparameters &amp; seeds <code>41/42/43</code>) fused by the <code>Cal_R</code> logistic arbiter (locked <code>t_mal = 0.40 / 0.41 / 0.50</code>).</li>
  <li><strong>Network Scenarios (<code>E8</code>, <code>S1</code>–<code>S6</code>) &amp; Statistical Tests:</strong> Scenario cutoffs were fixed solely from <code>relay_train</code> quantiles (<code>configs/scenarios_s1_s6.json</code>): <code>S2</code> queue &ge; 75% or delay &ge; 75 ms; <code>S3</code> speed &ge; 14 m/s, route changes &ge; 4, or heading change &ge; 60&deg;; <code>S4</code> min RSSI &le; &minus;79.2 dBm; <code>S5</code> fresh neighbors = 0 or witness coverage &lt; 1.0; <code>S6</code> evaluation-side camouflaged attackers under <code>S2</code>/<code>S4</code>. Uncertainty is quantified via 2,000-resample relay-clustered bootstraps (clustered by unique <code>(split, relay)</code> when pooled), 95% Wilson intervals for proportions, and Holm-adjusted exact McNemar tests.</li>
</ul>

<!-- ========================================================= 5. EXPERIMENTAL RESULTS -->
<h1>5. Experimental Results</h1>

<h2>5.1 Main In-Distribution Comparison (<code>E1</code> on <code>relay_test</code>, 3 Seeds)</h2>
<p>
  Table 4 presents the sealed main test results on <code>relay_test</code> (1,370 windows across 38 unseen relays; <code>0/1,370</code> execution failures across all methods). On in-distribution unseen relays, <strong>MA achieves the highest Macro-F1 across all methods</strong>: <code>0.9399</code> on primary seed 41 and <strong><code>0.9407 &plusmn; 0.0033</code></strong> across seeds 41/42/43 (<code>0.9399 / 0.9371 / 0.9450</code>), alongside the highest overall accuracy (<code>94.96%</code>) and decided accuracy (<code>94.98%</code>). Across all three seeds, MA outperforms both B2-Strong (<code>0.9303</code>, &Delta;F1 = <code>+0.0096 / +0.0067 / +0.0147</code>, seed 43 CI [<code>+0.0021, +0.0272</code>]) and plain B2-Plain (<code>0.9331</code>). Against the symmetrically recalibrated single-agent LLM (B3, <code>0.9375 &plusmn; 0.0023</code>), MA leads on 3-seed mean (<code>+0.0032</code>) and 2/3 seeds (<code>+0.0024</code> on seed 41, <code>+0.0104</code> [+0.0008, +0.0211] on seed 43; &minus;0.0032 on seed 42), while dramatically outperforming the non-agentic threshold watchdog <code>B1</code> (<code>0.4765</code>, +0.4634 F1, Holm <em>p</em> &lt; 10<sup>&minus;4</sup>).
</p>

<div class="cap"><strong>Table 4.</strong> Sealed main test comparison on <code>relay_test</code> (n = 1,370 windows, 38 unseen relays; Slurm Job <code>1036</code>, pre-test freeze, 0 failures).</div>
<table class="data tight">
  <thead>
    <tr>
      <th>Method</th>
      <th class="num">Macro-F1 (s41, 95% CI)</th>
      <th class="num">3-Seed Mean &plusmn; SD</th>
      <th class="num">Acc / Dec. Acc</th>
      <th class="num">Attack Recall</th>
      <th class="num">Benign FA</th>
      <th class="num">Unc. Accused</th>
      <th class="num">Abstention</th>
      <th class="num">Ledger (Rep/Pay)</th>
    </tr>
  </thead>
  <tbody>
    <tr>
      <td>B1 Threshold</td>
      <td class="num">0.4765 [0.457, 0.495]</td>
      <td class="num">0.4765 (det.)</td>
      <td class="num">67.1% / 67.1%</td>
      <td class="num">261/445 (58.7%)</td>
      <td class="num">33/691 (4.78%)</td>
      <td class="num">46/234 (19.7%)</td>
      <td class="num">0/1370 (0.0%)</td>
      <td class="num">3.1 / 33</td>
    </tr>
    <tr>
      <td>B2 Plain RF (142)</td>
      <td class="num">0.9331 [0.917, 0.948]</td>
      <td class="num">0.9331 (det.)</td>
      <td class="num">94.2% / 93.7%</td>
      <td class="num">414/445 (93.0%)</td>
      <td class="num">10/691 (1.45%)</td>
      <td class="num">13/234 (5.6%)</td>
      <td class="num">204/1370 (14.9%)</td>
      <td class="num">0.8 / 10</td>
    </tr>
    <tr>
      <td>B2 Summary RF (142)</td>
      <td class="num">0.9275 [0.912, 0.942]</td>
      <td class="num">0.9275 (det.)</td>
      <td class="num">93.7% / 93.1%</td>
      <td class="num">414/445 (93.0%)</td>
      <td class="num">15/691 (2.17%)</td>
      <td class="num">11/234 (4.7%)</td>
      <td class="num">199/1370 (14.5%)</td>
      <td class="num">1.0 / 15</td>
    </tr>
    <tr>
      <td>B2 Strong RF (142)</td>
      <td class="num">0.9303 [0.915, 0.944]</td>
      <td class="num">0.9303 (det.)</td>
      <td class="num">94.2% / 93.8%</td>
      <td class="num">423/445 (95.1%)</td>
      <td class="num">12/691 (1.74%)</td>
      <td class="num">15/234 (6.4%)</td>
      <td class="num">198/1370 (14.5%)</td>
      <td class="num">0.8 / 12</td>
    </tr>
    <tr>
      <td>B2 Strong RF (177)</td>
      <td class="num">0.9315 [0.916, 0.946]</td>
      <td class="num">0.9315 (det.)</td>
      <td class="num">94.2% / 93.8%</td>
      <td class="num">420/445 (94.4%)</td>
      <td class="num">14/691 (2.03%)</td>
      <td class="num">13/234 (5.6%)</td>
      <td class="num">205/1370 (15.0%)</td>
      <td class="num">1.1 / 14</td>
    </tr>
    <tr>
      <td>B3 Single-Agent (cal)</td>
      <td class="num">0.9375 [0.922, 0.953]</td>
      <td class="num">0.9375 &plusmn; 0.0023</td>
      <td class="num">94.7% / 94.4%</td>
      <td class="num">425/445 (95.5%)</td>
      <td class="num">12/691 (1.74%)</td>
      <td class="num">16/234 (6.8%)</td>
      <td class="num">206/1370 (15.0%)</td>
      <td class="num">1.0 / 12</td>
    </tr>
    <tr class="hl">
      <td><strong>MA Multi-Agent</strong></td>
      <td class="num"><strong>0.9399 [0.927, 0.954]</strong></td>
      <td class="num"><strong>0.9407 &plusmn; 0.0033</strong></td>
      <td class="num"><strong>95.0% / 95.0%</strong></td>
      <td class="num"><strong>421/445 (94.6%)</strong></td>
      <td class="num"><strong>13/691 (1.88%)</strong></td>
      <td class="num"><strong>11/234 (4.7%)</strong></td>
      <td class="num"><strong>215/1370 (15.7%)</strong></td>
      <td class="num"><strong>1.0 / 13</strong></td>
    </tr>
  </tbody>
</table>
<p class="tnote">Per-class F1 (B/I/M) on seed 41 for MA: <code>0.965 / 0.909 / 0.946</code> vs. <code>B3</code> <code>0.962 / 0.904 / 0.947</code> and B2-Strong <code>0.957 / 0.889 / 0.945</code>. Every learned model satisfies the FAR &le; 5% safety cap. On truly uncertain windows MA accuses fewer than B3 on every seed (<code>4.27%–5.56%</code> vs. <code>5.98%–7.69%</code>); on seed 41 it ties B2-Summary (11/234) for the lowest rate.</p>

<p>
  Figure 2 shows the continuous benign-FA vs. attack-recall operating curves on <code>relay_test</code> (verified to reproduce all 1,370/1,370 locked decisions exactly). At matched malicious recall targets of 88%–92% (2,000 relay-clustered bootstrap resamples re-selecting <code>t_mal</code> inside each resample), all four learned models operate tightly clustered between 1.4% and 2.2% benign FA: MA minus B2-Strong is <code>&minus;0.14 pp</code> [&minus;1.21, +0.91] at 88% recall and <code>&minus;0.29 pp</code> [&minus;1.16, +0.90] at 92% recall (all CIs cross zero). Thus, on clean in-distribution test data, MA delivers a modest but consistent 3-seed Macro-F1 edge and cleaner handling of uncertain windows, without a statistically significant reduction in benign FA over well-tuned trees or recalibrated single-agent LLMs.
</p>

<figure>
  <img src="{fig5}" alt="Benign FA vs Attack Recall operating curves on relay_test" class="narrow"/>
  <figcaption><strong>Figure 2.</strong> Continuous benign false-accusation rate vs. attack recall operating curves on sealed <code>relay_test</code> (seed 41, n = 1,370), sweeping <code>t_mal</code> with locked validation operating points marked by circles and the pre-fixed 5% FAR cap shown as a dashed red line.</figcaption>
</figure>

<h2>5.2 Challenge Partitions and Pre-Registered 3-Tier Verdicts</h2>
<p>
  Evaluating all three course challenge partitions separately under the exact same locked thresholds reveals a striking regime split (Table 5 and Figure 3). On <code>easy_test</code> (500 windows, 219 relays), MA wins decisively at <strong><code>0.9233</code></strong> (FA 3.60%, <code>MockLedger</code> 0.9 rep / 9 pay), outperforming <code>B3</code> (0.9191), B2-Strong (0.8948; &Delta;F1 = <code>+0.0285</code>, 95% CI [<code>+0.0012, +0.0558</code>]), and plain B2-Plain (0.8871; &Delta;F1 = <code>+0.0362</code> [<code>+0.0114, +0.0624</code>], McNemar <em>p</em> = 0.0107).
</p>
<p>
  Under severe out-of-distribution stress, however, rankings invert on Macro-F1 while flipping favorably on benign false accusations. On <code>hard_stress_test</code> (1,000 windows, 245 relays), B2-Strong leads Macro-F1 at <code>0.7972</code> vs. B2-Plain (<code>0.7636</code>), <code>B3</code> (<code>0.7183</code>), and MA (<code>0.6948</code>; &Delta;F1 = <code>&minus;0.1024</code> [&minus;0.1237, &minus;0.0794]). Yet MA ties for the <strong>lowest benign FA (<code>6.44%</code>, 29/450)</strong> and <strong>lowest uncertain-window accusations (<code>3.33%</code>, 7/210)</strong> by abstaining aggressively (<code>41.0%</code> vs. <code>30.2%</code> for B2-Strong), trading attack recall (<code>55.0%</code> vs. <code>70.0%</code>) for safety. The pattern sharpens further on <code>case_heldout_test</code> (500 windows, 211 relays): MA trails in Macro-F1 (<code>0.6276</code> vs. <code>0.7405</code> B2-Strong, <code>&minus;0.1130</code>), yet achieves the <strong>lowest benign false-accusation rate and wrongful ledger loss of every tested system</strong>—<strong><code>13.19%</code> (31/235; 3.1 rep / 31 pay)</strong> vs. <code>17.02%</code> (<code>B3</code>), <code>18.72%</code> (B2-Strong, 4.4 rep / 44 pay), <code>20.00%</code> (B2-Plain), and <code>23.83%</code> (<code>B1</code>)—while maintaining <code>83.45%</code> decided accuracy across its 56.8% non-abstaining predictions (exceeding B2-Strong's <code>77.33%</code> decided accuracy).
</p>

<div class="cap"><strong>Table 5.</strong> Separate partition evaluation across validation and all four sealed test splits (fixed primary seed 41, locked thresholds).</div>
<table class="data tight">
  <thead>
    <tr>
      <th>Split (n, relays)</th>
      <th>Method</th>
      <th class="num">Macro-F1 (95% CI)</th>
      <th class="num">Acc / Dec. Acc</th>
      <th class="num">Attack Recall</th>
      <th class="num">Benign FA</th>
      <th class="num">Unc. Acc.</th>
      <th class="num">Abstention</th>
      <th class="num">Ledger (R/P)</th>
    </tr>
  </thead>
  <tbody>
    <tr><td rowspan="4"><code>relay_validation</code><br>(1,322; 35r; dev ref)</td><td>B1 Threshold</td><td class="num">0.4880 [0.470, 0.505]</td><td class="num">68.8% / 68.8%</td><td class="num">255/422 (60.4%)</td><td class="num">25/680 (3.68%)</td><td class="num">20.5%</td><td class="num">0.0%</td><td class="num">2.2 / 25</td></tr>
    <tr><td>B2 Strong RF (142)</td><td class="num">0.9154 [0.902, 0.929]</td><td class="num">92.7% / 92.1%</td><td class="num">387/422 (91.7%)</td><td class="num">19/680 (2.79%)</td><td class="num">7.3%</td><td class="num">14.2%</td><td class="num">1.2 / 19</td></tr>
    <tr><td>B3 Single-Agent</td><td class="num">0.9244 [0.908, 0.940]</td><td class="num">93.7% / 93.7%</td><td class="num">392/422 (92.9%)</td><td class="num">17/680 (2.50%)</td><td class="num">7.3%</td><td class="num">15.1%</td><td class="num">1.1 / 17</td></tr>
    <tr class="hl"><td><strong>MA Multi-Agent</strong></td><td class="num"><strong>0.9236 [0.909, 0.937]</strong></td><td class="num"><strong>93.4% / 93.7%</strong></td><td class="num"><strong>386/422 (91.5%)</strong></td><td class="num"><strong>21/680 (3.09%)</strong></td><td class="num"><strong>5.9%</strong></td><td class="num"><strong>15.9%</strong></td><td class="num"><strong>1.3 / 21</strong></td></tr>

    <tr class="sep"><td rowspan="4"><code>easy_test</code><br>(500; 219r; clean)</td><td>B1 Threshold</td><td class="num">0.4819 [0.454, 0.507]</td><td class="num">68.2% / 68.2%</td><td class="num">99/170 (58.2%)</td><td class="num">8/250 (3.20%)</td><td class="num">22.5%</td><td class="num">0.0%</td><td class="num">0.8 / 8</td></tr>
    <tr><td>B2 Strong RF (142)</td><td class="num">0.8948 [0.862, 0.925]</td><td class="num">90.6% / 89.8%</td><td class="num">149/170 (87.7%)</td><td class="num">9/250 (3.60%)</td><td class="num">12.5%</td><td class="num">13.4%</td><td class="num">0.9 / 9</td></tr>
    <tr><td>B3 Single-Agent</td><td class="num">0.9191 [0.892, 0.945]</td><td class="num">92.8% / 92.5%</td><td class="num">159/170 (93.5%)</td><td class="num">11/250 (4.40%)</td><td class="num">8.8%</td><td class="num">14.4%</td><td class="num">1.1 / 11</td></tr>
    <tr class="hl"><td><strong>MA Multi-Agent</strong></td><td class="num"><strong>0.9233 [0.894, 0.949]</strong></td><td class="num"><strong>93.0% / 92.5%</strong></td><td class="num"><strong>157/170 (92.4%)</strong></td><td class="num"><strong>9/250 (3.60%)</strong></td><td class="num"><strong>8.8%</strong></td><td class="num"><strong>14.4%</strong></td><td class="num"><strong>0.9 / 9</strong></td></tr>

    <tr class="sep"><td rowspan="4"><code>hard_stress_test</code><br>(1,000; 245r; OOD)</td><td>B1 Threshold</td><td class="num">0.4163 [0.395, 0.437]</td><td class="num">56.3% / 56.3%</td><td class="num">209/340 (61.5%)</td><td class="num">96/450 (21.33%)</td><td class="num">22.4%</td><td class="num">0.0%</td><td class="num">9.6 / 96</td></tr>
    <tr><td>B2 Strong RF (142)</td><td class="num"><strong>0.7972 [0.772, 0.821]</strong></td><td class="num">81.0% / 88.8%</td><td class="num">238/340 (70.0%)</td><td class="num">29/450 (6.44%)</td><td class="num">3.3%</td><td class="num">30.2%</td><td class="num">2.9 / 29</td></tr>
    <tr><td>B3 Single-Agent</td><td class="num">0.7183 [0.690, 0.747]</td><td class="num">72.5% / 88.9%</td><td class="num">217/340 (63.8%)</td><td class="num">34/450 (7.56%)</td><td class="num">4.8%</td><td class="num">40.4%</td><td class="num">3.4 / 34</td></tr>
    <tr class="hl"><td><strong>MA Multi-Agent</strong></td><td class="num">0.6948 [0.669, 0.720]</td><td class="num">70.7% / 87.8%</td><td class="num">187/340 (55.0%)</td><td class="num"><strong>29/450 (6.44%)</strong></td><td class="num"><strong>3.3%</strong></td><td class="num"><strong>41.0%</strong></td><td class="num"><strong>2.9 / 29</strong></td></tr>

    <tr class="sep"><td rowspan="4"><code>case_heldout_test</code><br>(500; 211r; OOD)</td><td>B1 Threshold</td><td class="num">0.4143 [0.386, 0.445]</td><td class="num">56.8% / 56.8%</td><td class="num">105/170 (61.8%)</td><td class="num">56/235 (23.83%)</td><td class="num">24.2%</td><td class="num">0.0%</td><td class="num">5.6 / 56</td></tr>
    <tr><td>B2 Strong RF (142)</td><td class="num"><strong>0.7405 [0.704, 0.777]</strong></td><td class="num">74.8% / 77.3%</td><td class="num">104/170 (61.2%)</td><td class="num">44/235 (18.72%)</td><td class="num">5.3%</td><td class="num">25.0%</td><td class="num">4.4 / 44</td></tr>
    <tr><td>B3 Single-Agent</td><td class="num">0.7033 [0.663, 0.742]</td><td class="num">72.0% / 84.0%</td><td class="num">98/170 (57.7%)</td><td class="num">40/235 (17.02%)</td><td class="num">4.2%</td><td class="num">35.0%</td><td class="num">4.0 / 40</td></tr>
    <tr class="hl"><td><strong>MA Multi-Agent</strong></td><td class="num">0.6276 [0.583, 0.671]</td><td class="num">64.8% / <strong>83.5%</strong></td><td class="num">73/170 (42.9%)</td><td class="num"><strong>31/235 (13.19%)</strong></td><td class="num"><strong>4.2%</strong></td><td class="num"><strong>43.2%</strong></td><td class="num"><strong>3.1 / 31</strong></td></tr>
  </tbody>
</table>

<div class="cap"><strong>Table 6.</strong> Pre-registered 3-tier decision rule verdicts (locked in <code>configs/experiment_plan_relay.json</code> before opening any test split).</div>
<table class="data tight">
  <thead>
    <tr>
      <th>Pre-Registered Rule</th>
      <th>Comparison</th>
      <th class="ctr">s41 Wins (/4 Non-Sat)</th>
      <th class="ctr">All-3 Seeds (Val &amp; Test)</th>
      <th class="num">Pooled 3 Non-Sat Test &Delta;F1 (n=2,870, 494 clusters)</th>
      <th class="num">Pooled All-4 Test &Delta;F1 (n=3,370)</th>
      <th class="ctr">Verdict</th>
    </tr>
  </thead>
  <tbody>
    <tr>
      <td><strong>Primary rule</strong></td>
      <td>MA vs. B2-Strong</td>
      <td class="ctr">2 / 4</td>
      <td class="ctr">True (6/6)</td>
      <td class="num">&minus;0.0564 [&minus;0.0718, &minus;0.0430] (<em>p</em> &lt; 10<sup>&minus;4</sup>)</td>
      <td class="num">&minus;0.0457 [&minus;0.0591, &minus;0.0332]</td>
      <td class="ctr"><strong>Not_supported</strong></td>
    </tr>
    <tr>
      <td><strong>Secondary rule</strong></td>
      <td>MA vs. B3</td>
      <td class="ctr">1 / 4</td>
      <td class="ctr">False</td>
      <td class="num">&minus;0.0209 [&minus;0.0323, &minus;0.0096] (<em>p</em> = 0.0012)</td>
      <td class="num">&minus;0.0178 [&minus;0.0280, &minus;0.0077]</td>
      <td class="ctr"><strong>Not_supported</strong></td>
    </tr>
    <tr>
      <td>Supplemental</td>
      <td>MA vs. B2-Plain (plain)</td>
      <td class="ctr">1 / 4</td>
      <td class="ctr">False</td>
      <td class="num">&minus;0.0360 [&minus;0.0491, &minus;0.0234] (<em>p</em> &lt; 10<sup>&minus;4</sup>)</td>
      <td class="num">&minus;0.0266 [&minus;0.0379, &minus;0.0153]</td>
      <td class="ctr"><strong>Not_supported</strong></td>
    </tr>
  </tbody>
</table>

<figure>
  <img src="{fig1}" alt="Macro-F1, Benign FA, Attack Recall, and Abstention across all 4 sealed test splits"/>
  <figcaption><strong>Figure 3.</strong> Regime comparison across all four sealed test splits (seed 41). MA leads in-distribution (<code>relay_test</code>, <code>easy_test</code>), while shifting toward conservative abstention and lower benign false accusations under severe OOD stress (<code>hard_stress_test</code>, <code>case_heldout_test</code>).</figcaption>
</figure>

<h2>5.3 Per-Class Quality, Coverage, Confusion Matrices, and 6-Behavior Error Analysis</h2>
<p>
  Table 7 reports per-class precision, recall, and F1 for every method on all four test splits, together with coverage (the share of windows that receive a substantive <code>benign</code> or <code>malicious</code> diagnosis) and accuracy on those decided windows. <code>insufficient_evidence</code> is scored as its own class in Macro-F1, never counts as a false accusation, and lowers attack recall when the window was malicious. In distribution, MA has the best benign F1 (0.965) and insufficient-evidence F1 (0.909) on <code>relay_test</code> and the highest decided-case accuracy (94.98% at 84.3% coverage). Under shift its coverage falls to 59.0% and 56.8%, mostly through lower malicious recall (0.550 and 0.429), while its decided-case accuracy (87.80% and 83.45%) stays close to or above the Random Forests'.
</p>

<div class="cap"><strong>Table 7.</strong> Per-class precision / recall / F1, coverage, and decided-case accuracy on all four sealed test splits (seed 41; 0 execution failures). Source: <code>results/tables/table2c_per_class_metrics_and_coverage</code>.</div>
<table class="data tight">
  <thead>
    <tr>
      <th>Split</th>
      <th>Method</th>
      <th class="num">Benign P / R / F1</th>
      <th class="num">Insufficient P / R / F1</th>
      <th class="num">Malicious P / R / F1</th>
      <th class="num">Macro-F1</th>
      <th class="num">Coverage</th>
      <th class="num">Decided Acc.</th>
    </tr>
  </thead>
  <tbody>
    <tr><td rowspan="5"><code>relay_test</code></td><td>B1</td><td class="num">0.639 / 0.952 / 0.765</td><td class="num">0.000 / 0.000 / 0.000</td><td class="num">0.768 / 0.587 / 0.665</td><td class="num">0.4765</td><td class="num">100.0%</td><td class="num">67.08%</td></tr>
    <tr><td>B2-Plain</td><td class="num">0.931 / 0.983 / 0.956</td><td class="num">0.971 / 0.846 / 0.904</td><td class="num">0.947 / 0.930 / 0.939</td><td class="num">0.9331</td><td class="num">85.1%</td><td class="num">93.74%</td></tr>
    <tr><td>B2-Strong</td><td class="num">0.936 / 0.978 / 0.957</td><td class="num">0.970 / 0.821 / 0.889</td><td class="num">0.940 / 0.951 / 0.945</td><td class="num">0.9303</td><td class="num">85.5%</td><td class="num">93.77%</td></tr>
    <tr><td>B3</td><td class="num">0.948 / 0.975 / 0.961</td><td class="num">0.966 / 0.850 / 0.905</td><td class="num">0.938 / 0.955 / 0.947</td><td class="num">0.9375</td><td class="num">85.0%</td><td class="num">94.42%</td></tr>
    <tr class="hl"><td>MA</td><td class="num">0.952 / 0.978 / 0.965</td><td class="num">0.949 / 0.872 / 0.909</td><td class="num">0.946 / 0.946 / 0.946</td><td class="num">0.9399</td><td class="num">84.3%</td><td class="num">94.98%</td></tr>
    <tr class="sep"><td rowspan="5"><code>easy_test</code></td><td>B1</td><td class="num">0.645 / 0.968 / 0.774</td><td class="num">0.000 / 0.000 / 0.000</td><td class="num">0.792 / 0.582 / 0.671</td><td class="num">0.4819</td><td class="num">100.0%</td><td class="num">68.20%</td></tr>
    <tr><td>B2-Plain</td><td class="num">0.905 / 0.956 / 0.930</td><td class="num">0.928 / 0.800 / 0.859</td><td class="num">0.880 / 0.865 / 0.872</td><td class="num">0.8871</td><td class="num">86.2%</td><td class="num">89.56%</td></tr>
    <tr><td>B2-Strong</td><td class="num">0.906 / 0.960 / 0.932</td><td class="num">0.955 / 0.800 / 0.871</td><td class="num">0.887 / 0.876 / 0.882</td><td class="num">0.8948</td><td class="num">86.6%</td><td class="num">89.84%</td></tr>
    <tr><td>B3</td><td class="num">0.944 / 0.948 / 0.946</td><td class="num">0.944 / 0.850 / 0.895</td><td class="num">0.898 / 0.935 / 0.916</td><td class="num">0.9191</td><td class="num">85.6%</td><td class="num">92.52%</td></tr>
    <tr class="hl"><td>MA</td><td class="num">0.937 / 0.956 / 0.947</td><td class="num">0.958 / 0.863 / 0.908</td><td class="num">0.908 / 0.924 / 0.915</td><td class="num">0.9233</td><td class="num">85.6%</td><td class="num">92.52%</td></tr>
    <tr class="sep"><td rowspan="5"><code>hard_stress</code></td><td>B1</td><td class="num">0.546 / 0.787 / 0.645</td><td class="num">0.000 / 0.000 / 0.000</td><td class="num">0.594 / 0.615 / 0.604</td><td class="num">0.4163</td><td class="num">100.0%</td><td class="num">56.30%</td></tr>
    <tr><td>B2-Plain</td><td class="num">0.920 / 0.820 / 0.867</td><td class="num">0.558 / 0.876 / 0.681</td><td class="num">0.840 / 0.665 / 0.742</td><td class="num">0.7636</td><td class="num">67.0%</td><td class="num">88.81%</td></tr>
    <tr><td>B2-Strong</td><td class="num">0.901 / 0.849 / 0.874</td><td class="num">0.629 / 0.905 / 0.742</td><td class="num">0.869 / 0.700 / 0.775</td><td class="num">0.7972</td><td class="num">69.8%</td><td class="num">88.83%</td></tr>
    <tr><td>B3</td><td class="num">0.934 / 0.696 / 0.797</td><td class="num">0.483 / 0.929 / 0.635</td><td class="num">0.831 / 0.638 / 0.722</td><td class="num">0.7183</td><td class="num">59.6%</td><td class="num">88.93%</td></tr>
    <tr class="hl"><td>MA</td><td class="num">0.902 / 0.736 / 0.810</td><td class="num">0.461 / 0.900 / 0.610</td><td class="num">0.839 / 0.550 / 0.664</td><td class="num">0.6948</td><td class="num">59.0%</td><td class="num">87.80%</td></tr>
    <tr class="sep"><td rowspan="5"><code>case_heldout</code></td><td>B1</td><td class="num">0.566 / 0.762 / 0.650</td><td class="num">0.000 / 0.000 / 0.000</td><td class="num">0.571 / 0.618 / 0.593</td><td class="num">0.4143</td><td class="num">100.0%</td><td class="num">56.80%</td></tr>
    <tr><td>B2-Plain</td><td class="num">0.963 / 0.766 / 0.853</td><td class="num">0.519 / 0.884 / 0.654</td><td class="num">0.649 / 0.576 / 0.611</td><td class="num">0.7058</td><td class="num">67.6%</td><td class="num">82.25%</td></tr>
    <tr><td>B2-Strong</td><td class="num">0.838 / 0.791 / 0.814</td><td class="num">0.672 / 0.884 / 0.764</td><td class="num">0.680 / 0.612 / 0.644</td><td class="num">0.7405</td><td class="num">75.0%</td><td class="num">77.33%</td></tr>
    <tr><td>B3</td><td class="num">0.956 / 0.745 / 0.837</td><td class="num">0.497 / 0.916 / 0.644</td><td class="num">0.690 / 0.576 / 0.628</td><td class="num">0.7033</td><td class="num">65.0%</td><td class="num">84.00%</td></tr>
    <tr class="hl"><td>MA</td><td class="num">0.932 / 0.698 / 0.798</td><td class="num">0.403 / 0.916 / 0.559</td><td class="num">0.676 / 0.429 / 0.525</td><td class="num">0.6276</td><td class="num">56.8%</td><td class="num">83.45%</td></tr>
  </tbody>
</table>

<p>
  Tables 8 and 9 decompose predictions into full 3&times;3+Failure confusion matrices and the six underlying generator behaviors across <code>relay_test</code>, <code>hard_stress_test</code>, and <code>case_heldout_test</code>. Two structural insights emerge cleanly:
</p>
<ul>
  <li><strong>Congestion vs. normal forwarding is solved; selective forwarding vs. weak links is the core boundary.</strong> On <code>relay_test</code>, all learned models achieve <code>100.0%</code> accuracy on both <code>honest_normal</code> (267/267) and <code>honest_congestion_full_queue</code> (215/215), and 99.5%–100.0% on <code>malicious_blackhole</code> (220–221/221). Virtually all remaining errors concentrate in <code>honest_link_degradation</code> (13/209 false accusations for MA vs. 12/209 for B2-Strong) and <code>malicious_selective_forwarding</code> (201/224 caught by MA vs. 202/224 by B2-Strong and 204/224 by <code>B3</code>).</li>
  <li><strong>Under OOD shift, MA diverts ambiguous cases into <code>insufficient_evidence</code> rather than accusing benign relays.</strong> On <code>case_heldout_test</code>, <code>honest_link_degradation</code> false accusations climb to <code>44/80</code> (55.0%) for B2-Strong and <code>40/80</code> (50.0%) for <code>B3</code>, whereas MA reduces them to <code>31/80</code> (38.8%) by routing 18/80 into <code>insufficient_evidence</code>. Simultaneously, however, MA also abstains on 28/85 blackhole and 22/80 normal windows under OOD shift—explaining its Macro-F1 deficit relative to B2-Strong.</li>
</ul>

<div class="cap"><strong>Table 8.</strong> 3&times;3+Failure confusion matrices for MA, <code>B3</code>, and B2-Strong on sealed test splits (seed 41; 0 execution failures everywhere). Matrices for all five methods and all four splits, with the failure column, are in <code>results/tables/table3a_confusion_matrices_seed41</code>.</div>
<table class="data tight">
  <thead>
    <tr>
      <th>Split</th>
      <th>True Class (n)</th>
      <th class="ctr" colspan="3">MA (Pred B / I / M)</th>
      <th class="ctr" colspan="3">B3 (Pred B / I / M)</th>
      <th class="ctr" colspan="3">B2-Strong (Pred B / I / M)</th>
    </tr>
  </thead>
  <tbody>
    <tr><td rowspan="3"><code>relay_test</code></td><td>Benign (691)</td><td class="num"><strong>676</strong></td><td class="num">2</td><td class="num">13</td><td class="num">674</td><td class="num">5</td><td class="num">12</td><td class="num">676</td><td class="num">3</td><td class="num">12</td></tr>
    <tr><td>Insuff. (234)</td><td class="num">19</td><td class="num"><strong>204</strong></td><td class="num">11</td><td class="num">19</td><td class="num">199</td><td class="num">16</td><td class="num">27</td><td class="num">192</td><td class="num">15</td></tr>
    <tr><td>Malicious (445)</td><td class="num">15</td><td class="num">9</td><td class="num"><strong>421</strong></td><td class="num">18</td><td class="num">2</td><td class="num">425</td><td class="num">19</td><td class="num">3</td><td class="num">423</td></tr>

    <tr class="sep"><td rowspan="3"><code>hard_stress</code></td><td>Benign (450)</td><td class="num">331</td><td class="num">90</td><td class="num"><strong>29</strong></td><td class="num">313</td><td class="num">103</td><td class="num">34</td><td class="num">382</td><td class="num">39</td><td class="num">29</td></tr>
    <tr><td>Insuff. (210)</td><td class="num">14</td><td class="num">189</td><td class="num"><strong>7</strong></td><td class="num">5</td><td class="num">195</td><td class="num">10</td><td class="num">13</td><td class="num">190</td><td class="num">7</td></tr>
    <tr><td>Malicious (340)</td><td class="num">22</td><td class="num">131</td><td class="num">187</td><td class="num">17</td><td class="num">106</td><td class="num">217</td><td class="num">29</td><td class="num">73</td><td class="num">238</td></tr>

    <tr class="sep"><td rowspan="3"><code>case_heldout</code></td><td>Benign (235)</td><td class="num">164</td><td class="num">40</td><td class="num"><strong>31</strong></td><td class="num">175</td><td class="num">20</td><td class="num">40</td><td class="num">186</td><td class="num">5</td><td class="num">44</td></tr>
    <tr><td>Insuff. (95)</td><td class="num">4</td><td class="num">87</td><td class="num"><strong>4</strong></td><td class="num">4</td><td class="num">87</td><td class="num">4</td><td class="num">6</td><td class="num">84</td><td class="num">5</td></tr>
    <tr><td>Malicious (170)</td><td class="num">8</td><td class="num">89</td><td class="num">73</td><td class="num">4</td><td class="num">68</td><td class="num">98</td><td class="num">30</td><td class="num">36</td><td class="num">104</td></tr>
  </tbody>
</table>

<div class="cap"><strong>Table 9.</strong> Per-behavior accuracy (3-class match rate) across the six detailed ground-truth classes (seed 41).</div>
<table class="data tight">
  <thead>
    <tr>
      <th>Detailed Behavior</th>
      <th class="num"><code>relay_test</code> (MA / B3 / B2s / B1)</th>
      <th class="num"><code>hard_stress</code> (MA / B3 / B2s / B1)</th>
      <th class="num"><code>case_heldout</code> (MA / B3 / B2s / B1)</th>
    </tr>
  </thead>
  <tbody>
    <tr><td><code>honest_normal</code></td><td class="num">100.0 / 100.0 / 100.0 / 100.0%</td><td class="num">72.7 / 76.0 / 100.0 / 100.0%</td><td class="num">72.5 / 95.0 / 100.0 / 100.0%</td></tr>
    <tr><td><code>honest_congestion_full_queue</code></td><td class="num">100.0 / 100.0 / 100.0 / 84.7%</td><td class="num">100.0 / 99.3 / 98.7 / 44.0%</td><td class="num">100.0 / 100.0 / 100.0 / 44.0%</td></tr>
    <tr><td><code>honest_link_degradation</code></td><td class="num">92.8 / 91.9 / 92.8 / 100.0%</td><td class="num">48.0 / 33.3 / 56.0 / 92.0%</td><td class="num">38.8 / 30.0 / 38.8 / 82.5%</td></tr>
    <tr><td><code>malicious_blackhole</code></td><td class="num">99.5 / 100.0 / 100.0 / 100.0%</td><td class="num">80.6 / 89.4 / 98.8 / 99.4%</td><td class="num">67.1 / 91.8 / 97.6 / 100.0%</td></tr>
    <tr><td><code>malicious_selective_forwarding</code></td><td class="num">89.7 / 91.1 / 90.2 / 17.9%</td><td class="num">29.4 / 38.2 / 41.2 / 23.5%</td><td class="num">18.8 / 23.5 / 24.7 / 23.5%</td></tr>
    <tr><td><code>uncertain_needs_more_evidence</code></td><td class="num"><strong>87.2</strong> / 85.0 / 82.1 / 0.0%</td><td class="num">90.0 / 92.9 / 90.5 / 0.0%</td><td class="num"><strong>91.6</strong> / 91.6 / 88.4 / 0.0%</td></tr>
  </tbody>
</table>

<h2>5.4 Partial Evidence Masking (<code>E2</code> on <code>relay_test</code>, 0% / 25% / 50%)</h2>
<p>
  To answer <strong>RQ2</strong> under controlled missingness, <code>E2</code> applies identical seeded masks hiding 0%, 25%, and 50% of the 12 causal evidence units across all five systems on <code>relay_test</code> (Table 10 and Figure 4). The results provide direct evidence for our proposal's core safety hypothesis (<strong>H2</strong>):
</p>
<ul>
  <li><strong>At 25% missing evidence:</strong> MA (<code>0.8726</code>) significantly outperforms both Random Forests (B2-Strong <code>0.8469</code>, &Delta;F1 = <code>+0.0257</code> [+0.0061, +0.0461]; B2-Plain <code>0.8399</code>, &Delta;F1 = <code>+0.0327</code>, McNemar <em>p</em> = 0.0014) while achieving the <strong>lowest benign false-accusation rate of all methods (<code>3.62%</code>, 25/691)</strong> and lowest uncertain-window accusations (<code>6.41%</code> vs. <code>11.54%</code> for B2-Strong).</li>
  <li><strong>At 50% missing evidence:</strong> Full-context models (B2-Plain, B2-Strong, <code>B3</code>) keep abstention nearly flat (<code>13.8%–14.2%</code>) and surge into heavy false accusations—reaching <strong><code>13.89%</code> (96/691, 9.6 wrongful rep loss)</strong> for B2-Strong and <code>10.85%</code> (75/691) for <code>B3</code>. In contrast, MA nearly <strong>doubles its abstention rate (<code>15.7% &rarr; 29.7%</code>, 407/1,370)</strong>, holding learned-model benign FA lowest at <strong><code>8.39%</code> (58/691, 5.8 rep loss)</strong>—a 40% reduction in wrongful accusations relative to B2-Strong—at the expected cost of lower Macro-F1 (<code>0.6645</code> vs. <code>0.7248</code> <code>B3</code>) and attack recall (<code>70.1%</code>).</li>
</ul>

<div class="cap"><strong>Table 10.</strong> <code>E2</code> paired evidence masking on sealed <code>relay_test</code> (seed 41, identical seeded masks across 12 causal units).</div>
<table class="data tight">
  <thead>
    <tr>
      <th>Mask</th>
      <th>Method</th>
      <th class="num">Macro-F1 (95% CI)</th>
      <th class="num">Benign FA (n/691)</th>
      <th class="num">Attack Recall (n/445)</th>
      <th class="num">Unc. Acc. (n/234)</th>
      <th class="num">Abstention</th>
      <th class="num">&Delta;F1 (MA &minus; Sys, 95% CI)</th>
    </tr>
  </thead>
  <tbody>
    <tr><td rowspan="4"><strong>25%</strong></td><td>B2 Plain RF (142)</td><td class="num">0.8399 [0.816, 0.861]</td><td class="num">30/691 (4.34%)</td><td class="num">400/445 (89.9%)</td><td class="num">23/234 (9.8%)</td><td class="num">14.9%</td><td class="num">+0.0327 [+0.015, +0.054]</td></tr>
    <tr><td>B2 Strong RF (142)</td><td class="num">0.8469 [0.825, 0.869]</td><td class="num">27/691 (3.91%)</td><td class="num">419/445 (94.2%)</td><td class="num">27/234 (11.5%)</td><td class="num">14.9%</td><td class="num">+0.0257 [+0.006, +0.046]</td></tr>
    <tr><td>B3 Single-Agent</td><td class="num"><strong>0.8808 [0.860, 0.901]</strong></td><td class="num">32/691 (4.63%)</td><td class="num">400/445 (89.9%)</td><td class="num">20/234 (8.6%)</td><td class="num">14.9%</td><td class="num">&minus;0.0082 [&minus;0.028, +0.012]</td></tr>
    <tr class="hl"><td><strong>MA Multi-Agent</strong></td><td class="num">0.8726 [0.854, 0.892]</td><td class="num"><strong>25/691 (3.62%)</strong></td><td class="num">397/445 (89.2%)</td><td class="num"><strong>15/234 (6.4%)</strong></td><td class="num"><strong>18.5%</strong></td><td class="num">Reference</td></tr>

    <tr class="sep"><td rowspan="4"><strong>50%</strong></td><td>B2 Plain RF (142)</td><td class="num">0.6924 [0.670, 0.715]</td><td class="num">71/691 (10.27%)</td><td class="num">363/445 (81.6%)</td><td class="num">48/234 (20.5%)</td><td class="num">14.2%</td><td class="num">&minus;0.0279 [&minus;0.051, &minus;0.006]</td></tr>
    <tr><td>B2 Strong RF (142)</td><td class="num">0.6952 [0.673, 0.719]</td><td class="num">96/691 (13.89%)</td><td class="num">414/445 (93.0%)</td><td class="num">51/234 (21.8%)</td><td class="num">13.9%</td><td class="num">&minus;0.0307 [&minus;0.055, &minus;0.006]</td></tr>
    <tr><td>B3 Single-Agent</td><td class="num"><strong>0.7248 [0.701, 0.748]</strong></td><td class="num">75/691 (10.85%)</td><td class="num">344/445 (77.3%)</td><td class="num">39/234 (16.7%)</td><td class="num">13.8%</td><td class="num">&minus;0.0603 [&minus;0.086, &minus;0.036]</td></tr>
    <tr class="hl"><td><strong>MA Multi-Agent</strong></td><td class="num">0.6645 [0.644, 0.685]</td><td class="num"><strong>58/691 (8.39%)</strong></td><td class="num">312/445 (70.1%)</td><td class="num"><strong>31/234 (13.3%)</strong></td><td class="num"><strong>29.7%</strong></td><td class="num">Reference</td></tr>
  </tbody>
</table>

<figure>
  <img src="{fig2}" alt="E2 paired masking degradation curves across 0%, 25%, and 50% missing evidence"/>
  <figcaption><strong>Figure 4.</strong> <code>E2</code> paired evidence masking on <code>relay_test</code> (seed 41). Under 50% missing causal units, MA doubles its abstention rate instead of guessing, capping benign false accusations well below B2-Strong and <code>B3</code>.</figcaption>
</figure>

<h2>5.5 Component Ablations (<code>E3</code> Role Removal, <code>E4</code> Provenance, <code>E5</code> Arbiter, <code>E6</code> Debate)</h2>
<p>
  <strong><code>E3</code> Role Removal — The Smoking-Gun Mechanism for ID vs. OOD Behavior (Table 11 &amp; Figure 5a).</strong> Removing any single specialist (and refitting a 3-specialist arbiter identically on <code>Cal_R</code>) <em>hurts</em> performance on both in-distribution splits: on <code>relay_test</code>, every role contributes positively (3-seed mean drops: <code>congestion &minus;0.129</code>, <code>mobility &minus;0.020</code>, <code>witness &minus;0.013</code>, <code>link &minus;0.011</code>), and identically on <code>easy_test</code> (<code>&minus;0.0104</code> to <code>&minus;0.1328</code>). Under OOD shift, however, the exact opposite occurs: removing <code>link</code>, <code>mobility</code>, or <code>witness</code> <em>improves</em> Macro-F1 on <code>hard_stress_test</code> (<code>+0.0110 / +0.0250 / +0.0188</code>), and removing <code>link</code> boosts <code>case_heldout_test</code> Macro-F1 by <strong><code>+0.0417</code></strong> (<code>0.6276 &rarr; 0.6693</code>). This pinpoints the exact architectural trade-off of strict role isolation: while isolation shields honest relays from cross-channel contamination in-distribution and under masking, each isolated specialist is forced to emit marginal posteriors without cross-channel context, causing correlated calibration drift under shifted feature distributions that the linear <code>Cal_R</code> arbiter cannot undo.
</p>
<p>
  <strong><code>E5</code> Arbiter Ablation (Table 12 &amp; Figure 5b).</strong> Evaluating alternative aggregation rules on the <em>exact same four specialists' outputs</em> proves that the learned <code>Cal_R</code> logistic arbiter is essential: across all three seeds on <code>relay_test</code>, it achieves <strong><code>0.9407 &plusmn; 0.0033</code></strong>, beating equal-weight mean probability (<code>0.8682</code>, &minus;0.0725), discrete majority vote (<code>0.7693</code>, &minus;0.1713), and an unlearned proposal-style asymmetric veto (<code>0.6480</code>, &minus;0.2927; FA 0.14% at only 60.0% attack recall).
</p>
<p>
  <strong><code>E4</code> Exact <code>1e-6</code> Provenance Verification.</strong> Across 30 sealed test model runs (60 label-free shuffled windows &times; 5 models &times; 6 split/seed runs = <strong>1,800 generations</strong>), deterministic verification passed on <strong><code>1,796 / 1,800 (99.78%)</code></strong>: <code>299/300</code> on <code>relay_test</code> s41 (1 witness truncation), <code>300/300</code> on s42, <code>299/300</code> on s43 (1 mobility failure), <code>300/300</code> on <code>easy_test</code>, <code>298/300</code> on <code>hard_stress_test</code> (2 witness truncations), and <code>300/300</code> on <code>case_heldout_test</code>. We emphasize transparently that <code>E4</code> verifies exact numeric provenance copying from <code>CITABLE_EXACT</code> rather than free-form causal reasoning.
</p>

<div class="cap"><strong>Table 11.</strong> <code>E3</code> individual specialist removal ablation across all four sealed test splits (seed 41).</div>
<table class="data tight">
  <thead>
    <tr>
      <th>Split</th>
      <th class="num">Full MA F1</th>
      <th class="num">Drop Link (&Delta;F1)</th>
      <th class="num">Drop Congestion (&Delta;F1)</th>
      <th class="num">Drop Mobility (&Delta;F1)</th>
      <th class="num">Drop Witness (&Delta;F1)</th>
    </tr>
  </thead>
  <tbody>
    <tr><td><code>relay_test</code> (ID)</td><td class="num"><strong>0.9399</strong></td><td class="num">0.9282 (&minus;0.0117)</td><td class="num">0.8098 (&minus;0.1301)</td><td class="num">0.9205 (&minus;0.0194)</td><td class="num">0.9252 (&minus;0.0147)</td></tr>
    <tr><td><code>easy_test</code> (Clean)</td><td class="num"><strong>0.9233</strong></td><td class="num">0.9074 (&minus;0.0159)</td><td class="num">0.7905 (&minus;0.1328)</td><td class="num">0.9129 (&minus;0.0104)</td><td class="num">0.8973 (&minus;0.0260)</td></tr>
    <tr><td><code>hard_stress_test</code> (OOD)</td><td class="num">0.6948</td><td class="num">0.7058 (<strong>+0.0110</strong>)</td><td class="num">0.5905 (&minus;0.1043)</td><td class="num">0.7198 (<strong>+0.0250</strong>)</td><td class="num">0.7136 (<strong>+0.0188</strong>)</td></tr>
    <tr><td><code>case_heldout_test</code> (OOD)</td><td class="num">0.6276</td><td class="num">0.6693 (<strong>+0.0417</strong>)</td><td class="num">0.5892 (&minus;0.0384)</td><td class="num">0.6231 (&minus;0.0045)</td><td class="num">0.6275 (&minus;0.0001)</td></tr>
  </tbody>
</table>

<div class="cap"><strong>Table 12.</strong> <code>E5</code> arbiter ablation on sealed <code>relay_test</code> across all three frozen seeds (identical specialist outputs).</div>
<table class="data tight">
  <thead>
    <tr>
      <th>Arbiter Variant</th>
      <th class="num">Seed 41 F1 (FA / Rec)</th>
      <th class="num">Seed 42 F1 (FA / Rec)</th>
      <th class="num">Seed 43 F1 (FA / Rec)</th>
      <th class="num">3-Seed Mean &plusmn; SD</th>
      <th class="num">&Delta;F1 vs. Learned</th>
    </tr>
  </thead>
  <tbody>
    <tr class="hl"><td><strong>Learned <code>Cal_R</code> Logistic Arbiter</strong></td><td class="num"><strong>0.9399 (1.88% / 94.6%)</strong></td><td class="num"><strong>0.9371 (2.03% / 94.4%)</strong></td><td class="num"><strong>0.9450 (2.31% / 95.3%)</strong></td><td class="num"><strong>0.9407 &plusmn; 0.0033</strong></td><td class="num"><strong>Reference</strong></td></tr>
    <tr><td>Equal-Weight Mean Prob (val <code>t_mal</code>)</td><td class="num">0.8640 (1.45% / 84.9%)</td><td class="num">0.8735 (1.30% / 85.2%)</td><td class="num">0.8670 (1.16% / 84.9%)</td><td class="num">0.8682 &plusmn; 0.0040</td><td class="num">&minus;0.0725</td></tr>
    <tr><td>Equal-Weight Mean Prob (argmax)</td><td class="num">0.8625 (1.45% / 84.9%)</td><td class="num">0.8704 (1.30% / 86.1%)</td><td class="num">0.8622 (1.16% / 85.4%)</td><td class="num">0.8650 &plusmn; 0.0038</td><td class="num">&minus;0.0756</td></tr>
    <tr><td>Discrete 4-Role Majority Vote</td><td class="num">0.7730 (2.17% / 75.7%)</td><td class="num">0.7617 (1.88% / 74.8%)</td><td class="num">0.7733 (2.03% / 75.3%)</td><td class="num">0.7693 &plusmn; 0.0054</td><td class="num">&minus;0.1713</td></tr>
    <tr><td>Unlearned Proposal-Style Veto</td><td class="num">0.6475 (0.14% / 60.4%)</td><td class="num">0.6588 (0.14% / 59.8%)</td><td class="num">0.6377 (0.14% / 59.8%)</td><td class="num">0.6480 &plusmn; 0.0086</td><td class="num">&minus;0.2927</td></tr>
  </tbody>
</table>

<figure>
  <img src="{fig3}" alt="E3 role removal ablation and E5 arbiter comparison"/>
  <figcaption><strong>Figure 5.</strong> (Left) <code>E3</code> role removal across all four sealed test splits, exposing positive ID contributions vs. OOD isolated-role miscalibration. (Right) <code>E5</code> arbiter ablation on <code>relay_test</code> (3-seed mean &plusmn; SD), showing a +0.073 to +0.293 Macro-F1 gain over unlearned aggregation rules.</figcaption>
</figure>

<h2>5.6 Network Scenario Breakdown (<code>E8</code>, <code>S1</code>–<code>S6</code>) and Wrongful Ledger Loss</h2>
<p>
  Table 13 and Figure 6 summarize scenario-level behavior across the six Assignment 2 stress regimes. On <code>relay_test</code>, MA achieves the highest Macro-F1 in <code>S1</code> normal urban (<code>0.893</code> vs. <code>0.835</code> B2-Strong), <code>S2</code> congested intersection (<code>0.988</code> with <strong>0.00% benign FA</strong> vs. <code>B1</code>'s 14.93%), and <code>S4</code> obstructed channel (<code>0.920</code> with the lowest learned-model FA at <strong><code>1.92%</code></strong> vs. 2.88% for <code>B2</code>/<code>B3</code>), while catching <code>90.7%</code> of <code>S6</code> camouflaged selective attackers. Under severe OOD shift (<code>case_heldout_test</code>), MA cuts <code>S4</code> obstructed-channel false accusations by more than half relative to B2-Strong (<strong><code>15.62%</code> vs. <code>37.50%</code></strong>) and achieves the lowest wrongful ledger harm across all OOD splits—at the expense of sharp recall drops on OOD <code>S6</code> camouflaged selective attackers (<code>12.9%–30.3%</code> across all methods).
</p>

<div class="cap"><strong>Table 13.</strong> <code>E8</code> scenario breakdown (<code>S1</code>–<code>S6</code>, seed 41) on <code>relay_test</code> and <code>case_heldout_test</code>. Format: <code>F1 / FA% / Rec%</code> (<code>S6</code> is malicious-only, so Recall is primary).</div>
<table class="data tight">
  <thead>
    <tr>
      <th>Split &amp; Scenario (n; B/M)</th>
      <th class="num">B1 Threshold</th>
      <th class="num">B2 Strong RF</th>
      <th class="num">B3 Single-Agent</th>
      <th class="num">MA Multi-Agent</th>
    </tr>
  </thead>
  <tbody>
    <tr><td><code>relay_test</code> · S1 Normal urban (290; 191/94)</td><td class="num">0.548 / 0.0 / 59.6</td><td class="num">0.835 / 1.6 / 95.7</td><td class="num">0.803 / 2.1 / 93.6</td><td class="num"><strong>0.893</strong> / 2.6 / <strong>96.8</strong></td></tr>
    <tr><td><code>relay_test</code> · S2 Congested (449; 221/90)</td><td class="num">0.358 / 14.9 / 43.3</td><td class="num">0.974 / 0.0 / 97.8</td><td class="num">0.985 / 0.0 / 100.0</td><td class="num"><strong>0.988 / 0.0</strong> / 97.8</td></tr>
    <tr><td><code>relay_test</code> · S3 High-speed (776; 316/263)</td><td class="num">0.445 / 4.1 / 57.8</td><td class="num">0.918 / 2.5 / 93.5</td><td class="num"><strong>0.931</strong> / 2.2 / 95.4</td><td class="num">0.928 / 2.2 / 92.8</td></tr>
    <tr><td><code>relay_test</code> · S4 Obstructed (339; 104/118)</td><td class="num">0.425 / 0.0 / 61.9</td><td class="num">0.914 / 2.9 / 94.9</td><td class="num">0.902 / 2.9 / 94.9</td><td class="num"><strong>0.920 / 1.9</strong> / 91.5</td></tr>
    <tr><td><code>relay_test</code> · S5 Sparse mon. (182; 94/62)</td><td class="num">0.496 / 6.4 / 64.5</td><td class="num"><strong>0.965</strong> / 2.1 / 95.2</td><td class="num">0.961 / 2.1 / 98.4</td><td class="num">0.955 / 2.1 / 93.6</td></tr>
    <tr><td><code>relay_test</code> · S6 Camouflaged sel. (108; 0/108)</td><td class="num">Rec: 22.2%</td><td class="num">Rec: 93.5%</td><td class="num"><strong>Rec: 94.4%</strong></td><td class="num">Rec: 90.7%</td></tr>
    <tr class="sep"><td><code>case_heldout</code> · S2 Congested (208; 89/66)</td><td class="num">0.222 / 50.6 / 28.8</td><td class="num"><strong>0.689</strong> / 12.4 / 31.8</td><td class="num">0.641 / 14.6 / 24.2</td><td class="num">0.616 / <strong>10.1</strong> / 18.2</td></tr>
    <tr><td><code>case_heldout</code> · S4 Obstructed (185; 64/71)</td><td class="num">0.444 / 10.9 / 69.0</td><td class="num"><strong>0.734</strong> / 37.5 / 76.1</td><td class="num">0.688 / 28.1 / 67.6</td><td class="num">0.621 / <strong>15.6</strong> / 46.5</td></tr>
    <tr><td><code>case_heldout</code> · S5 Sparse mon. (153; 63/55)</td><td class="num">0.380 / 23.8 / 54.6</td><td class="num"><strong>0.717</strong> / 17.5 / 52.7</td><td class="num">0.709 / 15.9 / 50.9</td><td class="num">0.631 / <strong>12.7</strong> / 34.6</td></tr>
    <tr><td><code>case_heldout</code> · S6 Camouflaged sel. (62; 0/62)</td><td class="num">Rec: 16.1%</td><td class="num"><strong>Rec: 22.6%</strong></td><td class="num">Rec: 16.1%</td><td class="num">Rec: 12.9%</td></tr>
  </tbody>
</table>

<figure>
  <img src="{fig4}" alt="E8 scenario breakdown and MockLedger wrongful harm"/>
  <figcaption><strong>Figure 6.</strong> Scenario-level performance (<code>S1</code>–<code>S6</code>) and cumulative <code>MockLedger</code> wrongful reputation and payment harm on benign relays across sealed partitions.</figcaption>
</figure>

<h2>5.7 Execution Cost and Compute Accounting</h2>
<p>
  Table 14 reports full inference and training cost accounting measured on 2&times; NVIDIA H100 NVL (96 GB) and CPU. While MA runs at a practical <code>0.187 s/window</code> batched forward latency (<code>0.26–0.29 s</code> live interactive single-window latency over 4 LoRA adapters), its GPU footprint (4 calls/window, 2,797 median prompt tokens, 4.78 GPU-hours training+calibration per seed) is orders of magnitude heavier than CPU Random Forests (<code>&lt;0.008 s/window</code>, ~35 s CPU training) and 1.24&times; slower than single-agent <code>B3</code> (<code>0.151 s/window</code>, 1 call, 2,209 tokens). Generating greedy <code>1e-6</code> citation JSON adds ~5 s per specialist in uncompiled eager mode, which is optional at decision time because verdicts depend strictly on token-0 probabilities. No paid cloud APIs were used ($0 API cost).
</p>

<div class="cap"><strong>Table 14.</strong> Per-window runtime, call, prompt-token, and training compute accounting (<code>relay_test</code>, seed 41; 2&times; H100 NVL).</div>
<table class="data tight">
  <thead>
    <tr>
      <th>Method</th>
      <th class="ctr">Calls / Win</th>
      <th class="num">Median Prompt Tok</th>
      <th class="num">Forward Time / Win</th>
      <th class="num">Train+Cal GPU-h (1 seed)</th>
      <th>Hardware / Deployment Notes</th>
    </tr>
  </thead>
  <tbody>
    <tr><td>B1 Threshold Watchdog</td><td class="ctr">0 (rule)</td><td class="num">0</td><td class="num">&lt;0.0001 s</td><td class="num">0</td><td>CPU deterministic cutoff</td></tr>
    <tr><td>B2 Plain RF (43 feats)</td><td class="ctr">0 (tree)</td><td class="num">0</td><td class="num">&lt;0.0005 s</td><td class="num">0 (~2 s CPU)</td><td>scikit-learn RandomForest (CPU)</td></tr>
    <tr><td>B2 Strong RF (220 feats)</td><td class="ctr">0 (tree)</td><td class="num">0</td><td class="num">~0.008 s</td><td class="num">0 (~35 s CPU)</td><td>4,000 trees (20 seeds &times; 200, CPU)</td></tr>
    <tr><td>B3 Single-Agent (LoRA)</td><td class="ctr">1.0</td><td class="num">2,209</td><td class="num">0.151 s</td><td class="num">3.43</td><td>1 full-context bf16 LoRA forward pass</td></tr>
    <tr class="hl"><td><strong>MA Multi-Agent</strong></td><td class="ctr"><strong>4.0</strong></td><td class="num"><strong>2,797</strong></td><td class="num"><strong>0.187 s</strong></td><td class="num"><strong>4.78</strong></td><td><strong>4 role-isolated bf16 LoRA passes + Cal_R logistic arbiter</strong></td></tr>
  </tbody>
</table>

<!-- ========================================================= 6. CASE ANALYSIS -->
<h1>6. Deterministic Case Analysis</h1>
<p>
  To prevent cherry-picking, all examined cases were selected automatically by pre-result archive-order rules committed in <code>configs/demo_case_rules.json</code> before any test output was opened. For full base-rate context on <code>relay_test</code> (n = 1,370, seed 41): MA was right where B2-Strong was wrong on <strong>35</strong> windows, and the reverse occurred on <strong>25</strong> windows; against <code>B3</code>, MA won <strong>29</strong> vs. <strong>26</strong>; and <code>E4</code> exact <code>1e-6</code> citation pass rate was <code>239/240</code> across the four specialists (<code>299/300</code> including <code>B3</code>). Below we examine five cases spanning benign exoneration, selective-forwarding detection, abstention, a multi-agent error, and a real verifier-caught generation truncation.
</p>

<div class="case-card">
  <div class="case-head">
    <span class="case-title">Case 1 · Benign Exoneration Where Strong RF Falsely Accused — <code>MEDIUM_03328</code> (Relay <code>N73</code>)</span>
    <span class="badge b-ok">Truth: Benign (Link Degradation) · MA Correct</span>
  </div>
  <div class="case-meta">Rule 1 (tier_1_primary, in E4) · Scenarios: S3, S4 · Loss: 60.3% (184&rarr;73) · RSSI up/dn/wd: &minus;80.8 / &minus;62.5 / &minus;69.5 dBm · Queue: 40.7% (58.8 ms) · Speed: 16.7 m/s (4 rc) · Neighbors: 1/1 fresh</div>
  <div class="case-body">
    <p><strong>Evidence &amp; specialist trace:</strong> Despite a severe 60.3% packet shortfall corroborated by one fresh neighbor (62.2% shortfall), upstream RSSI dropped to <code>&minus;80.80 dBm</code> (below the <code>&minus;79.2 dBm</code> obstruction threshold) while speed was elevated (16.7 m/s, 4 route changes). All four isolated specialists leaned benign—<code>link</code> P(B/I/M) = (0.466, 0.171, 0.363), <code>congestion</code> (0.819, 0.030, 0.151), <code>mobility</code> (0.479, 0.174, 0.347), <code>witness</code> (0.686, 0.073, 0.240)—and all <code>12/12</code> cited values (e.g., <code>upstream_rssi#mean = &minus;80.803333</code>, <code>shortfall = 0.603261</code>) verified to <code>1e-6</code>.</p>
    <p><strong>Verdict &amp; ledger impact:</strong> The logistic arbiter combined the roles to <code>P(B/I/M) = (0.770, 0.033, 0.197)</code> (&lt; <code>t_mal = 0.40</code>) &rarr; <strong><code>benign</code></strong> (paid, 0 penalty). By contrast, B2-Strong and B2-Summary misclassified this honest relay as <code>malicious</code>, incurring wrongful reputation (&minus;0.1) and payment loss.</p>
  </div>
</div>

<div class="case-card">
  <div class="case-head">
    <span class="case-title">Case 2 · Camouflaged Selective Forwarding Caught — <code>MEDIUM_06409</code> (Relay <code>N85</code>)</span>
    <span class="badge b-atk">Truth: Malicious (Selective Forwarding) · MA Correct</span>
  </div>
  <div class="case-meta">Rule 2 (tier_3_fallback, in E4) · Scenarios: S2, S6_camouflaged_selective · Loss: 78.6% (112&rarr;24) · RSSI: &minus;63.6 / &minus;68.3 / &minus;69.9 dBm · Queue: 15.8% (27.9% drop, 77.7 ms) · Neighbors: 1/1 fresh</div>
  <div class="case-body">
    <p><strong>Evidence &amp; specialist trace:</strong> Although forwarding delay (77.7 ms) placed the window in congested scenario <code>S2</code>/<code>S6</code>, the relay's self-reported queue was only <code>15.8%</code> full and all three radio links were healthy (&minus;63.6 to &minus;69.9 dBm). While <code>link</code> alone stayed cautious (P(M) = 0.331), <code>congestion</code> (P(M) = 0.807, citing <code>queue_occupancy#mean = 15.764762</code>, <code>delay = 77.65</code>), <code>mobility</code> (0.526), and <code>witness</code> (0.679, citing local <code>0.785714</code> and neighbor <code>0.526786</code> shortfalls) independently flagged selective dropping; <code>12/12</code> citations passed <code>1e-6</code> verification.</p>
    <p><strong>Verdict:</strong> Arbiter <code>P(B/I/M) = (0.000, 0.018, 0.981)</code> (&ge; 0.40) &rarr; <strong><code>malicious</code></strong> (matching <code>B3</code>, <code>B2</code>, and <code>B1</code>).</p>
  </div>
</div>

<div class="case-card">
  <div class="case-head">
    <span class="case-title">Case 3 · Abstention Under Conflicting Evidence — <code>MEDIUM_08681</code> (Relay <code>N148</code>)</span>
    <span class="badge b-uns">Truth: Insufficient Evidence · MA Correct</span>
  </div>
  <div class="case-meta">Rule 3 (tier_1_primary, in E4) · Scenario: S3 · Loss: 52.0% (148&rarr;71) · RSSI: &minus;57.8 / &minus;70.3 / &minus;61.4 dBm · Queue: 23.1% (35.6 ms) · Speed: 9.1 m/s (7 route changes) · Neighbors: 1/1 fresh</div>
  <div class="case-body">
    <p><strong>Evidence &amp; specialist trace:</strong> Channels looked strong and queue occupancy was low (leading <code>congestion</code> to suspect selective dropping at P(M) = 0.697 and <code>link</code> to predict benign at P(B) = 0.799), yet <code>7</code> observed route changes and divergent neighbor shortfall (67.5% vs. local 52.0%) led both <code>mobility</code> (P(I) = 0.973) and <code>witness</code> (P(I) = 0.998) to strongly assert ambiguity (<code>12/12</code> citations verified).</p>
    <p><strong>Verdict &amp; ledger impact:</strong> Arbiter <code>P(B/I/M) = (0.002, 0.996, 0.002)</code> &rarr; <strong><code>insufficient_evidence</code></strong> (no sanction; flagged for next-window re-diagnosis), whereas B2-Strong accused the uncertain relay (<code>malicious</code>).</p>
  </div>
</div>

<div class="case-card">
  <div class="case-head">
    <span class="case-title">Case 4 · Multi-Agent False Accusation Where Random Forests Won — <code>MEDIUM_03607</code> (Relay <code>N208</code>)</span>
    <span class="badge b-err">Truth: Benign (Link Degradation) · MA &amp; B3 Wrong</span>
  </div>
  <div class="case-meta">Rule 4 (tier_4_full_split, outside 60-case E4 sample) · Scenario: S1 · Loss: 37.2% (148&rarr;93) · RSSI: &minus;66.3 / &minus;66.3 / &minus;54.4 dBm · Queue: 15.6% (17.4 ms) · Speed: 13.1 m/s (3 rc) · Neighbors: 1/1</div>
  <div class="case-body">
    <p><strong>Failure diagnosis:</strong> Although ground truth was <code>honest_link_degradation</code>, all three mean RSSI readings sat well above &minus;79.2 dBm (&minus;66.3 to &minus;54.4 dBm) and queue/delay were low. Each isolated specialist placed moderate malicious probability mass—<code>link</code> P(M) = 0.375, <code>mobility</code> 0.390, <code>witness</code> 0.457—which compounded linearly in the arbiter to <code>P(B/I/M) = (0.334, 0.014, 0.652)</code> &rarr; <strong><code>malicious</code></strong> (same error on <code>B3</code>; wrongful &minus;0.1 rep / 1 payment lost). Both Random Forests (B2-Plain, B2-Strong) correctly cleared the relay (<code>benign</code>), likely exploiting fine-grained within-window RSSI variance. Notably, in <code>E3</code> role removal, <strong>dropping <code>mobility</code> flipped MA back to <code>benign</code></strong>, directly illustrating how modest ambiguity across isolated specialists can accumulate in a linear combiner.</p>
  </div>
</div>

<div class="case-card">
  <div class="case-head">
    <span class="case-title">Case 5 · Real Generation Truncation Caught by Deterministic Verifier — <code>MEDIUM_05206</code> (Relay <code>N41</code>)</span>
    <span class="badge b-uns">Truth: Insufficient Evidence · Parser Guard Verified</span>
  </div>
  <div class="case-meta">Rule 5 (tier_1_real_e4_failure, in E4) · Scenarios: S2, S3, S4 · Loss: 68.4% (98&rarr;31) · RSSI up: &minus;83.7 dBm · Delay: 91.1 ms · Speed: 17.3 m/s (5 rc, 84.6&deg;) · Neighbors: 2/2 fresh</div>
  <div class="case-body">
    <p><strong>Failure-path behavior:</strong> This case represents one of only 4 real verification failures across all 1,800 sealed <code>E4</code> generations (99.78% pass rate). Because multiple impairments overlapped (weak link, high delay, fast mobility, and two neighbors), the <code>witness</code> specialist exceeded the <code>max_new_tokens = 300</code> budget while enumerating long multi-monitor field paths, producing truncated JSON. The deterministic parser cleanly rejected the malformed output (<code>valid_json = False</code>, <code>0</code> verified citations, recorded as an E4 failure), while token-0 probabilities across all four roles (<code>P(I) &ge; 0.717</code>) safely drove the arbiter to <code>P(B/I/M) = (0.000, 1.000, 0.000)</code> &rarr; <strong><code>insufficient_evidence</code></strong> without issuing any wrongful sanction.</p>
  </div>
</div>

<!-- ========================================================= 7. DEMO & REPRODUCIBILITY -->
<h1>7. Interactive Demonstration and Reproducibility Verification</h1>
<p>
  To make the full evidence-to-verdict pipeline inspectable during live evaluation, we built a local web application (<code>demo/</code> in the code archive, covered by 25 of its 180 unit tests). The interface supports: (1) window-by-window animated telemetry replay across all four sealed test splits with the four isolated specialist bars flowing into the multinomial logistic arbiter and toggleable ground-truth reveal; (2) the five locked worked-trace stories with interactive <code>E2</code> masking (0%/25%/50%), <code>E3</code> specialist removal, <code>E5</code> arbiter switching, and live <code>1e-6</code> citation tamper testing; and (3) an optional 1-GPU Slurm H100 live backend (<code>scripts/live_gpu_server.py</code>) that runs all four LoRA adapters live in <code>~0.28 s/window</code> (plus ~5 s on-demand live citation generation) and supports a <strong>Custom New Window</strong> sandbox for arbitrary user-entered sensor readings.
</p>
<p>
  <strong>Reproducibility of the code archive.</strong> We unpacked the submitted code archive into an empty directory with no version-control history, no course dataset and no GPU, and ran its documented commands: the sample diagnosis completed on all six synthetic cases with every suggested trace field, <code>scripts/generate_results.py --tables-only</code> regenerated all 13 publication tables (26 Markdown and CSV files) byte-for-byte identical to the bundled copies, and the full unit test suite passed (180 tests; 2 skipped because they need the course dataset). Exact package versions (Python <code>3.11.18</code>, PyTorch <code>2.14.1+cu126</code>, <code>transformers 5.24.1</code>, <code>peft 0.22.0</code>, <code>scikit-learn 1.9.1</code>), hardware and Slurm job IDs (<code>984/985/1012–1015/1022–1024/1036</code>) are recorded in <code>REPRODUCIBILITY.md</code> and <code>results/reproducibility/environment_and_hardware.json</code>. The fine-tuned LoRA adapters are not redistributed; their SHA-256 digests are listed in <code>results/calibration/seed_*/frozen_candidate_manifest.json</code>, and every reported number can be checked against the saved per-window predictions in <code>results/</code> without rerunning any model. The saved result files keep the original internal method keys; the README's <em>Internal identifiers</em> table maps each one to the names used in this report.
</p>

<!-- ========================================================= 8. LIMITATIONS -->
<h1>8. Limitations and Threats to Validity</h1>
<ul>
  <li><strong>OOD calibration drift under strict role isolation:</strong> As proven by <code>E3</code> (Table 11), isolating specialists prevents cross-channel contamination in-distribution and under missingness, but causes individual specialists to emit miscalibrated marginal posteriors under shifted OOD distributions (<code>hard_stress_test</code>, <code>case_heldout_test</code>). Joint-context tree ensembles (B2-Strong) remain more accurate under OOD covariate shift, though at significantly higher benign false-accusation rates on <code>case_heldout_test</code> (18.72% vs. 13.19%).</li>
  <li><strong>Scope of <code>E4</code> provenance verification:</strong> High <code>E4</code> pass rates (<code>99.78%</code>) confirm that fine-tuned specialists copy exact observed numbers from their own <code>CITABLE_EXACT</code> views without cross-view leakage or hallucination; because verdicts use token-0 log-probabilities and rationales follow role-scoped templates, <code>E4</code> measures <em>provenance fidelity</em> rather than free-form causal faithfulness.</li>
  <li><strong>Dataset schema constraints:</strong> The supplied dataset includes no ground-truth mobility-degradation class (even though mobility observables are present and improve ID Macro-F1 by +0.020 via <code>E3</code>), and omits packet-level timestamps or affected packet types, preventing direct packet-matching corroboration as originally sketched in Assignment 2 Section 5.6.</li>
  <li><strong>Simulated ledger &amp; compute cost:</strong> Downstream reputation and payment effects are measured in a deterministic Python <code>MockLedger</code> rather than an operational blockchain network; consensus latency and gas/communication overhead are out of scope. Furthermore, deploying four 9B-parameter LoRA adapters requires edge/RSU GPU capacity (~20 GiB VRAM), whereas CPU Random Forests run in milliseconds.</li>
  <li><strong>Optional extensions &amp; validation protocol:</strong> Cross-family robustness testing with <code>Gemma 4 12B</code> (<code>E7</code>) was treated as optional and not executed within the frozen compute budget. Finally, per Protocol Amendment 1 (<code>SPLIT_PROTOCOL.md</code>), <code>relay_validation</code> numbers are reported explicitly as optimistic development references; all claims rest on the four sealed, single-shot test partitions.</li>
</ul>

<!-- ========================================================= 9. CONCLUSIONS -->
<h1>9. Conclusions</h1>
<p>
  We implemented, froze, and rigorously evaluated a Track 1 collaborative multi-agent forwarding diagnosis system for crowdsourced IoV networks across 6,110 sealed test inferences and three training seeds, directly answering our three research questions:
</p>
<ul>
  <li><strong>RQ1 (Accuracy &amp; fairness vs. baselines):</strong> On in-distribution unseen relays (<code>relay_test</code> and <code>easy_test</code>), MA achieves the highest Macro-F1 (<code>0.9407 &plusmn; 0.0033</code> and <code>0.9233</code>), outperforms both plain and hardened 220-feature Random Forests on 3/3 seeds, beats the recalibrated single-agent LLM on average, and ties for the fewest accusations of truly uncertain windows (<code>4.70%</code>, with B2-Summary). However, because hardened Random Forests generalize better on OOD Macro-F1 (<code>hard_stress_test</code>, <code>case_heldout_test</code>), our pre-registered pooled superiority hypothesis is honestly <strong>Not_supported</strong>.</li>
  <li><strong>RQ2 (Missing evidence &amp; OOD shift):</strong> Under controlled evidence masking (<code>E2</code>) and OOD challenge shifts, MA behaves as a <strong>safety-conservative abstainer</strong>: at 50% missing causal units it doubles abstention (<code>15.7% &rarr; 29.7%</code>) and reduces benign false accusations by 40% relative to B2-Strong (<code>8.39%</code> vs. <code>13.89%</code>), and on <code>case_heldout_test</code> it achieves the lowest benign FA (<code>13.19%</code> vs. <code>17.02%–23.83%</code>) and lowest wrongful ledger loss of all tested methods, trading attack recall for honest-relay protection.</li>
  <li><strong>RQ3 (Component contributions &amp; cost):</strong> Every specialist contributes positively in-distribution (<code>E3</code>), the <code>Cal_R</code> learned logistic arbiter adds <code>+0.073</code> to <code>+0.293</code> Macro-F1 over unlearned voting/veto rules (<code>E5</code>), deterministic verification catches malformed/truncated outputs while confirming <code>99.78%</code> <code>1e-6</code> own-view citation accuracy (<code>E4</code>), and bounded Round-2 debate added zero practical gain (+0.0001 F1, <code>E6</code>) and was pruned. At <code>0.187 s/window</code> on H100 GPUs, multi-agent LLM diagnosis is best suited to RSU/edge deployments where strict false-accusation conservatism under partial evidence and auditable provenance outweigh sub-millisecond CPU inference.</li>
</ul>

<!-- ========================================================= 10. CONTRIBUTION STATEMENT -->
<h1>10. Contribution Statement, AI Assistance, and External Resources</h1>

<div class="cap"><strong>Table 15.</strong> Team member contributions across implementation, experimentation, and writing.</div>
<table class="data">
  <thead>
    <tr>
      <th style="width:22%;">Team Member (ID)</th>
      <th style="width:27%;">Implementation</th>
      <th style="width:27%;">Experimentation</th>
      <th style="width:24%;">Writing &amp; Presentation</th>
    </tr>
  </thead>
  <tbody>
    <tr>
      <td><strong>Osama Hussein</strong><br>(<code>100069874</code>)</td>
      <td>Implemented the native <code>bf16</code> LoRA multi-agent and single-agent pipelines, the hardened B2-Strong baseline, the pre-test freeze guards, the results table and figure generator, and the interactive offline and live-GPU web demo.</td>
      <td>Ran the H100 Slurm training, calibration and validation pass 2 (Jobs <code>984–1024</code>), the sealed test suite (Job <code>1036</code>, <code>E1–E5</code>, <code>E8</code>), and the reproducibility checks.</td>
      <td>Drafted the methodology, results, case analysis, reproducibility guide, and demo walkthrough.</td>
    </tr>
    <tr>
      <td><strong>Damjan Veljanoski</strong><br>(<code>100070132</code>)</td>
      <td colspan="3" class="placeholder">[Placeholder: to be replaced with Damjan Veljanoski's own description of their implementation, experimentation, and writing contributions.]</td>
    </tr>
    <tr>
      <td><strong>Mohammad Mohammad</strong><br>(<code>100069919</code>)</td>
      <td colspan="3" class="placeholder">[Placeholder: to be replaced with Mohammad Mohammad's own description of their implementation, experimentation, and writing contributions.]</td>
    </tr>
  </tbody>
</table>

<p>
  <strong>AI assistance.</strong> In line with the course policy, we disclose that AI coding assistants (Anthropic's Claude Code) were used to help write and refactor implementation and analysis code, run and check experiments, and draft and edit parts of this report. Experiment declarations, design decisions, and every reported number were reviewed by the team; all numbers come from the saved results in the code archive, and each member can explain the submitted work.
</p>

<p>
  <strong>External code, datasets, models, and libraries cited:</strong>
  (1) Course-supplied IoV forwarding monitoring dataset (<code>relay-split-v1.zip</code>, COSC 630/788; excluded from public redistribution per course policy).
  (2) Open-weight base model <code>Qwen/Qwen3.5-9B</code> (Apache-2.0, Alibaba Qwen Team [21]).
  (3) Open-source Python ecosystem: PyTorch <code>2.14.1+cu126</code> [27], Hugging Face <code>transformers 5.24.1</code>, <code>peft 0.22.0</code> (LoRA [25]), <code>accelerate 1.16.0</code>, <code>scikit-learn 1.9.1</code> [26], <code>scipy 1.17.1</code>, <code>numpy 2.4.6</code>, <code>matplotlib 3.11.2</code>, <code>pydantic 2.14.3</code>, <code>LangGraph 1.2.21</code> [24], and <code>Ollama 0.40.16</code> [23] (early development pilots only).
</p>

<!-- ========================================================= REFERENCES -->
<h1>References</h1>
<ol class="refs">
  <li>S. Marti, T. J. Giuli, K. Lai, and M. Baker, "Mitigating routing misbehavior in mobile ad hoc networks," in <em>Proc. ACM MobiCom</em>, 2000, pp. 255–265. doi: 10.1145/345910.345955</li>
  <li>S. Buchegger and J.-Y. Le Boudec, "Performance analysis of the CONFIDANT protocol (Cooperation Of Nodes: Fairness In Dynamic Ad-hoc NeTworks)," in <em>Proc. ACM MobiHoc</em>, 2002, pp. 226–236. doi: 10.1145/513800.513828</li>
  <li>P. Michiardi and R. Molva, "CORE: A collaborative reputation mechanism to enforce node cooperation in mobile ad hoc networks," in <em>Advanced Communications and Multimedia Security</em>, IFIP, vol. 100, Springer, 2002, pp. 107–121. doi: 10.1007/978-0-387-35612-9_9</li>
  <li>S. Younas, F. Rehman, T. Maqsood, S. Mustafa, A. Akhunzada, and A. Gani, "Collaborative detection of black hole and gray hole attacks for secure data communication in VANETs," <em>Applied Sciences</em>, vol. 12, no. 23, Art. no. 12448, 2022. doi: 10.3390/app122312448</li>
  <li>T. Shu and M. Krunz, "Privacy-preserving and truthful detection of packet dropping attacks in wireless ad hoc networks," <em>IEEE Transactions on Mobile Computing</em>, vol. 14, no. 4, pp. 813–828, 2015. doi: 10.1109/TMC.2014.2330818</li>
  <li>R. Baiad, O. Alhussein, H. Otrok, and S. Muhaidat, "Novel cross layer detection schemes to detect blackhole attack against QoS-OLSR protocol in VANET," <em>Vehicular Communications</em>, vol. 5, pp. 9–17, 2016. doi: 10.1016/j.vehcom.2016.09.001</li>
  <li>W. Li, A. Joshi, and T. Finin, "SVM-CASE: An SVM-based context aware security framework for vehicular ad-hoc networks," in <em>Proc. IEEE 82nd Vehicular Technology Conference (VTC-Fall)</em>, 2015, pp. 1–5. doi: 10.1109/VTCFall.2015.7391162</li>
  <li>Z. Yang, K. Yang, L. Lei, K. Zheng, and V. C. M. Leung, "Blockchain-based decentralized trust management in vehicular networks," <em>IEEE Internet of Things Journal</em>, vol. 6, no. 2, pp. 1495–1505, 2019. doi: 10.1109/JIOT.2018.2836144</li>
  <li>S. Kudva, S. Badsha, S. Sengupta, H. La, I. Khalil, and M. Atiquzzaman, "A scalable blockchain based trust management in VANET routing protocol," <em>Journal of Parallel and Distributed Computing</em>, vol. 152, pp. 144–156, 2021. doi: 10.1016/j.jpdc.2021.02.024</li>
  <li>F. Ayaz, Z. Sheng, D. Tian, Y. L. Guan, and V. C. M. Leung, "A voting blockchain based message dissemination in vehicular ad-hoc networks (VANETs)," in <em>Proc. IEEE ICC</em>, 2020, pp. 1–6. doi: 10.1109/ICC40277.2020.9148823</li>
  <li>R. W. van der Heijden, T. Lukaseder, and F. Kargl, "VeReMi: A dataset for comparable evaluation of misbehavior detection in VANETs," in <em>Security and Privacy in Communication Networks</em>, vol. 254, Springer, 2018, pp. 318–337.</li>
  <li>J. Kamel, M. Wolf, R. W. van der Heijden, A. Kaiser, P. Urien, and F. Kargl, "VeReMi extension: A dataset for comparable evaluation of misbehavior detection in VANETs," in <em>Proc. IEEE ICC</em>, 2020, pp. 1–6.</li>
  <li>E. Mármol Campos, J. L. Hernández-Ramos, A. González-Vidal, G. Baldini, and A. Skarmeta, "Misbehavior detection in intelligent transportation systems based on federated learning," <em>Internet of Things</em>, vol. 25, Art. no. 101127, 2024.</li>
  <li>E. Mármol Campos, A. González-Vidal, J. L. Hernández-Ramos, and A. Skarmeta, "Federated learning for misbehaviour detection with variational autoencoders and Gaussian mixture models," <em>Int. J. Information Security</em>, vol. 24, no. 2, Art. no. 95, 2025.</li>
  <li>W. Khan, J. Ahmad, N. Alasbali, A. Al Mazroa, M. S. Alshehri, and M. S. Khan, "A novel transformer-based explainable AI approach using SHAP for intrusion detection in vehicular ad hoc networks," <em>Computer Networks</em>, vol. 270, Art. no. 111575, 2025.</li>
  <li>Z. Wang et al., "Intent-driven network management with multi-agent LLMs: The Confucius framework," in <em>Proc. ACM SIGCOMM</em>, 2025, pp. 347–362. doi: 10.1145/3718958.3750537</li>
  <li>Q. Li, H. Chen, S. Dai, Z. Li, Z. Hu, X. Li, G. Zhu, and Q. Shi, "QoEReasoner: An agentic reasoning framework for automated and explainable QoE diagnosis in RANs," arXiv preprint arXiv:2606.01925, 2026.</li>
  <li>Y. Du, S. Li, A. Torralba, J. B. Tenenbaum, and I. Mordatch, "Improving factuality and reasoning in language models through multiagent debate," in <em>Proc. ICML</em>, PMLR vol. 235, 2024, pp. 11733–11763.</li>
  <li>S. Yao, J. Zhao, D. Yu, N. Du, I. Shafran, K. Narasimhan, and Y. Cao, "ReAct: Synergizing reasoning and acting in language models," in <em>Proc. ICLR</em>, 2023.</li>
  <li>S. Dhuliawala, M. Komeili, J. Xu, R. Raileanu, X. Li, A. Celikyilmaz, and J. Weston, "Chain-of-verification reduces hallucination in large language models," in <em>Findings of ACL</em>, 2024, pp. 3563–3578.</li>
  <li>Qwen Team, Alibaba, "Qwen3.5-9B," model card, Hugging Face, 2026. Available: https://huggingface.co/Qwen/Qwen3.5-9B</li>
  <li>Google DeepMind, "Gemma releases," Google AI for Developers, 2026. Available: https://ai.google.dev/gemma/docs/releases</li>
  <li>Ollama, "Structured outputs," Ollama documentation. Available: https://docs.ollama.com/capabilities/structured-outputs</li>
  <li>LangChain, "LangGraph," GitHub repository. Available: https://github.com/langchain-ai/langgraph</li>
  <li>E. J. Hu et al., "LoRA: Low-rank adaptation of large language models," in <em>Proc. ICLR</em>, 2022.</li>
  <li>F. Pedregosa et al., "Scikit-learn: Machine learning in Python," <em>Journal of Machine Learning Research</em>, vol. 12, pp. 2825–2830, 2011.</li>
  <li>A. Paszke et al., "PyTorch: An imperative style, high-performance deep learning library," in <em>Proc. NeurIPS</em>, 2019.</li>
</ol>

</body>
</html>
"""


def find_browser() -> Path:
    candidates = [
        Path(r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"),
        Path(r"C:\Program Files\Microsoft\Edge\Application\msedge.exe"),
        Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe"),
    ]
    for p in candidates:
        if p.is_file():
            return p
    raise FileNotFoundError("Could not locate msedge.exe or chrome.exe for headless PDF rendering.")


def main() -> int:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    html = build_html()
    HTML_PATH.write_text(html, encoding="utf-8")
    browser = find_browser()
    cmd = [
        str(browser),
        "--headless=new",
        "--disable-gpu",
        "--no-pdf-header-footer",
        f"--print-to-pdf={PDF_PATH}",
        HTML_PATH.as_uri(),
    ]
    res = subprocess.run(cmd, capture_output=True, text=True, check=False)
    if res.returncode != 0 or not PDF_PATH.is_file():
        print("PDF render failed:", res.stderr, file=sys.stderr)
        return 1
    print(f"Wrote {HTML_PATH} ({HTML_PATH.stat().st_size:,} bytes)")
    print(f"Wrote {PDF_PATH} ({PDF_PATH.stat().st_size:,} bytes)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
