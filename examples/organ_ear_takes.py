#!/usr/bin/env python3
"""EAR TAKES OF A USER ORGAN (Ben 2026-12-05: "Do the ear takes"): his own organ from
the builder -- its session.json, organs.json, layers.json, copied off the device -- a
pedal line rendered as heard (nvlive --test: the live engine, its room, the part's own
tuning), in two sets at one common gain:

  solo   each stop alone (SOLO's sound), then both drawn (the organ's)
  pipe   one stop alone with its pipe as built, the pipe's resonator top x1.25 (a
         knob's move), and x2 (EXAGGERATED: to hear what the knob does, not a setting).
         The pipe is changed through the builder (pipe_set, voiced on a host in step),
         its organ saved as the card saves it, then rendered as the others

    python3 examples/organ_ear_takes.py EXPORT.nvx STATE_DIR OUT_DIR [--stop tuba]

STATE_DIR holds the device's three files; nothing in it is written.
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile

import numpy as np

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "examples"))

# A PEDAL LINE IN D (written pitch: a 32' sounds two octaves under it, a 16' one): quarter
# 66, beats; a breath between notes as a reed's tongue gives (0.06 beat), the last held
PHRASE = [(50, 1), (45, 1), (53, 1), (50, 1), (52, .5), (49, .5), (50, .5), (52, .5), (53, 1), (55, 1),
          (57, 1.5), (55, .5), (53, .5), (52, .5), (50, .5), (49, .5), (50, 1), (45, 1), (38, 3)]
BPM = 66.0


def write_mid(path):
    import mido
    m = mido.MidiFile(type=0, ticks_per_beat=480)
    t = mido.MidiTrack()
    m.tracks.append(t)
    t.append(mido.MetaMessage("set_tempo", tempo=int(60e6 / BPM), time=0))
    gap = int(0.06 * 480)
    t.append(mido.Message("note_on", channel=0, note=PHRASE[0][0], velocity=90, time=480))
    for i, (n, b) in enumerate(PHRASE):
        if i:
            t.append(mido.Message("note_on", channel=0, note=n, velocity=90, time=gap))
        t.append(mido.Message("note_off", channel=0, note=n, velocity=0, time=int(b * 480) - gap))
    t.append(mido.MetaMessage("end_of_track", time=480 * 6))      # (the room's tail)
    m.save(path)


def render(nvx, state, drawn, mid, out):
    """the phrase on the state's organ, the stops drawn: nvlive --test, as the Files card's heard render"""
    w = tempfile.mkdtemp(prefix="eartake_")
    try:
        for f in ("organs.json", "layers.json"):
            shutil.copy(os.path.join(state, f), w)
        s = json.load(open(os.path.join(state, "session.json")))
        s["parts"] = [dict(p, drawn=sorted(drawn)) if i == 0 else p for i, p in enumerate(s["parts"])]
        json.dump(s, open(os.path.join(w, "session.json"), "w"))
        r = subprocess.run([os.path.join(HERE, "nvlive"), nvx, "--test", mid, out,
                            "--session=" + os.path.join(w, "session.json"), "--programs"],
                           capture_output=True, text=True)
        if r.returncode or not os.path.exists(out):
            sys.exit("render failed:\n" + r.stderr[-3000:])
        for l in r.stderr.splitlines():
            if "organ" in l and ("not" in l or "frame plays" in l):
                print("  ", l)
    finally:
        shutil.rmtree(w, ignore_errors=True)


def changed_state(nvx, state, stop, scale, dest):
    """a copy of the state with the stop's pipe's resonator top scaled: through the builder, as the card does"""
    from console_parts_check import Host
    os.makedirs(dest, exist_ok=True)
    for f in ("session.json", "organs.json", "layers.json"):
        shutil.copy(os.path.join(state, f), dest)
    H = Host(nvx, ["--no-drums"], session=os.path.join(dest, "session.json"), load=True)
    H.until(lambda: H.parts()[0].get("organ") is not None and H.parts()[0].get("variation", 0) >= 100, 120)
    H.render(1.0)
    r = H.call({"call": "builder_open", "row": 0})
    st = next(x for x in r["draft"]["stops"] if x["name"] == stop)
    rank = H.call({"call": "layer_get", "id": st["rank"]})["layer"]
    pid = rank["pipe_id"]
    g = H.call({"call": "layer_get", "id": pid})["layer"]
    p = dict(g["pipe"])
    p["a_top"] = p["a_top"] * scale
    H.call({"call": "pipe_set", "id": pid, "pipe": p})
    from builder_check import wait_voiced
    secs, d = wait_voiced(H, 600)
    if d.get("error") or not d.get("playing"):
        sys.exit("not voiced: %s" % d.get("error"))
    H.call({"call": "builder_close"})
    for _ in range(600):
        H.render(0.5)
        if not H.call({"call": "draft"})["draft"].get("busy"):
            break
    H.d.nv_host_close(H.h)
    return g["pipe"]["a_top"], p["a_top"]


def main(argv):
    nvx, state, out = argv[1], argv[2], argv[3]
    stop = argv[argv.index("--stop") + 1] if "--stop" in argv else None
    os.makedirs(out, exist_ok=True)
    org = json.load(open(os.path.join(state, "organs.json")))["organs"]
    sess = json.load(open(os.path.join(state, "session.json")))
    oid = sess["parts"][0].get("organ")
    lay = next(o for o in org if o["id"] == oid)["layout"]
    stops = [s["name"] for s in lay["stops"]]
    stop = stop or stops[0]
    mid = os.path.join(out, "phrase.mid")
    write_mid(mid)
    takes = []
    for i, s in enumerate(stops):
        takes.append(("1%s_solo_%s" % ("abc"[i], s.replace(" ", "")), state, {s}))
    takes.append(("1%s_both" % "abc"[len(stops)], state, set(stops)))
    tmp = tempfile.mkdtemp(prefix="earstate_")
    try:
        for tag, sc in (("asbuilt", 1.0), ("top125", 1.25), ("top200_EXAGGERATED", 2.0)):
            st = state
            if sc != 1.0:
                st = os.path.join(tmp, tag)
                a0, a1 = changed_state(nvx, state, stop, sc, st)
                print("  %s: the resonator's top %.4f -> %.4f" % (tag, a0, a1))
            takes.append(("2%s_%s_%s" % ("abc"[len([t for t in takes if t[0][0] == "2"])], stop.replace(" ", ""), tag),
                          st, {stop}))
        raw = {}
        for name, st, dr in takes:
            f = os.path.join(out, name + ".raw.wav")
            render(nvx, st, dr, mid, f)
            raw[name] = f
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    # ONE GAIN FOR THE SET (the loudest take's peak to -1 dBFS), so levels compare as played
    from scipy.io import wavfile
    data = {}
    for n, f in raw.items():
        sr, x = wavfile.read(f)
        x = x.astype(np.float64) / (32768.0 if x.dtype == np.int16 else 1.0)
        data[n] = x
        os.remove(f)
    g = 10 ** (-1 / 20) / max(np.abs(x).max() for x in data.values())
    for n, x in data.items():
        y = (x * g * 32767).clip(-32767, 32767).astype(np.int16)
        wavfile.write(os.path.join(out, n + ".wav"), sr, y)
        lvl = 10 * np.log10(np.mean((x * g) ** 2) + 1e-30)
        print("  %-40s %.1f dB rms" % (n, lvl))
    print("common gain %+.1f dB; in %s" % (20 * np.log10(g), out))


if __name__ == "__main__":
    main(sys.argv)
