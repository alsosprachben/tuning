"""Sakamoto's pipe I: what one microphone hears -- the mouth and the open end are two sources 0.8 m apart."""
import sys, math, os
sys.path[:0] = ["examples", "."]
import numpy as np, fluepipe_sim as F
F.CUT_PHASE_MAX = 99.0
d = 0.0436
for off in (1.0, 1.5):
    s = dict(d_c=d, halve=1e9, mouth=0.0321 / (math.pi * d), cutup=8.7 / 32.1, flue=0.65e-3 / d, pressure=265.0, end="open", offset=off, ising=99.0, windway_min=1e-4, nicks=float(os.environ.get('NICKS', '1')))
    r = F.steady(s, 195.8, nh=12); g = r[3]["g"]; Q = r[3]["Q"][:10]; fr = r[0]; L = r[3]["L"]
    m = np.arange(1, len(Q) + 1); er = F.end_ratio(*F._sections(g, L), m * fr); k = 2 * math.pi * m * fr / F.C
    def db(p): p = np.abs(p); return " ".join("%4.0f" % v for v in 20 * np.log10(p / p[0] + 1e-12))
    print("lip %.1f  end/mouth flow per harmonic: %s" % (off, " ".join("%.2f<%+.0f" % (abs(e), math.degrees(np.angle(e))) for e in er[:6])))
    print("   power sum (the model's)  %s" % db(m * np.abs(Q) * np.sqrt(1 + np.abs(er) ** 2)))
    print("   mouth alone              %s" % db(m * Q))
    print("   open end alone           %s" % db(m * Q * er))
    for name, (x, y) in (("1 m in front of the mouth", (0.0, 1.0)), ("1 m in front of the middle", (L / 2, 1.0)), ("0.3 m in front of the mouth", (0.0, 0.3)), ("2 m, 45 deg above", (L / 2 + 1.4, 1.4))):
        r1 = math.hypot(x, y); r2 = math.hypot(x - L, y)
        print("   %-26s %s" % (name, db(m * (Q * np.exp(-1j * k * r1) / r1 - Q * er * np.exp(-1j * k * r2) / r2))))
print("   measured                    0    3  -10  -17  -24  -42  -46  -40  -37  -38")
