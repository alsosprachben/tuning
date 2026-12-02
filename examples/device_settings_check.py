#!/usr/bin/env python3
"""THIS DEVICE's SETTINGS (the Setup card's section: native/host.cpp's device_set,
nvlive.cpp's device.json at the start) -- set through the card's own call, read
back, applied, kept on the device and honoured at the next start.

    python3 examples/device_settings_check.py EXPORT.nvx OUTDIR

The app headless (SDL's offscreen driver), silent (ALSA's null device), a
session of its own in OUTDIR; a script's "call" steps are the card's calls,
their replies read from the log.

  1 fresh     every setting AUTO, what AUTO is here said, and no device.json
              made; each setting set and read back as set and in force (the
              governor, the GPU from the first voice and off, the memory -- two sounds
              loaded, then the limit lowered: the ones no part plays let go --
              and the buffer, in force at once only where the output can);
              a wrong key or value refused; device.json as set
  2 again     the next start honours the file: its options in the log (the
              buffer, the rubato wait that follows it, the memory, the GPU
              off, the governor), the card's state as kept; the guard's count
              up at the start and cleared once the start has finished
  3 --fresh   the file ignored
  4 the guard two starts that did not finish: every setting AUTO again, said
  5 the GPU   its number of voices (the voices sounding from which it is used) from
              the file, set while running, and back to what AUTO is here

Exit 1 if anything is off.
"""
import json
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "examples"))


def run(nvx, d, name, steps, extra=()):
    """the app run on d's session with a script of steps: (rc, the log, each call's reply in order)"""
    script, log = os.path.join(d, name + ".script.txt"), os.path.join(d, name + ".log")
    with open(script, "w") as f:
        f.write("\n".join(steps + ["quit"]) + "\n")
    env = dict(os.environ, SDL_VIDEODRIVER="offscreen", NUI_SIZE="1920x1080", NUI_SCRIPT=script)
    with open(log, "w") as f:
        rc = subprocess.run([os.path.join(HERE, "nvlive"), nvx, "--session=" + os.path.join(d, "session.json"), "--app-windowed",
                             "--midi=/dev/null", "--device=null"] + list(extra), env=env, stdout=f, stderr=f, timeout=600).returncode
    text = open(log, errors="replace").read()
    # (a reply is logged over several lines, to its first 4000 characters: a setup's is longer --
    #  its device part comes early. Each reply: the text from its "nui: call" line to the next)
    at = [m.start() for m in re.finditer(r"^nui: call \{", text, re.M)]
    replies = [text[a:b] for a, b in zip(at, at[1:] + [len(text)])]
    replies = [r[r.find(" -> ") + 4:] for r in replies]
    return rc, text, replies


def dev(reply):
    """the device part of a reply's setup ({} if it has none)"""
    i = reply.find('"device":')
    if i < 0:
        return {}
    try:
        return json.JSONDecoder().raw_decode(reply[i + len('"device":'):].lstrip())[0]
    except ValueError:
        return {}


def refused(reply):
    return re.search(r'"ok":\s*false', reply) is not None


def main(argv):
    args = [a for a in argv[1:] if not a.startswith("--")]
    if len(args) != 2:
        print(__doc__)
        return 2
    nvx, out = args
    import nui_tour as T
    ps = T.picks(nvx)
    os.makedirs(out, exist_ok=True)
    d = os.path.join(out, "device")
    os.makedirs(d, exist_ok=True)
    sess, dj = os.path.join(d, "session.json"), os.path.join(d, "device.json")
    with open(sess, "w") as f:
        f.write("{}\n")
    if os.path.exists(dj):
        os.replace(dj, dj + ".prev")
    bad = []

    def want(ok, what):
        print("  %-5s %s" % ("ok" if ok else "WRONG", what))
        if not ok:
            bad.append(what)

    def call(k, v):
        return 'call {"call":"device_set","key":"%s","value":%s}' % (k, json.dumps(v))

    # ---- 1. fresh
    print("1 fresh")
    pick = lambda prog: 'call {"call":"part_pick","row":0,"pick":%d}' % T.pick_for(ps, dict(program=prog, variation=0))
    steps = ["wait 3000", 'call {"call":"setup"}',
             call("thin", 70), call("thin", "never"), call("gpu", 1), call("gpu", "off"), call("buffer_ms", 40),
             pick(4), "wait 2500", pick(11), "wait 2500", pick(0), "wait 2500", 'call {"call":"setup"}',
             call("memory_mb", 64), "wait 2500", 'call {"call":"setup"}',
             call("nothing", 1), call("gpu", "sometimes"), call("thin", "auto"), call("thin", 85), call("gpu", 0)]
    rc, text, rp = run(nvx, d, "run1", steps)
    want(rc == 0 and len(rp) == len([s for s in steps if s.startswith("call")]), "the run (rc %d, %d replies)" % (rc, len(rp)))
    if len(rp) >= 17:
        s0 = dev(rp[0])
        gpu_have = bool(s0.get("gpu_have"))
        want(s0.get("set") == dict(buffer_ms="auto", device_bursts="auto", memory_mb="auto", gpu="auto", thin="auto"),
             "every setting AUTO at first: %s" % json.dumps(s0.get("set")))
        want(s0.get("auto", {}).get("buffer_ms") == 10 and s0.get("auto", {}).get("thin") == 100,
             "what AUTO is here: %s" % json.dumps(s0.get("auto")))
        want(s0.get("now", {}).get("buffer_ms") == 10 and s0.get("now", {}).get("thin") == 100,
             "in force at first: %s" % json.dumps(s0.get("now")))
        want("read" in s0 and "blocks" in s0["read"] and "held_mb" in s0["read"], "the figures to tune by: %s" % json.dumps(s0.get("read")))
        want(dev(rp[1]).get("now", {}).get("thin") == 70 and dev(rp[1]).get("set", {}).get("thin") == 70, "the governor at 70%")
        want(dev(rp[2]).get("now", {}).get("thin") == 0 and dev(rp[2]).get("set", {}).get("thin") == "never", "the governor never")
        if gpu_have:
            want(dev(rp[3]).get("now", {}).get("gpu") == 1 and dev(rp[3]).get("set", {}).get("gpu") == 1,
                 "the GPU from the first voice: %s" % dev(rp[3]).get("now", {}).get("gpu"))
            want(dev(rp[4]).get("now", {}).get("gpu") == "off", "the GPU off")
        else:
            want(dev(rp[4]).get("now", {}).get("gpu") == "none" and dev(rp[4]).get("set", {}).get("gpu") == "off",
                 "no GPU here: the choice kept, nothing to apply")
        b = dev(rp[5])
        want(b.get("set", {}).get("buffer_ms") == 40 and (b.get("buffer_live") or b.get("now", {}).get("buffer_ms") == 10),
             "the buffer set to 40 ms (%s)" % ("in force at once" if b.get("buffer_live") else "this output: from the next start"))
        held0 = dev(rp[9]).get("read", {}).get("held_mb", -1)
        held1 = dev(rp[11]).get("read", {}).get("held_mb", -1)
        want(dev(rp[11]).get("now", {}).get("memory_mb") == 64, "the memory limit 64 MB in force")
        want("the patches' budget, 64 MB" in text and re.search(r"let go \d+ old patch", text) is not None and 0 <= held1 < held0,
             "lowered: the sounds no part plays let go (held %s MB, then %s MB)" % (held0, held1))
        want(refused(rp[12]) and refused(rp[13]) and refused(rp[16]) and not refused(rp[11]),
             "a wrong key and wrong values (the GPU \"sometimes\", from 0 voices) refused")
        want(dev(rp[14]).get("now", {}).get("thin") == 100 and dev(rp[15]).get("now", {}).get("thin") == 85, "back to AUTO (100%), then 85%")
    try:
        kept = json.load(open(dj))
    except (OSError, ValueError):
        kept = None
    want(kept is not None and kept.get("buffer_ms") == 40 and kept.get("memory_mb") == 64 and kept.get("gpu") == "off"
         and kept.get("thin") == 85 and kept.get("device_bursts") == "auto", "device.json as set: %s" % json.dumps(kept))
    want("this device's settings from" not in text, "no device.json read at the first start (none was there)")

    # ---- 2. the next start
    print("2 again")
    with open(dj, "w") as f:
        json.dump(dict(kept or {}, thin="never"), f)
    rc, text, rp = run(nvx, d, "run2", ["wait 3000", 'call {"call":"setup"}', "wait 15000", 'call {"call":"setup"}'])
    during = None
    m = re.search(r"this device's settings from [^\n]*", text)
    want(m is not None and all(x in m.group(0) for x in ("--latency-ms=40", "--patch-budget-mb=64", "--gpu-off", "--no-governor")),
         "the file's options at the start: %s" % (m.group(0)[-90:] if m else "none"))
    want(", 40000 us)" in text and "rubato waits 32.00 ms" in text, "the buffer asked of the output, the rubato wait after it (32 ms)")
    want("the patches' budget, 64 MB" in text, "the memory limit at the start")
    if len(rp) >= 2:
        s = dev(rp[0])
        want(s.get("set") == dict(buffer_ms=40, device_bursts="auto", memory_mb=64, gpu="off", thin="never"),
             "the card's state as kept: %s" % json.dumps(s.get("set")))
        want(s.get("now", {}).get("buffer_ms") == 40 and s.get("now", {}).get("thin") == 0 and s.get("now", {}).get("memory_mb") == 64
             and s.get("now", {}).get("gpu") in ("off", "none"), "in force: %s" % json.dumps(s.get("now")))
    after = json.load(open(dj))
    want(after.get("starts_unfinished") == 0 and after.get("buffer_ms") == 40,
         "the guard's count cleared once the start had finished: %s" % after.get("starts_unfinished"))

    # ---- 3. --fresh
    print("3 --fresh")
    rc, text, rp = run(nvx, d, "run3", ["wait 3000", 'call {"call":"setup"}'], extra=["--fresh"])
    want("this device's settings from" not in text and ", 10000 us)" in text, "the file not read")
    want(len(rp) >= 1 and dev(rp[0]).get("set", {}).get("buffer_ms") == "auto", "every setting AUTO")

    # ---- 4. the guard
    print("4 the guard")
    with open(dj, "w") as f:
        json.dump(dict(after, starts_unfinished=2), f)
    rc, text, rp = run(nvx, d, "run4", ["wait 3000", 'call {"call":"setup"}'])
    want("set aside" in text and ", 10000 us)" in text, "two starts unfinished: the file set aside, the buffer AUTO")
    want(len(rp) >= 1 and dev(rp[0]).get("set_aside") is True and dev(rp[0]).get("set", {}).get("memory_mb") == "auto",
         "the card told, every setting AUTO")
    last = json.load(open(dj))
    want(last.get("memory_mb") == "auto" and last.get("starts_unfinished") == 0, "device.json AUTO again: %s" % json.dumps(last))

    # ---- 5. the GPU's number
    print("5 the GPU's number")
    with open(dj, "w") as f:
        json.dump(dict(last, gpu=50), f)
    rc, text, rp = run(nvx, d, "run5", ["wait 3000", 'call {"call":"setup"}', call("gpu", 200), call("gpu", "auto")])
    m = re.search(r"this device's settings from [^\n]*", text)
    want(m is not None and "--gpu-min=50" in m.group(0), "the file's number at the start: %s" % (m.group(0)[-40:] if m else "none"))
    if len(rp) >= 3 and dev(rp[0]).get("gpu_have"):
        want("from 50 busy slots" in text and dev(rp[0]).get("now", {}).get("gpu") == 50 and dev(rp[0]).get("set", {}).get("gpu") == 50,
             "the GPU from 50 voices, in force and on the card")
        want(dev(rp[1]).get("now", {}).get("gpu") == 200 and dev(rp[1]).get("set", {}).get("gpu") == 200, "set to 200 while running")
        au = dev(rp[2]).get("auto", {}).get("gpu")
        want(dev(rp[2]).get("set", {}).get("gpu") == "auto" and isinstance(au, int) and dev(rp[2]).get("now", {}).get("gpu") == au,
             "back to AUTO: what AUTO is here (%s)" % au)
    else:
        want(len(rp) >= 3 and dev(rp[0]).get("set", {}).get("gpu") == 50, "no GPU here: the number kept")
    want(json.load(open(dj)).get("gpu") == "auto", "device.json AUTO again")
    print("this device's settings: %d wrong" % len(bad))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
