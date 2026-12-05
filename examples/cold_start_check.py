#!/usr/bin/env python3
"""COLD START CHECK (the Apple apps' --cold-start=1, 2026-12-05): keys played live -- unstamped,
as a device's MIDI and the Keys card reach the host (nv_host_midi) -- with a cold start on are
heard exactly one block later than with it off: the phrase's first note and every note after it
alike (their intervals as played), and a phrase after a second's rest shifted again. Both ways
the app makes blocks: a block at a time (nv_host_render: the same to the sample as the keys sent
a block later by hand) and rubato's pull (nv_host_pull, the render thread: each note a block
later -- a key sent by hand there lands on a pull of 256, so no take matches to the sample).

    python3 examples/cold_start_check.py EXPORT.nvx
"""
import ctypes
import os
import sys
import time

import numpy as np

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "examples"))
from console_parts_check import Host  # noqa: E402

# (seconds into the take, note): a phrase of three, a rest of 2 s, a phrase of one
NOTES = [(1.0, 60), (1.25, 64), (1.5, 67), (4.0, 72)]
LEN = 5.0


def take(nvx, cold, rubato, late=0):
    H = Host(nvx, ["--no-drums"])
    d, h = H.d, H.h
    d.nv_host_set_cold_start.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_double, ctypes.c_double]
    if cold:
        d.nv_host_set_cold_start(h, 1, 1.0, 0.6)
    P = 256
    L = np.zeros(P, np.float32)
    R = np.zeros(P, np.float32)
    if rubato:
        d.nv_host_set_rubato.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_double]
        d.nv_host_pull.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_int]
        d.nv_host_set_rubato(h, 1, 0.75)
    step = P if rubato else H.blk
    out, sent = [], []
    pending = [(t + late / 48000.0, k) for t, k in NOTES]
    n = 0
    while n < LEN * H.sr:
        while pending and n >= pending[0][0] * H.sr:
            _, k = pending.pop(0)
            d.nv_host_midi(h, bytes([0x90, k, 100]), 3)
            sent.append(n)
        if rubato:
            d.nv_host_pull(h, L.ctypes.data, R.ctypes.data, P)
            out.append(L + R)
        else:
            d.nv_host_render(h, H.L.ctypes.data, H.R.ctypes.data, H.blk)
            out.append(H.L + H.R)
        n += step
        if rubato:
            time.sleep(P / H.sr * 0.5)          # (the device's pace, roughly: the render thread runs between)
    if rubato:
        d.nv_host_set_rubato(h, 0, 0.75)
    d.nv_host_close(h)
    return np.concatenate(out).astype(np.float64), sent, H.blk


def lag(off, on, f, w=6000, most=400):
    """the frames ON runs behind OFF over the window from f: the lag that makes them equal"""
    ref = off[f:f + w]
    errs = [(np.abs(on[f + k:f + k + w] - ref).max(), k) for k in range(-most, most + 1)]
    e, k = min(errs)
    return k, e / max(1e-12, np.abs(ref).max())


def main(argv):
    nvx = argv[1]
    wrong = 0
    for rub in (False, True):
        what = "rubato's pull" if rub else "a block at a time"
        plain, sent, blk = take(nvx, False, rub)
        cold, _, _ = take(nvx, True, rub)
        if not rub:
            # (EXACT: the same keys sent a block later by hand -- the sound of a note depends on its
            #  time, a piano's unison drifting, so only that take is the same to the sample)
            late, _, _ = take(nvx, False, rub, late=blk)
            for i, f in enumerate(sent):
                k, e = lag(late, cold, f)
                ok = k == 0 and e < 1e-6
                wrong += not ok
                print("%s: note %d as the key sent a block later by hand: %d frames apart, %.1e from the same%s"
                      % (what, i, k, e, "" if ok else "  WRONG"))
        else:
            # (rubato's pull: a key sent by hand lands on a pull of 256 -- no take to match; the
            #  notes found a block later than without, each by its best alignment)
            for i, f in enumerate(sent):
                k, e = lag(plain, cold, f)
                ok = k == blk
                wrong += not ok
                print("%s: note %d heard %d frames later (a block %d)%s" % (what, i, k, blk, "" if ok else "  WRONG"))
    print("%d wrong" % wrong)
    return 1 if wrong else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
