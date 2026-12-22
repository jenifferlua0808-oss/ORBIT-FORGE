"""
Input schema for the verification layer: type, unit, plausibility range and the engineering
reason each parameter matters (used verbatim in the Missing Requirements register).

Ranges are PLAUSIBILITY bounds whose purpose is to catch unit mistakes and typos (e.g. a
frequency entered in Hz instead of GHz). They are not engineering requirements.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Tuple

from expert_system.verification.models import InputIssue


@dataclass(frozen=True)
class ParamSpec:
    name: str
    kind: str                       # "float" | "int" | "bool" | "enum" | "str" | "formfactor"
    unit: Optional[str]
    description: str
    why: str                        # why the parameter matters to the verification
    min: Optional[float] = None
    max: Optional[float] = None
    min_exclusive: bool = False     # True -> value must be > min
    max_exclusive: bool = False
    choices: Tuple[str, ...] = ()
    legacy: bool = False            # True if the parameter pre-dates the verification layer


def _f(name, unit, desc, why, **kw):
    return ParamSpec(name, "float", unit, desc, why, **kw)


_SPECS: List[ParamSpec] = [
    # ---------------------------------------------------------------- legacy (existing) inputs
    _f("orbit_altitude_km", "km", "Circular orbit altitude above the equatorial radius",
       "Sets orbital period, eclipse duration, velocity, ground geometry and decay behaviour.",
       min=0, min_exclusive=True, max=100000, legacy=True),
    _f("orbit_inclination_deg", "deg", "Orbit inclination",
       "Sets nodal precession (sun-synchronism) and ground coverage.", min=0, max=180, legacy=True),
    _f("mission_duration_years", "years", "Required operational lifetime",
       "Drives degradation, battery cycling, propellant and disposal assumptions.",
       min=0, min_exclusive=True, max=50, legacy=True),
    _f("estimated_dry_mass_kg", "kg", "Total spacecraft dry mass (bus + payload, without propellant)",
       "Mass budget against the dispenser limit; also the rocket-equation initial mass.",
       min=0, min_exclusive=True, max=1000, legacy=True),
    _f("average_power_consumption_w", "W", "Whole-spacecraft orbit-average electrical demand (legacy input)",
       "Energy balance and battery sizing.", min=0, max=10000, legacy=True),
    _f("peak_power_requirement_w", "W", "Whole-spacecraft peak electrical demand (legacy input)",
       "Peak-power capability of the battery and regulators.", min=0, max=10000, legacy=True),
    _f("daily_data_volume_mb", "MB/day", "Payload data volume generated per day (decimal MB)",
       "Compared with storage and downlink capacity.", min=0, max=1e9, legacy=True),
    _f("pointing_accuracy_requirement_deg", "deg", "Required spacecraft pointing accuracy (3-sigma)",
       "Compared with the ADCS pointing capability.", min=0, min_exclusive=True, max=180, legacy=True),
    ParamSpec("form_factor", "formfactor", None, "CubeSat form factor (e.g. 6U, 12U)",
              "Selects the dispenser mass limit and stowage envelope.", legacy=True),
    ParamSpec("has_propulsion_system", "bool", None, "Spacecraft carries a propulsion system",
              "Determines whether delta-v requirements can be met.", legacy=True),
    ParamSpec("has_drag_sail", "bool", None, "Spacecraft carries a deployable drag sail",
              "Determines the available passive disposal method.", legacy=True),
    ParamSpec("payload_type", "str", None, "Primary payload identifier", "Selects payload-specific checks.", legacy=True),
    ParamSpec("mission_type", "str", None, "Mission type identifier (e.g. sar_imaging)",
              "Checked for consistency with the payload type.", legacy=True),
    ParamSpec("orbit_type", "str", None, "Orbit regime (sso, leo, equatorial, lunar_orbit, ...)",
              "Selects Earth-orbit checks and the sun-synchronous check.", legacy=True),

    # ---------------------------------------------------------------- mission statement
    ParamSpec("mission_objective", "str", None, "Mission objective (free text)",
              "Stated purpose of the mission, reported in the assessment. OrbitForge records it; it does not "
              "automatically judge whether the configuration serves it."),

    # ---------------------------------------------------------------- SAR payload
    _f("sar_center_frequency_ghz", "GHz", "SAR carrier frequency",
       "Sets wavelength (beamwidths), band coexistence with the downlink and spectrum filing.",
       min=0.1, max=100),
    _f("sar_bandwidth_mhz", "MHz", "SAR chirp / signal bandwidth",
       "Sets range resolution c/2B, receive sampling rate and occupied spectrum.", min=0, min_exclusive=True, max=5000),
    _f("sar_pulse_width_us", "us", "Transmit pulse width",
       "Sets transmit duty cycle, the echo-window timing limit and thermal load.", min=0, min_exclusive=True, max=10000),
    _f("sar_prf_hz", "Hz", "Pulse repetition frequency",
       "Must sit inside the Doppler (azimuth) / range-window (swath) PRF window.", min=0, min_exclusive=True, max=1e6),
    _f("sar_peak_pulse_rf_power_w", "W", "Peak RF output power during a pulse",
       "With duty cycle gives average radiated power and hence payload heat dissipation.", min=0, min_exclusive=True, max=1e5),
    _f("sar_antenna_length_m", "m", "SAR antenna dimension along track (azimuth)",
       "Sets azimuth resolution (L/2), Doppler bandwidth (PRF floor) and azimuth beamwidth.", min=0, min_exclusive=True, max=50),
    _f("sar_antenna_width_m", "m", "SAR antenna dimension across track (elevation)",
       "Sets the elevation beamwidth that must cover the swath.", min=0, min_exclusive=True, max=50),
    ParamSpec("sar_antenna_deployable", "bool", None, "SAR antenna is stowed for launch and deployed on orbit",
              "A non-deployable antenna must fit the launch envelope as-is.", ),
    ParamSpec("sar_antenna_steering", "enum", None, "How the SAR beam is pointed at the look angle",
              "A body-fixed antenna needs spacecraft roll to reach the look angle.",
              choices=("body_fixed", "mechanical_gimbal", "electronic")),
    ParamSpec("sar_imaging_mode", "enum", None, "SAR imaging mode",
              "Resolution and PRF models in OrbitForge cover stripmap only.",
              choices=("stripmap", "spotlight", "scansar", "other")),
    _f("sar_antenna_stowed_length_mm", "mm", "Stowed antenna dimension 1", "Launch-envelope fit.", min=0, min_exclusive=True, max=5000),
    _f("sar_antenna_stowed_width_mm", "mm", "Stowed antenna dimension 2", "Launch-envelope fit.", min=0, min_exclusive=True, max=5000),
    _f("sar_antenna_stowed_thickness_mm", "mm", "Stowed antenna dimension 3", "Launch-envelope fit.", min=0, min_exclusive=True, max=5000),
    _f("sar_look_angle_deg", "deg", "Off-nadir look angle of the beam centre",
       "Sets incidence angle, slant range, ground resolution and required roll.", min=0, max=90, max_exclusive=True),
    _f("sar_swath_width_km", "km", "Required ground-range swath width",
       "Sets echo window (PRF ceiling), elevation beamwidth demand and data rate.", min=0, min_exclusive=True, max=1000),
    _f("sar_azimuth_resolution_requirement_m", "m", "Required azimuth resolution",
       "Compared with the best-case L/2 achievable by the antenna length.", min=0, min_exclusive=True, max=1000),
    _f("sar_ground_range_resolution_requirement_m", "m", "Required ground-range resolution",
       "Compared with c/(2 B sin(incidence)).", min=0, min_exclusive=True, max=1000),
    _f("sar_range_sampling_rate_mhz", "MHz", "Complex receive sampling rate",
       "Must be >= bandwidth; sets raw data rate.", min=0, min_exclusive=True, max=10000),
    _f("sar_bits_per_sample", "bits", "Stored bits per I (or Q) sample after any compression",
       "Raw data rate and volume.", min=1, max=32),
    _f("sar_imaging_dc_power_w", "W", "Mean DC power drawn by the SAR while imaging",
       "Peak power demand and thermal load on the power system.", min=0, min_exclusive=True, max=10000),
    _f("sar_standby_power_w", "W", "SAR DC power when not imaging",
       "Contributes to the orbit-average load.", min=0, max=1000),
    _f("sar_imaging_time_per_orbit_min", "min/orbit", "Average imaging time per orbit",
       "Sets payload duty cycle, orbit-average power and daily data volume.", min=0, min_exclusive=True, max=200),
    _f("sar_longest_collect_s", "s", "Longest contiguous imaging collect",
       "Sets battery burst energy, thermal rise and per-collect storage.", min=0, min_exclusive=True, max=20000),
    _f("sar_thermal_mass_j_per_k", "J/K", "Thermal capacitance that absorbs payload burst heat",
       "Adiabatic temperature-rise bound during a collect.", min=0, min_exclusive=True, max=1e7),
    _f("sar_allowable_temp_rise_k", "K", "Allowed payload temperature rise during a collect",
       "Limit for the burst thermal bound (from the payload ICD).", min=0, min_exclusive=True, max=200),
    _f("payload_interface_max_rate_mbps", "Mbps", "Maximum sustained payload-to-storage interface rate",
       "The raw SAR data rate must not exceed what the data handling chain can ingest.", min=0, min_exclusive=True, max=1e6),

    # ---------------------------------------------------------------- spacecraft / bus
    _f("payload_mass_kg", "kg", "Payload mass", "Mass budget and payload mass fraction.", min=0, min_exclusive=True, max=1000),
    _f("propellant_mass_kg", "kg", "Usable propellant mass", "Wet-mass budget and delta-v capability.", min=0, max=1000),
    _f("dispenser_mass_limit_kg", "kg", "Maximum total mass accepted by the selected dispenser / launch provider",
       "Replaces the CDS 'typical maximum' mass when the launch provider has stated a limit.", min=0, min_exclusive=True, max=1000),
    _f("bus_average_power_w", "W", "Orbit-average bus (non-SAR) electrical load",
       "Combined with SAR demand for the energy balance.", min=0, max=10000),
    _f("eps_orbit_average_generation_bol_w", "W", "Beginning-of-life orbit-average solar generation (whole orbit incl. eclipse)",
       "Energy balance against orbit-average demand.", min=0, min_exclusive=True, max=100000),
    _f("solar_degradation_percent_per_year", "%/yr", "Annual solar-array output degradation",
       "End-of-life generation; OrbitForge does not assume a value.", min=0, max=100, max_exclusive=True),
    _f("eps_battery_roundtrip_efficiency", "fraction", "Battery charge/discharge round-trip efficiency",
       "Energy lost passing eclipse energy through the battery.", min=0, min_exclusive=True, max=1),
    _f("battery_capacity_wh", "Wh", "Installed battery energy capacity", "Burst/eclipse energy storage.", min=0, min_exclusive=True, max=100000),
    _f("battery_max_dod_fraction", "fraction", "Maximum allowed depth of discharge",
       "Usable fraction of battery capacity.", min=0, min_exclusive=True, max=1),
    _f("battery_max_discharge_power_w", "W", "Maximum continuous battery discharge power",
       "Peak-load capability when generation is unavailable (eclipse).", min=0, min_exclusive=True, max=100000),
    _f("battery_cycle_life_cycles", "cycles", "Battery cycle life at the design depth of discharge",
       "Compared with the orbit cycles accumulated over the mission.", min=0, min_exclusive=True, max=1e6),
    _f("orbit_beta_angle_deg", "deg", "Sun beta angle used for the eclipse calculation",
       "Eclipse duration; worst case beta = 0 is used when absent.", min=0, max=90),
    _f("thermal_rejection_capacity_w", "W", "Steady-state heat the thermal design can reject at allowable temperatures",
       "Compared with orbit-average dissipation.", min=0, min_exclusive=True, max=100000),
    _f("adcs_pointing_capability_deg", "deg", "Achievable pointing accuracy (3-sigma) of the ADCS",
       "Compared with the pointing requirement and antenna beamwidths.", min=0, min_exclusive=True, max=180),
    _f("adcs_max_roll_angle_deg", "deg", "Largest roll slew the ADCS supports for imaging",
       "A body-fixed side-looking antenna needs roll >= look angle.", min=0, max=180),
    _f("downlink_frequency_ghz", "GHz", "Payload downlink carrier frequency",
       "Band consistency and coexistence with the SAR band.", min=0.1, max=100),
    _f("downlink_data_rate_mbps", "Mbps", "Net downlink data rate after coding/overhead",
       "Daily downlink capacity.", min=0, min_exclusive=True, max=1e5),
    _f("ground_contact_minutes_per_day", "min/day", "Total usable ground-station contact time per day",
       "Daily downlink capacity.", min=0, max=1440),
    _f("ground_passes_per_day", "passes/day", "Number of usable ground passes per day",
       "Checks the claimed contact time against geometric pass length.", min=0, min_exclusive=True, max=100),
    _f("ground_station_min_elevation_deg", "deg", "Minimum usable ground-station elevation angle",
       "Maximum geometric pass duration.", min=0, max=90, max_exclusive=True),
    _f("comm_antenna_gain_dbi", "dBi", "Downlink antenna peak gain",
       "Antenna beamwidth, hence tolerable pointing error.", min=-10, max=60),
    _f("onboard_storage_gb", "GB", "Usable onboard data storage (decimal GB)", "Holds collects until downlink.", min=0, min_exclusive=True, max=1e6),
    _f("propulsion_isp_s", "s", "Propulsion specific impulse", "Delta-v capability.", min=0, min_exclusive=True, max=10000),
    _f("required_delta_v_ms", "m/s", "Mission delta-v requirement (excl. disposal if the rule base supplies it)",
       "Compared with propulsion capability; OrbitForge cannot derive drag make-up without a density model.", min=0, max=100000),
    ParamSpec("frequency_authorization_status", "enum", None, "Status of spectrum authorisation / coordination",
              "Radio licences are a launch prerequisite.", choices=("not_started", "in_progress", "granted")),
]

INPUT_SCHEMA: Dict[str, ParamSpec] = {s.name: s for s in _SPECS}
NEW_INPUT_NAMES = sorted(n for n, s in INPUT_SCHEMA.items() if not s.legacy)

_FORM_FACTOR_RE = re.compile(r"^(\d+(?:\.\d+)?)U$")


def form_factor_units(value: Any) -> Optional[float]:
    """'6U' -> 6.0; returns None if the string is not a CubeSat form factor."""
    if not isinstance(value, str):
        return None
    m = _FORM_FACTOR_RE.match(value.strip())
    return float(m.group(1)) if m else None


def validate_value(spec: ParamSpec, value: Any) -> Optional[str]:
    """Returns None if valid, otherwise a short reason."""
    if spec.kind in ("float", "int"):
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            return f"expected a number [{spec.unit}], got {type(value).__name__}"
        if not math.isfinite(value):
            return "value is not finite"
        if spec.kind == "int" and int(value) != value:
            return "expected an integer"
        if spec.min is not None:
            if spec.min_exclusive and value <= spec.min:
                return f"must be > {spec.min:g} {spec.unit or ''}".strip()
            if not spec.min_exclusive and value < spec.min:
                return f"must be >= {spec.min:g} {spec.unit or ''}".strip()
        if spec.max is not None:
            if spec.max_exclusive and value >= spec.max:
                return f"must be < {spec.max:g} {spec.unit or ''}".strip()
            if not spec.max_exclusive and value > spec.max:
                return (f"must be <= {spec.max:g} {spec.unit or ''} (plausibility bound; "
                        "check units)").replace("  ", " ")
        return None
    if spec.kind == "bool":
        return None if isinstance(value, bool) else f"expected true/false, got {value!r}"
    if spec.kind == "enum":
        return None if value in spec.choices else f"must be one of {list(spec.choices)}"
    if spec.kind == "str":
        return None if isinstance(value, str) and value.strip() else "expected a non-empty string"
    if spec.kind == "formfactor":
        return None if form_factor_units(value) is not None else "expected a form factor such as '6U'"
    return f"unsupported kind {spec.kind}"


def validate_inputs(values: Dict[str, Any]) -> List[InputIssue]:
    """Validate every schema-known parameter present in ``values``. Unknown names are ignored."""
    issues: List[InputIssue] = []
    for name, value in values.items():
        spec = INPUT_SCHEMA.get(name)
        if spec is None:
            continue
        reason = validate_value(spec, value)
        if reason:
            issues.append(InputIssue(name, value, reason))
    return issues
