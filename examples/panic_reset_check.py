"""PANIC IS A RESET OF THE RENDERING (nv_host_reset: the panel's key; hostlive.h), through ctypes.

A host on the grand piano, the damper down, a chord held and the wheel bent; then

- reset:   nv_host_reset. 60 ms later the output is silent (the room's tail with it) and stays
           so; a stamped note that was still waiting (nv_host_midi_at, half a second ahead) is
           never heard; the program is the one it was; a note played after it sounds, and --
           struck and let go -- has ended a second and a half later (the damper is up: it was
           down, and no pedal message came);
- panic:   nv_host_panic, the control: the keys let go over their own release under the damper
           still down, so the same window is NOT silent (the two calls differ as they say);
- rubato:  borrowed time on, pulled faster than the blocks can be made with nothing returned --
           time owed, and still owed with the holds stopped; nv_host_reset, one pull: nothing
           owed, nothing made ahead; the log says what it found.

    python3 examples/panic_reset_check.py [LIVE.nvx]

(LIVE.nvx: a live export; made, or NV_EXPORT_CACHE's, where none is given. Silent: nothing is
opened to play it. Each host in a process of its own.)
"""
import ctypes
import os
import shutil
import subprocess
import sys
import tempfile

import numpy as np

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "examples"))


def db(x):
    return 20.0 * np.log10(max(float(np.max(np.abs(x))) if len(x) else 0.0, 1e-12))


def child(nvx, case):
    import native as N
    d = N.lib()
    vp, cp, ci, ll = ctypes.c_void_p, ctypes.c_char_p, ctypes.c_int, ctypes.c_longlong
    d.nv_host_open_args.restype = vp
    d.nv_host_open_args.argtypes = [ci, ctypes.POINTER(cp), cp, ci]
    for f, a in (("nv_host_start", [vp]), ("nv_host_block", [vp]), ("nv_host_rate", [vp]), ("nv_host_panic", [vp]),
                 ("nv_host_reset", [vp]), ("nv_host_midi", [vp, cp, ci]), ("nv_host_midi_at", [vp, cp, ci, ll]),
                 ("nv_host_render", [vp, vp, vp, ci]), ("nv_host_pull", [vp, vp, vp, ci]),
                 ("nv_host_patch_now", [vp, vp, vp, vp]), ("nv_host_set_rubato", [vp, ci, ctypes.c_double]),
                 ("nv_host_set_rubato_return", [vp, ci]), ("nv_host_rubato_stats", [vp, vp])):
        getattr(d, f).argtypes = a
    av = [b"nvlive", nvx.encode(), b"--program=0", b"--cpu", b"--no-pipeline", b"--no-governor"]
    av += [x.encode() for x in os.environ.get("PANIC_CHECK_ARGS", "").split()]      # (to find which memory rings on)
    h = d.nv_host_open_args(len(av), (cp * len(av))(*av), ctypes.create_string_buffer(256), 256)
    assert h, "the host refused"
    d.nv_host_start(h)
    blk, sr = d.nv_host_block(h), d.nv_host_rate(h)
    L, R = np.zeros(blk, np.float32), np.zeros(blk, np.float32)
    bad = 0

    def midi(*by):
        d.nv_host_midi(h, bytes(by), len(by))

    def run(sec):
        n = int(sec * sr) // blk
        o = np.zeros((n * blk, 2), np.float32)
        for b in range(n):
            d.nv_host_render(h, L.ctypes.data, R.ctypes.data, blk)
            o[b * blk:(b + 1) * blk, 0] = L
            o[b * blk:(b + 1) * blk, 1] = R
        return o

    if case in ("reset", "panic"):
        run(0.5)
        midi(0xB0, 64, 127)
        midi(0xE0, 0, 0x60)
        for k in (36, 48, 55, 60, 64, 67):
            midi(0x90, k, 110)
        before = run(1.0)
        n_now = int(1.5 * sr) // blk * blk
        late = bytes([0x90, 72, 120])
        d.nv_host_midi_at(h, late, 3, n_now + int(0.5 * sr))     # (a stamped note, waiting half a second ahead)
        if case == "reset":
            d.nv_host_reset(h)
        else:
            d.nv_host_panic(h)
        after = run(1.5)
        w = after[int(0.06 * sr):int(0.45 * sr)]
        w2 = after[int(0.5 * sr):]
        print("%s: %.1f dB before; %.1f dB from 60 ms after it; %.1f dB where the stamped note was due" % (
            case, db(before[-int(0.1 * sr):]), db(w), db(w2)))
        if case == "panic":
            if db(w) < -70.0:
                print("   the control is silent too: the two calls do not differ")
                bad += 1
        else:
            if db(w) > -90.0:
                print("   NOT SILENT 60 ms after the reset")
                bad += 1
            if db(w2) > -90.0:
                print("   THE STAMPED NOTE WAS HEARD (or something rang on)")
                bad += 1
            pn, pv, pd = ci(), ci(), ci()
            d.nv_host_patch_now(h, ctypes.byref(pn), ctypes.byref(pv), ctypes.byref(pd))
            if (pn.value, pv.value, pd.value) != (0, 0, 0):
                print("   THE PROGRAM CHANGED: %d.%d" % (pn.value, pv.value))
                bad += 1
            midi(0x90, 60, 100)
            a = run(0.25)
            midi(0x80, 60, 0)
            b = run(1.75)
            print("   a note after it: %.1f dB; a second and a half after its key-up %.1f dB" % (db(a), db(b[-int(0.25 * sr):])))
            if db(a) < -40.0:
                print("   NO SOUND AFTER THE RESET")
                bad += 1
            if db(b[-int(0.25 * sr):]) > -70.0:
                print("   THE DAMPER IS STILL DOWN (the note rang on)")
                bad += 1
    else:
        P = 256
        l, r = np.zeros(P, np.float32), np.zeros(P, np.float32)
        st = (ll * 8)()

        def owed():
            d.nv_host_rubato_stats(h, st)
            return st[2], st[3] - st[4]
        d.nv_host_set_rubato_return(h, 0)
        d.nv_host_set_rubato(h, 1, 0.05)           # (a wait of a twentieth of a callback: every block is late)
        for k in (36, 48, 55, 60, 64, 67):
            midi(0x90, k, 110)
        for _ in range(400):
            d.nv_host_pull(h, l.ctypes.data, r.ctypes.data, P)
        d.nv_host_set_rubato(h, 1, 1000.0)         # (the holds stopped: what is owed stays owed)
        for _ in range(40):
            d.nv_host_pull(h, l.ctypes.data, r.ctypes.data, P)
        o0, _ = owed()
        d.nv_host_reset(h)
        d.nv_host_pull(h, l.ctypes.data, r.ctypes.data, P)
        o1, ahead = owed()
        print("rubato: %.1f ms owed before the reset, %.1f ms after its first pull (%.1f ms made ahead)" % (
            1000.0 * o0 / sr, 1000.0 * o1 / sr, 1000.0 * ahead / sr))
        if o0 <= 0:
            print("   nothing was owed: the case tested nothing")
            bad += 1
        if o1 != 0:
            print("   TIME STILL OWED AFTER THE RESET")
            bad += 1
        pk = 0.0
        for _ in range(200):                        # (and it plays on)
            d.nv_host_pull(h, l.ctypes.data, r.ctypes.data, P)
        midi(0x90, 60, 100)
        for _ in range(40):
            d.nv_host_pull(h, l.ctypes.data, r.ctypes.data, P)
            pk = max(pk, float(np.max(np.abs(l))))
        print("   a note after it: %.1f dB" % (20 * np.log10(max(pk, 1e-12))))
        bad += pk < 0.01
        d.nv_host_set_rubato(h, 0, 0.75)
    print("BAD %d" % bad)
    sys.stdout.flush()
    sys.stderr.flush()
    os._exit(0)


def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    opt = dict((a[2:].split("=") + [""])[:2] for a in sys.argv[1:] if a.startswith("--"))
    if "child" in opt:
        child(args[0], opt["child"])
    import native as N
    tmp = tempfile.mkdtemp(prefix="panicreset")
    bad = 0
    try:
        if args:
            nvx = args[0]
        else:
            from nvlive_check import live_export
            nvx = live_export(tmp, "hall")
        N.lib()
        for case in ("reset", "panic", "rubato"):
            r = subprocess.run([sys.executable, os.path.abspath(__file__), nvx, "--child=" + case], capture_output=True, text=True)
            lines = r.stdout.splitlines()
            for ln in lines:
                if not ln.startswith("BAD"):
                    print(ln)
            got = [ln for ln in lines if ln.startswith("BAD")]
            said = [ln for ln in r.stderr.splitlines() if "PANIC:" in ln]
            for ln in said:
                print("   log: " + ln[:230])
            if r.returncode or not got:
                print("%s: the child failed (%d): %s" % (case, r.returncode, r.stderr.strip().splitlines()[-2:]))
                bad += 1
                continue
            bad += int(got[0].split()[1])
            if case != "panic" and not said:
                print("   THE LOG SAYS NOTHING OF THE RESET")
                bad += 1
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    print("panic reset check: %s" % ("0 wrong" if not bad else "%d WRONG" % bad))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
