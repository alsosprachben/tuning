"""The marched jet, carried and grown: the jet is CARRIED across by the mouth's own air (the acoustic
displacement now less that when it left: no gain to fit) and its instability's wave grows on top, that part
alone saturating at the jet's width.
    python3 examples/jet_probe/probe4.py ISING [STOP] [keys Hz...]     (env SATB= the wave's ceiling in half-widths, KIN= the carried part's factor)"""
import sys, math, os
sys.path[:0] = [os.path.join(os.path.dirname(__file__), ".."), os.path.dirname(__file__)]
import numpy as np
import fluepipe_sim as F, jetwave as JW
G0 = F.geometry
I_t = float(sys.argv[1])
stop = sys.argv[2] if len(sys.argv) > 2 else "principal"
keys = [float(a) for a in sys.argv[3:]] or [65.4, 130.8, 261.6, 523.3, 1046.5, 2093, 4186, 8372]
SATB = float(os.environ.get("SATB", "3")); KIN = float(os.environ.get("KIN", "1")); SIGN = float(os.environ.get("SIGN", "-1"))

def jet_eta(vh, m, w, h, uj, W):
    gro, ph, st = JW.march(m * w, h, uj, W)
    xi = vh / (1j * m * w)
    e = np.exp(-1j * ph)
    wave = xi * (np.cosh(np.minimum(gro, 30.0)) - 1.0) * e
    b = st[2] + 0.0 * st[1]                  # the shear thickness at the lip
    a = 2 * math.sqrt(float(np.sum(np.abs(wave) ** 2))) + 1e-30
    wave = wave * (SATB * b * math.tanh(a / (SATB * b)) / a)
    return SIGN * (KIN * xi * (1.0 - e) - wave)
F.jet_eta = jet_eta

def geo(s, f0, toe=True):
    st = F.STOPS[s] if isinstance(s, str) else s
    g = G0(dict(st, voice_lower=False), f0, False)
    p = st["pressure"]; V = math.sqrt(2 * p / F.RHO); W, h = g["W"], g["h"]
    if os.environ.get("CUT"):
        W = float(os.environ["CUT"]) * g["B"]
    h = max(h, float(os.environ.get("HMIN", "0")) * 1e-3)
    I = V * math.sqrt(h) / (f0 * W ** 1.5)
    if I < I_t and not os.environ.get("KEEPCUT"):
        W = (V * math.sqrt(h) / (f0 * I_t)) ** (2 / 3.0)
    elif toe and I > I_t:
        p = p * (I_t / I) ** 2
    return dict(g, W=W, h=h, p=p, s=dict(g["s"], sat=0))
F.geometry = geo
print("carried + grown, Ising %g, wave ceiling %g b, %s" % (I_t, SATB, stop))
for f0 in (() if os.environ.get("LADDER") else keys):
    g = geo(stop, f0); V = math.sqrt(2 * g["p"] / F.RHO)
    gro, ph, st = JW.march(2 * math.pi * f0, g["h"], V, g["W"])
    try:
        r = F.steady(stop, f0)
        if F.sounding(r):
            Q = r[3]["Q"]; v1 = abs(Q[0]) / (g["B"] * g["W"])
            lv = "%6.1f dB %+5.0f c  v/Uj %.2f  h2..h6 %s" % (r[2], 1200 * math.log2(r[0] / f0), v1 / V, " ".join("%5.1f" % x for x in r[1][1:6]))
        else:
            lv = "silent"
    except Exception as e:
        lv = "err " + str(e)[:50]
    print("  %5.0f Hz W %6.2f h %.3f mm W/h %4.1f W/B %.2f p %4.0f Pa Re %5.0f transit %.1f rad e^%.1f  %s" % (f0, 1e3 * g["W"], 1e3 * g["h"], g["W"] / g["h"], g["W"] / g["B"], g["p"], V * g["h"] / 1.5e-5, ph[0], gro[0], lv), flush=True)

def ladder(stop, f0, nhs=(1, 2, 3, 4, 6, 8, 12, 16, 24, 32)):
    """the tone found on its fundamental alone, then harmonics let in a few at a time (each solve started
    from the last)"""
    r = None
    for nh in nhs:
        if r is None:
            r = F.steady(stop, f0, nh=nh)
        else:
            x = r[3]["sol"].x; n0 = (len(x) + 1) // 2
            g = np.zeros(2 * nh)
            g[:n0] = x[:n0]; g[nh:nh + n0 - 1] = x[n0:2 * n0 - 1]; g[-1] = x[-1]
            r = F.steady(stop, f0, nh=nh, guess=g)
        Q = r[3]["Q"]; gg = r[3]["g"]
        print("     nh %2d: %6.1f dB %+5.0f c v1/Uj %.3f cost %.1e  %s" % (nh, r[2], 1200 * math.log2(r[0] / f0), abs(Q[0]) / (gg["B"] * gg["W"]) / math.sqrt(2 * gg["p"] / F.RHO), r[3]["cost"], " ".join("%5.1f" % x for x in r[1][1:6])), flush=True)
    return r

if os.environ.get("LADDER"):
    for f0 in keys:
        g = geo(stop, f0); V = math.sqrt(2 * g["p"] / F.RHO)
        gro, ph, st = JW.march(2 * math.pi * f0, g["h"], V, g["W"])
        print("  %5.0f Hz W %6.2f h %.3f mm W/h %4.1f W/B %.2f p %4.0f Pa I %.2f Re %5.0f transit %.1f rad e^%.1f" % (f0, 1e3 * g["W"], 1e3 * g["h"], g["W"] / g["h"], g["W"] / g["B"], g["p"], V * math.sqrt(g["h"]) / (f0 * g["W"] ** 1.5), V * g["h"] / 1.5e-5, ph[0], gro[0]))
        try:
            ladder(stop, f0, nhs=(1, 3, 8, 32))
        except Exception as e:
            print("     err", str(e)[:80])

if os.environ.get("ONSET"):
    for f0 in keys:
        r = ladder(stop, f0, nhs=(1, 3, 8, 16))
        tt, out, fr = F.onset(stop, f0, nh=16, steady_sol=r, secs=float(os.environ.get("SECS", "0.4")))
        nk = out.shape[1]
        mm = np.arange(1, nk + 1)
        secs_, end_ = F._sections(r[3]["g"], r[3]["L"])
        er = F.end_ratio(secs_, end_, mm * fr)
        ss = np.abs(1j * mm * 2 * math.pi * fr * r[3]["Q"][:nk]) * np.sqrt(1 + np.abs(er) ** 2)
        fin = out[-1]
        t90 = [tt[np.argmax(out[:, k] > 0.9 * out[-1, k])] * fr for k in range(3)]
        print("  onset %g Hz: final/steady h1..h4 %s ; cycles to 90%% of final h1..h3 %s ; peak/final h1..h4 %s" % (
            f0, " ".join("%.2f" % (fin[k] / (ss[k] + 1e-30)) for k in range(4)),
            " ".join("%.0f" % x for x in t90), " ".join("%.2f" % (out[:, k].max() / (fin[k] + 1e-30)) for k in range(4))), flush=True)
