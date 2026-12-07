"""Sakamoto 2005 pipe I, no ears, steady at the measured foot pressure: the lip's place found from the measured
harmonics (figs 2, 3, 7 read together, dB re the ground tone): +3 -10 -17 -24 -42 -46 -40 -37 -38 for 2..10."""
import sys, math, os
sys.path[:0] = ["examples", "."]
import numpy as np, fluepipe_sim as F
F.CUT_PHASE_MAX = 99.0
T = np.array([3, -10, -17, -24, -42, -46, -40, -37, -38.0])
d = 0.0436
x = None
for off in [float(a) for a in sys.argv[1:]] or (0.3, 0.5, 0.7, 0.85, 1.0, 1.15, 1.3, 1.5, 1.8, 2.2):
    s = dict(d_c=d, halve=1e9, mouth=0.0321 / (math.pi * d), cutup=8.7 / 32.1, flue=0.65e-3 / d, pressure=265.0, end="open", offset=off, ising=99.0, windway_min=1e-4, nicks=float(os.environ.get('NICKS', '1')))
    r = None
    for gs in (x, None):
        try: r = F.steady(s, 195.8, nh=12, guess=gs)
        except Exception: r = None
        if r is not None and F.sounding(r): break
    if r is None or not F.sounding(r): print("offset %.2f silent" % off, flush=True); continue
    x = r[3]["sol"].x
    hm = np.array(r[1][1:10])
    print("offset %.2f  %.1f Hz | %s | rms miss 2-5: %.1f dB, 2-10: %.1f" % (off, r[0], " ".join("%4.0f" % v for v in r[1][:10]), math.sqrt(np.mean((hm[:4] - T[:4]) ** 2)), math.sqrt(np.mean((np.maximum(hm, -50) - T) ** 2))), flush=True)
print("measured            |    0    3  -10  -17  -24  -42  -46  -40  -37  -38")
