
from datetime import datetime, timedelta, timezone

import pytest

from app.domain.cart import Cart, CartLine
from app.domain.money import Money
from app.domain.promotion import PercentageDiscount
from app.engine.eligibility import EligibilityContext
from app.engine.candidate_generator import generate_candidates


NOW = datetime.now(timezone.utc)


def create_cart():
    line = CartLine(
        line_id="LINE-1",
        product_id="BURGER",
        category_id="FOOD",
        unit_price=Money(15000),
        quantity=2,
    )

    return Cart(
        cart_id="CART-1",
        customer_id="CUST-1",
        branch_id="BR-1",
        lines=(line,),
    )


def create_rule(rule_id, target_id, priority):
    return PercentageDiscount(
        rule_id=rule_id,
        discount_basis_points=1000,
        target_type="product",
        target_ids=(target_id,),
        priority=priority,
        valid_from=NOW - timedelta(days=1),
        valid_until=NOW + timedelta(days=30),
    )


def create_context():
    return EligibilityContext(now=NOW)


def test_candidate_generator_separates_eligible_and_rejected():
    rules = [
        create_rule("P1", "BURGER", 5),
        create_rule("P2", "PIZZA", 10),
    ]

    result = generate_candidates(
        rules,
        create_cart(),
        create_context(),
    )

    assert len(result.eligible_rules) == 1
    assert result.eligible_rules[0].rule_id == "P1"

    assert len(result.rejected_rules) == 1
    assert result.rejected_rules[0].rule_id == "P2"
    assert result.rejected_rules[0].reason == "NO_TARGET_PRODUCT_IN_CART"


def test_candidates_are_sorted_by_priority():
    rules = [
        create_rule("P1", "BURGER", 5),
        create_rule("P2", "BURGER", 10),
        create_rule("P3", "BURGER", 8),
    ]

    result = generate_candidates(
        rules,
        create_cart(),
        create_context(),
    )

    assert [
        rule.rule_id for rule in result.eligible_rules
    ] == ["P2", "P3", "P1"]


def test_candidate_order_is_deterministic():
    rules = [
        create_rule("P3", "BURGER", 5),
        create_rule("P1", "BURGER", 5),
        create_rule("P2", "BURGER", 5),
    ]

    result = generate_candidates(
        rules,
        create_cart(),
        create_context(),
    )

    assert [
        rule.rule_id for rule in result.eligible_rules
    ] == ["P1", "P2", "P3"]


def test_duplicate_rule_ids_are_rejected():
    rules = [
        create_rule("P1", "BURGER", 5),
        create_rule("P1", "BURGER", 10),
    ]

    with pytest.raises(ValueError, match="must be unique"):
        generate_candidates(
            rules,
            create_cart(),
            create_context(),
        )


def test_empty_rule_list_returns_empty_result():
    result = generate_candidates(
        [],
        create_cart(),
        create_context(),
    )

    assert result.eligible_rules == ()
    assert result.rejected_rules == ()
