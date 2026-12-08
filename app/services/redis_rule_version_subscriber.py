import logging
import threading
import time

from app.db.session import SessionLocal

logger = logging.getLogger(__name__)


class RedisRuleVersionSubscriber:
    CHANNEL = "promotion:rule-version:published"

    def __init__(self, redis_client, pricing_service):
        self.redis_client = redis_client
        self.pricing_service = pricing_service
        self.stop_event = threading.Event()
        self.thread = None

    def start(self):
        """Start the background Redis listener."""
        if self.thread and self.thread.is_alive():
            return

        self.stop_event.clear()

        self.thread = threading.Thread(
            target=self._listen,
            name="rule-version-subscriber",
            daemon=True,
        )
        self.thread.start()

        logger.info("Redis rule-version subscriber started")

    def stop(self):
        """Stop the background listener gracefully."""
        self.stop_event.set()

        if self.thread and self.thread.is_alive():
            self.thread.join(timeout=5)

        logger.info("Redis rule-version subscriber stopped")

    def _refresh_snapshot(self):
        """
        Load the currently published version from PostgreSQL.

        The database is the source of truth. Redis only notifies
        replicas that a newer version may be available.
        """
        db = SessionLocal()

        try:
            self.pricing_service.refresh_active_snapshot(db)
        finally:
            db.close()

    def _listen(self):
        """Listen for version notifications and refresh local snapshots."""
        while not self.stop_event.is_set():
            pubsub = None

            try:
                pubsub = self.redis_client.pubsub()
                pubsub.subscribe(self.CHANNEL)

                logger.info(
                    "Subscribed to Redis channel: %s",
                    self.CHANNEL,
                )

                # Refresh immediately after reconnecting. This recovers
                # notifications missed while this replica was offline.
                self._refresh_snapshot()

                while not self.stop_event.is_set():
                    message = pubsub.get_message(
                        ignore_subscribe_messages=True,
                        timeout=1.0,
                    )

                    if not message:
                        continue

                    if message.get("type") != "message":
                        continue

                    payload = message.get("data")
                    logger.info(
                        "Received promotion version notification: %s",
                        payload,
                    )

                    try:
                        self._refresh_snapshot()
                        logger.info("Local promotion snapshot refreshed")
                    except Exception:
                        logger.exception(
                            "Could not refresh promotion snapshot"
                        )

            except Exception:
                if not self.stop_event.is_set():
                    logger.exception(
                        "Redis subscriber connection failed; retrying"
                    )
                    self.stop_event.wait(2)

            finally:
                if pubsub is not None:
                    try:
                        pubsub.close()
                    except Exception:
                        logger.exception("Could not close Redis pubsub")
