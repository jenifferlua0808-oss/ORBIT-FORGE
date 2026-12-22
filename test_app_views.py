"""
App-level smoke and regression tests: executes app.py end to end against the recording Streamlit stub, once per
navigation view. This proves the script runs and shows the expected content; it is not a visual test.
"""

import runpy
import sys
from pathlib import Path

import pytest

from expert_system.scenarios import SCENARIOS
from expert_system.verification.models import SCOPE_NOTICE
from fake_streamlit import FakeStreamlit, _Rerun
import verification_ui
from expert_system.verification import ui_model as um
from expert_system.verification_scenarios import VERIFICATION_SCENARIOS

ROOT = Path(__file__).resolve().parents[1]
RADIO = "Choose View:"


class RecordingStreamlit(FakeStreamlit):
    """Also remembers the options offered by the navigation radio."""

    def __init__(self, *a, **k):
        super().__init__(*a, **k)
        self.nav_options = None

    def radio(self, label, options=None, *a, **k):
        if label == RADIO:
            self.nav_options = list(options)
        return super().radio(label, options, *a, **k)


def run_app(monkeypatch, answers=None, working_facts=None, submit=False):
    fake = RecordingStreamlit(answers=answers or {}, submit=submit)
    if working_facts is not None:
        fake.session_state["working_facts"] = dict(working_facts)
    monkeypatch.setitem(sys.modules, "streamlit", fake)
    monkeypatch.chdir(ROOT)
    try:
        runpy.run_path(str(ROOT / "app.py"), run_name="__main__")
    except _Rerun:
        pass
    return fake


# ---------------------------------------------------------------------------------------------
def test_navigation_keeps_every_original_view_and_adds_the_verification_view(monkeypatch):
    fake = run_app(monkeypatch)
    original = ["Mission Advisor (NLP)", "Interactive Configuration", "Goal Verification (Backward Chaining)",
                "Rule Explorer", "Knowledge Base Explorer", "System Documentation"]
    for view in original:
        assert view in fake.nav_options, f"existing view '{view}' was removed"
    assert verification_ui.VIEW_NAME in fake.nav_options
    assert len(fake.nav_options) == len(original) + 1


def test_every_view_executes_without_error(monkeypatch):
    names = run_app(monkeypatch).nav_options
    for view in names:
        fake = run_app(monkeypatch, answers={RADIO: view})
        assert fake.texts, f"view '{view}' rendered nothing"


def test_system_documentation_describes_the_verification_layer_and_its_limits(monkeypatch):
    fake = run_app(monkeypatch, answers={RADIO: "System Documentation"})
    text = fake.all_text
    assert "Engineering Verification Layer" in text
    assert "not** a certification" in text or "not a certification" in text


def test_original_rule_and_fact_counts_are_unchanged_in_the_sidebar(monkeypatch):
    fake = run_app(monkeypatch)
    assert "Production Rules: `149`" in fake.all_text


# ------------------------------------------------------------------ the verification view, per input source
def view(monkeypatch, extra=None, **kw):
    answers = {RADIO: verification_ui.VIEW_NAME}
    answers.update(extra or {})
    return run_app(monkeypatch, answers=answers, **kw)


def test_verification_view_shows_scope_notice_and_all_tabs_for_a_scenario(monkeypatch):
    fake = view(monkeypatch)
    text = fake.all_text
    assert SCOPE_NOTICE in text
    for tab in ("Dashboard", "Verification records", "System-level consistency", "SAR analysis", "Constraints",
                "Risks & next steps", "Inputs & scope", "Report"):
        assert tab in text
    assert {d["label"] for d in fake.downloads} == {"Download HTML report", "Download Markdown report",
                                                    "Download JSON records"}


@pytest.mark.parametrize("scenario", list(VERIFICATION_SCENARIOS))
def test_verification_view_runs_every_demo_scenario(monkeypatch, scenario):
    fake = view(monkeypatch, {"ver_scenario": scenario})
    assert fake.tables, "no tables were rendered"
    assert "INCONSISTENCIES FOUND" in fake.all_text or "ATTENTION REQUIRED" in fake.all_text or \
        "NO ISSUES IN EVALUATED SCOPE" in fake.all_text


def test_illustrative_scenarios_are_labelled_illustrative(monkeypatch):
    names = list(VERIFICATION_SCENARIOS)
    fake = view(monkeypatch, {"ver_scenario": names[1]})
    assert "ILLUSTRATIVE INPUTS" in fake.all_text


def test_v3_failures_are_displayed_with_corrective_actions(monkeypatch):
    fake = view(monkeypatch, {"ver_scenario": list(VERIFICATION_SCENARIOS)[2]})
    assert "Failed checks" in fake.all_text
    assert "Corrective action" in fake.all_text


def test_working_memory_source_uses_the_loaded_scenario(monkeypatch):
    facts = SCENARIOS["Synthetic Aperture Radar (SAR) 12U High-Power"]["facts"]
    fake = view(monkeypatch, {"ver_source": um.SOURCE_WORKING_MEMORY}, working_facts=facts)
    assert "Working memory" in fake.all_text
    assert "NOT EVALUATED" in fake.all_text      # the preset alone does not declare the SAR design inputs


def test_working_memory_source_with_nothing_loaded_asks_for_input(monkeypatch):
    fake = view(monkeypatch, {"ver_source": um.SOURCE_WORKING_MEMORY}, working_facts={})
    assert "Working memory is empty" in fake.all_text


def test_manual_form_runs_with_blank_fields_and_declares_nothing_it_was_not_given(monkeypatch):
    fake = view(monkeypatch, {"ver_source": um.SOURCE_FORM}, submit=True)
    assert "0 supplied fact(s)" in fake.all_text
    assert "NOT EVALUATED" in fake.all_text


def test_manual_form_without_submission_does_not_run(monkeypatch):
    fake = view(monkeypatch, {"ver_source": um.SOURCE_FORM}, submit=False)
    assert "Fill in the parameters you know" in fake.all_text


def test_verification_view_does_not_change_the_working_memory_it_reads(monkeypatch):
    facts = dict(SCENARIOS["Synthetic Aperture Radar (SAR) 12U High-Power"]["facts"])
    fake = view(monkeypatch, {"ver_source": um.SOURCE_WORKING_MEMORY}, working_facts=facts)
    assert fake.session_state["working_facts"] == facts


def test_nothing_on_the_verification_view_claims_certification_or_flight_readiness(monkeypatch):
    for scenario in VERIFICATION_SCENARIOS:
        text = view(monkeypatch, {"ver_scenario": scenario}).all_text.lower()
        for phrase in ("flight ready", "flight-ready", "certified", "qualified for flight", "approved for launch"):
            for line in text.splitlines():
                # the scope notice and statements may *negate* these phrases; an affirmative use is a defect
                if phrase in line:
                    assert any(neg in line for neg in ("not ", "no ", "never", "without", "does not", "nor ")), line


def test_out_of_domain_chat_fires_zero_rules_and_no_fake_defaults(monkeypatch):
    fake = run_app(monkeypatch, answers={"chat_input": "When is the next total solar eclipse visible from Pakistan?"})
    assert fake.session_state["engine_run_results"] is None
    last_msg = fake.session_state["messages"][-1]["content"]
    assert "Out-of-Scope" in last_msg
    assert "0 production rules" in last_msg
    assert "Body-Mounted" not in fake.all_text


def test_origami_loading_screen_renders_on_startup_once(monkeypatch):
    fake = run_app(monkeypatch)
    assert "of-splash-overlay" in fake.all_text
    assert fake.session_state["intro_played"] is True
