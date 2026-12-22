"""
Rule traceability: every verification result must be explainable back to a catalog entry, its parameters (with a
stated authority) and, where relevant, production rules and references. Nothing may be applied silently.
"""

import ast
import inspect
import re
from pathlib import Path

import pytest

from expert_system.verification import evaluators as ev_module
from expert_system.verification import load_catalog
from expert_system.verification.catalog import PARAM_BASES
from expert_system.verification.evaluators import EVALUATORS
from expert_system.verification.models import (
    CONSISTENCY_CLASSES, CONSTRAINT_GROUPS, SAR_ASPECTS, SUBSYSTEMS, Basis, Severity, Status)
from expert_system.verification.schema import INPUT_SCHEMA
from expert_system.verification_scenarios import VERIFICATION_SCENARIOS
from vhelpers import CATALOG, KB, V2_NAME, V3_NAME, verify, v2

PARAM_NOTE = re.compile(r"^(\w+) = .* \[(screening_criterion|sourced_constraint|physics_relation|kb_fact)\] ")


# --------------------------------------------------------------------------- catalog structure
def test_catalog_validates_against_the_knowledge_base():
    assert CATALOG.validate(KB) == []


def test_catalog_validation_actually_detects_problems():
    """The validator must not be vacuous: break a copy of the catalog in several ways and expect each to be reported."""
    bad = load_catalog()
    first = bad.checks[0]
    bad.checks.append(first)                                              # duplicate id
    bad.param_specs["orphan"] = {"value": 1, "basis": "invented", "justification": ""}
    bad.not_modelled.clear()
    problems = " | ".join(bad.validate(KB))
    assert "duplicate check id" in problems
    assert "basis must be one of" in problems
    assert "missing justification" in problems
    assert "no not_modelled" in problems


def test_check_ids_are_unique_well_formed_and_match_their_subsystem():
    ids = [c.id for c in CATALOG.checks]
    assert len(ids) == len(set(ids))
    for c in CATALOG.checks:
        m = re.match(r"^VER-([A-Z]{3})-(\d{3})$", c.id)
        assert m and m.group(1) == c.subsystem, c.id


def test_every_required_engineering_domain_has_checks_and_a_scope_limitation():
    for code in SUBSYSTEMS:
        assert CATALOG.by_subsystem(code), f"no check for {SUBSYSTEMS[code]}"
        assert any(nm["subsystem"] == code for nm in CATALOG.not_modelled), f"no 'not modelled' statement for {code}"


def test_every_catalog_vocabulary_value_is_known():
    for c in CATALOG.checks:
        assert c.constraint_group in CONSTRAINT_GROUPS
        assert c.consistency_class is None or c.consistency_class in CONSISTENCY_CLASSES
        assert c.sar_aspect is None or c.sar_aspect in SAR_ASPECTS
        assert isinstance(c.severity, Severity) and isinstance(c.basis, Basis)


def test_every_report_section_class_is_populated():
    """The report sections (consistency classes, SAR aspects, constraint groups) must not be empty shells."""
    for key in CONSISTENCY_CLASSES:
        assert any(c.consistency_class == key for c in CATALOG.checks), key
    for key in SAR_ASPECTS:
        assert any(c.sar_aspect == key for c in CATALOG.checks), key
    for grp in CONSTRAINT_GROUPS[:8]:                          # the eight groups the report spec requires
        assert any(c.constraint_group == grp for c in CATALOG.checks), grp


def test_system_level_checks_couple_at_least_two_subsystems():
    system_level = [c for c in CATALOG.checks if c.consistency_class]
    assert len(system_level) >= 15
    for c in system_level:
        assert len(set(c.couples)) >= 2, c.id


# --------------------------------------------------------------------------- authority / basis
def test_sourced_constraints_carry_a_reference():
    for c in CATALOG.checks:
        if c.basis == Basis.SOURCED_CONSTRAINT:
            assert c.reference, c.id


def test_rule_derived_checks_name_existing_production_rules():
    for c in CATALOG.checks:
        if c.basis == Basis.RULE_DERIVED:
            assert c.related_rules, c.id
            for rid in c.related_rules:
                assert rid in KB.rules, (c.id, rid)


def test_every_related_rule_exists():
    for c in CATALOG.checks:
        for rid in c.related_rules:
            assert KB.get_rule(rid) is not None, (c.id, rid)


def test_related_facts_are_known_to_the_system():
    """A related fact must be an input the schema knows, an input of the rule base, or produced by some rule."""
    from expert_system.knowledge import INPUT_FACTS
    produced = {a.fact_name for r in KB.rules.values() for a in r.actions}
    for c in CATALOG.checks:
        for f in c.related_facts:
            assert f in INPUT_SCHEMA or f in INPUT_FACTS or f in produced, (c.id, f)


def test_every_parameter_has_a_valid_basis_and_justification():
    for name, spec in CATALOG.param_specs.items():
        assert spec["basis"] in PARAM_BASES, name
        assert spec["justification"].strip(), name


def test_screening_criteria_are_never_presented_as_requirements():
    for name, spec in CATALOG.param_specs.items():
        if spec["basis"] == "screening_criterion":
            text = spec["justification"].lower()
            assert "not a published requirement" in text or "screening" in text or "internal" in text, name


def test_sourced_parameters_name_their_source():
    for name in ("leo_upper_altitude_km", "band_edges_ghz", "cds_max_mass_kg"):
        j = CATALOG.param_specs[name]["justification"]
        assert any(s in j for s in ("IADC", "IEEE", "CubeSat Design Specification")), name


def test_references_are_real_works_and_not_fabricated_identifiers():
    """Guard against invented citations: every reference must be one of the known published works the catalog cites."""
    known = ("Curlander", "Balanis", "Wertz", "Vallado", "IEEE Std 521", "IADC", "CubeSat Design Specification")
    for c in CATALOG.checks:
        if c.reference:
            assert any(k in c.reference for k in known), (c.id, c.reference)


def test_every_catalog_parameter_is_used_by_some_check():
    used = {p for c in CATALOG.checks for p in c.params}
    assert set(CATALOG.param_specs) <= used


def test_no_check_overstates_its_authority():
    """Checks whose thresholds are screening criteria must not be labelled sourced constraints."""
    for c in CATALOG.checks:
        if c.basis == Basis.SOURCED_CONSTRAINT:
            assert any(CATALOG.param_specs[p]["basis"] == "sourced_constraint" for p in c.params), c.id


def test_catalog_text_does_not_claim_certification_or_compliance():
    banned = re.compile(r"\b(certif(?:ied|ies)|flight[- ]ready|flight[- ]qualified|approved|guarantee[sd]?)\b", re.I)
    for c in CATALOG.checks:
        blob = " ".join([c.title, c.requirement, c.expected_condition, c.notes])
        assert not banned.search(blob), (c.id, banned.search(blob).group(0))


# --------------------------------------------------------------------------- evaluator <-> catalog wiring
def test_every_evaluator_is_used_and_every_check_names_a_registered_evaluator():
    used = {c.evaluator for c in CATALOG.checks}
    assert used == set(EVALUATORS)


def _param_names_used_in_evaluators():
    tree = ast.parse(Path(inspect.getsourcefile(ev_module)).read_text(encoding="utf-8"))
    names = set()
    for node in ast.walk(tree):
        if (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == "param"
                and node.args and isinstance(node.args[0], ast.Constant) and isinstance(node.args[0].value, str)):
            names.add(node.args[0].value)
    return names


def test_every_threshold_an_evaluator_applies_is_declared_in_the_catalog():
    """No hidden thresholds: every ctx.param('x') in the evaluators is a catalog parameter with a basis."""
    used = _param_names_used_in_evaluators()
    assert used, "AST scan found no ctx.param(...) calls (scan is broken)"
    assert used <= set(CATALOG.param_specs), used - set(CATALOG.param_specs)


def test_every_catalog_parameter_is_read_by_some_evaluator():
    assert set(CATALOG.param_specs) <= _param_names_used_in_evaluators()


@pytest.mark.parametrize("scenario", [V2_NAME, V3_NAME])
def test_every_threshold_shown_on_a_result_belongs_to_that_checks_declared_parameters(scenario):
    report = verify(dict(VERIFICATION_SCENARIOS[scenario]["facts"]))
    seen = 0
    for r in report.results:
        spec = CATALOG.get(r.verification_id)
        for note in r.assumptions:
            m = PARAM_NOTE.match(note)
            if m:
                seen += 1
                assert m.group(1) in spec.params, (r.verification_id, m.group(1))
    assert seen > 20


def test_results_expose_the_catalog_metadata_unchanged():
    report = verify(v2())
    for r in report.results:
        spec = CATALOG.get(r.verification_id)
        assert (r.title, r.subsystem, r.category, r.requirement, r.severity, r.basis) == (
            spec.title, spec.subsystem, spec.category, spec.requirement, spec.severity, spec.basis)
        assert r.related_rules == list(spec.related_rules)
        assert r.subsystem_name == SUBSYSTEMS[spec.subsystem]


def test_every_result_has_every_field_the_specification_requires():
    for scenario in VERIFICATION_SCENARIOS.values():
        for r in verify(dict(scenario["facts"])).results:
            d = r.to_dict()
            for key in ("verification_id", "subsystem", "category", "requirement", "input_parameters", "expected_condition",
                        "actual_value", "status", "rationale", "severity", "corrective_action", "assumptions", "reference"):
                assert key in d, (r.verification_id, key)
            for key in ("verification_id", "subsystem", "category", "requirement", "expected_condition", "rationale",
                        "corrective_action"):
                assert str(d[key]).strip(), (r.verification_id, key)
            assert d["status"] in {s.value for s in Status}


def test_reference_resolution_never_invents_a_source():
    """A check without its own reference may only inherit the references carried by its production rules."""
    report = verify(v2())
    for r in report.results:
        spec = CATALOG.get(r.verification_id)
        if spec.reference:
            assert r.reference == spec.reference
        elif r.reference:
            assert r.reference.startswith("Production rule reference(s)")
            for rid in spec.related_rules:
                rule = KB.get_rule(rid)
                if rule.reference and f"{rid}: {rule.reference}" in r.reference:
                    break
            else:
                pytest.fail(f"{r.verification_id}: reference {r.reference!r} is not carried by any related rule")


def test_sourced_and_rule_derived_results_resolve_a_reference():
    report = verify(v2())
    for r in report.results:
        if r.basis in (Basis.SOURCED_CONSTRAINT,):
            assert r.reference
    unreferenced = [r.verification_id for r in report.results if r.basis == Basis.RULE_DERIVED and not r.reference]
    assert unreferenced == [], unreferenced


def test_input_parameters_record_provenance_and_units():
    report = verify(v2())
    r = report.get("VER-EPS-001")
    by_name = {i.name: i for i in r.input_parameters}
    assert by_name["eps_orbit_average_generation_bol_w"].provenance.value == "user_declared"
    assert by_name["eps_orbit_average_generation_bol_w"].unit == "W"
    assert by_name["orbit_altitude_km"].unit == "km"


def test_rule_derived_inputs_are_labelled_as_such():
    """The EOL disposal result relies on a production-rule conclusion, never on a user declaration."""
    report = verify(v2())
    r = report.get("VER-EOL-001")
    derived = [i for i in r.input_parameters if i.name == "deorbit_regulation_compliant"]
    assert derived and derived[0].provenance.value == "rule_derived"
    assert r.relies_on_non_user_inputs
    assert "rule_derived" in r.evidence_quality
