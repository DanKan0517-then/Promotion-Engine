
from datetime import datetime, timedelta, timezone

from app.domain.cart import Cart, CartLine
from app.domain.money import Money
from app.domain.promotion import FixedDiscount
from app.engine.candidate_generator import generate_candidates
from app.engine.eligibility import EligibilityContext
from app.engine.optimizer import optimize_promotions


NOW = datetime.now(timezone.utc)


def create_cart(
    lines=None,
    cart_id="CART-1",
):
    if lines is None:
        lines = (
            CartLine(
                line_id="L1",
                product_id="P1",
                category_id="C1",
                unit_price=Money(10000),
                quantity=1,
            ),
        )

    return Cart(
        cart_id=cart_id,
        customer_id="CUSTOMER-1",
        branch_id="BRANCH-1",
        lines=tuple(lines),
    )


def create_rule(
    rule_id,
    product_id,
    discount,
    priority=1,
    stackable=False,
    exclusivity_group=None,
):
    return FixedDiscount(
        rule_id=rule_id,
        priority=priority,
        valid_from=NOW - timedelta(days=1),
        valid_until=NOW + timedelta(days=30),
        discount_minor=discount,
        target_type="product",
        target_ids=(product_id,),
        stackable=stackable,
        exclusivity_group=exclusivity_group,
    )


def generate(cart, rules):
    return generate_candidates(
        rules=rules,
        cart=cart,
        context=EligibilityContext(now=NOW),
    )


def test_optimizer_selects_largest_conflicting_discount():
    cart = create_cart()

    smaller = create_rule(
        "OFFER-A",
        "P1",
        2000,
        priority=1,
    )

    larger = create_rule(
        "OFFER-B",
        "P1",
        4000,
        priority=2,
    )

    candidates = generate(cart, [smaller, larger])

    result = optimize_promotions(candidates, cart)

    assert result.total_discount_minor == 4000
    assert result.final_total_minor == 6000
    assert [rule.rule_id for rule in result.selected_rules] == [
        "OFFER-B"
    ]


def test_non_stackable_promotions_on_different_units_can_combine():
    cart = create_cart(
        lines=(
            CartLine(
                line_id="L1",
                product_id="P1",
                category_id="C1",
                unit_price=Money(10000),
                quantity=1,
            ),
            CartLine(
                line_id="L2",
                product_id="P2",
                category_id="C2",
                unit_price=Money(10000),
                quantity=1,
            ),
        )
    )

    first = create_rule(
        "OFFER-A",
        "P1",
        1000,
        stackable=False,
    )

    second = create_rule(
        "OFFER-B",
        "P2",
        2000,
        stackable=False,
    )

    candidates = generate(cart, [first, second])

    result = optimize_promotions(candidates, cart)

    assert result.total_discount_minor == 3000
    assert result.final_total_minor == 17000

    assert {
        rule.rule_id for rule in result.selected_rules
    } == {"OFFER-A", "OFFER-B"}


def test_same_exclusivity_group_cannot_be_combined():
    cart = create_cart()

    first = create_rule(
        "OFFER-A",
        "P1",
        2000,
        exclusivity_group="SUMMER",
    )

    second = create_rule(
        "OFFER-B",
        "P1",
        3000,
        exclusivity_group="SUMMER",
    )

    candidates = generate(cart, [first, second])

    result = optimize_promotions(candidates, cart)

    assert result.total_discount_minor == 3000
    assert len(result.selected_rules) == 1
    assert result.selected_rules[0].rule_id == "OFFER-B"


def test_two_stackable_promotions_can_overlap():
    cart = create_cart()

    first = create_rule(
        "OFFER-A",
        "P1",
        1000,
        stackable=True,
    )

    second = create_rule(
        "OFFER-B",
        "P1",
        2000,
        stackable=True,
    )

    candidates = generate(cart, [first, second])

    result = optimize_promotions(candidates, cart)

    assert result.total_discount_minor == 3000
    assert result.final_total_minor == 7000
    assert len(result.selected_rules) == 2


def test_total_discount_never_exceeds_cart_total():
    cart = create_cart()

    first = create_rule(
        "OFFER-A",
        "P1",
        8000,
        stackable=True,
    )

    second = create_rule(
        "OFFER-B",
        "P1",
        8000,
        stackable=True,
    )

    candidates = generate(cart, [first, second])

    result = optimize_promotions(candidates, cart)

    assert result.total_discount_minor <= cart.total_price.amount
    assert result.final_total_minor >= 0


def test_priority_breaks_equal_discount_tie():
    cart = create_cart()

    first = create_rule(
        "OFFER-A",
        "P1",
        3000,
        priority=1,
    )

    second = create_rule(
        "OFFER-B",
        "P1",
        3000,
        priority=5,
    )

    candidates = generate(cart, [first, second])

    result = optimize_promotions(candidates, cart)

    assert result.total_discount_minor == 3000
    assert len(result.selected_rules) == 1
    assert result.selected_rules[0].rule_id == "OFFER-B"


def test_optimizer_reports_candidates_rejected_by_eligibility():
    cart = create_cart()

    eligible = create_rule(
        "ELIGIBLE-OFFER",
        "P1",
        2000,
    )

    ineligible = create_rule(
        "INELIGIBLE-OFFER",
        "P2",
        3000,
    )

    candidates = generate(cart, [eligible, ineligible])

    result = optimize_promotions(candidates, cart)

    assert result.total_discount_minor == 2000

    rejected = {
        item.rule_id: item.reason
        for item in result.rejected_rules
    }

    assert rejected["INELIGIBLE-OFFER"] == (
        "NO_TARGET_PRODUCT_IN_CART"
    )


def test_stackable_promotions_never_exceed_unit_price():
    cart = create_cart()

    first = create_rule(
        "A",
        "P1",
        8000,
        priority=2,
        stackable=True,
    )

    second = create_rule(
        "B",
        "P1",
        5000,
        priority=1,
        stackable=True,
    )

    candidates = generate(cart, [first, second])

    result = optimize_promotions(candidates, cart)

    assert result.total_discount_minor == 10000
    assert result.final_total_minor == 0

    assert sum(
        application.discount_minor
        for application in result.applications
    ) == 10000

    unit_discount_totals = {}

    for application in result.applications:
        for discount in application.unit_discounts:
            unit_discount_totals[discount.unit_id] = (
                unit_discount_totals.get(discount.unit_id, 0)
                + discount.discount_minor
            )

    assert unit_discount_totals == {
        "L1#1": 10000,
    }

    assert all(
        discount <= 10000
        for discount in unit_discount_totals.values()
    )


def test_greedy_failure_selects_two_compatible_promotions():
    cart = create_cart(
        lines=(
            CartLine("L1", "P1", "C1", Money(10000), 1),
            CartLine("L2", "P2", "C1", Money(10000), 1),
        )
    )

    # A applies 2500 to each unit, giving a total discount of 5000.
    large = FixedDiscount(
        rule_id="A-LARGE",
        priority=1,
        valid_from=NOW - timedelta(days=1),
        valid_until=NOW + timedelta(days=30),
        discount_minor=2500,
        target_type="category",
        target_ids=("C1",),
        stackable=False,
    )

    # B and C apply 3000 each to separate units.
    small_one = create_rule("B-SMALL", "P1", 3000)
    small_two = create_rule("C-SMALL", "P2", 3000)

    result = optimize_promotions(
        generate(cart, [large, small_one, small_two]),
        cart,
    )

    assert result.total_discount_minor == 6000

    assert {
        rule.rule_id for rule in result.selected_rules
    } == {"B-SMALL", "C-SMALL"}


def test_optimizer_is_independent_of_candidate_input_order():
    cart = create_cart(
        lines=(
            CartLine("L1", "P1", "C1", Money(10000), 1),
            CartLine("L2", "P2", "C2", Money(10000), 1),
        )
    )

    rules = [
        create_rule("OFFER-A", "P1", 2000),
        create_rule("OFFER-B", "P2", 3000),
        create_rule("OFFER-C", "P1", 4000),
    ]

    result_forward = optimize_promotions(
        generate(cart, rules),
        cart,
    )

    result_reverse = optimize_promotions(
        generate(cart, list(reversed(rules))),
        cart,
    )

    assert result_forward.total_discount_minor == (
        result_reverse.total_discount_minor
    )

    assert {
        rule.rule_id for rule in result_forward.selected_rules
    } == {
        rule.rule_id for rule in result_reverse.selected_rules
    }

    assert result_forward.final_total_minor == (
        result_reverse.final_total_minor
    )


def test_optimizer_produces_identical_results_1000_times():
    cart = create_cart(
        lines=(
            CartLine("L1", "P1", "C1", Money(10000), 1),
            CartLine("L2", "P2", "C2", Money(10000), 1),
        )
    )

    rules = [
        create_rule("OFFER-A", "P1", 2000),
        create_rule("OFFER-B", "P2", 3000),
        create_rule("OFFER-C", "P1", 4000),
    ]

    candidates = generate(cart, rules)

    baseline = optimize_promotions(candidates, cart)

    for _ in range(999):
        result = optimize_promotions(candidates, cart)
        assert result == baseline
