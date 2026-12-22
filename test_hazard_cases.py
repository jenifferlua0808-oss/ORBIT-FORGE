"""H-1: Hazard / failure cases - every unsafe or infeasible configuration must be flagged."""

import pytest
from expert_system.engine import InferenceEngine
from expert_system.knowledge import KnowledgeBase
from expert_system.scenarios import HAZARD_SCENARIOS


@pytest.fixture(scope="module")
def kb():
    return KnowledgeBase("knowledge_base/facts.json", "knowledge_base/rules.json")


def run(kb, facts):
    eng = InferenceEngine(kb)
    for k, v in facts.items():
        eng.working_memory.set(k, v, source="scenario_test")
    summary = eng.forward_chain()
    return eng, summary


def test_hazard_catalogue_is_complete():
    assert len(HAZARD_SCENARIOS) >= 11
    for name, sc in HAZARD_SCENARIOS.items():
        assert sc["expected"], f"{name} has no expected outcomes"
        assert sc["facts"] and sc["description"] and sc["input_text"]


@pytest.mark.parametrize("name", list(HAZARD_SCENARIOS))
def test_hazard_scenario_flags_expected_facts(kb, name):
    sc = HAZARD_SCENARIOS[name]
    eng, summary = run(kb, sc["facts"])
    assert summary["quiescence_reached"] is True
    assert not summary["errors"]
    for fact, expected in sc["expected"].items():
        assert eng.working_memory.get_value(fact) == expected, f"{name}: {fact}"


@pytest.mark.parametrize("name", list(HAZARD_SCENARIOS))
def test_hazard_conclusions_are_explainable(kb, name):
    """Every deduced hazard fact must trace back to a rule (auditability)."""
    sc = HAZARD_SCENARIOS[name]
    eng, _ = run(kb, sc["facts"])
    for fact in sc["expected"]:
        f = eng.working_memory.get_fact(fact)
        if f.source.startswith("rule:"):
            expl = eng.explain_fact(fact)
            assert expl["source_type"] == "deduced_by_rule"
            assert expl["rationale"]


def test_hazard_free_baseline_is_signed_off(kb):
    """A sane IoT mission must NOT raise hazards and must reach signoff."""
    eng, _ = run(kb, {"payload_type": "iot_lora_transceiver", "form_factor": "1U", "orbit_altitude_km": 400.0,
                      "orbit_type": "leo", "mission_organization_type": "university", "average_power_consumption_w": 2.5,
                      "pointing_accuracy_requirement_deg": 15.0, "has_propulsion_system": False, "has_drag_sail": False})
    wm = eng.working_memory
    assert wm.get_value("orbitforge_mission_signoff") == "verified_configuration"
    assert wm.get_value("mission_hazard_level") == "nominal"
    assert wm.get_value("pdr_power_margin_compliant") is True
    assert wm.get_value("configuration_feasibility") is None


def test_high_salience_hazard_is_not_masked_by_lower_one(kb):
    """Overwrite protection: a severe hazard keeps priority over milder, later conclusions."""
    eng, summary = run(kb, HAZARD_SCENARIOS["H3 Radiation Belt Edge (850 km, COTS avionics)"]["facts"])
    assert eng.working_memory.get_value("mission_hazard_level") == "severe_debris_hazard"
    assert summary["suppressed_count"] >= 1
    suppressed = [a for t in eng.trace for a in t.suppressed_actions]
    assert any(a["fact_name"] == "mission_hazard_level" for a in suppressed)


def test_compliant_mission_not_flagged_for_disposal(kb):
    eng, _ = run(kb, {"orbit_altitude_km": 500.0, "has_propulsion_system": False, "has_drag_sail": False})
    assert eng.working_memory.get_value("deorbit_regulation_compliant") is True
    assert eng.working_memory.get_value("mission_hazard_level") is None or \
        eng.working_memory.get_value("mission_hazard_level") == "nominal"


def test_mitigating_a_hazard_removes_it(kb):
    """Adding a drag sail to H1 turns the violation into compliance."""
    facts = dict(HAZARD_SCENARIOS["H1 Non-Compliant Deorbit (750 km, no disposal aid)"]["facts"])
    facts["has_drag_sail"] = True
    eng, _ = run(kb, facts)
    assert eng.working_memory.get_value("deorbit_regulation_compliant") is True
    assert eng.working_memory.get_value("mission_hazard_level") != "regulatory_non_compliance"
