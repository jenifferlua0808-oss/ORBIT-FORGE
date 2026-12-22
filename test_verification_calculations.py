"""
Accuracy of the engineering calculations.

Expected values are derived independently of the module under test: from published reference values
(GEO altitude gives one sidereal day, the ISS orbital period, the sun-synchronous inclination at 600/800 km),
from closed-form hand calculations written out in the test, or from geometric identities (law of cosines).
"""

import math

import pytest

from expert_system.verification import calculations as calc
from expert_system.verification.calculations import CalcError


# --------------------------------------------------------------------------- orbit
def test_period_of_geostationary_altitude_is_one_sidereal_day():
    assert calc.orbital_period_s(35786.0) == pytest.approx(86164.1, abs=30)       # 23 h 56 min 4 s


def test_period_of_iss_altitude():
    assert calc.orbital_period_s(400.0) / 60 == pytest.approx(92.6, abs=0.3)


def test_speed_times_period_is_circumference():
    for h in (300.0, 550.0, 1200.0):
        a_m = (calc.R_EARTH_KM + h) * 1000.0
        assert calc.orbital_velocity_ms(h) * calc.orbital_period_s(h) == pytest.approx(2 * math.pi * a_m, rel=1e-9)


def test_orbits_per_day_550km():
    assert calc.orbits_per_day(550.0) == pytest.approx(15.05, abs=0.03)


@pytest.mark.parametrize("alt,expected", [(500, 97.40), (600, 97.79), (800, 98.60)])
def test_sso_inclination_matches_published_values(alt, expected):
    assert calc.sso_inclination_deg(alt) == pytest.approx(expected, abs=0.08)


def test_sso_nodal_rate_is_one_revolution_per_tropical_year():
    assert calc.sso_nodal_rate_deg_per_day() == pytest.approx(0.98565, abs=1e-4)


def test_nodal_precession_at_sso_inclination_equals_sso_rate():
    for h in (400.0, 550.0, 800.0):
        assert calc.nodal_precession_deg_per_day(h, calc.sso_inclination_deg(h)) == pytest.approx(
            calc.sso_nodal_rate_deg_per_day(), rel=1e-6)


def test_nodal_precession_iss_like_orbit_regresses_about_5_deg_per_day():
    assert calc.nodal_precession_deg_per_day(400.0, 51.6) == pytest.approx(-5.0, abs=0.25)


def test_polar_orbit_has_no_nodal_precession():
    assert calc.nodal_precession_deg_per_day(550.0, 90.0) == pytest.approx(0.0, abs=1e-9)


def test_ltan_drift_zero_at_exact_sso():
    h = 600.0
    assert calc.ltan_drift_min_per_day(h, calc.sso_inclination_deg(h)) == pytest.approx(0.0, abs=1e-6)


def test_no_sso_exists_far_above_leo():
    with pytest.raises(CalcError):
        calc.sso_inclination_deg(10000.0)


def test_eclipse_fraction_550km_worst_case():
    # hand calculation: acos( sqrt(h^2+2Rh) / (R+h) ) / pi = acos(0.39048)/pi = 0.3724
    assert calc.eclipse_fraction(550.0, 0.0) == pytest.approx(0.3724, abs=0.001)


def test_eclipse_vanishes_above_critical_beta():
    beta_crit = math.degrees(math.asin(calc.R_EARTH_KM / (calc.R_EARTH_KM + 550.0)))     # ~67 deg
    assert calc.eclipse_fraction(550.0, beta_crit + 0.5) == 0.0
    assert calc.eclipse_fraction(550.0, beta_crit - 2.0) > 0.0
    assert calc.eclipse_fraction(550.0, 90.0) == 0.0


def test_eclipse_fraction_decreases_with_beta():
    vals = [calc.eclipse_fraction(550.0, b) for b in (0, 20, 40, 60)]
    assert vals == sorted(vals, reverse=True)


def test_overhead_pass_duration_550km_horizon():
    # Earth-central half angle acos(R/(R+h)) = 22.93 deg -> 2*lambda/360 of the period = 12.2 min
    assert calc.max_pass_duration_s(550.0, 0.0) / 60 == pytest.approx(12.2, abs=0.3)


def test_pass_duration_shrinks_with_elevation_mask():
    d = [calc.max_pass_duration_s(550.0, e) for e in (0, 10, 30, 60)]
    assert d == sorted(d, reverse=True)
    assert 5.0 < d[1] / 60 < 8.5


# --------------------------------------------------------------------------- SAR geometry
def test_incidence_angle_550km_25deg_look():
    # sin(inc) = (R+h)/R * sin(look) = 1.08623 * 0.42262 = 0.45906
    assert calc.incidence_angle_deg(550.0, 25.0) == pytest.approx(27.33, abs=0.02)


def test_nadir_look_has_zero_incidence_and_slant_range_equals_altitude():
    assert calc.incidence_angle_deg(550.0, 0.0) == pytest.approx(0.0, abs=1e-9)
    assert calc.slant_range_m(550.0, 0.0) == pytest.approx(550000.0)


def test_limb_look_angle_550km():
    assert calc.look_angle_limb_deg(550.0) == pytest.approx(67.0, abs=0.1)


def test_look_angle_beyond_limb_misses_the_earth():
    assert calc.incidence_angle_deg(550.0, 70.0) is None
    with pytest.raises(CalcError):
        calc.slant_range_m(550.0, 70.0)


@pytest.mark.parametrize("h,look", [(500, 10), (550, 25), (550, 45), (800, 30), (1000, 55)])
def test_slant_range_satisfies_law_of_cosines(h, look):
    R = calc.R_EARTH_KM
    inc = math.radians(calc.incidence_angle_deg(h, look))
    gamma = inc - math.radians(look)                      # Earth-central angle
    s = calc.slant_range_m(h, look) / 1000.0
    assert s ** 2 == pytest.approx(R ** 2 + (R + h) ** 2 - 2 * R * (R + h) * math.cos(gamma), rel=1e-9)


def test_incidence_is_larger_than_look_angle():
    assert calc.incidence_angle_deg(550.0, 25.0) > 25.0


# --------------------------------------------------------------------------- SAR waveform
def test_slant_range_resolution_150mhz_is_one_metre():
    assert calc.sar_slant_range_resolution_m(150.0) == pytest.approx(0.99931, abs=1e-4)


def test_ground_range_resolution_at_30_deg_incidence_is_double_slant():
    assert calc.sar_ground_range_resolution_m(100.0, 30.0) == pytest.approx(2 * 1.49896, abs=1e-3)


def test_ground_range_resolution_improves_with_incidence():
    assert calc.sar_ground_range_resolution_m(100.0, 60.0) < calc.sar_ground_range_resolution_m(100.0, 30.0)


def test_stripmap_azimuth_resolution_is_half_antenna_length():
    assert calc.sar_stripmap_azimuth_resolution_m(3.0) == 1.5


def test_effective_velocity_between_ground_and_orbital_speed():
    v_orb = calc.orbital_velocity_ms(550.0)
    v_eff = calc.effective_radar_velocity_ms(550.0)
    assert v_orb * calc.R_EARTH_KM / (calc.R_EARTH_KM + 550.0) < v_eff < v_orb
    assert v_eff == pytest.approx(7282.0, abs=15)         # sqrt(7590 * 6987) hand value


def test_prf_floor_550km_3m_antenna():
    assert calc.sar_prf_min_hz(550.0, 3.0) == pytest.approx(4855.0, abs=15)


def test_shorter_antenna_raises_the_prf_floor():
    assert calc.sar_prf_min_hz(550.0, 1.5) == pytest.approx(2 * calc.sar_prf_min_hz(550.0, 3.0))


def test_prf_ceiling_from_echo_window():
    # 20 km ground swath at 27.33 deg incidence -> 9.18 km slant; window = 2*9180/c + 10 us = 71.2 us -> 14.04 kHz
    dr = calc.sar_slant_swath_m(20.0, 27.33)
    assert dr == pytest.approx(9180.0, abs=15)
    assert calc.sar_receive_window_s(dr, 10.0) * 1e6 == pytest.approx(71.2, abs=0.3)
    assert calc.sar_prf_max_hz(dr, 10.0) == pytest.approx(14040.0, abs=60)


def test_duty_cycle():
    assert calc.sar_duty_cycle(10.0, 5500.0) == pytest.approx(0.055)


def test_raw_data_rate_hand_calculation():
    # 5500 Hz * (120e6 * 71.2e-6 samples) * 2 (I,Q) * 4 bit = 375.9 Mbit/s
    rate = calc.sar_raw_data_rate_bps(5500.0, 120.0, 71.2e-6, 4)
    assert rate / 1e6 == pytest.approx(5500 * 120e6 * 71.2e-6 * 8 / 1e6)
    assert rate / 1e6 == pytest.approx(375.9, abs=0.5)


def test_beamwidth_and_pointing_loss():
    lam = calc.wavelength_m(9.6)
    assert lam == pytest.approx(0.031228, abs=1e-5)
    assert calc.beamwidth_deg(lam, 0.5) == pytest.approx(3.17, abs=0.02)
    bw = 3.17
    assert calc.pointing_loss_db(0.0, bw) == 0.0
    assert calc.pointing_loss_db(bw / 2, bw) == pytest.approx(3.0)          # half-power point
    assert calc.pointing_loss_db(bw, bw) == pytest.approx(12.0)


def test_beamwidth_from_gain():
    assert calc.beamwidth_from_gain_deg(30.0) == pytest.approx(math.sqrt(41253 / 1000), abs=1e-9)


def test_swath_elevation_extent():
    # 20 km swath, 27.33 deg incidence, slant range ~ 618 km -> 20*cos(27.33)/618 rad = 1.67 deg
    r = calc.slant_range_m(550.0, 25.0)
    assert r == pytest.approx(618000.0, rel=0.02)
    assert calc.swath_elevation_extent_deg(20.0, 27.33, r) == pytest.approx(1.67, abs=0.06)


# --------------------------------------------------------------------------- power / thermal / propulsion / data
def test_required_generation_hand_calculation():
    assert calc.required_orbit_average_generation_w(50.0, 0.36, 0.9) == pytest.approx(50 * (0.64 + 0.36 / 0.9))
    assert calc.required_orbit_average_generation_w(50.0, 0.36, 0.9) == pytest.approx(52.0)


def test_required_generation_with_ideal_battery_is_just_the_load():
    assert calc.required_orbit_average_generation_w(50.0, 0.36, 1.0) == pytest.approx(50.0)


def test_no_eclipse_means_generation_equals_load():
    assert calc.required_orbit_average_generation_w(50.0, 0.0, 0.5) == pytest.approx(50.0)


def test_degraded_generation():
    assert calc.degraded_generation_w(100.0, 2.5, 2.0) == pytest.approx(95.0625)
    assert calc.degraded_generation_w(100.0, 0.0, 10.0) == pytest.approx(100.0)
    assert calc.degraded_generation_w(100.0, 5.0, 0.0) == pytest.approx(100.0)


def test_battery_cycle_count_550km_two_years():
    assert calc.battery_cycles(550.0, 2.0) == pytest.approx(15.05 * 365.2422 * 2, rel=0.005)


def test_energy_wh():
    assert calc.energy_wh(100.0, 3600.0) == pytest.approx(100.0)
    assert calc.energy_wh(120.0, 45.0) == pytest.approx(1.5)


def test_adiabatic_temperature_rise():
    assert calc.adiabatic_temp_rise_k(100.0, 60.0, 3000.0) == pytest.approx(2.0)


def test_rocket_equation():
    assert calc.tsiolkovsky_delta_v_ms(300.0, 10.0, 2.0) == pytest.approx(300 * 9.80665 * math.log(1.25), rel=1e-12)
    assert calc.tsiolkovsky_delta_v_ms(300.0, 10.0, 2.0) == pytest.approx(656.5, abs=0.2)
    assert calc.tsiolkovsky_delta_v_ms(300.0, 10.0, 0.0) == 0.0


def test_data_volume_decimal_units():
    assert calc.data_volume_gb(8e9, 1.0) == pytest.approx(1.0)                  # 8 Gbit = 1 GB
    assert calc.data_volume_gb(376e6, 45.0) == pytest.approx(2.115, abs=0.001)


def test_downlink_capacity():
    assert calc.downlink_capacity_gb_per_day(300.0, 40.0) == pytest.approx(90.0)  # 300 Mbit/s * 2400 s / 8


# --------------------------------------------------------------------------- input validation of the calculations
@pytest.mark.parametrize("call", [
    lambda: calc.orbital_period_s(0.0),
    lambda: calc.orbital_period_s(-100.0),
    lambda: calc.orbital_period_s(float("nan")),
    lambda: calc.orbital_period_s(float("inf")),
    lambda: calc.orbital_period_s("550"),
    lambda: calc.orbital_period_s(True),
    lambda: calc.sar_slant_range_resolution_m(0.0),
    lambda: calc.sar_stripmap_azimuth_resolution_m(-1.0),
    lambda: calc.incidence_angle_deg(550.0, 90.0),
    lambda: calc.incidence_angle_deg(550.0, -5.0),
    lambda: calc.nodal_precession_deg_per_day(550.0, 181.0),
    lambda: calc.eclipse_fraction(550.0, 91.0),
    lambda: calc.max_pass_duration_s(550.0, 90.0),
    lambda: calc.required_orbit_average_generation_w(50.0, 1.5, 0.9),
    lambda: calc.required_orbit_average_generation_w(50.0, 0.3, 0.0),
    lambda: calc.required_orbit_average_generation_w(-1.0, 0.3, 0.9),
    lambda: calc.degraded_generation_w(100.0, 100.0, 2.0),
    lambda: calc.tsiolkovsky_delta_v_ms(300.0, 10.0, 10.0),
    lambda: calc.tsiolkovsky_delta_v_ms(0.0, 10.0, 1.0),
    lambda: calc.adiabatic_temp_rise_k(10.0, 1.0, 0.0),
    lambda: calc.downlink_capacity_gb_per_day(0.0, 10.0),
    lambda: calc.sar_ground_range_resolution_m(100.0, 90.0),
])
def test_calculations_reject_undefined_inputs(call):
    with pytest.raises(CalcError):
        call()


def test_calc_error_is_a_value_error():
    assert issubclass(CalcError, ValueError)
