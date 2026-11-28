"""THE PHANTOM A/B (2026-11-28): the grand's phantoms from the string
(GrandPianoProperties.phantom_physical) against the old fitted taper.

    python3 examples/grand_hammer/phantom_ab.py OUTDIR [LAYER]

OUTDIR/phantom_ab_vl<LAYER>.wav: A#0-A#4 every major third or so -- VCSL's
Steinway B, ours with the old phantoms, ours with the new -- 4 s apiece,
each trio peak-normalised alike. LAYER the VCSL layer (4, the loudest,
by default: phantoms belong to a hard blow).
"""
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "examples"))
os.environ.setdefault("TUNING_REFLECT", "0")

import tonelib as T  # noqa: E402
import upright_fit as U  # noqa: E402

C = T.GrandPianoProperties
KEYS = [("A#0", 22), ("D1", 26), ("F#1", 30), ("C2", 36), ("A#2", 46), ("E3", 52), ("A#3", 58), ("E4", 64),
        ("A#4", 70)]


def main(argv):
    out = argv[1]
    layer = int(argv[2]) if len(argv) > 2 else 4
    os.makedirs(out, exist_ok=True)
    import harpsi_ab as A
    from roomtail import write_wav
    A.NOTE_S = 4.0
    gap, rest = np.zeros(int(A.GAP_S * A.SR)), np.zeros(int(0.8 * A.SR))
    vel = U.VEL[layer - 1]
    parts = []
    for nm, k in KEYS:
        trio = [A.fit_note(*U.load(os.path.join(U.STEINWAY, "JHPiano_NoSus_Close_%s_vl%d_rr1.wav" % (nm, layer))))]
        for on in (False, True):
            C.phantom_physical = on
            trio.append(A.fit_note(*U.render(0, k, vel, 4.5)))
        for i, x in enumerate(trio):
            parts += [x, gap if i < 2 else rest]
        print(nm, "done", flush=True)
    C.phantom_physical = True
    x = np.concatenate(parts)
    write_wav(os.path.join(out, "phantom_ab_vl%d.wav" % layer), np.stack([x, x], 1), A.SR)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
