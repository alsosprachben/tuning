#!/usr/bin/env python3
"""EAR TAKES OF AUDSLEY'S MAJOR FLUTE'S CUT-UP (Ben 2026-12-05: "Major principal and flute 8
sound very similar"; "Look into the voicing of the flutes"; "make the ear takes").

His Major Flute 8 is open wood, CC 3.34 x 4.26 in, double mouths from tenor F#; the cut-up he
leaves to the voicer, and the bake took 1/3 of the mouth's width -- about the principal's height
on a pipe half the principal's area, so the simulated flute came out BRIGHTER than his principals
(fluepipe_sim, middle C: flute h2/h3/h4 -3/-10/-15 dB, Major Principal -6/-16/-22). A higher
cut-up darkens it (0.50: -9/-17/-21).

Takes, one phrase, one division (the First Organ's open chest, 4 in), one common gain:

  a  major principal 8      the library rank (baked), for reference
  b  major flute 8          the library rank as baked (cut-up 1/3)
  c  flute, cut-up 1/3      a builder pipe from his flute, voiced by the engine (the builder's
                            path: c against b shows what that path alone changes)
  d  flute, cut-up 0.40
  e  flute, cut-up 0.50
  f  flute, cut-up 0.60     EXAGGERATED: to hear where the knob leads, not a proposal

  --centred: the literature's flute (CENTRED): cut-up 0.50, then the lip centred at cut-up 0.60, its
  jet's swing 3 (as every stop), 2 (Fletcher's fit), 1.5, and 1 EXAGGERATED

  --flute=ORGAN:CLASS [--length=L]: another open flute (e.g. church:OrganWaldfluteProperties --length=4: the
  pitch re 8', as pipe_new), as now and at take e's voicing (TAKE_E), builder pipes on the same chest;
  --stopped with it: a stopped flute, as now and with its lip centred (STOPPED)

    python3 examples/flute_ear_takes.py EXPORT.nvx OUT_DIR [--centred | --flute=...]
"""
import json
import os
import shutil
import sys
import tempfile

import numpy as np

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "examples"))

FLUTE = "audsley:AudsleyMajorFluteProperties"
PRINCIPAL = "audsley:AudsleyOrganProperties"
LENGTH = 1.0                                         # (pipe_new's length: the pitch re 8', 4 a 2', 0.25 a 32')         # (the major principal 8: the organ's own host rank)
CUTS = (({"cutup": 1 / 3.0}, "cut-up 1/3"), ({"cutup": 0.40}, "cut-up 0.40"), ({"cutup": 0.50}, "cut-up 0.50"),
        ({"cutup": 0.60}, "cut-up 0.60 EXAGGERATED"))
# --centred: THE LITERATURE's FLUTE (Fletcher & Douglas, JASA 68 1980; Pykett): the upper lip centred on the
# jet ("zero or thereabouts": the even harmonics weak, the hollow tone), the cut-up high (an open flute's
# at least 13 mm at middle C), and the jet's swing at the lip -- our model's saturation, 3 jet widths for
# every stop until now -- where Fletcher's measurements fit (about 2). The measured open wood flutes: the
# 3rd harmonic 25-30 dB under the fundamental (Claribel, Hohlflote)
CENTRED = (({"cutup": 0.50}, "cut-up 0.50"),
           ({"cutup": 0.60, "offset": 0.10}, "lip centred"),
           ({"cutup": 0.60, "offset": 0.10, "sat": 2.0}, "lip centred swing 2"),
           ({"cutup": 0.60, "offset": 0.10, "sat": 1.5}, "lip centred swing 1.5"),
           ({"cutup": 0.60, "offset": 0.10, "sat": 1.0}, "lip centred swing 1 EXAGGERATED"))
# --flute=ORGAN:CLASS (Ben 2026-12-05 "Other open flutes"): another open flute, as it is and at take
# e's voicing, each a builder pipe from it on the same chest -- only the voicing differs
TAKE_E = {"cutup": 0.60, "offset": 0.10, "sat": 2.0}
OTHER = (({}, "as now"), (TAKE_E, "take e voicing"))
# --flute=... --stopped (Ben 2026-12-05 "Go ahead" with the stopped flutes): a STOPPED flute as it is and with its
# lip centred -- Pykett's measured Stopped Diapason (Walker 1858, mid-compass) has the 3rd harmonic about 15 dB under
# the fundamental; ours at offset 1.0 are 19-27 dB under (the church Gedackt 27), and the centred lip brings each to
# 14-16 across the compass (the Lieblichgedeckt 8's bass 5th harmonic, 4 dB under, to 22). The swing stays 3 here: at
# 2 a stopped pipe's 3rd falls, and the Lieblichgedeckt 8's treble went silent
STOPPED = (({}, "as now"), ({"offset": 0.10}, "lip centred"))
# A FLUTE's LINE, C3 to A4 (8' written = sounding): quarter 72, the bottom held where the
# low end shows
PHRASE = [(48, 1), (52, 1), (55, 1), (60, 1.5), (59, .5), (57, 1), (55, 1), (53, .5), (52, .5), (50, 1),
          (55, 1), (64, 1.5), (62, .5), (60, 1), (69, 1), (67, 2), (60, 1), (55, 1), (48, 3)]
BPM = 72.0


def build(nvx, d):
    """the test organ in d (session.json, organs.json, layers.json): its stops' names in take order"""
    import user_organ_check as U
    from builder_check import wait_voiced
    H = U.host(nvx, os.path.join(d, "session.json"))
    H.render(0.5)
    H.call({"call": "part_pick", "row": 0, "pick": U.pick_of(H, lambda p: p["program"] == 19 and p["variation"] == 40
                                                          and not p.get("user"))})
    H.until(lambda: H.parts()[0].get("program") == 19)
    H.call({"call": "part_set", "row": 0, "channel": 0})
    H.render(0.5)
    ranks = [PRINCIPAL, FLUTE]
    for ch, tag in CUTS:
        r = H.call({"call": "pipe_new", "type": "flute", "length": LENGTH, "from": FLUTE})
        pid = r["id"]
        g = H.call({"call": "layer_get", "id": pid})["layer"]
        p = dict(g["pipe"])
        p.update(ch)
        r = H.call({"call": "pipe_set", "id": pid, "pipe": p})
        assert not r.get("error"), r
        H.call({"call": "layer_name", "id": pid, "name": "flute " + tag})
        r = H.call({"call": "rank_new", "pipe": pid})
        ranks.append(r["id"])
        print("  pipe %s: %s, %s (was cut-up %.3f, offset %s, swing %s)"
              % (pid, FLUTE, ch, g["pipe"]["cutup"], g["pipe"].get("offset"), g["pipe"].get("sat", "3 (all stops)")), flush=True)
    r = H.call({"call": "organ_new", "name": "Flute takes", "row": 0})
    assert r["draft"].get("on"), r
    H.call({"call": "organ_division", "add": "audsley:div0"})
    names = []
    for rk in ranks:
        r = H.call({"call": "stop_add", "rank": rk, "division": 0})
        assert not r.get("error"), r
        secs, s = wait_voiced(H, 900)
        if s.get("error"):
            sys.exit("not voiced: %s" % s["error"])
        names.append(r["name"])
        print("  stop %r voiced in %.0f s" % (r["name"], secs), flush=True)
    H.call({"call": "builder_close"})
    for _ in range(600):
        H.render(0.5)
        if not H.call({"call": "draft"})["draft"].get("busy"):
            break
    import ctypes
    H.d.nv_host_session_save.argtypes = [ctypes.c_void_p]
    H.d.nv_host_session_save(H.h)               # (the part on the organ: what the renders read)
    H.d.nv_host_close(H.h)
    return names


def main(argv):
    import organ_ear_takes as E
    global CUTS, FLUTE, LENGTH
    nvx, out = argv[1], argv[2]
    if "--centred" in argv:
        CUTS = CENTRED
    fl = next((a.split("=", 1)[1] for a in argv if a.startswith("--flute=")), None)
    if fl:
        FLUTE, CUTS = fl, (STOPPED if "--stopped" in argv else OTHER)
        LENGTH = float(next((a.split("=", 1)[1] for a in argv if a.startswith("--length=")), "1.0"))
    os.makedirs(out, exist_ok=True)
    E.PHRASE, E.BPM = PHRASE, BPM
    mid = os.path.join(out, "phrase.mid")
    E.write_mid(mid)
    d = tempfile.mkdtemp(prefix="flutetakes_")
    try:
        names = build(nvx, d)
        short = FLUTE.split(":")[-1].replace("Properties", "").replace("Audsley", "").replace("Organ", "").lower()
        tags = ["a_major_principal_8", "b_%s_library_rank" % short] + [
            "%s_%s_%s" % ("cdefgh"[i], "flute" if CUTS not in (OTHER, STOPPED) else short, t.replace("cut-up ", "cutup").replace("/", "-").replace(" ", "_"))
            for i, (_, t) in enumerate(CUTS)]
        raw = {}
        for tag, nm in zip(tags, names):
            f = os.path.join(out, tag + ".raw.wav")
            E.render(nvx, d, {nm}, mid, f)
            raw[tag] = f
        for f in ("organs.json", "layers.json", "session.json"):
            shutil.copy(os.path.join(d, f), os.path.join(out, f))      # (the organ the takes played)
    finally:
        shutil.rmtree(d, ignore_errors=True)
    from scipy.io import wavfile
    data = {}
    for n, f in raw.items():
        sr, x = wavfile.read(f)
        data[n] = x.astype(np.float64) / (32768.0 if x.dtype == np.int16 else 1.0)
        os.remove(f)
    g = 10 ** (-1 / 20) / max(np.abs(x).max() for x in data.values())
    for n, x in data.items():
        wavfile.write(os.path.join(out, n + ".wav"), sr, (x * g * 32767).clip(-32767, 32767).astype(np.int16))
        m = x.mean(axis=1) if x.ndim > 1 else x
        P = np.abs(np.fft.rfft(m * np.hanning(len(m)))) ** 2
        fr = np.fft.rfftfreq(len(m), 1.0 / sr)
        hi = 10 * np.log10(P[fr > 1000].sum() / max(P[(fr > 100) & (fr < 1000)].sum(), 1e-30))
        print("  %-40s %.1f dB rms, above 1 kHz %.1f dB re 100-1000 Hz"
              % (n, 10 * np.log10(np.mean((x * g) ** 2) + 1e-30), hi))
    print("common gain %+.1f dB; in %s" % (20 * np.log10(g), out))


if __name__ == "__main__":
    main(sys.argv)
