
import logging

from sqlalchemy.orm import Session

from app.domain.promotion import PromotionRule
from app.repositories.postgres_rule_version_store import (
    PostgresRuleVersionStore,
)
from app.services.postgres_versioned_pricing_service import (
    PostgresVersionedPricingService,
)

logger = logging.getLogger(__name__)


class RulePublishingService:
    CHANNEL = "promotion:rule-version:published"

    def __init__(
        self,
        rule_store: PostgresRuleVersionStore,
        pricing_service: PostgresVersionedPricingService,
        redis_client=None,
    ):
        self.rule_store = rule_store
        self.pricing_service = pricing_service
        self.redis_client = redis_client

    def publish(
        self,
        db: Session,
        rules: list[PromotionRule],
    ) -> int:
        # PostgreSQL commits the immutable snapshot and active pointer.
        version = self.rule_store.publish(
            db=db,
            rules=rules,
        )

        # Refresh this application instance after the commit.
        active_version = self.pricing_service.refresh_active_snapshot(db)

        if active_version != version:
            raise RuntimeError(
                "Local cache is older than the published version"
            )

        # Notify other application instances.
        # Periodic polling is the fallback if Redis is unavailable.
        if self.redis_client is not None:
            try:
                self.redis_client.publish(
                    self.CHANNEL,
                    str(version),
                )
            except Exception:
                logger.exception(
                    "Version %s was committed, but Redis notification failed. "
                    "Other replicas will recover through periodic polling.",
                    version,
                )

        return version
