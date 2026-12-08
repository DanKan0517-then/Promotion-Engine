
from datetime import datetime, timezone
from unittest.mock import Mock

import pytest

from app.domain.cart import Cart, CartLine
from app.domain.money import Money
from app.domain.promotion import PercentageDiscount
from app.engine.eligibility import EligibilityContext
from app.repositories.rule_version_store import RuleVersion
from app.services.postgres_versioned_pricing_service import (
    PostgresVersionedPricingService,
)


def make_rule(rule_id: str, discount_basis_points: int):
    return PercentageDiscount(
        rule_id=rule_id,
        type="percentage",
        priority=10,
        exclusivity_group=None,
        stackable=False,
        branch_ids=[],
        valid_from="2026-01-01T00:00:00Z",
        valid_until="2027-01-01T00:00:00Z",
        discount_basis_points=discount_basis_points,
        target_type="product",
        target_ids=["PRODUCT-001"],
    )


def make_cart():
    return Cart(
        cart_id="CART-001",
        customer_id="CUSTOMER-001",
        branch_id="BRANCH-001",
        lines=(
            CartLine(
                line_id="LINE-001",
                product_id="PRODUCT-001",
                category_id="CATEGORY-001",
                unit_price=Money(10000),
                quantity=1,
            ),
        ),
    )


@pytest.fixture
def context():
    return EligibilityContext(
        now=datetime(2026, 12, 8, 10, 0, 0, tzinfo=timezone.utc),
    )


@pytest.fixture
def service():
    return PostgresVersionedPricingService(
        rule_store=Mock(),
    )


def test_refresh_active_snapshot_loads_database_version(service):
    service.rule_store.get_active_version.return_value = (
        2,
        (make_rule("RULE-002", 2000),),
    )

    version = service.refresh_active_snapshot(Mock())

    assert version == 2
    assert service.get_active_version() == 2
    assert service.get_cached_versions() == (2,)


def test_current_quote_uses_cached_active_snapshot(service, context):
    service.rule_store.get_active_version.return_value = (
        1,
        (make_rule("RULE-001", 1000),),
    )

    service.refresh_active_snapshot(Mock())

    quote = service.calculate_current_quote(make_cart(), context)

    assert quote.rule_version == 1
    assert quote.total_discount_minor == 1000

    service.rule_store.get_active_version.assert_called_once()


def test_replay_uses_requested_historical_version(service, context):
    service.rule_store.get_version.return_value = (
        make_rule("RULE-OLD", 1000),
    )

    quote = service.replay_quote(
        db=Mock(),
        cart=make_cart(),
        context=context,
        rule_version=5,
    )

    assert quote.rule_version == 5
    assert quote.total_discount_minor == 1000

    service.rule_store.get_version.assert_called_once()


def test_cached_historical_replay_does_not_query_database(
    service,
    context,
):
    service._snapshots[3] = RuleVersion(
        version=3,
        rules=(make_rule("RULE-003", 3000),),
    )

    quote = service.replay_quote(
        db=Mock(),
        cart=make_cart(),
        context=context,
        rule_version=3,
    )

    assert quote.rule_version == 3
    assert quote.total_discount_minor == 3000

    service.rule_store.get_version.assert_not_called()


def test_current_quote_fails_without_loaded_snapshot(service, context):
    with pytest.raises(
        RuntimeError,
        match="No active rule snapshot loaded",
    ):
        service.calculate_current_quote(make_cart(), context)
