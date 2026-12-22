"""Shared helpers for the engineering-verification tests."""

from __future__ import annotations

import copy
from typing import Any, Dict, Optional

from expert_system.verification import load_catalog, load_default_kb, run_verification
from expert_system.verification.models import Status, VerificationReport
from expert_system.verification_scenarios import VERIFICATION_SCENARIOS

KB = load_default_kb()
CATALOG = load_catalog()

V1_NAME, V2_NAME, V3_NAME = list(VERIFICATION_SCENARIOS)
FIXED_NOW = "2026-01-01T00:00:00+00:00"


def v2(**overrides: Any) -> Dict[str, Any]:
    """A fresh copy of the complete illustrative SAR input set, with overrides applied.
    An override of None REMOVES the parameter (-> NOT DECLARED)."""
    facts = copy.deepcopy(VERIFICATION_SCENARIOS[V2_NAME]["facts"])
    for k, val in overrides.items():
        if val is None:
            facts.pop(k, None)
        else:
            facts[k] = val
    return facts


def verify(facts: Dict[str, Any], **kw) -> VerificationReport:
    return run_verification(facts, KB, now=FIXED_NOW, **kw)[1]


def verify_with_engine(facts: Dict[str, Any], **kw):
    return run_verification(facts, KB, now=FIXED_NOW, **kw)


def status(report: VerificationReport, check_id: str) -> str:
    return report.get(check_id).status.value


def metric(report: VerificationReport, check_id: str, key: str) -> float:
    return report.get(check_id).metrics[key]


def statuses(report: VerificationReport) -> Dict[str, str]:
    return {r.verification_id: r.status.value for r in report.results}


PASS, WARN, FAIL = Status.PASS.value, Status.WARNING.value, Status.FAIL.value
NE, NA = Status.NOT_EVALUATED.value, Status.NOT_APPLICABLE.value
