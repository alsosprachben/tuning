"""Runtime trial: the jet at the lip broadened by its own swing (rolled up): d_eff^2 = d^2 + (ROLL * swing)^2."""
import sys, math
sys.path[:0] = ["examples", "."]
import numpy as np, fluepipe_sim as F, jetwave as JW
ROLL = float(sys.argv[1])
def lip_flow(eta, y0, B, b, uj, h, W, xb=None):
    st = JW.state(W, h, float("%.3g" % uj)) if xb is None else JW.state(W, h, float("%.3g" % uj), xb=xb)
    V, l, d = st[0], st[1], st[2]
    lip = F.LIP_IN_JET * F.LIP_SHARE * (y0 / h) * (l + d)
    e = np.asarray(eta, float)
    amp = math.sqrt(2.0) * float(np.std(e)) if e.ndim and e.size > 1 else 0.0
    d2 = math.sqrt(d * d + (ROLL * amp) ** 2)
    V = V * math.sqrt((l + d) / (l + d2)); d = d2
    t = math.tanh(l / d)
    x = eta - lip
    def lc(a):
        a = np.abs(a); return a + np.log1p(np.exp(-2 * a))
    return F.JET_FLOW_G * B * V * (d / (2 * t) * (lc((x + l) / d) - lc((x - l) / d)) + l / t)
F.lip_flow = lip_flow
if sys.argv[2] == "f76":
    sys.argv = [sys.argv[0], sys.argv[3]]
    exec(open("/tmp/claude-1000/s/289974120389/scratchpad/f76.py").read().split("import numpy as np, fluepipe_sim as F\n", 1)[1])
else:
    for stop in sys.argv[2:]:
        for f0 in (65.41, 261.63, 1046.5):
            r = F.steady(dict(F.STOPS[stop], jet_phase=3.0) if F.STOPS[stop].get('jet_phase') else stop, f0, nh=12)
            print("%-14s %6.0f Hz lvl %5.1f %s | %s" % (stop, f0, r[2], "" if F.sounding(r) else "SILENT", " ".join("%.0f" % v for v in r[1][:7])), flush=True)
