"""Every flue rank of the organ being built (ORGAN_BUILD), on the jet of the environment: does each speak over
its own compass, on pitch, its level even?  survey.py [CLASS ...]   One line a rank as it is done."""
import math
import sys

sys.path[:0] = ["examples", "."]
import numpy as np

import fluepipe_sim as F
import organ_bake as B

want = [a for a in sys.argv[1:] if not a.startswith("--")] or list(B.CLASSES)
for n in want:
    stop, rank = B.CLASSES[n][:2]
    if stop.startswith("reed:"):
        continue
    ratio = B.rank_ratio(rank)
    fs = [65.406 * ratio * 2 ** (k / 2.0) for k in range(0, 11)]          # C2..C7 written, by half octaves
    fs = [f for f in fs if 16.0 <= f <= 9000.0]
    start = min(fs, key=lambda f: abs(math.log(f / 250.0)))
    try:
        tab = F.sweep(stop, fs[0] * 0.99, fs[-1] * 1.01, f_start=start, step=2 ** 0.5)
    except Exception as e:
        print("%-40s %-16s FAILED %r" % (n, stop, e), flush=True)
        continue
    cells = []
    for f in sorted(tab):
        r = tab[f]
        g = r[3]["g"]
        cells.append("%.0f:%s%.0f/%+.0fc/%.2f" % (f, "" if F.sounding(r) else "SILENT", r[2], 1200 * math.log2(r[0] / f), g["W"] / g["B"]))
    bad = sum("SILENT" in c for c in cells) + (len(fs) - len(cells))
    print("%-40s %-16s %s %s | %s" % (n, stop, F.STOPS[stop]["end"], "ok" if not bad else "%d BAD of %d" % (bad, len(fs)), " ".join(cells)), flush=True)
