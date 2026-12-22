"""
Evaluation context: gives each check validated, provenance-tagged access to working memory.

An evaluator never reads working memory directly. It asks the context for inputs, so that
  * every value used is recorded with where it came from (user / rule / assumption / default),
  * missing and invalid inputs are collected and reported instead of silently defaulted,
  * catalog parameters (screening thresholds, tables) are recorded as stated assumptions.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

from expert_system.engine import WorkingMemory
from expert_system.verification.models import InputValue, Provenance, Status
from expert_system.verification.schema import INPUT_SCHEMA


class MissingInputs(Exception):
    """One or more inputs needed by a check are not available."""

    def __init__(self, names: List[str]):
        super().__init__(", ".join(names))
        self.names = list(names)


class InvalidInputs(Exception):
    """One or more inputs needed by a check failed validation."""

    def __init__(self, names: List[str], reasons: Dict[str, str]):
        super().__init__("; ".join(f"{n}: {reasons.get(n, 'invalid')}" for n in names))
        self.names = list(names)
        self.reasons = dict(reasons)


@dataclass
class Outcome:
    """What an evaluator returns. The engine merges it with catalog metadata into a result."""
    status: Status
    summary: str
    actual: Optional[str] = None
    expected: Optional[str] = None
    metrics: Dict[str, float] = field(default_factory=dict)
    corrective_action: Optional[str] = None
    assumptions: List[str] = field(default_factory=list)
    limitations: List[str] = field(default_factory=list)
    missing: List[str] = field(default_factory=list)


def provenance_of(source: str) -> Provenance:
    if source == "default":
        return Provenance.SYSTEM_DEFAULT
    if source.startswith("rule:"):
        return Provenance.RULE_DERIVED
    return Provenance.USER_DECLARED


class EvalContext:
    def __init__(self, wm: WorkingMemory, params: Dict[str, Any], invalid: Dict[str, str]):
        self.wm = wm
        self._params = params
        self._invalid = invalid                      # name -> reason (from schema validation)
        self.used: Dict[str, InputValue] = {}
        self.assumptions: List[str] = []
        self.param_notes: List[str] = []

    # ---------------------------------------------------------------------------- inputs
    def has(self, name: str) -> bool:
        return self.wm.has(name) and name not in self._invalid and self.wm.get_value(name) is not None

    def _record(self, name: str) -> Any:
        fact = self.wm.get_fact(name)
        spec = INPUT_SCHEMA.get(name)
        unit = (spec.unit if spec else None) or fact.unit
        if name not in self.used:
            self.used[name] = InputValue(name, fact.value, unit, provenance_of(fact.source), fact.source)
        return fact.value

    def get(self, name: str, default: Any = None) -> Any:
        """Optional input. Raises InvalidInputs if present but invalid; returns default if absent."""
        if name in self._invalid and self.wm.has(name):
            raise InvalidInputs([name], self._invalid)
        if not self.has(name):
            return default
        return self._record(name)

    def need(self, *names: str) -> List[Any]:
        """Required inputs; collects ALL missing/invalid names before raising."""
        missing = [n for n in names if not self.wm.has(n) or self.wm.get_value(n) is None]
        invalid = [n for n in names if n in self._invalid and self.wm.has(n)]
        if invalid:
            raise InvalidInputs(invalid, self._invalid)
        if missing:
            raise MissingInputs(missing)
        return [self._record(n) for n in names]

    def provenance(self, name: str) -> Optional[Provenance]:
        return self.used[name].provenance if name in self.used else None

    # ------------------------------------------------------------ catalog parameters / assumptions
    def param(self, name: str) -> Any:
        """A catalog parameter (screening threshold, lookup table). Recorded on the result."""
        entry = self._params[name]
        value = entry["value"]
        shown = f"<table of {len(value)} entries>" if isinstance(value, dict) else str(value)
        note = f"{name} = {shown}{' ' + entry['unit'] if entry.get('unit') else ''} " \
               f"[{entry['basis']}] {entry['justification']}"
        if note not in self.param_notes:
            self.param_notes.append(note)
        return entry["value"]

    def assume(self, text: str, name: Optional[str] = None, value: Any = None, unit: Optional[str] = None) -> None:
        """Record an explicit assumption; optionally as an input with ASSUMPTION provenance."""
        if text not in self.assumptions:
            self.assumptions.append(text)
        if name is not None:
            self.used[name] = InputValue(name, value, unit, Provenance.ASSUMPTION, "assumption", text)

    def calculated(self, name: str, value: Any, unit: Optional[str], note: str = "") -> None:
        self.used[name] = InputValue(name, value, unit, Provenance.CALCULATED, "calculation", note)
