#!/usr/bin/env python3
"""Do the pianos' (and electric guitars') knobs move the native voice as the
Python reference does?

    python3 examples/piano_knobs_check.py

For each piano voice (GM 0-3 and the variations whose classes are their
own) and each knob it has (piano_knobs.knobs_of), at three settings across
the knob's range: the class made by piano_knobs.piano_class, exported as
the engine exports a class (A), against the plain class exported and moved
in place by the engine's nv_voicing_apply (B) -- the knobs the engine says
the class has the same as Python's, and for notes across the keyboard and
the velocities, the note's setup (nv_voice_init: VoiceSnap and VoiceNote)
byte for byte the same, and each harmonic's volume the same. Then what the
knob does: the spectrum's centroid against the plain class's (brightness,
averaged over the notes), or the unison strings' spread. Exit status: the
count of failures.
"""
import ctypes
import math
import os
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)

import native as N          # noqa: E402
import patch_map as PM      # noqa: E402
import piano_knobs as PK    # noqa: E402

RANGE = {PK.HAMMER: (-1.0, 0.0, 1.0), PK.WEAR: (0.3, 1.0, 2.5), PK.STRIKE: (0.1, None, 0.18),
         PK.UNISON: (0.0, 0.5, 2.5), PK.LID: (-6.0, None, 2.5), PK.BOARD: (0.5, 0.8, 1.8),
         PK.PICKUP: (0.6, 1.3, 1.8), PK.TINE: (0.0, 0.3, 1.2), PK.GAP: (0.5, 1.5, 2.5),
         PK.SWING: (0.4, 1.4, 2.2), PK.TONEBAR: (0.2, 2.0, 3.5), PK.REED: (0.0, 0.25, 1.0),
         PK.PICK: (0.05, None, 0.3), PK.STRINGS: (0.4, 2.0, 5.0), PK.TONE: (0.004, 0.1, 0.5),
         PK.PLUCK: (0.05, None, 0.2), PK.DAMPER: (0.3, 2.0, 5.0), PK.BODY: (0.6, 1.3, 1.6),
         PK.BOW: (-0.8, 0.3, 0.6), PK.PLAYERS: (1.0, 3.0, 16.0), PK.SPREAD: (-20.0, 4.0, 14.0),
         PK.VIBRATO: (0.25, 0.5, 3.0), PK.BUZZ: (-1.0, 0.4, 1.0), PK.CUP: (0.8, 1.15, 1.3),
         PK.BELL: (0.75, 1.1, 1.35), PK.BORE: (0.9, 1.02, 1.1), PK.CUP_WIDTH: (0.9, 1.05, 1.1),
         PK.THROAT: (0.85, 1.1, 1.25), PK.SHAPE: (-0.5, 0.3, 1.0), PK.LAY: (0.85, 1.07, 1.15),
         PK.BAFFLE: (-4.0, 1.0, 2.0), PK.JET: (-0.5, 0.5, 1.5), PK.AIR: (-12.0, 6.0, 15.0),
         PK.TUNE: (0.84, 1.06, 1.19), PK.MUFFLE: (0.5, 2.5, 4.0), PK.STICK: (-12.0, 6.0, 12.0),
         PK.WIRES: (-30.0, -6.0, 6.0), PK.TIP: (-4.0, 2.0, 4.0), PK.RING: (0.5, 1.5, 2.0),
         PK.CLOSED: (0.5, 1.7, 3.0), PK.MALLET: (0.2, 0.5, 2.0), PK.RESONATOR: (-20.0, -6.0, 6.0),
         PK.MOTOR: (0.2, 1.6, 2.4), PK.MUSETTE: (0.0, 0.5, 2.0), PK.CASE: (0.3, 0.7, 1.5),
         PK.HANDS: (0.6, 1.3, 1.6), PK.OCTAVE: (-24.0, -6.0, 9.0),
         PK.POINT: (0.4, 0.7, 2.5), PK.SYMPATHETIC: (-24.0, -6.0, 12.0), PK.JAWARI: (0.0, 0.5, 2.0), PK.ACTION: (-24.0, -6.0, 12.0),
         PK.PIN: (-18.0, -6.0, 12.0), PK.TOOTH: (-24.0, 6.0, 18.0), PK.THUMB: (-18.0, -6.0, 12.0),
         PK.RESERVOIR: (0.25, 0.6, 4.0), PK.TREMOLO: (0.6, 1.3, 1.8), PK.METAPHONE: (0.4, 0.8, 2.5),
         PK.VOWEL: (-4.0, -2.0, -1.0, 1.0, 2.0, 4.0), PK.CANE: (-0.5, -0.2, 0.5), PK.HOLES: (0.75, 1.2, 1.6),
         PK.PHONATION: (-1.0, 0.3, 0.8), PK.FORMANT: (-15.0, -6.0, 6.0),
         PK.WIND: (0.125, 2.5, 8.0), PK.GROOVE: (0.5, 0.6, 3.0),
         PK.STRIKE_TOP: (0.6, 1.25, 1.6)}      # (the top hammers' point: 1/17 to 1/6.5 of the grand's C8 string)
# (an orchestra hit's sections: each one's level, dB; the timpani and cymbal off)
RANGE.update({i: (-12.0, -3.0, 6.0) for i in range(PK.SEC1, PK.CYMBAL + 1)})
RANGE.update({PK.TIMP_ON: (0.0,), PK.CYMBAL_ON: (0.0,)})


def settings(i, v0):
    """Three settings of knob i around v0 (absolute values)."""
    out = []
    for x in RANGE[i]:
        if x is None:
            continue
        if i == PK.HAMMER:
            out.append(v0 + x + 0.25)
        elif i in (PK.BOW, PK.SPREAD, PK.BUZZ, PK.SHAPE, PK.BAFFLE, PK.JET, PK.AIR, PK.STICK, PK.WIRES, PK.TIP, PK.RESONATOR, PK.OCTAVE, PK.PHONATION, PK.FORMANT, PK.SYMPATHETIC, PK.ACTION, PK.PIN, PK.TOOTH, PK.THUMB, PK.VOWEL, PK.CANE) + tuple(range(PK.SEC1, PK.CYMBAL + 1)):     # (SHAPE's first under 0 and last over 1: the clamp)     # (offsets; SPREAD's first under 0: the floor)
            out.append(v0 + x)
        elif i == PK.PLAYERS:               # (players, absolute: a soloist to a full section)
            out.append(x)
        elif i in (PK.STRIKE, PK.LID, PK.TINE, PK.REED, PK.PICK, PK.PLUCK):
            out.append(x)
        else:
            out.append(v0 * x)
    return out


def main():
    d = N.lib()
    if d is None:
        print("native: no library")
        return 1
    NC = None
    D7 = ctypes.c_double * PK.N_KNOBS
    # (nv_vkmask is 128 bits: across ctypes as two words, low first -- the _w entries)
    W2 = ctypes.c_uint64 * 2
    for f in ("nv_voicing_knobs_w", "nv_voicing_apply_w", "nv_voicing_apply_organ_w"):
        getattr(d, f).restype = None
        getattr(d, f).argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p]

    # (the engine's classes and organs are of the compact layout -- native.py's
    # wire_struct: Python's whole struct is handed over as its twin; a change
    # the engine makes is made on the twin, the tables it takes for itself in
    # an arena of this check's own (dropped after), and read back whole)
    d.nv_own_new.restype = ctypes.c_void_p
    d.nv_own_use.argtypes = d.nv_own_free.argtypes = [ctypes.c_void_p]

    def knobs_of(cls_p, v0):
        w = W2()
        d.nv_voicing_knobs_w(ctypes.byref(N.wire_of(cls_p._obj)), v0, w)
        return w[0] | w[1] << 64

    def words(mask):
        return W2(mask & (2 ** 64 - 1), mask >> 64)

    def changed(p, call):
        k = p._obj                          # (ctypes.byref's object)
        a = d.nv_own_new()
        d.nv_own_use(a)
        call(ctypes.byref(N.wire_of(k)))
        N.wire_back(k)
        d.nv_own_use(None)
        d.nv_own_free(a)

    def apply(cls_p, t, mask):
        changed(cls_p, lambda w: d.nv_voicing_apply_w(w, t, words(mask)))

    def apply_organ(o_p, t, mask):
        changed(o_p, lambda w: d.nv_voicing_apply_organ_w(w, t, words(mask)))
    d.nv_noteclass_size.restype = ctypes.c_size_t
    d.nv_harmonic_decay.restype = ctypes.c_double
    # (the pianos and electric pianos, GM 0-5; the acoustic guitars, 24-25; the electric guitars and basses,
    # 26-37; the bowed strings, 40-44, 48-49 and the solo fiddle, 110; the brass, 56-61 -- and a section's
    # other keys' classes, a brass part's other instruments and the blends across their breaks)
    GM = list(range(8)) + list(range(24, 38)) + [40, 41, 42, 43, 44, 48, 49, 110] + list(range(56, 62)) + list(range(64, 68)) + list(range(72, 80))
    # (the mallets: celesta to tubular bells, timpani, the gamelan's and crotales, steelpan)
    GM += list(range(8, 15)) + [47, 112, 114]
    # (the tines: the music box among the mallets' programs above, the kalimba)
    GM += [108]
    # (the harmonium: its chest's knobs, on its organ)
    GM += [20]
    # (the pipe organ: its chests' knobs, on its organ)
    GM += [19]
    # (the tonewheel organs: their contacts, leakage, filters and percussion, on the organ)
    GM += [16, 17, 18]
    # (the bagpipe and the shanai: the woodwind card's REED, AIR, the bagpipe's drones)
    GM += [109, 111]
    # (the agogo and woodblock, a stick's MALLET and RING; the taiko, a stroke's RING and STICK)
    GM += [113, 115, 116]
    # (the woodwinds: oboe, English horn, bassoon, clarinet)
    GM += [68, 69, 70, 71]
    # (the free reeds: the accordion, the harmonica, the bandoneon)
    GM += [21, 22, 23]
    # (the choir: Choir Aahs, Voice Oohs)
    GM += [52, 53]
    # (the plucked strings: dulcimer, acoustic bass, pizzicato, harp, sitar, banjo, shamisen, koto)
    GM += [15, 32, 45, 46, 104, 105, 106, 107]
    # (the orchestra hit: its sections' levels on its organ, its timpani and cymbal on the class)
    GM += [55]
    voices = [(p, PM.property_class_for_note(p, 60)) for p in GM]
    for p, k in ((48, 36), (48, 48), (49, 36), (44, 40), (56, 36), (56, 48), (57, 30), (60, 30),
                 (61, 30), (61, 40), (61, 50), (61, 58), (61, 80), (73, 40), (73, 56)):
        voices.append(((p, k), PM.property_class_for_note(p, k)))
    # (THE DRUMS: every key's class of Standard, Room, Power, Jazz and Brush --
    # the kit's knobs each key's family takes, native.drum_family)
    import percussion_map as PCM
    # (...and the maps' own sets, a map's set its own classes: percussion_map.KITS past 127)
    for kit in [0, 8, 16, 32, 40] + [PCM.kit_for_program(k) for k in sorted(k for k in PCM.KITS if k >= 128)]:
        for key in range(27, 88):
            got = PCM.percussion_for_note(key, kit)
            if got is not None and PK._drum(got[1]):
                voices.append((("kit", kit, key), got[1]))
    voices = [(p, c) for p, c in voices if PK.knobs_of(c)]
    voices = [(p, c) for j, (p, c) in enumerate(voices) if c not in [c_ for _, c_ in voices[:j]]]
    # (the variations with classes of their own: Honky-tonk 2 and the like)
    seen = {c for _, c in voices}
    for (p, v), _ in sorted(PM.VARIATIONS.items(), key=lambda kv: kv[0]) if hasattr(PM, 'VARIATIONS') else ():
        if not (p <= 7 or 8 <= p <= 14 or 21 <= p <= 23 or p in (16, 17, 18, 19, 20, 109, 111, 113, 115, 116, 52, 53, 15, 32, 45, 46, 104, 105, 106, 107, 108) or 68 <= p <= 71 or p in (47, 112, 114, 55) or 24 <= p <= 37 or 40 <= p <= 49 or 56 <= p <= 61 or 64 <= p <= 67 or 72 <= p <= 79) or v >= 4096:
            continue
        try:
            c = PM.variation_class(p, v)
        except Exception:
            continue
        c = c(60) if callable(c) and not isinstance(c, type) else c
        if isinstance(c, type) and c not in seen and PK.knobs_of(c):
            seen.add(c)
            voices.append(((p, v), c))
    bad, asked = 0, 0
    # (the VOICE card's millimetres for the Rhodes' GAP: uiapi's RHODES_POLE_MM, the class's unit)
    import re
    import tonelib as T
    src = open(os.path.join(HERE, "native", "uiapi.cpp")).read()
    mm = float(re.search(r"RHODES_POLE_MM = ([0-9.]+);", src).group(1))
    if abs(mm - T.RhodesProperties.pole_halfwidth_mm) > 1e-9:
        print("uiapi RHODES_POLE_MM %g, the class's %g" % (mm, T.RhodesProperties.pole_halfwidth_mm))
        bad += 1
    notes = [(33, 40), (33, 110), (60, 64), (72, 100), (88, 30), (100, 120)]
    for who, base in voices:
        have = PK.knobs_of(base)
        nb = N.note_class(base)
        if nb is None:
            print(who, base.__name__, "not the engine's")
            bad += 1
            continue
        if NC is None:
            NC = type(nb)
            if ctypes.sizeof(N.wire_struct(NC)) != d.nv_noteclass_size():
                print("NoteClass size: ctypes %d, engine %d" % (ctypes.sizeof(N.wire_struct(NC)), d.nv_noteclass_size()))
                return 1
        v0 = D7()
        m = knobs_of(ctypes.byref(nb), v0)
        mp = sum(1 << i for i in have)
        if m != mp or any(abs(v0[i] - have[i]) > 1e-12 for i in have):
            print(who, base.__name__, "knobs: engine %s %s, Python %s %s" % (bin(m), list(v0), bin(mp), have))
            bad += 1
        line = []
        for i in sorted(have):
            for val in settings(i, have[i]):
                t, mask = PK.transforms(base, {i: val})
                sub = PK.piano_class(base, t, mask)
                na = N.note_class(sub)
                nbm = NC.from_buffer_copy(nb)
                apply(ctypes.byref(nbm), D7(*t), mask)
                moved, bright = 0.0, []
                if i == PK.AIR:
                    # (the breath lives on the class, not the note: its wash and its
                    # tables, the engine's moved copy against the Python class's export)
                    fa = [na.sustain_jitter, na.init.sustain_jitter] + list(na.bn_db[:na.n_bn]) + \
                         [x for x in na.bn_low[:na.n_bn] if x == x]
                    fb = [nbm.sustain_jitter, nbm.init.sustain_jitter] + list(nbm.bn_db[:nbm.n_bn]) + \
                         [x for x in nbm.bn_low[:nbm.n_bn] if x == x]
                    asked += 1
                    if fa != fb:
                        bad += 1
                        print(who, base.__name__, "air %.4g: the breath differs" % val, fa[:4], fb[:4])
                if i in (PK.PIN, PK.THUMB):
                    # (the pin's snap, the thumb's click: their level lives on the class)
                    fa = [na.n_strike, na.strike_cal_db, na.strike_vel_power]
                    fb = [nbm.n_strike, nbm.strike_cal_db, nbm.strike_vel_power]
                    asked += 1
                    if fa != fb:
                        bad += 1
                        print(who, base.__name__, "pin/thumb %.4g: the snap differs" % val, fa, fb)
                    else:
                        line.append("snap %.4g: %.1f dB" % (val, na.strike_cal_db))
                if i == PK.ACTION:
                    # (the key-up's knock lives on the class)
                    fa = [na.chiff_volume, na.init.chiff_volume, na.n_click, na.click_db]
                    fb = [nbm.chiff_volume, nbm.init.chiff_volume, nbm.n_click, nbm.click_db]
                    asked += 1
                    if fa != fb:
                        bad += 1
                        print(who, base.__name__, "action %.4g: the mechanism differs" % val, fa, fb)
                    else:
                        line.append("action %.4g: key-up %.1f dB" % (val, na.click_db))
                if i == PK.SYMPATHETIC:
                    # (the strings nobody plucks live on the class: their drive and
                    # levels, the engine's moved copy against the Python class's export)
                    fa = [na.sym_kind, na.sym_n, na.sym_g] + list(na.sym_d[:na.sym_n])
                    fb = [nbm.sym_kind, nbm.sym_n, nbm.sym_g] + list(nbm.sym_d[:nbm.sym_n])
                    asked += 1
                    if fa != fb:
                        bad += 1
                        print(who, base.__name__, "sympathetic %.4g: the strings differ" % val, fa[:5], fb[:5])
                    else:
                        line.append("sympathetic %.4g: drive %.4g" % (val, na.sym_g))
                if PK._harmonium(base):
                    # (a harmonium's chest: its organ's copy moved as nv_voice_organ
                    # moves it, against the Python class's export -- the whole spec)
                    OS = type(N.organ(base))
                    oc = OS.from_buffer_copy(OS.from_address(nb.organ))
                    apply_organ(ctypes.byref(oc), D7(*t),
                                             mask & (1 << PK.RESERVOIR | 1 << PK.TREMOLO | 1 << PK.METAPHONE))
                    oa = OS.from_buffer_copy(OS.from_address(na.organ))
                    oa.family = oc.family
                    for j in range(oc.n_pipe):
                        oa.pipe[j].tmpl.bore_norm = oc.pipe[j].tmpl.bore_norm
                    asked += 1
                    if bytes(oc) != bytes(oa):
                        bad += 1
                        bc_, ba_ = bytes(oc), bytes(oa)
                        diff = [f for f, _ in OS._fields_
                                if bc_[getattr(OS, f).offset:getattr(OS, f).offset + getattr(OS, f).size]
                                != ba_[getattr(OS, f).offset:getattr(OS, f).offset + getattr(OS, f).size]]
                        print(who, base.__name__, PK.NAMES[i], "%.4g" % val, "the harmonium's organ differs:", diff)
                    else:
                        line.append("%s %.4g: chest %.4g m3, tremolo %.4g Hz, metaphone %.4g Hz" % (
                            PK.NAMES[i], val, oc.hw_vres, oc.htrem_hz, oc.meta_hz))
                if PK._pipe_organ(base):
                    # (a pipe organ's chests: its organ's copy moved as nv_voice_organ
                    # moves it, against the Python class's export -- the whole spec)
                    OS = type(N.organ(base))
                    oc = OS.from_buffer_copy(OS.from_address(nb.organ))
                    apply_organ(ctypes.byref(oc), D7(*t),
                                             mask & (1 << PK.WIND | 1 << PK.GROOVE | 1 << PK.VIBRATO | 1 << PK.TREMOLO))
                    oa = OS.from_buffer_copy(OS.from_address(na.organ))
                    oa.family = oc.family
                    for j in range(oc.n_pipe):
                        oa.pipe[j].tmpl.bore_norm = oc.pipe[j].tmpl.bore_norm
                    asked += 1
                    if bytes(oc) != bytes(oa):
                        bad += 1
                        bc_, ba_ = bytes(oc), bytes(oa)
                        diff = [f for f, _ in OS._fields_
                                if bc_[getattr(OS, f).offset:getattr(OS, f).offset + getattr(OS, f).size]
                                != ba_[getattr(OS, f).offset:getattr(OS, f).offset + getattr(OS, f).size]]
                        print(who, base.__name__, PK.NAMES[i], "%.4g" % val, "the pipe organ's organ differs:", diff)
                    else:
                        line.append("%s %.4g: wind x%.3g, sag %.4g, groove %.3g, valve %.4g, vent %.4g" % (
                            PK.NAMES[i], val, oc.wsc, oc.sag_per_unit, oc.groove_margin, oc.v_q0, oc.v_vent))
                if PK._hit(base):
                    # (an orchestra hit: its ranks' levels on the organ's copy, as
                    # nv_voice_organ moves them; its timpani and cymbal on the class)
                    OS = type(N.organ(base))
                    oc = OS.from_buffer_copy(OS.from_address(nb.organ))
                    apply_organ(ctypes.byref(oc), D7(*t), mask & sum(1 << (PK.SEC1 + j) for j in range(PK.NSEC)))
                    oa = OS.from_buffer_copy(OS.from_address(na.organ))
                    oa.family = oc.family
                    for j in range(oc.n_pipe):
                        oa.pipe[j].tmpl.bore_norm = oc.pipe[j].tmpl.bore_norm
                    asked += 1
                    if bytes(oc) != bytes(oa):
                        bad += 1
                        bc_, ba_ = bytes(oc), bytes(oa)
                        diff = [f for f, _ in OS._fields_
                                if bc_[getattr(OS, f).offset:getattr(OS, f).offset + getattr(OS, f).size]
                                != ba_[getattr(OS, f).offset:getattr(OS, f).offset + getattr(OS, f).size]]
                        print(who, base.__name__, PK.NAMES[i], "%.4g" % val, "the hit's organ differs:", diff)

                    def lay(k):
                        return ([k.sl_on, k.sl_idx, k.sl_nm, k.sl_db, k.sl_rise, k.sl_dbs, k.sl_lo, k.sl_hi, bool(k.sl),
                                 k.n_layer] + [x for l in range(32) for x in list(k.lay_hz[l]) + list(k.lay_db[l])]
                                + list(k.lay_n) + list(k.lay_rise) + list(k.lay_dbs) + list(k.lay_len))
                    asked += 1
                    if lay(na) != lay(nbm):
                        bad += 1
                        print(who, base.__name__, PK.NAMES[i], "%.4g" % val, "the timpani or cymbal differ",
                              lay(na)[:10], lay(nbm)[:10])
                    else:
                        line.append("%s %.4g: ranks %s, timpani %s dB, cymbal %s" % (
                            PK.NAMES[i], val, ",".join("%.3g" % oc.rank[j].gain for j in range(oc.n_rank)),
                            "%.3g" % nbm.sl_db if nbm.sl_on else "off",
                            "%.3g dB" % nbm.lay_db[0][0] if nbm.n_layer else "off"))
                if PK._tonewheel(base):
                    # (a tonewheel's contacts, leakage and percussion pipes: its organ's
                    # copy moved as nv_voice_organ moves it, against Python's export)
                    OS = type(N.organ(base))
                    oc = OS.from_buffer_copy(OS.from_address(nb.organ))
                    apply_organ(ctypes.byref(oc), D7(*t),
                                             mask & (1 << PK.ACTION | 1 << PK.SYMPATHETIC | 1 << PK.CANE | 1 << PK.RING))
                    oa = OS.from_buffer_copy(OS.from_address(na.organ))
                    oa.family = oc.family
                    for j in range(oc.n_pipe):
                        oa.pipe[j].tmpl.bore_norm = oc.pipe[j].tmpl.bore_norm
                    asked += 1
                    if bytes(oc) != bytes(oa):
                        bad += 1
                        bc_, ba_ = bytes(oc), bytes(oa)
                        diff = [f for f, _ in OS._fields_
                                if bc_[getattr(OS, f).offset:getattr(OS, f).offset + getattr(OS, f).size]
                                != ba_[getattr(OS, f).offset:getattr(OS, f).offset + getattr(OS, f).size]]
                        print(who, base.__name__, PK.NAMES[i], "%.4g" % val, "the tonewheel's organ differs:", diff)
                    else:
                        line.append("%s %.4g: click %.4g dB, leak %.4g dB" % (PK.NAMES[i], val, oc.cn_db[0], oc.leak_db))
                if PK._harpsi(base):
                    # (a harpsichord's other ranks: the organ's pipes, moved on a
                    # copy as nv_voice_variant moves them, against Python's)
                    OS = type(N.organ(base))
                    oc = OS.from_buffer_copy(OS.from_address(nb.organ))
                    apply_organ(ctypes.byref(oc), D7(*t), mask & (1 << PK.PLUCK | 1 << PK.DAMPER))
                    oa = OS.from_buffer_copy(OS.from_address(na.organ))
                    # (not compared: the organ's family, the plain one's in the
                    # engine -- the same instrument's wind and grouping -- and
                    # each pipe's cached bore_norm, which nv_voice_init makes
                    # again from the pipe's own values: its notes compared below)
                    oa.family = oc.family
                    for j in range(oc.n_pipe):
                        oa.pipe[j].tmpl.bore_norm = oc.pipe[j].tmpl.bore_norm
                    for j in range(oc.n_pipe):
                        for key, vel in notes:
                            f = 440.0 * 2 ** ((key - 69) / 12.0)
                            got = []
                            for o_ in (oc, OS.from_address(na.organ)):
                                s_, n_ = N.VoiceSnap(), N.VoiceNote()
                                c_ = N.VoiceInit.from_buffer_copy(o_.pipe[j].init)
                                tm_ = N.VoiceSnap.from_buffer_copy(o_.pipe[j].tmpl)
                                N.nv_voice_init(c_, tm_, f, 0.0, vel / 127.0, 1.0, 0.0, None, s_, n_)
                                got.append((bytes(s_), bytes(n_)))
                            asked += 1
                            if got[0] != got[1]:
                                bad += 1
                                print(who, base.__name__, PK.NAMES[i], "%.4g" % val, "rank pipe", j, "key", key,
                                      "differs")
                    asked += 1
                    if bytes(oc) != bytes(oa):
                        bad += 1
                        bc_, ba_ = bytes(oc), bytes(oa)
                        diff = [f for f, _ in OS._fields_
                                if bc_[getattr(OS, f).offset:getattr(OS, f).offset + getattr(OS, f).size]
                                != ba_[getattr(OS, f).offset:getattr(OS, f).offset + getattr(OS, f).size]]
                        print(who, base.__name__, PK.NAMES[i], "%.4g" % val, "the ranks' organ differs:", diff,
                              [(oc.pipe[j].tmpl.strike_point, oa.pipe[j].tmpl.strike_point) for j in range(oc.n_pipe)])
                    if i == PK.DAMPER:
                        line.append("damper %.4g: ranks' release %s s" % (val, ", ".join(
                            "%.4g" % oc.pipe[j].release_valve_time for j in range(oc.n_pipe))))
                for key, vel in notes:
                    f = 440.0 * 2 ** ((key - 69) / 12.0)
                    out = []
                    for k in (na, nbm, nb):
                        s, o = N.VoiceSnap(), N.VoiceNote()
                        c = N.VoiceInit.from_buffer_copy(k.init)
                        c.detune_lo, c.detune_hi = k.detune_lo, k.detune_hi
                        tm = N.VoiceSnap.from_buffer_copy(k.tmpl)
                        N.nv_voice_init(c, tm, f, 0.0, vel / 127.0, 1.0, 0.0, None, s, o)
                        vols = [d.nv_harmonic_volume(ctypes.byref(s), h) for h in range(1, 41)]
                        out.append((bytes(s), bytes(o), vols))
                    asked += 1
                    if out[0][0] != out[1][0] or out[0][1] != out[1][1] or out[0][2] != out[1][2]:
                        bad += 1
                        print(who, base.__name__, PK.NAMES[i], "%.4g" % val, "key", key, "vel", vel,
                              "differs:", "snap" if out[0][0] != out[1][0] else "",
                              "note" if out[0][1] != out[1][1] else "",
                              "volumes" if out[0][2] != out[1][2] else "")
                    def cent(v):        # (the spectrum's centroid, in harmonics, power-weighted)
                        e = sum(x * x for x in v)
                        return sum((h + 1) * x * x for h, x in enumerate(v)) / e if e > 0 else 0.0
                    ca, cb = cent(out[0][2]), cent(out[2][2])
                    if i == PK.STRINGS:     # (the strings' loss: harmonic 8's decay rate against the plain's)
                        sa, sb = (N.VoiceSnap.from_buffer_copy(out[j][0]) for j in (0, 2))
                        ra, rb = d.nv_harmonic_decay(ctypes.byref(sa), 8), d.nv_harmonic_decay(ctypes.byref(sb), 8)
                        if rb > 0:
                            bright.append(100.0 * (ra / rb - 1.0))
                    elif cb > 0:
                        bright.append(100.0 * (ca / cb - 1.0))
                    if i == PK.UNISON:      # (the spread is the strings' draws, not the volumes)
                        sa = N.VoiceSnap.from_buffer_copy(out[0][0])
                        moved = max(moved, abs(sa.note_detune_cents[1] - sa.note_detune_cents[0]))
                if i == PK.UNISON:
                    line.append("%s %.3g: strings up to %.2f c apart" % (PK.NAMES[i], val, moved))
                else:
                    line.append("%s %.4g: %s %+.0f%%" % (PK.NAMES[i], val, "h8 decay" if i == PK.STRINGS else "brightness",
                                                      sum(bright) / max(1, len(bright))))
        print(who, base.__name__, "|", "; ".join(line))
    print("%d notes compared, %d failed" % (asked, bad))
    return bad


if __name__ == '__main__':
    sys.exit(main())
