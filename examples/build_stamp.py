#!/usr/bin/env python3
"""THE BUILD's STAMP (Ben, 2026-12-09: "add the version to the Setup card"): ui/build.json --
the commit and the day the tree was built from, and the store's build number where a
package has one -- read by the Setup card beside ui/version.json's version (nui/setup.h).
Written by each build (native.build_nvlive, native.build_ios, android/build_apk.py) into
the UI's folder, which every package carries whole; never committed.

    python3 examples/build_stamp.py [CODE]
"""
import json
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def version():
    with open(os.path.join(ROOT, "ui", "version.json")) as f:
        return json.load(f)["version"]


def stamp(code=None):
    def git(*a):
        try:
            return subprocess.run(("git",) + a, cwd=ROOT, capture_output=True, text=True, timeout=20).stdout.strip()
        except (OSError, subprocess.SubprocessError):
            return ""
    commit = git("rev-parse", "--short", "HEAD")
    if commit and git("status", "--porcelain", "--untracked-files=no"):
        commit += "+"                       # (built with changes not committed)
    d = {"commit": commit, "date": git("log", "-1", "--format=%cs"), "code": str(code) if code else ""}
    path = os.path.join(ROOT, "ui", "build.json")
    with open(path, "w") as f:
        json.dump(d, f)
        f.write("\n")
    return d


if __name__ == "__main__":
    print(stamp(sys.argv[1] if len(sys.argv) > 1 else None))
