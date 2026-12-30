"""Run delivered Python scripts once in a disposable copy of the project, inside the task.

Usage: python3 -I -B - SECONDS PATH ...   Prints one JSON row per script.
status: ok | failed | unchecked. Only "failed" means the script itself broke.
"""

import json
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
from pathlib import Path

MAX_BYTES, MAX_FILES = 200 << 20, 4000
NEEDS_ARGS = re.compile(r"arguments are required|sys\.argv\[|^usage:", re.IGNORECASE | re.MULTILINE)


def small_enough(root):
    size = count = 0
    for folder, _, names in os.walk(root):
        for name in names:
            count += 1
            try:
                size += os.lstat(os.path.join(folder, name)).st_size
            except OSError:
                pass
            if size > MAX_BYTES or count > MAX_FILES:
                return False
    return True


def without_links(folder, names):
    # A link could lead a write back into the real project.
    return [n for n in names if os.path.islink(os.path.join(folder, n))]


def check(name, seconds):
    row = {"path": name[:1024], "status": "unchecked", "detail": ""}
    script = Path(name).absolute()
    if script.is_symlink() or not script.is_file():
        row["detail"] = "Not a regular file"
        return row
    root = Path.cwd()
    if root == Path("/") or root not in script.parents:
        root = script.parent
    source = script.read_bytes()
    if any(os.fsencode(str(p)) + b"/" in source for p in {root, root.resolve()}):
        row["detail"] = "Uses absolute project paths, so it was not run on a copy. Run it yourself."
        return row
    if root == Path("/") or not small_enough(root):
        row["detail"] = "Project too large to copy. Run it yourself."
        return row
    with tempfile.TemporaryDirectory(prefix="rivet-run-") as scratch:
        copy = Path(scratch) / "project"
        shutil.copytree(root, copy, ignore=without_links)
        with open(Path(scratch) / "log", "w+b") as log:
            child = subprocess.Popen(
                [sys.executable, str(copy / script.relative_to(root))],
                cwd=copy, stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT,
                start_new_session=True,
            )
            try:
                code = child.wait(seconds)
            except subprocess.TimeoutExpired:
                code = None
            try:
                os.killpg(child.pid, signal.SIGKILL)
            except (ProcessLookupError, PermissionError):
                pass
            child.wait()
            log.seek(max(0, log.seek(0, 2) - 1500))
            text = log.read().decode("utf-8", "replace").replace(str(copy), ".").strip()
    if code is None:
        row["detail"] = f"Still running after {seconds} s. Check any stated run time limit."
    elif code == 0:
        row["status"] = "ok"
    elif NEEDS_ARGS.search(text):
        row["detail"] = "Needs command-line arguments. Run it with the expected ones."
    else:
        row.update(status="failed", detail=f"Exit {code}: {text}")
    return row


if __name__ == "__main__":
    limit = max(1, int(sys.argv[1]))
    rows = []
    for item in sys.argv[2:6]:
        try:
            rows.append(check(item, limit))
        except (OSError, shutil.Error, ValueError) as exc:
            rows.append({"path": item[:1024], "status": "unchecked", "detail": type(exc).__name__})
    print(json.dumps(rows))
