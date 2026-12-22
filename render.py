"""
Renderers for MissionAssessment: self-contained HTML, Markdown and SVG charts.

No external assets, scripts or fonts are loaded; the HTML file opens offline. Colour is never the only
carrier of meaning: every status is shown as text with a glyph. Charts plot ONLY metrics emitted by
verification checks (nothing is recomputed here) and carry text alternatives.
"""

from __future__ import annotations

import html
from typing import Dict, Iterable, List, Optional

from expert_system.verification.models import (
    CONSISTENCY_CLASSES, SAR_ASPECTS, SCOPE_NOTICE, SUBSYSTEMS, Status, VerificationResult)
from expert_system.verification.report import (
    NOT_DECLARED, STATUS_ORDER, MissionAssessment, Row, fmt)

esc = html.escape
EM = "\u2014"      # em dash
GE = "\u2265 "     # greater-or-equal
ELL = " \u2026"   # ellipsis

GLYPH = {Status.PASS: "\u2713", Status.WARNING: "!", Status.FAIL: "\u2715", Status.NOT_EVALUATED: "?", Status.NOT_APPLICABLE: "\u2013"}
CSS_CLASS = {Status.PASS: "pass", Status.WARNING: "warn", Status.FAIL: "fail", Status.NOT_EVALUATED: "ne", Status.NOT_APPLICABLE: "na"}
BASIS_LABEL = {
    "sourced_constraint": "sourced constraint", "physics_relation": "physics relation",
    "screening_criterion": "screening criterion (internal)", "user_requirement": "user requirement",
    "rule_derived": "production-rule derived", "consistency_check": "consistency check"}

# ---------------------------------------------------------------------------------------------
# shared CSS (used by the full report and by the in-app chart wrapper)
# ---------------------------------------------------------------------------------------------
_VARS_LIGHT = """
  --bg:#ffffff; --surface:#f6f8fa; --text:#1b2430; --muted:#5b6675; --rule:#d5dbe3; --accent:#1f4e8c;
  --pass:#1a7f4b; --pass-bg:#e5f3ec; --warn:#8a5a00; --warn-bg:#fcf0d2; --fail:#b42318; --fail-bg:#fce8e6;
  --ne:#475467; --ne-bg:#eceff3; --na:#667085; --na-bg:#f6f7f9; --bar-na:#b9c0cb; --bar-ne:#8794a6;
"""
_VARS_DARK = """
  --bg:#11161d; --surface:#1a212b; --text:#e4e8ee; --muted:#9aa5b4; --rule:#2d3745; --accent:#7fb0f0;
  --pass:#5fd19a; --pass-bg:#16301f; --warn:#f0c15a; --warn-bg:#3a2f12; --fail:#ff8d82; --fail-bg:#3d1b18;
  --ne:#b4bfce; --ne-bg:#232c38; --na:#8a95a5; --na-bg:#1a212b; --bar-na:#475467; --bar-ne:#6b7a8f;
"""

CHART_CSS = """
svg.chart{height:auto;display:block}
svg.chart text{font-family:inherit;fill:var(--text);font-size:12px}
svg.chart .muted{fill:var(--muted);font-size:11px}
svg.chart .axis{stroke:var(--rule);stroke-width:1}
svg.chart .zero{stroke:var(--text);stroke-width:1.2}
svg.chart .b-pass{fill:var(--pass)} svg.chart .b-warn{fill:var(--warn)} svg.chart .b-fail{fill:var(--fail)}
svg.chart .b-ne{fill:var(--bar-ne)} svg.chart .b-na{fill:var(--bar-na)}
svg.chart .win{fill:var(--pass-bg);stroke:var(--pass);stroke-width:1.2}
svg.chart .mark{stroke:var(--text);stroke-width:2}
"""

REPORT_CSS = """
:root{%s}
@media (prefers-color-scheme: dark){:root:not([data-theme="light"]){%s}}
:root[data-theme="dark"]{%s}
*{box-sizing:border-box}
html{-webkit-text-size-adjust:100%%}
body{margin:0;background:var(--bg);color:var(--text);font:15px/1.55 system-ui,-apple-system,"Segoe UI",Roboto,Helvetica,Arial,sans-serif}
.wrap{max-width:1100px;margin:0 auto;padding:24px 16px 64px}
h1{font-size:1.7rem;margin:0 0 4px;letter-spacing:-.01em}
h2{font-size:1.25rem;margin:40px 0 12px;padding-bottom:6px;border-bottom:2px solid var(--rule)}
h3{font-size:1.02rem;margin:24px 0 8px}
h4{font-size:.98rem;margin:0 0 6px}
p{margin:6px 0}
a{color:var(--accent)}
code,.mono{font-family:ui-monospace,SFMono-Regular,Menlo,Consolas,monospace;font-size:.86em}
.meta{color:var(--muted);font-size:.88rem}
.sub{color:var(--muted);margin:0 0 14px}
.notice{background:var(--surface);border:1px solid var(--rule);border-left:4px solid var(--accent);padding:10px 14px;border-radius:4px;margin:14px 0;font-size:.9rem}
nav.toc{display:flex;flex-wrap:wrap;gap:6px 14px;margin:10px 0 0;padding:0;font-size:.88rem}
.scroll{overflow-x:auto;-webkit-overflow-scrolling:touch}
table{border-collapse:collapse;width:100%%;font-size:.88rem}
th,td{text-align:left;vertical-align:top;padding:6px 8px;border-bottom:1px solid var(--rule)}
th{font-weight:600;color:var(--muted);font-size:.78rem;text-transform:uppercase;letter-spacing:.03em;white-space:nowrap}
td.id{white-space:nowrap}
table.fixed{table-layout:fixed;min-width:640px}
table.fixed td{overflow-wrap:anywhere}
td.num,th.num{text-align:right;font-variant-numeric:tabular-nums;white-space:nowrap}
tr.undeclared td{color:var(--muted)}
.pill{display:inline-flex;align-items:center;gap:4px;padding:1px 8px;border-radius:999px;font-size:.76rem;font-weight:600;white-space:nowrap;border:1px solid transparent}
.pill.pass{color:var(--pass);background:var(--pass-bg)} .pill.warn{color:var(--warn);background:var(--warn-bg)}
.pill.fail{color:var(--fail);background:var(--fail-bg)} .pill.ne{color:var(--ne);background:var(--ne-bg)}
.pill.na{color:var(--na);background:var(--na-bg);border-color:var(--rule)}
.chip{font-size:.72rem;padding:0 6px;border-radius:3px;border:1px solid var(--rule);color:var(--muted);white-space:nowrap}
.chip.rule{color:var(--warn);border-color:var(--warn)} .chip.bad{color:var(--fail);border-color:var(--fail)}
.chip.calc{color:var(--accent);border-color:var(--accent)}
.tiles{display:grid;grid-template-columns:repeat(auto-fit,minmax(130px,1fr));gap:10px;margin:12px 0}
.tile{background:var(--surface);border:1px solid var(--rule);border-radius:6px;padding:10px 12px}
.tile .n{font-size:1.5rem;font-weight:700;font-variant-numeric:tabular-nums;line-height:1.1}
.tile .l{font-size:.76rem;color:var(--muted);text-transform:uppercase;letter-spacing:.03em}
.tile.fail .n{color:var(--fail)} .tile.warn .n{color:var(--warn)} .tile.pass .n{color:var(--pass)}
.card{border:1px solid var(--rule);border-left-width:4px;border-radius:4px;padding:10px 14px;margin:10px 0;background:var(--bg)}
.card.fail{border-left-color:var(--fail)} .card.warn{border-left-color:var(--warn)} .card.ne{border-left-color:var(--bar-ne)}
.kv{display:grid;grid-template-columns:minmax(150px,220px) 1fr;gap:3px 14px;font-size:.88rem;margin:6px 0}
.kv dt{color:var(--muted)} .kv dd{margin:0}
details.rec{border:1px solid var(--rule);border-radius:4px;margin:8px 0;padding:0 12px}
details.rec>summary{cursor:pointer;padding:8px 0;font-weight:600;list-style:none}
details.rec[open]>summary{border-bottom:1px solid var(--rule);margin-bottom:8px}
ol.steps li{margin:6px 0}
.small{font-size:.82rem}
@media (max-width:640px){.kv{grid-template-columns:1fr}.kv dt{margin-top:6px}}
@media print{:root{%s}body{font-size:11.5px}.wrap{max-width:none;padding:0}h2{break-after:avoid}.card,tr,details{break-inside:avoid}nav.toc{display:none}}
""" % (_VARS_LIGHT, _VARS_DARK, _VARS_DARK, _VARS_LIGHT)


# =============================================================================================
# charts
# =============================================================================================
def status_chart_svg(counts: Dict[str, int]) -> str:
    """Horizontal bars: number of checks per status."""
    rows = [(s, counts.get(s.value, 0)) for s in STATUS_ORDER]
    mx = max([n for _, n in rows] + [1])
    w, lab, bar_w, rh = 560, 130, 330, 26
    h = rh * len(rows) + 8
    parts = [f'<svg class="chart" role="img" width="{w}" viewBox="0 0 {w} {h}" aria-label="Number of verification checks per status: '
             + ", ".join(f"{s.value} {n}" for s, n in rows) + '">']
    for i, (s, n) in enumerate(rows):
        y = 4 + i * rh
        bw = 0 if n == 0 else max(3, bar_w * n / mx)
        parts.append(f'<text x="{lab - 8}" y="{y + 16}" text-anchor="end">{GLYPH[s]} {esc(s.value.title())}</text>'
                     f'<rect class="b-{CSS_CLASS[s]}" x="{lab}" y="{y + 3}" width="{bw:.1f}" height="{rh - 8}" rx="2"/>'
                     f'<text x="{lab + bw + 6:.1f}" y="{y + 16}">{n}</text>')
    parts.append("</svg>")
    return "".join(parts)


_MARGIN_CLIP = (-100.0, 200.0)


def margin_rows(results: Iterable[VerificationResult]) -> List[VerificationResult]:
    out = []
    for r in results:
        m = r.metrics.get("margin_fraction")
        if m is not None and r.status in (Status.PASS, Status.WARNING, Status.FAIL) and m == m and abs(m) != float("inf"):
            out.append(r)
    return out


def margin_chart_svg(results: Iterable[VerificationResult]) -> str:
    """Margin of capability over demand for every resource check that reports one. Empty string if none."""
    rows = margin_rows(results)
    if not rows:
        return ""
    lo, hi = _MARGIN_CLIP
    w, lab, plot_w, rh = 700, 250, 360, 26
    h = rh * len(rows) + 34
    x = lambda pct: lab + (max(lo, min(hi, pct)) - lo) / (hi - lo) * plot_w
    x0 = x(0.0)
    parts = [f'<svg class="chart" role="img" width="{w}" viewBox="0 0 {w} {h}" aria-label="Margin per resource check, percent: '
             + "; ".join(f"{r.verification_id} {fmt(r.metrics['margin_fraction'] * 100)}%" for r in rows) + '">']
    for pct in (-100, 0, 100, 200):
        parts.append(f'<line class="{"zero" if pct == 0 else "axis"}" x1="{x(pct):.1f}" y1="6" x2="{x(pct):.1f}" y2="{h - 26}"/>'
                     f'<text class="muted" x="{x(pct):.1f}" y="{h - 10}" text-anchor="middle">{pct:+d}%</text>')
    for i, r in enumerate(rows):
        y = 8 + i * rh
        pct = r.metrics["margin_fraction"] * 100.0
        xa, xb = sorted((x0, x(pct)))
        clipped = pct > hi or pct < lo
        parts.append(f'<text x="{lab - 8}" y="{y + 15}" text-anchor="end">{esc(r.verification_id)} {esc(_short(r.title, 26))}</text>'
                     f'<rect class="b-{CSS_CLASS[r.status]}" x="{xa:.1f}" y="{y + 3}" width="{max(xb - xa, 2):.1f}" height="{rh - 9}" rx="2"/>'
                     f'<text x="{(xb + 6) if pct >= 0 else (xa - 6):.1f}" y="{y + 15}" text-anchor="{"start" if pct >= 0 else "end"}">'
                     f'{GE if pct > hi else ""}{fmt(pct)}%{" (clipped)" if clipped else ""}</text>')
    parts.append("</svg>")
    return "".join(parts)


def prf_window_svg(metrics: Dict[str, float]) -> str:
    """SAR PRF window: the feasible interval between the azimuth floor and range ceiling, with the declared PRF."""
    need = ("prf_min_hz", "prf_max_hz", "prf_hz")
    if any(k not in metrics for k in need):
        return ""
    lo, hi, prf = (metrics[k] for k in need)
    top = max(hi, prf, lo) * 1.2
    w, pad, plot_w = 700, 30, 640
    x = lambda v: pad + max(0.0, min(top, v)) / top * plot_w
    parts = [f'<svg class="chart" role="img" width="{w}" viewBox="0 0 {w} 96" aria-label="PRF window {fmt(lo)} to {fmt(hi)} Hz; declared PRF {fmt(prf)} Hz">',
             f'<line class="axis" x1="{pad}" y1="62" x2="{pad + plot_w}" y2="62"/>']
    if lo <= hi:
        parts.append(f'<rect class="win" x="{x(lo):.1f}" y="30" width="{x(hi) - x(lo):.1f}" height="32"/>'
                     f'<text class="muted" x="{x(lo):.1f}" y="78" text-anchor="middle">{fmt(lo)} Hz (azimuth floor)</text>'
                     f'<text class="muted" x="{x(hi):.1f}" y="78" text-anchor="middle">{fmt(hi)} Hz (range ceiling)</text>')
    else:
        parts.append(f'<text x="{pad}" y="46">No valid PRF: floor {fmt(lo)} Hz exceeds ceiling {fmt(hi)} Hz</text>')
    inside = lo <= prf <= hi
    parts.append(f'<line class="mark" x1="{x(prf):.1f}" y1="22" x2="{x(prf):.1f}" y2="62"/>'
                 f'<text x="{x(prf):.1f}" y="16" text-anchor="middle">declared {fmt(prf)} Hz ({"inside" if inside else "OUTSIDE"} window)</text>'
                 f'<text class="muted" x="{pad}" y="92">0</text><text class="muted" x="{pad + plot_w}" y="92" text-anchor="end">{fmt(top)} Hz</text></svg>')
    return "".join(parts)


def chart_page(svg: str) -> str:
    """Minimal standalone HTML wrapper (forced light theme) for embedding a chart in a host page/iframe."""
    return (f'<!doctype html><html data-theme="light"><head><meta charset="utf-8"><style>:root{{{_VARS_LIGHT}}}'
            f'body{{margin:0;background:var(--bg);color:var(--text);font:13px system-ui,sans-serif}}{CHART_CSS}</style></head>'
            f'<body>{svg}</body></html>')


def _short(text: str, n: int) -> str:
    return text if len(text) <= n else text[: n - 1] + "\u2026"


# =============================================================================================
# HTML
# =============================================================================================
def pill(status: Status) -> str:
    return f'<span class="pill {CSS_CLASS[status]}">{GLYPH[status]} {esc(status.value)}</span>'


def _prov_chip(row: Row) -> str:
    p = row.provenance
    if p == NOT_DECLARED:
        return '<span class="chip">not declared</span>'
    cls = {"rule-derived": "rule", "default": "rule", "INVALID": "bad", "calculated": "calc"}.get(p, "")
    return f'<span class="chip {cls}">{esc(p)}</span>'


def _row_table(rows: List[Row], hide_undeclared: bool = False) -> str:
    groups: Dict[str, List[Row]] = {}
    for r in rows:
        groups.setdefault(r.group, []).append(r)
    out = []
    for g, rs in groups.items():
        if hide_undeclared and not any(r.is_declared for r in rs):
            continue
        body = []
        for r in rs:
            unit = f" {esc(r.unit)}" if r.unit and r.is_declared else ""
            note = f'<div class="meta small">{esc(r.note)}</div>' if r.note else ""
            body.append(f'<tr class="{"" if r.is_declared else "undeclared"}"><td>{esc(r.label)}</td>'
                        f'<td><span class="mono">{esc(r.value)}</span>{unit}{note}</td><td>{_prov_chip(r)}</td>'
                        f'<td class="mono small">{esc(r.source)}</td></tr>')
        out.append(f'<h3>{esc(g)}</h3><div class="scroll"><table class="fixed"><colgroup><col style="width:34%"><col style="width:24%"><col style="width:14%"><col style="width:28%"></colgroup>'
                   f'<thead><tr><th>Parameter</th><th>Value</th><th>Provenance</th><th>Source</th></tr></thead><tbody>{"".join(body)}</tbody></table></div>')
    return "".join(out)


def _compact_table(results: List[VerificationResult], with_couples: bool = False) -> str:
    if not results:
        return '<p class="meta">No checks in this group.</p>'
    head = "<th>ID</th><th>Check</th><th>Subsystem</th>" + ("<th>Couples</th>" if with_couples else "") + \
           "<th>Status</th><th>Severity</th><th>Actual / observed</th>"
    body = []
    for r in results:
        couples = f'<td class="mono small">{esc(" ".join(r.couples))}</td>' if with_couples else ""
        body.append(f'<tr><td class="mono id"><a href="#rec-{esc(r.verification_id)}">{esc(r.verification_id)}</a></td><td>{esc(r.title)}</td>'
                    f'<td>{esc(r.subsystem_name)}</td>{couples}<td>{pill(r.status)}</td><td>{esc(r.severity.value)}</td>'
                    f'<td>{esc(r.actual_value or EM)}</td></tr>')
    return f'<div class="scroll"><table><thead><tr>{head}</tr></thead><tbody>{"".join(body)}</tbody></table></div>'


def _card(r: VerificationResult) -> str:
    cls = {Status.FAIL: "fail", Status.WARNING: "warn"}.get(r.status, "ne")
    missing = f'<div class="kv"><dt>Missing inputs</dt><dd class="mono">{esc(", ".join(r.missing_inputs))}</dd></div>' if r.missing_inputs else ""
    return (f'<article class="card {cls}"><h4><a class="mono" href="#rec-{esc(r.verification_id)}">{esc(r.verification_id)}</a> '
            f'{esc(r.title)} &nbsp;{pill(r.status)} <span class="meta">severity {esc(r.severity.value)}</span></h4>'
            f'<p>{esc(r.rationale)}</p>'
            f'<dl class="kv"><dt>Expected</dt><dd>{esc(r.expected_condition)}</dd><dt>Actual</dt><dd>{esc(r.actual_value or EM)}</dd>'
            f'<dt>Corrective action</dt><dd>{esc(r.corrective_action)}</dd></dl>{missing}'
            f'<p class="meta small">Basis: {esc(BASIS_LABEL[r.basis.value])} \u00b7 Evidence: {esc(r.evidence_quality)}</p></article>')


def _record(r: VerificationResult) -> str:
    def li(items):
        return "<ul>" + "".join(f"<li>{esc(x)}</li>" for x in items) + "</ul>" if items else "\u2014"
    inputs = ("<table><thead><tr><th>Input</th><th class='num'>Value</th><th>Unit</th><th>Provenance</th><th>Source</th></tr></thead><tbody>"
              + "".join(f"<tr><td class='mono'>{esc(i.name)}</td><td class='num mono'>{esc(fmt(i.value))}</td><td>{esc(i.unit or '')}</td>"
                        f"<td>{esc(i.provenance.value)}</td><td class='small'>{esc(i.source)}</td></tr>" for i in r.input_parameters)
              + "</tbody></table>") if r.input_parameters else "None used"
    metrics = ", ".join(f"{k} = {fmt(v)}" for k, v in r.metrics.items()) or "\u2014"
    return (f'<details class="rec" id="rec-{esc(r.verification_id)}"><summary><span class="mono">{esc(r.verification_id)}</span> '
            f'{esc(r.title)} &nbsp;{pill(r.status)}</summary><dl class="kv">'
            f'<dt>Subsystem</dt><dd>{esc(r.subsystem_name)} ({esc(r.subsystem)})</dd><dt>Category</dt><dd>{esc(r.category)}</dd>'
            f'<dt>Requirement / constraint</dt><dd>{esc(r.requirement)}</dd><dt>Expected condition</dt><dd>{esc(r.expected_condition)}</dd>'
            f'<dt>Actual value</dt><dd>{esc(r.actual_value or EM)}</dd><dt>Result status</dt><dd>{pill(r.status)}</dd>'
            f'<dt>Engineering rationale</dt><dd>{esc(r.rationale)}</dd><dt>Severity</dt><dd>{esc(r.severity.value)}</dd>'
            f'<dt>Recommended corrective action</dt><dd>{esc(r.corrective_action)}</dd>'
            f'<dt>Basis (type of authority)</dt><dd>{esc(BASIS_LABEL[r.basis.value])}</dd>'
            f'<dt>Reference / source</dt><dd>{esc(r.reference or "none (not a published requirement)")}</dd>'
            f'<dt>Evidence quality</dt><dd>{esc(r.evidence_quality)}</dd>'
            f'<dt>Calculated metrics</dt><dd class="mono small">{esc(metrics)}</dd>'
            f'<dt>Applicable assumptions &amp; criteria</dt><dd>{li(r.assumptions)}</dd>'
            f'<dt>Limitations</dt><dd>{li(r.limitations)}</dd>'
            f'<dt>Related production rules</dt><dd class="mono small">{esc(", ".join(r.related_rules) or EM)}</dd>'
            f'<dt>Coupled subsystems</dt><dd class="mono small">{esc(" ".join(r.couples) or EM)}</dd></dl>'
            f'<p class="small"><b>Input parameters</b></p><div class="scroll">{inputs}</div></details>')


def to_html(a: MissionAssessment, theme: str = "auto") -> str:
    """Complete self-contained HTML report. theme: 'auto' (follows the OS), 'light' or 'dark'."""
    rep = a.report
    groups = a.verification_groups()
    c = rep.counts
    s = a.summary
    h: List[str] = []
    A = h.append

    A(f'<!doctype html><html lang="en" data-theme="{esc(theme)}"><head><meta charset="utf-8">'
      f'<meta name="viewport" content="width=device-width,initial-scale=1"><title>{esc(a.title)}</title>'
      f'<style>{REPORT_CSS}{CHART_CSS}</style></head><body><div class="wrap">')
    A(f'<header><h1>{esc(a.title)}</h1><p class="sub">OrbitForge engineering verification \u00b7 generated {esc(a.generated_at)} \u00b7 '
      f'verification catalog v{esc(a.catalog_version)} \u00b7 {s["total_checks"]} checks</p>'
      f'<div class="notice"><b>Scope.</b> {esc(SCOPE_NOTICE)}</div>'
      '<nav class="toc"><a href="#s1">1 Overview</a><a href="#s2">2 Configuration</a><a href="#s3">3 Verification</a>'
      '<a href="#s4">4 System-level consistency</a><a href="#s5">5 Constraints</a><a href="#s6">6 SAR analysis</a>'
      '<a href="#s7">7 Risks &amp; recommendations</a><a href="#s8">8 Summary</a><a href="#appA">Input register</a>'
      '<a href="#appB">Verification records</a></nav></header>')

    # 1 -------------------------------------------------------------------------------------
    A('<section id="s1"><h2>1 Mission Overview</h2>')
    A(f'<dl class="kv"><dt>Mission objective</dt><dd>{esc(a.objective) if a.objective else "<span class=meta>not declared (OrbitForge has no separate objective input; see mission type)</span>"}</dd></dl>')
    A(_row_table(a.overview))
    A('</section>')

    # 2 -------------------------------------------------------------------------------------
    A('<section id="s2"><h2>2 Mission Configuration</h2>'
      '<p class="meta">Values marked <span class="chip rule">rule-derived</span> are recommendations or estimates concluded by the production '
      'rules, not user declarations. Parameters never declared are shown as such; OrbitForge does not fill them in.</p>')
    A(_row_table(a.configuration))
    if a.engine_conclusions:
        A('<h3>Production-rule conclusions</h3>' + _row_table(a.engine_conclusions))
    A('</section>')

    # 3 -------------------------------------------------------------------------------------
    A('<section id="s3"><h2>3 Engineering Verification</h2>')
    A('<div class="tiles">' + "".join(
        f'<div class="tile {CSS_CLASS[st] if st in (Status.FAIL, Status.WARNING, Status.PASS) else ""}"><div class="n">{c[st.value]}</div>'
        f'<div class="l">{esc(st.value)}</div></div>' for st in STATUS_ORDER)
      + f'<div class="tile"><div class="n">{s["coverage_percent"]}%</div><div class="l">of applicable checks evaluated</div></div></div>')
    A(f'<div class="scroll">{status_chart_svg(c)}</div>')
    if rep.input_issues:
        A('<div class="card fail"><h4>Invalid inputs excluded from verification</h4><ul>' + "".join(
            f'<li><code>{esc(i.name)}</code> = <code>{esc(repr(i.value))}</code> \u2014 {esc(i.reason)}</li>' for i in rep.input_issues) + '</ul></div>')
    for st, title in ((Status.FAIL, "Failed checks"), (Status.WARNING, "Warnings")):
        A(f'<h3>{title} ({len(groups[st])})</h3>')
        A("".join(_card(r) for r in groups[st]) or '<p class="meta">None.</p>')
    A(f'<h3>Missing requirements ({len(rep.missing_requirements)})</h3>')
    if rep.missing_requirements:
        A('<p class="meta">Parameters that blocked or limited one or more checks. OrbitForge does not substitute a value for a missing requirement.</p>'
          '<div class="scroll"><table><thead><tr><th>Parameter</th><th>Unit</th><th>Why it matters</th><th class="num">Checks</th><th>Needed by</th></tr></thead><tbody>'
          + "".join(f'<tr><td class="mono">{esc(m.parameter)}</td><td>{esc(m.unit or "")}</td><td>{esc(m.why_it_matters)}</td>'
                    f'<td class="num">{len(m.needed_by)}</td><td class="mono small">{esc(", ".join(m.needed_by))}</td></tr>'
                    for m in rep.missing_requirements) + '</tbody></table></div>')
    else:
        A('<p class="meta">None.</p>')
    A(f'<h3>Not evaluated checks ({len(groups[Status.NOT_EVALUATED])})</h3>')
    A("".join(_card(r) for r in groups[Status.NOT_EVALUATED]) or '<p class="meta">None.</p>')
    A(f'<h3>Passed checks ({len(groups[Status.PASS])})</h3>'
      '<p class="meta">A PASS means the check, as defined, found no violation in the declared inputs. It is not a statement that the design is feasible; see each record\'s limitations.</p>')
    A(_compact_table(groups[Status.PASS]))
    A(f'<h3>Not applicable ({len(groups[Status.NOT_APPLICABLE])})</h3>')
    A(_compact_table(groups[Status.NOT_APPLICABLE]))
    A('</section>')

    # 4 -------------------------------------------------------------------------------------
    A('<section id="s4"><h2>4 System-Level Consistency</h2>'
      '<p class="meta">Checks that tie two or more subsystems together. Each is a catalog check with its own record in Appendix B.</p>')
    A('<h3>Subsystem breakdown</h3><div class="scroll"><table><thead><tr><th>Subsystem</th><th>Worst owned</th><th>Worst system-level</th>'
      + "".join(f'<th class="num">{esc(st.value.title())}</th>' for st in STATUS_ORDER) + '</tr></thead><tbody>'
      + "".join(f'<tr><td>{esc(x.name)} <span class="mono small">{x.code}</span></td>'
                f'<td>{pill(x.worst) if x.worst else EM}</td><td>{pill(x.involved_worst) if x.involved_worst else EM}</td>'
                + "".join(f'<td class="num">{x.counts[st.value]}</td>' for st in STATUS_ORDER) + '</tr>' for x in a.subsystems)
      + '</tbody></table></div>')
    for key, results in a.consistency.items():
        A(f'<h3>{esc(CONSISTENCY_CLASSES[key])} ({len(results)})</h3>' + _compact_table(results, with_couples=True))
    chart = margin_chart_svg(a.results)
    if chart:
        A('<h3>Resource margins</h3><div class="scroll">' + chart + '</div>'
          '<p class="meta small">Margin = (capability \u2212 demand) / demand, except mass: (limit \u2212 mass) / limit. Bars clip at +200%. '
          'Margins compare declared values with the declared or computed demand; they do not include flight-model uncertainty.</p>')
    A('</section>')

    # 5 -------------------------------------------------------------------------------------
    A('<section id="s5"><h2>5 Engineering Constraints</h2>')
    for grp, results in a.constraints.items():
        if results:
            A(f'<h3>{esc(grp)}</h3>' + _compact_table(results))
    A('</section>')

    # 6 -------------------------------------------------------------------------------------
    A('<section id="s6"><h2>6 SAR-Specific Analysis</h2>')
    A(f'<p>{esc(a.sar_note)}</p>')
    if a.sar_applicable:
        A('<h3>Key figures</h3><div class="scroll"><table><thead><tr><th>Quantity</th><th class="num">Value</th><th>Unit</th>'
          '<th>From check</th><th>Check status</th></tr></thead><tbody>' + "".join(
              f'<tr class="{"" if k.value is not None else "undeclared"}"><td>{esc(k.label)}</td><td class="num mono">{esc(k.value) if k.value is not None else "not computed"}</td>'
              f'<td>{esc(k.unit)}</td><td class="mono small"><a href="#rec-{esc(k.verification_id)}">{esc(k.verification_id)}</a></td>'
              f'<td>{pill(Status(k.status))}</td></tr>' for k in a.sar_figures) + '</tbody></table></div>')
        r4 = a.report.get("VER-SAR-004")
        if r4 is not None:
            svg = prf_window_svg(r4.metrics)
            if svg:
                A('<h3>PRF window</h3><div class="scroll">' + svg + '</div><p class="meta small">First-order flat-swath model; ambiguity-to-signal ratios are not evaluated.</p>')
        for key, results in a.sar_aspects.items():
            A(f'<h3>{esc(SAR_ASPECTS[key])} ({len(results)})</h3>' + _compact_table(results))
    A('</section>')

    # 7 -------------------------------------------------------------------------------------
    A('<section id="s7"><h2>7 Risks and Recommendations</h2>')
    A(f'<h3>Critical risks ({len(a.critical_risks)})</h3><p class="meta">Failed checks, most severe first.</p>')
    A("".join(_card(r) for r in a.critical_risks) or '<p class="meta">No check failed within the evaluated scope. This does not mean no risk exists.</p>')
    A(f'<h3>High-priority warnings ({len(a.priority_warnings)})</h3>')
    A("".join(_card(r) for r in a.priority_warnings) or '<p class="meta">None.</p>')
    A(f'<h3>Engineering uncertainties ({len(a.uncertainties)})</h3>'
      '<p class="meta">What the results rest on beyond user declarations: rule-base estimates, stated assumptions and applied screening criteria.</p>')
    if a.uncertainties:
        A('<div class="scroll"><table><thead><tr><th>Kind</th><th>Statement</th><th>Checks</th></tr></thead><tbody>' + "".join(
            f'<tr><td>{esc(u.kind)}</td><td>{esc(u.text)}</td><td class="mono small">{esc(", ".join(u.verification_ids))}</td></tr>'
            for u in a.uncertainties) + '</tbody></table></div>')
    A(f'<h3>Missing information ({len(rep.missing_requirements)})</h3>')
    A('<p>' + (", ".join(f'<code>{esc(m.parameter)}</code>' for m in rep.missing_requirements[:25]) +
               (f" and {len(rep.missing_requirements) - 25} more" if len(rep.missing_requirements) > 25 else "") +
               ". See the register in section 3." if rep.missing_requirements else "None.") + '</p>')
    A('<h3>Recommended next engineering steps</h3><ol class="steps">' + "".join(
        f'<li><b>{esc(n.driver)}</b> \u2014 {esc(n.text)} <span class="mono small">[{esc(", ".join(n.verification_ids[:8]))}'
        f'{ELL if len(n.verification_ids) > 8 else ""}]</span></li>' for n in a.next_steps) + '</ol>' if a.next_steps else '')
    A('</section>')

    # 8 -------------------------------------------------------------------------------------
    A('<section id="s8"><h2>8 Verification Summary</h2>')
    A(f'<div class="notice"><b>{esc(s["overall_assessment"])}</b><br>{esc(s["statement"])}</div>')
    A('<dl class="kv">'
      f'<dt>Checks in catalog</dt><dd>{s["total_checks"]}</dd><dt>Applicable to this configuration</dt><dd>{s["applicable_checks"]}</dd>'
      f'<dt>Evaluated (PASS/WARNING/FAIL)</dt><dd>{s["evaluated_checks"]} ({s["coverage_percent"]}% of applicable)</dd>'
      f'<dt>Evaluated results relying on rule-derived or default inputs</dt><dd>{s["evaluated_relying_on_non_user_inputs"]}</dd>'
      f'<dt>Invalid inputs</dt><dd>{s["invalid_inputs"]}</dd><dt>Missing requirements</dt><dd>{s["missing_requirements"]}</dd>'
      '<dt>Evaluated checks by type of authority</dt><dd>' + "; ".join(f'{esc(BASIS_LABEL[k])}: {v}' for k, v in s["evaluated_by_basis"].items() if v) + '</dd></dl>')
    A('<h3>What was not modelled</h3><p class="meta">Engineering aspects outside the verification scope, by subsystem. '
      'A result in this report says nothing about them.</p><ul>')
    for code, items in a.not_modelled.items():
        for it in items:
            A(f'<li><b>{esc(SUBSYSTEMS[code])}:</b> {esc(it)}</li>')
    A('</ul></section>')

    # appendices ----------------------------------------------------------------------------
    A('<section id="appA"><h2>Appendix A \u2014 Input register</h2><p class="meta">Every schema-known parameter present in working memory, with provenance.</p>'
      '<div class="scroll"><table><thead><tr><th>Parameter</th><th class="num">Value</th><th>Unit</th><th>Provenance</th><th>Source</th></tr></thead><tbody>'
      + "".join(f'<tr><td class="mono">{esc(i.name)}</td><td class="num mono">{esc(fmt(i.value))}</td><td>{esc(i.unit or "")}</td>'
                f'<td>{esc(i.provenance.value)}</td><td class="small">{esc(i.source)}</td></tr>' for i in rep.inputs_snapshot)
      + '</tbody></table></div></section>')
    A('<section id="appB"><h2>Appendix B \u2014 Verification records</h2><p class="meta">One traceable record per check: requirement, inputs and their '
      'provenance, expected and actual values, rationale, severity, corrective action, assumptions, reference and limitations.</p>'
      + "".join(_record(r) for r in rep.results) + '</section>')
    A('<script>window.addEventListener("beforeprint",function(){document.querySelectorAll("details").forEach(function(d){d.open=true})})</script>')
    A('</div></body></html>')
    return "".join(h)


# =============================================================================================
# Markdown
# =============================================================================================
def _md(x) -> str:
    return str(x).replace("|", "\\|").replace("\n", " ")


def _md_rows(rows: List[Row]) -> List[str]:
    out, last = [], None
    for r in rows:
        if r.group != last:
            out += ["", f"**{r.group}**", "", "| Parameter | Value | Provenance | Source |", "|---|---|---|---|"]
            last = r.group
        unit = f" {r.unit}" if r.unit and r.is_declared else ""
        out.append(f"| {_md(r.label)} | {_md(r.value)}{_md(unit)} | {_md(r.provenance)} | `{_md(r.source)}` |")
    return out


def _md_results(results: List[VerificationResult], couples: bool = False) -> List[str]:
    if not results:
        return ["_None._"]
    out = ["| ID | Check | " + ("Couples | " if couples else "") + "Status | Severity | Actual |",
           "|---|---|" + ("---|" if couples else "") + "---|---|---|"]
    for r in results:
        out.append(f"| {r.verification_id} | {_md(r.title)} | " + (f"{' '.join(r.couples)} | " if couples else "")
                   + f"{r.status.value} | {r.severity.value} | {_md(r.actual_value or '-')} |")
    return out


def to_markdown(a: MissionAssessment) -> str:
    rep, s, g, L = a.report, a.summary, a.verification_groups(), []
    A = L.append
    A(f"# {a.title}")
    A(f"\n_OrbitForge engineering verification \u00b7 generated {a.generated_at} \u00b7 catalog v{a.catalog_version} \u00b7 {s['total_checks']} checks_\n")
    A(f"> **Scope.** {SCOPE_NOTICE}\n")
    A("## 1. Mission Overview\n")
    A(f"**Mission objective:** {a.objective or '_not declared_'}")
    L += _md_rows(a.overview)
    A("\n## 2. Mission Configuration\n\n_Values marked `rule-derived` are production-rule recommendations or estimates, not user declarations. Parameters never declared are not filled in._")
    L += _md_rows(a.configuration)
    if a.engine_conclusions:
        A("")
        L += _md_rows(a.engine_conclusions)
    A("\n## 3. Engineering Verification\n")
    A("| " + " | ".join(st.value for st in STATUS_ORDER) + " | Coverage |")
    A("|" + "---|" * (len(STATUS_ORDER) + 1))
    A("| " + " | ".join(str(rep.counts[st.value]) for st in STATUS_ORDER) + f" | {s['coverage_percent']}% of applicable |")
    if rep.input_issues:
        A("\n**Invalid inputs (excluded):**\n")
        for i in rep.input_issues:
            A(f"- `{i.name}` = `{i.value!r}`: {i.reason}")
    for st, title in ((Status.FAIL, "Failed checks"), (Status.WARNING, "Warnings"), (Status.NOT_EVALUATED, "Not evaluated"),
                      (Status.PASS, "Passed checks"), (Status.NOT_APPLICABLE, "Not applicable")):
        A(f"\n### {title} ({len(g[st])})\n")
        if st in (Status.FAIL, Status.WARNING, Status.NOT_EVALUATED):
            for r in g[st]:
                A(f"- **{r.verification_id} {r.title}** ({r.severity.value}) \u2014 {r.rationale}")
                A(f"  - Expected: {r.expected_condition}")
                A(f"  - Actual: {r.actual_value or '-'}")
                A(f"  - Corrective action: {r.corrective_action}")
            if not g[st]:
                A("_None._")
        else:
            L += _md_results(g[st])
    A(f"\n### Missing requirements ({len(rep.missing_requirements)})\n")
    if rep.missing_requirements:
        A("| Parameter | Unit | Why it matters | Needed by |\n|---|---|---|---|")
        for m in rep.missing_requirements:
            A(f"| `{m.parameter}` | {m.unit or ''} | {_md(m.why_it_matters)} | {', '.join(m.needed_by)} |")
    else:
        A("_None._")
    A("\n## 4. System-Level Consistency\n\n| Subsystem | Worst owned | Worst system-level |\n|---|---|---|")
    for x in a.subsystems:
        A(f"| {x.name} ({x.code}) | {x.worst.value if x.worst else '-'} | {x.involved_worst.value if x.involved_worst else '-'} |")
    for key, results in a.consistency.items():
        A(f"\n### {CONSISTENCY_CLASSES[key]} ({len(results)})\n")
        L += _md_results(results, couples=True)
    A("\n## 5. Engineering Constraints")
    for grp, results in a.constraints.items():
        if results:
            A(f"\n### {grp}\n")
            L += _md_results(results)
    A("\n## 6. SAR-Specific Analysis\n")
    A(a.sar_note)
    if a.sar_applicable:
        A("\n| Quantity | Value | Unit | From check | Status |\n|---|---|---|---|---|")
        for k in a.sar_figures:
            A(f"| {_md(k.label)} | {k.value if k.value is not None else 'not computed'} | {k.unit} | {k.verification_id} | {k.status} |")
        for key, results in a.sar_aspects.items():
            A(f"\n### {SAR_ASPECTS[key]} ({len(results)})\n")
            L += _md_results(results)
    A("\n## 7. Risks and Recommendations")
    A(f"\n### Critical risks ({len(a.critical_risks)})\n")
    for r in a.critical_risks:
        A(f"- **{r.verification_id} {r.title}** ({r.severity.value}) \u2014 {r.rationale}")
    if not a.critical_risks:
        A("_No check failed within the evaluated scope. This does not mean no risk exists._")
    A(f"\n### High-priority warnings ({len(a.priority_warnings)})\n")
    for r in a.priority_warnings:
        A(f"- **{r.verification_id} {r.title}** \u2014 {r.rationale}")
    A(f"\n### Engineering uncertainties ({len(a.uncertainties)})\n")
    for u in a.uncertainties:
        A(f"- _{u.kind}_: {u.text} [{', '.join(u.verification_ids)}]")
    A("\n### Recommended next engineering steps\n")
    for n in a.next_steps:
        A(f"{n.priority}. **{n.driver}** \u2014 {n.text} [{', '.join(n.verification_ids[:8])}{' ...' if len(n.verification_ids) > 8 else ''}]")
    A("\n## 8. Verification Summary\n")
    A(f"**{s['overall_assessment']}**\n\n{s['statement']}\n")
    A(f"- Applicable checks: {s['applicable_checks']} of {s['total_checks']}; evaluated: {s['evaluated_checks']} ({s['coverage_percent']}%)")
    A(f"- Evaluated results relying on rule-derived or default inputs: {s['evaluated_relying_on_non_user_inputs']}")
    A(f"- Invalid inputs: {s['invalid_inputs']}; missing requirements: {s['missing_requirements']}")
    A("- Evaluated checks by authority: " + "; ".join(f"{BASIS_LABEL[k]}: {v}" for k, v in s["evaluated_by_basis"].items() if v))
    A("\n### What was not modelled\n")
    for code, items in a.not_modelled.items():
        for it in items:
            A(f"- **{SUBSYSTEMS[code]}:** {it}")
    A("\n## Appendix \u2014 Verification records\n")
    for r in rep.results:
        A(f"### {r.verification_id} {r.title} \u2014 {r.status.value}\n")
        A(f"- Subsystem / category: {r.subsystem_name} / {r.category}")
        A(f"- Requirement: {r.requirement}\n- Expected: {r.expected_condition}\n- Actual: {r.actual_value or '-'}")
        A(f"- Rationale: {r.rationale}\n- Severity: {r.severity.value}\n- Corrective action: {r.corrective_action}")
        A(f"- Basis: {BASIS_LABEL[r.basis.value]}\n- Reference: {r.reference or 'none (not a published requirement)'}\n- Evidence: {r.evidence_quality}")
        A("- Inputs: " + ("; ".join(f"{i.name}={fmt(i.value)}{(' ' + i.unit) if i.unit else ''} [{i.provenance.value}]" for i in r.input_parameters) or "none"))
        for x in r.assumptions:
            A(f"- Assumption/criterion: {x}")
        for x in r.limitations:
            A(f"- Limitation: {x}")
        A("")
    return "\n".join(L) + "\n"
