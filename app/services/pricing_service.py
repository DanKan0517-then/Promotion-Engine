
from dataclasses import dataclass

from app.domain.cart import Cart
from app.domain.promotion import PromotionRule
from app.engine.allocation import allocate_discount_to_lines
from app.engine.candidate_generator import generate_candidates
from app.engine.eligibility import EligibilityContext
from app.engine.optimizer import optimize_promotions
from app.engine.trace import PricingTrace, build_pricing_trace


@dataclass(frozen=True)
class QuoteLine:
    line_id: str
    subtotal_minor: int
    discount_minor: int
    final_total_minor: int


@dataclass(frozen=True)
class PricingQuote:
    cart_id: str
    rule_version: int | None
    original_total_minor: int
    total_discount_minor: int
    final_total_minor: int
    lines: tuple[QuoteLine, ...]
    trace: PricingTrace


def calculate_quote(
    cart: Cart,
    rules: list[PromotionRule],
    context: EligibilityContext,
    rule_version: int | None = None,
) -> PricingQuote:
    """
    Calculate a read-only cart quote.

    This function does not reserve promotions, redeem offers,
    or modify customer state.
    """

    # Step 1: Find eligible promotions and record ineligible ones.
    candidates = generate_candidates(
        rules=rules,
        cart=cart,
        context=context,
    )

    # Step 2: Select the best valid promotion combination.
    optimization = optimize_promotions(
        candidates=candidates,
        cart=cart,
    )

    # Step 3: Allocate each selected promotion's discount to cart lines.
    combined_line_discounts = {
        line.line_id: 0
        for line in cart.lines
    }

    for application in optimization.applications:
        allocations = allocate_discount_to_lines(
            application=application,
            cart=cart,
        )

        for allocation in allocations:
            combined_line_discounts[allocation.line_id] += (
                allocation.discount_minor
            )

    # Step 4: Validate the combined allocations.
    line_lookup = {
        line.line_id: line
        for line in cart.lines
    }

    for line_id, discount in combined_line_discounts.items():
        if discount > line_lookup[line_id].total_price.amount:
            raise ValueError(
                f"Combined promotions exceed the value of cart line {line_id}"
            )

    allocated_total = sum(combined_line_discounts.values())

    if allocated_total != optimization.total_discount_minor:
        raise ValueError(
            "Line allocations do not match the optimizer's total discount"
        )

    # Step 5: Build the final line-level quote.
    quote_lines = []

    for line in sorted(cart.lines, key=lambda item: item.line_id):
        discount = combined_line_discounts[line.line_id]
        subtotal = line.total_price.amount

        quote_lines.append(
            QuoteLine(
                line_id=line.line_id,
                subtotal_minor=subtotal,
                discount_minor=discount,
                final_total_minor=subtotal - discount,
            )
        )

    # Step 6: Build the audit trace.
    trace = build_pricing_trace(
        cart=cart,
        optimization=optimization,
        rule_version=rule_version,
    )

    return PricingQuote(
        cart_id=cart.cart_id,
        rule_version=rule_version,
        original_total_minor=cart.total_price.amount,
        total_discount_minor=allocated_total,
        final_total_minor=cart.total_price.amount - allocated_total,
        lines=tuple(quote_lines),
        trace=trace,
    )
