import pytest

from app.services.refund_service import calculate_line_refund


def make_cart():
    return {
        "cart_id": "CART-1",
        "customer_id": "CUSTOMER-1",
        "branch_id": "BRANCH-1",
        "lines": [
            {
                "line_id": "LINE-1",
                "product_id": "PRODUCT-1",
                "category_id": "CATEGORY-1",
                "unit_price": 10000,
                "quantity": 3,
            }
        ],
    }


def make_quote():
    return {
        "original_total_minor": 30000,
        "total_discount_minor": 100,
        "final_total_minor": 29900,
        "lines": [
            {
                "line_id": "LINE-1",
                "subtotal_minor": 30000,
                "discount_minor": 100,
                "final_total_minor": 29900,
            }
        ],
    }


def test_partial_return_refunds_actual_paid_amount():
    result = calculate_line_refund(
        cart_data=make_cart(),
        quote_result=make_quote(),
        line_id="LINE-1",
        return_quantity=1,
    )

    assert result.refund_total_minor == 9966
    assert result.refunded_discount_minor == 34
    assert result.remaining_quantity == 2


def test_returning_all_units_refunds_exact_line_total():
    result = calculate_line_refund(
        cart_data=make_cart(),
        quote_result=make_quote(),
        line_id="LINE-1",
        return_quantity=3,
    )

    assert result.refund_total_minor == 29900
    assert result.refunded_discount_minor == 100
    assert result.remaining_quantity == 0


def test_multiple_partial_returns_preserve_exact_total():
    first = calculate_line_refund(
        cart_data=make_cart(),
        quote_result=make_quote(),
        line_id="LINE-1",
        return_quantity=1,
    )

    second = calculate_line_refund(
        cart_data=make_cart(),
        quote_result=make_quote(),
        line_id="LINE-1",
        return_quantity=1,
        previously_returned_quantity=1,
    )

    third = calculate_line_refund(
        cart_data=make_cart(),
        quote_result=make_quote(),
        line_id="LINE-1",
        return_quantity=1,
        previously_returned_quantity=2,
    )

    assert (
        first.refund_total_minor
        + second.refund_total_minor
        + third.refund_total_minor
    ) == 29900

    assert (
        first.refunded_discount_minor
        + second.refunded_discount_minor
        + third.refunded_discount_minor
    ) == 100


def test_reject_returning_more_than_purchased_quantity():
    with pytest.raises(ValueError):
        calculate_line_refund(
            cart_data=make_cart(),
            quote_result=make_quote(),
            line_id="LINE-1",
            return_quantity=4,
        )


def test_reject_unknown_line():
    with pytest.raises(ValueError):
        calculate_line_refund(
            cart_data=make_cart(),
            quote_result=make_quote(),
            line_id="UNKNOWN",
            return_quantity=1,
        )


def test_reject_inconsistent_quote_totals():
    invalid_quote = make_quote()
    invalid_quote["final_total_minor"] = 30000

    with pytest.raises(ValueError):
        calculate_line_refund(
            cart_data=make_cart(),
            quote_result=invalid_quote,
            line_id="LINE-1",
            return_quantity=1,
        )


def test_one_paise_remainder_is_allocated_deterministically():
    cart = make_cart()
    cart["lines"][0]["quantity"] = 3

    quote = make_quote()
    quote["total_discount_minor"] = 2
    quote["lines"][0]["discount_minor"] = 2
    quote["lines"][0]["final_total_minor"] = 29998
    quote["final_total_minor"] = 29998

    result = calculate_line_refund(
        cart_data=cart,
        quote_result=quote,
        line_id="LINE-1",
        return_quantity=3,
    )

    assert result.unit_refunds_minor == (9999, 9999, 10000)
    assert result.refund_total_minor == 29998
