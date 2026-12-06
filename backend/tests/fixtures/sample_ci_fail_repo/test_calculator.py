import pytest
from calculator import calculate_total, divide


def test_divide_normal() -> None:
    assert divide(10, 2) == 5.0


def test_divide_by_zero_raises() -> None:
    with pytest.raises(ZeroDivisionError):
        divide(10, 0)


def test_negative_discount_raises_value_error() -> None:
    with pytest.raises(ValueError):
        calculate_total([100.0], discount_percent=-10.0)
