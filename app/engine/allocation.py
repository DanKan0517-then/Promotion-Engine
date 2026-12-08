
from dataclasses import dataclass

from app.domain.cart import Cart
from app.engine.discount_calculator import DiscountApplication


@dataclass(frozen=True)
class LineDiscount:
    line_id: str
    discount_minor: int


def allocate_discount_to_lines(
    application: DiscountApplication,
    cart: Cart,
) -> tuple[LineDiscount, ...]:
    """
    Allocate a promotion's discount across eligible cart lines.

    Explicit unit discounts are preserved.
    Any remaining discount is distributed proportionally
    using the largest remainder method.
    """

    # 1. Build a lookup of every cart unit.
    unit_lookup = {}

    for line in cart.lines:
        for index in range(line.quantity):
            unit_id = f"{line.line_id}#{index + 1}"

            unit_lookup[unit_id] = {
                "line_id": line.line_id,
                "price": line.unit_price.amount,
            }

    # 2. Identify the units affected by this promotion.
    affected_ids = set(application.affected_unit_ids)

    if application.discount_minor < 0:
        raise ValueError("Discount cannot be negative")

    if not affected_ids and application.discount_minor > 0:
        raise ValueError("Cannot allocate a discount without affected units")

    unknown_ids = affected_ids - set(unit_lookup)

    if unknown_ids:
        raise ValueError(
            f"Unknown affected units: {sorted(unknown_ids)}"
        )

    # 3. Initialize line-level discount totals.
    line_discounts = {
        line.line_id: 0
        for line in cart.lines
    }

    # 4. Validate explicit unit discounts and record their unit IDs.
    seen_discount_units = set()

    for unit_discount in application.unit_discounts:
        if unit_discount.unit_id not in affected_ids:
            raise ValueError(
                "Unit discount references an unaffected unit"
            )

        if unit_discount.unit_id in seen_discount_units:
            raise ValueError("Duplicate unit discount")

        if unit_discount.discount_minor < 0:
            raise ValueError("Unit discount cannot be negative")

        unit = unit_lookup[unit_discount.unit_id]

        if unit_discount.line_id != unit["line_id"]:
            raise ValueError("Unit discount has an incorrect line ID")

        if unit_discount.discount_minor > unit["price"]:
            raise ValueError("Unit discount cannot exceed unit price")

        seen_discount_units.add(unit_discount.unit_id)

        line_discounts[unit["line_id"]] += (
            unit_discount.discount_minor
        )

    # 5. Calculate remaining eligible capacity.
    # Units with explicit discounts are excluded because their
    # discounts have already been allocated.
    line_capacity = {
        line.line_id: 0
        for line in cart.lines
    }

    for unit_id in affected_ids:
        if unit_id in seen_discount_units:
            continue

        unit = unit_lookup[unit_id]
        line_capacity[unit["line_id"]] += unit["price"]

    # 6. Calculate how much discount remains to be distributed.
    existing_discount = sum(line_discounts.values())

    remaining_discount = (
        application.discount_minor - existing_discount
    )

    if remaining_discount < 0:
        raise ValueError(
            "Unit discounts exceed the application discount"
        )

    total_capacity = sum(line_capacity.values())

    if remaining_discount > total_capacity:
        raise ValueError(
            "Discount exceeds the remaining eligible value"
        )

    # 7. Distribute the remaining discount proportionally.
    if remaining_discount > 0:
        shares = []

        for line_id, capacity in line_capacity.items():
            if capacity <= 0:
                continue

            numerator = remaining_discount * capacity

            base_amount = numerator // total_capacity
            remainder = numerator % total_capacity

            shares.append({
                "line_id": line_id,
                "amount": base_amount,
                "remainder": remainder,
                "capacity": capacity,
            })

        # Apply each line's initial integer allocation.
        for share in shares:
            line_discounts[share["line_id"]] += share["amount"]

        allocated = sum(
            share["amount"]
            for share in shares
        )

        leftover = remaining_discount - allocated

        # 8. Distribute leftover paise.
        # Highest fractional remainder gets the first extra paisa.
        # Ties are resolved by descending line ID.
        shares.sort(
            key=lambda item: (
                item["remainder"],
                item["line_id"],
            ),
            reverse=True,
        )

        for share in shares:
            if leftover == 0:
                break

            if share["amount"] < share["capacity"]:
                line_discounts[share["line_id"]] += 1
                share["amount"] += 1
                leftover -= 1

        if leftover != 0:
            raise ValueError(
                "Could not distribute the remaining discount"
            )

    # 9. Build deterministic output.
    result = tuple(
        LineDiscount(
            line_id=line_id,
            discount_minor=discount,
        )
        for line_id, discount in sorted(line_discounts.items())
    )

    # 10. Verify the allocation.
    if sum(
        item.discount_minor for item in result
    ) != application.discount_minor:
        raise AssertionError(
            "Allocated discounts do not equal total discount"
        )

    line_lookup = {
        line.line_id: line
        for line in cart.lines
    }

    for item in result:
        if item.discount_minor > line_lookup[item.line_id].total_price.amount:
            raise AssertionError(
                "Line discount exceeds line total"
            )

    return result
