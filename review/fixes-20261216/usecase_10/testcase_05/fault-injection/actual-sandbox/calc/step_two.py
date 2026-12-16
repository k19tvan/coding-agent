"""Step two calculation module."""


def apply_offset(values: list[int], offset: int = 1) -> int:
    """Sum values after adding offset to each entry."""
    if not isinstance(values, list) or not values:
        raise ValueError("values must be non-empty")
    total = 0
    for item in values:
        total += item + offset
    return total
