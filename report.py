"""
Mission engineering assessment: the structured, presentation-ready view of a verification run.

This module only ARRANGES data that already exists - the inputs in working memory, the conclusions of the
production rules and the VerificationReport. It computes no engineering result of its own, with two labelled
exceptions (orbital period and worst-case eclipse fraction, taken from calculations.py and tagged "calculated").
Every number in a key-figure table is a metric emitted by a named verification check, and carries that check's id.

Sections (see MissionAssessment):
  overview, configuration, verification, consistency, constraints, sar, risks, summary
plus the input register and the not-modelled (scope) register.

Nothing here says a design is certified, approved, feasible or flight-ready.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple

from expert_system.engine import WorkingMemory
from expert_system.verification import calculations as calc
from expert_system.verification.catalog import VerificationCatalog, load_catalog
from expert_system.verification.context import provenance_of
from expert_system.verification.models import (
    CONSISTENCY_CLASSES, CONSTRAINT_GROUPS, SAR_ASPECTS, SCOPE_NOTICE, SUBSYSTEMS, Basis, Provenance,
    Severity, Status, VerificationReport, VerificationResult)
from expert_system.verification.schema import INPUT_SCHEMA

SAR_PAYLOAD = "synthetic_aperture_radar_sar"
NOT_DECLARED = "not declared"

#: Display order of statuses (most attention-demanding first).
STATUS_ORDER: List[Status] = [Status.FAIL, Status.WARNING, Status.NOT_EVALUATED, Status.PASS, Status.NOT_APPLICABLE]
_STATUS_RANK = {Status.FAIL: 4, Status.WARNING: 3, Status.NOT_EVALUATED: 2, Status.PASS: 1, Status.NOT_APPLICABLE: 0}

_PARAM_NOTE = re.compile(r"^\w+ = .* \[(screening_criterion|sourced_constraint|physics_relation|kb_fact)\] ")


def fmt(x: Any, digits: int = 4) -> str:
    """Compact, unit-free value formatting shared by every renderer."""
    if isinstance(x, bool):
        return "yes" if x else "no"
    if isinstance(x, int):
        return f"{x:,}" if abs(x) >= 10000 else str(x)
    if isinstance(x, float):
        if x == 0:
            return "0"
        if not math.isfinite(x):
            return str(x)
        if abs(x) >= 1e6 or abs(x) < 1e-3:
            return f"{x:.{digits - 1}e}"
        if abs(x) >= 10 ** digits:      # 'g' would switch to exponent form here; keep plain digits
            return f"{x:.0f}"
        return f"{x:.{digits}g}"
    return str(x)


# =============================================================================================
# data model
# =============================================================================================
@dataclass
class Row:
    """One labelled value with its provenance."""
    group: str
    label: str
    value: str
    unit: Optional[str] = None
    provenance: str = NOT_DECLARED       # declared | rule-derived | default | calculated | INVALID | not declared
    source: str = ""                     # fact name, rule id or calculation
    note: str = ""

    @property
    def is_declared(self) -> bool:
        return self.provenance != NOT_DECLARED

    def to_dict(self) -> Dict[str, Any]:
        return {"group": self.group, "label": self.label, "value": self.value, "unit": self.unit,
                "provenance": self.provenance, "source": self.source, "note": self.note}


@dataclass
class KeyFigure:
    label: str
    value: Optional[str]
    unit: str
    verification_id: str
    status: str
    metric: str

    def to_dict(self) -> Dict[str, Any]:
        return dict(self.__dict__)


@dataclass
class SubsystemRow:
    """Per-subsystem rollup. ``owned`` counts the checks the subsystem owns; ``involved_worst`` is the worst status
    among SYSTEM-LEVEL (consistency) checks that couple the subsystem to at least one other."""
    code: str
    name: str
    counts: Dict[str, int]
    worst: Optional[Status]                  # worst status among owned, applicable checks (None if none applicable)
    involved_worst: Optional[Status]
    involved_ids: List[str]

    def to_dict(self) -> Dict[str, Any]:
        return {"code": self.code, "name": self.name, "counts": dict(self.counts),
                "worst": self.worst.value if self.worst else None,
                "system_level_worst": self.involved_worst.value if self.involved_worst else None,
                "system_level_checks": list(self.involved_ids)}


@dataclass
class NextStep:
    priority: int
    text: str
    verification_ids: List[str]
    driver: str                         # FAIL | WARNING | NOT EVALUATED

    def to_dict(self) -> Dict[str, Any]:
        return dict(self.__dict__)


@dataclass
class Uncertainty:
    kind: str                           # rule-derived input | assumption | applied criterion
    text: str
    verification_ids: List[str]

    def to_dict(self) -> Dict[str, Any]:
        return dict(self.__dict__)


@dataclass
class MissionAssessment:
    title: str
    generated_at: str
    catalog_version: str
    objective: Optional[str]
    overview: List[Row]
    configuration: List[Row]
    engine_conclusions: List[Row]
    report: VerificationReport
    consistency: Dict[str, List[VerificationResult]]
    subsystems: List[SubsystemRow]
    constraints: Dict[str, List[VerificationResult]]
    sar_applicable: Optional[bool]               # None = could not be established
    sar_note: str
    sar_figures: List[KeyFigure]
    sar_aspects: Dict[str, List[VerificationResult]]
    critical_risks: List[VerificationResult]
    priority_warnings: List[VerificationResult]
    uncertainties: List[Uncertainty]
    next_steps: List[NextStep]
    not_modelled: Dict[str, List[str]]
    summary: Dict[str, Any]

    # ---- convenience --------------------------------------------------------------------
    @property
    def results(self) -> List[VerificationResult]:
        return self.report.results

    def verification_groups(self) -> Dict[Status, List[VerificationResult]]:
        out: Dict[Status, List[VerificationResult]] = {s: [] for s in STATUS_ORDER}
        for r in self.report.results:
            out[r.status].append(r)
        return out

    def to_dict(self) -> Dict[str, Any]:
        groups = self.verification_groups()
        return {
            "title": self.title, "generated_at": self.generated_at, "catalog_version": self.catalog_version,
            "scope_notice": SCOPE_NOTICE,
            "mission_overview": {"objective": self.objective, "rows": [r.to_dict() for r in self.overview]},
            "mission_configuration": [r.to_dict() for r in self.configuration],
            "rule_base_conclusions": [r.to_dict() for r in self.engine_conclusions],
            "engineering_verification": {
                s.value: [r.verification_id for r in groups[s]] for s in STATUS_ORDER},
            "missing_requirements": [m.to_dict() for m in self.report.missing_requirements],
            "input_issues": [i.to_dict() for i in self.report.input_issues],
            "system_level_consistency": {
                "classes": {CONSISTENCY_CLASSES[k]: [r.verification_id for r in v] for k, v in self.consistency.items()},
                "subsystem_involvement": [c.to_dict() for c in self.subsystems]},
            "engineering_constraints": {k: [r.verification_id for r in v] for k, v in self.constraints.items()},
            "sar_analysis": {
                "applicable": self.sar_applicable, "note": self.sar_note,
                "key_figures": [k.to_dict() for k in self.sar_figures],
                "aspects": {SAR_ASPECTS[k]: [r.verification_id for r in v] for k, v in self.sar_aspects.items()}},
            "risks_and_recommendations": {
                "critical_risks": [r.verification_id for r in self.critical_risks],
                "priority_warnings": [r.verification_id for r in self.priority_warnings],
                "uncertainties": [u.to_dict() for u in self.uncertainties],
                "next_steps": [n.to_dict() for n in self.next_steps]},
            "verification_summary": self.summary,
            "not_modelled": self.not_modelled,
            "verification_records": [r.to_dict() for r in self.report.results],
            "input_register": [i.to_dict() for i in self.report.inputs_snapshot],
        }


# =============================================================================================
# row tables (what to show). Facts absent from working memory are shown as "not declared".
# =============================================================================================
# (group, label, fact name, optional unit override)
_OVERVIEW: List[Tuple[str, str, str, Optional[str]]] = [
    ("Mission", "Mission type", "mission_type", None),
    ("Mission", "Organisation type", "mission_organization_type", None),
    ("Mission", "Mission duration", "mission_duration_years", None),
    ("Spacecraft", "Form factor (declared)", "form_factor", None),
    ("Spacecraft", "Minimum form factor (rule conclusion)", "min_form_factor", None),
    ("Spacecraft", "Dry mass", "estimated_dry_mass_kg", None),
    ("Spacecraft", "Payload mass", "payload_mass_kg", None),
    ("Spacecraft", "Propellant mass", "propellant_mass_kg", None),
    ("Orbit", "Orbit type", "orbit_type", None),
    ("Orbit", "Altitude", "orbit_altitude_km", None),
    ("Orbit", "Inclination", "orbit_inclination_deg", None),
    ("Orbit", "Sun beta angle", "orbit_beta_angle_deg", None),
    ("Payload", "Payload type", "payload_type", None),
    ("Payload", "Payload carrier frequency", "sar_center_frequency_ghz", None),
]

_CONFIG: List[Tuple[str, str, str, Optional[str]]] = [
    # spacecraft architecture
    ("Spacecraft architecture", "Form factor", "form_factor", None),
    ("Spacecraft architecture", "Primary structure (rule)", "primary_structure_alloy", None),
    ("Spacecraft architecture", "Attitude actuators (rule)", "adcs_actuator_type", None),
    ("Spacecraft architecture", "Attitude sensors (rule)", "adcs_sensor_suite", None),
    ("Spacecraft architecture", "ADCS pointing capability", "adcs_pointing_capability_deg", None),
    ("Spacecraft architecture", "Max roll angle", "adcs_max_roll_angle_deg", None),
    ("Spacecraft architecture", "Pointing requirement", "pointing_accuracy_requirement_deg", None),
    ("Spacecraft architecture", "Thermal control (rule)", "thermal_control_architecture", None),
    ("Spacecraft architecture", "Thermal rejection capacity", "thermal_rejection_capacity_w", None),
    # payload configuration
    ("Payload configuration", "Payload type", "payload_type", None),
    ("Payload configuration", "Imaging mode", "sar_imaging_mode", None),
    ("Payload configuration", "Centre frequency", "sar_center_frequency_ghz", None),
    ("Payload configuration", "Bandwidth", "sar_bandwidth_mhz", None),
    ("Payload configuration", "Pulse width", "sar_pulse_width_us", None),
    ("Payload configuration", "PRF", "sar_prf_hz", None),
    ("Payload configuration", "Peak RF power", "sar_peak_pulse_rf_power_w", None),
    ("Payload configuration", "Antenna length (along track)", "sar_antenna_length_m", None),
    ("Payload configuration", "Antenna width (across track)", "sar_antenna_width_m", None),
    ("Payload configuration", "Antenna deployable", "sar_antenna_deployable", None),
    ("Payload configuration", "Antenna steering", "sar_antenna_steering", None),
    ("Payload configuration", "Look angle", "sar_look_angle_deg", None),
    ("Payload configuration", "Swath width", "sar_swath_width_km", None),
    ("Payload configuration", "Azimuth resolution requirement", "sar_azimuth_resolution_requirement_m", None),
    ("Payload configuration", "Ground-range resolution requirement", "sar_ground_range_resolution_requirement_m", None),
    ("Payload configuration", "Range sampling rate", "sar_range_sampling_rate_mhz", None),
    ("Payload configuration", "Bits per sample", "sar_bits_per_sample", None),
    ("Payload configuration", "Imaging time per orbit", "sar_imaging_time_per_orbit_min", None),
    ("Payload configuration", "Longest collect", "sar_longest_collect_s", None),
    ("Payload configuration", "Payload mass", "payload_mass_kg", None),
    # communications architecture
    ("Communications architecture", "Downlink frequency", "downlink_frequency_ghz", None),
    ("Communications architecture", "Downlink band (rule)", "recommended_comm_downlink_band", None),
    ("Communications architecture", "Downlink data rate (net)", "downlink_data_rate_mbps", None),
    ("Communications architecture", "Downlink antenna gain", "comm_antenna_gain_dbi", None),
    ("Communications architecture", "Modulation (rule)", "modulation_standard", None),
    ("Communications architecture", "Ground contact time", "ground_contact_minutes_per_day", None),
    ("Communications architecture", "Ground passes per day", "ground_passes_per_day", None),
    ("Communications architecture", "Ground-station min elevation", "ground_station_min_elevation_deg", None),
    ("Communications architecture", "Onboard storage", "onboard_storage_gb", None),
    ("Communications architecture", "Payload interface max rate", "payload_interface_max_rate_mbps", None),
    ("Communications architecture", "Spectrum authorisation", "frequency_authorization_status", None),
    ("Communications architecture", "Licensing path (rule)", "spectrum_licensing_path", None),
    # power architecture
    ("Power architecture", "Bus average load", "bus_average_power_w", None),
    ("Power architecture", "SAR imaging DC power", "sar_imaging_dc_power_w", None),
    ("Power architecture", "SAR standby power", "sar_standby_power_w", None),
    ("Power architecture", "Whole-spacecraft average power (legacy input / rule estimate)", "average_power_consumption_w", None),
    ("Power architecture", "Whole-spacecraft peak power (legacy input / rule estimate)", "peak_power_requirement_w", None),
    ("Power architecture", "Orbit-average array generation (BOL)", "eps_orbit_average_generation_bol_w", None),
    ("Power architecture", "Array degradation", "solar_degradation_percent_per_year", None),
    ("Power architecture", "Battery capacity", "battery_capacity_wh", None),
    ("Power architecture", "Battery max depth of discharge", "battery_max_dod_fraction", None),
    ("Power architecture", "Battery max discharge power", "battery_max_discharge_power_w", None),
    ("Power architecture", "Battery round-trip efficiency", "eps_battery_roundtrip_efficiency", None),
    ("Power architecture", "Battery cycle life", "battery_cycle_life_cycles", None),
    ("Power architecture", "Solar panel type (rule)", "solar_panel_type", None),
    ("Power architecture", "Bus voltage (rule)", "eps_regulated_bus_voltage", None),
    # propulsion configuration
    ("Propulsion configuration", "Propulsion system present", "has_propulsion_system", None),
    ("Propulsion configuration", "Drag sail present", "has_drag_sail", None),
    ("Propulsion configuration", "Specific impulse", "propulsion_isp_s", None),
    ("Propulsion configuration", "Propellant mass", "propellant_mass_kg", None),
    ("Propulsion configuration", "Mission delta-v requirement", "required_delta_v_ms", None),
    ("Propulsion configuration", "Disposal delta-v (rule estimate)", "required_deorbit_delta_v_ms", None),
    ("Propulsion configuration", "Disposal method (rule)", "deorbit_compliance_method", None),
    ("Propulsion configuration", "Dispenser mass limit", "dispenser_mass_limit_kg", None),
]

# Conclusions of the production rule base that the report quotes, without endorsing them as certification.
_ENGINE: List[Tuple[str, str, str]] = [
    ("Rule-base hazard roll-up", "mission_hazard_level", "Highest-priority hazard concluded by the production rules."),
    ("Rule-base feasibility flag", "configuration_feasibility", "Rule-derived flag; a screening conclusion, not a feasibility proof."),
    ("Rule-base redesign suggestion", "recommended_redesign", "Suggested by the production rules."),
    ("Rule-base sign-off label", "orbitforge_mission_signoff",
     "Internal label of the rule base. It is NOT a certification, approval or flight-readiness statement."),
    ("Disposal compliance (rule)", "deorbit_regulation_compliant", "Rule-based screening of the 5-year disposal expectation."),
]

# (label, check id, metric key, unit, scale-to-percent)
_SAR_FIGURES: List[Tuple[str, str, str, str, bool]] = [
    ("Incidence angle at beam centre", "VER-SAR-001", "incidence_deg", "deg", False),
    ("Slant range", "VER-SAR-001", "slant_range_km", "km", False),
    ("Limb look angle (maximum that hits the Earth)", "VER-SAR-001", "limb_look_deg", "deg", False),
    ("Slant-range resolution c/2B", "VER-SAR-002", "slant_resolution_m", "m", False),
    ("Ground-range resolution", "VER-SAR-002", "ground_resolution_m", "m", False),
    ("Best-case azimuth resolution L/2", "VER-SAR-003", "best_case_azimuth_resolution_m", "m", False),
    ("PRF floor (azimuth Doppler sampling)", "VER-SAR-004", "prf_min_hz", "Hz", False),
    ("PRF ceiling (range echo window)", "VER-SAR-004", "prf_max_hz", "Hz", False),
    ("Declared PRF", "VER-SAR-004", "prf_hz", "Hz", False),
    ("Transmit duty cycle", "VER-SAR-005", "duty_cycle", "%", True),
    ("Average radiated RF power", "VER-SAR-005", "average_rf_power_w", "W", False),
    ("Implied DC-to-RF efficiency", "VER-SAR-005", "implied_dc_to_rf_efficiency", "%", True),
    ("Raw data rate while imaging", "VER-SAR-006", "raw_data_rate_mbps", "Mbit/s", False),
    ("Receive window", "VER-SAR-006", "receive_window_us", "us", False),
    ("Swath extent / 3 dB elevation beamwidth", "VER-ANT-001", "ratio", "", False),
    ("Two-way pointing loss (screening)", "VER-ANT-002", "two_way_loss_db", "dB", False),
    ("Orbit-average electrical demand", "VER-EPS-001", "avg_demand_w", "W", False),
    ("Required orbit-average generation", "VER-EPS-001", "required_generation_w", "W", False),
    ("Peak electrical load", "VER-EPS-002", "peak_load_w", "W", False),
    ("Worst-case eclipse discharge", "VER-EPS-003", "eclipse_discharge_wh", "Wh", False),
    ("Heat dissipated while imaging", "VER-THM-001", "heat_during_imaging_w", "W", False),
    ("Adiabatic temperature rise (upper bound)", "VER-THM-001", "adiabatic_temp_rise_k", "K", False),
    ("Longest-collect data volume", "VER-DAT-001", "collect_volume_gb", "GB", False),
    ("Daily data volume (calculated)", "VER-DAT-002", "daily_volume_gb", "GB/day", False),
    ("Daily downlink capacity", "VER-DAT-002", "downlink_capacity_gb_per_day", "GB/day", False),
]

_PROV_LABEL = {Provenance.USER_DECLARED: "declared", Provenance.RULE_DERIVED: "rule-derived",
               Provenance.SYSTEM_DEFAULT: "default", Provenance.ASSUMPTION: "assumption",
               Provenance.CALCULATED: "calculated"}


# =============================================================================================
# builders
# =============================================================================================
def _rows(table, wm: WorkingMemory, invalid: Dict[str, str]) -> List[Row]:
    rows: List[Row] = []
    for group, label, name, unit_override in table:
        spec = INPUT_SCHEMA.get(name)
        unit = unit_override or (spec.unit if spec else None)
        if not wm.has(name) or wm.get_value(name) is None:
            rows.append(Row(group, label, NOT_DECLARED, unit, NOT_DECLARED, name))
            continue
        fact = wm.get_fact(name)
        if name in invalid:
            rows.append(Row(group, label, repr(fact.value), unit, "INVALID", name, invalid[name]))
            continue
        prov = _PROV_LABEL[provenance_of(fact.source)]
        src = fact.source.split("rule:", 1)[1] if fact.source.startswith("rule:") else name
        rows.append(Row(group, label, fmt(fact.value), unit or fact.unit, prov, src))
    return rows


def _calculated_orbit_rows(wm: WorkingMemory, invalid: Dict[str, str]) -> List[Row]:
    """Orbital period and eclipse fraction for a circular Earth orbit (calculations.py), tagged 'calculated'."""
    rows: List[Row] = []
    if not wm.has("orbit_altitude_km") or "orbit_altitude_km" in invalid:
        return rows
    if wm.get_value("orbit_type") in ("lunar_orbit", "interplanetary"):
        return rows
    try:
        h = float(wm.get_value("orbit_altitude_km"))
        rows.append(Row("Orbit", "Orbital period", fmt(calc.orbital_period_s(h) / 60.0), "min", "calculated",
                        "calculations.orbital_period_s", "circular Keplerian orbit"))
        beta = wm.get_value("orbit_beta_angle_deg")
        if beta is not None and "orbit_beta_angle_deg" not in invalid:
            rows.append(Row("Orbit", f"Eclipse fraction (beta = {fmt(beta)} deg)", fmt(calc.eclipse_fraction(h, float(beta))), "fraction",
                            "calculated", "calculations.eclipse_fraction", "cylindrical Earth shadow"))
        else:
            rows.append(Row("Orbit", "Eclipse fraction (worst case, beta = 0 deg)", fmt(calc.eclipse_fraction(h, 0.0)), "fraction",
                            "calculated", "calculations.eclipse_fraction", "beta angle not declared; longest eclipse shown"))
    except (calc.CalcError, TypeError, ValueError):
        pass
    return rows


def _consistency(results: List[VerificationResult]) -> Dict[str, List[VerificationResult]]:
    out: Dict[str, List[VerificationResult]] = {k: [] for k in CONSISTENCY_CLASSES}
    for r in results:
        if r.consistency_class and r.status != Status.NOT_APPLICABLE:
            out[r.consistency_class].append(r)
    return out


def _worst(statuses) -> Optional[Status]:
    statuses = [x for x in statuses if x != Status.NOT_APPLICABLE]
    return max(statuses, key=lambda x: _STATUS_RANK[x]) if statuses else None


def _subsystem_rows(results: List[VerificationResult]) -> List[SubsystemRow]:
    rows = []
    for code, name in SUBSYSTEMS.items():
        owned = [r for r in results if r.subsystem == code]
        if not owned and not any(code in r.couples for r in results):
            continue
        counts = {s.value: sum(1 for r in owned if r.status == s) for s in STATUS_ORDER}
        sys_level = [r for r in results if r.consistency_class and code in r.couples and r.status != Status.NOT_APPLICABLE]
        rows.append(SubsystemRow(code, name, counts, _worst(r.status for r in owned),
                                 _worst(r.status for r in sys_level), sorted(r.verification_id for r in sys_level)))
    return rows


def _constraints(results: List[VerificationResult]) -> Dict[str, List[VerificationResult]]:
    out: Dict[str, List[VerificationResult]] = {g: [] for g in CONSTRAINT_GROUPS}
    for r in results:
        if r.constraint_group:
            out.setdefault(r.constraint_group, []).append(r)
    return out


def _sar_section(wm: WorkingMemory, report: VerificationReport) -> Tuple[Optional[bool], str, List[KeyFigure], Dict[str, List[VerificationResult]]]:
    ptype = wm.get_value("payload_type")
    aspects: Dict[str, List[VerificationResult]] = {k: [] for k in SAR_ASPECTS}
    if ptype is None:
        return None, "Payload type is not declared, so SAR applicability could not be established.", [], aspects
    if ptype != SAR_PAYLOAD:
        return False, f"Not applicable: the declared payload type is '{ptype}', not a SAR payload.", [], aspects
    for r in report.results:
        if r.sar_aspect and r.status != Status.NOT_APPLICABLE:
            aspects[r.sar_aspect].append(r)
    figures: List[KeyFigure] = []
    for label, vid, metric, unit, pct in _SAR_FIGURES:
        r = report.get(vid)
        if r is None or r.status == Status.NOT_APPLICABLE:
            continue
        v = r.metrics.get(metric)
        shown = None if v is None else fmt(v * 100.0 if pct else v)
        figures.append(KeyFigure(label, shown, unit, vid, r.status.value, metric))
    return True, ("SAR payload declared. Figures below are the metrics emitted by the named verification checks; "
                  "'not computed' means the check could not run because required inputs are missing."), figures, aspects


def _risks(report: VerificationReport) -> Tuple[List[VerificationResult], List[VerificationResult], List[Uncertainty], List[NextStep]]:
    rs = report.results
    critical = sorted((r for r in rs if r.status == Status.FAIL), key=lambda r: (-r.severity.rank, r.verification_id))
    priority = sorted((r for r in rs if r.status == Status.WARNING and r.severity.rank >= Severity.HIGH.rank),
                      key=lambda r: (-r.severity.rank, r.verification_id))

    unc: List[Uncertainty] = []
    # (1) conclusions that rest on values OrbitForge estimated, not on user declarations
    reliance: Dict[str, List[str]] = {}
    for r in rs:
        if r.status in (Status.PASS, Status.WARNING, Status.FAIL):
            for i in r.input_parameters:
                if i.provenance in (Provenance.RULE_DERIVED, Provenance.SYSTEM_DEFAULT):
                    reliance.setdefault(f"{i.name} ({i.source})", []).append(r.verification_id)
    for key, ids in sorted(reliance.items()):
        unc.append(Uncertainty("rule-derived input", f"{key} is a rule-base estimate or default, not a user declaration.", sorted(set(ids))))
    # (2) stated assumptions vs applied catalog criteria
    assumptions: Dict[str, List[str]] = {}
    criteria: Dict[str, List[str]] = {}
    for r in rs:
        if r.status == Status.NOT_APPLICABLE:
            continue
        for a in r.assumptions:
            (criteria if _PARAM_NOTE.match(a) else assumptions).setdefault(a, []).append(r.verification_id)
    for text, ids in sorted(assumptions.items(), key=lambda kv: kv[1][0]):
        unc.append(Uncertainty("assumption", text, sorted(set(ids))))
    for text, ids in sorted(criteria.items(), key=lambda kv: kv[1][0]):
        unc.append(Uncertainty("applied criterion", text, sorted(set(ids))))

    steps: List[NextStep] = []
    seen: Dict[str, NextStep] = {}

    def add(driver: str, text: str, vid: str) -> None:
        if text in seen:
            if vid not in seen[text].verification_ids:
                seen[text].verification_ids.append(vid)
            return
        step = NextStep(0, text, [vid], driver)
        seen[text] = step
        steps.append(step)

    for r in critical:
        add("FAIL", r.corrective_action, r.verification_id)
    for r in sorted((r for r in rs if r.status == Status.WARNING), key=lambda r: (-r.severity.rank, r.verification_id)):
        add("WARNING", r.corrective_action, r.verification_id)
    if report.missing_requirements:
        top = report.missing_requirements[:10]
        text = ("Declare the missing requirements in the register, starting with those that unblock the most checks: "
                + ", ".join(f"{m.parameter} ({len(m.needed_by)})" for m in top)
                + (f" and {len(report.missing_requirements) - len(top)} more." if len(report.missing_requirements) > len(top) else "."))
        ids = sorted({i for m in report.missing_requirements for i in m.needed_by})
        steps.append(NextStep(0, text, ids, "NOT EVALUATED"))
    for r in rs:
        if r.status == Status.NOT_EVALUATED and not r.missing_inputs and r.corrective_action:
            add("NOT EVALUATED", r.corrective_action, r.verification_id)
    for n, s in enumerate(steps, 1):
        s.priority = n
    return critical, priority, unc, steps


def _summary(report: VerificationReport, wm: WorkingMemory, catalog: VerificationCatalog) -> Dict[str, Any]:
    ev = [r for r in report.results if r.status in (Status.PASS, Status.WARNING, Status.FAIL)]
    basis = {b.value: 0 for b in Basis}
    for r in ev:
        basis[r.basis.value] += 1
    non_user = sum(1 for r in ev if r.relies_on_non_user_inputs)
    return {
        "overall_assessment": report.overall_assessment,
        "counts": report.counts,
        "total_checks": len(report.results),
        "applicable_checks": report.applicable_count,
        "evaluated_checks": report.evaluated_count,
        "coverage_percent": round(100.0 * report.coverage_fraction, 1),
        "evaluated_by_basis": basis,
        "evaluated_relying_on_non_user_inputs": non_user,
        "invalid_inputs": len(report.input_issues),
        "missing_requirements": len(report.missing_requirements),
        "catalog_version": catalog.version,
        "statement": ("This is a preliminary, rule-based consistency assessment of the declared configuration. It is not a "
                      "certification, qualification or flight-readiness statement, and the result applies only to the checks listed."),
    }


def build_assessment(wm: WorkingMemory, report: VerificationReport, *, title: str = "Preliminary Mission Engineering Assessment",
                     objective: Optional[str] = None, catalog: Optional[VerificationCatalog] = None) -> MissionAssessment:
    """Arrange a verification run into the assessment sections. Pure presentation logic; no engineering result is computed here."""
    catalog = catalog or load_catalog()
    invalid = {i.name: i.reason for i in report.input_issues}
    if objective is None and "mission_objective" not in invalid and wm.has("mission_objective"):
        declared = wm.get_value("mission_objective")
        objective = declared.strip() if isinstance(declared, str) and declared.strip() else None

    overview = _rows(_OVERVIEW, wm, invalid) + _calculated_orbit_rows(wm, invalid)
    order = {g: n for n, g in enumerate(dict.fromkeys(g for g, *_ in _OVERVIEW))}
    overview.sort(key=lambda r: order.get(r.group, 99))        # stable: keeps row order inside a group
    configuration = _rows(_CONFIG, wm, invalid)

    engine_rows = []
    for label, name, note in _ENGINE:
        if wm.has(name) and wm.get_value(name) is not None:
            f = wm.get_fact(name)
            engine_rows.append(Row("Production-rule conclusions", label, fmt(f.value), None, _PROV_LABEL[provenance_of(f.source)],
                                   f.source.split("rule:", 1)[1] if f.source.startswith("rule:") else name, note))

    sar_applicable, sar_note, figures, aspects = _sar_section(wm, report)
    critical, priority, unc, steps = _risks(report)

    nm: Dict[str, List[str]] = {}
    for item in catalog.not_modelled:
        nm.setdefault(item["subsystem"], []).append(item["item"])

    return MissionAssessment(
        title=title, generated_at=report.generated_at, catalog_version=report.catalog_version, objective=objective,
        overview=overview, configuration=configuration, engine_conclusions=engine_rows, report=report,
        consistency=_consistency(report.results), subsystems=_subsystem_rows(report.results),
        constraints=_constraints(report.results), sar_applicable=sar_applicable, sar_note=sar_note, sar_figures=figures,
        sar_aspects=aspects, critical_risks=critical, priority_warnings=priority, uncertainties=unc, next_steps=steps,
        not_modelled=nm, summary=_summary(report, wm, catalog))
