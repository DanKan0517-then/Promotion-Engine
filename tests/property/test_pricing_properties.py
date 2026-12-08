
from dataclasses import asdict
from datetime import datetime, timedelta, timezone

from hypothesis import given, settings, strategies as st

from app.domain.cart import Cart, CartLine
from app.domain.money import Money
from app.domain.promotion import FixedDiscount
from app.engine.eligibility import EligibilityContext
from app.services.pricing_service import calculate_quote


NOW = datetime(2026, 12, 8, tzinfo=timezone.utc)


def build_test_inputs(price, quantity, discount):
    cart = Cart(
        cart_id="PROPERTY-CART",
        customer_id="PROPERTY-CUSTOMER",
        branch_id="BRANCH-1",
        lines=(
            CartLine(
                line_id="LINE-1",
                product_id="PRODUCT-1",
                category_id="CATEGORY-1",
                unit_price=Money(price),
                quantity=quantity,
            ),
        ),
    )

    rule = FixedDiscount(
        rule_id="PROPERTY-DISCOUNT",
        priority=1,
        valid_from=NOW - timedelta(days=1),
        valid_until=NOW + timedelta(days=30),
        discount_minor=discount,
        target_type="product",
        target_ids=("PRODUCT-1",),
        stackable=False,
    )

    context = EligibilityContext(now=NOW)

    return cart, [rule], context


# ---------------------------------------------------------
# PROPERTY 1: DISCOUNT NEVER EXCEEDS ORIGINAL TOTAL
# ---------------------------------------------------------

@given(
    price=st.integers(min_value=1, max_value=1_000_000),
    quantity=st.integers(min_value=1, max_value=20),
    discount=st.integers(min_value=1, max_value=1_000_000),
)
@settings(max_examples=200, deadline=None)
def test_discount_never_exceeds_cart_total(
    price,
    quantity,
    discount,
):
    cart, rules, context = build_test_inputs(
        price,
        quantity,
        discount,
    )

    quote = calculate_quote(
        cart=cart,
        rules=rules,
        context=context,
        rule_version=1,
    )

    assert 0 <= quote.total_discount_minor <= cart.total_price.amount
    assert quote.final_total_minor >= 0


# ---------------------------------------------------------
# PROPERTY 2: MONEY ALLOCATION IS EXACT
# ---------------------------------------------------------

@given(
    price=st.integers(min_value=1, max_value=1_000_000),
    quantity=st.integers(min_value=1, max_value=20),
    discount=st.integers(min_value=1, max_value=1_000_000),
)
@settings(max_examples=200, deadline=None)
def test_money_totals_and_line_allocations_are_exact(
    price,
    quantity,
    discount,
):
    cart, rules, context = build_test_inputs(
        price,
        quantity,
        discount,
    )

    quote = calculate_quote(
        cart=cart,
        rules=rules,
        context=context,
        rule_version=1,
    )

    allocated_discount = sum(
        line.discount_minor for line in quote.lines
    )

    allocated_final_total = sum(
        line.final_total_minor for line in quote.lines
    )

    assert allocated_discount == quote.total_discount_minor

    assert allocated_final_total == quote.final_total_minor

    assert (
        quote.total_discount_minor + quote.final_total_minor
        == quote.original_total_minor
    )

    for line in quote.lines:
        assert line.discount_minor >= 0
        assert line.final_total_minor >= 0
        assert (
            line.discount_minor + line.final_total_minor
            == line.subtotal_minor
        )


# ---------------------------------------------------------
# PROPERTY 3: DETERMINISTIC PRICING
# ---------------------------------------------------------

def test_same_cart_produces_identical_result_1000_times():
    cart, rules, context = build_test_inputs(
        price=10000,
        quantity=3,
        discount=2500,
    )

    first_quote = calculate_quote(
        cart=cart,
        rules=rules,
        context=context,
        rule_version=1,
    )

    expected_result = asdict(first_quote)

    for _ in range(999):
        current_quote = calculate_quote(
            cart=cart,
            rules=rules,
            context=context,
            rule_version=1,
        )

        assert asdict(current_quote) == expected_result


# ---------------------------------------------------------
# PROPERTY 4: QUOTE TRACE MATCHES PRICING RESULT
# ---------------------------------------------------------

@given(
    price=st.integers(min_value=1, max_value=1_000_000),
    quantity=st.integers(min_value=1, max_value=20),
    discount=st.integers(min_value=1, max_value=1_000_000),
)
@settings(max_examples=200, deadline=None)
def test_trace_totals_match_quote_totals(
    price,
    quantity,
    discount,
):
    cart, rules, context = build_test_inputs(
        price,
        quantity,
        discount,
    )

    quote = calculate_quote(
        cart=cart,
        rules=rules,
        context=context,
        rule_version=1,
    )

    assert quote.trace.original_total_minor == (
        quote.original_total_minor
    )

    assert quote.trace.total_discount_minor == (
        quote.total_discount_minor
    )

    assert quote.trace.final_total_minor == (
        quote.final_total_minor
    )

    assert quote.trace.rule_version == 1
