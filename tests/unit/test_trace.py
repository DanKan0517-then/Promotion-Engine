
from datetime import datetime, timedelta, timezone

import pytest

from app.domain.cart import Cart, CartLine
from app.domain.money import Money
from app.domain.promotion import FixedDiscount
from app.engine.candidate_generator import CandidateGenerationResult
from app.engine.optimizer import (
    OptimizationResult,
    PromotionRejection,
    optimize_promotions,
)
from app.engine.trace import build_pricing_trace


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
        ),
    )


def create_rule():
    return FixedDiscount(
        rule_id="BURGER-OFFER",
        valid_from=NOW - timedelta(days=1),
        valid_until=NOW + timedelta(days=30),
        priority=5,
        discount_minor=1000,
        target_type="product",
        target_ids=("BURGER",),
    )


def test_trace_records_applied_and_rejected_promotions():
    cart = create_cart()
    rule = create_rule()

    candidates = CandidateGenerationResult(
        eligible_rules=(rule,),
        rejected_rules=(),
    )

    optimization = optimize_promotions(candidates, cart)

    optimization = OptimizationResult(
        selected_rules=optimization.selected_rules,
        applications=optimization.applications,
        rejected_rules=(
            PromotionRejection(
                rule_id="ANOTHER-OFFER",
                reason="BRANCH_NOT_ELIGIBLE",
            ),
        ) + optimization.rejected_rules,
        total_discount_minor=optimization.total_discount_minor,
        final_total_minor=optimization.final_total_minor,
    )

    trace = build_pricing_trace(
        cart,
        optimization,
        rule_version=3,
    )

    assert trace.cart_id == "CART-1"
    assert trace.rule_version == 3
    assert trace.original_total_minor == 10000
    assert trace.total_discount_minor == 1000
    assert trace.final_total_minor == 9000

    assert trace.applied_promotions[0].rule_id == "BURGER-OFFER"
    assert trace.applied_promotions[0].discount_minor == 1000

    rejected = {
        item.rule_id: item.reason
        for item in trace.rejected_promotions
    }

    assert rejected["ANOTHER-OFFER"] == "BRANCH_NOT_ELIGIBLE"


def test_trace_rejects_inconsistent_totals():
    cart = create_cart()

    optimization = OptimizationResult(
        selected_rules=(),
        applications=(),
        rejected_rules=(),
        total_discount_minor=1000,
        final_total_minor=9500,
    )

    with pytest.raises(ValueError, match="do not match"):
        build_pricing_trace(cart, optimization)


def test_trace_rejects_invalid_rule_version():
    cart = create_cart()

    optimization = OptimizationResult(
        selected_rules=(),
        applications=(),
        rejected_rules=(),
        total_discount_minor=0,
        final_total_minor=10000,
    )

    with pytest.raises(ValueError, match="positive integer"):
        build_pricing_trace(cart, optimization, rule_version=0)


def test_trace_output_is_deterministic():
    cart = create_cart()
    rule = create_rule()

    optimization = optimize_promotions(
        CandidateGenerationResult(
            eligible_rules=(rule,),
            rejected_rules=(),
        ),
        cart,
    )

    first = build_pricing_trace(cart, optimization, rule_version=1)
    second = build_pricing_trace(cart, optimization, rule_version=1)

    assert first == second
