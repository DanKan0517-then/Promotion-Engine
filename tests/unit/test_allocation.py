
import pytest

from app.domain.cart import Cart, CartLine
from app.domain.money import Money
from app.engine.discount_calculator import (
    DiscountApplication,
    UnitDiscount,
)
from app.engine.allocation import allocate_discount_to_lines


def create_line(line_id, price, quantity=1):
    return CartLine(
        line_id=line_id,
        product_id=f"PRODUCT-{line_id}",
        category_id="FOOD",
        unit_price=Money(price),
        quantity=quantity,
    )


def create_cart(lines):
    return Cart(
        cart_id="CART-1",
        customer_id="CUSTOMER-1",
        branch_id="BRANCH-1",
        lines=tuple(lines),
    )


def test_order_discount_is_allocated_proportionally():
    cart = create_cart([
        create_line("L1", 10000),
        create_line("L2", 20000),
        create_line("L3", 10000),
    ])

    application = DiscountApplication(
        rule_id="ORDER-10",
        discount_minor=1000,
        affected_unit_ids=("L1#1", "L2#1", "L3#1"),
        unit_discounts=(),
    )

    result = allocate_discount_to_lines(application, cart)

    allocations = {item.line_id: item.discount_minor for item in result}

    assert allocations == {
        "L1": 250,
        "L2": 500,
        "L3": 250,
    }


def test_largest_remainder_distributes_leftover_paise_deterministically():
    cart = create_cart([
        create_line("L1", 1000),
        create_line("L2", 1000),
        create_line("L3", 1000),
    ])

    application = DiscountApplication(
        rule_id="ORDER-10",
        discount_minor=1000,
        affected_unit_ids=("L1#1", "L2#1", "L3#1"),
        unit_discounts=(),
    )

    result = allocate_discount_to_lines(application, cart)

    allocations = {item.line_id: item.discount_minor for item in result}

    assert allocations == {
        "L1": 333,
        "L2": 333,
        "L3": 334,
    }


def test_existing_unit_discounts_are_preserved():
    cart = create_cart([
        create_line("L1", 10000),
        create_line("L2", 10000),
    ])

    application = DiscountApplication(
        rule_id="MIXED",
        discount_minor=3000,
        affected_unit_ids=("L1#1", "L2#1"),
        unit_discounts=(
            UnitDiscount(
                unit_id="L1#1",
                line_id="L1",
                discount_minor=1000,
            ),
        ),
    )

    result = allocate_discount_to_lines(application, cart)

    allocations = {item.line_id: item.discount_minor for item in result}

    assert allocations == {
        "L1": 1000,
        "L2": 2000,
    }


def test_bundle_discount_only_affects_selected_units():
    cart = create_cart([
        create_line("L1", 10000),
        create_line("L2", 5000),
        create_line("L3", 8000),
    ])

    application = DiscountApplication(
        rule_id="BUNDLE",
        discount_minor=2000,
        affected_unit_ids=("L1#1", "L2#1"),
        unit_discounts=(),
    )

    result = allocate_discount_to_lines(application, cart)

    allocations = {item.line_id: item.discount_minor for item in result}

    assert allocations == {
        "L1": 1333,
        "L2": 667,
        "L3": 0,
    }


def test_discount_cannot_exceed_eligible_value():
    cart = create_cart([
        create_line("L1", 1000),
    ])

    application = DiscountApplication(
        rule_id="INVALID",
        discount_minor=1500,
        affected_unit_ids=("L1#1",),
        unit_discounts=(),
    )

    with pytest.raises(ValueError, match="remaining eligible value"):
        allocate_discount_to_lines(application, cart)


def test_unknown_affected_unit_is_rejected():
    cart = create_cart([
        create_line("L1", 1000),
    ])

    application = DiscountApplication(
        rule_id="INVALID",
        discount_minor=100,
        affected_unit_ids=("UNKNOWN#1",),
        unit_discounts=(),
    )

    with pytest.raises(ValueError, match="Unknown affected units"):
        allocate_discount_to_lines(application, cart)
