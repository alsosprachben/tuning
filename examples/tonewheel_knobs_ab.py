#!/usr/bin/env python3
"""THE TONEWHEEL ORGAN'S KNOBS FOR THE EAR: through the live engine (the host
library in step, no device), the Drawbar Organ (16) through its own speaker,
each knob's own passage -- as it is, then at the knob's low end, then its
high end (the VOICE card's range), a pause between -- one file a knob:
  KEY CLICK (action): 888, short chords and a quick line -- the contacts;
  LEAKAGE (sympathetic): the 8' alone, a slow line over a held chord;
  FILTERS (cane): the 8' and 4', a slow line;
  PERC DECAY (ring): 888 and the B3's third-harmonic tap, detached chords.
    python3 examples/tonewheel_knobs_ab.py EXPORT.nvx OUTDIR
OUTDIR/tonewheel_<knob>.mp3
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

B888 = ('16', '5-1/3', '8')
CHORDS = [(48, 55, 60, 64), (45, 52, 57, 60), (41, 48, 53, 57), (43, 50, 55, 59)]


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
    av = [b"nvlive", nvx.encode(), b"--program=16", b"--cpu", b"--no-pipeline", b"--no-register", b"--reg-sync",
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
    pick = lambda which: [1 if n in which else 0 for n in names]
    draws = {"action": pick(B888), "sympathetic": pick(('8',)), "cane": pick(('8', '4')),
             "ring": pick(B888 + ('perc 3rd B3',))}

    def ev(on, key, vel=96):
        d.nv_host_midi(h, bytes([0x90 if on else 0x80, key, vel if on else 0]), 3)

    def passage(knob):
        parts = []
        render(1.0)
        if knob == "action":
            for ch in CHORDS:
                for _ in range(2):
                    for k in ch:
                        ev(1, k)
                    parts.append(render(0.25, True))
                    for k in ch:
                        ev(0, k)
                    parts.append(render(0.25, True))
            for k in (60, 62, 64, 65, 67, 69, 71, 72):
                ev(1, k)
                parts.append(render(0.14, True))
                ev(0, k)
        elif knob == "ring":
            for ch in CHORDS:
                for k in ch:
                    ev(1, k)
                parts.append(render(0.9, True))
                for k in ch:
                    ev(0, k)
                parts.append(render(0.5, True))
        else:
            if knob == "sympathetic":
                for k in (48, 55):
                    ev(1, k, 80)
            for k, beats in ((67, 2), (69, 1), (67, 1), (64, 2), (60, 2)):
                ev(1, k)
                parts.append(render(0.6 * beats, True))
                ev(0, k)
            if knob == "sympathetic":
                for k in (48, 55):
                    ev(0, k)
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
        p = os.path.join(out, "tonewheel_%s.wav" % k["name"])
        wavfile.write(p, int(sr), x.astype(np.float32))
        try:
            subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-i", p, "-codec:a", "libmp3lame", "-q:a", "2",
                            p[:-4] + ".mp3"], check=True)
            os.remove(p)
        except Exception:
            pass
        print("tonewheel %s: plain %s, then %g, %g" % (k["name"], k["text"], k["lo"], k["hi"]))
    call({"call": "voicing_forget", "row": 0, "k": -1})
    d.nv_host_close(h)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
