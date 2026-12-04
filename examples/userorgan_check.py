#!/usr/bin/env python3
"""A USER'S ORGAN ASSEMBLED (native/userorgan.cpp; the ORGAN BUILDER, Phase 2): an export's
GM 19 taken whole must be GM 19 to the byte; four of its ranks taken out of order, one
renamed, must each carry their own pipe, wind, draw, division and touch, the tremulant's index
and the default stops moved with them; a rank twice, or out of range, refused.

    python3 examples/userorgan_check.py [EXPORT.nvx]     (default ~/nvx/live.nvx)

Exit 1 if anything is off.
"""
import ctypes
import os
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)


def main(argv):
    import native as N
    L = N.lib()
    nvx = argv[1] if len(argv) > 1 else os.path.expanduser("~/nvx/live.nvx")
    f = L.nv_uorgan_selftest
    f.argtypes = [ctypes.c_char_p, ctypes.c_char_p, ctypes.c_int]
    f.restype = ctypes.c_int
    buf = ctypes.create_string_buffer(16384)
    wrong = f(nvx.encode(), buf, len(buf))
    print(buf.value.decode(errors="replace"), end="")
    print("the user's organ: %d wrong" % max(wrong, 0) if wrong >= 0 else "the user's organ: no check run")
    return 0 if wrong == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
