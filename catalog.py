"""
Verification catalog: loads and validates knowledge_base/verification_rules.json.

The catalog holds ALL declarative metadata of a check (requirement text, authority/basis, severity,
reference, applicability, tunable parameters, links to production rules). Evaluators hold the
engineering logic only and are referenced by name. Keeping the two apart is what makes each result
traceable: every number in a result can be followed to a catalog parameter with a stated basis.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from expert_system.knowledge import Condition, KnowledgeBase
from expert_system.verification.models import (
    CONSISTENCY_CLASSES, CONSTRAINT_GROUPS, SAR_ASPECTS, SUBSYSTEMS, Basis, Severity)

DEFAULT_CATALOG_PATH = Path(__file__).resolve().parents[2] / "knowledge_base" / "verification_rules.json"

PARAM_BASES = {"sourced_constraint", "physics_relation", "screening_criterion", "kb_fact"}
_ID_RE = re.compile(r"^VER-([A-Z]{3})-(\d{3})$")
_VALID_OPS = {"==", "!=", ">", ">=", "<", "<=", "in", "not_in", "contains"}


@dataclass(frozen=True)
class CheckSpec:
    id: str
    evaluator: str
    title: str
    subsystem: str
    category: str
    requirement: str
    expected_condition: str
    basis: Basis
    severity: Severity
    constraint_group: str
    reference: Optional[str] = None
    applies_when: Tuple[Dict[str, Any], ...] = ()
    params: Tuple[str, ...] = ()
    related_rules: Tuple[str, ...] = ()
    related_facts: Tuple[str, ...] = ()
    consistency_class: Optional[str] = None
    couples: Tuple[str, ...] = ()
    sar_aspect: Optional[str] = None
    notes: str = ""

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "CheckSpec":
        return cls(
            id=d["id"], evaluator=d["evaluator"], title=d["title"], subsystem=d["subsystem"],
            category=d["category"], requirement=d["requirement"], expected_condition=d["expected_condition"],
            basis=Basis(d["basis"]), severity=Severity(d["severity"]), constraint_group=d["constraint_group"],
            reference=d.get("reference"), applies_when=tuple(d.get("applies_when", [])),
            params=tuple(d.get("params", [])), related_rules=tuple(d.get("related_rules", [])),
            related_facts=tuple(d.get("related_facts", [])), consistency_class=d.get("consistency_class"),
            couples=tuple(d.get("couples", [])), sar_aspect=d.get("sar_aspect"), notes=d.get("notes", ""))


@dataclass
class VerificationCatalog:
    version: str
    description: str
    param_specs: Dict[str, Dict[str, Any]]
    checks: List[CheckSpec]
    path: Optional[Path] = None
    not_modelled: List[Dict[str, str]] = field(default_factory=list)   # [{"subsystem": code, "item": text}]
    _by_id: Dict[str, CheckSpec] = field(default_factory=dict, repr=False)

    def __post_init__(self):
        self._by_id = {c.id: c for c in self.checks}

    def get(self, check_id: str) -> Optional[CheckSpec]:
        return self._by_id.get(check_id)

    def by_subsystem(self, code: str) -> List[CheckSpec]:
        return [c for c in self.checks if c.subsystem == code]

    # ------------------------------------------------------------------ runtime parameters
    def runtime_params(self, kb: Optional[KnowledgeBase]) -> Dict[str, Dict[str, Any]]:
        """Catalog parameters as {name: {value, unit, basis, justification}}; KB-backed tables are read from the facts."""
        out: Dict[str, Dict[str, Any]] = {}
        for name, spec in self.param_specs.items():
            entry = {k: v for k, v in spec.items() if k not in ("from_kb_facts",)}
            prefix = spec.get("from_kb_facts")
            if prefix is not None:
                table: Dict[str, Any] = {}
                if kb is not None:
                    for fact in kb.facts.values():
                        if fact.id.startswith(prefix):
                            table[fact.id[len(prefix):]] = fact.value
                entry["value"] = table
            out[name] = entry
        return out

    # ------------------------------------------------------------------ validation
    def validate(self, kb: Optional[KnowledgeBase] = None) -> List[str]:
        """Returns a list of problems (empty list == catalog is structurally valid and traceable)."""
        from expert_system.verification.evaluators import EVALUATORS   # local import: evaluators import this package

        problems: List[str] = []
        seen: set = set()
        for nm in self.not_modelled:
            if nm.get("subsystem") not in SUBSYSTEMS or not str(nm.get("item", "")).strip():
                problems.append(f"malformed not_modelled entry {nm}")
        for code in SUBSYSTEMS:
            if not any(nm.get("subsystem") == code for nm in self.not_modelled):
                problems.append(f"subsystem {code} has no not_modelled (scope limitation) entry")
        for pname, spec in self.param_specs.items():
            if spec.get("basis") not in PARAM_BASES:
                problems.append(f"parameter {pname}: basis must be one of {sorted(PARAM_BASES)}")
            if not spec.get("justification"):
                problems.append(f"parameter {pname}: missing justification")
            if "value" not in spec and "from_kb_facts" not in spec:
                problems.append(f"parameter {pname}: needs 'value' or 'from_kb_facts'")
        for c in self.checks:
            if c.id in seen:
                problems.append(f"duplicate check id {c.id}")
            seen.add(c.id)
            m = _ID_RE.match(c.id)
            if not m:
                problems.append(f"{c.id}: id must look like VER-XXX-001")
            elif m.group(1) != c.subsystem:
                problems.append(f"{c.id}: id subsystem part does not match subsystem {c.subsystem}")
            if c.subsystem not in SUBSYSTEMS:
                problems.append(f"{c.id}: unknown subsystem {c.subsystem}")
            if c.evaluator not in EVALUATORS:
                problems.append(f"{c.id}: unknown evaluator '{c.evaluator}'")
            if c.constraint_group not in CONSTRAINT_GROUPS:
                problems.append(f"{c.id}: unknown constraint_group '{c.constraint_group}'")
            if c.consistency_class is not None and c.consistency_class not in CONSISTENCY_CLASSES:
                problems.append(f"{c.id}: unknown consistency_class '{c.consistency_class}'")
            if c.sar_aspect is not None and c.sar_aspect not in SAR_ASPECTS:
                problems.append(f"{c.id}: unknown sar_aspect '{c.sar_aspect}'")
            for s in c.couples:
                if s not in SUBSYSTEMS:
                    problems.append(f"{c.id}: couples unknown subsystem {s}")
            if c.consistency_class is not None and len(set(c.couples)) < 2:
                problems.append(f"{c.id}: a system-level (consistency_class) check must couple at least two subsystems")
            for pname in c.params:
                if pname not in self.param_specs:
                    problems.append(f"{c.id}: uses undefined parameter '{pname}'")
            for cond in c.applies_when:
                if cond.get("op") not in _VALID_OPS or "fact" not in cond or "value" not in cond:
                    problems.append(f"{c.id}: malformed applicability condition {cond}")
            if c.basis == Basis.SOURCED_CONSTRAINT and not c.reference:
                problems.append(f"{c.id}: a sourced_constraint check must carry a reference")
            if c.basis == Basis.RULE_DERIVED and not c.related_rules:
                problems.append(f"{c.id}: a rule_derived check must name its related production rules")
            for p in c.params:
                spec = self.param_specs.get(p, {})
                if spec.get("basis") == "screening_criterion" and c.basis == Basis.SOURCED_CONSTRAINT and \
                        not any(self.param_specs.get(q, {}).get("basis") == "sourced_constraint" for q in c.params):
                    problems.append(f"{c.id}: sourced check relies only on screening parameters")
            if not c.requirement.strip() or not c.expected_condition.strip():
                problems.append(f"{c.id}: empty requirement / expected condition")
            if kb is not None:
                for rid in c.related_rules:
                    if rid not in kb.rules:
                        problems.append(f"{c.id}: related rule {rid} does not exist in rules.json")
        return problems

    def to_dict(self) -> Dict[str, Any]:
        return {"catalog_version": self.version, "checks": len(self.checks), "parameters": len(self.param_specs)}


def load_catalog(path: Optional[str] = None) -> VerificationCatalog:
    p = Path(path) if path else DEFAULT_CATALOG_PATH
    with open(p, "r", encoding="utf-8") as fh:
        data = json.load(fh)
    return VerificationCatalog(
        version=data["catalog_version"], description=data.get("description", ""),
        param_specs=data["parameters"], checks=[CheckSpec.from_dict(c) for c in data["checks"]], path=p,
        not_modelled=list(data.get("not_modelled", [])))


def applicability(check: CheckSpec, get_value) -> Tuple[str, List[str], str]:
    """
    Evaluate a check's 'applies_when' conditions against a value getter (name -> value or None).

    Returns (verdict, missing_facts, reason) with verdict in {"applicable", "not_applicable", "unknown"}.
    A condition on an absent fact makes the verdict "unknown" (the check cannot be classified, so it is
    NOT EVALUATED, never silently NOT APPLICABLE) unless the condition says missing_ok.
    """
    missing: List[str] = []
    for cond in check.applies_when:
        value = get_value(cond["fact"])
        if value is None:
            if cond.get("missing_ok"):
                continue
            missing.append(cond["fact"])
            continue
        if not Condition(cond["fact"], cond["op"], cond["value"]).evaluate(value):
            return "not_applicable", [], f"{cond['fact']} = {value!r} does not satisfy '{cond['op']} {cond['value']!r}'"
    if missing:
        return "unknown", missing, "applicability depends on facts that were not declared: " + ", ".join(missing)
    return "applicable", [], ""
