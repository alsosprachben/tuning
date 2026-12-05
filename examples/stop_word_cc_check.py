#!/usr/bin/env python3
"""A STOP WORD ON ITS OWN CONTROLLERS, LIVE (Ben, 2026-12-04: "fix the CC102-111
stop words in live"): Audsley's organ (19.40) says its stop word is nine
controllers, CC102-109 and CC111 (CC110 its KEYBOARD) -- seven stops each, bit i
its i-th stop -- but live (live.py and the native host) read a stop word only on
the harmonium's CC43-46: a file's or a controller's registration on Audsley's
was dropped, the default (Major Principal) sounding. Now any voice whose word
is not led by CC11 (the pipe organ's: expression live, its stops the panel's)
is read on its own controllers, a controller not come yet the default's.

  live.py   the word sent through Live.on_midi: the part's drawn stops are the
            word's; one controller changed alone, the others kept;
  nvlive    a held key, the word in the file (two registrations) against the
            same stops drawn as the panel draws them (--stops-at): the same
            sound (within -30 dB), and not the default's.

    python3 examples/stop_word_cc_check.py EXPORT.nvx
"""
import os
import subprocess
import sys
import tempfile

import numpy as np

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)

A = ("grand viol 8", "major flute 8")
B = ("grand viol 8", "trumpet 8")
SR = 48000


def names():
    import tonelib as T
    return [r[0] for r in T.AudsleyOrganProperties.stop_ranks]


def word(st):
    n = names()
    return sum(1 << n.index(x) for x in st)


def py():
    """live.py: how many wrong"""
    os.environ["TUNING_NATIVE_TONE"] = "off"
    import mido
    import live as L
    pt = L.patch_for(19, False, "hybrid440", variation=40)
    lv = L.Live(program=19, rate=SR, frames=128, capacity=65536, verbose=False, threads=1, gpu=False,
                tuner="hybrid440", parts=[L.Part(pt, channel=0)])
    lv.parts[0].patch.warm()

    def run(k=8):
        for _ in range(k):
            lv.callback(None, 128, None, 0)

    def send(cc, v):
        lv.on_midi(mido.Message("control_change", channel=0, control=cc, value=v))

    run(4)
    wrong = 0
    want = {"geigenprincipal 8", "trumpet 8", "II.1 to I"}
    w = word(want)
    for i, cc in enumerate(pt.stop_word_ccs):
        send(cc, (w >> 7 * i) & 127)
    run()
    got = set(lv.parts[0].drawn)
    wrong += got != want
    print("  %s live.py: the word sent, drawn %s" % ("ok   " if got == want else "WRONG", sorted(got)))
    send(102, 0b100)                        # (the low controller alone: the Major Principal there, the rest kept)
    run()
    got, want = set(lv.parts[0].drawn), want | {"major principal 8"}
    wrong += got != want
    print("  %s live.py: CC102 alone, drawn %s" % ("ok   " if got == want else "WRONG", sorted(got)))
    return wrong


def score(path, with_word):
    import mido
    import tonelib as T
    ccs = T.AudsleyOrganProperties.stop_word_ccs
    ev = []
    if with_word:
        for at, st in ((0.1, A), (2.0, B)):
            w = word(st)
            ev += [(at, mido.Message("control_change", channel=0, control=cc, value=(w >> 7 * i) & 127))
                   for i, cc in enumerate(ccs)]
    ev += [(0.3, mido.Message("note_on", channel=0, note=60, velocity=100)),
           (3.8, mido.Message("note_off", channel=0, note=60, velocity=0))]
    m = mido.MidiFile(ticks_per_beat=480)
    t = mido.MidiTrack()
    m.tracks.append(t)
    now = 0
    for at, msg in sorted(ev, key=lambda e: e[0]):
        tk = int(round(at * 960))           # (120 bpm: 960 ticks a second)
        msg.time = tk - now
        now = tk
        t.append(msg)
    m.save(path)


def nv(nvx, d):
    """nvlive: how many wrong"""
    import native as N
    from scipy.io import wavfile
    exe = N.build_nvlive()
    out = {}
    for tag, with_word, extra in (("file", True, []),
                                  ("panel", False, ["--stops-at=0.1:%d,2:%d" % (word(A), word(B))]),
                                  ("default", False, [])):
        mid, wav = os.path.join(d, tag + ".mid"), os.path.join(d, tag + ".wav")
        score(mid, with_word)
        subprocess.run([exe, nvx, "--test", mid, wav, "--seconds=4.5", "--device=null", "--program=19",
                        "--bank=40"] + extra, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        _, x = wavfile.read(wav)
        x = x / float(np.iinfo(x.dtype).max) if x.dtype.kind == "i" else x.astype(np.float64)
        out[tag] = x.mean(axis=1) if x.ndim > 1 else x
    wrong = 0
    for lo, hi, what in ((0.5, 1.9, "first registration"), (2.3, 3.7, "second")):
        f, p, z = (out[k][int(lo * SR):int(hi * SR)] for k in ("file", "panel", "default"))
        e = lambda v: 10 * np.log10(np.mean(v * v) + 1e-30)
        same, apart = e(f - p) - e(p), e(f - z) - e(z)
        ok = same < -30 and apart > -10 and e(f) > -80
        wrong += not ok
        print("  %s nvlive %s: the file's word against the panel's %.1f dB, against the default %.1f dB (level %.1f)"
              % ("ok   " if ok else "WRONG", what, same, apart, e(f)))
    return wrong


def main(argv):
    if "--py" in argv:
        return min(py(), 100)
    nvx = argv[1]
    wrong = subprocess.run([sys.executable, os.path.abspath(__file__), "--py"]).returncode
    wrong += nv(nvx, tempfile.mkdtemp(prefix="stopword_"))
    print("stop word on its own controllers: %d wrong" % wrong)
    return 1 if wrong else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
