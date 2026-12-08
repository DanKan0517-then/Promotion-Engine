
from datetime import datetime, timedelta, timezone

from app.domain.cart import Cart, CartLine
from app.domain.money import Money
from app.domain.promotion import (
    BuyXGetY,
    CustomerLimit,
    PercentageDiscount,
    SpendThreshold,
    DiscountBenefit,
    NthMonthlyVisit,
)
from app.engine.eligibility import (
    EligibilityContext,
    check_eligibility,
)


NOW = datetime.now(timezone.utc)


def create_cart(quantity=2, unit_price=15000, branch_id="BR-1"):
    line = CartLine(
        line_id="LINE-1",
        product_id="BURGER",
        category_id="FOOD",
        unit_price=Money(unit_price),
        quantity=quantity,
    )

    return Cart(
        cart_id="CART-1",
        customer_id="CUST-1",
        branch_id=branch_id,
        lines=(line,),
    )


def create_percentage_rule(**overrides):
    data = {
        "rule_id": "PROMO-1",
        "discount_basis_points": 1000,
        "target_type": "product",
        "target_ids": ("BURGER",),
        "valid_from": NOW - timedelta(days=1),
        "valid_until": NOW + timedelta(days=30),
    }
    data.update(overrides)
    return PercentageDiscount(**data)


def create_context(**overrides):
    data = {"now": NOW}
    data.update(overrides)
    return EligibilityContext(**data)


def test_valid_percentage_promotion_is_eligible():
    result = check_eligibility(
        create_percentage_rule(),
        create_cart(),
        create_context(),
    )

    assert result.eligible is True
    assert result.reason == "ELIGIBLE"


def test_promotion_rejects_wrong_branch():
    rule = create_percentage_rule(branch_ids=("BR-2",))

    result = check_eligibility(rule, create_cart(), create_context())

    assert result.eligible is False
    assert result.reason == "BRANCH_NOT_ELIGIBLE"


def test_promotion_rejects_expired_rule():
    rule = create_percentage_rule(
        valid_from=NOW - timedelta(days=10),
        valid_until=NOW - timedelta(days=1),
    )

    result = check_eligibility(rule, create_cart(), create_context())

    assert result.reason == "PROMOTION_OUTSIDE_VALIDITY_PERIOD"


def test_promotion_rejects_missing_target():
    rule = create_percentage_rule(target_ids=("PIZZA",))

    result = check_eligibility(rule, create_cart(), create_context())

    assert result.reason == "NO_TARGET_PRODUCT_IN_CART"


def test_buy_x_get_y_rejects_insufficient_quantity():
    rule = BuyXGetY(
        rule_id="BXGY-1",
        buy_quantity=2,
        get_quantity=1,
        buy_product_ids=("BURGER",),
        get_product_ids=("BURGER",),
        valid_from=NOW - timedelta(days=1),
        valid_until=NOW + timedelta(days=30),
    )

    result = check_eligibility(rule, create_cart(quantity=2), create_context())

    assert result.eligible is False
    assert result.reason == "GET_QUANTITY_NOT_MET"


def test_buy_x_get_y_accepts_sufficient_quantity():
    rule = BuyXGetY(
        rule_id="BXGY-1",
        buy_quantity=2,
        get_quantity=1,
        buy_product_ids=("BURGER",),
        get_product_ids=("BURGER",),
        valid_from=NOW - timedelta(days=1),
        valid_until=NOW + timedelta(days=30),
    )

    result = check_eligibility(rule, create_cart(quantity=3), create_context())

    assert result.eligible is True


def test_spend_threshold_rejects_low_cart_total():
    rule = SpendThreshold(
        rule_id="SPEND-1",
        minimum_spend_minor=50000,
        benefit=DiscountBenefit(kind="fixed", value=5000),
        valid_from=NOW - timedelta(days=1),
        valid_until=NOW + timedelta(days=30),
    )

    result = check_eligibility(rule, create_cart(), create_context())

    assert result.reason == "MINIMUM_SPEND_NOT_MET"


def test_nth_visit_requires_correct_visit_number():
    rule = NthMonthlyVisit(
        rule_id="VISIT-1",
        visit_number=5,
        benefit=DiscountBenefit(kind="fixed", value=2000),
        valid_from=NOW - timedelta(days=1),
        valid_until=NOW + timedelta(days=30),
    )

    result = check_eligibility(
        rule,
        create_cart(),
        create_context(completed_visits_this_month=4),
    )

    assert result.eligible is True


def test_customer_cooldown_rejects_previous_redemption():
    rule = create_percentage_rule(
        customer_limit=CustomerLimit(
            max_redemptions=1,
            cooldown_days=30,
        )
    )

    result = check_eligibility(
        rule,
        create_cart(),
        create_context(redemptions_in_cooldown_window=1),
    )

    assert result.eligible is False
    assert result.reason == "CUSTOMER_REDEMPTION_LIMIT_REACHED"
