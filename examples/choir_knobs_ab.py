#!/usr/bin/env python3
"""THE CHOIR's KNOBS FOR THE EAR: a short phrase on Choir Aahs and Voice
Oohs through the live engine (the host library in
step, no device) -- for each of its knobs, the instrument as it is, then at
the knob's low end, then its high end (the VOICE card's range), a pause
between -- one file a knob; the VOWEL every one of its five, ee to oo.

    python3 examples/choir_knobs_ab.py EXPORT.nvx OUTDIR [PROGRAM ...]

Programs by default: Choir Aahs 52, Voice Oohs 53. The phrase: a slow
legato line, then a chord held, in the choir's middle. OUTDIR/<name>_<knob>.mp3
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

# (program: its name, the phrase's lowest key)
WHO = {52: ("choir_aahs", 55), 53: ("voice_oohs", 55)}


def phrase(lo, chord=True):
    """[(beat, key, beats held, velocity)]: a legato line, then a chord held"""
    line = [7, 5, 4, 2, 4, 7, 12, 11]
    ev = [(1.0 * i, lo + 12 + s if lo < 54 else lo + s, 1.0, 100) for i, s in enumerate(line)]
    ev += [(8.0, lo + 12 if not chord else lo, 4.0, 100)]
    if chord:
        ev += [(8.0, lo + 7, 4.0, 100), (8.0, lo + 16, 4.0, 100)]
    return ev


def main(argv):
    nvx, out = argv[1], argv[2]
    progs = [int(p) for p in argv[3:]] or [52, 53]
    os.makedirs(out, exist_ok=True)
    import native as N
    d = N.lib()
    vp, cp, ci = ctypes.c_void_p, ctypes.c_char_p, ctypes.c_int
    d.nv_host_open_args.restype = vp
    d.nv_host_open_args.argtypes = [ci, ctypes.POINTER(cp), cp, ci]
    for f, a in (("nv_host_start", [vp]), ("nv_host_block", [vp]), ("nv_host_rate", [vp]),
                 ("nv_host_render", [vp, vp, vp, ci]), ("nv_host_midi", [vp, ctypes.c_char_p, ci]),
                 ("nv_host_close", [vp])):
        getattr(d, f).argtypes = a
    d.nv_ui_watch_new.restype = vp
    d.nv_ui_call.restype = ctypes.c_void_p
    d.nv_ui_call.argtypes = [vp, vp, cp]
    d.nv_ui_free.argtypes = [vp]
    from scipy.io import wavfile
    for prog in progs:
        name, lo = WHO.get(prog, ("program%d" % prog, 60))
        av = [b"nvlive", nvx.encode(), ("--program=%d" % prog).encode(), b"--cpu", b"--no-pipeline",
              b"--no-register", b"--reg-sync", b"--no-governor", b"--no-drums"]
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

        def render(sec):
            for _ in range(max(1, int(sec * sr) // blk)):
                d.nv_host_render(h, L.ctypes.data, R.ctypes.data, blk)

        def settle():
            t0 = time.time()
            while time.time() - t0 < 120:
                render(0.02)
                if not call({"call": "voicing", "row": 0})["voicing"]["building"]:
                    break
            render(0.3)

        def play(wheel):
            spb = 60.0 / 80.0
            ev = []
            for b, k, held, vel in phrase(lo, True):
                ev.append((int(round(b * spb * sr / blk)), 0, bytes([0x90, k, vel])))
                ev.append((int(round((b + held) * spb * sr / blk)) - (1 if held <= 1.0 else 0), -1, bytes([0x80, k, 0])))
            ev.sort()
            d.nv_host_midi(h, bytes([0xB0, 1, wheel]), 3)
            last = ev[-1][0] + int(3.0 * sr / blk)
            blocks, j = [], 0
            for n in range(last):
                while j < len(ev) and ev[j][0] == n:
                    d.nv_host_midi(h, ev[j][2], 3)
                    j += 1
                d.nv_host_render(h, L.ctypes.data, R.ctypes.data, blk)
                blocks.append(np.stack([L.copy(), R.copy()], 1))
            d.nv_host_midi(h, bytes([0xB0, 1, 0]), 3)
            return np.concatenate(blocks)

        render(1.0)
        knobs = call({"call": "voicing", "row": 0})["voicing"]["knobs"]
        gap = np.zeros((int(0.8 * sr), 2), np.float32)
        wheel = 0
        for k in knobs:
            parts = []
            call({"call": "voicing_forget", "row": 0, "k": -1})
            settle()
            parts += [play(wheel), gap]
            # (the VOWEL: every one of the five in turn, ee to oo, after the plain)
            for v in ((0.0, 1.0, 2.0, 3.0, 4.0) if k["name"] == "vowel" else (k["lo"], k["hi"])):
                call({"call": "voicing_set", "row": 0, "k": k["k"], "v": v})
                settle()
                parts += [play(wheel), gap]
            x = np.concatenate(parts)
            x *= 0.5 / max(1e-9, float(np.abs(x).max()))
            p = os.path.join(out, "%s_%s.wav" % (name, k["name"]))
            wavfile.write(p, int(sr), x.astype(np.float32))
            try:
                subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-i", p, "-codec:a", "libmp3lame", "-q:a", "2",
                                p[:-4] + ".mp3"], check=True)
                os.remove(p)
            except Exception:
                pass
            print("%s %s: plain %s, then %g, %g" % (name, k["name"], k["text"], k["lo"], k["hi"]))
        call({"call": "voicing_forget", "row": 0, "k": -1})
        d.nv_host_close(h)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
