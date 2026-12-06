"""The speech from cold over the compass: does the onset reach the steady tone, in how many cycles, its peak.
    FLUE_JET=carried python3 examples/jet_probe/onset_scan.py STOP [NAME=VALUE ...] [--keys=65.4,...] [stop.KEY=V]"""
import sys, math, os
sys.path[:0] = [os.path.join(os.path.dirname(__file__), ".."), os.path.dirname(__file__)]
import numpy as np, fluepipe_sim as F, jetwave as JW
stop = sys.argv[1]
keys = (65.41, 261.63, 1046.5, 2093.0, 4186.0, 8372.0)
for a in sys.argv[2:]:
    if a.startswith("--keys="):
        keys = [float(x) for x in a[7:].split(",")]
    elif a.startswith("stop."):
        k, v = a[5:].split("="); F.STOPS[stop] = dict(F.STOPS[stop], **{k: float(v)})
    else:
        k, v = a.split("="); setattr(JW if hasattr(JW, k) else F, k, tuple(float(x) for x in v.split(",")) if "," in v else float(v))
for f0 in keys:
    try:
        r = F.steady(stop, f0, nh=16); g = r[3]["g"]
        if not F.sounding(r):
            print("%8.1f Hz silent" % f0, flush=True); continue
        tt, o, fr = F.onset(stop, f0, nh=16, steady_sol=r, secs=150 / f0)
        er = F.end_ratio(*F._sections(g, r[3]["L"]), np.array([fr]))[0]
        ss = abs(2 * math.pi * fr * r[3]["Q"][0]) * math.sqrt(1 + abs(er) ** 2)
        fin = float(o[-1, 0]); bad = not np.isfinite(o).all()
        c90 = float(tt[np.argmax(o[:, 0] > 0.9 * fin)] * fr) if fin > 0 else float("nan")
        print("%8.1f Hz %6.2f dB  end/steady %6.3f  90%% at %5.1f cycles  peak %5.2f  h2 %+5.1f h3 %+5.1f%s" % (
            f0, r[2], fin / ss, c90, float(np.nanmax(o[:, 0])) / (fin + 1e-30), r[1][1], r[1][2], "  NOT FINITE" if bad else ""), flush=True)
    except Exception as e:
        print("%8.1f Hz ERR %s" % (f0, str(e)[:100]), flush=True)
