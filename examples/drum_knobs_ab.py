#!/usr/bin/env python3
"""A KIT's KNOBS FOR THE EAR: a two-bar groove on a drum set (Standard by
default) through the live engine (the host library in step, no device) --
for each knob, the kit as it is, then at the knob's low end, then its high
end, a pause between -- one file a knob.

    python3 examples/drum_knobs_ab.py EXPORT.nvx OUTDIR [SET]

The groove at 100 bpm: kick on 1 and 3 (and the "and" of 3), snare on 2 and
4, closed hi-hat eighths (an open one on the last "and", closed by the next
bar's), a crash on the first beat, a tom fill (high, mid, low, floor) on bar
two's last beat. OUTDIR/drum_<knob>.wav (and .mp3 where ffmpeg is).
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

KNOBS = (("tune", 0.8409, 1.1892), ("muffle", 0.5, 4.0), ("stick", -12.0, 12.0), ("wires", -30.0, 6.0),
         ("tip", -4.0, 4.0), ("ring", 0.5, 2.0), ("closed", 0.5, 3.0))


def groove():
    """[(beat, key, velocity)] over two bars of 4/4"""
    ev = []
    for bar in (0, 1):
        b = 4 * bar
        ev += [(b + 0, 36, 110), (b + 2, 36, 105), (b + 2.5, 36, 90), (b + 1, 38, 110), (b + 3, 38, 112)]
        for e in range(8):
            if bar == 1 and e == 7:
                continue
            ev.append((b + 0.5 * e, 46 if (bar == 0 and e == 7) else 42, 85 if e % 2 else 100))
    ev.append((0, 49, 115))
    ev += [(7.0, 50, 100), (7.25, 48, 100), (7.5, 45, 105), (7.75, 41, 110)]
    ev.append((8.0, 36, 110))
    ev.append((8.0, 49, 110))
    return sorted(ev)


def main(argv):
    nvx, out = argv[1], argv[2]
    kit = int(argv[3]) if len(argv) > 3 else 0
    os.makedirs(out, exist_ok=True)
    import native as N
    d = N.lib()
    vp, cp, ci = ctypes.c_void_p, ctypes.c_char_p, ctypes.c_int
    d.nv_host_open_args.restype = vp
    d.nv_host_open_args.argtypes = [ci, ctypes.POINTER(cp), cp, ci]
    for f, a in (("nv_host_start", [vp]), ("nv_host_block", [vp]), ("nv_host_rate", [vp]),
                 ("nv_host_render", [vp, vp, vp, ci]), ("nv_host_midi", [vp, ctypes.c_char_p, ci])):
        getattr(d, f).argtypes = a
    d.nv_ui_watch_new.restype = vp
    d.nv_ui_call.restype = ctypes.c_void_p
    d.nv_ui_call.argtypes = [vp, vp, cp]
    d.nv_ui_free.argtypes = [vp]
    av = [b"nvlive", nvx.encode(), ("--program=%d" % kit).encode(), b"--drums", b"--cpu", b"--no-pipeline",
          b"--no-register", b"--reg-sync", b"--no-governor"]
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
        out_ = []
        for _ in range(max(1, int(sec * sr) // blk)):
            d.nv_host_render(h, L.ctypes.data, R.ctypes.data, blk)
            out_.append(np.stack([L.copy(), R.copy()], 1))
        return np.concatenate(out_)

    def settle():
        t0 = time.time()
        while time.time() - t0 < 120:
            render(0.02)
            if not call({"call": "voicing", "row": 0})["voicing"]["building"]:
                break
        render(0.3)

    def play():
        """the groove, each hit at the block its time falls in, and its ring after"""
        spb = 60.0 / 100.0
        evs = [(int(round(b * spb * sr / blk)), k, v) for b, k, v in groove()]
        last = evs[-1][0] + int(3.0 * sr / blk)
        blocks, j = [], 0
        for n in range(last):
            while j < len(evs) and evs[j][0] == n:
                d.nv_host_midi(h, bytes([0x99, evs[j][1], evs[j][2]]), 3)
                d.nv_host_midi(h, bytes([0x89, evs[j][1], 0]), 3)
                j += 1
            d.nv_host_render(h, L.ctypes.data, R.ctypes.data, blk)
            blocks.append(np.stack([L.copy(), R.copy()], 1))
        return np.concatenate(blocks)

    render(1.0)
    kn = {k["name"]: k["k"] for k in call({"call": "voicing", "row": 0})["voicing"]["knobs"]}
    gap = np.zeros((int(0.8 * sr), 2), np.float32)
    from scipy.io import wavfile
    for name, lo, hi in KNOBS:
        if name not in kn:
            print("%s: not this kit's" % name)
            continue
        parts = []
        call({"call": "voicing_forget", "row": 0, "k": -1})
        settle()
        parts += [play(), gap]
        for v in (lo, hi):
            call({"call": "voicing_set", "row": 0, "k": kn[name], "v": v})
            settle()
            parts += [play(), gap]
        call({"call": "voicing_forget", "row": 0, "k": -1})
        settle()
        x = np.concatenate(parts)
        x *= 0.5 / max(1e-9, float(np.abs(x).max()))
        p = os.path.join(out, "drum_%s.wav" % name)
        wavfile.write(p, int(sr), x.astype(np.float32))
        try:
            subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-i", p, "-codec:a", "libmp3lame", "-q:a", "2",
                            p[:-4] + ".mp3"], check=True)
            os.remove(p)
        except Exception:
            pass
        print("%s: plain, %g, %g -> %s" % (name, lo, hi, p[:-4] + ".mp3"))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
