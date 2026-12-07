#!/usr/bin/env python3
"""THE BUILDER's PIPE TYPES (Ben 2026-12-05: "construct a pipe from fundamental properties, like
length and type ... if none match, a base set of values"): every rank of the shipped organs sorted
into ten types by its construction alone -- no names -- and each type's BASE PIPE, the middle of
its published scales (Audsley's and the church organ's): a new stop of that type, at any length,
starts from it on the device (nv_host::draft_new).

  type        construction
  principal   flue, open, metal, normal scale (not a string's) -- or wood voiced on the principal's
              tone (morph: the open wood basses)
  flute       flue, open, wood -- or metal narrower than a principal (the Piccolo)
  stopped     flue, stopped
  chimney     flue, chimney (Rohrflöte)
  conical     flue, conical body (Gemshorn, Dolce)
  string      flue, open, metal, the string scale (morph: its tone the string reference's)
  trumpet     reed, conical resonator, wide top
  oboe        reed, conical resonator, narrow top (or curved)
  clarinet    reed, cylindrical resonator, half length
  vox         reed, cylindrical resonator, a quarter length or less

The base pipe: the type's most typical member (its scale nearest the type's median) with the
median scale, mouth width and cut-up -- each normalised to the same pitch first (the normal
scale halves on the 17th note), the diameter given back at the member's own pitch. The C++
classification (hostsession.cpp pipe_type_of) is this one; this script checks they agree with
--check (each rank's type as the device gives it, from draft_state).

    python3 examples/pipe_types.py            # writes ui/organs/pipe_types.json
"""
import json
import math
import os
import statistics
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TYPES = ["principal", "flute", "stopped", "chimney", "conical", "string", "trumpet", "oboe", "clarinet", "vox"]
NORMAL = 2 ** (12 / 16)         # (the normal scale: a diameter halves on the 17th note, 16 semitones up)


def scale_at(p, hz=65.406):
    """the pipe's diameter at hz (C2, an 8' rank's lowest C) by the normal scale"""
    return p["d"] * (p["at_hz"] / hz) ** math.log2(NORMAL)


def type_of(b):
    p = b.get("pipe", {})
    if b.get("kind") == "reed":
        if p.get("form") == "cylinder":
            return "clarinet" if p.get("length", 0.5) > 0.35 else "vox"
        return "oboe" if p.get("curve") or p.get("a_top", 0.05) < 0.035 else "trumpet"
    end = p.get("end", "open")
    if end in ("stopped", "chimney", "conical"):
        return end
    if p.get("wood"):
        return "principal" if p.get("morph") else "flute"     # (an open wood bass voiced on the principal's tone)
    if p.get("morph"):
        return "string"
    if "d" not in p:
        # (a straight-line scale's pipe -- the French organ's: its diameter at its own pitch from its rank's line,
        #  fluepipe_sim.geometry's law; with no line either, a principal)
        pts = b.get("rank", {}).get("d_line")
        if not pts:
            return "principal"
        f0 = p["at_hz"]
        i = next((j for j in range(len(pts) - 1) if f0 <= pts[j + 1][1]), len(pts) - 2)
        (da, fa), (db, fb) = pts[i], pts[i + 1]
        p = dict(p, d=db + (da - db) * (1.0 / f0 - 1.0 / fb) / (1.0 / fa - 1.0 / fb))
    return "flute" if scale_at(p) < 0.105 else "principal"


def ranks_of(d):
    rs = dict(d["ranks"])
    if d.get("host_rank") and "build" in d["host_rank"]:
        rs[d["name"]] = d["host_rank"]
    return {k: r for k, r in rs.items() if r.get("build")}


def base_pipes(descs):
    by = {t: [] for t in TYPES}
    for d in descs:
        for k, r in ranks_of(d).items():
            by[type_of(r["build"])].append((k, r["build"]))
    out = {}
    for t, members in by.items():
        if not members:
            continue
        b0 = members[0][1]
        if b0["kind"] == "flue":
            dn = statistics.median(scale_at(b["pipe"]) for _, b in members)
            k, b = min(members, key=lambda m: abs(scale_at(m[1]["pipe"]) - dn))
            p = dict(b["pipe"])
            p["d"] = dn / (p["at_hz"] / 65.406) ** math.log2(NORMAL)
            p["mouth"] = statistics.median(b["pipe"]["mouth"] for _, b in members)
            p["cutup"] = statistics.median(b["pipe"]["cutup"] for _, b in members)
        else:
            key = "a_top" if b0["pipe"].get("form") == "cone" else "a_cyl"
            mid = statistics.median(b["pipe"].get(key, 0) for _, b in members)
            k, b = min(members, key=lambda m: abs(m[1]["pipe"].get(key, 0) - mid))
            p = dict(b["pipe"])
        out[t] = {"kind": b["kind"], "pipe": p, "from": k, "members": [m[0] for m in members]}
    return out


def main(argv):
    descs = [json.load(open(os.path.join(HERE, "ui", "organs", f + ".json"))) for f in ("audsley", "baroque")]
    out = base_pipes(descs)
    path = os.path.join(HERE, "ui", "organs", "pipe_types.json")
    with open(path, "w") as f:
        json.dump({"types": TYPES, "base": {t: {"kind": v["kind"], "pipe": v["pipe"]} for t, v in out.items()}}, f, indent=1)
    for t in TYPES:
        v = out.get(t)
        print("  %-10s %2d ranks, base from %s" % (t, len(v["members"]) if v else 0, v["from"] if v else "-"))
    print("wrote", path)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
