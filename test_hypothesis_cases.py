"""H-2: Hypothesis cases - backward chaining must prove true goals AND reject false ones."""

import pytest
from expert_system.engine import InferenceEngine
from expert_system.knowledge import KnowledgeBase
from expert_system.scenarios import HYPOTHESES


@pytest.fixture(scope="module")
def kb():
    return KnowledgeBase("knowledge_base/facts.json", "knowledge_base/rules.json")


def make_engine(kb, context):
    eng = InferenceEngine(kb)
    for k, v in context.items():
        eng.working_memory.set(k, v, source="hypothesis_context")
    return eng


def test_hypothesis_catalogue():
    ids = [h["id"] for h in HYPOTHESES]
    assert len(ids) == len(set(ids)) >= 14
    assert any(h["expected"] for h in HYPOTHESES) and any(not h["expected"] for h in HYPOTHESES)


@pytest.mark.parametrize("hyp", HYPOTHESES, ids=[h["id"] for h in HYPOTHESES])
def test_hypothesis_outcome(kb, hyp):
    eng = make_engine(kb, hyp["context"])
    res = eng.backward_chain(hyp["target_fact"], hyp["target_value"])
    assert res["success"] is hyp["expected"], hyp["question"]
    if hyp.get("expected_rule"):
        assert res["rule_id"] == hyp["expected_rule"]
    for mf in hyp.get("expected_missing", []):
        assert mf in res["missing_facts"]


@pytest.mark.parametrize("hyp", [h for h in HYPOTHESES if h["expected"]], ids=lambda h: h["id"])
def test_proven_hypotheses_agree_with_forward_chaining(kb, hyp):
    """Backward and forward chaining must reach the same conclusion from the same facts."""
    fwd = make_engine(kb, hyp["context"])
    fwd.forward_chain()
    assert fwd.working_memory.get_value(hyp["target_fact"]) == hyp["target_value"]


def test_backward_chaining_checks_values_not_just_presence(kb):
    """Regression: '<=' antecedents used to pass whenever the fact merely existed."""
    eng = make_engine(kb, {"pointing_accuracy_requirement_deg": 5.0})
    res = eng.backward_chain("adcs_actuator_type", "3_axis_reaction_wheel_cluster")
    assert res["success"] is False
    # 5.0 deg legitimately proves the magnetorquer answer instead
    assert eng.backward_chain("adcs_actuator_type", "3_axis_magnetorquers")["success"] is True


def test_proof_tree_structure_for_multi_hop_goal(kb):
    eng = make_engine(kb, {"payload_type": "synthetic_aperture_radar_sar"})
    res = eng.backward_chain("solar_panel_type", "deployable_panels")
    assert res["success"] and res["rule_id"] == "RULE_PWR_001"
    sub = res["subproofs"][0]["proof"]
    assert sub["target_fact"] == "peak_power_requirement_w"
    assert sub["rule_id"] == "RULE_PL_004"
    assert sub["subproofs"][0]["proof"]["source"] == "working_memory"


def test_contradiction_reports_actual_value_and_no_false_missing(kb):
    eng = make_engine(kb, {"deorbit_regulation_compliant": False})
    res = eng.backward_chain("deorbit_regulation_compliant", True)
    assert res["success"] is False
    assert res["source"] == "working_memory_contradiction"
    assert res["proven_value"] is False


def test_existence_goal_without_value(kb):
    eng = make_engine(kb, {"payload_type": "synthetic_aperture_radar_sar"})
    assert eng.backward_chain("min_form_factor")["success"] is True
    assert make_engine(kb, {}).backward_chain("min_form_factor")["success"] is False


def test_circular_goal_terminates(kb):
    eng = make_engine(kb, {})
    res = eng.backward_chain("min_form_factor", "6U", max_depth=0)
    assert res["success"] is False


def test_backward_chain_does_not_mutate_working_memory(kb):
    eng = make_engine(kb, {"payload_type": "synthetic_aperture_radar_sar"})
    before = eng.working_memory.to_dict()
    eng.backward_chain("solar_panel_type", "deployable_panels")
    assert eng.working_memory.to_dict() == before
