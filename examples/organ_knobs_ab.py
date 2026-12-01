#!/usr/bin/env python3
"""THE PIPE ORGAN'S KNOBS FOR THE EAR: through the live engine (the host
library in step, no device), each knob's own passage -- the organ as it is,
then at the knob's low end, then its high end (the VOICE card's range), a
pause between -- one file a knob:
  WIND: the Hauptwerk's principals and mixture, a held treble note while
    chords come and go under it on the same chest -- the wind giving;
  GROOVE: the whole Hauptwerk, a slow line of single keys and chords -- a
    big registration on one key starving its groove;
  VIBRATO (the Tremulant's depth) and TREMOLO (its speed): the Swell's gamba
    and oboe with the Tremulant, a slow melody over a chord.
    python3 examples/organ_knobs_ab.py EXPORT.nvx OUTDIR
OUTDIR/organ_<knob>.mp3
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

HW = ('principal 8', 'octave 4', 'super octave 2', 'quint 2-2/3', 'mixture III')
HW_ALL = HW + ('principal 16', 'quint 5-1/3', 'trumpet 8')
TREM = ('gamba 8', 'oboe 8', 'tremulant')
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
    av = [b"nvlive", nvx.encode(), b"--program=19", b"--cpu", b"--no-pipeline", b"--no-register", b"--reg-sync",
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
    draws = {"wind": pick(HW), "groove": pick(HW_ALL), "vibrato": pick(TREM), "tremolo": pick(TREM)}

    def ev(on, key, vel=96):
        d.nv_host_midi(h, bytes([0x90 if on else 0x80, key, vel if on else 0]), 3)

    def passage(knob):
        parts = []
        render(1.0)
        if knob == "wind":
            ev(1, 76)                       # (a held treble note: the chords take its wind)
            parts.append(render(1.2, True))
            for ch in CHORDS:
                for k in ch:
                    ev(1, k)
                parts.append(render(1.6, True))
                for k in ch:
                    ev(0, k)
                parts.append(render(0.6, True))
            ev(0, 76)
        elif knob == "groove":
            for k, beats in ((60, 2), (62, 1), (64, 1), (65, 2), (64, 2)):
                ev(1, k)
                parts.append(render(0.5 * beats, True))
                ev(0, k)
            for ch in CHORDS[:2]:
                for k in ch:
                    ev(1, k)
                parts.append(render(1.6, True))
                for k in ch:
                    ev(0, k)
        else:
            for k in (53, 60):
                ev(1, k, 80)
            for k, beats in ((69, 2), (72, 1), (70, 1), (69, 2), (65, 2)):
                ev(1, k)
                parts.append(render(0.7 * beats, True))
                ev(0, k)
            for k in (53, 60):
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
        p = os.path.join(out, "organ_%s.wav" % k["name"])
        wavfile.write(p, int(sr), x.astype(np.float32))
        try:
            subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-i", p, "-codec:a", "libmp3lame", "-q:a", "2",
                            p[:-4] + ".mp3"], check=True)
            os.remove(p)
        except Exception:
            pass
        print("organ %s: plain %s, then %g, %g" % (k["name"], k["text"], k["lo"], k["hi"]))
    call({"call": "voicing_forget", "row": 0, "k": -1})
    d.nv_host_close(h)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
