
from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Integer, SmallInteger, func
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
        CheckConstraint("id = 1", name="ck_active_rule_version_singleton"),
    )
