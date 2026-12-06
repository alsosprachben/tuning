"""The full tone with the top-hat law and the displacement form, the windway the stop's own (flue x D, not
shrunk with the cut-up), the cut-up and the toe by the Ising number.
    python3 examples/jet_probe/probe2.py FORM G ISING [STOP] [keys Hz...]"""
import sys, math, os
sys.path[:0] = [os.path.join(os.path.dirname(__file__), ".."), os.path.dirname(__file__)]
import numpy as np
import fluepipe_sim as F, slab
G0 = F.geometry
form, gain, I_t = sys.argv[1], float(sys.argv[2]), float(sys.argv[3])
stop = sys.argv[4] if len(sys.argv) > 4 else "principal"
keys = [float(a) for a in sys.argv[5:]] or [65.4, 130.8, 261.6, 523.3, 1046.5, 2093, 4186, 8372]

def jet_eta(vh, m, w, h, uj, W):
    mu, u = slab.law(m * w, h / 2, uj)
    ph = np.exp(-1j * m * w * W / u)
    x = np.minimum(mu * W, 12.0)
    if form == "fletcher":
        return -gain * vh / (1j * m * w) * (1.0 - np.cosh(x) * ph)
    if form == "nolle":
        return gain * vh / (1j * m * w) * (1.0 - np.exp(x) * ph)
    if form == "disp":
        return -gain * vh / (1j * m * w) * np.exp(x) * ph
F.jet_eta = jet_eta

def geo(s, f0, toe=True):
    st = F.STOPS[s] if isinstance(s, str) else s
    g = G0(dict(st, voice_lower=False), f0, False)
    p = st["pressure"]; V = math.sqrt(2 * p / F.RHO); W, h = g["W"], g["h"]
    I = V * math.sqrt(h) / (f0 * W ** 1.5)
    if I < I_t:
        W = (V * math.sqrt(h) / (f0 * I_t)) ** (2 / 3.0)
    elif toe:
        p = p * (I_t / I) ** 2
    return dict(g, W=W, h=h, p=p)
F.geometry = geo
print("%s gain %g Ising %g %s" % (form, gain, I_t, stop))
for f0 in keys:
    g = geo(stop, f0); V = math.sqrt(2 * g["p"] / F.RHO)
    try:
        r = F.steady(stop, f0)
        if F.sounding(r):
            lv = "%6.1f dB %+5.0f c  h2..h6 %s" % (r[2], 1200 * math.log2(r[0] / f0), " ".join("%5.1f" % x for x in r[1][1:6]))
        else:
            lv = "silent"
    except Exception as e:
        lv = "err " + str(e)[:50]
    print("  %5.0f Hz W %6.2f h %.3f mm W/h %4.1f W/B %.2f p %4.0f Pa Re %5.0f  %s" % (f0, 1e3 * g["W"], 1e3 * g["h"], g["W"] / g["h"], g["W"] / g["B"], g["p"], V * g["h"] / 1.5e-5, lv), flush=True)
