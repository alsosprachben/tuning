import sys, math
sys.path[:0] = ["examples", "."]
import numpy as np, fluepipe_sim as F
PI = F.PI
a = math.sqrt(0.04 * 0.04 / math.pi); L = 0.46
for W in (0.005, 0.010, 0.015):
    g = dict(a=a, B=0.04, W=W, h=0.001, p=50.0, end="open", s=dict(end="open"), harm=False)
    f = np.linspace(150, 1300, 46001)
    Y, secs, end = F.loop_admittance(g, L, f)
    md = PI.modes(f, Y, nmax=4)
    print("cut-up %2.0f mm: " % (1e3 * W) + "  ".join("%.1f Hz Q %.0f" % (m[0], m[1]) for m in md[:3]) + " | ratios %.3f %.3f = %+.0f, %+.0f cents | total end correction %.0f mm" % (
        md[1][0] / md[0][0], md[2][0] / md[0][0], 1200 * math.log2(md[1][0] / md[0][0] / 2), 1200 * math.log2(md[2][0] / md[0][0] / 3), 1e3 * (F.C / (2 * md[0][0]) - L)))
print("Fletcher 1976, measured (cut-up 10 mm): 321.5, 655.7, 991.5 Hz; Q 50, ?, 42 | ratios 2.040 3.084 = +34, +48 cents | total end correction %.0f mm" % (1e3 * (343.0 / (2 * 321.5) - L)))
