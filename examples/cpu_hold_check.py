#!/usr/bin/env python3
"""THE RENDER THREAD KEPT BUSY (host.cpp's rub_loop, hold_pc -- the Setup card's THIS DEVICE on
Android: KEEP THE PROCESSOR BUSY). A phone's governor lets a core's speed fall when the thread
that makes the music looks idle, so a share of each block's time is spent busy while notes sound.

    python3 examples/cpu_hold_check.py EXPORT.nvx OUTDIR

nvlive --test, paced, an app's callback (--rubato), the same music:

  1 what it does   long callbacks (1024 frames: no time borrowed whatever the scheduler does)
       off      --cpu-hold=0: nothing kept busy
       half     --cpu-hold=50: the sound THE SAME SAMPLES as off; the thread kept busy for a
                good part of the music's length (near half, less what the music itself took);
                the process's processor time up by about that
       at rest  --cpu-hold=50 and a file with no notes: nothing kept busy (a phone left alone)
  2 what it costs  an app's callbacks (256 frames), both threads real-time (--rt), twice each:
                kept busy, no more blocks late and no more time borrowed than not. (At an
                ORDINARY priority it does cost -- the scheduler takes a busy thread for a hog
                and wakes it late: 2, 1, 0 holds in three runs where not kept busy had 0, 0, 1
                -- which is why AUTO waits for the priority. Not checked where this machine
                gives no real-time.)
  3 AUTO           --auto-cpu-hold=50 at an ordinary priority: nothing kept busy, and said;
                with the priority (--rt): kept busy

and the other two asked of the render thread (said in the log, whatever this machine gives):
--fast-cores=1, --perf-hints=1. Exit 1 if anything is off.
"""
import os
import re
import resource
import subprocess
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SECONDS = 20


def run(nvx, out, name, mid, extra, cb="1024:0.9"):
    wav, log = os.path.join(out, name + ".wav"), os.path.join(out, name + ".log")
    cmd = [os.path.join(HERE, "nvlive"), nvx, "--test", mid, wav, "--program=0", "--cpu", "--no-register", "--paced",
           "--rubato=" + cb, "--seconds=%d" % SECONDS] + extra
    r0 = resource.getrusage(resource.RUSAGE_CHILDREN)
    with open(log, "w") as f:
        rc = subprocess.run(cmd, stdout=f, stderr=f, timeout=600).returncode
    r1 = resource.getrusage(resource.RUSAGE_CHILDREN)
    text = open(log, errors="replace").read()
    m = re.search(r"kept busy ([0-9.]+) s at (\d+)%", text)
    rb = re.search(r"rubato: callbacks of \d+ frames, waiting [0-9.]+; (\d+) held, (\d+) frames borrowed", text)
    ov = re.search(r"worst; (\d+) of \d+ over", text)
    return dict(rc=rc, wav=wav, text=text, cpu=(r1.ru_utime + r1.ru_stime) - (r0.ru_utime + r0.ru_stime),
                busy=float(m.group(1)) if m else 0.0, held=int(rb.group(1)) if rb else -1, borrowed=int(rb.group(2)) if rb else -1,
                over=int(ov.group(1)) if ov else -1, rt="nvlive: real-time, SCHED_RR" in text and "the render thread not real-time" not in text)


def main(argv):
    args = [a for a in argv[1:] if not a.startswith("--")]
    if len(args) != 2:
        print(__doc__)
        return 2
    nvx, out = args
    os.makedirs(out, exist_ok=True)
    mid = os.path.join(HERE, "tests", "live", "midi", "chords3.mid")
    # (a file with no notes: a tempo and its end)
    rest = os.path.join(out, "rest.mid")
    with open(rest, "wb") as f:
        trk = bytes([0x00, 0xFF, 0x51, 0x03, 0x07, 0xA1, 0x20, 0x8F, 0x00, 0xFF, 0x2F, 0x00])
        f.write(b"MThd" + (6).to_bytes(4, "big") + (0).to_bytes(2, "big") + (1).to_bytes(2, "big") + (480).to_bytes(2, "big")
                + b"MTrk" + len(trk).to_bytes(4, "big") + trk)
    bad, wavs = [], []

    def want(ok, what):
        print("  %-5s %s" % ("ok" if ok else "WRONG", what))
        if not ok:
            bad.append(what)

    print("1 what it does")
    off = run(nvx, out, "off", mid, ["--cpu-hold=0"])
    half = run(nvx, out, "half", mid, ["--cpu-hold=50", "--fast-cores=1", "--perf-hints=1", "--android-rows"])
    at_rest = run(nvx, out, "at_rest", rest, ["--cpu-hold=50"])
    wavs += [off["wav"], half["wav"], at_rest["wav"]]
    want(off["rc"] == 0 and half["rc"] == 0 and at_rest["rc"] == 0, "the three runs (rc %d %d %d)" % (off["rc"], half["rc"], at_rest["rc"]))
    want(off["busy"] == 0.0, "off: nothing kept busy")
    want(off["held"] == 0 and half["held"] == 0, "no time borrowed in either (%d, %d hold(s))" % (off["held"], half["held"]))
    same = os.path.exists(off["wav"]) and os.path.exists(half["wav"]) and open(off["wav"], "rb").read() == open(half["wav"], "rb").read()
    want(same, "the sound the same samples kept busy as not")
    want(0.25 * SECONDS <= half["busy"] <= 0.55 * SECONDS, "half: kept busy %.2f s of %d s of music (near half, less the music's own)" % (half["busy"], SECONDS))
    want(half["cpu"] - off["cpu"] >= 0.6 * half["busy"], "the process's processor time up with it: %.2f s -> %.2f s" % (off["cpu"], half["cpu"]))
    want(at_rest["busy"] == 0.0, "at rest (no notes): nothing kept busy (%.2f s)" % at_rest["busy"])
    m = re.search(r"nvlive: the cores: [^\n]*", half["text"])
    want(m is not None and "kept busy 50%" in m.group(0), "said at the start: %s" % (m.group(0)[8:150] if m else "nothing"))
    m = re.search(r"nvlive: the render thread on [^\n]*", half["text"])
    want(m is not None, "the fast cores asked of the render thread: %s" % (m.group(0)[8:120] if m else "nothing said"))
    m = re.search(r"nvlive: performance hints: [^\n]*", half["text"])
    want(m is not None, "performance hints asked: %s" % (m.group(0)[8:120] if m else "nothing said"))

    print("2 what it costs (real-time, an app's callbacks)")
    a = [run(nvx, out, "rt_off%d" % i, mid, ["--cpu-hold=0", "--rt"], cb="256:0.75") for i in (1, 2)]
    b = [run(nvx, out, "rt_half%d" % i, mid, ["--cpu-hold=50", "--rt"], cb="256:0.75") for i in (1, 2)]
    wavs += [r["wav"] for r in a + b]
    if all(r["rt"] for r in a + b):
        ha, hb = sum(r["held"] for r in a), sum(r["held"] for r in b)
        oa, ob = sum(r["over"] for r in a), sum(r["over"] for r in b)
        want(all(r["busy"] > 0.25 * SECONDS for r in b), "kept busy in both (%.1f s, %.1f s)" % (b[0]["busy"], b[1]["busy"]))
        want(hb <= ha + 1 and ob <= oa + 2, "no more time borrowed, no more blocks late: %d hold(s), %d late -> %d, %d" % (ha, oa, hb, ob))
    else:
        print("  --    this machine gave no real-time: not checked here")

    print("3 AUTO")
    plain = run(nvx, out, "auto_plain", mid, ["--auto-cpu-hold=50"])
    wavs.append(plain["wav"])
    want(plain["busy"] == 0.0 and "not kept busy: the render thread has no raised priority" in plain["text"],
         "at an ordinary priority: nothing kept busy, and said")
    raised = run(nvx, out, "auto_rt", mid, ["--auto-cpu-hold=50", "--rt"])
    wavs.append(raised["wav"])
    if raised["rt"]:
        want(raised["busy"] > 0.25 * SECONDS, "with the priority: kept busy (%.1f s)" % raised["busy"])
    else:
        print("  --    this machine gave no real-time: not checked here")
    for w in wavs:
        if os.path.exists(w):
            os.remove(w)
    print("the render thread kept busy: %d wrong" % len(bad))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
