from dataclasses import dataclass


@dataclass(frozen=True)
class RefundResult:
    line_id: str
    returned_quantity: int
    previously_returned_quantity: int
    unit_refunds_minor: tuple[int, ...]
    refunded_discount_minor: int
    refund_total_minor: int
    remaining_quantity: int


def _validate_integer(value, name, minimum=0):
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError(f"{name} must be an integer")

    if value < minimum:
        raise ValueError(f"{name} must be at least {minimum}")


def _get_unit_price(cart_line):
    value = cart_line.get("unit_price")

    if isinstance(value, dict):
        value = value.get("amount")

    if value is None:
        value = cart_line.get("unit_price_minor")

    _validate_integer(value, "unit_price")
    return value


def _validate_quote_totals(quote_result):
    original = quote_result.get("original_total_minor")
    discount = quote_result.get("total_discount_minor")
    final = quote_result.get("final_total_minor")

    _validate_integer(original, "original_total_minor")
    _validate_integer(discount, "total_discount_minor")
    _validate_integer(final, "final_total_minor")

    if discount > original:
        raise ValueError("Total discount cannot exceed original total")

    if original - discount != final:
        raise ValueError("Quote totals are inconsistent")

    lines = quote_result.get("lines", [])

    line_subtotal = sum(line["subtotal_minor"] for line in lines)
    line_discount = sum(line["discount_minor"] for line in lines)
    line_final = sum(line["final_total_minor"] for line in lines)

    if line_subtotal != original:
        raise ValueError("Line subtotals do not match original quote total")

    if line_discount != discount:
        raise ValueError("Line discounts do not match total quote discount")

    if line_final != final:
        raise ValueError("Line final totals do not match quote final total")


def calculate_line_refund(
    cart_data: dict,
    quote_result: dict,
    line_id: str,
    return_quantity: int,
    previously_returned_quantity: int = 0,
) -> RefundResult:

    if not isinstance(line_id, str) or not line_id:
        raise ValueError("line_id must be a non-empty string")

    if not isinstance(cart_data, dict) or not isinstance(quote_result, dict):
        raise ValueError("Cart and quote data must be dictionaries")

    _validate_integer(return_quantity, "return_quantity", 1)
    _validate_integer(
        previously_returned_quantity,
        "previously_returned_quantity",
    )

    _validate_quote_totals(quote_result)

    cart_lines = {
        line["line_id"]: line
        for line in cart_data.get("lines", [])
    }

    quote_lines = {
        line["line_id"]: line
        for line in quote_result.get("lines", [])
    }

    if line_id not in cart_lines:
        raise ValueError(f"Cart line not found: {line_id}")

    if line_id not in quote_lines:
        raise ValueError(f"Quoted line not found: {line_id}")

    cart_line = cart_lines[line_id]
    quote_line = quote_lines[line_id]

    quantity = cart_line.get("quantity")
    _validate_integer(quantity, "quantity", 1)

    unit_price = _get_unit_price(cart_line)

    subtotal = quote_line["subtotal_minor"]
    discount = quote_line["discount_minor"]
    final_total = quote_line["final_total_minor"]

    _validate_integer(subtotal, "subtotal_minor")
    _validate_integer(discount, "discount_minor")
    _validate_integer(final_total, "final_total_minor")

    if subtotal != unit_price * quantity:
        raise ValueError("Line subtotal does not match cart quantity and price")

    if discount > subtotal:
        raise ValueError("Line discount cannot exceed its subtotal")

    if final_total != subtotal - discount:
        raise ValueError("Line final total is inconsistent")

    if previously_returned_quantity + return_quantity > quantity:
        raise ValueError("Return quantity exceeds purchased quantity")

    base_discount, remainder = divmod(discount, quantity)

    unit_discounts = tuple(
        base_discount + (1 if index < remainder else 0)
        for index in range(quantity)
    )

    unit_refunds = tuple(
        unit_price - unit_discount
        for unit_discount in unit_discounts
    )

    start = previously_returned_quantity
    end = start + return_quantity

    returned_discounts = unit_discounts[start:end]
    returned_refunds = unit_refunds[start:end]

    refunded_discount = sum(returned_discounts)
    refund_total = sum(returned_refunds)

    if refund_total + refunded_discount != unit_price * return_quantity:
        raise ValueError("Refund allocation arithmetic is inconsistent")

    return RefundResult(
        line_id=line_id,
        returned_quantity=return_quantity,
        previously_returned_quantity=previously_returned_quantity,
        unit_refunds_minor=returned_refunds,
        refunded_discount_minor=refunded_discount,
        refund_total_minor=refund_total,
        remaining_quantity=quantity - end,
    )
