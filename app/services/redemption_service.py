
from datetime import datetime, timedelta, timezone
from uuid import uuid4

from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from app.db.models import (
    QuoteModel,
    RedemptionModel,
    RuleVersionModel,
)


class RedemptionError(Exception):
    pass


class QuoteNotFoundError(RedemptionError):
    pass


class PromotionNotAppliedError(RedemptionError):
    pass


class CustomerLimitReachedError(RedemptionError):
    pass


class IdempotencyConflictError(RedemptionError):
    pass


class ReservationNotFoundError(RedemptionError):
    pass


class ReservationExpiredError(RedemptionError):
    pass


class RedemptionService:
    def __init__(self, reservation_minutes: int = 15):
        if reservation_minutes <= 0:
            raise ValueError("reservation_minutes must be positive")

        self.reservation_minutes = reservation_minutes

    @staticmethod
    def _validate_now(now: datetime | None) -> datetime:
        current_time = now or datetime.now(timezone.utc)

        if (
            current_time.tzinfo is None
            or current_time.utcoffset() is None
        ):
            raise ValueError("now must be timezone-aware")

        return current_time

    @staticmethod
    def _acquire_customer_rule_lock(
        db: Session,
        customer_id: str,
        rule_id: str,
    ) -> None:
        lock_key = f"{customer_id}:{rule_id}"

        db.execute(
            text(
                """
                SELECT pg_advisory_xact_lock(
                    hashtextextended(:lock_key, 0)
                )
                """
            ),
            {"lock_key": lock_key},
        )

    @staticmethod
    def _get_applied_promotion(
        quote: QuoteModel,
        rule_id: str,
    ) -> dict | None:
        trace = quote.quote_result.get("trace", {})
        applied = trace.get("applied_promotions", [])

        for promotion in applied:
            if promotion.get("rule_id") == rule_id:
                return promotion

        return None

    @staticmethod
    def _get_rule(
        db: Session,
        quote: QuoteModel,
        rule_id: str,
    ) -> dict | None:
        version = db.get(RuleVersionModel, quote.rule_version)

        if version is None:
            raise RedemptionError(
                "The quote's rule version could not be found"
            )

        for rule in version.rules:
            if rule.get("rule_id") == rule_id:
                return rule

        return None

    def reserve(
        self,
        db: Session,
        quote_id: str,
        rule_id: str,
        idempotency_key: str,
        now: datetime | None = None,
    ) -> RedemptionModel:
        if not idempotency_key or len(idempotency_key) > 150:
            raise ValueError("Invalid idempotency key")

        if not rule_id or len(rule_id) > 100:
            raise ValueError("Invalid rule_id")

        current_time = self._validate_now(now)

        try:
            quote = db.get(QuoteModel, quote_id)

            if quote is None:
                raise QuoteNotFoundError("Quote does not exist")

            self._acquire_customer_rule_lock(
                db,
                quote.customer_id,
                rule_id,
            )

            # Return an existing reservation for a genuine retry.
            existing = db.execute(
                select(RedemptionModel).where(
                    RedemptionModel.idempotency_key == idempotency_key
                )
            ).scalar_one_or_none()

            if existing is not None:
                if (
                    existing.customer_id != quote.customer_id
                    or existing.rule_id != rule_id
                    or existing.quote_id != quote_id
                ):
                    raise IdempotencyConflictError(
                        "Idempotency key was used for another request"
                    )

                db.commit()
                return existing

            applied_promotion = self._get_applied_promotion(
                quote,
                rule_id,
            )

            if applied_promotion is None:
                raise PromotionNotAppliedError(
                    "Promotion was not applied to this quote"
                )

            rule = self._get_rule(db, quote, rule_id)

            if rule is None:
                raise PromotionNotAppliedError(
                    "Promotion is absent from the quote's rule version"
                )

            customer_limit = rule.get("customer_limit")

            # Expire abandoned reservations before checking the limit.
            db.execute(
                text(
                    """
                    UPDATE redemptions
                    SET status = 'expired'
                    WHERE customer_id = :customer_id
                      AND rule_id = :rule_id
                      AND status = 'reserved'
                      AND expires_at <= :now
                    """
                ),
                {
                    "customer_id": quote.customer_id,
                    "rule_id": rule_id,
                    "now": current_time,
                },
            )

            if customer_limit is not None:
                max_redemptions = customer_limit["max_redemptions"]
                cooldown_days = customer_limit["cooldown_days"]

                if max_redemptions <= 0 or cooldown_days < 0:
                    raise RedemptionError(
                        "Invalid customer-limit configuration"
                    )

                active_reservation = db.execute(
                    select(RedemptionModel.redemption_id)
                    .where(
                        RedemptionModel.customer_id == quote.customer_id,
                        RedemptionModel.rule_id == rule_id,
                        RedemptionModel.status == "reserved",
                        RedemptionModel.expires_at > current_time,
                    )
                    .limit(1)
                ).first()

                if active_reservation is not None:
                    raise CustomerLimitReachedError(
                        "Customer already has an active reservation"
                    )

                if cooldown_days > 0:
                    cooldown_start = current_time - timedelta(
                        days=cooldown_days
                    )

                    redeemed_count = db.execute(
                        select(func.count())
                        .select_from(RedemptionModel)
                        .where(
                            RedemptionModel.customer_id == quote.customer_id,
                            RedemptionModel.rule_id == rule_id,
                            RedemptionModel.status == "redeemed",
                            RedemptionModel.redeemed_at >= cooldown_start,
                        )
                    ).scalar_one()

                    if redeemed_count >= max_redemptions:
                        raise CustomerLimitReachedError(
                            "Customer redemption limit reached"
                        )

            reservation = RedemptionModel(
                redemption_id=str(uuid4()),
                customer_id=quote.customer_id,
                rule_id=rule_id,
                quote_id=quote.quote_id,
                branch_id=quote.branch_id,
                idempotency_key=idempotency_key,
                status="reserved",
                reserved_at=current_time,
                expires_at=current_time + timedelta(
                    minutes=self.reservation_minutes
                ),
            )

            db.add(reservation)
            db.flush()
            db.commit()
            db.refresh(reservation)

            return reservation

        except Exception:
            db.rollback()
            raise

    def confirm(
        self,
        db: Session,
        redemption_id: str,
        now: datetime | None = None,
    ) -> RedemptionModel:
        current_time = self._validate_now(now)

        try:
            reservation = db.get(RedemptionModel, redemption_id)

            if reservation is None:
                raise ReservationNotFoundError(
                    "Reservation does not exist"
                )

            self._acquire_customer_rule_lock(
                db,
                reservation.customer_id,
                reservation.rule_id,
            )

            # Re-read after acquiring the lock.
            reservation = db.get(RedemptionModel, redemption_id)

            if reservation.status == "redeemed":
                db.commit()
                return reservation

            if reservation.status != "reserved":
                raise RedemptionError(
                    f"Cannot confirm reservation with status "
                    f"'{reservation.status}'"
                )

            if reservation.expires_at <= current_time:
                reservation.status = "expired"
                db.commit()
                raise ReservationExpiredError(
                    "Reservation has expired"
                )

            reservation.status = "redeemed"
            reservation.redeemed_at = current_time

            db.commit()
            db.refresh(reservation)

            return reservation

        except ReservationExpiredError:
            raise
        except Exception:
            db.rollback()
            raise

    def release(
        self,
        db: Session,
        redemption_id: str,
        now: datetime | None = None,
    ) -> RedemptionModel:
        self._validate_now(now)

        try:
            reservation = db.get(RedemptionModel, redemption_id)

            if reservation is None:
                raise ReservationNotFoundError(
                    "Reservation does not exist"
                )

            self._acquire_customer_rule_lock(
                db,
                reservation.customer_id,
                reservation.rule_id,
            )

            reservation = db.get(RedemptionModel, redemption_id)

            if reservation.status == "released":
                db.commit()
                return reservation

            if reservation.status != "reserved":
                raise RedemptionError(
                    f"Cannot release reservation with status "
                    f"'{reservation.status}'"
                )

            reservation.status = "released"

            db.commit()
            db.refresh(reservation)

            return reservation

        except Exception:
            db.rollback()
            raise
