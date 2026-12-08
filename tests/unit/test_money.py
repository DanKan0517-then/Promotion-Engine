
import pytest

from app.domain.money import Money


def test_money_addition():
    assert Money(1000) + Money(500) == Money(1500)


def test_money_subtraction():
    assert Money(1000) - Money(300) == Money(700)


def test_money_comparison():
    assert Money(500) < Money(1000)


def test_money_string_format():
    assert str(Money(14999)) == "149.99"


def test_money_rejects_float():
    with pytest.raises(TypeError):
        Money(10.5)
