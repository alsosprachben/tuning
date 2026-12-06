#!/usr/bin/env python3
"""ONE LIBRARY RANK, ON ITS HOME DIVISION, A PHRASE (Ben 2026-12-05: the Flauto d'Amore's bass and the 2'
ranks' tops, before and after): a test organ of the tree's own built-in rank on its own division (its own
wind: not voiced again, its tables the tree's description's), played by nvlive --test as the Files card's
heard render. Run once from each tree (before: master's, with its export; after: the branch's) and set the
two at one gain with --pair.

    python3 examples/rank_take.py EXPORT.nvx OUT.wav --rank=audsley:CLASS --division=audsley:divN --phrase=low|top
    python3 examples/rank_take.py --pair BEFORE.wav AFTER.wav     (both rewritten at one gain, -1 dB peak)
"""
import json
import os
import shutil
import sys
import tempfile

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "examples"))

# low: a line from the bottom up (C2 written), where the Flauto d'Amore's bass was a copy of its F#;
# top: the top octave and a half (G5 to C7 written: a 2' sounds G7 to C9, above 4.7 kHz from D6)
PHRASES = {"low": [(36, 1), (38, 1), (40, 1), (41, 1), (43, 1), (45, 1), (47, 1), (48, 1.5), (47, .5), (45, 1),
                   (43, 1), (41, 1), (40, 1), (38, 1), (36, 3)],
           "top": [(79, 1), (81, 1), (83, 1), (84, 1), (86, 1), (88, 1), (89, 1), (91, 1), (93, 1), (95, 1),
                   (96, 2), (93, 1), (91, 1), (88, 1), (84, 1), (79, 3)]}
BPM = 72.0


def main(argv):
    if argv[1] == "--pair":
        import numpy as np
        from scipy.io import wavfile
        xs = []
        for f in argv[2:4]:
            sr, x = wavfile.read(f)
            xs.append(x.astype(np.float64) / (32768.0 if x.dtype == np.int16 else 1.0))
        g = 10 ** (-1 / 20) / max(np.abs(x).max() for x in xs)
        for f, x in zip(argv[2:4], xs):
            wavfile.write(f, sr, (x * g * 32767).clip(-32767, 32767).astype(np.int16))
            print("  %s %.1f dB rms" % (f, 10 * np.log10(np.mean((x * g) ** 2) + 1e-30)))
        print("common gain %+.1f dB" % (20 * np.log10(g)))
        return
    nvx, out = argv[1], argv[2]
    opt = dict(a[2:].split("=", 1) for a in argv[3:] if a.startswith("--") and "=" in a)
    import organ_ear_takes as E
    import user_organ_check as U
    from builder_check import wait_voiced
    E.PHRASE, E.BPM = PHRASES[opt.get("phrase", "low")], BPM
    d = tempfile.mkdtemp(prefix="ranktake_")
    try:
        mid = os.path.join(d, "phrase.mid")
        E.write_mid(mid)
        H = U.host(nvx, os.path.join(d, "session.json"))
        H.render(0.5)
        H.call({"call": "part_pick", "row": 0, "pick": U.pick_of(H, lambda p: p["program"] == 19
                                                              and p["variation"] == 40 and not p.get("user"))})
        H.until(lambda: H.parts()[0].get("program") == 19)
        H.call({"call": "part_set", "row": 0, "channel": 0})
        H.render(0.5)
        r = H.call({"call": "organ_new", "name": "Rank take", "row": 0})
        assert r["draft"].get("on"), r
        r = H.call({"call": "organ_division", "add": opt["division"]})
        assert not r.get("error"), r
        r = H.call({"call": "stop_add", "rank": opt["rank"], "division": 0})
        assert not r.get("error"), r
        name = r["name"]
        secs, s = wait_voiced(H, 900)
        if s.get("error"):
            sys.exit("not voiced: %s" % s["error"])
        print("  stop %r (%s on %s) ready in %.0f s" % (name, opt["rank"], opt["division"], secs), flush=True)
        H.call({"call": "builder_close"})
        for _ in range(600):
            H.render(0.5)
            if not H.call({"call": "draft"})["draft"].get("busy"):
                break
        import ctypes
        H.d.nv_host_session_save.argtypes = [ctypes.c_void_p]
        H.d.nv_host_session_save(H.h)
        H.d.nv_host_close(H.h)
        if not os.path.exists(os.path.join(d, "layers.json")):
            json.dump({"divisions": {}, "pipes": {}, "ranks": {}}, open(os.path.join(d, "layers.json"), "w"))
        E.render(nvx, d, {name}, mid, out)
        print("  %s" % out)
    finally:
        shutil.rmtree(d, ignore_errors=True)


if __name__ == "__main__":
    main(sys.argv)
