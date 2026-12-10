#!/usr/bin/env python3
"""Does the bank's loudness reading treat every kind of note alike?

    level_windows.py [--progs=24,25,...] [--secs=1.5] [--out=FILE.json]

The bank is balanced to GeneralUser GS on ONE reading (sfx_levels: the loudest
150 ms, K-weighted, re a piano C4). A plucked string spends its loudest 150 ms
on the pick; a sustained voice sits at that level all note long. This reads the
same notes (velocities 64 and 100, held --secs) three ways, ours and GU's, each
re the piano's C4 read the same way:

  peak   the loudest 150 ms (the bank's reading)
  half   the first 0.5 s from the onset, mean power
  held   the whole held note, mean power

and prints ours less GU's for each: where `held` is far under `peak`, our note
dies sooner than GU's and the bank's reading does not see it.
Ben, 2026-12-10: "the way we measure loudness is not reflecting plucked strings
equally" (the guitars too quiet in SHIRO).
"""
import json
import os
import sys
import tempfile

import numpy as np

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(HERE, "examples"))
sys.path.insert(0, HERE)

import crash_fit as C  # noqa: E402
import sfx_levels as S  # noqa: E402
from kit_levels import kweight  # noqa: E402

PLUCKED = (6, 15, 24, 25, 26, 27, 28, 29, 30, 31, 32, 33, 34, 45, 46, 104, 105, 106, 107, 108)
OTHERS = (1, 2, 4, 11, 16, 19, 21, 40, 48, 52, 56, 60, 65, 68, 71, 73, 80, 81)
SECS = [1.5]


def three(chs, sr):
    k = [kweight(np.asarray(c, np.float64), sr) for c in chs]
    p = sum(c * c for c in k)
    i0 = int(np.argmax(p > 1e-4 * p.max()))
    mean = lambda a, b: 10 * np.log10(p[i0 + int(a * sr):i0 + int(b * sr)].mean() + 1e-30)  # noqa: E731
    return (float(C.level(k, sr)), float(mean(0.0, 0.5)), float(mean(0.0, SECS[0])))


def main(argv):
    opt = dict(a[2:].split("=", 1) for a in argv if a.startswith("--") and "=" in a)
    SECS[0] = float(opt.get("secs", 1.5))
    progs = tuple(int(x) for x in opt["progs"].split(",")) if "progs" in opt else PLUCKED + OTHERS
    pk = tuple((p, S.KEY_OF.get(p, 60)) for p in progs)
    S.LEVEL[0] = three
    S.KIT = ()
    _nm = S.note_mid
    S.note_mid = lambda prog, key, vel, path: _nm(prog, key, vel, path, secs=SECS[0])
    rows = {}
    with tempfile.TemporaryDirectory() as d:
        for v in (64, 100):
            gu, ours = S.gu_levels(pk, v, d), S.our_levels(pk, v, d)
            for key in pk:
                if gu.get(key) is None or ours.get(key) is None:
                    continue
                rows.setdefault(key[0], []).append([(ours[key][i] - ours[S.REF][i]) - (gu[key][i] - gu[S.REF][i])
                                                    for i in range(3)])
    print("ours less GeneralUser GS, re each one's piano C4, dB (velocities 64 and 100 averaged)")
    print("prog   peak   half   held   held-peak")
    out = {}
    for p in progs:
        if p not in rows:
            continue
        m = np.mean(np.array(rows[p]), axis=0)
        out[p] = [float(x) for x in m]
        print("%4d %6.1f %6.1f %6.1f %8.1f   %s" % (p, m[0], m[1], m[2], m[2] - m[0], "plucked" if p in PLUCKED else ""))
    for name, grp in (("plucked", PLUCKED), ("others", OTHERS)):
        g = np.array([out[p] for p in grp if p in out])
        if len(g):
            print("%-8s median  peak %5.1f  half %5.1f  held %5.1f" % ((name,) + tuple(np.median(g, axis=0))))
    if "out" in opt:
        json.dump(out, open(opt["out"], "w"))


if __name__ == "__main__":
    main(sys.argv[1:])
