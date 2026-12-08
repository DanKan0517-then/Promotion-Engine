
from dataclasses import asdict
from uuid import uuid4

from sqlalchemy.orm import Session

from app.db.models import QuoteModel
from app.domain.cart import Cart
from app.engine.eligibility import EligibilityContext
from app.services.pricing_service import PricingQuote


class QuoteRepository:
    """Persists and retrieves calculated pricing quotes."""

    def save(
        self,
        db: Session,
        cart: Cart,
        context: EligibilityContext,
        quote: PricingQuote,
    ) -> QuoteModel:
        if quote.rule_version is None:
            raise ValueError(
                "A persisted quote must have a rule version"
            )

        if quote.cart_id != cart.cart_id:
            raise ValueError(
                "Quote cart ID does not match the supplied cart"
            )

        cart_data = {
            "cart_id": cart.cart_id,
            "customer_id": cart.customer_id,
            "branch_id": cart.branch_id,
            "lines": [
                {
                    "line_id": line.line_id,
                    "product_id": line.product_id,
                    "category_id": line.category_id,
                    "unit_price_minor": line.unit_price.amount,
                    "quantity": line.quantity,
                }
                for line in cart.lines
            ],
        }

        context_data = {
            "now": context.now.isoformat(),
            "completed_visits_this_month": (
                context.completed_visits_this_month
            ),
            "redemptions_in_cooldown_window": (
                context.redemptions_in_cooldown_window
            ),
        }

        result_data = {
            "cart_id": quote.cart_id,
            "rule_version": quote.rule_version,
            "original_total_minor": quote.original_total_minor,
            "total_discount_minor": quote.total_discount_minor,
            "final_total_minor": quote.final_total_minor,
            "lines": [
                asdict(line)
                for line in quote.lines
            ],
            "trace": asdict(quote.trace),
        }

        record = QuoteModel(
            quote_id=str(uuid4()),
            cart_id=cart.cart_id,
            customer_id=cart.customer_id,
            branch_id=cart.branch_id,
            rule_version=quote.rule_version,
            cart=cart_data,
            eligibility_context=context_data,
            quote_result=result_data,
        )

        try:
            db.add(record)
            db.commit()
            db.refresh(record)
            return record
        except Exception:
            db.rollback()
            raise

    def get_by_id(
        self,
        db: Session,
        quote_id: str,
    ) -> QuoteModel:
        record = db.get(QuoteModel, quote_id)

        if record is None:
            raise KeyError(
                f"Quote {quote_id} does not exist"
            )

        return record
