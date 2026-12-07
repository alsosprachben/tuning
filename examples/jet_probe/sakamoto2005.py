"""Sakamoto, Yoshikawa & Angster 2005 (Forum Acusticum), pipe I, a narrow string pipe WITHOUT ears: 793 mm x 43.6 mm,
mouth 32.1 x 8.7 mm, flue 0.65 mm, 590 Pa in the chest (the foot about 250 Pa, fig. 6), sounding 195.8 Hz;
measured eigenmodes 193.8 388.9 594.9 797.4 1002.0 1211.9 Hz (ratios 1 2.007 3.069 4.115 5.170 6.253)."""
import sys, math, os
sys.path[:0] = ["examples", "."]
import numpy as np, fluepipe_sim as F
F.CUT_PHASE_MAX = 99.0
d = 0.0436
for p in (200.0, 250.0, 300.0):
    s = dict(d_c=d, halve=1e9, mouth=0.0321 / (math.pi * d), cutup=8.7 / 32.1, flue=0.65e-3 / d, pressure=p, end="open",
             offset=float(sys.argv[1]) if len(sys.argv) > 1 else 1.0, ising=99.0, windway_min=1e-4, nicks=float(os.environ.get('NICKS', '1')))
    r = F.steady(s, 195.8, nh=12); g = r[3]["g"]
    md = F.pipe_modes(g, 195.8)[1]
    if p == 200.0:
        print("geometry: B %.1f mm W(cut-up) %.1f mm h(flue) %.2f mm  L %.0f mm (measured 793)" % (g["B"]*1e3, g["W"]*1e3, g["h"]*1e3, r[3]["L"]*1e3))
        print("modes: " + "  ".join("%.1f (%.3f)" % (x[0], x[0] / md[0][0]) for x in md[:6]))
    print("%3.0f Pa: %s  %.1f Hz | %s" % (p, "sounds" if F.sounding(r) else "silent", r[0], " ".join("%3.0f" % v for v in r[1][:10])), flush=True)
