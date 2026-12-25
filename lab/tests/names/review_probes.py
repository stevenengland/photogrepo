"""Reproduce two limits of the names prototype. Run with Python 3 on Linux.

Uses disposable files and user xattrs only. No mounts, root or running apps.
The expected observations describe the lab revision, not desired product behavior.
"""

import os
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "names"))
from names import Names, read_layer, sha


def prototype(root):
    return Names(str(root), str(root / "state.json"), {"app": {"policy": "follow"}}, "user")


def history(root, rename):
    model = prototype(root)
    originals = root / "originals"
    first = originals / ("a.jpg" if rename else "b.jpg")
    first.write_bytes(b"first")
    model.read_master()
    model.assign("app")
    if rename:
        first.rename(originals / "b.jpg")
    model.read_master()
    layer = str(root / "layer")
    model.build("app", layer)
    mapping = read_layer(layer, "user")

    (originals / "a.jpg").write_bytes(b"second")
    model.read_master()
    return mapping, sorted(model.assign("app"))


def replacement(root):
    model = prototype(root)
    path = root / "originals" / "a.jpg"
    path.write_bytes(b"first")
    model.read_master()
    before = path.stat()
    path.write_bytes(b"other")
    os.utime(path, ns=(before.st_atime_ns, before.st_mtime_ns))
    model.read_master()
    return model.st["photos"]["1"]["sha"] == sha(path)


if __name__ == "__main__":
    with TemporaryDirectory() as directory:
        base = Path(directory)
        moved, reserved = history(base / "moved", True)
        direct, available = history(base / "direct", False)
        print("Same read_layer result:", moved == direct, moved)
        print("After adding a.jpg, previously used vs unused:", reserved, available)
        print("Cached hash matches replacement:", replacement(base / "replacement"))
