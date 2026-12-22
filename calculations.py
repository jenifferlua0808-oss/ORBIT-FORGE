"""
Transparent engineering calculations used by the verification layer.

Rules of this module
--------------------
* Pure functions, explicit units in every name or docstring (SI unless the name says otherwise).
* Every function validates its inputs and raises ``CalcError`` instead of returning garbage.
* Models are first-order and say so. Nothing here is a substitute for detailed analysis.
* No hidden defaults: anything not passed in is not assumed.

Orbit model: circular, Keplerian, spherical Earth of equatorial radius R_E, J2 only where noted.
"""

from __future__ import annotations

import math
from typing import Optional

# ---- physical constants (CODATA / WGS-84 / EGM) --------------------------------------------
MU_EARTH_KM3_S2 = 398600.4418          # Earth gravitational parameter, km^3/s^2
R_EARTH_KM = 6378.137                  # Earth equatorial radius, km (WGS-84)
J2 = 1.08262668e-3                     # Earth oblateness coefficient (dimensionless)
C_M_S = 299_792_458.0                  # speed of light in vacuum, m/s (exact)
G0_M_S2 = 9.80665                      # standard gravity, m/s^2 (exact)
TROPICAL_YEAR_DAYS = 365.2421897       # mean tropical year, days
SECONDS_PER_DAY = 86400.0
# A uniformly illuminated aperture has a 3 dB beamwidth of ~0.886*lambda/D (radians). Tapered
# apertures are broader, so using 0.886 is the conservative (narrower) choice for footprint and
# pointing-loss checks.
BEAMWIDTH_K = 0.886


class CalcError(ValueError):
    """Raised when an engineering calculation is undefined for the supplied inputs."""


def _finite(name: str, v) -> float:
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        raise CalcError(f"{name} must be a number, got {v!r}")
    if not math.isfinite(v):
        raise CalcError(f"{name} must be finite, got {v!r}")
    return float(v)


def _positive(name: str, v) -> float:
    x = _finite(name, v)
    if x <= 0.0:
        raise CalcError(f"{name} must be > 0, got {x}")
    return x


def _non_negative(name: str, v) -> float:
    x = _finite(name, v)
    if x < 0.0:
        raise CalcError(f"{name} must be >= 0, got {x}")
    return x


def _fraction(name: str, v, *, allow_zero=False) -> float:
    x = _finite(name, v)
    if (x < 0.0 if allow_zero else x <= 0.0) or x > 1.0:
        raise CalcError(f"{name} must be in {'[0' if allow_zero else '(0'}, 1], got {x}")
    return x


# ==========================================================================================
# Orbit
# ==========================================================================================
def semi_major_axis_km(altitude_km: float) -> float:
    return R_EARTH_KM + _positive("altitude_km", altitude_km)


def orbital_period_s(altitude_km: float) -> float:
    """Circular-orbit period T = 2*pi*sqrt(a^3/mu), seconds."""
    a = semi_major_axis_km(altitude_km)
    return 2.0 * math.pi * math.sqrt(a ** 3 / MU_EARTH_KM3_S2)


def orbits_per_day(altitude_km: float) -> float:
    return SECONDS_PER_DAY / orbital_period_s(altitude_km)


def orbital_velocity_ms(altitude_km: float) -> float:
    """Circular orbital speed sqrt(mu/a), m/s."""
    return math.sqrt(MU_EARTH_KM3_S2 / semi_major_axis_km(altitude_km)) * 1000.0


def eclipse_fraction(altitude_km: float, beta_deg: float = 0.0) -> float:
    """
    Fraction of a circular orbit spent in the cylindrical Earth shadow.
    f = (1/pi) * acos( sqrt(h^2 + 2*R*h) / ((R+h)*cos(beta)) ),  0 above the critical beta.
    beta = 0 is the worst case (longest eclipse).
    """
    h = _positive("altitude_km", altitude_km)
    beta = _finite("beta_deg", beta_deg)
    if not 0.0 <= abs(beta) <= 90.0:
        raise CalcError(f"beta_deg must be within [-90, 90], got {beta}")
    r = R_EARTH_KM
    cos_b = math.cos(math.radians(beta))
    if cos_b <= 0.0:
        return 0.0
    arg = math.sqrt(h * h + 2.0 * r * h) / ((r + h) * cos_b)
    if arg >= 1.0:
        return 0.0
    return math.acos(arg) / math.pi


def nodal_precession_deg_per_day(altitude_km: float, inclination_deg: float) -> float:
    """J2 secular RAAN drift of a circular orbit, deg/day (negative = westward)."""
    a = semi_major_axis_km(altitude_km)
    inc = _finite("inclination_deg", inclination_deg)
    if not 0.0 <= inc <= 180.0:
        raise CalcError(f"inclination_deg must be within [0, 180], got {inc}")
    n = math.sqrt(MU_EARTH_KM3_S2 / a ** 3)                       # rad/s
    rate = -1.5 * J2 * (R_EARTH_KM / a) ** 2 * n * math.cos(math.radians(inc))
    return math.degrees(rate) * SECONDS_PER_DAY


def sso_nodal_rate_deg_per_day() -> float:
    """RAAN rate that keeps the orbit plane fixed relative to the Sun (+360 deg per tropical year)."""
    return 360.0 / TROPICAL_YEAR_DAYS


def sso_inclination_deg(altitude_km: float) -> float:
    """Inclination giving the sun-synchronous nodal rate for a circular orbit at this altitude."""
    a = semi_major_axis_km(altitude_km)
    n = math.sqrt(MU_EARTH_KM3_S2 / a ** 3)
    rate = math.radians(sso_nodal_rate_deg_per_day()) / SECONDS_PER_DAY      # rad/s
    cos_i = -rate / (1.5 * J2 * (R_EARTH_KM / a) ** 2 * n)
    if abs(cos_i) > 1.0:
        raise CalcError(f"no sun-synchronous inclination exists at {altitude_km} km")
    return math.degrees(math.acos(cos_i))


def ltan_drift_min_per_day(altitude_km: float, inclination_deg: float) -> float:
    """
    Local-time drift of the ascending node per day relative to an exact SSO, minutes/day
    (1 degree of RAAN = 4 minutes of local solar time). Positive = node drifts to later local time.
    """
    actual = nodal_precession_deg_per_day(altitude_km, inclination_deg)
    return (actual - sso_nodal_rate_deg_per_day()) * 4.0


def max_pass_duration_s(altitude_km: float, min_elevation_deg: float) -> float:
    """
    Duration of an overhead pass above a minimum elevation (Earth rotation neglected), seconds.
    Earth-central half-angle lambda = acos(R*cos(el)/(R+h)) - el ;  t = T * (2*lambda)/(2*pi).
    """
    h = _positive("altitude_km", altitude_km)
    el = _finite("min_elevation_deg", min_elevation_deg)
    if not 0.0 <= el < 90.0:
        raise CalcError(f"min_elevation_deg must be within [0, 90), got {el}")
    el_r = math.radians(el)
    lam = math.acos(R_EARTH_KM * math.cos(el_r) / (R_EARTH_KM + h)) - el_r
    return orbital_period_s(h) * lam / math.pi


# ==========================================================================================
# SAR geometry and waveform
# ==========================================================================================
def incidence_angle_deg(altitude_km: float, look_angle_deg: float) -> Optional[float]:
    """
    Local incidence angle at the ground for an off-nadir look angle (spherical Earth):
    sin(theta_inc) = (R+h)/R * sin(look).  Returns None if the beam misses the Earth (limb).
    """
    h = _positive("altitude_km", altitude_km)
    look = _finite("look_angle_deg", look_angle_deg)
    if not 0.0 <= look < 90.0:
        raise CalcError(f"look_angle_deg must be within [0, 90), got {look}")
    s = (R_EARTH_KM + h) / R_EARTH_KM * math.sin(math.radians(look))
    if s > 1.0:
        return None
    return math.degrees(math.asin(s))


def look_angle_limb_deg(altitude_km: float) -> float:
    """Largest look angle that still intersects the Earth: asin(R/(R+h))."""
    h = _positive("altitude_km", altitude_km)
    return math.degrees(math.asin(R_EARTH_KM / (R_EARTH_KM + h)))


def slant_range_m(altitude_km: float, look_angle_deg: float) -> float:
    """Slant range to the ground at the given look angle (spherical Earth), metres."""
    h = _positive("altitude_km", altitude_km)
    inc = incidence_angle_deg(h, look_angle_deg)
    if inc is None:
        raise CalcError("look angle does not intersect the Earth")
    look = math.radians(look_angle_deg)
    if look == 0.0:
        return h * 1000.0
    gamma = math.radians(inc) - look                 # Earth-central angle
    return R_EARTH_KM * math.sin(gamma) / math.sin(look) * 1000.0


def wavelength_m(frequency_ghz: float) -> float:
    return C_M_S / (_positive("frequency_ghz", frequency_ghz) * 1e9)


def sar_slant_range_resolution_m(bandwidth_mhz: float) -> float:
    """Slant-range resolution c / (2 B)."""
    return C_M_S / (2.0 * _positive("bandwidth_mhz", bandwidth_mhz) * 1e6)


def sar_ground_range_resolution_m(bandwidth_mhz: float, incidence_deg: float) -> float:
    """Ground-range resolution c / (2 B sin(theta_inc)) (flat-terrain approximation)."""
    inc = _positive("incidence_deg", incidence_deg)
    if inc >= 90.0:
        raise CalcError("incidence_deg must be < 90")
    return sar_slant_range_resolution_m(bandwidth_mhz) / math.sin(math.radians(inc))


def sar_stripmap_azimuth_resolution_m(antenna_length_m: float) -> float:
    """Best-case stripmap azimuth resolution L_a / 2 (unweighted, fully focused)."""
    return _positive("antenna_length_m", antenna_length_m) / 2.0


def effective_radar_velocity_ms(altitude_km: float) -> float:
    """
    First-order effective velocity sqrt(V_s * V_g) with V_g = V_s * R/(R+h).
    Earth rotation and orbit eccentricity are neglected.
    """
    v_s = orbital_velocity_ms(altitude_km)
    v_g = v_s * R_EARTH_KM / (R_EARTH_KM + altitude_km)
    return math.sqrt(v_s * v_g)


def sar_prf_min_hz(altitude_km: float, antenna_length_m: float) -> float:
    """Azimuth sampling limit: PRF >= Doppler bandwidth ~ 2*V_eff / L_a."""
    return 2.0 * effective_radar_velocity_ms(altitude_km) / _positive("antenna_length_m", antenna_length_m)


def sar_slant_swath_m(ground_swath_km: float, incidence_deg: float) -> float:
    """Slant-range extent of a ground swath: W_g * sin(theta_inc) (flat approximation)."""
    inc = _positive("incidence_deg", incidence_deg)
    return _positive("ground_swath_km", ground_swath_km) * 1000.0 * math.sin(math.radians(inc))


def sar_receive_window_s(slant_swath_m: float, pulse_width_us: float) -> float:
    """Echo window 2*dR/c plus the transmitted pulse length (TX and RX share one aperture)."""
    return 2.0 * _positive("slant_swath_m", slant_swath_m) / C_M_S + _positive("pulse_width_us", pulse_width_us) * 1e-6


def sar_prf_max_hz(slant_swath_m: float, pulse_width_us: float) -> float:
    """Range-ambiguity / TX-RX timing limit: PRF <= 1 / (2*dR/c + tau)."""
    return 1.0 / sar_receive_window_s(slant_swath_m, pulse_width_us)


def sar_duty_cycle(pulse_width_us: float, prf_hz: float) -> float:
    """Transmit duty cycle tau * PRF (dimensionless fraction)."""
    return _positive("pulse_width_us", pulse_width_us) * 1e-6 * _positive("prf_hz", prf_hz)


def sar_raw_data_rate_bps(prf_hz: float, sampling_rate_mhz: float, receive_window_s: float,
                          bits_per_sample: float) -> float:
    """Raw complex (I and Q) data rate while imaging: PRF * (fs * window) * 2 * bits."""
    return (_positive("prf_hz", prf_hz)
            * _positive("sampling_rate_mhz", sampling_rate_mhz) * 1e6
            * _positive("receive_window_s", receive_window_s)
            * 2.0 * _positive("bits_per_sample", bits_per_sample))


def beamwidth_deg(wavelength_m_: float, aperture_m: float) -> float:
    """3 dB beamwidth ~ 0.886 * lambda / D, degrees (see BEAMWIDTH_K)."""
    return math.degrees(BEAMWIDTH_K * _positive("wavelength_m", wavelength_m_) / _positive("aperture_m", aperture_m))


def swath_elevation_extent_deg(ground_swath_km: float, incidence_deg: float, slant_range_m_: float) -> float:
    """Elevation angle subtended by a ground swath: W_g * cos(theta_inc) / R_slant, degrees."""
    inc = _positive("incidence_deg", incidence_deg)
    return math.degrees(_positive("ground_swath_km", ground_swath_km) * 1000.0
                        * math.cos(math.radians(inc)) / _positive("slant_range_m", slant_range_m_))


def pointing_loss_db(pointing_error_deg: float, beamwidth_deg_: float) -> float:
    """One-way gain loss for a pointing error, parabolic main-lobe approximation 12*(e/theta_3dB)^2 dB."""
    return 12.0 * (_non_negative("pointing_error_deg", pointing_error_deg)
                   / _positive("beamwidth_deg", beamwidth_deg_)) ** 2


def beamwidth_from_gain_deg(gain_dbi: float) -> float:
    """Circular-aperture rule of thumb theta_3dB ~ sqrt(41253 / G) degrees (G linear)."""
    g = 10.0 ** (_finite("gain_dbi", gain_dbi) / 10.0)
    return math.sqrt(41253.0 / g)


# ==========================================================================================
# Power, thermal, propulsion, data
# ==========================================================================================
def required_orbit_average_generation_w(avg_load_w: float, eclipse_fraction_: float,
                                        battery_roundtrip_efficiency: float) -> float:
    """
    Orbit-average array power needed to serve a uniform load and recharge the battery:
        P_gen >= P_load * (1 - f_e + f_e / eta_rt)
    (sunlit load served directly; eclipse energy passes through the battery once).
    """
    p = _non_negative("avg_load_w", avg_load_w)
    f = _fraction("eclipse_fraction", eclipse_fraction_, allow_zero=True)
    eta = _fraction("battery_roundtrip_efficiency", battery_roundtrip_efficiency)
    return p * (1.0 - f + f / eta)


def degraded_generation_w(bol_generation_w: float, degradation_percent_per_year: float, years: float) -> float:
    """End-of-life generation BOL * (1 - d)^years with d given in percent per year."""
    g = _positive("bol_generation_w", bol_generation_w)
    d = _finite("degradation_percent_per_year", degradation_percent_per_year)
    if not 0.0 <= d < 100.0:
        raise CalcError("degradation_percent_per_year must be within [0, 100)")
    return g * (1.0 - d / 100.0) ** _non_negative("years", years)


def battery_cycles(altitude_km: float, mission_years: float) -> float:
    """Number of orbit (eclipse) cycles over the mission, one battery cycle per orbit."""
    return orbits_per_day(altitude_km) * TROPICAL_YEAR_DAYS * _positive("mission_years", mission_years)


def energy_wh(power_w: float, duration_s: float) -> float:
    return _non_negative("power_w", power_w) * _non_negative("duration_s", duration_s) / 3600.0


def adiabatic_temp_rise_k(heat_w: float, duration_s: float, thermal_mass_j_per_k: float) -> float:
    """Upper bound on temperature rise: all heat stored, no rejection, dT = Q*t/C."""
    return (_non_negative("heat_w", heat_w) * _non_negative("duration_s", duration_s)
            / _positive("thermal_mass_j_per_k", thermal_mass_j_per_k))


def tsiolkovsky_delta_v_ms(isp_s: float, initial_mass_kg: float, propellant_mass_kg: float) -> float:
    """Ideal rocket equation dV = Isp * g0 * ln(m0 / (m0 - m_prop))."""
    isp = _positive("isp_s", isp_s)
    m0 = _positive("initial_mass_kg", initial_mass_kg)
    mp = _non_negative("propellant_mass_kg", propellant_mass_kg)
    if mp >= m0:
        raise CalcError("propellant mass must be less than initial mass")
    return isp * G0_M_S2 * math.log(m0 / (m0 - mp))


def data_volume_gb(rate_bps: float, duration_s: float) -> float:
    """Decimal gigabytes (1 GB = 1e9 bytes) for a data rate sustained over a duration."""
    return _non_negative("rate_bps", rate_bps) * _non_negative("duration_s", duration_s) / 8.0 / 1e9


def downlink_capacity_gb_per_day(rate_mbps: float, contact_min_per_day: float) -> float:
    """Net downlinkable decimal gigabytes per day for a net link rate and daily contact time."""
    return _positive("rate_mbps", rate_mbps) * 1e6 * _non_negative("contact_min_per_day", contact_min_per_day) * 60.0 / 8.0 / 1e9
