"""THE UPRIGHT A/B (2026-11-28): the upright as committed against its refit
-- the felt refitted, its single strings' modes, its own phantoms.

    python3 examples/grand_hammer/upright_ab.py OUTDIR BEFORE.json AFTER.json [DYN]

OUTDIR/upright_ab_dyn<DYN>.wav: A0-A5 a major third apart -- VSCO 2's
upright, ours before, ours after (each a JSON of UprightPianoProperties'
settings) -- 4 s apiece, each trio peak-normalised alike. DYN the VSCO
layer (1 soft, 2, 3 loud; 2 by default), played at upright_fit.VEL.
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

# (PIANO=cp80: the electric grand on program 2 against Sullivan's CP-80, each take at its layer's velocity)
# (PIANO=grand: the grand on program 0 against VCSL's Steinway, A#0-A#4)
PIANO = os.environ.get("PIANO", "upright")
C = {"cp80": T.ElectricGrandProperties, "grand": T.GrandPianoProperties}.get(PIANO, T.UprightPianoProperties)
KEYS = {"cp80": (27, 34, 42, 50, 57, 63, 68, 76, 85, 97), "grand": (22, 26, 30, 36, 46, 52, 58, 64, 70)}.get(
    PIANO, (21, 25, 29, 33, 37, 45, 53, 61, 69, 77, 81))
PROGRAM = {"cp80": 2, "grand": 0}.get(PIANO, 1)
REF = {"grand": "steinway"}.get(PIANO, PIANO)


def main(argv):
    out, before, after = argv[1], json.load(open(argv[2])), json.load(open(argv[3]))
    dyn = int(argv[4]) if len(argv) > 4 else 2
    os.makedirs(out, exist_ok=True)
    import harpsi_ab as A
    from roomtail import write_wav
    A.NOTE_S = 4.0
    gap, rest = np.zeros(int(A.GAP_S * A.SR)), np.zeros(int(0.8 * A.SR))
    keep = {n: getattr(C, n) for n in after}
    U.REF[0] = REF
    R = U.recordings(dyn)
    parts = []
    for k in [k for k in KEYS if k in R]:
        trio = [A.fit_note(*U.load(R[k]))]
        for v in (before, after):
            for n, x in v.items():
                setattr(C, n, tuple(x) if isinstance(x, list) else x)
            trio.append(A.fit_note(*U.render(PROGRAM, k, U.vel_for(k, dyn), 4.5)))
        for i, x in enumerate(trio):
            parts += [x, gap if i < 2 else rest]
        print(k, "done", flush=True)
    for n, x in keep.items():
        setattr(C, n, x)
    x = np.concatenate(parts)
    write_wav(os.path.join(out, "%s_ab_dyn%d.wav" % (PIANO, dyn)), np.stack([x, x], 1), A.SR)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
