
from dataclasses import dataclass

from app.domain.cart import Cart
from app.engine.optimizer import OptimizationResult


@dataclass(frozen=True)
class AppliedPromotionTrace:
    rule_id: str
    rule_type: str
    priority: int
    discount_minor: int
    affected_unit_ids: tuple[str, ...]


@dataclass(frozen=True)
class RejectedPromotionTrace:
    rule_id: str
    reason: str


@dataclass(frozen=True)
class PricingTrace:
    cart_id: str
    customer_id: str
    branch_id: str
    rule_version: int | None
    original_total_minor: int
    total_discount_minor: int
    final_total_minor: int
    applied_promotions: tuple[AppliedPromotionTrace, ...]
    rejected_promotions: tuple[RejectedPromotionTrace, ...]


def build_pricing_trace(
    cart: Cart,
    optimization: OptimizationResult,
    rule_version: int | None = None,
) -> PricingTrace:
    """
    Build a deterministic audit trace from an optimization result.

    This function does not calculate discounts or change the cart.
    It records the decisions already made by the optimizer.
    """

    if optimization.total_discount_minor < 0:
        raise ValueError("Total discount cannot be negative")

    if optimization.final_total_minor < 0:
        raise ValueError("Final total cannot be negative")

    if (
        optimization.total_discount_minor
        + optimization.final_total_minor
        != cart.total_price.amount
    ):
        raise ValueError(
            "Optimization totals do not match the original cart total"
        )

    if rule_version is not None and rule_version <= 0:
        raise ValueError("Rule version must be a positive integer")

    applied = []

    # Pair each selected rule with its calculated discount application.
    if len(optimization.selected_rules) != len(optimization.applications):
        raise ValueError(
            "Selected rules and discount applications do not match"
        )

    for rule, application in zip(
        optimization.selected_rules,
        optimization.applications,
    ):
        if rule.rule_id != application.rule_id:
            raise ValueError(
                "Promotion rule and application IDs do not match"
            )

        applied.append(
            AppliedPromotionTrace(
                rule_id=rule.rule_id,
                rule_type=rule.type,
                priority=rule.priority,
                discount_minor=application.discount_minor,
                affected_unit_ids=tuple(
                    sorted(application.affected_unit_ids)
                ),
            )
        )

    applied.sort(key=lambda item: item.rule_id)

    rejected = tuple(
        RejectedPromotionTrace(
            rule_id=item.rule_id,
            reason=item.reason,
        )
        for item in sorted(
            optimization.rejected_rules,
            key=lambda item: item.rule_id,
        )
    )

    return PricingTrace(
        cart_id=cart.cart_id,
        customer_id=cart.customer_id,
        branch_id=cart.branch_id,
        rule_version=rule_version,
        original_total_minor=cart.total_price.amount,
        total_discount_minor=optimization.total_discount_minor,
        final_total_minor=optimization.final_total_minor,
        applied_promotions=tuple(applied),
        rejected_promotions=rejected,
    )
