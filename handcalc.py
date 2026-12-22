"""
Independent re-derivations of the engineering relations used by the verification layer.

These deliberately do NOT import expert_system.verification.calculations: a test that compares the production
code with itself proves nothing. Each function is the textbook relation written out again, so an error in either
copy shows up as a disagreement.
"""

import math

R_E = 6378.137            # km
MU = 398600.4418          # km^3/s^2
C = 299_792_458.0         # m/s
G0 = 9.80665
YEAR_D = 365.2421897


def period_s(h_km):
    a = R_E + h_km
    return 2 * math.pi * math.sqrt(a ** 3 / MU)


def orbits_per_day(h_km):
    return 86400.0 / period_s(h_km)


def eclipse_fraction_beta0(h_km):
    """Cylindrical shadow, beta = 0: the shadow half-angle satisfies sin(rho) = R/(R+h)."""
    return math.asin(R_E / (R_E + h_km)) / math.pi


def incidence_deg(h_km, look_deg):
    return math.degrees(math.asin((R_E + h_km) / R_E * math.sin(math.radians(look_deg))))


def limb_look_deg(h_km):
    return math.degrees(math.asin(R_E / (R_E + h_km)))


def slant_range_m(h_km, look_deg):
    """Law of sines in the Earth-centre / satellite / ground triangle."""
    inc = math.radians(incidence_deg(h_km, look_deg))
    look = math.radians(look_deg)
    earth_angle = inc - look
    return R_E * math.sin(earth_angle) / math.sin(look) * 1000.0


def v_eff_ms(h_km):
    vs = math.sqrt(MU / (R_E + h_km)) * 1000
    vg = vs * R_E / (R_E + h_km)
    return math.sqrt(vs * vg)


def prf_floor_hz(h_km, antenna_len_m):
    return 2 * v_eff_ms(h_km) / antenna_len_m


def echo_window_s(h_km, look_deg, swath_km, tau_us):
    inc = math.radians(incidence_deg(h_km, look_deg))
    slant_swath = swath_km * 1000 * math.sin(inc)
    return 2 * slant_swath / C + tau_us * 1e-6, slant_swath


def prf_ceiling_hz(h_km, look_deg, swath_km, tau_us):
    return 1.0 / echo_window_s(h_km, look_deg, swath_km, tau_us)[0]


def raw_rate_bps(h_km, look_deg, swath_km, tau_us, prf, fs_mhz, bits):
    win, _ = echo_window_s(h_km, look_deg, swath_km, tau_us)
    return prf * (fs_mhz * 1e6 * win) * 2 * bits


def ground_range_res_m(bw_mhz, h_km, look_deg):
    return C / (2 * bw_mhz * 1e6 * math.sin(math.radians(incidence_deg(h_km, look_deg))))


def required_generation_w(avg_w, f_ecl, eta):
    return avg_w * (1 - f_ecl + f_ecl / eta)


def v2_average_demand_w(h_km, bus, p_img, p_sb, t_img_min):
    f = t_img_min * 60 / period_s(h_km)
    return bus + p_sb * (1 - f) + p_img * f
