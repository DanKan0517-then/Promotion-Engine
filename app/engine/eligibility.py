
from dataclasses import dataclass
from datetime import datetime
from gc import get_count

from app.domain.cart import Cart
from app.domain.promotion import (
    BuyXGetY,
    BundlePrice,
    FixedDiscount,
    NthMonthlyVisit,
    PercentageDiscount,
    PromotionRule,
    SpendThreshold,
)


@dataclass(frozen=True)
class EligibilityContext:
    now: datetime
    completed_visits_this_month: int = 0
    redemptions_in_cooldown_window: int = 0


@dataclass(frozen=True)
class EligibilityResult:
    eligible: bool
    reason: str


def _matches_target(
    cart: Cart,
    target_type: str,
    target_ids: tuple[str, ...],
) -> bool:
    """Check whether at least one cart line matches a product or category."""

    for line in cart.lines:
        if target_type == "product" and line.product_id in target_ids:
            return True

        if target_type == "category" and line.category_id in target_ids:
            return True

    return False


def _count_matching_units(
    cart: Cart,
    product_ids: tuple[str, ...],
    category_ids: tuple[str, ...],
) -> int:
    """Count cart units matching either product IDs or category IDs."""

    return sum(
        line.quantity
        for line in cart.lines
        if (
            line.product_id in product_ids
            or line.category_id in category_ids
        )
    )


def check_eligibility(
    rule: PromotionRule,
    cart: Cart,
    context: EligibilityContext,
) -> EligibilityResult:
    """Determine whether a promotion is eligible for a cart."""

    # 1. Check promotion validity period.
    if not rule.valid_from <= context.now < rule.valid_until:
        return EligibilityResult(
            False, "PROMOTION_OUTSIDE_VALIDITY_PERIOD"
        )

    # 2. Check branch restrictions.
    if rule.branch_ids and cart.branch_id not in rule.branch_ids:
        return EligibilityResult(False, "BRANCH_NOT_ELIGIBLE")

    # 3. Check customer redemption restrictions.
    customer_limit = rule.customer_limit

    if customer_limit is not None:
        if (
            customer_limit.max_redemptions is not None
            and context.redemptions_in_cooldown_window
            >= customer_limit.max_redemptions
        ):
            return EligibilityResult(
                False, "CUSTOMER_REDEMPTION_LIMIT_REACHED"
            )

        if (
            customer_limit.cooldown_days is not None
            and context.redemptions_in_cooldown_window > 0
        ):
            return EligibilityResult(False, "CUSTOMER_COOLDOWN_ACTIVE")

    # 4. Check promotion-specific conditions.
    if isinstance(rule, PercentageDiscount):
        if not _matches_target(cart, rule.target_type, rule.target_ids):
            return EligibilityResult(False, "NO_TARGET_PRODUCT_IN_CART")

    elif isinstance(rule, FixedDiscount):
        if not _matches_target(cart, rule.target_type, rule.target_ids):
            return EligibilityResult(False, "NO_TARGET_PRODUCT_IN_CART")

    elif isinstance(rule, BuyXGetY):
        buy_count = _count_matching_units(
            cart,
            rule.buy_product_ids,
            rule.buy_category_ids,
        )

        # Combine buy and get targets to count distinct eligible units.
        eligible_product_ids = tuple(
            set(rule.buy_product_ids) | set(rule.get_product_ids)
        )
        eligible_category_ids = tuple(
            set(rule.buy_category_ids) | set(rule.get_category_ids)
        )

        total_eligible_units = _count_matching_units(
            cart,
            eligible_product_ids,
            eligible_category_ids,
        )

        if buy_count < rule.buy_quantity:
            return EligibilityResult(False, "BUY_QUANTITY_NOT_MET")
        get_count = _count_matching_units(
                    cart,
                    rule.get_product_ids,
                    rule.get_category_ids,
                )

        if get_count < rule.get_quantity:
            return EligibilityResult(False, "GET_QUANTITY_NOT_MET")

        if total_eligible_units < rule.buy_quantity + rule.get_quantity:
            return EligibilityResult(False, "GET_QUANTITY_NOT_MET")

    elif isinstance(rule, BundlePrice):
        for product_id in rule.product_ids:
            if not any(
                line.product_id == product_id and line.quantity > 0
                for line in cart.lines
            ):
                return EligibilityResult(False, "BUNDLE_PRODUCT_MISSING")

        for category_id in rule.category_ids:
            if not any(
                line.category_id == category_id and line.quantity > 0
                for line in cart.lines
            ):
                return EligibilityResult(False, "BUNDLE_CATEGORY_MISSING")

    elif isinstance(rule, SpendThreshold):
        if cart.total_price.amount < rule.minimum_spend_minor:
            return EligibilityResult(False, "MINIMUM_SPEND_NOT_MET")

    elif isinstance(rule, NthMonthlyVisit):
        current_visit_number = context.completed_visits_this_month + 1

        if current_visit_number != rule.visit_number:
            return EligibilityResult(
                False, "MONTHLY_VISIT_NUMBER_NOT_MATCHED"
            )

    return EligibilityResult(True, "ELIGIBLE")
