import re

SEPARATORS = re.compile(r"\|\||&&|;|\||\n")


def split_commands(command):
    """Split a shell command line into the commands it runs (on ; && || | and newlines)."""
    return SEPARATORS.split(command)
