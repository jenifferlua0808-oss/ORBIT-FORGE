"""
Presentation-independent model for the engineering-verification UI.

Everything the Streamlit view needs that is not a widget call lives here so it can be unit-tested:
  * FORM_GROUPS     - how the input schema is grouped on the input form (every schema parameter exactly once)
  * parse_form      - raw widget text -> facts. Blank / "not declared" means NOT DECLARED: no value is ever invented.
  * filter_results  - status / subsystem / severity / text filtering of verification records
  * results_table   - flat rows for a table view
  * list_sources    - the demo scenarios and, optionally, the current working memory

Nothing here computes an engineering result.
"""

from __future__ import annotations

from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

from expert_system.verification.models import SUBSYSTEMS, Severity, Status, VerificationResult
from expert_system.verification.schema import INPUT_SCHEMA, ParamSpec

NOT_DECLARED_LABEL = "not declared"

# Ordered groups -> parameter names. test_verification_ui.py asserts that every schema parameter appears exactly once.
FORM_GROUPS: Dict[str, Tuple[str, ...]] = {
    "Mission, orbit and configuration": (
        "mission_objective", "mission_type", "payload_type", "form_factor", "orbit_type", "orbit_altitude_km",
        "orbit_inclination_deg", "orbit_beta_angle_deg", "mission_duration_years"),
    "SAR waveform and antenna": (
        "sar_imaging_mode", "sar_center_frequency_ghz", "sar_bandwidth_mhz", "sar_pulse_width_us", "sar_prf_hz",
        "sar_peak_pulse_rf_power_w", "sar_antenna_length_m", "sar_antenna_width_m", "sar_antenna_deployable",
        "sar_antenna_steering", "sar_antenna_stowed_length_mm", "sar_antenna_stowed_width_mm",
        "sar_antenna_stowed_thickness_mm"),
    "SAR geometry and requirements": (
        "sar_look_angle_deg", "sar_swath_width_km", "sar_azimuth_resolution_requirement_m",
        "sar_ground_range_resolution_requirement_m"),
    "SAR data chain and storage": (
        "sar_range_sampling_rate_mhz", "sar_bits_per_sample", "payload_interface_max_rate_mbps",
        "daily_data_volume_mb", "onboard_storage_gb"),
    "SAR power, timeline and thermal": (
        "sar_imaging_dc_power_w", "sar_standby_power_w", "sar_imaging_time_per_orbit_min", "sar_longest_collect_s",
        "sar_thermal_mass_j_per_k", "sar_allowable_temp_rise_k", "thermal_rejection_capacity_w"),
    "Mass and propulsion": (
        "estimated_dry_mass_kg", "payload_mass_kg", "propellant_mass_kg", "dispenser_mass_limit_kg",
        "has_propulsion_system", "has_drag_sail", "propulsion_isp_s", "required_delta_v_ms"),
    "Electrical power": (
        "bus_average_power_w", "average_power_consumption_w", "peak_power_requirement_w",
        "eps_orbit_average_generation_bol_w", "solar_degradation_percent_per_year", "eps_battery_roundtrip_efficiency",
        "battery_capacity_wh", "battery_max_dod_fraction", "battery_max_discharge_power_w", "battery_cycle_life_cycles"),
    "Attitude control, communications and regulatory": (
        "pointing_accuracy_requirement_deg", "adcs_pointing_capability_deg", "adcs_max_roll_angle_deg",
        "downlink_frequency_ghz", "downlink_data_rate_mbps", "ground_contact_minutes_per_day",
        "ground_passes_per_day", "ground_station_min_elevation_deg", "comm_antenna_gain_dbi",
        "frequency_authorization_status"),
}

# Free-text schema parameters are offered as a selection of the identifiers the rule base understands.
STRING_CHOICES: Dict[str, Tuple[str, ...]] = {
    "payload_type": ("synthetic_aperture_radar_sar", "earth_obs_optical_rgb", "hyperspectral_imaging",
                     "earth_obs_thermal_tir", "iot_ais_receiver", "iot_lora_transceiver",
                     "radiation_dosimeter_dos", "biology_microfluidics_lab"),
    "orbit_type": ("sso", "leo", "equatorial", "lunar_orbit", "interplanetary"),
    "mission_type": ("sar_imaging", "earth_observation", "iot_telecom", "deep_space_exploration", "maritime_tracking"),
}
FORM_FACTOR_CHOICES: Tuple[str, ...] = ("1U", "1.5U", "2U", "3U", "6U", "12U", "16U")


def grouped_names() -> List[str]:
    return [n for names in FORM_GROUPS.values() for n in names]


def widget_kind(spec: ParamSpec) -> str:
    """'number' | 'bool' | 'text' | 'choice' for the widget that edits this parameter."""
    if spec.kind in ("float", "int"):
        return "number"
    if spec.kind == "bool":
        return "bool"
    if spec.kind == "str" and spec.name not in STRING_CHOICES:
        return "text"
    return "choice"


def choices_for(spec: ParamSpec) -> Tuple[str, ...]:
    """Choices for a 'choice' parameter (never includes the not-declared entry)."""
    if spec.kind == "enum":
        return spec.choices
    if spec.kind == "formfactor":
        return FORM_FACTOR_CHOICES
    return STRING_CHOICES.get(spec.name, ())


def label_for(spec: ParamSpec) -> str:
    return f"{spec.description} [{spec.unit}]" if spec.unit else spec.description


def parse_raw(spec: ParamSpec, raw: Any) -> Tuple[bool, Any]:
    """
    Convert one widget value into (declared, value).

    * blank / None / "not declared"  -> (False, None): the parameter is NOT DECLARED.
    * numeric text that parses       -> float.
    * numeric text that does not     -> the original text, so the schema validator reports it (VER-CFG-001)
                                        instead of the UI silently dropping or "fixing" it.
    """
    if raw is None:
        return False, None
    if isinstance(raw, str):
        text = raw.strip()
        if text == "" or text.lower() == NOT_DECLARED_LABEL:
            return False, None
        kind = widget_kind(spec)
        if kind == "number":
            try:
                return True, float(text.replace(",", ""))
            except ValueError:
                return True, text
        if kind == "bool":
            low = text.lower()
            if low in ("yes", "true"):
                return True, True
            if low in ("no", "false"):
                return True, False
            return True, text
        return True, text
    return True, raw


def parse_form(raw_values: Dict[str, Any]) -> Dict[str, Any]:
    """Turn {parameter: widget value} into facts, dropping every parameter that is not declared."""
    facts: Dict[str, Any] = {}
    for name, raw in raw_values.items():
        spec = INPUT_SCHEMA.get(name)
        if spec is None:
            continue
        declared, value = parse_raw(spec, raw)
        if declared:
            facts[name] = value
    return facts


def to_widget_value(spec: ParamSpec, value: Any) -> str:
    """Inverse of parse_raw for pre-filling the form from existing facts."""
    if value is None:
        return "" if widget_kind(spec) in ("number", "text") else NOT_DECLARED_LABEL
    if isinstance(value, bool):
        return "yes" if value else "no"
    if isinstance(value, float) and value == int(value) and abs(value) < 1e15:
        return str(int(value)) if spec.kind == "int" else repr(value)
    return str(value)


# ---------------------------------------------------------------------------------------------
# result filtering and tabulation
# ---------------------------------------------------------------------------------------------
def filter_results(results: Iterable[VerificationResult], statuses: Optional[Sequence[str]] = None,
                   subsystems: Optional[Sequence[str]] = None, severities: Optional[Sequence[str]] = None,
                   text: str = "") -> List[VerificationResult]:
    """Empty / None selector = no restriction on that axis. ``text`` matches id, title, requirement and rationale."""
    needle = (text or "").strip().lower()
    out = []
    for r in results:
        if statuses and r.status.value not in statuses:
            continue
        if subsystems and r.subsystem not in subsystems:
            continue
        if severities and r.severity.value not in severities:
            continue
        if needle and needle not in " ".join((r.verification_id, r.title, r.requirement, r.rationale)).lower():
            continue
        out.append(r)
    return out


def results_table(results: Iterable[VerificationResult]) -> List[Dict[str, Any]]:
    rows = []
    for r in results:
        rows.append({
            "ID": r.verification_id, "Subsystem": f"{r.subsystem} - {r.subsystem_name}", "Check": r.title,
            "Status": r.status.value, "Severity": r.severity.value, "Actual": r.actual_value or "",
            "Expected": r.expected_condition, "Basis": r.basis.value, "Evidence": r.evidence_quality})
    return rows


_PROV_TEXT = {"user_declared": "declared", "rule_derived": "RULE-DERIVED ESTIMATE", "assumption": "ASSUMPTION",
              "system_default": "ENGINE DEFAULT", "calculated": "calculated"}


def record_markdown(r: VerificationResult) -> str:
    """One complete, traceable verification record as Markdown (the fields required of every result)."""
    def bullets(items: Sequence[str]) -> str:
        return "\n".join(f"- {i}" for i in items) if items else "- none"

    inputs = "\n".join(
        f"| `{i.name}` | {i.value!r} | {i.unit or ''} | {_PROV_TEXT.get(i.provenance.value, i.provenance.value)} |"
        for i in r.input_parameters)
    inputs_block = ("| Parameter | Value | Unit | Provenance |\n|---|---|---|---|\n" + inputs) if inputs else "_none used_"
    parts = [
        f"**Requirement / constraint.** {r.requirement}",
        f"**Expected condition.** {r.expected_condition}",
        f"**Actual value.** {r.actual_value if r.actual_value is not None else 'not available'}",
        f"**Status.** {r.status.value} &nbsp;·&nbsp; **Severity if violated.** {r.severity.value} "
        f"&nbsp;·&nbsp; **Authority.** {r.basis.value.replace('_', ' ')} &nbsp;·&nbsp; **Evidence.** {r.evidence_quality}",
        f"**Rationale.** {r.rationale}",
        f"**Recommended corrective action.** {r.corrective_action}",
        "**Input parameters**\n\n" + inputs_block,
        "**Missing inputs**\n" + bullets(r.missing_inputs),
        "**Assumptions applicable to this result**\n" + bullets(r.assumptions),
        "**Limitations**\n" + bullets(r.limitations),
        f"**Reference.** {r.reference or 'none (internal relation or screening criterion; see assumptions)'}",
        f"**Related production rules.** {', '.join(r.related_rules) or 'none'}",
    ]
    if r.error:
        parts.insert(0, "**SOFTWARE DEFECT: an evaluator raised an internal error; this is not an engineering finding.**")
    return "\n\n".join(parts)


def status_options() -> List[str]:
    return [s.value for s in Status]


def severity_options() -> List[str]:
    return [s.value for s in sorted(Severity, key=lambda s: -s.rank)]


def subsystem_options() -> List[Tuple[str, str]]:
    return list(SUBSYSTEMS.items())


# ---------------------------------------------------------------------------------------------
# input sources
# ---------------------------------------------------------------------------------------------
SOURCE_SCENARIO = "Verification demo scenario"
SOURCE_WORKING_MEMORY = "Current working memory (Mission Advisor / scenario)"
SOURCE_FORM = "Enter parameters manually"
SOURCES: Tuple[str, ...] = (SOURCE_SCENARIO, SOURCE_WORKING_MEMORY, SOURCE_FORM)
