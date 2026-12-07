"""Fletcher's measured pipe (JASA 60, 1976, Table I and figs 2b / 4b): 40 x 40 x 460 mm, mouth 40 x 10 mm, flue
1.0 or 0.25 mm, the level of harmonics I-IV 1 m from the open end against the blowing pressure. Measured, read
off the figures: flue 1.0 mm -- 150 Pa I 80; 300 Pa I 84, II -28 (a dip), III -16, IV -26; 600 Pa I 86, II -13,
III -16, IV -21.     FLUE_JET=carried python3 examples/jet_probe/fletcher1976.py [OFFSET] [NAME=VALUE ...]"""
import sys, math, os
sys.path[:0] = [os.path.join(os.path.dirname(__file__), ".."), "."]
import numpy as np, fluepipe_sim as F, jetwave as JW
F.CUT_PHASE_MAX = 99.0
off = 0.55
for a in sys.argv[1:]:
    if "=" in a:
        k, v = a.split("="); setattr(JW if hasattr(JW, k) else F, k, float(v))
    else:
        off = float(a)
d = 2 * math.sqrt(0.04 * 0.04 / math.pi)
for hmm, plist in ((1.0, (150, 300, 450, 600, 750)), (0.25, (500, 1000, 2000))):
    x = None
    for p in plist:
        s = dict(d_c=d, halve=1e9, mouth=0.04 / (math.pi * d), cutup=0.25, flue=hmm * 1e-3 / d, pressure=float(p), end="open",
                 offset=off, wood=True, ising=99.0, windway_min=1e-4)
        r = None
        for gs in (x, None):
            try:
                r = F.steady(s, 330.0, nh=12, guess=gs)
            except Exception:
                r = None
            if r is not None and F.sounding(r):
                break
        if r is None or not F.sounding(r):
            print("flue %.2f mm %5d Pa silent" % (hmm, p), flush=True); continue
        x = r[3]["sol"].x; g = r[3]["g"]; Q = r[3]["Q"]; fr = r[0]; m = np.arange(1, len(Q) + 1)
        er = F.end_ratio(*F._sections(g, r[3]["L"]), m * fr)
        pe = F.RHO * 2 * math.pi * fr * m * np.abs(Q * er) / (4 * math.pi) / math.sqrt(2)      # rms Pa 1 m from the open end
        spl = 20 * np.log10(pe / 2e-5 + 1e-12)
        print("flue %.2f mm %5d Pa: %.0f Hz  I %.0f dB  II %+.0f  III %+.0f  IV %+.0f" % (hmm, p, fr, spl[0], spl[1] - spl[0], spl[2] - spl[0], spl[3] - spl[0]), flush=True)
