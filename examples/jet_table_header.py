#!/usr/bin/env python3
"""THE JET WAVE'S TABLE FOR THE DEVICE: examples/jet_probe/rayleigh_table.json (jetwave.py's, K(r, Om) of
Rayleigh's equation per profile) written as native/jettable.h, which native/pipesim.cpp's carried jet reads.

    python3 examples/jet_table_header.py          (writes native/jettable.h; --check: exit 1 if it is stale)
"""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(os.path.dirname(HERE), "native", "jettable.h")


def text():
    d = json.load(open(os.path.join(HERE, "jet_probe", "rayleigh_table.json")))
    rows = sorted(((1e3 if k == "bickley" else float(k)), v) for k, v in d.items())
    o = ["// jettable.h -- written by examples/jet_table_header.py from examples/jet_probe/rayleigh_table.json:",
         "// the jet's sinuous wave K(r, Om) per profile r (shear thickness / half width; 1e3 Bickley's),",
         "// rows of (Om, Kr, Ki). Do not edit.",
         "static const int JW_NR = %d;" % len(rows),
         "static const double JW_R[%d] = {%s};" % (len(rows), ", ".join(repr(r) for r, _ in rows)),
         "static const int JW_N[%d] = {%s};" % (len(rows), ", ".join(str(len(v)) for _, v in rows)),
         "static const int JW_AT[%d] = {%s};" % (len(rows), ", ".join(str(sum(len(v) for _, v in rows[:i])) for i in range(len(rows)))),
         "static const double JW_T[][3] = {"]
    for _, v in rows:
        for a, b, c in v:
            o.append("    {%r, %r, %r}," % (float(a), float(b), float(c)))
    o.append("};")
    return "\n".join(o) + "\n"


if __name__ == "__main__":
    t = text()
    if "--check" in sys.argv:
        sys.exit(0 if os.path.exists(OUT) and open(OUT).read() == t else 1)
    open(OUT, "w").write(t)
    print(OUT)
