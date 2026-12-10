def add_tag(tag, tags=None):
    """Return the tag list with `tag` appended."""
    if tags is None:
        tags = []
    tags.append(tag)
    return tags
