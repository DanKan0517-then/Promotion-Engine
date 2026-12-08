
from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.domain.cart import Cart, CartLine
from app.domain.money import Money
from app.domain.promotion import PromotionRule
from app.engine.eligibility import EligibilityContext


class CartLineRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    line_id: str = Field(min_length=1, max_length=100)
    product_id: str = Field(min_length=1, max_length=100)
    category_id: str = Field(min_length=1, max_length=100)
    unit_price_minor: int = Field(ge=0)
    quantity: int = Field(gt=0)

    def to_domain(self) -> CartLine:
        return CartLine(
            line_id=self.line_id,
            product_id=self.product_id,
            category_id=self.category_id,
            unit_price=Money(self.unit_price_minor),
            quantity=self.quantity,
        )


class CartRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    cart_id: str = Field(min_length=1, max_length=100)
    customer_id: str = Field(min_length=1, max_length=100)
    branch_id: str = Field(min_length=1, max_length=100)
    lines: list[CartLineRequest] = Field(min_length=1, max_length=30)

    def to_domain(self) -> Cart:
        return Cart(
            cart_id=self.cart_id,
            customer_id=self.customer_id,
            branch_id=self.branch_id,
            lines=tuple(line.to_domain() for line in self.lines),
        )


class EligibilityContextRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    now: datetime
    completed_visits_this_month: int = Field(default=0, ge=0)
    redemptions_in_cooldown_window: int = Field(default=0, ge=0)

    @field_validator("now")
    @classmethod
    def require_timezone(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError(
                "The eligibility timestamp must include a timezone"
            )
        return value

    def to_domain(self) -> EligibilityContext:
        return EligibilityContext(
            now=self.now,
            completed_visits_this_month=self.completed_visits_this_month,
            redemptions_in_cooldown_window=(
                self.redemptions_in_cooldown_window
            ),
        )


class QuoteCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    cart: CartRequest
    eligibility_context: EligibilityContextRequest


class RulePublishRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    rules: list[PromotionRule] = Field(max_length=500)


class SimulationRequest(BaseModel):
    """Reprice historical quotes under a draft rule set (read-only)."""

    model_config = ConfigDict(extra="forbid")

    rules: list[PromotionRule] = Field(max_length=500)
    since: datetime | None = None
    limit: int = Field(default=1000, ge=1, le=10000)


class QuoteLineResponse(BaseModel):
    line_id: str
    subtotal_minor: int
    discount_minor: int
    final_total_minor: int


class PricingResultResponse(BaseModel):
    cart_id: str
    rule_version: int
    original_total_minor: int
    total_discount_minor: int
    final_total_minor: int
    lines: list[QuoteLineResponse]
    trace: dict[str, Any]


class QuoteResponse(BaseModel):
    quote_id: str
    cart_id: str
    customer_id: str
    branch_id: str
    rule_version: int
    result: PricingResultResponse
    created_at: datetime


class RedemptionCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    quote_id: str = Field(min_length=1, max_length=36)
    rule_id: str = Field(min_length=1, max_length=100)
    idempotency_key: str = Field(min_length=1, max_length=150)


class RedemptionActionResponse(BaseModel):
    redemption_id: str
    customer_id: str
    rule_id: str
    quote_id: str
    branch_id: str
    idempotency_key: str
    status: str
    reserved_at: datetime
    expires_at: datetime
    redeemed_at: datetime | None
