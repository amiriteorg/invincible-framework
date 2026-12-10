import os
from pathlib import Path

SKIP_NAMES = {".git", "node_modules", "__pycache__"}
SKIP_PATHS = {".agents/evidence"}


def skipped(path):
    """True for paths the scan must not visit: any SKIP_NAMES part, or under a SKIP_PATHS path."""
    posix = Path(path).as_posix()
    if any(posix == p or posix.startswith(p + "/") for p in SKIP_PATHS):
        return True
    return any(part in SKIP_NAMES for part in Path(path).parts)


def list_files(root):
    """Every file under root, relative and sorted, skipping what skipped() skips."""
    out = []
    for dirpath, dirnames, filenames in os.walk(root):
        here = Path(dirpath).relative_to(root)
        dirnames[:] = [d for d in dirnames if not skipped(here / d)]
        for name in filenames:
            rel = here / name
            if not skipped(rel):
                out.append(rel.as_posix())
    return sorted(out)
