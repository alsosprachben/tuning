#!/usr/bin/env python3
"""THE VOICE CARD's DEFAULTS AND A SCENE's KNOBS (Ben, 2026-12-03: "on the voice card, we need a 'set
default' and 'reset' option. And these need to be savable in the scene state"): nv_host's
voice_default (set, reset, clear), the default applied as a part picks its voice, the session's
voice_defaults, and a scene keeping each part's knobs and the defaults.

    python3 examples/voice_default_check.py EXPORT.nvx OUTDIR

The app run on a session of its own, a script of calls each time, the session read after:

  1 a default    the grand's UNISON set, SET DEFAULT; another program, the grand again: its UNISON
                 the default's; the session keeps the default
  2 RESET        UNISON turned again; RESET: the default's value back
  3 a scene      UNISON turned, the scene saved (an object: events, the parts' knobs, the defaults);
                 turned again, the scene recalled: the scene's value back
  4 CLEAR        CLEAR DEFAULT, RESET: the voice as built (no knob of its own); no default kept
  5 a synth      a sawtooth lead's natural BOW and its panel CUTOFF, SET DEFAULT; another program,
                 the lead again: both back
  6 an old scene a scene of events alone (a list, live.py's) still recalled

Exit 1 if anything is off.
"""
import json
import os
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(HERE, "examples"))
from device_settings_check import run, refused  # noqa: E402


def main(argv):
    args = [a for a in argv[1:] if not a.startswith("--")]
    if len(args) != 2:
        print(__doc__)
        return 2
    nvx, out = args
    import nui_tour as T
    ps = T.picks(nvx)
    d = os.path.join(out, "voice_default")
    os.makedirs(d, exist_ok=True)
    sess = os.path.join(d, "session.json")
    scenes = os.path.join(d, "scenes.json")
    with open(sess, "w") as f:
        f.write("{}\n")
    if os.path.exists(scenes):
        os.remove(scenes)
    bad = []

    def want(ok, what):
        print("  %-5s %s" % ("ok" if ok else "WRONG", what))
        if not ok:
            bad.append(what)

    pick = lambda prog: 'call {"call":"part_pick","row":0,"pick":%d}' % T.pick_for(ps, dict(program=prog, variation=0))
    vset = lambda v: 'call {"call":"voicing_set","row":0,"k":3,"v":%g}' % v
    vd = lambda what: 'call {"call":"voice_default","row":0,"do":"%s"}' % what

    def part0():
        s = json.load(open(sess))
        p = (s.get("parts") or [{}])[0]
        return s, p

    def has(reply):
        return '"has": true' in reply or '"has":true' in reply

    print("1 a default")
    rc, text, rp = run(nvx, d, "run1", ["wait 3000", pick(0), "wait 3000", vset(2.0), "wait 3500", vd("set"), pick(4),
                                        "wait 3500", pick(0), "wait 4500"])
    s, p = part0()
    want(rc == 0 and len(rp) >= 5, "the run (rc %d, %d replies)" % (rc, len(rp)))
    want(len(rp) >= 3 and has(rp[2]), "SET DEFAULT: the voice has one")
    want(p.get("program") == 0 and (p.get("voicing") or {}).get("unison") == 2.0,
         "the grand picked again starts at its default: unison %s" % (p.get("voicing") or {}).get("unison"))
    want(((s.get("voice_defaults") or {}).get("0:0") or {}).get("voicing", {}).get("unison") == 2.0,
         "the session keeps it: %s" % json.dumps(s.get("voice_defaults")))

    print("2 RESET")
    rc, text, rp = run(nvx, d, "run2", ["wait 3500", vset(4.0), "wait 3500", vd("reset"), "wait 3500"])
    s, p = part0()
    want((p.get("voicing") or {}).get("unison") == 2.0, "turned to 4, RESET: back to the default's 2 (%s)" % (p.get("voicing") or {}).get("unison"))

    print("3 a scene")
    rc, text, rp = run(nvx, d, "run3", ["wait 3500", vset(5.0), "wait 3500", 'call {"call":"scene_save","name":"s1"}',
                                        vset(1.0), "wait 3500", 'call {"call":"scene_recall","name":"s1"}', "wait 3500"])
    s, p = part0()
    sc = json.load(open(scenes)).get("s1") if os.path.exists(scenes) else None
    want(isinstance(sc, dict) and isinstance(sc.get("events"), list)
         and (sc.get("parts") or [{}])[0].get("knobs", {}).get("voicing", {}).get("unison") == 5.0
         and "0:0" in (sc.get("voice_defaults") or {}),
         "saved: its events, part 1's knobs (unison 5) and the defaults")
    want((p.get("voicing") or {}).get("unison") == 5.0, "turned to 1, the scene recalled: 5 again (%s)" % (p.get("voicing") or {}).get("unison"))

    print("4 CLEAR")
    rc, text, rp = run(nvx, d, "run4", ["wait 3500", vd("clear"), vd("reset"), "wait 3500"])
    s, p = part0()
    want(len(rp) >= 1 and not has(rp[0]), "CLEAR DEFAULT: none")
    want("voicing" not in p, "RESET with none: the voice as built (%s)" % p.get("voicing"))
    want("0:0" not in (s.get("voice_defaults") or {}), "the session keeps none for it")

    print("5 a synth")
    rc, text, rp = run(nvx, d, "run5", ["wait 3000", pick(81), "wait 4000",
                                        'call {"call":"natural_set","row":0,"name":"bow","x":0.5}',
                                        'call {"call":"synth_set","row":0,"layer":0,"knob":12,"v":0.7}', "wait 1500",
                                        vd("set"), pick(80), "wait 4000", pick(81), "wait 5000"])
    s, p = part0()
    nat, syn = p.get("natural") or {}, p.get("synth") or {}
    want(p.get("program") == 81 and nat.get("bow") == 0.5, "the lead again: its natural BOW the default's (%s)" % nat.get("bow"))
    want(abs(float(syn.get("resonance", -1)) - 0.7) < 1e-6, "...and its panel RESONANCE (%s)" % syn.get("resonance"))

    print("6 an old scene")
    sd = json.load(open(scenes))
    sd["old"] = sc.get("events") if isinstance(sc, dict) else []
    json.dump(sd, open(scenes, "w"))
    rc, text, rp = run(nvx, d, "run6", ["wait 3000", 'call {"call":"scene_recall","name":"old"}', 'call {"call":"scenes","open":1}'])
    want(len(rp) >= 2 and not refused(rp[0]) and '"events"' not in rp[0], "a list's scene recalled: %s" % (rp[0][:80].strip() if rp else ""))
    print("the voice card's defaults: %d wrong" % len(bad))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
