#!/usr/bin/env python3
"""How far do the GM sets on this machine agree on a program's level?

    gm_set_balance.py [--progs=24,25,...]

Each program's note (sfx_levels' key for it, velocities 64 and 100) through
FluidR3, GeneralUser GS and MuseScore General, K-weighted loudest 150 ms, re
that set's own piano C4. The bank is balanced to GeneralUser alone; where the
other two agree with each other and not with it, GeneralUser is the odd one.
(Ben, 2026-12-10: GeneralUser's own comparison with Roland may be off.)
"""
import os
import sys
import tempfile

import numpy as np

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(HERE, "examples"))
sys.path.insert(0, HERE)

import sfx_levels as S  # noqa: E402
from gm_release import SETS  # noqa: E402

FAMILIES = (("pianos", (1, 2, 3, 4, 5)), ("chromatic", (6, 8, 11, 12, 13)), ("organs", (16, 19, 21)),
            ("guitars", (24, 25, 26, 27, 28, 29, 30)), ("basses", (32, 33, 34, 35, 38)),
            ("strings", (40, 42, 45, 46, 48)), ("voices/brass", (52, 56, 57, 60, 61)),
            ("reeds/pipes", (65, 68, 71, 73)), ("leads/pads", (80, 81, 88, 89)))


def main(argv):
    opt = dict(a[2:].split("=", 1) for a in argv if a.startswith("--") and "=" in a)
    fams = (("asked", tuple(int(x) for x in opt["progs"].split(","))),) if "progs" in opt else FAMILIES
    progs = tuple((p, S.KEY_OF.get(p, 60)) for _, ps in fams for p in ps)
    sets = [(n, p) for n, p in SETS if p and os.path.exists(p)]
    lv = {}
    with tempfile.TemporaryDirectory() as d:
        for n, sf in sets:
            per = []
            for v in (64, 100):
                r = S.sf_levels(sf, progs, v, d)
                per.append({k: (r[k][1] - r[S.REF][1]) if r.get(k) is not None else np.nan for k in progs})
            lv[n] = {k: float(np.nanmean([q[k] for q in per])) for k in progs}
    names = [n for n, _ in sets]
    print("K level re each set's piano C4, dB; last column GeneralUser less the other two's mean")
    print("prog  " + "".join("%10s" % n[:9] for n in names) + "   GU-others")
    for fam, ps in fams:
        ds = []
        for p in ps:
            k = (p, S.KEY_OF.get(p, 60))
            oth = np.nanmean([lv[n][k] for n in names if not n.startswith("GeneralUser")])
            g = next(lv[n][k] for n in names if n.startswith("GeneralUser"))
            ds.append(g - oth)
            print("%4d  " % p + "".join("%10.1f" % lv[n][k] for n in names) + "%10.1f" % (g - oth))
        print("  %-14s GeneralUser less the others, median %.1f dB" % (fam, float(np.nanmedian(ds))))


if __name__ == "__main__":
    main(sys.argv[1:])
