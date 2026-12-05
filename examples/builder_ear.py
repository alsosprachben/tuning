#!/usr/bin/env python3
"""THE BUILDER CARD BY EAR (step 4 of the organ builder card, 2026-12-04): Audsley's Major
Flute played alone, as built and voiced again on the device from a changed construction --
the takes Ben judges the card by. Each take: a copy of Audsley's organ opened on part 1
(organ_draft), its Major Flute drawn alone, the rank voiced (rank_voice, the card's own
call), a phrase and a chord played once the part plays the new organ. One gain over the set,
so levels compare; then the nave (render-space.sh's "nave": an organ a few rows back).

  1_as_built         its construction as Audsley gives it (cut-up 1/3 of the mouth)
  2_cutup_half       the cut-up raised to 1/2: the card's ordinary move (duller, slower speech)
  3_cutup_far_up     EXAGGERATED, to hear what the cut-up does: 0.8 of the mouth -- for the
                     ear, not a setting
  4_scale_narrow     the scale narrowed to 0.6x: keener, stringier

    python3 examples/builder_ear.py EXPORT.nvx OUTDIR
"""
import json
import os
import subprocess
import sys
import tempfile
import time
import wave

import numpy as np

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "examples"))

FLUTE = "AudsleyMajorFluteProperties"
TAKES = [("1_as_built", {}), ("2_cutup_half", {"cutup": 0.5}), ("3_cutup_far_up", {"cutup": 0.8}),
         ("4_scale_narrow", {"d": 0.6})]
# (a phrase, legato as an organist plays it: (midi note, beats); then a chord held)
PHRASE = [(60, 1), (64, 1), (67, 1), (72, 2), (71, 1), (67, 1), (69, 1), (65, 1), (64, 2), (62, 2), (60, 3)]
CHORD = [48, 60, 64, 67, 72]
BEAT = 0.55
NAVE = ["pad", "0", "6", "reverb", "92", "12", "100", "100", "18", "-2.0"]


def stereo(H, sec):
    L, R = [], []
    for _ in range(max(1, int(sec * H.sr) // H.blk)):
        H.d.nv_host_render(H.h, H.L.ctypes.data, H.R.ctypes.data, H.blk)
        L.append(H.L.copy())
        R.append(H.R.copy())
    return np.stack([np.concatenate(L), np.concatenate(R)], axis=1).astype(np.float64)


def take(nvx, change, d):
    import user_organ_check as U
    H = U.host(nvx, os.path.join(d, "session.json"))
    H.render(0.5)
    r = H.call({"call": "organ_draft", "row": 0, "frame": [19, 40]})
    H.until(lambda: H.parts()[0].get("name", "").startswith("My Audsley organ"))
    H.call({"call": "part_set", "row": 0, "channel": 0})
    st = H.call({"call": "stops", "row": 0})["stops"]
    H.call({"call": "stops_set", "row": 0, "drawn": [1 if n == "major flute 8" else 0 for n in st["names"]]})
    H.render(0.5)
    sec = 0.0
    if change:
        b = json.loads(json.dumps(r["draft"]["ranks"][FLUTE]["build"]))
        for k, v in change.items():
            b["pipe"][k] = v * b["pipe"][k] if k == "d" else v
        t0 = time.time()
        H.call({"call": "rank_voice", "rank": FLUTE, "build": b})
        while True:
            H.render(0.1)
            s = H.call({"call": "draft", "full": 0})["draft"]
            if not s.get("busy") and (s.get("error") or s.get("playing")):
                break
        assert not s.get("error"), s.get("error")
        sec = time.time() - t0
        H.render(1.0)
    out = [stereo(H, 0.3)]
    for i, (n, beats) in enumerate(PHRASE):
        H.d.nv_host_midi(H.h, bytes([0x90, n, 90]), 3)
        if i:
            H.d.nv_host_midi(H.h, bytes([0x80, PHRASE[i - 1][0], 0]), 3)
        out.append(stereo(H, beats * BEAT))
    H.d.nv_host_midi(H.h, bytes([0x80, PHRASE[-1][0], 0]), 3)
    out.append(stereo(H, 0.6))
    for n in CHORD:
        H.d.nv_host_midi(H.h, bytes([0x90, n, 90]), 3)
    out.append(stereo(H, 3.5))
    for n in CHORD:
        H.d.nv_host_midi(H.h, bytes([0x80, n, 0]), 3)
    out.append(stereo(H, 2.0))
    H.d.nv_host_close(H.h)
    return np.concatenate(out), H.sr, sec


def write(path, x, sr):
    y = np.clip(x, -1, 1)
    with wave.open(path, "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes((y * 32767).astype("<i2").tobytes())


def main(argv):
    nvx, out = argv[1], argv[2]
    os.makedirs(out, exist_ok=True)
    if "--one" in argv:                 # (a take in a process of its own: --one NAME RAW)
        name, raw = argv[argv.index("--one") + 1], argv[argv.index("--one") + 2]
        x, sr, sec = take(nvx, dict(TAKES)[name], tempfile.mkdtemp(prefix="bdear_"))
        np.save(raw, x)
        json.dump({"sr": sr, "seconds": sec}, open(raw + ".json", "w"))
        return 0
    got = {}
    for name, _ in TAKES:
        raw = os.path.join(out, name + ".npy")
        subprocess.run([sys.executable, os.path.abspath(__file__), nvx, out, "--one", name, raw], check=True)
        got[name] = (np.load(raw), json.load(open(raw + ".json")))
        os.remove(raw)
        os.remove(raw + ".json")
    peak = max(np.max(np.abs(x)) for x, _ in got.values())
    g = 0.5 / peak                      # (one gain over the set: the loudest take's peak at -6 dB, before the room)
    for name, (x, meta) in got.items():
        dry = os.path.join(out, name + "_dry.wav")
        write(dry, x * g, meta["sr"])
        wet = os.path.join(out, name + ".wav")
        subprocess.run(["sox", dry, wet] + NAVE + ["gain", "-1"], check=True)
        lv = 10 * np.log10(np.mean((x * g) ** 2) + 1e-30)
        print("  %-16s %5.1f dB rms (dry)%s" % (name, lv, "  voiced in %.1f s" % meta["seconds"] if meta["seconds"] else ""))
    print("takes in %s (the dry beside each)" % out)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
