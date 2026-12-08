"""In-process latency benchmark: 30-line cart, 500 active rules.

Run: .venv/bin/python scripts/benchmark_pricing.py [iterations]
"""
import statistics
import sys
import time
from datetime import datetime, timedelta, timezone

from app.domain.cart import Cart, CartLine
from app.domain.money import Money
from app.domain.promotion import FixedDiscount, PercentageDiscount
from app.engine.eligibility import EligibilityContext
from app.services.pricing_service import calculate_quote

NOW = datetime(2026, 12, 8, tzinfo=timezone.utc)


def build_rules(n=500):
    rules = []
    for i in range(n):
        common = dict(
            rule_id=f"R{i:03d}",
            priority=i % 5,
            valid_from=NOW - timedelta(days=1),
            valid_until=NOW + timedelta(days=30),
            target_type="product",
            target_ids=(f"P{i % 60}",),
        )
        if i % 2:
            rules.append(PercentageDiscount(discount_basis_points=500 + i % 20 * 100, **common))
        else:
            rules.append(FixedDiscount(discount_minor=100 + i % 10 * 50, **common))
    return rules


def main():
    iterations = int(sys.argv[1]) if len(sys.argv) > 1 else 300
    rules = build_rules()
    cart = Cart(
        cart_id="BENCH",
        customer_id="C1",
        branch_id="B1",
        lines=tuple(
            CartLine(
                line_id=f"L{i}",
                product_id=f"P{i}",
                category_id=f"C{i % 5}",
                unit_price=Money(1000 + i * 10),
                quantity=1 + i % 3,
            )
            for i in range(30)
        ),
    )
    ctx = EligibilityContext(now=NOW)
    times = []
    for _ in range(iterations):
        t = time.perf_counter()
        calculate_quote(cart=cart, rules=rules, context=ctx, rule_version=1)
        times.append((time.perf_counter() - t) * 1000)
    times.sort()
    p95 = times[int(len(times) * 0.95) - 1]
    print(f"n={iterations} p50={statistics.median(times):.1f}ms p95={p95:.1f}ms max={times[-1]:.1f}ms")
    print("PASS" if p95 < 50 else "FAIL: p95 >= 50ms")


if __name__ == "__main__":
    main()
