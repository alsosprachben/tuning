"""A grid over the carried jet's open numbers, the principal: per setting and key the level, pitch, v/Uj, the
ladder h2-h8, and (to 1 kHz) the speech from cold. One JSON line per setting, appended to OUT (resumable).
    FLUE_JET=carried python3 examples/jet_probe/grid.py OUT.jsonl"""
import sys, math, os, json, itertools
sys.path[:0] = [os.path.join(os.path.dirname(__file__), ".."), os.path.dirname(__file__)]
import numpy as np, fluepipe_sim as F, jetwave as JW
out = sys.argv[1]
done = set()
if os.path.exists(out):
    done = {json.dumps(json.loads(l)["set"], sort_keys=True) for l in open(out) if l.strip()}
BASE = dict(F.STOPS["principal"])
KEYS = (65.41, 130.81, 261.63, 523.25, 1046.5, 2093.0, 4186.0, 8372.0)
for fg, off, cut, ts, isg in itertools.product((1.0, 1.5, 2.0, 2.5, 3.0), (0.1, 0.5, 1.0), (0.25, 0.32), (0.0, 0.05), (2.4, 1.8)):
    st = dict(JET_FLOW_G=fg, offset=off, cutup=cut, TURB_SPREAD=ts, ising=isg)
    if json.dumps(st, sort_keys=True) in done:
        continue
    F.JET_FLOW_G = fg; JW.TURB_SPREAD = ts
    F.STOPS["principal"] = dict(BASE, offset=off, cutup=cut, ising=isg)
    F._MARCH.clear(); F._LIP.clear()
    rows = []
    for f0 in KEYS:
        row = dict(f0=f0)
        try:
            r = F.steady("principal", f0, nh=16); g = r[3]["g"]
            row["sounding"] = bool(F.sounding(r))
            if row["sounding"]:
                V = math.sqrt(2 * g["p"] / F.RHO)
                row.update(db=round(float(r[2]), 2), cents=round(1200 * math.log2(r[0] / f0), 1), p=round(g["p"], 1),
                           v_uj=round(abs(r[3]["Q"][0]) / (g["B"] * g["W"]) / V, 4), ladder=[round(float(x), 1) for x in r[1][1:8]])
                if f0 < 1100:
                    tt, o, fr = F.onset("principal", f0, nh=16, steady_sol=r, secs=max(0.2, 120 / f0))
                    er = F.end_ratio(*F._sections(g, r[3]["L"]), np.array([fr]))[0]
                    ss = abs(2 * math.pi * fr * r[3]["Q"][0]) * math.sqrt(1 + abs(er) ** 2)
                    fin = float(o[-1, 0])
                    row.update(end_over_steady=round(fin / ss, 3), cycles90=round(float(tt[np.argmax(o[:, 0] > 0.9 * fin)] * fr), 1),
                               peak=round(float(o[:, 0].max() / (fin + 1e-30)), 2))
        except Exception as e:
            row["err"] = str(e)[:80]
        rows.append(row)
    with open(out, "a") as fh:
        fh.write(json.dumps(dict(set=st, rows=rows)) + "\n")
    print(st, " ".join("%s" % (r.get("db", "-")) for r in rows), flush=True)
