from uuid import uuid4

from sqlalchemy import func
from sqlalchemy.exc import IntegrityError

from app.db.models import QuoteModel, ReturnRecordModel


class ReturnError(Exception):
    pass


class ReturnNotFoundError(ReturnError):
    pass


class ReturnValidationError(ReturnError):
    pass


class ReturnIdempotencyConflict(ReturnError):
    pass


def _integer(value, field):
    if isinstance(value, bool) or not isinstance(value, int):
        raise ReturnValidationError(f"{field} must be an integer")
    return value


def _unit_discounts(total_discount, quantity):
    """
    Split a line discount into integer unit discounts.
    Any remainder is assigned to the last units deterministically.
    """
    base, remainder = divmod(total_discount, quantity)

    return (
        [base] * (quantity - remainder)
        + [base + 1] * remainder
    )


class PersistentReturnService:

    def create_return(
        self,
        db,
        quote_id: str,
        line_id: str,
        return_quantity: int,
        idempotency_key: str,
    ):
        if not idempotency_key or len(idempotency_key) > 150:
            raise ReturnValidationError("Invalid idempotency key")

        return_quantity = _integer(return_quantity, "return_quantity")

        if return_quantity <= 0:
            raise ReturnValidationError("Return quantity must be positive")

        try:
            # Serialize returns for the same quote.
            quote = (
                db.query(QuoteModel)
                .filter(QuoteModel.quote_id == quote_id)
                .with_for_update()
                .one_or_none()
            )

            if quote is None:
                raise ReturnNotFoundError("Quote not found")

            # Idempotency: repeat requests return the original result.
            existing = (
                db.query(ReturnRecordModel)
                .filter(
                    ReturnRecordModel.idempotency_key == idempotency_key
                )
                .one_or_none()
            )

            if existing:
                if (
                    existing.quote_id != quote_id
                    or existing.line_id != line_id
                    or existing.quantity != return_quantity
                ):
                    raise ReturnIdempotencyConflict(
                        "Idempotency key was already used for another return"
                    )

                db.commit()
                return existing

            result = quote.quote_result
            lines = result.get("lines", [])

            line = next(
                (item for item in lines if item.get("line_id") == line_id),
                None,
            )

            if line is None:
                raise ReturnValidationError("Line does not exist in quote")

            quantity = _integer(line.get("quantity"), "line quantity")
            subtotal = _integer(
                line.get("subtotal_minor"),
                "line subtotal",
            )
            discount = _integer(
                line.get("discount_minor"),
                "line discount",
            )
            final_total = _integer(
                line.get("final_total_minor"),
                "line final total",
            )

            if quantity <= 0 or subtotal < 0 or discount < 0:
                raise ReturnValidationError("Invalid original line values")

            if discount > subtotal or subtotal - discount != final_total:
                raise ReturnValidationError("Inconsistent original line totals")

            already_returned = (
                db.query(func.coalesce(func.sum(ReturnRecordModel.quantity), 0))
                .filter(
                    ReturnRecordModel.quote_id == quote_id,
                    ReturnRecordModel.line_id == line_id,
                )
                .scalar()
            )

            already_returned = int(already_returned or 0)

            if already_returned + return_quantity > quantity:
                raise ReturnValidationError(
                    "Return quantity exceeds remaining quantity"
                )

            unit_price, remainder = divmod(subtotal, quantity)

            if remainder:
                raise ReturnValidationError(
                    "Line subtotal is not evenly divisible by quantity; "
                    "unit prices must be stored explicitly for this case"
                )

            unit_discounts = _unit_discounts(discount, quantity)

            start = already_returned
            end = start + return_quantity

            returned_discount = sum(unit_discounts[start:end])
            refund_amount = unit_price * return_quantity - returned_discount

            if refund_amount < 0:
                raise ReturnValidationError("Calculated refund is negative")

            record = ReturnRecordModel(
                return_id=str(uuid4()),
                quote_id=quote_id,
                line_id=line_id,
                customer_id=quote.customer_id,
                branch_id=quote.branch_id,
                quantity=return_quantity,
                refund_amount_minor=refund_amount,
                refunded_discount_minor=returned_discount,
                idempotency_key=idempotency_key,
            )

            db.add(record)
            db.commit()
            db.refresh(record)

            return record

        except Exception:
            db.rollback()
            raise
