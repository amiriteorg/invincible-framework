import re


def slugify(text):
    """Lowercase ASCII words joined by single dashes."""
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
