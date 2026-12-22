"""H-3: Hard / edge cases - thresholds, boundaries, degenerate input, engine robustness, NLP corner cases."""

import pytest
from expert_system.engine import InferenceEngine, WorkingMemory, evaluate_formula
from expert_system.knowledge import Action, Condition, KnowledgeBase, Rule
from expert_system.nlp_interface import NaturalLanguageInterface
from expert_system.scenarios import EDGE_CASES


@pytest.fixture(scope="module")
def kb():
    return KnowledgeBase("knowledge_base/facts.json", "knowledge_base/rules.json")


@pytest.fixture(scope="module")
def nlp():
    return NaturalLanguageInterface()


def run(kb, facts, **kw):
    eng = InferenceEngine(kb)
    for k, v in facts.items():
        eng.working_memory.set(k, v)
    return eng, eng.forward_chain(**kw)


@pytest.mark.parametrize("case", EDGE_CASES, ids=[c["name"] for c in EDGE_CASES])
def test_edge_case(kb, case):
    eng, summary = run(kb, case["facts"])
    assert summary["quiescence_reached"] is True
    for fact, expected in case["expected"].items():
        assert eng.working_memory.get_value(fact) == expected, fact
    for fact in case["absent"]:
        assert not eng.working_memory.has(fact), f"{fact} should not be derived"


def test_battery_sizing_is_numeric_and_positive(kb):
    eng, _ = run(kb, {"orbit_altitude_km": 500, "orbit_type": "leo", "average_power_consumption_w": 10})
    cap = eng.working_memory.get_value("min_battery_capacity_wh")
    # 10 W * 0.378 * 1.58 h / (0.3 * 0.9) ~ 22 Wh
    assert isinstance(cap, float) and 20 < cap < 24


@pytest.mark.parametrize("pointing", [0.01, 0.1, 0.1001, 0.5, 1.0, 1.0001, 3, 5.0, 5.0001, 7, 10.0, 10.0001, 90])
def test_every_pointing_value_gets_exactly_one_adcs_tier(kb, pointing):
    """Regression: (0.1, 1.0] and (5, 10] previously fell through every ADCS rule."""
    eng, _ = run(kb, {"pointing_accuracy_requirement_deg": pointing})
    tiers = {"RULE_ADC_001", "RULE_ADC_015", "RULE_ADC_002", "RULE_ADC_016", "RULE_ADC_003"}
    assert len(tiers & set(eng.fired_rules)) == 1, f"{pointing}: {tiers & set(eng.fired_rules)}"


@pytest.mark.parametrize("peak", [0.1, 14.99, 15, 30, 59.99, 60, 500])
def test_every_power_level_gets_exactly_one_bus_voltage_rule(kb, peak):
    eng, _ = run(kb, {"peak_power_requirement_w": peak})
    assert len({"RULE_PWR_005", "RULE_PWR_006", "RULE_PWR_007"} & set(eng.fired_rules)) == 1


@pytest.mark.parametrize("volume", [0, 1, 499, 500, 9999, 10000, 99999, 100000, 10**7])
def test_every_data_volume_gets_a_downlink_band(kb, volume):
    eng, _ = run(kb, {"daily_data_volume_mb": volume})
    assert eng.working_memory.get_value("recommended_comm_downlink_band") in {"UHF", "S_Band", "X_Band", "Optical_Laser"}


@pytest.mark.parametrize("alt", [200, 349, 350, 399, 400, 500, 600, 601, 650, 651, 799, 800, 1500])
def test_every_altitude_has_a_disposal_verdict_and_radiation_class(kb, alt):
    eng, _ = run(kb, {"orbit_altitude_km": alt, "orbit_type": "leo", "has_propulsion_system": False, "has_drag_sail": False})
    assert eng.working_memory.get_value("deorbit_regulation_compliant") in (True, False)
    assert eng.working_memory.get_value("radiation_environment") in ("low_leo_benign", "high_radiation_hazard")


def test_forward_chain_is_deterministic(kb):
    facts = {"payload_type": "earth_obs_optical_rgb", "orbit_altitude_km": 500, "orbit_type": "sso",
             "form_factor": "6U", "mission_organization_type": "commercial", "pointing_accuracy_requirement_deg": 0.08,
             "has_propulsion_system": False, "has_drag_sail": False}
    a, _ = run(kb, facts)
    b, _ = run(kb, facts)
    assert a.fired_rules == b.fired_rules
    assert a.working_memory.to_dict() == b.working_memory.to_dict()


def test_rerunning_forward_chain_is_idempotent(kb):
    eng, _ = run(kb, {"orbit_altitude_km": 750, "has_propulsion_system": False, "has_drag_sail": False})
    first = eng.working_memory.to_dict()
    eng.forward_chain()
    assert eng.working_memory.to_dict() == first


def test_max_iterations_zero_and_one(kb):
    eng, summary = run(kb, {"orbit_altitude_km": 750, "has_propulsion_system": False, "has_drag_sail": False},
                       max_iterations=0)
    assert summary["fired_count"] == 0 and summary["quiescence_reached"] is False  # no UnboundLocalError
    eng2, summary2 = run(kb, {"orbit_altitude_km": 750, "has_propulsion_system": False, "has_drag_sail": False},
                         max_iterations=1)
    assert summary2["fired_count"] == 1 and summary2["quiescence_reached"] is False


def test_defaults_do_not_override_user_status(kb):
    eng, _ = run(kb, {"mission_status": "decommissioned"})
    assert eng.working_memory.get_value("mission_status") == "decommissioned"
    eng2, _ = run(kb, {}, apply_defaults=False)
    assert not eng2.working_memory.has("mission_status")
    assert eng2.fired_rules == []


def test_reset_clears_everything(kb):
    eng, _ = run(kb, {"orbit_altitude_km": 750, "has_propulsion_system": False, "has_drag_sail": False})
    eng.reset()
    assert eng.working_memory.to_dict() == {} and eng.trace == [] and eng.fired_rules == []


def test_working_memory_clone_is_independent():
    wm = WorkingMemory()
    wm.set("a", 1)
    clone = wm.clone()
    clone.set("a", 2)
    assert wm.get_value("a") == 1


def test_formula_safety_and_errors():
    wm = WorkingMemory()
    wm.set("x", 4)
    assert evaluate_formula("sqrt(x) + 1", wm) == 3
    for bad in ["__import__('os').system('echo hi')", "x.real", "open('f')", "x if x else 1"]:
        with pytest.raises(ValueError):
            evaluate_formula(bad, wm)
    with pytest.raises(ValueError):
        evaluate_formula("missing + 1", wm)


def test_formula_error_is_skipped_not_fatal():
    kb = KnowledgeBase()
    kb.rules = {"R": Rule("R", "r", "t", 50, [Condition("a", "==", 1)],
                          [Action("out", {"formula": "1/0"}, "t"), Action("ok", "yes", "t")], "r")}
    eng = InferenceEngine(kb)
    eng.working_memory.set("a", 1)
    summary = eng.forward_chain()
    assert eng.working_memory.get_value("ok") == "yes" and not eng.working_memory.has("out")
    assert summary["errors"][0]["fact_name"] == "out"


def test_overwrite_protection_unit():
    kb = KnowledgeBase()
    hi = Rule("HI", "hi", "t", 90, [Condition("a", "==", 1)], [Action("out", "high", "t")], "r")
    lo = Rule("LO", "lo", "t", 10, [Condition("a", "==", 1)], [Action("out", "low", "t")], "r")
    kb.rules = {"LO": lo, "HI": hi}
    eng = InferenceEngine(kb)
    eng.working_memory.set("a", 1)
    eng.forward_chain()
    assert eng.working_memory.get_value("out") == "high"
    assert eng.trace[1].suppressed_actions[0]["fact_name"] == "out"


def test_condition_operator_edge_cases():
    assert Condition("x", ">", 1).evaluate("abc") is False       # non-numeric -> False, no exception
    assert Condition("x", "==", 0).evaluate(0) is True            # zero is a real value
    assert Condition("x", "==", False).evaluate(False) is True
    assert Condition("x", "!=", "a").evaluate(None) is False      # absent facts never satisfy a condition
    assert Condition("x", "in", ["a"]).evaluate("a") is True
    assert Condition("x", "bogus", 1).evaluate(1) is False


# ---------------------------- NLP edge cases ----------------------------
@pytest.mark.parametrize("text", ["", "   ", "hello there", "!!!???", "a" * 5000])
def test_nlp_degenerate_input_never_crashes(nlp, text):
    facts = nlp.extract_facts(text)
    assert facts == {"mission_status": "in_design"}
    resp = nlp.generate_response(text, {})
    assert resp["ready_to_infer"] is False and len(resp["missing_parameters"]) == 5


@pytest.mark.parametrize("text,expected", [
    ("a mission lasting 2.5 years", 2.5),             # was parsed as 5.0
    ("a 3-year mission", 3.0),                         # hyphenated
    ("a 6 month demo", 0.5),
    ("a 18 months flight", 1.5),
    ("expected life of 1.5 yrs", 1.5),
])
def test_nlp_duration_variants(nlp, text, expected):
    assert nlp.extract_facts(text)["mission_duration_years"] == expected


@pytest.mark.parametrize("text,alt", [("orbit at 500km", 500.0), ("flying at 1,200 km", 1200.0),
                                       ("a 5000 kilometers orbit", 5000.0), ("550-km SSO", 550.0)])
def test_nlp_altitude_variants(nlp, text, alt):
    assert nlp.extract_facts(text)["orbit_altitude_km"] == alt


def test_nlp_ignores_two_digit_km_and_does_not_confuse_units(nlp):
    assert "orbit_altitude_km" not in nlp.extract_facts("a 50 km ground track")


@pytest.mark.parametrize("text,ff", [("0.5U cubesat", "0.5U"), ("1.5U cubesat", "1.5U"), ("16U cubesat", "16U"),
                                      ("27 U cubesat", "27U"), ("12U deep space", "12U")])
def test_nlp_form_factor_variants(nlp, text, ff):
    assert nlp.extract_facts(text)["form_factor"] == ff


def test_nlp_radiation_hardening_is_not_a_dosimeter_payload(nlp):
    facts = nlp.extract_facts("12U lunar CubeSat with propulsion and radiation hardening")
    assert "payload_type" not in facts and facts["orbit_type"] == "lunar_orbit"


def test_nlp_solar_cell_is_not_a_biology_payload(nlp):
    assert "payload_type" not in nlp.extract_facts("triple junction solar cell efficiency study")


def test_nlp_propulsion_negation(nlp):
    assert nlp.extract_facts("a cubesat without propulsion")["has_propulsion_system"] is False
    assert nlp.extract_facts("a cubesat with propulsion")["has_propulsion_system"] is True
    assert nlp.extract_facts("no drag sail")["has_drag_sail"] is False


def test_nlp_pointing_and_data_volume(nlp):
    f = nlp.extract_facts("needs 0.05 degree pointing and 15 GB per day of imagery")
    assert f["pointing_accuracy_requirement_deg"] == 0.05
    assert f["daily_data_volume_mb"] == 15000.0
    assert nlp.extract_facts("500 MB/day telemetry")["daily_data_volume_mb"] == 500.0
    assert nlp.extract_facts("pointing accuracy of 0.5 deg")["pointing_accuracy_requirement_deg"] == 0.5


def test_nlp_later_message_overrides_earlier_value(nlp):
    r1 = nlp.generate_response("orbit at 500 km", {})
    r2 = nlp.generate_response("actually make that 700 km", r1["all_facts"])
    assert r2["all_facts"]["orbit_altitude_km"] == 700.0


def test_nlp_conflicting_orgs_first_pattern_wins_deterministically(nlp):
    f = nlp.extract_facts("a university and commercial partnership")
    assert f["mission_organization_type"] == "university"


def test_nlp_iss_shortcut(nlp):
    f = nlp.extract_facts("deployed from the ISS")
    assert f["orbit_altitude_km"] == 400.0 and f["orbit_inclination_deg"] == 51.6


def test_nlp_to_engine_end_to_end(nlp, kb):
    r = nlp.generate_response(
        "Commercial 6U optical camera CubeSat at 750 km sun-synchronous orbit for 3 years, no propulsion, no drag sail", {})
    eng = InferenceEngine(kb)
    for k, v in r["all_facts"].items():
        eng.working_memory.set(k, v)
    eng.forward_chain()
    assert eng.working_memory.get_value("deorbit_regulation_compliant") is False
