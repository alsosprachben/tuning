#!/usr/bin/env python3
"""FANCY ANIMAL, PULSED AGAINST HARMONIC: an A/B for the ear.

    python3 examples/kitty_tone_ab.py OUT.wav

GS 123.7 played on keys 48, 60 and 72, a meow a key 1.2 s apart, twice:
first as it was (the SFX kit's Kitty from the keyboard: a throat, a glottal
pulse at a time), then as it is (tonelib.SfxKittyToneProperties: the
harmonic series on its pitch contour). Rendered as heard (blockrender, its
room), one file, 1.5 s of silence between the two.
"""
import os
import sys
import tempfile

import numpy as np

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [HERE, os.path.join(HERE, "examples")]

KEYS = (48, 60, 72)


def midi(path):
    import mido
    m = mido.MidiFile(ticks_per_beat=480)
    t = mido.MidiTrack()
    m.tracks.append(t)
    t += [mido.Message('control_change', control=0, value=7, time=0),
          mido.Message('program_change', program=123, time=0)]
    for i, k in enumerate(KEYS):
        t += [mido.Message('note_on', note=k, velocity=100, time=480 if i == 0 else 0),
              mido.Message('note_off', note=k, velocity=0, time=1152)]
    m.save(path)


def render():
    import blockrender as B
    with tempfile.TemporaryDirectory() as d:
        p = os.path.join(d, "ab.mid")
        midi(p)
        L, R = B.render(p)[:2]
    return np.stack([np.asarray(L, float), np.asarray(R, float)], 1), B.SR


def main(argv):
    from scipy.io import wavfile
    import patch_map as P
    keep = P.VARIATIONS[(123, 7)]
    P.VARIATIONS[(123, 7)] = P._sc88_class(("kit", 77, 60), "pulse_123_7")[0]
    try:
        pulse, sr = render()
    finally:
        P.VARIATIONS[(123, 7)] = keep
    tone, _ = render()
    gap = np.zeros((int(1.5 * sr), 2))
    out = np.concatenate([pulse, gap, tone])
    out *= 0.5 / max(np.abs(out).max(), 1e-12)
    wavfile.write(argv[1], sr, out.astype(np.float32))
    print("pulse peak %.4f rms %.5f, harmonic peak %.4f rms %.5f" % (
        np.abs(pulse).max(), np.sqrt((pulse ** 2).mean()), np.abs(tone).max(), np.sqrt((tone ** 2).mean())))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
