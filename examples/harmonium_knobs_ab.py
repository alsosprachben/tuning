#!/usr/bin/env python3
"""THE HARMONIUM'S KNOBS FOR THE EAR: through the live engine (the host
library in step, no device), each knob's own passage -- the instrument as it
is, then at the knob's low end, then its high end (the VOICE card's range), a
pause between -- one file a knob:
  RESERVOIR: the speaking stops drawn, the wind high, a slow chord
    progression held -- the wind sagging as the chords draw on it;
  TREMOLO: two front stops and the Tremolo, a slow melody over a chord;
  METAPHONE: the back stops and both Metaphones, chords.
    python3 examples/harmonium_knobs_ab.py EXPORT.nvx OUTDIR
OUTDIR/harmonium_<knob>.mp3
"""
import ctypes
import json
import os
import subprocess
import sys
import time

import numpy as np

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)

OFF = ('tremolo', 'percussion', 'prolong', 'grand', 'expression', 'sourdine', 'metaphone', 'forte')
CHORDS = [(48, 55, 60, 64, 67), (45, 52, 57, 60, 64), (41, 53, 57, 60, 65), (43, 55, 59, 62, 67)]


def main(argv):
    nvx, out = argv[1], argv[2]
    os.makedirs(out, exist_ok=True)
    import native as N
    import tonelib as T
    from scipy.io import wavfile
    d = N.lib()
    vp, cp, ci = ctypes.c_void_p, ctypes.c_char_p, ctypes.c_int
    d.nv_host_open_args.restype = vp
    d.nv_host_open_args.argtypes = [ci, ctypes.POINTER(cp), cp, ci]
    for f, a in (("nv_host_start", [vp]), ("nv_host_block", [vp]), ("nv_host_rate", [vp]),
                 ("nv_host_render", [vp, vp, vp, ci]), ("nv_host_midi", [vp, ctypes.c_char_p, ci]),
                 ("nv_host_close", [vp])):
        getattr(d, f).argtypes = a
    d.nv_ui_watch_new.restype = vp
    d.nv_ui_call.restype = vp
    d.nv_ui_call.argtypes = [vp, vp, cp]
    d.nv_ui_free.argtypes = [vp]
    av = [b"nvlive", nvx.encode(), b"--program=20", b"--cpu", b"--no-pipeline", b"--no-register", b"--reg-sync",
          b"--no-governor", b"--no-drums"]
    h = d.nv_host_open_args(len(av), (cp * len(av))(*av), ctypes.create_string_buffer(256), 256)
    assert h, "the host refused"
    d.nv_host_start(h)
    w = d.nv_ui_watch_new()
    blk, sr = d.nv_host_block(h), d.nv_host_rate(h)
    L = np.zeros(blk, np.float32)
    R = np.zeros(blk, np.float32)

    def call(o):
        p = d.nv_ui_call(h, w, json.dumps(o).encode())
        r = json.loads(ctypes.string_at(p).decode())
        d.nv_ui_free(p)
        return r

    def render(sec, keep=False):
        got = []
        for _ in range(max(1, int(sec * sr) // blk)):
            d.nv_host_render(h, L.ctypes.data, R.ctypes.data, blk)
            if keep:
                got.append(np.stack([L.copy(), R.copy()], 1))
        return np.concatenate(got) if keep else None

    def settle():
        t0 = time.time()
        while time.time() - t0 < 120:
            render(0.02)
            if not call({"call": "voicing", "row": 0})["voicing"]["building"]:
                break
        render(0.3)

    render(1.0)
    names = call({"call": "stops", "row": 0})["stops"]["names"]
    host = T.ReedOrganFreeProperties
    back = {r[0] for r in host.stop_ranks if getattr(T.harmonium_stop_class(host, r), 'box_back', False)}
    draws = {"reservoir": [0 if n.startswith(OFF) else 1 for n in names],
             "tremolo": [1 if n in ('cor anglais 1', 'flute 1', 'tremolo') else 0 for n in names],
             "metaphone": [1 if (n in back or n.startswith('metaphone')) else 0 for n in names]}

    def ev(on, key, vel=96):
        d.nv_host_midi(h, bytes([0x90 if on else 0x80, key, vel if on else 0]), 3)

    def passage(knob):
        parts = []
        if knob == "reservoir":
            d.nv_host_midi(h, bytes([0xB0, 11, 115]), 3)
            render(6.0)
            for ch in CHORDS:
                for k in ch:
                    ev(1, k)
                parts.append(render(2.2, True))
                for k in ch:
                    ev(0, k)
                parts.append(render(0.15, True))
        elif knob == "tremolo":
            d.nv_host_midi(h, bytes([0xB0, 11, 72]), 3)
            render(2.0)
            for k in (48, 55):
                ev(1, k, 80)
            for k, beats in ((67, 2), (69, 1), (67, 1), (64, 2), (60, 2)):
                ev(1, k)
                parts.append(render(0.55 * beats, True))
                ev(0, k)
            for k in (48, 55):
                ev(0, k)
        else:
            d.nv_host_midi(h, bytes([0xB0, 11, 85]), 3)
            render(2.0)
            for ch in CHORDS:
                for k in ch:
                    ev(1, k)
                parts.append(render(1.6, True))
                for k in ch:
                    ev(0, k)
                parts.append(render(0.1, True))
        parts.append(render(1.5, True))
        return np.concatenate(parts)

    knobs = call({"call": "voicing", "row": 0})["voicing"]["knobs"]
    gap = np.zeros((int(0.8 * sr), 2), np.float32)
    for k in knobs:
        call({"call": "stops_set", "row": 0, "drawn": draws[k["name"]]})
        render(0.5)
        parts = []
        call({"call": "voicing_forget", "row": 0, "k": -1})
        settle()
        parts += [passage(k["name"]), gap]
        for v in (k["lo"], k["hi"]):
            call({"call": "voicing_set", "row": 0, "k": k["k"], "v": v})
            settle()
            parts += [passage(k["name"]), gap]
        x = np.concatenate(parts)
        x *= 0.5 / max(1e-9, float(np.abs(x).max()))
        p = os.path.join(out, "harmonium_%s.wav" % k["name"])
        wavfile.write(p, int(sr), x.astype(np.float32))
        try:
            subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-i", p, "-codec:a", "libmp3lame", "-q:a", "2",
                            p[:-4] + ".mp3"], check=True)
            os.remove(p)
        except Exception:
            pass
        print("harmonium %s: plain %s, then %g, %g" % (k["name"], k["text"], k["lo"], k["hi"]))
    call({"call": "voicing_forget", "row": 0, "k": -1})
    d.nv_host_close(h)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
