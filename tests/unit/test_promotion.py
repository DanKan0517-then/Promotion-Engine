
from datetime import datetime, timedelta, timezone

import pytest
from pydantic import TypeAdapter, ValidationError

from app.domain.promotion import (
    PromotionRule,
    PercentageDiscount,
    FixedDiscount,
    BuyXGetY,
    BundlePrice,
    SpendThreshold,
    NthMonthlyVisit,
    CustomerLimit,
    DiscountBenefit,
)


NOW = datetime.now(timezone.utc)


def common_fields(rule_id="PROMO-1"):
    return {
        "rule_id": rule_id,
        "priority": 1,
        "valid_from": NOW,
        "valid_until": NOW + timedelta(days=30),
    }


def test_percentage_discount_creation():
    rule = PercentageDiscount(
        **common_fields(),
        discount_basis_points=1000,
        target_type="category",
        target_ids=("FOOD",),
    )

    assert rule.discount_basis_points == 1000
    assert rule.type == "percentage"


def test_percentage_discount_rejects_more_than_100_percent():
    with pytest.raises(ValidationError):
        PercentageDiscount(
            **common_fields(),
            discount_basis_points=10001,
            target_type="category",
            target_ids=("FOOD",),
        )


def test_fixed_discount_creation():
    rule = FixedDiscount(
        **common_fields(),
        discount_minor=5000,
        target_type="product",
        target_ids=("BURGER",),
    )

    assert rule.discount_minor == 5000


def test_buy_x_get_y_creation():
    rule = BuyXGetY(
        **common_fields(),
        buy_quantity=2,
        get_quantity=1,
        buy_product_ids=("BURGER",),
        get_product_ids=("BURGER",),
    )

    assert rule.buy_quantity == 2
    assert rule.get_quantity == 1


def test_bundle_price_creation():
    rule = BundlePrice(
        **common_fields(),
        product_ids=("BURGER", "COKE"),
        bundle_price_minor=18000,
    )

    assert rule.bundle_price_minor == 18000


def test_spend_threshold_creation():
    rule = SpendThreshold(
        **common_fields(),
        minimum_spend_minor=50000,
        benefit=DiscountBenefit(
            kind="percentage",
            value=1000,
        ),
    )

    assert rule.minimum_spend_minor == 50000


def test_nth_monthly_visit_creation():
    rule = NthMonthlyVisit(
        **common_fields(),
        visit_number=5,
        benefit=DiscountBenefit(
            kind="fixed",
            value=2000,
        ),
    )

    assert rule.visit_number == 5


def test_customer_cooldown_creation():
    limit = CustomerLimit(
        max_redemptions=1,
        cooldown_days=30,
    )

    assert limit.max_redemptions == 1
    assert limit.cooldown_days == 30


def test_promotion_json_discriminator():
    rule_data = {
        **common_fields(),
        "type": "percentage",
        "discount_basis_points": 1500,
        "target_type": "product",
        "target_ids": ["BURGER"],
    }

    adapter = TypeAdapter(PromotionRule)
    rule = adapter.validate_python(rule_data)

    assert isinstance(rule, PercentageDiscount)


def test_invalid_promotion_validity_period():
    with pytest.raises(ValidationError):
        PercentageDiscount(
            rule_id="PROMO-2",
            discount_basis_points=1000,
            target_type="product",
            target_ids=("BURGER",),
            valid_from=NOW,
            valid_until=NOW,
        )
