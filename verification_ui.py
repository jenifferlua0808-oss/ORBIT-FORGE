"""
Streamlit view: Engineering Verification & SAR Mission Analysis.

``render(st, kb, working_facts)`` takes the streamlit module as an argument so the view can be exercised with a
stub in tests (Streamlit itself is not needed to import this module). All engineering results come from
expert_system.verification; this file only lays them out.

Display rules (engineering integrity):
  * every status is shown as text, never colour alone;
  * undeclared parameters are shown as "not declared" - the form never pre-fills or invents a value;
  * rule-derived estimates and assumptions are labelled as such;
  * the scope notice is always visible, and nothing is described as certified, approved, feasible or flight-ready.
"""

from __future__ import annotations

import json
from typing import Any, Dict, List, Optional

from expert_system.verification import VerificationEngine, run_verification
from expert_system.verification.models import CONSISTENCY_CLASSES, SAR_ASPECTS, SCOPE_NOTICE, Status
from expert_system.verification.render import (
    chart_page, margin_chart_svg, prf_window_svg, status_chart_svg, to_html, to_markdown)
from expert_system.verification.report import STATUS_ORDER, MissionAssessment, build_assessment
from expert_system.verification import ui_model as um
from expert_system.verification.schema import INPUT_SCHEMA
from expert_system.verification_scenarios import VERIFICATION_SCENARIOS

VIEW_NAME = "Engineering Verification (SAR)"
STATUS_GLYPH = {"PASS": "✓", "WARNING": "!", "FAIL": "✕", "NOT EVALUATED": "?", "NOT APPLICABLE": "–"}


def _tag(status: Status) -> str:
    return f"{STATUS_GLYPH[status.value]} {status.value}"


def _rows(results) -> List[Dict[str, Any]]:
    return um.results_table(results)


# ---------------------------------------------------------------------------------------------
# input selection
# ---------------------------------------------------------------------------------------------
def _form_facts(st, prefill: Dict[str, Any], tag: str) -> Optional[Dict[str, Any]]:
    """Manual entry form. Returns the facts on submit (or the last submitted ones); blank fields stay undeclared."""
    st.caption("Leave a field blank (or 'not declared') if the value is not known. OrbitForge will report it as a "
               "missing requirement and will not substitute a value. Units are shown in brackets.")
    with st.form(f"verification_input_form_{tag}"):
        raw: Dict[str, Any] = {}
        for gi, (group, names) in enumerate(um.FORM_GROUPS.items()):
            with st.expander(group, expanded=(gi == 0)):
                cols = st.columns(2)
                for ni, name in enumerate(names):
                    spec = INPUT_SCHEMA[name]
                    key = f"ver_in_{tag}_{name}"   # tag in the key: Streamlit ignores value= once a key exists
                    default = um.to_widget_value(spec, prefill.get(name))
                    col = cols[ni % 2]
                    kind = um.widget_kind(spec)
                    if kind in ("number", "text"):
                        raw[name] = col.text_input(um.label_for(spec), value=default, key=key, help=spec.why)
                    else:
                        options = [um.NOT_DECLARED_LABEL] + (["yes", "no"] if kind == "bool" else list(um.choices_for(spec)))
                        idx = options.index(default) if default in options else 0
                        raw[name] = col.selectbox(um.label_for(spec), options, index=idx, key=key, help=spec.why)
        submitted = st.form_submit_button("Run engineering verification")
    if submitted:
        st.session_state["ver_form_facts"] = um.parse_form(raw)
        st.session_state["ver_form_tag"] = tag
    # results of a submission belong to the form variant that produced them
    return st.session_state.get("ver_form_facts") if st.session_state.get("ver_form_tag") == tag else None


def _choose_inputs(st, working_facts: Dict[str, Any]):
    """Returns (label, facts, note) or (label, None, note) when nothing is selected yet."""
    source = st.radio("Input source", list(um.SOURCES), key="ver_source",
                      help="Verification only READS the inputs; it never changes the expert system's working memory.")
    if source == um.SOURCE_SCENARIO:
        name = st.selectbox("Demonstration scenario", list(VERIFICATION_SCENARIOS), key="ver_scenario")
        sc = VERIFICATION_SCENARIOS[name]
        st.markdown(sc["description"])
        if sc.get("illustrative"):
            st.warning("ILLUSTRATIVE INPUTS. The values describe no real spacecraft or SAR instrument. A result here "
                       "demonstrates the verification framework, not the feasibility of any mission.")
        return name, dict(sc["facts"]), "scenario"
    if source == um.SOURCE_WORKING_MEMORY:
        if not working_facts:
            st.info("Working memory is empty. Describe a mission in Mission Advisor, load a scenario from the sidebar, "
                    "or use another input source.")
            return "Working memory", None, "working memory"
        return "Working memory", dict(working_facts), "working memory"
    prefill_name = st.selectbox("Start from", ["(blank form)"] + list(VERIFICATION_SCENARIOS), key="ver_prefill",
                                help="Pre-fills the form with a scenario's declared values so you can modify them.")
    prefill = {} if prefill_name == "(blank form)" else VERIFICATION_SCENARIOS[prefill_name]["facts"]
    tag = "".join(ch for ch in prefill_name if ch.isalnum())[:12] or "blank"
    facts = _form_facts(st, prefill, tag)
    return "Manual entry", facts, "manual entry"


# ---------------------------------------------------------------------------------------------
# result tabs
# ---------------------------------------------------------------------------------------------
def _dashboard(st, a: MissionAssessment) -> None:
    rep, s = a.report, a.summary
    st.subheader(s["overall_assessment"])
    st.caption(s["statement"])
    ne = rep.counts["NOT EVALUATED"]
    if ne:
        st.warning(f"**Incomplete assessment:** {ne} of {s['applicable_checks']} applicable checks could not be evaluated "
                   "because required inputs are missing or the model cannot decide. Absence of a finding for those checks "
                   "is not a pass.")
    cols = st.columns(6)
    for col, status in zip(cols, STATUS_ORDER):
        col.metric(_tag(status), rep.counts[status.value])
    cols[5].metric("Applicable checks evaluated", f"{s['coverage_percent']}%")
    c1, c2 = st.columns([1, 1])
    with c1:
        st.markdown("**Checks by status**")
        st.components.v1.html(chart_page(status_chart_svg(rep.counts)), height=170)
    with c2:
        chart = margin_chart_svg(a.results)
        st.markdown("**Resource margins (declared capability vs demand)**")
        if chart:
            st.components.v1.html(chart_page(chart), height=300, scrolling=True)
        else:
            st.caption("No margin could be computed: the required inputs are not declared.")

    if rep.input_issues:
        st.error("**Invalid inputs were excluded from every dependent check:**\n\n" + "\n".join(
            f"- `{i.name}` = `{i.value!r}`: {i.reason}" for i in rep.input_issues))
    if a.critical_risks:
        st.markdown(f"### Failed checks ({len(a.critical_risks)}), most severe first")
        for r in a.critical_risks:
            st.error(f"**{r.verification_id} · {r.title}** [{r.severity.value}]\n\n{r.rationale}\n\n"
                     f"*Corrective action:* {r.corrective_action}")
    else:
        st.success("No check failed within the evaluated scope. This does not mean that no risk exists.")
    if rep.missing_requirements:
        st.warning(f"{len(rep.missing_requirements)} missing requirement(s) blocked or limited one or more checks. "
                   "See 'Inputs & scope'.")
    st.markdown("### Subsystem breakdown")
    st.dataframe([{"Subsystem": f"{x.code} - {x.name}",
                   "Worst owned check": x.worst.value if x.worst else "-",
                   "Worst system-level check": x.involved_worst.value if x.involved_worst else "-",
                   **{k.title(): v for k, v in x.counts.items()}} for x in a.subsystems], use_container_width=True)


def _records(st, a: MissionAssessment) -> None:
    c1, c2, c3 = st.columns(3)
    statuses = c1.multiselect("Status", um.status_options(), default=[], key="ver_f_status",
                              help="No selection shows every status.")
    subs = c2.multiselect("Subsystem", [code for code, _ in um.subsystem_options()], default=[], key="ver_f_sub",
                          format_func=lambda code: f"{code} - {dict(um.subsystem_options())[code]}")
    sevs = c3.multiselect("Severity if violated", um.severity_options(), default=[], key="ver_f_sev")
    text = st.text_input("Search id / title / requirement / rationale", key="ver_f_text")
    shown = um.filter_results(a.results, statuses, subs, sevs, text)
    st.markdown(f"**{len(shown)} of {len(a.results)} verification records**")
    st.dataframe(_rows(shown), use_container_width=True)
    for r in shown:
        with st.expander(f"{_tag(r.status)} · {r.verification_id} · {r.title}"):
            st.markdown(um.record_markdown(r))


def _consistency(st, a: MissionAssessment) -> None:
    st.caption("Checks that tie two or more subsystems together. Each is a full record under 'Verification records'.")
    for key, results in a.consistency.items():
        st.markdown(f"### {CONSISTENCY_CLASSES[key]} ({len(results)})")
        st.dataframe([{**row, "Couples": ", ".join(r.couples)} for row, r in zip(_rows(results), results)],
                     use_container_width=True)


def _sar(st, a: MissionAssessment) -> None:
    st.write(a.sar_note)
    if not a.sar_applicable:
        return
    st.markdown("### Key figures")
    st.caption("Each value is a metric emitted by the named verification check. 'not computed' means the check could "
               "not run because a required input is not declared.")
    st.dataframe([{"Quantity": k.label, "Value": k.value if k.value is not None else "not computed", "Unit": k.unit,
                   "From check": k.verification_id, "Check status": k.status} for k in a.sar_figures],
                 use_container_width=True)
    r4 = a.report.get("VER-SAR-004")
    svg = prf_window_svg(r4.metrics) if r4 is not None else ""
    if svg:
        st.markdown("### PRF window")
        st.components.v1.html(chart_page(svg), height=130, scrolling=True)
        st.caption("First-order flat-swath model. Ambiguity-to-signal ratios are not evaluated.")
    for key, results in a.sar_aspects.items():
        st.markdown(f"### {SAR_ASPECTS[key]} ({len(results)})")
        st.dataframe(_rows(results), use_container_width=True)


def _constraints(st, a: MissionAssessment) -> None:
    for group, results in a.constraints.items():
        if results:
            st.markdown(f"### {group} ({len(results)})")
            st.dataframe(_rows(results), use_container_width=True)


def _risks(st, a: MissionAssessment) -> None:
    st.markdown(f"### Critical risks ({len(a.critical_risks)})")
    for r in a.critical_risks:
        st.error(f"**{r.verification_id} · {r.title}**: {r.rationale}")
    if not a.critical_risks:
        st.caption("No failed check within the evaluated scope.")
    st.markdown(f"### High-priority warnings ({len(a.priority_warnings)})")
    for r in a.priority_warnings:
        st.warning(f"**{r.verification_id} · {r.title}**: {r.rationale}")
    st.markdown(f"### Engineering uncertainties ({len(a.uncertainties)})")
    st.caption("What results rest on beyond user declarations: rule-base estimates, stated assumptions and screening criteria.")
    st.dataframe([{"Kind": u.kind, "Statement": u.text, "Checks": ", ".join(u.verification_ids)} for u in a.uncertainties],
                 use_container_width=True)
    st.markdown("### Recommended next engineering steps")
    for n in a.next_steps:
        st.markdown(f"{n.priority}. **{n.driver}** — {n.text}  \n`{', '.join(n.verification_ids[:8])}`")
    if not a.next_steps:
        st.caption("None generated.")


def _inputs_and_scope(st, a: MissionAssessment) -> None:
    rep = a.report
    st.markdown(f"### Missing requirements ({len(rep.missing_requirements)})")
    st.caption("Parameters that blocked or limited checks. OrbitForge does not substitute a value for a missing requirement.")
    st.dataframe([{"Parameter": m.parameter, "Unit": m.unit or "", "Why it matters": m.why_it_matters,
                   "Checks": len(m.needed_by), "Needed by": ", ".join(m.needed_by)} for m in rep.missing_requirements],
                 use_container_width=True)
    st.markdown("### Input register with provenance")
    st.dataframe([{"Parameter": i.name, "Value": str(i.value), "Unit": i.unit or "", "Provenance": i.provenance.value,
                   "Source": i.source} for i in rep.inputs_snapshot], use_container_width=True)
    st.markdown("### What was not modelled")
    for code, items in a.not_modelled.items():
        for item in items:
            st.markdown(f"- **{code}**: {item}")


def _report(st, a: MissionAssessment, label: str) -> None:
    st.info(SCOPE_NOTICE)
    safe = "".join(ch if ch.isalnum() else "_" for ch in label)[:40].strip("_") or "mission"
    c1, c2, c3 = st.columns(3)
    c1.download_button("Download HTML report", to_html(a, theme="light"), file_name=f"orbitforge_{safe}.html",
                       mime="text/html", key="ver_dl_html")
    c2.download_button("Download Markdown report", to_markdown(a), file_name=f"orbitforge_{safe}.md",
                       mime="text/markdown", key="ver_dl_md")
    c3.download_button("Download JSON records", json.dumps(a.to_dict(), indent=2, default=str),
                       file_name=f"orbitforge_{safe}.json", mime="application/json", key="ver_dl_json")
    with st.expander("Preview full report", expanded=False):
        st.components.v1.html(to_html(a, theme="light"), height=900, scrolling=True)


def render_advisor_summary(st, kb, wm) -> None:
    """
    Compact, READ-ONLY verification summary for the Mission Advisor tabs. ``wm`` is the working memory the
    inference engine has just produced; verification reads it and never asserts a fact. The full detail
    (records, consistency, SAR analysis, report downloads) lives in the Engineering Verification view.
    """
    assessment = build_assessment(wm, VerificationEngine(kb).verify(wm))
    rep, s = assessment.report, assessment.summary
    st.markdown("#### Engineering Verification (preliminary)")
    st.subheader(s["overall_assessment"])
    st.caption(s["statement"])
    cols = st.columns(5)
    for col, status in zip(cols, STATUS_ORDER):
        col.metric(_tag(status), rep.counts[status.value])
    ne = rep.counts["NOT EVALUATED"]
    if ne:
        st.warning(f"{ne} of {s['applicable_checks']} applicable checks could not be evaluated because required inputs "
                   "are not declared. OrbitForge does not assume values for them; absence of a finding is not a pass.")
    if assessment.critical_risks:
        st.markdown(f"**Failed checks ({len(assessment.critical_risks)}), most severe first**")
        for r in assessment.critical_risks[:5]:
            st.error(f"**{r.verification_id} · {r.title}** [{r.severity.value}]: {r.rationale}")
    else:
        st.success("No check failed within the evaluated scope. This does not mean that no risk exists.")
    if rep.missing_requirements:
        top = ", ".join(f"`{m.parameter}`" for m in rep.missing_requirements[:6])
        st.caption(f"{len(rep.missing_requirements)} missing requirement(s); most-needed: {top}.")
    st.info(f"Open **{VIEW_NAME}** in the navigation for every verification record, the system-level consistency "
            "analysis, SAR-specific analysis and downloadable reports.")
    with st.expander("Verification scope and limitations", expanded=False):
        st.write(SCOPE_NOTICE)


# ---------------------------------------------------------------------------------------------
# entry point
# ---------------------------------------------------------------------------------------------
def render(st, kb, working_facts: Dict[str, Any]) -> None:
    st.markdown('<div class="main-header">Engineering Verification &amp; SAR Mission Analysis</div>', unsafe_allow_html=True)
    st.markdown('<div class="sub-header">Traceable, rule-based consistency checks across spacecraft subsystems. '
                'A preliminary decision-support assessment, not a certification.</div>', unsafe_allow_html=True)
    with st.expander("Verification scope and limitations", expanded=False):
        st.write(SCOPE_NOTICE)

    label, facts, note = _choose_inputs(st, working_facts)
    if facts is None:
        if note == "manual entry":
            st.info("Fill in the parameters you know and run the verification.")
        return

    eng, report = run_verification(facts, kb)
    assessment = build_assessment(eng.working_memory, report,
                                  title=f"Preliminary Mission Engineering Assessment — {label}")
    st.caption(f"Input: **{label}** ({note}) · {len(facts)} supplied fact(s) · the production rules run first, "
               "then the verification checks read the resulting working memory without changing it.")
    tabs = st.tabs(["Dashboard", "Verification records", "System-level consistency", "SAR analysis", "Constraints",
                    "Risks & next steps", "Inputs & scope", "Report"])
    for tab, fn in zip(tabs, (_dashboard, _records, _consistency, _sar, _constraints, _risks, _inputs_and_scope)):
        with tab:
            fn(st, assessment)
    with tabs[7]:
        _report(st, assessment, label)
