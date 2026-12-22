# OrbitForge — CubeSat Mission Configuration Advisor
An Academic Rule-Based Expert System for Small Satellite Systems Engineering.

[![Python](https://img.shields.io/badge/Python-3.12-blue.svg)](https://python.org)
[![Streamlit](https://img.shields.io/badge/Streamlit-1.67.0-red.svg)](https://streamlit.io)
[![Test Suite](https://img.shields.io/badge/pytest-752%20passed-brightgreen.svg)](https://pytest.org)
[![Knowledge Base](https://img.shields.io/badge/Production%20Rules-149-success.svg)]()
[![Domain Facts](https://img.shields.io/badge/Domain%20Facts-396-success.svg)]()

---

## 1. Executive Summary & Purpose
OrbitForge is a complete, genuine rule-based Expert System developed according to rigorous academic Expert Systems methodologies. It advises aerospace mission planners, academic research groups, and commercial satellite developers on the optimal sizing, component selection, regulatory compliance, and cross-subsystem configuration of CubeSats (ranging from 1U to 16U+).

The decision-making mechanism is **purely deterministic and auditable**, driven by explicit production rules with formal forward and backward chaining inference engines, rather than a probabilistic LLM chatbot.

---

## 2. Key Architecture & System Components

### 2.1 Structured Knowledge Base
- **Explicit Production Rules (`knowledge_base/rules.json`)**: Contains **149 explicit IF-THEN production rules** across 12 functional domains:
  - `orbit`: Orbital decay, altitude lifetime, SSO LTAN selection, radiation belts, atmospheric density.
  - `structure`: Form factor volume/mass limits (1U, 2U, 3U, 6U, 12U), deployer rail specifications, center-of-gravity offsets.
  - `power`: Triple-junction solar cell generation, MPPT vs DET, Li-ion battery capacity, depth-of-discharge (DoD), bus voltages (3.3V, 5V, 12V, 28V).
  - `comm`: Frequency band selection (UHF, S-band, X-band, Ka-band, Optical Laser), RF power, link margins, atmospheric rain fade, DSN compatibility.
  - `adcs`: Pointing tolerances, sensor suites (fine sun sensors, magnetometers, star trackers), actuators (passive magnetic, magnetorquers, reaction wheel clusters), desaturation methods.
  - `payload`: Earth Observation optical cameras, SAR radars, hyperspectral spectrometers, thermal infrared (TIR), maritime AIS, IoT LoRa store-and-forward, microfluidics biology labs.
  - `thermal`: Surface emissivity/absorptivity finishes, MLI blankets, battery thermal enclosures, heat pipes, micro-cryocoolers.
  - `propulsion`: Cold gas, green chemical monopropellant, electrospray, gridded ion thrusters, deployable drag sails.
  - `launch`: GEVS vibration levels, separation kill-switches, post-deploy RF silence timers, non-toxic propellant mandates.
  - `regulations`: FCC 5-year post-mission disposal rule, ITU spectrum coordination, battery passivation.
  - `system_validation`: Cross-subsystem consistency checks (e.g. power-area mismatch, payload data rate vs UHF bottleneck, form factor too small for the payload, hazard-level roll-up).
  - `avionics`: Fault-tolerant / COTS on-board computer selection by radiation environment.

- **Domain Assertions & Facts (`knowledge_base/facts.json`)**: Contains **396 verified domain assertions and component specifications** stored separately in an inspectable JSON format.

### 2.2 Genuine Inference Engine (`expert_system/engine.py`)
- **Working Memory (`WorkingMemory`)**: Dynamic state database storing active assertions, values, physical units, and provenance (`user`, `scenario`, `deduced`, `rule:<ID>`).
- **Forward Chaining**: Classic Match-Resolve-Act cycle running to quiescence.
- **Conflict Resolution Strategy**:
  1. **Salience (Priority)**: Rules with higher salience (1-100) are activated first.
  2. **Specificity**: Rules with a greater number of antecedent condition clauses take precedence over general fallback rules.
  3. **Definition Order**: Tie-breaker based on stable rule order.
- **Backward Chaining**: Goal-directed recursive reasoning algorithm that checks whether a user hypothesis (e.g., `"Is 6U required?"` or `"Will this violate FCC deorbit rules?"`) can be proven. Rule antecedents are checked against the actual value with their real operator (`>=`, `<=`, `in`, `!=` ...), so a goal is never "proven" just because a fact exists. Generates hierarchical proof trees and identifies missing prerequisite facts.
- **Computed Actions**: a rule action may carry `{"formula": "..."}` (safe arithmetic over working-memory facts, e.g. eclipse fraction from altitude, battery Wh from average power) instead of a hard-coded value.
- **Default Estimates (`overwrite: false`)**: rules such as payload power estimates only assert a fact the user has not supplied, so user input always wins.
- **Overwrite Protection**: a lower-salience rule can no longer silently downgrade a conclusion already asserted by a higher-salience rule (e.g. Optical-Laser downlink being replaced by X-band). Blocked writes are shown in the trace as `suppressed_actions`.
- **Explanation Facility & Reasoning Tracer**: Logs every fired rule, matched condition values, conflict set evaluations, timestamps, and domain rationales for full transparency.

### 2.3 Natural Language Interface (`expert_system/nlp_interface.py`)
- Enables users to state their mission requirements in plain English.
- Extracts entities (payload instruments, orbital altitudes, inclinations, lifetimes, form factors, organization types).
- Also extracts pointing accuracy (`0.05 degree pointing`), data volume (`15 GB per day`), fractional / hyphenated durations (`2.5 years`, `3-year`), comma altitudes (`1,200 km`) and handles negations (`no drag sail`).
- Evaluates missing mission-critical parameters and generates targeted follow-up questions.
- Transmits validated facts into the working memory of the inference engine.

---

## 3. Web Application Features (`app.py`)
The Streamlit interface provides 7 dedicated views:
1. **Mission Advisor (NLP)**: Interactive conversational interface alongside real-time subsystem configuration dashboards and reasoning cards.
2. **Interactive Configuration**: Parameter configuration form allowing engineers to adjust altitudes, payloads, and pointing requirements directly.
3. **Goal Verification (Backward Chaining)**: Interactive hypothesis evaluation tool producing backward proof trees and missing fact diagnostics.
4. **Engineering Verification (SAR)**: traceable verification records, system-level consistency, SAR analysis, constraints, risks and downloadable HTML / Markdown / JSON reports (see section 8). The Mission Advisor also gains a read-only *Engineering Verification* tab.
5. **Rule Explorer**: Filterable and searchable catalog of all 149 production rules displaying condition clauses, salience, and explanations.
6. **Knowledge Base Explorer**: Searchable table of all 396 domain assertions and physical specifications.
7. **Pre-Built Scenarios** (sidebar):
   - *Earth Observation 6U (SSO High-Res RGB)*
   - *IoT Store-and-Forward 1U (Academic Low-Cost)*
   - *Synthetic Aperture Radar (SAR) 12U High-Power*
   - *Deep Space Lunar Orbiter 12U*
   - *Maritime AIS Tracking 3U*
   - **⚠️ 11 Hazard / Failure scenarios (H1-H11)** - see section 6.

---

## 4. Installation & Running

```bash
# Clone and enter the repository
git clone <repo-url>
cd orbitforge

# Install dependencies
pip install -r requirements.txt

# Verify the knowledge base (schema, unique IDs, rule reachability, README counts)
python verify_kb.py

# Run the test suite (100% passing)
PYTHONPATH=. pytest tests/ -v

# Launch the OrbitForge web application
streamlit run app.py
```

Access the web UI at `http://localhost:8501`.

---

## 5. Verification & Testing Summary
- **Knowledge Base Validation (`verify_kb.py`)**: Confirms rule/fact counts, unique IDs, valid operators and salience range, that *every rule is statically reachable* from user inputs plus other rules' outputs, and that the README badges match the real counts. Exit code 1 on any problem.
- **Unit & Integration Tests (`tests/`, 752 tests)**:
  - `test_engine.py`: Working memory CRUD, forward chaining, backward chaining, conflict resolution (salience & specificity), explanation facility.
  - `test_nlp.py`: Entity extraction, missing information analysis, dialogue turns.
  - `test_integration.py`: KB invariants, scenarios, end-to-end synthesis.
  - `test_knowledge_and_scenarios.py`: SAR and Maritime scenarios (previously untested), every scenario reaching sign-off, regulation rules, default-estimate precedence, KB validation tooling.
  - `test_hazard_cases.py`, `test_hypothesis_cases.py`, `test_edge_cases.py`: the H-cases below.
- **Frontend**: all views were smoke-run against a stubbed Streamlit; run `streamlit run app.py` for a full visual check.

---

## 6. H-Cases

All three families are data-driven: their definitions and expected outcomes live in `expert_system/scenarios.py` and drive both the app and the tests.

### H-1  Hazard / Failure cases (`HAZARD_SCENARIOS`, 11)
Missions the engine must *flag*, not silently accept. Load them from the sidebar (marked ⚠️).

| ID | Case | Expected finding |
|----|------|------------------|
| H1 | 750 km, no propulsion / sail | FCC non-compliant, deorbit device + 120 m/s delta-v |
| H2 | 300 km, no propulsion | `critical_short_lifetime`, aerodynamic drag dominant |
| H3 | 850 km university, COTS avionics | High radiation, COTS unsuitable, 25-year guideline violated, `severe_debris_hazard` |
| H4 | SAR in 1U | Min 6U, `infeasible_overconstrained` |
| H5 | Optical camera in 1U | Min 2U, `infeasible_form_factor_too_small` |
| H6 | Optical imager with 5 deg pointing | `smearing_risk`, pointing tightened to 0.1 deg, reaction wheels |
| H7 | 8 GB/day on user-fixed UHF | `severe_data_latency`, upgraded to X-band |
| H8 | Lunar mission, no propulsion | `infeasible_no_orbit_insertion_capability` |
| H9 | Lunar mission on amateur VHF network | `unreachable_spacecraft`, DSN forced |
| H10 | Lunar mission in 6U | Min 12U, form factor too small |
| H11 | 60 W peak in 2U | `infeasible_overconstrained`, 28 V bus, deployable panels |

A roll-up fact `mission_hazard_level` (`nominal`, `regulatory_non_compliance`, `design_infeasible`, `severe_debris_hazard`) summarises the result; the highest-priority hazard wins.

### H-2  Hypothesis cases (`HYPOTHESES`, 14)
Backward-chaining goals (view 3) covering: proven one-hop and multi-hop goals, goals rejected because a value fails the rule's operator (H-09), goals with missing facts (H-07), contradictions against asserted facts (H-12), underivable atomic facts (H-13) and a user-fixed-UHF case (H-14). Every proven hypothesis is also cross-checked against forward chaining.

### H-3  Hard / Edge cases (`EDGE_CASES`, 41 + sweeps)
Exact thresholds (349/350, 600/601, 650/651, 799/800 km; 14.99/15/59.99/60 W; 499/500/9999/10000/99999/100000 MB/day; 0.1 / 1.0 / 5.0 / 10 deg pointing; 2.99 / 3 years), empty / `None` / non-numeric input, contradictory flags, decommissioned missions, determinism and idempotence, `max_iterations` limits, formula safety, and NLP corner cases. Sweeps assert that *every* pointing, power, data-volume and altitude value is handled by exactly one tier.

---

## 7. Knowledge-Base Gaps Closed in This Revision
- Added the `regulations` rules the README promised (FCC/NASA disposal compliance methods, battery passivation, ITU/IARU/NTIA spectrum paths, NOAA remote-sensing licence, ODAR casualty risk, 25-year guideline) and launch rules (GEVS vibration, ISS safety review).
- `deorbit_regulation_compliant` was never set to `True` by any rule, so `RULE_SYN_006` sign-off and `RULE_SYS_004` could never fire; compliance rules now exist.
- ADCS had no rule for pointing in (0.1, 1.0] or (5, 10] degrees.
- Added derived `radiation_environment` (benign / high / deep space) and `orbit_eclipse_fraction`, which several rules consumed but nothing produced; fixed the `eclipse_fraction` / `orbit_eclipse_fraction` name mismatch in `RULE_ORB_007`.
- `RULE_PWR_003` returned the placeholder string `calculated_by_eclipse_and_dod`; it now computes battery Wh.
- Added default peak-power estimates per payload and a body-mounted-panel rule, so the 6U Earth-observation and Maritime scenarios now receive power, thermal and sign-off results.
- `RULE_STR_006` required an optional `mission_type`; it now fires from `orbit_type` alone.
- Propulsion types derived by rules now connect to the launch-safety rules.
- `RULE_PL_004` SAR data volume set to 90 GB/day so the SAR scenario stays in the documented X-band tier.
- Engine: backward chaining used to treat any existing fact as satisfying `>`, `<=`, ... conditions; `forward_chain(max_iterations=0)` raised `UnboundLocalError`; duplicate IDs were silently dropped on load; `mission_status` defaults were missing so lifecycle rules never fired for scenarios.
- NLP: `2.5 years` parsed as 5, `3-year` was ignored, `no drag sail` set the sail to `True`, `radiation hardening` created a dosimeter payload, `solar cell` created a biology payload.

---

## 8. Engineering Verification Layer & SAR Mission Analysis

A verification layer (`expert_system/verification/`, checks in `knowledge_base/verification_rules.json`) sits **on top of** the production-rule engine. It reads the working memory the engine produced and never asserts, changes or removes a fact; a regression test compares engine output with and without verification for every scenario.

**What it does**
- Evaluates **45 checks** over 16 subsystem codes (mission, SAR payload, EPS, thermal, communications, antenna, ADCS, propulsion, orbit, launch/deployment, mass, data handling, lifetime, end of life, regulatory).
- Each record carries: verification ID, subsystem, category, requirement, input parameters (value, unit, provenance), expected condition, calculated value, status (`PASS`, `WARNING`, `FAIL`, `NOT EVALUATED`, `NOT APPLICABLE`), rationale, severity, corrective action, assumptions and reference.
- Every check declares its **basis**: `sourced_constraint` (cited published requirement), `physics_relation`, `screening_criterion` (internal heuristic, *not* an authoritative requirement), `user_requirement`, `rule_derived` or `consistency_check`.
- A parameter the user did not declare is a **missing requirement** and the dependent check is `NOT EVALUATED`; nothing is assumed. User-declared values are "declared", never "verified".
- Calculations (orbit-average energy balance, eclipse fraction, SAR PRF window, raw data rate, storage and downlink capacity, mass margin, ...) are first-order models with units and input validation, cross-checked in the tests against independent re-derivations (`tests/handcalc.py`).

**Run it**
```bash
python verify_mission.py --list
python verify_mission.py --scenario V2 --format markdown
python verify_mission.py --facts my_mission.json --format html --out report.html
```
or open **Engineering Verification (SAR)** in the web app. Scenarios V1-V3 are *illustrative inputs*, not real spacecraft.

**Scope and limits (not a certification)**
OrbitForge does not certify, qualify or approve any spacecraft and makes no statement about flight readiness. Not modelled: radiometric SAR performance (NESZ/SNR, ambiguity ratios), RF link budgets, structural/thermal finite-element analysis, orbit-lifetime propagation, spectrum-allocation compliance (full list: `VerificationCatalog.not_modelled`). A passing software test suite shows the software behaves as specified, not that a spacecraft design is valid. Only three checks cite a published requirement (CubeSat Design Specification Rev. 14.1 mass limits, IADC LEO protected region); the rest are physics relations or labelled screening criteria.

**Fix made while integrating**: payload *default* estimates (daily data volume for hyperspectral, SAR, AIS and dosimeter payloads; camera mass for optical imaging) used to overwrite values the user had declared. They are now `overwrite: false` defaults, like the existing peak-power estimate. Consequence: a declared SAR data volume now drives the downlink-band recommendation instead of the 90 GB/day default.

