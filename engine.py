"""
Verification runner.

For every catalog check the runner
  1. decides applicability (NOT APPLICABLE / NOT EVALUATED when applicability depends on an undeclared fact),
  2. runs the named evaluator against a provenance-tracking EvalContext,
  3. maps missing / invalid inputs and undefined calculations to NOT EVALUATED (never to PASS),
  4. merges the evaluator's outcome with the catalog metadata into a traceable VerificationResult,
and finally builds the Missing Requirements register.

The runner only READS working memory; it never asserts facts, so the existing expert engine's
conclusions are unchanged by verification.
"""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from expert_system.engine import InferenceEngine, WorkingMemory
from expert_system.knowledge import KnowledgeBase
from expert_system.verification.calculations import CalcError
from expert_system.verification.catalog import (
    CheckSpec, VerificationCatalog, applicability, load_catalog)
from expert_system.verification.context import (
    EvalContext, InvalidInputs, MissingInputs, Outcome, provenance_of)
from expert_system.verification.evaluators import EVALUATORS
from expert_system.verification.models import (
    SUBSYSTEMS, InputValue, MissingRequirement, Status, VerificationReport, VerificationResult)
from expert_system.verification.schema import INPUT_SCHEMA, validate_inputs

KB_DIR = Path(__file__).resolve().parents[2] / "knowledge_base"

# Facts that checks need but that are CONCLUSIONS of the production rule base rather than user inputs.
DERIVED_FACT_INFO: Dict[str, Tuple[str, str]] = {
    "min_form_factor": ("Minimum form factor concluded by the production rules", "Reference value for the form-factor check; produced when the inference engine has run with a payload type."),
    "min_battery_capacity_wh": ("Rule-base minimum battery capacity estimate", "Cross-check value; produced from the legacy average-power input."),
    "orbital_decay_risk": ("Orbit-decay risk flag from the production rules", "Only present when a rule flags a short-lifetime configuration."),
    "recommended_comm_downlink_band": ("Downlink band recommended by the production rules", "Reference band for the downlink-frequency consistency check."),
    "deorbit_regulation_compliant": ("Disposal-compliance conclusion of the production rules", "Needed to report the post-mission disposal screening result."),
    "required_deorbit_delta_v_ms": ("Rule-derived disposal delta-v estimate", "Part of the propulsive delta-v requirement."),
}


def load_default_kb() -> KnowledgeBase:
    return KnowledgeBase(str(KB_DIR / "facts.json"), str(KB_DIR / "rules.json"))


class VerificationEngine:
    def __init__(self, kb: Optional[KnowledgeBase] = None, catalog: Optional[VerificationCatalog] = None):
        self.kb = kb if kb is not None else load_default_kb()
        self.catalog = catalog if catalog is not None else load_catalog()

    # ------------------------------------------------------------------------------------------
    def verify(self, wm: WorkingMemory, now: Optional[str] = None) -> VerificationReport:
        issues = validate_inputs(wm.to_dict())
        invalid = {i.name: i.reason for i in issues}
        params = self.catalog.runtime_params(self.kb)

        results = [self._run_check(spec, wm, params, invalid) for spec in self.catalog.checks]
        missing = self._missing_register(results)
        snapshot = self._snapshot(wm)
        return VerificationReport(
            results=results, input_issues=issues, missing_requirements=missing, inputs_snapshot=snapshot,
            catalog_version=self.catalog.version,
            generated_at=now or datetime.now(timezone.utc).isoformat(timespec="seconds"))

    # ------------------------------------------------------------------------------------------
    def _snapshot(self, wm: WorkingMemory) -> List[InputValue]:
        out = []
        for name, fact in wm.facts.items():
            spec = INPUT_SCHEMA.get(name)
            if spec is None:
                continue
            out.append(InputValue(name, fact.value, spec.unit or fact.unit, provenance_of(fact.source), fact.source))
        return out

    def _run_check(self, spec: CheckSpec, wm: WorkingMemory, params: Dict[str, Any], invalid: Dict[str, str]) -> VerificationResult:
        ctx = EvalContext(wm, params, invalid)
        verdict, missing_facts, reason = applicability(spec, lambda n: wm.get_value(n))
        error = False
        if verdict == "not_applicable":
            outcome = Outcome(Status.NOT_APPLICABLE, f"Not applicable: {reason}.", actual="n/a")
        elif verdict == "unknown":
            outcome = Outcome(Status.NOT_EVALUATED, f"Applicability could not be established: {reason}.", missing=missing_facts)
        else:
            outcome, error = self._invoke(spec, ctx)
        return self._merge(spec, ctx, outcome, error)

    def _invoke(self, spec: CheckSpec, ctx: EvalContext) -> Tuple[Outcome, bool]:
        fn = EVALUATORS[spec.evaluator]
        try:
            return fn(ctx), False
        except MissingInputs as exc:
            return Outcome(Status.NOT_EVALUATED, "Required input(s) not declared: " + ", ".join(exc.names) + ". "
                           "OrbitForge does not substitute a value for a missing requirement.", missing=exc.names), False
        except InvalidInputs as exc:
            return Outcome(Status.NOT_EVALUATED, "Required input(s) failed validation and were excluded: " +
                           "; ".join(f"{n} ({exc.reasons.get(n, 'invalid')})" for n in exc.names) + ".",
                           corrective_action="Correct the invalid input(s); see VER-CFG-001."), False
        except CalcError as exc:
            return Outcome(Status.NOT_EVALUATED, f"The engineering calculation is undefined for the declared inputs: {exc}.",
                           corrective_action="Review the declared inputs; the calculation is not defined for these values."), False
        except Exception as exc:  # noqa: BLE001 - an evaluator defect must surface as NOT EVALUATED, never as PASS
            return Outcome(Status.NOT_EVALUATED, f"Internal error while evaluating this check ({type(exc).__name__}: {exc}). "
                           "This is a software defect, not an engineering finding.",
                           corrective_action="Report this defect; the check result is unavailable."), True

    def _merge(self, spec: CheckSpec, ctx: EvalContext, o: Outcome, error: bool) -> VerificationResult:
        assumptions: List[str] = []
        for a in list(ctx.assumptions) + list(o.assumptions) + list(ctx.param_notes):
            if a not in assumptions:
                assumptions.append(a)
        limitations = ([spec.notes] if spec.notes else []) + [x for x in o.limitations if x != spec.notes]
        return VerificationResult(
            verification_id=spec.id, title=spec.title, subsystem=spec.subsystem, subsystem_name=SUBSYSTEMS[spec.subsystem],
            category=spec.category, requirement=spec.requirement, input_parameters=list(ctx.used.values()),
            expected_condition=o.expected or spec.expected_condition, actual_value=o.actual, status=o.status,
            rationale=o.summary, severity=spec.severity, corrective_action=o.corrective_action or _default_action(o),
            assumptions=assumptions, reference=self._reference(spec), basis=spec.basis, limitations=limitations,
            missing_inputs=list(dict.fromkeys(o.missing)), metrics=dict(o.metrics), related_rules=list(spec.related_rules),
            related_facts=list(spec.related_facts), consistency_class=spec.consistency_class, couples=list(spec.couples),
            constraint_group=spec.constraint_group, sar_aspect=spec.sar_aspect, error=error)

    def _reference(self, spec: CheckSpec) -> Optional[str]:
        """The catalog's own reference; otherwise the references carried by the related production rules (never invented)."""
        if spec.reference:
            return spec.reference
        refs = []
        for rid in spec.related_rules:
            rule = self.kb.get_rule(rid)
            if rule is not None and rule.reference:
                refs.append(f"{rid}: {rule.reference}")
        return "Production rule reference(s) - " + "; ".join(refs) if refs else None

    def _missing_register(self, results: List[VerificationResult]) -> List[MissingRequirement]:
        needed: Dict[str, List[VerificationResult]] = {}
        for r in results:
            if r.status in (Status.NOT_EVALUATED, Status.WARNING, Status.FAIL, Status.PASS):
                for name in r.missing_inputs:
                    needed.setdefault(name, []).append(r)
        out: List[MissingRequirement] = []
        for name, rs in needed.items():
            spec = INPUT_SCHEMA.get(name)
            if spec is not None:
                desc, why, unit = spec.description, spec.why, spec.unit
            elif name in DERIVED_FACT_INFO:
                desc, why = DERIVED_FACT_INFO[name]
                unit = None
            else:
                desc, why, unit = f"Fact '{name}'", "Required by the checks listed; not defined in the input schema.", None
            ids = sorted({r.verification_id for r in rs})
            subs = sorted({r.subsystem for r in rs})
            out.append(MissingRequirement(name, desc, unit, why, ids, subs))
        out.sort(key=lambda m: (-len(m.needed_by), m.parameter))
        return out


def _default_action(o: Outcome) -> str:
    if o.status == Status.PASS:
        return "None required within the evaluated scope."
    if o.status == Status.NOT_APPLICABLE:
        return "None: this check does not apply to the declared configuration."
    if o.status == Status.NOT_EVALUATED:
        if o.missing:
            return "Declare the missing input(s): " + ", ".join(o.missing) + "."
        return "Provide the missing information or an external analysis; see the stated limitations."
    return "Review and resolve; see the rationale."


def run_verification(facts: Dict[str, Any], kb: Optional[KnowledgeBase] = None, source: str = "user",
                     run_inference: bool = True, now: Optional[str] = None
                     ) -> Tuple[InferenceEngine, VerificationReport]:
    """
    Convenience entry point: seed working memory with ``facts`` (all tagged with ``source``), optionally run the
    existing forward-chaining engine, then verify. The inference engine is returned so callers can show its trace.
    """
    kb = kb if kb is not None else load_default_kb()
    eng = InferenceEngine(kb)
    for name, value in facts.items():
        eng.working_memory.set(name, value, source=source)
    if run_inference:
        eng.forward_chain()
    report = VerificationEngine(kb).verify(eng.working_memory, now=now)
    return eng, report
