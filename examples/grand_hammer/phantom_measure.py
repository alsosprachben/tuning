"""THE PHANTOMS, KEY BY KEY (2026-11-28): how much a real grand's sum tones
(f_m + f_n of its transverse partials, off its partial series) stand over
the spectrum around them, against ours -- by register and loudness.

    python3 examples/grand_hammer/phantom_measure.py [OUT.json]

For each VCSL Steinway take (14 keys A#0-C7, layers vl2-4) and our render at
that key and the layer's velocity, over 60-500 ms after the onset: the
partial ladder (robust_ladder), the sum positions f_m + f_n (m <= n <= 40)
that stand clear of every partial (a window's resolution plus 0.6 %), and
as many random positions clear of partials AND sums (the baseline, fixed
seed). Per half octave: the mean power at the sums and at the baseline, dB
re the note's loudest partial, and the EXCESS (sums over baseline). A real
phantom shows as excess; recording noise or a smooth floor does not. The
same for ours. Prints excess real / ours and the sum level real / ours.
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

# (PIANO=upright: VSCO 2's upright on program 1, its keys a major third apart)
PIANO = os.environ.get("PIANO", "grand")
# (PIANO=cp80: Sullivan's CP-80 on program 2, its keys)
KEYS = ((21, 25, 29, 33, 37, 41, 45, 49, 53, 57, 61, 65, 69, 73, 77, 81, 85) if PIANO == "upright"
        else tuple(sorted(U._cp80_map())) if PIANO == "cp80"
        else (22, 26, 30, 36, 40, 46, 52, 58, 64, 70, 76, 84, 90, 96))
PROGRAM = {"upright": 1, "cp80": 2}.get(PIANO, 0)
REF = {"upright": "upright", "cp80": "cp80"}.get(PIANO, "steinway")
DYNS = {1: 40, 2: 80, 3: 120}
EDGES = 400.0 * 2.0 ** (np.arange(0, 11) / 2.0)        # 400 Hz - 12.8 kHz
A, B_ = 0.06, 0.5


def measure(x, sr, key, transfer=False):
    t0 = U.onset(x, sr)
    x = np.asarray(x[t0:], np.float64)
    _, f0, B = RL.ladder(np.concatenate([np.zeros(10), x]), sr, key)
    s = x[int(A * sr):int(B_ * sr)]
    n = 1 << 17
    P = np.abs(np.fft.rfft(s * np.hanning(len(s)), n)) ** 2
    f = np.fft.rfftfreq(n, 1.0 / sr)
    res = sr / len(s)
    fm = lambda m: m * f0 * np.sqrt(1 + B * m * m)  # noqa: E731
    parts = np.array([fm(m) for m in range(1, 400) if fm(m) < sr / 2])
    top = P.max()
    clear = lambda q, ref: np.min(np.abs(ref - q)) > 2 * res + 0.006 * q  # noqa: E731
    sums = np.array(sorted({fm(a) + fm(b) for a in range(1, 41) for b in range(a, 41)}))
    sums = np.array([q for q in sums if EDGES[0] <= q < EDGES[-1] and clear(q, parts)])
    rng = np.random.default_rng(key)
    base = []
    for q in rng.uniform(EDGES[0], EDGES[-1], 4000):
        if clear(q, parts) and (len(sums) == 0 or np.min(np.abs(sums - q)) > 2 * res):
            base.append(q)
    base = np.array(base)

    def level(qs):
        out = []
        for lo, hi in zip(EDGES[:-1], EDGES[1:]):
            q = qs[(qs >= lo) & (qs < hi)] if len(qs) else qs
            if len(q) < 3:
                out.append(np.nan)
                continue
            # (each position's peak within half a resolution: a sum's exact place moves with the ladder's error)
            v = [P[(f >= p - 0.5 * res) & (f <= p + 0.5 * res)].max() for p in q]
            out.append(10 * np.log10(np.mean(v) / top + 1e-30))
        return np.array(out)
    ls, lb = level(sums), level(base)
    if not transfer:
        return ls, lb
    # THE TRANSFER: each clear sum's level over its strongest parent pair's
    # product (dB re the top partial, both), mean per band -- what the
    # string adds, whatever the partials themselves are
    Lp = lambda q: 10 * np.log10(P[(f >= q - 0.5 * res) & (f <= q + 0.5 * res)].max() / top + 1e-30)  # noqa: E731
    lpart = [Lp(fm(m)) if fm(m) < sr / 2 - res else -300.0 for m in range(1, 41)]
    best = {}
    for a in range(1, 41):
        for b in range(a, 41):
            q = fm(a) + fm(b)
            if not (EDGES[0] <= q < EDGES[-1]) or not clear(q, parts) or lpart[b - 1] < -250:
                continue
            pr = lpart[a - 1] + lpart[b - 1] + (6.02 if a != b else 0.0)
            kq = round(q, 1)
            if kq not in best or pr > best[kq][1]:
                best[kq] = (q, pr)
    tr = []
    for lo, hi in zip(EDGES[:-1], EDGES[1:]):
        v = [Lp(q) - pr for q, pr in best.values() if lo <= q < hi]
        tr.append(np.mean(v) if len(v) >= 3 else np.nan)
    return ls, lb, np.array(tr)


def main(argv):
    out = argv[1] if len(argv) > 1 else os.path.join(HERE, "phantoms.json")
    U.REF[0] = REF
    data = {}
    for d, v in DYNS.items():
        R = U.recordings(d)
        for k in KEYS:
            xr, sr = U.load(R[k])
            rs, rb = measure(xr, sr, k)
            xo, so = U.render(PROGRAM, k, v, 1.0)
            os_, ob = measure(xo, so, k)
            data["%d_%d" % (k, v)] = dict(real_sum=rs.tolist(), real_base=rb.tolist(),
                                          ours_sum=os_.tolist(), ours_base=ob.tolist())
            print("key %d v%d done" % (k, v), flush=True)
    json.dump(dict(edges=EDGES.tolist(), data=data), open(out, "w"))
    print("bands from", " ".join("%d" % e for e in EDGES[:-1]))
    print("excess of the sums over the baseline, dB: real / ours   [sum level re the top partial: real / ours]")
    for k in KEYS:
        for v in DYNS.values():
            r = data["%d_%d" % (k, v)]
            cells = []
            for i in range(len(EDGES) - 1):
                er = r["real_sum"][i] - r["real_base"][i]
                eo = r["ours_sum"][i] - r["ours_base"][i]
                cells.append("   .   " if not np.isfinite(er) else "%3.0f/%-3.0f" % (er, eo if np.isfinite(eo) else -99))
            print("  %3d v%-3d %s" % (k, v, " ".join(cells)))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
