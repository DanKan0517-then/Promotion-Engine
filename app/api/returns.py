from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.services.persistent_return_service import (
    PersistentReturnService,
    ReturnError,
    ReturnNotFoundError,
)

router = APIRouter(tags=["Returns"])
service = PersistentReturnService()


class ReturnRequest(BaseModel):
    quote_id: str
    line_id: str
    quantity: int = Field(gt=0)
    idempotency_key: str = Field(min_length=1, max_length=150)


@router.post("/returns")
def create_return(
    request: ReturnRequest,
    db: Session = Depends(get_db),
):
    try:
        record = service.create_return(
            db=db,
            quote_id=request.quote_id,
            line_id=request.line_id,
            return_quantity=request.quantity,
            idempotency_key=request.idempotency_key,
        )

        return {
            "return_id": record.return_id,
            "quote_id": record.quote_id,
            "line_id": record.line_id,
            "quantity": record.quantity,
            "refund_amount_minor": record.refund_amount_minor,
            "refunded_discount_minor": record.refunded_discount_minor,
            "status": "accepted",
        }

    except ReturnNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc))

    except ReturnError as exc:
        raise HTTPException(status_code=409, detail=str(exc))
