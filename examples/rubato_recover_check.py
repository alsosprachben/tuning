#!/usr/bin/env python3
"""AFTER THE MACHINE HAS BEEN BEHIND: IS ALL THE TIME GIVEN BACK, AND IS WHAT IS
PLAYED HEARD AT ONCE MEANWHILE? (native/host.cpp's rubato: nv_host_pull_rubato,
RUB_PIECE_S.)

A late block borrows time -- the device runs on, the music waits -- and the
time is given back by cuts that bring the beat back to the device's clock.
A return was ONE cut of all that is owed, made once the render thread was
that far ahead in its ring (1.4 s) -- and what is played goes into the block
being made, so a key waited behind as much as was owed. A machine behind for
seconds owed more than the ring holds: the cut could never be made, the ring
was kept full for it, and every key came out a ring late from then on (Ben,
2026-12-02, after files too much for the iPad: "now its timeline lagging by a
second or two"; "when I play keys on the keys card, they are a second
behind"; "we want to pay back the beat to physical time"). Now no more than a
piece (20 ms) is cut at once: the render thread is never asked further ahead
than that, and piece after piece all of it comes back.

    python3 examples/rubato_recover_check.py EXPORT.nvx OUTDIR

nvlive --test, paced, an app's callback (--rubato=256:0.75), the render thread
stalled to order (--stall=EVERY:MS[:FROM:TO]):

  behind    every block three times its length (or more: a stall is a sleep,
            and a Mac's runs long) for three seconds of the music, then none:
            by the end ALL of it returned -- nothing owed -- and at no callback
            was the render thread more than a piece (and a cut's look ahead)
            past what had been handed out: what a key played then waits. The
            run is long: the time comes back only as fast as the machine gets
            ahead (a second and a quarter a second, on an M3);
  as it was the same with --rubato-piece=0 (all that is owed in one cut): the
            fault itself -- seconds owed at the end, the ring full. The check
            has teeth only if this run shows it;
  a hiccup  one block in 128 late by 25 ms, all through: returned as it goes,
            little owed at the end, never far ahead.

  a stall   no block at all for three seconds: past repaying to a beat anyone
            still plays -- the supervisor begins the timing again (PANIC's
            reset), says so, and nothing is owed after; the runs above, merely
            behind, are never reset.

Timed runs: on a quiet machine. Exit 1 if any is off.
"""
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SR, BLK, CB, LOOK = 48000, 128, 256, 512
PIECE = int(0.02 * SR)
LINE = re.compile(r"nvlive: rubato: callbacks of (\d+) frames, waiting ([0-9.]+); (\d+) held, (\d+) frames borrowed, "
                  r"(\d+) returned in (\d+), (-?\d+) owed at the end; (\d+) frames rung on \(the GPU's partials\); "
                  r"(\d+) rendered, (\d+) handed out; at most (-?\d+) ahead")


def run(nvx, out, name, extra):
    wav, log = os.path.join(out, name + ".wav"), os.path.join(out, name + ".log")
    cmd = [os.path.join(HERE, "nvlive"), nvx, "--test", os.path.join(HERE, "tests", "live", "midi", "chords3.mid"), wav,
           "--program=0", "--cpu", "--no-register", "--paced", "--rubato=%d:0.75" % CB, "--seconds=45"] + extra
    with open(log, "w") as f:
        rc = subprocess.run(cmd, stdout=f, stderr=f, timeout=600).returncode
    m = None
    resets = 0
    for ln in open(log, errors="replace"):
        m = LINE.search(ln) or m
        resets += "timing begun again" in ln
    if rc != 0 or not m:
        return None
    g = [int(m.group(i)) for i in (3, 4, 5, 6, 7, 9, 10, 11)]
    return dict(held=g[0], borrowed=g[1], returned=g[2], returns=g[3], owed=g[4], rendered=g[5], handed=g[6],
                ahead=g[5] - g[6], ahead_max=g[7], resets=resets)


def say(name, r):
    if r is None:
        return "%-9s not run" % name
    return ("%-9s borrowed %.2f s in %d hold(s); returned %.2f s in %d cut(s); owed at the end %.3f s; the render thread "
            "at most %.3f s ahead, %.3f s at the end" % (name, r["borrowed"] / SR, r["held"], r["returned"] / SR, r["returns"],
                                                         r["owed"] / SR, r["ahead_max"] / SR, r["ahead"] / SR))


def main(argv):
    args = [a for a in argv[1:] if not a.startswith("--")]
    if len(args) != 2:
        print(__doc__)
        return 2
    nvx, out = args
    os.makedirs(out, exist_ok=True)
    # (the furthest a callback asks the render thread: its own frames, a piece, the cut's look ahead, the next
    #  callback's, and the block being made)
    far = CB + PIECE + LOOK + CB + BLK
    bad = []
    r = run(nvx, out, "behind", ["--stall=1:8:2:5"])
    print(say("behind", r))
    if r is None:
        bad.append("behind: not run")
    else:
        if r["borrowed"] < 2 * SR:
            bad.append("behind: the stall borrowed only %.2f s -- the run was not behind enough to say" % (r["borrowed"] / SR))
        if r["owed"] > PIECE:
            bad.append("behind: %.2f s still owed at the end -- not all of it returned" % (r["owed"] / SR))
        if r["ahead_max"] > far:
            bad.append("behind: the render thread up to %.3f s ahead -- a key played then waits that long (a piece's: %.3f s)" % (
                r["ahead_max"] / SR, far / SR))
    r0 = run(nvx, out, "as_it_was", ["--stall=1:8:2:5", "--rubato-piece=0"])
    print(say("as it was", r0))
    if r0 is None:
        bad.append("as it was: not run")
    elif r0["ahead"] < SR // 2 or r0["owed"] < SR:
        bad.append("as it was: the fault did not show (%.3f s ahead, %.2f s owed at the end) -- this check says nothing here" % (
            r0["ahead"] / SR, r0["owed"] / SR))
    r1 = run(nvx, out, "hiccup", ["--stall=128:25"])
    print(say("a hiccup", r1))
    if r1 is None:
        bad.append("a hiccup: not run")
    else:
        if r1["returns"] < 1:
            bad.append("a hiccup: nothing returned by a cut")
        if r1["owed"] > 0.1 * SR:
            bad.append("a hiccup: %.2f s owed at the end" % (r1["owed"] / SR))
        if r1["ahead_max"] > far:
            bad.append("a hiccup: the render thread up to %.3f s ahead" % (r1["ahead_max"] / SR))
    # A STALL (the supervisor; Ben 2026-12-11, "never forget a debt without a warning"): no block
    # for three seconds -- the timing begun again, said in the log (the interface's notice reads
    # the same count), nothing owed after; and none of the runs above, merely behind, was reset
    r2 = run(nvx, out, "stall", ["--stall=100:3000:2:2.2"])
    print(say("a stall", r2) + ("; %d timing reset(s)" % r2["resets"] if r2 else ""))
    if r2 is None:
        bad.append("a stall: not run")
    else:
        if r2["resets"] < 1:
            bad.append("a stall: three seconds with no block, and the timing was not begun again")
        if r2["owed"] > PIECE:
            bad.append("a stall: %.2f s still owed at the end" % (r2["owed"] / SR))
    for nm, rr in (("behind", r), ("a hiccup", r1)):
        if rr is not None and rr["resets"]:
            bad.append("%s: the timing was begun again %d time(s) -- a machine behind is repaid, not reset" % (nm, rr["resets"]))
    for b in bad:
        print("  WRONG  " + b)
    print("rubato after the machine was behind: %d wrong" % len(bad))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
