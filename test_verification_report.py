"""
Assessment report: the required sections exist, in all three output formats, and the report states its limits.
"""

import json
import re

import pytest

from expert_system.engine import InferenceEngine
from expert_system.verification import run_verification
from expert_system.verification.models import CONSISTENCY_CLASSES, SAR_ASPECTS, SCOPE_NOTICE, Status
from expert_system.verification.render import (
    chart_page, margin_chart_svg, prf_window_svg, status_chart_svg, to_html, to_markdown)
from expert_system.verification.report import STATUS_ORDER, build_assessment
from expert_system.verification_scenarios import VERIFICATION_SCENARIOS
from vhelpers import FIXED_NOW, KB, V1_NAME, V2_NAME, V3_NAME, v2

SECTIONS = ["Mission Overview", "Mission Configuration", "Engineering Verification", "System-Level Consistency",
            "Engineering Constraints", "SAR-Specific Analysis", "Risks and Recommendations", "Verification Summary"]


def assess(facts, **kw):
    eng, rep = run_verification(facts, KB, now=FIXED_NOW)
    return build_assessment(eng.working_memory, rep, **kw)


@pytest.fixture(scope="module")
def a2():
    return assess(v2(mission_objective="Demonstration SAR imaging"))


@pytest.fixture(scope="module")
def a3():
    return assess(VERIFICATION_SCENARIOS[V3_NAME]["facts"])


@pytest.fixture(scope="module")
def a1():
    return assess(VERIFICATION_SCENARIOS[V1_NAME]["facts"])


# ------------------------------------------------------------------ structure
def test_html_report_contains_every_required_section_in_order(a2):
    html = to_html(a2)
    positions = [html.index(s) for s in SECTIONS]
    assert positions == sorted(positions)


def test_markdown_report_contains_every_required_section_in_order(a2):
    md = to_markdown(a2)
    positions = [md.index(s) for s in SECTIONS]
    assert positions == sorted(positions)


def test_engineering_verification_section_separates_all_five_status_groups(a2):
    groups = a2.verification_groups()
    assert list(groups) == list(STATUS_ORDER)
    assert sum(len(v) for v in groups.values()) == len(a2.results)
    md = to_markdown(a2)
    for label in ("Passed", "Warning", "Failed", "Not evaluated", "Missing requirements"):
        assert label.lower() in md.lower()


def test_system_level_consistency_has_the_four_required_classes(a2):
    assert list(a2.consistency) == list(CONSISTENCY_CLASSES)
    for key, results in a2.consistency.items():
        assert results, key


def test_constraints_cover_the_eight_required_groups(a2):
    for group in ("Mass", "Power", "Thermal", "Communications", "Data handling", "Propulsion", "Orbit", "Deployment"):
        assert a2.constraints[group], group


def test_sar_section_has_the_six_required_aspects_and_key_figures(a2):
    assert a2.sar_applicable is True
    assert list(a2.sar_aspects) == list(SAR_ASPECTS)
    labels = {k.label for k in a2.sar_figures}
    assert any("data rate" in l.lower() for l in labels)
    assert any("prf" in l.lower() for l in labels)


def test_sar_figures_are_traced_to_the_check_that_produced_them(a2):
    for k in a2.sar_figures:
        assert k.verification_id.startswith("VER-")
        assert a2.report.get(k.verification_id) is not None


def test_sar_section_is_marked_not_applicable_for_a_non_sar_mission():
    a = assess(v2(payload_type="earth_obs_optical_rgb", mission_type="earth_observation"))
    assert a.sar_applicable is False
    assert "not" in a.sar_note.lower()


def test_objective_is_reported_only_when_the_user_declared_it(a2):
    assert a2.objective == "Demonstration SAR imaging"
    assert assess(v2()).objective is None


# ------------------------------------------------------------------ risks and recommendations
def test_critical_risks_are_exactly_the_failed_checks_most_severe_first(a3):
    failed = {r.verification_id for r in a3.results if r.status == Status.FAIL}
    assert {r.verification_id for r in a3.critical_risks} == failed
    ranks = [r.severity.rank for r in a3.critical_risks]
    assert ranks == sorted(ranks, reverse=True)


def test_next_steps_are_prioritised_and_traceable(a3):
    assert a3.next_steps
    assert [n.priority for n in a3.next_steps] == sorted(n.priority for n in a3.next_steps)
    ids = {r.verification_id for r in a3.results}
    for n in a3.next_steps:
        assert set(n.verification_ids) <= ids


def test_uncertainties_distinguish_assumptions_estimates_and_screening_criteria(a2):
    kinds = {u.kind.lower() for u in a2.uncertainties}
    assert kinds, "no uncertainties listed"
    assert any("assum" in k for k in kinds)


def test_incomplete_input_is_called_out_in_the_summary(a1):
    assert a1.summary["overall_assessment"] in ("ATTENTION REQUIRED", "NO ISSUES IN EVALUATED SCOPE - INCOMPLETE")
    assert a1.summary["coverage_percent"] < 50
    assert a1.summary["missing_requirements"] > 30


# ------------------------------------------------------------------ engineering integrity of the wording
INTEGRITY_FORBIDDEN = [r"\bflight[- ]ready\b", r"\bflight[- ]qualified\b", r"\bcertified\b", r"\bapproved for\b",
                       r"\bmeets all requirements\b", r"\bdesign is feasible\b", r"\bis compliant with\b"]


@pytest.mark.parametrize("name", list(VERIFICATION_SCENARIOS))
def test_reports_never_affirm_certification_or_flight_readiness(name):
    a = assess(VERIFICATION_SCENARIOS[name]["facts"])
    for text in (to_html(a), to_markdown(a), json.dumps(a.to_dict(), default=str)):
        plain = re.sub(r"<[^>]+>", " ", text).lower()
        for pattern in INTEGRITY_FORBIDDEN:
            for m in re.finditer(pattern, plain):
                window = plain[max(0, m.start() - 80): m.end() + 20]
                assert any(neg in window for neg in ("not ", "no ", "never", "nor", "neither", "without")), (pattern, window)


@pytest.mark.parametrize("fmt", [to_html, to_markdown])
def test_scope_notice_and_not_modelled_list_are_in_every_report(a2, fmt):
    text = fmt(a2)
    assert "does not certify" in text
    assert "NOT modelled" in text or "not modelled" in text.lower()
    assert "frequency-allocation" in text.lower() or "allocation" in text.lower()


def test_json_report_embeds_the_scope_notice_and_every_check_record(a2):
    d = a2.to_dict()
    assert d["scope_notice"] == SCOPE_NOTICE
    assert len(d["verification_records"]) == len(a2.results)
    assert d["verification_summary"]["statement"].startswith("This is a preliminary")


def test_report_lists_assumptions_and_provenance_for_inputs(a2):
    md = to_markdown(a2)
    assert "RULE-DERIVED" in md.upper() or "rule-derived" in md
    assert "declared" in md.lower()


def test_html_report_escapes_user_supplied_text():
    a = assess(v2(mission_objective="<script>alert(1)</script> & more"))
    html = to_html(a)
    assert "<script>alert(1)</script>" not in html
    assert "&lt;script&gt;" in html


def test_html_report_is_self_contained_and_supports_both_themes(a2):
    for theme in ("light", "dark", "auto"):
        html = to_html(a2, theme=theme)
        assert "<html" in html and "</html>" in html
        assert "http://" not in html.replace("http://www.w3.org", "") and "https://" not in html   # no external resources


def test_status_is_conveyed_by_text_and_not_by_colour_alone(a2):
    html = to_html(a2)
    for status in ("PASS", "WARNING", "NOT EVALUATED"):
        assert re.search(rf">\s*[^<]*{status}[^<]*<", html)


# ------------------------------------------------------------------ charts
def test_status_chart_shows_every_count():
    svg = status_chart_svg({"PASS": 5, "WARNING": 2, "FAIL": 1, "NOT EVALUATED": 3, "NOT APPLICABLE": 0})
    assert svg.startswith("<svg") and "PASS" in svg and "FAIL" in svg


def test_margin_chart_only_plots_margins_that_were_calculated(a2, a1):
    assert margin_chart_svg(a2.results)
    assert margin_chart_svg([r for r in a1.results if r.status == Status.NOT_EVALUATED]) == ""


def test_prf_chart_needs_both_window_edges():
    assert prf_window_svg({}) == ""
    m = {"prf_min_hz": 4900.0, "prf_max_hz": 12000.0, "prf_hz": 5500.0}
    assert "<svg" in prf_window_svg(m)


def test_chart_page_wraps_svg():
    assert "<svg" in chart_page("<svg></svg>")
