#!/usr/bin/env python3
"""EAR TAKES OF AUDSLEY'S RANKS ON THE OLD SPEECH (Ben 2026-12-05: "Make the takes for the old-speech
ranks too").

A "modes" rank's speech is its organ's reference principal's, scaled by the pipe's own mode time constants
(organ_bake). Audsley's principal was re-voiced after many of his ranks were last built: those still carry
the speech scaled from the church organ's principal (its harmonic exponent 1.341, the upper harmonics
building far slower than the fundamental), the ones rebuilt since (his flutes) his own (-0.014). Each rank
here twice, one test organ, one phrase, one gain -- the same tables, only the speech differing:

  <rank>_a_now      as it is (the old reference's speech)
  <rank>_b_rebuilt  the speech a rebuild gives it (organ_bake --speech-only, his principal's)

Every rank on one chest (the First Organ's, 4 in), its tables voiced there: only the speech differs within a
pair.

    ORGAN_BUILD=audsley python3 examples/organ_bake.py --speech-only CLASS... > SPEECH.log   (no --write)
    python3 examples/speech_ear_takes.py EXPORT.nvx OUT_DIR SPEECH.log
"""
import json
import os
import re
import shutil
import sys
import tempfile

import numpy as np

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "examples"))

# the phrase: flute_ear_takes' (C3 to A4 written; a 16' an octave under, the 32' two)
from flute_ear_takes import PHRASE, BPM  # noqa: E402


def speech_of(log):
    """{class: (cycles, exp)} from organ_bake --speech-only's lines"""
    out = {}
    for l in open(log):
        m = re.match(r"\s+(\w+Properties): ([-\d.]+) cycles, exp ([-\d.]+)", l)
        if m:
            out[m.group(1)] = (float(m.group(2)), float(m.group(3)))
    return out


def build(nvx, d, classes):
    """the test organ in d: each class's library rank a stop on the First Organ; {class: stop name}"""
    import user_organ_check as U
    from builder_check import wait_voiced
    H = U.host(nvx, os.path.join(d, "session.json"))
    H.render(0.5)
    H.call({"call": "part_pick", "row": 0, "pick": U.pick_of(H, lambda p: p["program"] == 19 and p["variation"] == 40
                                                          and not p.get("user"))})
    H.until(lambda: H.parts()[0].get("program") == 19)
    H.call({"call": "part_set", "row": 0, "channel": 0})
    H.render(0.5)
    r = H.call({"call": "organ_new", "name": "Speech takes", "row": 0})
    assert r["draft"].get("on"), r
    H.call({"call": "organ_division", "add": "audsley:div0"})
    names = {}
    for c in classes:
        r = H.call({"call": "stop_add", "rank": "audsley:" + c, "division": 0})
        assert not r.get("error"), r
        secs, s = wait_voiced(H, 900)
        if s.get("error"):
            sys.exit("not voiced: %s" % s["error"])
        names[c] = r["name"]
        print("  stop %r voiced in %.0f s" % (r["name"], secs), flush=True)
    H.call({"call": "builder_close"})
    for _ in range(600):
        H.render(0.5)
        if not H.call({"call": "draft"})["draft"].get("busy"):
            break
    import ctypes
    H.d.nv_host_session_save.argtypes = [ctypes.c_void_p]
    H.d.nv_host_session_save(H.h)
    H.d.nv_host_close(H.h)
    return names


def main(argv):
    import organ_ear_takes as E
    nvx, out, log = argv[1], argv[2], argv[3]
    new = speech_of(log)
    if not new:
        sys.exit("no speech in " + log)
    classes = sorted(new)
    os.makedirs(out, exist_ok=True)
    E.PHRASE, E.BPM = PHRASE, BPM
    mid = os.path.join(out, "phrase.mid")
    E.write_mid(mid)
    d = tempfile.mkdtemp(prefix="speechtakes_")
    d2 = tempfile.mkdtemp(prefix="speechtakes_b_")
    raw = {}
    try:
        names = build(nvx, d, classes)
        if not os.path.exists(os.path.join(d, "layers.json")):      # (library ranks only: no layers of the player's)
            json.dump({"divisions": {}, "pipes": {}, "ranks": {}}, open(os.path.join(d, "layers.json"), "w"))
        for f in ("organs.json", "layers.json", "session.json"):
            shutil.copy(os.path.join(d, f), d2)
        # (an organ of the player's is compiled from its layout each time it loads -- its saved "desc" only for
        #  an older build -- each rank from the layout's "voiced" (as voiced in this organ, on its chest) where it
        #  is there, else the library's: B's speech written into "voiced", a rank voiced on its own wind (not
        #  there) given its compiled self with it -- the same tables either way, as organlib.compile takes them)
        org = json.load(open(os.path.join(d2, "organs.json")))
        o = org["organs"][0]
        ranks, vo = o["desc"]["ranks"], o["layout"].setdefault("voiced", {})
        for c in classes:
            rid = "audsley:" + c
            if rid not in vo:
                vo[rid] = json.loads(json.dumps(ranks[c]))
            old = (vo[rid]["speech_cycles"], vo[rid]["speech_harmonic_exp"])
            vo[rid]["speech_cycles"], vo[rid]["speech_harmonic_exp"] = new[c]
            ranks[c]["speech_cycles"], ranks[c]["speech_harmonic_exp"] = new[c]
            print("  %-40s speech %.2f cycles, exp %.3f -> %.2f, %.3f" % ((c,) + tuple(old) + new[c]))
        json.dump(org, open(os.path.join(d2, "organs.json"), "w"))
        for c in classes:
            short = c.replace("Audsley", "").replace("Properties", "").lower()
            for tag, st in (("a_now", d), ("b_rebuilt", d2)):
                f = os.path.join(out, "%s_%s.raw.wav" % (short, tag))
                E.render(nvx, st, {names[c]}, mid, f)
                raw["%s_%s" % (short, tag)] = f
        for f in ("organs.json", "layers.json", "session.json"):
            shutil.copy(os.path.join(d, f), os.path.join(out, f))
        shutil.copy(os.path.join(d2, "organs.json"), os.path.join(out, "organs_rebuilt_speech.json"))
    finally:
        shutil.rmtree(d, ignore_errors=True)
        shutil.rmtree(d2, ignore_errors=True)
    from scipy.io import wavfile
    data = {}
    for n, f in raw.items():
        sr, x = wavfile.read(f)
        data[n] = x.astype(np.float64) / (32768.0 if x.dtype == np.int16 else 1.0)
        os.remove(f)
    g = 10 ** (-1 / 20) / max(np.abs(x).max() for x in data.values())
    for n, x in sorted(data.items()):
        wavfile.write(os.path.join(out, n + ".wav"), sr, (x * g * 32767).clip(-32767, 32767).astype(np.int16))
        m = x.mean(axis=1) if x.ndim > 1 else x
        print("  %-40s %.1f dB rms" % (n, 10 * np.log10(np.mean((m * g) ** 2) + 1e-30)))
    print("common gain %+.1f dB; in %s" % (20 * np.log10(g), out))


if __name__ == "__main__":
    main(sys.argv)
