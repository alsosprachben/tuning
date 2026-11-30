#!/usr/bin/env python3
"""A MAP's OWN DRUM SET THROUGH A SESSION: through the host library (ctypes,
no device), a drum part put on a map's own set (CC32 before its program
change) and a kit knob turned; the host closed, its session read -- the set
saved as its program in that map and the map ("program", "map"), not the
export's own number -- and opened again as nvlive opens a session (its
first part's program and drums as arguments): the part is the map's set
again (its row's name the set's own and its module's), its knob kept, and
the set sounds as it did before the close (a tom's pitch, the knob's).

    python3 examples/map_kit_session_check.py EXPORT.nvx [MAP] [PROGRAM]

Map 3 (the SC-88Pro's) and its Room (8) by default. Exit 1 if anything is
off.
"""
import ctypes
import json
import os
import sys
import tempfile
import time

import numpy as np

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)


def reopen(d, opened, sess, prog, name, p1):
    """the session opened again in this process: the part the map's set, its knob kept"""
    import time as _t
    h, w = opened([b"--program=0", b"--drums"])
    blk, sr = d.nv_host_block(h), d.nv_host_rate(h)
    L = np.zeros(blk, np.float32)
    R = np.zeros(blk, np.float32)

    def call(o):
        p = d.nv_ui_call(h, w, json.dumps(o).encode())
        r = json.loads(ctypes.string_at(p).decode())
        d.nv_ui_free(p)
        return r

    def render(sec):
        out = []
        for _ in range(max(1, int(sec * sr) // blk)):
            d.nv_host_render(h, L.ctypes.data, R.ctypes.data, blk)
            out.append(L + R)
        return np.concatenate(out)

    render(1.0)
    d.nv_host_session_load(h)
    t0 = _t.time()                          # (its set built on the builder, in real time: until it is in)
    while _t.time() - t0 < 120 and (call({"call": "parts"})["parts"][0]["name"] != name
                                    or call({"call": "voicing", "row": 0})["voicing"]["building"]):
        render(0.1)
        _t.sleep(0.05)
    render(1.0)
    r2 = call({"call": "parts"})["parts"][0]
    v2 = {k["name"]: k for k in call({"call": "voicing", "row": 0})["voicing"]["knobs"]}
    d.nv_host_midi(h, bytes([0x99, 45, 100]), 3)
    x = render(0.3).astype(np.float64)
    y = x * np.hanning(len(x))
    s = np.abs(np.fft.rfft(y, 1 << 17)) ** 2
    f = np.fft.rfftfreq(1 << 17, 1.0 / sr)
    b = (f > 40) & (f < 400)
    p2 = float(f[b][np.argmax(s[b])])
    ok = r2["name"] == name and r2["program"] == prog and v2["tune"]["own"] and abs(p2 - p1) < 0.02 * p1
    print("opened again (the library's load, %.1f s): %s, program %d; TUNE %s (its own %s); tom %.1f Hz: %s" % (
        _t.time() - t0, r2["name"], r2["program"], v2["tune"]["text"], v2["tune"]["own"], p2, "ok" if ok else "WRONG"))
    d.nv_host_close(h)
    return 0 if ok else 1


def main(argv):
    # (--reopen=SESSION --name=NAME --pitch=HZ: the second opening, in a process
    # of its own -- a host closed stops the library's builder for its process)
    opt = {a[2:].split("=", 1)[0]: a.split("=", 1)[1] for a in argv if a.startswith("--") and "=" in a}
    argv = [a for a in argv if not a.startswith("--")]
    nvx = argv[1]
    mp = int(argv[2]) if len(argv) > 2 else 3
    prog = int(argv[3]) if len(argv) > 3 else 8
    import native as N
    d = N.lib()
    vp, cp, ci = ctypes.c_void_p, ctypes.c_char_p, ctypes.c_int
    d.nv_host_open_args.restype = vp
    d.nv_host_open_args.argtypes = [ci, ctypes.POINTER(cp), cp, ci]
    for f, a in (("nv_host_start", [vp]), ("nv_host_block", [vp]), ("nv_host_rate", [vp]),
                 ("nv_host_render", [vp, vp, vp, ci]), ("nv_host_midi", [vp, ctypes.c_char_p, ci]),
                 ("nv_host_close", [vp]), ("nv_host_session_save", [vp]), ("nv_host_session_load", [vp])):
        getattr(d, f).argtypes = a
    d.nv_ui_watch_new.restype = vp
    d.nv_ui_call.restype = ctypes.c_void_p
    d.nv_ui_call.argtypes = [vp, vp, cp]
    d.nv_ui_free.argtypes = [vp]
    d.nv_host_set_session_path.argtypes = [vp, cp]
    sess = opt.get("reopen") or os.path.join(tempfile.mkdtemp(prefix="mapkit_"), "session.json")
    if not opt.get("reopen"):
        with open(sess, "w") as fh:
            fh.write("{}\n")

    def opened(args):
        av = [b"nvlive", nvx.encode(), b"--cpu", b"--no-pipeline",
              b"--no-register", b"--reg-sync", b"--no-governor", b"--dry"] + args
        h = d.nv_host_open_args(len(av), (cp * len(av))(*av), ctypes.create_string_buffer(256), 256)
        assert h, "the host refused"
        d.nv_host_set_session_path(h, sess.encode())     # (as the apps keep one: nv_host_set_session_path)
        d.nv_host_start(h)
        return h, d.nv_ui_watch_new()

    bad = 0
    if opt.get("reopen"):
        return reopen(d, opened, sess, prog, opt["name"], float(opt["pitch"]))
    h, w = opened([b"--program=0", b"--drums"])
    blk, sr = d.nv_host_block(h), d.nv_host_rate(h)
    L = np.zeros(blk, np.float32)
    R = np.zeros(blk, np.float32)

    def call(o):
        p = d.nv_ui_call(h, w, json.dumps(o).encode())
        r = json.loads(ctypes.string_at(p).decode())
        d.nv_ui_free(p)
        return r

    def render(sec):
        out = []
        for _ in range(max(1, int(sec * sr) // blk)):
            d.nv_host_render(h, L.ctypes.data, R.ctypes.data, blk)
            out.append(L + R)
        return np.concatenate(out)

    def settle():
        t0 = time.time()
        while time.time() - t0 < 120:
            render(0.05)
            if not call({"call": "voicing", "row": 0})["voicing"]["building"]:
                break
        render(1.0)

    def pitch(key=45):
        d.nv_host_midi(h, bytes([0x99, key, 100]), 3)
        x = render(0.3).astype(np.float64)
        d.nv_host_midi(h, bytes([0x89, key, 0]), 3)
        render(2.0)
        y = x * np.hanning(len(x))
        s = np.abs(np.fft.rfft(y, 1 << 17)) ** 2
        f = np.fft.rfftfreq(1 << 17, 1.0 / sr)
        b = (f > 40) & (f < 400)
        return float(f[b][np.argmax(s[b])])

    def row():
        return call({"call": "parts"})["parts"][0]

    render(1.0)
    plain = row()
    for m in (bytes([0xB9, 0, 0]), bytes([0xB9, 32, mp]), bytes([0xC9, prog])):
        d.nv_host_midi(h, m, len(m))
    render(1.0)
    settle()
    r1 = row()
    kn = {k["name"]: k["k"] for k in call({"call": "voicing", "row": 0})["voicing"]["knobs"]}
    call({"call": "voicing_set", "row": 0, "k": kn["tune"], "v": 1.19})
    settle()
    p1 = pitch()
    print("on the map's set: %s, program %d; tom %.1f Hz under TUNE" % (r1["name"], r1["program"], p1))
    ok = r1["program"] == prog and r1["name"] != plain["name"] and "(" in r1["name"]
    print("  its row shows its own name and its module's, its program in the map: %s" % ("ok" if ok else "WRONG"))
    bad += not ok
    d.nv_host_session_save(h)               # (as nvlive saves it at its exit)
    d.nv_host_close(h)
    s = json.load(open(sess))
    p0 = s["parts"][0]
    ok = p0.get("program") == prog and p0.get("map") == mp and p0.get("drums") and "tune" in p0.get("voicing", {})
    print("the session keeps: program %s, map %s, drums %s, voicing %s: %s" % (
        p0.get("program"), p0.get("map"), p0.get("drums"), p0.get("voicing"), "ok" if ok else "WRONG"))
    bad += not ok
    # (opened again as the apps open one -- the library's session load -- in a process of its own)
    import subprocess
    rc = subprocess.run([sys.executable, os.path.abspath(__file__), nvx, str(mp), str(prog), "--reopen=" + sess,
                         "--name=" + r1["name"], "--pitch=%r" % p1]).returncode
    bad += rc != 0
    # ...and as nvlive opens one at its start (its first part's program as an
    # argument, the rest applied at the start): run it, and read the session it
    # writes at its exit -- the map's set must have come back to be saved again
    import subprocess
    scr = sess + ".script"
    with open(scr, "w") as fh:
        fh.write("wait 8000\nquit\n")
    before = json.load(open(sess))
    env = dict(os.environ, SDL_VIDEODRIVER="offscreen", NUI_SCRIPT=scr)
    rc = subprocess.run([os.path.join(HERE, "nvlive"), nvx, "--session=" + sess, "--app-windowed",
                         "--midi=/dev/null", "--device=null"], env=env, capture_output=True, timeout=600).returncode
    after = json.load(open(sess))["parts"][0]
    ok = rc == 0 and after.get("program") == prog and after.get("map") == mp and "tune" in after.get("voicing", {})
    print("nvlive at its start and exit (rc %d): program %s, map %s, voicing %s: %s" % (
        rc, after.get("program"), after.get("map"), after.get("voicing"), "ok" if ok else "WRONG"))
    bad += not ok
    print("%d wrong" % bad)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
