"""THE DEEP BASS A/B (2026-11-28): the grand before and after its deep bass's
boost, partial scatter and single strings' two modes (GrandPianoProperties.
bass_decay_boost, partial_decay_scatter_dbps, partial_level_scatter_db,
polar_below_hz).

    python3 examples/grand_hammer/bass_ab.py OUTDIR [MIDI [SECONDS]]

OUTDIR/bass_notes_ab.wav: A#0-C2 every whole tone at the middle layer, each
three times -- VCSL's Steinway B, ours before, ours after -- 5 s apiece,
each trio peak-normalised alike. With MIDI: OUTDIR/<name>_before.wav and
_after.wav, its first SECONDS (60) on program 0 as it plays (blockrender).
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
# (the settings under test that the class has: the 2026-11-28 deep-bass trial's, set aside -- its
#  patch kept -- after Ben's ear: "the old way sounds more natural")
NEW = {k: getattr(C, k) for k in ('bass_decay_boost', 'partial_decay_scatter_dbps', 'partial_level_scatter_db',
                                  'polar_below_hz') if hasattr(C, k)}
KEYS = [("A#0", 22), ("C1", 24), ("D1", 26), ("E1", 28), ("F#1", 30), ("G#1", 32), ("A#1", 34), ("C2", 36)]


def setting(on):
    for k, v in NEW.items():
        setattr(C, k, v if on else 0.0)


def main(argv):
    out = argv[1]
    os.makedirs(out, exist_ok=True)
    import harpsi_ab as A
    from roomtail import write_wav
    A.NOTE_S = 5.0
    gap, rest = np.zeros(int(A.GAP_S * A.SR)), np.zeros(int(0.8 * A.SR))
    parts = []
    for nm, k in KEYS:
        trio = [A.fit_note(*U.load(os.path.join(U.STEINWAY, "JHPiano_NoSus_Close_%s_vl3_rr1.wav" % nm)))]
        for on in (False, True):
            setting(on)
            trio.append(A.fit_note(*U.render(0, k, U.VEL[2], 5.5)))
        for i, x in enumerate(trio):
            parts += [x, gap if i < 2 else rest]
        print(nm, "done")
        sys.stdout.flush()
    x = np.concatenate(parts)
    write_wav(os.path.join(out, "bass_notes_ab.wav"), np.stack([x, x], 1), A.SR)
    if len(argv) > 2:
        import bitident as BI
        import blockrender as B
        secs = float(argv[3]) if len(argv) > 3 else 60.0
        name = os.path.splitext(os.path.basename(argv[2]))[0]
        mid = os.path.join(out, name + ".excerpt.mid")
        BI.excerpt(argv[2], secs).save(mid)
        for on in (False, True):
            setting(on)
            L, R = B.render(mid)[:2]
            y = np.stack([np.asarray(L, np.float64), np.asarray(R, np.float64)], 1)
            write_wav(os.path.join(out, "%s_%s.wav" % (name, "after" if on else "before")), y, B.SR)
            print(name, "after" if on else "before", "done")
            sys.stdout.flush()
    setting(True)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
