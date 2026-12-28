"""Fingerprint explicit relative output files inside the task, without executing them."""

import hashlib
import json
import sys
from pathlib import Path


def state(name):
    path = Path(name)
    if path.is_absolute() or ".." in path.parts or path.parts[:1] not in {
        ("output",), ("outputs",), ("deliverables",)
    }:
        return "unsupported"
    try:
        if any(p.is_symlink() for p in (path, *path.parents)):
            return "unsupported"
        if not path.exists():
            return "missing"
        if not path.is_file() or path.stat().st_size > 16 * 1024 * 1024:
            return "unsupported"
        digest = hashlib.sha256()
        with path.open("rb") as stream:
            for block in iter(lambda: stream.read(65536), b""):
                digest.update(block)
        return digest.hexdigest()
    except OSError:
        return "unsupported"


if __name__ == "__main__":
    print(json.dumps({p: state(p) for p in sys.argv[1:13]}))
