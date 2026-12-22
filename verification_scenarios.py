"""
Demonstration input sets for the engineering-verification layer.

IMPORTANT: every value below is an ILLUSTRATIVE, user-declared input chosen to exercise the verification
framework. None of them describes a real spacecraft, a real SAR instrument or a verified design, and a
good result here says nothing about the feasibility of any real mission.

Each scenario carries the status it is expected to produce for selected checks, so the same data drives
the app's demo loader and the regression tests (tests/test_verification_scenarios.py).
"""

from typing import Any, Dict

from expert_system.scenarios import SCENARIOS

_SAR_PRESET = "Synthetic Aperture Radar (SAR) 12U High-Power"

# ---------------------------------------------------------------------------------------------
# V2: complete and internally consistent illustrative SAR input set (12U, 550 km SSO)
# ---------------------------------------------------------------------------------------------
_V2_FACTS: Dict[str, Any] = {
    # mission / orbit
    "mission_type": "sar_imaging",
    "payload_type": "synthetic_aperture_radar_sar",
    "mission_organization_type": "commercial",
    "form_factor": "12U",
    "orbit_altitude_km": 550.0,
    "orbit_type": "sso",
    "orbit_inclination_deg": 97.6,
    "mission_duration_years": 2.0,
    # SAR waveform and antenna
    "sar_center_frequency_ghz": 9.6,
    "sar_bandwidth_mhz": 100.0,
    "sar_pulse_width_us": 10.0,
    "sar_prf_hz": 5500.0,
    "sar_peak_pulse_rf_power_w": 200.0,
    "sar_antenna_length_m": 3.0,
    "sar_antenna_width_m": 0.5,
    "sar_antenna_deployable": True,
    "sar_antenna_steering": "body_fixed",
    "sar_imaging_mode": "stripmap",
    "sar_antenna_stowed_length_mm": 360.0,
    "sar_antenna_stowed_width_mm": 200.0,
    "sar_antenna_stowed_thickness_mm": 50.0,
    # SAR geometry and requirements
    "sar_look_angle_deg": 25.0,
    "sar_swath_width_km": 20.0,
    "sar_azimuth_resolution_requirement_m": 3.0,
    "sar_ground_range_resolution_requirement_m": 4.0,
    # SAR data chain
    "sar_range_sampling_rate_mhz": 120.0,
    "sar_bits_per_sample": 4,
    "payload_interface_max_rate_mbps": 500.0,
    # SAR power, timeline, thermal
    "sar_imaging_dc_power_w": 120.0,
    "sar_standby_power_w": 8.0,
    "sar_imaging_time_per_orbit_min": 1.5,
    "sar_longest_collect_s": 45.0,
    "sar_thermal_mass_j_per_k": 3000.0,
    "sar_allowable_temp_rise_k": 10.0,
    # spacecraft bus
    "estimated_dry_mass_kg": 15.0,
    "payload_mass_kg": 5.0,
    "propellant_mass_kg": 0.8,
    "has_propulsion_system": True,
    "has_drag_sail": False,
    "propulsion_isp_s": 220.0,
    "required_delta_v_ms": 60.0,
    "bus_average_power_w": 25.0,
    "eps_orbit_average_generation_bol_w": 55.0,
    "solar_degradation_percent_per_year": 2.5,
    "eps_battery_roundtrip_efficiency": 0.90,
    "battery_capacity_wh": 100.0,
    "battery_max_dod_fraction": 0.30,
    "battery_max_discharge_power_w": 200.0,
    "battery_cycle_life_cycles": 20000,
    "thermal_rejection_capacity_w": 45.0,
    # ADCS, communications, data, ground
    "adcs_pointing_capability_deg": 0.05,
    "adcs_max_roll_angle_deg": 30.0,
    "pointing_accuracy_requirement_deg": 0.1,
    "downlink_frequency_ghz": 8.2,
    "downlink_data_rate_mbps": 300.0,
    "ground_contact_minutes_per_day": 40.0,
    "ground_passes_per_day": 8,
    "ground_station_min_elevation_deg": 10.0,
    "comm_antenna_gain_dbi": 8.0,
    "onboard_storage_gb": 64.0,
    "frequency_authorization_status": "in_progress",
}

# ---------------------------------------------------------------------------------------------
# V3: deliberately inconsistent variant of V2 (every change below breaks one relation)
# ---------------------------------------------------------------------------------------------
_V3_FACTS: Dict[str, Any] = dict(_V2_FACTS)
_V3_FACTS.update({
    "sar_bandwidth_mhz": 30.0,                    # ground-range resolution cannot meet 4 m
    "sar_ground_range_resolution_requirement_m": 1.0,
    "sar_azimuth_resolution_requirement_m": 1.0,  # L/2 = 1.5 m cannot meet 1 m
    "sar_prf_hz": 2000.0,                         # below the azimuth Doppler floor
    "sar_peak_pulse_rf_power_w": 6000.0,          # average RF 120 W >= DC power 100 W
    "sar_imaging_dc_power_w": 100.0,
    "sar_range_sampling_rate_mhz": 20.0,          # below the bandwidth (aliasing)
    "eps_orbit_average_generation_bol_w": 20.0,   # cannot cover the demand
    "downlink_data_rate_mbps": 5.0,               # cannot move the imaged volume
    "downlink_frequency_ghz": 9.6,                # inside the SAR band
    "adcs_pointing_capability_deg": 0.5,          # worse than the 0.1 deg requirement
    "adcs_max_roll_angle_deg": 10.0,              # < 25 deg look angle for a body-fixed antenna
    "sar_antenna_stowed_length_mm": 800.0,        # cannot fit the 12U envelope
    "estimated_dry_mass_kg": 28.0,
    "payload_mass_kg": 6.0,
    "dispenser_mass_limit_kg": 24.0,              # launch provider limit
    "has_propulsion_system": False,               # but 60 m/s of propulsive delta-v is required
    "propellant_mass_kg": 0.0,
})

VERIFICATION_SCENARIOS: Dict[str, Dict[str, Any]] = {
    "V1 SAR 12U - preset only (input set incomplete)": {
        "description": ("The existing SAR 12U preset with NO SAR design inputs: shows how OrbitForge reports missing "
                        "requirements as NOT EVALUATED instead of assuming values."),
        "illustrative": False,
        "facts": dict(SCENARIOS[_SAR_PRESET]["facts"]),
        "expected": {"VER-MSN-002": "NOT EVALUATED", "VER-SAR-001": "NOT EVALUATED", "VER-EPS-001": "NOT EVALUATED",
                     "VER-MSN-001": "PASS", "VER-MAS-004": "WARNING"},
    },
    "V2 SAR 12U - complete illustrative inputs": {
        "description": ("ILLUSTRATIVE complete SAR input set (not a real design). Internally consistent apart from the "
                        "realistic open items: same-band SAR/downlink operation, spectrum authorisation in progress and "
                        "legacy-KB mass limits."),
        "illustrative": True,
        "facts": dict(_V2_FACTS),
        "expected": {"VER-MSN-002": "PASS", "VER-SAR-001": "PASS", "VER-SAR-002": "PASS", "VER-SAR-003": "PASS",
                     "VER-SAR-004": "PASS", "VER-SAR-005": "PASS", "VER-SAR-006": "PASS", "VER-EPS-001": "PASS",
                     "VER-EPS-002": "PASS", "VER-EPS-003": "PASS", "VER-DAT-002": "PASS", "VER-LDP-001": "PASS",
                     "VER-COM-002": "WARNING", "VER-REG-001": "WARNING", "VER-REG-002": "NOT EVALUATED",
                     "VER-MAS-001": "PASS"},
    },
    "V3 SAR 12U - deliberately inconsistent inputs": {
        "description": ("ILLUSTRATIVE input set derived from V2 with one relation broken per subsystem, to show how "
                        "failed checks, their rationale and corrective actions are reported."),
        "illustrative": True,
        "facts": dict(_V3_FACTS),
        "expected": {"VER-CFG-002": "FAIL", "VER-SAR-002": "FAIL", "VER-SAR-003": "FAIL", "VER-SAR-004": "FAIL",
                     "VER-SAR-005": "FAIL", "VER-SAR-006": "FAIL", "VER-EPS-001": "FAIL", "VER-ADC-001": "FAIL",
                     "VER-ADC-002": "FAIL", "VER-LDP-001": "FAIL", "VER-MAS-001": "FAIL", "VER-PRP-001": "FAIL",
                     "VER-DAT-002": "FAIL", "VER-COM-002": "FAIL"},
    },
}
