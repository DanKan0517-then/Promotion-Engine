
import os

import pytest
from dotenv import load_dotenv
from sqlalchemy import create_engine, select, func
from sqlalchemy.orm import sessionmaker

from app.db.base import Base
from app.db.models import RuleVersionModel, ActiveRuleVersionModel
from app.repositories.postgres_rule_version_store import (
    PostgresRuleVersionStore,
)
from app.domain.promotion import PercentageDiscount


load_dotenv()

TEST_DATABASE_URL = os.getenv("TEST_DATABASE_URL")

if not TEST_DATABASE_URL:
    raise RuntimeError(
        "TEST_DATABASE_URL is missing from the project .env file"
    )

if "promotion_engine_test" not in TEST_DATABASE_URL:
    raise RuntimeError(
        "Tests must use the promotion_engine_test database"
    )


@pytest.fixture
def db_session():
    engine = create_engine(
        TEST_DATABASE_URL,
        pool_pre_ping=True,
    )

    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)

    TestingSessionLocal = sessionmaker(
        bind=engine,
        autoflush=False,
        expire_on_commit=False,
    )

    db = TestingSessionLocal()

    try:
        yield db
    finally:
        db.close()
        Base.metadata.drop_all(bind=engine)
        engine.dispose()


@pytest.fixture
def store():
    return PostgresRuleVersionStore()


def make_rule(
    rule_id: str = "RULE-001",
    discount_basis_points: int = 1000,
):
    return PercentageDiscount(
        rule_id=rule_id,
        type="percentage",
        priority=10,
        exclusivity_group=None,
        stackable=False,
        branch_ids=[],
        valid_from="2026-01-01T00:00:00Z",
        valid_until="2027-01-01T00:00:00Z",
        discount_basis_points=discount_basis_points,
        target_type="product",
        target_ids=["PRODUCT-001"],
    )


def test_publish_creates_first_version(db_session, store):
    version = store.publish(db_session, [make_rule()])

    assert version == 1


def test_publish_increments_version(db_session, store):
    first = store.publish(
        db_session,
        [make_rule("RULE-001")],
    )

    second = store.publish(
        db_session,
        [make_rule("RULE-002")],
    )

    assert first == 1
    assert second == 2


def test_active_version_points_to_latest(db_session, store):
    store.publish(db_session, [make_rule("RULE-001")])
    store.publish(db_session, [make_rule("RULE-002")])

    version, rules = store.get_active_version(db_session)

    assert version == 2
    assert len(rules) == 1
    assert rules[0].rule_id == "RULE-002"


def test_historical_version_remains_available(db_session, store):
    store.publish(
        db_session,
        [make_rule("RULE-001", 1000)],
    )

    store.publish(
        db_session,
        [make_rule("RULE-002", 2000)],
    )

    historical_rules = store.get_version(db_session, 1)

    assert len(historical_rules) == 1
    assert historical_rules[0].rule_id == "RULE-001"
    assert historical_rules[0].discount_basis_points == 1000


def test_duplicate_rule_ids_are_rejected(db_session, store):
    duplicate_rules = [
        make_rule("DUPLICATE"),
        make_rule("DUPLICATE"),
    ]

    with pytest.raises(
        ValueError,
        match="Duplicate promotion rule IDs",
    ):
        store.publish(db_session, duplicate_rules)

    version_count = db_session.scalar(
        select(func.count()).select_from(RuleVersionModel)
    )

    assert version_count == 0

    active_count = db_session.scalar(
        select(func.count()).select_from(ActiveRuleVersionModel)
    )

    assert active_count == 0


def test_missing_version_raises_key_error(db_session, store):
    with pytest.raises(
        KeyError,
        match="Rule version 999 does not exist",
    ):
        store.get_version(db_session, 999)


def test_missing_active_version_raises_error(db_session, store):
    with pytest.raises(
        RuntimeError,
        match="No rule version has been published",
    ):
        store.get_active_version(db_session)


def test_publishing_empty_rule_set(db_session, store):
    version = store.publish(db_session, [])

    assert version == 1

    active_version, rules = store.get_active_version(db_session)

    assert active_version == 1
    assert rules == ()


def test_publishing_preserves_previous_snapshot(db_session, store):
    store.publish(
        db_session,
        [make_rule("RULE-001", 1500)],
    )

    store.publish(
        db_session,
        [make_rule("RULE-001", 2500)],
    )

    old_rules = store.get_version(db_session, 1)
    new_rules = store.get_version(db_session, 2)

    assert old_rules[0].discount_basis_points == 1500
    assert new_rules[0].discount_basis_points == 2500
