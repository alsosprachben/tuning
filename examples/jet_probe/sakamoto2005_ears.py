"""The ears' and the beard's air mass from the flow's spreading outside a mouth B wide, W high: cylindrical about the
slot out to B/2, spherical beyond. Side plates (ears) of projection e keep it cylindrical out to e if e > B/2;
a plate under the mouth (the box ear's, a beard) of projection eb halves the angle out to eb."""
import sys, math
sys.path[:0] = ["examples", "."]
import numpy as np, fluepipe_sim as F
d = 0.0436; B = 0.0321; W = 0.0087
s = dict(d_c=d, halve=1e9, mouth=B / (math.pi * d), cutup=W / B, flue=0.65e-3 / d, pressure=265.0, end="open", offset=1.0,
         ising=99.0, windway_min=1e-4, nicks=1.0)
F.CUT_PHASE_MAX = 99.0
g = F.geometry(s, 195.8)
mm0 = F.mouth_mass
meas = {"no ear": (193.8, 388.9, 594.9, 797.4, 1002.0, 1211.9), "ear": (193.8, 386.9, 594.9, 796.7, 1001.3, 1209.9),
        "box ear": (191.1, 380.9, 592.8, 794.0, 997.9, 1203.8)}
def extra(e, eb):
    m = 0.0
    if e > B / 2:
        m += F.RHO / (math.pi * B) * (math.log(2 * e / B) - (1 - B / (2 * e)))     # cylindrical where it was spherical (r from B/2 to e)
    if eb > W / 2:
        m += F.RHO / (math.pi * B) * math.log(min(eb, max(B / 2, e)) / (W / 2))   # half the angle: the cylindrical part's mass again
    return m
L = None
for name, e, eb in (("no ear", 0, 0), ("ear", 0.012, 0), ("box ear", 0.012, 0.012), ("big ear 24 mm", 0.024, 0)):
    F.mouth_mass = lambda g_, x=extra(e, eb): mm0(g_) + x
    if L is None:
        L = F.tuned_length(g, 195.8); F.tuned_length = lambda g_, f_: L
    md = F.pipe_modes(g, 195.8)[1]
    print("%-14s model %s" % (name, " ".join("%7.1f" % x[0] for x in md[:6])))
    if name in meas:
        print("%-14s meas. %s" % ("", " ".join("%7.1f" % x for x in meas[name])))
