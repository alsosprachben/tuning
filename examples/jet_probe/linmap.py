"""THE LOOP'S LINEAR GAIN against the jet's form, the cut-up and the windway: where does a pipe speak?
L(w) = Y(w) i w kdrv B Uj sech^2(y0/b) T(w) / Sm, T the jet's deflection at the lip per unit acoustic
velocity at the flue. A pipe starts where arg L = 0 and |L| > 1 near its first mode.
    python3 examples/jet_probe/linmap.py F0 H_MM [PRESSURE_PA]"""
import sys, math, os
sys.path[:0] = [os.path.join(os.path.dirname(__file__), ".."), os.path.dirname(__file__)]
import numpy as np
import fluepipe_sim as F, slab

def T_of(form, w, h, V, W, g=1.0):
    mu, u = slab.law(w, h / 2, V)
    grow = np.exp(np.minimum(mu * W, 12.0)) * np.exp(-1j * w * W / u)
    if form == "verge":        # velocity carried: (h / V) e^(mu W) v(t - tau)
        return h / V * grow
    if form == "disp":         # the acoustic displacement carried and grown
        return g / (1j * w) * grow
    if form == "nolle":        # ... the jet starting where the air beside it moves
        return g / (1j * w) * (1.0 - grow)
    if form == "fletcher":     # Fletcher 1976: -(v / i w)(1 - cosh(mu x) e^(-i w x / u))
        return -g / (1j * w) * (1.0 - np.cosh(np.minimum(mu * W, 12.0)) * np.exp(-1j * w * W / u))

def best(form, sign, f0, h, W, p, stop="principal"):
    g = dict(F.geometry(stop, f0, False), W=W, h=h, p=p)
    L = F.tuned_length(g, f0)
    V = math.sqrt(2 * p / F.RHO); B = g["B"]; Sm = B * W
    b = 0.4 * h + F.JET_SPREAD * W; y0 = g["s"].get("offset", 0.1) * h
    kdrv = F.RHO * (4 / math.pi * math.sqrt(2 * h * W)) / Sm
    fs = f0 * np.linspace(0.85, 1.15, 601)
    w = 2 * math.pi * fs
    Y = np.array([F.loop_admittance(g, L, f)[0] for f in fs])
    Lp = sign * Y * 1j * w * kdrv * B * V / math.cosh(y0 / b) ** 2 * T_of(form, w, h, V, W) / Sm
    ph = np.angle(Lp)
    z = [i for i in range(len(fs) - 1) if ph[i] * ph[i + 1] < 0 and abs(ph[i]) < 1.0]
    if not z:
        return None
    i = max(z, key=lambda i: abs(Lp[i]))
    return abs(Lp[i]), 1200 * math.log2(fs[i] / f0)

if __name__ == "__main__":
    f0, h = float(sys.argv[1]), float(sys.argv[2]) * 1e-3
    p = float(sys.argv[3]) if len(sys.argv) > 3 else 870.0
    V = math.sqrt(2 * p / F.RHO)
    print("f0 %.0f Hz, windway %.3f mm, %g Pa (Re %.0f): loop gain where its phase is 0 (cents off the mode)" % (f0, h * 1e3, p, V * h / 1.5e-5))
    print("  W/h   W mm  Ising  transit rad  growth e^ | " + " | ".join("%-14s" % (f + s) for f in ("verge", "disp", "nolle", "fletcher") for s in "+-"))
    for ratio in (3, 4, 6, 8, 12, 17, 24):
        W = h * ratio
        mu, u = slab.law(2 * math.pi * f0, h / 2, V)
        row = []
        for form in ("verge", "disp", "nolle", "fletcher"):
            for sg in (1, -1):
                r = best(form, sg, f0, h, W, p)
                row.append("%7.2f (%+4.0fc)" % r if r else "      -       ")
        print("  %4g %6.2f  %5.2f   %5.2f       %4.1f    | " % (ratio, W * 1e3, V * math.sqrt(h) / (f0 * W ** 1.5), 2 * math.pi * f0 * W / u, mu * W) + " | ".join(row), flush=True)
