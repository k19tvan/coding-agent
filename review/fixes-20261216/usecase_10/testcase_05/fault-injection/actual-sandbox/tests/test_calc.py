import pytest
from calc import apply_offset, summarize_batch


def test_summarize_batch():
    assert summarize_batch([1, 2, 3]) == 12
    with pytest.raises(ValueError):
        summarize_batch([-1])


def test_apply_offset():
    assert apply_offset([1, 2, 3], offset=1) == 9
