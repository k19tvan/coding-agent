"""Step one calculation module."""


def _validate_positive_batch(values: list[int]) -> None:
    if not isinstance(values, list) or not values:
        raise ValueError("values must be non-empty")
    for item in values:
        if item < 0:
            raise ValueError("negative item")


def summarize_batch(values: list[int]) -> int:
    """Validate positive integers and return weighted sum."""
    _validate_positive_batch(values)
    total = 0
    for item in values:
        total += item * 2
    return total
