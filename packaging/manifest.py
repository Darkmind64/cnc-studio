# SPDX-License-Identifier: GPL-2.0-only
"""List of the files of the program, checked when it can't start"""
import hashlib
import os
import sys

root = os.path.join(sys.argv[1], "_internal")
rows = []
for folder, _dirs, files in os.walk(root):
    for f in files:
        path = os.path.join(folder, f)
        with open(path, "rb") as src:
            rows.append(f"{hashlib.sha256(src.read()).hexdigest()} "
                        f"{os.path.relpath(path, root)}")
with open(os.path.join(root, "files.txt"), "w", encoding="utf-8") as out:
    out.write("\n".join(sorted(rows)))
