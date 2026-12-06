"""calculator.py - sample module with real bugs for live /ci testing."""


def divide(a: float, b: float) -> float:
    """Divide a by b (bug: missing b == 0 guard)."""
    return a / b


def calculate_total(items: list[float], discount_percent: float = 0.0) -> float:
    """Calculate total after discount (bug: negative discount is not rejected)."""
    if not items:
        return 0.0
    return sum(items) * (1 - discount_percent / 100)
