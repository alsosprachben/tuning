"""THE PIANO BESIDE ITS STRINGS (2026-11-28, Ben: "it is basically the wrong
instrument -- what is wrong?"): the energy BETWEEN a note's partials -- the
action's knock, the case and frame ringing, the undamped strings in
sympathy -- in VCSL's Steinway B and in our grand, key by key and layer by
layer, with the recording's own floor beside it.

    python3 examples/grand_hammer/nonstring_measure.py [OUT.json]

For each take (14 keys A#0-C7, layers vl2-4) and our render at that key and
the layer's velocity: the partial ladder (robust_ladder), then in three
windows -- the strike 0-60 ms, early 60-500 ms, late 1-2.5 s -- each half
octave's energy outside the partials (each masked a window's resolution
plus 0.6 % either side), dB re the whole note's energy over its first 0.5 s;
a band whose bins are more than 85 % masked is not read. The floor: the
take's last second, the same bands, re the same note energy (the take has
died away by then; ours renders silence there). Writes the table and prints
real / ours / floor per band, the floor's margin flagged.
"""
import json
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "examples"))
sys.path.insert(0, HERE)
os.environ.setdefault("TUNING_REFLECT", "0")

import upright_fit as U  # noqa: E402
import robust_ladder as RL  # noqa: E402

KEYS = (22, 26, 30, 36, 40, 46, 52, 58, 64, 70, 76, 84, 90, 96)
DYNS = {1: 40, 2: 80, 3: 120}
EDGES = 50.0 * 2.0 ** (np.arange(0, 16) / 2.0)
WINDOWS = (("strike", 0.0, 0.06), ("early", 0.06, 0.5), ("late", 1.0, 2.5))


def spectrum(x, sr, a, b):
    seg = x[int(a * sr):int(b * sr)]
    n = 1 << int(np.ceil(np.log2(max(len(seg), 64) * 4)))
    P = np.abs(np.fft.rfft(seg * np.hanning(len(seg)), n)) ** 2
    return P, np.fft.rfftfreq(n, 1.0 / sr), sr / max(len(seg), 1)


def between(P, f, res, f0, B):
    """each band's energy off the partials (its sum), and whether it was readable"""
    mask = np.zeros(len(f), bool)
    for m in range(1, 3000):
        fm = m * f0 * np.sqrt(1 + B * m * m)
        if fm > EDGES[-1] * 1.05:
            break
        w = 2.0 * res + 0.006 * fm
        mask |= np.abs(f - fm) < w
    out = []
    for lo, hi in zip(EDGES[:-1], EDGES[1:]):
        band = (f >= lo) & (f < hi)
        free = band & ~mask
        if band.sum() == 0 or free.sum() < 0.15 * band.sum():
            out.append(np.nan)
        else:
            out.append(P[free].sum() * band.sum() / free.sum())     # (scaled to the whole band's width)
    return np.array(out)


def measure(x, sr, key, floor_from_end=False):
    t0 = U.onset(x, sr)
    x = np.asarray(x[t0:], np.float64)
    _, f0, B = RL.ladder(np.concatenate([np.zeros(10), x]), sr, key)
    Pn, fn_, _ = spectrum(x, sr, 0.0, 0.5)
    tot = Pn[(fn_ > 25) & (fn_ < 16000)].sum() + 1e-30
    rows = {}
    for nm, a, b in WINDOWS:
        P, f, res = spectrum(x, sr, a, b)
        # (re the note's energy over its first 0.5 s, per second of window: the windows comparable)
        rows[nm] = 10 * np.log10(between(P, f, res, f0, B) / tot * (0.5 / (b - a)) + 1e-30)
    if floor_from_end:
        P, f, res = spectrum(x, sr, len(x) / sr - 1.0, len(x) / sr)
        fl = []
        for lo, hi in zip(EDGES[:-1], EDGES[1:]):
            band = (f >= lo) & (f < hi)
            fl.append(10 * np.log10(P[band].sum() / tot * 0.5 + 1e-30))
        rows["floor"] = np.array(fl)
    return rows


def main(argv):
    out = argv[1] if len(argv) > 1 else os.path.join(HERE, "nonstring.json")
    U.REF[0] = "steinway"
    data = {}
    for d, v in DYNS.items():
        R = U.recordings(d)
        for k in KEYS:
            xr, sr = U.load(R[k])
            real = measure(xr, sr, k, floor_from_end=True)
            xo, so = U.render(0, k, v, 3.0)
            ours = measure(xo, so, k)
            data["%d_%d" % (k, v)] = {w: {"real": real[w].tolist(), "ours": ours[w].tolist()} for w, _, _ in WINDOWS}
            data["%d_%d" % (k, v)]["floor"] = real["floor"].tolist()
            print("key %d v%d done" % (k, v), flush=True)
    json.dump(dict(edges=EDGES.tolist(), data=data), open(out, "w"))
    print("bands from", " ".join("%d" % e for e in EDGES[:-1]))
    for w, _, _ in WINDOWS:
        print("\n%s window: real / ours / floor (dB re the note), '*' the take within 6 dB of its floor" % w)
        for k in KEYS:
            for v in DYNS.values():
                r = data["%d_%d" % (k, v)]
                cells = []
                for i in range(len(EDGES) - 1):
                    a, o, fl = r[w]["real"][i], r[w]["ours"][i], r["floor"][i]
                    if not np.isfinite(a):
                        cells.append("    .    ")
                    else:
                        cells.append("%4.0f/%-4.0f%s" % (a, o, "*" if a - fl < 6 else " "))
                print("  %3d v%-3d %s" % (k, v, "".join(cells)))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
