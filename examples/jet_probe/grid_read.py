"""Read grid.py's lines: per setting the level's slope (dB/octave, C2-C8), the keys that speak, v/Uj's range,
the octave and twelfth re the ground tone at C4, and C4's speech (cycles to 90 %).
    python3 examples/jet_probe/grid_read.py OUT.jsonl"""
import sys, json, math
import numpy as np
print("%5s %4s %5s %5s | %5s %6s %11s | C4: h2 %5s h3 %5s cyc %5s end %5s | per key dB" % ("flow", "off", "cut", "turb", "speak", "slope", "v/Uj", "", "", "", ""))
for l in open(sys.argv[1]):
    r = json.loads(l); s, rows = r["set"], r["rows"]
    ok = [x for x in rows if x.get("sounding")]
    oc = np.array([math.log2(x["f0"] / 65.41) for x in ok]); db = np.array([x["db"] for x in ok])
    slope = np.polyfit(oc, db, 1)[0] if len(ok) > 2 else float("nan")
    c4 = next((x for x in rows if abs(x["f0"] - 261.63) < 1), {})
    lad = c4.get("ladder", [float("nan")] * 2)
    v = [x["v_uj"] for x in ok] or [float("nan")]
    print("%5.1f %4.1f %5.2f %5.2f | %3d/8 %6.2f %5.2f-%5.2f | %8.1f %8.1f %9s %9s | %s" % (
        s["JET_FLOW_G"], s["offset"], s["cutup"], s["TURB_SPREAD"], len(ok), slope, min(v), max(v), lad[0], lad[1],
        c4.get("cycles90", "-"), c4.get("end_over_steady", "-"), " ".join("%5.1f" % x.get("db", float("nan")) for x in rows)))
