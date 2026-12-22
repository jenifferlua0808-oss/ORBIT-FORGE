"""
Presentation-independent UI model: form parsing must never invent a value, every schema parameter must be
reachable from the form exactly once, and filtering must be exact.
"""

import math

import pytest

from expert_system.verification import ui_model as um
from expert_system.verification.models import Status
from expert_system.verification.schema import INPUT_SCHEMA
from vhelpers import FAIL, FIXED_NOW, KB, NE, V3_NAME, status, v2, verify
from expert_system.verification_scenarios import VERIFICATION_SCENARIOS


def test_every_schema_parameter_appears_on_the_form_exactly_once():
    names = um.grouped_names()
    assert len(names) == len(set(names))
    assert set(names) == set(INPUT_SCHEMA)


@pytest.mark.parametrize("raw", ["", "   ", "not declared", "Not Declared", None])
def test_blank_means_not_declared_for_every_widget_kind(raw):
    for spec in INPUT_SCHEMA.values():
        assert um.parse_raw(spec, raw) == (False, None), spec.name


def test_parse_form_drops_undeclared_parameters_and_never_fills_them_in():
    facts = um.parse_form({"orbit_altitude_km": "550", "sar_prf_hz": "", "has_drag_sail": "not declared", "unknown_name": "1"})
    assert facts == {"orbit_altitude_km": 550.0}


def test_numbers_accept_thousands_separators_and_surrounding_whitespace():
    spec = INPUT_SCHEMA["onboard_storage_gb"]
    assert um.parse_raw(spec, " 1,024 ") == (True, 1024.0)


def test_unparseable_numeric_text_is_kept_so_the_validator_reports_it_not_silently_dropped():
    spec = INPUT_SCHEMA["sar_prf_hz"]
    assert um.parse_raw(spec, "5.5k") == (True, "5.5k")
    rep = verify({"sar_prf_hz": "5.5k"}, run_inference=False)
    assert status(rep, "VER-CFG-001") == FAIL


@pytest.mark.parametrize("text, value", [("yes", True), ("TRUE", True), ("no", False), ("false", False)])
def test_booleans(text, value):
    assert um.parse_raw(INPUT_SCHEMA["has_propulsion_system"], text) == (True, value)


def test_unrecognised_boolean_text_is_kept_for_validation():
    assert um.parse_raw(INPUT_SCHEMA["has_propulsion_system"], "maybe") == (True, "maybe")


def test_widget_value_round_trips_through_the_parser():
    facts = v2()
    raw = {n: um.to_widget_value(INPUT_SCHEMA[n], v) for n, v in facts.items() if n in INPUT_SCHEMA}
    back = um.parse_form(raw)
    for n, v in facts.items():
        if n not in INPUT_SCHEMA:
            continue
        if isinstance(v, (int, float)) and not isinstance(v, bool):
            assert back[n] == pytest.approx(float(v)), n
        else:
            assert back[n] == v, n


def test_undeclared_values_prefill_as_blank_never_as_a_default():
    for spec in INPUT_SCHEMA.values():
        blank = um.to_widget_value(spec, None)
        assert blank in ("", um.NOT_DECLARED_LABEL)


def test_widget_kinds_and_choices_are_consistent():
    for spec in INPUT_SCHEMA.values():
        kind = um.widget_kind(spec)
        assert kind in ("number", "bool", "text", "choice")
        if kind == "choice":
            assert um.choices_for(spec), spec.name
        assert spec.description in um.label_for(spec)


# ------------------------------------------------------------------ filtering
@pytest.fixture(scope="module")
def results():
    return verify(VERIFICATION_SCENARIOS[V3_NAME]["facts"]).results


def test_no_selection_shows_everything(results):
    assert um.filter_results(results) == results


def test_filter_by_status_subsystem_severity_and_text(results):
    fails = um.filter_results(results, statuses=["FAIL"])
    assert fails and all(r.status == Status.FAIL for r in fails)
    sar = um.filter_results(results, subsystems=["SAR"])
    assert sar and all(r.subsystem == "SAR" for r in sar)
    crit = um.filter_results(results, severities=["CRITICAL"])
    assert all(r.severity.value == "CRITICAL" for r in crit)
    hit = um.filter_results(results, text="  prf  ")
    assert hit and all("prf" in " ".join((r.verification_id, r.title, r.requirement, r.rationale)).lower() for r in hit)


def test_filters_combine_with_and(results):
    both = um.filter_results(results, statuses=["FAIL"], subsystems=["EPS"])
    assert all(r.status == Status.FAIL and r.subsystem == "EPS" for r in both)
    assert len(both) <= len(um.filter_results(results, statuses=["FAIL"]))


def test_filter_with_no_match_is_empty(results):
    assert um.filter_results(results, text="zzzz-no-such-text") == []


def test_results_table_has_one_row_per_result_with_status_as_text(results):
    rows = um.results_table(results)
    assert len(rows) == len(results)
    assert {r["Status"] for r in rows} <= {s.value for s in Status}
    assert all(r["ID"].startswith("VER-") for r in rows)


def test_record_markdown_contains_every_required_field(results):
    md = um.record_markdown(results[0])
    for field in ("Requirement / constraint", "Expected condition", "Actual value", "Status", "Severity",
                  "Rationale", "Recommended corrective action", "Input parameters", "Assumptions", "Reference"):
        assert field in md


def test_a_software_defect_is_labelled_as_such_in_the_record(monkeypatch):
    from expert_system.verification import evaluators
    monkeypatch.setitem(evaluators.EVALUATORS, "sar_look_geometry", lambda ctx: 1 / 0)
    r = verify(v2()).get("VER-SAR-001")
    assert "SOFTWARE DEFECT" in um.record_markdown(r)


def test_option_lists_are_complete():
    assert um.status_options() == [s.value for s in Status]
    assert um.severity_options()[0] == "CRITICAL" and um.severity_options()[-1] == "INFO"
    assert len(um.subsystem_options()) == 16
