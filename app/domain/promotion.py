
from datetime import datetime
from typing import Annotated, Literal, Union

from pydantic import BaseModel, ConfigDict, Field, model_validator


class PromotionBase(BaseModel):
    """Fields shared by every promotion rule."""

    model_config = ConfigDict(frozen=True)

    rule_id: str
    type: str
    priority: int = 0

    # Promotions in the same exclusive group compete with each other.
    exclusivity_group: str | None = None

    # Whether this promotion can be combined with other promotions.
    stackable: bool = False

    # Optional branch restrictions. Empty means all branches.
    branch_ids: tuple[str, ...] = ()

    # Promotion validity period.
    valid_from: datetime
    valid_until: datetime

    @model_validator(mode="after")
    def validate_rule(self):
        if not self.rule_id.strip():
            raise ValueError("Rule ID cannot be empty")

        if self.valid_until <= self.valid_from:
            raise ValueError("valid_until must be after valid_from")

        return self


class CustomerLimit(BaseModel):
    """Customer-specific redemption restrictions."""

    model_config = ConfigDict(frozen=True)

    max_redemptions: int | None = None
    cooldown_days: int | None = None

    @model_validator(mode="after")
    def validate_limits(self):
        if self.max_redemptions is not None and self.max_redemptions <= 0:
            raise ValueError("max_redemptions must be positive")

        if self.cooldown_days is not None and self.cooldown_days <= 0:
            raise ValueError("cooldown_days must be positive")

        return self


class PercentageDiscount(PromotionBase):
    type: Literal["percentage"] = "percentage"

    # 1000 basis points = 10%.
    discount_basis_points: int

    # Optional maximum discount in paise.
    max_discount_minor: int | None = None

    target_type: Literal["product", "category"]
    target_ids: tuple[str, ...]

    customer_limit: CustomerLimit | None = None

    @model_validator(mode="after")
    def validate_discount(self):
        if not 0 < self.discount_basis_points <= 10000:
            raise ValueError("Discount must be between 1 and 10000 basis points")

        if self.max_discount_minor is not None and self.max_discount_minor < 0:
            raise ValueError("Maximum discount cannot be negative")

        if not self.target_ids:
            raise ValueError("At least one target ID is required")

        return self


class FixedDiscount(PromotionBase):
    type: Literal["fixed"] = "fixed"

    # Amount stored in paise.
    discount_minor: int

    target_type: Literal["product", "category"]
    target_ids: tuple[str, ...]

    customer_limit: CustomerLimit | None = None

    @model_validator(mode="after")
    def validate_discount(self):
        if self.discount_minor <= 0:
            raise ValueError("Discount must be positive")

        if not self.target_ids:
            raise ValueError("At least one target ID is required")

        return self


class BuyXGetY(PromotionBase):
    type: Literal["buy_x_get_y"] = "buy_x_get_y"

    buy_quantity: int
    get_quantity: int

    buy_product_ids: tuple[str, ...] = ()
    buy_category_ids: tuple[str, ...] = ()

    get_product_ids: tuple[str, ...] = ()
    get_category_ids: tuple[str, ...] = ()

    customer_limit: CustomerLimit | None = None

    @model_validator(mode="after")
    def validate_quantities(self):
        if self.buy_quantity <= 0 or self.get_quantity <= 0:
            raise ValueError("Buy and get quantities must be positive")

        if not (self.buy_product_ids or self.buy_category_ids):
            raise ValueError("Buy conditions must specify products or categories")

        if not (self.get_product_ids or self.get_category_ids):
            raise ValueError("Get conditions must specify products or categories")

        return self


class BundlePrice(PromotionBase):
    type: Literal["bundle_price"] = "bundle_price"

    # Products/categories that form the bundle.
    product_ids: tuple[str, ...] = ()
    category_ids: tuple[str, ...] = ()

    # Total bundle price in paise.
    bundle_price_minor: int

    customer_limit: CustomerLimit | None = None

    @model_validator(mode="after")
    def validate_bundle(self):
        if not (self.product_ids or self.category_ids):
            raise ValueError("Bundle must specify products or categories")

        if self.bundle_price_minor < 0:
            raise ValueError("Bundle price cannot be negative")

        return self


class DiscountBenefit(BaseModel):
    """Discount applied by threshold and visit-based promotions."""

    model_config = ConfigDict(frozen=True)

    kind: Literal["percentage", "fixed"]
    value: int

    def validate_value(self):
        if self.value <= 0:
            raise ValueError("Benefit value must be positive")


class SpendThreshold(PromotionBase):
    type: Literal["spend_threshold"] = "spend_threshold"

    minimum_spend_minor: int
    benefit: DiscountBenefit

    customer_limit: CustomerLimit | None = None

    @model_validator(mode="after")
    def validate_threshold(self):
        if self.minimum_spend_minor <= 0:
            raise ValueError("Minimum spend must be positive")

        if self.benefit.kind == "percentage" and self.benefit.value > 10000:
            raise ValueError("Percentage benefit cannot exceed 10000 basis points")

        if self.benefit.value <= 0:
            raise ValueError("Benefit value must be positive")

        return self


class NthMonthlyVisit(PromotionBase):
    type: Literal["nth_monthly_visit"] = "nth_monthly_visit"

    visit_number: int
    benefit: DiscountBenefit

    customer_limit: CustomerLimit | None = None

    @model_validator(mode="after")
    def validate_visit(self):
        if self.visit_number <= 0:
            raise ValueError("Visit number must be positive")

        if self.benefit.kind == "percentage" and self.benefit.value > 10000:
            raise ValueError("Percentage benefit cannot exceed 10000 basis points")

        if self.benefit.value <= 0:
            raise ValueError("Benefit value must be positive")

        return self


PromotionRule = Annotated[
    Union[
        PercentageDiscount,
        FixedDiscount,
        BuyXGetY,
        BundlePrice,
        SpendThreshold,
        NthMonthlyVisit,
    ],
    Field(discriminator="type"),
]
