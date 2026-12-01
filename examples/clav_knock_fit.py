#!/usr/bin/env python3
"""THE CLAVINET's STRIKE KNOCK, FITTED (tonelib.ClavinetProperties.strike_noise_db):
the key, its rebound and the tangent on the anvil, as noise rows at the onset.

Its shape is the mechanism's -- the impact shakes the string broadband and the
magnet reads its velocity: +6 dB an octave up to the rubber tip's corner, and
past it the contact's -12 on top (so -6). Two numbers are fitted: its level
at that peak and the corner. The target is wah-immune: each band's level in a
strike's first 8 ms over its level 30-60 ms later (0.3-1 / 1-4 / 4-12 kHz),
median over strikes out of near-silence (what came 25-5 ms before 6 dB under
them), on Ruffing's D6 (Wikimedia Commons; played through a wah, which moves
both ends of the ratio alike) against ours playing a riff in its feel.

    python3 examples/clav_knock_fit.py REF.wav                 # the reference, ours as it is
    python3 examples/clav_knock_fit.py REF.wav LEVEL CORNER    # ours with that knock
    python3 examples/clav_knock_fit.py REF.wav --grid          # a grid of both

Each of ours also prints the riff's level (rms, dB): the knock must sit under
the strike, not swamp the note -- the ratio alone is met by a knock loud
enough to be most of the sound. (2026-11-30: his ten 2.6 / 8.0 / 14.5 dB;
ours bare -6.2 / -4.9 / 5.8; +6 dB at 1.8 kHz falling 3000 dB/s, -3.9 /
-2.6 / 7.1, the riff +3.4 dB -- and its peak 13 dB over the notes': the
bands start together, an impulse. The voice's is banked at -12, the loudest
that does not spike, by Ben's ear. Run dry: it sets
TUNING_REFLECT=0 for ours.)
    python3 examples/clav_knock_fit.py REF.wav LEVEL CORNER DBS
"""
import math
import os
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [os.path.join(HERE, 'examples'), HERE]

import numpy as np

SIX = 0.1345                     # s a sixteenth: ~111.5 bpm, the take's
# (sixteenth, notes, velocity, length in sixteenths): one bar in the feel of
# the take's opening (positions and accents from its onsets; notes a guess)
BAR = [(0, (31,), 110, 1.6), (2, (43,), 110, 1.5), (4, (41,), 85, 0.7), (5, (38,), 85, 1.5),
       (7, (39,), 80, 0.7), (8, (62, 65, 69), 115, 1.6), (10, (40,), 90, 0.7), (11, (38,), 95, 0.7),
       (12, (38,), 55, 0.5), (13, (40,), 85, 0.7), (14, (48,), 110, 0.7), (15, (38,), 90, 0.7)]
BANDS = (45, 57, 71, 90, 113, 143, 180, 226, 285, 359, 453, 570, 718, 905, 1140, 1437, 1810, 2281, 2874,
         3620, 4561, 5747, 7241, 9123, 11494)


def table(peak_db, corner_hz, slope=6.0):
    """the knock's third-octave table: slope dB an octave (the magnet's 6) under the
    corner, a contact's -12 more over it, peak_db at its top"""
    raw = [slope / 6.0206 * 20 * math.log10(f / 1000.0) - 10 * math.log10(1 + (f / corner_hz) ** 4) for f in BANDS]
    m = max(raw)
    return tuple((f, round(peak_db + r - m, 1)) for f, r in zip(BANDS, raw))


def midi():
    import mido
    m = mido.MidiFile(type=0, ticks_per_beat=480)
    t = mido.MidiTrack()
    m.tracks.append(t)
    t.append(mido.MetaMessage("set_tempo", tempo=int(SIX * 4 * 1e6), time=0))
    t.append(mido.Message("program_change", channel=0, program=7, time=0))
    ev = []
    for bar in range(4):
        for pos, notes, vel, ln in BAR:
            on = (bar * 16 + pos) * 120
            for n in notes:
                ev.append((on, 1, n, vel))
                ev.append((on + int(ln * 120), 0, n, 0))
    ev.sort(key=lambda e: (e[0], e[1]))
    now = 0
    for tk, kind, n, v in ev:
        t.append(mido.Message("note_on" if kind else "note_off", channel=0, note=n, velocity=v, time=tk - now))
        now = tk
    t.append(mido.Message("note_off", channel=0, note=0, velocity=0, time=960))
    return m


def refine(x, sr, out):
    """each onset at its 1 ms envelope's steepest rise within 15 ms, kept where what
    came 25-5 ms before is 6 dB or more under its first 8 ms"""
    ref, w = [], int(0.001 * sr)
    for t in out:
        i0 = max(0, int((t - 0.015) * sr))
        e = 10 * np.log10(np.convolve(x[i0:i0 + int(0.03 * sr)] ** 2, np.ones(w) / w, 'same') + 1e-20)
        i = i0 + int(np.argmax(e[w:] - e[:-w]))
        pre = np.mean(x[max(0, i - int(0.025 * sr)):i - int(0.005 * sr)] ** 2)
        if np.mean(x[i:i + int(0.008 * sr)] ** 2) > 4 * pre:
            ref.append(i / sr)
    return ref


def detect(x, sr):
    """the reference's onsets: spectral flux peaks 90 ms apart, refined"""
    hop, fr = 256, 1024
    n = (len(x) - fr) // hop
    S = np.array([np.abs(np.fft.rfft(x[k * hop:k * hop + fr] * np.hanning(fr))) for k in range(n)])
    fl = np.maximum(0, np.diff(np.log(S + 1e-6), axis=0)).sum(1)
    thr = np.median(fl) + 2.5 * np.std(fl)
    out = []
    for k in range(1, len(fl) - 1):
        if fl[k] > thr and fl[k] >= fl[k - 1] and fl[k] >= fl[k + 1]:
            t = (k + 1) * hop / sr
            if not out or t - out[-1] > 0.09:
                out.append(t)
    return refine(x, sr, out)


def measure(x, sr, ons):
    from scipy.signal import butter, sosfiltfilt
    out = []
    for lo, hi in ((300, 1000), (1000, 4000), (4000, 12000)):
        y = sosfiltfilt(butter(4, [lo, hi], 'band', fs=sr, output='sos'), x)
        r = [10 * np.log10(max(np.mean(y[int(o * sr):int((o + 0.008) * sr)] ** 2), 1e-30)
                           / max(np.mean(y[int((o + 0.03) * sr):int((o + 0.06) * sr)] ** 2), 1e-30)) for o in ons]
        out.append(float(np.median(r)))
    return out


def ours(level=None, corner=None, dbs=None):
    """our riff's ratios, in a fresh process (a class's export is cached per process)"""
    import subprocess
    r = subprocess.run([sys.executable, os.path.abspath(__file__), '--one', str(level), str(corner), str(dbs)],
                       capture_output=True, text=True, env=dict(os.environ, TUNING_REFLECT='0'), cwd=HERE)
    return [float(v) for v in r.stdout.split()[-4:]]


def one(level, corner, dbs):
    import tonelib as T
    import blockrender as B
    if os.environ.get('CLAV_NO_LOOP'):     # (the highs on the fitted law alone: a before)
        T.ClavinetProperties.loop_from = 0
    if level != 'None':
        C = T.ClavinetProperties
        C.strike_noise_db = table(float(level), float(corner))
    if dbs != 'None':
        T.ClavinetProperties.strike_noise_dbs = float(dbs)
    L, R = B.render(midi())[:2]
    x = np.asarray(L, np.float64) + np.asarray(R, np.float64)
    t0 = np.argmax(np.abs(x) > 1e-4) / B.SR
    ons = sorted({(bar * 16 + pos) * SIX + t0 for bar in range(4) for pos, *_ in BAR})
    # ...and the riff's level, dB (rms): the knock must sit under the strike, not swamp the note
    print(" ".join("%.2f" % v for v in measure(x, B.SR, refine(x, B.SR, ons))),
          "%.2f" % (10 * np.log10(np.mean(x * x))))


def main(argv):
    if argv[1] == '--one':
        return one(argv[2], argv[3], argv[4])
    from scipy.io import wavfile
    from scipy.signal import resample_poly
    sr, th = wavfile.read(argv[1])
    th = th.astype(np.float64)[: int(8.72 * sr)] / 32768.0     # (its first four bars)
    th = th.sum(1) if th.ndim > 1 else th
    import blockrender as B
    if sr != B.SR:
        th, sr = resample_poly(th, int(B.SR), sr), int(B.SR)
    on = detect(th, sr)
    print("reference (%d strikes): %.1f / %.1f / %.1f dB" % ((len(on),) + tuple(measure(th, sr, on))))
    if len(argv) > 2 and argv[2] == '--grid':
        for lv in (11, 13, 15):
            for c in (1400, 1800, 2500):
                print("ours, +%d dB at %d Hz: %.1f / %.1f / %.1f dB, level %.1f dB" % ((lv, c) + tuple(ours(lv, c))))
    elif len(argv) > 3:
        dbs = argv[4] if len(argv) > 4 else None
        print("ours, +%s dB at %s Hz, %s dB/s: %.1f / %.1f / %.1f dB, level %.1f dB" % (
            (argv[2], argv[3], dbs) + tuple(ours(argv[2], argv[3], dbs))))
    else:
        print("ours as it is: %.1f / %.1f / %.1f dB, level %.1f dB" % tuple(ours()))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
