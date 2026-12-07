import sys, math
sys.path[:0] = ["examples", "."]
import numpy as np, fluepipe_sim as F
F.CUT_PHASE_MAX = 99.0
d = 2 * math.sqrt(0.04 * 0.04 / math.pi)
off = float(sys.argv[1]) if len(sys.argv) > 1 else 1.0
for hmm, plist in ((1.0, (150, 300, 600, 750)),):
    x = None
    for p in plist:
        s = dict(d_c=d, halve=1e9, mouth=0.04 / (math.pi * d), cutup=0.25, flue=hmm * 1e-3 / d, pressure=float(p), end="open",
                 offset=off, wood=True, ising=99.0, windway_min=1e-4)
        try:
            r = F.steady(s, 330.0, nh=12, guess=(x if "--cold" not in __import__("os").environ.get("F76","") else None))
        except Exception as e:
            print("flue %.2f mm %5d Pa ERR %s" % (hmm, p, str(e)[:60])); x = None; continue
        if not F.sounding(r):
            print("flue %.2f mm %5d Pa silent" % (hmm, p)); x = None; continue
        x = r[3]["sol"].x; g = r[3]["g"]; Q = r[3]["Q"]; fr = r[0]; m = np.arange(1, len(Q) + 1)
        er = F.end_ratio(*F._sections(g, r[3]["L"]), m * fr)
        pe = F.RHO * 2 * math.pi * fr * m * np.abs(Q * er) / (4 * math.pi * 1.0) / math.sqrt(2)      # rms Pa at 1 m from the open end
        spl = 20 * np.log10(pe / 2e-5 + 1e-12)
        print("flue %.2f mm %5d Pa: %.0f Hz  open end at 1 m: I %.0f dB  II %+.0f  III %+.0f  IV %+.0f | all radiated: %s | v/uj %.2f" % (
            hmm, p, fr, spl[0], spl[1] - spl[0], spl[2] - spl[0], spl[3] - spl[0], " ".join("%.0f" % v for v in r[1][:5]),
            abs(Q[0]) / (g["B"] * g["W"]) / math.sqrt(2 * g["p"] / F.RHO)), flush=True)
