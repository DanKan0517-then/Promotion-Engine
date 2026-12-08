
from dataclasses import dataclass

from app.domain.cart import Cart
from app.domain.promotion import (
    BuyXGetY,
    BundlePrice,
    FixedDiscount,
    NthMonthlyVisit,
    PercentageDiscount,
    PromotionRule,
    SpendThreshold,
)


@dataclass(frozen=True)
class CartUnit:
    unit_id: str
    line_id: str
    product_id: str
    category_id: str
    price_minor: int


@dataclass(frozen=True)
class UnitDiscount:
    unit_id: str
    line_id: str
    discount_minor: int


@dataclass(frozen=True)
class DiscountApplication:
    rule_id: str
    discount_minor: int
    affected_unit_ids: tuple[str, ...]
    unit_discounts: tuple[UnitDiscount, ...]


def expand_cart_units(cart: Cart) -> list[CartUnit]:
    """Convert cart lines into individual cart units."""

    units = []

    for line in cart.lines:
        for index in range(line.quantity):
            units.append(
                CartUnit(
                    unit_id=f"{line.line_id}#{index + 1}",
                    line_id=line.line_id,
                    product_id=line.product_id,
                    category_id=line.category_id,
                    price_minor=line.unit_price.amount,
                )
            )

    return units


def _matches_target(
    unit: CartUnit,
    target_type: str,
    target_ids: tuple[str, ...],
) -> bool:
    if target_type == "product":
        return unit.product_id in target_ids

    if target_type == "category":
        return unit.category_id in target_ids

    return False


def _create_application(
    rule_id: str,
    unit_discounts: list[UnitDiscount],
) -> DiscountApplication:
    """Build an application from unit-level discounts."""

    ordered_discounts = sorted(
        unit_discounts,
        key=lambda item: item.unit_id,
    )

    return DiscountApplication(
        rule_id=rule_id,
        discount_minor=sum(
            item.discount_minor for item in ordered_discounts
        ),
        affected_unit_ids=tuple(
            item.unit_id for item in ordered_discounts
        ),
        unit_discounts=tuple(ordered_discounts),
    )


def _calculate_percentage(
    rule: PercentageDiscount,
    units: list[CartUnit],
) -> DiscountApplication:
    matching = [
        unit
        for unit in units
        if _matches_target(unit, rule.target_type, rule.target_ids)
    ]

    remaining_cap = (
        rule.max_discount_minor
        if rule.max_discount_minor is not None
        else sum(unit.price_minor for unit in matching)
    )

    discounts = []

    for unit in sorted(matching, key=lambda item: item.unit_id):
        calculated = (
            unit.price_minor * rule.discount_basis_points
        ) // 10000

        applied = min(calculated, remaining_cap)

        if applied > 0:
            discounts.append(
                UnitDiscount(
                    unit_id=unit.unit_id,
                    line_id=unit.line_id,
                    discount_minor=applied,
                )
            )

            remaining_cap -= applied

        if remaining_cap <= 0:
            break

    return _create_application(rule.rule_id, discounts)


def _calculate_fixed(
    rule: FixedDiscount,
    units: list[CartUnit],
) -> DiscountApplication:
    matching = [
        unit
        for unit in units
        if _matches_target(unit, rule.target_type, rule.target_ids)
    ]

    discounts = [
        UnitDiscount(
            unit_id=unit.unit_id,
            line_id=unit.line_id,
            discount_minor=min(rule.discount_minor, unit.price_minor),
        )
        for unit in matching
        if unit.price_minor > 0
    ]

    return _create_application(rule.rule_id, discounts)


def _calculate_buy_x_get_y(
    rule: BuyXGetY,
    units: list[CartUnit],
) -> DiscountApplication:
    """Apply Buy X Get Y, making the cheapest eligible get units free."""

    buy_units = [
        unit
        for unit in units
        if (
            unit.product_id in rule.buy_product_ids
            or unit.category_id in rule.buy_category_ids
        )
    ]

    get_units = [
        unit
        for unit in units
        if (
            unit.product_id in rule.get_product_ids
            or unit.category_id in rule.get_category_ids
        )
    ]

    max_groups = min(
        len(buy_units) // rule.buy_quantity,
        len(get_units) // rule.get_quantity,
    )

    for groups in range(max_groups, 0, -1):
        required_buy = groups * rule.buy_quantity
        required_get = groups * rule.get_quantity

        buy_ids = {unit.unit_id for unit in buy_units}

        ordered_get = sorted(
            get_units,
            key=lambda unit: (
                unit.unit_id in buy_ids,
                unit.price_minor,
                unit.unit_id,
            ),
        )

        selected_get = ordered_get[:required_get]
        selected_get_ids = {
            unit.unit_id for unit in selected_get
        }

        remaining_buy = [
            unit
            for unit in buy_units
            if unit.unit_id not in selected_get_ids
        ]

        if len(remaining_buy) < required_buy:
            continue

        discounts = [
            UnitDiscount(
                unit_id=unit.unit_id,
                line_id=unit.line_id,
                discount_minor=unit.price_minor,
            )
            for unit in selected_get
        ]

        return _create_application(rule.rule_id, discounts)

    return _create_application(rule.rule_id, [])


def _calculate_bundle(
    rule: BundlePrice,
    units: list[CartUnit],
) -> DiscountApplication:
    """
    Select one distinct unit for each listed product/category requirement.

    The highest-priced valid combination maximizes the bundle saving.
    """

    requirements = (
        [("product", product_id) for product_id in rule.product_ids]
        + [("category", category_id) for category_id in rule.category_ids]
    )

    matching_options = []

    for target_type, target_id in requirements:
        options = [
            unit
            for unit in units
            if (
                unit.product_id == target_id
                if target_type == "product"
                else unit.category_id == target_id
            )
        ]

        if not options:
            return DiscountApplication(
                rule_id=rule.rule_id,
                discount_minor=0,
                affected_unit_ids=(),
                unit_discounts=(),
            )

        matching_options.append(options)

    best_selection = None
    best_subtotal = -1

    def search(index, selected, used_ids):
        nonlocal best_selection, best_subtotal

        if index == len(matching_options):
            subtotal = sum(
                unit.price_minor for unit in selected
            )

            selected_ids = tuple(
                sorted(unit.unit_id for unit in selected)
            )
            best_ids = (
                tuple(sorted(unit.unit_id for unit in best_selection))
                if best_selection is not None
                else None
            )

            if (
                subtotal > best_subtotal
                or (
                    subtotal == best_subtotal
                    and (best_ids is None or selected_ids < best_ids)
                )
            ):
                best_subtotal = subtotal
                best_selection = list(selected)

            return

        for unit in matching_options[index]:
            if unit.unit_id in used_ids:
                continue

            search(
                index + 1,
                selected + [unit],
                used_ids | {unit.unit_id},
            )

    search(0, [], set())

    if best_selection is None:
        return DiscountApplication(
            rule_id=rule.rule_id,
            discount_minor=0,
            affected_unit_ids=(),
            unit_discounts=(),
        )

    discount = max(
        0,
        best_subtotal - rule.bundle_price_minor,
    )

    return DiscountApplication(
        rule_id=rule.rule_id,
        discount_minor=discount,
        affected_unit_ids=tuple(
            sorted(unit.unit_id for unit in best_selection)
        ),
        unit_discounts=(),
    )


def _calculate_order_benefit(
    rule_id: str,
    benefit_kind: str,
    benefit_value: int,
    cart: Cart,
    units: list[CartUnit],
) -> DiscountApplication:
    """Calculate an order-level fixed or percentage discount."""

    cart_total = cart.total_price.amount

    if benefit_kind == "percentage":
        discount = (cart_total * benefit_value) // 10000
    else:
        discount = benefit_value

    discount = min(discount, cart_total)

    return DiscountApplication(
        rule_id=rule_id,
        discount_minor=discount,
        affected_unit_ids=tuple(
            unit.unit_id for unit in units
        ),
        unit_discounts=(),
    )


def calculate_discount(
    rule: PromotionRule,
    cart: Cart,
) -> DiscountApplication:
    """
    Calculate the requested discount from one promotion.

    Eligibility must be checked before calling this function.
    Stacking and remaining unit capacity are handled separately.
    """

    units = expand_cart_units(cart)

    if isinstance(rule, PercentageDiscount):
        return _calculate_percentage(rule, units)

    if isinstance(rule, FixedDiscount):
        return _calculate_fixed(rule, units)

    if isinstance(rule, BuyXGetY):
        return _calculate_buy_x_get_y(rule, units)

    if isinstance(rule, BundlePrice):
        return _calculate_bundle(rule, units)

    if isinstance(rule, SpendThreshold):
        return _calculate_order_benefit(
            rule.rule_id,
            rule.benefit.kind,
            rule.benefit.value,
            cart,
            units,
        )

    if isinstance(rule, NthMonthlyVisit):
        return _calculate_order_benefit(
            rule.rule_id,
            rule.benefit.kind,
            rule.benefit.value,
            cart,
            units,
        )

    raise TypeError(
        f"Unsupported promotion type: {type(rule).__name__}"
    )


def fit_application_to_capacity(
    application: DiscountApplication,
    remaining_capacity: dict[str, int],
    unit_lookup: dict[str, CartUnit],
) -> DiscountApplication:
    """
    Convert a requested application into an actual application.

    Each unit can receive a discount only up to its remaining capacity.

    Explicit unit discounts are capped individually.
    Order-level and bundle discounts are distributed proportionally
    across their affected units using the largest remainder method.

    This function updates remaining_capacity in place.
    """

    if application.discount_minor < 0:
        raise ValueError("Discount cannot be negative")

    affected_ids = set(application.affected_unit_ids)

    unknown_ids = affected_ids - set(unit_lookup)

    if unknown_ids:
        raise ValueError(
            f"Unknown affected units: {sorted(unknown_ids)}"
        )

    if not affected_ids:
        if application.discount_minor > 0:
            raise ValueError(
                "Cannot apply a discount without affected units"
            )

        return DiscountApplication(
            rule_id=application.rule_id,
            discount_minor=0,
            affected_unit_ids=(),
            unit_discounts=(),
        )

    for unit_id in affected_ids:
        if remaining_capacity.get(unit_id, 0) < 0:
            raise ValueError("Remaining unit capacity cannot be negative")

    actual_discounts = []

    # Case 1: The calculator already produced unit-level discounts.
    if application.unit_discounts:
        explicit_total = sum(
            item.discount_minor
            for item in application.unit_discounts
        )

        if explicit_total != application.discount_minor:
            raise ValueError(
                "Application total does not match its unit discounts"
            )

        seen_ids = set()

        for item in sorted(
            application.unit_discounts,
            key=lambda value: value.unit_id,
        ):
            if item.unit_id not in affected_ids:
                raise ValueError(
                    "Unit discount references an unaffected unit"
                )

            if item.unit_id in seen_ids:
                raise ValueError("Duplicate unit discount")

            seen_ids.add(item.unit_id)

            unit = unit_lookup[item.unit_id]

            if item.line_id != unit.line_id:
                raise ValueError(
                    "Unit discount has an incorrect line ID"
                )

            if item.discount_minor < 0:
                raise ValueError(
                    "Unit discount cannot be negative"
                )

            applied = min(
                item.discount_minor,
                remaining_capacity[item.unit_id],
            )

            if applied > 0:
                actual_discounts.append(
                    UnitDiscount(
                        unit_id=item.unit_id,
                        line_id=unit.line_id,
                        discount_minor=applied,
                    )
                )

                remaining_capacity[item.unit_id] -= applied

    # Case 2: The calculator produced an order-level or bundle discount.
    else:
        eligible_units = [
            unit_lookup[unit_id]
            for unit_id in sorted(affected_ids)
            if remaining_capacity[unit_id] > 0
        ]

        total_capacity = sum(
            remaining_capacity[unit.unit_id]
            for unit in eligible_units
        )

        target_discount = min(
            application.discount_minor,
            total_capacity,
        )

        if target_discount > 0 and total_capacity > 0:
            shares = []

            for unit in eligible_units:
                capacity = remaining_capacity[unit.unit_id]
                numerator = target_discount * capacity

                base_amount = numerator // total_capacity
                remainder = numerator % total_capacity

                shares.append({
                    "unit": unit,
                    "capacity": capacity,
                    "amount": base_amount,
                    "remainder": remainder,
                })

            allocated = 0

            for share in shares:
                allocated += share["amount"]

            leftover = target_discount - allocated

            # Largest remainder first. Unit ID breaks ties.
            shares.sort(
                key=lambda item: (
                    -item["remainder"],
                    item["unit"].unit_id,
                )
            )

            for share in shares:
                if leftover == 0:
                    break

                if share["amount"] < share["capacity"]:
                    share["amount"] += 1
                    leftover -= 1

            if leftover != 0:
                raise AssertionError(
                    "Could not distribute the remaining discount"
                )

            for share in shares:
                amount = share["amount"]

                if amount <= 0:
                    continue

                unit = share["unit"]

                actual_discounts.append(
                    UnitDiscount(
                        unit_id=unit.unit_id,
                        line_id=unit.line_id,
                        discount_minor=amount,
                    )
                )

                remaining_capacity[unit.unit_id] -= amount

    actual_discounts.sort(
        key=lambda item: item.unit_id
    )

    return _create_application(
        application.rule_id,
        actual_discounts,
    )
