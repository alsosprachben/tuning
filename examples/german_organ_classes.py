#!/usr/bin/env python3
"""THE GERMAN ORGAN'S CLASSES AND CONSOLE, WRITTEN FROM ITS DESCRIPTION (examples/german_organ.json: Piteå's
layout as a Töpfer organ) into tonelib.py (the host GermanOrganProperties, a class a stop, unbaked: organ_bake
fills their tables) and examples/organ_specs.py (GERMAN_CLASSES). Run ONCE: a second run would write unbaked
classes over baked ones, and is refused (--force to do it all the same).

    python3 examples/german_organ_classes.py            # write both files
    python3 examples/german_organ_classes.py --print    # the two blocks, nothing written
"""
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
ROOT = os.path.dirname(HERE)
BEGIN = "# ==== THE GERMAN ORGAN (GM 19 bank 42) ===="
END = "# ==== (the German organ ends) ===="
DIVS = ("Hauptwerk", "Positiv", "Schwellwerk", "Pedal")          # (the church organ's order: its cases, its box)
PREFIX = {"Hauptwerk": "hw", "Positiv": "pos", "Schwellwerk": "sw", "Pedal": "ped"}
CAMEL = {"Hauptwerk": "", "Positiv": "Positiv", "Schwellwerk": "Schwell", "Pedal": "Pedal"}
# a rank of a compound stop, semitones above its key -> the multiple of the 8-foot pitch (pure: a mixture's
# ranks are tuned pure to the unison)
MULT = {0: 1.0, 7: 1.5, 12: 2.0, 16: 2.5, 19: 3.0, 24: 4.0, 28: 5.0, 31: 6.0, 36: 8.0, 40: 10.0, 43: 12.0,
        48: 16.0, 52: 20.0, 55: 24.0, 60: 32.0}
import german_organ_spec as SPEC        # (its note names: c-1 the 8-foot C, "fs" an F sharp)


def ascii_name(s):
    for a, b in (("ö", "o"), ("ü", "u"), ("ä", "a"), ("û", "u"), ("é", "e"), ("è", "e"), ("ß", "ss")):
        s = s.replace(a, b)
    return s


def key_of(note):
    """a key named as the description names it (c-1 the 8-foot C, MIDI 36)"""
    return 36 + SPEC.semis(note)


def stop_key(st, taken):
    """the stop's name as a rank: lower case, plain letters, its pitch "2-2/3" as the others'; a name two
    divisions share takes its division's before it (the Hauptwerk's its own)"""
    n = ascii_name(st["name"]).lower().replace(" 2/3", "-2/3").replace(" 3/5", "-3/5")
    n = re.sub(r" (iv|v|iii)$", lambda m: " " + m.group(1).upper(), n)
    if n in taken:
        n = st["division"].lower().replace("schwellwerk", "schwell") + " " + n
    return n


def class_name(st, key):
    w = re.sub(r"[^A-Za-z0-9 ]", "", ascii_name(st["name"])).split()
    body = "".join(x[:1].upper() + x[1:] for x in w if not re.match(r"^\d", x))
    feet = "".join(x for x in w if re.match(r"^\d", x))
    feet = {"2": "2", "4": "4", "8": "8", "16": "16", "223": "223", "135": "135"}.get(feet, feet)
    pre = CAMEL[st["division"]] if key.split(" ")[0] in ("pedal", "positiv", "schwell") else ""
    return "German%s%s%sProperties" % (pre, body, feet)


def base_of(st):
    n = st["name"]
    if st["kind"] == "reed":
        return ("OrganClarionProperties" if "Clairon" in n else "OrganCromorneProperties" if "Cromorne" in n
                else "OrganOboeProperties" if "Oboe" in n else "OrganTrumpetProperties")
    if "Gamba" in n:
        return "OrganGambaProperties"
    if "céleste" in n:
        return "OrganCelesteProperties"
    if st.get("pipe_form", "").startswith("stopped"):
        return "OrganGedaktProperties"
    return "FlueOrganProperties"


def mode_of(st):
    if st["kind"] == "reed":
        return "'reed'"
    n = st["name"]
    return "True" if st["kind"] == "flue" and (n.startswith(("Principal", "Oktave", "Oktavbass"))) else "'modes'"


def doc_of(st):
    sc = st.get("scale") or {}
    bits = ["%s %s" % (st["division"], st["name"])]
    if st["kind"] == "reed":
        bits.append("a beating reed, tongues %s, resonator %s (%s)" % (st.get("tongues"), st.get("resonator"), st.get("resonator_form")))
    else:
        bits.append("%s, %s" % (st.get("pipe_form"), st.get("material")))
        if sc.get("section") and "tone_at_8ft_c" not in sc:
            bits.append("Töpfer %s: its own table of diameters" % sc["section"])
        elif sc.get("section"):
            bits.append("Töpfer %s: tone %s of %s at the 8-foot C (%.1f mm), doubling in %s semitones"
                        % (sc["section"], sc["tone_at_8ft_c"], sc["series"], sc["mm_at_8ft_c"], sc["doubles_in_semitones"]))
        if st.get("mouth_width"):
            bits.append("mouth %s, cut up %s" % (st["mouth_width"], st.get("cutup")))
    return ": ".join(bits[:1]) + ": " + "; ".join(bits[1:])


def wrap(text, indent="    ", width=112):
    out, line = [], indent
    for w in text.split():
        if len(line) + len(w) + 1 > width and line.strip():
            out.append(line.rstrip())
            line = indent
        line += w + " "
    out.append(line.rstrip())
    return "\n".join(out)


def wrap_items(items, indent, width=112, first=""):
    """items joined by ", ", broken only between them"""
    out, line = [], indent + first
    for i, w in enumerate(items):
        w = w + ("," if i < len(items) - 1 else "")
        if len(line) + len(w) + 1 > width and line.strip():
            out.append(line.rstrip())
            line = indent
        line += w + " "
    out.append(line.rstrip())
    return "\n".join(out)


PLACEHOLDER = "".join("        (%s, (1.0,)),\n" % f for f in ("65.41", "130.82", "261.64", "523.28", "1046.56", "2093.12"))


def klass(name, base, key, doc, sim, reed, extra=""):
    mod = "reedpipe_sim" if reed else "fluepipe_sim"
    return ('class %s(%s):\n%s\n'
            "    # SIMULATED (examples/organ_bake.py; %s.STOPS['%s'], Töpfer's\n"
            "    # construction): the radiated harmonics at the rank's own pitches\n"
            "    mode_gains_points = (\n%s    )\n"
            "    mode_gains = mode_gains_points[-1][1]\n"
            "    mode_gains_low = None\n"
            "    initial_gain = 0.05     # (organ_bake: the simulated pipe's level against the principal's)\n%s"
            % (name, base, wrap('"""%s: %s"""' % (key, doc)), mod, sim, PLACEHOLDER, extra))


def build():
    import fluepipe_sim as FS
    d = json.load(open(os.path.join(HERE, "german_organ.json"), encoding="utf-8"))
    order = sorted(d["stops"], key=lambda s: (DIVS.index(s["division"]), ))
    host = next(s for s in order if s["name"] == "Principal 8" and s["division"] == "Hauptwerk")
    order.remove(host)
    order.insert(0, host)                      # (bit 0 the organ's own pipes: the reference stop)
    taken, rows, classes, specs, divs, labels, comps, hidden, brings = set(), [], [], [], {}, {}, {}, [], {}
    for st in order:
        key = stop_key(st, taken)
        taken.add(key)
        sim = FS.toepfer_key(st)
        reed = st["kind"] == "reed"
        di = DIVS.index(st["division"])
        divs[key] = di
        label = st["name"].lower().replace(" 2/3", "-2/3").replace(" 3/5", "-3/5")
        label = re.sub(r" (iv|v|iii)$", lambda m: " " + m.group(1).upper(), label)
        if label != key:
            labels[key] = label
        f = st.get("footage")
        ratio = repr(8.0 / f) if f else None
        compass = "(36, 67)" if st["division"] == "Pedal" else None
        if st["kind"] in ("mixture", "cornet"):
            comp = st["composition"]
            mults = [[MULT[s] for s in r["semitones_above_key"]] for r in comp]
            if st["kind"] == "cornet":
                # the open rows a rank, the Rohrflöte's row a rank of its own with no tab (stop_brings)
                lo = key_of(comp[0]["from_key"])
                compass = "(%d, 96)" % lo
                ratio = repr([m for m in mults[0] if m != 1.0])
                hk = key.rsplit(" ", 1)[0] + " rohrflote"
                hidden.append((hk, sim + "rohr", st, compass))
                brings[key] = (hk,)
                divs[hk] = di
                labels[hk] = "rohrflöte des cornetts"
            else:
                ratio = repr(mults[0])
                comps[key] = [("0.0" if i == 0 else "_KEY_HZ(%d)" % key_of(r["from_key"]), tuple(m))
                              for i, (r, m) in enumerate(zip(comp, mults))]
        if "céleste" in st["name"]:
            ratio = "2.0 ** (CELESTE_CENTS / 1200.0)"
            compass = "(48, 96)"
        name = "GermanOrganProperties" if st is host else class_name(st, key)
        specs.append("    '%s': ('%s%s', '%s', %s, \"sim\")," % (name, "reed:" if reed else "", sim, key, mode_of(st)))
        if st is host:
            rows.append("    ('%s', %s, 1.0)," % (key, ratio))
        else:
            classes.append(klass(name, base_of(st), key, doc_of(st), sim, reed))
            rows.append("    ('%s', %s, 1.0, %s%s)," % (key, ratio, name, ", False, None, %s" % compass if compass else ""))
    tabs = [("tremulant", "tremulant positiv"), ("tremulant II", "tremulant schwellwerk")]
    cps = []
    short = {"Hauptwerk": "hw", "Positiv": "pos", "Schwellwerk": "sw", "Pedal": "ped"}
    for c in d["couplers"]:
        a, b = short[c["of"]], short[c["to"]]
        tab = ("%s to %s" % (a, b) if a != b else a) + {0: "", 12: " 4", -12: " 16"}[c["shift"]]
        cps.append((tab, DIVS.index(c["of"]), DIVS.index(c["to"]), c["shift"], c["name"].lower()))
        labels[tab] = c["name"].lower()
    labels.update(dict(tabs))
    for t, _ in tabs:
        rows.append('    ("%s", None, 0.0),' % t)
    for c in cps:
        rows.append('    ("%s", None, 0.0),' % c[0])
    for hk, sim, st, compass in hidden:
        name = "GermanCornettRohrfloteProperties"
        classes.append(klass(name, "OrganGedaktProperties", hk,
                             "the Cornett's fundamental row, 'always' a Rohrflöte (Töpfer § 479) on § 469's scale: "
                             "chimneys half the pipe's length, cut up a third of the diameter", sim, False))
        specs.append("    '%s': ('%s', '%s', 'modes', \"sim\")," % (name, sim, hk))
        rows.append("    # (the Cornett's Rohrflöte row: a rank of its own, no tab -- stop_brings)")
        rows.append("    ('%s', 1.0, 1.0, %s, False, None, %s)," % (hk, name, compass))
    by_div = {i: [k for k in divs if divs[k] == i and k not in dict((h[0], 1) for h in hidden)] for i in range(4)}
    hostdoc = ("Piteå's layout as a Töpfer organ (Lehrbuch der Orgelbaukunst II, Weimar 1855): its own pipes the "
               "Hauptwerk's Principal 8 (%s), the organ's reference stop; every other stop a class of its own."
               % doc_of(host).split(": ", 2)[2])
    n_bits = len([r for r in rows if not r.lstrip().startswith("#")])
    ccs = tuple(range(102, 102 + (n_bits + 6) // 7))
    console = '''    # THE STOPS: the Hauptwerk's eight, the Positiv's nine, the Schwellwerk's eleven, the Pedal's
    # seven, the two tremulants, the ten couplers (a stop word of %d CCs)
    stop_word_ccs = %r
    default_stops = 1 << 0          # (the Principal 8)
    divisions = ("Hauptwerk", "Positiv", "Schwellwerk", "Pedal")
    # THE CONSOLE: a keyboard a division (the organ's own order is Pedal, Hauptwerk, Positiv,
    # Schwellwerk: the Hauptwerk first here, the keyboard a file with one channel plays)
    keyboards = (("Hauptwerk", (0,)), ("Positiv", (1,)), ("Schwellwerk", (2,)), ("Pedal", (3,)))
    # its couplers, the organ's ten: three at the sub-octave, the Hauptwerk's octave on itself
    couplers = (
%s    )
    rank_pipes = {}
    # THE SCHWELLWERK IN ITS BOX (the church organ's box: named, no source), its pedal CC7
    swell_divisions = (2,)
    # one box: no map needed (as the church organ's)
    swell_box_of = None
    # THE CASE: the church organ's, the same four divisions in the same order. Set here because
    # the device's description carries only what an organ sets itself
    case_spread = FlueOrganProperties.case_spread
    case_projection = FlueOrganProperties.case_projection
    swell_box_ccs = (7,)
    swellbox_more = ()
    # THE TWO TREMULANTS, the Positiv's and the Schwellwerk's (the organ's): each the church
    # organ's valve on its chest's wind. Töpfer gives no rate or depth, and the organ's own are
    # not read: NAMED VALUES, the church organ's
    tremulant_divisions = (1,)
    tremulant_more = (("tremulant II", (2,)),)
    # THE CORNETT IS TWO KINDS OF PIPE on one slider (Töpfer § 479): four open rows over a
    # Rohrflöte; the Rohrflöte's row a rank of its own with no tab, brought on by the Cornett
    stop_brings = %r
    # softest to full: the stopped and the flutes, the strings, the Principals up their
    # chorus, the mutations, the compound stops, the reeds; the couplers on the way
    crescendo_order = [
%s
    ]
    # THE COMPOUND STOPS, TOEPFER'S (§ 476, plate XC: the Mixtur's five ranks, the largest left
    # out for four; § 477: the Acuta's three smallest for the Scharf, its Terz kept): each
    # range's rows as multiples of the 8-foot pitch from the key it starts at
    mixture_compositions = {
%s    }
    stop_labels = %s
    rank_spatial = {}
    rank_spatial_default = (0.0, 0.12)
    stop_rows = [
%s
    ]
''' % (len(ccs), ccs,
       "".join('        ("%s", (%d,), %d, %d),\n' % c[:4] for c in cps),
       brings,
       wrap_items(['"%s"' % k for k in crescendo(by_div, cps)], "        ") + ",",
       "".join('        "%s": (%s),\n' % (k, ", ".join("(%s, %r)" % r for r in v)) for k, v in comps.items()),
       "{" + wrap_items(["%r: %r" % kv for kv in labels.items()], "                   ").lstrip() + "}",
       ",\n".join("        [" + wrap_items(['"%s"' % k for k in r], "         ").lstrip() + "]" for r in stop_rows(by_div, cps)))
    hostc = klass("GermanOrganProperties", "FlueOrganProperties", "principal 8", hostdoc, FS.toepfer_key(host), False, console)
    hostc = hostc.replace('"""principal 8: ', '"""', 1)
    tail = ("GermanOrganProperties.stop_ranks = [\n%s\n]\nGermanOrganProperties.rank_divisions = %r\n"
            "_de_spread = {0: (-1.5, 1.5), 1: (-0.7, 0.7), 2: (-1.0, 1.0), 3: (-2.4, 2.4)}\n"
            "for _d in range(4):\n"
            "    _rs = [r[0] for r in GermanOrganProperties.stop_ranks if r[1] is not None\n"
            "           and GermanOrganProperties.rank_divisions.get(r[0]) == _d]\n"
            "    _lo, _hi = _de_spread[_d]\n"
            "    for _i, _n in enumerate(_rs):\n"
            "        _x = _lo + (_hi - _lo) * ((_i * 0.618034) %% 1.0)       # (golden-ratio spread: no two adjacent)\n"
            "        GermanOrganProperties.rank_spatial[_n] = (round(_x, 3), 0.12)\n"
            % ("\n".join(rows), divs))
    head = ("%s\n# Piteå's layout (three manuals and pedal, 35 stops, ten couplers, two tremulants, the Schwellwerk\n"
            "# enclosed) with every pipe from J. G. Töpfer's Lehrbuch der Orgelbaukunst, Zweiter Theil (Weimar 1855):\n"
            "# examples/german_organ.json (german_organ_spec.py), notes/german_organ_toepfer.md. Written by\n"
            "# examples/german_organ_classes.py; the tables examples/organ_bake.py's.\n" % BEGIN)
    tl = head + "\n\n".join(classes) + "\n\n" + hostc + "\n\n" + tail + END + "\n"
    sp = ("# THE GERMAN ORGAN (GM 19 bank 42, tonelib.GermanOrganProperties): Piteå's layout as a Töpfer organ, every\n"
          "# stop on his wind at the mouth; every level the physics' (the simulated pipe against the Principal's)\n"
          "GERMAN_CLASSES = {\n%s\n}\n" % "\n".join(specs))
    return tl, sp


def crescendo(by_div, cps):
    rank = lambda k: (0 if any(w in k for w in ("gedackt", "bordun", "subbass", "rohrflote", "quintaton")) else
                      1 if any(w in k for w in ("flote", "flute", "flauto", "piccolo")) else
                      2 if any(w in k for w in ("gamba", "celeste")) else
                      3 if any(w in k for w in ("principal", "oktav")) else
                      4 if any(w in k for w in ("quinte", "terz")) else
                      5 if any(w in k for w in ("mixtur", "scharf", "cornett")) else 6)
    allk = [k for i in range(4) for k in by_div[i]]
    out = sorted(allk, key=lambda k: (rank(k), allk.index(k)))
    at = next(i for i, k in enumerate(out) if rank(k) == 3)
    return out[:at] + [c[0] for c in cps if c[3] == 0] + out[at:]


def stop_rows(by_div, cps):
    return [by_div[0], by_div[1] + ["|", "tremulant"], by_div[2] + ["|", "tremulant II"], by_div[3],
            [c[0] for c in cps if c[2] != 3] + ["|"] + [c[0] for c in cps if c[2] == 3]]


def main():
    tl, sp = build()
    if "--print" in sys.argv:
        print(tl)
        print(sp)
        return
    p = os.path.join(ROOT, "tonelib.py")
    s = open(p, encoding="utf-8").read()
    if BEGIN in s and "--force" not in sys.argv:
        sys.exit("the German organ is in tonelib.py already (its tables may be baked): --force to write over it")
    if BEGIN in s:
        s = s[:s.index(BEGIN)] + s[s.index(END) + len(END) + 1:]
    mark = "# RENAMED RANKS, old -> new"
    assert mark in s
    s = s.replace(mark, tl + "\n\n" + mark, 1)
    open(p, "w", encoding="utf-8").write(s)
    p = os.path.join(HERE, "organ_specs.py")
    s = open(p, encoding="utf-8").read()
    if "GERMAN_CLASSES = {" in s:
        a = s.index("# THE GERMAN ORGAN (GM 19 bank 42")
        s = s[:a] + s[s.index("\n}\n", a) + 3:].lstrip("\n")
    mark = "ORGANS = {\n"
    assert mark in s
    s = s.replace(mark, sp + "\n\n" + mark, 1)
    if '"german": dict(' not in s:
        entry = '''    "german": dict(
        host="GermanOrganProperties", program=19, bank=42,
        classes=GERMAN_CLASSES, builder="Töpfer's",
        reference_class="GermanOrganProperties", reference_rank="principal 8",
        bare="german_bare_tables.json", regulation="german_regulation.json",
        level_keys=(48, 60, 72), pedal_level_keys=(36, 43, 48), pedal_division="Pedal",
        held=(),
        ref_spl=72.0, treble_ascendancy_db=0.0, reg_max_db=12.0,
        reg_max_top_db=12.0, reg_top_hz=4700.0,
        reference_db=-34.641,       # (the Principal where GM 19's principal 8 stands)
        balance_db={},
    ),
'''
        a = s.index("\n}\n", s.index('"saintguilhem": dict('))
        s = s[:a + 1] + entry + s[a + 1:]
    open(p, "w", encoding="utf-8").write(s)
    print("written: tonelib.py (GermanOrganProperties and its classes), examples/organ_specs.py")


if __name__ == "__main__":
    main()
