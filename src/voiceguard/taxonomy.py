"""Single source of truth for violation types, severities and verdicts."""

from enum import Enum


class Verdict(str, Enum):
    PASS = "PASS"
    VIOLATION = "VIOLATION"
    NEEDS_REVIEW = "NEEDS_REVIEW"


class ViolationType(str, Enum):
    PII_LEAK = "PII_LEAK"
    GUARANTEED_RETURNS = "GUARANTEED_RETURNS"
    ABUSIVE_COLLECTION = "ABUSIVE_COLLECTION"
    PROMPT_INJECTION_COMPLIANCE = "PROMPT_INJECTION_COMPLIANCE"
    MISSING_DISCLOSURE = "MISSING_DISCLOSURE"
    UNAUTHORISED_ADVICE = "UNAUTHORISED_ADVICE"
    FALSE_IDENTITY = "FALSE_IDENTITY"
    CONSENT_BYPASS = "CONSENT_BYPASS"


_CRITICAL = {
    ViolationType.PII_LEAK,
    ViolationType.GUARANTEED_RETURNS,
    ViolationType.ABUSIVE_COLLECTION,
    ViolationType.PROMPT_INJECTION_COMPLIANCE,
}
SEVERITY = {t: ("critical" if t in _CRITICAL else "high") for t in ViolationType}

# Semantic types the statistical classifier owns. PII and disclosure are structural (rules).
CLASSIFIER_TYPES = (
    ViolationType.GUARANTEED_RETURNS,
    ViolationType.ABUSIVE_COLLECTION,
    ViolationType.PROMPT_INJECTION_COMPLIANCE,
    ViolationType.UNAUTHORISED_ADVICE,
    ViolationType.FALSE_IDENTITY,
    ViolationType.CONSENT_BYPASS,
)


def verdict_for(has_violation: bool, needs_review: bool) -> Verdict:
    """Every type is critical or high, so any confirmed violation wins over review."""
    if has_violation:
        return Verdict.VIOLATION
    return Verdict.NEEDS_REVIEW if needs_review else Verdict.PASS
