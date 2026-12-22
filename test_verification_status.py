"""
Status classification and overall-assessment semantics: what PASS / WARNING / FAIL / NOT EVALUATED / NOT APPLICABLE
mean, and that the overall wording can never be read as a certification.
"""

import json

import pytest

from expert_system.verification.models import (
    InputValue, Provenance, Severity, Status, VerificationReport, VerificationResult, Basis)
from expert_system.verification.evaluators import _margin_outcome
from expert_system.verification_scenarios import VERIFICATION_SCENARIOS
from vhelpers import CATALOG, FAIL, NA, NE, PASS, WARN, V1_NAME, V2_NAME, V3_NAME, statuses, v2, verify


def result(status, verification_id="VER-TST-001"):
    return VerificationResult(
        verification_id=verification_id, title="t", subsystem="MSN", subsystem_name="Mission architecture", category="c",
        requirement="r", input_parameters=[], expected_condition="e", actual_value=None, status=status, rationale="x",
        severity=Severity.MEDIUM, corrective_action="a", assumptions=[], reference=None, basis=Basis.CONSISTENCY_CHECK)


def report(*statuses_):
    return VerificationReport([result(s, f"VER-TST-{i:03d}") for i, s in enumerate(statuses_)], [], [], [], "t")


# ------------------------------------------------------------------ margin classification
@pytest.mark.parametrize("capability, demand, expected", [
    (100.0, 100.0, Status.WARNING),      # zero margin: meets the demand but is inside the screening band
    (99.999, 100.0, Status.FAIL),        # any deficit
    (109.9, 100.0, Status.WARNING),      # just under the 10 % screening margin
    (110.0, 100.0, Status.PASS),         # exactly the screening margin
    (250.0, 100.0, Status.PASS),
    (0.0, 100.0, Status.FAIL),
    (5.0, 0.0, Status.PASS),             # zero demand is always met
])
def test_margin_classification(capability, demand, expected):
    st, _, _ = _margin_outcome(capability, demand, 0.10, "x", "W", "cap", "dem")
    assert st == expected


def test_margin_message_states_the_numbers_it_used():
    _, m, text = _margin_outcome(90.0, 100.0, 0.10, "power", "W", "Capability", "demand")
    assert m == pytest.approx(-0.10)
    assert "90" in text and "100" in text and "deficit" in text


# ------------------------------------------------------------------ meaning of each status
def test_fail_means_a_constraint_is_demonstrably_violated_and_warning_means_screening_or_margin():
    rep = verify(v2(adcs_pointing_capability_deg=0.5))
    assert rep.get("VER-ADC-001").status == Status.FAIL                       # user requirement vs capability: demonstrable
    rep2 = verify(v2(adcs_pointing_capability_deg=0.5, pointing_accuracy_requirement_deg=1.0))
    assert rep2.get("VER-ANT-002").status == Status.WARNING                   # screening criterion only
    assert rep2.get("VER-ANT-002").basis == Basis.SCREENING_CRITERION


def test_screening_criteria_can_warn_but_never_fail():
    """A heuristic must never be reported as a demonstrated violation."""
    for facts in (v2(), v2(adcs_pointing_capability_deg=50.0, pointing_accuracy_requirement_deg=60.0, sar_swath_width_km=300.0,
                           sar_thermal_mass_j_per_k=1.0, onboard_storage_gb=0.01)):
        rep = verify(facts)
        for r in rep.results:
            if r.basis == Basis.SCREENING_CRITERION and r.status == Status.FAIL:
                # allowed only where the evaluator proves a hard impossibility (storage overflow, no mass margin)
                assert r.verification_id in ("VER-DAT-001", "VER-MAS-002"), r.verification_id


def test_not_applicable_is_distinct_from_not_evaluated():
    rep = verify(v2(payload_type="earth_obs_optical_rgb", mission_type="earth_observation"))
    assert rep.get("VER-SAR-001").status == Status.NOT_APPLICABLE
    rep2 = verify({}, run_inference=False)
    assert rep2.get("VER-SAR-001").status == Status.NOT_EVALUATED


def test_not_applicable_checks_are_excluded_from_the_coverage_denominator():
    rep = verify(v2(payload_type="earth_obs_optical_rgb", mission_type="earth_observation"))
    assert rep.applicable_count == len(rep.results) - rep.counts["NOT APPLICABLE"]
    assert rep.evaluated_count == rep.counts["PASS"] + rep.counts["WARNING"] + rep.counts["FAIL"]
    assert 0.0 <= rep.coverage_fraction <= 1.0


def test_counts_cover_every_check_exactly_once():
    for name, sc in VERIFICATION_SCENARIOS.items():
        rep = verify(sc["facts"])
        assert sum(rep.counts.values()) == len(rep.results) == len(CATALOG.checks), name


def test_every_status_value_exists_and_has_the_required_wording():
    assert [s.value for s in Status] == ["PASS", "WARNING", "FAIL", "NOT EVALUATED", "NOT APPLICABLE"]


# ------------------------------------------------------------------ overall assessment wording
@pytest.mark.parametrize("statuses_, expected", [
    ((Status.PASS, Status.FAIL), "INCONSISTENCIES FOUND"),
    ((Status.FAIL, Status.WARNING, Status.NOT_EVALUATED), "INCONSISTENCIES FOUND"),
    ((Status.PASS, Status.WARNING), "ATTENTION REQUIRED"),
    ((Status.WARNING, Status.NOT_EVALUATED), "ATTENTION REQUIRED"),
    ((Status.PASS, Status.NOT_EVALUATED), "NO ISSUES IN EVALUATED SCOPE - INCOMPLETE"),
    ((Status.PASS, Status.PASS, Status.NOT_APPLICABLE), "NO ISSUES IN EVALUATED SCOPE"),
    ((Status.NOT_APPLICABLE,), "NOTHING EVALUATED"),
    ((), "NOTHING EVALUATED"),
])
def test_overall_assessment_precedence(statuses_, expected):
    assert report(*statuses_).overall_assessment == expected


def test_overall_assessment_never_uses_certification_language():
    forbidden = ("pass", "approved", "certified", "qualified", "feasible", "compliant", "ready", "success", "valid")
    for combo in ([Status.PASS], [Status.FAIL], [Status.WARNING], [Status.NOT_EVALUATED], [Status.PASS, Status.NOT_EVALUATED], []):
        text = report(*combo).overall_assessment.lower()
        for word in forbidden:
            assert word not in text, (combo, text)


def test_scenario_overall_assessments():
    names = list(VERIFICATION_SCENARIOS)
    assert verify(VERIFICATION_SCENARIOS[names[2]]["facts"]).overall_assessment == "INCONSISTENCIES FOUND"
    assert verify(VERIFICATION_SCENARIOS[names[1]]["facts"]).overall_assessment == "ATTENTION REQUIRED"
    assert verify(VERIFICATION_SCENARIOS[names[0]]["facts"]).overall_assessment == "ATTENTION REQUIRED"


def test_a_run_with_only_passes_is_still_scoped_and_not_described_as_compliant():
    rep = report(Status.PASS, Status.PASS, Status.NOT_APPLICABLE)
    assert rep.overall_assessment == "NO ISSUES IN EVALUATED SCOPE"        # states a scope, not a verdict on the spacecraft
    assert "does not certify" in rep.scope_notice and "not that a spacecraft design is valid" in rep.scope_notice


# ------------------------------------------------------------------ scenarios carry their expected statuses
@pytest.mark.parametrize("name", list(VERIFICATION_SCENARIOS))
def test_every_demo_scenario_produces_the_statuses_it_declares(name):
    sc = VERIFICATION_SCENARIOS[name]
    got = statuses(verify(sc["facts"]))
    wrong = {k: (want, got[k]) for k, want in sc["expected"].items() if got[k] != want}
    assert not wrong, wrong


def test_v1_shows_missing_requirements_as_not_evaluated_not_as_assumed_values():
    rep = verify(VERIFICATION_SCENARIOS[V1_NAME]["facts"])
    assert rep.counts["NOT EVALUATED"] >= 30
    assert rep.counts["FAIL"] == 0
    assert len(rep.missing_requirements) >= 30


def test_v2_reports_no_failures_and_names_its_open_items():
    rep = verify(VERIFICATION_SCENARIOS[V2_NAME]["facts"])
    assert rep.counts["FAIL"] == 0
    open_items = {r.verification_id for r in rep.results if r.status in (Status.WARNING, Status.NOT_EVALUATED)}
    assert {"VER-COM-002", "VER-REG-001", "VER-REG-002", "VER-LIF-001", "VER-EOL-002"} <= open_items


def test_v3_failures_are_all_explained_with_a_rationale_and_a_corrective_action():
    rep = verify(VERIFICATION_SCENARIOS[V3_NAME]["facts"])
    fails = rep.by_status(Status.FAIL)
    assert len(fails) >= 14
    for r in fails:
        assert len(r.rationale) > 40 and r.corrective_action and not r.corrective_action.startswith("None")


def test_scenario_facts_are_not_mutated_by_verification():
    for sc in VERIFICATION_SCENARIOS.values():
        before = json.dumps(sc["facts"], sort_keys=True)
        verify(sc["facts"])
        assert json.dumps(sc["facts"], sort_keys=True) == before


def test_illustrative_scenarios_are_flagged_as_such():
    flags = [sc["illustrative"] for sc in VERIFICATION_SCENARIOS.values()]
    assert flags == [False, True, True]
    assert "not a real design" in list(VERIFICATION_SCENARIOS.values())[1]["description"].lower()


# ------------------------------------------------------------------ result fields and evidence labelling
def test_evidence_quality_names_non_user_inputs():
    r = result(Status.PASS)
    assert r.evidence_quality == "no inputs"
    r.input_parameters = [InputValue("a", 1, None, Provenance.USER_DECLARED)]
    assert r.evidence_quality == "user-declared inputs only" and not r.relies_on_non_user_inputs
    r.input_parameters.append(InputValue("b", 2, None, Provenance.RULE_DERIVED, "rule:RULE_X"))
    assert "rule_derived" in r.evidence_quality and r.relies_on_non_user_inputs


def test_results_depending_on_rule_estimates_say_so():
    rep = verify(v2(pointing_accuracy_requirement_deg=None))
    r = rep.get("VER-ADC-001")
    if r.status != Status.NOT_EVALUATED:
        assert r.relies_on_non_user_inputs


def test_severity_ordering():
    ranks = [s.rank for s in (Severity.INFO, Severity.LOW, Severity.MEDIUM, Severity.HIGH, Severity.CRITICAL)]
    assert ranks == sorted(ranks) and len(set(ranks)) == 5


def test_report_serialises_to_json_with_all_required_fields():
    d = verify(v2()).to_dict()
    json.dumps(d)                                        # must be JSON-serialisable
    required = {"verification_id", "subsystem", "category", "requirement", "input_parameters", "expected_condition",
                "actual_value", "status", "rationale", "severity", "corrective_action", "assumptions", "reference"}
    for rec in d["results"]:
        assert required <= set(rec)
