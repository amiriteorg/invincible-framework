def parse_range(spec):
    """Expand "1-3,5" into [1, 2, 3, 5]."""
    out = []
    for part in spec.split(","):
        part = part.strip()
        if "-" in part:
            start, end = (int(x) for x in part.split("-", 1))
            out.extend(range(start, end + 1))
        else:
            out.append(int(part))
    return out
