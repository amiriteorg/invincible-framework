"""Deny shell commands that delete or overwrite protected evidence."""
from shellsplit import split_commands

PROTECTED = (".agents/evidence",)
DESTRUCTIVE = ("rm", "mv", "truncate", "shred")


def _destructive(segment):
    words = segment.split()
    return bool(words) and words[0] in DESTRUCTIVE and any(p in w for w in words[1:] for p in PROTECTED)


def denied(command):
    """True when any command on the line would destroy protected evidence."""
    return any(_destructive(segment) for segment in split_commands(command))
