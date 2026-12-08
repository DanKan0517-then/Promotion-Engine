
from sqlalchemy import select, text
from sqlalchemy.orm import Session
from pydantic import TypeAdapter

from app.db.models import RuleVersionModel, ActiveRuleVersionModel
from app.domain.promotion import PromotionRule


# PromotionRule is a discriminated union, so use TypeAdapter.
promotion_rule_adapter = TypeAdapter(PromotionRule)


class PostgresRuleVersionStore:
    """
    Persistent promotion rule version storage.

    Features:
    - Immutable historical rule snapshots.
    - Atomic active-version switching.
    - Safe concurrent publishing using PostgreSQL advisory locks.
    """

    ADVISORY_LOCK_CLASS = 73421
    ADVISORY_LOCK_ID = 1

    def publish(
        self,
        db: Session,
        rules: list[PromotionRule],
    ) -> int:

        # Validate unique rule IDs.
        rule_ids = [rule.rule_id for rule in rules]

        if len(rule_ids) != len(set(rule_ids)):
            raise ValueError("Duplicate promotion rule IDs")

        # Serialize Pydantic rules into JSON-compatible dictionaries.
        serialized_rules = [
            rule.model_dump(mode="json")
            for rule in rules
        ]

        try:
            # Serialize concurrent publishers across application instances.
            db.execute(
                text(
                    "SELECT pg_advisory_xact_lock(:lock_class, :lock_id)"
                ),
                {
                    "lock_class": self.ADVISORY_LOCK_CLASS,
                    "lock_id": self.ADVISORY_LOCK_ID,
                },
            )

            # Find the latest published version.
            latest_version = db.execute(
                select(RuleVersionModel.version)
                .order_by(RuleVersionModel.version.desc())
                .limit(1)
            ).scalar_one_or_none()

            next_version = (latest_version or 0) + 1

            # Insert immutable snapshot.
            snapshot = RuleVersionModel(
                version=next_version,
                rules=serialized_rules,
            )

            db.add(snapshot)
            db.flush()

            # Update the active version pointer.
            active = db.get(ActiveRuleVersionModel, 1)

            if active is None:
                active = ActiveRuleVersionModel(
                    id=1,
                    version=next_version,
                )
                db.add(active)
            else:
                active.version = next_version

            # Snapshot and active pointer commit together.
            db.commit()

            return next_version

        except Exception:
            db.rollback()
            raise

    def get_version(
        self,
        db: Session,
        version: int,
    ) -> tuple[PromotionRule, ...]:

        snapshot = db.get(RuleVersionModel, version)

        if snapshot is None:
            raise KeyError(
                f"Rule version {version} does not exist"
            )

        return tuple(
            promotion_rule_adapter.validate_python(rule)
            for rule in snapshot.rules
        )

    def get_active_version(
        self,
        db: Session,
    ) -> tuple[int, tuple[PromotionRule, ...]]:

        statement = (
            select(
                ActiveRuleVersionModel.version,
                RuleVersionModel.rules,
            )
            .join(
                RuleVersionModel,
                ActiveRuleVersionModel.version
                == RuleVersionModel.version,
            )
            .where(ActiveRuleVersionModel.id == 1)
        )

        result = db.execute(statement).one_or_none()

        if result is None:
            raise RuntimeError(
                "No rule version has been published"
            )

        version, serialized_rules = result

        rules = tuple(
            promotion_rule_adapter.validate_python(rule)
            for rule in serialized_rules
        )

        return version, rules
