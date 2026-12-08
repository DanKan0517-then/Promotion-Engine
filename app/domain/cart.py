
from dataclasses import dataclass
from app.domain.money import Money


@dataclass(frozen=True)
class CartLine:
    line_id: str
    product_id: str
    category_id: str
    unit_price: Money
    quantity: int

    def __post_init__(self):
        if not self.line_id.strip():
            raise ValueError("Line ID cannot be empty")

        if not self.product_id.strip():
            raise ValueError("Product ID cannot be empty")

        if not self.category_id.strip():
            raise ValueError("Category ID cannot be empty")

        if self.unit_price.amount < 0:
            raise ValueError("Unit price cannot be negative")

        if isinstance(self.quantity, bool) or not isinstance(self.quantity, int):
            raise TypeError("Quantity must be an integer")

        if self.quantity <= 0:
            raise ValueError("Quantity must be positive")

    @property
    def total_price(self) -> Money:
        return Money(self.unit_price.amount * self.quantity)

    def unit_ids(self) -> list[str]:
        return [
            f"{self.product_id}#{i + 1}"
            for i in range(self.quantity)
        ]


@dataclass(frozen=True)
class Cart:
    cart_id: str
    customer_id: str
    branch_id: str
    lines: tuple[CartLine, ...]

    def __post_init__(self):
        if not self.cart_id.strip():
            raise ValueError("Cart ID cannot be empty")

        if not self.customer_id.strip():
            raise ValueError("Customer ID cannot be empty")

        if not self.branch_id.strip():
            raise ValueError("Branch ID cannot be empty")

        if not self.lines:
            raise ValueError("Cart must contain at least one line")

        line_ids = [line.line_id for line in self.lines]

        if len(line_ids) != len(set(line_ids)):
            raise ValueError("Cart line IDs must be unique")

    @property
    def total_price(self) -> Money:
        total = sum(line.total_price.amount for line in self.lines)
        return Money(total)

    @property
    def total_quantity(self) -> int:
        return sum(line.quantity for line in self.lines)
