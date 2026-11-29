"""FIT THE PHANTOMS FROM THE STRING (2026-11-28): GrandPianoProperties'
phantom_eta, phantom_long_q and phantom_core_share against VCSL's Steinway,
by phantom_measure's sums.

    python3 examples/grand_hammer/phantom_fit.py [EVALS]

Per key and layer (FIT_KEYS, soft and loud) and half octave, the mean level
at the partial sums re the loudest partial, ours against the take's: where
the take's sums stand 6 dB or more over their baseline (a phantom there),
the squared difference; where they stand under 3 dB (none there), only ours
over the take's counts. Coordinate search in each parameter, log steps,
halving. Prints each new best and VALS at the end.
"""
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "examples"))
sys.path.insert(0, HERE)
os.environ.setdefault("TUNING_REFLECT", "0")

import tonelib as T  # noqa: E402
import upright_fit as U  # noqa: E402
import phantom_measure as PM  # noqa: E402

FIT_KEYS = ((21, 29, 37, 45, 49, 53, 57, 61, 65, 69, 77) if PM.PIANO == "upright"
            else tuple(k for k in PM.KEYS if k <= 85) if PM.PIANO == "cp80" else (22, 30, 36, 46, 52, 58, 64, 70, 76))
DYNS = {1: 40, 3: 120}
C = {"upright": T.UprightPianoProperties, "cp80": T.ElectricGrandProperties}.get(PM.PIANO, T.GrandPianoProperties)
_REAL = {}


def real():
    if not _REAL:
        U.REF[0] = PM.REF
        for d, v in DYNS.items():
            R = U.recordings(d)
            for k in FIT_KEYS:
                if k not in R:
                    continue
                # (each take at its own layer's velocity where the reference has one: the CP-80's)
                _REAL[(k, U.vel_for(k, d) if PM.PIANO == "cp80" else v)] = PM.measure(*U.load(R[k]), k, transfer=True)
    return _REAL


def setp(x):
    C.phantom_eta, C.phantom_long_q = float(x[0]), float(x[1])
    C.phantom_core_share = (float(x[2]), float(x[3]))


def score(x, show=False):
    setp(x)
    tot, n = 0.0, 0
    for (k, v), (rs, rb, rt) in real().items():
        os_, _, ot = PM.measure(*U.render(PM.PROGRAM, k, v, 1.0), k, transfer=True)
        # (fit what the string adds: the sums over their parents' product, ours against the take's)
        rs, os_ = rt, ot
        cells = []
        for i in range(len(rs)):
            if not (np.isfinite(rs[i]) and np.isfinite(rb[i]) and np.isfinite(rt[i])):
                cells.append("   .   ")
                continue
            o = os_[i] if np.isfinite(os_[i]) else -120.0
            ex = real()[(k, v)][0][i] - rb[i]
            if ex >= 6.0:
                e = o - rs[i]
            elif ex < 3.0:
                e = max(0.0, o - rs[i])
            else:
                cells.append("   ~   ")
                continue
            tot += e * e
            n += 1
            cells.append("%+4.0f%s  " % (o - rs[i], "*" if ex >= 6 else " "))
        if show:
            print("  %3d v%-3d %s" % (k, v, " ".join(cells)))
    return (tot / max(n, 1)) ** 0.5


def main(argv):
    C.phantom_physical = True
    evals = int(argv[1]) if len(argv) > 1 else 60
    x = np.array([C.phantom_eta, C.phantom_long_q, C.phantom_core_share[0], C.phantom_core_share[1]])
    lo = np.array([1e-4, 5.0, 0.02, 0.1])
    hi = np.array([10.0, 2000.0, 0.6, 1.0])
    best = score(x, show=True)
    print("start %.3f dB rms  x=%s" % (best, x), flush=True)
    step = np.array([1.0, 0.7, 0.5, 0.4])     # (log steps)
    used = 1
    while used < evals and step.max() > 0.02:
        for i in range(len(x)):
            for sgn in (1.0, -1.0):
                y = x.copy()
                y[i] = min(hi[i], max(lo[i], x[i] * np.exp(sgn * step[i])))
                if y[i] == x[i]:
                    continue
                s = score(y)
                used += 1
                if s < best:
                    best, x = s, y
                    print("best %.3f dB rms  eta=%.4g q=%.4g share=(%.3f, %.3f)" % (best, *x), flush=True)
                    break
            else:
                step[i] *= 0.5
    score(x, show=True)
    print("VALS phantom_eta=%.6g phantom_long_q=%.6g phantom_core_share=(%.4g, %.4g)  rms %.3f" % (*x, best))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
