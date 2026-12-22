"""
Evaluator registry. Each evaluator implements ONE verification check and is referenced by name
from knowledge_base/verification_rules.json, which holds all metadata (requirement text, basis,
reference, severity, thresholds). Evaluators contain the engineering logic only.

Conventions
-----------
* Status semantics:  FAIL   = constraint demonstrably violated by the declared inputs
                     WARNING= violated against a screening criterion, or inside a margin band
                     PASS   = the check, as defined, found no violation (see its limitations)
                     NOT EVALUATED = required information is missing or the model cannot decide
* "Bounding": when an optional loss/margin term is missing, the best-case bound is computed.
  A violation under the best case is a definitive FAIL; otherwise the result is NOT EVALUATED
  (never a PASS that silently relies on an invented value).
* No input is ever defaulted silently. Assumptions are recorded via ``ctx.assume``.
"""

from __future__ import annotations

import math
from typing import Callable, Dict, List, Optional, Tuple

from expert_system.verification import calculations as calc
from expert_system.verification.context import EvalContext, MissingInputs, Outcome, provenance_of
from expert_system.verification.models import NON_USER_PROVENANCE, Provenance, Status
from expert_system.verification.schema import form_factor_units

EVALUATORS: Dict[str, Callable[[EvalContext], Outcome]] = {}

SAR_PAYLOAD = "synthetic_aperture_radar_sar"


def evaluator(name: str):
    def deco(fn):
        EVALUATORS[name] = fn
        return fn
    return deco


def g(x: float, digits: int = 4) -> str:
    """Compact significant-figure formatting."""
    if x == 0:
        return "0"
    if abs(x) >= 1e6 or abs(x) < 1e-3:
        return f"{x:.{digits - 1}e}"
    if abs(x) >= 10 ** digits:          # 'g' would switch to exponent form here; keep plain digits
        return f"{x:.0f}"
    return f"{x:.{digits}g}"


# ==========================================================================================
# shared helpers
# ==========================================================================================
def _orbit(c: EvalContext) -> Tuple[float, float, float]:
    """(altitude_km, period_s, eclipse_fraction). Worst-case beta = 0 unless declared."""
    h = c.need("orbit_altitude_km")[0]
    beta = c.get("orbit_beta_angle_deg")
    if beta is None:
        beta = 0.0
        c.assume("Sun beta angle 0 deg (longest eclipse) because orbit_beta_angle_deg was not declared; "
                 "conservative for energy storage.")
    return h, calc.orbital_period_s(h), calc.eclipse_fraction(h, beta)


def _is_sar(c: EvalContext) -> bool:
    return c.get("payload_type") == SAR_PAYLOAD


_SAR_POWER = ("bus_average_power_w", "sar_imaging_dc_power_w", "sar_standby_power_w",
              "sar_imaging_time_per_orbit_min")


def _declared(c: EvalContext, name: str) -> bool:
    """True if the parameter is present in working memory at all - even if it failed validation."""
    return c.wm.has(name) and c.wm.get_value(name) is not None


def _user_declared(c: EvalContext, name: str) -> bool:
    """True if the user (not a rule or an engine default) stated a VALID value for the parameter."""
    return c.has(name) and provenance_of(c.wm.get_fact(name).source) == Provenance.USER_DECLARED


def _demand(c: EvalContext, period_s: float) -> Dict[str, float]:
    """
    Orbit-average and peak electrical demand.

    Detailed SAR+bus inputs take precedence. The legacy whole-spacecraft inputs are used ONLY when none of the
    detailed inputs has been declared. If the user started the detailed path (declared some of them) but one is
    missing or failed validation, the check is NOT EVALUATED: silently substituting the whole-spacecraft figure -
    typically a rule-derived estimate - would answer a different question than the one the user posed.
    ``peak_declared`` is False when the peak had to be taken equal to the average (a best-case bound).
    """
    if _is_sar(c):
        present = [n for n in _SAR_POWER if c.has(n)]
        if len(present) == len(_SAR_POWER):
            bus, p_img, p_sb, t_img = c.need(*_SAR_POWER)
            t_img_s = t_img * 60.0
            if t_img_s > period_s:
                raise calc.CalcError(
                    f"sar_imaging_time_per_orbit_min ({g(t_img)} min) exceeds the orbital period "
                    f"({g(period_s / 60)} min); see VER-CFG-002")
            f = t_img_s / period_s
            c.assume("Bus load is held at its orbit-average value while the SAR images "
                     "(no separate bus peak load was declared).")
            return {"avg_w": bus + p_sb * (1 - f) + p_img * f, "peak_w": bus + p_img, "peak_declared": True,
                    "img_fraction": f, "bus_w": bus, "p_img_w": p_img, "p_standby_w": p_sb,
                    "t_img_s": t_img_s, "source": "SAR + bus power inputs"}
        if any(_declared(c, n) for n in _SAR_POWER):
            c.need(*_SAR_POWER)      # raises InvalidInputs / MissingInputs naming exactly what is unusable
        if not c.has("average_power_consumption_w"):
            raise MissingInputs([n for n in _SAR_POWER if n not in present])
    avg = c.need("average_power_consumption_w")[0]
    peak = c.get("peak_power_requirement_w")
    for n in ("average_power_consumption_w", "peak_power_requirement_w"):
        if n in c.used and c.provenance(n) == Provenance.RULE_DERIVED:
            c.assume(f"{n} is a rule-derived estimate from {_src(c, n)}, not a value the user declared.")
    return {"avg_w": avg, "peak_w": peak if peak is not None else avg, "peak_declared": peak is not None,
            "img_fraction": 0.0, "bus_w": avg, "p_img_w": 0.0, "p_standby_w": 0.0, "t_img_s": 0.0,
            "source": "whole-spacecraft power inputs"}


def _src(c: EvalContext, name: str) -> str:
    """Human-readable origin of a used input: the rule id for rule-derived values, else the raw source label."""
    raw = c.used[name].source
    return raw.split("rule:", 1)[1] if raw.startswith("rule:") else raw


def _prov_note(c: EvalContext, name: str) -> str:
    p = c.provenance(name)
    if p == Provenance.RULE_DERIVED:
        return f" (value is a rule-derived estimate from {_src(c, name)}, not a user declaration)"
    return ""


def _margin(capability: float, demand: float) -> float:
    return (capability - demand) / demand if demand > 0 else math.inf


def _margin_outcome(capability: float, demand: float, warn_below: float, what: str, unit: str,
                    cap_label: str, dem_label: str) -> Tuple[Status, float, str]:
    m = _margin(capability, demand)
    if m < 0:
        return Status.FAIL, m, f"{cap_label} {g(capability)} {unit} is below {dem_label} {g(demand)} {unit} ({what} deficit {g(-m * 100)}%)."
    if m < warn_below:
        return Status.WARNING, m, (f"{cap_label} {g(capability)} {unit} meets {dem_label} {g(demand)} {unit} but the margin "
                                   f"{g(m * 100)}% is below the {g(warn_below * 100)}% screening margin.")
    return Status.PASS, m, f"{cap_label} {g(capability)} {unit} exceeds {dem_label} {g(demand)} {unit} (margin {g(m * 100)}%)."


def _sar_chain(c: EvalContext) -> Dict[str, float]:
    """Waveform/geometry/data-rate chain shared by several checks."""
    h, look, swath, tau, prf, fs, bits = c.need(
        "orbit_altitude_km", "sar_look_angle_deg", "sar_swath_width_km", "sar_pulse_width_us",
        "sar_prf_hz", "sar_range_sampling_rate_mhz", "sar_bits_per_sample")
    inc = calc.incidence_angle_deg(h, look)
    if inc is None:
        raise calc.CalcError(f"look angle {g(look)} deg does not intersect the Earth (limb at "
                             f"{g(calc.look_angle_limb_deg(h))} deg); see VER-SAR-001")
    if inc <= 0:
        raise calc.CalcError("look angle 0 deg gives zero incidence; swath geometry undefined")
    dr = calc.sar_slant_swath_m(swath, inc)
    window = calc.sar_receive_window_s(dr, tau)
    rate = calc.sar_raw_data_rate_bps(prf, fs, window, bits)
    return {"h": h, "inc": inc, "slant_swath_m": dr, "window_s": window, "rate_bps": rate,
            "prf": prf, "fs": fs, "tau": tau, "bits": bits, "swath": swath, "look": look,
            "samples_per_pulse": fs * 1e6 * window}


def _daily_volume_gb(c: EvalContext, period_s: float, h: float) -> Tuple[float, str]:
    """
    Daily payload data volume, preferring the SAR waveform calculation over a legacy figure.

    A rule-derived default volume is never substituted for waveform inputs the user started to declare but that are
    missing or invalid: the check is NOT EVALUATED instead. A volume the USER declared may still be used.
    """
    sar_needs = ("sar_look_angle_deg", "sar_swath_width_km", "sar_pulse_width_us", "sar_prf_hz",
                 "sar_range_sampling_rate_mhz", "sar_bits_per_sample", "sar_imaging_time_per_orbit_min")
    if _is_sar(c) and all(c.has(n) for n in sar_needs):
        ch = _sar_chain(c)
        t_img = c.need("sar_imaging_time_per_orbit_min")[0] * 60.0
        if t_img > period_s:
            raise calc.CalcError("sar_imaging_time_per_orbit_min exceeds the orbital period; see VER-CFG-002")
        gb = calc.data_volume_gb(ch["rate_bps"], t_img) * calc.orbits_per_day(h)
        c.calculated("daily_data_volume_gb", gb, "GB/day", "SAR raw rate x imaging time x orbits/day")
        return gb, "calculated from the SAR waveform inputs"
    if _is_sar(c) and any(_declared(c, n) for n in sar_needs) and not _user_declared(c, "daily_data_volume_mb"):
        c.need(*sar_needs)           # raises InvalidInputs / MissingInputs; no rule-derived volume is substituted
    if c.has("daily_data_volume_mb"):
        mb = c.need("daily_data_volume_mb")[0]
        return mb / 1000.0, "declared daily_data_volume_mb" + _prov_note(c, "daily_data_volume_mb")
    raise MissingInputs(["daily_data_volume_mb"] if not _is_sar(c) else
                        [n for n in sar_needs if not c.has(n)])


def _required_delta_v(c: EvalContext) -> Tuple[float, List[str], float]:
    """
    Delta-v the PROPULSION system must provide: mission requirement + disposal if no drag sail.
    Returns (total_m_s, description_parts, user_declared_part_m_s). The disposal part is a rule-derived
    estimate (RULE_ORB_010), so the declared part is reported separately.
    """
    parts: List[str] = []
    total = 0.0
    declared = 0.0
    dv = c.get("required_delta_v_ms")
    if dv is not None:
        total += dv
        declared += dv
        parts.append(f"mission requirement {g(dv)} m/s (declared)")
    disp = c.get("required_deorbit_delta_v_ms")
    if disp is not None and not c.get("has_drag_sail", False):
        total += disp
        parts.append(f"disposal {g(disp)} m/s (rule-derived, {_src(c, 'required_deorbit_delta_v_ms')})")
    if not parts:
        raise MissingInputs(["required_delta_v_ms"])
    return total, parts, declared


# ==========================================================================================
# CFG - configuration
# ==========================================================================================
@evaluator("input_validation")
def ev_input_validation(c: EvalContext) -> Outcome:
    issues = c._invalid
    if not issues:
        return Outcome(Status.PASS, "Every supplied parameter known to the input schema passed type, "
                       "finiteness and plausibility-range validation.", actual="0 invalid inputs",
                       limitations=["Plausibility ranges catch unit errors and typos; they do not validate engineering intent."])
    listing = "; ".join(f"{k}={c.wm.get_value(k)!r} ({v})" for k, v in sorted(issues.items()))
    return Outcome(Status.FAIL, f"{len(issues)} supplied input(s) are invalid and were excluded from every dependent "
                   f"check: {listing}.", actual=f"{len(issues)} invalid input(s): " + ", ".join(sorted(issues)),
                   corrective_action="Correct the listed inputs (check units and magnitude) and re-run verification.",
                   metrics={"invalid_input_count": float(len(issues))})


@evaluator("input_consistency")
def ev_input_consistency(c: EvalContext) -> Outcome:
    """
    Cross-parameter contradictions. A contradiction between two USER-declared values is a FAIL. If either value
    is a rule-derived estimate or an engine default, the user did not state it, so the finding is a WARNING that
    names the estimate (the user may simply not have been asked for that value).
    """
    firm: List[str] = []      # contradictions between user-declared values
    soft: List[str] = []      # contradictions that involve a value OrbitForge estimated
    checked = 0

    def record(text: str, *names: str) -> None:
        estimated = [n for n in names if c.provenance(n) in NON_USER_PROVENANCE]
        if not estimated:
            firm.append(text)
        else:
            who = ", ".join(f"{n} ({c.used[n].source})" for n in estimated)
            soft.append(f"{text} [involves an OrbitForge estimate, not a user declaration: {who}]")

    if c.has("orbit_altitude_km") and c.has("sar_imaging_time_per_orbit_min") and c.get("orbit_type") not in ("lunar_orbit", "interplanetary"):
        h, t, _ = _orbit(c)
        checked += 1
        t_img = c.need("sar_imaging_time_per_orbit_min")[0]
        if t_img * 60 > t:
            record(f"imaging time per orbit {g(t_img)} min exceeds the orbital period {g(t / 60)} min",
                   "sar_imaging_time_per_orbit_min", "orbit_altitude_km")
    if c.has("sar_range_sampling_rate_mhz") and c.has("sar_bandwidth_mhz"):
        checked += 1
        fs, bw = c.need("sar_range_sampling_rate_mhz", "sar_bandwidth_mhz")
        if fs < bw:
            record(f"complex sampling rate {g(fs)} MHz is below the signal bandwidth {g(bw)} MHz (aliasing)",
                   "sar_range_sampling_rate_mhz", "sar_bandwidth_mhz")
    if c.has("peak_power_requirement_w") and c.has("average_power_consumption_w"):
        checked += 1
        pk, av = c.need("peak_power_requirement_w", "average_power_consumption_w")
        if pk < av:
            record(f"peak power {g(pk)} W is below average power {g(av)} W",
                   "peak_power_requirement_w", "average_power_consumption_w")
    if c.has("propellant_mass_kg") and c.get("has_propulsion_system") is False:
        checked += 1
        mp = c.need("propellant_mass_kg")[0]
        if mp > 0:
            record(f"{g(mp)} kg of propellant is declared but has_propulsion_system is false",
                   "propellant_mass_kg", "has_propulsion_system")
    if c.has("sar_standby_power_w") and c.has("sar_imaging_dc_power_w"):
        checked += 1
        sb, im = c.need("sar_standby_power_w", "sar_imaging_dc_power_w")
        if sb > im:
            record(f"SAR standby power {g(sb)} W exceeds imaging power {g(im)} W",
                   "sar_standby_power_w", "sar_imaging_dc_power_w")
    if checked == 0:
        return Outcome(Status.NOT_EVALUATED, "No pair of declared inputs that can contradict each other was supplied.",
                       missing=["sar_imaging_time_per_orbit_min", "peak_power_requirement_w", "average_power_consumption_w"])
    if firm:
        extra = (" Further contradictions involving OrbitForge estimates: " + "; ".join(soft) + ".") if soft else ""
        return Outcome(Status.FAIL, "Declared inputs contradict each other: " + "; ".join(firm) + "." + extra,
                       actual="; ".join(firm),
                       corrective_action="Resolve the contradiction before relying on any dependent verification result.")
    if soft:
        return Outcome(Status.WARNING, "Inputs contradict each other, but each contradiction involves a value that OrbitForge estimated "
                       "rather than the user declaring: " + "; ".join(soft) + ".", actual="; ".join(soft),
                       corrective_action="Declare the estimated value explicitly (or correct the declared one) so the contradiction can be "
                                         "resolved; the estimate is a rule-base default, not a design value.")
    return Outcome(Status.PASS, f"{checked} cross-parameter consistency test(s) found no contradiction between declared inputs.",
                   actual=f"{checked} test(s), 0 conflicts",
                   limitations=["Only the listed cross-parameter tests are performed (imaging time vs orbit period, sampling rate vs "
                                "bandwidth, peak vs average power, propellant vs propulsion flag, SAR standby vs imaging power)."])


# ==========================================================================================
# MSN - mission architecture
# ==========================================================================================
@evaluator("form_factor_vs_minimum")
def ev_form_factor_vs_minimum(c: EvalContext) -> Outcome:
    ff, min_ff = c.need("form_factor", "min_form_factor")
    u, umin = form_factor_units(ff), form_factor_units(min_ff)
    if u is None or umin is None:
        return Outcome(Status.NOT_EVALUATED, f"Form factors '{ff}' / '{min_ff}' could not be compared.")
    if u < umin:
        return Outcome(Status.FAIL, f"Selected form factor {ff} ({g(u)} U) is smaller than the minimum {min_ff} "
                       f"({g(umin)} U) concluded by the production rule base" + _prov_note(c, "min_form_factor") +
                       ". This is an OrbitForge rule conclusion, not a published requirement.",
                       actual=f"{ff} < {min_ff}", metrics={"selected_u": u, "minimum_u": umin},
                       corrective_action=f"Increase the form factor to at least {min_ff} or change the payload.")
    return Outcome(Status.PASS, f"Selected form factor {ff} is at least the rule-derived minimum {min_ff}.",
                   actual=f"{ff} >= {min_ff}", metrics={"selected_u": u, "minimum_u": umin},
                   limitations=["The minimum comes from a production rule; fit of the actual hardware is not demonstrated."])


SAR_CORE_INPUTS = (
    "orbit_altitude_km", "sar_center_frequency_ghz", "sar_bandwidth_mhz", "sar_pulse_width_us", "sar_prf_hz",
    "sar_peak_pulse_rf_power_w", "sar_antenna_length_m", "sar_antenna_width_m", "sar_look_angle_deg",
    "sar_swath_width_km", "sar_range_sampling_rate_mhz", "sar_bits_per_sample", "sar_imaging_dc_power_w",
    "sar_imaging_time_per_orbit_min", "bus_average_power_w", "sar_standby_power_w",
    "sar_azimuth_resolution_requirement_m", "sar_ground_range_resolution_requirement_m",
    "eps_orbit_average_generation_bol_w", "battery_capacity_wh", "onboard_storage_gb",
    "downlink_data_rate_mbps", "ground_contact_minutes_per_day", "adcs_pointing_capability_deg",
    "estimated_dry_mass_kg",
)


@evaluator("sar_completeness")
def ev_sar_completeness(c: EvalContext) -> Outcome:
    missing = [n for n in SAR_CORE_INPUTS if not c.has(n)]
    total = len(SAR_CORE_INPUTS)
    if missing:
        return Outcome(Status.NOT_EVALUATED,
                       f"{total - len(missing)} of {total} core SAR parameters are declared; {len(missing)} are missing, so the SAR "
                       "checks that depend on them cannot be evaluated. OrbitForge does not invent missing values.",
                       actual=f"{total - len(missing)} of {total} core parameters declared",
                       missing=missing, metrics={"declared": float(total - len(missing)), "required": float(total)},
                       corrective_action="Declare the missing parameters (see the Missing Requirements register for why each matters).")
    for n in SAR_CORE_INPUTS:
        c.need(n)
    return Outcome(Status.PASS, f"All {total} core SAR parameters used by OrbitForge's SAR checks are declared. This establishes "
                   "completeness of the input set only; it does not show that the SAR configuration is feasible.",
                   actual=f"{total} of {total} core parameters declared", metrics={"declared": float(total), "required": float(total)},
                   limitations=["Completeness is not feasibility. See the SAR-specific checks for consistency results."])


_SAR_MISSION_TYPE = "sar_imaging"


@evaluator("mission_payload_consistency")
def ev_mission_payload_consistency(c: EvalContext) -> Outcome:
    mt, pt = c.need("mission_type", "payload_type")
    is_sar_payload = pt == SAR_PAYLOAD
    is_sar_mission = mt == _SAR_MISSION_TYPE
    if is_sar_payload != is_sar_mission:
        return Outcome(Status.FAIL, f"mission_type '{mt}' and payload_type '{pt}' disagree: a SAR imaging mission must carry the SAR "
                       "payload and vice versa.", actual=f"mission '{mt}' / payload '{pt}'",
                       corrective_action="Correct the mission type or the payload type.")
    return Outcome(Status.PASS, f"mission_type '{mt}' is consistent with payload_type '{pt}' with respect to SAR imaging.",
                   actual=f"mission '{mt}' / payload '{pt}'",
                   limitations=["Only the SAR <-> sar_imaging pairing is checked; other payload/mission pairings are not constrained."])


@evaluator("rule_feasibility_screen")
def ev_rule_feasibility_screen(c: EvalContext) -> Outcome:
    """
    Reports the production rule base's own system-validation conclusion (configuration_feasibility). The verification
    layer never asserts facts, so this only READS what the rules concluded.
    """
    ran = any(f.source == "default" or f.source.startswith("rule:") for f in c.wm.facts.values())
    feas = c.get("configuration_feasibility")
    if feas is None:
        if not ran:
            return Outcome(Status.NOT_EVALUATED, "The production rules have not been run on this working memory, so no feasibility "
                           "conclusion is available.", limitations=["Run the inference engine before verification."],
                           corrective_action="Run forward chaining (run_verification does this by default).")
        return Outcome(Status.PASS, "No production rule concluded that the declared configuration is infeasible.",
                       actual="no infeasibility conclusion",
                       limitations=["Absence of a conclusion reflects the coverage of the production rules only; it is not evidence that the "
                                    "configuration is feasible."])
    redesign = c.get("recommended_redesign")
    src = _src(c, "configuration_feasibility")
    hint = f" Rule-base redesign suggestion: {redesign}." if redesign else ""
    if str(feas).startswith("infeasible"):
        return Outcome(Status.FAIL, f"Rule {src} concluded '{feas}'. This is an OrbitForge production-rule screen, not a published "
                       f"requirement.{hint}", actual=str(feas), metrics={},
                       corrective_action=(f"Follow the redesign suggestion ({redesign}) or revise the declared configuration." if redesign
                                          else "Revise the declared configuration; see the rule's rationale."),
                       limitations=["A form-factor conclusion shares its root cause with VER-MSN-001; counting both overstates the number of "
                                    "independent problems."])
    return Outcome(Status.WARNING, f"Rule {src} concluded '{feas}', a value the verification layer does not classify.{hint}", actual=str(feas),
                   corrective_action="Review the rule conclusion.")


# ==========================================================================================
# SAR payload
# ==========================================================================================
@evaluator("sar_look_geometry")
def ev_sar_look_geometry(c: EvalContext) -> Outcome:
    h, look = c.need("orbit_altitude_km", "sar_look_angle_deg")
    inc = calc.incidence_angle_deg(h, look)
    limb = calc.look_angle_limb_deg(h)
    if inc is None:
        return Outcome(Status.FAIL, f"A look angle of {g(look)} deg does not intersect the Earth from {g(h)} km "
                       f"(limb at {g(limb)} deg). The beam would miss the ground.",
                       actual=f"look {g(look)} deg > limb {g(limb)} deg", metrics={"limb_look_deg": limb},
                       corrective_action="Reduce the look angle or raise the orbit altitude.")
    r = calc.slant_range_m(h, look)
    return Outcome(Status.PASS, f"Look angle {g(look)} deg intersects the Earth at an incidence angle of {g(inc)} deg, "
                   f"slant range {g(r / 1000)} km (limb look angle {g(limb)} deg).",
                   actual=f"incidence {g(inc)} deg; slant range {g(r / 1000)} km",
                   metrics={"incidence_deg": inc, "slant_range_km": r / 1000, "limb_look_deg": limb},
                   limitations=["Spherical Earth; no terrain. Whether this incidence angle suits the application is not judged."])


@evaluator("sar_range_resolution")
def ev_sar_range_resolution(c: EvalContext) -> Outcome:
    bw, h, look, req = c.need("sar_bandwidth_mhz", "orbit_altitude_km", "sar_look_angle_deg",
                              "sar_ground_range_resolution_requirement_m")
    inc = calc.incidence_angle_deg(h, look)
    if inc is None:
        raise calc.CalcError("look angle does not intersect the Earth; see VER-SAR-001")
    if inc <= 0:
        raise calc.CalcError("incidence angle is 0 deg; ground-range resolution undefined")
    slant = calc.sar_slant_range_resolution_m(bw)
    ground = calc.sar_ground_range_resolution_m(bw, inc)
    m = {"slant_resolution_m": slant, "ground_resolution_m": ground, "incidence_deg": inc, "requirement_m": req}
    if ground > req:
        need_bw = calc.C_M_S / (2 * req * math.sin(math.radians(inc)) * 1e6)
        return Outcome(Status.FAIL, f"Ground-range resolution c/(2B sin(inc)) = {g(ground)} m with B = {g(bw)} MHz at "
                       f"{g(inc)} deg incidence does not meet the {g(req)} m requirement (bandwidth needed >= {g(need_bw)} MHz).",
                       actual=f"{g(ground)} m", metrics={**m, "required_bandwidth_mhz": need_bw},
                       corrective_action=f"Increase signal bandwidth to at least {g(need_bw)} MHz, relax the requirement, or use a larger incidence angle.")
    return Outcome(Status.PASS, f"Ground-range resolution {g(ground)} m (slant {g(slant)} m) meets the {g(req)} m requirement.",
                   actual=f"{g(ground)} m", metrics=m,
                   limitations=["Theoretical resolution c/2B; window weighting and processing broaden the achieved value."])


@evaluator("sar_azimuth_resolution")
def ev_sar_azimuth_resolution(c: EvalContext) -> Outcome:
    mode = c.get("sar_imaging_mode")
    length, req = c.need("sar_antenna_length_m", "sar_azimuth_resolution_requirement_m")
    if mode is not None and mode != "stripmap":
        return Outcome(Status.NOT_EVALUATED, f"Imaging mode '{mode}' is not modelled: OrbitForge only implements the "
                       "stripmap azimuth-resolution relation L/2.", limitations=["Spotlight/ScanSAR resolution models are not implemented."])
    if mode is None:
        c.assume("Stripmap imaging mode assumed because sar_imaging_mode was not declared.")
    best = calc.sar_stripmap_azimuth_resolution_m(length)
    m = {"best_case_azimuth_resolution_m": best, "requirement_m": req}
    if best > req:
        need_len = 2 * req
        return Outcome(Status.FAIL, f"Best-case stripmap azimuth resolution L/2 = {g(best)} m (L = {g(length)} m) cannot "
                       f"meet the {g(req)} m requirement.", actual=f"{g(best)} m", metrics={**m, "antenna_length_needed_m": need_len},
                       corrective_action=f"Use an antenna of at most {g(need_len)} m along track (note: shorter antennas raise the PRF floor and reduce gain), "
                                         "change imaging mode, or relax the requirement.")
    return Outcome(Status.PASS, f"Best-case stripmap azimuth resolution {g(best)} m meets the {g(req)} m requirement "
                   "(necessary condition).", actual=f"{g(best)} m", metrics=m,
                   limitations=["Best case: processing weighting and look-averaging degrade achieved resolution; this PASS is a necessary condition."])


@evaluator("sar_prf_window")
def ev_sar_prf_window(c: EvalContext) -> Outcome:
    L, = c.need("sar_antenna_length_m")
    ch = _sar_chain(c)
    margin = c.param("prf_margin_fraction")
    c.assume("One echo window lies between consecutive transmit pulses (no interleaved / multiple-pulses-in-flight operation); "
             "the PRF ceiling is only valid under that assumption.")
    lo = calc.sar_prf_min_hz(ch["h"], L)
    hi = calc.sar_prf_max_hz(ch["slant_swath_m"], ch["tau"])
    prf = ch["prf"]
    m = {"prf_min_hz": lo, "prf_max_hz": hi, "prf_hz": prf, "slant_swath_m": ch["slant_swath_m"]}
    win = f"PRF window [{g(lo)}, {g(hi)}] Hz"
    if lo > hi:
        return Outcome(Status.FAIL, f"No valid PRF exists: the azimuth floor {g(lo)} Hz (Doppler bandwidth, L = {g(L)} m) exceeds the "
                       f"range-window ceiling {g(hi)} Hz ({g(ch['swath'])} km swath). The swath is too wide for this antenna length.",
                       actual=win, metrics=m, corrective_action="Reduce the swath, lengthen the antenna along track (lowers the PRF floor) or shorten the pulse.")
    if prf < lo or prf > hi:
        side = "below the azimuth-sampling floor (azimuth ambiguities)" if prf < lo else "above the range-window ceiling (echo overlaps the next transmit)"
        return Outcome(Status.FAIL, f"PRF {g(prf)} Hz is {side}; {win}.", actual=f"PRF {g(prf)} Hz; {win}", metrics=m,
                       corrective_action=f"Choose a PRF within [{g(lo)}, {g(hi)}] Hz or revise swath / antenna length / pulse width.")
    if prf < lo * (1 + margin) or prf > hi * (1 - margin):
        return Outcome(Status.WARNING, f"PRF {g(prf)} Hz is inside {win} but within the {g(margin * 100)}% screening margin of an edge.",
                       actual=f"PRF {g(prf)} Hz; {win}", metrics=m,
                       corrective_action="Add margin to the PRF window or accept higher ambiguity levels after detailed analysis.")
    return Outcome(Status.PASS, f"PRF {g(prf)} Hz lies inside {win}.", actual=f"PRF {g(prf)} Hz; {win}", metrics=m,
                   limitations=["First-order flat-swath geometry. Nadir-echo interference, multiple pulses in flight and "
                                "ambiguity-to-signal ratios are not evaluated."])


@evaluator("sar_duty_energy")
def ev_sar_duty_energy(c: EvalContext) -> Outcome:
    tau, prf, p_pk, p_dc = c.need("sar_pulse_width_us", "sar_prf_hz", "sar_peak_pulse_rf_power_w", "sar_imaging_dc_power_w")
    duty = calc.sar_duty_cycle(tau, prf)
    p_rf = p_pk * duty
    m = {"duty_cycle": duty, "average_rf_power_w": p_rf, "dc_power_w": p_dc, "implied_dc_to_rf_efficiency": p_rf / p_dc}
    if duty >= 1.0:
        return Outcome(Status.FAIL, f"Transmit duty cycle tau x PRF = {g(duty)} is >= 1: the radar would transmit continuously.",
                       actual=f"duty {g(duty * 100)} %", metrics=m, corrective_action="Reduce pulse width or PRF.")
    if p_rf >= p_dc:
        return Outcome(Status.FAIL, f"Average radiated RF power {g(p_rf)} W (peak {g(p_pk)} W x duty {g(duty * 100)}%) is not below the "
                       f"imaging DC power {g(p_dc)} W; this violates energy conservation.",
                       actual=f"RF avg {g(p_rf)} W >= DC {g(p_dc)} W", metrics=m,
                       corrective_action="Re-check peak RF power, duty cycle and imaging DC power; the declared values cannot all be true.")
    return Outcome(Status.PASS, f"Duty cycle {g(duty * 100)}%; average radiated RF {g(p_rf)} W is below imaging DC power {g(p_dc)} W "
                   f"(implied DC-to-RF efficiency {g(p_rf / p_dc * 100)}% for the whole payload).",
                   actual=f"duty {g(duty * 100)} %; RF avg {g(p_rf)} W; implied efficiency {g(p_rf / p_dc * 100)} %", metrics=m,
                   limitations=["Energy conservation / duty-cycle sanity only. Whether the implied efficiency is achievable by real hardware is not judged."])


@evaluator("sar_data_rate")
def ev_sar_data_rate(c: EvalContext) -> Outcome:
    ch = _sar_chain(c)
    bw = c.get("sar_bandwidth_mhz")
    limit = c.get("payload_interface_max_rate_mbps")
    rate_mbps = ch["rate_bps"] / 1e6
    m = {"raw_data_rate_mbps": rate_mbps, "receive_window_us": ch["window_s"] * 1e6,
         "samples_per_pulse": ch["samples_per_pulse"], "incidence_deg": ch["inc"]}
    if bw is not None and ch["fs"] < bw:
        return Outcome(Status.FAIL, f"Complex sampling rate {g(ch['fs'])} MHz is below the signal bandwidth {g(bw)} MHz: the received "
                       "chirp is undersampled.", actual=f"fs {g(ch['fs'])} MHz < B {g(bw)} MHz", metrics=m,
                       corrective_action="Raise the sampling rate to at least the bandwidth.")
    basis = (f"Raw rate = PRF x (fs x window) x 2 x bits = {g(ch['prf'])} Hz x {g(ch['samples_per_pulse'])} samples x 2 x {g(ch['bits'])} bit "
             f"= {g(rate_mbps)} Mbit/s while imaging.")
    if limit is None:
        return Outcome(Status.NOT_EVALUATED, basis + " The payload-to-storage interface limit was not declared, so the rate cannot be "
                       "compared with what the data chain can ingest.", actual=f"{g(rate_mbps)} Mbit/s (calculated)", metrics=m,
                       missing=["payload_interface_max_rate_mbps"])
    if rate_mbps > limit:
        return Outcome(Status.FAIL, basis + f" This exceeds the declared interface limit of {g(limit)} Mbit/s.",
                       actual=f"{g(rate_mbps)} Mbit/s > {g(limit)} Mbit/s", metrics={**m, "interface_limit_mbps": limit},
                       corrective_action="Reduce data rate (bandwidth, swath, PRF, bits per sample, on-board compression) or upgrade the interface.")
    return Outcome(Status.PASS, basis + f" This is within the declared interface limit of {g(limit)} Mbit/s.",
                   actual=f"{g(rate_mbps)} Mbit/s <= {g(limit)} Mbit/s", metrics={**m, "interface_limit_mbps": limit},
                   limitations=["Receive window is the swath echo plus pulse length; calibration, noise and guard samples are excluded."])


# ==========================================================================================
# EPS / LIF - power
# ==========================================================================================
def _balance(c: EvalContext, gen_w: float, label: str) -> Outcome:
    h, T, fe = _orbit(c)
    d = _demand(c, T)
    p_avg = d["avg_w"]
    eta = c.get("eps_battery_roundtrip_efficiency")
    ideal = calc.required_orbit_average_generation_w(p_avg, fe, 1.0)
    base = {"orbit_period_min": T / 60, "eclipse_fraction": fe, "avg_demand_w": p_avg, "generation_w": gen_w,
            "ideal_required_w": ideal}
    src = f"Demand from {d['source']}: orbit-average {g(p_avg)} W. Eclipse fraction {g(fe)} at {g(h)} km."
    if eta is None:
        if gen_w < ideal:
            return Outcome(Status.FAIL, f"{label} {g(gen_w)} W is below the orbit-average demand even with an IDEAL lossless battery "
                           f"({g(ideal)} W). {src}", actual=f"{g(gen_w)} W < {g(ideal)} W (ideal bound)", metrics=base,
                           corrective_action="Increase array output or reduce average load.")
        return Outcome(Status.NOT_EVALUATED, f"{label} {g(gen_w)} W covers the ideal lossless requirement {g(ideal)} W "
                       f"(margin {g(_margin(gen_w, ideal) * 100)}%), but battery round-trip efficiency was not declared, so the "
                       f"real requirement cannot be computed. {src}", actual=f"{g(gen_w)} W vs >= {g(ideal)} W (lower bound only)",
                       metrics=base, missing=["eps_battery_roundtrip_efficiency"])
    req = calc.required_orbit_average_generation_w(p_avg, fe, eta)
    warn = c.param("min_power_margin_fraction")
    st, m, text = _margin_outcome(gen_w, req, warn, "orbit-average energy", "W", label, "required")
    base.update({"required_generation_w": req, "margin_fraction": m})
    action = None if st == Status.PASS else "Increase array generation, add margin, or reduce orbit-average load (e.g. imaging duty cycle)."
    return Outcome(st, f"{text} Required = P_avg x (1 - f_e + f_e/eta) = {g(p_avg)} x (1 - {g(fe)} + {g(fe)}/{g(eta)}). {src}",
                   actual=f"{g(gen_w)} W vs {g(req)} W required (margin {g(m * 100)} %)", metrics=base, corrective_action=action,
                   limitations=["Uniform load over the orbit; array and regulator conversion efficiencies must already be reflected in the declared generation."])


@evaluator("eps_energy_balance")
def ev_eps_energy_balance(c: EvalContext) -> Outcome:
    gen, = c.need("eps_orbit_average_generation_bol_w")
    return _balance(c, gen, "Beginning-of-life orbit-average generation")


@evaluator("eps_eol_energy_balance")
def ev_eps_eol(c: EvalContext) -> Outcome:
    bol, deg, years = c.need("eps_orbit_average_generation_bol_w", "solar_degradation_percent_per_year", "mission_duration_years")
    eol = calc.degraded_generation_w(bol, deg, years)
    out = _balance(c, eol, f"End-of-life generation ({g(deg)} %/yr over {g(years)} yr, BOL {g(bol)} W)")
    out.metrics["eol_generation_w"] = eol
    out.metrics["bol_generation_w"] = bol
    out.limitations.append("Degradation is the declared annual percentage applied geometrically; radiation-dose and thermal-cycling models are not used.")
    return out


@evaluator("eps_peak_vs_battery")
def ev_eps_peak_vs_battery(c: EvalContext) -> Outcome:
    cap, = c.need("battery_max_discharge_power_w")
    h, T, fe = _orbit(c)
    d = _demand(c, T)
    peak = d["peak_w"]
    c.assume("Worst case: the peak load occurs in eclipse, so the battery alone supplies it.")
    if not d["peak_declared"]:
        # Best-case bound: the peak cannot be lower than the average. Under the bound a violation is definitive;
        # otherwise the true peak is unknown, so no PASS may be reported.
        m = {"average_load_w": peak, "battery_max_discharge_w": cap}
        if cap < peak:
            return Outcome(Status.FAIL, f"Battery maximum discharge power {g(cap)} W is below even the orbit-average load {g(peak)} W, "
                           "which is a lower bound on the peak load (peak_power_requirement_w was not declared).",
                           actual=f"{g(cap)} W < {g(peak)} W (average load, lower bound on peak)", metrics=m,
                           corrective_action="Raise battery/regulator capability or lower the load.")
        return Outcome(Status.NOT_EVALUATED, f"Battery capability {g(cap)} W covers the orbit-average load {g(peak)} W, but the peak load was not "
                       "declared and can be higher than the average, so the peak margin cannot be computed.",
                       actual=f"{g(cap)} W vs >= {g(peak)} W (lower bound only)", metrics=m, missing=["peak_power_requirement_w"])
    warn = c.param("min_power_margin_fraction")
    st, m, text = _margin_outcome(cap, peak, warn, "peak power", "W", "Battery maximum discharge power", "peak load")
    detail = f" Peak load from {d['source']}" + (f" (bus {g(d['bus_w'])} W + SAR imaging {g(d['p_img_w'])} W)" if d["p_img_w"] else
                                                   _prov_note(c, "peak_power_requirement_w")) + "."
    return Outcome(st, text + detail, actual=f"{g(cap)} W vs {g(peak)} W (margin {g(m * 100)} %)",
                   metrics={"peak_load_w": peak, "battery_max_discharge_w": cap, "margin_fraction": m},
                   corrective_action=None if st == Status.PASS else "Raise battery/regulator peak capability, add capacitor bank buffering, or lower peak load (shorter/lower-power imaging).",
                   limitations=["Regulator output limits, bus voltage sag and battery state of charge are not modelled."])


@evaluator("eps_burst_energy")
def ev_eps_burst_energy(c: EvalContext) -> Outcome:
    cap_wh, = c.need("battery_capacity_wh")
    h, T, fe = _orbit(c)
    d = _demand(c, T)
    if not d["p_img_w"]:
        raise MissingInputs([n for n in _SAR_POWER if not c.has(n)])
    longest = c.get("sar_longest_collect_s")
    if longest is None:
        longest = d["t_img_s"]
        c.assume("Longest contiguous collect taken equal to the whole imaging time per orbit (conservative) because "
                 "sar_longest_collect_s was not declared.")
    t_ecl = fe * T
    t_i = min(longest, t_ecl)
    e_wh = (calc.energy_wh(d["bus_w"], t_ecl) + calc.energy_wh(d["p_img_w"], t_i)
            + calc.energy_wh(d["p_standby_w"], t_ecl - t_i))
    dod = c.get("battery_max_dod_fraction")
    c.assume("Worst case: the longest SAR collect takes place inside the eclipse (radar is day/night capable).")
    m = {"eclipse_discharge_wh": e_wh, "battery_capacity_wh": cap_wh, "eclipse_duration_min": t_ecl / 60, "burst_in_eclipse_s": t_i}
    basis = (f"Worst-case eclipse discharge = bus {g(d['bus_w'])} W x {g(t_ecl / 60)} min + SAR imaging {g(d['p_img_w'])} W x {g(t_i)} s "
             f"+ standby for the rest = {g(e_wh)} Wh.")
    if dod is None:
        if e_wh > cap_wh:
            return Outcome(Status.FAIL, basis + f" This exceeds the installed battery capacity {g(cap_wh)} Wh even at 100 % depth of discharge.",
                           actual=f"{g(e_wh)} Wh > {g(cap_wh)} Wh", metrics=m,
                           corrective_action="Increase battery capacity or reduce collect length / bus load in eclipse.")
        return Outcome(Status.NOT_EVALUATED, basis + f" It fits in {g(cap_wh)} Wh only at 100 % DoD; the allowed depth of discharge was not declared.",
                       actual=f"{g(e_wh)} Wh vs {g(cap_wh)} Wh capacity (usable energy unknown)", metrics=m,
                       missing=["battery_max_dod_fraction"])
    usable = cap_wh * dod
    st, mg, text = _margin_outcome(usable, e_wh, c.param("min_energy_margin_fraction"), "energy", "Wh", "Usable battery energy", "eclipse discharge")
    m.update({"usable_energy_wh": usable, "margin_fraction": mg})
    return Outcome(st, basis + " " + text + f" (usable = {g(cap_wh)} Wh x DoD {g(dod)}).", actual=f"{g(usable)} Wh usable vs {g(e_wh)} Wh",
                   metrics=m, corrective_action=None if st == Status.PASS else "Increase battery capacity or allowed DoD, shorten the longest collect, or cut eclipse bus load.",
                   limitations=["Discharge efficiency, temperature derating and end-of-life capacity fade are not applied."])


@evaluator("battery_vs_rule_minimum")
def ev_battery_vs_rule_minimum(c: EvalContext) -> Outcome:
    cap, min_wh = c.need("battery_capacity_wh", "min_battery_capacity_wh")
    m = {"battery_capacity_wh": cap, "rule_minimum_wh": min_wh}
    note = (f" The reference value is an estimate produced by {_src(c, 'min_battery_capacity_wh')} from the legacy "
            "whole-spacecraft average power, not a verified requirement.")
    if cap < min_wh:
        return Outcome(Status.WARNING, f"Installed capacity {g(cap)} Wh is below the rule-base minimum {g(min_wh)} Wh." + note,
                       actual=f"{g(cap)} Wh < {g(min_wh)} Wh", metrics=m,
                       corrective_action="Reconcile with the energy-balance checks; increase capacity or justify the lower value.")
    return Outcome(Status.PASS, f"Installed capacity {g(cap)} Wh is at least the rule-base minimum {g(min_wh)} Wh." + note,
                   actual=f"{g(cap)} Wh >= {g(min_wh)} Wh", metrics=m,
                   limitations=["Cross-check against a rule-derived estimate only."])


@evaluator("battery_cycle_life")
def ev_battery_cycle_life(c: EvalContext) -> Outcome:
    h, years, life = c.need("orbit_altitude_km", "mission_duration_years", "battery_cycle_life_cycles")
    n = calc.battery_cycles(h, years)
    mg = _margin(life, n)
    m = {"mission_cycles": n, "cycle_life": life, "margin_fraction": mg}
    warn = c.param("min_cycle_margin_fraction")
    st, _, text = _margin_outcome(life, n, warn, "cycle life", "cycles", "Declared cycle life", "mission cycles")
    return Outcome(st, text + f" ({g(calc.orbits_per_day(h))} orbits/day x {g(calc.TROPICAL_YEAR_DAYS * years)} days, one cycle per orbit).",
                   actual=f"{g(life)} cycles vs {g(n)} required", metrics=m,
                   corrective_action=None if st == Status.PASS else "Use a lower depth of discharge, a cell with longer cycle life at the design DoD, or derate the mission lifetime.",
                   limitations=["The declared cycle life must correspond to the design depth of discharge and temperature; calendar ageing is not modelled."])


@evaluator("decay_vs_lifetime")
def ev_decay_vs_lifetime(c: EvalContext) -> Outcome:
    years, = c.need("mission_duration_years")
    risk = c.get("orbital_decay_risk")
    if risk is None:
        return Outcome(Status.NOT_EVALUATED, "No production rule flagged an orbital-decay risk for this configuration and OrbitForge has no "
                       "atmospheric-density or orbit-propagation model, so orbit lifetime versus mission duration is not computed.",
                       limitations=["Provide a propagated lifetime estimate (e.g. from a dedicated lifetime tool) to verify this requirement."])
    limit = c.param("short_lifetime_screening_years")
    if years > limit:
        return Outcome(Status.WARNING, f"Rule {_src(c, 'orbital_decay_risk')} flags '{risk}' (very low altitude, no propulsion) while the "
                       f"required mission lifetime is {g(years)} yr, longer than the {g(limit)} yr screening threshold. Without an orbit-lifetime "
                       "model OrbitForge cannot prove the spacecraft decays earlier, so this is a strong warning rather than a demonstrated failure.",
                       actual=f"risk '{risk}'; mission {g(years)} yr > {g(limit)} yr",
                       metrics={"mission_years": years, "screening_years": limit},
                       corrective_action="Obtain a propagated orbit-lifetime estimate; raise the orbit, add propulsion for drag make-up, or shorten the mission.")
    return Outcome(Status.WARNING, f"Rule {_src(c, 'orbital_decay_risk')} flags '{risk}'; mission lifetime {g(years)} yr is within the "
                   f"{g(limit)} yr screening threshold but orbit lifetime must still be verified.", actual=f"risk '{risk}'; mission {g(years)} yr",
                   metrics={"mission_years": years, "screening_years": limit}, corrective_action="Verify orbit lifetime with a propagation tool.")


# ==========================================================================================
# THM
# ==========================================================================================
@evaluator("thermal_burst_bound")
def ev_thermal_burst_bound(c: EvalContext) -> Outcome:
    p_dc, tau, prf, p_pk, cth, allow = c.need("sar_imaging_dc_power_w", "sar_pulse_width_us", "sar_prf_hz",
                                            "sar_peak_pulse_rf_power_w", "sar_thermal_mass_j_per_k", "sar_allowable_temp_rise_k")
    longest = c.get("sar_longest_collect_s")
    if longest is None:
        longest = c.need("sar_imaging_time_per_orbit_min")[0] * 60.0
        c.assume("Longest contiguous collect taken equal to the whole imaging time per orbit (conservative) because "
                 "sar_longest_collect_s was not declared.")
    p_rf = p_pk * calc.sar_duty_cycle(tau, prf)
    q = p_dc - p_rf
    if q < 0:
        raise calc.CalcError("average RF power exceeds DC power; see VER-SAR-005")
    dt = calc.adiabatic_temp_rise_k(q, longest, cth)
    m = {"heat_during_imaging_w": q, "adiabatic_temp_rise_k": dt, "allowable_rise_k": allow, "collect_s": longest}
    basis = (f"Heat during imaging = DC {g(p_dc)} W - radiated RF {g(p_rf)} W = {g(q)} W over {g(longest)} s into {g(cth)} J/K gives an "
             f"adiabatic rise of {g(dt)} K.")
    if dt <= allow:
        return Outcome(Status.PASS, basis + f" This conservative bound is within the allowed {g(allow)} K.", actual=f"{g(dt)} K <= {g(allow)} K",
                       metrics=m, limitations=["Upper bound: heat rejection during the collect is ignored. Spatial gradients and component hot spots are not modelled."])
    return Outcome(Status.WARNING, basis + f" This exceeds the allowed {g(allow)} K. Because the bound ignores heat rejection during the "
                   "collect, a detailed thermal model is needed before concluding either way.", actual=f"{g(dt)} K > {g(allow)} K (adiabatic bound)",
                   metrics=m, corrective_action="Add thermal mass or a phase-change buffer, shorten collects, or perform a transient thermal analysis that credits heat rejection.",
                   limitations=["Bound only: not a prediction of the actual temperature."])


@evaluator("thermal_orbit_average")
def ev_thermal_orbit_average(c: EvalContext) -> Outcome:
    cap, = c.need("thermal_rejection_capacity_w")
    h, T, fe = _orbit(c)
    d = _demand(c, T)
    rf = 0.0
    if _is_sar(c) and d["img_fraction"]:
        rf_inputs = ("sar_pulse_width_us", "sar_prf_hz", "sar_peak_pulse_rf_power_w")
        if all(c.has(n) for n in rf_inputs):
            tau, prf, p_pk = c.need(*rf_inputs)
            rf = p_pk * calc.sar_duty_cycle(tau, prf) * d["img_fraction"]
        else:
            c.assume("No credit is taken for SAR radiated RF power because "
                     + ", ".join(n for n in rf_inputs if not c.has(n)) + " is not declared (or failed validation); the SAR's whole "
                     "DC power is treated as heat, which overstates dissipation (conservative).")
    c.assume("All consumed electrical power except the SAR's average radiated RF is dissipated as heat; downlink RF output is neglected.")
    diss = d["avg_w"] - rf
    st, mg, text = _margin_outcome(cap, diss, c.param("min_thermal_margin_fraction"), "dissipation", "W", "Thermal rejection capacity", "orbit-average dissipation")
    return Outcome(st, text, actual=f"{g(cap)} W vs {g(diss)} W (margin {g(mg * 100)} %)",
                   metrics={"orbit_average_dissipation_w": diss, "rejection_capacity_w": cap, "margin_fraction": mg},
                   corrective_action=None if st == Status.PASS else "Increase radiator area / conductive paths, lower orbit-average power, or re-declare rejection capacity from a thermal model.",
                   limitations=["Steady-state orbit-average balance only; the declared capacity is assumed to be valid at allowable component temperatures."])


# ==========================================================================================
# COM / ANT
# ==========================================================================================
def _band_of(f_ghz: float, table: Dict[str, List[float]]) -> Optional[str]:
    for name, (lo, hi) in table.items():
        if lo <= f_ghz < hi:
            return name
    return None


@evaluator("downlink_band_consistency")
def ev_downlink_band(c: EvalContext) -> Outcome:
    f, band = c.need("downlink_frequency_ghz", "recommended_comm_downlink_band")
    table = c.param("band_edges_ghz")
    if band not in table:
        return Outcome(Status.NOT_EVALUATED, f"Band '{band}' has no frequency definition in the catalog (no RF carrier to compare).")
    lo, hi = table[band]
    m = {"downlink_frequency_ghz": f, "band_low_ghz": lo, "band_high_ghz": hi}
    if lo <= f < hi:
        return Outcome(Status.PASS, f"Downlink {g(f)} GHz lies inside the {band} definition [{g(lo)}, {g(hi)}) GHz.", actual=f"{g(f)} GHz in {band}",
                       metrics=m, limitations=["Band edges are letter-band conventions, not frequency allocations."])
    actual_band = _band_of(f, table)
    return Outcome(Status.FAIL, f"Downlink {g(f)} GHz is outside the {band} definition [{g(lo)}, {g(hi)}) GHz"
                   + (f" (it lies in {actual_band})." if actual_band else ".") + _prov_note(c, "recommended_comm_downlink_band"),
                   actual=f"{g(f)} GHz not in {band}", metrics=m,
                   corrective_action="Align the declared downlink frequency with the architecture's band, or update the band selection.")


@evaluator("sar_downlink_coexistence")
def ev_sar_downlink_coexistence(c: EvalContext) -> Outcome:
    f0, bw, fd = c.need("sar_center_frequency_ghz", "sar_bandwidth_mhz", "downlink_frequency_ghz")
    lo, hi = f0 - bw / 2000.0, f0 + bw / 2000.0
    table = c.param("band_edges_ghz")
    m = {"sar_low_ghz": lo, "sar_high_ghz": hi, "downlink_ghz": fd}
    if lo <= fd <= hi:
        return Outcome(Status.FAIL, f"Downlink frequency {g(fd)} GHz falls inside the SAR occupied band [{g(lo)}, {g(hi)}] GHz: the "
                       "transmitters would interfere directly.", actual=f"{g(fd)} GHz inside [{g(lo)}, {g(hi)}] GHz", metrics=m,
                       corrective_action="Move the downlink carrier out of the SAR band with guard band, or time-share the RF chain.")
    b_sar, b_dl = _band_of(f0, table), _band_of(fd, table)
    if b_sar is not None and b_sar == b_dl:
        return Outcome(Status.WARNING, f"SAR [{g(lo)}, {g(hi)}] GHz and downlink {g(fd)} GHz are both in {b_sar}, separated by "
                       f"{g(min(abs(fd - lo), abs(fd - hi)) * 1000)} MHz from the SAR band edge. Same-band operation on one spacecraft needs a "
                       "frequency plan and isolation analysis.", actual=f"both in {b_sar}", metrics=m,
                       corrective_action="Perform an RF coexistence analysis (filtering, isolation, operational timeline) or separate the bands.")
    return Outcome(Status.PASS, f"SAR band [{g(lo)}, {g(hi)}] GHz ({b_sar or 'unclassified'}) and downlink {g(fd)} GHz ({b_dl or 'unclassified'}) "
                   "do not overlap and are in different letter bands.", actual="no overlap; different bands", metrics=m,
                   limitations=["Spurious emissions, harmonics and receiver desensitisation are not evaluated."])


@evaluator("sar_elevation_beam")
def ev_sar_elevation_beam(c: EvalContext) -> Outcome:
    h, look, swath, width, f0 = c.need("orbit_altitude_km", "sar_look_angle_deg", "sar_swath_width_km",
                                       "sar_antenna_width_m", "sar_center_frequency_ghz")
    inc = calc.incidence_angle_deg(h, look)
    if inc is None or inc <= 0:
        raise calc.CalcError("look-angle geometry invalid; see VER-SAR-001")
    r = calc.slant_range_m(h, look)
    ext = calc.swath_elevation_extent_deg(swath, inc, r)
    bw = calc.beamwidth_deg(calc.wavelength_m(f0), width)
    ratio = ext / bw
    warn = c.param("swath_beamwidth_warning_ratio")
    m = {"swath_extent_deg": ext, "elevation_beamwidth_deg": bw, "ratio": ratio}
    txt = f"Swath subtends {g(ext)} deg in elevation; the 3 dB elevation beamwidth is {g(bw)} deg (W = {g(width)} m at {g(f0)} GHz)."
    if ratio > 1.0:
        return Outcome(Status.WARNING, txt + f" The swath extends beyond the half-power beam (ratio {g(ratio)}): the swath edges lose more than "
                       "3 dB of one-way gain. This is a screening judgement (gain roll-off can be tolerated if SNR margin exists), not a proven violation.",
                       actual=f"{g(ext)} deg vs {g(bw)} deg", metrics=m,
                       corrective_action="Reduce the swath or reduce the antenna elevation dimension (a shorter dimension widens the beam), "
                                         "or demonstrate sufficient SNR margin at the swath edges with a radiometric analysis.")
    if ratio > warn:
        return Outcome(Status.WARNING, txt + f" Ratio {g(ratio)} exceeds the {g(warn)} screening limit: strong gain roll-off toward the swath edges.",
                       actual=f"{g(ext)} deg vs {g(bw)} deg", metrics=m, corrective_action="Reduce the swath or widen the elevation beam.")
    return Outcome(Status.PASS, txt + f" Ratio {g(ratio)}: the swath lies within the half-power beam.", actual=f"{g(ext)} deg <= {g(bw)} deg", metrics=m,
                   limitations=["Uniform-illumination beamwidth (0.886 lambda/D); actual pattern, taper and elevation steering are not modelled. Does not establish adequate SNR (NESZ)."])


@evaluator("sar_pointing_loss")
def ev_sar_pointing_loss(c: EvalContext) -> Outcome:
    f0, L, W, e = c.need("sar_center_frequency_ghz", "sar_antenna_length_m", "sar_antenna_width_m", "adcs_pointing_capability_deg")
    lam = calc.wavelength_m(f0)
    bw_az, bw_el = calc.beamwidth_deg(lam, L), calc.beamwidth_deg(lam, W)
    bw = min(bw_az, bw_el)
    two_way = 2.0 * calc.pointing_loss_db(e, bw)
    limit = c.param("max_pointing_loss_db")
    m = {"azimuth_beamwidth_deg": bw_az, "elevation_beamwidth_deg": bw_el, "pointing_error_deg": e, "two_way_loss_db": two_way}
    txt = (f"Narrowest SAR beamwidth {g(bw)} deg (az {g(bw_az)}, el {g(bw_el)}); ADCS capability {g(e)} deg gives an estimated two-way "
           f"pointing loss of {g(two_way)} dB (limit {g(limit)} dB).")
    c.assume("Pointing error applied to the narrowest beamwidth axis; two-way loss taken as twice the one-way parabolic loss.")
    if two_way > limit:
        return Outcome(Status.WARNING, txt, actual=f"{g(two_way)} dB > {g(limit)} dB", metrics=m,
                       corrective_action="Improve ADCS pointing accuracy or reduce antenna directivity (shorter antenna).",
                       limitations=["Screening estimate; the true impact depends on the antenna pattern and Doppler centroid processing."])
    return Outcome(Status.PASS, txt, actual=f"{g(two_way)} dB <= {g(limit)} dB", metrics=m,
                   limitations=["Parabolic main-lobe approximation, valid for errors small compared with the beamwidth. Attitude knowledge for Doppler centroid estimation is not evaluated."])


@evaluator("downlink_pointing_loss")
def ev_downlink_pointing_loss(c: EvalContext) -> Outcome:
    gain, e = c.need("comm_antenna_gain_dbi", "adcs_pointing_capability_deg")
    bw = calc.beamwidth_from_gain_deg(gain)
    loss = calc.pointing_loss_db(e, bw)
    warn = c.param("warn_pointing_loss_db")
    m = {"beamwidth_deg": bw, "pointing_loss_db": loss, "pointing_error_deg": e}
    txt = f"Downlink antenna gain {g(gain)} dBi implies ~{g(bw)} deg beamwidth; pointing error {g(e)} deg gives ~{g(loss)} dB loss."
    if e > bw / 2.0:
        return Outcome(Status.WARNING, txt + " The pointing error exceeds half the 3 dB beamwidth, i.e. the link would point beyond the half-power "
                       "point (loss > 3 dB). Whether this is acceptable depends on the link margin, which OrbitForge does not compute.",
                       actual=f"{g(loss)} dB", metrics=m,
                       corrective_action="Use a lower-gain (wider-beam) antenna, a steerable antenna, or improve pointing accuracy; "
                                         "or show positive link margin including this loss.")
    if loss > warn:
        return Outcome(Status.WARNING, txt + f" This exceeds the {g(warn)} dB screening loss.", actual=f"{g(loss)} dB", metrics=m,
                       corrective_action="Include the pointing loss in the link budget or reduce antenna gain.")
    return Outcome(Status.PASS, txt + f" Within the {g(warn)} dB screening loss.", actual=f"{g(loss)} dB", metrics=m,
                   limitations=["Rule-of-thumb beamwidth from gain assumes a circular aperture; no link budget is computed."])


# ==========================================================================================
# ADC
# ==========================================================================================
@evaluator("pointing_capability")
def ev_pointing_capability(c: EvalContext) -> Outcome:
    cap, req = c.need("adcs_pointing_capability_deg", "pointing_accuracy_requirement_deg")
    m = {"capability_deg": cap, "requirement_deg": req}
    if cap > req:
        return Outcome(Status.FAIL, f"ADCS pointing capability {g(cap)} deg is worse than the {g(req)} deg requirement" + _prov_note(c, "pointing_accuracy_requirement_deg") + ".",
                       actual=f"{g(cap)} deg > {g(req)} deg", metrics=m, corrective_action="Upgrade sensors/actuators (e.g. star tracker + reaction wheels) or relax the requirement.")
    return Outcome(Status.PASS, f"ADCS pointing capability {g(cap)} deg meets the {g(req)} deg requirement.", actual=f"{g(cap)} deg <= {g(req)} deg", metrics=m,
                   limitations=["Compares declared 3-sigma numbers; jitter, slew settling and attitude knowledge are not evaluated."])


@evaluator("roll_vs_look_angle")
def ev_roll_vs_look(c: EvalContext) -> Outcome:
    steer, look = c.need("sar_antenna_steering", "sar_look_angle_deg")
    if steer != "body_fixed":
        return Outcome(Status.NOT_EVALUATED, f"Antenna steering is '{steer}': the beam can be pointed to the look angle without rolling the "
                       "spacecraft, but OrbitForge has no model of the steering range.", limitations=["Steering range of gimbals / phased arrays is not modelled."])
    roll, = c.need("adcs_max_roll_angle_deg")
    m = {"required_roll_deg": look, "adcs_max_roll_deg": roll}
    if roll < look:
        return Outcome(Status.FAIL, f"A body-fixed antenna requires roll to the {g(look)} deg look angle but the ADCS supports only {g(roll)} deg.",
                       actual=f"{g(roll)} deg < {g(look)} deg", metrics=m, corrective_action="Increase supported roll slew, reduce the look angle, or use a steerable antenna.")
    return Outcome(Status.PASS, f"ADCS roll capability {g(roll)} deg covers the {g(look)} deg look angle needed by the body-fixed antenna.",
                   actual=f"{g(roll)} deg >= {g(look)} deg", metrics=m, limitations=["Slew rate, settling time and revisit/roll-manoeuvre timeline are not evaluated."])


# ==========================================================================================
# PRP
# ==========================================================================================
@evaluator("propulsion_consistency")
def ev_propulsion_consistency(c: EvalContext) -> Outcome:
    has, = c.need("has_propulsion_system")
    req, parts, declared = _required_delta_v(c)
    desc = "; ".join(parts)
    if req > 0 and not has:
        derived_only = declared <= 0
        status = Status.WARNING if derived_only else Status.FAIL
        why = (" The requirement comes only from the rule-derived disposal estimate, so it is raised as a WARNING; see VER-EOL-001 for the disposal conclusion."
               if derived_only else "")
        return Outcome(status, f"The configuration has no propulsion system but requires {g(req)} m/s of propulsive delta-v ({desc})." + why,
                       actual=f"required {g(req)} m/s; propulsion absent", metrics={"required_delta_v_ms": req, "declared_delta_v_ms": declared},
                       corrective_action="Add propulsion, add a drag sail for the disposal portion, or remove the requirement.")
    return Outcome(Status.PASS, (f"Propulsion is present for the {g(req)} m/s requirement ({desc})." if has else
                   "No propulsive delta-v is required and no propulsion is declared."), actual=f"required {g(req)} m/s; propulsion {'present' if has else 'absent'}",
                   metrics={"required_delta_v_ms": req}, limitations=["Drag make-up delta-v is not derived (no density model); it must be declared in required_delta_v_ms."])


@evaluator("delta_v_capability")
def ev_delta_v_capability(c: EvalContext) -> Outcome:
    isp, mp, dry = c.need("propulsion_isp_s", "propellant_mass_kg", "estimated_dry_mass_kg")
    req, parts, _ = _required_delta_v(c)
    cap = calc.tsiolkovsky_delta_v_ms(isp, dry + mp, mp)
    st, mg, text = _margin_outcome(cap, req, c.param("min_delta_v_margin_fraction"), "delta-v", "m/s", "Ideal delta-v capability", "requirement")
    return Outcome(st, text + f" dV = Isp g0 ln(m0/mf) with Isp {g(isp)} s, m0 {g(dry + mp)} kg, propellant {g(mp)} kg. Requirement: {'; '.join(parts)}.",
                   actual=f"{g(cap)} m/s vs {g(req)} m/s (margin {g(mg * 100)} %)", metrics={"delta_v_capability_ms": cap, "required_delta_v_ms": req, "margin_fraction": mg},
                   corrective_action=None if st == Status.PASS else "Increase propellant, Isp or reduce dry mass; or reduce the delta-v requirement.",
                   limitations=["Ideal rocket equation: no gravity/steering losses, finite-burn losses, residuals or thrust-level constraints."])


# ==========================================================================================
# ORB
# ==========================================================================================
@evaluator("sso_inclination")
def ev_sso_inclination(c: EvalContext) -> Outcome:
    h, inc = c.need("orbit_altitude_km", "orbit_inclination_deg")
    try:
        req = calc.sso_inclination_deg(h)
    except calc.CalcError as exc:
        return Outcome(Status.FAIL, f"Sun-synchronous orbit requested but {exc}.", actual="no SSO solution")
    tol = c.param("sso_inclination_tolerance_deg")
    drift = calc.ltan_drift_min_per_day(h, inc)
    d = inc - req
    m = {"required_inclination_deg": req, "declared_inclination_deg": inc, "delta_deg": d, "ltan_drift_min_per_day": drift}
    txt = (f"A sun-synchronous orbit at {g(h)} km needs i = {g(req)} deg (J2 nodal precession 0.9856 deg/day); declared {g(inc)} deg "
           f"(difference {g(d)} deg).")
    if abs(d) > tol:
        return Outcome(Status.WARNING, txt + f" Ascending-node local time would drift ~{g(abs(drift))} min/day, i.e. {g(abs(drift) * 30)} min/month.",
                       actual=f"{g(inc)} deg vs {g(req)} deg", metrics=m,
                       corrective_action=f"Use i = {g(req)} deg for the stated altitude (or accept a drifting local time).",
                       limitations=["Circular orbit, J2 only; the declared inclination may be a rounded placeholder (e.g. 97.5 deg) rather than a design value."])
    return Outcome(Status.PASS, txt + f" Within the {g(tol)} deg screening tolerance (node drift {g(drift)} min/day).", actual=f"{g(inc)} deg vs {g(req)} deg",
                   metrics=m, limitations=["Circular orbit, J2 only."])


@evaluator("orbit_regime_consistency")
def ev_orbit_regime(c: EvalContext) -> Outcome:
    h, regime = c.need("orbit_altitude_km", "orbit_type")
    limit = c.param("leo_upper_altitude_km")
    m = {"altitude_km": h, "leo_upper_altitude_km": limit}
    if h > limit:
        return Outcome(Status.WARNING, f"Orbit type '{regime}' implies a low-Earth orbit but the declared altitude {g(h)} km is above the "
                       f"{g(limit)} km upper edge of the LEO region.", actual=f"{g(h)} km > {g(limit)} km", metrics=m,
                       corrective_action="Correct the altitude or the orbit type; orbit regimes above 2000 km are outside the LEO rule coverage.")
    return Outcome(Status.PASS, f"Altitude {g(h)} km is inside the LEO region (<= {g(limit)} km) for orbit type '{regime}'.", actual=f"{g(h)} km <= {g(limit)} km",
                   metrics=m, limitations=["Only the altitude upper bound is checked; inclination suitability for the mission is covered by other checks."])


@evaluator("pass_geometry")
def ev_pass_geometry(c: EvalContext) -> Outcome:
    h, el, contact, passes = c.need("orbit_altitude_km", "ground_station_min_elevation_deg", "ground_contact_minutes_per_day", "ground_passes_per_day")
    tmax = calc.max_pass_duration_s(h, el) / 60.0
    per = contact / passes
    m = {"claimed_minutes_per_pass": per, "max_geometric_pass_min": tmax}
    if per > tmax:
        return Outcome(Status.FAIL, f"Claimed {g(per)} min per pass ({g(contact)} min over {g(passes)} passes) exceeds the longest possible overhead pass "
                       f"of {g(tmax)} min at {g(h)} km with a {g(el)} deg elevation mask.", actual=f"{g(per)} min > {g(tmax)} min", metrics=m,
                       corrective_action="Revise the contact-time assumption (fewer minutes per pass or more passes/stations).")
    return Outcome(Status.PASS, f"Claimed {g(per)} min per pass does not exceed the geometric maximum {g(tmax)} min.", actual=f"{g(per)} min <= {g(tmax)} min",
                   metrics=m, limitations=["Upper bound only (overhead pass, Earth rotation neglected). Whether the stations actually see that many passes is not evaluated."])


# ==========================================================================================
# LDP / MAS
# ==========================================================================================
def _parse_dims(txt: str) -> Optional[List[float]]:
    try:
        parts = txt.lower().replace("mm", "").split("x")
        out = [float(p) for p in parts]
        return out if len(out) == 3 else None
    except (ValueError, AttributeError):
        return None


@evaluator("stowed_envelope_fit")
def ev_stowed_envelope(c: EvalContext) -> Outcome:
    ff, deployable, s1, s2, s3 = c.need("form_factor", "sar_antenna_deployable", "sar_antenna_stowed_length_mm",
                                        "sar_antenna_stowed_width_mm", "sar_antenna_stowed_thickness_mm")
    table = c.param("exterior_dimensions_mm")
    env = _parse_dims(table.get(ff, "")) if ff in table else None
    if env is None:
        return Outcome(Status.NOT_EVALUATED, f"No exterior envelope is defined for form factor '{ff}' in the knowledge base.")
    dims = [s1, s2, s3]
    note = ""
    if not deployable:
        L, W = c.get("sar_antenna_length_m"), c.get("sar_antenna_width_m")
        if L is not None and W is not None:
            dims = [L * 1000.0, W * 1000.0, s3]
            note = " Antenna declared non-deployable, so its in-orbit length x width were used as the stowed dimensions."
    a, b = sorted(dims), sorted(env)
    fits = all(x <= y for x, y in zip(a, b))
    m = {"antenna_dim_max_mm": a[-1], "envelope_dim_max_mm": b[-1]}
    txt = f"Antenna {' x '.join(g(x) for x in a)} mm (sorted) versus {ff} exterior envelope {' x '.join(g(x) for x in b)} mm (sorted).{note}"
    if not fits:
        return Outcome(Status.FAIL, txt + " The stowed antenna cannot fit inside the exterior envelope even before accounting for the bus.",
                       actual="does not fit", metrics=m, corrective_action="Make the antenna deployable / fold it further, or move to a larger form factor.")
    return Outcome(Status.PASS, txt + " The necessary geometric condition is satisfied.", actual="fits exterior envelope (necessary condition)", metrics=m,
                   limitations=["Necessary condition only: uses exterior dimensions, not the usable internal volume. Rails, dispenser clearance, hold-down hardware and bus components are not modelled."])


def _cds_limit(c: EvalContext, ff: str) -> Optional[float]:
    return c.param("cds_max_mass_kg").get(ff)


def _wet_mass(c: EvalContext) -> Tuple[float, float, float]:
    """(dry, propellant, wet) in kg. Propellant is never defaulted silently: only 0 for a declared propulsion-less craft."""
    dry, = c.need("estimated_dry_mass_kg")
    prop = c.get("propellant_mass_kg")
    if prop is None:
        if c.get("has_propulsion_system") is False:
            prop = 0.0
            c.assume("Propellant mass is 0 kg because the spacecraft is declared without propulsion.")
        else:
            raise MissingInputs(["propellant_mass_kg"])
    return dry, prop, dry + prop


def _mass_limit(c: EvalContext, ff: str) -> Tuple[Optional[float], str, bool]:
    """(limit_kg, description, is_hard). A declared dispenser limit supersedes the CDS TYPICAL maximum."""
    disp = c.get("dispenser_mass_limit_kg")
    if disp is not None:
        return disp, "declared dispenser / launch-provider limit", True
    cds = _cds_limit(c, ff)
    return cds, "CDS Rev. 14.1 Table 1 typical maximum", False


@evaluator("cds_mass_limit")
def ev_cds_mass_limit(c: EvalContext) -> Outcome:
    ff, = c.need("form_factor")
    dry, prop, wet = _wet_mass(c)
    limit, what, hard = _mass_limit(c, ff)
    legacy = c.wm.get_value("max_satellite_mass_kg")
    if limit is None:
        return Outcome(Status.NOT_EVALUATED, f"CubeSat Design Specification Rev 14.1 Table 1 does not define a maximum mass for {ff}; the limit is "
                       "dispenser/launch-provider specific. Declare dispenser_mass_limit_kg to evaluate." +
                       (f" The legacy rule value {g(legacy)} kg is not independently sourced." if legacy else ""),
                       actual=f"{g(wet)} kg total", metrics={"total_mass_kg": wet}, missing=["dispenser_mass_limit_kg"])
    m = {"total_mass_kg": wet, "limit_kg": limit}
    if wet > limit:
        if hard:
            return Outcome(Status.FAIL, f"Total launch mass {g(wet)} kg (dry {g(dry)} + propellant {g(prop)}) exceeds the {what} {g(limit)} kg.",
                           actual=f"{g(wet)} kg > {g(limit)} kg", metrics=m, corrective_action="Reduce mass or obtain written acceptance for a higher limit.")
        return Outcome(Status.WARNING, f"Total launch mass {g(wet)} kg (dry {g(dry)} + propellant {g(prop)}) exceeds the {what} {g(limit)} kg for {ff}. "
                       "CDS Rev. 14.1 (2.2.10.1-2.2.10.2) allows higher masses to be accepted mission by mission depending on the dispenser, and no "
                       "dispenser limit was declared, so this is a WARNING rather than a proven violation.",
                       actual=f"{g(wet)} kg > {g(limit)} kg", metrics=m,
                       corrective_action="Reduce mass, or obtain written dispenser/launch-provider acceptance and declare it as dispenser_mass_limit_kg.")
    return Outcome(Status.PASS, f"Total launch mass {g(wet)} kg is within the {what} {g(limit)} kg for {ff}.", actual=f"{g(wet)} kg <= {g(limit)} kg",
                   metrics=m, limitations=["The applicable limit depends on the dispenser; centre-of-gravity limits are not evaluated."] if not hard else
                   ["Centre-of-gravity and inertia limits are not evaluated."])


@evaluator("mass_margin")
def ev_mass_margin(c: EvalContext) -> Outcome:
    ff, = c.need("form_factor")
    dry, prop, wet = _wet_mass(c)
    limit, what, _ = _mass_limit(c, ff)
    if limit is None:
        return Outcome(Status.NOT_EVALUATED, f"No CDS Rev 14.1 mass limit exists for {ff} and no dispenser limit was declared; margin cannot be computed "
                       "against a sourced limit.", missing=["dispenser_mass_limit_kg"])
    warn = c.param("min_mass_margin_fraction")
    mg = (limit - wet) / limit
    m = {"total_mass_kg": wet, "limit_kg": limit, "margin_fraction": mg}
    if mg < 0:
        return Outcome(Status.FAIL, f"No mass margin: {g(wet)} kg exceeds the {what} {g(limit)} kg (see VER-MAS-001).", actual=f"margin {g(mg * 100)} %", metrics=m,
                       corrective_action="Reduce mass.")
    if mg < warn:
        return Outcome(Status.WARNING, f"Margin (limit - mass)/limit = {g(mg * 100)}% against the {what} is below the {g(warn * 100)}% screening margin.", actual=f"margin {g(mg * 100)} %",
                       metrics=m, corrective_action="Hold a mass-growth allowance or reduce the mass-estimate uncertainty (margin should reflect estimate maturity).")
    return Outcome(Status.PASS, f"Margin (limit - mass)/limit = {g(mg * 100)}% against the {what} meets the {g(warn * 100)}% screening margin.", actual=f"margin {g(mg * 100)} %", metrics=m,
                   limitations=["The screening margin is internal (adopted from legacy rule RULE_SYN_005) and not tied to estimate maturity."])


@evaluator("payload_mass_consistency")
def ev_payload_mass(c: EvalContext) -> Outcome:
    pm, dry = c.need("payload_mass_kg", "estimated_dry_mass_kg")
    budget = c.get("payload_mass_budget_kg")
    frac = pm / dry
    m = {"payload_mass_kg": pm, "dry_mass_kg": dry, "payload_fraction": frac, "bus_mass_kg": dry - pm}
    if pm >= dry:
        return Outcome(Status.FAIL, f"Payload mass {g(pm)} kg is not below the total dry mass {g(dry)} kg: no mass remains for the bus.",
                       actual=f"{g(pm)} kg >= {g(dry)} kg", metrics=m, corrective_action="Correct the mass declarations.")
    if budget is not None and pm > budget:
        return Outcome(Status.WARNING, f"Payload mass {g(pm)} kg exceeds the rule-base payload budget {g(budget)} kg for this form factor "
                       f"(an estimate from {_src(c, 'payload_mass_budget_kg')}); payload is {g(frac * 100)}% of dry mass, leaving {g(dry - pm)} kg for the bus.",
                       actual=f"{g(pm)} kg > {g(budget)} kg budget", metrics={**m, "payload_budget_kg": budget},
                       corrective_action="Check whether the bus can fit in the remaining mass, or reduce payload mass.")
    return Outcome(Status.PASS, f"Payload {g(pm)} kg is {g(frac * 100)}% of dry mass, leaving {g(dry - pm)} kg for the bus"
                   + (f"; within the rule-base payload budget {g(budget)} kg." if budget is not None else "."),
                   actual=f"payload fraction {g(frac * 100)} %", metrics=m,
                   limitations=["Consistency of declared masses only; whether the bus mass is realistic for its subsystems is not evaluated."])


@evaluator("mass_kb_audit")
def ev_mass_kb_audit(c: EvalContext) -> Outcome:
    ff, = c.need("form_factor")
    cds = _cds_limit(c, ff)
    if cds is None:
        return Outcome(Status.NOT_APPLICABLE, f"{ff} is not defined in CDS Rev 14.1 Table 1.")
    kb_fact = c.param("legacy_kb_fact_mass_kg").get(ff)
    rule_val = c.wm.get_value("max_satellite_mass_kg")
    diffs = []
    if kb_fact is not None and abs(kb_fact - cds) > 1e-9:
        diffs.append(f"knowledge-base fact struct_mass_limit_{ff} = {g(kb_fact)} kg")
    if rule_val is not None and abs(rule_val - cds) > 1e-9:
        diffs.append(f"rule-derived max_satellite_mass_kg = {g(rule_val)} kg")
    m = {"cds_limit_kg": cds}
    if diffs:
        return Outcome(Status.WARNING, f"CDS Rev 14.1 Table 1 gives {g(cds)} kg for {ff}, but the legacy OrbitForge knowledge base states " + " and ".join(diffs) +
                       ". The verification layer uses the CDS value. The legacy values predate Rev 14.1 or are unsourced.", actual="; ".join(diffs), metrics=m,
                       corrective_action="Review and correct the legacy KB mass limits (facts.json and rules RULE_STR_007..009) against the current CDS revision.")
    return Outcome(Status.PASS, f"Legacy knowledge-base mass limit(s) for {ff} agree with CDS Rev 14.1 ({g(cds)} kg).", actual=f"{g(cds)} kg", metrics=m)


# ==========================================================================================
# DAT
# ==========================================================================================
@evaluator("collect_vs_storage")
def ev_collect_vs_storage(c: EvalContext) -> Outcome:
    ch = _sar_chain(c)
    store, = c.need("onboard_storage_gb")
    longest = c.get("sar_longest_collect_s")
    if longest is None:
        t_img, = c.need("sar_imaging_time_per_orbit_min")
        longest = t_img * 60.0
        c.assume("Longest contiguous collect taken equal to the whole imaging time per orbit (conservative) because "
                 "sar_longest_collect_s was not declared.")
    vol = calc.data_volume_gb(ch["rate_bps"], longest)
    fill = vol / store
    warn = c.param("max_storage_fill_fraction")
    m = {"collect_volume_gb": vol, "storage_gb": store, "fill_fraction": fill, "raw_data_rate_mbps": ch["rate_bps"] / 1e6}
    txt = f"Longest collect: {g(ch['rate_bps'] / 1e6)} Mbit/s x {g(longest)} s = {g(vol)} GB against {g(store)} GB storage ({g(fill * 100)}% full)."
    if fill > 1.0:
        return Outcome(Status.FAIL, txt + " A single collect does not fit in storage.", actual=f"{g(vol)} GB > {g(store)} GB", metrics=m,
                       corrective_action="Increase storage, shorten collects, reduce data rate or add on-board compression.")
    if fill > warn:
        return Outcome(Status.WARNING, txt + f" This exceeds the {g(warn * 100)}% screening fill limit (headroom for housekeeping, backlog and storage fault margin).",
                       actual=f"{g(fill * 100)} % full", metrics=m, corrective_action="Add storage headroom or shorten collects.")
    return Outcome(Status.PASS, txt, actual=f"{g(fill * 100)} % full", metrics=m,
                   limitations=["Single collect from empty storage; backlog from earlier collects awaiting downlink is covered by the daily-volume check, not here."])


@evaluator("daily_volume_vs_downlink")
def ev_daily_volume_vs_downlink(c: EvalContext) -> Outcome:
    rate, contact = c.need("downlink_data_rate_mbps", "ground_contact_minutes_per_day")
    h, T, _ = _orbit(c)
    vol, src = _daily_volume_gb(c, T, h)
    cap = calc.downlink_capacity_gb_per_day(rate, contact)
    warn = c.param("min_downlink_margin_fraction")
    if cap == 0:
        return Outcome(Status.FAIL, "Declared contact time is 0 min/day: nothing can be downlinked.", actual="0 GB/day", metrics={"daily_volume_gb": vol})
    st, mg, text = _margin_outcome(cap, vol, warn, "downlink", "GB/day", "Downlink capacity", "generated volume")
    prov = " The generated volume is a rule-derived estimate, not a user declaration." if src.startswith("declared") and "rule-derived" in src else ""
    return Outcome(st, f"{text} Volume {src}; capacity = {g(rate)} Mbit/s x {g(contact)} min/day.{prov}",
                   actual=f"{g(cap)} GB/day vs {g(vol)} GB/day (margin {g(mg * 100)} %)", metrics={"daily_volume_gb": vol, "downlink_capacity_gb_per_day": cap, "margin_fraction": mg},
                   corrective_action=None if st == Status.PASS else "Raise link rate, add ground stations/contact time, compress or reduce imaging, or accept a growing backlog.",
                   limitations=["Daily average; latency, contact scheduling, link availability/weather and retransmission overhead are not modelled."])


@evaluator("declared_vs_calculated_volume")
def ev_declared_vs_calculated(c: EvalContext) -> Outcome:
    declared, = c.need("daily_data_volume_mb")
    h, T, _ = _orbit(c)
    sar_needs = ("sar_look_angle_deg", "sar_swath_width_km", "sar_pulse_width_us", "sar_prf_hz", "sar_range_sampling_rate_mhz",
                 "sar_bits_per_sample", "sar_imaging_time_per_orbit_min")
    if not all(c.has(n) for n in sar_needs):
        raise MissingInputs([n for n in sar_needs if not c.has(n)])
    ch = _sar_chain(c)
    t_img = c.need("sar_imaging_time_per_orbit_min")[0] * 60.0
    calc_gb = calc.data_volume_gb(ch["rate_bps"], t_img) * calc.orbits_per_day(h)
    ratio = (declared / 1000.0) / calc_gb if calc_gb > 0 else math.inf
    tol = c.param("volume_agreement_fraction")
    legacy_est = c.provenance("daily_data_volume_mb") == Provenance.RULE_DERIVED
    m = {"declared_gb_per_day": declared / 1000.0, "calculated_gb_per_day": calc_gb, "ratio_declared_to_calculated": ratio}
    txt = f"Declared {g(declared / 1000.0)} GB/day versus {g(calc_gb)} GB/day calculated from the SAR waveform and imaging time (ratio {g(ratio)})."
    if abs(ratio - 1.0) > tol:
        extra = (" The declared figure is a default estimate from " + _src(c, 'daily_data_volume_mb') + " and should be replaced by the calculated value.") if legacy_est else \
                " One of the two declarations is wrong; downstream checks use the calculated value."
        return Outcome(Status.WARNING, txt + f" They differ by more than {g(tol * 100)}%." + extra, actual=f"ratio {g(ratio)}", metrics=m,
                       corrective_action="Reconcile the declared daily volume with the SAR timeline, or remove the declared value.")
    return Outcome(Status.PASS, txt + f" Agreement is within {g(tol * 100)}%.", actual=f"ratio {g(ratio)}", metrics=m)


# ==========================================================================================
# REG / EOL
# ==========================================================================================
@evaluator("spectrum_status")
def ev_spectrum_status(c: EvalContext) -> Outcome:
    s, = c.need("frequency_authorization_status")
    path = c.get("spectrum_licensing_path")
    extra = f" Rule-derived licensing path: {path}." if path else ""
    if s == "granted":
        return Outcome(Status.PASS, "Spectrum authorisation is declared as granted." + extra, actual="granted",
                       limitations=["The declaration is not checked against any regulator record; authorised parameters must match the actual design."])
    return Outcome(Status.WARNING, f"Spectrum authorisation status is '{s}'. Radio authorisation (and ITU coordination for non-amateur services) is a "
                   "prerequisite to launch and typically has long lead times." + extra, actual=s,
                   corrective_action="Start / complete the frequency filing and coordination with the relevant administration.")


@evaluator("allocation_not_modelled")
def ev_allocation_not_modelled(c: EvalContext) -> Outcome:
    f0, bw = c.need("sar_center_frequency_ghz", "sar_bandwidth_mhz")
    lo, hi = f0 - bw / 2000.0, f0 + bw / 2000.0
    return Outcome(Status.NOT_EVALUATED, f"The SAR occupies {g(lo)}-{g(hi)} GHz ({g(bw)} MHz). OrbitForge contains no frequency-allocation table, so "
                   "compliance of this band with the ITU Radio Regulations and national tables (including Earth-exploration-satellite active-service "
                   "allocations and permitted bandwidth) is not evaluated.", actual=f"{g(lo)}-{g(hi)} GHz", metrics={"low_ghz": lo, "high_ghz": hi},
                   limitations=["Allocation, power-flux-density and out-of-band emission limits must be verified with the regulator."])


@evaluator("fcc_disposal")
def ev_fcc_disposal(c: EvalContext) -> Outcome:
    h, = c.need("orbit_altitude_km")
    ok = c.get("deorbit_regulation_compliant")
    method = c.get("deorbit_compliance_method")
    if ok is None:
        return Outcome(Status.NOT_EVALUATED, "No production rule concluded post-mission disposal compliance for this configuration (inference engine "
                       "not run, or the orbit regime is outside rule coverage).")
    src = _src(c, 'deorbit_regulation_compliant')
    if ok is False:
        return Outcome(Status.FAIL, f"Rule {src} concludes the configuration does not meet the 5-year post-mission disposal expectation at {g(h)} km "
                       "(no propulsion and no drag sail).", actual="non-compliant", metrics={"altitude_km": h},
                       corrective_action="Add a deployable drag sail or a propulsion system able to lower perigee at end of life.")
    return Outcome(Status.PASS, f"Rule {src} concludes the 5-year disposal expectation is met via '{method}' at {g(h)} km.", actual=f"compliant ({method})",
                   metrics={"altitude_km": h}, limitations=["Rule-based screening, not an orbit-lifetime or casualty-risk analysis; actual FCC/ODAR showings are required."])


@evaluator("nasa_25_year")
def ev_nasa_25_year(c: EvalContext) -> Outcome:
    h, = c.need("orbit_altitude_km")
    v = c.get("nasa_25_year_guideline_violated")
    if v:
        return Outcome(Status.FAIL, f"Rule {_src(c, 'nasa_25_year_guideline_violated')} flags that natural decay from {g(h)} km exceeds the 25-year "
                       "guideline and no active disposal is declared.", actual="25-year guideline violated", metrics={"altitude_km": h},
                       corrective_action="Add an active disposal capability (propulsion or drag sail).")
    return Outcome(Status.NOT_EVALUATED, "No production rule flagged a 25-year violation, but OrbitForge has no orbit-lifetime model, so compliance is "
                   "not independently computed.", actual="no violation flagged (not computed)", limitations=["Absence of a rule flag is not proof of compliance."])
