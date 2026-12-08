
from dataclasses import dataclass

from app.domain.cart import Cart
from app.domain.promotion import PromotionRule
from app.engine.eligibility import (
    EligibilityContext,
    check_eligibility,
)


@dataclass(frozen=True)
class RejectedCandidate:
    rule_id: str
    reason: str


@dataclass(frozen=True)
class CandidateGenerationResult:
    eligible_rules: tuple[PromotionRule, ...]
    rejected_rules: tuple[RejectedCandidate, ...]


def generate_candidates(
    rules: list[PromotionRule],
    cart: Cart,
    context: EligibilityContext,
) -> CandidateGenerationResult:
    """
    Filter promotion rules into eligible and rejected candidates.

    Eligible rules are sorted by:
    1. Higher priority first.
    2. Rule ID alphabetically for deterministic ordering.
    """

    rule_ids = [rule.rule_id for rule in rules]

    if len(rule_ids) != len(set(rule_ids)):
        raise ValueError("Promotion rule IDs must be unique")

    eligible = []
    rejected = []

    for rule in rules:
        result = check_eligibility(rule, cart, context)

        if result.eligible:
            eligible.append(rule)
        else:
            rejected.append(
                RejectedCandidate(
                    rule_id=rule.rule_id,
                    reason=result.reason,
                )
            )

    # Deterministic ordering, regardless of input rule order.
    eligible.sort(
        key=lambda rule: (-rule.priority, rule.rule_id)
    )

    rejected.sort(
        key=lambda item: item.rule_id
    )

    return CandidateGenerationResult(
        eligible_rules=tuple(eligible),
        rejected_rules=tuple(rejected),
    )
