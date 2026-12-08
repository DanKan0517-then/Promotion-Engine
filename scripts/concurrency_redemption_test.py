from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta, timezone
from threading import Barrier
from uuid import uuid4

from sqlalchemy import delete, func

from app.db.models import (
    QuoteModel,
    RedemptionModel,
    RuleVersionModel,
)
from app.db.session import SessionLocal
from app.services.redemption_service import (
    CustomerLimitReachedError,
    RedemptionService,
)

CUSTOMER_ID = f"concurrency-customer-{uuid4()}"
BRANCH_ID = "branch-4"
RULE_ID = "once-per-30-days"
QUOTE_ID = str(uuid4())
NOW = datetime.now(timezone.utc)

service = RedemptionService(reservation_minutes=15)


def seed_database():
    db = SessionLocal()

    try:
        version = (
            db.query(func.max(RuleVersionModel.version)).scalar() or 0
        ) + 1

        rule = {
            "rule_id": RULE_ID,
            "type": "fixed",
            "priority": 10,
            "stackable": False,
            "exclusivity_group": None,
            "branch_ids": [],
            "valid_from": None,
            "valid_until": None,
            "discount_minor": 500,
            "target_type": "product",
            "target_ids": ["test-product"],
            "customer_limit": {
                "max_redemptions": 1,
                "cooldown_days": 30,
            },
        }

        db.add(
            RuleVersionModel(
                version=version,
                rules=[rule],
            )
        )
        db.flush()  # version row must exist before the quote FK insert

        db.add(
            QuoteModel(
                quote_id=QUOTE_ID,
                cart_id=str(uuid4()),
                customer_id=CUSTOMER_ID,
                branch_id=BRANCH_ID,
                rule_version=version,
                cart={"lines": []},
                eligibility_context={},
                quote_result={
                    "trace": {
                        "applied_promotions": [
                            {
                                "rule_id": RULE_ID,
                                "units": ["test-product#1"],
                                "saving_minor": 500,
                            }
                        ]
                    }
                },
            )
        )

        db.commit()
        print(f"Created test quote: {QUOTE_ID}")
        print(f"Using rule version: {version}")

    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


def attempt_redemption(index, barrier):
    db = SessionLocal()

    try:
        barrier.wait(timeout=30)

        service.reserve(
            db=db,
            quote_id=QUOTE_ID,
            rule_id=RULE_ID,
            idempotency_key=f"concurrency-test-{uuid4()}-{index}",
            now=NOW,
        )

        return "SUCCESS"

    except CustomerLimitReachedError:
        return "LIMIT_REJECTED"

    except Exception as exc:
        return f"ERROR: {type(exc).__name__}: {exc}"

    finally:
        db.close()


def cleanup():
    db = SessionLocal()

    try:
        db.execute(
            delete(RedemptionModel).where(
                RedemptionModel.quote_id == QUOTE_ID
            )
        )

        db.execute(
            delete(QuoteModel).where(
                QuoteModel.quote_id == QUOTE_ID
            )
        )

        db.commit()

    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


def main():
    seed_database()

    barrier = Barrier(200)
    results = []

    try:
        with ThreadPoolExecutor(max_workers=200) as executor:
            futures = [
                executor.submit(attempt_redemption, i, barrier)
                for i in range(200)
            ]

            for future in as_completed(futures):
                results.append(future.result())

        success_count = results.count("SUCCESS")
        rejected_count = results.count("LIMIT_REJECTED")
        errors = [r for r in results if r.startswith("ERROR:")]

        print("\n========== CONCURRENCY TEST ==========")
        print(f"Total requests:       {len(results)}")
        print(f"Successful:           {success_count}")
        print(f"Limit rejected:       {rejected_count}")
        print(f"Unexpected errors:    {len(errors)}")

        if errors:
            print("\nUnexpected errors:")
            for error in errors[:10]:
                print(error)

        if success_count == 1 and rejected_count == 199 and not errors:
            print("\nPASS: Exactly one redemption succeeded.")
        else:
            print("\nFAIL: Concurrency requirement not satisfied.")

        assert success_count == 1
        assert rejected_count == 199
        assert not errors

    finally:
        cleanup()


if __name__ == "__main__":
    main()
