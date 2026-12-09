#!/usr/bin/env python3
"""SAMPLES PER GPU THREAD (gpukernel.cl's and gpukernel.metal's VSPL): does a run of
samples a thread play what one a thread plays, and is it quicker?

    python3 examples/gpu_spl_check.py LIVE.nvx [--programs=0,19,48] [--math=exact|fast]

The engine as a library (native.lib), silent, one process a setting (the kernel
is built as the GPU opens): the GPU from the first voice, no pipeline (each
block's trip waited for, so its time is the trip's), no governor. A held chord
under the pedal, two seconds; per program:

  - 2, 4 and 8 samples a thread against 1: the difference in dB under the peak
    (exact maths: the same noise draws; -60 dB or better, else WRONG. Under
    --math=fast the bound is -50 dB, as the GPU's self-test's);
  - 1 a thread a second time: a voice that differs from run to run by itself
    is said and not compared;
  - the processor's own render (--cpu) against 1, for scale;
  - each block's time: median and 99th percentile, ms.

Exit 1 if a difference is past its bound or a setting did not run.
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


def child(nvx, prog, what, math, out):
    import native as N
    d = N.lib()
    vp, cp, ci = ctypes.c_void_p, ctypes.c_char_p, ctypes.c_int
    d.nv_host_open_args.restype = vp
    d.nv_host_open_args.argtypes = [ci, ctypes.POINTER(cp), cp, ci]
    for f, a in (("nv_host_start", [vp]), ("nv_host_block", [vp]), ("nv_host_rate", [vp]), ("nv_host_midi", [vp, cp, ci]),
                 ("nv_host_render", [vp, vp, vp, ci])):
        getattr(d, f).argtypes = a
    av = [b"nvlive", nvx.encode(), b"--program=%d" % prog, b"--no-governor"]
    if not os.environ.get("GPU_SPL_PIPELINE"):          # (set: the pipeline left on, for TUNING_METAL_TRACE's own times)
        av.append(b"--no-pipeline")
    what = what.rstrip("r")                             # ("1r": 1 again)
    av += [b"--cpu"] if what == "cpu" else [b"--gpu-min=1", b"--gpu-spl=" + what.encode(), b"--gpu-math=" + math.encode()]
    h = d.nv_host_open_args(len(av), (cp * len(av))(*av), ctypes.create_string_buffer(256), 256)
    assert h, "the host refused"
    d.nv_host_start(h)
    blk, sr = d.nv_host_block(h), d.nv_host_rate(h)
    L, R = np.zeros(blk, np.float32), np.zeros(blk, np.float32)

    def run(sec, times=None):
        n = int(sec * sr) // blk
        o = np.zeros((n * blk, 2), np.float32)
        for b in range(n):
            t = time.perf_counter()
            d.nv_host_render(h, L.ctypes.data, R.ctypes.data, blk)
            if times is not None:
                times.append(time.perf_counter() - t)
            o[b * blk:(b + 1) * blk, 0] = L
            o[b * blk:(b + 1) * blk, 1] = R
        return o

    run(0.5)
    d.nv_host_midi(h, bytes([0xB0, 64, 127]), 3)
    for k in (36, 43, 48, 52, 55, 60, 64, 67, 72, 76):
        d.nv_host_midi(h, bytes([0x90, k, 100]), 3)
    ts = []
    o = run(2.0, ts)
    np.save(out, o)
    ts = np.array(ts[len(ts) // 4:]) * 1e3
    print(json.dumps({"median": float(np.median(ts)), "p99": float(np.percentile(ts, 99)), "block_ms": 1e3 * blk / sr}))


def main(argv):
    if len(argv) >= 2 and argv[1] == "--child":
        child(argv[2], int(argv[3]), argv[4], argv[5], argv[6])
        return 0
    opt = dict(a[2:].split("=", 1) for a in argv[1:] if a.startswith("--") and "=" in a)
    args = [a for a in argv[1:] if not a.startswith("--")]
    if len(args) != 1:
        print(__doc__)
        return 2
    nvx, math = args[0], opt.get("math", "exact")
    bound = -50.0 if math == "fast" else -60.0
    tmp = opt.get("out", "/tmp/gpu_spl_check")
    os.makedirs(tmp, exist_ok=True)
    bad = 0
    for prog in [int(x) for x in opt.get("programs", "0,19,48").split(",")]:
        got = {}
        for what in ("1", "1r", "2", "4", "8", "cpu"):
            out = os.path.join(tmp, "p%d_%s.npy" % (prog, what))
            log = os.path.join(tmp, "p%d_%s.log" % (prog, what))
            with open(log, "w") as lf:
                r = subprocess.run([sys.executable, os.path.abspath(__file__), "--child", nvx, str(prog), what, math, out],
                                   stdout=subprocess.PIPE, stderr=lf, text=True, timeout=600)
            api = [ln for ln in open(log, errors="replace") if "the GPU (" in ln or "no GPU" in ln]
            if r.returncode != 0 or not r.stdout.strip() or (what != "cpu" and not any("the GPU (" in a for a in api)):
                print("program %d, %s: DID NOT RUN (%s)" % (prog, what, log))
                bad += 1
                continue
            got[what] = (np.load(out), json.loads(r.stdout.strip().split("\n")[-1]))
        if "1" not in got:
            continue
        ref = got["1"][0]
        peak = float(np.max(np.abs(ref)))
        # (ONE A THREAD AGAIN: a voice that is not the same from one run to the next -- the grand's
        #  strings -- cannot be compared this way: said, not counted)
        again = float(np.max(np.abs(got["1r"][0] - ref))) if "1r" in got else 0.0
        same = 20 * np.log10(max(again, 1e-12) / max(peak, 1e-12)) < bound - 20.0
        if not same:
            print("program %3d  1 a thread twice differs by %.1f dB: not the same from run to run, not compared" % (
                prog, 20 * np.log10(max(again, 1e-12) / max(peak, 1e-12))))
        for what in ("1", "2", "4", "8", "cpu"):
            if what not in got:
                continue
            o, t = got[what]
            e = float(np.max(np.abs(o - ref))) if what != "1" else 0.0
            dbv = 20 * np.log10(max(e, 1e-12) / max(peak, 1e-12))
            wrong = what not in ("1", "cpu") and ((same and dbv > bound) or not np.isfinite(o).all())
            bad += wrong
            print("program %3d  %-3s  %6.3f ms median, %6.3f p99 (a block %.2f ms)   %s" % (
                prog, what, t["median"], t["p99"], t["block_ms"],
                "the reference, peak %.3f" % peak if what == "1" else "%7.1f dB from 1 a thread%s" % (dbv, "  WRONG" if wrong else "")))
    print("gpu samples per thread check: %d wrong" % bad)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
