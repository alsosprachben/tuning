#!/usr/bin/env python3
"""THE REEDS' EFFORT LAWS, from Iowa's pp, mf and ff runs: how far each
reed's colour opens per dB of level -- tonelib's effort_tilt, the law the
file render reads from a note's velocity against its part's median, and live
reads from aftertouch (live._press_tilt; native slab press_groups).

    python3 examples/reed_effort_fit.py [alto|soprano|oboe|bassoon|flute|altoflute|bassflute ...]

Measured as the brass's, the Bb clarinet's and the bass clarinet's were
(examples/bsclar_fit.py, whose note finding, ladder and tilt it shares):

  notes    a 20 ms RMS envelope over -40 dB re the file's loudest, held 0.6 s
  steady   0.25 s after the note speaks to 0.25 s before it stops
  pitch    the lowest spectral peak over 0.3 x the strongest, no lower than
           the run's first note (its Iowa name), to the semitone -- searched
           to 2.4 kHz (the soprano sax's top run reaches Eb6, the flute's Db7)
  level    the steady part's RMS, dB (Iowa's gain is fixed across a set)
  ladder   h1-h12 each its peak, dB re h1; its TILT the least-squares slope
           against log2(harmonic), dB per doubling

Matched note for note by semitone across the dynamics; effort_tilt is the
tilt's change per dB of the level's change, a regression through zero over
every pp->mf and mf->ff pair -- and each register's, and pp->mf against
mf->ff apart (a law that is not one slope: effort_tilt_up, the clarinet's).

The runs (~/Documents/refs/sax_dyn, reed_dyn, flute_dyn; sources.md): Iowa MIS, the no-vibrato
sets, pulled 2026-11-29.
"""
import glob
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [HERE, os.path.join(HERE, "examples")]

import bsclar_fit as B  # noqa: E402

REFS = os.path.expanduser("~/Documents/refs")
INSTRUMENTS = {
    "alto": os.path.join(REFS, "sax_dyn", "AltoSax.NoVib.%s.*.aiff"),
    "soprano": os.path.join(REFS, "sax_dyn", "SopSax.NoVib.%s.*.aiff"),
    "oboe": os.path.join(REFS, "reed_dyn", "Oboe.%s.*.aiff"),
    "bassoon": os.path.join(REFS, "reed_dyn", "Bassoon.%s.*.aiff"),
    "flute": os.path.join(REFS, "flute_dyn", "Flute.nonvib.%s.*.aiff"),
    "altoflute": os.path.join(REFS, "flute_dyn", "AltoFlute.%s.*.aiff"),
    "bassflute": os.path.join(REFS, "flute_dyn", "BassFlute.%s.*.aiff"),
}


def f0_of(seg, sr, lo_midi):
    S = np.abs(np.fft.rfft(seg * np.hanning(len(seg)), 8 * len(seg)))
    f = np.fft.rfftfreq(8 * len(seg), 1 / sr)
    ok = (f > 440.0 * 2 ** ((lo_midi - 1.5 - 69) / 12.0)) & (f < 2400)
    idx = np.flatnonzero(ok & (S > 0.3 * S[ok].max()))
    return float(f[idx[0]])


B.f0_of = f0_of


def lowest_of(path):
    """The run's lowest note from its Iowa name -- a run ("..._Db2B2.aiff": Db2) or one note ("...C7.aiff")."""
    import re
    m = re.search(r"\.([A-G]b?)(\d)(?:[A-G]b?\d)?\.aiff$", path)
    return 12 * (int(m.group(2)) + 1) + B.NAMES[m.group(1)]


B.lowest_of = lowest_of


def ladder(seg, sr, f0):
    """h1-h12 as bsclar_fit's, the ones under 0.45 of the rate only (a flute's top
    notes: h12 of 2 kHz is past Nyquist) -- the rest NaN"""
    S = np.abs(np.fft.rfft(seg * np.hanning(len(seg)), 4 * len(seg)))
    f = np.fft.rfftfreq(4 * len(seg), 1 / sr)
    out = []
    for m in range(1, B.NH + 1):
        band = (f > f0 * (m - 0.3)) & (f < f0 * (m + 0.3))
        out.append(20 * np.log10(S[band].max() + 1e-12) if f0 * (m + 0.3) < 0.45 * sr and band.any() else np.nan)
    return np.array(out) - out[0]


def tilt(lad):
    """the slope over the harmonics measured (at least four), dB a doubling"""
    ok = np.isfinite(lad)
    if ok.sum() < 4:
        return np.nan
    return float(np.polyfit(np.log2(np.arange(1, B.NH + 1))[ok], lad[ok], 1)[0])


B.ladder = ladder
B.tilt = tilt


def fit(dl, dt):
    dl, dt = np.asarray(dl, float), np.asarray(dt, float)
    ok = np.isfinite(dl) & np.isfinite(dt)
    dl, dt = dl[ok], dt[ok]
    if len(dl) < 3:
        return float('nan'), float('nan')
    return float(np.sum(dl * dt) / np.sum(dl * dl)), float(np.corrcoef(dl, dt)[0, 1])


def one(name, pattern):
    M = {d: B.measure(pattern % d) for d in ("pp", "mf", "ff")}
    print("%s:" % name)
    for d in M:
        print("  %s: %d notes, MIDI %s-%s" % (d, len(M[d]), min(M[d]) if M[d] else '-', max(M[d]) if M[d] else '-'))
    pairs = {}
    for a, b in (("pp", "mf"), ("mf", "ff")):
        common = sorted(set(M[a]) & set(M[b]))
        pairs[a + b] = [(n, M[b][n]["level"] - M[a][n]["level"], M[b][n]["tilt"] - M[a][n]["tilt"]) for n in common]
        L = [p[1] for p in pairs[a + b]]
        T = [p[2] for p in pairs[a + b]]
        k, r = fit(L, T)
        print("  %s->%s  %3d notes  louder %+5.1f dB (median)  tilt %+5.2f dB  ->  %.3f dB/dB (r %.2f)" % (
            a, b, len(L), np.median(L) if L else np.nan, np.median(T) if T else np.nan, k, r))
    allp = pairs["ppmf"] + pairs["mfff"]
    k, r = fit([p[1] for p in allp], [p[2] for p in allp])
    print("  effort_tilt = %.3f dB of tilt per dB of level (through zero, %d pairs; r %.2f)" % (k, len(allp), r))
    lo, hi = min(p[0] for p in allp), max(p[0] for p in allp)
    edges = np.linspace(lo, hi + 1, 4)
    for i in range(3):
        s = [p for p in allp if edges[i] <= p[0] < edges[i + 1]]
        kk, rr = fit([p[1] for p in s], [p[2] for p in s])
        print("    MIDI %3.0f-%3.0f  %3d pairs: %.3f (r %.2f)" % (edges[i], edges[i + 1] - 1, len(s), kk, rr))
    return k


def main(argv):
    os.environ.setdefault("TMPDIR", "/tmp")
    names = [a for a in argv[1:] if a in INSTRUMENTS] or ["alto", "soprano"]
    for n in names:
        one(n, INSTRUMENTS[n])
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
