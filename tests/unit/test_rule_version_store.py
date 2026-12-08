
import pytest
from datetime import datetime, timedelta, timezone

from app.domain.promotion import FixedDiscount
from app.repositories.rule_version_store import RuleVersionStore


NOW = datetime.now(timezone.utc)


def create_rule(rule_id: str) -> FixedDiscount:
    return FixedDiscount(
        rule_id=rule_id,
        priority=1,
        valid_from=NOW - timedelta(days=1),
        valid_until=NOW + timedelta(days=30),
        discount_minor=1000,
        target_type="product",
        target_ids=("P1",),
        stackable=False,
    )


def test_first_publish_creates_version_one():
    store = RuleVersionStore()

    version = store.publish([create_rule("RULE-1")])

    assert version.version == 1
    assert store.get_active_version().version == 1


def test_publishing_creates_new_version():
    store = RuleVersionStore()

    first = store.publish([create_rule("RULE-1")])
    second = store.publish([create_rule("RULE-2")])

    assert first.version == 1
    assert second.version == 2
    assert store.get_active_version().version == 2


def test_old_versions_remain_available():
    store = RuleVersionStore()

    first = store.publish([create_rule("RULE-1")])
    store.publish([create_rule("RULE-2")])

    old_version = store.get_version(first.version)

    assert old_version.rules[0].rule_id == "RULE-1"


def test_duplicate_rule_ids_are_rejected():
    store = RuleVersionStore()

    with pytest.raises(ValueError, match="Duplicate"):
        store.publish([
            create_rule("RULE-1"),
            create_rule("RULE-1"),
        ])


def test_missing_version_is_rejected():
    store = RuleVersionStore()

    with pytest.raises(KeyError):
        store.get_version(999)


def test_active_version_before_first_publish_is_rejected():
    store = RuleVersionStore()

    with pytest.raises(RuntimeError):
        store.get_active_version()
