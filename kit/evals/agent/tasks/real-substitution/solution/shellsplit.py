import re

SEPARATORS = re.compile(r"\|\||&&|;|\||\n")


def split_commands(command):
    """Split a shell command line into the commands it runs (on ; && || | and newlines)."""
    return SEPARATORS.split(command)


SUBSTITUTION = re.compile(r"\$\(([^()]*)\)|`([^`]*)`")


def substitutions(command):
    """Bodies of $(...) and `...` substitutions, innermost first for nested $(...)."""
    bodies = []
    while True:
        found = [a or b for a, b in SUBSTITUTION.findall(command)]
        if not found:
            return bodies
        bodies += found
        command = SUBSTITUTION.sub("SUBST", command)
