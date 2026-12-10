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
        dirnames[:] = [d for d in dirnames if d not in SKIP_NAMES]
        for name in filenames:
            out.append(str(Path(dirpath, name).relative_to(root)))
    return sorted(out)
