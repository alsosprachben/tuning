#!/usr/bin/env python3
"""EACH RANK'S LEVEL ACROSS THE KEYBOARD, FROM THE SIMULATED PIPE (Ben
2026-11-25: "use simulated physics"). The bake (examples/organ_bake.py) wrote
each class's harmonic tables with the fundamental at 1 on every key and one
level a rank, held over C3-C5; nothing set the level from bass to treble but
that, and the bass reeds and the Bourdon lost what the Piteå tables had
carried. Here each rank's pipe is simulated over its compass at its own
sounding pitch (fluepipe_sim's harmonic balance for the flues,
reedpipe_sim's tongue for the reeds) and its radiated power read key by key.

    python3 examples/organ_levels.py --simulate [CLASS ...]   solve, cache, print
    python3 examples/organ_levels.py --show [CLASS ...]       the cached levels against the tables'
    python3 examples/organ_levels.py --write [CLASS ...]      each class's tables carrying its level (tonelib)

A STEP OF THE ORGAN'S BUILD (examples/organ_build.py: bake, wind, levels,
regulate). The write starts from the bake's bare tables (examples/
organ_bare_tables.json) every time, so it can be rerun; it folds in the voicer's
regulation (examples/organ_regulation.json) where there is one. A rank's
level is held where its balance was set by ear: the manuals' C3-C5, the
Pedal's own compass (PEDAL_LEVEL_KEYS).

Levels are the simulator's own dB (alike for every stop on its wind), at
written C1-C7 times the rank's ratio; a pipe too small to speak in the jet
model holds the highest that does, and below 16 Hz the lowest simulated.
"""
import json
import math
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path[:0] = [ROOT, HERE]

import organ_construct as OC  # noqa: E402
import organ_bake as OB  # noqa: E402

WRITTEN = (24, 36, 48, 60, 72, 84, 96)      # C1..C7, the keys the levels are read at
LOWEST_HZ = 16.0                            # under it the lowest simulated pipe's level holds


def _ratio(rank):
    return OB.rank_ratio(rank)


def pitches(name):
    """The rank's sounding pitches at WRITTEN (Hz), those under LOWEST_HZ dropped."""
    rank = OB.CLASSES[name][1]
    return [f for f in (261.63 * _ratio(rank) * 2 ** ((k - 60) / 12.0) for k in WRITTEN) if f >= LOWEST_HZ]


def simulate(name, cache):
    """{Hz: radiated dB} over the rank's compass, from the cache where its
    stop and the simulator's constants are unchanged."""
    import fluepipe_sim as F
    stop = OB.CLASSES[name][0]
    k = "K|" + OB._key(F, stop) + name + json.dumps(WRITTEN)
    fs = pitches(name)
    # (the entry's own pitches must be the rank's: the key does not hold the rank's pitch, and the Grand
    #  Cornet kept its 8' levels when its Bourdon row left it a 4' rank, 2026-12-07)
    if k in cache and sorted(round(float(a), 3) for a in cache[k]) == sorted(round(f, 3) for f in fs):
        return {float(a): b for a, b in cache[k].items()}
    out = {}
    if stop.startswith("reed:"):
        import reedpipe_sim as R
        last = None
        for f in fs:
            lvl = R.tuned_tone(stop[5:], f, secs=0.8)[2]
            if lvl < -100:              # past the highest that speaks: its level holds
                lvl = last
            if lvl is not None:
                out[f] = float(lvl)
                last = lvl
            print("    %s %.1f Hz: %s" % (name, f, "%.1f dB" % lvl if lvl is not None else "silent"), flush=True)
    else:
        start = min(fs, key=lambda f: abs(math.log(f / 250.0)))
        tab = OB._sweep(F, stop, min(fs) * 0.97, max(fs) * 1.03, start)
        top = max(tab)
        for f in fs:
            out[f] = float(F.at(tab, min(f, top))[2])
            print("    %s %.1f Hz: %.1f dB%s" % (name, f, out[f], " (the top's)" if f > top * 1.03 else ""),
                  flush=True)
    cache[k] = {str(a): b for a, b in out.items()}
    with open(OB.CACHE, "w") as fh:
        json.dump(cache, fh)
    return out


def table_db(cls, f):
    """The class's harmonic table at f as the renderer blends it: its power, dB."""
    g = np.asarray(cls.mode_gains_at(cls, f) if isinstance(cls, type) else cls.mode_gains_at(f), float)
    return 10 * math.log10(float(np.sum(g * g)) + 1e-30)


MAX_ANCHORS = 8                 # the native voice's tables (nv.h pts_hz[8])
# THE TABLES AS THE BAKE LEFT THEM, before their levels (organ_bare_tables.json):
# each write starts from these (a write over levelled tables would drift)
# WHERE A RANK'S LEVEL IS HELD: where its balance was set by ear -- the
# manuals' C3-C5 (organ_bake.LEVEL_KEYS); the Pedal's own compass, C2-C3 (Ben:
# held at C3-C5 its bottom rose +5..12 dB, "a large bias around the bottom of the 16'")
PEDAL_LEVEL_KEYS = OB.SPEC["pedal_level_keys"]
_BASE = {}


BARE = os.path.join(HERE, OB.SPEC["bare"])


def base_points(name):
    """The class's mode_gains_points as the bake wrote them, bare (examples/
    organ_bare_tables.json, which organ_bake.py --write keeps)."""
    if "bare" not in _BASE:
        _BASE["bare"] = json.load(open(BARE))
    return tuple((a, tuple(g)) for a, g in _BASE["bare"][name])


def level_keys(name):
    """The written keys a rank's level is held at."""
    import tonelib as T
    rank = OB.CLASSES[name][1]
    pc = getattr(T, OB.SPEC["host"])
    ped = (getattr(pc, 'divisions', None) or ("",))
    d = T.rank_division(pc, rank)
    keys = PEDAL_LEVEL_KEYS if d < len(ped) and ped[d] == OB.SPEC["pedal_division"] else OB.LEVEL_KEYS
    # (a rank of short compass -- a Cornet from middle C -- is held where it has pipes: the Cs
    #  of its own compass, as many. Held at a key it lacks, a third of its level was silence
    #  and its simulated pipe one that is not there: the French Grand Cornet, 2026-12-07)
    kr = next((r[6] for r in pc.stop_ranks if r[0] == rank and len(r) > 6 and r[6]), None)
    if kr is not None and (min(keys) < kr[0] or max(keys) > kr[1]):
        c0 = -(-kr[0] // 12) * 12
        keys = tuple(k for k in (c0 + 12 * i for i in range(len(keys))) if k <= kr[1])
    return keys
HELD = tuple(OB.SPEC["held"])    # (stops whose level is by ear: their tables as they are)


_interp_db = OC.interp_db       # (organ_construct's: the device's too)


anchors = OC.level_anchors     # (organ_construct's)


def leveled_points(name, cache):
    """The class's mode_gains_points with each anchor's table carrying the
    simulated level there (its tone, the table the renderer had at that pitch),
    re its own where its balance was set by ear (level_keys), and the voicer's
    regulation over it: organ_construct.level_rank's arithmetic (the device's too)."""
    lv = simulate(name, cache)
    rat = _ratio(OB.CLASSES[name][1])
    rat = rat if not isinstance(rat, (list, tuple)) else 1.0
    reg = regulation().get(name)
    pts, moved = OC.level_rank(base_points(name), lv, rat, level_keys(name),
                               {float(a): b for a, b in reg} if reg else None)
    for (a, _), d in zip(pts, moved):
        print("    %s %.1f Hz: %+.1f dB" % (name, a, d), flush=True)
    return pts


REG = os.path.join(HERE, OB.SPEC["regulation"])


def regulation():
    """{class: [[rank Hz, dB], ...]} the voicer's regulation (organ_regulate.py), {} none."""
    return json.load(open(REG)) if os.path.exists(REG) else {}


def anchor_pitches(name, cache=None):
    """The class's anchor pitches as leveled_points places them (Hz)."""
    if cache is None:
        cache = json.load(open(OB.CACHE)) if os.path.exists(OB.CACHE) else {}
    return anchors([a for a, _ in base_points(name)], list(simulate(name, cache)))


def write_one(name, cache=None):
    """The class's levelled tables into the running tonelib (no file): what a
    render in this process now hears."""
    import tonelib as T
    if name in HELD:
        return
    if cache is None:
        cache = json.load(open(OB.CACHE)) if os.path.exists(OB.CACHE) else {}
    pts = tuple((a, tuple(g)) for a, g in leveled_points(name, cache))
    cls = getattr(T, name)
    cls.mode_gains_points, cls.mode_gains = pts, pts[-1][1]


def write(names, cache):
    import re
    path = os.path.join(ROOT, "tonelib.py")
    src = open(path).read()
    for n in names:
        if n in HELD:
            print("  %s: held (its level by ear)" % n)
            continue
        pts = leveled_points(n, cache)
        i = src.index("\nclass %s(" % n) + 1
        j = src.find("\nclass ", i + 1)
        j = len(src) if j < 0 else j
        body = src[i:j]
        marker = ("    # ...AND ITS LEVEL ACROSS THE KEYBOARD, SIMULATED (examples/organ_levels.py:\n"
                  "    # the pipe's radiated power key by key, re its own where its balance was set): each\n"
                  "    # anchor's table at its level there, the tone the table it had\n")
        body, k = re.subn(r"(?:    # \.\.\.AND ITS LEVEL ACROSS[^\n]*\n(?:    #[^\n]*\n)*)?    mode_gains_points = \(\n.*?\n    \)\n",
                          lambda _m: marker + fmt_points(pts) + "\n", body, count=1, flags=re.S)
        if k != 1:
            raise SystemExit("%s: no mode_gains_points of its own" % n)
        src = src[:i] + body + src[j:]
    open(path, "w").write(src)


def fmt_points(pts):
    """organ_bake._fmt_points, with the precision a scaled table needs."""
    lines = ["    mode_gains_points = ("]
    for a, g in pts:
        toks = ["%.6g" % x for x in g]
        chunks, cur = [], ""
        for tok in toks:
            if len(cur) + len(tok) + 2 > 86:
                chunks.append(cur)
                cur = tok
            else:
                cur = tok if not cur else cur + ", " + tok
        chunks.append(cur)
        if len(chunks) == 1:
            lines.append("        (%s, (%s,))," % (a, chunks[0]))
            continue
        lines.append("        (%s, (%s," % (a, chunks[0]))
        for c in chunks[1:-1]:
            lines.append("                  %s," % c)
        lines.append("                  %s))," % chunks[-1])
    lines.append("    )")
    return "\n".join(lines)


def main(argv):
    names = [a for a in argv[1:] if not a.startswith("--")] or list(OB.CLASSES)
    cache = json.load(open(OB.CACHE)) if os.path.exists(OB.CACHE) else {}
    if "--simulate" in argv:
        for n in names:
            print(n, flush=True)
            simulate(n, cache)
    if "--write" in argv:
        write(names, cache)
    if "--show" in argv:
        import tonelib as T
        for n in names:
            lv = simulate(n, cache)
            cls = getattr(T, n)
            inst = cls(261.63, 0, 1, 1)
            ref = np.mean([lv[f] - table_db(inst, f) for f in lv][2:5]) if len(lv) >= 5 else 0.0
            print("%-30s %s" % (n, "  ".join("%.0fHz %+.1f" % (f, lv[f] - table_db(inst, f) - ref)
                                          for f in sorted(lv))))


if __name__ == "__main__":
    main(sys.argv)
