#!/usr/bin/env python3
"""A SYNTH PART's OWN KNOBS THROUGH A SESSION, EVERY ONE OF THE 51 (the host's
synth cache and its session save once held only the first 42: a_vel, the
LFO 2's, the loops, f_vel and multitrig were read back as garbage and never
saved): through the host library in step (ctypes, no device, --dry) --
- program 81: a knob from the first 42 and four past them turned (synth_set);
  each read back (the "synth" call) as set and its own;
- the session saved: the part's "synth" holds each by name;
- a new host, the session loaded: each read back as set and its own.
    python3 examples/synth_session_check.py EXPORT.nvx
"""
import ctypes
import json
import os
import sys
import tempfile
import threading
import time

import numpy as np

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
# (name, its index in moog.PANEL's order, the value set)
SET = (("cutoff", 11, 0.31), ("a_vel", 42, 0.77), ("lfo2_rate", 43, 0.23), ("f_vel", 49, 1.0), ("a_loop", 48, 1.0), ("multitrig", 50, 1.0))


def main(argv):
    nvx = argv[1]
    import native as N
    d = N.lib()
    vp, cp, ci = ctypes.c_void_p, ctypes.c_char_p, ctypes.c_int
    d.nv_host_open_args.restype = vp
    d.nv_host_open_args.argtypes = [ci, ctypes.POINTER(cp), cp, ci]
    for f, a in (("nv_host_start", [vp]), ("nv_host_block", [vp]), ("nv_host_rate", [vp]),
                 ("nv_host_render", [vp, vp, vp, ci]), ("nv_host_close", [vp]),
                 ("nv_host_session_save", [vp]), ("nv_host_session_load", [vp])):
        getattr(d, f).argtypes = a
    d.nv_ui_watch_new.restype = vp
    d.nv_ui_call.restype = vp
    d.nv_ui_call.argtypes = [vp, vp, cp]
    d.nv_ui_free.argtypes = [vp]
    d.nv_host_set_session_path.argtypes = [vp, cp]
    sess = os.path.join(tempfile.mkdtemp(prefix="synthsess_"), "session.json")
    with open(sess, "w") as fh:
        fh.write("{}\n")

    def opened():
        av = [b"nvlive", nvx.encode(), b"--program=81", b"--cpu", b"--no-pipeline", b"--no-register", b"--reg-sync",
              b"--no-governor", b"--no-drums", b"--dry"]
        h = d.nv_host_open_args(len(av), (cp * len(av))(*av), ctypes.create_string_buffer(256), 256)
        assert h, "the host refused"
        d.nv_host_set_session_path(h, sess.encode())
        d.nv_host_start(h)
        w = d.nv_ui_watch_new()
        blk = d.nv_host_block(h)
        L = np.zeros(blk, np.float32)
        R = np.zeros(blk, np.float32)

        def call(o):
            p = d.nv_ui_call(h, w, json.dumps(o).encode())
            r = json.loads(ctypes.string_at(p).decode())
            d.nv_ui_free(p)
            return r

        # (the audio thread: a read is posted to it and answered between two
        # blocks, so blocks run beside the calls, as an app's audio does)
        run = [True]

        def audio():
            while run[0]:
                d.nv_host_render(h, L.ctypes.data, R.ctypes.data, blk)
                time.sleep(0.002)
        t = threading.Thread(target=audio, daemon=True)
        t.start()

        def render(n):
            time.sleep(n * blk / 48000.0 + 0.01)

        def close():
            run[0] = False
            t.join()
            d.nv_host_close(h)
        render(100)
        return h, call, render, close

    bad = 0

    def read(call, what):
        nonlocal bad
        s = call({"call": "synth", "row": 0, "layer": 0})["synth"]
        if "pn" not in s:
            print("  no panel read:", s, call({"call": "parts"})["parts"][0].get("name"))
            bad += 1
            return
        for name, k, v in SET:
            ok = abs(s["pn"][k] - v) < 1e-9 and s["own"][k]
            print("  %-10s %-10s %.4g (own %s)  %s" % (what, name, s["pn"][k], s["own"][k], "ok" if ok else "WRONG"))
            bad += not ok

    h, call, render, close = opened()
    for name, k, v in SET:
        call({"call": "synth_set", "row": 0, "layer": 0, "knob": k, "v": v})
        render(20)
    render(40)
    read(call, "set")
    d.nv_host_session_save(h)
    close()
    with open(sess) as fh:
        saved = json.load(fh)
    sy = (saved.get("parts") or [{}])[0].get("synth", {})
    for name, k, v in SET:
        ok = name in sy and abs(float(sy[name]) - v) < 1e-9
        print("  %-10s %-10s %s  %s" % ("saved", name, sy.get(name), "ok" if ok else "WRONG"))
        bad += not ok
    h, call, render, close = opened()
    d.nv_host_session_load(h)
    render(200)
    read(call, "loaded")
    close()
    print("%d wrong" % bad)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
