"""THE FELT A/B (2026-11-28): the grand's felt as it stands against the
soft-felt refit (grand_stiff_fit.py --lsq: the felt by its squeeze under
10 N, the soft notes' brightness counted), the phantoms from the string in
both.

    python3 examples/grand_hammer/felt_ab.py OUTDIR VALS.json [LAYER]

OUTDIR/felt_ab_vl<LAYER>.wav: A#0-A#5 -- VCSL's Steinway B, ours now, ours
refitted -- 4 s apiece, each trio peak-normalised alike.
"""
import json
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
KEYS = [("A#0", 22), ("F#1", 30), ("C2", 36), ("A#2", 46), ("E3", 52), ("A#3", 58), ("E4", 64), ("A#4", 70),
        ("E5", 76), ("C6", 84)]


def main(argv):
    out, vals = argv[1], json.load(open(argv[2]))
    layer = int(argv[3]) if len(argv) > 3 else 4
    os.makedirs(out, exist_ok=True)
    import harpsi_ab as A
    from roomtail import write_wav
    A.NOTE_S = 4.0
    gap, rest = np.zeros(int(A.GAP_S * A.SR)), np.zeros(int(0.8 * A.SR))
    old = {n: getattr(C, n) for n in vals}
    # (FELT_BEFORE=JSON: the first of ours from that file -- the committed felt -- not the class as it stands)
    before = json.load(open(os.environ["FELT_BEFORE"])) if os.environ.get("FELT_BEFORE") else old
    vel = U.VEL[layer - 1]
    parts = []
    for nm, k in KEYS:
        trio = [A.fit_note(*U.load(os.path.join(U.STEINWAY, "JHPiano_NoSus_Close_%s_vl%d_rr1.wav" % (nm, layer))))]
        for v in (before, vals):
            for n, x in v.items():
                setattr(C, n, x)
            trio.append(A.fit_note(*U.render(0, k, vel, 4.5)))
        for i, x in enumerate(trio):
            parts += [x, gap if i < 2 else rest]
        print(nm, "done", flush=True)
    for n, x in old.items():
        setattr(C, n, x)
    x = np.concatenate(parts)
    write_wav(os.path.join(out, "felt_ab_vl%d.wav" % layer), np.stack([x, x], 1), A.SR)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
