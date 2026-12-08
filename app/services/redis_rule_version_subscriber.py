
import logging
from threading import Event, Thread
from time import monotonic

from sqlalchemy.orm import Session

from app.services.postgres_versioned_pricing_service import (
    PostgresVersionedPricingService,
)

logger = logging.getLogger(__name__)


class RedisRuleVersionSubscriber:
    """
    Listens for rule publication notifications.

    Notifications trigger a reload from PostgreSQL.
    Periodic polling recovers from missed Pub/Sub messages.
    """

    CHANNEL = "promotion:rule-version:published"

    def __init__(
        self,
        redis_client,
        pricing_service: PostgresVersionedPricingService,
        session_factory,
        poll_interval_seconds: int = 30,
    ):
        self.redis_client = redis_client
        self.pricing_service = pricing_service
        self.session_factory = session_factory
        self.poll_interval_seconds = poll_interval_seconds

        self._stop_event = Event()
        self._thread: Thread | None = None

    def start(self):
        if self._thread and self._thread.is_alive():
            return

        self._stop_event.clear()
        self._thread = Thread(
            target=self._run,
            name="rule-version-subscriber",
            daemon=True,
        )
        self._thread.start()

    def stop(self):
        self._stop_event.set()

        if self._thread:
            self._thread.join(timeout=5)

    def _refresh_from_database(self):
        db: Session = self.session_factory()

        try:
            version = self.pricing_service.refresh_active_snapshot(db)
            logger.info("Active rule cache refreshed to version %s", version)
        finally:
            db.close()

    def _run(self):
        pubsub = self.redis_client.pubsub(
            ignore_subscribe_messages=True
        )

        try:
            pubsub.subscribe(self.CHANNEL)
            last_refresh = monotonic()

            while not self._stop_event.is_set():
                message = pubsub.get_message(timeout=1.0)
                now = monotonic()

                notification_received = message is not None
                polling_due = (
                    now - last_refresh >= self.poll_interval_seconds
                )

                if notification_received or polling_due:
                    try:
                        self._refresh_from_database()
                    except Exception:
                        logger.exception(
                            "Could not refresh active promotion rules"
                        )

                    last_refresh = now

        finally:
            pubsub.close()
