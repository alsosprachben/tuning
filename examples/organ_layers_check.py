#!/usr/bin/env python3
"""THE BUILDER's LAYERS (native/organlib.h; Ben 2026-12-05: pipes, ranks and divisions separate, a
stop assigns a rank to a division of an organ): every built-in organ description split into its
layers and compiled back must be the same description to the byte.

And on the device (with an export): each built-in compiled from its layers, its console made from
its divisions (nv_uorgan_console), is the organ built on its frame to the byte; an organ of two
sources (the church organ's manuals with Audsley's Pedal) builds with four keyboards.

    python3 examples/organ_layers_check.py [EXPORT.nvx]
"""
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def device(export):
    sys.path[:0] = [os.path.join(HERE, "examples"), HERE]
    import user_organ_check as U
    H = U.host(export, os.path.join(tempfile.mkdtemp(), "s.json"))
    H.render(0.3)
    r = H.call({"call": "organ_layers_check"})
    wrong = 0
    for c in r.get("checks", []):
        print("  %s %s" % ("ok   " if c["ok"] else "WRONG", c["what"]), flush=True)
        wrong += not c["ok"]
    if not r.get("checks"):
        print("  WRONG no checks: %s" % r.get("error"), flush=True)
        wrong += 1
    print("organ layers on the device: %d wrong" % wrong, flush=True)
    os._exit(1 if wrong else 0)


def main():
    exe = os.path.join(tempfile.mkdtemp(prefix="olib_"), "organ_layers_check")
    subprocess.check_call(["g++", "-std=c++17", "-O1", "-I" + os.path.join(HERE, "native"),
                           os.path.join(HERE, "examples", "organ_layers_check.cpp"), "-o", exe])
    organs = [os.path.join(HERE, "ui", "organs", f + ".json") for f in ("audsley", "baroque", "saintguilhem", "german")]
    rc = subprocess.call([exe] + organs)
    if len(sys.argv) > 1:
        sys.stdout.flush()
        device(sys.argv[1])
    return rc


if __name__ == "__main__":
    sys.exit(main())
