#!/usr/bin/env python3
"""native/outring.h, the output's queue whose depth is moved while playing:
python3 tests/live/outring_check.py -- tests/live/outring_check.cpp built and run
(a paced reader and a writer on two threads, the target moved under them).
Exit 1 if any case is wrong."""
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))


def main():
    with tempfile.TemporaryDirectory() as d:
        exe = os.path.join(d, "outring_check")
        r = subprocess.run(["c++", "-O2", "-std=c++17", "-pthread", "-Wall", "-Wextra", os.path.join(HERE, "outring_check.cpp"), "-o", exe])
        if r.returncode:
            print("outring_check: did not build")
            return 1
        return subprocess.run([exe]).returncode


if __name__ == "__main__":
    sys.exit(main())
