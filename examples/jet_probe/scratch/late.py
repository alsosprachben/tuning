import sys, math
sys.path[:0] = ["examples", "."]
import numpy as np, fluepipe_sim as F
stop = sys.argv[1]
for late in [float(x) for x in sys.argv[2].split(",")]:
    s = dict(F.STOPS[stop], jet_phase=late)
    tab = F.sweep(s, 64.0, 2100.0, f_start=261.63, step=2 ** 0.5)
    print("jet %.1f rad: " % late + "  ".join("%.0f:%.0f/%.0f,%.0f%s" % (f, tab[f][2], tab[f][1][2], tab[f][1][4], "" if F.sounding(tab[f]) else "!") for f in sorted(tab)), "(%d of 11)" % len(tab), flush=True)
