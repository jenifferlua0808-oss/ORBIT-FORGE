"""
Preset CubeSat mission scenarios for OrbitForge.
Demonstrates various payloads, orbits, and operational constraints.
"""

SCENARIOS = {
    "Earth Observation 6U (SSO High-Res RGB)": {
        "description": "Commercial 6U Sun-Synchronous optical imaging satellite operating at 500 km with sub-3m ground sampling.",
        "input_text": "We are designing a commercial 6U CubeSat for high-resolution optical Earth observation at 500 km Sun-Synchronous Orbit (SSO) with a 3-year mission lifetime.",
        "facts": {
            "mission_type": "earth_observation",
            "payload_type": "earth_obs_optical_rgb",
            "form_factor": "6U",
            "orbit_altitude_km": 500.0,
            "orbit_type": "sso",
            "orbit_inclination_deg": 97.5,
            "mission_duration_years": 3.0,
            "mission_organization_type": "commercial",
            "daily_data_volume_mb": 15000,
            "pointing_accuracy_requirement_deg": 0.08,
            "has_propulsion_system": False,
            "has_drag_sail": False
        }
    },
    "IoT Store-and-Forward 1U (Academic Low-Cost)": {
        "description": "University educational 1U CubeSat relaying sensor data via UHF/LoRa from 400 km ISS-deployment orbit.",
        "input_text": "We are a university team building a 1U IoT LoRa telecom CubeSat deployed from the ISS at 400 km altitude for 1 year.",
        "facts": {
            "mission_type": "iot_telecom",
            "payload_type": "iot_lora_transceiver",
            "form_factor": "1U",
            "orbit_altitude_km": 400.0,
            "orbit_type": "leo",
            "orbit_inclination_deg": 51.6,
            "mission_duration_years": 1.0,
            "mission_organization_type": "university",
            "average_power_consumption_w": 2.5,
            "daily_data_volume_mb": 150,
            "pointing_accuracy_requirement_deg": 15.0,
            "has_propulsion_system": False,
            "has_drag_sail": False
        }
    },
    "Synthetic Aperture Radar (SAR) 12U High-Power": {
        "description": "High-power commercial radar imaging satellite operating at 550 km demanding deployable solar arrays and X-band downlink.",
        "input_text": "We are a commercial aerospace company building a 12U CubeSat carrying synthetic aperture radar (SAR) at 550 km SSO orbit.",
        "facts": {
            "mission_type": "sar_imaging",
            "payload_type": "synthetic_aperture_radar_sar",
            "form_factor": "12U",
            "orbit_altitude_km": 550.0,
            "orbit_type": "sso",
            "orbit_inclination_deg": 97.5,
            "mission_duration_years": 2.0,
            "mission_organization_type": "commercial",
            "pointing_accuracy_requirement_deg": 0.05,
            "has_propulsion_system": True,
            "has_drag_sail": False
        }
    },
    "Deep Space Lunar Orbiter 12U": {
        "description": "Interplanetary CubeSat entering lunar orbit equipped with Iris deep space transponder and green monopropellant.",
        "input_text": "We are designing a 12U deep space Lunar orbit CubeSat with propulsion and radiation hardening.",
        "facts": {
            "mission_type": "deep_space_exploration",
            "payload_type": "gamma_ray_burst_detector",
            "form_factor": "12U",
            "orbit_altitude_km": 100.0,
            "orbit_type": "lunar_orbit",
            "mission_duration_years": 1.5,
            "mission_organization_type": "commercial",
            "has_propulsion_system": True,
            "propulsion_type": "chemical_monoprop",
            "has_drag_sail": False
        }
    },
    "Maritime AIS Tracking 3U": {
        "description": "3U constellation satellite monitoring global commercial vessel tracking signals with VHF antennas.",
        "input_text": "Commercial 3U constellation satellite for maritime AIS ship tracking at 550 km SSO orbit with 3 years operational life.",
        "facts": {
            "mission_type": "iot_telecom",
            "payload_type": "iot_ais_receiver",
            "form_factor": "3U",
            "orbit_altitude_km": 550.0,
            "orbit_type": "sso",
            "orbit_inclination_deg": 97.5,
            "mission_duration_years": 3.0,
            "mission_organization_type": "commercial",
            "pointing_accuracy_requirement_deg": 3.0,
            "has_propulsion_system": False,
            "has_drag_sail": False
        }
    }
}


# =============================================================================
# H CASES
#   H-1  HAZARD / FAILURE cases   -> HAZARD_SCENARIOS  (mission configurations that must be flagged)
#   H-2  HYPOTHESIS cases         -> HYPOTHESES        (backward-chaining goals, proven AND unproven)
#   H-3  HARD / EDGE cases        -> EDGE_CASES        (boundary values, thresholds, degenerate input)
# Each entry carries its expected outcome so the same data drives the app and the test suite.
# =============================================================================

def _base(**kw):
    facts = {"mission_organization_type": "commercial", "has_propulsion_system": False, "has_drag_sail": False}
    facts.update(kw)
    return facts


HAZARD_SCENARIOS = {
    "H1 Non-Compliant Deorbit (750 km, no disposal aid)": {
        "description": "6U optical imager at 750 km with neither propulsion nor a drag sail violates the FCC 5-year rule.",
        "input_text": "Commercial 6U optical Earth observation CubeSat at 750 km SSO with no propulsion and no drag sail.",
        "facts": _base(payload_type="earth_obs_optical_rgb", form_factor="6U", orbit_altitude_km=750.0,
                       orbit_type="sso", mission_duration_years=3.0, pointing_accuracy_requirement_deg=0.08),
        "expected": {
            "deorbit_regulation_compliant": False,
            "recommended_deorbit_device": "drag_sail_or_propulsion",
            "required_deorbit_delta_v_ms": 120.0,
            "mission_hazard_level": "regulatory_non_compliance",
        },
    },
    "H2 Critical Orbital Decay (300 km, no propulsion)": {
        "description": "1U CubeSat at 300 km re-enters within weeks to months without orbit maintenance.",
        "input_text": "University 1U IoT CubeSat at 300 km with no propulsion.",
        "facts": _base(mission_organization_type="university", payload_type="iot_lora_transceiver", form_factor="1U",
                       orbit_altitude_km=300.0, orbit_type="leo", mission_duration_years=1.0,
                       pointing_accuracy_requirement_deg=15.0),
        "expected": {
            "orbital_decay_risk": "critical_short_lifetime",
            "recommended_orbit_maintenance": "electric_or_chemical_propulsion",
            "aerodynamic_drag_torque": "dominant_disturbance",
        },
    },
    "H3 Radiation Belt Edge (850 km, COTS avionics)": {
        "description": "University satellite at 850 km: high radiation, COTS parts unsuitable, 25-year guideline violated.",
        "input_text": "University 3U radiation dosimeter CubeSat at 850 km SSO, no propulsion, no sail.",
        "facts": _base(mission_organization_type="university", payload_type="radiation_dosimeter_dos", form_factor="3U",
                       orbit_altitude_km=850.0, orbit_type="sso", mission_duration_years=3.0,
                       pointing_accuracy_requirement_deg=15.0),
        "expected": {
            "radiation_environment": "high_radiation_hazard",
            "obc_architecture": "rad_tolerant_required_cots_unsuitable",
            "nasa_25_year_guideline_violated": True,
            "deorbit_regulation_compliant": False,
            "mission_hazard_level": "severe_debris_hazard",
        },
    },
    "H4 SAR Payload in a 1U Bus": {
        "description": "A 120 W synthetic aperture radar cannot be hosted in a 1U bus.",
        "input_text": "Commercial 1U CubeSat carrying a synthetic aperture radar at 550 km SSO.",
        "facts": _base(payload_type="synthetic_aperture_radar_sar", form_factor="1U", orbit_altitude_km=550.0,
                       orbit_type="sso", mission_duration_years=2.0, pointing_accuracy_requirement_deg=0.05),
        "expected": {
            "min_form_factor": "6U",
            "configuration_feasibility": "infeasible_overconstrained",
            "mission_hazard_level": "design_infeasible",
        },
    },
    "H5 Optical Camera in a 1U Bus": {
        "description": "A 1U bus lacks the volume for an optical imager; minimum is 2U.",
        "input_text": "Commercial 1U optical Earth observation CubeSat at 500 km SSO.",
        "facts": _base(payload_type="earth_obs_optical_rgb", form_factor="1U", orbit_altitude_km=500.0,
                       orbit_type="sso", mission_duration_years=2.0, pointing_accuracy_requirement_deg=0.5),
        "expected": {
            "min_form_factor": "2U",
            "configuration_feasibility": "infeasible_form_factor_too_small",
            "recommended_redesign": "upsize_to_min_form_factor_2U",
        },
    },
    "H6 Optical Image Smear (5 deg pointing)": {
        "description": "A coarse 5 degree pointing request is incompatible with an optical imager; the engine tightens it.",
        "input_text": "Commercial 3U optical camera at 500 km SSO with 5 degree pointing.",
        "facts": _base(payload_type="earth_obs_optical_rgb", form_factor="3U", orbit_altitude_km=500.0,
                       orbit_type="sso", mission_duration_years=2.0, pointing_accuracy_requirement_deg=5.0),
        "expected": {
            "optical_adcs_conflict": "smearing_risk",
            "pointing_accuracy_requirement_deg": 0.1,
            "adcs_actuator_type": "3_axis_reaction_wheel_cluster",
        },
    },
    "H7 UHF Downlink Bottleneck (8 GB/day)": {
        "description": "User-fixed UHF downlink cannot carry 8 GB/day; the engine alerts and upgrades to X-band.",
        "input_text": "3U CubeSat at 500 km producing 8 GB per day, UHF downlink.",
        "facts": _base(payload_type="earth_obs_optical_rgb", form_factor="3U", orbit_altitude_km=500.0,
                       orbit_type="sso", mission_duration_years=2.0, daily_data_volume_mb=8000,
                       recommended_comm_downlink_band="UHF", pointing_accuracy_requirement_deg=0.5),
        "expected": {
            "downlink_bottleneck_alert": "severe_data_latency",
            "recommended_comm_downlink_band": "X_Band",
        },
    },
    "H8 Lunar Mission Without Propulsion": {
        "description": "Lunar orbit insertion is impossible without propulsion.",
        "input_text": "Commercial 12U lunar orbit CubeSat with no propulsion.",
        "facts": _base(payload_type="gamma_ray_burst_detector", form_factor="12U", orbit_altitude_km=100.0,
                       orbit_type="lunar_orbit", mission_duration_years=1.0),
        "expected": {
            "configuration_feasibility": "infeasible_no_orbit_insertion_capability",
            "deep_space_regime": True,
            "mission_hazard_level": "design_infeasible",
        },
    },
    "H9 Deep-Space Ground Link Mismatch": {
        "description": "A lunar spacecraft planned for an amateur VHF network is unreachable; DSN is forced.",
        "input_text": "Commercial 12U lunar CubeSat with propulsion using an amateur VHF ground network.",
        "facts": _base(payload_type="gamma_ray_burst_detector", form_factor="12U", orbit_altitude_km=100.0,
                       orbit_type="lunar_orbit", mission_duration_years=1.0, has_propulsion_system=True,
                       propulsion_type="chemical_monoprop", ground_network_type="amateur_vhf_network"),
        "expected": {
            "ground_link_failure_risk": "unreachable_spacecraft",
            "ground_network_type": "deep_space_network",
        },
    },
    "H10 Deep-Space Mission in a 6U Bus": {
        "description": "Deep space avionics, propulsion and shielding require 12U; a 6U request is infeasible.",
        "input_text": "Commercial 6U lunar orbit CubeSat with propulsion.",
        "facts": _base(payload_type="gamma_ray_burst_detector", form_factor="6U", orbit_altitude_km=100.0,
                       orbit_type="lunar_orbit", mission_duration_years=1.0, has_propulsion_system=True,
                       propulsion_type="chemical_monoprop"),
        "expected": {
            "min_form_factor": "12U",
            "configuration_feasibility": "infeasible_form_factor_too_small",
        },
    },
    "H11 Over-Constrained Power (60 W in 2U)": {
        "description": "60 W peak demand cannot be met by a 2U bus; needs 28 V architecture and a larger platform.",
        "input_text": "Commercial 2U CubeSat with a 60 W peak payload at 500 km.",
        "facts": _base(payload_type="iot_lora_transceiver", form_factor="2U", orbit_altitude_km=500.0, orbit_type="leo",
                       mission_duration_years=2.0, peak_power_requirement_w=60.0,
                       pointing_accuracy_requirement_deg=15.0),
        "expected": {
            "configuration_feasibility": "infeasible_overconstrained",
            "eps_regulated_bus_voltage": "28V_bus",
            "solar_panel_type": "deployable_panels",
        },
    },
}


# Backward-chaining hypotheses. `expected` is the truth value the engine must return.
HYPOTHESES = [
    {"id": "H-01", "question": "Is a 6U form factor required for a SAR payload?",
     "target_fact": "min_form_factor", "target_value": "6U",
     "context": {"payload_type": "synthetic_aperture_radar_sar"},
     "expected": True, "expected_rule": "RULE_STR_001"},
    {"id": "H-02", "question": "Will a 750 km mission without disposal aids violate the FCC deorbit rule?",
     "target_fact": "deorbit_regulation_compliant", "target_value": False,
     "context": {"orbit_altitude_km": 750, "has_propulsion_system": False, "has_drag_sail": False},
     "expected": True, "expected_rule": "RULE_ORB_001"},
    {"id": "H-03", "question": "Will a 500 km mission violate the FCC deorbit rule? (should be unproven)",
     "target_fact": "deorbit_regulation_compliant", "target_value": False,
     "context": {"orbit_altitude_km": 500, "has_propulsion_system": False, "has_drag_sail": False},
     "expected": False},
    {"id": "H-04", "question": "Is the mission FCC-compliant at 500 km by natural decay?",
     "target_fact": "deorbit_regulation_compliant", "target_value": True,
     "context": {"orbit_altitude_km": 500},
     "expected": True, "expected_rule": "RULE_ORB_011"},
    {"id": "H-05", "question": "Does a 15 GB/day payload require an X-band downlink?",
     "target_fact": "recommended_comm_downlink_band", "target_value": "X_Band",
     "context": {"daily_data_volume_mb": 15000},
     "expected": True, "expected_rule": "RULE_COM_001"},
    {"id": "H-06", "question": "Are deployable solar panels needed for a SAR payload? (multi-step: payload -> peak power -> panels)",
     "target_fact": "solar_panel_type", "target_value": "deployable_panels",
     "context": {"payload_type": "synthetic_aperture_radar_sar"},
     "expected": True, "expected_rule": "RULE_PWR_001"},
    {"id": "H-07", "question": "Are deployable panels needed when nothing is known about the payload? (missing facts)",
     "target_fact": "solar_panel_type", "target_value": "deployable_panels",
     "context": {},
     "expected": False, "expected_missing": ["peak_power_requirement_w"]},
    {"id": "H-08", "question": "Are 3-axis reaction wheels required for 0.05 deg pointing?",
     "target_fact": "adcs_actuator_type", "target_value": "3_axis_reaction_wheel_cluster",
     "context": {"pointing_accuracy_requirement_deg": 0.05},
     "expected": True, "expected_rule": "RULE_ADC_001"},
    {"id": "H-09", "question": "Are reaction wheels required for 5 deg pointing? (must be rejected - value fails the <= 0.1 test)",
     "target_fact": "adcs_actuator_type", "target_value": "3_axis_reaction_wheel_cluster",
     "context": {"pointing_accuracy_requirement_deg": 5.0},
     "expected": False},
    {"id": "H-10", "question": "Does a lunar orbit mission qualify as deep space?",
     "target_fact": "deep_space_regime", "target_value": True,
     "context": {"orbit_type": "lunar_orbit"},
     "expected": True, "expected_rule": "RULE_ORB_006"},
    {"id": "H-11", "question": "Is the mission signed off as a verified configuration? (3-hop chain)",
     "target_fact": "orbitforge_mission_signoff", "target_value": "verified_configuration",
     "context": {"orbit_altitude_km": 400, "average_power_consumption_w": 2.5, "form_factor": "1U"},
     "expected": True, "expected_rule": "RULE_SYN_006"},
    {"id": "H-12", "question": "Contradiction: user asserted compliance is False, can it be proven True?",
     "target_fact": "deorbit_regulation_compliant", "target_value": True,
     "context": {"deorbit_regulation_compliant": False, "orbit_altitude_km": 500},
     "expected": False},
    {"id": "H-13", "question": "Is an unknown / underivable fact provable? (atomic fact must come from the user)",
     "target_fact": "warp_drive_installed", "target_value": True,
     "context": {},
     "expected": False, "expected_missing": ["warp_drive_installed"]},
    {"id": "H-14", "question": "Is the downlink X-band when 8 GB/day is paired with a user-fixed UHF link?",
     "target_fact": "recommended_comm_downlink_band", "target_value": "X_Band",
     "context": {"daily_data_volume_mb": 8000, "recommended_comm_downlink_band": "UHF"},
     "expected": False},
]


# Hard / edge cases: boundary values and degenerate inputs. Each: name, facts, expected facts, absent facts.
EDGE_CASES = [
    {"name": "600 km is natural-decay compliant", "facts": {"orbit_altitude_km": 600, "has_propulsion_system": False, "has_drag_sail": False},
     "expected": {"deorbit_regulation_compliant": True}, "absent": ["recommended_deorbit_device"]},
    {"name": "601 km violates without aids", "facts": {"orbit_altitude_km": 601, "has_propulsion_system": False, "has_drag_sail": False},
     "expected": {"deorbit_regulation_compliant": False}, "absent": ["deorbit_compliance_method"]},
    {"name": "601 km with a drag sail is compliant", "facts": {"orbit_altitude_km": 601, "has_propulsion_system": False, "has_drag_sail": True},
     "expected": {"deorbit_regulation_compliant": True, "deorbit_compliance_method": "drag_sail"}, "absent": []},
    {"name": "601 km with propulsion is compliant", "facts": {"orbit_altitude_km": 601, "has_propulsion_system": True, "has_drag_sail": False},
     "expected": {"deorbit_regulation_compliant": True, "deorbit_compliance_method": "propulsive_deorbit_burn"}, "absent": []},
    {"name": "350 km is not critical decay", "facts": {"orbit_altitude_km": 350, "has_propulsion_system": False},
     "expected": {}, "absent": ["orbital_decay_risk"]},
    {"name": "349 km is critical decay", "facts": {"orbit_altitude_km": 349, "has_propulsion_system": False},
     "expected": {"orbital_decay_risk": "critical_short_lifetime"}, "absent": []},
    {"name": "799 km is benign radiation (LEO)", "facts": {"orbit_altitude_km": 799, "orbit_type": "leo"},
     "expected": {"radiation_environment": "low_leo_benign"}, "absent": []},
    {"name": "800 km is the radiation hazard threshold", "facts": {"orbit_altitude_km": 800, "orbit_type": "leo"},
     "expected": {"radiation_environment": "high_radiation_hazard"}, "absent": []},
    {"name": "Drag-sail sizing applies at exactly 650 km", "facts": {"orbit_altitude_km": 650, "has_propulsion_system": False, "has_drag_sail": False},
     "expected": {"drag_sail_area_sqm": 1.5}, "absent": ["required_deorbit_delta_v_ms"]},
    {"name": "Delta-v rule applies from 651 km", "facts": {"orbit_altitude_km": 651, "has_propulsion_system": False, "has_drag_sail": False},
     "expected": {"required_deorbit_delta_v_ms": 120.0}, "absent": ["drag_sail_area_sqm"]},
    {"name": "Peak power 14.99 W -> 3.3V/5V bus", "facts": {"peak_power_requirement_w": 14.99},
     "expected": {"eps_regulated_bus_voltage": "3.3V_and_5V_standard"}, "absent": []},
    {"name": "Peak power 15 W -> dual 5V/12V bus", "facts": {"peak_power_requirement_w": 15},
     "expected": {"eps_regulated_bus_voltage": "5V_and_12V_dual_bus"}, "absent": []},
    {"name": "Peak power 59.99 W -> dual bus", "facts": {"peak_power_requirement_w": 59.99},
     "expected": {"eps_regulated_bus_voltage": "5V_and_12V_dual_bus"}, "absent": []},
    {"name": "Peak power 60 W -> 28V bus", "facts": {"peak_power_requirement_w": 60},
     "expected": {"eps_regulated_bus_voltage": "28V_bus"}, "absent": []},
    {"name": "Peak power 25 W -> deployable panels", "facts": {"peak_power_requirement_w": 25},
     "expected": {"solar_panel_type": "deployable_panels"}, "absent": []},
    {"name": "Data 499 MB/day -> UHF", "facts": {"daily_data_volume_mb": 499},
     "expected": {"recommended_comm_downlink_band": "UHF"}, "absent": []},
    {"name": "Data 500 MB/day -> S-band", "facts": {"daily_data_volume_mb": 500},
     "expected": {"recommended_comm_downlink_band": "S_Band"}, "absent": []},
    {"name": "Data 9999 MB/day -> S-band", "facts": {"daily_data_volume_mb": 9999},
     "expected": {"recommended_comm_downlink_band": "S_Band"}, "absent": []},
    {"name": "Data 10000 MB/day -> X-band", "facts": {"daily_data_volume_mb": 10000},
     "expected": {"recommended_comm_downlink_band": "X_Band"}, "absent": []},
    {"name": "Data 99999 MB/day -> X-band", "facts": {"daily_data_volume_mb": 99999},
     "expected": {"recommended_comm_downlink_band": "X_Band"}, "absent": []},
    {"name": "Data 100000 MB/day -> optical laser (not downgraded to X-band)", "facts": {"daily_data_volume_mb": 100000},
     "expected": {"recommended_comm_downlink_band": "Optical_Laser", "adcs_pointing_req_for_comm": 0.01}, "absent": []},
    {"name": "Pointing exactly 0.1 deg -> star tracker + wheels", "facts": {"pointing_accuracy_requirement_deg": 0.1},
     "expected": {"adcs_actuator_type": "3_axis_reaction_wheel_cluster", "adcs_sensor_suite": "miniature_star_tracker_and_gyros"}, "absent": []},
    {"name": "Pointing 0.1001 deg -> fine-pointing rule", "facts": {"pointing_accuracy_requirement_deg": 0.1001},
     "expected": {"adcs_sensor_suite": "fine_sun_sensors_magnetometer_and_gyros"}, "absent": []},
    {"name": "Pointing exactly 1.0 deg -> fine-pointing rule", "facts": {"pointing_accuracy_requirement_deg": 1.0},
     "expected": {"adcs_actuator_type": "3_axis_reaction_wheel_cluster"}, "absent": []},
    {"name": "Pointing 1.01 deg -> magnetorquers", "facts": {"pointing_accuracy_requirement_deg": 1.01},
     "expected": {"adcs_actuator_type": "3_axis_magnetorquers"}, "absent": []},
    {"name": "Pointing exactly 5.0 deg -> magnetorquers + sun/mag", "facts": {"pointing_accuracy_requirement_deg": 5.0},
     "expected": {"adcs_sensor_suite": "sun_sensors_and_triaxial_magnetometer"}, "absent": []},
    {"name": "Pointing 5.01 deg -> coarse magnetorquers", "facts": {"pointing_accuracy_requirement_deg": 5.01},
     "expected": {"adcs_sensor_suite": "coarse_sun_sensors_and_magnetometer"}, "absent": []},
    {"name": "Pointing exactly 10 deg -> coarse magnetorquers", "facts": {"pointing_accuracy_requirement_deg": 10.0},
     "expected": {"adcs_sensor_suite": "coarse_sun_sensors_and_magnetometer"}, "absent": []},
    {"name": "Pointing 10.01 deg -> passive magnetic", "facts": {"pointing_accuracy_requirement_deg": 10.01},
     "expected": {"adcs_actuator_type": "passive_permanent_magnet_and_hysteresis_rods"}, "absent": []},
    {"name": "Mission duration 2.99 y -> no 3-year battery chemistry", "facts": {"mission_duration_years": 2.99},
     "expected": {"solar_bol_to_eol_derating": 0.85}, "absent": ["battery_chemistry"]},
    {"name": "Mission duration 3 y -> high-cycle battery", "facts": {"mission_duration_years": 3},
     "expected": {"battery_chemistry": "lithium_ion_18650_high_cycle"}, "absent": []},
    {"name": "Empty working memory only fires default-driven rules", "facts": {},
     "expected": {"mission_status": "in_design", "detumble_mode_algorithm": "b_dot_magnetic_damping"},
     "absent": ["deorbit_regulation_compliant", "min_form_factor", "recommended_comm_downlink_band"]},
    {"name": "Non-numeric altitude is ignored, not a crash", "facts": {"orbit_altitude_km": "high"},
     "expected": {}, "absent": ["deorbit_regulation_compliant", "radiation_environment", "orbit_eclipse_fraction"]},
    {"name": "Altitude None is treated as unknown", "facts": {"orbit_altitude_km": None},
     "expected": {}, "absent": ["deorbit_regulation_compliant"]},
    {"name": "Decommissioned mission suppresses lifecycle defaults", "facts": {"mission_status": "decommissioned"},
     "expected": {}, "absent": ["detumble_mode_algorithm", "battery_passivation_required"]},
    {"name": "Contradictory flags: propulsion AND sail at 750 km", "facts": {"orbit_altitude_km": 750, "has_propulsion_system": True, "has_drag_sail": True},
     "expected": {"deorbit_regulation_compliant": True}, "absent": ["recommended_deorbit_device"]},
    {"name": "Eclipse fraction computed from altitude (500 km ~ 0.378)", "facts": {"orbit_altitude_km": 500, "orbit_type": "leo"},
     "expected": {"orbit_eclipse_fraction": 0.378}, "absent": []},
    {"name": "Dawn-dusk SSO overrides computed eclipse fraction", "facts": {"orbit_altitude_km": 600, "orbit_type": "sso", "orbit_ltan": "dawn_dusk_06:00"},
     "expected": {"orbit_eclipse_fraction": 0.05}, "absent": []},
    {"name": "Battery sizing is a number once power and orbit are known",
     "facts": {"orbit_altitude_km": 500, "orbit_type": "leo", "average_power_consumption_w": 10},
     "expected": {}, "absent": []},
    {"name": "Deep space SAR keeps the 12U minimum (not 6U)", "facts": {"payload_type": "synthetic_aperture_radar_sar", "orbit_type": "lunar_orbit"},
     "expected": {"min_form_factor": "12U"}, "absent": []},
    {"name": "ISS deployment triggers safety review", "facts": {"orbit_altitude_km": 400, "orbit_inclination_deg": 51.6},
     "expected": {"iss_safety_review": "required_nasa_jsc_phased_review"}, "absent": []},
]
