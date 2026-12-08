
from datetime import datetime, timedelta, timezone

from app.domain.cart import Cart, CartLine
from app.domain.money import Money
from app.domain.promotion import CustomerLimit, FixedDiscount
from app.engine.eligibility import EligibilityContext
from app.services.pricing_service import calculate_quote


NOW = datetime.now(timezone.utc)


def create_cart():
    return Cart(
        cart_id="CART-1",
        customer_id="CUSTOMER-1",
        branch_id="BRANCH-1",
        lines=(
            CartLine(
                line_id="L1",
                product_id="BURGER",
                category_id="FOOD",
                unit_price=Money(10000),
                quantity=1,
            ),
            CartLine(
                line_id="L2",
                product_id="PIZZA",
                category_id="FOOD",
                unit_price=Money(20000),
                quantity=1,
            ),
        ),
    )


def create_rule(
    rule_id,
    product_id,
    discount,
    priority=1,
    customer_limit=None,
):
    return FixedDiscount(
        rule_id=rule_id,
        priority=priority,
        valid_from=NOW - timedelta(days=1),
        valid_until=NOW + timedelta(days=30),
        discount_minor=discount,
        target_type="product",
        target_ids=(product_id,),
        stackable=False,
        customer_limit=customer_limit,
    )


def test_calculate_quote_combines_promotions_on_different_units():
    cart = create_cart()

    rules = [
        create_rule("BURGER-OFFER", "BURGER", 1000),
        create_rule("PIZZA-OFFER", "PIZZA", 2000),
    ]

    context = EligibilityContext(now=NOW)

    quote = calculate_quote(
        cart=cart,
        rules=rules,
        context=context,
        rule_version=5,
    )

    assert quote.original_total_minor == 30000
    assert quote.total_discount_minor == 3000
    assert quote.final_total_minor == 27000
    assert quote.rule_version == 5

    allocations = {
        line.line_id: line.discount_minor
        for line in quote.lines
    }

    assert allocations == {
        "L1": 1000,
        "L2": 2000,
    }


def test_calculate_quote_records_ineligible_promotions():
    cart = create_cart()

    rule = create_rule(
        "BURGER-OFFER",
        "BURGER",
        1000,
        customer_limit=CustomerLimit(
            max_redemptions=1,
            cooldown_days=30,
        ),
    )

    context = EligibilityContext(
        now=NOW,
        redemptions_in_cooldown_window=1,
    )

    quote = calculate_quote(
        cart=cart,
        rules=[rule],
        context=context,
    )

    assert quote.total_discount_minor == 0
    assert quote.final_total_minor == 30000

    rejected = {
        item.rule_id: item.reason
        for item in quote.trace.rejected_promotions
    }

    assert rejected["BURGER-OFFER"] == (
        "CUSTOMER_REDEMPTION_LIMIT_REACHED"
    )


def test_calculate_quote_with_no_promotions():
    cart = create_cart()

    quote = calculate_quote(
        cart=cart,
        rules=[],
        context=EligibilityContext(now=NOW),
    )

    assert quote.total_discount_minor == 0
    assert quote.final_total_minor == 30000
    assert len(quote.lines) == 2
    assert quote.trace.applied_promotions == ()

def test_calculate_quote_preserves_exact_discount_allocation():
    cart = Cart(
        cart_id="CART-2",
        customer_id="CUSTOMER-2",
        branch_id="BRANCH-1",
        lines=(
            CartLine("L1", "P1", "FOOD", Money(1000), 1),
            CartLine("L2", "P2", "FOOD", Money(1000), 1),
            CartLine("L3", "P3", "FOOD", Money(1000), 1),
        ),
    )

    from app.domain.promotion import SpendThreshold, DiscountBenefit

    rule = SpendThreshold(
        rule_id="ORDER-OFFER",
        priority=1,
        valid_from=NOW - timedelta(days=1),
        valid_until=NOW + timedelta(days=30),
        minimum_spend_minor=3000,
        benefit=DiscountBenefit(kind="fixed", value=1000),
        stackable=False,
    )

    quote = calculate_quote(
        cart=cart,
        rules=[rule],
        context=EligibilityContext(now=NOW),
        rule_version=7,
    )

    assert quote.total_discount_minor == 1000
    assert sum(line.discount_minor for line in quote.lines) == 1000
    assert quote.final_total_minor == 2000


def test_calculate_quote_never_exceeds_line_subtotal():
    cart = create_cart()

    rules = [
        create_rule("BURGER-OFFER", "BURGER", 15000),
        create_rule("PIZZA-OFFER", "PIZZA", 25000),
    ]

    quote = calculate_quote(
        cart=cart,
        rules=rules,
        context=EligibilityContext(now=NOW),
    )

    for line in quote.lines:
        assert 0 <= line.discount_minor <= line.subtotal_minor
        assert line.final_total_minor >= 0


def test_calculate_quote_is_deterministic():
    cart = create_cart()

    rules = [
        create_rule("BURGER-OFFER", "BURGER", 1000),
        create_rule("PIZZA-OFFER", "PIZZA", 2000),
    ]

    context = EligibilityContext(now=NOW)

    first_quote = calculate_quote(
        cart=cart,
        rules=rules,
        context=context,
        rule_version=5,
    )

    for _ in range(99):
        quote = calculate_quote(
            cart=cart,
            rules=rules,
            context=context,
            rule_version=5,
        )
        assert quote == first_quote


def test_quote_and_trace_preserve_same_rule_version():
    quote = calculate_quote(
        cart=create_cart(),
        rules=[],
        context=EligibilityContext(now=NOW),
        rule_version=12,
    )

    assert quote.rule_version == 12
    assert quote.trace.rule_version == 12

