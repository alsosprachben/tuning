#!/usr/bin/env python3
"""A WOODWIND's TONE-HOLE LATTICE FROM ITS RELATIVE (tonelib's lattice_*): an
instrument whose cutoff is published nowhere, fitted to the Philharmonia
Orchestra's samples as its better-known relative's lattice moved to its own
register and SCALED -- the scale's error profiled (each scale's rest fitted)
-- and corrected like for like by the same profile of the relative itself on
the Philharmonia's own takes of it (that source's bias against the published
value), as examples/english_horn_fit.py did for the cor anglais.

    python3 examples/lattice_family_fit.py bass_clarinet

Each instrument: its class, its relative's (the published lattice), the
keys its table moves by, its Philharmonia folder and its relative's. The
notes: every "normal" take at the family's dynamic (the same for both:
like for like), its longest per note (1.5, 1, 0.5 s).
"""
import glob
import os
import re
import sys

import numpy as np

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [HERE, os.path.join(HERE, "examples")]

PH = os.path.expanduser("~/Documents/refs/philharmonia/woodwind/Woodwind")
NOTE = dict(C=0, Cs=1, D=2, Ds=3, E=4, F=5, Fs=6, G=7, Gs=8, A=9, As=10, B=11)
LEN = {"15": 1.5, "1": 1.0, "05": 0.5, "025": 0.25}

FAMILY = {
    # (its class, the relative's class, keys its table moves, its folder, its prefix, the relative's folder, prefix)
    # (the clarinet has no mezzo-forte takes: both at forte, like for like)
    "bass_clarinet": ("BassClarinetProperties", "ClarinetProperties", -12, "bass clarinet", "bass-clarinet",
                      "clarinet", "clarinet", "forte"),
}


def takes(folder, prefix, dyn):
    """{midi: path}, the longest `dyn` normal take of each note"""
    best = {}
    for p in glob.glob(os.path.join(PH, folder, prefix + "_*_%s_normal.mp3" % dyn)):
        m = re.search(r"_([A-G]s?)(\d)_(\d+)_%s_normal" % dyn, os.path.basename(p))
        if not m or m.group(3) not in LEN:
            continue
        midi = 12 * (int(m.group(2)) + 1) + NOTE[m.group(1)]
        if midi not in best or LEN[m.group(3)] > best[midi][0]:
            best[midi] = (LEN[m.group(3)], p)
    return {k: v[1] for k, v in best.items()}


def measure(folder, prefix, dyn):
    import english_horn_fit as E
    import reed_effort_fit as R
    from scipy.signal import butter, sosfiltfilt
    out = {}
    for midi, p in sorted(takes(folder, prefix, dyn).items()):
        x = sosfiltfilt(butter(4, 40.0, 'high', fs=E.SR, output='sos'), E.decode(p))
        n = int(0.02 * E.SR)
        e = np.sqrt(np.convolve(x * x, np.ones(n) / n, 'same'))
        on = np.flatnonzero(e > e.max() * 0.1)
        if len(on) < int(0.25 * E.SR):
            continue
        a, b = on[0], on[-1]
        seg = x[a + (b - a) // 4:b - (b - a) // 4]
        f0 = 440.0 * 2 ** ((midi - 69) / 12.0)
        S = np.abs(np.fft.rfft(seg * np.hanning(len(seg)), 8 * len(seg)))
        f = np.fft.rfftfreq(8 * len(seg), 1.0 / E.SR)
        w = (f > f0 * 0.97) & (f < f0 * 1.03)
        f0 = float(f[w][np.argmax(S[w])])
        out[midi] = R.ladder(seg, E.SR, f0)
    return out


def variant(base, table, s, y, lat):
    """base on `table` x s (its formants with it), y = (tonal, octave, knee, fall[, even, even/oct])"""
    a = dict(lattice_table=table, lattice_scale=float(s), tonal_dampening=float(y[0]), octave_dampening=float(y[1]),
             lattice_sharp=float(y[2]), lattice_fall_db=float(y[3]), bore_corner_hz=20000.0, bore_order=2.0,
             lattice_even_flat=bool(lat.lattice_even_flat))
    if getattr(base, 'formants', None):
        a['formants'] = tuple((f * s, w * s, g) for f, w, g in base.formants)
        a['antiformants'] = tuple((f * s, w * s, g) for f, w, g in base.antiformants)
    if len(y) > 4:
        a['even_harmonic_db'], a['even_harmonic_db_per_octave'] = float(y[4]), float(y[5])
    return type(base.__name__ + "Fit", (base,), a)


def best_rest(base, table, s, data, lat, y0, minima=(1.0, 0.0)):
    from scipy.optimize import least_squares
    import woodwind_fit as W

    def resid(y):
        c = variant(base, table, s, y, lat)
        r = []
        for m, lad in data.items():
            md = W.model_ladder(c, m)
            ok = np.isfinite(lad) & (lad > -60.0)
            ok[0] = False
            r.extend(((md[ok] - lad[ok]) / np.sqrt(max(1, ok.sum()))).tolist())
        return np.array(r)
    lo = [-1.0, -1.0, minima[0], minima[1]] + ([-30.0, -5.0] if len(y0) > 4 else [])
    hi = [4.0, 2.0, 12.0, 40.0] + ([10.0, 15.0] if len(y0) > 4 else [])
    y0 = [min(max(v, l + 1e-6), h - 1e-6) for v, l, h in zip(y0, lo, hi)]
    g = least_squares(resid, y0, bounds=(lo, hi), diff_step=1e-3, max_nfev=200)
    return g.x, W.score(variant(base, table, s, g.x, lat), data)[0]


def profile(base, table, data, lat, y0, scales, minima):
    rows = []
    for s in scales:
        y, r = best_rest(base, table, s, data, lat, y0, minima)
        rows.append((s, r, y))
        print("    s %.3f: %.2f dB RMS (knee %.2f, fall %.1f)" % (s, r, y[2], y[3]), flush=True)
    i = int(np.argmin([r for _, r, _ in rows]))
    # (the minimum refined by a parabola through it and its neighbours)
    if 0 < i < len(rows) - 1:
        (s0, r0, _), (s1, r1, _), (s2, r2, _) = rows[i - 1:i + 2]
        A = np.array([[s0 * s0, s0, 1], [s1 * s1, s1, 1], [s2 * s2, s2, 1]])
        a, b, c = np.linalg.solve(A, [r0, r1, r2])
        if a > 0:
            return float(-b / (2 * a)), rows
    return rows[i][0], rows


def main(argv):
    import tonelib as T
    import woodwind_fit as W
    for name in [a for a in argv[1:] if not a.startswith("--")] or list(FAMILY):
        cname, rname, shift, folder, prefix, rfolder, rprefix, dyn = FAMILY[name]
        cls, rel = getattr(T, cname), getattr(T, rname)
        minima = W.MINIMA.get("clarinet" if "clarinet" in name else name, (1.0, 0.0))
        clar = rel.even_harmonic_db is not None and rel.even_harmonic_db_per_octave
        y0r = [rel.tonal_dampening, rel.octave_dampening, rel.lattice_sharp, rel.lattice_fall_db] + \
              ([rel.even_harmonic_db, rel.even_harmonic_db_per_octave] if clar else [])
        rdata = measure(rfolder, rprefix, dyn)
        print("%s: its relative %s on the Philharmonia's %s: %d notes; as it is %.2f dB RMS" % (
            name, rname, rfolder, len(rdata), W.score(rel, rdata)[0]))
        sb, _ = profile(rel, rel.lattice_table, rdata, rel, y0r, (0.7, 0.8, 0.9, 1.0, 1.1, 1.25), minima)
        print("  the Philharmonia's bias on the relative: %.3f of its published cutoff" % sb)
        data = measure(folder, prefix, dyn)
        table = tuple((k + shift, hz) for k, hz in rel.lattice_table)
        print("%s on the Philharmonia's %s: %d notes, MIDI %d-%d; as it is %.2f dB RMS" % (
            name, folder, len(data), min(data), max(data), W.score(cls, data)[0]))
        y0 = [cls.tonal_dampening, cls.octave_dampening, cls.lattice_sharp or 4.0, cls.lattice_fall_db or 12.0] + \
             ([cls.even_harmonic_db, cls.even_harmonic_db_per_octave] if clar else [])
        sc, _ = profile(cls, table, data, rel, y0, (0.35, 0.45, 0.55, 0.65, 0.8, 1.0), minima)
        s = sc / sb
        y, r = best_rest(cls, table, s, data, rel, y0, minima)
        print("  its scale %.3f of the relative's (like for like %.3f / %.3f): %.2f dB RMS; y=%s" % (
            s, sc, sb, r, np.round(y, 4)))
        print("  its cutoff: %s Hz" % ", ".join("%.0f at %d" % (hz * s, k) for k, hz in table))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
