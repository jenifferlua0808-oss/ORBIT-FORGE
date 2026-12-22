"""Coverage for previously untested scenarios, the new regulation/compliance rules, and KB tooling."""

import subprocess
import sys
from pathlib import Path

import pytest
from expert_system.engine import InferenceEngine
from expert_system.knowledge import Action, KnowledgeBase
from expert_system.scenarios import SCENARIOS

ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture(scope="module")
def kb():
    return KnowledgeBase("knowledge_base/facts.json", "knowledge_base/rules.json")


def run_scenario(kb, name):
    eng = InferenceEngine(kb)
    for k, v in SCENARIOS[name]["facts"].items():
        eng.working_memory.set(k, v)
    eng.forward_chain()
    return eng.working_memory


def run(kb, facts):
    eng = InferenceEngine(kb)
    for k, v in facts.items():
        eng.working_memory.set(k, v)
    eng.forward_chain()
    return eng


# ---- the two scenarios that had no test at all (SAR, Maritime AIS) ----
def test_sar_scenario(kb):
    wm = run_scenario(kb, "Synthetic Aperture Radar (SAR) 12U High-Power")
    assert wm.get_value("min_form_factor") == "6U"
    assert wm.get_value("peak_power_requirement_w") == 120.0
    assert wm.get_value("solar_panel_type") == "deployable_panels"
    assert wm.get_value("eps_regulated_bus_voltage") == "28V_bus"
    assert wm.get_value("solar_array_drive_assembly") == "single_axis_gimbal_sada"
    assert wm.get_value("recommended_comm_downlink_band") == "X_Band"
    assert wm.get_value("adcs_actuator_type") == "3_axis_reaction_wheel_cluster"
    assert wm.get_value("thermal_control_architecture") == "passive_radiator_with_silver_teflon"
    assert wm.get_value("remote_sensing_license_required") is True
    assert wm.get_value("orbitforge_mission_signoff") == "verified_configuration"


def test_maritime_ais_scenario(kb):
    wm = run_scenario(kb, "Maritime AIS Tracking 3U")
    assert wm.get_value("min_form_factor") == "1U"
    assert wm.get_value("recommended_form_factor") == "2U"
    assert wm.get_value("ais_antenna_type") == "deployable_vhf_monopole_or_dipole"
    assert wm.get_value("recommended_comm_downlink_band") == "UHF"
    assert wm.get_value("adcs_actuator_type") == "3_axis_magnetorquers"
    assert wm.get_value("deorbit_regulation_compliant") is True
    assert wm.get_value("solar_panel_type") == "body_mounted"


@pytest.mark.parametrize("name", list(SCENARIOS))
def test_every_scenario_reaches_signoff_without_hazards(kb, name):
    wm = run_scenario(kb, name)
    assert wm.get_value("configuration_feasibility") is None
    assert wm.get_value("deorbit_regulation_compliant") is True
    assert wm.get_value("orbitforge_mission_signoff") == "verified_configuration"
    assert wm.get_value("mission_hazard_level") == "nominal"
    assert wm.get_value("solar_panel_type") is not None
    assert wm.get_value("eps_regulated_bus_voltage") is not None


def test_scenarios_get_battery_sizing(kb):
    for name in ("Earth Observation 6U (SSO High-Res RGB)", "IoT Store-and-Forward 1U (Academic Low-Cost)"):
        wm = run_scenario(kb, name)
        assert isinstance(wm.get_value("min_battery_capacity_wh"), float)
        assert wm.get_value("min_battery_capacity_wh") > 0


# ---- regulations: the README promised these but the category had no rules ----
def test_regulation_rules_exist(kb):
    assert len(kb.get_rules_by_category("regulations")) >= 6


def test_university_spectrum_and_passivation(kb):
    wm = run(kb, {"mission_organization_type": "university", "orbit_altitude_km": 500}).working_memory
    assert wm.get_value("spectrum_licensing_path") == "amateur_band_iaru_coordination"
    assert wm.get_value("battery_passivation_required") is True
    assert wm.get_value("orbital_debris_assessment") == "odar_required_casualty_risk_below_1_in_10000"


def test_commercial_and_defense_spectrum(kb):
    assert run(kb, {"mission_organization_type": "commercial"}).working_memory.get_value("amateur_band_prohibition") is True
    wm = run(kb, {"mission_organization_type": "defense"}).working_memory
    assert wm.get_value("spectrum_licensing_path") == "government_ntia_coordination"


def test_commercial_imaging_needs_noaa_licence_but_not_university(kb):
    com = run(kb, {"payload_type": "earth_obs_optical_rgb", "mission_organization_type": "commercial"}).working_memory
    uni = run(kb, {"payload_type": "earth_obs_optical_rgb", "mission_organization_type": "university"}).working_memory
    assert com.get_value("remote_sensing_license_required") is True
    assert uni.get_value("remote_sensing_license_required") is None


def test_launch_vibration_levels_match_kb_facts(kb):
    wm = run(kb, {}).working_memory
    assert wm.get_value("random_vibration_acceptance_g_rms") == kb.get_fact("reg_launch_random_vibration_acceptance_g_rms").value
    assert wm.get_value("random_vibration_protoflight_g_rms") == kb.get_fact("reg_launch_random_vibration_protoflight_g_rms").value


def test_derived_propulsion_types_trigger_launch_safety_rules(kb):
    wm = run(kb, {"mission_organization_type": "university", "requires_propulsion": True, "has_propulsion_system": True}).working_memory
    assert wm.get_value("propulsion_type") == "cold_gas_r134a_or_butane"
    assert wm.get_value("required_isolation_valves") == 3


# ---- default estimates must never clobber user input ----
def test_default_power_estimate_yields_to_user_value(kb):
    est = run(kb, {"payload_type": "iot_lora_transceiver"}).working_memory
    usr = run(kb, {"payload_type": "iot_lora_transceiver", "peak_power_requirement_w": 60.0}).working_memory
    assert est.get_value("peak_power_requirement_w") == 2.0
    assert est.get_fact("peak_power_requirement_w").source.startswith("rule:")
    assert usr.get_value("peak_power_requirement_w") == 60.0 and usr.get_fact("peak_power_requirement_w").source == "user"


def test_user_average_power_wins_over_derived(kb):
    wm = run(kb, {"payload_type": "earth_obs_optical_rgb", "average_power_consumption_w": 9.0}).working_memory
    assert wm.get_value("average_power_consumption_w") == 9.0
    assert run(kb, {"payload_type": "earth_obs_optical_rgb"}).working_memory.get_value("average_power_consumption_w") == 4.8


def test_action_overwrite_flag_roundtrip():
    a = Action.from_dict({"fact_name": "x", "value": 1, "category": "t", "overwrite": False})
    assert a.overwrite is False and a.to_dict()["overwrite"] is False
    assert "overwrite" not in Action("x", 1, "t").to_dict()


# ---- KB integrity / tooling ----
def test_kb_validate_clean(kb):
    assert kb.validate() == []


def test_duplicate_ids_rejected(tmp_path):
    import json
    f = tmp_path / "facts.json"
    f.write_text(json.dumps([{"id": "a", "category": "c", "name": "n", "value": 1},
                             {"id": "a", "category": "c", "name": "n", "value": 2}]))
    with pytest.raises(ValueError):
        KnowledgeBase(facts_path=str(f))


def test_validate_flags_bad_rule():
    from expert_system.knowledge import Condition, Rule
    kb = KnowledgeBase()
    kb.rules["B"] = Rule("B", "bad", "t", 500, [Condition("a", "~~", 1), Condition("b", "in", 5)], [], "")
    issues = " ".join(kb.validate())
    for token in ("no actions", "salience", "unknown operator", "needs a list", "rationale"):
        assert token in issues


def test_verify_kb_script_passes():
    res = subprocess.run([sys.executable, str(ROOT / "verify_kb.py")], capture_output=True, text=True, cwd=ROOT)
    assert res.returncode == 0, res.stdout + res.stderr
    assert "every rule reachable" in res.stdout


def test_all_scenario_and_hazard_facts_use_known_inputs():
    from expert_system.knowledge import INPUT_FACTS
    from expert_system.scenarios import HAZARD_SCENARIOS
    for group in (SCENARIOS, HAZARD_SCENARIOS):
        for name, sc in group.items():
            assert set(sc["facts"]) <= INPUT_FACTS, f"{name}: {set(sc['facts']) - INPUT_FACTS}"
