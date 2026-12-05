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
    w2 = voiced(L, nvx)
    w3 = built(L, nvx)
    return 0 if wrong == 0 and w2 == 0 and w3 == 0 else 1


def built(L, nvx):
    """AN ORGAN BUILT FROM ITS DESCRIPTION (nv_uorgan_build): Audsley's organ described
    (organ_construct.describe_organ, as JSON) and built on the device from GM 19's kinds, its
    console from his organ scrambled, is his organ to the byte."""
    import subprocess
    js = subprocess.run([sys.executable, os.path.join(HERE, "examples", "organ_construct.py"), "--organ-json",
                         "audsley"], capture_output=True, text=True, check=True).stdout
    js = js[js.index("{"):]
    f = L.nv_uorgan_build_selftest
    f.argtypes = [ctypes.c_char_p, ctypes.c_char_p, ctypes.c_char_p, ctypes.c_int]
    f.restype = ctypes.c_int
    buf = ctypes.create_string_buffer(16384)
    wrong = f(nvx.encode(), js.encode(), buf, len(buf))
    print(buf.value.decode(errors="replace"), end="")
    print("an organ built from its description: %d wrong" % max(wrong, 0) if wrong >= 0
          else "an organ built from its description: no check run")
    return wrong if wrong >= 0 else 1


def pairs():
    """Audsley's ranks, each "its rank|its class=GM 19's rank of its kind" (his classes are GM 19's
    kinds with only a baked rank's fields: organ_construct.RANK_FIELDS)."""
    sys.path.insert(0, os.path.join(HERE, "examples"))
    import organ_specs as OS
    import tonelib as T
    gm = {getattr(T, c): rank for c, (_s, rank, _sp, _l) in OS.ORGANS["baroque"]["classes"].items()}
    out = []
    for c, (_s, rank, _sp, _l) in OS.ORGANS["audsley"]["classes"].items():
        out.append("%s|%s=%s" % (rank, c, gm[getattr(T, c).__mro__[1]]))
    return ";".join(out)


def voiced(L, nvx):
    """A BAKED RANK'S PIPE (nv_uorgan_voice_pipe): each of Audsley's ranks rebuilt from GM 19's
    pipe of its kind and its own tables, gain and speech is his pipe, to the byte."""
    f = L.nv_uorgan_voice_selftest
    f.argtypes = [ctypes.c_char_p, ctypes.c_char_p, ctypes.c_char_p, ctypes.c_int]
    f.restype = ctypes.c_int
    buf = ctypes.create_string_buffer(65536)
    wrong = f(nvx.encode(), pairs().encode(), buf, len(buf))
    print(buf.value.decode(errors="replace"), end="")
    print("a baked rank's pipe: %d wrong" % max(wrong, 0) if wrong >= 0 else "a baked rank's pipe: no check run")
    return wrong if wrong >= 0 else 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
