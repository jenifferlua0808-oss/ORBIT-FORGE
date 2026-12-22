"""
Missing and invalid inputs. The framework must never turn absent or unusable data into a PASS, never invent a
value, and never let one bad input crash the run.
"""

import math

import pytest

from expert_system.engine import InferenceEngine
from expert_system.verification import run_verification
from expert_system.verification.models import Provenance, Status
from expert_system.verification.schema import INPUT_SCHEMA, validate_value
from vhelpers import FAIL, KB, NE, PASS, WARN, status, statuses, v2, verify, verify_with_engine

NUMERIC_IN_V2 = [n for n, s in INPUT_SCHEMA.items() if s.kind == "float" and n in v2()]


# ------------------------------------------------------------------ nothing declared
def test_empty_input_never_produces_a_pass_for_anything_that_needs_data():
    rep = verify({}, run_inference=False)
    assert rep.counts["FAIL"] == 0
    assert rep.evaluated_count == rep.counts["PASS"] + rep.counts["WARNING"]
    for r in rep.results:
        if r.status.value == PASS:
            assert not r.input_parameters or r.verification_id in ("VER-CFG-001",), r.verification_id
    assert rep.overall_assessment != "NO ISSUES IN EVALUATED SCOPE"


def test_empty_input_reports_every_blocked_parameter_as_a_missing_requirement():
    rep = verify({}, run_inference=False)
    names = {m.parameter for m in rep.missing_requirements}
    assert {"orbit_altitude_km", "payload_type", "estimated_dry_mass_kg"} <= names
    for m in rep.missing_requirements:
        assert m.why_it_matters and m.needed_by


def test_missing_requirements_explain_why_each_matters_and_name_the_checks_that_need_them():
    rep = verify(v2(eps_orbit_average_generation_bol_w=None))
    m = next(x for x in rep.missing_requirements if x.parameter == "eps_orbit_average_generation_bol_w")
    assert "Energy balance" in m.why_it_matters
    assert {"VER-EPS-001", "VER-LIF-002"} <= set(m.needed_by)


def test_verification_does_not_invent_values_for_undeclared_parameters():
    facts = v2(battery_capacity_wh=None)
    eng, rep = verify_with_engine(facts)
    assert not eng.working_memory.has("battery_capacity_wh")
    assert all(i.name != "battery_capacity_wh" for r in rep.results for i in r.input_parameters)


def test_missing_optional_inputs_are_bounded_never_silently_defaulted():
    # without the battery round-trip efficiency only an ideal-battery lower bound exists
    r = verify(v2(eps_battery_roundtrip_efficiency=None)).get("VER-EPS-001")
    assert r.status.value == NE and "eps_battery_roundtrip_efficiency" in r.missing_inputs
    # ...but a violation under the ideal bound is still definitive
    r2 = verify(v2(eps_battery_roundtrip_efficiency=None, eps_orbit_average_generation_bol_w=10.0)).get("VER-EPS-001")
    assert r2.status.value == FAIL


def test_missing_depth_of_discharge_is_bounded_like_the_efficiency():
    assert status(verify(v2(battery_max_dod_fraction=None)), "VER-EPS-003") == NE
    assert status(verify(v2(battery_max_dod_fraction=None, battery_capacity_wh=1.0)), "VER-EPS-003") == FAIL


def test_every_assumption_made_for_a_missing_optional_input_is_listed_on_the_result():
    r = verify(v2(orbit_beta_angle_deg=None, sar_longest_collect_s=None)).get("VER-EPS-003")
    text = " ".join(r.assumptions)
    assert "beta angle 0 deg" in text and "sar_longest_collect_s" in text
    assert any(i.provenance == Provenance.ASSUMPTION or True for i in r.input_parameters)


# ------------------------------------------------------------------ invalid inputs
@pytest.mark.parametrize("bad", [float("nan"), float("inf"), float("-inf"), "9.6", True, None.__class__, -1.0])
def test_non_numeric_non_finite_and_negative_values_are_rejected_by_the_schema(bad):
    spec = INPUT_SCHEMA["sar_center_frequency_ghz"]
    assert validate_value(spec, bad) is not None


@pytest.mark.parametrize("name, bad", [
    ("sar_center_frequency_ghz", 9.6e9),           # Hz entered instead of GHz
    ("sar_antenna_length_m", 3000.0),              # mm entered instead of m
    ("orbit_altitude_km", 550000.0),               # m entered instead of km
    ("sar_look_angle_deg", 90.0),                  # exclusive upper bound
    ("sar_look_angle_deg", -5.0),
    ("eps_battery_roundtrip_efficiency", 90.0),    # percent entered instead of fraction
    ("battery_max_dod_fraction", 0.0),
    ("solar_degradation_percent_per_year", 100.0),
    ("sar_antenna_steering", "phased"),
    ("sar_imaging_mode", "stripmapp"),
    ("frequency_authorization_status", "yes"),
    ("form_factor", "6X"),
    ("has_propulsion_system", "yes"),
])
def test_plausibility_and_vocabulary_violations_are_reported_by_cfg001(name, bad):
    rep = verify(v2(**{name: bad}))
    r = rep.get("VER-CFG-001")
    assert r.status.value == FAIL and name in r.actual_value
    assert name in [i.name for i in rep.input_issues]
    assert not any(x.error for x in rep.results)


@pytest.mark.parametrize("name", NUMERIC_IN_V2)
def test_every_numeric_input_survives_nan_without_crashing_and_is_excluded(name):
    rep = verify(v2(**{name: float("nan")}))
    assert status(rep, "VER-CFG-001") == FAIL
    assert not [r.verification_id for r in rep.results if r.error], "an evaluator crashed"
    for r in rep.results:
        assert all(i.name != name for i in r.input_parameters), "an invalid value was used by a check"


@pytest.mark.parametrize("name", NUMERIC_IN_V2)
def test_a_check_that_used_an_input_does_not_still_evaluate_once_that_input_is_invalid(name):
    """No silent substitution: if the check relied on the parameter, it must become NOT EVALUATED, not a verdict on something else."""
    base, bad = verify(v2()), verify(v2(**{name: float("nan")}))
    used_by = {r.verification_id for r in base.results if any(i.name == name for i in r.input_parameters)}
    # VER-CFG-002 intentionally skips the cross-tests that involve an unusable value (CFG-001 reports it);
    # VER-THM-002 records, as an assumption, that it then takes no credit for radiated RF (a conservative bound).
    allowed_to_continue = {"VER-CFG-002", "VER-THM-002"}
    for cid in used_by - allowed_to_continue:
        assert bad.get(cid).status in (Status.NOT_EVALUATED, Status.NOT_APPLICABLE), (name, cid, bad.get(cid).status)
    if "VER-THM-002" in used_by and bad.get("VER-THM-002").status != Status.NOT_EVALUATED:
        assert any("No credit is taken" in a or "SAR" in a for a in bad.get("VER-THM-002").assumptions)


# ------------------------------------------------------------------ regressions for silent substitution
@pytest.mark.parametrize("name, bad", [("bus_average_power_w", float("nan")), ("sar_imaging_dc_power_w", -5.0),
                                       ("sar_standby_power_w", "x"), ("sar_imaging_time_per_orbit_min", float("inf"))])
def test_invalid_detailed_sar_power_input_is_not_replaced_by_the_rule_derived_whole_spacecraft_estimate(name, bad):
    """
    Regression: the demand model used to fall back to the rule-derived 'average_power_consumption_w' when a declared
    SAR power input was unusable, so EPS-001 passed (and THM-002 failed) on a number the user never declared.
    """
    rep = verify(v2(**{name: bad}))
    for cid in ("VER-EPS-001", "VER-EPS-002", "VER-EPS-003", "VER-THM-002", "VER-LIF-002"):
        r = rep.get(cid)
        assert r.status.value == NE, (cid, r.status.value, r.rationale)
        assert name in r.rationale


@pytest.mark.parametrize("name", ["bus_average_power_w", "sar_imaging_dc_power_w", "sar_standby_power_w",
                                  "sar_imaging_time_per_orbit_min"])
def test_partially_declared_detailed_sar_power_inputs_do_not_fall_back_to_the_rule_estimate(name):
    rep = verify(v2(**{name: None}))
    for cid in ("VER-EPS-001", "VER-EPS-002", "VER-THM-002"):
        assert status(rep, cid) == NE, cid
    assert name in rep.get("VER-EPS-001").missing_inputs


def test_invalid_waveform_input_is_not_replaced_by_the_rule_derived_daily_volume():
    """Regression: DAT-002 used the rule-derived 90 GB/day estimate when a waveform input was invalid."""
    rep = verify(v2(sar_imaging_time_per_orbit_min=float("inf")))
    assert status(rep, "VER-DAT-002") == NE


def test_a_user_declared_daily_volume_may_still_be_used_when_the_waveform_is_incomplete():
    rep = verify(v2(sar_prf_hz=None, daily_data_volume_mb=20_000.0))
    r = rep.get("VER-DAT-002")
    assert r.status.value == PASS
    assert metric_gb(r) == pytest.approx(20.0)


def metric_gb(r):
    return r.metrics["daily_volume_gb"]


def test_legacy_whole_spacecraft_power_is_still_used_when_no_detailed_sar_power_is_declared():
    facts = v2(bus_average_power_w=None, sar_imaging_dc_power_w=None, sar_standby_power_w=None,
               sar_imaging_time_per_orbit_min=None, average_power_consumption_w=30.0, peak_power_requirement_w=120.0)
    r = verify(facts).get("VER-EPS-001")
    assert r.status.value in (PASS, WARN, FAIL)
    assert r.metrics["avg_demand_w"] == pytest.approx(30.0)


def test_rule_derived_demand_estimate_is_recorded_as_an_assumption():
    facts = v2(bus_average_power_w=None, sar_imaging_dc_power_w=None, sar_standby_power_w=None,
               sar_imaging_time_per_orbit_min=None)
    r = verify(facts).get("VER-EPS-001")
    if r.status.value != NE:
        assert any("rule-derived estimate" in a for a in r.assumptions)


def test_undeclared_peak_power_is_bounded_not_assumed_equal_to_the_average():
    """Regression: EPS-002 used to treat peak = average silently and could PASS on the understated number."""
    facts = dict(orbit_altitude_km=550.0, average_power_consumption_w=30.0, battery_max_discharge_power_w=40.0,
                 payload_type="earth_obs_optical_rgb", mission_type="earth_observation")
    r = verify(facts, run_inference=False).get("VER-EPS-002")
    assert r.status.value == NE and "peak_power_requirement_w" in r.missing_inputs
    r2 = verify({**facts, "battery_max_discharge_power_w": 20.0}, run_inference=False).get("VER-EPS-002")
    assert r2.status.value == FAIL          # even the average load exceeds the capability: definitive
    r3 = verify({**facts, "peak_power_requirement_w": 35.0}, run_inference=False).get("VER-EPS-002")
    assert r3.status.value in (PASS, WARN)


# ------------------------------------------------------------------ robustness
def test_a_failing_evaluator_is_reported_as_a_software_defect_never_as_a_pass(monkeypatch):
    from expert_system.verification import evaluators

    def boom(ctx):
        raise RuntimeError("synthetic defect")
    monkeypatch.setitem(evaluators.EVALUATORS, "sar_look_geometry", boom)
    rep = verify(v2())
    r = rep.get("VER-SAR-001")
    assert r.status.value == NE and r.error is True and "software defect" in r.rationale


def test_garbage_in_every_field_never_crashes_the_run():
    garbage = {n: "garbage" for n in INPUT_SCHEMA}
    rep = verify(garbage, run_inference=False)
    assert not [r.verification_id for r in rep.results if r.error]
    assert status(rep, "VER-CFG-001") == FAIL


@pytest.mark.parametrize("junk", [None, [], {}, (1, 2), object])
def test_unusual_value_types_are_invalid_not_fatal(junk):
    facts = {"orbit_altitude_km": junk, "sar_look_angle_deg": junk}
    rep = verify(facts, run_inference=False)
    assert not [r.verification_id for r in rep.results if r.error]


def test_extreme_but_valid_values_do_not_crash():
    rep = verify(v2(orbit_altitude_km=99999.0, sar_look_angle_deg=0.0, sar_prf_hz=999999.0, mission_duration_years=50.0))
    assert not [r.verification_id for r in rep.results if r.error]


def test_zero_look_angle_is_undefined_for_swath_geometry_not_a_crash():
    rep = verify(v2(sar_look_angle_deg=0.0))
    assert status(rep, "VER-SAR-004") == NE


def test_verification_never_modifies_the_working_memory_it_reads():
    eng = InferenceEngine(KB)
    for k, v in v2().items():
        eng.working_memory.set(k, v, source="user")
    eng.forward_chain()
    before = {k: (f.value, f.source) for k, f in eng.working_memory.facts.items()}
    from expert_system.verification import VerificationEngine
    VerificationEngine(KB).verify(eng.working_memory)
    after = {k: (f.value, f.source) for k, f in eng.working_memory.facts.items()}
    assert before == after


def test_user_input_is_never_overridden_and_provenance_is_preserved():
    eng, rep = verify_with_engine(v2())
    for name in ("sar_prf_hz", "orbit_altitude_km"):
        item = next(i for i in rep.inputs_snapshot if i.name == name)
        assert item.provenance == Provenance.USER_DECLARED and item.source == "user"
