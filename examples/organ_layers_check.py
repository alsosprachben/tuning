#!/usr/bin/env python3
"""THE BUILDER's LAYERS (native/organlib.h; Ben 2026-12-05: pipes, ranks and divisions separate, a
stop assigns a rank to a division of an organ): every built-in organ description split into its
layers and compiled back must be the same description to the byte.

    python3 examples/organ_layers_check.py
"""
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def main():
    exe = os.path.join(tempfile.mkdtemp(prefix="olib_"), "organ_layers_check")
    subprocess.check_call(["g++", "-std=c++17", "-O1", "-I" + os.path.join(HERE, "native"),
                           os.path.join(HERE, "examples", "organ_layers_check.cpp"), "-o", exe])
    organs = [os.path.join(HERE, "ui", "organs", f + ".json") for f in ("audsley", "baroque")]
    return subprocess.call([exe] + organs)


if __name__ == "__main__":
    sys.exit(main())
