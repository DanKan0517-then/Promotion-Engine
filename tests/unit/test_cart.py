
import pytest

from app.domain.cart import Cart, CartLine
from app.domain.money import Money


def create_line():
    return CartLine(
        line_id="LINE-1",
        product_id="BURGER",
        category_id="FOOD",
        unit_price=Money(15000),
        quantity=2,
    )


def test_cart_line_total():
    line = create_line()

    assert line.total_price == Money(30000)


def test_cart_line_unit_ids():
    line = create_line()

    assert line.unit_ids() == ["BURGER#1", "BURGER#2"]


def test_cart_total():
    burger = create_line()

    coke = CartLine(
        line_id="LINE-2",
        product_id="COKE",
        category_id="BEVERAGE",
        unit_price=Money(5000),
        quantity=1,
    )

    cart = Cart(
        cart_id="CART-1",
        customer_id="CUST-1",
        branch_id="BR-1",
        lines=(burger, coke),
    )

    assert cart.total_price == Money(35000)
    assert cart.total_quantity == 3


def test_quantity_must_be_positive():
    with pytest.raises(ValueError):
        CartLine(
            line_id="LINE-1",
            product_id="BURGER",
            category_id="FOOD",
            unit_price=Money(15000),
            quantity=0,
        )


def test_cart_requires_unique_line_ids():
    line1 = create_line()

    line2 = CartLine(
        line_id="LINE-1",
        product_id="COKE",
        category_id="BEVERAGE",
        unit_price=Money(5000),
        quantity=1,
    )

    with pytest.raises(ValueError):
        Cart(
            cart_id="CART-1",
            customer_id="CUST-1",
            branch_id="BR-1",
            lines=(line1, line2),
        )

