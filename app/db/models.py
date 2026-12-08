
from datetime import datetime
from typing import Any

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    SmallInteger,
    String,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class RuleVersionModel(Base):
    __tablename__ = "rule_versions"

    version: Mapped[int] = mapped_column(
        Integer,
        primary_key=True,
        autoincrement=False,
    )

    rules: Mapped[list] = mapped_column(
        JSONB,
        nullable=False,
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )


class ActiveRuleVersionModel(Base):
    __tablename__ = "active_rule_version"

    id: Mapped[int] = mapped_column(
        SmallInteger,
        primary_key=True,
        default=1,
    )

    version: Mapped[int] = mapped_column(
        ForeignKey("rule_versions.version"),
        nullable=False,
    )

    __table_args__ = (
        CheckConstraint(
            "id = 1",
            name="ck_active_rule_version_singleton",
        ),
    )


class QuoteModel(Base):
    __tablename__ = "quotes"

    quote_id: Mapped[str] = mapped_column(
        String(36),
        primary_key=True,
    )

    cart_id: Mapped[str] = mapped_column(
        String(100),
        nullable=False,
    )

    customer_id: Mapped[str] = mapped_column(
        String(100),
        nullable=False,
    )

    branch_id: Mapped[str] = mapped_column(
        String(100),
        nullable=False,
    )

    rule_version: Mapped[int] = mapped_column(
        ForeignKey("rule_versions.version"),
        nullable=False,
    )

    cart: Mapped[dict[str, Any]] = mapped_column(
        JSONB,
        nullable=False,
    )

    eligibility_context: Mapped[dict[str, Any]] = mapped_column(
        JSONB,
        nullable=False,
    )

    quote_result: Mapped[dict[str, Any]] = mapped_column(
        JSONB,
        nullable=False,
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )

    __table_args__ = (
        Index(
            "ix_quotes_customer_created_at",
            "customer_id",
            "created_at",
        ),
        Index(
            "ix_quotes_branch_created_at",
            "branch_id",
            "created_at",
        ),
    )


class RedemptionModel(Base):
    __tablename__ = "redemptions"

    redemption_id: Mapped[str] = mapped_column(
        String(36),
        primary_key=True,
    )

    customer_id: Mapped[str] = mapped_column(
        String(100),
        nullable=False,
    )

    rule_id: Mapped[str] = mapped_column(
        String(100),
        nullable=False,
    )

    quote_id: Mapped[str] = mapped_column(
        ForeignKey("quotes.quote_id"),
        nullable=False,
    )

    branch_id: Mapped[str] = mapped_column(
        String(100),
        nullable=False,
    )

    idempotency_key: Mapped[str] = mapped_column(
        String(150),
        nullable=False,
    )

    status: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        default="reserved",
    )

    reserved_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )

    expires_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
    )

    redeemed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )

    __table_args__ = (
        UniqueConstraint(
            "idempotency_key",
            name="uq_redemptions_idempotency_key",
        ),
        CheckConstraint(
            "status IN ('reserved', 'redeemed', 'expired', 'released')",
            name="ck_redemptions_status",
        ),
        CheckConstraint(
            "expires_at > reserved_at",
            name="ck_redemptions_expiry",
        ),
        Index(
            "ix_redemptions_customer_rule_status",
            "customer_id",
            "rule_id",
            "status",
        ),
        Index(
            "ix_redemptions_customer_rule_redeemed_at",
            "customer_id",
            "rule_id",
            "redeemed_at",
        ),
    )


class ReturnRecordModel(Base):
    __tablename__ = "return_records"

    __table_args__ = (
        CheckConstraint("quantity > 0", name="ck_return_quantity_positive"),
        CheckConstraint(
            "refund_amount_minor >= 0", name="ck_return_refund_nonnegative"
        ),
        CheckConstraint(
            "refunded_discount_minor >= 0", name="ck_return_discount_nonnegative"
        ),
        UniqueConstraint("idempotency_key", name="uq_return_idempotency_key"),
    )

    return_id: Mapped[str] = mapped_column(String(36), primary_key=True)
    quote_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("quotes.quote_id"), nullable=False
    )
    line_id: Mapped[str] = mapped_column(String(100), nullable=False)
    customer_id: Mapped[str] = mapped_column(String(100), nullable=False)
    branch_id: Mapped[str] = mapped_column(String(100), nullable=False)
    quantity: Mapped[int] = mapped_column(Integer, nullable=False)
    refund_amount_minor: Mapped[int] = mapped_column(BigInteger, nullable=False)
    refunded_discount_minor: Mapped[int] = mapped_column(BigInteger, nullable=False)
    idempotency_key: Mapped[str] = mapped_column(String(150), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
