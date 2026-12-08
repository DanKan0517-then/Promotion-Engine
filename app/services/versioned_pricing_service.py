
from app.domain.cart import Cart
from app.engine.eligibility import EligibilityContext
from app.repositories.rule_version_store import RuleVersionStore
from app.services.pricing_service import PricingQuote, calculate_quote


class VersionedPricingService:
    def __init__(self, rule_store: RuleVersionStore):
        self.rule_store = rule_store

    def calculate_current_quote(
        self,
        cart: Cart,
        context: EligibilityContext,
    ) -> PricingQuote:
        snapshot = self.rule_store.get_active_version()

        return calculate_quote(
            cart=cart,
            rules=list(snapshot.rules),
            context=context,
            rule_version=snapshot.version,
        )

    def replay_quote(
        self,
        cart: Cart,
        context: EligibilityContext,
        rule_version: int,
    ) -> PricingQuote:
        snapshot = self.rule_store.get_version(rule_version)

        return calculate_quote(
            cart=cart,
            rules=list(snapshot.rules),
            context=context,
            rule_version=snapshot.version,
        )
