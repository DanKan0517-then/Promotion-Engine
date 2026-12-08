
from datetime import datetime, timedelta, timezone

from app.domain.cart import Cart, CartLine
from app.domain.money import Money
from app.domain.promotion import FixedDiscount
from app.engine.eligibility import EligibilityContext
from app.repositories.rule_version_store import RuleVersionStore
from app.services.versioned_pricing_service import VersionedPricingService


NOW = datetime.now(timezone.utc)


def create_cart():
    return Cart(
        cart_id="CART-1",
        customer_id="CUSTOMER-1",
        branch_id="BRANCH-1",
        lines=(
            CartLine(
                line_id="L1",
                product_id="P1",
                category_id="FOOD",
                unit_price=Money(10000),
                quantity=1,
            ),
        ),
    )


def create_rule(rule_id, discount):
    return FixedDiscount(
        rule_id=rule_id,
        priority=1,
        valid_from=NOW - timedelta(days=1),
        valid_until=NOW + timedelta(days=30),
        discount_minor=discount,
        target_type="product",
        target_ids=("P1",),
        stackable=False,
    )


def test_current_quote_uses_active_rule_version():
    store = RuleVersionStore()
    store.publish([create_rule("RULE-1", 1000)])

    service = VersionedPricingService(store)

    quote = service.calculate_current_quote(
        create_cart(),
        EligibilityContext(now=NOW),
    )

    assert quote.rule_version == 1
    assert quote.total_discount_minor == 1000


def test_replay_uses_historical_rule_version():
    store = RuleVersionStore()

    store.publish([create_rule("RULE-1", 1000)])
    store.publish([create_rule("RULE-2", 3000)])

    service = VersionedPricingService(store)

    old_quote = service.replay_quote(
        cart=create_cart(),
        context=EligibilityContext(now=NOW),
        rule_version=1,
    )

    new_quote = service.calculate_current_quote(
        cart=create_cart(),
        context=EligibilityContext(now=NOW),
    )

    assert old_quote.rule_version == 1
    assert old_quote.total_discount_minor == 1000

    assert new_quote.rule_version == 2
    assert new_quote.total_discount_minor == 3000
