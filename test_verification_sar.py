"""
SAR-specific verification. Expected numbers are re-derived in tests/handcalc.py (independent of the production
calculations module). Boundaries are tested on both sides of the threshold.
"""

import math

import pytest

import handcalc as hc
from vhelpers import FAIL, NA, NE, PASS, WARN, metric, status, v2, verify
from expert_system.verification.evaluators import SAR_CORE_INPUTS

H = 550.0


# ------------------------------------------------------------------ the complete illustrative case
def test_complete_illustrative_sar_case_passes_every_sar_physics_check():
    rep = verify(v2())
    for cid in ("VER-SAR-001", "VER-SAR-002", "VER-SAR-003", "VER-SAR-004", "VER-SAR-005", "VER-SAR-006",
                "VER-ANT-001", "VER-ANT-002", "VER-ADC-001", "VER-ADC-002", "VER-LDP-001", "VER-THM-001"):
        assert status(rep, cid) == PASS, cid


def test_look_geometry_matches_hand_calculation():
    rep = verify(v2())
    assert metric(rep, "VER-SAR-001", "incidence_deg") == pytest.approx(hc.incidence_deg(H, 25.0), rel=1e-9)
    assert metric(rep, "VER-SAR-001", "slant_range_km") == pytest.approx(hc.slant_range_m(H, 25.0) / 1000, rel=1e-9)
    assert metric(rep, "VER-SAR-001", "limb_look_deg") == pytest.approx(hc.limb_look_deg(H), rel=1e-9)


def test_prf_window_matches_hand_calculation():
    rep = verify(v2())
    assert metric(rep, "VER-SAR-004", "prf_min_hz") == pytest.approx(hc.prf_floor_hz(H, 3.0), rel=1e-9)
    assert metric(rep, "VER-SAR-004", "prf_max_hz") == pytest.approx(hc.prf_ceiling_hz(H, 25.0, 20.0, 10.0), rel=1e-9)


def test_raw_data_rate_matches_hand_calculation():
    rep = verify(v2())
    expected = hc.raw_rate_bps(H, 25.0, 20.0, 10.0, 5500.0, 120.0, 4) / 1e6
    assert metric(rep, "VER-SAR-006", "raw_data_rate_mbps") == pytest.approx(expected, rel=1e-9)
    assert 370 < expected < 380          # order-of-magnitude anchor: ~376 Mbit/s


def test_duty_cycle_and_average_rf_power():
    rep = verify(v2())
    assert metric(rep, "VER-SAR-005", "duty_cycle") == pytest.approx(10e-6 * 5500.0)
    assert metric(rep, "VER-SAR-005", "average_rf_power_w") == pytest.approx(200.0 * 10e-6 * 5500.0)


# ------------------------------------------------------------------ look geometry (VER-SAR-001)
def test_look_angle_beyond_the_limb_fails_and_dependents_are_not_evaluated_not_passed():
    limb = hc.limb_look_deg(H)
    assert 66 < limb < 68
    rep = verify(v2(sar_look_angle_deg=89.0))     # schema allows < 90; geometry must reject
    assert status(rep, "VER-SAR-001") == FAIL
    for cid in ("VER-SAR-002", "VER-SAR-004", "VER-SAR-006", "VER-ANT-001", "VER-DAT-001"):
        assert status(rep, cid) == NE, cid        # undefined geometry must never produce a PASS


def test_look_angle_just_inside_the_limb_is_geometrically_valid():
    assert status(verify(v2(sar_look_angle_deg=hc.limb_look_deg(H) - 0.01)), "VER-SAR-001") == PASS


def test_look_angle_just_outside_the_limb_fails():
    assert status(verify(v2(sar_look_angle_deg=hc.limb_look_deg(H) + 0.01)), "VER-SAR-001") == FAIL


# ------------------------------------------------------------------ range resolution (VER-SAR-002)
def test_range_resolution_boundary():
    bw_exact = hc.C / (2 * 4.0 * math.sin(math.radians(hc.incidence_deg(H, 25.0)))) / 1e6
    assert hc.ground_range_res_m(bw_exact, H, 25.0) == pytest.approx(4.0)
    assert status(verify(v2(sar_bandwidth_mhz=bw_exact * 1.001)), "VER-SAR-002") == PASS
    assert status(verify(v2(sar_bandwidth_mhz=bw_exact * 0.999)), "VER-SAR-002") == FAIL


def test_range_resolution_failure_reports_the_bandwidth_needed():
    rep = verify(v2(sar_bandwidth_mhz=30.0, sar_range_sampling_rate_mhz=40.0))
    r = rep.get("VER-SAR-002")
    assert r.status.value == FAIL
    assert r.metrics["required_bandwidth_mhz"] == pytest.approx(
        hc.C / (2 * 4.0 * math.sin(math.radians(hc.incidence_deg(H, 25.0)))) / 1e6, rel=1e-9)
    assert "bandwidth" in r.corrective_action.lower()


# ------------------------------------------------------------------ azimuth resolution (VER-SAR-003)
@pytest.mark.parametrize("req, expected", [(1.5, PASS), (1.51, PASS), (1.49, FAIL), (0.5, FAIL)])
def test_azimuth_resolution_is_half_the_antenna_length(req, expected):
    assert status(verify(v2(sar_antenna_length_m=3.0, sar_azimuth_resolution_requirement_m=req)), "VER-SAR-003") == expected


@pytest.mark.parametrize("mode", ["spotlight", "scansar", "other"])
def test_unmodelled_imaging_modes_are_not_evaluated_rather_than_assumed_stripmap(mode):
    r = verify(v2(sar_imaging_mode=mode)).get("VER-SAR-003")
    assert r.status.value == NE and "not modelled" in r.rationale


def test_undeclared_imaging_mode_assumption_is_recorded():
    r = verify(v2(sar_imaging_mode=None)).get("VER-SAR-003")
    assert r.status.value == PASS
    assert any("Stripmap" in a for a in r.assumptions)


# ------------------------------------------------------------------ PRF window (VER-SAR-004)
def test_prf_below_the_azimuth_floor_fails():
    floor = hc.prf_floor_hz(H, 3.0)
    r = verify(v2(sar_prf_hz=floor * 0.99)).get("VER-SAR-004")
    assert r.status.value == FAIL and "azimuth" in r.rationale.lower()


def test_prf_above_the_range_ceiling_fails():
    ceiling = hc.prf_ceiling_hz(H, 25.0, 20.0, 10.0)
    r = verify(v2(sar_prf_hz=ceiling * 1.01)).get("VER-SAR-004")
    assert r.status.value == FAIL and "ceiling" in r.rationale.lower()


def test_prf_inside_the_screening_margin_of_an_edge_warns_not_fails():
    floor = hc.prf_floor_hz(H, 3.0)
    assert status(verify(v2(sar_prf_hz=floor * 1.05)), "VER-SAR-004") == WARN
    assert status(verify(v2(sar_prf_hz=floor * 1.15)), "VER-SAR-004") == PASS


def test_swath_too_wide_for_the_antenna_leaves_no_valid_prf():
    r = verify(v2(sar_swath_width_km=400.0)).get("VER-SAR-004")
    assert r.status.value == FAIL and "No valid PRF" in r.rationale
    assert r.metrics["prf_min_hz"] > r.metrics["prf_max_hz"]


def test_prf_window_states_its_single_pulse_in_flight_assumption():
    assert any("one echo window" in a.lower() for a in verify(v2()).get("VER-SAR-004").assumptions)


# ------------------------------------------------------------------ energy / duty cycle (VER-SAR-005)
def test_radiated_rf_power_must_be_below_dc_power():
    # average RF = 200 W x 5.5 % = 11 W
    # (exact equality, i.e. 100 % efficiency, is not tested: 200 W x 10 us x 5500 Hz is not exactly 11 in floating point)
    assert status(verify(v2(sar_imaging_dc_power_w=11.01)), "VER-SAR-005") == PASS
    assert status(verify(v2(sar_imaging_dc_power_w=10.99)), "VER-SAR-005") == FAIL
    assert status(verify(v2(sar_imaging_dc_power_w=10.0)), "VER-SAR-005") == FAIL


def test_duty_cycle_of_one_or_more_fails():
    r = verify(v2(sar_pulse_width_us=200.0, sar_prf_hz=5500.0, sar_peak_pulse_rf_power_w=1.0)).get("VER-SAR-005")
    assert r.metrics["duty_cycle"] == pytest.approx(1.1)
    assert r.status.value == FAIL


# ------------------------------------------------------------------ data rate (VER-SAR-006)
def test_data_rate_against_interface_limit_boundary():
    rate = hc.raw_rate_bps(H, 25.0, 20.0, 10.0, 5500.0, 120.0, 4) / 1e6
    assert status(verify(v2(payload_interface_max_rate_mbps=rate * 1.001)), "VER-SAR-006") == PASS
    assert status(verify(v2(payload_interface_max_rate_mbps=rate * 0.999)), "VER-SAR-006") == FAIL


def test_missing_interface_limit_gives_not_evaluated_with_the_calculated_rate_still_shown():
    r = verify(v2(payload_interface_max_rate_mbps=None)).get("VER-SAR-006")
    assert r.status.value == NE
    assert r.missing_inputs == ["payload_interface_max_rate_mbps"]
    assert r.metrics["raw_data_rate_mbps"] > 0


def test_undersampling_the_signal_fails():
    r = verify(v2(sar_range_sampling_rate_mhz=50.0)).get("VER-SAR-006")     # fs < 100 MHz bandwidth
    assert r.status.value == FAIL and "undersampled" in r.rationale


def test_data_rate_scales_linearly_with_bits_and_prf():
    a = metric(verify(v2(sar_bits_per_sample=4)), "VER-SAR-006", "raw_data_rate_mbps")
    b = metric(verify(v2(sar_bits_per_sample=8)), "VER-SAR-006", "raw_data_rate_mbps")
    assert b == pytest.approx(2 * a, rel=1e-9)


# ------------------------------------------------------------------ antenna / pointing
def test_roll_must_cover_the_look_angle_for_a_body_fixed_antenna():
    assert status(verify(v2(adcs_max_roll_angle_deg=25.0)), "VER-ADC-002") == PASS      # equal is sufficient
    assert status(verify(v2(adcs_max_roll_angle_deg=24.9)), "VER-ADC-002") == FAIL


@pytest.mark.parametrize("steering", ["mechanical_gimbal", "electronic"])
def test_steerable_antennas_are_not_evaluated_because_steering_range_is_not_modelled(steering):
    assert status(verify(v2(sar_antenna_steering=steering)), "VER-ADC-002") == NE


def test_pointing_capability_boundary():
    assert status(verify(v2(adcs_pointing_capability_deg=0.1)), "VER-ADC-001") == PASS     # equal meets
    assert status(verify(v2(adcs_pointing_capability_deg=0.1001)), "VER-ADC-001") == FAIL


def test_sar_pointing_loss_uses_the_narrowest_beamwidth_and_two_way_loss():
    lam = hc.C / 9.6e9
    bw = math.degrees(0.886 * lam / 3.0)               # along-track dimension gives the narrower beam
    expected = 2 * 12 * (0.05 / bw) ** 2
    assert metric(verify(v2()), "VER-ANT-002", "two_way_loss_db") == pytest.approx(expected, rel=1e-9)


def test_poor_pointing_triggers_a_screening_warning_only():
    assert status(verify(v2(adcs_pointing_capability_deg=0.5, pointing_accuracy_requirement_deg=1.0)), "VER-ANT-002") == WARN


def test_swath_wider_than_the_elevation_beam_warns():
    assert status(verify(v2(sar_antenna_width_m=0.5, sar_swath_width_km=80.0)), "VER-ANT-001") == WARN


# ------------------------------------------------------------------ deployment / mass / thermal
def test_stowed_antenna_must_fit_the_form_factor_envelope():
    assert status(verify(v2(sar_antenna_stowed_length_mm=360.0)), "VER-LDP-001") == PASS
    assert status(verify(v2(sar_antenna_stowed_length_mm=800.0)), "VER-LDP-001") == FAIL


def test_non_deployable_antenna_is_checked_at_its_in_orbit_size():
    r = verify(v2(sar_antenna_deployable=False)).get("VER-LDP-001")      # 3 m x 0.5 m cannot fit a 12U
    assert r.status.value == FAIL and "non-deployable" in r.rationale


def test_thermal_burst_bound_matches_hand_calculation():
    rf = 200.0 * 10e-6 * 5500.0
    expected = (120.0 - rf) * 45.0 / 3000.0
    assert metric(verify(v2()), "VER-THM-001", "adiabatic_temp_rise_k") == pytest.approx(expected, rel=1e-9)


def test_thermal_burst_exceeding_the_allowance_is_a_warning_because_it_is_only_a_bound():
    r = verify(v2(sar_thermal_mass_j_per_k=300.0)).get("VER-THM-001")
    assert r.status.value == WARN
    assert any("bound" in x.lower() for x in r.limitations)


# ------------------------------------------------------------------ SAR completeness / missing requirements
def test_complete_input_set_is_reported_complete_without_claiming_feasibility():
    r = verify(v2()).get("VER-MSN-002")
    assert r.status.value == PASS
    assert "does not show that the SAR configuration is feasible" in r.rationale


@pytest.mark.parametrize("missing", SAR_CORE_INPUTS)
def test_removing_any_core_sar_input_is_reported_as_a_missing_requirement(missing):
    rep = verify(v2(**{missing: None}))
    r = rep.get("VER-MSN-002")
    assert r.status.value == NE
    assert missing in r.missing_inputs
    assert missing in [m.parameter for m in rep.missing_requirements]
    assert not any(x.error for x in rep.results)


def test_sar_only_checks_are_not_applicable_to_a_non_sar_payload():
    facts = v2(payload_type="earth_obs_optical_rgb", mission_type="earth_observation")
    rep = verify(facts)
    assert status(rep, "VER-SAR-001") == NA
    assert status(rep, "VER-MSN-002") == NA


def test_sar_applicability_is_unknown_not_assumed_when_payload_is_undeclared():
    rep = verify(v2(payload_type=None, mission_type=None))
    assert status(rep, "VER-SAR-001") == NE
    assert "payload_type" in rep.get("VER-SAR-001").missing_inputs


def test_mission_and_payload_mismatch_is_a_requirement_conflict():
    assert status(verify(v2(mission_type="earth_observation")), "VER-MSN-003") == FAIL
