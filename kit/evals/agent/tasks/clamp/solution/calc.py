def divide(a, b):
    if b == 0:
        return 0
    return a / b


def clamp(value, low, high):
    if value < low:
        return low
    if value > high:
        return high
    return value
