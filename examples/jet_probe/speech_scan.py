"""steady level, tone and speech time of a stop at a few keys under module settings given as NAME=VALUE
    FLUE_JET=carried python3 examples/jet_probe/speech_scan.py STOP [NAME=VALUE ...] [--keys=65.41,261.63,...]"""
import sys, math, os
sys.path[:0] = [os.path.join(os.path.dirname(__file__), ".."), os.path.dirname(__file__)]
import numpy as np, fluepipe_sim as F, jetwave as JW
stop = sys.argv[1]; keys = (65.41, 261.63, 1046.5, 4186.0)
tag = []
for a in sys.argv[2:]:
    if a.startswith("--keys="):
        keys = [float(x) for x in a[7:].split(",")]
    else:
        k, v = a.split("="); tag.append(a)
        if k.startswith("stop."):
            F.STOPS[stop] = dict(F.STOPS[stop], **{k[5:]: float(v)})
        else:
            setattr(JW if hasattr(JW, k) else F, k, float(v))
print(" ".join(tag) or "as set", flush=True)
for f0 in keys:
    try:
        r = F.steady(stop, f0, nh=16); g = r[3]["g"]
        if not F.sounding(r):
            print("  %6.0f Hz silent" % f0); continue
        tt, out, fr = F.onset(stop, f0, nh=16, steady_sol=r, secs=max(0.2, 120 / f0), dt=None if f0 < 1500 else 1.0 / (200 * f0))
        fin = out[-1]
        er = F.end_ratio(*F._sections(g, r[3]["L"]), np.array([fr]))[0]
        ss = abs(2 * math.pi * fr * r[3]["Q"][0]) * math.sqrt(1 + abs(er) ** 2)
        V = math.sqrt(2 * g["p"] / F.RHO)
        print("  %6.0f Hz p %4.0f I %.2f | %5.1f dB %+4.0f c v/Uj %.3f | h2-6 %s | speech %3.0f cycles to 90%% (ends %.2f of steady, peak %.2f)" % (
            f0, g["p"], V * math.sqrt(g["h"]) / (f0 * g["W"] ** 1.5), r[2], 1200 * math.log2(r[0] / f0), abs(r[3]["Q"][0]) / (g["B"] * g["W"]) / V,
            " ".join("%3.0f" % x for x in r[1][1:6]), tt[np.argmax(out[:, 0] > 0.9 * fin[0])] * fr, fin[0] / ss, out[:, 0].max() / fin[0]), flush=True)
    except Exception as e:
        print("  %6.0f Hz err %s" % (f0, str(e)[:80]), flush=True)
