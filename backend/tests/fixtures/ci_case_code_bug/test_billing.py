import pytest
from billing import split_bill


def test_split_bill_zero_people() -> None:
    with pytest.raises(ValueError):
        split_bill(100.0, 0)
