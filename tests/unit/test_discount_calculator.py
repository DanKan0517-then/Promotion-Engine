
from datetime import datetime, timedelta, timezone

from app.domain.cart import Cart, CartLine
from app.domain.money import Money
from app.domain.promotion import (
    BuyXGetY,
    BundlePrice,
    DiscountBenefit,
    FixedDiscount,
    PercentageDiscount,
    SpendThreshold,
)
from app.engine.discount_calculator import calculate_discount


NOW = datetime.now(timezone.utc)


def create_cart(lines):
    return Cart(
        cart_id="CART-1",
        customer_id="CUST-1",
        branch_id="BR-1",
        lines=tuple(lines),
    )


def create_line(line_id, product_id, category_id, price, quantity=1):
    return CartLine(
        line_id=line_id,
        product_id=product_id,
        category_id=category_id,
        unit_price=Money(price),
        quantity=quantity,
    )


def common_fields(rule_id):
    return {
        "rule_id": rule_id,
        "valid_from": NOW - timedelta(days=1),
        "valid_until": NOW + timedelta(days=30),
    }


def test_percentage_discount():
    cart = create_cart([
        create_line("L1", "BURGER", "FOOD", 10000, 2)
    ])

    rule = PercentageDiscount(
        **common_fields("P1"),
        discount_basis_points=1000,
        target_type="product",
        target_ids=("BURGER",),
    )

    result = calculate_discount(rule, cart)

    assert result.discount_minor == 2000
    assert len(result.unit_discounts) == 2


def test_percentage_discount_respects_maximum_cap():
    cart = create_cart([
        create_line("L1", "BURGER", "FOOD", 10000, 2)
    ])

    rule = PercentageDiscount(
        **common_fields("P1"),
        discount_basis_points=5000,
        max_discount_minor=3000,
        target_type="product",
        target_ids=("BURGER",),
    )

    result = calculate_discount(rule, cart)

    assert result.discount_minor == 3000


def test_fixed_discount_is_capped_at_unit_price():
    cart = create_cart([
        create_line("L1", "BURGER", "FOOD", 3000)
    ])

    rule = FixedDiscount(
        **common_fields("P1"),
        discount_minor=5000,
        target_type="product",
        target_ids=("BURGER",),
    )

    result = calculate_discount(rule, cart)

    assert result.discount_minor == 3000


def test_buy_x_get_y_cheapest_item_free():
    cart = create_cart([
        create_line("L1", "BURGER", "FOOD", 10000),
        create_line("L2", "BURGER", "FOOD", 8000),
        create_line("L3", "BURGER", "FOOD", 5000),
    ])

    rule = BuyXGetY(
        **common_fields("P1"),
        buy_quantity=2,
        get_quantity=1,
        buy_product_ids=("BURGER",),
        get_product_ids=("BURGER",),
    )

    result = calculate_discount(rule, cart)

    assert result.discount_minor == 5000
    assert len(result.affected_unit_ids) == 1


def test_bundle_price_calculates_saving():
    cart = create_cart([
        create_line("L1", "BURGER", "FOOD", 10000),
        create_line("L2", "COKE", "BEVERAGE", 4000),
    ])

    rule = BundlePrice(
        **common_fields("P1"),
        product_ids=("BURGER", "COKE"),
        bundle_price_minor=12000,
    )

    result = calculate_discount(rule, cart)

    assert result.discount_minor == 2000
    assert len(result.affected_unit_ids) == 2


def test_spend_threshold_percentage_discount():
    cart = create_cart([
        create_line("L1", "BURGER", "FOOD", 50000)
    ])

    rule = SpendThreshold(
        **common_fields("P1"),
        minimum_spend_minor=40000,
        benefit=DiscountBenefit(kind="percentage", value=1000),
    )

    result = calculate_discount(rule, cart)

    assert result.discount_minor == 5000


def test_fixed_order_discount_cannot_exceed_cart_total():
    cart = create_cart([
        create_line("L1", "BURGER", "FOOD", 5000)
    ])

    rule = SpendThreshold(
        **common_fields("P1"),
        minimum_spend_minor=4000,
        benefit=DiscountBenefit(kind="fixed", value=10000),
    )

    result = calculate_discount(rule, cart)

    assert result.discount_minor == 5000
