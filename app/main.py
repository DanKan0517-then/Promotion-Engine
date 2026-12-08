
import logging
import os
from contextlib import asynccontextmanager
from dataclasses import asdict
from datetime import datetime
from app.api.returns import router as returns_router
import redis
from fastapi import Depends, FastAPI, HTTPException, Request, status
from sqlalchemy.orm import Session

from app.api.schemas import (
    PricingResultResponse,
    QuoteCreateRequest,
    QuoteResponse,
    RedemptionActionResponse,
    RedemptionCreateRequest,
    RulePublishRequest,
    SimulationRequest,
)
from app.db.models import QuoteModel
from app.db.session import SessionLocal, get_db
from app.domain.cart import Cart, CartLine
from app.domain.money import Money
from app.engine.eligibility import EligibilityContext
from app.repositories.postgres_rule_version_store import (
    PostgresRuleVersionStore,
)
from app.repositories.quote_repository import QuoteRepository
from app.services.postgres_versioned_pricing_service import (
    PostgresVersionedPricingService,
)
from app.services.pricing_service import PricingQuote
from app.services.rule_publishing_service import RulePublishingService
from app.services.redemption_service import (
    RedemptionService,
    QuoteNotFoundError,
    PromotionNotAppliedError,
    CustomerLimitReachedError,
    IdempotencyConflictError,
    ReservationNotFoundError,
    ReservationExpiredError,
    RedemptionError,
)
from app.services.redis_rule_version_subscriber import (
    RedisRuleVersionSubscriber,
)

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


# ---------------------------------------------------------
# RESPONSE BUILDERS
# ---------------------------------------------------------

def build_quote_response(record: QuoteModel) -> QuoteResponse:
    return QuoteResponse(
        quote_id=record.quote_id,
        cart_id=record.cart_id,
        customer_id=record.customer_id,
        branch_id=record.branch_id,
        rule_version=record.rule_version,
        result=PricingResultResponse(**record.quote_result),
        created_at=record.created_at,
    )


def build_redemption_response(record) -> RedemptionActionResponse:
    return RedemptionActionResponse(
        redemption_id=record.redemption_id,
        customer_id=record.customer_id,
        rule_id=record.rule_id,
        quote_id=record.quote_id,
        branch_id=record.branch_id,
        idempotency_key=record.idempotency_key,
        status=record.status,
        reserved_at=record.reserved_at,
        expires_at=record.expires_at,
        redeemed_at=record.redeemed_at,
    )


def build_result_response(quote: PricingQuote) -> PricingResultResponse:
    if quote.rule_version is None:
        raise ValueError("Quote is missing its rule version")

    return PricingResultResponse(
        cart_id=quote.cart_id,
        rule_version=quote.rule_version,
        original_total_minor=quote.original_total_minor,
        total_discount_minor=quote.total_discount_minor,
        final_total_minor=quote.final_total_minor,
        lines=[
            {
                "line_id": line.line_id,
                "subtotal_minor": line.subtotal_minor,
                "discount_minor": line.discount_minor,
                "final_total_minor": line.final_total_minor,
            }
            for line in quote.lines
        ],
        trace=asdict(quote.trace),
    )


# ---------------------------------------------------------
# RESTORE PERSISTED DOMAIN OBJECTS
# ---------------------------------------------------------

def restore_cart(data: dict) -> Cart:
    lines = tuple(
        CartLine(
            line_id=line["line_id"],
            product_id=line["product_id"],
            category_id=line["category_id"],
            unit_price=Money(line["unit_price_minor"]),
            quantity=line["quantity"],
        )
        for line in data["lines"]
    )

    return Cart(
        cart_id=data["cart_id"],
        customer_id=data["customer_id"],
        branch_id=data["branch_id"],
        lines=lines,
    )


def restore_context(data: dict) -> EligibilityContext:
    return EligibilityContext(
        now=datetime.fromisoformat(data["now"]),
        completed_visits_this_month=data[
            "completed_visits_this_month"
        ],
        redemptions_in_cooldown_window=data[
            "redemptions_in_cooldown_window"
        ],
    )


# ---------------------------------------------------------
# REPLAY INTEGRITY VERIFICATION
# ---------------------------------------------------------

def verify_replay(
    stored_result: dict,
    replayed_result: PricingResultResponse,
) -> bool:
    """
    Compare the complete replayed result with the persisted quote.

    JSON-mode serialization normalizes tuples and other values into
    JSON-compatible structures before comparison.
    """

    replayed_data = replayed_result.model_dump(mode="json")

    return replayed_data == stored_result


# ---------------------------------------------------------
# APPLICATION LIFECYCLE
# ---------------------------------------------------------

@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info("Starting Promotion Engine")

    rule_store = PostgresRuleVersionStore()
    pricing_service = PostgresVersionedPricingService(rule_store)
    quote_repository = QuoteRepository()
    redemption_service = RedemptionService()

    redis_client = redis.Redis.from_url(
        os.getenv("REDIS_URL", "redis://localhost:6379/0"),
        decode_responses=True,
    )

    subscriber = None

    try:
        redis_client.ping()
        logger.info("Connected to Redis")

    except redis.RedisError:
        logger.exception("Redis is unavailable")
        redis_client.close()
        redis_client = None

    app.state.rule_store = rule_store
    app.state.pricing_service = pricing_service
    app.state.quote_repository = quote_repository
    app.state.redemption_service = redemption_service
    app.state.redis_client = redis_client

    app.state.rule_publishing_service = RulePublishingService(
        rule_store=rule_store,
        pricing_service=pricing_service,
        redis_client=redis_client,
    )

    if redis_client is not None:
        try:
            subscriber = RedisRuleVersionSubscriber(
                redis_client=redis_client,
                pricing_service=pricing_service,
            )
            subscriber.start()
            logger.info("Redis subscriber started")

        except RuntimeError:
            logger.exception("Redis subscriber failed to start")
            subscriber = None

    app.state.rule_version_subscriber = subscriber

    db = SessionLocal()

    try:
        try:
            version = pricing_service.refresh_active_snapshot(db)
            logger.info("Loaded rule version %s", version)

        except RuntimeError as exc:
            if "No rule version has been published" in str(exc):
                logger.warning("No promotion rules published yet")
            else:
                raise

    finally:
        db.close()

    yield

    if subscriber is not None:
        subscriber.stop()

    if redis_client is not None:
        redis_client.close()

    logger.info("Promotion Engine shut down")


# ---------------------------------------------------------
# FASTAPI APPLICATION
# ---------------------------------------------------------

app = FastAPI(
    title="Promotion Engine",
    description=(
        "Promotion pricing engine with best-price optimization, "
        "rule versioning, quote replay and redemption management."
    ),
    version="0.4.0",
    lifespan=lifespan,
)
app.include_router(returns_router)

# ---------------------------------------------------------
# HEALTH
# ---------------------------------------------------------

@app.get("/health", tags=["health"])
def health_check():
    return {"status": "ok"}


# ---------------------------------------------------------
# RULE PUBLISHING
# ---------------------------------------------------------

@app.post("/admin/rules/publish", tags=["admin"])
def publish_rules(
    payload: RulePublishRequest,
    request: Request,
    db: Session = Depends(get_db),
):
    try:
        version = request.app.state.rule_publishing_service.publish(
            db=db,
            rules=payload.rules,
        )

        return {
            "message": "Promotion rules published successfully",
            "rule_version": version,
            "rules_count": len(payload.rules),
        }

    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc

    except RuntimeError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(exc),
        ) from exc


@app.get("/admin/rules/active", tags=["admin"])
def get_active_rules(request: Request):
    version = request.app.state.pricing_service.get_active_version()

    if version is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="No promotion rules have been published",
        )

    return {"active_rule_version": version}


# ---------------------------------------------------------
# QUOTE CREATION
# ---------------------------------------------------------

@app.post(
    "/quotes",
    response_model=QuoteResponse,
    status_code=status.HTTP_201_CREATED,
    tags=["quotes"],
)
def create_quote(
    payload: QuoteCreateRequest,
    request: Request,
    db: Session = Depends(get_db),
):
    cart = payload.cart.to_domain()
    context = payload.eligibility_context.to_domain()

    try:
        quote = request.app.state.pricing_service.calculate_current_quote(
            cart=cart,
            context=context,
        )

        record = request.app.state.quote_repository.save(
            db=db,
            cart=cart,
            context=context,
            quote=quote,
        )

        return build_quote_response(record)

    except RuntimeError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(exc),
        ) from exc

    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc


# ---------------------------------------------------------
# QUOTE RETRIEVAL
# ---------------------------------------------------------

@app.get(
    "/quotes/{quote_id}",
    response_model=QuoteResponse,
    tags=["quotes"],
)
def get_quote(
    quote_id: str,
    request: Request,
    db: Session = Depends(get_db),
):
    try:
        record = request.app.state.quote_repository.get_by_id(
            db=db,
            quote_id=quote_id,
        )

        return build_quote_response(record)

    except KeyError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc


# ---------------------------------------------------------
# QUOTE REPLAY WITH INTEGRITY CHECK
# ---------------------------------------------------------

@app.get(
    "/quotes/{quote_id}/replay",
    response_model=PricingResultResponse,
    tags=["quotes"],
)
def replay_quote(
    quote_id: str,
    request: Request,
    db: Session = Depends(get_db),
):
    try:
        record = request.app.state.quote_repository.get_by_id(
            db=db,
            quote_id=quote_id,
        )

        cart = restore_cart(record.cart)
        context = restore_context(record.eligibility_context)

        replayed_quote = request.app.state.pricing_service.replay_quote(
            db=db,
            cart=cart,
            context=context,
            rule_version=record.rule_version,
        )

        replayed_result = build_result_response(replayed_quote)

        if not verify_replay(
            stored_result=record.quote_result,
            replayed_result=replayed_result,
        ):
            logger.error(
                "Quote replay integrity failure: quote_id=%s version=%s",
                quote_id,
                record.rule_version,
            )

            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail=(
                    "Quote replay integrity verification failed. "
                    "The recalculated result differs from the stored quote."
                ),
            )

        logger.info(
            "Quote replay verified: quote_id=%s version=%s",
            quote_id,
            record.rule_version,
        )

        return replayed_result

    except KeyError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc

    except RuntimeError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(exc),
        ) from exc


# ---------------------------------------------------------
# REDEMPTION RESERVATION
# ---------------------------------------------------------

@app.post(
    "/redemptions",
    response_model=RedemptionActionResponse,
    status_code=status.HTTP_201_CREATED,
    tags=["redemptions"],
)
def reserve_redemption(
    payload: RedemptionCreateRequest,
    request: Request,
    db: Session = Depends(get_db),
):
    try:
        record = request.app.state.redemption_service.reserve(
            db=db,
            quote_id=payload.quote_id,
            rule_id=payload.rule_id,
            idempotency_key=payload.idempotency_key,
        )

        return build_redemption_response(record)

    except QuoteNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc

    except PromotionNotAppliedError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(exc),
        ) from exc

    except (
        CustomerLimitReachedError,
        IdempotencyConflictError,
    ) as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(exc),
        ) from exc

    except RedemptionError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc


# ---------------------------------------------------------
# CONFIRM REDEMPTION
# ---------------------------------------------------------

@app.post(
    "/redemptions/{redemption_id}/confirm",
    response_model=RedemptionActionResponse,
    tags=["redemptions"],
)
def confirm_redemption(
    redemption_id: str,
    request: Request,
    db: Session = Depends(get_db),
):
    try:
        record = request.app.state.redemption_service.confirm(
            db=db,
            redemption_id=redemption_id,
        )

        return build_redemption_response(record)

    except ReservationNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc

    except ReservationExpiredError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(exc),
        ) from exc

    except RedemptionError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc


# ---------------------------------------------------------
# RELEASE REDEMPTION
# ---------------------------------------------------------

@app.post(
    "/redemptions/{redemption_id}/release",
    response_model=RedemptionActionResponse,
    tags=["redemptions"],
)
def release_redemption(
    redemption_id: str,
    request: Request,
    db: Session = Depends(get_db),
):
    try:
        record = request.app.state.redemption_service.release(
            db=db,
            redemption_id=redemption_id,
        )

        return build_redemption_response(record)

    except ReservationNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc

    except RedemptionError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc


# ---------------------------------------------------------
# RULE SIMULATION (read-only)
# ---------------------------------------------------------

@app.post("/simulate", tags=["simulation"])
def simulate_rules(
    payload: SimulationRequest,
    db: Session = Depends(get_db),
):
    """
    "What would these past orders have cost under this draft?"

    Reprices stored quotes with the draft rules. Nothing is persisted
    and no redemption state is touched.
    """
    from app.services.pricing_service import calculate_quote

    query = db.query(QuoteModel)
    if payload.since is not None:
        query = query.filter(QuoteModel.created_at >= payload.since)
    records = (
        query.order_by(QuoteModel.created_at.desc(), QuoteModel.quote_id)
        .limit(payload.limit)
        .all()
    )

    rules = list(payload.rules)
    items = []
    original_sum = 0
    simulated_sum = 0

    for record in records:
        original = record.quote_result["final_total_minor"]
        simulated = calculate_quote(
            cart=restore_cart(record.cart),
            rules=rules,
            context=restore_context(record.eligibility_context),
            rule_version=None,
        ).final_total_minor
        original_sum += original
        simulated_sum += simulated
        items.append(
            {
                "quote_id": record.quote_id,
                "original_rule_version": record.rule_version,
                "original_total_minor": original,
                "simulated_total_minor": simulated,
                "difference_minor": simulated - original,
            }
        )

    return {
        "quotes_evaluated": len(items),
        "original_total_minor": original_sum,
        "simulated_total_minor": simulated_sum,
        "difference_minor": simulated_sum - original_sum,
        "quotes": items,
    }
