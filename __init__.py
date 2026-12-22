"""
OrbitForge engineering-verification layer.

A traceable, explainable verification framework that sits ON TOP of the production-rule expert engine:
it reads the engine's working memory (user declarations + rule conclusions), evaluates a catalog of
engineering checks, and reports PASS / WARNING / FAIL / NOT EVALUATED / NOT APPLICABLE per check.
It never certifies a spacecraft; see models.SCOPE_NOTICE.
"""

from expert_system.verification.catalog import VerificationCatalog, load_catalog
from expert_system.verification.engine import VerificationEngine, load_default_kb, run_verification
from expert_system.verification.models import (
    SCOPE_NOTICE, Basis, MissingRequirement, Provenance, Severity, Status, VerificationReport, VerificationResult)

__all__ = [
    "VerificationEngine", "VerificationCatalog", "load_catalog", "load_default_kb", "run_verification",
    "VerificationReport", "VerificationResult", "MissingRequirement", "Status", "Severity", "Basis",
    "Provenance", "SCOPE_NOTICE",
]
