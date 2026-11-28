"""EACH KEY'S STIFFNESS, MEASURED (2026-11-28): B from a recording's partial
frequencies, key by key, against the class's own law.

    python3 examples/grand_hammer/b_measure.py [--ref=steinway|upright] [--out=FILE.json]

For each take (VCSL's Steinway B, vl3; or VSCO 2's upright, dyn 2): the
partial ladder (robust_ladder) for a start, then each partial 2-40 within
40 dB of the loudest found as the peak near its place in a 1.5 s spectrum
(0.15-1.65 s after the onset, parabolic interpolation), and f0 and B fitted
to them by the stiff string's law, f_m = m f0 sqrt(1 + B m^2), least
squares in cents with a soft loss (the fundamental left out: a bass take's
"fundamental" is often the room). Prints measured B, the class's B
(GrandPianoProperties or UprightPianoProperties) and the fit's residual;
--out writes {key: {f0, B, rms, n}} -- a class's b_table is these pairs.
"""
import json
import os
import sys

import numpy as np
from scipy.optimize import least_squares

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "examples"))
sys.path.insert(0, HERE)

import tonelib as T  # noqa: E402
import upright_fit as U  # noqa: E402
import robust_ladder as RL  # noqa: E402


def measure(x, sr, k):
    t0 = U.onset(x, sr)
    seg = x[t0 + int(0.15 * sr):t0 + int(1.65 * sr)]
    n = 1 << 21
    X = np.abs(np.fft.rfft(seg * np.hanning(len(seg)), n))
    f = np.fft.rfftfreq(n, 1.0 / sr)
    df = f[1] - f[0]
    _, f0, B = RL.ladder(x, sr, k)
    pk = {}
    for m in range(1, 80):
        fm = m * f0 * np.sqrt(1 + B * m * m)
        if fm > 8000:
            break
        w = (f > fm - 0.12 * f0) & (f < fm + 0.12 * f0)
        if not w.any():
            continue
        i = np.flatnonzero(w)[np.argmax(X[w])]
        a, b, c = np.log(X[i - 1:i + 2] + 1e-30)
        pk[m] = (f[i] + 0.5 * (a - c) / (a - 2 * b + c) * df, 20 * np.log10(X[i] + 1e-30))
    top = max(v[1] for v in pk.values())
    ms = np.array([m for m in pk if 2 <= m <= 40 and pk[m][1] > top - 40])
    if len(ms) < 4:
        return None
    fs = np.array([pk[m][0] for m in ms])
    r = least_squares(lambda q: 1200 * np.log2(fs / (ms * q[0] * np.sqrt(1 + q[1] * ms * ms))),
                      [fs[0] / ms[0], max(B, 1e-6)], bounds=([0, 0], [1e4, 0.05]), loss="soft_l1")
    res = 1200 * np.log2(fs / (ms * r.x[0] * np.sqrt(1 + r.x[1] * ms * ms)))
    return dict(f0=float(r.x[0]), B=float(r.x[1]), rms=float(np.sqrt(np.mean(res ** 2))), n=int(len(ms)))


def main(argv):
    opt = dict(a[2:].split("=", 1) for a in argv[1:] if a.startswith("--") and "=" in a)
    ref = opt.get("ref", "steinway")
    U.REF[0] = ref
    cls = T.GrandPianoProperties if ref == "steinway" else T.UprightPianoProperties
    R = U.recordings(2)
    out = {}
    print("key   f0        B measured   B ours     ours/real  fit rms c (partials)")
    for k in sorted(R):
        x, sr = U.load(R[k])
        o = measure(x, sr, k)
        if o is None:
            continue
        p = cls(o["f0"], 0, 1.0, 1.0)
        bo = p.inharmonicity_coefficient_for_frequency(o["f0"])
        o["B_ours"] = float(bo)
        out[k] = o
        print("%3d %8.2f   %.3e   %.3e   %5.2f      %.2f (%d)" % (k, o["f0"], o["B"], bo, bo / o["B"], o["rms"], o["n"]))
    if "out" in opt:
        json.dump(out, open(opt["out"], "w"), indent=1)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
