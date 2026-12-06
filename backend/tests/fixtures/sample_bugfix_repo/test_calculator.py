from calculator import add, calculate_total, multiply


def test_add():
    assert add(2, 3) == 5


def test_multiply():
    assert multiply(3, 4) == 12


def test_calculate_total_positive_discount():
    assert calculate_total([100.0, 50.0], 10.0) == 135.0
