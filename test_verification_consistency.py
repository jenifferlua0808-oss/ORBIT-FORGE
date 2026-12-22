"""
System-level consistency: checks that tie two or more subsystems together. Resource-budget boundaries are
computed by hand (tests/handcalc.py) and exercised on both sides, so a wrong formula cannot hide behind a
loose threshold.
"""

import pytest

import handcalc as hc
from expert_system.verification.models import CONSISTENCY_CLASSES
from vhelpers import CATALOG, FAIL, NE, PASS, WARN, metric, status, statuses, v2, verify

H = 550.0
F_ECL = hc.eclipse_fraction_beta0(H)
AVG = hc.v2_average_demand_w(H, bus=25.0, p_img=120.0, p_sb=8.0, t_img_min=1.5)
REQ_GEN = hc.required_generation_w(AVG, F_ECL, 0.90)


# ---------------------------------------------------------------- Payload power vs generation (EPS-001)
def test_required_generation_matches_hand_calculation():
    assert metric(verify(v2()), "VER-EPS-001", "required_generation_w") == pytest.approx(REQ_GEN, rel=1e-9)
    assert metric(verify(v2()), "VER-EPS-001", "eclipse_fraction") == pytest.approx(F_ECL, rel=1e-9)
    assert metric(verify(v2()), "VER-EPS-001", "avg_demand_w") == pytest.approx(AVG, rel=1e-9)


@pytest.mark.parametrize("factor, expected", [(1.11, PASS), (1.09, WARN), (1.0001, WARN), (0.9999, FAIL), (0.5, FAIL)])
def test_energy_balance_status_boundaries(factor, expected):
    assert status(verify(v2(eps_orbit_average_generation_bol_w=REQ_GEN * factor)), "VER-EPS-001") == expected


def test_longer_imaging_time_moves_power_thermal_and_data_checks_together():
    """One input (imaging time per orbit) is shared by three subsystems; changing it must propagate to all of them."""
    # 20 min/orbit of imaging: average demand ~56 W against a 55 W array (hand calculation in the EPS test above)
    base, heavy = verify(v2()), verify(v2(sar_imaging_time_per_orbit_min=20.0))
    assert metric(heavy, "VER-EPS-001", "avg_demand_w") > metric(base, "VER-EPS-001", "avg_demand_w")
    assert status(base, "VER-EPS-001") == PASS and status(heavy, "VER-EPS-001") == FAIL
    assert metric(heavy, "VER-DAT-002", "daily_volume_gb") == pytest.approx(
        (20.0 / 1.5) * metric(base, "VER-DAT-002", "daily_volume_gb"), rel=1e-9)   # volume is linear in imaging time
    assert metric(heavy, "VER-THM-002", "orbit_average_dissipation_w") > metric(base, "VER-THM-002", "orbit_average_dissipation_w")


def test_imaging_longer_than_the_orbit_is_a_requirement_conflict_and_downstream_checks_do_not_pass():
    period_min = hc.period_s(H) / 60
    rep = verify(v2(sar_imaging_time_per_orbit_min=period_min + 5))
    assert status(rep, "VER-CFG-002") == FAIL
    for cid in ("VER-EPS-001", "VER-EPS-002", "VER-EPS-003", "VER-THM-002", "VER-DAT-002"):
        assert status(rep, cid) == NE, cid


def test_end_of_life_generation_applies_degradation_geometrically():
    rep = verify(v2())
    assert metric(rep, "VER-LIF-002", "eol_generation_w") == pytest.approx(55.0 * (1 - 0.025) ** 2.0, rel=1e-9)


def test_end_of_life_can_fail_while_beginning_of_life_passes():
    gen = REQ_GEN * 1.12
    rep = verify(v2(eps_orbit_average_generation_bol_w=gen, solar_degradation_percent_per_year=10.0, mission_duration_years=3.0))
    assert status(rep, "VER-EPS-001") == PASS
    assert status(rep, "VER-LIF-002") == FAIL


def test_longer_mission_reduces_end_of_life_margin():
    short = metric(verify(v2(mission_duration_years=1.0)), "VER-LIF-002", "margin_fraction")
    long_ = metric(verify(v2(mission_duration_years=5.0)), "VER-LIF-002", "margin_fraction")
    assert long_ < short


# ---------------------------------------------------------------- Peak power vs battery (EPS-002/003)
@pytest.mark.parametrize("cap, expected", [(200.0, PASS), (150.0, WARN), (145.0, WARN), (144.0, FAIL), (100.0, FAIL)])
def test_peak_power_vs_battery_discharge_capability(cap, expected):
    # peak = bus 25 W + SAR imaging 120 W = 145 W; 10 % screening margin starts at 159.5 W
    assert status(verify(v2(battery_max_discharge_power_w=cap)), "VER-EPS-002") == (FAIL if cap < 145 else (WARN if cap < 159.5 else PASS))
    assert status(verify(v2(battery_max_discharge_power_w=cap)), "VER-EPS-002") == expected


def test_eclipse_energy_boundary_matches_hand_calculation():
    t_ecl = F_ECL * hc.period_s(H)
    t_i = min(45.0, t_ecl)
    e_wh = 25.0 * t_ecl / 3600 + 120.0 * t_i / 3600 + 8.0 * (t_ecl - t_i) / 3600
    assert metric(verify(v2()), "VER-EPS-003", "eclipse_discharge_wh") == pytest.approx(e_wh, rel=1e-9)
    usable_needed = e_wh * 1.10
    cap_ok = usable_needed / 0.30 * 1.01
    assert status(verify(v2(battery_capacity_wh=cap_ok)), "VER-EPS-003") == PASS
    assert status(verify(v2(battery_capacity_wh=e_wh / 0.30 * 0.99)), "VER-EPS-003") == FAIL


def test_battery_cycle_life_vs_mission_cycles():
    cycles = hc.orbits_per_day(H) * hc.YEAR_D * 2.0
    assert metric(verify(v2()), "VER-LIF-003", "mission_cycles") == pytest.approx(cycles, rel=1e-9)
    assert status(verify(v2(battery_cycle_life_cycles=cycles * 1.2)), "VER-LIF-003") == PASS
    assert status(verify(v2(battery_cycle_life_cycles=cycles * 1.05)), "VER-LIF-003") == WARN
    assert status(verify(v2(battery_cycle_life_cycles=cycles * 0.95)), "VER-LIF-003") == FAIL


# ---------------------------------------------------------------- Data generation vs storage vs downlink
def test_single_collect_volume_vs_storage():
    vol = hc.raw_rate_bps(H, 25.0, 20.0, 10.0, 5500.0, 120.0, 4) * 45.0 / 8 / 1e9
    assert metric(verify(v2()), "VER-DAT-001", "collect_volume_gb") == pytest.approx(vol, rel=1e-9)
    assert status(verify(v2(onboard_storage_gb=vol * 1.3)), "VER-DAT-001") == PASS
    assert status(verify(v2(onboard_storage_gb=vol * 1.1)), "VER-DAT-001") == WARN      # > 80 % full
    assert status(verify(v2(onboard_storage_gb=vol * 0.9)), "VER-DAT-001") == FAIL


def test_daily_volume_vs_downlink_capacity():
    rate = hc.raw_rate_bps(H, 25.0, 20.0, 10.0, 5500.0, 120.0, 4)
    daily_gb = rate * (1.5 * 60) / 8 / 1e9 * hc.orbits_per_day(H)
    rep = verify(v2())
    assert metric(rep, "VER-DAT-002", "daily_volume_gb") == pytest.approx(daily_gb, rel=1e-9)
    assert metric(rep, "VER-DAT-002", "downlink_capacity_gb_per_day") == pytest.approx(300e6 * 40 * 60 / 8 / 1e9, rel=1e-9)
    # downlink rate that exactly matches the volume has 0 % margin -> WARNING; slightly lower -> FAIL
    need_mbps = daily_gb * 1e9 * 8 / (40 * 60) / 1e6
    assert status(verify(v2(downlink_data_rate_mbps=need_mbps * 1.3)), "VER-DAT-002") == PASS
    assert status(verify(v2(downlink_data_rate_mbps=need_mbps * 1.05)), "VER-DAT-002") == WARN
    assert status(verify(v2(downlink_data_rate_mbps=need_mbps * 0.95)), "VER-DAT-002") == FAIL


def test_zero_contact_time_cannot_downlink_anything():
    assert status(verify(v2(ground_contact_minutes_per_day=0.0)), "VER-DAT-002") == FAIL


def test_claimed_contact_per_pass_is_bounded_by_orbit_geometry():
    assert status(verify(v2(ground_contact_minutes_per_day=40.0, ground_passes_per_day=8)), "VER-ORB-002") == PASS
    assert status(verify(v2(ground_contact_minutes_per_day=400.0, ground_passes_per_day=8)), "VER-ORB-002") == FAIL


def test_declared_daily_volume_that_disagrees_with_the_waveform_calculation_is_flagged():
    assert status(verify(v2(daily_data_volume_mb=10_000.0)), "VER-DAT-003") == WARN
    rate = hc.raw_rate_bps(H, 25.0, 20.0, 10.0, 5500.0, 120.0, 4)
    agree_mb = rate * 90 / 8 / 1e9 * hc.orbits_per_day(H) * 1000
    assert status(verify(v2(daily_data_volume_mb=agree_mb)), "VER-DAT-003") == PASS


# ---------------------------------------------------------------- Mass budget
def test_mass_limit_uses_the_declared_dispenser_limit_over_the_typical_cds_value():
    assert status(verify(v2(dispenser_mass_limit_kg=24.0)), "VER-MAS-001") == PASS
    r = verify(v2(dispenser_mass_limit_kg=15.0)).get("VER-MAS-001")
    assert r.status.value == FAIL and "dispenser" in r.rationale


def test_mass_over_the_typical_cds_value_without_a_declared_limit_is_only_a_warning():
    r = verify(v2(estimated_dry_mass_kg=30.0, payload_mass_kg=5.0)).get("VER-MAS-001")
    assert r.status.value == WARN and "mission by mission" in r.rationale


def test_propellant_counts_toward_launch_mass():
    r = verify(v2(estimated_dry_mass_kg=23.5, payload_mass_kg=5.0, propellant_mass_kg=1.0)).get("VER-MAS-001")
    assert r.metrics["total_mass_kg"] == pytest.approx(24.5)
    assert r.status.value == WARN


def test_undeclared_propellant_is_not_assumed_zero_for_a_craft_with_propulsion():
    r = verify(v2(propellant_mass_kg=None)).get("VER-MAS-001")
    assert r.status.value == NE and r.missing_inputs == ["propellant_mass_kg"]


def test_no_propulsion_declared_makes_zero_propellant_an_explicit_assumption():
    r = verify(v2(propellant_mass_kg=None, has_propulsion_system=False, required_delta_v_ms=None)).get("VER-MAS-001")
    assert r.status.value in (PASS, WARN)
    assert any("Propellant mass is 0 kg" in a for a in r.assumptions)


def test_payload_cannot_outweigh_the_spacecraft():
    assert status(verify(v2(payload_mass_kg=15.0)), "VER-MAS-003") == FAIL
    assert status(verify(v2(payload_mass_kg=20.0)), "VER-MAS-003") == FAIL
    assert status(verify(v2(payload_mass_kg=5.0)), "VER-MAS-003") == PASS


def test_mass_margin_screening():
    # 12U CDS typical max 24 kg; wet 15.8 kg -> margin 34 % (PASS); wet 21 kg -> 12.5 % (< 20 % screening)
    assert status(verify(v2()), "VER-MAS-002") == PASS
    assert status(verify(v2(estimated_dry_mass_kg=20.2)), "VER-MAS-002") == WARN


# ---------------------------------------------------------------- Propulsion vs mission
def test_ideal_delta_v_matches_the_rocket_equation():
    import math
    expected = 220.0 * hc.G0 * math.log((15.0 + 0.8) / 15.0)
    assert metric(verify(v2()), "VER-PRP-002", "delta_v_capability_ms") == pytest.approx(expected, rel=1e-9)


@pytest.mark.parametrize("req, expected", [(60.0, PASS), (105.0, WARN), (115.0, FAIL)])
def test_delta_v_capability_vs_requirement(req, expected):
    assert status(verify(v2(required_delta_v_ms=req)), "VER-PRP-002") == expected


def test_required_delta_v_without_propulsion_is_a_contradiction():
    rep = verify(v2(has_propulsion_system=False, propellant_mass_kg=0.0))
    assert status(rep, "VER-PRP-001") == FAIL
    assert status(rep, "VER-CFG-002") == PASS          # propellant 0 does not contradict "no propulsion"


def test_propellant_declared_without_propulsion_contradicts():
    assert status(verify(v2(has_propulsion_system=False)), "VER-CFG-002") == FAIL


# ---------------------------------------------------------------- Orbit vs mission
def test_sun_synchronous_inclination_check():
    assert status(verify(v2(orbit_inclination_deg=97.6)), "VER-ORB-001") == PASS
    r = verify(v2(orbit_inclination_deg=90.0)).get("VER-ORB-001")
    assert r.status.value == WARN and r.metrics["ltan_drift_min_per_day"] != 0


def test_orbit_type_vs_altitude():
    assert status(verify(v2(orbit_altitude_km=5000.0, orbit_type="leo")), "VER-ORB-003") == WARN
    assert status(verify(v2()), "VER-ORB-003") == PASS


def test_look_geometry_follows_the_orbit_altitude():
    low = metric(verify(v2(orbit_altitude_km=450.0)), "VER-SAR-001", "slant_range_km")
    high = metric(verify(v2(orbit_altitude_km=650.0)), "VER-SAR-001", "slant_range_km")
    assert low < metric(verify(v2()), "VER-SAR-001", "slant_range_km") < high


# ---------------------------------------------------------------- RF / regulatory
def test_downlink_inside_the_sar_band_is_a_direct_conflict():
    assert status(verify(v2(downlink_frequency_ghz=9.6)), "VER-COM-002") == FAIL
    assert status(verify(v2(downlink_frequency_ghz=9.64)), "VER-COM-002") == FAIL      # inside +/- 50 MHz


def test_same_letter_band_is_a_warning_and_a_different_band_passes():
    assert status(verify(v2(downlink_frequency_ghz=8.2)), "VER-COM-002") == WARN
    assert status(verify(v2(downlink_frequency_ghz=2.2)), "VER-COM-002") == PASS


def test_spectrum_authorisation_status():
    assert status(verify(v2(frequency_authorization_status="granted")), "VER-REG-001") == PASS
    assert status(verify(v2(frequency_authorization_status="not_started")), "VER-REG-001") == WARN


def test_frequency_allocation_compliance_is_never_claimed():
    for state in ("granted", "in_progress", "not_started"):
        assert status(verify(v2(frequency_authorization_status=state)), "VER-REG-002") == NE


# ---------------------------------------------------------------- the framework as a whole
def test_deliberately_inconsistent_case_fails_in_every_coupled_subsystem():
    from vhelpers import V3_NAME
    from expert_system.verification_scenarios import VERIFICATION_SCENARIOS
    rep = verify(VERIFICATION_SCENARIOS[V3_NAME]["facts"])
    failed = {r.subsystem for r in rep.results if r.status.value == FAIL}
    assert {"SAR", "EPS", "ADC", "LDP", "MAS", "PRP", "DAT", "COM", "CFG"} <= failed


def test_every_consistency_class_reports_results_that_name_their_coupled_subsystems():
    rep = verify(v2())
    by_class = {k: [r for r in rep.results if r.consistency_class == k] for k in CONSISTENCY_CLASSES}
    for k, rs in by_class.items():
        assert rs, f"no check in class {k}"
        for r in rs:
            assert len(set(r.couples)) >= 2
            assert r.subsystem in CATALOG.get(r.verification_id).subsystem


def test_a_fix_in_one_subsystem_does_not_change_unrelated_checks():
    base = statuses(verify(v2()))
    changed = statuses(verify(v2(adcs_max_roll_angle_deg=10.0)))            # affects the ADCS roll check only
    diff = {k for k in base if base[k] != changed[k]}
    assert diff == {"VER-ADC-002"}
