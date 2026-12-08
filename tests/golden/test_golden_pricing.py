
from datetime import datetime, timedelta, timezone

import pytest

from app.domain.cart import Cart, CartLine
from app.domain.money import Money
from app.domain.promotion import FixedDiscount
from app.engine.eligibility import EligibilityContext
from app.services.pricing_service import calculate_quote


NOW = datetime(2026, 12, 8, tzinfo=timezone.utc)


def make_cart(lines, cart_id="GOLDEN-CART"):
    return Cart(
        cart_id=cart_id,
        customer_id="GOLDEN-CUSTOMER",
        branch_id="BRANCH-1",
        lines=tuple(lines),
    )


def make_line(line_id, product_id, category_id, price, quantity=1):
    return CartLine(
        line_id=line_id,
        product_id=product_id,
        category_id=category_id,
        unit_price=Money(price),
        quantity=quantity,
    )


def make_fixed_rule(
    rule_id,
    discount,
    target_type,
    target_ids,
    priority=1,
):
    return FixedDiscount(
        rule_id=rule_id,
        priority=priority,
        valid_from=NOW - timedelta(days=1),
        valid_until=NOW + timedelta(days=30),
        discount_minor=discount,
        target_type=target_type,
        target_ids=tuple(target_ids),
        stackable=False,
    )


def price_cart(cart, rules):
    return calculate_quote(
        cart=cart,
        rules=rules,
        context=EligibilityContext(now=NOW),
        rule_version=1,
    )


# ---------------------------------------------------------
# 32 NORMAL GOLDEN SCENARIOS
# ---------------------------------------------------------

NORMAL_CASES = [
    {
        "case_id": f"NORMAL-{i:02d}",
        "price": 10000 + (i * 100),
        "discount_a": 1000 + (i * 50),
        "discount_b": 2000 + (i * 50),
    }
    for i in range(1, 33)
]


@pytest.mark.parametrize(
    "case",
    NORMAL_CASES,
    ids=lambda case: case["case_id"],
)
def test_normal_golden_scenarios(case):
    cart = make_cart(
        [
            make_line(
                "L1",
                "PRODUCT-1",
                "FOOD",
                case["price"],
            )
        ],
        cart_id=case["case_id"],
    )

    rule_a = make_fixed_rule(
        "OFFER-A",
        case["discount_a"],
        "product",
        ["PRODUCT-1"],
        priority=1,
    )

    rule_b = make_fixed_rule(
        "OFFER-B",
        case["discount_b"],
        "product",
        ["PRODUCT-1"],
        priority=2,
    )

    quote = price_cart(cart, [rule_a, rule_b])

    expected_discount = min(
        case["discount_b"],
        case["price"],
    )

    assert quote.original_total_minor == case["price"]
    assert quote.total_discount_minor == expected_discount
    assert quote.final_total_minor == (
        case["price"] - expected_discount
    )

    assert [
        item.rule_id
        for item in quote.trace.applied_promotions
    ] == ["OFFER-B"]

    assert sum(
        line.discount_minor for line in quote.lines
    ) == expected_discount

    assert all(
        line.final_total_minor >= 0
        for line in quote.lines
    )


# ---------------------------------------------------------
# 8 ADVERSARIAL GREEDY-FAILURE SCENARIOS
# ---------------------------------------------------------

ADVERSARIAL_CASES = [
    {
        "case_id": f"ADVERSARIAL-{i:02d}",
        "price": 10000 + (i * 100),
        "broad_discount": 2000 + (i * 100),
        "target_discount": 2500 + (i * 100),
    }
    for i in range(1, 9)
]


@pytest.mark.parametrize(
    "case",
    ADVERSARIAL_CASES,
    ids=lambda case: case["case_id"],
)
def test_adversarial_greedy_failure_scenarios(case):
    cart = make_cart(
        [
            make_line(
                "L1",
                "PRODUCT-1",
                "FOOD",
                case["price"],
            ),
            make_line(
                "L2",
                "PRODUCT-2",
                "FOOD",
                case["price"],
            ),
        ],
        cart_id=case["case_id"],
    )

    # The broad promotion discounts both units.
    # It looks attractive when considered alone.
    broad_rule = make_fixed_rule(
        "BROAD-OFFER",
        case["broad_discount"],
        "category",
        ["FOOD"],
        priority=10,
    )

    # These two promotions target separate units.
    # They can be combined because they do not overlap.
    product_one_rule = make_fixed_rule(
        "PRODUCT-ONE-OFFER",
        case["target_discount"],
        "product",
        ["PRODUCT-1"],
        priority=5,
    )

    product_two_rule = make_fixed_rule(
        "PRODUCT-TWO-OFFER",
        case["target_discount"],
        "product",
        ["PRODUCT-2"],
        priority=5,
    )

    quote = price_cart(
        cart,
        [
            broad_rule,
            product_one_rule,
            product_two_rule,
        ],
    )

    expected_discount = case["target_discount"] * 2

    broad_only_discount = case["broad_discount"] * 2

    # Prove that the two smaller compatible promotions
    # beat the broad promotion.
    assert expected_discount > broad_only_discount

    assert quote.original_total_minor == case["price"] * 2
    assert quote.total_discount_minor == expected_discount
    assert quote.final_total_minor == (
        case["price"] * 2 - expected_discount
    )

    selected_ids = {
        item.rule_id
        for item in quote.trace.applied_promotions
    }

    assert selected_ids == {
        "PRODUCT-ONE-OFFER",
        "PRODUCT-TWO-OFFER",
    }

    line_discounts = {
        line.line_id: line.discount_minor
        for line in quote.lines
    }

    assert line_discounts == {
        "L1": case["target_discount"],
        "L2": case["target_discount"],
    }

    assert sum(line_discounts.values()) == expected_discount

    assert quote.final_total_minor >= 0


# ---------------------------------------------------------
# GOLDEN SUITE COMPLETENESS
# ---------------------------------------------------------

def test_golden_suite_contains_exactly_40_scenarios():
    assert len(NORMAL_CASES) == 32
    assert len(ADVERSARIAL_CASES) == 8

    assert (
        len(NORMAL_CASES) + len(ADVERSARIAL_CASES)
        == 40
    )
