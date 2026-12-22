"""
Regression tests for the existing expert system: the verification layer sits on top of it and must leave it
unchanged, and the one defect fixed in the rule base (default estimates overwriting user input) stays fixed.
"""

import subprocess
import sys
from pathlib import Path

import pytest

from expert_system.engine import InferenceEngine
from expert_system.scenarios import HAZARD_SCENARIOS, SCENARIOS
from expert_system.verification import VerificationEngine
from vhelpers import KB, v2

ROOT = Path(__file__).resolve().parents[1]

RULES_PER_DOMAIN = {"adcs": 16, "avionics": 4, "comm": 15, "launch": 7, "orbit": 16, "payload": 19, "power": 21,
                    "propulsion": 5, "regulations": 6, "structure": 17, "system_validation": 16, "thermal": 7}


# ------------------------------------------------------------------ the expert system is intact
def test_knowledge_base_counts_and_domains_are_unchanged():
    from collections import Counter
    assert KB.rule_count == 149 and KB.fact_count == 396
    assert dict(Counter(r.category for r in KB.rules.values())) == RULES_PER_DOMAIN


def test_scenario_and_hazard_catalogues_are_unchanged():
    assert len(SCENARIOS) == 5 and len(HAZARD_SCENARIOS) == 11


def test_the_knowledge_base_verifier_still_passes():
    out = subprocess.run([sys.executable, "verify_kb.py"], cwd=ROOT, capture_output=True, text=True)
    assert out.returncode == 0, out.stdout + out.stderr
    assert "OK" in out.stdout


def run_engine(facts, source="scenario"):
    eng = InferenceEngine(KB)
    for k, v in facts.items():
        eng.working_memory.set(k, v, source=source)
    summary = eng.forward_chain()
    return eng, summary


ALL = {**SCENARIOS, **{f"H:{k}": v for k, v in HAZARD_SCENARIOS.items()}}


@pytest.mark.parametrize("name", list(ALL))
def test_verification_does_not_change_the_expert_engine_conclusions(name):
    facts = ALL[name]["facts"]
    plain, plain_summary = run_engine(facts)
    snapshot = {k: (f.value, f.source) for k, f in plain.working_memory.facts.items()}
    verified, verified_summary = run_engine(facts)
    VerificationEngine(KB).verify(verified.working_memory)
    after = {k: (f.value, f.source) for k, f in verified.working_memory.facts.items()}
    assert after == snapshot
    assert verified_summary["fired_count"] == plain_summary["fired_count"]


@pytest.mark.parametrize("name", list(ALL))
def test_every_existing_scenario_can_be_verified_without_a_crash(name):
    eng, _ = run_engine(ALL[name]["facts"])
    rep = VerificationEngine(KB).verify(eng.working_memory)
    assert not [r.verification_id for r in rep.results if r.error]
    assert sum(rep.counts.values()) == 45


def test_hazard_scenarios_keep_their_documented_findings():
    for name, sc in HAZARD_SCENARIOS.items():
        eng, _ = run_engine(sc["facts"])
        for fact, expected in sc["expected"].items():
            assert eng.working_memory.get_value(fact) == expected, (name, fact)


# ------------------------------------------------------------------ default estimates never override the user
@pytest.mark.parametrize("payload, rule", [("synthetic_aperture_radar_sar", "RULE_PL_004"), ("hyperspectral_imaging", "RULE_PL_003"),
                                           ("iot_ais_receiver", "RULE_PL_005"), ("radiation_dosimeter_dos", "RULE_PL_006")])
def test_user_declared_daily_data_volume_is_not_overwritten_by_a_payload_default(payload, rule):
    eng, _ = run_engine({"payload_type": payload, "daily_data_volume_mb": 1234.0}, source="user")
    fact = eng.working_memory.get_fact("daily_data_volume_mb")
    assert fact.value == 1234.0 and fact.source == "user"
    suppressed = [s for step in eng.trace if step.rule_id == rule for s in step.suppressed_actions]
    assert any(s["fact_name"] == "daily_data_volume_mb" for s in suppressed)


@pytest.mark.parametrize("payload, rule, default", [("synthetic_aperture_radar_sar", "RULE_PL_004", 90000),
                                                    ("hyperspectral_imaging", "RULE_PL_003", 80000),
                                                    ("iot_ais_receiver", "RULE_PL_005", 300),
                                                    ("radiation_dosimeter_dos", "RULE_PL_006", 50)])
def test_the_default_daily_data_volume_is_still_applied_when_the_user_gave_none(payload, rule, default):
    eng, _ = run_engine({"payload_type": payload}, source="user")
    fact = eng.working_memory.get_fact("daily_data_volume_mb")
    assert fact.value == default and fact.source == f"rule:{rule}"


def test_user_declared_payload_mass_is_not_overwritten_by_the_optical_camera_allocation():
    facts = {"payload_type": "earth_obs_optical_rgb", "orbit_altitude_km": 450.0, "payload_mass_kg": 2.6}
    eng, _ = run_engine(facts, source="user")
    assert eng.working_memory.get_value("payload_mass_kg") == 2.6
    eng2, _ = run_engine({k: v for k, v in facts.items() if k != "payload_mass_kg"}, source="user")
    assert eng2.working_memory.get_value("payload_mass_kg") == 1.8      # allocation still applies when nothing was declared


def test_a_declared_sar_data_volume_now_drives_the_downlink_band_recommendation():
    """Consequence of the fix: the user's 5 GB/day, not the 90 GB/day default, selects the downlink band."""
    eng, _ = run_engine({"payload_type": "synthetic_aperture_radar_sar", "daily_data_volume_mb": 5000.0}, source="user")
    assert eng.working_memory.get_value("recommended_comm_downlink_band") == "S_Band"
    eng2, _ = run_engine({"payload_type": "synthetic_aperture_radar_sar"}, source="user")
    assert eng2.working_memory.get_value("recommended_comm_downlink_band") == "X_Band"


def test_the_sar_preset_is_unaffected_because_it_declares_no_data_volume():
    eng, _ = run_engine(SCENARIOS["Synthetic Aperture Radar (SAR) 12U High-Power"]["facts"])
    assert eng.working_memory.get_value("daily_data_volume_mb") == 90000
    assert eng.working_memory.get_value("recommended_comm_downlink_band") == "X_Band"


def test_a_user_value_survives_into_the_verification_record():
    from vhelpers import verify
    rep = verify(v2(daily_data_volume_mb=63_716.0))
    item = next(i for i in rep.inputs_snapshot if i.name == "daily_data_volume_mb")
    assert item.value == 63_716.0 and item.source == "user"
