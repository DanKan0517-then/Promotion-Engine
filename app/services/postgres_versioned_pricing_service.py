
from threading import RLock

from sqlalchemy.orm import Session

from app.domain.cart import Cart
from app.engine.eligibility import EligibilityContext
from app.repositories.postgres_rule_version_store import (
    PostgresRuleVersionStore,
)
from app.repositories.rule_version_store import RuleVersion
from app.services.pricing_service import (
    PricingQuote,
    calculate_quote,
)


class PostgresVersionedPricingService:
    """PostgreSQL-backed rule versions with an in-memory snapshot cache."""

    def __init__(self, rule_store: PostgresRuleVersionStore):
        self.rule_store = rule_store
        self._snapshots: dict[int, RuleVersion] = {}
        self._active_version: int | None = None
        self._lock = RLock()

    def refresh_active_snapshot(self, db: Session) -> int:
        """Load the database's active snapshot without downgrading the cache."""
        version, rules = self.rule_store.get_active_version(db)

        snapshot = RuleVersion(
            version=version,
            rules=tuple(rules),
        )

        with self._lock:
            self._snapshots[version] = snapshot

            if (
                self._active_version is None
                or version > self._active_version
            ):
                self._active_version = version

            return self._active_version

    def calculate_current_quote(
        self,
        cart: Cart,
        context: EligibilityContext,
    ) -> PricingQuote:
        """Calculate using memory only. No database access."""
        with self._lock:
            if self._active_version is None:
                raise RuntimeError(
                    "No active rule snapshot loaded. "
                    "Call refresh_active_snapshot() first."
                )

            snapshot = self._snapshots[self._active_version]

        return calculate_quote(
            cart=cart,
            rules=list(snapshot.rules),
            context=context,
            rule_version=snapshot.version,
        )

    def replay_quote(
        self,
        db: Session,
        cart: Cart,
        context: EligibilityContext,
        rule_version: int,
    ) -> PricingQuote:
        """Replay using the exact historical rule version."""
        with self._lock:
            snapshot = self._snapshots.get(rule_version)

        if snapshot is None:
            rules = self.rule_store.get_version(db, rule_version)
            loaded = RuleVersion(
                version=rule_version,
                rules=tuple(rules),
            )

            with self._lock:
                snapshot = self._snapshots.setdefault(
                    rule_version,
                    loaded,
                )

        return calculate_quote(
            cart=cart,
            rules=list(snapshot.rules),
            context=context,
            rule_version=snapshot.version,
        )

    def get_cached_versions(self) -> tuple[int, ...]:
        with self._lock:
            return tuple(sorted(self._snapshots))

    def get_active_version(self) -> int | None:
        with self._lock:
            return self._active_version
