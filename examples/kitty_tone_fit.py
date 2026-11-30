#!/usr/bin/env python3
"""FANCY ANIMAL AS A HARMONIC SERIES (tonelib.SfxKittyToneProperties),
fitted to the pulse meow it replaces: the SFX kit's Kitty
(SfxKittyProperties, a throat: a glottal pulse at a time) as Fancy Animal
played it from the keyboard -- GS 123.7 on key 60 before the change.

    python3 examples/kitty_tone_fit.py            # fit, and print the class's numbers
    python3 examples/kitty_tone_fit.py --check    # the class as it stands against the pulse meow

Both rendered dry by blockrender (TUNING_REFLECT=0) and read the same way:
30 ms Hann frames every 25 ms from the onset, the pitch the strongest peak
450-900 Hz, each harmonic its peak within +-0.3 of its multiple, dB. The
pulse meow's formants sit on its own harmonics, so its sound is the series
at the pitch it slides; what the harmonic voice must match:

  gains    each harmonic's level over the first 0.05-0.15 s (mode_gains)
  decay    each harmonic's fall from there to 0.70 s, dB/s -- the meow
           darkening as its pitch falls through its fixed formants -- by
           least squares on the engine's law, decay_db + harmonic_decay_db x
           the mode's ratio (SynthProperties.harmonic_decay), probed once
           to read the law's scale
  pitch    the contour's (pitch_contour: the throat's KIT_STROKES "voiced"
           shape, percussion_map key 85), checked, not fitted
"""
import os
import sys
import tempfile

import numpy as np

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [HERE, os.path.join(HERE, "examples")]
os.environ.setdefault("TUNING_REFLECT", "0")

FRAME, HOP, NH = 0.03, 0.025, 10
T_GAIN = (0.05, 0.15)
T_DECAY = (0.10, 0.70)


def midi(path, variation):
    import mido
    m = mido.MidiFile(ticks_per_beat=480)
    t = mido.MidiTrack()
    m.tracks.append(t)
    t += [mido.Message('control_change', control=0, value=variation, time=0),
          mido.Message('program_change', program=123, time=0),
          mido.Message('note_on', note=60, velocity=100, time=480),
          mido.Message('note_off', note=60, velocity=0, time=960)]
    m.save(path)


def render(variation=7):
    import blockrender as B
    with tempfile.TemporaryDirectory() as d:
        p = os.path.join(d, "k.mid")
        midi(p, variation)
        L, R = B.render(p)[:2]
    return 0.5 * (np.asarray(L, float) + np.asarray(R, float)), B.SR


def frames(x, sr):
    """[(t, f0, [h1..hNH dB])] from the onset"""
    a = int(np.argmax(np.abs(x) > np.abs(x).max() * 0.01))
    x = x[a:]
    fr, hop = int(FRAME * sr), int(HOP * sr)
    N = 1 << 16
    f = np.fft.rfftfreq(N, 1 / sr)
    w = np.hanning(fr)
    out = []
    for i in range(0, int(0.8 * sr) - fr, hop):
        X = np.abs(np.fft.rfft(x[i:i + fr] * w, N)) * 2 / w.sum()
        b = (f > 450) & (f < 900)
        f0 = f[b][np.argmax(X[b])]
        hs = [20 * np.log10(X[(f > f0 * (k - 0.3)) & (f < f0 * (k + 0.3))].max() + 1e-12) for k in range(1, NH + 1)]
        out.append((i / sr, f0, np.array(hs)))
    return out


def summary(fr):
    t = np.array([x[0] for x in fr])
    H = np.array([x[2] for x in fr])
    g = H[(t >= T_GAIN[0]) & (t <= T_GAIN[1])].mean(0)
    m = (t >= T_DECAY[0]) & (t <= T_DECAY[1])
    slope = np.array([np.polyfit(t[m], H[m, k], 1)[0] for k in range(NH)])
    return g, slope, t, np.array([x[1] for x in fr]), H


def main(argv):
    import tonelib as T
    K = T.SfxKittyToneProperties
    ref = summary(frames(*render_pulse()))
    if "--check" in argv:
        ours = summary(frames(*render()))
        report(ref, ours)
        return 0
    # 1. THE GAINS at the onset: flat probe, then each harmonic moved by its difference
    K.decay_db, K.harmonic_decay_db = 0.0, 0.0
    K.mode_gains = (1.0,) * NH
    flat = summary(frames(*render()))
    gains = np.array(K.mode_gains) * 10 ** ((ref[0] - flat[0]) / 20.0)
    gains[ref[0] < -110] = 0.0                  # (nothing there in the pulse meow)
    K.mode_gains = tuple(float("%.4g" % g) for g in gains)
    # 2. THE LAW's SCALE: decay_db 1 alone, its slope per unit of decay_db
    K.decay_db = 1.0
    probe = summary(frames(*render()))
    kappa = float(np.median(probe[1][:8] - flat[1][:8]))      # (dB/s a unit: negative)
    # 3. DECAY: target - flat slopes = kappa * (a + b * ratio), least squares over h1-h8
    r = np.array(K.mode_ratios[:8])
    want = (ref[1] - flat[1])[:8] / kappa
    A = np.stack([np.ones(8), r], 1)
    (a, b), *_ = np.linalg.lstsq(A, want, rcond=None)
    K.decay_db, K.harmonic_decay_db = float("%.4g" % a), float("%.4g" % b)
    ours = summary(frames(*render()))
    # 4. A SECOND PASS on the gains (the decay moved the window's mean)
    K.mode_gains = tuple(float("%.4g" % (g * 10 ** ((rg - og) / 20.0))) if g else 0.0
                         for g, rg, og in zip(K.mode_gains, ref[0], ours[0]))
    ours = summary(frames(*render()))
    report(ref, ours)
    print("\n    mode_gains = %r" % (K.mode_gains,))
    print("    decay_db = %r" % K.decay_db)
    print("    harmonic_decay_db = %r" % K.harmonic_decay_db)
    return 0


def render_pulse():
    """the pulse meow as Fancy Animal played it: the SFX 2 set's Fancy Animal key from the keyboard"""
    import patch_map as P
    keep = P.VARIATIONS[(123, 7)]
    P.VARIATIONS[(123, 7)] = P._sc88_class(("kit", 77, 60), "pulse_123_7")[0]
    try:
        return render()
    finally:
        P.VARIATIONS[(123, 7)] = keep


def report(ref, ours):
    print("harmonic   gain: pulse  ours  (dB)   fall: pulse  ours  (dB/s)")
    for k in range(8):
        print("  h%-2d       %7.1f %7.1f         %7.1f %7.1f" % (k + 1, ref[0][k], ours[0][k], ref[1][k], ours[1][k]))
    n = min(len(ref[2]), len(ours[2]))
    d = 1200 * np.log2(ours[3][:n] / ref[3][:n])
    print("pitch: ours - pulse, cents, frame by frame (0.03 s frames; a bin is ~%.0f c at 640 Hz):"
          % (1200 * np.log2((640 + 44100 / 65536) / 640)))
    print("  " + " ".join("%+.0f" % v for v in d[:30]))
    print("level of h2-h3 over the note, dB (pulse / ours):")
    print("  " + " ".join("%.0f/%.0f" % (a, b) for a, b in zip(ref[4][:n:3, 1], ours[4][:n:3, 1])))


if __name__ == "__main__":
    sys.exit(main(sys.argv))
