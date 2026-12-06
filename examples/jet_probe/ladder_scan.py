import sys, math
sys.path.insert(0, "examples"); sys.path.insert(0, ".")
import numpy as np
import fluepipe_sim as F, jetwave as JW
stop = sys.argv[1]
for a in sys.argv[2:]:
    n, v = a.split("=")
    if n == "TURB_RE": JW.TURB_RE = tuple(float(x) for x in v.split(","))
    elif hasattr(JW, n): setattr(JW, n, float(v))
    else: setattr(F, n, float(v))
for k in (36, 48, 60, 72, 84, 96):
    f0 = 440.0 * 2 ** ((k - 69) / 12)
    try:
        r = F.steady(stop, f0, nh=20)
    except Exception as e:
        print(k, "fail", e); continue
    lad = np.asarray(r[1]); g = r[3]["g"]
    uj = math.sqrt(2 * g["p"] / F.RHO)
    Q0=r[3]["Q"]; xb = F.jet_break(Q0[0]/(g["B"]*g["W"]), 2*math.pi*r[0], g["h"], uj, g["W"])
    V, l, d, lJ, rr = JW.state(g["W"], g["h"], float("%.3g" % uj), xb=xb)
    print("xb/W %.2f " % ((xb if xb is not None else g["W"])/g["W"]), end="")
    Q=r[3]["Q"]; nh=len(Q); m=np.arange(1,nh+1); w=2*math.pi*r[0]; v=Q/(g["B"]*g["W"])
    eh=F.jet_eta(v,m,w,g["h"],uj,g["W"],xb); spec=np.zeros(257,complex); spec[1:nh+1]=eh*256; eta=np.fft.irfft(spec,512)
    print("e/d %4.1f v/u %.2f " % (np.abs(eta).max()/d, abs(v[0])/uj), end="")
    print("key %d lvl %5.1f d %.2f mm V/uj %.2f %s| %s" % (k, r[2], 1e3*d, V/uj, "" if F.sounding(r) else "SILENT ", " ".join("%4.0f" % v for v in lad[:16])), flush=True)
