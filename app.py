"""
OrbitForge — CubeSat Mission Configuration Advisor
Academic Rule-Based Expert System Web Application.
"""

import streamlit as st
import pandas as pd
import json
from pathlib import Path

from expert_system.knowledge import KnowledgeBase
from expert_system.engine import InferenceEngine
from expert_system.nlp_interface import NaturalLanguageInterface
from expert_system.scenarios import SCENARIOS, HAZARD_SCENARIOS, HYPOTHESES
from origami_intro import SIDEBAR_EMBLEM_HTML, render_origami_loading_screen
import verification_ui

# Page configuration
st.set_page_config(
    page_title="OrbitForge — CubeSat Mission Advisor",
    page_icon="🛰️",
    layout="wide",
    initial_sidebar_state="expanded"
)

# Origami Space Shuttle Loading Screen (plays once on startup or via Replay button)
render_origami_loading_screen(st)

# Aerospace Engineering Visual Identity CSS
st.markdown("""
<style>
    @import url('https://fonts.googleapis.com/css2?family=IBM+Plex+Mono:wght@400;500;600&family=IBM+Plex+Sans:wght@400;500;600;700&family=Space+Grotesk:wght@600;700&display=swap');

    html, body, [class*="css"] {
        font-family: 'IBM Plex Sans', system-ui, -apple-system, sans-serif;
    }
    .main-header {
        font-family: 'Space Grotesk', system-ui, sans-serif;
        font-size: 2.15rem;
        font-weight: 700;
        letter-spacing: -0.02em;
        color: #0F172A;
        margin-bottom: 4px;
    }
    .sub-header {
        font-size: 1.02rem;
        color: #475569;
        margin-bottom: 22px;
        border-bottom: 1px solid #E2E8F0;
        padding-bottom: 12px;
    }
    .metric-card {
        background-color: #F8FAFC;
        border-radius: 10px;
        padding: 15px;
        border-left: 4px solid #1D4ED8;
        margin-bottom: 10px;
    }
    .rule-card {
        background-color: #F8FAFC;
        border: 1px solid #E2E8F0;
        border-radius: 10px;
        padding: 14px;
        margin-bottom: 12px;
    }
    .badge {
        display: inline-block;
        padding: 2px 8px;
        font-size: 0.78rem;
        font-weight: 600;
        font-family: 'IBM Plex Mono', monospace;
        border-radius: 4px;
        margin-right: 6px;
    }
    .badge-primary { background-color: #DBEAFE; color: #1E3A8A; }
    .badge-success { background-color: #D1FAE5; color: #065F46; }
    .badge-warning { background-color: #FEF3C7; color: #92400E; }
    .badge-danger { background-color: #FEE2E2; color: #991B1B; }
</style>
""", unsafe_allow_html=True)


@st.cache_resource
def load_expert_system():
    kb = KnowledgeBase("knowledge_base/facts.json", "knowledge_base/rules.json")
    nlp = NaturalLanguageInterface()
    return kb, nlp

kb, nlp = load_expert_system()

ALL_SCENARIOS = {**SCENARIOS, **{f"⚠️ {k}": v for k, v in HAZARD_SCENARIOS.items()}}


def has_domain_facts(facts: dict) -> bool:
    """Returns True iff working memory contains at least one mission fact beyond mission_status."""
    return any(k != "mission_status" and v is not None for k, v in facts.items())


def run_inference(facts, source):
    """Seeds working memory and runs forward chaining (defaults such as mission_status are applied)."""
    eng = InferenceEngine(kb)
    for k, v in facts.items():
        eng.working_memory.set(k, v, source=source)
    summary = eng.forward_chain()
    return eng, summary


def _clamp(val, lo, hi, default):
    try:
        num = float(val)
        return max(lo, min(hi, num))
    except (TypeError, ValueError):
        return default


# Initialize session state
if "working_facts" not in st.session_state:
    st.session_state.working_facts = {}

if "messages" not in st.session_state:
    st.session_state.messages = [
        {"role": "assistant", "content": "👋 Welcome to **OrbitForge — CubeSat Mission Configuration Advisor**!\n\nDescribe your CubeSat mission in plain English (e.g. *\"We are building a 6U optical Earth observation satellite for a university mission at 500 km SSO orbit\"*), or pick a preset scenario from the sidebar."}
    ]

if "engine_run_results" not in st.session_state:
    st.session_state.engine_run_results = None

# Sidebar Navigation
st.sidebar.markdown(SIDEBAR_EMBLEM_HTML, unsafe_allow_html=True)
st.sidebar.title("🛰️ OrbitForge Navigation")

mode = st.sidebar.radio(
    "Choose View:",
    ["Mission Advisor (NLP)", "Interactive Configuration", "Goal Verification (Backward Chaining)",
     verification_ui.VIEW_NAME, "Rule Explorer", "Knowledge Base Explorer", "System Documentation"]
)

st.sidebar.markdown("---")
st.sidebar.subheader("Presets & Scenarios")
selected_scenario = st.sidebar.selectbox(
    "Load Predefined Mission:",
    ["-- Select --"] + list(SCENARIOS.keys()) + list(f"⚠️ {k}" for k in HAZARD_SCENARIOS.keys()),
    help="Standard missions first; entries marked ⚠️ are Hazard / Failure cases (H-cases) that the engine must flag."
)

if st.sidebar.button("Load Scenario") and selected_scenario != "-- Select --":
    sc = ALL_SCENARIOS[selected_scenario]
    st.session_state.working_facts = dict(sc["facts"])
    st.session_state.messages.append({"role": "user", "content": sc["input_text"]})

    eng, run_res = run_inference(sc["facts"], "scenario")
    st.session_state.engine_run_results = {
        "engine": eng,
        "summary": run_res
    }
    reply = f"Loaded scenario: **{selected_scenario}**.\n\nFired **{run_res['fired_count']} production rules** across subsystems."
    if "expected" in sc:
        reply += "\n\n**Hazard findings:**\n" + "\n".join(
            f"- `{k}` = **`{eng.working_memory.get_value(k)}`**" for k in sc["expected"])
    st.session_state.messages.append({"role": "assistant", "content": reply})
    st.rerun()

if st.sidebar.button("Reset Working Memory"):
    st.session_state.working_facts = {}
    st.session_state.engine_run_results = None
    st.session_state.messages = [
        {"role": "assistant", "content": "Working memory reset. Enter a new CubeSat mission description to begin."}
    ]
    st.rerun()

if st.sidebar.button("🚀 Replay Launch Intro"):
    st.session_state.intro_played = False
    st.rerun()

# Knowledge Base Stats in Sidebar
st.sidebar.markdown("---")
st.sidebar.markdown(f"**Knowledge Base Stats:**\n- Production Rules: `{kb.rule_count}` (Requirement: >=100)\n- Asserted Facts: `{kb.fact_count}` (Requirement: >=300)")


# =============================================================================
# VIEW 1: MISSION ADVISOR (NLP CHAT + INFERENCE DASHBOARD)
# =============================================================================
if mode == "Mission Advisor (NLP)":
    st.markdown('<div class="main-header">OrbitForge — CubeSat Mission Configuration Advisor</div>', unsafe_allow_html=True)
    st.markdown('<div class="sub-header">Conversational Natural Language Interface coupled to a Deterministic Production Rule Inference Engine</div>', unsafe_allow_html=True)

    col_chat, col_results = st.columns([1.1, 1.3])

    with col_chat:
        st.subheader("💬 Mission Dialogue")

        # Display chat conversation
        chat_container = st.container(height=480)
        with chat_container:
            for m in st.session_state.messages:
                with st.chat_message(m["role"]):
                    st.markdown(m["content"])

        # Chat input
        user_prompt = st.chat_input("Describe your CubeSat payload, orbit, lifetime, or form factor...")
        if user_prompt:
            st.session_state.messages.append({"role": "user", "content": user_prompt})

            # Natural Language Processing
            nlp_res = nlp.generate_response(user_prompt, st.session_state.working_facts)
            st.session_state.working_facts = nlp_res["all_facts"]

            reply_text = nlp_res["reply"]

            # Only execute forward chaining when at least one genuine CubeSat domain fact exists.
            # Out-of-domain queries fire 0 rules and do not fabricate subsystem defaults.
            if not nlp_res.get("out_of_domain", False) and has_domain_facts(st.session_state.working_facts):
                eng, summary = run_inference(st.session_state.working_facts, "user_input")
                st.session_state.engine_run_results = {
                    "engine": eng,
                    "summary": summary
                }
                if summary["fired_count"] > 0:
                    reply_text += f"\n\n⚙️ **Inference Engine Update**: {summary['fired_count']} rules activated and fired."
            else:
                st.session_state.engine_run_results = None

            st.session_state.messages.append({"role": "assistant", "content": reply_text})
            st.rerun()

    with col_results:
        st.subheader("⚙️ Mission Synthesis & Engineering Architecture")

        if st.session_state.engine_run_results:
            eng = st.session_state.engine_run_results["engine"]
            summary = st.session_state.engine_run_results["summary"]
            wm = eng.working_memory

            # Metrics Row
            m1, m2, m3, m4 = st.columns(4)
            configured_ff = wm.get_value("form_factor")
            min_ff = wm.get_value("min_form_factor")
            display_ff = f"{configured_ff} (Min: {min_ff})" if configured_ff and min_ff and configured_ff != min_ff else (configured_ff or min_ff or "TBD")
            peak_p = wm.get_value("peak_power_requirement_w")
            display_power = f"{float(peak_p):.1f} W" if isinstance(peak_p, (int, float)) else "TBD"
            m1.metric("Form Factor", display_ff)
            m2.metric("RF Band", wm.get_value("recommended_comm_downlink_band") or "TBD")
            m3.metric("Peak Power", display_power)
            m4.metric("Rules Fired", summary["fired_count"])

            # Hazard / failure banner (H-cases)
            hazard = wm.get_value("mission_hazard_level")
            feas = wm.get_value("configuration_feasibility")
            if hazard and hazard != "nominal":
                st.error(f"🚨 **Mission hazard level: `{hazard}`**" + (f" — feasibility: `{feas}`" if feas else ""))
                if wm.get_value("recommended_redesign"):
                    st.warning(f"Recommended redesign: `{wm.get_value('recommended_redesign')}`")
                for alert in ("orbital_decay_risk", "downlink_bottleneck_alert", "optical_adcs_conflict",
                              "ground_link_failure_risk", "avionics_hazard_alert", "nasa_25_year_guideline_violated"):
                    if wm.has(alert):
                        st.markdown(f"- ⚠️ `{alert}` = **`{wm.get_value(alert)}`**")
            elif hazard == "nominal":
                st.success("✅ **Mission hazard level: nominal** — configuration signed off.")

            tabs = st.tabs(["Subsystem Configuration", "Reasoning Trace", "Active Working Memory", "Engineering Verification"])

            with tabs[0]:
                st.markdown("#### Subsystem Recommendations")
                st.caption("Every value below is deduced directly from active working memory — no un-inferred defaults are substituted.")

                # Orbit & Structure
                with st.expander("🛰️ Orbit, Structure & Launch", expanded=True):
                    c1, c2 = st.columns(2)
                    with c1:
                        alt_v = wm.get_value("orbit_altitude_km")
                        st.markdown(f"**Target Altitude:** `{f'{alt_v} km' if alt_v is not None else 'Not yet specified'}`")
                        orb_v = wm.get_value("orbit_type")
                        st.markdown(f"**Orbit Regime:** `{orb_v.upper() if isinstance(orb_v, str) else 'Not yet specified'}`")
                        mass_v = wm.get_value("max_satellite_mass_kg")
                        st.markdown(f"**Max Mass Limit:** `{f'{mass_v} kg' if mass_v is not None else 'Not yet deduced'}`")
                    with c2:
                        deorbit_ok = wm.get_value("deorbit_regulation_compliant")
                        if deorbit_ok is False:
                            st.error("⚠️ **FCC Deorbit Rule:** Non-compliant without active deorbit mechanism!")
                            st.info(f"Recommended Deorbit: `{wm.get_value('recommended_deorbit_device') or 'Active deorbit mechanism required'}`")
                        elif deorbit_ok is True:
                            st.success(f"✅ **FCC Deorbit Rule:** Compliant (`{wm.get_value('deorbit_compliance_method') or 'verified'}`)")
                        else:
                            st.info("ℹ️ **FCC Deorbit Rule:** Not yet evaluated — provide orbit altitude.")
                        spec_path = wm.get_value("spectrum_licensing_path") or (
                            "commercial_licence" if wm.get_value("amateur_band_prohibition") else "Not yet deduced"
                        )
                        st.markdown(f"**Spectrum Path:** `{spec_path}`")
                        st.markdown(f"**Structural Rail Finish:** `{wm.get_value('deployer_rail_finish') or 'Not yet deduced'}`")

                # Power & Thermal
                with st.expander("⚡ Electrical Power & Thermal Systems", expanded=True):
                    c1, c2 = st.columns(2)
                    with c1:
                        st.markdown(f"**Solar Panel Type:** `{wm.get_value('solar_panel_type') or 'Not yet deduced'}`")
                        st.markdown(f"**Bus Rail Regulation:** `{wm.get_value('eps_regulated_bus_voltage') or 'Not yet deduced'}`")
                        st.markdown(f"**Solar Cell Tech:** `{wm.get_value('solar_cell_technology') or 'Not yet deduced'}`")
                    with c2:
                        st.markdown(f"**Thermal Control:** `{wm.get_value('thermal_control_architecture') or 'Not yet deduced'}`")
                        heater_logic = wm.get_value("battery_heater_control_logic")
                        heater_w = wm.get_value("battery_heater_power_w")
                        if heater_logic and heater_w is not None:
                            heater_str = f"{heater_logic} ({heater_w} W)"
                        elif heater_logic:
                            heater_str = str(heater_logic)
                        else:
                            heater_str = "Not yet deduced"
                        st.markdown(f"**Battery Heater:** `{heater_str}`")
                        st.markdown(f"**Battery Mounting:** `{wm.get_value('battery_thermal_mounting') or 'Not yet deduced'}`")
                        batt_wh = wm.get_value("min_battery_capacity_wh")
                        st.markdown(f"**Min Battery Capacity:** `{f'{batt_wh} Wh' if batt_wh is not None else 'Not yet deduced'}`")

                # Comm & ADCS
                with st.expander("📡 Communications & ADCS Pointing", expanded=True):
                    c1, c2 = st.columns(2)
                    with c1:
                        st.markdown(f"**Downlink Frequency:** `{wm.get_value('recommended_comm_downlink_band') or 'Not yet deduced'}`")
                        ant_v = wm.get_value("recommended_antenna_comm") or wm.get_value("ais_antenna_type") or "Not yet deduced"
                        st.markdown(f"**Antenna Type:** `{ant_v}`")
                        sil_v = wm.get_value("mandatory_post_eject_radio_silence_min")
                        st.markdown(f"**Post-Deploy Silence:** `{f'{sil_v} minutes' if sil_v is not None else 'Not yet deduced'}`")
                    with c2:
                        st.markdown(f"**ADCS Actuators:** `{wm.get_value('adcs_actuator_type') or 'Not yet deduced'}`")
                        st.markdown(f"**Sensor Suite:** `{wm.get_value('adcs_sensor_suite') or 'Not yet deduced'}`")
                        st.markdown(f"**Detumble Algorithm:** `{wm.get_value('detumble_mode_algorithm') or 'Not yet deduced'}`")

            with tabs[1]:
                st.markdown("#### Rule Execution Trace (Explainability Facility)")
                st.markdown("Inspect which rules fired in what order, their priority (salience), antecedent conditions, and deducted assertions:")

                for step in eng.trace:
                    with st.expander(f"Step {step.step_number}: [{step.category.upper()}] {step.rule_id} — {step.rule_name} (Salience: {step.salience})"):
                        st.markdown(f"**Rationale:** {step.rationale}")
                        st.markdown("**Matched Antecedent Conditions:**")
                        for mc in step.matched_conditions:
                            st.code(f"{mc['fact_name']} {mc['required_op']} {mc['required_val']} (Actual: {mc['current_val']}) -> SATISFIED", language="python")
                        st.markdown("**Deductions (THEN Actions):**")
                        for act in step.deduced_actions:
                            st.markdown(f"- `{act['fact_name']}` = **`{act['value']}`** ({act.get('description', '')})")
                        for act in step.suppressed_actions:
                            st.markdown(f"- ⛔ `{act['fact_name']}` not applied — {act.get('reason', '')}")

            with tabs[2]:
                st.markdown("#### Working Memory Assertions")
                facts_data = []
                for name, f in wm.facts.items():
                    facts_data.append({
                        "Fact Name": name,
                        "Value": str(f.value),
                        "Category": f.category,
                        "Source": f.source
                    })
                df_wm = pd.DataFrame(facts_data)
                st.dataframe(df_wm, use_container_width=True)

            with tabs[3]:
                # Read-only: verification reads the working memory the engine just produced and asserts nothing.
                verification_ui.render_advisor_summary(st, kb, wm)
        else:
            st.info("👈 Enter a valid CubeSat mission description in the chat or pick a preset scenario to run the inference engine. Out-of-domain queries fire **0 rules** and produce no subsystem recommendations.")


# =============================================================================
# VIEW 2: INTERACTIVE CONFIGURATION FORM
# =============================================================================
elif mode == "Interactive Configuration":
    st.markdown('<div class="main-header">Interactive Mission Parameter Configurator</div>', unsafe_allow_html=True)
    st.markdown('<div class="sub-header">Manually adjust mission requirements and fire the expert system inference engine</div>', unsafe_allow_html=True)

    with st.form("config_form"):
        c1, c2, c3 = st.columns(3)
        with c1:
            st.subheader("Orbit & Environment")
            alt_default = int(_clamp(st.session_state.working_facts.get("orbit_altitude_km", 500), 150, 400000, 500))
            altitude = st.number_input("Orbit Altitude (km)", min_value=150, max_value=400000, value=alt_default)
            orbit_type = st.selectbox("Orbit Type", ["sso", "leo", "equatorial", "lunar_orbit", "interplanetary"], index=0)
            dur_default = float(_clamp(st.session_state.working_facts.get("mission_duration_years", 2.0), 0.5, 10.0, 2.0))
            mission_duration = st.slider("Mission Lifetime (Years)", min_value=0.5, max_value=10.0, value=dur_default)

        with c2:
            st.subheader("Payload & Form Factor")
            payload = st.selectbox(
                "Payload Instrument",
                [
                    "earth_obs_optical_rgb",
                    "synthetic_aperture_radar_sar",
                    "hyperspectral_imaging",
                    "earth_obs_thermal_tir",
                    "iot_ais_receiver",
                    "iot_lora_transceiver",
                    "radiation_dosimeter_dos",
                    "langmuir_plasma_probe",
                    "gamma_ray_burst_detector",
                    "biology_microfluidics_lab",
                ]
            )
            form_factor = st.selectbox("Desired Form Factor", ["Auto (Infer)", "0.5U", "1U", "1.5U", "2U", "3U", "6U", "8U", "12U", "16U", "27U"])
            pt_default = float(_clamp(st.session_state.working_facts.get("pointing_accuracy_requirement_deg", 0.5), 0.01, 20.0, 0.5))
            pointing_req = st.slider("Required Pointing Accuracy (deg)", min_value=0.01, max_value=20.0, value=pt_default)

        with c3:
            st.subheader("Operational & Safety")
            org_type = st.selectbox("Organization Type", ["university", "commercial", "defense"])
            has_prop = st.checkbox("Include Propulsion System", value=bool(st.session_state.working_facts.get("has_propulsion_system", False)))
            has_drag_sail = st.checkbox("Include Deployable Drag Sail", value=bool(st.session_state.working_facts.get("has_drag_sail", False)))

        with st.expander("Advanced optional inputs"):
            a1, a2, a3 = st.columns(3)
            with a1:
                adv_volume = st.number_input("Daily data volume (MB, 0 = infer)", min_value=0, value=0)
                adv_avg_power = st.number_input("Average power (W, 0 = infer)", min_value=0.0, value=0.0)
            with a2:
                adv_peak_power = st.number_input("Peak power (W, 0 = infer)", min_value=0.0, value=0.0)
                adv_inclination = st.number_input("Inclination (deg, 0 = infer)", min_value=0.0, max_value=180.0, value=0.0)
            with a3:
                adv_dawn_dusk = st.checkbox("Dawn-dusk SSO (LTAN 06:00)")
                adv_downlink = st.selectbox("Force downlink band", ["Auto (infer)", "UHF", "S_Band", "X_Band"])

        submit_btn = st.form_submit_button("Run Expert System Inference 🚀")

    if submit_btn:
        facts = {
            "orbit_altitude_km": float(altitude),
            "orbit_type": orbit_type,
            "mission_duration_years": float(mission_duration),
            "payload_type": payload,
            "pointing_accuracy_requirement_deg": float(pointing_req),
            "mission_organization_type": org_type,
            "has_propulsion_system": has_prop,
            "has_drag_sail": has_drag_sail,
            "mission_status": "in_design"
        }
        if form_factor != "Auto (Infer)":
            facts["form_factor"] = form_factor
        if adv_volume > 0:
            facts["daily_data_volume_mb"] = float(adv_volume)
        if adv_avg_power > 0:
            facts["average_power_consumption_w"] = float(adv_avg_power)
        if adv_peak_power > 0:
            facts["peak_power_requirement_w"] = float(adv_peak_power)
        if adv_inclination > 0:
            facts["orbit_inclination_deg"] = float(adv_inclination)
        if adv_dawn_dusk:
            facts["orbit_ltan"] = "dawn_dusk_06:00"
        if adv_downlink != "Auto (infer)":
            facts["recommended_comm_downlink_band"] = adv_downlink

        st.session_state.working_facts = facts

        eng, run_res = run_inference(facts, "manual_config")
        st.session_state.engine_run_results = {"engine": eng, "summary": run_res}
        st.success(f"Inference complete! {run_res['fired_count']} rules fired.")
        st.rerun()


# =============================================================================
# VIEW 3: GOAL VERIFICATION (BACKWARD CHAINING)
# =============================================================================
elif mode == "Goal Verification (Backward Chaining)":
    st.markdown('<div class="main-header">Goal Verification via Backward Chaining</div>', unsafe_allow_html=True)
    st.markdown('<div class="sub-header">Evaluate hypotheses, recursive subgoals, and identify missing facts using goal-directed backward search</div>', unsafe_allow_html=True)

    c1, c2 = st.columns([1, 1.2])

    with c1:
        st.subheader("Target Hypothesis")
        selected_goal_idx = st.selectbox(
            "Select Hypothesis (H-cases):",
            range(len(HYPOTHESES)),
            format_func=lambda i: f"{HYPOTHESES[i]['id']} — {HYPOTHESES[i]['question']}"
        )
        hyp = HYPOTHESES[selected_goal_idx]
        target_f, target_v = hyp["target_fact"], hyp["target_value"]

        ctx_choice = st.radio(
            "Facts to reason from:",
            ["Hypothesis sample context", "Current working memory"],
            help="The sample context makes the hypothesis reproducible; working memory uses your current mission."
        )
        ctx_facts = hyp["context"] if ctx_choice == "Hypothesis sample context" else st.session_state.working_facts

        st.markdown(f"**Target Fact:** `{target_f}`\n\n**Expected Value:** `{target_v}`")
        st.markdown("**Context facts:** " + (", ".join(f"`{k}={v}`" for k, v in ctx_facts.items()) or "_none_"))

        eval_btn = st.button("Evaluate Hypothesis (Backward Chain) 🔍")

    with c2:
        st.subheader("Backward Chaining Proof Tree")
        if eval_btn:
            eng = InferenceEngine(kb)
            for k, v in ctx_facts.items():
                eng.working_memory.set(k, v, source="hypothesis_context")

            result = eng.backward_chain(target_f, target_v)
            if ctx_choice == "Hypothesis sample context":
                verdict_ok = result["success"] == hyp["expected"]
                st.caption(("✅ Matches" if verdict_ok else "❌ Differs from") +
                           f" the expected verdict for {hyp['id']} (expected: "
                           f"{'proven' if hyp['expected'] else 'unproven'}).")

            if result["success"]:
                st.success(f"🎯 **HYPOTHESIS PROVEN TRUE!**\n\nTarget `{target_f} == {target_v}` is satisfied.")
                st.markdown(f"**Derived by Rule:** `{result.get('rule_id', 'Direct Assert')}` — *{result.get('rule_name', '')}*")
                st.markdown(f"**Rationale:** {result.get('rationale', '')}")
            else:
                st.warning(f"❌ **HYPOTHESIS UNPROVEN / FALSE**\n\nTarget `{target_f} == {target_v}` could not be established.")
                st.markdown(f"**Reason:** {result.get('reason', '')}")
                if result.get("missing_facts"):
                    st.markdown("**Missing Antecedent Facts Needed:**")
                    for mf in result["missing_facts"]:
                        st.markdown(f"- ❓ `{mf}`")

            with st.expander("Detailed Proof Tree JSON", expanded=True):
                st.json(result)


# =============================================================================
# VIEW 3b: ENGINEERING VERIFICATION & SAR MISSION ANALYSIS
# =============================================================================
elif mode == verification_ui.VIEW_NAME:
    verification_ui.render(st, kb, st.session_state.working_facts)


# =============================================================================
# VIEW 4: RULE EXPLORER
# =============================================================================
elif mode == "Rule Explorer":
    st.markdown('<div class="main-header">Knowledge Base Rule Explorer</div>', unsafe_allow_html=True)
    st.markdown(f'<div class="sub-header">Inspect and filter all <b>{kb.rule_count} production rules</b> across CubeSat engineering subsystems</div>', unsafe_allow_html=True)

    col_filter, col_rules = st.columns([1, 2.5])

    with col_filter:
        st.subheader("Filter Rules")
        cats = ["All"] + sorted(list(set(r.category for r in kb.rules.values())))
        selected_cat = st.selectbox("Subsystem Category", cats)
        search_kw = st.text_input("Search Keyword in Rule / Rationale", "")
        min_salience = st.slider("Minimum Salience (Priority)", 0, 100, 0)

    with col_rules:
        filtered_rules = []
        for r in kb.rules.values():
            if selected_cat != "All" and r.category != selected_cat:
                continue
            if r.salience < min_salience:
                continue
            if search_kw:
                kw = search_kw.lower()
                if kw not in r.name.lower() and kw not in r.id.lower() and kw not in r.rationale.lower():
                    continue
            filtered_rules.append(r)

        st.markdown(f"**Displaying {len(filtered_rules)} of {kb.rule_count} rules:**")

        for r in filtered_rules:
            with st.expander(f"[{r.category.upper()}] {r.id}: {r.name} (Salience: {r.salience})"):
                st.markdown(f"**Rationale:** *{r.rationale}*")
                st.markdown(f"**Reference:** `{r.reference}`")

                c_if, c_then = st.columns(2)
                with c_if:
                    st.markdown("**IF Conditions:**")
                    for c in r.conditions:
                        st.markdown(f"- `{c.fact_name}` **{c.operator}** `{c.value}`")
                with c_then:
                    st.markdown("**THEN Deductions:**")
                    for a in r.actions:
                        st.markdown(f"- `{a.fact_name}` = **`{a.value}`** *(Category: {a.category})*")


# =============================================================================
# VIEW 5: KNOWLEDGE BASE EXPLORER
# =============================================================================
elif mode == "Knowledge Base Explorer":
    st.markdown('<div class="main-header">Domain Facts & Component Specifications</div>', unsafe_allow_html=True)
    st.markdown(f'<div class="sub-header">Search and inspect all <b>{kb.fact_count} domain assertions</b> in the knowledge base</div>', unsafe_allow_html=True)

    c_filter, c_data = st.columns([1, 3])

    with c_filter:
        st.subheader("Filter Assertions")
        f_cats = ["All"] + sorted(list(set(f.category for f in kb.facts.values())))
        sel_fcat = st.selectbox("Category", f_cats)
        search_f = st.text_input("Search Fact Name or Description", "")

    with c_data:
        facts_list = []
        for f in kb.facts.values():
            if sel_fcat != "All" and f.category != sel_fcat:
                continue
            if search_f:
                kw = search_f.lower()
                if kw not in f.name.lower() and kw not in f.description.lower() and kw not in f.id.lower():
                    continue
            facts_list.append({
                "ID": f.id,
                "Category": f.category,
                "Fact Name": f.name,
                "Value": str(f.value),
                "Unit": f.unit or "",
                "Description": f.description
            })
        df_facts = pd.DataFrame(facts_list)
        st.markdown(f"**Found {len(df_facts)} domain assertions:**")
        st.dataframe(df_facts, use_container_width=True, height=500)


# =============================================================================
# VIEW 6: SYSTEM DOCUMENTATION
# =============================================================================
elif mode == "System Documentation":
    st.markdown('<div class="main-header">OrbitForge Architectural Documentation</div>', unsafe_allow_html=True)
    st.markdown("""
### 1. System Overview
OrbitForge is an academic rule-based Expert System designed to synthesize complete, flight-standard CubeSat mission configurations based on user specifications and orbital mechanics / engineering constraints.

### 2. Knowledge Representation
- **Explicit Production Rules**: Represented as IF-THEN structures with:
  - `id`: Unique identifier (e.g., `RULE_PWR_001`).
  - `salience`: Integer priority used in conflict resolution.
  - `conditions`: List of antecedent clauses evaluated against working memory.
  - `actions`: Consequent deductions asserted into working memory upon firing.
  - `rationale`: Human-readable engineering justification for explanation generation.
- **Domain Assertions**: Cataloged physical constants, component specifications, launch limits, and standard values stored separately in `knowledge_base/facts.json`.

### 3. Inference Mechanisms
- **Forward Chaining (Data-Driven)**:
  - Iteratively executes the Match-Resolve-Act cycle until quiescence.
  - **Conflict Resolution Strategy**:
    1. *Salience (Priority)*: Higher salience rules execute first.
    2. *Specificity (Complexity)*: Rules with more conditions execute before broader rules.
    3. *Definition Order*: Stable tie-breaking based on rule ID order.
- **Backward Chaining (Goal-Directed)**:
  - Recursively evaluates whether target hypotheses can be satisfied through working memory or candidate rule chains.
  - Generates proof trees and isolates missing antecedent facts.
- **Execution Tracer & Explanation Facility**:
  - Maintains timestamped audit logs of all rule firings and explains *Why* deductions were made.

### 4. Natural Language Interface
- Extracts engineering entities (payloads, orbits, altitudes, power, durations, organizations) from ordinary English.
- Rejects out-of-domain queries cleanly (**0 rules fired**, no fabricated defaults) and asks for missing mission parameters.
- Translates validated conversational input directly into working memory facts for the deterministic inference engine.

### 5. Verification Cases (H-cases)
- **Hazard / failure cases** (sidebar entries marked ⚠️): unsafe or infeasible missions the engine must flag.
- **Hypothesis cases** (Goal Verification view): backward-chaining goals that are proven, rejected, contradicted or underivable.
- **Hard / edge cases** (test suite): threshold boundaries, degenerate input and robustness checks.

### 6. Engineering Verification Layer
A separate layer (`expert_system/verification/`, rules in `knowledge_base/verification_rules.json`) sits **on top of** the
production-rule engine. It reads the working memory the engine produced and evaluates a catalogue of engineering checks;
it never asserts, changes or removes a fact, so every existing rule and conclusion is untouched.
- **Result per check**: PASS, WARNING, FAIL, NOT EVALUATED (a required input was not declared; nothing is assumed) or
  NOT APPLICABLE, with verification ID, subsystem, category, requirement, input parameters with units and provenance,
  expected condition, calculated value, rationale, severity, corrective action, assumptions and reference.
- **Basis of each check is stated**: sourced constraint, physics relation, internal screening criterion, user requirement,
  rule-derived conclusion or consistency check. Screening criteria are internal heuristics and are labelled as such.
- **System-level consistency**: payload power vs generation, peak power vs battery, data rate vs storage and downlink,
  payload mass vs mass budget, antenna vs RF architecture, pointing vs ADCS, lifetime vs power / thermal / propulsion.
- **SAR analysis**: duty-cycle-averaged power, orbit-averaged energy, raw data volume vs storage and downlink capacity,
  antenna and pointing considerations. Missing SAR inputs are listed as missing requirements, not filled in.
- **Reports**: HTML, Markdown and JSON records can be downloaded from the view.

**This is not a certification.** OrbitForge does not certify, qualify or approve a spacecraft and makes no statement about
flight readiness. User-declared inputs are taken at face value. Radiometric SAR performance (NESZ/SNR, ambiguity ratios),
RF link budgets, structural and thermal finite-element analysis, orbit-lifetime propagation and spectrum-allocation
compliance are **not modelled**. A passing software test suite shows that the software behaves as specified, not that a
spacecraft design is valid.

### 7. Assumptions and Limitations
- The knowledge base incorporates standards from NASA CDS Rev 14, ESA ECSS, and FCC orbital debris guidelines.
- Numerical computations (such as solar power scaling and RF path loss) use first-order physical models.
- Hardware implementations should verify detailed structural CAD and thermal finite element analyses prior to flight fabrication.
    """)
    st.caption(f"Current knowledge base: {kb.rule_count} rules, {kb.fact_count} facts, "
               f"{len(HAZARD_SCENARIOS)} hazard scenarios, {len(HYPOTHESES)} hypotheses.")
