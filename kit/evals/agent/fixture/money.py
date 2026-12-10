def total(prices):
    """Sum decimal price strings and return the total as a string with two decimals."""
    return f"{round(sum(float(p) for p in prices), 2):.2f}"
