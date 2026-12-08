
from dataclasses import dataclass
from threading import RLock

from app.domain.promotion import PromotionRule


@dataclass(frozen=True)
class RuleVersion:
    version: int
    rules: tuple[PromotionRule, ...]


class RuleVersionStore:
    """
    In-memory store for immutable promotion rule versions.

    Publishing creates a new version.
    Existing versions are never overwritten.
    """

    def __init__(self):
        self._versions: dict[int, RuleVersion] = {}
        self._active_version: int | None = None
        self._lock = RLock()

    def publish(self, rules: list[PromotionRule]) -> RuleVersion:
        with self._lock:
            rule_ids = [rule.rule_id for rule in rules]

            if len(rule_ids) != len(set(rule_ids)):
                raise ValueError("Duplicate promotion rule IDs")

            next_version = (
                max(self._versions.keys(), default=0) + 1
            )

            snapshot = RuleVersion(
                version=next_version,
                rules=tuple(rules),
            )

            self._versions[next_version] = snapshot

            # Activate only after the complete snapshot is stored.
            self._active_version = next_version

            return snapshot

    def get_version(self, version: int) -> RuleVersion:
        with self._lock:
            snapshot = self._versions.get(version)

            if snapshot is None:
                raise KeyError(f"Rule version {version} does not exist")

            return snapshot

    def get_active_version(self) -> RuleVersion:
        with self._lock:
            if self._active_version is None:
                raise RuntimeError("No rule version has been published")

            return self._versions[self._active_version]
