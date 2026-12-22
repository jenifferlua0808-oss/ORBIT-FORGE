"""
Data model of the OrbitForge engineering-verification layer.

Vocabulary (kept deliberately small so that every result is explainable):

Status      PASS | WARNING | FAIL | NOT EVALUATED | NOT APPLICABLE
Severity    consequence of violating the constraint (declared in the catalog, not computed)
Basis       WHY a constraint exists - what kind of authority stands behind it:
              sourced_constraint   published requirement with a citation
              physics_relation     identity / first-order model of physics (no policy content)
              screening_criterion  internal OrbitForge heuristic; NOT an authoritative requirement
              user_requirement     the user's own requirement, compared with a computed capability
              rule_derived         conclusion of a production rule in rules.json (carries its own reference)
              consistency_check    the same quantity is stated twice and must agree
Provenance  WHERE an input value came from:
              user_declared        supplied by the user (declared, never "verified" by OrbitForge)
              rule_derived         asserted by a production rule (an estimate or an inference)
              assumption           a stated assumption made by a check (listed on the result)
              system_default       a default applied by the inference engine (e.g. mission_status)
              calculated           computed by OrbitForge from other inputs
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Dict, List, Optional


class Status(str, Enum):
    PASS = "PASS"
    WARNING = "WARNING"
    FAIL = "FAIL"
    NOT_EVALUATED = "NOT EVALUATED"
    NOT_APPLICABLE = "NOT APPLICABLE"


class Severity(str, Enum):
    CRITICAL = "CRITICAL"
    HIGH = "HIGH"
    MEDIUM = "MEDIUM"
    LOW = "LOW"
    INFO = "INFO"

    @property
    def rank(self) -> int:
        return {"CRITICAL": 4, "HIGH": 3, "MEDIUM": 2, "LOW": 1, "INFO": 0}[self.value]


class Basis(str, Enum):
    SOURCED_CONSTRAINT = "sourced_constraint"
    PHYSICS_RELATION = "physics_relation"
    SCREENING_CRITERION = "screening_criterion"
    USER_REQUIREMENT = "user_requirement"
    RULE_DERIVED = "rule_derived"
    CONSISTENCY_CHECK = "consistency_check"


class Provenance(str, Enum):
    USER_DECLARED = "user_declared"
    RULE_DERIVED = "rule_derived"
    ASSUMPTION = "assumption"
    SYSTEM_DEFAULT = "system_default"
    CALCULATED = "calculated"


# Provenances that are NOT a value the user declared.
NON_USER_PROVENANCE = {Provenance.RULE_DERIVED, Provenance.ASSUMPTION, Provenance.SYSTEM_DEFAULT}

SUBSYSTEMS: Dict[str, str] = {
    "MSN": "Mission architecture",
    "CFG": "Spacecraft configuration",
    "SAR": "SAR payload",
    "EPS": "Electrical power",
    "THM": "Thermal control",
    "COM": "Communications & RF",
    "ANT": "Antenna",
    "ADC": "Attitude determination & control",
    "PRP": "Propulsion",
    "ORB": "Orbital mechanics",
    "LDP": "Launch & deployment",
    "MAS": "Mass budget",
    "DAT": "Data handling",
    "LIF": "Mission lifetime",
    "EOL": "End of life & disposal",
    "REG": "Regulatory & spectrum",
}

# The first eight are the groups required by the engineering-constraints report section; the rest
# hold checks that do not belong to any of those eight (pointing, regulatory/disposal, input integrity).
CONSTRAINT_GROUPS = ["Mass", "Power", "Thermal", "Communications", "Data handling",
                     "Propulsion", "Orbit", "Deployment",
                     "Attitude & pointing", "Regulatory & end of life", "Configuration"]

CONSISTENCY_CLASSES: Dict[str, str] = {
    "subsystem_compatibility": "Subsystem compatibility",
    "requirement_conflict": "Requirement conflicts",
    "resource_budget": "Resource budget conflicts",
    "cross_dependency": "Cross-subsystem dependencies",
}

SAR_ASPECTS: Dict[str, str] = {
    "payload_compatibility": "SAR payload compatibility",
    "payload_requirements": "Payload requirements",
    "data_downlink": "Data and downlink considerations",
    "power": "Power requirements",
    "pointing_attitude": "Pointing and attitude considerations",
    "thermal": "Thermal considerations",
}


@dataclass
class InputValue:
    """One input parameter as used by a check, with its provenance."""
    name: str
    value: Any
    unit: Optional[str] = None
    provenance: Provenance = Provenance.USER_DECLARED
    source: str = "user"          # raw working-memory source, rule id, or assumption label
    note: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return {"name": self.name, "value": self.value, "unit": self.unit,
                "provenance": self.provenance.value, "source": self.source, "note": self.note}


@dataclass
class InputIssue:
    """A supplied input that failed validation (wrong type, non-finite, out of plausible range)."""
    name: str
    value: Any
    reason: str

    def to_dict(self) -> Dict[str, Any]:
        return {"name": self.name, "value": repr(self.value), "reason": self.reason}


@dataclass
class VerificationResult:
    """A single traceable verification record."""
    verification_id: str
    title: str
    subsystem: str                       # catalog code, e.g. "EPS"
    subsystem_name: str
    category: str
    requirement: str                     # the constraint / requirement being verified
    input_parameters: List[InputValue]
    expected_condition: str
    actual_value: Optional[str]
    status: Status
    rationale: str
    severity: Severity
    corrective_action: str
    assumptions: List[str]
    reference: Optional[str]
    basis: Basis
    limitations: List[str] = field(default_factory=list)
    missing_inputs: List[str] = field(default_factory=list)
    metrics: Dict[str, float] = field(default_factory=dict)
    related_rules: List[str] = field(default_factory=list)
    related_facts: List[str] = field(default_factory=list)
    consistency_class: Optional[str] = None
    couples: List[str] = field(default_factory=list)
    constraint_group: Optional[str] = None
    sar_aspect: Optional[str] = None
    error: bool = False                  # True only if an evaluator crashed (a software defect)

    @property
    def evidence_quality(self) -> str:
        """'declared' if every input was user-declared; otherwise lists what else was relied on."""
        kinds = {i.provenance for i in self.input_parameters}
        extra = sorted(k.value for k in kinds if k in NON_USER_PROVENANCE)
        if not self.input_parameters:
            return "no inputs"
        return "user-declared inputs only" if not extra else "includes " + ", ".join(extra) + " inputs"

    @property
    def relies_on_non_user_inputs(self) -> bool:
        return any(i.provenance in NON_USER_PROVENANCE for i in self.input_parameters)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "verification_id": self.verification_id,
            "title": self.title,
            "subsystem": self.subsystem,
            "subsystem_name": self.subsystem_name,
            "category": self.category,
            "requirement": self.requirement,
            "input_parameters": [i.to_dict() for i in self.input_parameters],
            "expected_condition": self.expected_condition,
            "actual_value": self.actual_value,
            "status": self.status.value,
            "rationale": self.rationale,
            "severity": self.severity.value,
            "corrective_action": self.corrective_action,
            "assumptions": list(self.assumptions),
            "reference": self.reference,
            "basis": self.basis.value,
            "limitations": list(self.limitations),
            "missing_inputs": list(self.missing_inputs),
            "metrics": dict(self.metrics),
            "related_rules": list(self.related_rules),
            "related_facts": list(self.related_facts),
            "consistency_class": self.consistency_class,
            "couples": list(self.couples),
            "constraint_group": self.constraint_group,
            "sar_aspect": self.sar_aspect,
            "evidence_quality": self.evidence_quality,
            "relies_on_non_user_inputs": self.relies_on_non_user_inputs,
            "error": self.error,
        }


@dataclass
class MissingRequirement:
    """A parameter that blocks one or more checks, with the reason it matters."""
    parameter: str
    description: str
    unit: Optional[str]
    why_it_matters: str
    needed_by: List[str]
    subsystems: List[str]

    def to_dict(self) -> Dict[str, Any]:
        return {"parameter": self.parameter, "description": self.description, "unit": self.unit,
                "why_it_matters": self.why_it_matters, "needed_by": list(self.needed_by),
                "subsystems": list(self.subsystems)}


SCOPE_NOTICE = (
    "OrbitForge produces a PRELIMINARY, rule-based engineering consistency assessment. It does not "
    "certify, qualify or approve any spacecraft and makes no statement about flight readiness. "
    "Only the checks listed in this record were run; results depend on the inputs supplied, and "
    "user-declared inputs are taken at face value (they are declared, not verified). Screening "
    "criteria are internal heuristics, not authoritative requirements. Radiometric SAR performance "
    "(NESZ/SNR, ambiguity ratios), RF link budgets, structural/thermal finite-element analysis, "
    "orbit-lifetime propagation and spectrum-allocation compliance are NOT modelled. A passing "
    "software test suite demonstrates that the software behaves as specified, not that a spacecraft "
    "design is valid."
)


@dataclass
class VerificationReport:
    results: List[VerificationResult]
    input_issues: List[InputIssue]
    missing_requirements: List[MissingRequirement]
    inputs_snapshot: List[InputValue]
    catalog_version: str
    generated_at: str = ""
    scope_notice: str = SCOPE_NOTICE

    # ---- queries -------------------------------------------------------------------------
    def by_status(self, status: Status) -> List[VerificationResult]:
        return [r for r in self.results if r.status == status]

    def get(self, verification_id: str) -> Optional[VerificationResult]:
        return next((r for r in self.results if r.verification_id == verification_id), None)

    @property
    def counts(self) -> Dict[str, int]:
        out = {s.value: 0 for s in Status}
        for r in self.results:
            out[r.status.value] += 1
        return out

    @property
    def applicable_count(self) -> int:
        return sum(1 for r in self.results if r.status != Status.NOT_APPLICABLE)

    @property
    def evaluated_count(self) -> int:
        return sum(1 for r in self.results
                   if r.status in (Status.PASS, Status.WARNING, Status.FAIL))

    @property
    def coverage_fraction(self) -> float:
        return self.evaluated_count / self.applicable_count if self.applicable_count else 0.0

    @property
    def overall_assessment(self) -> str:
        """Deliberately never says 'passed', 'approved', 'feasible' or 'qualified'."""
        c = self.counts
        if c["FAIL"]:
            return "INCONSISTENCIES FOUND"
        if c["WARNING"]:
            return "ATTENTION REQUIRED"
        if c["NOT EVALUATED"]:
            return "NO ISSUES IN EVALUATED SCOPE - INCOMPLETE"
        if self.evaluated_count == 0:
            return "NOTHING EVALUATED"
        return "NO ISSUES IN EVALUATED SCOPE"

    def to_dict(self) -> Dict[str, Any]:
        return {
            "catalog_version": self.catalog_version,
            "generated_at": self.generated_at,
            "overall_assessment": self.overall_assessment,
            "counts": self.counts,
            "applicable_checks": self.applicable_count,
            "evaluated_checks": self.evaluated_count,
            "coverage_fraction": round(self.coverage_fraction, 4),
            "scope_notice": self.scope_notice,
            "results": [r.to_dict() for r in self.results],
            "input_issues": [i.to_dict() for i in self.input_issues],
            "missing_requirements": [m.to_dict() for m in self.missing_requirements],
            "inputs": [i.to_dict() for i in self.inputs_snapshot],
        }
