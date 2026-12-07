import sys, math
sys.path[:0] = ["examples", "."]
import numpy as np, fluepipe_sim as F
F.CUT_PHASE_MAX = 99.0
stop = sys.argv[1]; f0 = float(sys.argv[2]) if len(sys.argv) > 2 else 261.63
x = None
for pk in (1.0, 0.8, 0.65, 0.5, 0.4, 0.3, 0.22, 0.16, 0.12):
    s = dict(F.STOPS[stop]); s["pressure"] *= pk
    r = F.steady(s, f0, nh=12, guess=x); g = r[3]["g"]
    if not F.sounding(r):
        print("wind x%.2f silent" % pk); break
    x = r[3]["sol"].x
    uj = math.sqrt(2*g["p"]/F.RHO)
    print("wind x%.2f (%4.0f Pa) phase %.2f rad  %+4.0f c  lvl %5.1f  v/u %.2f | %s" % (pk, g["p"], F._cut_phase(g["h"], g["p"], g["W"], f0), 1200*math.log2(r[0]/f0), r[2], abs(r[3]["Q"][0])/(g["B"]*g["W"])/uj, " ".join("%.0f" % v for v in r[1][:7])), flush=True)
