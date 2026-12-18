"""The verifier stage: plain-code rules decide whether an extracted remittance passes or goes to biller review."""

from remitwatch.verifier.core import verify
from remitwatch.verifier.models import (
    RULE_IDS,
    VERIFIER_VERSION,
    ClaimContext,
    CoverageWindow,
    Finding,
    Rule,
    RuleId,
    RuleInput,
    VerifierResult,
)

__all__ = ["RULE_IDS", "VERIFIER_VERSION", "ClaimContext", "CoverageWindow", "Finding", "Rule", "RuleId",
           "RuleInput", "VerifierResult", "verify"]
