"""Deny shell commands that delete or overwrite protected evidence."""
from shellsplit import SUBSTITUTION, split_commands, substitutions

PROTECTED = (".agents/evidence",)
DESTRUCTIVE = ("rm", "mv", "truncate", "shred")


def _destructive(segment):
    words = segment.split()
    return bool(words) and words[0] in DESTRUCTIVE and any(p in w for w in words[1:] for p in PROTECTED)


def denied(command):
    """True when any command on the line would destroy protected evidence, including commands
    run inside $(...) or `...`, quoted or not."""
    for body in substitutions(command):
        if any(_destructive(segment) for segment in split_commands(body)):
            return True
    rest = command
    while SUBSTITUTION.search(rest):
        rest = SUBSTITUTION.sub("SUBST", rest)
    return any(_destructive(segment) for segment in split_commands(rest))
