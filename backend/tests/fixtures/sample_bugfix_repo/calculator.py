"""calculator.py - sample module with an intentional discount bug for BugFixAgent testing."""


def add(a: float, b: float) -> float:
    return a + b


def multiply(a: float, b: float) -> float:
    return a * b


def calculate_total(items: list[float], discount_percent: float = 0.0) -> float:
    """Calculate total price after discount_percent (expected 0-100).

    Bug: negative discount_percent is not rejected and silently increases the total.
    """
    if not items:
        return 0.0
    subtotal = sum(items)
    return subtotal * (1 - discount_percent / 100)
