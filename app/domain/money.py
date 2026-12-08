
from dataclasses import dataclass


@dataclass(frozen=True)
class Money:
    """
    Represents money using integer minor units.

    Example:
        ₹149.99 = Money(14999)
    """

    amount: int

    def __post_init__(self):
        if isinstance(self.amount, bool) or not isinstance(self.amount, int):
            raise TypeError("Money amount must be an integer")

    def __add__(self, other: "Money") -> "Money":
        if not isinstance(other, Money):
            return NotImplemented

        return Money(self.amount + other.amount)

    def __sub__(self, other: "Money") -> "Money":
        if not isinstance(other, Money):
            return NotImplemented

        return Money(self.amount - other.amount)

    def __lt__(self, other: "Money") -> bool:
        if not isinstance(other, Money):
            return NotImplemented

        return self.amount < other.amount

    def __str__(self) -> str:
        return f"{self.amount // 100}.{self.amount % 100:02d}"
