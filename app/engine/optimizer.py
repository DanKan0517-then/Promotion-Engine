
from dataclasses import dataclass

from app.domain.cart import Cart
from app.domain.promotion import PromotionRule
from app.engine.candidate_generator import CandidateGenerationResult
from app.engine.discount_calculator import (
    CartUnit,
    DiscountApplication,
    calculate_discount,
    expand_cart_units,
    fit_application_to_capacity,
)


@dataclass(frozen=True)
class PromotionRejection:
    rule_id: str
    reason: str


@dataclass(frozen=True)
class OptimizationResult:
    selected_rules: tuple[PromotionRule, ...]
    applications: tuple[DiscountApplication, ...]
    rejected_rules: tuple[PromotionRejection, ...]
    total_discount_minor: int
    final_total_minor: int


def _conflicts(
    first_rule: PromotionRule,
    first_application: DiscountApplication,
    second_rule: PromotionRule,
    second_application: DiscountApplication,
) -> bool:
    """
    Determine whether two promotions are mutually exclusive.

    1. Same non-empty exclusivity group means conflict.
    2. Overlapping units conflict if either rule is non-stackable.
    3. Two stackable promotions may overlap.
    """

    if (
        first_rule.exclusivity_group is not None
        and first_rule.exclusivity_group == second_rule.exclusivity_group
    ):
        return True

    overlapping_units = (
        set(first_application.affected_unit_ids)
        & set(second_application.affected_unit_ids)
    )

    if overlapping_units and (
        not first_rule.stackable or not second_rule.stackable
    ):
        return True

    return False


def _is_better_solution(
    discount: int,
    priority: int,
    rule_ids: tuple[str, ...],
    best_discount: int,
    best_priority: int,
    best_rule_ids: tuple[str, ...] | None,
) -> bool:
    """
    Deterministic solution ordering:

    1. Highest actual discount.
    2. Highest sum of selected promotion priorities.
    3. Lexicographically smallest sorted rule ID tuple.
    """

    if discount != best_discount:
        return discount > best_discount

    if priority != best_priority:
        return priority > best_priority

    if best_rule_ids is None:
        return True

    return rule_ids < best_rule_ids


def _evaluate_selected(
    selected: list[tuple[PromotionRule, DiscountApplication]],
    cart_units: list[CartUnit],
) -> tuple[
    tuple[tuple[PromotionRule, DiscountApplication], ...],
    int,
]:
    """
    Apply selected promotions in deterministic order.

    Higher-priority promotions consume remaining unit capacity first.
    Rule ID breaks equal-priority ties.
    """

    ordered = sorted(
        selected,
        key=lambda item: (
            -item[0].priority,
            item[0].rule_id,
        ),
    )

    unit_lookup = {
        unit.unit_id: unit
        for unit in cart_units
    }

    remaining_capacity = {
        unit.unit_id: unit.price_minor
        for unit in cart_units
    }

    effective = []
    total_discount = 0

    for rule, requested_application in ordered:
        actual_application = fit_application_to_capacity(
            application=requested_application,
            remaining_capacity=remaining_capacity,
            unit_lookup=unit_lookup,
        )

        if actual_application.discount_minor <= 0:
            continue

        effective.append(
            (rule, actual_application)
        )

        total_discount += actual_application.discount_minor

    return tuple(effective), total_discount


def _solve_component(options, cart, cart_units):
    """Branch and bound over one independent group of promotions."""
    # Suffix sums give an optimistic upper bound.
    suffix_discount = [0] * (len(options) + 1)

    for index in range(len(options) - 1, -1, -1):
        suffix_discount[index] = (
            suffix_discount[index + 1]
            + options[index][1].discount_minor
        )

    best_discount = 0
    best_priority = 0
    best_rule_ids = None

    best_selected = ()

    selected = []

    def search(
        index: int,
        requested_discount_sum: int,
    ) -> None:
        nonlocal best_discount
        nonlocal best_priority
        nonlocal best_rule_ids
        nonlocal best_selected

        # Optimistic upper bound:
        # assume every remaining requested discount can be applied.
        optimistic_discount = min(
            cart.total_price.amount,
            requested_discount_sum + suffix_discount[index],
        )

        # This branch cannot beat the current best result.
        if optimistic_discount < best_discount:
            return

        # Evaluate the actual discounts after capacity constraints.
        if index == len(options):
            effective_selected, actual_discount = (
                _evaluate_selected(
                    selected=selected,
                    cart_units=cart_units,
                )
            )

            actual_priority = sum(
                rule.priority
                for rule, _ in effective_selected
            )

            actual_rule_ids = tuple(
                sorted(
                    rule.rule_id
                    for rule, _ in effective_selected
                )
            )

            if _is_better_solution(
                discount=actual_discount,
                priority=actual_priority,
                rule_ids=actual_rule_ids,
                best_discount=best_discount,
                best_priority=best_priority,
                best_rule_ids=best_rule_ids,
            ):
                best_discount = actual_discount
                best_priority = actual_priority
                best_rule_ids = actual_rule_ids
                best_selected = effective_selected

            return

        rule, application = options[index]

        # Branch 1: Include this promotion if it does not conflict
        # with an already selected promotion.
        can_include = all(
            not _conflicts(
                rule,
                application,
                selected_rule,
                selected_application,
            )
            for selected_rule, selected_application in selected
        )

        if can_include:
            selected.append((rule, application))

            search(
                index + 1,
                requested_discount_sum + application.discount_minor,
            )

            selected.pop()

        # Branch 2: Exclude this promotion.
        search(
            index + 1,
            requested_discount_sum,
        )

    search(
        index=0,
        requested_discount_sum=0,
    )

    return best_discount, best_selected


def optimize_promotions(
    candidates: CandidateGenerationResult,
    cart: Cart,
) -> OptimizationResult:
    """
    Find the valid promotion combination with the lowest cart total.

    Uses Branch and Bound.

    The pruning upper bound uses the sum of requested discounts.
    This can overestimate the achievable discount because it ignores
    overlapping unit capacity, but it can never underestimate it.
    Therefore, pruning remains safe.
    """

    options = []

    rejected = [
        PromotionRejection(
            rule_id=item.rule_id,
            reason=item.reason,
        )
        for item in candidates.rejected_rules
    ]

    # Calculate each candidate's requested discount once.
    for rule in candidates.eligible_rules:
        application = calculate_discount(rule, cart)

        if application.discount_minor <= 0:
            rejected.append(
                PromotionRejection(
                    rule_id=rule.rule_id,
                    reason="NO_DISCOUNT_AVAILABLE",
                )
            )
            continue

        options.append((rule, application))

    # High potential discounts are explored first.
    # This helps discover strong solutions early.
    options.sort(
        key=lambda item: (
            -item[1].discount_minor,
            -item[0].priority,
            item[0].rule_id,
        )
    )

    cart_units = expand_cart_units(cart)

    # Rules sharing no units and no exclusivity group cannot interact,
    # so the best-price search is solved per independent component.
    # This keeps branch-and-bound exponential only in component size.
    parent = list(range(len(options)))

    def find(x: int) -> int:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    owner: dict[object, int] = {}
    for idx, (rule, application) in enumerate(options):
        keys = [("u", u) for u in application.affected_unit_ids]
        if rule.exclusivity_group is not None:
            keys.append(("g", rule.exclusivity_group))
        for key in keys:
            if key in owner:
                parent[find(idx)] = find(owner[key])
            else:
                owner[key] = idx

    components: dict[int, list] = {}
    for idx, option in enumerate(options):
        components.setdefault(find(idx), []).append(option)

    best_discount = 0
    best_selected_all: list = []

    for component in sorted(
        components.values(), key=lambda c: c[0][0].rule_id
    ):
        comp_discount, comp_selected = _solve_component(
            component, cart, cart_units
        )
        best_discount += comp_discount
        best_selected_all.extend(comp_selected)

    best_selected = tuple(best_selected_all)

    selected_rule_ids = {
        rule.rule_id
        for rule, _ in best_selected
    }

    # Explain why every eligible but unselected rule was rejected.
    for rule, application in options:
        if rule.rule_id in selected_rule_ids:
            continue

        conflicting_selected = [
            selected_rule.rule_id
            for selected_rule, selected_application in best_selected
            if _conflicts(
                rule,
                application,
                selected_rule,
                selected_application,
            )
        ]

        if conflicting_selected:
            reason = (
                "CONFLICTS_WITH_SELECTED_PROMOTION:"
                + ",".join(sorted(conflicting_selected))
            )
        else:
            reason = "NOT_PART_OF_BEST_PRICE_COMBINATION"

        rejected.append(
            PromotionRejection(
                rule_id=rule.rule_id,
                reason=reason,
            )
        )

    # Stable output ordering, independent of search order.
    best_selected = tuple(
        sorted(
            best_selected,
            key=lambda item: item[0].rule_id,
        )
    )

    rejected.sort(
        key=lambda item: item.rule_id
    )

    return OptimizationResult(
        selected_rules=tuple(
            rule for rule, _ in best_selected
        ),
        applications=tuple(
            application for _, application in best_selected
        ),
        rejected_rules=tuple(rejected),
        total_discount_minor=best_discount,
        final_total_minor=(
            cart.total_price.amount - best_discount
        ),
    )
