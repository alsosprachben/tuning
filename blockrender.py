#!/usr/bin/env python3
"""Fast block/phasor renderer (an alternative to midi.py).

Reuses tonelib/tunelib for every physical-model parameter (harmonic_volume,
inharmonic stretch, HRTF gains, decay/aftersound, unison detuning, chiff, the
drawn-stop gate + swell shutter) and the static hybrid/stretch tuning table,
computed once in Python, then synthesises with a compiled phasor kernel
(synthkernel.c) instead of the per-sample loop -- ~40x faster end to end.

Covers all sustained/decaying voices: piano (two-stage decay + unison "dance" +
strike comb + inharmonicity), flue/reed organ (drawn stops + swell), pipes /
strings / brass (attack + sustain chiff, decay-to-sustain bloom). Each partial is
a constant-frequency phasor; the decay envelope, gate/swell and chiff modulate
its amplitude.

WHAT ACTUALLY DIFFERS FROM THE REFERENCE. This used to list three omissions --
the piano's tension-bend attack transient, per-note pitch/timing jitter, and the
~0.06 ms onset ITD -- and all three have since been implemented here (_TB, em.jitter_scale
and attack_jitter, _DL). The list outlived the omissions, which is worse than no
list: it invited the assumption that a measured difference was one of them.

The one structural difference left is the synthesis model. Both sides compute
every physical parameter from the same tonelib code; this renderer then holds
each partial at a constant frequency within a block and modulates its
amplitude, where the reference evaluates the partial per sample.

Read that as "within a block", because the exceptions now matter more than the
rule: vibrato, the tension-bend attack and a moving pitch wheel all move a
partial's frequency, and all three are integrated by the kernel rather than
approximated -- the wheel via `bend_blocks`, which costs two kernel rows per
channel and not two per partial, because a bend is a RATIO and the partial's
own frequency factors out of the accumulated phase. What is left is that a
block boundary is where a continuous change is sampled, so small
phase-sensitive differences follow from the block size.

(This paragraph said flatly "holds each partial at a CONSTANT frequency" for
longer than it was true, four lines under a warning about exactly that. See
midi.md, which was written because of it.)

WHAT CONTROLS IT READS: thirty-five CCs -- 1, 5, 6, 7, 10, 11, 38, 64-67,
71-78, 84, 91, 93, 96-101, 120, 121, 123-127 -- with RPN 0/0 to 0/5, GS's
sound NRPNs 01 xx, plus
program change, both aftertouches, the pitch wheel and SysEx (GM System On,
GM2 Scale/Octave Tuning, Master Volume, Fine and Coarse Tuning). The pedals are
here and not only in live.py. Until the RPNs arrived this list claimed GM
System On, which nothing in this file read.
CC91 is here and NOT in live.py, because a reverb send offline is a distance
from the microphone and needs no new DSP; live it would be a convolver on the
audio thread. Seeing the whole file first is this renderer's advantage and is
why the damper, sostenuto and una corda are decided at a note's onset from
events that have not happened yet. midi.md is the full surface.

Measured, matched (both at the same TUNING_MASTER_DB, band error weighted by
the energy each band carries): a bowed string SECTION agrees to 0.03 dB, peak
+0.18 dB. Two cautions for anyone repeating that measurement, both of which
produced confident wrong answers here: the master gain is read from the
environment by BOTH renderers (tonelib.master_gain), so an unset variable on one
side is a flat offset that looks like a model difference; and an unweighted RMS
over octave bands lets a near-silent octave dominate -- the same section reads
14.7 dB that way. Verify by spectrum, weighted, not by byte-diff.

Usage: python3 blockrender.py IN.mid OUT.wav [tuner] [a=432|c=256]
"""
import sys, os, time, ctypes, subprocess, wave, math, re, cmath
import toolchain as _TC
import numpy as np, mido
import bisect as _bisect
import mts as _MTS
import noisegen as _NG

# THE TUBE IS USED WHERE IT HAS INFORMATION, and not where it does not.
#
# Velars and labials: yes. A velar's burst is set by a long front cavity cut
# out of the following vowel's own tract, and that cavity's length is what the
# vowel's formants are largely about -- so the fit constrains it, and the peak
# runs 2835 Hz before /i/ down to 676 before /u/ with no rule for it. A labial
# has no front cavity at all, which is a fact about anatomy and needs no fit.
#
# Alveolars: NO, they keep their measured band. Three formants cannot
# determine a 44-section tube; the fit is regularised toward the neutral tube,
# which is a choice rather than a measurement. It recovers /u/'s lip rounding
# because rounding MOVES FORMANTS, and says nothing reliable about the 2.5 cm
# in front of an alveolar closure because that geometry barely touches F1-F3.
# Asked anyway, it puts the /t/ resonance at 7581 Hz before /i/ against a
# measured 4000, and no source band then leaves /t/ bright and /k/ dark at the
# same time. A measured 3800 is better knowledge than a fitted 7581.
_STOPS = frozenset('kgpb')
_SHAPE_N = 512
_SHAPE_CACHE = {}


def _stop_shape(consonant, vowel):
    """(freqs, gains) for a stop released before `vowel`, from the tube.

    Only the STOPS. A fricative is held turbulence at the constriction with a
    measured band of its own, and /s/ at 6200 Hz is better known than anything
    this would predict for it; a stop burst is a transient whose spectrum is
    the front cavity's, and that is exactly what the tube gives.
    """
    if consonant not in _STOPS:
        return None
    key = (consonant, vowel)
    if key in _SHAPE_CACHE:
        return _SHAPE_CACHE[key]
    try:
        import vocaltube as _VT
        import vowels as _W
        place = _W.PLACE.get(consonant)
        coeffs = _VT.SHAPES.get(vowel)
        if place is None or coeffs is None:
            _SHAPE_CACHE[key] = None
            return None
        f = np.linspace(0.0, 11025.0, _SHAPE_N)
        g = _VT.burst(np.asarray(coeffs, float), place, f)
        g = g / max(float(g.max()), 1e-12)
        _SHAPE_CACHE[key] = (f, g)
    except Exception:
        _SHAPE_CACHE[key] = None
    return _SHAPE_CACHE[key]
CONSONANT_GAIN = float(os.environ.get('TUNING_CONSONANT_GAIN', '0.0175'))
# The rhythmic unit the nominal consonant widths were chosen against:
# a syllable rate of about 3.3/s, which is ordinary speech.
# How far apart a section's singers release a consonant, as a standard
# deviation in seconds. A choir does NOT release together -- getting a /t/
# together is one of the hardest things a chorus master asks for, and even a
# good chorus spreads over tens of milliseconds. Modelled normal rather than
# uniform: most of them near the beat with a tail of late ones, which is what
# a conductor is actually fighting.
CONSONANT_SCATTER = float(os.environ.get('TUNING_CONSONANT_SCATTER', '0.015'))
CONSONANT_REF = float(os.environ.get('TUNING_CONSONANT_REF', '0.30'))
_CONS = os.environ.get('TUNING_CONSONANTS', '1') != '0'
import tonelib as T, midilib, vowels as _VOW
import chorus as _CHR
import mf104 as _MFD
import gsdelay as _GSD
import gsefx as _GSX
import ctrlmatrix as _CMX
import gsrx as _GSRX
import damper as _DMP

# Mirrors RAND_GRAN in synthkernel.c: the chiff phase is redrawn at this many
# times the partial's frequency per second, which at 100000 is every sample --
# a white wash. See chiff_bandwidth.
RAND_GRAN = 100000.0
# live builds its templates PLAIN of the Hammond scanner and applies the
# selector per note at the stamp (scanner.apply), so a switch moved mid-
# performance takes the next keys without a template per position
SCANNER_OFF = False
from patch_map import property_class_for_program, property_class_for_note, program_trim
from patch_map import VariationProgram, VARIATIONS, layers_of, layer_class
from brass_fingering import cents_offset as brass_cents, INSTRUMENTS as BRASS_KIND
from percussion_map import (percussion_for_note, choke_group, rasp_strokes,
                            GM_PERCUSSION_CHANNEL, DrumProgram, is_drum, kit_for_program,
                            key_layers, KITS, kit_in_map)

# SR is the engine's sample rate. It used to be hardcoded here AND as six literal
# 44100s inside the kernel, so it could not actually be changed; the kernel now
# takes it as a parameter. Offline rendering stays at 44100 (the whole corpus is
# rendered there); a live front end sets it to match the audio device -- PipeWire
# on this machine runs the graph at 48000, and resampling in the path is both
# latency and a filter we did not choose.
SR = 44100
TAU = 0.015; BLK = 512
# How long after its note-off a note still counts as sounding, for deciding
# whether a channel's fader moves under it (prepare, THE CHANNEL FADER): its
# release, a pedal's tail, a ring.
FADER_TAIL = 2.0
# A channel is mt32mux-STAMPED (its CC7 a snapshot for the next note, not a
# fader) when this share of its notes has a CC7 at most STAMP_S before it.
STAMPED_SHARE = 0.9
STAMP_S = 0.005


def set_sample_rate(sr):
    """Set the engine sample rate. Call before prepare(); everything downstream
    (note-on/off sample indices, fades, the kernel's own time base) reads it."""
    global SR
    SR = int(sr)
HERE = os.path.dirname(os.path.abspath(__file__)); LIB = os.path.join(HERE, "libsynth.so")

# what reflection_terms and hrtf_at read of a voice besides their arguments
# (tonelib: reflection_terms, image_sources, surface_reflection,
# directivity_gain, off_axis_angle, air_absorption_db_per_m, hrtf_at). A new
# attribute read there must be added here, or prepare's memo goes stale:
# examples/prepcheck.py compares the table with the memo against without.
_REFL_ATTRS = ('radiation_distance', 'directivity_radius', 'directivity_floor',
               'directivity_axis_deg', 'sound_speed', 'reflection_order',
               'reflection_floor_db', 'reflection_fusion_s',
               'room_left', 'room_right', 'room_back', 'room_front', 'room_floor', 'room_ceiling',
               'air_temperature_c', 'air_pressure_kpa', 'air_humidity_pct', 'head_radius',
               # ...and the part's turn: hrtf_at turns every image by it, so a
               # channel whose CC10 moved had its images heard at the old pan
               'pan_angle', 'listener_distance')


# A COLUMN'S STORAGE, by what reads it back before the table is final. A
# column read back -- by the sound controllers, the clavinet's tone section,
# or an effect that builds from the partials already there (sympathetic,
# mf104, tubeamp, tremolo, chorus, cabinet, leslie read levels, phases,
# frequencies, onsets, vibrato, ear delays) -- keeps the double it was
# computed as. A float32 column nothing reads back is stored as float32 from
# the start: array('f') rounds a double exactly as the final cast does. An
# int32 column is stored as int32, and array('i') REFUSES a float, so a
# column wrongly listed here fails loudly rather than rounding quietly.
# examples/prepcheck.py --against compares the table with the last commit's.
_COL_F4 = ("px", "pz", "fa", "ch", "aft", "sus", "cv", "cc", "crl", "sj", "csc", "cbw",
           "tbav", "tau", "tcut", "gb", "gt", "gc", "vdl", "rdl", "nfr")
_COL_I4 = ("mch", "br", "gr", "cr", "pl", "fx", "mk")


def _dcol(name):
    from array import array
    return array('f' if name in _COL_F4 else 'i' if name in _COL_I4 else 'd')


PREP_MEMO = True        # False: every call made afresh (examples/prepcheck.py)
PREP_MEMO_MAX = 50000   # entries before the memo is emptied (see prepare)
PREP_MEMO_STATS = [0, 0, 0]     # lookups, misses, times emptied


def _refl_state(props):
    return (type(props), id(props.SURFACE_ALPHA), id(props.SURFACE_SCATTER)) + tuple(
        getattr(props, a) for a in _REFL_ATTRS)


def ensure_lib():
    src = os.path.join(HERE, "synthkernel.c")
    # One .so per sample rate: SRATE is a compile-time constant in the kernel, so
    # that -ffast-math can fold the divisions exactly as it always did (see the
    # note above SRATE in synthkernel.c).
    return _build(src, "libsynth_%d.so" % SR, [], ["synth_voice"])


# synth_voice's source is synthkernel.c AND the fragments it includes
KERNEL_PARTS = ("synthkernel.c", "voice_main.inc", "voice_chunk.inc", "voice_partial.inc", "voice_block.inc", "voice_items.inc", "voice_moog.inc",
                "voice_cell.inc", "voice_noise.inc", "voicedesc.h")


def _build(src, name, defs, funcs):
    lib = os.path.join(HERE, name)
    newest = max(os.path.getmtime(os.path.join(HERE, f)) for f in KERNEL_PARTS)
    if (not os.path.exists(lib)) or newest > os.path.getmtime(lib):
        # built to a temporary name and moved: a live engine and a render
        # starting at once must never load a half-written library
        tmp = "%s.%d.tmp" % (lib, os.getpid())
        subprocess.check_call(_TC.cmd(["gcc","-O3","-march=native","-ffast-math","-fopenmp","-shared","-fPIC",
                               "-DSRATE=%d" % SR] + defs + [src,"-o",tmp,"-lm"]))
        os.replace(tmp, lib)
    dll = ctypes.CDLL(lib)
    for f in funcs:
        _declare(dll, src, f)
    return dll


def ensure_gpu_lib():
    """The kernel built with voice_block and voice_samples (-DVOICE_BLOCK): the
    GPU renderer's block setup. A library of its own, because compiling them
    beside synth_voice changes how gcc inlines it (see synthkernel.c)."""
    src = os.path.join(HERE, "synthkernel.c")
    return _cone_set(_build(src, "libsynthgpu_%d.so" % SR, ["-DVOICE_BLOCK"],
                            ["synth_voice", "voice_block", "voice_samples", "voice_sizes", "voice_pack",
                             "cone_table_set"]))



def ensure_damp_lib():
    """The kernel built with synth_voice_damp (-DDAMP_KERNEL): synth_voice with
    its half-pedalled rows' level taken down by their damper track (damper.py),
    for the rows synth_partials sends it. A library of its own: the
    kernel-edits rule."""
    src = os.path.join(HERE, "synthkernel.c")
    return _build(src, "libsynthdamp_%d.so" % SR, ["-DDAMP_KERNEL"], ["synth_voice_damp"])


def ensure_gpu_damp_lib():
    """The GPU's block setup with the same (-DVOICE_BLOCK -DDAMP_KERNEL): a
    table that has half-pedalled rows sets up through it, its tracks handed
    over by voice_damp_set first. Every other table: ensure_gpu_lib, as it
    was."""
    src = os.path.join(HERE, "synthkernel.c")
    lib = _build(src, "libsynthgpudamp_%d.so" % SR, ["-DVOICE_BLOCK", "-DDAMP_KERNEL"],
                 ["synth_voice", "voice_block", "voice_samples", "voice_sizes", "voice_pack",
                  "voice_damp_set", "cone_table_set"])
    return _cone_set(lib)


def ensure_moogx_lib():
    """The kernel built with synth_voice_moogx (-DMOOGX_KERNEL -DDAMP_KERNEL):
    synth_voice_damp with each Moog row's note row MX read -- its contours'
    loops, their age, its filter contour's depth (moog.mx_row) -- for the
    rows whose note has one. A library of its own: the kernel-edits rule."""
    src = os.path.join(HERE, "synthkernel.c")
    return _build(src, "libsynthmoogx_%d.so" % SR, ["-DMOOGX_KERNEL", "-DDAMP_KERNEL"], ["synth_voice_moogx"])


def ensure_gpu_moogx_lib():
    """The GPU's block setup with the same (-DVOICE_BLOCK -DDAMP_KERNEL
    -DMOOGX_KERNEL): a table with such rows sets up through it, MX handed over
    by voice_moogx_set (and any damper tracks by voice_damp_set) first."""
    src = os.path.join(HERE, "synthkernel.c")
    return _cone_set(_build(src, "libsynthgpumoogx_%d.so" % SR, ["-DVOICE_BLOCK", "-DDAMP_KERNEL", "-DMOOGX_KERNEL"],
                            ["synth_voice", "voice_block", "voice_samples", "voice_sizes", "voice_pack",
                             "voice_damp_set", "voice_moogx_set", "cone_table_set"]))


def moogx_rows(a, i0, i1):
    """The indices in [i0, i1) of the Moog rows whose note has a row of the
    kernel's extensions (moog.mx_row); empty: none."""
    on = a.get('MXON')
    if on is None or not on.any():
        return np.zeros(0, np.int64)
    fx = a['fx'][i0:i1]
    m = fx >= 0
    m[m] = on[fx[m]]
    return np.flatnonzero(m) + i0


def _damp_args(a, sl):
    """synth_voice_damp's last three: each row's track ('dk', -1 none) and
    weight ('dg', damper.weight), and the tracks: 'DM' their values
    (damper.track's cumulative dB at block edges) end to end, each over its
    own span -- 'DMN' edges from block 'DMB', at offset 'DMO'."""
    ip = lambda x: x.ctypes.data_as(ctypes.POINTER(ctypes.c_int))      # noqa: E731
    fp = lambda x: x.ctypes.data_as(ctypes.POINTER(ctypes.c_float))    # noqa: E731
    lp = lambda x: x.ctypes.data_as(ctypes.POINTER(ctypes.c_long))     # noqa: E731
    return (ip(sl('dk')), fp(sl('dg')), fp(a['DM']), lp(a['DMO']), lp(a['DMB']), lp(a['DMN']))


def ensure_xdec_lib():
    """The kernel built with synth_voice_xdec (-DXDEC_KERNEL): synth_voice with
    its fast noise rows drawn as exponentials (synthkernel.c xdec_block), for
    the rows synth_partials sends it. A library of its own because any line of
    it inside synth_voice moved 109 of 167 corpus files (-ffast-math)."""
    src = os.path.join(HERE, "synthkernel.c")
    return _build(src, "libsynthxdec_%d.so" % SR, ["-DXDEC_KERNEL"], ["synth_voice_xdec"])


# A ROW FASTER THAN A BLOCK (synthkernel.c xdec_block): a row with a plain
# decay (no sustain, no second stage), no gate, no Moog, falling more than
# 20 dB in a block -- every strike's burst whose decay is quick, noise or
# tonal (a guiro's ridges, held up as the line and stepped at block edges).
# Such rows render through synth_voice_xdec; a table without one makes the
# one call it always made.
XDEC_NEPERS = 2.302585


def fast_rows(a):
    """_xdec_rows' own test, over the whole table: the rows falling more than
    20 dB in a block with a plain decay. A damper cannot reach them -- tens of
    dB down by any key-up -- so they take no damper track (damper.onto_tracks)
    and keep the exact burst."""
    return ((np.asarray(a['sus']) <= 0) & (np.asarray(a['aft']) <= 0)
            & (np.asarray(a['logr']) * BLK > XDEC_NEPERS * SR) & (np.asarray(a['gr']) < 0))


def _xdec_rows(a, i0, i1):
    """The indices in [i0, i1) of rows synth_voice_xdec draws; empty: none."""
    m = (a['sus'][i0:i1] <= 0) & (a['aft'][i0:i1] <= 0) \
        & (a['logr'][i0:i1] * BLK > XDEC_NEPERS * SR) & (a['gr'][i0:i1] < 0)
    if a.get('BL') is not None:
        m &= a['br'][i0:i1] < 0
    if a.get('DM') is not None:
        m &= a['dk'][i0:i1] < 0         # a damped row has a level line (synth_voice_damp)
    if a.get('FT') is not None and 'fx' in a:
        m &= a['fx'][i0:i1] < 0
    return np.flatnonzero(m) + i0


def ensure_lobe_lib():
    """The kernel built with synth_voice_lobe (-DLESLIE_KERNEL): synth_voice
    with the Leslie's lobe on its rotor rows (leslie.KERNEL_LOBE), for a table
    that has one. A library of its own for the reason the GPU's is: a rotor
    test inside synth_voice moved 110 of 167 corpus files by an ULP."""
    src = os.path.join(HERE, "synthkernel.c")
    return _build(src, "libsynthlobe_%d.so" % SR, ["-DLESLIE_KERNEL"], ["synth_voice_lobe"])


_CONE_LIB = None
_CONE_SET = {}


def _cone_set(dll):
    """A library with the Spectra-Tone's rows (the cone build, the GPU's block
    setup: cone_grid) with its table set -- spectratone.table(), once a library
    (its globals are the library's own); returns dll."""
    if dll._name not in _CONE_SET:
        import spectratone as _ST
        CA, CK = _ST.table()
        keep = (np.ascontiguousarray(CA, np.float32), np.ascontiguousarray(CK, np.float32))
        fp = lambda x: x.ctypes.data_as(ctypes.POINTER(ctypes.c_float))     # noqa: E731
        dll.cone_table_set(fp(keep[0]), fp(keep[1]), _ST.TABLE_NB, _ST.TABLE_NA,
                           ctypes.c_float(_ST.CONES[0][1]), ctypes.c_float(_ST.CONES[1][1]),
                           ctypes.c_float(_ST.C_SOUND))
        _CONE_SET[dll._name] = keep
    return dll


def ensure_cone_lib():
    """The lobe kernel built again with the Spectra-Tone's rows (-DLESLIE_KERNEL
    -DCONE_KERNEL, libsynthcone_<rate>.so): synth_voice_lobe with cone_grid on
    the rows marked lsh < 0, its table (spectratone.table) set once. A table
    with no such row takes ensure_lobe_lib's, built as it always was."""
    global _CONE_LIB
    if _CONE_LIB is None:
        import spectratone as _ST
        src = os.path.join(HERE, "synthkernel.c")
        dll = _build(src, "libsynthcone_%d.so" % SR, ["-DLESLIE_KERNEL", "-DCONE_KERNEL"],
                     ["synth_voice_lobe", "cone_table_set", "synth_voice_cone_damp"])
        _CONE_LIB = _cone_set(dll)
    return _CONE_LIB


def damp_fn(a, sl):
    """(fn, lobe) for a table's damped rows: synth_voice_damp -- or, where the
    table's rotor rows take the cone build (a Spectra-Tone sounding: lobe_fn's
    test), its synth_voice_cone_damp with the rotor's columns, so an organ's
    sustain on a Spectra-Tone still turns."""
    if a.get('LANG') is not None and lobe_fn(sl('lsh'), a.get('CONE')) is ensure_cone_lib().synth_voice_lobe:
        return _CONE_LIB.synth_voice_cone_damp, True
    return ensure_damp_lib().synth_voice_damp, False


def lobe_fn(lsh, cone=None):
    """synth_voice_lobe for a table with a rotor: the Spectra-Tone's library
    when any row is a cone row (lsh < 0) -- or as `cone` says, where the
    table knows (live's slab: Slab.cone_window) -- else the Leslie's."""
    if cone is not None:
        return ensure_cone_lib().synth_voice_lobe if cone else ensure_lobe_lib().synth_voice_lobe
    if lsh is not None and len(lsh) and float(np.min(lsh)) < 0.0:
        return ensure_cone_lib().synth_voice_lobe
    return ensure_lobe_lib().synth_voice_lobe


# The C argument types, READ OFF THE C. Without argtypes a ctypes call does no
# checking at all: get the call site and the prototype out of step and you do
# not get a TypeError, you get a pointer read as a float and whatever memory
# lies past the end of an array. That is the worst failure mode in this file --
# silent, intermittent, and a day to find -- and adding the feature that
# prompted this (a pitch-bend row, three more arguments) is exactly when it
# would have happened.
#
# Parsed from synthkernel.c rather than transcribed, because a transcribed copy
# is one more thing that can drift from the source it describes, and the drift
# is the bug. If the parse fails for any reason the call is left unchecked,
# which is what it was before -- this must never be the thing that stops a
# render.
_CTYPE = {"float*": ctypes.POINTER(ctypes.c_float),
          "double*": ctypes.POINTER(ctypes.c_double),
          "int*": ctypes.POINTER(ctypes.c_int),
          "long*": ctypes.POINTER(ctypes.c_long),
          "float": ctypes.c_float, "double": ctypes.c_double,
          "int": ctypes.c_int, "long": ctypes.c_long}


def _declare(dll, src, func="synth_voice"):
    try:
        text = open(src).read()
        m = re.search(r"\n(void|int) %s\(" % func, text)
        i = m.start() + 1
        args = text[text.index("(", i) + 1:text.index(")", i)]
        # strip comments and line breaks, then one entry per comma
        args = re.sub(r"//[^\n]*", " ", args).replace("\n", " ")
        out = []
        for a in args.split(","):
            a = a.replace("const", "").strip()
            if not a:
                continue
            # "float* outL" and "float *outL" and "float outL" all appear
            base, name = a.rsplit(" ", 1)
            star = "*" if ("*" in base or name.startswith("*")) else ""
            # the descriptor tables (voicedesc.h) go as plain pointers
            out.append(_CTYPE.get(base.replace("*", "").strip() + star, ctypes.c_void_p))
        fn = getattr(dll, func)
        fn.argtypes = out
        fn.restype = ctypes.c_int if m.group(1) == "int" else None
    except Exception:
        pass        # unchecked, exactly as before; never fatal

def tuning_table(name):
    name = str(name)
    if '~' in name:
        # A TUNER WITH ITS A4 GIVEN (name~Hz): its temperament under tunelib's
        # reference (69, Hz), as a= would set it for the whole render -- how a
        # part's own tuning sits at the rig's A (natural_table, live.tuner_for)
        import tunelib as _TL
        base, _, hz = name.partition('~')
        if base.lower().startswith('raga:'):
            raise ValueError("a raga's pitch is its Sa's (raga:...@KEY:HZ), not ~A4: %r" % name)
        try:
            hz = float(hz)
        except ValueError:
            raise ValueError("bad pitch in %r; A4 in Hz, e.g. pleyel~440" % name)
        keep = _TL._REFERENCE
        _TL._REFERENCE = (69, hz)
        _TL._invalidate_tables()
        try:
            return tuning_table(base)
        finally:
            _TL._REFERENCE = keep
            _TL._invalidate_tables()
    midilib.set_tuner(name); mc = midilib.middle_c; tuner = midilib.tuner_class()
    for n in range(128): tuner.addNote(n - mc)
    tuner.tune(1000, 30000); pairs = dict(tuner.noteFrequencies())
    return {n: pairs[n - mc] for n in range(128) if (n - mc) in pairs}


# NATURAL TUNINGS (Ben, 2026-11-27: a part's tuning defaults to its
# instrument's): a class that names a natural_tuner (tonelib: the harpsichord's
# and the organ's hybrid mean, the fortepiano's pleyel) plays that temperament
# instead of the render's tuner -- at the render's A, so it sits with the rest
# (its table scaled so A4 lands where the render's table has it). A channel
# whose tuning the file owns (gm2's MTS store) keeps the file's. natural=0 on
# the command line, or TUNING_NATURAL=0, plays every class in the render's.
NATURAL = os.environ.get('TUNING_NATURAL', '1').lower() not in ('0', 'off', 'no', '')
# ...and its DYNAMIC RANGE (a class's natural_velocity: tonelib.natural_vel), until the file's
# first reset as the tunings; TUNING_NATURAL_VELOCITY=0 plays General MIDI's law throughout
# (the engine reads the same switch: channel.cpp nv_song_natural_vel)
NATURAL_VELOCITY = os.environ.get('TUNING_NATURAL_VELOCITY', '1').lower() not in ('0', 'off', 'no', '')
_NATURAL_TABLES = {}        # natural_spec -> its table
_RIG = [None, None, None, set(), None]   # the render's table, tuner name, natural switch, gm2's first tables' ids (_prepare),
#                                          the file's first reset (s; None: none) -- natural_for


_OWN_RE = re.compile(r'^(chains/[^/@:~]+)/own(?=[/@:~]|$)', re.I)


def own_name(name, pc):
    """A chains name on its instrument's own octaves (chains/<bridge>/own...)
    for class pc: its strings' law in their place (tunelib.chain_law_token);
    the name as it is otherwise (own, unresolved, is pure octaves)."""
    m = _OWN_RE.match(str(name))
    if not m:
        return name
    import tunelib as _TL
    tok = _TL.chain_law_token(pc)
    return name if tok is None else m.group(1) + "/" + tok + str(name)[m.end():]


def natural_spec(pc, rig, rig_name=None, on=None):
    """The tuner class pc plays by its own nature, as a name: its natural
    tuner with A4 at rig's (name~Hz); else, where the render's tuner is two
    chains on each instrument's own octaves, those on pc's strings; None:
    rig's own (natural tunings off -- ON, else NATURAL -- no natural tuner,
    or it is the rig's tuner, at any pitch; no strings of its own)."""
    name = getattr(pc, 'natural_tuner', None)
    if not rig or 69 not in rig:
        return None
    if (NATURAL if on is None else on) and name and '~' in name:
        return name                     # (a natural tuner at its OWN pitch -- the bagpipe's: not the rig's A)
    if (NATURAL if on is None else on) and name and not (
            rig_name is not None and re.split(r'[~:@]', str(rig_name).lower())[0] == name):
        return "%s~%r" % (name, float(rig[69]))
    if rig_name is not None and _OWN_RE.match(str(rig_name)):
        o = own_name(str(rig_name), pc)
        if o != str(rig_name):          # (at the render's A4: its pitch in place of the name's)
            return "%s~%r" % (re.split(r'[~:]', o)[0], float(rig[69]))
    return None


def natural_table(pc, rig, rig_name=None, on=None):
    """natural_spec's 128-key table, or None."""
    spec = natural_spec(pc, rig, rig_name, on)
    if spec is None:
        return None
    t = _NATURAL_TABLES.get(spec)
    if t is None:
        keep = midilib.tuner_class
        try:
            t = _NATURAL_TABLES[spec] = tuning_table(spec)
        finally:
            midilib.tuner_class = keep
    return t


def natural_for(pc, tab, t=None):
    """natural_table for a note at T whose channel table is tab: only where tab is
    the render's own, or gm2's store as it starts (a channel the file has not
    retuned: its timeline's first table, _RIG[3]).

    AND ONLY UNTIL THE FILE's FIRST RESET (GM System On, GM 2 System On, GS Reset: _RIG[4]).
    A reset says the file was written for a module, every part in one tuning: from it on the
    instruments' own tunings stand aside and every part plays the render's tuner (Ben
    2026-12-10: "Fall back to the rig's tuner on a reset"). A file with none, and a
    keyboard, keep them."""
    if tab is None or not (tab is _RIG[0] or id(tab) in _RIG[3]):
        return None
    if _RIG[4] is not None and t is not None and t >= _RIG[4]:
        return None
    return natural_table(pc, _RIG[0], _RIG[1], _RIG[2])


def is_natural(tab):
    return any(tab is t for t in _NATURAL_TABLES.values())


_NATURAL_NAMES = []


def natural_names():
    """Every tuner name a class names as its natural one (tonelib)."""
    if not _NATURAL_NAMES:
        import inspect
        _NATURAL_NAMES.extend(sorted({getattr(c, 'natural_tuner', None) for _, c in inspect.getmembers(T, inspect.isclass)}
                                     - {None}))
    return _NATURAL_NAMES


def natural_song(song):
    """The engine's song told the natural tunings this render plays
    (native/channel.cpp nv_song_natural: its classes' tables, as natural_for)."""
    _on = NATURAL if _RIG[2] is None else _RIG[2]
    import native as _NVN
    _NVN.lib().nv_song_natural(song.p, 1 if _on else 0, str(_RIG[1] or '').encode(),
                              "\n".join(natural_names()).encode())
    _NVN.lib().nv_song_natural_until.argtypes = [__import__('ctypes').c_void_p, __import__('ctypes').c_double]
    _NVN.lib().nv_song_natural_until(song.p, -1.0 if _RIG[4] is None else float(_RIG[4]))


def _lyric_vowels(path, language=None):
    """{channel: [(second, vowel_key)]} from the file's own lyrics.

    A choir that knows its text can sing the text: a vowel IS a formant triple,
    so the only thing standing between "aah for eleven minutes" and the actual
    words is knowing which vowel each note carries. MuseScore writes lyrics into
    its MIDI export as meta events, syllable by syllable, at the tick of the
    note they belong to -- so the alignment is given and does not have to be
    guessed.

    Only the NUCLEUS is taken. The consonants belong around the note (before the
    beat at the front), not on it, and are not modelled yet.
    """
    language = language or os.environ.get('TUNING_LYRIC_LANG', '')
    if not language:
        return {}
    try:
        import mido, vowels as V
        mid = mido.MidiFile(path)
    except Exception:
        return {}
    tpb = mid.ticks_per_beat
    tempo = [(0, 500000)]
    for tr in mid.tracks:
        t = 0
        for x in tr:
            t += x.time
            if x.type == 'set_tempo':
                tempo.append((t, x.tempo))
    tempo.sort()

    def secs(tick):
        out = 0.0; last = 0; cur = 500000
        for tk, tp in tempo:
            if tk >= tick: break
            out += (tk - last) * cur / 1e6 / tpb; last = tk; cur = tp
        return out + (tick - last) * cur / 1e6 / tpb

    out = {}
    for tr in mid.tracks:
        chans = {x.channel for x in tr if x.type == 'note_on' and x.velocity > 0}
        if len(chans) != 1:
            continue
        ch = chans.pop(); t = 0; seen = set(); rows = []
        for x in tr:
            t += x.time
            if x.type in ('lyrics', 'text') and str(getattr(x, 'text', '')).strip():
                if t in seen:        # a second verse at the same tick
                    continue
                v = V.vowel_of(x.text, language)
                if v:
                    seen.add(t)
                    rows.append((secs(t), v, V.onset_of(x.text, language),
                                 V.coda_of(x.text, language)))
        if rows:
            out[ch] = sorted(rows)
    return out


def _vocalise():
    """TUNING_VOCALISE="8=V,10=V" -- a constant vowel for a part with no text.

    A wordless chorus is not a part we failed to find lyrics for; it is a part
    that HAS no lyrics and still has a vowel. Holst's Neptune is the case, and
    the vowel is documented (Imogen Holst, 1971): 'u' in 'sun'.
    """
    out = {}
    for item in os.environ.get('TUNING_VOCALISE', '').replace(';', ',').split(','):
        if '=' not in item: continue
        ch, _, v = item.partition('=')
        v = v.strip()
        if v in _VOW.VOWELS:
            try: out[int(ch)] = v
            except ValueError: pass
    return out


def _declared_voice_parts():
    """TUNING_VOICE_PARTS="8=soprano,10=alto" -- registration for files that
    name nothing.

    Neptune is the case: Holst asks for an offstage chorus of women, two
    three-part choruses with no men in them at all, and the MIDI carries no
    track names whatsoever. Its medians happen to land above the crossover so
    the inference gets it right by luck; an alto part sitting a little lower
    would have been sung by men. A score that specifies its forces should be
    able to say so.
    """
    spec = os.environ.get('TUNING_VOICE_PARTS', '')
    out = {}
    for item in spec.replace(';', ',').split(','):
        if '=' not in item: continue
        ch, _, part = item.partition('=')
        part = part.strip().lower()
        if part in T.VOICE_BODIES:
            try: out[int(ch)] = part
            except ValueError: pass
    return out


def _voice_parts(path):
    """{channel: part name} from track/instrument names.

    A part that says what it is beats any inference from its notes: a
    countertenor sings the alto line on a male tract, a treble is a boy and not
    a small woman. Tessitura is the fallback for files that say nothing.
    """
    try:
        import mido
        mid = mido.MidiFile(path)
    except Exception:
        return {}
    out = {}
    for tr in mid.tracks:
        name = None
        for x in tr:
            if x.type in ('track_name', 'instrument_name') and not name:
                name = x.name
            ch = getattr(x, 'channel', None)
            if ch is not None and name and ch not in out:
                part = T.voice_body(name)
                if part:
                    out[ch] = part
    out.update(_declared_voice_parts())      # an explicit registration wins
    return out


def _legato_ticks(mid):
    """{(channel, note, k)} for notes that begin CONTIGUOUSLY with whatever the
    channel was playing before, judged in the file's own tick grid.

    Ticks and not milliseconds, because a millisecond is a different musical
    amount at every tempo and cannot tell a sequencer's one-tick nudge from a
    real articulation gap. And a FRACTION of a beat rather than a fixed number
    of ticks, because the corpus does not share a convention -- measured over
    the adjacent-note gaps of four pieces:

        Jupiter    tpb=120   4381 pairs at exactly 0 ticks (23%)
        Neptune    tpb=480     42 at 0, but 4720 at +1 -- one tick IS its legato
        Vivaldi    tpb=480    340 at 0, 948 at +5 (1/96 beat, a note-off nudge)
        Valkyries  tpb=48      75 at 0; its 3-4 tick gaps are 1/16 of a beat
                              and deliberate, so its slurs are the overlaps

    Exact contiguity would have been right for Jupiter and wrong for the other
    three -- and treating Neptune's one-tick gaps as detached would have made
    the most sustained piece in the corpus entirely detache.

    tpb/64 is a 64th of a beat, floored at one tick so a coarse file (Valkyries
    at 48 ticks per beat) does not sweep in gaps it meant.
    """
    tol = max(1.0, mid.ticks_per_beat / 64.0)
    spans = []
    for tr in mid.tracks:
        t = 0; held = {}
        for x in tr:
            t += x.time
            if x.type == 'note_on' and x.velocity > 0:
                held.setdefault((x.channel, x.note), []).append(t)
            elif x.type == 'note_off' or (x.type == 'note_on' and x.velocity == 0):
                q = held.get((x.channel, x.note))
                if q:
                    spans.append((q.pop(0), t, x.channel, x.note))
    spans.sort()
    # k indexes the occurrences of one (channel, note) in onset order, which is
    # how prepare() finds the same note again from the seconds-based list.
    seen = {}
    out = set()
    per = {}
    for s in spans:
        per.setdefault(s[2], []).append(s)
    for ch, v in per.items():
        # COMPARE AGAINST THE NOTE THIS ONE FOLLOWS, not against whatever is
        # still ringing on the channel. Taking the channel's latest end instead
        # gets two things wrong, and both are common: a held bass note under a
        # moving line makes every note above it look contiguous, and the members
        # of one chord disagree with each other -- the first gets a full onset
        # and the rest a slurred one, because by then the first is "still
        # sounding". Measured on the corpus, that mislabelled 82% of Valkyries'
        # contiguous notes and 64% of Jupiter's.
        #
        # So: notes sharing an onset are one event and take one answer, judged
        # on what came before the whole group.
        prev = None
        i = 0
        while i < len(v):
            j = i
            while j < len(v) and v[j][0] == v[i][0]:
                j += 1
            on_t = v[i][0]
            slur = prev is not None and on_t - prev <= tol
            for on2, off2, c, n in v[i:j]:
                k = seen.get((c, n), 0); seen[(c, n)] = k + 1
                if slur:
                    out.add((c, n, k))
            prev = max(s[1] for s in v[i:j])
            i = j
    return out


def parse(path):
    # `path` may also be an already-built mido.MidiFile, so a caller can hand in
    # a MIDI object it constructed in memory. live.py builds its note templates
    # that way, which keeps them on exactly this code path -- brass fingering,
    # jitter, HRTF, unison voices and all -- rather than a second one that could
    # drift from it.
    mid = _open_midi(path)
    ch_prog = {}; ch_progs = {}; notes = []; ccs = {}; pws = {}; on = {}; t = 0.0
    # MIDI 2.0's per-note pitch (ump.py): a Note On's own Pitch 7.9, keyed by
    # (channel, note, onset); and the timelines of Pitch 7.25, per-note bend
    # and its range. Empty for every MIDI 1.0 file.
    pn = dict(attr={}, p725={}, bend={}, range={})
    # GS's ASSIGN MODE SINGLE (40 1p 14 = 0, gsrx keeps it): each key's onsets
    # struck under it -- an earlier note of that key is cut there (prepare's
    # _scut). LIMITED-MULTI and FULL-MULTI are what the models already do; a
    # mode a file never sets is the instrument's own restrike
    single = {}
    ats = {}; pts = {}       # channel pressure, and per-key pressure
    sotas = {}               # channel -> [(t, 12 cents)] from GM2 sysex
    _gsstate = {}            # channel -> a GS part's velocity sense, key range, scale (parse_gs_part_state)
    # THE RPNs, which this renderer read none of. A file that set its bend
    # range to 12 was bent over 2, and fine and coarse tuning were ignored --
    # GM Level 1 requires all three, and live.py had them the whole time. The
    # arithmetic is tonelib's, shared, so the two cannot drift apart.
    rpns = {}                # channel -> [(t, 'range'|'fine'|'coarse'|'mod', v)]
    _rsel = {}; _rfmsb = {}; _rrange = {}; _rmod = {}
    _rfine = {}; _rcoarse = {}; _rtp = {}; _rtb = {}   # current values, for CC96/97
    sndev = {}               # channel -> [(t, seq, cc, value)], CC71-78 and GS NRPN 01 xx
    _nsel = {}               # channel -> the NRPN selected, (MSB, LSB)
    master = []              # [(t, 'vol'|'fine'|'coarse', v, seq)], the device's own
    gmon = []                # [(t, seq)] GM System On: every channel back to power-on
    _pwseq = {}              # channel -> [(t, seq, pitch)], the wheel in message order
    mtsev = []               # [(t, seq, parsed)] MIDI Tuning Standard messages
    ctrl = {}  # (ch)->{cc:val} current, snapshotted at note-on
    # BANK SELECT, latched until the next program change: see tonelib's
    # resolve_patch. A channel is drums or melodic by what its last program
    # change resolved to -- channel 10 from power-on -- and the program itself
    # carries the answer (DrumProgram), snapshotted at note-on like the rest.
    _bmsb = {}; _blsb = {}; _drums = {}
    # ...and each part's MAP 0 (TONE MAP-0 NUMBER), where a file sets one: the
    # map a part with CC32 0 reads its bank and drum set in, else the standard
    _map0 = {}

    def _map_of(ch):
        return _blsb.get(ch, 0) or _map0.get(ch, DEFAULT_MAP)
    _var = {}                # the channel's variation (GS bank), from its last program change
    _cabsel = {}             # its cabinet (CC83, tonelib.CABINET_CC): at once, put back by a program change
    _pksel = {}              # ...its pickup (CC85, tonelib.PICKUP_CC), the same
    _vbase = {}              # ...and the variation its program change chose, under them
    # THE MESSENGER MODE (tonelib.MESSENGER_MODE_CC, CC86): the channels reading
    # a Messenger's chart, each one's knob timeline [(t, seq, knob, value)]
    # (knob None: back to the voice's own -- a new tone, a reset) and its
    # 14-bit knobs' coarse halves (live._messenger_cc's msg_msb)
    _msgr_on = set()
    msgrev = {}
    _msgr_msb = {}
    # THE DRUM INSTRUMENTS' OWN SETTINGS (GS): per channel, [(t, seq, key,
    # param, value)] from the drum NRPNs (18-1F rr) and the drum setup SysEx
    # (41 m p rr), key None with 'reset' where a drum set change or a reset
    # puts them back -- read at each drum note's onset in prepare. _rmap is
    # the drum MAP a rhythm part plays (0 MAP1, 1 MAP2), which the SysEx
    # addresses: channel 10 is MAP1 until "use for rhythm part" says otherwise.
    dedit = {}
    _rmap = {}
    # THE USER DRUM SETS (GS 21 dp rr: sets 65 and 66): {(set 0/1, key):
    # {param: value}} -- each key's source set and note, and its own settings
    uset = {}
    # THE INSERTION EFFECT's timeline (gsefx.parse): [(t, event)], a reset an
    # event too -- read at each note's onset in prepare
    efxev = []
    # ...and the EFX as it stands while parsing, so a controller that is one
    # of its effect controllers' sources, on a part on it, joins the timeline
    # as that source's value (gsefx 'cv'): the + and # parameters it moves
    _efxst, _efxparts = _GSX.fresh_state(), set()

    def _efx_cv(t, ch, src, v):
        if ch not in _efxparts or src not in (_efxst['ctl'].get(_GSX.CTL_SRC1), _efxst['ctl'].get(_GSX.CTL_SRC2)):
            return
        if _efxst['cv'].get(src) != v:
            _ev = ('cv', src, int(v))
            _GSX.apply(_efxst, _ev, _efxparts)
            efxev.append((t, _ev))
    # THE CONTROLLER MATRIX (ctrlmatrix: GS 40 2x, GM2 09 0s): a channel's
    # routing, made only when a message names it, and what it sets over time
    # -- the AMPLITUDE gain and the LFO1 AMPLITUDE DEPTH (a tremolo), each a
    # [(t, value)] for prepare, from the mod wheel, any CC and the channel's
    # pressure. A channel no matrix message names is untouched.
    _cmx, _cmx_last, _cat_now, _bend_now, _pat_now = {}, {}, {}, {}, {}
    cmx = dict(amp={}, tva={}, pitch={}, cutoff={}, tvf={}, rate={}, vib={})
    # THE MOD WHEEL'S VIBRATO (GS's default cell, 47 cents of LFO1 pitch) is
    # not a file's here: our bowed and blown voices carry their players' own
    # vibrato, and a Sound Canvas's on top doubled it (see tremolo_intrinsic).
    # Other sources' vibrato -- aftertouch, a CC, the bend -- is. TUNING_MOD_
    # VIBRATO=1 lets the wheel's in too.
    _modvib = os.environ.get('TUNING_MOD_VIBRATO', '0') not in ('0', 'off', '')

    def _cmx_upd(t, ch):
        _m = _cmx.get(ch)
        if _m is None:
            return
        _c = ctrl.get(ch, {})

        def _val(src):
            if src == 'mod':
                return _c.get(1, 0) / 127.0
            if src == 'cat':
                return _cat_now.get(ch, 0) / 127.0
            if src == 'bend':
                # signed: GS's bend cells act as far as the bend is pushed
                return _bend_now.get(ch, 0) / 8192.0
            if src == 'pat':
                # the channel's keys' pressure, its highest: per-note
                # destinations would want per-note rows, which no file here asks
                _kp = _pat_now.get(ch)
                return (max(_kp.values()) / 127.0) if _kp else 0.0
            if isinstance(src, tuple):
                return _c.get(src[1], 0) / 127.0
            return 0.0
        _cl = _m.cells()

        def _sum(dest, skip=()):
            return sum(d * _val(sr) for (sr, de), d in _cl.items() if de == dest and sr not in skip)
        _amp = max(0.0, 1.0 + _sum('amp'))
        _tva = max(0.0, min(1.0, _sum('lfo1_tva') + _sum('lfo2_tva')))
        # pitch: every source but the bend's own (its range: RPN 0/0, read
        # where it always was); cutoff, LFO filter depth and LFO rate as they are
        _nomod = () if _modvib else ('mod',)
        _now = dict(amp=_amp, tva=_tva, pitch=_sum('pitch', ('bend',)), cutoff=_sum('cutoff'),
                    tvf=max(0.0, _sum('lfo1_tvf') + _sum('lfo2_tvf')), rate=_sum('lfo1_rate'),
                    vib=max(0.0, _sum('lfo1_pitch', _nomod) + _sum('lfo2_pitch', _nomod)))
        _last = _cmx_last.get(ch) or dict(amp=1.0, tva=0.0, pitch=0.0, cutoff=0.0, tvf=0.0, rate=0.0, vib=0.0)
        for _k, _v in _now.items():
            if abs(_v - _last[_k]) > 1e-9:
                cmx[_k].setdefault(ch, []).append((t, _v))
        _cmx_last[ch] = _now

    def _cmx_ch(b, a):
        return (9 if b == 0 else (b - 1 if b <= 9 else b)) + (16 if a == 0x50 else 0)
    _rxbank = [True]         # Rx.BANK SELECT: GM1 On turns it off
    # MPE (M1-100-UM), as live.py plays it: the zones in force, and their
    # history for prepare. A member channel takes its manager's program and is
    # never a drum channel, whatever its number.
    _mpe = T.MpeZones(); mpe_ev = []
    def _is_drums(ch):
        if _mpe and _mpe.is_member(ch):
            return False
        return _drums.get(ch, ch % 16 == GM_PERCUSSION_CHANNEL)
    def _cur_prog(ch):
        if _mpe and _mpe.is_member(ch):
            ch = _mpe.manager_of(ch)
        p = ch_prog.get(ch, 0)
        if _is_drums(ch):
            return DrumProgram(p)
        # A VARIATION THAT EXISTS rides the program (patch_map.VariationProgram);
        # any other bank plays the capital tone, as a Sound Canvas does
        v = _var.get(ch, 0)
        return VariationProgram(p, v) if v and ((p & 0x7F), v) in VARIATIONS else p
    import patch_map as _PMC0
    import moog as _MGC
    _MCHART, _MLSB = _MGC.messenger_chart('1.0.7+')

    def _msgr_take(t, msg):
        # A CC ON A CHANNEL IN MESSENGER MODE (live._messenger_cc): a knob of
        # its chart -- the fine half of a 14-bit one after its coarse -- set
        # on the channel's panel for the notes after it, and True; False, a
        # CC the chart has not (CC1, 7, 11, 64 ...), General MIDI's. (HOLD,
        # CC73, is the sustain pedal: rewritten before it comes here.) On a voice that is not a Moog the knobs
        # are taken and do nothing (live turns those with a GM counterpart).
        c, v = msg.control, msg.value
        if c in _MLSB:
            hi = _MLSB[c]
            msb = _msgr_msb.get((msg.channel, hi))
            if msb is None:
                return True
            knob, kind = _MCHART[hi]
            val = _MGC.messenger_value(kind, msb, v)
        elif c in _MCHART:
            ent = _MCHART[c]
            if ent is None:
                return True     # the panel's, not modelled yet
            knob, kind = ent
            if kind in _MGC.FOURTEEN:
                _msgr_msb[(msg.channel, c)] = v
            val = _MGC.messenger_value(kind, v)
        else:
            return False
        msgrev.setdefault(msg.channel, []).append((t, _seq, knob, float(val)))
        return True

    def _rechoose(ch):
        # A CHANNEL's CC83 or CC85 (tonelib.CABINET_CC): its variation through
        # the cabinet and the pickup chosen, each where its voice offers it
        # (live.with_cab) -- the notes after it play that; a new one is a
        # program the channel used (ch_progs)
        if _drums.get(ch, _is_drums(ch)):
            return
        import patch_map as _PMC
        _pr = ch_prog.get(ch, 0)
        _v = _vb = _vbase.get(ch, 0)
        _vb = _vb if _vb and ((_pr & 0x7F), _vb) in VARIATIONS else 0
        for _sel, _key in ((_cabsel, _PMC.cab_key), (_pksel, _PMC.pk_key)):
            _c = _sel.get(ch, 0)
            if _c and ((_pr & 0x7F), _key(_vb, _c)) in VARIATIONS:
                _v = _vb = _key(_vb, _c)
        if _v != _var.get(ch, 0):
            _var[ch] = _v
            if ch in ch_prog:
                ch_progs.setdefault(ch, []).append(_cur_prog(ch))
    def cv(ch):
        # GM's power-on defaults, not 127/127/64-as-an-accident: see
        # tonelib.GM_DEFAULT_VOLUME for why volume starts at 100.
        c = ctrl.get(ch, {})
        # ...the controller matrix's amplitude, where a matrix routes one: in
        # the expression, which chan_vol squares (so its square root here)
        _ag = _cmx_last[ch]['amp'] if ch in _cmx_last else 1.0
        return (c.get(7, T.GM_DEFAULT_VOLUME)/127.0,
                c.get(11, T.GM_DEFAULT_EXPRESSION)/127.0 * (_ag ** 0.5 if _ag != 1.0 else 1.0),
                (c.get(10, T.GM_DEFAULT_PAN)-64)/63.0)
    _seq = 0     # message order, for events that share a tick -- see _pitch_stream
    # Messages the file did not send but MPE implies -- a manager's zone-wide
    # control copied to its members, the resets an MPE Configuration Message
    # causes -- are queued here and run at the same instant, through the same
    # code, straight after the message that caused them.
    _inj = []
    # THE PARTS' RECEIVE SETTINGS (gsrx, live's the same): RX. CHANNEL, the Rx
    # switches, master pan -- each channel message as the parts take it, a
    # dropped one's time carried to the next; untouched while none is set
    def _on_part(m, p, **kw):               # (a message on part p: port B's a _PortMsg)
        b = m._m if isinstance(m, _PortMsg) else m
        b = b.copy(channel=p % 16, **kw)
        return _PortMsg(b, p, m.time) if p >= 16 else b

    def _retime(m, tm):
        return _PortMsg(m._m, m.channel, tm) if isinstance(m, _PortMsg) else m.copy(time=tm)
    _rcv = _GSRX.Receive(32, _on_part)

    def _stream():
        if CM64:
            for _m in cm64_init():          # (the CM-64 map's parts, before the file: CM64)
                yield _m, True
        _carry = 0.0
        for _m in mid:
            if CM64 and _m.type == 'control_change' and _m.control == 10:
                _m = _m.copy(value=cm64_pan(_m.value))      # (a CM-64's pan, mirrored)
            if _carry:
                _m = _retime(_m, _m.time + _carry)
                _carry = 0.0
            if _m.type == 'sysex':
                _pans = _rcv.sysex(_m.data)
                if _pans is None and (gm_on_level(_m.data) or parse_gs_reset(_m.data)):
                    _rcv.reset()
                yield _m, False
                for _p, _v in _pans or ():
                    yield _rcv.pan_msg(_p, _v), True
            elif getattr(_m, 'channel', None) is None or _rcv.plain():
                yield _m, False
            else:
                _ms = _rcv.route(_m)
                if not _ms:
                    _carry = _m.time
                for _i, _mr in enumerate(_ms):
                    yield (_mr if _i == 0 else _retime(_mr, 0)), False
            while _inj:
                yield _inj.pop(0), True
    if CM64:
        # (the CM-64 map's mod wheel depth, each part's matrix: CM64_MOD_PITCH_CENTS)
        for _mc in range(16):
            _cmx.setdefault(_mc, _CMX.Matrix()).apply('cell', ('mod', 'lfo1_pitch', CM64_MOD_PITCH_CENTS))
            _cmx_upd(t, _mc)
    for msg, _mpe_done in _stream():
        t += msg.time
        _seq += 1
        if _mpe and not _mpe_done and hasattr(msg, 'channel') and _mpe.zone_of(msg.channel):
            _mc = msg.channel
            if _mpe.is_member(_mc):
                if msg.type == 'control_change':
                    _c0 = msg.control
                    if _c0 in (126, 127):
                        if _mc == _mpe.lowest_member(_mc):
                            _inj.extend(msg.copy(channel=_m2, time=0)
                                        for _m2 in _mpe.members(_mc))
                        continue
                    if not (_c0 == 74 or _c0 in (6, 38, 96, 97, 98, 99, 100, 101,
                                                  120, 121, 123)):
                        continue            # a zone-wide control on a member (2.3.1)
                elif msg.type in ('program_change', 'polytouch'):
                    continue                # 2.3.3, 2.2.7
            elif msg.type == 'control_change':
                if msg.control in (126, 127):
                    continue
                if msg.control not in _MPE_NOT_FANNED:
                    _inj.extend(msg.copy(channel=_m2, time=0) for _m2 in _mpe.members(_mc))
        if (msg.type == 'control_change' and msg.control == 73 and msg.channel in _msgr_on):
            # HOLD, in Messenger mode: the sustain pedal (live._messenger_cc)
            msg = msg.copy(control=64, value=127 if msg.value >= 64 else 0)
        if msg.type == 'program_change':
            _was_tone = (ch_prog.get(msg.channel, 0), _var.get(msg.channel, 0) & _PMC0.CAB_MASK)
            _dr, _pr, _var_ = T.resolve_patch(_bmsb.get(msg.channel, 0),
                                             _map_of(msg.channel), msg.program,
                                             _is_drums(msg.channel), _rxbank[0])
            if _dr and _bmsb.get(msg.channel, 0) != T.GM2_DRUM_BANK:
                # ...a drum set read in the part's map, where that map has a
                # set of its own there (percussion_map.kit_in_map)
                _pr = kit_in_map(_pr, _map_of(msg.channel))
            _drums[msg.channel] = _dr
            ch_prog[msg.channel] = _pr
            # ...ITS CABINET AND PICKUP the voice's own: a program change is
            # another instrument -- the channel's CC83, CC85 after it choose
            # again (tonelib.CABINET_CC; _rechoose)
            _cabsel.pop(msg.channel, None)
            _pksel.pop(msg.channel, None)
            _vbase[msg.channel] = 0 if _dr else _var_
            _var[msg.channel] = 0 if _dr else _var_
            if (msg.channel in msgrev
                    and (_pr, _var[msg.channel] & _PMC0.CAB_MASK) != _was_tone):
                # ...A NEW TONE's KNOBS ARE ITS OWN (live: a Part's new patch,
                # as a Messenger recalling one sets every knob)
                msgrev[msg.channel].append((t, _seq, None, None))
            if _dr and msg.channel in dedit:
                # "When the Drum Set is changed, DRUM SETUP PARAMETER values
                # will all be initialized" (VE-GS Pro MIDI Implementation)
                dedit[msg.channel].append((t, _seq, None, 'reset', 0))
            # A drum set is not a melodic program: the organ registration pass
            # reads this list, and a Power kit (16) would have registered the
            # drum channel as a Drawbar Organ.
            if not _dr:
                ch_progs.setdefault(msg.channel, []).append(_cur_prog(msg.channel))
        elif msg.type == 'control_change' and msg.control == T.MESSENGER_MODE_CC:
            # THE MESSENGER MODE on the channel, or off (live.msgr_ch)
            if msg.value >= 64:
                _msgr_on.add(msg.channel)
            else:
                _msgr_on.discard(msg.channel)
        elif msg.type == 'control_change' and msg.channel in _msgr_on and _msgr_take(t, msg):
            pass                # a knob on the channel's panel (_msgr_take)
        elif msg.type == 'control_change':
            ccs.setdefault(msg.channel, []).append((t, msg.control, msg.value))
            if 1 <= msg.control <= 95:
                _efx_cv(t, msg.channel, msg.control, msg.value)
            if msg.control == 0:
                _bmsb[msg.channel] = msg.value
            elif msg.control == 32:
                _blsb[msg.channel] = msg.value
            elif msg.control in (T.CABINET_CC, T.PICKUP_CC):
                (_cabsel if msg.control == T.CABINET_CC else _pksel)[msg.channel] = msg.value
                _rechoose(msg.channel)
            ctrl.setdefault(msg.channel, {})[msg.control] = msg.value
            if msg.channel in _cmx:
                _cmx_upd(t, msg.channel)
            _c, _cc, _v = msg.channel, msg.control, msg.value
            if _cc == 121:
                # RESET ALL CONTROLLERS, which only live answered. Posted as the
                # events a player resetting by hand would have sent, at this
                # instant and in this order, so every consumer below honours it
                # without knowing it exists -- the list is live's _RESET_CC.
                # Kept, as live keeps them: CC7, CC10, the program, CC5 and
                # every tuning RPN.
                _cl = ccs[_c]
                for _rc in (64, 65, 66, 67):
                    _cl.append((t, _rc, 0))
                # CC1 ONLY IF THE CHANNEL HAS SENT ONE. Offline, most CC1 readers
                # take the channel's FIRST value as a setting and "absent" is the
                # voice's default -- three drones, not none. A reset on a channel
                # that never touched the wheel would become that first value and
                # silently change the default. With a CC1 already sent, the
                # first-value readers are untouched and the one time-aware
                # reader, the Leslie half-moon, gets its reset.
                if any(_x[1] == 1 for _x in _cl):
                    _cl.append((t, 1, 0))
                _cl.append((t, 84, CC84_CANCEL))     # a pending CC84 is spent
                ctrl.setdefault(_c, {})[11] = 127
                ctrl[_c][1] = 0
                pws.setdefault(_c, []).append((t, 0))
                _pwseq.setdefault(_c, []).append((t, _seq, 0))
                ats.setdefault(_c, []).append((t, 0))   # not polytouch: live keeps it
                _rsel[_c] = (127, 127)
            if _cc in T.SOUND_CC:
                sndev.setdefault(_c, []).append((t, _seq, _cc, _v))
            if _cc in (98, 99):
                _rsel[_c] = None            # an NRPN: its data entry is not ours
                # ...unless it is one of GS's eight sound NRPNs, which are the
                # same controls as CC71-78 under an older address.
                _ns0 = _nsel.get(_c) or (127, 127)
                _nsel[_c] = (_v, _ns0[1]) if _cc == 99 else (_ns0[0], _v)
            elif _cc == 101:
                _nsel[_c] = None
                _rsel[_c] = (_v, (_rsel.get(_c) or (127, 127))[1])
            elif _cc == 100:
                _nsel[_c] = None
                _rsel[_c] = ((_rsel.get(_c) or (127, 127))[0], _v)
            elif _cc in (6, 38):
                _sel = _rsel.get(_c)
                _gs = T.GS_SOUND_NRPN.get(_nsel.get(_c)) if _sel is None else None
                if _gs is not None and _cc == 6:
                    sndev.setdefault(_c, []).append((t, _seq, _gs, _v))
                _dn = _nsel.get(_c) if _sel is None else None
                if _dn is not None and _cc == 6 and _dn[0] in GS_DRUM_NRPN:
                    # a DRUM INSTRUMENT's own: its key is the NRPN's LSB
                    _par = GS_DRUM_NRPN[_dn[0]]
                    dedit.setdefault(_c, []).append(
                        (t, _seq, _dn[1], _par, (_v - 64) if _par == 'pitch' else _v))
                if _sel == (0, 6) and _cc == 6:
                    # THE MPE CONFIGURATION MESSAGE (2.2.1): the zones, a
                    # reset on every channel whose zone changed (2.2.3), and the
                    # bend ranges, 2 on the manager and 48 on members (2.2.5).
                    _chg = _mpe.mcm(_c, _v)
                    if _chg is not None:
                        mpe_ev.append((t, dict(_mpe.channels())))
                        _inj.extend(mido.Message('control_change', channel=_x & 15,
                                                 control=121, value=0, time=0)
                                    for _x in sorted(_chg))
                        if _mpe.zone_of(_c) is not None:
                            for _x, _r in [(_c, T.MPE_MANAGER_BEND)] + \
                                    [(_m2, T.MPE_MEMBER_BEND) for _m2 in _mpe.members(_c)]:
                                _rrange[_x] = _r
                                rpns.setdefault(_x, []).append((t, 'range', _r, _seq))
                if _sel == (0, 0):
                    _rrange[_c] = T.rpn_bend_range(
                        _cc, _v, _rrange.get(_c, T.BEND_RANGE_SEMITONES))
                    rpns.setdefault(_c, []).append((t, 'range', _rrange[_c], _seq))
                    if _mpe and _mpe.is_member(_c):
                        # one range for the zone's members (2.2.5)
                        for _m2 in _mpe.members(_c):
                            if _m2 != _c:
                                _rrange[_m2] = _rrange[_c]
                                rpns.setdefault(_m2, []).append((t, 'range', _rrange[_c], _seq))
                elif _sel == (0, 1):
                    _rfmsb[_c], _fc = T.rpn_fine(_cc, _v, _rfmsb.get(_c, 64))
                    _rfine[_c] = _fc
                    rpns.setdefault(_c, []).append((t, 'fine', _fc, _seq))
                elif _sel == (0, 2):
                    _co = T.rpn_coarse(_cc, _v)
                    if _co is not None:
                        _rcoarse[_c] = _co
                        rpns.setdefault(_c, []).append((t, 'coarse', _co, _seq))
                elif _sel == (0, 5):
                    _rmod[_c] = T.rpn_mod_range(_cc, _v, _rmod.get(_c, 0.0))
                    rpns.setdefault(_c, []).append((t, 'mod', _rmod[_c], _seq))
                elif _sel in ((0, 3), (0, 4)):
                    # MTS program and bank select. Recorded under every tuner
                    # and acted on only under `gm2`, which keeps the store.
                    _tv = (T.rpn_tuning_program if _sel == (0, 3)
                           else T.rpn_tuning_bank)(_cc, _v)
                    if _tv is not None:
                        (_rtp if _sel == (0, 3) else _rtb)[_c] = _tv
                        rpns.setdefault(_c, []).append(
                            (t, 'tprog' if _sel == (0, 3) else 'tbank', _tv, _seq))
            elif _cc in (96, 97):
                # DATA INCREMENT / DECREMENT: one unit of the selected RPN's
                # finest byte (tonelib.rpn_step), posted as the same event data
                # entry would have posted, so nothing downstream can tell.
                _sel = _rsel.get(_c)
                _cur = {(0, 0): _rrange.get(_c, T.BEND_RANGE_SEMITONES),
                        (0, 1): _rfine.get(_c, 0.0),
                        (0, 2): _rcoarse.get(_c, 0.0),
                        (0, 3): _rtp.get(_c, 0), (0, 4): _rtb.get(_c, 0),
                        (0, 5): _rmod.get(_c, 0.0)}.get(_sel)
                _nv = None if _cur is None else T.rpn_step(_sel, _cur, _cc == 96)
                if _nv is not None:
                    _kind = {(0, 0): 'range', (0, 1): 'fine', (0, 2): 'coarse',
                             (0, 3): 'tprog', (0, 4): 'tbank', (0, 5): 'mod'}[_sel]
                    if _sel == (0, 0):
                        _rrange[_c] = _nv
                    elif _sel == (0, 1):
                        _rfine[_c] = _nv; _rfmsb[_c] = T.rpn_fine_msb(_nv)
                    elif _sel == (0, 2):
                        _rcoarse[_c] = _nv
                    elif _sel == (0, 3):
                        _rtp[_c] = _nv = int(_nv)
                    elif _sel == (0, 4):
                        _rtb[_c] = _nv = int(_nv)
                    else:
                        _rmod[_c] = _nv
                    rpns.setdefault(_c, []).append((t, _kind, _nv, _seq))
        elif msg.type == 'pitchwheel':
            pws.setdefault(msg.channel, []).append((t, msg.pitch))
            _bend_now[msg.channel] = msg.pitch
            if msg.channel in _cmx:
                _cmx_upd(t, msg.channel)
            _efx_cv(t, msg.channel, _GSX.SRC_BEND, (msg.pitch + 8192) >> 7)
            _pwseq.setdefault(msg.channel, []).append((t, _seq, msg.pitch))
        elif msg.type == 'sysex':
            _mx = _CMX.parse(msg.data, _cmx_ch)
            if _mx is not None:
                _cmx.setdefault(_mx[0], _CMX.Matrix()).apply(_mx[1], _mx[2])
                _cmx_upd(t, _mx[0])
            _lvl = gm_on_level(msg.data)
            if _lvl or parse_gs_reset(msg.data):
                for _mc, _mm in _cmx.items():       # the matrices back to a reset's
                    _mm.reset()
                # BANK SELECT goes back to power-on too, and Roland's text says
                # which way: "Rx.BANK SELECT is set to OFF by Turn General MIDI
                # System On, and set to ON by GS RESET". GM 2 On turns it on --
                # its whole sound set is addressed through it. Every program
                # goes to 0, as live's does; this renderer kept them.
                _rxbank[0] = _lvl != 1
                _bmsb.clear(); _blsb.clear(); _drums.clear(); ch_prog.clear(); _var.clear(); _cabsel.clear(); _pksel.clear(); _vbase.clear()
                _msgr_on.clear()        # (General MIDI's again, every knob its voice's: CC86 off)
                for _mgc in msgrev:
                    msgrev[_mgc].append((t, _seq, None, None))
                _map0.clear()           # "When GS Reset is received ... 00: SELECTED"
                _rmap.clear()
                efxev.append((t, ('reset',)))
                _GSX.apply(_efxst, ('reset',), _efxparts)
                for _dc in dedit:
                    dedit[_dc].append((t, _seq, None, 'reset', 0))
                # BACK TO POWER-ON, which this renderer did not do at all while
                # its own docstring said it did. The controllers go (so a note
                # after it snapshots CC7 at 100 again), and every tuning the
                # file had set -- RPN, master, scale -- is reset downstream from
                # the time recorded here.
                gmon.append((t, _seq))
                ctrl.clear(); _rsel.clear(); _rfmsb.clear(); _rrange.clear()
                _cat_now.clear(); _bend_now.clear(); _pat_now.clear()
                for _mc in _cmx:
                    _cmx_upd(t, _mc)
                _nsel.clear()
                _rmod.clear(); _rfine.clear(); _rcoarse.clear()
                _rtp.clear(); _rtb.clear()
                for _c in list(sotas):
                    sotas[_c].append((t, (0.0,) * 12))
                _gsstate.clear()            # velocity sense, key range, scale: power-on
                continue
            _mst = parse_master(msg.data)
            if _mst is not None:
                master.append((t, _mst[0], _mst[1], _seq))
                continue
            _rp = parse_gs_rhythm_part(msg.data)
            if _rp is not None:
                # A DRUM PART ON ANOTHER CHANNEL (or channel 10 melodic): the
                # channel's drums state, as GM 2's bank 120 sets it. Its
                # program STAYS -- SuwaFF moves channel 12 from drum map 1 to 2
                # after its program change chose the set, and means that set
                _rc, _rm = _rp
                _drums[_rc] = bool(_rm)
                if _rm:
                    _var[_rc] = 0
                    _rmap[_rc] = _rm - 1
                continue
            _gx = _GSX.parse(msg.data)
            if _gx is not None:
                efxev.append((t, _gx))
                _GSX.apply(_efxst, _gx, _efxparts)
                continue
            _ud = parse_gs_user_drum(msg.data)
            if _ud is not None:
                uset.setdefault((_ud[0], _ud[1]), {})[_ud[2]] = _ud[3]
                continue
            _gps = parse_gs_part_state(msg.data)
            if _gps is not None:
                _gc, _gk, _gv = _gps
                _gst = _gsstate.setdefault(_gc, {})
                if _gk == 'scale':
                    # one scale per part, its notes set one at a time or together
                    _sc = _gst.setdefault('scale', [0.0] * 12)
                    _sc[_gv[0]:_gv[0] + len(_gv[1])] = _gv[1]
                    sotas.setdefault(_gc, []).append((t, tuple(_sc)))
                else:
                    _gst[_gk] = _gv
                continue
            _gp = parse_gs_part(msg.data)
            if _gp is not None:
                # A PART PARAMETER: read as the MIDI message it is, next, in order
                _inj.extend(_gp[1])
                continue
            _m0 = parse_gs_map0(msg.data)
            if _m0 is not None:
                _map0[_m0[0]] = _m0[1]
                continue
            _ds = parse_gs_drum_setup(msg.data)
            if _ds is not None:
                # A DRUM MAP'S SETTING: every channel of that port playing the map
                _dport, _dm_, _dk, _dpar, _dv = _ds
                for _dc in range(16 * _dport, 16 * _dport + 16):
                    if _is_drums(_dc) and _rmap.get(_dc, 0) == _dm_:
                        dedit.setdefault(_dc, []).append((t, _seq, _dk, _dpar, _dv))
                continue
            _mt = _MTS.parse_mts(msg.data)
            if _mt is not None:
                mtsev.append((t, _seq, _mt))
                continue
            _so_ta = parse_sota(msg.data)
            if _so_ta is not None:
                _chs, _cents = _so_ta
                # A MIDI 2.0 SysEx belongs to its group, and so do the sixteen
                # channels its bitmap names.
                _g16 = 16 * (getattr(msg, 'group', 0) or 0)
                for _c in _chs:
                    sotas.setdefault(_c + _g16, []).append((t, tuple(_cents)))
        elif msg.type == 'aftertouch':
            ats.setdefault(msg.channel, []).append((t, msg.value))
            _cat_now[msg.channel] = msg.value
            if msg.channel in _cmx:
                _cmx_upd(t, msg.channel)
            _efx_cv(t, msg.channel, _GSX.SRC_CAF, msg.value)
        elif msg.type == 'polytouch':
            pts.setdefault((msg.channel, msg.note), []).append((t, msg.value))
            _pat_now.setdefault(msg.channel, {})[msg.note] = msg.value
            if msg.channel in _cmx:
                _cmx_upd(t, msg.channel)
        elif msg.type in ('pn_pitch', 'pn_bend', 'pn_bend_range', 'pn_mgmt'):
            _k = (msg.channel, msg.note)
            if msg.type == 'pn_pitch':
                pn['p725'].setdefault(_k, []).append((t, msg.semitones))
            elif msg.type == 'pn_bend':
                pn['bend'].setdefault(_k, []).append((t, msg.value))
            elif msg.type == 'pn_bend_range':
                pn['range'].setdefault(msg.channel, []).append((t, msg.semitones))
            elif msg.reset:
                pn['p725'].setdefault(_k, []).append((t, None))
                pn['bend'].setdefault(_k, []).append((t, 0.0))
        elif msg.type == 'note_on' and msg.velocity > 0:
            if getattr(msg, 'attr_pitch', None) is not None:
                pn['attr'][(msg.channel, msg.note, t)] = msg.attr_pitch
            # THE PATCH IS SNAPSHOTTED AT NOTE-ON, like the CCs beside it. It
            # used to be read from ch_prog at render time, which holds only the
            # LAST program change on each channel -- so a file that changes
            # patch mid-piece rendered every note with whatever it happened to
            # end on. passac.mid cycles channel 0 through strings, recorder,
            # clarinet, trumpet, organ and music box, and all 2161 notes came
            # out as strings.
            _np = _cur_prog(msg.channel)
            _vel = msg.velocity
            _gst = _gsstate.get(msg.channel)
            if _gst:
                # A GS PART'S KEY RANGE (outside it the part does not sound) and
                # its VELOCITY SENSE: depth scales the velocity (64 as is),
                # offset moves it (64 none) -- Roland's "how much velocity
                # affects the volume" and "how much it is boosted"
                if not _gst.get('klo', 0) <= msg.note <= _gst.get('khi', 127):
                    continue
                if _gst.get('vsd', 64) != 64 or _gst.get('vso', 64) != 64:
                    _vel = max(1, min(127, int(round(_vel * _gst.get('vsd', 64) / 64.0
                                                     + _gst.get('vso', 64) - 64))))
            on.setdefault((msg.channel, msg.note), []).append(
                (t, _vel, cv(msg.channel), _np))
            if _rcv.assign.get(msg.channel) == 0:
                single.setdefault((msg.channel, msg.note), []).append(t)
            if _mpe and _mpe.is_member(msg.channel) and not isinstance(_np, DrumProgram) \
                    and _np not in ch_progs.get(msg.channel, ()):
                ch_progs.setdefault(msg.channel, []).append(_np)
        elif msg.type == 'note_off' or (msg.type == 'note_on' and msg.velocity == 0):
            q = on.get((msg.channel, msg.note))
            if q:
                s, v, cvv, pg = q.pop(0)
                notes.append((msg.channel, msg.note, s, t, v, cvv, pg))
    # ch_progs is EVERY program a channel used, which the organ registration
    # pass needs: a channel that is an organ only part of the way through still
    # needs its registration rows built, and ch_prog alone (the last program)
    # would miss it -- a KeyError at render time once notes carry their own
    # patch. Channel 0 of passac.mid is a drawbar organ for exactly one section.
    for _c, _p in ch_prog.items():
        if not _is_drums(_c):
            ch_progs.setdefault(_c, []).append(_p)
    return (ch_prog, ch_progs, notes, ccs, t, _legato_ticks(mid), pws,
            (ats, pts, sotas, dict(rpns=rpns, master=master, gmon=gmon,
                                   pwseq=_pwseq, mts=mtsev, snd=sndev, pn=pn, single=single, msgr=msgrev,
                                   mpe=mpe_ev, dedit=dedit, uset=uset, efx=efxev, cmx=cmx)))


# What an MPE manager's control change does NOT copy to its members: the RPN
# machinery and bank select (the manager's own), CC74 (combined per note
# instead) and the mode messages (sent to the lowest member). live.py keeps
# the same list.
_MPE_NOT_FANNED = frozenset((0, 6, 32, 38, 74, 96, 97, 98, 99, 100, 101, 126, 127))


# LIVE'S TEMPLATES CARRY NO PART DRONE: a one-note template is its own whole
# phrase, so a note-wheel drone (the pungi's) would be baked into every note,
# under live's own wheel-chosen one -- two drones (Ben: "another G drone plays
# as a hold down a key"). live marks its template files with this marker; the
# bagpipe's are corked by its own CC1 = 0 instead, as before
NO_PART_DRONES = "tuning:no-part-drones"
# ...NOR THE UILLEANN'S CUT: a one-note template is a whole note, long enough
# to be cut, and live plays the flick itself (Live._cut_on) -- built with
# it, every live note was cut twice
NO_CUT = "tuning:no-cut"
# ...AND A HELD ROLL'S TEMPLATE IS ITS FIRST HIT (live.Patch._raw_template):
# live strikes the rest as the key is held (percussion_map.RollSteps), so a
# roll's note keeps only its first stroke -- the whole half-second roll of a
# break snare was 548k rows a key, 76 keys a melodic roll's
ROLL_FIRST = "tuning:roll-first"


def _has_marker(path, text):
    try:
        mid = _open_midi(path)
        return any(m.type == 'marker' and getattr(m, 'text', '') == text for m in mid)
    except Exception:
        return False


def _no_part_drones(path):
    """Does the file say its part drones are someone else's (live's)?"""
    return _has_marker(path, NO_PART_DRONES)


def _open_midi(path):
    """A path, a mido.MidiFile, or a MIDI 2.0 file (Clip File or raw UMP),
    which ump.UmpMidi presents in mido's shape -- see ump.py."""
    if hasattr(path, 'slots') or isinstance(path, PortedMidi):
        return path
    if isinstance(path, mido.MidiFile):
        # an in-memory file names its ports as a saved one does: an excerpt
        # or a test's file must not collapse port B onto port A
        return PortedMidi(path) if PortedMidi.uses_ports(path) else path
    import ump as _U
    with open(path, 'rb') as f:
        head = f.read(8)
    if _U.is_ump_file(head):
        return _U.UmpMidi.open(path)
    mid = mido.MidiFile(path)
    return PortedMidi(mid) if PortedMidi.uses_ports(mid) else mid


class _PortMsg(object):
    """A message on port B (or later): itself, its channel + 16 x port."""
    __slots__ = ("_m", "channel", "time")

    def __init__(self, m, channel, time):
        self._m, self.channel, self.time = m, channel, time

    def __getattr__(self, k):
        return getattr(self._m, k)

    def copy(self, **kw):
        ch = kw.pop("channel", self.channel)
        tm = kw.pop("time", self.time)
        return _PortMsg(self._m.copy(**kw) if kw else self._m, ch, tm)


def _gs_part_block(data):
    """True for a Roland GS DT1 message (41 dd 42 12) to a PART's block --
    40/50 1x (part settings), 2x (its controllers), 4x (its tone and EFX) --
    whose group the receiving port decides."""
    d = tuple(data)
    return (len(d) >= 8 and d[0] == 0x41 and d[2] == 0x42 and d[3] == 0x12
            and d[4] in (0x40, 0x50) and (d[5] & 0xF0) in (0x10, 0x20, 0x40))


class PortedMidi(object):
    """A MIDI 1.0 file whose tracks name a MIDI PORT (the FF 21 meta event),
    as a two-port Sound Canvas file does: Konami's SC-88Pro data plays 32
    parts, sixteen on each port, and read as one port they collapse onto each
    other. Each channel message is presented on channel + 16 x its track's
    port -- the flat channel MIDI 2.0's groups use already (ump.py) -- so the
    renderer reads 32 channels. Shaped as UmpMidi is: iterating gives seconds,
    .tracks one merged track in ticks for the legato pass."""

    def __init__(self, mid):
        self.ticks_per_beat = mid.ticks_per_beat
        ev = []
        for k, tr in enumerate(mid.tracks):
            at, port = 0, 0
            for m in tr:
                at += m.time
                if m.type == "midi_port":
                    port = m.port
                ev.append((at, k, m, port))
        ev.sort(key=lambda e: (e[0], e[1]))     # mido.merge_tracks' order
        self._ev = ev

    @staticmethod
    def uses_ports(mid):
        return any(m.type == "midi_port" and m.port for tr in mid.tracks for m in tr)

    def _msgs(self, seconds):
        tempo, last = 500000, 0
        for at, _k, m, port in self._ev:
            dt = at - last
            last = at
            d = mido.tick2second(dt, self.ticks_per_beat, tempo) if seconds else dt
            if m.type == "set_tempo":
                tempo = m.tempo
            if hasattr(m, "channel") and not m.is_meta:
                yield _PortMsg(m, m.channel + 16 * port, d)
            elif port and m.type == "sysex" and _gs_part_block(m.data):
                # A PART'S EXCLUSIVE AT PORT B. "Exclusive data received at
                # MIDI IN B is passed to Group B Parts", and 50 00 00 is "the
                # Parts of the other Group than the MIDI IN that the data was
                # received at" (SC-88 Pro owner's manual, "Exclusive data
                # addresses") -- so at port B, 40 is group B and 50 group A.
                # Read as port A's, SENSATIO's 40 4A-4F 22 put its guitar
                # multi-effect on A11-A16 (choir, piano, strings) and left
                # the guitars B11-B16 dry. Swapped here, every reader below
                # sees the address as port A would have. The system blocks
                # (40 00-03: master, reverb/chorus, EQ, the EFX) are one set
                # here, and keep their address.
                d0 = list(m.data)
                d0[4] ^= 0x10
                yield m.copy(data=d0, time=d)
            else:
                yield m.copy(time=d)

    def __iter__(self):
        return self._msgs(True)

    @property
    def tracks(self):
        return [list(self._msgs(False))]

# ---- GM2 Scale/Octave Tuning Adjust -----------------------------------------
# Twelve cent offsets, one per pitch class, applied to a set of channels. It is
# the standard, portable way to put a TEMPERAMENT in a MIDI file, and nothing
# here spoke it -- which is why John Sankey's bwv847.mid smuggles his tuning
# through one-pitch-class-per-channel static pitch bend instead. There was no
# other way to say it.
#
#   1-byte  F0 7E <dev> 08 08 <ff> <gg> <hh> <ss x 12> F7
#           ss 0x00..0x7F  ->  -64..+63 cents, 0x40 = 0
#   2-byte  F0 7E <dev> 08 09 <ff> <gg> <hh> <ss tt x 12> F7
#           14-bit 0x0000..0x3FFF -> -100..+100 cents, 0x2000 = 0
#
# ff/gg/hh is a 3-byte channel bitmap: ff bits 0-1 are channels 14-15, gg is
# 7-13, hh is 0-6. 7F in the device byte is "all devices". The realtime form
# (7F instead of 7E) is the same payload and means "take effect now" -- which
# offline is the same thing, so both are accepted.
SOTA_NONREALTIME = 0x7E
SOTA_REALTIME = 0x7F


def _sota_channels(ff, gg, hh):
    """The 3-byte channel bitmap, as a set of 0-based channels."""
    out = set()
    for b in range(2):
        if ff & (1 << b):
            out.add(14 + b)
    for b in range(7):
        if gg & (1 << b):
            out.add(7 + b)
        if hh & (1 << b):
            out.add(b)
    return out


def in_order(evs):
    """Controller events sorted by TIME ONLY, stably -- so events that share a
    tick keep the order the file sent them.

    sorted() on the bare (t, cc, v) tuples broke ties on the VALUE: a pedal
    down and a pedal up on one tick always came out up-then-down, whatever the
    file said, so a pedal pressed on the last tick of a bar and released on
    the same one ended the bar held. `ccs` is appended in message order, and
    Python's sort is stable, so sorting on the time alone is the whole fix.
    The same bug class as GM System On's tie-break, one layer down.
    """
    return sorted(evs, key=lambda e: e[0])


# CC91 FOLLOWS THE SONG. A send was each channel's FIRST CC91, held for the
# whole piece; six of seven Sound Canvas files here move it as they go (Tokei,
# River, SENSATIO, 421 changes), the arranger setting a section's depth. A
# channel whose CC91 changes has steps: (onset samples, distance multiples),
# the value before its first change being its first, as before -- so a file
# that sends one CC91 renders as it did. Each note stands at the distance its
# onset finds (_src_dist), and the send bus weights each row by its onset.
def send_steps(ccs, sr, nominal):
    """{channel: (onsets in samples, multiples)} for the channels whose CC91
    changes; the others keep one send (the _REVERB_CH dict)."""
    out = {}
    for ch, evs in ccs.items():
        v = [(t, x) for t, cc, x in in_order(evs) if cc == 91]
        if len({x for _, x in v}) > 1:
            out[ch] = (np.array([int(round(t * sr)) for t, _ in v], np.int64),
                       np.array([x / float(nominal) for _, x in v], np.float64))
    return out


def step_at(st, n):
    """A step table's value at sample(s) n: the last change at or before it,
    and before the first, the first."""
    i = np.searchsorted(st[0], np.asarray(n), side='right') - 1
    return st[1][np.maximum(i, 0)]


def send_weights(rs, steps, mch, non):
    """Each row's reverb send: its channel's, at the row's onset where the
    channel's CC91 changes (send_steps), else the channel's one value."""
    mch = np.asarray(mch)
    g = np.ones(len(mch), np.float32)
    for c in np.unique(mch):
        m = mch == c
        st = steps.get(int(_GSX.part_of(int(c)))) if steps else None
        g[m] = step_at(st, np.asarray(non)[m]) if st is not None else (rs or {}).get(int(c), 1.0)
    return g


def send_values(rs, steps, heard):
    """Every send the channels heard stand at -- more than one, and the room
    needs a send bus of its own."""
    out = set()
    for c in heard:
        st = steps.get(int(_GSX.part_of(int(c)))) if steps else None
        out |= set(st[1].tolist()) if st is not None else {(rs or {}).get(int(c), 1.0)}
    return out


# A pending CC84 cancelled by CC121. Not a note number -- a controller value
# never exceeds 127 -- so it can ride in `ccs` in message order and be told
# apart from a real source note by the one reader that cares.
CC84_CANCEL = 128

# A valved gliss leaves the note it arrives at at least this much of itself:
# 60 ms or a fifth of the note, whichever is longer. Below that the arrival is
# not a note any more, just the last step of the run.
GLISS_ARRIVAL_S = 0.06
GLISS_ARRIVAL_FRAC = 0.2


def uniq_programs(plist):
    """A channel's programs, each (program, variation) once, in the order first
    played. dict.fromkeys would not do: a VariationProgram is equal to its bare
    program, so it kept a channel's first variation of a program alone -- 100.4
    Choir Stab hid 100.8 Org Bell's organ (its registration, its wind) after it."""
    seen = {}
    for q in plist:
        seen.setdefault((int(q), getattr(q, 'variation', 0)), q)
    return list(seen.values())


def voice_classes(prog):
    """The voice classes a program change brings onto a channel: its own, and a
    LAYERED variation's layers' (patch_map.layer_class) -- an organ can be a
    layer of a tone whose own class is not one (Technorg Hit: the orchestra hit
    with an organ stab), and its registration and wind are the organ's."""
    out = [property_class_for_program(prog)]
    for lp in (layers_of(prog) or ()):
        out.append(layer_class(lp[0], 60))
    # ...and a tone whose class is a function of the KEY (a menu, patch_map.
    # kit_menu: a different drum on each; a register-routed ensemble): every
    # key's -- Rev.ClapMenu's clap hit is the orchestra hit's, registered
    _v = getattr(prog, 'variation', 0)
    if _v and not isinstance(__import__('patch_map').VARIATIONS.get((int(prog) & 0x7F, _v), type), type):
        out.extend(property_class_for_note(prog, _n) for _n in range(128))
    return out


def organ_family(cls):
    """The registered instrument a voice belongs to -- the class that defines
    its stop ranks (the tonewheel, the harmonium, the church organ, the
    harpsichord): what a channel's registration tables are kept per."""
    return next((k for k in cls.__mro__ if 'stop_ranks' in vars(k)), cls).__name__


def parse_gm_on(data):
    """True for GM System On (7E dd 09 01) or GM 2 System On (7E dd 09 03).

    Any device id: a file addresses "all devices" as 7F, but one aimed at id
    10 is not addressed to somebody else -- there is nobody else here.
    """
    return gm_on_level(data) is not None


def gm_on_level(data):
    """1 for GM System On, 2 for GM 2 System On, None for anything else."""
    d = tuple(data)
    if len(d) >= 4 and d[0] == 0x7E and d[2] == 0x09:
        return {0x01: 1, 0x03: 2}.get(d[3])
    return None


# THE STANDARD: the Sound Canvas map a part's map 0 plays (TONE MAP-0 NUMBER,
# SC-8850 owner's manual, MIDI implementation 40 4x 01) where a file does not
# set it per part -- 0 ours (patch_map.map_bank), 1 SC-55, 2 SC-88, 3 SC-88
# Pro, 4 SC-8850. `blockrender.py ... --map N`, or TUNING_MAP.
DEFAULT_MAP = int(os.environ.get('TUNING_MAP', '0') or 0)
# THE CM-64 SOUND MAP (--map cm64; TUNING_CM64=1): a file written for Roland's
# CM-64 sends no bank select -- it plays what the module is. A Sound Canvas's
# "Init CM-64" (SC-88Pro OM p.114) sets every part, here sent before the
# file's first message (CM64_INIT): parts 1-9 the MT-32 set (bank 127), part
# 10 the CM-64/32L set, parts 11-16 the CM-32P's (bank 126), each its pan,
# reverb 64, chorus 0 and a bend range of 12; banks read in the SC-55 map.
# And its PAN THE CM-64's, not the Sound Canvas's: "this unit's pan settings
# are opposite to those of the CM-64" (p.115), so every pan is mirrored.
# The CM-64's own exclusives change nothing, as on the Sound Canvas
CM64 = os.environ.get('TUNING_CM64', '') == '1'
# ...and the mod wheel's LFO pitch depth the map sets every part ("Mod LFO
# Pch: +4"; cents, the pitch unit -- Ben), in the controller matrix's cell
CM64_MOD_PITCH_CENTS = 4.0
# (each part's (bank, program, pan): the table's, PC and pans as GS values)
CM64_PARTS = ((127, 0, 64), (127, 68, 54), (127, 48, 54), (127, 95, 54), (127, 78, 54), (127, 41, 18),
              (127, 3, 91), (127, 110, 1), (127, 122, 127), (0, 127, 64),
              (126, 27, 64), (126, 29, 81), (126, 0, 64), (126, 37, 99), (126, 13, 27), (126, 46, 45))


def cm64_pan(v):
    """A CM-64's pan as the Sound Canvas's (mirrored: L64 R63 about 64)."""
    return max(0, min(127, 128 - int(v)))


# ...AND THE MT-32's VELOCITY (TUNING_MT32_VEL=0 off): an MT-32 spans about
# 30 dB over its velocities, our GM law 84, so v -> 3/4 v + 32 (mt32mux's
# 'scummvm', Ben's on Jupiter) -- exactly a GS part's VELOCITY SENSE depth 48
# / offset 96 (v*48/64 + 96-64), so set as that: a part parameter, the
# reader's and live's own law. Roland's Init CM-64 leaves it 64/64; its
# manual only says the velocity response differs "slightly" from the CM-64's
CM64_VELOCITY = os.environ.get('TUNING_MT32_VEL', '') != '0'


def cm64_init():
    """The messages "Init CM-64" amounts to, every part's: its bank (CC0, the
    SC-55 map's CC32 1), program, pan (a CM-64's, mirrored as the file's
    are), level 100, reverb 64, chorus 0, bend range 12 (RPN 0, then null),
    and the MT-32's velocity as each part's velocity sense (CM64_VELOCITY)."""
    out = []
    for ch, (bank, prog, pan) in enumerate(CM64_PARTS):
        cc = lambda c, v: mido.Message('control_change', channel=ch, control=c, value=v, time=0)
        if ch != 9:
            out += [cc(0, bank), cc(32, 1)]
        out += [mido.Message('program_change', channel=ch, program=prog, time=0),
                cc(7, 100), cc(10, cm64_pan(pan)), cc(91, 64), cc(93, 0),
                cc(101, 0), cc(100, 0), cc(6, 12), cc(38, 0), cc(101, 127), cc(100, 127)]
        if CM64_VELOCITY:
            blk = 0 if ch == 9 else ch + 1 if ch < 9 else ch
            for ad, v in ((0x1A, 48), (0x1B, 96)):
                cs = (128 - (0x40 + (0x10 | blk) + ad + v) % 128) % 128
                out.append(mido.Message('sysex', data=[0x41, 0x10, 0x42, 0x12, 0x40, 0x10 | blk, ad, v, cs], time=0))
    return out


MAP_WORDS = {'ours': 0, 'sc55': 1, 'sc-55': 1, 'sc88': 2, 'sc-88': 2, 'sc88pro': 3, 'sc-88pro': 3,
             'sc8850': 4, 'sc-8850': 4}


def map_number(s):
    """A standard as --map names it: a word of MAP_WORDS or the map's number."""
    s = str(s).strip().lower().replace(' ', '')
    n = MAP_WORDS.get(s, MAP_WORDS.get(s.replace('-', '')))
    if n is None:
        n = int(s) if s.isdigit() else -1
    if not 0 <= n <= 4:
        raise ValueError("--map: ours, sc55, sc88, sc88pro, sc8850 or 0-4, not %r" % s)
    return n


def parse_gs_map0(data):
    """(channel, map) for a part's TONE MAP-0 NUMBER, or None.

    F0 41 dd 42 12 4b 4p 01 mm cs F7 (b 0 port A, 1 port B: channel + 16; p
    the GS part, 0 part 10): the map 1-4 that map 0 means on that part."""
    d = tuple(data)
    if not (len(d) >= 8 and d[0] == 0x41 and d[2] == 0x42 and d[3] == 0x12
            and d[4] in (0x40, 0x50) and d[5] >> 4 == 4 and d[6] == 0x01 and 1 <= d[7] <= 4):
        return None
    blk = d[5] & 0x0F
    return (9 if blk == 0 else (blk - 1 if blk <= 9 else blk)) + (16 if d[4] == 0x50 else 0), d[7]


def parse_gs_reset(data):
    """True for Roland's GS Reset, F0 41 dd 42 12 40 00 7F 00 41 F7.

    "A command message that resets the internal settings of a device to the GS
    initial state" (VE-GS Pro MIDI Implementation), and the one that turns bank
    select ON where GM System On turns it off. Any device id, as parse_gm_on.
    The checksum is not checked: a wrong one addressed to this device is still
    a reset somebody meant.
    """
    d = tuple(data)
    if not (len(d) >= 8 and d[0] == 0x41 and d[2] == 0x42 and d[3] == 0x12):
        return False
    # ...and the SC-88's SYSTEM MODE SET, F0 41 dd 42 12 00 00 7F mm cs F7
    # (mm 0 one module, 1 two): "the SC-88 will be reset", and the file sends
    # it in GS Reset's place -- six of the seven Sound Canvas files scanned do
    return d[4:7] == (0x40, 0x00, 0x7F) and d[7] == 0x00 or d[4:7] == (0x00, 0x00, 0x7F)


# THE HAMMER-ON (hammer_legato). Chosen, by the physics' sign and not fitted:
# the finger costs the string a little (3 dB), and its onset is a fingertip's,
# not a pick's -- 6 ms at first, 12 by Ben's ear on Tokei's side guitar ("it
# works... could be even softer"), against the pick's 2.
HAMMER_LOSS_DB = 3.0
HAMMER_GAIN = 10.0 ** (-HAMMER_LOSS_DB / 20.0)
HAMMER_ATTACK_S = 0.012


# GS's DRUM INSTRUMENT NRPNs (VE-GS Pro MIDI Implementation): MSB -> what it
# sets of the instrument on key LSB. Pitch is relative (40H = 0, semitones);
# the rest absolute, replacing the instrument's preset.
GS_DRUM_NRPN = {0x18: 'pitch', 0x1A: 'level', 0x1C: 'pan', 0x1D: 'reverb',
                0x1E: 'chorus', 0x1F: 'delay'}
_GS_DRUM_SETUP = {1: 'note', 2: 'level', 3: 'group', 4: 'pan', 5: 'reverb',
                  6: 'chorus', 7: 'rxoff', 8: 'rxon', 9: 'delay'}


def parse_gs_drum_setup(data):
    """(port, map, key, param, value) for a GS DRUM SETUP parameter, or None.

    F0 41 dd 42 12 4b mp rr vv cs F7 (b 1 port A, 5 port B; m the drum map,
    0 MAP1 or 1 MAP2; p the parameter): the per-key settings the drum NRPNs
    also reach, addressed by map rather than channel. PLAY NOTE NUMBER is the
    pitch as a note number -- returned here as semitones from the key, as the
    NRPN's relative pitch is."""
    d = tuple(data)
    if not (len(d) >= 8 and d[0] == 0x41 and d[2] == 0x42 and d[3] == 0x12
            and d[4] in (0x41, 0x51) and (d[5] >> 4) in (0, 1)):
        return None
    par = _GS_DRUM_SETUP.get(d[5] & 0x0F)
    if par is None:
        return None
    key, v = int(d[6]), int(d[7])
    if par == 'note':
        return (1 if d[4] == 0x51 else 0), d[5] >> 4, key, 'pitch', v - key
    return (1 if d[4] == 0x51 else 0), d[5] >> 4, key, par, v


_GS_USER_DRUM = {1: 'note', 2: 'level', 3: 'group', 4: 'pan', 5: 'reverb', 6: 'chorus',
                 7: 'rxoff', 8: 'rxon', 9: 'delay', 0xA: 'src_map', 0xB: 'src_set', 0xC: 'src_note'}
USER_DRUM_SETS = (64, 65)        # GS's user sets 65 and 66, as programs


def parse_gs_user_drum(data):
    """(set 0/1, key, param, value) for a GS USER DRUM SET parameter
    (F0 41 dd 42 12 21 dp rr vv cs F7), or None."""
    d = tuple(data)
    if not (len(d) >= 8 and d[0] == 0x41 and d[2] == 0x42 and d[3] == 0x12 and d[4] == 0x21
            and (d[5] >> 4) in (0, 1)):
        return None
    par = _GS_USER_DRUM.get(d[5] & 0x0F)
    return None if par is None else (d[5] >> 4, int(d[6]), par, int(d[7]))


def user_drum(uset, prog, key):
    """For a key of user drum set `prog` (64/65): (source set, source note,
    {its own settings, as drum_edit_at's}) or None if the set leaves it unset.
    PLAY NOTE is the key's pitch as a note number, so its pitch is play - source."""
    u = uset.get((int(prog) - USER_DRUM_SETS[0], key))
    if not u or 'src_note' not in u:
        return None
    sn = u['src_note']
    own = {k: u[k] for k in ('level', 'pan', 'rxon') if k in u}
    if 'note' in u:
        own['pitch'] = u['note'] - sn
    return u.get('src_set', 0), sn, own


def drum_edit_at(edits, key, t):
    """{param: value} in force for drum key `key` at time t, from a channel's
    edit timeline (parse's dedit): the last of each since the last reset."""
    st = {}
    for et, _sq, k, par, v in edits:
        if et > t + 1e-9:
            break
        if par == 'reset':
            st = {}
        elif k == key:
            st[par] = v
    return st


# GS TONE MODIFY 1-8 (40 1x 30-37) as the CCs their NRPNs are (VE-GS Pro MIDI
# Implementation: vibrato rate, depth, TVF cutoff, resonance, attack, decay,
# release, vibrato delay)
GS_TONE_MODIFY_CC = (76, 77, 74, 71, 73, 75, 72, 78)


def parse_gs_part_state(data):
    """(channel, what, value) for a GS PART parameter that no MIDI message
    carries, or None: VELOCITY SENSE DEPTH / OFFSET (1A/1B, 'vsd'/'vso'),
    KEYBOARD RANGE LOW / HIGH (1D/1E, 'klo'/'khi') -- each a number -- and
    SCALE TUNING C..B (40-4B, 'scale': (first note, cents...), one DT1 or
    several at once). The parse loop holds them per channel and applies them
    at note-on; the scale goes to the scale/octave tuning (sotas)."""
    d = tuple(data)
    if not (len(d) >= 9 and d[0] == 0x41 and d[2] == 0x42 and d[3] == 0x12
            and d[4] in (0x40, 0x50) and d[5] >> 4 == 1):
        return None
    blk = d[5] & 0x0F
    ch = (9 if blk == 0 else (blk - 1 if blk <= 9 else blk)) + (16 if d[4] == 0x50 else 0)
    a, body = d[6], d[7:-1]                 # the values, without the checksum
    kind = {0x1A: 'vsd', 0x1B: 'vso', 0x1D: 'klo', 0x1E: 'khi'}.get(a)
    if kind is not None and body:
        return ch, kind, int(body[0])
    if 0x40 <= a <= 0x4B and body:
        return ch, 'scale', (a - 0x40, tuple(float(x) - 64.0 for x in body[:0x4C - a]))
    return None


def parse_gs_part(data):
    """(channel, [mido messages]) for a GS PART parameter that has a MIDI
    message of its own, or None: the part's level, pan, reverb and chorus
    sends, tone, mono/poly and key shift are what CC7, CC10, CC91, CC93, CC0 +
    program change, CC126/127 and RPN 0/2 set -- so they are read as those,
    through the same code, and nothing new decides what they mean.

    F0 41 dd 42 12 4b 1p aa vv [ww] cs F7, b 0 port A / 1 port B (address 40 /
    50), p the GS part (0 is part 10). Port B's channels are 16-31, carried
    as PortedMidi carries them."""
    d = tuple(data)
    if not (len(d) >= 8 and d[0] == 0x41 and d[2] == 0x42 and d[3] == 0x12
            and d[4] in (0x40, 0x50) and d[5] >> 4 in (1, 2, 4)):
        return None
    blk = d[5] & 0x0F
    ch = (9 if blk == 0 else (blk - 1 if blk <= 9 else blk)) + (16 if d[4] == 0x50 else 0)
    a, v = d[6], d[7]
    C = lambda cc, val: ('control_change', dict(control=cc, value=max(0, min(127, val))))
    if d[5] >> 4 == 4:
        # TONE MAP NUMBER (40 4x 00, "= CC#32 : Bank number LSB", SC-8850
        # owner's manual): 0 SELECTED -- the part's map 0 -- or a map, 1-4.
        # The rest of the 4x block (the EFX, EQ, outputs) is read elsewhere
        if a != 0x00 or v > 4:
            return None
        msgs = [C(32, v)]
    elif d[5] >> 4 == 2:
        # THE CONTROLLERS' DESTINATIONS (40 2x): the two our voices have as
        # messages. BEND PITCH CONTROL is the bend range (RPN 0/0); MOD LFO1
        # PITCH DEPTH, 0-600 cents, the mod wheel's vibrato (RPN 0/5, GM 2's
        # modulation depth range). The rest move a Sound Canvas's own TVF,
        # TVA and LFOs, which these voices are not built from.
        if a == 0x10:
            msgs = [C(101, 0), C(100, 0), C(6, max(0, min(24, v - 0x40))), C(38, 0),
                    C(101, 127), C(100, 127)]
        elif a == 0x04:
            _ct = v * 600.0 / 127.0
            msgs = [C(101, 0), C(100, 5), C(6, int(_ct // 100)),
                    C(38, int(round((_ct % 100.0) * 128.0 / 100.0))), C(101, 127), C(100, 127)]
        else:
            return None
    elif a == 0x00 and len(d) >= 9:                     # TONE NUMBER: CC00, then the program
        msgs = [C(0, v), ('program_change', dict(program=d[8]))]
    elif a == 0x13:                                     # MONO/POLY
        msgs = [C(126, 1) if v == 0 else C(127, 0)]
    elif a == 0x16:                                     # PITCH KEY SHIFT, 28-58 about 40
        msgs = [C(101, 0), C(100, 2), C(6, 64 + max(-24, min(24, v - 0x40))), C(101, 127), C(100, 127)]
    elif a == 0x19:                                     # PART LEVEL
        msgs = [C(7, v)]
    elif a == 0x1C:                                     # PART PANPOT (0 random: centre)
        msgs = [C(10, v or 64)]
    elif a == 0x21:                                     # CHORUS SEND LEVEL
        msgs = [C(93, v)]
    elif a == 0x22:                                     # REVERB SEND LEVEL
        msgs = [C(91, v)]
    elif a == 0x2C:                                     # DELAY SEND LEVEL (the SC-88's CC94)
        msgs = [C(94, v)]
    elif a == 0x2A and len(d) >= 10:                    # PITCH FINE TUNE (= RPN 1), MSB LSB
        msgs = [C(101, 0), C(100, 1), C(6, v), C(38, d[8]), C(101, 127), C(100, 127)]
    elif 0x30 <= a <= 0x37:
        # TONE MODIFY 1-8 (=NRPN 8, 9, 20H, 21H, 63H, 64H, 66H, 0AH): the
        # sound controllers the NRPNs are read as (tonelib.GS_SOUND_NRPN)
        msgs = [C(GS_TONE_MODIFY_CC[a - 0x30], v)]
    else:
        return None
    out = []
    for typ, kw in msgs:
        m = mido.Message(typ, channel=ch & 15, time=0, **kw)
        out.append(_PortMsg(m, ch, 0) if ch >= 16 else m)
    return ch, out


def parse_gs_rhythm_part(data):
    """(channel, mode) for GS's USE FOR RHYTHM PART, or None.

    F0 41 dd 42 12 4b 1p 15 mm cs F7: part p of block b (40 port A, 50 port B
    -- channel + 16) a drum part (mm 1 or 2, the SC-88's two drum maps) or a
    melodic one (0). The GS part numbering: p 0 is part 10, 1-9 parts 1-9,
    A-F parts 11-16 -- each on its own channel by default. Files put a kit on
    channel 11, 12, or 9 this way (Falcom, Konami); channel 10 can be made
    melodic.
    """
    d = tuple(data)
    if not (len(d) >= 8 and d[0] == 0x41 and d[2] == 0x42 and d[3] == 0x12
            and d[4] in (0x40, 0x50) and d[5] >> 4 == 1 and d[6] == 0x15):
        return None
    blk = d[5] & 0x0F
    ch = 9 if blk == 0 else (blk - 1 if blk <= 9 else blk)
    return ch + (16 if d[4] == 0x50 else 0), int(d[7])


def parse_master(data):
    """('vol', gain) / ('fine', cents) / ('coarse', semitones), or None.

    Universal Realtime Device Control, F0 7F dd 04 xx ll mm F7:
      01  Master Volume          14-bit, the CC7 law (tonelib.master_volume_gain)
      03  Master Fine Tuning     14-bit, +/-100 cents about 2000H
      04  Master Coarse Tuning   MSB only, semitones about 40H

    Roland's VE-GS Pro receives only the first of these, and says so, so fine
    and coarse follow the MIDI definition rather than a reference device.
    Anything else returns None and is ignored silently, like every other
    message for a machine this is not.
    """
    d = tuple(data)
    # ROLAND'S OWN, the GS system parameters (F0 41 dd 42 12 40 00 aa .. F7):
    #   40 00 00  MASTER TUNE   four nibbles, 0018-07E8 about 0400: -100.0 ..
    #                           +100.0 cents in tenths
    #   40 00 04  MASTER VOLUME 0-127 (127 at power-on), the universal law
    #   40 00 05  MASTER KEY-SHIFT  28-58 about 40: semitones
    # Sensation (Konami's SC-88Pro data) fades out on 111 of the volume
    if len(d) >= 8 and d[0] == 0x41 and d[2] == 0x42 and d[3] == 0x12 and d[4:6] == (0x40, 0x00):
        if d[6] == 0x04:
            return ('vol', T.master_volume_gain(d[7] << 7 | d[7]))
        if d[6] == 0x05:
            return ('coarse', float(max(0x28, min(0x58, d[7])) - 0x40))
        if d[6] == 0x00 and len(d) >= 11:
            nib = (d[7] & 15) << 12 | (d[8] & 15) << 8 | (d[9] & 15) << 4 | (d[10] & 15)
            return ('fine', (max(0x18, min(0x7E8, nib)) - 0x400) / 10.0)
        return None
    if len(d) < 6 or d[0] != 0x7F or d[2] != 0x04:
        return None
    ll, mm = d[4], d[5]
    if d[3] == 0x01:
        return ('vol', T.master_volume_gain(mm << 7 | ll))
    if d[3] == 0x03:
        return ('fine', ((mm << 7 | ll) - 8192) / 8192.0 * 100.0)
    if d[3] == 0x04:
        return ('coarse', float(mm - 64))
    return None


def master_message(kind, value, device=0x7F):
    """The bytes for one master message, BETWEEN F0 and F7 -- for tests and
    examples, so nothing writes these by hand and gets the order wrong."""
    if kind == 'vol':
        v = int(round((max(0.0, min(1.0, value)) ** 0.5) * 16383))
        return [0x7F, device, 0x04, 0x01, v & 0x7F, v >> 7]
    if kind == 'fine':
        v = int(round(value / 100.0 * 8192.0)) + 8192
        v = max(0, min(16383, v))
        return [0x7F, device, 0x04, 0x03, v & 0x7F, v >> 7]
    if kind == 'coarse':
        return [0x7F, device, 0x04, 0x04, 0x00, int(value) + 64]
    raise ValueError(kind)


def parse_sota(data):
    """(channels, [12 cents]) from a sysex payload, or None if it is not one.

    `data` is mido's view: the bytes BETWEEN F0 and F7, so it starts at the
    manufacturer/universal id. Anything that is not a Scale/Octave Tuning
    Adjust returns None and must be ignored silently -- a Roland GS or Yamaha
    XG header in a file is a message for a different machine, not a malformed
    one.
    """
    d = tuple(data)
    if len(d) < 7 or d[0] not in (SOTA_NONREALTIME, SOTA_REALTIME):
        return None
    if d[2] != 0x08 or d[3] not in (0x08, 0x09):
        return None
    chans = _sota_channels(d[4], d[5], d[6])
    body = d[7:]
    if d[3] == 0x08:
        if len(body) < 12:
            return None
        cents = [float(b) - 64.0 for b in body[:12]]
    else:
        if len(body) < 24:
            return None
        cents = [((body[2 * i] << 7 | body[2 * i + 1]) - 8192) / 8192.0 * 100.0
                 for i in range(12)]
    return chans, cents


def sota_message(cents, channels=range(16), two_byte=True, realtime=False):
    """A mido sysex carrying twelve cent offsets. The inverse of parse_sota.

    This is the half with a payoff: the renderer's own tuners are finer than
    twelve cents-per-pitch-class, so reading this is a convenience, but WRITING
    it lets a temperament travel to any GM2 instrument. See
    examples/tuning_sysex.py.
    """
    ff = gg = hh = 0
    for c in channels:
        if 14 <= c <= 15:
            ff |= 1 << (c - 14)
        elif 7 <= c <= 13:
            gg |= 1 << (c - 7)
        elif 0 <= c <= 6:
            hh |= 1 << c
    out = [SOTA_REALTIME if realtime else SOTA_NONREALTIME, 0x7F, 0x08,
           0x09 if two_byte else 0x08, ff, gg, hh]
    for c in cents[:12]:
        if two_byte:
            v = int(round(max(-100.0, min(100.0, c)) / 100.0 * 8192.0)) + 8192
            v = max(0, min(0x3FFF, v))
            out += [(v >> 7) & 0x7F, v & 0x7F]
        else:
            out.append(max(0, min(127, int(round(c)) + 64)))
    return out


# THE RENDER ENDS WHEN THE MUSIC DOES, NOT WHEN THE FILE DOES. It used to
# stop one second after the last MIDI event, whatever was still sounding: a
# crash on the final beat was cut 14 dB down at 1.25 s, and the room tail,
# added after, rang on past the cut (Ben: "crashes at the end of a recording
# seem to be stopped short, then the room tail hangs"). Every partial's
# envelope is known in closed form (voice_partial.inc's AMP), so the render
# runs on to the last sample any partial is still above RING_FLOOR -- an
# absolute level, -100 dB on the output scale, so the streaming renderer,
# which never sees the whole table at once, reaches the same length. A
# one-shot's note is a fixed 8 s; this ends it where it has actually died.
RING_FLOOR = 1e-5
RING_MAX = 30.0              # seconds past the file's end, at most


def _xlog(x):
    """log over an array as libm does it (native.xlog): numpy's SIMD log is a
    last bit away on a fifth of values, and differently on another machine;
    numpy's where the native library is not there."""
    try:
        import native as _NVX
        return _NVX.xlog(x)
    except ImportError:
        return np.log(x)


def ring_last(r):
    """The last sample any of these partials sounds above RING_FLOOR: rows as
    a dict of columns (numpy arrays or array.array). 0 if none does."""
    a = np.maximum(np.abs(np.asarray(r['aL'], np.float64)), np.abs(np.asarray(r['aR'], np.float64)))
    if not len(a):
        return 0
    sl = np.asarray(r['sus'], np.float64)
    af = np.asarray(r['aft'], np.float64)
    out = np.zeros(len(a))
    with np.errstate(divide='ignore', invalid='ignore'):
        t = np.zeros(len(a))
        for c, lr in (((1.0 - sl) * (1.0 - af) * a, np.asarray(r['logr'], np.float64)),
                      ((1.0 - sl) * af * a, np.asarray(r['logrA'], np.float64))):
            loud = c > RING_FLOOR
            tt = np.where(lr > 0.0, _xlog(np.where(loud, c, 1.0) / RING_FLOOR) / np.where(lr > 0.0, lr, 1.0), np.inf)
            t = np.maximum(t, np.where(loud, tt, 0.0))
        # a sustain above the floor holds until the release
        t = np.where(sl * a > RING_FLOOR, np.inf, t)
    non = np.asarray(r['non'], np.float64)
    stop = np.asarray(r['noff'], np.float64) + np.asarray(r['re'], np.float64)
    out = np.minimum(stop, non + t * SR)
    out = np.where(a > RING_FLOOR, out, 0.0)
    out += np.maximum(np.asarray(r['delL'], np.float64), np.asarray(r['delR'], np.float64))
    return int(np.ceil(out.max()))


def bend_blocks(events, nblk):
    """Per-block (mean ratio, cumulative extra phase) for one channel's bend.

    THE BEND IS A RATIO, so the extra phase a partial of angular frequency w
    accrues over block k is w*(r_k - 1)*BLK -- and w factors out. The cumulative
    term is therefore PARTIAL-INDEPENDENT, which is the whole reason a channel
    needs two rows rather than two per partial, and the reason the kernel can
    stay stateless.

    NOT onepole_blocks, which is the other per-block control in this file. Its
    TAU is a model of a swell shutter's and a fader's mechanical inertia. A
    pitch wheel is a sprung lever and MIDI pitch bend is a zero-order hold
    between messages -- and A-Team.mid, the only real bend in the corpus,
    writes one message every 11.4 ms against a block of 11.6. Smoothing that
    would round off the only gesture there is.

    r is the block's exact MEAN of the step function the file wrote, and C is
    the running sum of those same means -- computed FROM C rather than beside
    it, so C[b+1] == C[b] + (r[b]-1)*BLK holds by construction and not by care.
    That identity is what makes the phase continuous across a step in the
    wheel: a bend is a chirp and not a click only because of it. Same argument
    as the vibrato's block-mean frequency in synthkernel.c.

    THE STATIC PART IS NOT IN HERE. A bend that never moves is folded into f0
    instead (see the tuning/gesture split in prepare), and that is a numerical
    requirement, not a tidiness one: C grows without bound while a bend is
    held, and a -11.7 cent offset over a ten-minute piece accumulates some
    180,000 samples of phase. In float32 the rounding there lands as a phase
    step per block -- an audible buzz. Here C only ever carries excursions.
    """
    ev = sorted(events)
    edges = np.arange(nblk + 1, dtype=np.float64) * BLK / SR
    # I(t) = integral of (r-1) dt, in SECONDS, over the step function
    ts = np.array([0.0] + [t for t, _ in ev], np.float64)
    rs = np.array([1.0] + [r for _, r in ev], np.float64)
    # cumulative integral at each event time
    seg = np.diff(ts, append=max(edges[-1], ts[-1]) + 1.0)
    acc = np.concatenate(([0.0], np.cumsum((rs - 1.0) * seg)))
    i = np.searchsorted(ts, edges, side='right') - 1
    I = acc[i] + (rs[i] - 1.0) * (edges - ts[i])
    C = I * SR                                  # samples of extra phase
    r = 1.0 + np.diff(C) / float(BLK)
    return r.astype(np.float32), C[:nblk].astype(np.float64)


def onepole_blocks(events, nblk, default):
    # libm's exp (native.xexp), not numpy's SIMD one: the gates and the swell
    # are nvrender's too (native/organrows.cpp)
    import native as _NVX
    bc = (np.arange(nblk) + 0.5) * BLK / SR
    out = np.empty(nblk, np.float32); segs = [(0.0, default)] + list(events); v = default
    for k, (t0, target) in enumerate(segs):
        t1 = segs[k + 1][0] if k + 1 < len(segs) else 1e18
        m = (bc >= t0) & (bc < t1); out[m] = target + (v - target) * _NVX.xexp(-(bc[m] - t0) / TAU)
        if t1 < 1e17: v = target + (v - target) * np.exp(-(t1 - t0) / TAU)
    return out

def onepole_edges(events, nblk, default):
    """onepole_blocks at the nblk+1 block EDGES rather than the centres: a
    bend row's level (BL), which the kernel ramps across each block. The same
    fader inertia (TAU), so a CC7 step is a 15 ms glide and not a click."""
    # libm's exp (native.xexp; math.exp), not numpy's SIMD one: the same bits
    # on every machine, and nvrender's (native/bend.cpp)
    import native as _NVX
    te = np.arange(nblk + 1) * BLK / SR
    out = np.empty(nblk + 1, np.float32); segs = [(0.0, default)] + list(events); v = default
    for k, (t0, target) in enumerate(segs):
        t1 = segs[k + 1][0] if k + 1 < len(segs) else 1e18
        m = (te >= t0) & (te < t1); out[m] = target + (v - target) * _NVX.xexp(-(te[m] - t0) / TAU)
        if t1 < 1e17: v = target + (v - target) * math.exp(-(t1 - t0) / TAU)
    return out

# How long a voice takes to get out of the way when its own pitch is struck
# again. Not a cut: a cut is a step and a step is a click. Samplers call this
# stealing and give it a few milliseconds for exactly this reason.
RETRIGGER_FADE = 0.004
# the controller matrix's tremolo rate (GS LFO1, GM2's LFO): the rate a
# tone's own LFO runs at isn't in the file, so a GM vibrato's
TREMOLO_MATRIX_HZ = 5.5
EASTERN = None          # the secondary tuning's spec (ragas.py); eastern= on the command line
LAST_DRONES = []        # see prepare(): the drone notes it last inserted

# GM's default reverb send. It is also the value that means "the distance this
# room was placed for", so a file that never sends CC91 is unchanged.
GM_DEFAULT_REVERB = 40


def registration_blocks(ch, prop, ccs, nblk, amp=None, recalls=(), boxes=None):
    ranks = prop.stop_ranks; order = getattr(prop, 'crescendo_order', [r[0] for r in ranks])
    # 14-bit stop word: CC11 (low 7 bits 0..6) | CC43 (high bits 7..13) -- lets a
    # Mixtur and other stops past bit 6 be drawn. CC43=0 -> the old 7-bit behaviour.
    # WHERE THE STOP WORD LIVES. CC11/CC43 on the pipe organ and the harpsichord,
    # where CC7 is the swell shutter. A voice can put it elsewhere -- the
    # harmonium's is CC43/CC44, CC11 being its bellows -- and then CC7 and CC11
    # stay the channel's volume and expression, as on any other voice.
    # SEVEN BITS A CONTROLLER, as many controllers as the voice names: the
    # church organ's is CC11 | CC43<<7 | CC44<<14 | CC45<<21, 28 stops (its
    # added ranks past bit 13). A file that sends only CC11/CC43 draws
    # what it always drew: the higher bytes start at the default's.
    wccs = T.word_ccs(prop)
    ev = in_order(ccs.get(ch, [])); ds = getattr(prop,'default_stops',1); cres = 0.0; vol = 1.0
    wbytes = [(ds >> (7 * i)) & 0x7F for i in range(len(wccs))]
    # (CC7 the swell where the stop word is on CC11, or the first swell box's pedal is CC7:
    #  native.organ's swells)
    nbox = T.n_swell_boxes(prop)
    swells = T.organ_swells(prop) or wccs[0] == 11
    rank_ev = {r[0]: [] for r in ranks}; swell_ev = []
    # THE SWELL BOXES' PEDALS (tonelib.box_cc): a row each, emitted with the swell's
    # events (one box on CC7: the swell's row exactly, as native's box_ev)
    bccs = [T.box_cc(prop, b) for b in range(nbox)]; boxv = [1.0] * nbox; box_ev = [[] for _ in range(nbox)]
    lvl = bool(getattr(prop, 'level_stops', None))
    # THE COUPLER SWITCHES (tonelib.couple_divider, COUPLER_CC): the ranks that
    # sound from those drawn, through coupler_gate -- a copy its tab and its
    # switch, a coupled tab not under its manual's 8' Off
    cgate = getattr(prop, 'coupler_gate', None)
    cpl = [int(getattr(prop, 'default_couplers', 0) or 0)]
    def emit(t):
        mask = 0
        for i, b in enumerate(wbytes):
            mask |= b << (7 * i)
        nd = int(cres*len(order)+1e-9); drawn = set(order[:nd])
        # (a LEVEL STOP -- the divider organ's Solo, Accent, Volume -- drawn raises the
        #  ranks it names: their target past 1, T.level_gain)
        on = {r[0] for i, r in enumerate(ranks) if (mask >> i) & 1 or r[0] in drawn}
        if cgate:
            on = T.coupled_on(prop, {k for k in on if k not in prop.coupler_copies}, cpl[0])
        on = T.grand_jeu_on(prop, on)       # (a harmonium's Grand-Jeu: its full stops sound)
        for i, r in enumerate(ranks):
            k = r[0]; rank_ev[k].append((t, (T.level_gain(prop, k, on) if lvl else 1.0) if k in on else 0.0))
        swell_ev.append((t, vol))
        for b in range(nbox):
            box_ev[b].append((t, boxv[b]))
    emit(0.0)
    # ...and a PROGRAM CHANGE recalls its tone's registration (recalls: [(t,
    # default_stops)], a different tone of this organ on the channel -- GS's
    # Organ 101 then Organ 4): the stop word set to it there, the file's own
    # drawbar moves acting on it after. A channel kept the first tone's
    # registration through every change before (Ful Organ 9 after Ful Organ 1
    # sounded Ful Organ 1)
    if recalls:
        ev = sorted(list(ev) + [(t, -1, d) for t, d in recalls], key=lambda e: e[0])
    for t, cc, val in ev:
        if cc == -1:
            wbytes = [(val >> (7 * i)) & 0x7F for i in range(len(wccs))]
        elif cc in wccs: wbytes[wccs.index(cc)] = val
        elif cc == T.COUPLER_CC and cgate: cpl[0] = int(val)
        elif cc in bccs:                    # (a swell box's pedal; CC7 the swell's too)
            boxv[bccs.index(cc)] = val / 127.0
            if cc == 7 and swells:
                vol = val / 127.0
        elif cc==4: cres=val/127.0
        elif cc==7 and swells: vol=val/127.0
        else: continue
        emit(t)
    gate = {r[0]: onepole_blocks(rank_ev[r[0]][1:], nblk, rank_ev[r[0]][0][1]) for r in ranks}
    # ...and a controller matrix's AMPLITUDE (ctrlmatrix), [(t, gain)], on
    # every rank's gate: the swell is a shutter's position, capped open, so a
    # gain there did nothing to an organ already open. Not on rank_ev, whose
    # targets also say when a rank is drawn
    if amp:
        ac = onepole_blocks(list(amp), nblk, 1.0)
        gate = {k: v * ac for k, v in gate.items()}
    swell = onepole_blocks(swell_ev[1:], nblk, swell_ev[0][1])
    if boxes is not None:
        boxes[:] = [onepole_blocks(box_ev[b][1:], nblk, box_ev[b][0][1]) for b in range(nbox)]
    return gate, swell, rank_ev   # rank_ev = per-rank [(t, target 0/1)] for draw-time (speak) lookup

def rank_speak_sec(events, on_sec, aj):
    """When a rank first speaks for a note starting at on_sec: the note attack if
    the rank is already drawn, else the first draw after onset (matching the
    reference, where hammer_down -- and so the phase + attack fade -- fires the
    moment the gated-off partial is first summed). None if never drawn."""
    cur = 0.0
    for t, tg in events:
        if t <= on_sec: cur = tg
        else: break
    if cur >= 0.5: return on_sec + aj
    for t, tg in events:
        if t > on_sec and tg >= 0.5: return t + aj
    return None

# Every per-partial column, in the order the table is built. subset() slices
# exactly these and nothing else.
PARTIAL_COLS = ("om","p0","aL","aR","aM","mch","px","pz","nf","non","noff","fa","re","ch",
                "logr","logrA","aft","sus","cv","cc","crl","sj","csc","cbw",
                "tbav","tau","tcut","gb","gt","gc","vd","vr","vp","vdl","delL","delR",
                "gr","cr","br","p0R","pl","fx","mk","rdl","fmw","fmp","fmpR","nfr")

# LIVE'S MOOG TEMPLATES ARE KNOB-NEUTRAL (moog.weights): every harmonic of every
# oscillator at unit weight and phase 0, so the slab can apply whatever the
# panel says -- and move it under a held note -- without a template rebuild.
# live.py sets this while it builds a template; a file render never does.
MOOG_NEUTRAL = False


# THE STRING, ONE SOURCE OF TRUTH. A partial's frequency and decays, and a
# unison string's, as the note loop emits them -- and as the free-string
# register (register.py) builds the strings that were not struck. Shared, not
# copied, so a struck partial and the same string ringing sympathetically
# cannot disagree by so much as a rounding: the register's response to a
# tuning is only as true as its strings are the strings that are played.
def string_partial(props, f0, ratio, m, B):
    """Partial m of a string at f0 (a rank's footage `ratio`), stretched by its
    inharmonicity B: (h, Hz), or None past the voice's last mode."""
    mr = props.mode_ratio(m)
    if mr <= 0.0:
        return None
    h = ratio*mr
    if B > 0 and getattr(props, 'stretch_exact', False):
        stretch = math.sqrt((1.0 + B*h*h) / (1.0 + B))   # the stiff string's law, the fundamental at f0
    else:
        stretch = (1.0+0.5*(h*h-1.0)*B) if B>0 else 1.0
    hf = f0*h*stretch
    # ...EACH PARTIAL OFF THE STIFF STRING'S LAW BY ITS OWN FEW CENTS
    # (partial_cents_scatter): drawn per key and partial, as a real string's
    # bridge and wrapping place each mode -- exactly on the law, the partials
    # slip past one another in step and their alignment sweeps down the series
    _pcs = getattr(props, 'partial_cents_scatter', 0.0) or 0.0
    if _pcs and m > 1:
        hf *= 2.0 ** ((2.0 * T.partial_hash(f0, m)[1] - 1.0) * _pcs / 1200.0)
    return h, hf


def partial_decay(rp, f0, m):
    """Partial m's decay: (dB/s, its log rate, the aftersound's share, the
    aftersound's log rate) -- the kernel's logr / aft / logrA."""
    dbps = rp.harmonic_decay(m); logr = math.log(T.db_ratio(dbps)) if dbps>0 else 0.0
    # aftersound() is asked with the NOTE's frequency (a register law); a voice
    # whose remainder depends on the partial's own answers aftersound_partial
    _ap = getattr(rp, 'aftersound_partial', None)
    aftL, adbps = _ap(f0, m, dbps) if _ap is not None else rp.aftersound(f0, dbps)
    logrA = math.log(T.db_ratio(adbps)) if adbps>0 else 0.0
    return dbps, logr, aftL, logrA


# A drum machine's sweep carries its cutoff as -cut/TBEND_CUT_SCALE
# (synthkernel.c); register.cut_time reads it back.
TBEND_CUT_SCALE = 1048576.0

ONE_SHOT_FLOOR_DB = 80.0
ONE_SHOT_MIN_S, ONE_SHOT_MAX_S = 8.0, 60.0


def one_shot_ring(rp, f0):
    """How long a melodic one-shot (a bar, a bell: note-off means nothing to
    it) is held: until its last partial is ONE_SHOT_FLOOR_DB under the note's
    loudest -- each partial from its own level, through either stage of its
    decay -- between 8 and 60 s. It had been a flat 8 s, which cut a
    glockenspiel ringing at 1.9 dB/s off at -15 dB (Ben: "its decay goes to
    zero too early ... should probably make it 80"). BY LEVEL, not the slowest
    partial: a pedal hi-hat's first modes sit 30 dB under its top and keep a
    -34 dB aftersound, and timed alone they held a chick for a minute. Never
    shorter than the 8 s it was; a partial that does not decay keeps that.
    A drum kit keeps the flat 8 s (see the caller)."""
    hv = []
    for m in range(1, min(int(getattr(rp, 'max_harmonic', 8) or 8), 512) + 1):
        try:
            v = rp.harmonic_volume(m)
        except (IndexError, ValueError, ZeroDivisionError):
            break
        if v and v > 0.0:
            hv.append((m, v))
    if not hv:
        return ONE_SHOT_MIN_S
    top = max(v for _m, v in hv)
    t = 0.0
    for m, v in hv:
        room = ONE_SHOT_FLOOR_DB + 20.0 * math.log10(v / top)    # dB above the floor
        if room <= 0.0:
            continue
        dbps, _lr, aft, lrA = partial_decay(rp, f0, m)
        if dbps > 0:
            t = max(t, room / dbps)
        adbps = lrA * 20.0 / math.log(10.0)
        if aft > 0 and adbps > 0 and room + 20.0 * math.log10(aft) > 0.0:
            t = max(t, (room + 20.0 * math.log10(aft)) / adbps)
    return min(max(t, ONE_SHOT_MIN_S), ONE_SHOT_MAX_S)


def unison_partial(hf, off_hz, dr, ud):
    """A unison string's partial from the main string's: (Hz, its log rate)."""
    uf = hf*(1.0+dr) + off_hz
    ulr = math.log(T.db_ratio(ud)) if ud>0 else 0.0
    return uf, ulr


def _strike_rows(A, r0, r1, cols, grs=None):
    """A strike's rows for the register, {column: array}: on a voice with
    choirs, only the ranks drawn at its key-down (their gate rows, `grs`) --
    an undrawn rank's partials are emitted gated shut and pluck nothing."""
    rows = {k: np.array(A[k][r0:r1]) for k in cols}
    if grs is not None:
        keep = np.isin(rows['gr'], grs)
        rows = {k: v[keep] for k, v in rows.items()}
    return rows


# THE GS REVERB, as a Sound Canvas file sets it (40 01 3x): its MACRO picks
# one of our physical rooms -- the module has one reverb, as a render has one
# room -- and its LEVEL and TIME scale the tail roomtail draws from that room.
# MATCHED BY WHAT IT IS FOR, NOT BY ITS NAME ("more semantically matching than
# literally matching", Ben), the rooms stepping small to large as Roland's do:
# Room 1-3 the studio (0.33 s), the chamber (0.8) and a larger chamber (~1.1);
# Hall 1 our hall, a modern mid-size concert hall (1.3-2.1 s); Hall 2, Roland's
# "deeper" hall, the grand one (Musikverein-scale, 2.0 s mid, 2.6 in the bass).
# Not the chapel, which rings longer than our hall and would put a "room" past
# Hall 1; not the church, wetter than any Roland hall. Plate and the two
# delays are DEVICES (tonelib: the studio's walls, roomtail the device): a
# plate reverb (EMT 140), and an echo, plain or panning L-R.
GS_REVERB_ROOM = {0: 'studio', 1: 'chamber', 2: 'large_chamber', 3: 'hall', 4: 'grand_hall',
                  5: 'plate', 6: 'delay', 7: 'pan_delay'}
_GS_REVERB_PARAM = {0x30: 'reverb_macro', 0x33: 'reverb_level', 0x34: 'reverb_time',
                    0x35: 'reverb_delay_fb'}
# ...the delays' REV DELAY FB, each macro's own (SC-8850 owner's manual, "About
# Reverb Type"): how many repeats, 0-127; only Delay and Panning Delay read it
GS_REVERB_DELAY_FB = {6: 40, 7: 32}
# ...each macro's own REV TIME (SC-8850 owner's manual, "About Reverb Type"): a
# file's time is measured from it -- Hall 2's where it set none, as a reset leaves
GS_REVERB_TIME = {0: 80, 1: 56, 2: 64, 3: 72, 4: 64, 5: 88, 6: 32, 7: 64}


def parse_gs_reverb(data):
    """(param, value) for a GS reverb macro / level / time message, or None."""
    d = tuple(data)
    if (len(d) >= 8 and d[0] == 0x41 and d[2] == 0x42 and d[3] == 0x12
            and d[4:6] == (0x40, 0x01) and d[6] in _GS_REVERB_PARAM):
        return _GS_REVERB_PARAM[d[6]], int(d[7])
    return None


def gs_reverb(path):
    """{param: value} the file's GS reverb is set to by its first note: the
    song's setup. A reset puts it back to the module's (none)."""
    return gs_setup(path)[0]


_GSD_PLACE = {}


def gsd_place(side, f):
    """Where the GS delay's output `side` ('c', 'l', 'r') reaches the ears at
    frequency f: (gL, gR, dL, dR samples) -- the head model's, for a source
    at the field's middle or side, as a pan of 0 or +-1 places one. A side
    may be a pan (-1..1) itself: a voice between the outputs (a Hexa
    Chorus's), at the angle the pan law puts it (tonelib.stage_angle).
    Memoised by whole Hz, each entry at that whole Hz: whichever row asks
    first, a stream's in time order or the whole table's, it is the same."""
    k = (side, int(f))
    v = _GSD_PLACE.get(k)
    if v is None:
        if len(_GSD_PLACE) > 200000:
            _GSD_PLACE.clear()
        if not _GSD_PLACE:
            _GSD_PLACE['_p'] = T.StoppedPipeProperties(261.6, 0, 1, 1)
        q = _GSD_PLACE['_p']
        _x = (_GSD.OUTPUT_X[side] if isinstance(side, str)
              # ...or an angle itself, degrees (the 3D types: past the speakers)
              else q.listener_distance * math.tan(math.radians(max(-80.0, min(80.0, side[1]))))
              if isinstance(side, tuple)
              else q.listener_distance * math.tan(T.stage_angle(float(side))))
        li, ri, ld, rd = q.hrtf_at(_x, 0.0, q.listener_distance)
        fw = float(k[1])
        v = _GSD_PLACE[k] = (q.hrtf_gain(fw, li), q.hrtf_gain(fw, ri), ld * SR, rd * SR)
    return v


def parse_gs_eq(data):
    """('eq', param, value) for the GS EQ (40 02 0p), ('eq_part', channel, on)
    for a part's EQ switch (4b 4p 20), or None."""
    d = tuple(data)
    if not (len(d) >= 8 and d[0] == 0x41 and d[2] == 0x42 and d[3] == 0x12):
        return None
    if d[4:6] == (0x40, 0x02) and d[6] <= 3:
        return 'eq', int(d[6]), int(d[7])
    if d[4] in (0x40, 0x50) and d[5] >> 4 == 4 and d[6] == 0x20:
        blk = d[5] & 0x0F
        ch = (9 if blk == 0 else (blk - 1 if blk <= 9 else blk)) + (16 if d[4] == 0x50 else 0)
        return 'eq_part', ch, bool(d[7])
    return None


def gs_setup(path):
    """The file's GS setup by its first note -- (reverb {param: value}, EQ
    {0-3: value}, {channel: EQ on/off}, delay {param: value}, GS?, chorus
    {param: value}) -- a reset
    putting all back. GS? is whether the file speaks GS at all (a GS reset,
    the SC-88's mode set, or a GS parameter): CC94 is the GS delay's send
    only there -- General MIDI 1 calls it celeste depth."""
    rv, eq, sw, dl, gs, ch = {}, {}, {}, {}, False, {}
    for m in _open_midi(path):
        if m.type == 'note_on' and getattr(m, 'velocity', 0):
            break
        if m.type == 'sysex':
            _d = tuple(m.data)
            if len(_d) >= 4 and _d[0] == 0x41 and _d[2] == 0x42 and _d[3] == 0x12:
                gs = True
            if parse_gs_reset(m.data):
                rv, eq, sw, dl, ch = {}, {}, {}, {}, {}
                continue
            if len(_d) >= 8 and _d[4:6] == (0x40, 0x01) and _d[6] in _CHR.GS_PARAM:
                ch[_CHR.GS_PARAM[_d[6]]] = int(_d[7])
                if _d[6] == 0x38:             # a macro sets them all
                    ch = {'macro': int(_d[7])}
                continue
            if len(_d) >= 8 and _d[4:6] == (0x40, 0x01) and _d[6] in _GSD.PARAM:
                dl[_GSD.PARAM[_d[6]]] = int(_d[7])
                if _d[6] == 0x50:             # a macro sets all ten: what came before is gone
                    dl = {'macro': int(_d[7])}
                continue
            r = parse_gs_reverb(m.data)
            if r is not None:
                if r[0] == 'reverb_macro':      # a macro sets all: what came before is gone
                    rv = {}
                rv[r[0]] = r[1]
                continue
            e = parse_gs_eq(m.data)
            if e is not None:
                if e[0] == 'eq':
                    eq[e[1]] = e[2]
                else:
                    sw[e[1]] = e[2]
    return rv, eq, sw, dl, gs, ch


def gs_eq_gain(f, eq):
    """THE SC-88's EQ at frequency f: a low and a high shelf, first order --
    the low at 200 or 400 Hz, the high at 3 or 6 kHz, each -12..+12 dB about
    40H (VE-GS Pro MIDI Implementation 40 02 0x). Linear amplitude."""
    lo_f = 400.0 if eq.get(0, 0) else 200.0
    hi_f = 6000.0 if eq.get(2, 0) else 3000.0
    lo_g = max(-12, min(12, eq.get(1, 0x40) - 0x40))
    hi_g = max(-12, min(12, eq.get(3, 0x40) - 0x40))
    x = (f / lo_f) ** 2
    y = (f / hi_f) ** 2
    return 10.0 ** ((lo_g / (1.0 + x) + hi_g * y / (1.0 + y)) / 20.0)


_GS_ROOM = {}            # the last prepare's room and GS reverb level/time, for the sidecar
_GS_EQ = {}              # the file's GS EQ while it prepares: {'eq': {0-3: v}, 'off': {channels}}
_GS_DLY = {}             # ...and its GS delay: {'dev': gsdelay.device} for a GS file
_GS_CHO = {}             # ...and its GS chorus: {'dev': chorus.gs_device} for a GS file
_GS_FILE = [False]       # ...and whether it speaks GS at all (patch_map.GS_TRIM_DB)



def _file_resets(path):
    """Does the file reset the device -- GM System On, GM 2 System On, a GS Reset (_parse's
    gmon; the reader's kind 9)? Then its CC11 is expression on every voice
    (tonelib.FILE_EXPRESSION)."""
    try:
        mid = _open_midi(path)
        for tr in getattr(mid, 'tracks', ()):
            for m in tr:
                if m.type == 'sysex' and (gm_on_level(m.data) or parse_gs_reset(m.data)):
                    return True
    except Exception:
        return False
    return False


def prepare(path, tuner='hybrid440', sink=None, natural=None):
    """_prepare, in the room the file's GS reverb macro chose -- where nobody
    chose one (TUNING_ROOM) -- and the room put back after; the file's reverb
    level and time ride _LAST_PREP to the room sidecar, for roomtail.
    NATURAL False: every class in TUNER (a live patch's, already resolved:
    live.tuner_for); None: NATURAL's say."""
    fx, eq, eqsw, dly, gs, cho = gs_setup(path)
    _GS_FILE[0] = bool(gs)
    T.FILE_EXPRESSION[0] = _file_resets(path)   # (CC11 its expression, not a stop word's byte)
    # ...and its GS chorus, the device (chorus.gs_device): Chorus 3 as a reset
    # leaves it, then the file's
    _GS_CHO.clear()
    if gs and os.environ.get('TUNING_GS_CHORUS', '1') not in ('0', 'off', ''):
        _GS_CHO['dev'] = _CHR.gs_device(cho)
    # THE GS DELAY, for a GS file: Delay 1 as a reset leaves it, then the file's
    _GS_DLY.clear()
    if gs and os.environ.get('TUNING_GS_DELAY', '1') not in ('0', 'off', ''):
        _GS_DLY['dev'] = _GSD.device(dly)
    if os.environ.get('TUNING_ROOM'):
        fx = {}
    room = GS_REVERB_ROOM.get(fx.get('reverb_macro'))
    # the EQ, for _prepare's partials: off where flat, so nothing moves
    _GS_EQ.clear()
    if any(eq.get(k, 0x40) != 0x40 for k in (1, 3)):
        _GS_EQ.update(eq=eq, off={c for c, on in eqsw.items() if not on})
    prev = T.ROOM_NAME[0]
    if room is not None and room != prev:
        T.set_room(room)
    try:
        out = _prepare(path, tuner, sink, natural)
    finally:
        if T.ROOM_NAME[0] != prev:
            T.set_room(prev)
    # (its own record: render() rebuilds _LAST_PREP from what prepare returns,
    # and a streamed render from the stream)
    _GS_ROOM.clear()
    _GS_ROOM.update(room_name=room or prev, tail_gain=fx.get('reverb_level', 64) / 64.0,
                    tail_time=2.0 ** ((fx['reverb_time'] - GS_REVERB_TIME.get(fx.get('reverb_macro', 4), 64))
                                      / 64.0) if 'reverb_time' in fx else 1.0)
    if fx.get('reverb_macro') in GS_REVERB_DELAY_FB:
        _GS_ROOM['delay_fb'] = fx.get('reverb_delay_fb', GS_REVERB_DELAY_FB[fx['reverb_macro']])
    return out


def _prep_eastern_tuning(FREQ, tuner):
    """A SECONDARY TUNING for the Eastern instruments (ragas.py): the table the
    classes with tuning_family 'indian' play, Sa at the primary tuner's pitch
    for its key unless named; None when off. Returns FREQ_E."""
    # A SECONDARY TUNING for the Eastern instruments (ragas.py): the classes that
    # declare tuning_family = 'indian' play this table, the rest the render's.
    # Sa sits at the primary tuner's own pitch for its key unless the spec
    # names one, so Sa coincides with the Western instruments. None = off.
    FREQ_E = None
    _east = EASTERN or os.environ.get('TUNING_EASTERN') or None
    if _east:
        import ragas
        _sys_e, _raga_e, _sa_key, _sa_hz = ragas.parse(_east)
        FREQ_E = ragas.table(_east, sa_hz=FREQ.get(ragas.sa_note(_sa_key)))
        T.raga_sa_note = ragas.sa_note(_sa_key)
        T.raga_spec = _east
    elif str(tuner).lower().startswith('raga:'):
        # ...or the render's own tuner IS a raga's: Sa is then its Sa
        import ragas
        T.raga_sa_note = ragas.sa_note(ragas.parse(tuner)[2])
        T.raga_spec = tuner
    else:
        T.raga_sa_note = None
        T.raga_spec = None
    return FREQ_E


def _prep_gm2_store(_sys, gmon, notes, rpns, tuner):
    """THE `gm2` TUNER'S STORE: under gm2 only, the file's MTS dumps and
    single-note changes, with RPN 0/3 and 0/4, replayed into a timeline of
    tuning tables per channel. Returns _MTS_TL."""
    # ---------------------------------------------- THE `gm2` TUNER'S STORE
    #
    # Under `gm2`, and only under it, the FILE owns the tuning: its MTS dumps
    # and single-note changes fill an mts.TuningStore, and RPN 0/4 and 0/3 pick
    # a bank and program per channel. Replayed in message order -- the
    # tie-break the RPNs taught -- into a timeline of (time, table) per
    # channel, and each note reads the table in force at its ONSET through
    # _F(ch, t). Under every other tuner _F is simply FREQ, so the note loop
    # below does not branch on the tuner at all.
    #
    # THE SPEC SAYS SOUNDING NOTES MOVE, for two of these: a tuning program or
    # bank select ("This change takes effect immediately") and a real-time
    # single-note change. Here each note keeps the table in force at its
    # onset, so a change that lands mid-note reaches it only from its next
    # onset -- moving a sounding partial is a gesture, and live does it where
    # this does not. Counted and reported, not hidden. Dumps and non-real-time
    # changes are setup messages and do not count: the spec has them ignored
    # by notes already sounding, which is exactly what this does.
    _MTS_TL = {}
    if str(tuner).lower() == 'gm2':
        _store = _MTS.TuningStore(warn=lambda m: print("  " + m))
        _tev = [(_t, _q, 'mts', None, _m) for _t, _q, _m in _sys['mts']]
        for _c, _evs in rpns.items():
            _tev += [(_t, _q, _k, _c, _v) for _t, _k, _v, _q in _evs
                     if _k in ('tprog', 'tbank')]
        _tev += [(_t, _q, 'gmon', None, None) for _t, _q in gmon]
        _tev.sort(key=lambda e: (e[0], e[1]))
        _cur = {}
        # Every channel a note is on, and at least the first sixteen: a MIDI
        # 2.0 file can address sixteen groups of them.
        _mts_chs = sorted(set(range(16)) | {n[0] for n in notes})

        def _snap(_t):
            for _c in _mts_chs:
                _tab = _store.table_for(_c)
                if _cur.get(_c) is not _tab:
                    _cur[_c] = _tab
                    _MTS_TL.setdefault(_c, []).append(
                        (_t, {_k: float(_tab[_k]) for _k in range(128)}))
        _snap(0.0)
        for _t, _q, _k, _c, _v in _tev:
            if _k == 'mts':
                _store.load(_v)
            elif _k == 'tprog':
                _store.select(_c, program=_v)
            elif _k == 'tbank':
                _store.select(_c, bank=_v)
            elif _k == 'gmon':
                _store.reset_selections()
            _snap(_t)
        _late = 0
        for _t, _q, _m in _sys['mts']:
            if _m[0] == 'single' and _m[4]:
                _late += sum(1 for _n in notes if _n[2] < _t < _n[3])
        for _c, _evs in rpns.items():
            for _t, _k, _v, _q in _evs:
                if _k in ('tprog', 'tbank'):
                    _late += sum(1 for _n in notes
                                 if _n[0] == _c and _n[2] < _t < _n[3])
        if _late:
            print("  gm2: %d notes were sounding when a tuning change that "
                  "should move them arrived; here they keep their tuning until "
                  "their next onset (live moves them)" % _late)
    return _MTS_TL


def _prep_sound_controls(_CMXEV, _cmx_at, _sys, gmon):
    """CC71-78 IN FORCE AT AN ONSET: each channel's sound-controller timeline
    and the lookup into it. Returns (_SND_TL, _snd_d)."""
    # ------------------------------------------- CC71-78, IN FORCE AT AN ONSET
    # A timeline per channel rather than a snapshot per note, so the notes this
    # renderer makes for itself -- a mono handoff, a gliss rung -- read the same
    # state as the notes the file wrote. GM System On puts every control back
    # to 64; CC121 does not touch them, as live does not.
    _SND_TL = {}
    for _c, _evs in _sys['snd'].items():
        _ev = [(_t, _q, _cc, _v) for _t, _q, _cc, _v in _evs]
        _ev += [(_t, _q, None, None) for _t, _q in gmon]
        _ev.sort(key=lambda e: (e[0], e[1]))
        _SND_TL[_c] = _ev

    def _snd_d(_c, _t):
        """{control name: d} in force at _t, only the ones that are not 64."""
        _st = {}
        for _et, _q, _cc, _v in _SND_TL.get(_c, ()):
            if _et > _t + 1e-9:
                break
            if _cc is None:
                _st = {}
            else:
                _st[T.SOUND_CC[_cc]] = T.sound_offset(_v)
        # ...and the controller matrix's, at this onset (ctrlmatrix): its CUTOFF
        # as brightness (GS's TVF NRPN spans the same 9600 cents in 64 steps),
        # its LFO1 rate as the voice's own vibrato rate (x 2^d). (Its LFO1 pitch
        # depth is a gesture on a sounding note: the pitch stream's, below.)
        if _c in _CMXEV['cutoff']:
            _st['brightness'] = max(-1.0, min(1.0, _st.get('brightness', 0.0) + _cmx_at('cutoff', _c, _t) / 9600.0))
        if _c in _CMXEV['rate']:
            _st['vib_rate'] = _st.get('vib_rate', 0.0) + math.log2(max(0.1, 1.0 + _cmx_at('rate', _c, _t) / 5.5))
        return {_k: _d for _k, _d in _st.items() if _d}
    return (_SND_TL, _snd_d)


def _prep_prolongement(ccs, notes, total):
    """THE HARMONIUM'S PROLONGEMENT (tonelib.HARMONIUM_PROLONG_KEYS): on a
    channel whose notes a voice with the stop plays (the first such note's),
    the lowest octave's key-ups while it is drawn held until the next key down
    in the octave, the stop pushed in, or the file's end; a latched key pressed
    again absorbed into the note it holds. The stop's state from its stop word
    controllers alone (no program change recalls it). In one pass, by time:
    key-ups, then the stop's changes, then key-downs (each by its order).
    Returns notes. native/midi.cpp nv_midi_prolong is the same."""
    chans = {}
    _pcs = {}
    for n in notes:
        if n[0] in chans or isinstance(n[6], DrumProgram):
            continue
        _k = id(n[6])
        if _k not in _pcs:
            _pcs[_k] = property_class_for_program(n[6])
        _pc = _pcs[_k]
        if _pc is not None and any(r[0] == 'prolongement' for r in getattr(_pc, 'stop_ranks', ())):
            chans[n[0]] = _pc
    if not chans:
        return notes
    out = list(notes)
    drop = set()
    lo, hi = T.HARMONIUM_PROLONG_KEYS
    for ch, pc in chans.items():
        bit = [r[0] for r in pc.stop_ranks].index('prolongement')
        wccs = T.word_ccs(pc)
        if bit // 7 >= len(wccs):
            continue
        ccb, sh = wccs[bit // 7], bit % 7
        drawn = (int(getattr(pc, 'default_stops', 0)) >> bit) & 1
        ev = []
        for q, (_t, _cc, _v) in enumerate(in_order(ccs.get(ch, []))):
            if _cc == ccb:
                ev.append((_t, 1, q, (_v >> sh) & 1))
        if not drawn and not any(e[3] for e in ev):
            continue
        for i, n in enumerate(notes):
            if n[0] == ch and lo <= n[1] <= hi:
                ev.append((n[2], 2, i, None))         # its key down
                ev.append((n[3], 0, i, None))         # its key up
        ev.sort(key=lambda e: (e[0], e[1], e[2]))
        latched = {}                                  # key -> the note it holds
        owner = {}                                    # an absorbed note -> the note it went on
        newoff = {}
        for t, kind, i, d in ev:
            if kind == 1:
                if not d:
                    for j in latched.values():
                        newoff[j] = t
                    latched = {}
                drawn = d
            elif kind == 2:
                k = notes[i][1]
                if k in latched:                      # (pressed again: held by the finger once more)
                    owner[i] = latched.pop(k)
                    drop.add(i)
                for j in latched.values():
                    newoff[j] = t
                latched = {}
            else:
                j = owner.get(i, i)
                if drawn:
                    latched[notes[i][1]] = j
                else:
                    newoff[j] = t
        for j in latched.values():
            newoff[j] = total
        for j, t in newoff.items():
            if t != notes[j][3]:
                n = out[j]
                out[j] = (n[0], n[1], n[2], t) + tuple(n[4:])
    return [n for i, n in enumerate(out) if i not in drop]


def _prep_notes_off(ccs, notes):
    """ALL NOTES OFF and the four channel-mode messages that carry it
    (CC123-127): every key held on the channel lifted there. Returns notes."""
    # ------------------------------------------- CHANNEL MODE, CC123 to CC127
    #
    # ALL NOTES OFF, which this renderer did not read -- and Roland's text
    # makes four more messages carry it: OMNI OFF (124) and OMNI ON (125) are
    # "the same processing ... as when All Note Off is received", and MONO
    # (126) and POLY (127) are All Sounds Off AND All Notes Off before they
    # change the mode. So all five lift every key held on the channel, and a
    # held damper then does what it would do to any lifted key.
    for _c, _evs in ccs.items():
        _aoff = sorted(_t for _t, _cc, _v in _evs if _cc in (123, 124, 125, 126, 127))
        if not _aoff:
            continue
        _nn = []
        for _n in notes:
            if _n[0] == _c:
                _i = _bisect.bisect_right(_aoff, _n[2])
                if _i < len(_aoff) and _aoff[_i] < _n[3]:
                    _n = (_n[0], _n[1], _n[2], _aoff[_i]) + tuple(_n[4:])
            _nn.append(_n)
        notes = _nn
    return notes


def _prep_mono_mode(ccs, gmon, notes, total):
    """MONO MODE (CC126/127): a mono channel's notes rewritten as one voice that
    goes back to a key still held. Returns (_MONO_CUT, _MONO_SLUR, notes)."""
    # MONO MODE, which is what makes portamento's source note a fact rather
    # than a convention. In poly mode "which note does this glide from" has no
    # answer when a chord is sounding -- Roland gives none, and CC84 exists
    # because there is none. In mono there is only ever one note.
    #
    # Roland sets the channel to Mode 4, M = 1, "regardless of the value of
    # mono number": one voice. What it does not specify is what happens when
    # the key on top is released while another is still held. Every monophonic
    # instrument answers the same way -- it goes back to the key still down,
    # last-pressed first -- and that is what a trill with one finger held
    # needs, so that is what this does. Stated as a convention, not as Roland.
    #
    # The handoff is a SLUR: the new note takes the voice's legato attack, and
    # the old one stops as it starts rather than ringing out on its own
    # release or under the damper. One voice cannot be in two places.
    _MONO_SLUR = set()      # (ch, note, on) that arrive by slur
    _MONO_CUT = set()       # (ch, note, on) that are cut off by the next
    _mono_notes = []
    _in_mono = set()
    for _c, _evs in ccs.items():
        _gm = [_t for _t, _q in gmon]
        _mode = sorted([(_t, _cc == 126) for _t, _cc, _v in _evs if _cc in (126, 127)]
                       + [(_t, False) for _t in _gm], key=lambda e: e[0])
        if not any(_m for _t, _m in _mode):
            continue
        _spans = []; _st = None
        for _t, _m in _mode:
            if _m and _st is None:
                _st = _t
            elif not _m and _st is not None:
                _spans.append((_st, _t)); _st = None
        if _st is not None:
            _spans.append((_st, total + 1.0))

        def _mono_at(_t, _spans=_spans):
            return any(_a <= _t < _b for _a, _b in _spans)

        _mine = [_n for _n in notes if _n[0] == _c and _mono_at(_n[2])]
        if not _mine:
            continue
        _in_mono.update(id(_n) for _n in _mine)
        # Releases before presses at the same instant: a key lifted as the next
        # goes down is not an overlap, so it is not a slur.
        _ev = sorted([(_n[2], 1, _n) for _n in _mine]
                     + [(_n[3], 0, _n) for _n in _mine],
                     key=lambda e: (e[0], e[1]))
        _stack = []            # held keys, in the order they went down
        _cur = None            # (note tuple it came from, start, slur)

        def _emit(_src, _start, _end, _slur, _cut):
            if _end - _start <= 1e-9:
                return
            _nt = (_c, _src[1], _start, _end) + tuple(_src[4:])
            _mono_notes.append(_nt)
            if _slur:
                _MONO_SLUR.add((_c, _src[1], _start))
            if _cut:
                _MONO_CUT.add((_c, _src[1], _start))

        for _t, _kind, _n in _ev:
            if _kind == 1:
                if _cur is not None:
                    _emit(_cur[0], _cur[1], _t, _cur[2], True)
                _stack = [_x for _x in _stack if _x[1] != _n[1]] + [_n]
                _cur = (_n, _t, _cur is not None)
            else:
                _top = _cur is not None and _cur[0][1] == _n[1]
                _stack = [_x for _x in _stack if _x[1] != _n[1]]
                if not _top:
                    continue            # already replaced: nothing sounds for it
                if _stack:
                    _emit(_cur[0], _cur[1], _t, _cur[2], True)
                    _cur = (_stack[-1], _t, True)   # back to the key still down
                else:
                    _emit(_cur[0], _cur[1], _t, _cur[2], False)
                    _cur = None
    if _mono_notes:
        notes = [_n for _n in notes if id(_n) not in _in_mono] + _mono_notes
    return (_MONO_CUT, _MONO_SLUR, notes)


def _prep_octave_tuning(notes, sotas):
    """SCALE/OCTAVE TUNING (GS): the table in force at each channel's first
    note, a temperament folded into f0; a later change is reported. Returns _OTUN."""
    # THE SAME SPLIT THE PITCH WHEEL GETS, and for the same reason: a table set
    # before the channel's first note and never changed is a TEMPERAMENT, and a
    # fixed factor on f0 reproduces it exactly. Real files send it once in the
    # header. One that changed mid-note would be a gesture, which this does not
    # model -- the last table in force at the channel's first note is used and
    # the change is reported rather than silently interpolated.
    _OTUN = {}
    for _c, _ev in sotas.items():
        # ON TIME ALONE, and stably. sorted() on the bare tuples broke ties on
        # the table itself, so two tables sent on the same tick came out in
        # order of their cents rather than the order they were sent -- which
        # mattered the moment GM System On started posting a zero table.
        _ev = sorted(_ev, key=lambda e: e[0])
        _f = min((_n[2] for _n in notes if _n[0] == _c), default=None)
        if _f is None:
            continue
        _tab = next((_t for _s, _t in reversed(_ev) if _s <= _f + 1e-6),
                    _ev[0][1])
        if any(abs(_x) > 1e-9 for _x in _tab):
            _OTUN[_c] = _tab
        # Only a change AFTER the first note is a change mid-piece. A header
        # that sets a table and then resets it on the same tick has changed
        # its mind before anyone played, which is nothing to report.
        if any(_s > _f + 1e-6 and _t != _tab for _s, _t in _ev):
            print("  scale/octave tuning changes mid-piece on channel %d; "
                  "the table in force at its first note is used" % _c)
    return _OTUN


def _prep_choir_parts(notes, path):
    """A CHOIR'S BODY BELONGS TO THE PART: each channel's voice part, lyric
    vowels and median pitch (tessitura). Returns (_lyr, _parts, _tess)."""
    # A CHOIR'S BODY BELONGS TO THE PART, NOT THE NOTE. Alto and tenor overlap
    # by a fourth, yet one section is women and the other men -- tracts 17%
    # apart -- so a per-note pitch rule cannot separate them and would flip the
    # body inside a line. A part's TESSITURA can: take each channel's median
    # pitch once and let every note of that channel be sung by the same people.
    _parts = _voice_parts(path)
    _lyr = _lyric_vowels(path)
    for _c, _v in _vocalise().items():          # a wordless part still has a vowel
        _lyr.setdefault(_c, [(0.0, _v, None, None)])
    _tess = {}
    for _e in notes:
        _tess.setdefault(_e[0], []).append(_e[1])
    _tess = {c: 440.0 * 2.0 ** ((sorted(v)[len(v) // 2] - 69) / 12.0)
             for c, v in _tess.items() if v}
    return (_lyr, _parts, _tess)


# THE ORGAN CONSOLE (tonelib.keyboards / couplers / rank_pipes): the channels
# a file plays one console organ from, each a keyboard, sound one organ -- its
# stops, chests and pipes the console's. A key press is ROUTES (tonelib.
# console_routes) to PIPES, and a pipe speaks once however many routes hold
# it. _prep_console_notes (before the organ's rows) puts the console on its
# home channel -- the first -- its registration controllers merged there, and
# turns the presses into PIPE-KEY NOTES: each pipe key's holders' overlapping
# spans one note. _prep_console_rows (after them) gives each such note its own
# organ key: each rank it holds its gate, the largest of its holders' routes
# (the stop drawn, the coupler's tab drawn, the holder's key down); a rank it
# does not hold, skipped. One holder on its own stop: that stop's own row.
_CONSOLE_KEY = {}       # (home channel, pipe key, on) -> the note's organ key
_CONSOLE_HOLD = {}      # that organ key -> {pipe stop: [(stop, tab, on, off)]}
_CONSOLE_SKIP = {}      # that organ key -> the ranks it does not hold
KEYBOARD_CC = 110       # a channel's keyboard on a console (its index), where a file names it
CONSOLE_OFF = False     # (live's templates: every pipe at the key, the console not routing them)


def _console_kbd(ccs, chans):
    """Each console channel's keyboard: its KEYBOARD_CC where the file sends
    one, else its place among the console's channels."""
    out = {}
    for i, c in enumerate(chans):
        v = next((val for _t, cc, val in in_order(ccs.get(c, [])) if cc == KEYBOARD_CC), None)
        out[c] = i if v is None else int(v)
    return out


def _prep_console_notes(ccs, ch_progs, notes, nblk):
    """The consoles' presses as pipe-key notes on each console's home
    channel, its channels' registration controllers merged there (see
    _CONSOLE_KEY). Notes of no console organ pass as they were."""
    _CONSOLE_KEY.clear(); _CONSOLE_HOLD.clear(); _CONSOLE_SKIP.clear()
    if CONSOLE_OFF:
        return notes
    cons = {}                       # family -> (class, [channels])
    for c, plist in ch_progs.items():
        for q in uniq_programs(plist):
            for k in voice_classes(q):
                if getattr(k, 'registerable', False) and T.is_console(k):
                    cons.setdefault(organ_family(k), (k, set()))[1].add(c)
    if not cons:
        return notes
    out = []
    held = {}                       # family -> [(home, pipe key, holder)]
    # (the routes a key opens, a class and keyboard and key: the same for every press)
    _rt = {}
    for fam, (pc, chs) in cons.items():
        chs = sorted(chs); home = chs[0]
        kbd = _console_kbd(ccs, chs)
        # (the registration: every console channel's stop word, couplers, crescendo
        #  and pedals, on the home channel)
        reg = set(T.word_ccs(pc)) | {4, T.COUPLER_CC} \
            | {T.box_cc(pc, b) for b in range(T.n_swell_boxes(pc))}
        merged = list(ccs.get(home, []))
        for c in chs[1:]:
            merged += [e for e in ccs.get(c, []) if e[1] in reg]
        ccs[home] = sorted(merged, key=lambda e: e[0])
        pr = pc(261.6, 0, 1, 1)
        _g, _s, rev = registration_blocks(home, pr, ccs, nblk)
        cons[fam] = (pc, chs, home, kbd, rev)
    for n in notes:
        c, key, on, off, v, cvv, pg = n
        k = property_class_for_note(pg, key) if pg is not None and not isinstance(pg, DrumProgram) else None
        fam = organ_family(k) if k is not None and getattr(k, 'registerable', False) else None
        if fam not in cons or c not in cons[fam][1]:
            out.append(n)
            continue
        pc, chs, home, kbd, rev = cons[fam]

        def live_in(evs):
            """Is the target up anywhere in [on, off)?"""
            cur = 0.0
            for t, tg in evs:
                if t > on and cur > 0.0:
                    return True
                if t >= off:
                    break
                cur = tg
            return cur > 0.0
        _rk = (fam, kbd[c], key)
        if _rk not in _rt:
            _rt[_rk] = T.console_routes(pc, kbd[c], key)
        for stop, tab, pstop, pkey in _rt[_rk]:
            if not live_in(rev.get(stop, ())) or (tab is not None and not live_in(rev.get(tab, ()))):
                continue                # (a route never open while the key is down: none)
            held.setdefault(fam, []).append((home, pkey, (on, off, v, cvv, pg, stop, tab, pstop)))
    for fam, hs in held.items():
        bykey = {}
        for home, pkey, h in hs:
            bykey.setdefault((home, pkey), []).append(h)
        for (home, pkey), lst in bykey.items():
            lst.sort(key=lambda h: h[0])
            grp = []
            for h in lst + [None]:
                if grp and (h is None or h[0] >= max(g[1] for g in grp)):
                    on = grp[0][0]; off = max(g[1] for g in grp)
                    out.append((home, pkey, on, off, grp[0][2], grp[0][3], grp[0][4]))
                    okey = ('console', home, pkey, on)
                    _CONSOLE_KEY[(home, pkey, on)] = okey
                    hold = {}
                    for g in grp:
                        hold.setdefault(g[7], []).append((g[5], g[6], g[0], g[1]))
                    _CONSOLE_HOLD[okey] = (fam, home, off, hold, cons[fam][0])
                    grp = []
                if h is not None:
                    grp.append(h)
    out.sort(key=lambda n: n[2])
    return out


def _route_events(rev, hs, on, off):
    """A pipe's gate targets in a pipe-key note [on, off): the largest of its
    holders' -- each its stop's target times its coupler tab's, while its key
    is down (a holder's own edges only where they are not the note's)."""
    ts = {on}
    for stop, tab, h0, h1 in hs:
        ts.update(t for t, _ in rev.get(stop, ()) if on < t < off)
        if tab is not None:
            ts.update(t for t, _ in rev.get(tab, ()) if on < t < off)
        if h0 > on:
            ts.add(h0)
        if h1 < off:
            ts.add(h1)

    def at(evs, t):
        cur = 0.0
        for et, tg in evs:
            if et > t:
                break
            cur = tg
        return cur
    out = []
    for t in sorted(ts):
        v = 0.0
        for stop, tab, h0, h1 in hs:
            if (h0 > on and t < h0) or (h1 < off and t >= h1):
                continue
            g = at(rev.get(stop, ()), t)
            if tab is not None:
                g *= at(rev.get(tab, ()), t)
            v = max(v, g)
        if not out or out[-1][1] != v:
            out.append((t, v))
    # (from time 0, as registration_blocks' events: the note's onset value before it)
    return [(0.0, out[0][1])] + out[1:] if out and out[0][0] > 0.0 else out


def _prep_console_rows(Grows, grow_of, crow_of, rankev_of, nblk):
    """Each pipe-key note's organ key (_CONSOLE_KEY): its ranks' gates."""
    zero = None
    for okey, (fam, home, off, hold, pc) in _CONSOLE_HOLD.items():
        hk = (home, fam)
        rev = rankev_of[hk]
        on = okey[3]
        nrev = dict(rev)                # (its swell boxes, its tremulants: the console's)
        skip = set()
        for r in [r[0] for r in pc.stop_ranks if r[1] is None]:
            grow_of[(okey, r)] = grow_of[(hk, r)]   # (a pipeless stop -- a Tremulant, a coupler's tab: the console's)
        for r in [r[0] for r in pc.stop_ranks if r[1] is not None]:
            hs = hold.get(r)
            if not hs:
                skip.add(r)
                if zero is None:
                    zero = len(Grows); Grows.append(np.zeros(nblk, np.float32))
                grow_of[(okey, r)] = zero; nrev[r] = [(0.0, 0.0)]
                continue
            if len(hs) == 1 and hs[0][0] == r and hs[0][1] is None and hs[0][2] <= on and hs[0][3] >= off:
                grow_of[(okey, r)] = grow_of[(hk, r)]   # (one holder on its own stop, the note's span: its row)
                continue
            # (its gate: the largest of its holders' -- each its stop's row times its
            #  tab's, times its key's window where that edge is not the note's -- the
            #  rows themselves, so a fade begun before the onset carries on as it does)
            row = None
            for stop, tab, h0, h1 in hs:
                g = Grows[grow_of[(hk, stop)]]
                if tab is not None:
                    g = g * Grows[grow_of[(hk, tab)]]
                if h0 > on or h1 < off:
                    w = [(h0, 1.0)] if h0 > on else []
                    w += [(h1, 0.0)] if h1 < off else []
                    g = g * onepole_blocks(w, nblk, 0.0 if h0 > on else 1.0)
                row = g if row is None else np.maximum(row, g)
            grow_of[(okey, r)] = len(Grows)
            Grows.append(np.asarray(row, np.float32))
            nrev[r] = _route_events(rev, hs, on, off)
        rankev_of[okey] = nrev
        crow_of[okey] = crow_of[hk]
        _CONSOLE_SKIP[okey] = skip


def _prep_organ_rows(_CMXEV, ccs, ch_progs, nblk, notes):
    """ORGAN REGISTRATION ROWS, keyed by (channel, organ): the gate and swell
    rows each registered organ's ranks and swell pedal ride. Returns (Grows,
    Srows, _laws, crow_of, grow_of, rankev_of, sh)."""
    # organ registration rows
    Grows=[]; Srows=[]; grow_of={}; crow_of={}; rankev_of={}; sh=(0.06,1.6,3.5,1500.0); _laws=[]
    # KEYED BY (channel, organ): a channel can change program from one
    # registered instrument to another (a tonewheel, then a harmonium), and
    # each has its own ranks, stop word and swell -- organ_family. A channel
    # with one organ is built exactly as it was.
    for ch, _plist in ch_progs.items():
        for pc in (c for q in uniq_programs(_plist) for c in voice_classes(q)):  # a layer's organ too
            if not getattr(pc, 'registerable', False):
                continue
            _orgk = (ch, organ_family(pc))
            if _orgk in rankev_of:
                continue
            _ORGAN_PC[_orgk] = pc         # (its class: 'check' gives the engine its table)
            # each later tone of this organ on the channel recalls its own
            # registration where its first note is (registration_blocks)
            _fam = _orgk[1]; _rcl = []; _ds = getattr(pc, 'default_stops', 1)
            for _e in sorted((_e for _e in notes if _e[0] == ch), key=lambda _e: _e[2]):
                for _c in voice_classes(_e[6]):
                    if getattr(_c, 'registerable', False) and organ_family(_c) == _fam:
                        _d = getattr(_c, 'default_stops', 1)
                        if _d != _ds:
                            _rcl.append((_e[2] - 1e-4, _d)); _ds = _d
                        break
            _bxr = []
            pr = pc(261.6,0,1,1); g,s,rev = registration_blocks(ch, pr, ccs, nblk, _CMXEV['amp'].get(ch),
                                                                recalls=_rcl, boxes=_bxr)
            rankev_of[_orgk]=rev
            if getattr(pr, 'swell_divisions', None):
                # THE SWELL BOXES (_prep_chest_wind): each pedal's travel kept for
                # its box, the kernel's whole-organ shutter left open (a row of
                # ones, no law): only the enclosed divisions swell
                rev['swellbox'] = [np.asarray(_b, np.float32).copy() for _b in _bxr]
                s = np.ones_like(s)
            crow_of[_orgk]=len(Srows); Srows.append(s)
            for r in pr.stop_ranks: k=r[0]; grow_of[(_orgk,k)]=len(Grows); Grows.append(g[k])
            if (T.word_ccs(pr)[0] == 11   # only what swells shapes the swell
                    and not getattr(pr, 'swell_divisions', None)):
                _laws.append((crow_of[_orgk], (pr.swell_floor, pr.swell_gain_power,
                                             pr.swell_hf_max, pr.swell_hf_ref_hz)))
    return (Grows, Srows, _laws, crow_of, grow_of, rankev_of, sh)


def _prep_swell_law(Srows, _laws, sh):
    """ONE SWELL LAW PER RENDER, every organ's own level: the law sh the
    kernel applies to every swell row. Returns sh."""
    # ONE SWELL LAW PER RENDER, BUT EVERY ORGAN'S OWN LEVEL. The kernel applies
    # one law (sh) to every swell row, and it used to be whichever organ was
    # processed LAST -- so with a Hammond and a church organ in one file each
    # got the other's box: the Hammond, whose swell is fixed open (floor 1.0),
    # took the flue's 0.06 floor, and a rock organ asked for -3 dB by CC7 came
    # out +16 (examples/qkbattle_mix.py). Now the law is a real box's -- the
    # first organ that has one -- and every other organ's row is re-mapped so
    # that law gives the LEVEL its own law would:
    #     L = f_i + (1 - f_i) s^p_i,   s' = ((L - f_g) / (1 - f_g))^(1/p_g)
    # A single-organ render keeps its own law and its rows untouched.
    if _laws:
        sh = next((lw for _r, lw in _laws if lw[0] < 1.0), _laws[-1][1])
        fg, pg = sh[0], sh[1]
        # (libm's pow, native.xpow: numpy's own is a last bit away on some,
        # and nvrender re-maps them too -- channel.cpp's nv_song_organ_rows)
        import native as _NVX
        for _r, (fi, pi, _hm, _hr) in _laws:
            if (fi, pi) == (fg, pg):
                continue
            _s = np.asarray(Srows[_r], np.float64)
            _L = fi + (1.0 - fi) * _NVX.xpow(np.clip(_s, 0.0, 1.0), pi)
            if fg < 1.0:
                Srows[_r] = _NVX.xpow(np.clip((_L - fg) / (1.0 - fg), 0.0, 1.0), 1.0 / pg)
            else:
                Srows[_r] = np.ones_like(_s)      # a law with no range: open
    return sh


def _prep_harmonium_wind(pc, ch, Grows, grow_of, nblk, notes, rankev_of, ccs, _WROWS, wrow_key):
    """THE HARMONIUM'S WIND (wind.HarmoniumWind): its chest under the reeds'
    draw, the feet (CC11 and the Expression stop) and the knees (CC21/22),
    and a row a (half, stop) -- its level and pitch. Returns the halves'
    pressures at the block edges (Pa, (nblk + 1, 2)), what note-on reads."""
    import wind as _WND
    _wk = (ch, organ_family(pc))
    _bt = (np.arange(nblk) + 0.5) * BLK / SR
    # the feet's aim, the Expression, the knees: a step a block
    _e11 = np.full(nblk, T.GM_DEFAULT_EXPRESSION / 127.0)
    _knee = np.full((nblk, 2), float('inf'))
    for _t, _cc, _val in in_order(ccs.get(ch, [])):
        if _cc == 11 or _cc == 121:
            _e11[_bt >= _t] = (_val if _cc == 11 else 127) / 127.0
        elif _cc in T.HARMONIUM_KNEE_CC:
            _knee[_bt >= _t, T.HARMONIUM_KNEE_CC.index(_cc)] = T.harmonium_knee(_val)
    _expr = np.zeros(nblk)
    for _t, tg in rankev_of[_wk].get('expression', ()):
        _expr[_bt >= _t] = tg
    _aim = np.array([T.harmonium_aim(pc, _e11[b], _expr[b] >= 0.5) for b in range(nblk)])
    # the reeds' draw at the reference, each half's, under each stop's gate
    _q7 = np.zeros((nblk, 2))
    _ranks = [r for r in pc.stop_ranks if r[1] is not None]
    for _n in notes:
        if _n[0] != ch or property_class_for_program(_n[6]) is not pc:
            continue
        _f = 440.0 * 2.0 ** ((_n[1] - 69) / 12.0)
        _b0 = min(nblk, int(_n[2] * SR / BLK)); _b1 = min(nblk, int(_n[3] * SR / BLK) + 1)
        if _b1 <= _b0:
            continue
        for r in _ranks:
            _kr = r[6] if len(r) > 6 else None
            if _kr is not None and not _kr[0] <= _n[1] <= _kr[1]:
                continue
            _sc = T.harmonium_stop_class(pc, r)
            _rat = r[1] if isinstance(r[1], (list, tuple)) else [r[1]]
            _w = sum(T.harmonium_draw(_sc, _f * q) for q in _rat)
            _q7[_b0:_b1, T.harmonium_half(r)] += _w * Grows[grow_of[(_wk, r[0])]][_b0:_b1]
    _hw = _WND.HarmoniumWind(pc, BLK / SR)
    _pts, _edges = _hw.blocks(_q7, _aim, _expr, _knee)
    # each half's lids at each edge (tonelib.harmonium_box_open: the Fortes, a step a block)
    _open = np.zeros((nblk + 1, 2))
    for _h, _sd in enumerate("BT"):
        _fx, _fe = np.zeros(nblk), np.zeros(nblk)
        for _arr, _nm in ((_fx, 'forte fixe '), (_fe, 'forte expr ')):
            for _t, tg in rankev_of[_wk].get(_nm + _sd, ()):
                _arr[_bt >= _t] = tg
        for b in range(nblk + 1):
            _bb = min(b, nblk - 1)
            _open[b, _h] = T.harmonium_box_open(float(_edges[b, _h]), _fx[_bb] >= 0.5, _fe[_bb] >= 0.5)
    _WROWS[ch] = {}
    for r in _ranks:
        _sc = T.harmonium_stop_class(pc, r)
        _h = T.harmonium_half(r)
        _key = ('harmonium', _h, _sc.__name__)
        wrow_key[(ch, r[0])] = _key
        if _key not in _WROWS[ch]:
            _WROWS[ch][_key] = _WND.harmonium_rows(_sc, _pts[:, _h, :], _edges[:, _h], _open[:, _h])
    if _VERBOSE_WIND:
        print("  harmonium wind ch%d: bass %.0f..%.0f Pa, treble %.0f..%.0f Pa, peak draw %.2f l/s"
              % (ch, _edges[:, 0].min(), _edges[:, 0].max(), _edges[:, 1].min(), _edges[:, 1].max(),
                 1000.0 * _q7.sum(1).max()))
        for _b in range(0, nblk, int(0.5 * SR / BLK)):
            print("    %5.1f s: aim %4.0f, draw %5.1f l/s, bass %4.0f Pa, treble %4.0f Pa"
                  % (_b * BLK / SR, _aim[_b], 1000.0 * _q7[_b].sum(), _edges[_b, 0], _edges[_b, 1]))
    return _edges


def harmonium_note_box(em, nt, rev):
    """A harmonium note's half's box at its onset: (the lids' opening, the
    Metaphone drawn) -- tonelib.harmonium_box_open at its wind."""
    sd = "B" if nt.note < T.HARMONIUM_SPLIT else "T"
    dr = lambda k: T.stop_drawn_at(rev.get(k, ()), nt.on)
    p = harmonium_note_pressure(em, nt)
    o = T.harmonium_box_open(p if p is not None else T.HARMONIUM_PRESSURE_REF,
                             dr('forte fixe ' + sd), dr('forte expr ' + sd))
    return o, dr('metaphone ' + sd)


def harmonium_note_pressure(em, nt):
    """A harmonium note's wind at its onset (Pa: its half's, from the chest's
    block edges), or None where it is the reference -- the baked voice, as
    every note was before the wind moved."""
    E = getattr(em, 'hwind', {}).get(nt.ch)
    if E is None:
        return None
    b = min(len(E) - 1, int(nt.on * SR / BLK))
    p = float(E[b][0 if nt.note < T.HARMONIUM_SPLIT else 1])
    return None if p == T.HARMONIUM_PRESSURE_REF else p


def _prep_chest_wind(Grows, ch_progs, grow_of, nblk, notes, rankev_of, ccs=None, _HWIND=None):
    """THE CHEST'S WIND (wind.py): one pressure per organ channel, its wander,
    its sag under the pipes speaking, and the Tremulant. Returns (_WROWS, wrow_key)."""
    # THE CHEST'S WIND (wind.py): one pressure per organ channel -- a division
    # stands on its own chest -- moved by its wander and its sag under the
    # pipes speaking (TUNING_WIND) and by the Tremulant when drawn (a stop, on
    # whatever TUNING_WIND says). Every rank answers it by its family: the
    # pitch rides a bend row per (channel, family), the level that row's BL.
    # Built whole here, before any note, so a stream is the table by
    # construction. A channel with neither gets no rows, and renders as it did.
    _WROWS = {}              # channel -> {(a, b): (ratio per block, level at block edges)}
    wrow_key = {}            # (channel, rank) -> (a, b)
    for ch, _plist in ch_progs.items():
        pc = next((c for q in uniq_programs(_plist) for c in voice_classes(q)
                   if getattr(c, 'registerable', False)), None)
        if pc is None:
            continue
        if getattr(pc, 'harmonium_wind', False):
            _HWIND[ch] = _prep_harmonium_wind(pc, ch, Grows, grow_of, nblk, notes, rankev_of, ccs or {},
                                              _WROWS, wrow_key)
            continue
        if not T.organ_wind(pc):
            continue                            # not a pipe organ (nor a divider organ's vibrato)
        _wk = (ch, organ_family(pc))
        _tr = rankev_of[_wk].get('tremulant', ())
        # (MORE TREMULANTS, tonelib.tremulant_more: (its stop, its divisions) each -- native's trem_more)
        _tmore = [(rankev_of[_wk].get(_n, ()), tuple(_dv)) for _n, _dv in getattr(pc, 'tremulant_more', ())]
        _trem_on = (any(tg >= 0.5 for _t, tg in _tr) or any(tg >= 0.5 for _e, _ in _tmore for _t, tg in _e)) \
            and pc.tremulant_depth > 0.0
        _wsc = wind_scale_for(pc)
        # (the Swell's box rides these rows too: a swell pedal that moves needs them)
        _sbx = rankev_of[_wk].get('swellbox')
        _box = _sbx is not None
        if not (_wsc or _trem_on or _box):
            continue
        import wind as _WND
        _bt = (np.arange(nblk) + 0.5) * BLK / SR
        _trem = np.zeros(nblk)
        for _t, tg in _tr:                      # the stop's draw, a step per block
            _trem[_bt >= _t] = tg
        _tml = []
        for _e, _dv in _tmore:
            _tm = np.zeros(nblk)
            for _t, tg in _e:
                _tm[_bt >= _t] = tg
            _tml.append((_tm, _dv))
        # A CHEST PER DIVISION (tonelib.divisions): each its own ranks' demand
        _ndiv = T.n_divisions(pc)
        _dem = np.zeros((_ndiv, nblk + 1))
        _ranks = [r for r in pc.stop_ranks if r[1] is not None]
        for _n in notes:
            if _n[0] != ch or property_class_for_program(_n[6]) is not pc:
                continue
            _f = 440.0 * 2.0 ** ((_n[1] - 69) / 12.0)
            _b0 = min(nblk, int(_n[2] * SR / BLK)); _b1 = min(nblk, int(_n[3] * SR / BLK) + 1)
            if _b1 <= _b0:
                continue
            # (a console's pipe-key note: its own gates, its pipes alone -- a pipe draws once)
            _ok = _CONSOLE_KEY.get((ch, _n[1], _n[2]), _wk)
            _skp = _CONSOLE_SKIP.get(_ok, ())
            for r in _ranks:
                if r[0] in _skp:
                    continue
                _rat = r[1] if isinstance(r[1], (list, tuple)) else [r[1]]
                # each rank its own pipes' draw (wind.draw_law: the simulated pipe's)
                _law = _WND.draw_law(T.rank_wind_class(pc, r))
                _w = sum(_WND.rank_draw(_law, _f * q) for q in _rat)
                _dem[T.rank_division(pc, r), _b0:_b1] += _w * Grows[grow_of[(_ok, r[0])]][_b0:_b1]
        _ps = []
        for _d in range(_ndiv):
            # (the first chest keeps the channel's seed; the Tremulant only on its divisions)
            _wd = _WND.Wind(pc, BLK / SR, seed=ch + 7919 * _d, scale=_wsc, wander_scale=(1.0 if _wsc else 0.0))
            _tw = _trem if T.division_tremulant(pc, _d) else np.zeros(nblk)
            _on = [_tm * (_k + 2.0) for _k, (_tm, _dv) in enumerate(_tml) if _d in _dv or _ndiv == 1]
            if _on:                             # (a chest shaken while any of its tremulants is drawn:
                _tw = np.maximum.reduce([_tw] + _on)    #  WHICH, the row's value -- wind.Wind's own numbers each)
            _ps.append(_wd.blocks(_dem[_d, :nblk], _tw))
        _WROWS[ch] = {}
        for r in _ranks:
            _wc = T.rank_wind_class(pc, r)
            _ab = (float(_wc.wind_pitch_exp), float(_wc.wind_level_exp))
            _d = T.rank_division(pc, r)
            _key = _ab if _ndiv == 1 else (_d,) + _ab
            _bxi = T.swell_box(pc, r) if _sbx is not None else None
            _boxed = _bxi is not None
            wrow_key[(ch, r[0])] = _key + (0,) if _boxed else _key
            if not _boxed and _key not in _WROWS[ch]:
                _WROWS[ch][_key] = _WND.pitch_level(_ps[_d], *_ab)
            elif _boxed and _key + (0,) not in _WROWS[ch]:
                # THE SWELL'S BOX (tonelib.organ_box_gain): a row an octave band,
                # in order, each this chest's times the box's gain at its centre,
                # the pedal's opening each block (its swell row, float32 as the
                # native's), each edge its block's
                _rr, _lv = _WND.pitch_level(_ps[_d], *_ab)
                _op = [T.organ_box_open(float(_sbx[_bxi][min(e, nblk - 1)])) for e in range(nblk + 1)]
                for _k, _fc in enumerate(pc.swellbox_band_hz):
                    _WROWS[ch][_key + (_k,)] = (_rr, _lv * np.array([T.organ_box_gain(pc, _fc, _o, _bxi) for _o in _op]))
        if _VERBOSE_WIND:
            for _d, _p in enumerate(_ps):
                print("  wind ch%d chest %d: pressure %.4f..%.4f, peak draw %.1f units%s"
                      % (ch, _d, _p.min(), _p.max(), _dem[_d].max(), ", tremulant" if _trem_on else ""))
    return (_WROWS, wrow_key)


def _prep_breath(ch_progs, crow_of, nblk):
    """THE PLAYER'S BREATH: per played-pipe channel, slow noises for the tone's
    level, the breath noise's level and the pitch, at block edges. Returns _BREATH."""
    # THE PLAYER'S BREATH (tonelib.SynthProperties.breath_wobble_db): on a
    # channel a played pipe sounds on, the tone's level, the breath noise's
    # level and the pitch -- each slow noise (one pole at its corner, unit
    # variance from the first edge). The levels ride BEND ROWS' levels (BL,
    # below), given at block EDGES and ramped across each block: as gate rows,
    # held a block, every 11.6 ms step on a loud fundamental was a click and
    # the breath crackled (kurtosis 21 against the recordings' 4). Seeded by
    # the channel, built whole here: a stream is the table by construction.
    _BREATH = {}             # ch -> (tone level at edges, noise level at edges, pitch ratio a block)
    for ch, _plist in ch_progs.items():
        if any(k[0] == ch for k in crow_of):
            continue
        pc = next((c for c in (property_class_for_program(q) for q in uniq_programs(_plist))
                   if getattr(c, 'breath_wobble_db', 0.0) > 0.0
                   or getattr(c, 'breath_noise_wobble_db', 0.0) > 0.0
                   or getattr(c, 'breath_pitch_cents', 0.0) > 0.0), None)
        if pc is None:
            continue
        _rng = np.random.default_rng(9173 + ch)

        def _wander(fc):
            a = math.exp(-2.0 * math.pi * fc * BLK / SR)
            b = math.sqrt(1.0 - a * a)
            z = _rng.standard_normal(nblk + 1)
            y = np.empty(nblk + 1)
            y[0] = z[0]
            for i in range(1, nblk + 1):
                y[i] = a * y[i - 1] + b * z[i]
            return y
        _tz = _wander(pc.breath_wobble_hz)
        _sh = float(pc.breath_noise_wobble_share)
        _nz = _sh * _tz + math.sqrt(max(0.0, 1.0 - _sh * _sh)) * _wander(pc.breath_noise_wobble_hz)
        _ps = float(pc.breath_pitch_share)
        _pz = _ps * _tz + math.sqrt(max(0.0, 1.0 - _ps * _ps)) * _wander(pc.breath_pitch_hz)
        _pzb = 0.5 * (_pz[:-1] + _pz[1:])                 # a block's pitch: its edges' mean
        # (libm's pow, native.xpow: numpy's is SVML, and the engine's rows are libm's)
        import native as _NVB
        _BREATH[ch] = (_NVB.xpow(10.0, pc.breath_wobble_db * _tz / 20.0),
                       _NVB.xpow(10.0, pc.breath_noise_wobble_db * _nz / 20.0),
                       _NVB.xpow(2.0, pc.breath_pitch_cents * _pzb / 1200.0))
    return _BREATH


def _prep_pitch_bend(_CMXEV, _cmx_at, _pwseq, _sys, gmon, master, nblk, notes, pws, rpns):
    """PITCH BEND: A TUNING IS NOT A GESTURE. Each channel's pitch ratio from the
    wheel, RPNs, master tuning, MPE zones and the matrix, split into a fixed
    tuning (_BTUN, folded into f0) and a moving gesture (_BGEST); and the
    channels whose notes meend. Returns (_BGEST, _BTUN, _MEEND_CH, _mpe_member,
    _pitch_stream)."""
    # ---- PITCH BEND: A TUNING IS NOT A GESTURE ----------------------------
    # The wheel carries two entirely different things and they need different
    # machinery, so they are separated here rather than downstream.
    #
    # A bend SET BEFORE THE CHANNEL'S FIRST NOTE AND NEVER MOVED is a TUNING.
    # John Sankey's bwv847.mid and bwv974.mid are the reason this matters: they
    # put one pitch class on each channel and one static bend on each, which is
    # a temperament written in twelve numbers -- C +0.0 cents, C# -9.8, D -7.7,
    # D# -5.9, E -9.8, F -2.0, F# -11.7, G -3.8, G# -7.8, A -11.7, A# -3.9,
    # B -7.8. The renderer threw it away. A tuning goes into f0 with the other
    # fixed pitch offsets, costs nothing, is EXACT, and is honoured by every
    # voice -- including the harpsichord those files are written for, which
    # could not bend a note if it wanted to.
    #
    # A bend that MOVES WHILE THE CHANNEL IS SOUNDING is a GESTURE, and only a
    # voice that can physically be bent gets one. (A-Team.mid is the corpus's
    # only example: 0 to +200 cents in 57 ms on a guitar.)
    #
    # The classifier is not a heuristic and has no threshold: if the wheel
    # never moves while anything is sounding, a fixed offset reproduces it
    # EXACTLY, and there is nothing left to approximate.
    _BTUN = {}          # channel -> fixed ratio, folded into f0
    _BGEST = {}         # channel -> [(t, residual ratio)], only where it moves
    _first_on = {}
    for _n in notes:
        if _n[0] not in _first_on or _n[2] < _first_on[_n[0]]:
            _first_on[_n[0]] = _n[2]
    # ONE RATIO PER CHANNEL, FROM FIVE INPUTS: the wheel over its range (RPN 0),
    # the channel's coarse and fine tuning (RPN 2, 1), and the device's master
    # coarse and fine tuning (Universal Realtime 04 04, 04 03). The split below
    # then runs on the PRODUCT, so a coarse tune set in the header is a
    # temperament exactly as a static wheel is, and an RPN 0 change while the
    # wheel is off centre moves the pitch -- which is the entire point of RPN 0.
    # tonelib.channel_pitch_ratio is the same function live.py's _repitch uses.
    #
    # IN THE ORDER THE FILE SENT THEM, not by a rule about which kind of
    # message usually comes first. Most of these land on the same tick -- a
    # file's header is all tick zero -- and the first draft broke those ties by
    # putting GM System On first, on the theory that that is where files put
    # it. A file that tunes and THEN resets was left tuned. Message order is
    # the only tie-break that is not a guess.
    def _pitch_stream(_c, with_master=True):
        _ev = [(_t, _q, 'wheel', _p) for _t, _q, _p in _pwseq.get(_c, ())]
        _ev += [(_t, _q, _k, _v) for _t, _k, _v, _q in rpns.get(_c, ())
                if _k in ('range', 'fine', 'coarse')]
        if with_master:
            _ev += [(_t, _q, 'm' + _k, _v) for _t, _k, _v, _q in master
                    if _k in ('fine', 'coarse')]
        _ev += [(_t, _q, 'gmon', None) for _t, _q in gmon]
        _ev.sort(key=lambda e: (e[0], e[1]))
        st = {}
        out = []
        for _t, _o, _k, _v in _ev:
            if _k == 'gmon':
                st = {}
            else:
                st[_k] = _v
            out.append((_t, T.channel_pitch_ratio(
                st.get('range', T.BEND_RANGE_SEMITONES), st.get('wheel', 0),
                st.get('coarse', 0.0), st.get('fine', 0.0),
                st.get('mcoarse', 0.0), st.get('mfine', 0.0))))
        return out

    # MPE: a MEMBER channel is not a tuning and a gesture -- every note on it
    # brings its own bend -- so its pitch is decided per note below (_MPE_AT),
    # and the channel split is for everything else.
    _mpe_ev = _sys.get('mpe') or []

    def _zone_at(_c, _t):
        _z = None
        for _t0, _chs in _mpe_ev:
            if _t0 <= _t + 1e-9:
                _z = _chs
            else:
                break
        return (_z or {}).get(_c)

    def _manager(_c, _t):
        _z = _zone_at(_c, _t)
        return None if _z is None else 16 * _z[0] + (0 if _z[1] == 'lower' else 15)
    _mpe_member = {}
    if _mpe_ev:
        for _n in notes:
            _m = _manager(_n[0], _n[2])
            if _m is not None and _m != _n[0]:
                _mpe_member[(_n[0], _n[1], _n[2])] = _m
    _mchans = {k[0] for k in _mpe_member}
    # A MEEND IS THE NOTE'S, NOT THE CHANNEL'S (tonelib.meend_cents): a channel
    # whose notes lock their bend to the tuning's swaras (bend_detents) has its
    # wheel read per note below (_MEEND_AT), and is left out of the channel's
    # tuning/gesture split here so the bend is not applied twice
    _MEEND_CH = set()
    for _n in notes:
        if (_n[0] in _pwseq and not isinstance(_n[6], DrumProgram)
                and getattr(property_class_for_note(_n[6], _n[1]), 'bend_detents', False)):
            _MEEND_CH.add(_n[0])
    _pchans = (set(pws) | set(rpns) | (set(_first_on) if master else set()) | set(_CMXEV['pitch'])
               | set(_CMXEV['vib'])) - _mchans - _MEEND_CH
    _bdt2 = BLK / float(SR)
    for _c in _pchans:
        _ev = _pitch_stream(_c)
        if _c in _CMXEV['pitch'] or _c in _CMXEV['vib']:
            # ...times the controller matrix's PITCH (ctrlmatrix: a source other
            # than the bend into pitch, in semitones), each change a ratio
            # event; and its VIBRATO (LFO1 pitch depth from aftertouch, a CC, the
            # bend: a gesture on a note already sounding) as a sine on the same
            # stream, a point a block wherever its depth is up -- the bend
            # row's phase runs on across blocks, so its steps do not click
            _mev = [(_t, 2.0 ** (_s / 12.0)) for _t, _s in _CMXEV['pitch'].get(_c, ())]
            if _c in _CMXEV['vib']:
                _vev = _CMXEV['vib'][_c]
                _pv = 0.0
                _vi = 0
                _psemi = 0.0
                _pit = _CMXEV['pitch'].get(_c, ())
                _pj = 0
                _was = False
                for _kb in range(nblk):
                    _tb = (_kb + 0.5) * _bdt2
                    while _vi < len(_vev) and _vev[_vi][0] <= _tb:
                        _pv = _vev[_vi][1]; _vi += 1
                    while _pj < len(_pit) and _pit[_pj][0] <= _tb:
                        _psemi = _pit[_pj][1]; _pj += 1
                    if _pv <= 0.0:
                        if _was:                # back to the plain pitch as it stops
                            _mev.append((_kb * _bdt2, 2.0 ** (_psemi / 12.0)))
                        _was = False
                        continue
                    _was = True
                    _hz = max(0.5, TREMOLO_MATRIX_HZ + _cmx_at('rate', _c, _tb))
                    _mev.append((_kb * _bdt2, 2.0 ** ((_psemi * 100.0 + _pv * math.sin(2.0 * math.pi * _hz * _tb)) / 1200.0)))
                _mev.sort()
            _merged, _rb, _rm = [], 1.0, 1.0
            for _t, _k, _r in sorted([(_t, 0, _r) for _t, _r in (_ev or ())] + [(_t, 1, _r) for _t, _r in _mev]):
                if _k == 0:
                    _rb = _r
                else:
                    _rm = _r
                _merged.append((_t, _rb * _rm))
            _ev = _merged
        _f = _first_on.get(_c)
        if _f is None or not _ev:
            continue                            # tuning a silent channel
        # THE VALUE IN FORCE AT THE FIRST NOTE, which is the LAST event at or
        # before it. This used to take the FIRST such event: a file that set
        # the wheel twice before playing was tuned by the setting it had
        # already changed its mind about.
        _pre = [_r for _t, _r in _ev if _t <= _f + 1e-6]
        _tun = _pre[-1] if _pre else 1.0
        # Only what happens once the channel is sounding can be a gesture;
        # anything earlier is folded into the tuning above.
        _res = [(_t, _r / _tun) for _t, _r in _ev if _t > _f + 1e-6]
        if abs(_tun - 1.0) > 1e-12:
            _BTUN[_c] = _tun
        if any(abs(_r - 1.0) > 1e-9 for _, _r in _res):
            _BGEST[_c] = _res
    return (_BGEST, _BTUN, _MEEND_CH, _mpe_member, _pitch_stream)


def _prep_bend_rows(FREQ_E, _BGEST, _F, _MEEND_CH, _pwseq, nblk, notes, rpns):
    """THE BEND ROWS: each meend note's own row (_MEEND_AT) and each gesturing
    channel's. Returns (BCrows, BRrows, _MEEND_AT, brow_of)."""
    BRrows=[]; BCrows=[]; brow_of={}
    # THE MEEND, per note: the wheel's pull, from this note, mapped through the
    # tuning's swaras above it (tonelib.meend_detents/meend_cents) -- the
    # secondary tuning's raga when one is set, else every key of the table the
    # note is tuned in -- over the file's RPN 0 range, or the class's own when
    # it sets none. (ratio at Note On, its own row), as _MPE_AT.
    _MEEND_AT = {}
    if _MEEND_CH:
        import ragas as _RG
        for _n in notes:
            _c, _nt, _on, _off = _n[0], _n[1], _n[2], _n[3]
            if _c not in _MEEND_CH or isinstance(_n[6], DrumProgram):
                continue
            _pcm = property_class_for_note(_n[6], _nt)
            if not getattr(_pcm, 'bend_detents', False):
                continue
            _ind = getattr(_pcm, 'tuning_family', None) == 'indian'
            _tab = FREQ_E if (FREQ_E is not None and _ind) else _F(_c, _on)
            _tab = natural_for(_pcm, _tab) or _tab
            _sa = (T.raga_sa_note if (T.raga_sa_note is not None and (_ind or FREQ_E is None))
                   else int(getattr(_pcm, 'sympathetic_tonic', 60)))
            if _sa not in _tab or _nt not in _tab:
                continue
            if T.raga_spec and (_ind or FREQ_E is None):
                _sy, _rg, _, _ = _RG.parse(T.raga_spec)
                _sw = [_cv for _, _cv in _RG.swaras(_sy, _rg)]
            else:
                _sw = [1200.0 * math.log2(_tab[_sa + _k] / _tab[_sa]) for _k in range(12)]
            _nc = 1200.0 * math.log2(_tab[_nt] / _tab[_sa])
            _rng = [(_t, _v) for _t, _k, _v, _q in rpns.get(_c, ()) if _k == 'range']
            _rst = ([_v for _t, _v in _rng if _t <= _on + 1e-9] or [None])[-1]
            if _rst is None:
                _rst = float(getattr(_pcm, 'bend_range_semitones', T.BEND_RANGE_SEMITONES))
            _det = T.meend_detents(_nc, _sw, 100.0 * _rst)
            _st = float(getattr(_pcm, 'meend_strength', 0.6))

            def _ratio(_w):
                return 2.0 ** (T.meend_cents(100.0 * _rst * _w / 8192.0, _det, _st) / 1200.0)
            _wseq = sorted((_t, _p) for _t, _q, _p in _pwseq.get(_c, ()))
            _w0 = ([_p for _t, _p in _wseq if _t <= _on + 1e-9] or [0])[-1]
            _r0 = _ratio(_w0)
            _mv = [(_t, _ratio(_p) / _r0) for _t, _p in _wseq if _on + 1e-9 < _t <= _off]
            _row = -1
            if any(abs(_r - 1.0) > 1e-9 for _, _r in _mv):
                _r, _cc = bend_blocks(_mv, nblk)
                _row = len(BRrows); BRrows.append(_r); BCrows.append(_cc)
            _MEEND_AT[(_c, _nt, _on)] = (_r0, _row)
    for _c, _ev in _BGEST.items():
        _r, _cc = bend_blocks(_ev, nblk)
        brow_of[_c] = len(BRrows); BRrows.append(_r); BCrows.append(_cc)
    return (BCrows, BRrows, _MEEND_AT, brow_of)


def _prep_breath_rows(BCrows, BRrows, _BREATH, brow_of, nblk):
    """THE BREATH'S ROWS: per breathing channel, a bend row for the pitch with
    the tone's level as its BL, and one for the breath noise. Returns
    (_BLrows, bbrow_of)."""
    # THE BREATH'S ROWS (above): per channel, a bend row carrying the pitch
    # (times the channel's gesture, if it has one; the phase summed exactly as
    # bend_blocks sums it) with the TONE'S level as its BL, and an unbent row
    # with the BREATH NOISE'S level. Only a note of a breathing class takes them.
    bbrow_of = {}; _BLrows = {}
    for _c, (_tl, _nl, _rt) in _BREATH.items():
        _r = _rt.astype(np.float32)
        if _c in brow_of:
            _r = (BRrows[brow_of[_c]].astype(np.float64) * _r).astype(np.float32)
        _cc = np.concatenate(([0.0], np.cumsum((_r.astype(np.float64) - 1.0) * BLK)))[:nblk]
        _i = len(BRrows); BRrows.append(_r); BCrows.append(_cc)
        _BLrows[_i] = _tl.astype(np.float32)
        _j = len(BRrows); BRrows.append(np.ones(nblk, np.float32)); BCrows.append(np.zeros(nblk))
        _BLrows[_j] = _nl.astype(np.float32)
        bbrow_of[_c] = (_i, _j)
    return (_BLrows, bbrow_of)


_WIND_ROWS_CH = {}           # channel -> its wind rows, every one, in order (_prep_wind_rows)


def _prep_wind_rows(BCrows, BRrows, _BLrows, _WROWS, nblk, wrow_key):
    """THE WIND'S ROWS: a bend row per (channel, organ family), its phase the
    running sum of the chest's ratio. Returns wrow_of."""
    # the wind's rows (above): a bend row per (channel, family), its phase the
    # running sum of its ratio exactly as bend_blocks makes it, and its level
    wrow_of = {}
    _WIND_ROWS_CH.clear()
    for _c, _fams in _WROWS.items():
        for _ab, (_r, _lv) in _fams.items():
            _r = _r.astype(np.float32)          # the ratio the kernel reads, summed as it is
            _cc = np.concatenate(([0.0], np.cumsum((_r.astype(np.float64) - 1.0) * BLK)))[:nblk]
            _i = len(BRrows); BRrows.append(_r); BCrows.append(_cc)
            _WIND_ROWS_CH.setdefault(_c, []).append(_i)     # (every row: a band's too, in order)
            _BLrows[_i] = _lv.astype(np.float32)
            for (_c2, _k), _ab2 in wrow_key.items():
                if _c2 == _c and _ab2 == _ab:
                    wrow_of[(_c, _k)] = _i
    return wrow_of


def _prep_mpe_pitch(BCrows, BRrows, _mpe_member, _pitch_stream, nblk, notes):
    """MPE, PER NOTE: the member's bend times the manager's; the value at Note On
    into f0, what moves after on the note's own row. Returns _MPE_AT."""
    # MPE, PER NOTE: the member's bend plus the manager's, in semitones -- a
    # product of ratios (M1-100-UM Appendix C). The value in force at Note On
    # goes into that note's f0; what moves afterwards is the note's own row:
    # its member's bend until its Note Off and no longer (2.2.6), its
    # manager's for as long as it sounds (A.4.1). (ratio at onset, row).
    _MPE_AT = {}
    if _mpe_member:
        def _val(_st, _tt, _d=1.0):
            _v = _d
            for _t0, _r in _st:
                if _t0 <= _tt + 1e-9:
                    _v = _r
                else:
                    break
            return _v
        _sm = {}
        for (ch, note, on), mgr in _mpe_member.items():
            if ch not in _sm:
                _sm[ch] = _pitch_stream(ch)
            if ('m', mgr) not in _sm:
                _sm[('m', mgr)] = _pitch_stream(mgr, with_master=False)
        _offs = {(n[0], n[1], n[2]): (n[3], n[6]) for n in notes if (n[0], n[1], n[2]) in _mpe_member}
        for (ch, note, on), mgr in _mpe_member.items():
            off, prog = _offs[(ch, note, on)]
            ms, gs = _sm[ch], _sm[('m', mgr)]
            r0 = _val(ms, on) * _val(gs, on)
            row = -1
            bendable = (not isinstance(prog, DrumProgram)
                        and getattr(property_class_for_note(prog, note), 'pitch_bendable', True))
            moves = sorted({_t for _t, _ in ms if on + 1e-9 < _t <= off}
                           | {_t for _t, _ in gs if _t > on + 1e-9})
            if bendable and moves:
                ev = [(_t, _val(ms, min(_t, off)) * _val(gs, _t) / r0) for _t in moves]
                if any(abs(_r - 1.0) > 1e-9 for _, _r in ev):
                    _r, _cc = bend_blocks(ev, nblk)
                    row = len(BRrows); BRrows.append(_r); BCrows.append(_cc)
            _MPE_AT[(ch, note, on)] = (r0, row)
    return _MPE_AT


def contour_integral(pts, t):
    """A CLASS's PITCH CONTOUR (tonelib.SynthProperties.pitch_contour): the
    integral from the note's onset to t seconds of (its ratio - 1), the
    ratio 2^(semitones/12), the points ((s, semitones), ...) joined straight
    in semitones and held before the first and past the last -- in closed
    form, a segment at a time, so a row's block means are exact and its phase
    never drifts (native/bend.cpp's nv_contour_integral, operation for
    operation). The points as the note plays them: from its first value."""
    if t <= 0.0:
        return 0.0
    acc = 0.0
    n = len(pts)
    a = 0.0
    u = pts[0][1]
    # (held at the first value up to the first point)
    if pts[0][0] > 0.0:
        b = pts[0][0] if pts[0][0] < t else t
        acc += (2.0 ** (u / 12.0) - 1.0) * (b - a)
        a = b
        if a >= t:
            return acc
    for i in range(n - 1):
        s0, u0 = pts[i]
        s1, u1 = pts[i + 1]
        if s1 <= s0:
            continue
        if t <= s0:
            break
        b = s1 if s1 < t else t
        ub = u0 + (u1 - u0) * (b - s0) / (s1 - s0)
        if ub - u0 == 0.0:
            acc += (2.0 ** (u0 / 12.0) - 1.0) * (b - s0)
        else:
            acc += (b - s0) * 12.0 / ((ub - u0) * 0.6931471805599453) * (2.0 ** (ub / 12.0) - 2.0 ** (u0 / 12.0)) - (b - s0)
        a = b
        if a >= t:
            return acc
    if a < pts[-1][0]:
        a = pts[-1][0]
    if t > a:                                   # (held at the last)
        acc += (2.0 ** (pts[-1][1] / 12.0) - 1.0) * (t - a)
    return acc


def contour_row(pts, on, nblk, rg=None):
    """A contour note's own bend row: (BR float32, BC float64) a block, the
    contour from the note's onset ON (seconds) relative to its first value --
    which goes into f0 -- times rg, the channel's gesture (bend_blocks' r),
    where it bends. The block's mean ratio from the exact integral; C the
    running sum of (r - 1) * BLK, as bend_blocks keeps it."""
    s0 = pts[0][1]
    rel = tuple((p[0], p[1] - s0) for p in pts)
    BR = np.ones(nblk, np.float32)
    BC = np.zeros(nblk, np.float64)
    c = 0.0
    prev = contour_integral(rel, 0.0 * BLK / SR - on)
    for b in range(nblk):
        nxt = contour_integral(rel, (b + 1) * BLK / SR - on)
        rc = 1.0 + (nxt - prev) * SR / BLK
        prev = nxt
        rr = rc * float(rg[b]) if rg is not None else rc
        BR[b] = rr
        BC[b] = c
        c = c + (rr - 1.0) * BLK
    return BR, BC


def _prep_class_contour(BCrows, BRrows, _BGEST, _PN_AT, nblk, notes):
    """A CLASS's PITCH CONTOUR (tonelib pitch_contour: the meow's fall): each
    such note's first value into f0 and a row of its own -- as MIDI 2.0's
    per-note pitch keeps one (_PN_AT), so the fader, the wind and the row's
    choice take it as they take those. A note with per-note pitch of its own
    keeps that (native/nvrender.cpp the same)."""
    for (ch, note, on, off, vel, _cvv, prog) in notes:
        if isinstance(prog, DrumProgram) or (ch, note, on) in _PN_AT:
            continue
        cls = property_class_for_note(prog, note)
        pts = tuple(getattr(cls, 'pitch_contour', ()) or ())
        if not pts:
            continue
        rg = None
        chev = _BGEST.get(ch, []) if getattr(cls, 'pitch_bendable', True) else []
        if chev:
            rg, _cg = bend_blocks(chev, nblk)
        _r, _cc = contour_row(pts, on, nblk, rg)
        row = len(BRrows); BRrows.append(_r); BCrows.append(_cc)
        _PN_AT[(ch, note, on)] = (None, 2.0 ** (pts[0][1] / 12.0), row)


def _prep_per_note_pitch(BCrows, BRrows, _BGEST, _F, _OTUN, _sys, nblk, notes):
    """MIDI 2.0 PER-NOTE PITCH: each note's absolute pitch and bend at onset,
    and a row of its own when it moves. Returns _PN_AT."""
    # MIDI 2.0 PER-NOTE PITCH, per note: (absolute semitones at onset or None,
    # the per-note bend ratio at onset, and a bend row of its own when the
    # pitch moves while it sounds). The row is the channel's gesture times the
    # note's own movement, so the kernel is unchanged: one row per note.
    _PN_AT = {}
    _pnd = _sys.get('pn') or {}
    if any(_pnd.get(k) for k in ('attr', 'p725', 'bend')):
        def _step(evs, tt, default):
            v = default
            for _t, _v in evs:
                if _t <= tt + 1e-9:
                    v = _v
                else:
                    break
            return v
        for (ch, note, on, off, vel, _cvv, prog) in notes:
            if isinstance(prog, DrumProgram):
                continue
            _k = (ch, note)
            _attr = _pnd['attr'].get((ch, note, on))
            _p7 = _pnd['p725'].get(_k, [])
            _bd = _pnd['bend'].get(_k, [])
            _rg = _pnd['range'].get(ch, [])
            if _attr is None and not _p7 and not _bd:
                continue
            _tuned = _F(ch, on)[note] * (2.0 ** (_OTUN[ch][note % 12] / 1200.0)
                                         if _OTUN.get(ch) else 1.0)

            def _abs(tt):
                p = _attr if _attr is not None else _step(_p7, tt, None)
                return None if p is None else p

            def _hz(tt):
                p = _abs(tt)
                return 440.0 * 2.0 ** ((p - 69.0) / 12.0) if p is not None else _tuned

            def _pb(tt):
                b = _step(_bd, tt, 0.0)
                return 2.0 ** (b * _step(_rg, tt, T.PN_BEND_RANGE) / 12.0) if b else 1.0
            p0, b0 = _abs(on), _pb(on)
            moves = sorted({_t for _t, _ in (([] if _attr is not None else _p7) + _bd + _rg)
                            if on + 1e-9 < _t <= off})
            row = -1
            if moves:
                bendable = getattr(property_class_for_note(prog, note), 'pitch_bendable', True)
                chev = _BGEST.get(ch, []) if bendable else []
                ref = _hz(on) * b0
                times = sorted({_t for _t, _ in chev} | set(moves))
                ev = [(_t, _step(chev, _t, 1.0) * (_hz(_t) * _pb(_t) / ref)) for _t in times]
                _r, _cc = bend_blocks(ev, nblk)
                row = len(BRrows); BRrows.append(_r); BCrows.append(_cc)
            _PN_AT[(ch, note, on)] = (p0, b0, row)
    return _PN_AT


def _prep_siren(BCrows, BRrows, _BLrows, _F, _mpe_member, ats, ccs, nblk, notes, pts):
    """THE SIREN'S ROTOR (siren.py): each siren note's disc speed integrated a
    block at a time, wound up by its drive and coasting. Returns _SIREN_AT."""
    # THE SIREN'S ROTOR (siren.py; tonelib siren_rotor): a siren's pitch is its
    # disc's speed, and its speed has inertia -- wound up by its drive, coasting
    # without it. Each siren note gets its rotor integrated a block at a time
    # into a ROW of its own (the mean speed a block, the phase summed from it
    # as bend_blocks sums it, the level at each block edge), carried key to
    # key: a press while the disc still coasts starts from the speed it has.
    # The fire siren's drive is its motor, full while held (its GS length the
    # least); the Helmholtz siren's is its AIR -- velocity, channel and poly
    # aftertouch, CC2, the most of them -- and its level the air's, against
    # the velocity's own gain. Its upper disc rides a second row, the first's
    # turned by the crank (CC1): the same ratio, its phase ahead by the
    # chest's angle, and its ratio moved while the wheel moves, as the crank
    # moved it. (ch, note, on) -> (rows, end).
    _SIREN_AT = {}
    _sir_keys = {}
    for (_c, _nt, _on, _of, _v, _cvv, _pg) in notes:
        if (_c, _nt, _on) in _mpe_member:
            continue
        if is_drum(_pg):
            _dd = percussion_for_note(_nt, kit_for_program(int(_pg)))
            _spc = _dd[1] if _dd else None
        else:
            _spc = property_class_for_note(_pg, _nt)
        _kind = getattr(_spc, 'siren_rotor', None)
        if _kind:
            _sir_keys.setdefault((_c, _nt, _kind), []).append((_on, _of, _v, _spc))
    if _sir_keys:
        import siren as _SIR
        _bdt = BLK / float(SR)

        def _stepv(_ev, _tt, _d=0):
            _x = _d
            for _t0, _val in _ev:
                if _t0 <= _tt + 1e-9:
                    _x = _val
                else:
                    break
            return _x
        for (_c, _nt, _kind), _ns in _sir_keys.items():
            _ns.sort()
            _rot = _SIR.Rotor(_kind)
            _tprev = None
            _at = sorted(ats.get(_c, []))
            _pt = sorted(pts.get((_c, _nt), []))
            _c2 = sorted((_t, _val) for _t, _cc, _val in ccs.get(_c, []) if _cc == 2)
            _c1 = sorted((_t, _val) for _t, _cc, _val in ccs.get(_c, []) if _cc == T.WHEEL_CC['crank'])
            for _i, (_on, _of, _v, _spc) in enumerate(_ns):
                if _tprev is not None and _on > _tprev:
                    _rot.coast(_on - _tprev)
                _drive_end = _of
                if getattr(_spc, 'held_texture', False) and getattr(_spc, 'gate_time', None):
                    _drive_end = max(_of, _on + _spc.gate_time)
                _cap = _ns[_i + 1][0] if _i + 1 < len(_ns) else float('inf')
                _pv = _v / 127.0
                _b0 = int(_on * SR // BLK)
                _r = []; _lv = []
                _k = _b0
                _end = None
                while True:
                    _tb = _k * _bdt
                    if _tb >= _cap or _k >= nblk:
                        _end = min(_cap, nblk * _bdt)
                        break
                    _tm = _tb + 0.5 * _bdt
                    if _tm < _drive_end:
                        if _kind == 'fire':
                            _p = 1.0
                        else:
                            _p = max(_pv, _stepv(_at, _tm) / 127.0, _stepv(_pt, _tm) / 127.0,
                                     _stepv(_c2, _tm) / 127.0)
                    else:
                        _p = 0.0
                    _rr, _l0, _l1 = _rot.block(_p, _bdt)
                    _r.append(_rr); _lv.append(_l0)
                    _k += 1
                    if _tb >= _drive_end:
                        if _kind == 'fire':
                            if _l1 <= 10.0 ** (-_SIR.FLOOR_DB / 20.0):
                                _end = _k * _bdt
                                break
                        elif _rot.air <= 1e-3 * max(_pv, 1e-3):
                            _end = _k * _bdt
                            break
                _lv.append(_rot.level())
                _tprev = min(_end, _cap)
                # ...AND HELD AT ITS LAST past its end, for its release: a row
                # back at 1 there sounded the tail at full level and the key's
                # nominal pitch
                _ra = np.ones(nblk, np.float32)
                _n = min(len(_r), nblk - _b0)
                _ra[_b0:_b0 + _n] = _r[:_n]
                if _n:
                    _ra[_b0 + _n:] = _r[_n - 1]
                _la = np.ones(nblk + 1, np.float32)
                _lvn = np.asarray(_lv[:_n + 1], np.float64)
                if _kind != 'fire':
                    _lvn = _lvn / math.sqrt(max(_pv, 1e-3))   # the velocity's gain is the onset's level
                _la[_b0:_b0 + len(_lvn)] = _lvn
                _la[_b0 + len(_lvn):] = _lvn[-1]
                _cc = np.concatenate(([0.0], np.cumsum((_ra.astype(np.float64) - 1.0) * BLK)))[:nblk]
                _lo = len(BRrows); BRrows.append(_ra); BCrows.append(_cc)
                _BLrows[_lo] = _la
                _rows = (_lo,)
                if getattr(_spc, 'siren_upper', None):
                    # the crank: the upper chest's angle as samples of phase at
                    # each block's start, from the wheel; 0 outside the note
                    _frev = _F(_c, _on)[_nt] / 12.0
                    _dl = np.zeros(nblk + 1, np.float64)
                    for _j in range(_b0, min(_b0 + _n + 1, nblk + 1)):
                        _dl[_j] = _SIR.crank_samples(_SIR.crank_angle(_stepv(_c1, _j * _bdt)),
                                                     _frev, SR)
                    _ru = (_ra.astype(np.float64) + np.diff(_dl) / BLK).astype(np.float32)
                    # the lower disc's phase plus the chest's angle, exactly --
                    # summed from _ru instead, a note in the render's first
                    # block lost its starting angle (no block before it to
                    # carry the step)
                    _cu = _cc + _dl[:nblk]
                    _up = len(BRrows); BRrows.append(_ru); BCrows.append(_cu)
                    _BLrows[_up] = _la.copy()
                    _rows = (_lo, _up)
                _SIREN_AT[(_c, _nt, _on)] = (_rows, _tprev)
    return _SIREN_AT


def _prep_scanner_channels(BCrows, BRrows, ccs, nblk, notes):
    """THE HAMMOND SCANNER (scanner.py): one moving-delay row per channel on the
    synchronous motor's clock. Returns _SCAN_CH."""
    # THE HAMMOND SCANNER (scanner.py; tonelib `scanner`, 'V1'..'C3'): its
    # vibrato is a moving delay -- one row per channel, BC the delay as phase,
    # on the synchronous motor's clock from the render's start, so every note
    # rides the same sweep. Its partials go onto it after the notes are built
    # (scanner.expand, below: vibrato moves them, chorus adds a copy).
    _SCAN_CH = {}
    for (_c, _nt, _on, _of, _v, _cvv, _pg) in notes:
        if SCANNER_OFF or _c in _SCAN_CH or is_drum(_pg):
            continue
        _spc = property_class_for_note(_pg, _nt)
        if not (getattr(_spc, 'scanner_switch', False) or getattr(_spc, 'scanner', None)):
            continue
        import scanner as _SCN
        # the selector's position: the channel's first CC94, else the voice's own
        _c94 = [_val for _t, _cc, _val in in_order(ccs.get(_c, [])) if _cc == _SCN.SWITCH_CC]
        _sset = _SCN.setting_of(_spc, _c94[0] if _c94 else None)
        if _sset:
            _dep, _cho = _sset
            _rws = []
            for _r, _cc in _SCN.rows(nblk, BLK, SR, _dep, _cho):      # a row per band
                _rws.append(len(BRrows)); BRrows.append(_r); BCrows.append(_cc)
            _SCAN_CH[_c] = (tuple(_rws), _dep, _cho)
    return _SCAN_CH


def _prep_channel_fader(BCrows, BRrows, _BLrows, _CMXEV, _MPE_AT, _PN_AT, _SCAN_CH, _SIREN_AT, _mpe_member,
        bbrow_of, brow_of, ccs, nblk, notes):
    """THE CHANNEL FADER, MID-NOTE: a level row per channel whose CC7/CC11 moves
    under held notes (not a stamped mt32mux channel). Returns _LROW."""
    # THE CHANNEL FADER, MID-NOTE. A note took CC7 x CC11 (squared) once, at
    # its onset, so a swell or a fade written over a held note did nothing
    # here -- while live, a fader in someone's hand, moved the notes already
    # sounding (Ben, the Prophet's Song's sea: "needs to fade out"). Now a
    # channel whose CC7 or CC11 MOVES while one of its notes sounds (its
    # release with it, FADER_TAIL) carries the level as a row: its notes are
    # emitted at unity and every row they ride takes the level as BL -- the
    # channel's bend and breath rows, its notes' own MPE and per-note rows,
    # and for everything else a level-only row (emit_partial). A channel
    # that only sets its level between notes is untouched, folded in at
    # onset as it always was, so its render is the same to the bit.
    # Not an organ whose CC11 is its stop word and CC7 its swell: those
    # have their own rows (registration_blocks). Keyed as em.channel is: an MPE
    # member's note by its zone's manager.
    _LROW = {}
    _org = {}
    _wind11 = set()          # (a harmonium's channels: its CC11 is the wind, not a level -- wind.HarmoniumWind)

    def _plain(_pg, _nt):
        if isinstance(_pg, DrumProgram):
            return True
        _k = (_pg, getattr(_pg, 'variation', 0), getattr(_pg, 'layer', None), _nt)
        if _k not in _org:
            _pc = property_class_for_note(_pg, _nt)
            _org[_k] = (not T.organ_swells(_pc),
                        bool(getattr(_pc, 'harmonium_wind', False)))
        return _org[_k]
    _spans = {}
    for (_c, _nt, _on, _of, _v, _cvv, _pg) in notes:
        _pl = _plain(_pg, _nt)
        if not isinstance(_pl, bool) and _pl[1]:
            _wind11.add(_c)
        if _pl is True or _pl[0]:
            _spans.setdefault(_mpe_member.get((_c, _nt, _on), _c), []).append((_on, _of + FADER_TAIL))
    # ...BUT NOT A STAMPED CHANNEL. mt32mux carries several parts on one
    # channel by putting each part's CC7 (and CC11) a tick before EVERY note
    # it plays, for the note to snapshot at its onset -- so another part's
    # note still sounding sees the stamp as a fader move, and would be
    # rescaled by a level that is not its own. A channel where nearly every
    # note (STAMPED_SHARE) has a CC7 within STAMP_S before it is stamped,
    # and keeps the onset rule the stamps were written for. No ordinary
    # file sends a volume before every note.
    _ons = {}
    for (_c, _nt, _on, _of, _v, _cvv, _pg) in notes:
        _ons.setdefault(_mpe_member.get((_c, _nt, _on), _c), []).append(_on)
    for _c in list(_spans):
        _t7 = np.array(sorted(_t for _t, _cc, _val in ccs.get(_c, []) if _cc == 7))
        _o = np.array(sorted(_ons.get(_c, [])))
        if len(_t7) and len(_o):
            _k = np.searchsorted(_t7, _o + 1e-9, side='right') - 1
            _hit = (_k >= 0) & ((_o - _t7[np.maximum(_k, 0)]) <= STAMP_S)
            if _hit.mean() >= STAMPED_SHARE:
                del _spans[_c]
    for _c, _sp in _spans.items():
        _v7, _v11, _fev = T.GM_DEFAULT_VOLUME, T.GM_DEFAULT_EXPRESSION, []
        _lv = ((_v7 / 127.0) * (_v11 / 127.0)) ** 2
        # ...and the controller matrix's AMPLITUDE (ctrlmatrix), a gain moved
        # by the mod wheel, a CC or the pressure -- after the CC at its instant,
        # whose change it follows. A channel with none: the CCs, in their order
        _ag = 1.0
        _evs = [(_t, 0, _i, _cc, _val) for _i, (_t, _cc, _val) in enumerate(in_order(ccs.get(_c, [])))]
        _evs += [(_t, 1, _i, 'amp', _gv) for _i, (_t, _gv) in enumerate(_CMXEV['amp'].get(_c, ()))]
        for _t, _k, _i, _cc, _val in (sorted(_evs) if len(_evs) and _c in _CMXEV['amp'] else _evs):
            if _cc == 'amp':
                _ag = _val
            elif _cc == 7:
                _v7 = _val
            elif _cc == 11:
                _v11 = _val if _c not in _wind11 else 127
            elif _cc == 121:
                _v11 = 127                      # reset: expression back up, volume kept
            else:
                continue
            _g = ((_v7 / 127.0) * (_v11 / 127.0)) ** 2
            if _ag != 1.0:
                _g = _g * _ag
            if _g != _lv and any(_a < _t < _b for _a, _b in _sp):
                _LROW[_c] = None
            _fev.append((_t, _g))
            _lv = _g
        if _c not in _LROW:
            continue
        _L = onepole_edges(_fev, nblk, ((T.GM_DEFAULT_VOLUME / 127.0) * (T.GM_DEFAULT_EXPRESSION / 127.0)) ** 2)
        _own = [brow_of.get(_c)] + list(bbrow_of.get(_c, ()))
        _own += [_r for (_ch, _nt, _on), (_r0, _r) in _MPE_AT.items() if _mpe_member.get((_ch, _nt, _on)) == _c]
        _own += [_x[2] for (_ch, _nt, _on), _x in _PN_AT.items() if _mpe_member.get((_ch, _nt, _on), _ch) == _c]
        _own += [_rw for (_ch, _nt, _on), (_rws, _e) in _SIREN_AT.items() if _ch == _c for _rw in _rws]
        if _c in _SCAN_CH:
            _own.extend(_SCAN_CH[_c][0])
        for _r in set(_own):
            if _r is not None and _r >= 0:
                _BLrows[_r] = (_BLrows[_r] * _L) if _r in _BLrows else _L.copy()
        _i = len(BRrows); BRrows.append(np.ones(nblk, np.float32)); BCrows.append(np.zeros(nblk))
        _BLrows[_i] = _L
        _LROW[_c] = _i
    return _LROW


def _prep_wind_combos(BCrows, BRrows, _BLrows, _MEEND_AT, _MPE_AT, _PN_AT, bbrow_of, brow_of, nblk, wrow_of):
    """A NOTE RIDES ONE BEND ROW: a note with a row of its own on an organ
    chest rides the product of its row and the wind's. Returns wcombo."""
    # A NOTE RIDES ONE BEND ROW, so a note with a row of its own -- MIDI 2.0
    # per-note pitch, MPE, a meend, the channel's gesture or the player's
    # breath -- on an organ chest rides their PRODUCT: its own ratio and level
    # times its family's wind row's. The rank loop used to put it on the wind
    # row alone, and the note's own pitch was lost the day the shared wind
    # came on by default (live's Clip File test). (base row, wind row) -> row.
    wcombo = {}
    if wrow_of:
        # (every wind row, in order: a Swell band's product row is its family's
        # first band's plus the band, as the note's partials read it)
        _wch = {_c: list(_rs) for _c, _rs in _WIND_ROWS_CH.items()}
        _bases = {}
        for _c, _r in brow_of.items():
            _bases.setdefault(_c, set()).add(_r)
        for _c, _rs in bbrow_of.items():
            _bases.setdefault(_c, set()).add(_rs[0])
        for (_c, _nt, _on), _x in _PN_AT.items():
            _bases.setdefault(_c, set()).add(_x[2])
        for (_c, _nt, _on), _x in _MPE_AT.items():
            _bases.setdefault(_c, set()).add(_x[1])
        for (_c, _nt, _on), _x in _MEEND_AT.items():
            _bases.setdefault(_c, set()).add(_x[1])
        for _c, _ws in _wch.items():
            for _b in _bases.get(_c, ()):
                if _b is None or _b < 0:
                    continue
                for _w in _ws:
                    _r = (BRrows[_b].astype(np.float64) * BRrows[_w].astype(np.float64)).astype(np.float32)
                    _cc = np.concatenate(([0.0], np.cumsum((_r.astype(np.float64) - 1.0) * BLK)))[:nblk]
                    _i = len(BRrows); BRrows.append(_r); BCrows.append(_cc)
                    if _b in _BLrows or _w in _BLrows:
                        _one = np.ones(nblk + 1, np.float32)
                        _BLrows[_i] = _BLrows.get(_b, _one) * _BLrows.get(_w, _one)
                    wcombo[(_b, _w)] = _i
    return wcombo


def _prep_matrix_tremolo(BCrows, BRrows, _BLrows, _CMXEV, _LROW, bbrow_of, brow_of, nblk, wrow_of):
    """THE MATRIX'S TREMOLO (ctrlmatrix LFO1 amplitude depth): each channel's
    sidebands on rows of their own. Returns _CMX_TREM."""
    # THE MATRIX'S TREMOLO (ctrlmatrix: LFO1 AMPLITUDE DEPTH, moved by the mod
    # wheel, a CC or the pressure): the channel's sidebands (tremolo.expand)
    # at the peak depth, each riding a row of its own -- its parent's ratio
    # and level times depth(t) / peak, the faders' glide -- so a held note's
    # tremolo swells with the wheel. A row for each row its notes can ride:
    # the channel's bend, breath and fader rows, and none (-1).
    _CMX_TREM = {}
    for _c, _tv in _CMXEV['tva'].items():
        _pk = max(_v for _t, _v in _tv)
        if _pk <= 0.0:
            continue
        _cur = onepole_edges([(_t, _v / _pk) for _t, _v in _tv], nblk, 0.0)
        _map = {}
        _wpar = list(_WIND_ROWS_CH.get(_c, ()))      # a pipe organ's wind rows (a Swell band's too)
        for _par in set([brow_of.get(_c), _LROW.get(_c), -1] + list(bbrow_of.get(_c, ())) + _wpar):
            if _par is None:
                continue
            _r = (BRrows[_par] if _par >= 0 else np.ones(nblk, np.float32)).astype(np.float32)
            _cc = (BCrows[_par] if _par >= 0 else np.zeros(nblk))
            _i = len(BRrows); BRrows.append(_r); BCrows.append(_cc)
            _BLrows[_i] = ((_BLrows[_par] if _par in _BLrows else 1.0) * _cur).astype(np.float32)
            _map[_par] = _i
        _CMX_TREM[_c] = (_pk, _map)
    return _CMX_TREM


def _prep_alias_sweep(BCrows, BRrows, nblk, notes):
    """AN ALIASING SWEEP (tonelib alias_sweep): a sawtooth swept through a
    filterless sampler, each harmonic folded about its Nyquist. Returns _ALIAS_AT."""
    # AN ALIASING SWEEP (tonelib `alias_sweep`: (start Hz, end Hz, seconds,
    # sample rate, harmonics)): a sawtooth swept up through a sampler with no
    # filter -- each harmonic FOLDED about its Nyquist (|k f - m fs|), so each
    # moves on its own path, falling while the note rises once it is past the
    # fold. A row a harmonic, its ratio to where it sat at the onset (the
    # class's mode_ratios are those). (ch, note, on) -> its rows, by harmonic.
    _ALIAS_AT = {}
    for (_c, _nt, _on, _of, _v, _cvv, _pg) in notes:
        if is_drum(_pg):
            _dd = percussion_for_note(_nt, kit_for_program(int(_pg)))
            _apc = _dd[1] if _dd else None
        else:
            _apc = property_class_for_note(_pg, _nt)
        _asw = getattr(_apc, 'alias_sweep', None)
        if not _asw:
            continue
        _af0, _af1, _aT, _afs, _anh = _asw
        _ab0 = int(_on * SR) // BLK
        _atb = (np.arange(nblk) - _ab0 + 0.5) * BLK / float(SR)
        # (libm's pow, as the engine's: numpy's own array power is SVML's)
        import native as _NVX
        _af = _af0 * _NVX.xpow(_af1 / _af0, np.clip(_atb / _aT, 0.0, 1.0))
        _rws = []
        for _ak in range(1, int(_anh) + 1):
            _nom = T.alias_fold(_ak * _af0, _afs)
            if _nom < 20.0:
                _rws.append(-1)
                continue
            _fk = np.mod(_ak * _af, _afs)
            _fk = np.where(_fk > _afs / 2.0, _afs - _fk, _fk)
            _r = np.where(_atb > 0.0, _fk / _nom, 1.0).astype(np.float32)
            _cc = np.concatenate(([0.0], np.cumsum((_r.astype(np.float64) - 1.0) * BLK)))[:nblk]
            _rws.append(len(BRrows)); BRrows.append(_r); BCrows.append(_cc)
        _ALIAS_AT[(_c, _nt, _on)] = _rws
    return _ALIAS_AT


def _prep_bend_arrays(BCrows, BRrows, _BLrows, nblk):
    """The bend rows as the kernel's arrays: ratio (BR), phase (BC) and level
    (BL). Returns (BC, BL, BR)."""
    BR = np.ascontiguousarray(np.array(BRrows if BRrows else [[1.0]], np.float32))
    BC = np.ascontiguousarray(np.array(BCrows if BCrows else [[0.0]], np.float64))
    BL = None
    if _BLrows:
        BL = np.ones((len(BRrows), nblk + 1), np.float32)
        for _i, _lv in _BLrows.items():
            BL[_i] = _lv
    return (BC, BL, BR)


def _prep_strokes(notes, roll_first=False):
    """SCRAPED instruments expanded into their ridge impacts (and the SFX
    strokes) before anything else reads the note list. Returns (_stroked,
    inner_ridge, notes, stroke_morph, stroke_mouth, stroke_pitch, stroke_tilt)."""
    # SCRAPED instruments expand into their individual ridge impacts before
    # anything else looks at the note list, so the choke and the envelopes all
    # see the real strokes.
    expanded = []
    inner_ridge = set()          # ridges after the first, which must not choke each other
    stroke_pitch = {}            # (note, t) -> frequency scale, for swept instruments
    stroke_tilt = {}             # (note, t) -> a throat's tilt dB, for a voice's pulses
    stroke_mouth = {}            # (note, t) -> a throat's formant scale: the mouth's opening
    stroke_morph = {}            # (note, t) -> a throat's vowel moving: toward its DRUM_MODES_B
    _sfx_strokes_of = {}         # (program, note) -> (kit, key) whose strokes a melodic SFX plays
    _stroked = set()             # (ch, note, t) of every stroke: live keeps their own onsets
    _todo = list(reversed(notes))   # (a layer's events go back through: its strokes)
    while _todo:
        ev = _todo.pop()
        ch, note, on, off, vel, rest, pg = ev
        # A KEY THAT ALSO STRIKES ANOTHER'S SOUND (percussion_map.KIT_LAYER):
        # the metronome bell's tick is the click key's, at the bell's velocity
        if is_drum(pg):
            for _ln in key_layers(note, kit_for_program(int(pg))):
                expanded.append((ch, _ln, on, off, vel, rest, pg))
        # A LAYERED VARIATION (patch_map.LAYERED: GS's Orchestra): one event a
        # layer, each its own program and transposition, before anything else
        # sees the note -- each layer's then on through the rest, so a layer
        # that is a kit key keeps its strokes (Pour Magic's bubbles' run)
        _lys = None if is_drum(pg) else layers_of(pg)
        if _lys:
            # ...each within its velocity range (a "Velo" variation switches
            # voice with how hard the key is struck)
            _todo.extend(reversed([(ch, note + _st, on, off, vel, rest, _lp) for _lp, _st, _vlo, _vhi in _lys
                                   if 0 <= note + _st <= 127 and _vlo <= vel <= _vhi]))
            continue
        strokes = rasp_strokes(note, on, off, kit=kit_for_program(int(pg))) if is_drum(pg) else None
        # ...AND A KIT KEY PLAYED FROM THE KEYBOARD (patch_map.melodic_sfx: a GS
        # SFX variation) keeps its strokes: the dog's bark, the gallop's hooves,
        # the machine gun's train, the laugh's syllables, the bubbles' run --
        # its class names the key whose table they are
        if strokes is None and not is_drum(pg):
            # keyed by the variation and layer as well: a VariationProgram is
            # equal to its plain program, so 126.1's laugh and 126.0's applause
            # shared one entry, whichever came first
            _skk = (pg, getattr(pg, 'variation', 0), getattr(pg, 'layer', None), note)
            _sk = _sfx_strokes_of.get(_skk, 0)
            if _sk == 0:
                _sk = _sfx_strokes_of[_skk] = getattr(
                    property_class_for_note(pg, note), 'sfx_strokes_of', None)
            if _sk:
                # ...the note's own key in that kit where it names none (the
                # Morse keyboard: every key its character)
                strokes = rasp_strokes(note if _sk[1] is None else _sk[1], on, off, kit=_sk[0])
        if strokes is None:
            expanded.append(ev); continue
        if roll_first:
            strokes = strokes[:1]       # (a held roll's live template: its first hit, ROLL_FIRST)
        for k, st in enumerate(strokes):
            t0, t1, lvl = st[0], st[1], st[2]
            # A swept instrument gives each stroke its own PITCH -- a bell tree's
            # rod crosses graduated bars. Carried alongside the note list the way
            # inner_ridge is, so the event tuple keeps its shape.
            if len(st) > 3 and st[3] != 1.0:
                stroke_pitch[(note, t0)] = st[3]
            if len(st) > 4:
                stroke_tilt[(note, t0)] = st[4]
            if len(st) > 5:
                stroke_mouth[(note, t0)] = st[5]
            if len(st) > 6:
                stroke_morph[(note, t0)] = st[6]
            expanded.append((ch, note, t0, t1, max(1, int(vel * lvl)), rest, pg))
            _stroked.add((ch, note, t0))
            if k: inner_ridge.add((note, t0))
    notes = expanded
    return (_stroked, inner_ridge, notes, stroke_morph, stroke_mouth, stroke_pitch, stroke_tilt)


def _prep_exclusive_classes(inner_ridge, notes):
    """EXCLUSIVE CLASSES: when a closed hi-hat (or any choke group's stroke)
    damps a ringing one, per drum channel. Returns choke_at."""
    # EXCLUSIVE CLASSES: a closed hi-hat stroke damps a ringing open one. Applied
    # here, on the note list, because it is a fact about the instrument rather
    # than about the envelope -- the open hat simply stops.
    #
    # PER CHANNEL: a hi-hat is one object in ONE kit. Keyed on the note alone,
    # a second drum channel (GM 2's CC0 = 120) would close the first one's hat.
    drum_ons = {}
    kit_on = {}                 # each drum note's set: its exclusive classes are the set's
    for ch, note, on, off, vel, _, _pg in notes:
        if is_drum(_pg) and choke_group(note, kit_for_program(int(_pg))) is not None:
            kit_on[(ch, note)] = kit_for_program(int(_pg))
            # A ridge WITHIN a scrape is not a new stroke: the gourd goes on
            # ringing as the stick moves to the next ridge, so only the start of
            # a scrape damps what came before it.
            if (note, on) in inner_ridge: continue
            drum_ons.setdefault((ch, note), []).append(on)
    choke_at = {}
    for (ch, note), ons in drum_ons.items():
        grp = choke_group(note, kit_on.get((ch, note), 0))
        later = sorted(t for (c2, n2), ts in drum_ons.items()
                       if c2 == ch and n2 in grp for t in ts)
        choke_at[(ch, note)] = later
    return choke_at


def _prep_effort_baseline(notes):
    """EFFORT BASELINE: each channel's median velocity, the reference effort
    is measured from. Returns _vbase."""
    # EFFORT BASELINE, PER CHANNEL. Velocity in a real file is largely used to
    # BALANCE one instrument against the others, not to say how hard the player
    # is blowing -- so absolute velocity is the wrong signal. What carries effort
    # is the DEVIATION: this note against how this part is normally played. The
    # median is used rather than the mean so a few accents do not move the
    # reference they are supposed to be measured against.
    _vbase = {}
    for _ch in {n[0] for n in notes}:
        _vs = sorted(n[4] for n in notes if n[0] == _ch)
        if _vs: _vbase[_ch] = _vs[len(_vs)//2]
    return _vbase


def _prep_damper_pedal(ccs, total):
    """THE DAMPER PEDAL (CC64): each channel's down/up spans, and its values
    for half-pedalling. Returns (_PEDV_CH, _PED_CH)."""
    # THE DAMPER PEDAL. CC64 >= 64 lifts the dampers off every string, so a key
    # released while it is down goes on ringing until the pedal comes up. That
    # is a note-LENGTH fact, which is why it is resolved here rather than in
    # parse(): _next_same below and _PHRASE_CH further down are both computed
    # from the file's own note-offs, and they mean different things -- a phrase
    # is when a piper lets the bag down, not when a pianist lifts a foot.
    #
    # ccs already carries every (t, control, value), so this costs no parsing.
    _PED_CH = {}          # channel -> [(down_sec, up_sec)], sorted and disjoint
    for _c, _evs in ccs.items():
        _segs = []; _dn = None
        for _t, _cc, _v in in_order(_evs):
            if _cc != 64:
                continue
            # 64 is the switch point GM specifies, and half-pedalling is real:
            # ondine.mid writes 0/24/40/56/72/88/104/127. Anything under 64 is
            # the damper on the string.
            if _v >= 64 and _dn is None:
                _dn = _t
            elif _v < 64 and _dn is not None:
                _segs.append((_dn, _t)); _dn = None
        if _dn is not None:
            _segs.append((_dn, total))      # held down to the end of the file
        if _segs:
            _PED_CH[_c] = _segs
    # HALF-PEDALLING (damper.py): a channel whose CC64 ever stands between 0
    # and 127 keeps its VALUES, and its notes' dampers land where the key's
    # contact is full -- passing on the way through the band, where a released
    # note is damped by its level (damper.track). A file of 0 and 127 never
    # comes here and renders as it did.
    _PEDV_CH = {}
    for _c, _evs in ccs.items():
        _pv = [(_t, _v) for _t, _cc, _v in in_order(_evs) if _cc == 64]
        if any(0 < _v < 127 for _t, _v in _pv):
            _PEDV_CH[_c] = ([_t for _t, _v in _pv], [_v for _t, _v in _pv])
    return (_PEDV_CH, _PED_CH)


def _prep_sound_off(ccs):
    """ALL SOUND OFF (CC120, and 126/127): when each channel stops dead.
    Returns _SOFF_CH."""
    # ALL SOUND OFF stops a channel dead, pedal or no pedal -- what a panic
    # button sends. Collected the same way as the damper, and applied after it
    # in the note loop so it overrides a held pedal.
    _SOFF_CH = {}
    for _c, _evs in ccs.items():
        # 126 and 127 too: Roland's MONO and POLY are "the same processing ...
        # as when All Sounds Off and All Notes Off is received".
        _ts = sorted(_t for _t, _cc, _v in _evs if _cc in (120, 126, 127))
        if _ts:
            _SOFF_CH[_c] = _ts
    return _SOFF_CH


def _prep_sostenuto_soft(ccs, notes, total):
    """SOSTENUTO (CC66) catches the keys down when it went down; and the SOFT
    pedal (CC67) in force at a time. Returns (_SOST_HELD, _soft_at)."""
    # SOSTENUTO holds only the keys already down when the pedal went down, and
    # lets everything played after it damp normally. That asymmetry is the
    # whole instrument and nothing else here expresses it: _next_same answers
    # "when is this key struck again", _PHRASE_CH answers "is the channel
    # active", and neither answers "what was sounding at this instant".
    #
    # Keyed on the note INSTANCE, (channel, note, onset), because being caught
    # by the pedal is a fact about one press of one key -- and read from the
    # RAW note-off, before the damper below can extend it.
    _SOST_HELD = {}
    for _c, _evs in ccs.items():
        _segs = []; _dn = None
        for _t, _cc, _v in in_order(_evs):
            if _cc != 66:
                continue
            if _v >= 64 and _dn is None:
                _dn = _t
            elif _v < 64 and _dn is not None:
                _segs.append((_dn, _t)); _dn = None
        if _dn is not None:
            _segs.append((_dn, total))
        for _d0, _u0 in _segs:
            for _e in notes:
                if _e[0] == _c and _e[2] <= _d0 < _e[3]:
                    _SOST_HELD[(_e[0], _e[1], _e[2])] = max(
                        _u0, _SOST_HELD.get((_e[0], _e[1], _e[2]), 0.0))

    # CC67, the soft pedal: same switch, same half-pedal collapse.
    _SOFT_CH = {}
    for _c, _evs in ccs.items():
        _segs = []; _dn = None
        for _t, _cc, _v in in_order(_evs):
            if _cc != 67:
                continue
            if _v >= 64 and _dn is None:
                _dn = _t
            elif _v < 64 and _dn is not None:
                _segs.append((_dn, _t)); _dn = None
        if _dn is not None:
            _segs.append((_dn, total))
        if _segs:
            _SOFT_CH[_c] = _segs

    def _soft_at(_c, _t):
        """Was the una corda shift in at this note's ONSET?

        At the onset and not across the note, because the shift decides which
        strings the HAMMER reaches. Once a note is struck, moving the pedal
        cannot un-strike a string -- which is why this is a build-time fact
        and not a gain.
        """
        for _d0, _u0 in _SOFT_CH.get(_c, ()):
            if _d0 <= _t < _u0:
                return True
        return False
    return (_SOST_HELD, _soft_at)


def _prep_portamento(ccs, total):
    """PORTAMENTO (CC5/65/84): each channel's switch, time and source-note
    timelines. Returns (_PORTA_CTL, _porta_cc5_at, _porta_on_at)."""
    # ------------------------------------------------- PORTAMENTO (CC5/65/84)
    #
    # THREE CONTROLLERS THAT ARE NOT THREE SETTINGS OF ONE THING. CC65 is a
    # switch, CC5 is a speed, and CC84 is neither: its data byte is a source
    # NOTE NUMBER, it fires once, and it works with the switch off. Roland's
    # VE-GS Pro MIDI Implementation is the primary source for all three -- the
    # SC-55 manual is a scan with no text layer (see sources.md) and this one
    # is the same GS control set with the text intact.
    #
    # CC5 IS A RATE, NOT A TIME, and that is Roland's own word: "This adjusts
    # the rate of pitch change when Portamento is ON or when using the
    # Portamento Control. A value of 0 results in the fastest change." So a
    # wide interval takes proportionally longer than a narrow one, which is
    # also what a hand does. What Roland does NOT publish is the curve from
    # the 0-127 value to an actual speed; that is chosen here and written down
    # in midi.md, the same position tension_settle_time is in.
    _PORTA_ON = {}      # channel -> [(down_sec, up_sec)], the CC65 segments
    for _c, _evs in ccs.items():
        _segs = []; _dn = None
        for _t, _cc, _v in in_order(_evs):
            if _cc != 65:
                continue
            # 64 again, the same switch point the three pedals collapse at.
            if _v >= 64 and _dn is None:
                _dn = _t
            elif _v < 64 and _dn is not None:
                _segs.append((_dn, _t)); _dn = None
        if _dn is not None:
            _segs.append((_dn, total))
        if _segs:
            _PORTA_ON[_c] = _segs

    _PORTA_T = {}       # channel -> sorted [(t, CC5 value)]
    _PORTA_CTL = {}     # channel -> sorted [(t, source note number)]
    for _c, _evs in ccs.items():
        _t5 = [(_t, _v) for _t, _cc, _v in in_order(_evs) if _cc == 5]
        if _t5:
            _PORTA_T[_c] = _t5
        _t84 = [(_t, _v) for _t, _cc, _v in in_order(_evs) if _cc == 84]
        if _t84:
            _PORTA_CTL[_c] = _t84

    def _porta_on_at(_c, _t):
        """Was CC65 up at this instant? Roland: 0-63 OFF, 64-127 ON."""
        for _d0, _u0 in _PORTA_ON.get(_c, ()):
            if _d0 <= _t < _u0:
                return True
        return False

    def _porta_cc5_at(_c, _t):
        """The CC5 in force at _t. Roland's initial value is 0 -- fastest."""
        _ev = _PORTA_T.get(_c)
        if not _ev:
            return 0
        _i = _bisect.bisect_right(_ev, (_t, 128)) - 1
        return _ev[_i][1] if _i >= 0 else 0
    return (_PORTA_CTL, _porta_cc5_at, _porta_on_at)


def _prep_glide_sources(_PORTA_CTL, _porta_on_at, notes):
    """WHERE EACH NOTE GLIDES FROM, per note instance, decided once for the
    file (CC84 wins over CC65 and is consumed). Returns _GLIDE_SRC."""
    # WHERE EACH NOTE GLIDES FROM, decided once for the whole file because
    # offline it can be. Keyed on the note INSTANCE, (channel, note, onset),
    # for the same reason sostenuto is: being glided into is a fact about one
    # press of one key.
    #
    # CC84 WINS OVER CC65 AND IS CONSUMED. Roland's Example 2 sends it with
    # nothing sounding at all and still glides, so it is not "reuse the voice
    # that is playing" -- it is "the next note starts from here", and it fires
    # once. The most recent CC84 before a note-on applies to that note-on and
    # to no other.
    _GLIDE_SRC = {}
    _prev_on = {}       # channel -> (onset, pitch) of the last note started
    _ctl_used = {}      # channel -> index of the last CC84 already spent
    for _e in sorted(notes, key=lambda e: (e[2], e[0], e[1])):
        _c, _n, _on = _e[0], _e[1], _e[2]
        _src = None
        _ctl = _PORTA_CTL.get(_c)
        if _ctl:
            _i = _bisect.bisect_right(_ctl, (_on, 128)) - 1
            if _i >= 0 and _i != _ctl_used.get(_c, -1):
                _pv = _prev_on.get(_c)
                # ...only if it arrived AFTER the previous note-on, or it is a
                # message about a note that has already been and gone.
                if _pv is None or _ctl[_i][0] >= _pv[0]:
                    _ctl_used[_c] = _i
                    if _ctl[_i][1] != CC84_CANCEL:
                        _src = _ctl[_i][1]
        if _src is None and _porta_on_at(_c, _on):
            _pv = _prev_on.get(_c)
            # A STRICTLY EARLIER ONSET, so a chord does not glide from itself.
            # Which note of a chord a glide starts from is undefined in poly
            # mode -- Roland does not say, and CC84 exists because it does not.
            # The last one to start is the convention, and it is a convention.
            if _pv is not None and _pv[0] < _on:
                _src = _pv[1]
        if _src is not None and _src != _n:
            _GLIDE_SRC[(_c, _n, _on)] = _src
        _pv = _prev_on.get(_c)
        if _pv is None or _on >= _pv[0]:
            _prev_on[_c] = (_on, _n)
    return _GLIDE_SRC


def _prep_gliss(_F, _GLIDE_SRC, _MONO_SLUR, _porta_cc5_at, notes, no_cut=False):
    """A VALVED GLISS WALKS THE HARMONICS: glisses, rips, falls and cuts
    rewritten as the real notes they run through. Returns (_CUT_OF, _GLISS, notes)."""
    # ---------------------------------- A VALVED GLISS WALKS THE HARMONICS
    #
    # A trumpet does not slide. Ben, who plays these: brass players gliss by
    # moving "cleanly from one fingering to another, and blow through the
    # harmonics", or by half-valving to break the alignment and smear between
    # them. So the reachable pitches are a LATTICE -- a partial over whatever
    # length the valves have added -- and a gliss is a RUN through it, not a
    # sweep across it. sources.md carries the physical account.
    #
    # THE RENDERER THEREFORE EMITS REAL NOTES, which is not a workaround: the
    # model says a run of pitches is what is happening, so a run of pitches is
    # what gets built. Each step goes through the same note loop as everything
    # else, which means each one picks up the FINGERED pitch for free --
    # brass_fingering puts every semitone a few cents off equal temperament,
    # differently, and that wobble is a good part of what makes the gesture
    # recognisable rather than merely continuous.
    #
    # AND THE RUN IS EVEN, not exponential. The reciprocal settle the other
    # mechanisms use is a hand DECELERATING into a target, which is what a
    # slide or a finger does; ripping through seven fingerings is a sequence of
    # discrete actions at a steady rate, and an exponential would also never
    # reach the last step.
    _gliss_clean = 0    # glisses too short to play, reported below
    _GLISS = {}         # (ch, note, on) -> (level scale, smear 0..1)
    _GLISS_DROP = set() # the notes the run replaces
    _GLISS_STEPS = []
    for _e in notes:
        _k3 = (_e[0], _e[1], _e[2])
        _gs = _GLIDE_SRC.get(_k3)
        if _gs is None:
            continue
        _pcv = property_class_for_note(_e[6], _e[1])
        if getattr(_pcv, 'glide_mechanism', None) != 'valve':
            continue
        _step = 1 if _e[1] > _gs else -1
        _path = list(range(_gs, _e[1], _step))       # src .. one short of target
        if len(_path) < 2 or _e[3] - _e[2] <= 0.0:
            continue                                 # a tone or less: the lip has it
        # One journey time, from the same speed law every other mechanism uses,
        # so CC5 means one thing across the bank -- and it KEEPS meaning it
        # unless the note physically cannot hold the run. The cap used to be
        # half the note, which squeezed a slow gliss on any note shorter than
        # twice its run, so CC5 meant different speeds at different note
        # lengths. Now the run keeps CC5's time and gives way only to leave the
        # arrival a real hold: max(60 ms, 20%) of the note, the least that
        # still sounds like landing somewhere.
        _cc5 = _porta_cc5_at(_e[0], _e[2])
        _Fe = _F(_e[0], _e[2])
        _T = T.glide_tau(_cc5, _Fe[_e[1]], _Fe[_gs], 'slide') * T.PORTA_SETTLE_TAUS
        _dur = _e[3] - _e[2]
        _T = min(_T, _dur - max(GLISS_ARRIVAL_S, GLISS_ARRIVAL_FRAC * _dur))
        _dt = _T / float(len(_path)) if _T > 0.0 else 0.0
        if _dt < 0.012:
            # Faster than a valve moves: played clean. COUNTED, which it was
            # not -- a gliss that disappeared left nothing to say it had.
            _gliss_clean += 1
            continue
        # SMEAR RIDES ON THE SAME KNOB, which is Ben's suggestion: "maybe the
        # speed controller can control how straight or slurred the glissando is
        # across the harmonics". A quick gliss is a RIP and the steps are the
        # sound of it; a slow one is held, and a player holding a staircase
        # half-valves instead. So the smear opens with CC5, and with it the
        # level comes DOWN -- half-valving breaks the harmonic alignment and
        # loses support, and that dip is the audible tell. Without it a smear
        # is just a portamento with extra steps.
        _sm = min(1.0, max(0.0, _cc5 / 127.0))
        for _i, _p in enumerate(_path):
            _t0 = _e[2] + _i * _dt
            # Quietest in the middle, where the alignment is worst, and back up
            # at both ends where a real fingering is being held.
            _mid = 1.0 - abs((_i + 0.5) / len(_path) * 2.0 - 1.0)
            _lv = 1.0 - 0.45 * _sm * _mid
            _GLISS[(_e[0], _p, _t0)] = (_lv, _sm,
                                        _path[_i - 1] if _i else None, _dt)
            _GLISS_STEPS.append(
                (_e[0], _p, _t0, _t0 + _dt * 1.35, _e[4], _e[5], _e[6]))
        # The note proper begins where the run arrives. Its own onset is where
        # the gliss STARTED, which is what the file asked for: a rip into a
        # note is part of the note, not something played before it.
        _GLISS[(_e[0], _e[1], _e[2] + _T)] = (1.0, _sm, _path[-1], _dt)
        _GLISS_STEPS.append(
            (_e[0], _e[1], _e[2] + _T, _e[3], _e[4], _e[5], _e[6]))
        _GLIDE_SRC.pop(_k3, None)       # the lattice replaces the smooth glide
        _GLISS_DROP.add(_k3)
    # A FALL IS A GLISS DOWN (tonelib fall_cents: GS 61.16 "Brass Fall"), so it
    # walks the lattice as one does -- not a smooth sweep, which a valved
    # instrument cannot make past the lip's tone (Ben). The note holds
    # fall_at_s, then runs down a semitone a step over fall_s, each step a real
    # note on its fingered pitch, the level fading fall_fade_db across the run,
    # half-valved (smear fall_smear) as a fall usually is; the run ends it. A
    # key let go before the fall begins releases as any note does.
    for _e in list(notes):
        _k3 = (_e[0], _e[1], _e[2])
        if _k3 in _GLISS_DROP or is_drum(_e[6]):
            continue
        _pcf = property_class_for_note(_e[6], _e[1])
        _fc = getattr(_pcf, 'fall_cents', 0.0) or 0.0
        if not _fc:
            continue
        _tf = _e[2] + float(_pcf.fall_at_s)
        if _e[3] <= _tf:
            continue
        _ns = max(2, int(round(_fc / 100.0)))
        _dt = float(_pcf.fall_s) / _ns
        _sm = float(getattr(_pcf, 'fall_smear', 0.6))
        _GLISS_DROP.add(_k3)
        _GLISS_STEPS.append((_e[0], _e[1], _e[2], _tf, _e[4], _e[5], _e[6]))
        for _i in range(_ns):
            _p = _e[1] - 1 - _i
            if _p < 0:
                break
            _t0 = _tf + _i * _dt
            _GLISS[(_e[0], _p, _t0)] = (10.0 ** (-float(_pcf.fall_fade_db) * (_i + 1) / _ns / 20.0), _sm,
                                        _e[1] - _i, _dt)
            _GLISS_STEPS.append((_e[0], _p, _t0, _t0 + _dt * 1.35, _e[4], _e[5], _e[6]))
    # ...AND A RIP, the fall's mirror (tonelib rip_cents: GS 60.24 "F.Horn
    # Rip"): from the onset a run UP the lattice from rip_cents below, a
    # semitone a step over rip_s, crescendoing from rip_start_db under, each
    # step a real note on its fingered pitch; the note proper sounds from where
    # the run arrives, and its onset is still where the file put it
    for _e in list(notes):
        _k3 = (_e[0], _e[1], _e[2])
        if _k3 in _GLISS_DROP or is_drum(_e[6]):
            continue
        _pcr = property_class_for_note(_e[6], _e[1])
        _rc = getattr(_pcr, 'rip_cents', 0.0) or 0.0
        if not _rc:
            continue
        _ns = max(2, int(round(_rc / 100.0)))
        _T = float(_pcr.rip_s)
        if _e[3] <= _e[2] + _T:
            continue                    # a note shorter than its rip: played plain
        _dt = _T / _ns
        _sm = float(getattr(_pcr, 'rip_smear', 0.8))
        _GLISS_DROP.add(_k3)
        for _i in range(_ns):
            _p = _e[1] - _ns + _i
            if _p < 0:
                continue
            _t0 = _e[2] + _i * _dt
            _GLISS[(_e[0], _p, _t0)] = (10.0 ** (-float(_pcr.rip_start_db) * (_ns - _i) / _ns / 20.0), _sm,
                                        (_p - 1) if _i else None, _dt)
            _GLISS_STEPS.append((_e[0], _p, _t0, _t0 + _dt * 1.35, _e[4], _e[5], _e[6]))
        _GLISS[(_e[0], _e[1], _e[2] + _T)] = (1.0, _sm, _e[1] - 1, _dt)
        _GLISS_STEPS.append((_e[0], _e[1], _e[2] + _T, _e[3], _e[4], _e[5], _e[6]))
    # ...AND TREMOLO PICKING (tonelib tremolo_pick_hz: GS 25.18 MandolinTrem):
    # a held note re-struck at the picking rate, each stroke a note of its own,
    # down and up alternating (the up softer), its time scattered -- seeded by
    # the note, so a render repeats
    for _e in list(notes):
        _k3 = (_e[0], _e[1], _e[2])
        if _k3 in _GLISS_DROP or is_drum(_e[6]):
            continue
        _pct = property_class_for_note(_e[6], _e[1])
        _hz = getattr(_pct, 'tremolo_pick_hz', 0.0) or 0.0
        if not _hz or _e[3] - _e[2] < 1.5 / _hz:
            continue
        _rng = __import__("random").Random(0x7E3D + _e[1] * 977 + int(_e[2] * 1000))
        _per = 1.0 / _hz
        _jit = float(_pct.tremolo_pick_jitter)
        _up = 10.0 ** (float(_pct.tremolo_pick_up_db) / 20.0)
        _ts = [_e[2]]
        while _ts[-1] + _per < _e[3] - 0.25 * _per:
            _ts.append(_e[2] + len(_ts) * _per + _rng.uniform(-_jit, _jit) * _per)
        _GLISS_DROP.add(_k3)
        for _i, _t0 in enumerate(_ts):
            _v = _e[4] if _i % 2 == 0 else (max(1, int(round(_e[4] * _up))) if isinstance(_e[4], int) else _e[4] * _up)
            _t1 = _e[3] if _i == len(_ts) - 1 else min(_e[3], _ts[_i + 1] + 0.02)
            _GLISS_STEPS.append((_e[0], _e[1], _t0, _t1, _v, _e[5], _e[6]))
    _CUT_OF = {}            # (ch, the cut's note, on) -> the written note it opens
    # ...AND A CUT (tonelib cut_semitones: the uilleann pipes' ornament, GS
    # 109.11 "UillnPipe Or"): a flicked upper finger -- the note cut_semitones
    # above for cut_s at the onset, slurred into the note (a chanter never
    # stops), which then sounds from there to its end
    for _e in list(notes):
        _k3 = (_e[0], _e[1], _e[2])
        if _k3 in _GLISS_DROP or is_drum(_e[6]):
            continue
        _pcc = property_class_for_note(_e[6], _e[1])
        _cs = int(getattr(_pcc, 'cut_semitones', 0) or 0)
        _cT = float(getattr(_pcc, 'cut_s', 0.03))
        if no_cut or not _cs or _e[3] - _e[2] < 3.0 * _cT or not 0 <= _e[1] + _cs <= 127:
            continue
        _GLISS_DROP.add(_k3)
        _GLISS_STEPS.append((_e[0], _e[1] + _cs, _e[2], _e[2] + _cT, _e[4], _e[5], _e[6]))
        _GLISS_STEPS.append((_e[0], _e[1], _e[2] + _cT, _e[3], _e[4], _e[5], _e[6]))
        # the flick is the written note's onset: its legato is the note's
        # (and it is no occurrence of its own pitch, so a later real note of
        # that pitch keeps its own legato); the note then arrives by slur
        _CUT_OF[(_e[0], _e[1] + _cs, _e[2])] = _e[1]
        _MONO_SLUR.add((_e[0], _e[1], _e[2] + _cT))
    if _gliss_clean:
        print("  %d valved glissandi were too short to run and played clean "
              "(a step would have been under 12 ms)" % _gliss_clean)
    if _GLISS_STEPS:
        notes = [_n for _n in notes
                 if (_n[0], _n[1], _n[2]) not in _GLISS_DROP] + _GLISS_STEPS
    return (_CUT_OF, _GLISS, notes)


def _prep_damper_helpers(A, _DAMP_OPEN, _DAMP_TRACKS, _PEDV_CH, _PED_CH, _SOFF_CH, nblk, total):
    """The note loop's damper questions: the next All Sound Off, where the
    dampers fall and land, a channel's pedal spans and half-pedal damping, and
    closing a half-pedalled note's track. Returns (_damp_close, _damper_falls,
    _damper_lands, _pedal_damping_of, _pedal_spans_of, _sound_off)."""
    def _sound_off(_c, _t):
        """The first All Sound Off on this channel strictly AFTER _t.

        Strictly, not "at or after". A sound-off on the same tick as a note-on
        is in the file's header nearly every time it happens -- CC126 and
        CC127 carry one, and they are set before the first note -- and "at or
        after" let it kill the note it preceded, four milliseconds in. It was
        the same for a bare CC120; nobody sends one of those in a header, so it
        never showed until mono mode did.
        """
        _ts = _SOFF_CH.get(_c)
        if not _ts:
            return None
        _i = _bisect.bisect_right(_ts, _t)
        return _ts[_i] if _i < len(_ts) else None

    def _damper_falls(_c, _t):
        """When the damper actually lands for a key released at _t."""
        _segs = _PED_CH.get(_c)
        if not _segs:
            return _t
        _i = _bisect.bisect_right(_segs, (_t, 1e18)) - 1
        if _i >= 0 and _segs[_i][0] <= _t < _segs[_i][1]:
            return _segs[_i][1]
        return _t

    def _pedal_at(_c, _t):
        """The half-pedalled channel's CC64 in force at _t (0 before any)."""
        _ts, _vs = _PEDV_CH[_c]
        _i = _bisect.bisect_right(_ts, _t) - 1
        return _vs[_i] if _i >= 0 else 0

    def _damper_lands(_c, _t, _key, _top):
        """(when this key's damper lands, released at _t: its contact full;
        whether the pedal stands in its band on the way)."""
        _ts, _vs = _PEDV_CH[_c]
        _band = False
        _i = _bisect.bisect_right(_ts, _t) - 1
        _times = [_t] + _ts[_i + 1:]
        _vals = [_vs[_i] if _i >= 0 else 0] + _vs[_i + 1:]
        for _tt, _v in zip(_times, _vals):
            _k = _DMP.contact(_v, _key, _top)
            if _k >= 1.0:
                return _tt, _band
            if _k > 0.0:
                _band = True
        return max(float(total), _t), _band

    def _pedal_spans_of(_c, _top):
        """A half-pedalled channel's free spans for the register, per key: free
        while the key's damper is off its strings (contact under 1)."""
        _ts, _vs = _PEDV_CH[_c]
        _memo = {}

        def _of(_key):
            if _key not in _memo:
                _segs, _a = [], None
                for _tt, _v in zip(_ts, _vs):
                    _free = _DMP.contact(_v, _key, _top) < 1.0
                    if _free and _a is None:
                        _a = _tt
                    elif not _free and _a is not None:
                        _segs.append((_a, _tt)); _a = None
                if _a is not None:
                    _segs.append((_a, max(float(total), _a)))
                _memo[_key] = _segs
            return _memo[_key]
        return _of

    def _pedal_damping_of(_c, _top):
        """A half-pedalled channel's felt on the register's free strings, per
        key: (each pedal move, in samples; the residual rate from it, nepers
        a second at the key's fundamental) -- a sympathetic string rings
        under the felt's gap, so only the residual takes it (damper.py)."""
        _ts, _vs = _PEDV_CH[_c]

        def _of(_key):
            _r = [_DMP.rate_db_s(_DMP.contact(_v, _key, _top), False) * _DMP.LN10_20
                  if _DMP.contact(_v, _key, _top) < 1.0 else 0.0 for _v in _vs]
            if not any(_r):
                return None
            return np.asarray(_ts, float) * SR, np.asarray(_r, float)
        return _of

    def _damp_close(_r1):
        """The open half-pedalled note's rows end at _r1: its track, from its
        fundamental's decay (damper.track), over its blocks from key-up to
        landing."""
        _d = _DAMP_OPEN[0]
        _DAMP_OPEN[0] = None
        if _d is None or _r1 <= _d['row0']:
            return
        _r0 = _d['row0']
        _nfs = np.asarray(A['nf'][_r0:_r1], float)
        _f0 = 440.0 * 2.0 ** ((_d['key'] - 69) / 12.0)
        _j = _r0 + int(np.argmin(np.abs(_xlog(np.maximum(_nfs, 1e-3) / _f0))))
        _lr, _lra, _af, _su = (float(A[_k][_j]) for _k in ('logr', 'logrA', 'aft', 'sus'))
        _vdb = 40.0 * math.log10(max(_d['vel'], 1) / 127.0)

        def _lvl(_tt, _on=_d['on']):
            _x = max(_tt - _on, 0.0)
            _dc = _su + (1.0 - _su) * ((1.0 - _af) * math.exp(-_lr * _x) + _af * math.exp(-_lra * _x))
            return _vdb + 20.0 * math.log10(max(_dc, 1e-12))
        _b0 = int(_d['off'] * SR) // BLK
        _b1 = min(nblk, int(math.ceil(_d['land'] * SR / BLK)))
        _edges = (np.arange(_b0, _b1 + 1) * BLK) / float(SR)
        if 'organ_t60' in _d:
            # AN ORGAN'S SUSTAIN: 60 dB in its T60 from the key-up, every partial alike
            _dc = (60.0 / _d['organ_t60']) * np.maximum(_edges - _d['off'], 0.0)
            _DAMP_TRACKS.append((_r0, _r1, _f0, _b0, _dc.astype(np.float32),
                                 np.asarray(A['non'][_r0:_r1], np.int64), 0.0))
            return
        _dc, _full = _DMP.track(_edges, lambda _tt: _pedal_at(_d['ch'], _tt), _d['key'], _lvl, _d['top'])
        _DAMP_TRACKS.append((_r0, _r1, _f0, _b0, _dc.astype(np.float32),
                             np.asarray(A['non'][_r0:_r1], np.int64)))
    return (_damp_close, _damper_falls, _damper_lands, _pedal_damping_of, _pedal_spans_of, _sound_off)


def _prep_tremolo_channels(_CMXEV, _CMX_TREM, _cmx_at):
    """The controller matrix's tremolo channels: each at the LFO1 rate in force
    where its depth peaks. Returns _TREM_CH."""
    _TREM_CH = {}
    # ...the controller matrix's (above): a GM vibrato's rate, its rows' map
    for _c, (_pk, _map) in _CMX_TREM.items():
        # ...at the LFO1 rate in force where its depth peaks (a sideband's
        # offset is fixed for the note: a rate that moved mid-note would move
        # it, which nothing here does)
        _tpk = max(_CMXEV['tva'][_c], key=lambda e: e[1])[0]
        _TREM_CH[_c] = (max(0.5, TREMOLO_MATRIX_HZ + _cmx_at('rate', _c, _tpk)), _pk, False, 0.0, None, _map)
    return _TREM_CH


def _prep_phrase_spans(notes):
    """A PART'S SPAN: each channel's phrases, for voices whose extra voices
    belong to the part (drones, a piper's bag). Returns (_PHRASE_CH,
    _SPANNED, _by_ch)."""
    # A PART'S SPAN, for voices whose extra voices belong to the channel rather
    # than the note -- a bagpipe's drones are the only ones today. First note-on
    # to last note-off, so a drone sounds under the whole line instead of
    # restarting on every note of it. See SynthProperties.unison_spans_part.
    # PHRASES, not the channel's whole lifetime. This spanned first note-on to
    # last note-off, so a bagpipe part with sixteen bars of tacet in the middle
    # droned straight through them. A piper does not stop for a two-bar rest and
    # does not keep the bag up through a whole section off, so the drones follow
    # the PLAYED PHRASES: notes are grouped, and a gap longer than the voice's
    # part_break_s starts a new one.
    #
    # Seconds and not bars, because the decision being modelled is when a player
    # lets the bag down, and that is a real-time judgement.
    _PHRASE_CH = {}
    _by_ch = {}
    for _e in notes:
        _by_ch.setdefault(_e[0], []).append((_e[2], _e[3]))
    for _c, _ns in _by_ch.items():
        _gap = 2.0
        for _p in {_e[6] for _e in notes if _e[0] == _c}:
            _gap = getattr(property_class_for_program(_p), 'part_break_s', _gap)
        _ph = []
        for _on, _off in sorted(_ns):
            if _ph and _on - _ph[-1][1] <= _gap:
                _ph[-1] = (_ph[-1][0], max(_ph[-1][1], _off))
            else:
                _ph.append((_on, _off))
        _PHRASE_CH[_c] = _ph
    _SPANNED = set()          # (channel, phrase index) already emitted
    return (_PHRASE_CH, _SPANNED, _by_ch)


def _prep_consonants(_lyr, cons_bursts, notes):
    """CONSONANTS AS THEIR OWN EVENTS: a sung part's consonant bursts from its
    lyrics, appended to cons_bursts."""
    if _lyr and _CONS:
        _by_ch = {}
        for _e in notes:
            _by_ch.setdefault(_e[0], []).append(_e)
        for _ch, _rows in _lyr.items():
            _evs = sorted(_by_ch.get(_ch, []), key=lambda e: e[2])
            if not _evs: continue
            _ons = [e[2] for e in _evs]
            for _row in _rows:
                # A syllable may have a coda and NO onset -- "ex", "es", "il"
                # all begin on a vowel. Bailing out here when there is no
                # onset skipped their codas too, which is why the /ks/ of "ex"
                # stayed silent even once the spelling rules found it.
                _spec = _VOW.CONSONANTS.get(_row[2]) if len(_row) > 2 and _row[2] else None
                _cods = _row[3] if len(_row) > 3 and _row[3] else ()
                if isinstance(_cods, str): _cods = (_cods,)
                if not _spec and not _cods: continue
                _vol, _w, _ctr, _bw = _spec[:4] if _spec else (0.0, 0.02, 1000.0, 800.0)
                # A STOP IS A CLOSURE IN THE TUBE, and its burst is filtered by
                # the cavity in FRONT of that closure -- so the three classes
                # (velar compact, alveolar diffuse-rising, labial diffuse-
                # falling) are one fact about front-cavity length, not three
                # hand-set bands. It also makes "a velar burst follows its
                # vowel" disappear as a special case: the front cavity is cut
                # out of THAT vowel's own tract, so the peak runs from 2495 Hz
                # before /i/ to 614 before /u/ with no rule for it.
                _shape = _stop_shape(_row[2], _row[1]) if _spec else None
                _el = (_spec[4] if len(_spec) > 4 else 0.3) if _spec else 0.3
                _i = _bisect.bisect_left(_ons, _row[0] - 1e-3)
                if _i >= len(_evs): continue
                _e = _evs[_i]
                # THE LOCAL RHYTHMIC GRAIN: the shortest note hereabouts, which
                # is what sets how fast the words are going. Scaled by the
                # segment's own elasticity, so a fricative follows the tempo
                # and a plosive barely does.
                _lo = max(0, _i - 6); _hi = min(len(_evs), _i + 7)
                _gaps = [_evs[j+1][2] - _evs[j][2] for j in range(_lo, _hi-1)
                         if _evs[j+1][2] - _evs[j][2] > 1e-3]
                _unit = min(_gaps) if _gaps else CONSONANT_REF
                _w = _w * (_unit / CONSONANT_REF) ** _el
                # ...and it may not eat the note in front of it. A consonant
                # sits in the time before the beat; if there is less time than
                # it wants, it gets what there is.
                # A singer TAKES the time from the previous note -- closing
                # that vowel early to make room -- so the limit is the note's
                # own start, not its end. Capping at the end instead squeezed
                # every consonant in a legato line to the 20 ms floor.
                _prev_on = _evs[_i-1][2] if _i > 0 else 0.0
                _room = max(0.012, (_e[2] - _prev_on) * 0.6)
                _w = max(0.010, min(_w, _room))
                # Friction does not stop when voicing starts; it OVERLAPS it.
                # Ending the burst exactly on the onset put a seam there.
                _st = _e[2] - _w * 0.78
                _pan = _e[5][2] if isinstance(_e[5], tuple) and len(_e[5]) > 2 else 0.0
                _g = ((_e[4] / 127.0) ** 2) * CONSONANT_GAIN * _vol
                if _spec and _st >= 0.0:
                    cons_bursts.append((int(_st * SR), max(8, int(_w * SR)), _ctr, _bw, 1.0,
                                        _g * math.sqrt(max(0.0, 0.5 * (1.0 - _pan))),
                                        _g * math.sqrt(max(0.0, 0.5 * (1.0 + _pan))),
                                        _shape, _ch))
                # A CODA closes the syllable at the note's END rather than
                # opening it, and there can be TWO: "ex" is /ks/. Codas are
                # quieter than onsets -- a singer releases them, they do not
                # have to launch the note.
                _back = 0.0
                for _ck in reversed(_cods):
                    _cd = _VOW.CONSONANTS.get(_ck)
                    if not _cd: continue
                    _cv, _cw2, _cc, _cbw = _cd[:4]
                    _cel = _cd[4] if len(_cd) > 4 else 0.3
                    _cw2 *= (_unit / CONSONANT_REF) ** _cel
                    _cg = ((_e[4] / 127.0) ** 2) * CONSONANT_GAIN * _cv * 0.6
                    _cst = _e[3] - _back - _cw2 * 0.5
                    _back += _cw2 * 0.8
                    if _cst < 0.0: continue
                    cons_bursts.append((int(_cst * SR), max(8, int(_cw2 * SR)),
                                        _cc, _cbw, 1.0,
                                        _cg * math.sqrt(max(0.0, 0.5 * (1.0 - _pan))),
                                        _cg * math.sqrt(max(0.0, 0.5 * (1.0 + _pan))),
                                        _stop_shape(_ck, _row[1]), _ch))


def _prep_slur_out(legato, notes):
    """A SLUR ENDS THE NOTE IT LEAVES: the notes a legato slur leaves.
    Returns _SLUR_OUT."""
    # A SLUR ENDS THE NOTE IT LEAVES. The slurred note's attack is the voice's
    # legato one (slur_attack, below); the note it follows must stop as the new
    # one sounds, not ring its whole release under it -- on a chanter the
    # finger moves and the old pitch is gone, and an 80 ms release under every
    # change sounds as a release and a fresh attack (Ben, of Scotland the
    # Brave). The notes a slurred note FOLLOWS on its channel (sounding up to
    # its onset, or ending within the file's legato tolerance before it), for
    # a voice that says so (SynthProperties.slur_cuts_release).
    _SLUR_OUT = set()
    _socc = {}
    _sl_on = {}
    for _e in notes:
        _k = _socc.get((_e[0], _e[1]), 0); _socc[(_e[0], _e[1])] = _k + 1
        if (_e[0], _e[1], _k) in legato:
            _sl_on.setdefault(_e[0], []).append(_e[2])
    if _sl_on:
        import bisect as _bis
        for _v in _sl_on.values():
            _v.sort()
        for _e in notes:
            _v = _sl_on.get(_e[0])
            if not _v:
                continue
            _q = _bis.bisect_right(_v, _e[2])       # the first slurred onset after this one
            if _q < len(_v) and _e[3] >= _v[_q] - 0.02:
                _SLUR_OUT.add((_e[0], _e[1], _e[2]))
    return _SLUR_OUT


def _prep_sympathetic(A, _F_SYM, _REG_CH, _SYM_CH, sink):
    """THE NOTES NOBODY HIT: sympathetic strings and the free-string register,
    emitted after the note loop and before the amplifier. Returns their rows
    (_sym0, _sym1)."""
    # THE NOTES NOBODY HIT, AND THEY RUN BEFORE THE AMPLIFIER. A sympathetic
    # note is part of what the instrument produces, so it is part of what an
    # amplifier would be handed -- and part of what a room would hear. See
    # sympathetic.py, and note that a steelpan's coupling turned out to be a
    # mechanical kick through shared steel rather than resonance.
    _sym0 = _sym1 = len(A['om'])         # the sympathetic rows: [_sym0, _sym1)
    if _SYM_CH:
        import sympathetic as _SYM
        # The table in force at each strike -- the tuner's, or under gm2 the
        # channel's MTS table -- rather than one global FREQ for the piece.
        # ...and an Indian instrument's under a secondary tuning, the raga's
        _ns = _SYM.expand(A, _SYM_CH, SR, PARTIAL_COLS + ('az', 'dr'),
                          table=_F_SYM)
        _sym1 = len(A['om'])
        if _ns:
            print("  sympathetic: %d channel(s), %d partials from notes nobody hit"
                  % (len(_SYM_CH), _ns))
    # THE FREE-STRING REGISTER, right after: the strings nobody struck, each a
    # string the note loop would have emitted (string_partial and its kin), at
    # the tuning in force. See register.py.
    if _REG_CH and sink is None:
        import register as _REG
        _rc = {}
        _cols = PARTIAL_COLS + ('az', 'dr')
        for _c, _R in _REG_CH.items():
            _C = _REG.channel_for(_c, _R, SR, BLK, _cols, REGISTER_SCALE,
                                  (string_partial, partial_decay, unison_partial))
            for _x in _R['strikes']:
                if _x['rows'][1] is None:
                    continue
                _r0, _r1 = _x['rows']
                _rows = _strike_rows(A, _r0, _r1, _cols, _x.get('gr'))
                _C.strike(_x['key'], _x['on'], _x['held'], _x['av'], _rows, _x.get('plucked'),
                          [_x['grc'][int(g)] for g in _rows['gr']] if _x.get('grc') else None)
            _rc[_c] = _C
        _nr = _REG.expand(A, _rc, SR, BLK, _cols)
        print("  register: %d channel(s), %d partials from the free strings" % (len(_rc), _nr))
    return (_sym0, _sym1)


def _prep_copy_tracks(A, _DAMP_TRACKS, _pcols):
    """A HALF-PEDALLED NOTE'S COPIES TAKE ITS DAMPER: every row tagged with its
    own row number ('dsrc') for the passes that copy it. Returns (_arr, _pcols)."""
    # A HALF-PEDALLED NOTE'S COPIES TAKE ITS DAMPER (damper.onto_tracks): its
    # rows carry their own row number ('dsrc') through every pass from here,
    # so a chorus voice, a tremolo's sideband, a delay's repeat or a Leslie's
    # sideband of it knows the note it copies. The notes nobody hit (the
    # sympathetic strings, the register: above, -1) have their own felt; the
    # amplifier's products are of no one note (cleared below). The stream
    # finds the same through its order keys.
    from array import array as _arr
    if _DAMP_TRACKS:
        _dsrc = _arr('d', [-1.0]) * len(A['om'])
        for _x in _DAMP_TRACKS:
            _dsrc[_x[0]:_x[1]] = _arr('d', map(float, range(_x[0], _x[1])))
        A['dsrc'] = _dsrc
        _pcols = _pcols + ('dsrc',)
    return (_arr, _pcols)


def _prep_delays(A, N, _GSDN, _MF104, _MOOG_FT, _MOOG_MKI, _MOOG_MPI, _pcols):
    """THE DELAYS, FIRST: the MF-104M analog delay and the GS delay emit their
    repeats as partials. Returns N, lengthened for the repeats."""
    # THE MF-104M ANALOG DELAY, AND IT RUNS FIRST: the pedal is plugged
    # straight into the Moog, so a valve after it (the charang's) hears the
    # echoes, and every pass after this treats a repeat as any partial. A
    # repeat whose note has pitch or shape rows reads a copy of its FT row
    # whose row offsets are D later -- exact, D being whole grid points
    # (mf104.GRID). The render grows to hold the last echo's release.
    if _MF104:
        _MF = _MFD
        _mfdup = {}
        def _mf_dup(fx, d):
            ft = _MOOG_FT[fx]
            fl = int(ft[12])
            if not fl & (1 | 14):        # no pitch or shape rows: the contours
                return None              # run from the copy's own onset already
            if (fx, d) not in _mfdup:
                g = d // _MF.GRID
                _MOOG_FT.append(list(ft))
                _mpi = list(_MOOG_MPI[fx])
                if fl & 1:
                    _mpi[1] += g
                _MOOG_MPI.append(_mpi)
                _mki = list(_MOOG_MKI[fx])
                if fl & 14:
                    _mki[1] += g
                _MOOG_MKI.append(_mki)
                _mfdup[(fx, d)] = len(_MOOG_FT) - 1
            return _mfdup[(fx, d)]
        _nm, _mlast = _MF.expand(A, _MF104, SR, _pcols, dup_fx=_mf_dup)
        if _mlast + SR // 2 > N:
            N = _mlast + SR // 2         # nblk stays: the kernel clamps every per-block row
        print("  MF-104M: %d note(s), %d repeats" % (len(_MF104), _nm))
    if _GSDN:
        # THE GS DELAY's repeats (gsdelay.py), after the MF-104M's: of each
        # sending note's own rows, as the stream makes them
        _ng, _glast = _GSD.expand(A, _GSDN, SR, _pcols, gsd_place)
        if _glast + SR // 2 > N:
            N = _glast + SR // 2
        print("  GS delay: %d note(s), %d repeats" % (len(_GSDN), _ng))
    return N


def _prep_ring_length(A, N, total):
    """THE TABLE'S LENGTH: on to where the last partial dies, capped at
    RING_MAX after the music. Returns N."""
    # ...and on to where the last partial dies (RING_FLOOR), in chunks so a
    # long piece's table is never copied whole
    _rl = 0
    for _j in range(0, len(A['om']), 1 << 20):
        _rl = max(_rl, ring_last({k: A[k][_j:_j + (1 << 20)] for k in
                                  ('aL', 'aR', 'sus', 'aft', 'logr', 'logrA', 'non', 'noff', 're', 'delL', 'delR')}))
    _rl = min(_rl + BLK, int((total + RING_MAX) * SR))
    if _rl > N:
        N = _rl                          # nblk stays, as above
    return N


def _prep_amplifier(A, _AMP_CH, _AMP_IMB, _AMP_REF, _arr, _pcols):
    """THE AMPLIFIER (tubeamp): a valve's distortion products as partials,
    before the rotor sees them."""
    # THE AMPLIFIER, AND IT RUNS FIRST. A Leslie's chain is organ -> amp ->
    # crossover -> rotors, so the valve is upstream of the rotor; here that is
    # simply which of two passes goes first, because both work on partials.
    # Distortion products emitted now are picked up by the rotor pass below and
    # given their Doppler and their level swing exactly as any other partial.
    if _AMP_CH and __import__('tubeamp').ENABLED:
        import tubeamp as _AMP
        _a0 = len(A['om'])
        _na = _AMP.expand(A, _AMP_CH, SR, _pcols,
                          references=_AMP_REF, imbalances=_AMP_IMB)
        if 'dsrc' in A and len(A['dsrc']) > _a0:
            A['dsrc'][_a0:] = _arr('d', [-1.0]) * (len(A['dsrc']) - _a0)
        if _na:
            print("  tube amp: %d channel(s), %d distortion partials"
                  % (len(_AMP_CH), _na))


def _prep_clav_rockers(A, _CLAV_CH):
    """THE CLAVINET'S TONE ROCKERS: a preamp filter on the partials that exist."""
    # THE CLAVINET'S TONE ROCKERS. A preamp filter of FREQUENCY, so it scales
    # the partials that exist rather than making any, and the same function
    # serves the live per-block gain. Before the speaker, because it is in the
    # instrument.
    if _CLAV_CH:
        nf = A['nf']
        for ch, setting in _CLAV_CH.items():
            sel = np.asarray(A['mch']) == ch
            if not sel.any():
                continue
            g = T.clav_tone_gain(np.asarray(nf)[sel], setting)
            for col in ('aL', 'aR', 'aM'):
                # a typed column is scaled where it lies (asarray is a view
                # of it); a list is rebuilt, as it always was
                v = np.asarray(A[col]); v[sel] *= g
                if isinstance(A[col], list):
                    A[col] = list(v)
                del v           # a live view would stop the column growing (BufferError)
            print("  clavinet: %s, %d partials through the tone section"
                  % (T.CLAV_TONE[setting][0], int(sel.sum())))


def _prep_tremolo(A, _HTREM_CH, _HT_ROWS, _TREM_CH, _pcols):
    """THE TREMOLO (a stereo pan on a Rhodes), after the amplifier."""
    # THE TREMOLO, and on a Rhodes it is a stereo pan rather than a level
    # swing. After the amplifier so that a valve works on the carrier and not
    # on the sidebands, before the speaker so the speaker colours them. See
    # tremolo.py, which argues both placements.
    if _HT_ROWS:
        import tremolo as _TRM
        # (each note's rows at the setting its note-on read: a voice
        # changed on the channel is another tremolo, not the last one's)
        _hm = np.zeros(len(A['om']), bool)
        _hc = [None] * len(A['om'])
        for _a, _b, _c in _HT_ROWS:
            _hm[_a:_b] = True
            _hc[_a:_b] = [_c] * (_b - _a)
        _nt = _TRM.expand(A, _HTREM_CH, SR, _pcols, rows=_hm, cfgs=_hc)
        if _nt:
            print("  harmonium tremolo: %d notes, %d sidebands" % (len(_HT_ROWS), _nt))
    if _TREM_CH:
        import tremolo as _TRM
        _nt = _TRM.expand(A, _TREM_CH, SR, _pcols)
        if _nt:
            _r0 = list(_TREM_CH.values())[0]
            print("  tremolo: %.1f Hz, depth %.2f%s, %d sidebands"
                  % (_r0[0], _r0[1], " (stereo pan)" if _r0[2] else "", _nt))


def _prep_scanner(A, _SCAN_CH, _pcols):
    """THE SCANNER VIBRATO, inside the organ, before any chorus."""
    # THE SCANNER IS INSIDE THE ORGAN, ahead of any chorus pedal, the cabinet
    # and the Leslie, whose copies inherit its row
    if _SCAN_CH:
        import scanner as _SCN
        _ns = _SCN.expand(A, _SCAN_CH, SR, _pcols)
        print("  scanner: %s, %d chorus copies (the circuit's dry share under them)"
              % (", ".join("ch%d %s%d" % (c, "C" if v[2] else "V", v[1]) for c, v in _SCAN_CH.items()), _ns))


def _prep_chorus(A, _CHORUS_CH, _pcols):
    """THE CHORUS, before the speaker."""
    # THE CHORUS SITS BEFORE THE SPEAKER, which is where a chorus pedal sits:
    # the cabinet colours whatever reaches it, copies included.
    if _CHORUS_CH:
        _nc = _CHR.expand(A, _CHORUS_CH, SR, _pcols, place=gsd_place)
        if _nc:
            _c0 = list(_CHORUS_CH.values())[0]
            print("  chorus: %d channel(s), %d copies %s"
                  % (len(_CHORUS_CH), _nc, "through the GS chorus" if len(_c0) > 2 and _c0[2] == 'gs'
                     else "at %s cents" % "/".join("%+.0f" % c for c in _c0[1])))


def _prep_insertion_eq(A, _EFXEQ_CH):
    """THE INSERTION EFFECT'S EQ (gsefx.eq_gain), after its OD and amp."""
    # THE INSERTION EFFECT's EQ, after its OD and amp (gsefx.eq_gain): every
    # partial of the part, the valve's products and the copies included
    if _EFXEQ_CH:
        _mq = np.asarray(A['mch']); _fq = np.asarray(A['nf'], float)
        for _qc, _qe in _EFXEQ_CH.items():
            _qs = np.flatnonzero(_mq == _qc)
            if len(_qs):
                _qg = _GSX.eq_gain(_fq[_qs], _qe)
                for _col in ('aL', 'aR', 'aM'):
                    if isinstance(A[_col], list):
                        for _i, _g in zip(_qs.tolist(), _qg.tolist()):
                            A[_col][_i] *= _g
                    else:
                        np.asarray(A[_col])[_qs] *= _qg
        # ...and its views of the table let go: a pass after it (the Leslie,
        # a Rotary's) extends the columns, which a live view forbids
        del _mq, _fq


def _prep_cabinet(A, _CAB_CH, _pcols):
    """THE SPEAKER CABINET (cabinet.py), after the amplifier, before the room."""
    # THE SPEAKER, AFTER THE AMPLIFIER AND BEFORE THE ROOM. A cabinet creates
    # nothing -- it only fails to pass things -- but it has to see the
    # amplifier's output or it is not in the chain at all: a clipped signal has
    # harmonics to Nyquist and a real 12" throws nearly all of them away. Put
    # this before the amp pass, or on the voice class as a FormantBody, and
    # every distortion product bypasses the speaker. See cabinet.py.
    if _CAB_CH:
        import cabinet as _CAB
        _nc = _CAB.expand(A, _CAB_CH, SR, _pcols)
        if _nc:
            print("  cabinet: %s, %d partials through the speaker"
                  % ("/".join(sorted(set(_CAB_CH.values()))), _nc))


def _prep_rotating_speaker(A, _LESLIE_CH, _LFLIP, _pcols):
    """THE ROTATING SPEAKER (leslie.py): each row takes the rotor phase of its
    own azimuth."""
    # THE ROTATING SPEAKER. Every row already knows where it went -- px/pz is
    # the listener's position for a direct partial and the IMAGE's for a
    # reflected one -- so each takes the rotor phase of its own azimuth, and
    # the room hears a different quarter of the turn than the listener does.
    # That difference is the effect; see leslie.py.
    if _LESLIE_CH:
        import leslie as _LES
        _n = _LES.expand(A, _LESLIE_CH, SR, _pcols, flips=_LFLIP, place=gsd_place)
        if _n:
            print("  leslie: %d channel(s), %d sideband partials, %d speed change(s)"
                  % (len(_LESLIE_CH), _n,
                     sum(len(v['horn'] if isinstance(v, dict) else v) - 1 for v in _LESLIE_CH.values())))


class _Note(object):
    """One note of the note loop, as _build_note works it out: the event
    (ch, note, on, off, vel, v7, v11, pan, prog, key_off), what plays it
    (drum, organ, pc, organ_key, freq, chan_vol, efx_gain), its pitch, times
    and envelope in samples (f0, non, noff, fade, rel, chiff, cv, cc, crl,
    csc, sjit), where it is heard (li, ri) and its first row (row0) --
    what the note loop's branches read (examples/refactor/prep_note.py)."""

    __slots__ = ('ch', 'note', 'on', 'off', 'vel', 'v7', 'v11', 'pan', 'prog', 'key_off', 'drum',
                 'organ', 'pc', 'organ_key', 'freq', 'chan_vol', 'efx_gain', 'f0', 'non', 'noff',
                 'fade', 'rel', 'chiff', 'cv', 'cc', 'crl', 'csc', 'sjit', 'li', 'ri', 'row0',
                 'song_index', 'drum_plain', 'sung', 'groove', 'sbox')


class _Emitter(object):
    """_prepare's emitter: emit_partial and the rows it writes. Its attributes
    are what it reads: the current note's settings, set by the note loop
    (em.channel, em.bend_row, em.player...); the voice (props); and the
    names _prepare binds -- the table (A), and the cells still shared as
    lists (_TB, _GL, _VB...) -- handed over as the same objects where
    _prepare binds them (examples/refactor/prep_emitter.py, prep_cells.py)."""

    # (an organ case's projection on the partial being emitted: its direct
    # sound's Q over the hall's, tonelib.organ_case_q; 1 everywhere else)
    case_q = 1.0

    def _reverse_partial(self, om, ampL, ampR, ampM, nomf, non, fa, ch, logr, logrA, aft, sus, cv, cc,
                         crl, sj, csc, gr, cr, ph0):
        """One partial of the forward note, emitted TIME-REVERSED: what a tape
        of it played backwards is. Each decay is a growth at its own rate, so
        the longest-lived modes rise first and the brief ones -- the bright
        upper modes, the stick's strike -- surge in at the end; a partial that
        started d after the forward onset ends d before the arrival. Each of
        the two decays (the kernel's logr and its aftersound, logrA) is its own
        row, begun where it is REV_FLOOR under its end (or at the note's
        onset, faded in), so no growth is ever more than 100 dB. The attack's
        chiff, a hump of wash just after the strike, becomes a swell of noise
        (a noise row, the wash's width) just before the arrival."""
        n0, arr = self.reverse
        end = arr - (non - n0)
        if end <= n0:
            return
        self.reverse = None                             # its own rows are forward rows
        try:
            self._reverse_rows(n0, end, om, ampL, ampR, ampM, nomf, fa, ch, logr, logrA, aft, sus, cv, cc,
                          crl, sj, csc, gr, cr, ph0)
        finally:
            self.reverse = (n0, arr)

    def _reverse_rows(self, n0, end, om, ampL, ampR, ampM, nomf, fa, ch, logr, logrA, aft, sus, cv, cc,
                      crl, sj, csc, gr, cr, ph0):
        _out = max(fa, 0.001 * SR)                 # the forward fade-in, now the cut-off
        _out = min(_out, 0.5 * (end - n0))
        # ...AND THE PHASE MIRRORED: cos(w t + ph0) backwards is cos(w t' - ph0),
        # so each row reaches -ph0 at its end, where the forward one began at
        # ph0. The modes that set out together at the strike arrive together:
        # turned through whatever phase their spans gave them, the crash's
        # arrival summed incoherently, 4-5 dB short of the strike it mirrors.
        def _ph(start):
            return -ph0 - om * self.jitter_scale * (end - start)
        for w, lr in (((1.0 - sus) * (1.0 - aft), logr), ((1.0 - sus) * aft, logrA), (sus, 0.0)):
            if w <= 0.0:
                continue
            span = self.REV_FLOOR / lr * SR if lr > 0.0 else end - n0
            start = max(n0, end - span)
            g = w * math.exp(-lr * (end - start) / SR)
            fin = 0.01 * SR if start <= n0 else 0.001 * SR
            # the forward fade-in, reversed, is a fade-out ENDING at the arrival.
            # ITS WASH WITH IT: the chiff's sustained floor (sj x cv, the
            # partial's own jittered copy) rides the partial's level, so it
            # swells as the partial does -- a hat or a cymbal is mostly that
            # wash (sj x cv ~115 x the modes on the closed hat), and without it
            # a reversed hat was its quiet modes and a 2 ms click. The row's own
            # attack hump is made a sample wide and its release hump dropped:
            # the hump is the arrival's, below
            # ...its fade-out no longer than the row itself, so it ENDS at the
            # arrival: a slow forward fade-in (the jazz crash's, 0.36 s) on a
            # row begun 29 ms before it went on growing past it, ~e^144 -- NaN
            _o = min(_out, max(1.0, end - start))
            self.emit_partial(om, ampL * g, ampR * g, ampM * g, nomf, start, max(start + 1.0, end - _o),
                         fin, _o, 1.0, -lr, 0.0, 0.0, 0.0, cv, cc, 0.0, sj, csc, gr, cr, _ph(start))
        jp = cv * csc * 0.25                       # the hump's peak, r(1-r) at r = 1/2
        if jp > 0.0 and ch > 0.0:
            _cbw = (self._CBW[0], self._CBW[1])
            self._CBW[0], self._CBW[1] = -max(abs(_cbw[0]), 1e-3), 0.0
            _nr = self.no_reflections
            self.no_reflections = True
            start = max(n0, end - ch)
            pk = end - ch / 3.0                    # the forward hump peaks a third in
            g = jp * (1.0 - sus) * (1.0 - aft) * math.exp(-logr * (ch / 3.0) / SR)
            self.emit_partial(om, ampL * g, ampR * g, ampM * g, nomf, start, max(start + 1.0, pk),
                         max(1.0, pk - start), max(1.0, end - pk), ch, 0.0, 0.0, 0.0, 1.0, 0.0,
                         cc, crl, 0.0, csc, gr, cr, _ph(start))
            self._CBW[0], self._CBW[1] = _cbw
            self.no_reflections = _nr

    def _appends(self):
        """{column: its append}, bound once for the table the emitter writes."""
        if getattr(self, '_ap_of', None) is not self.A:
            self._ap = {k: v.append for k, v in self.A.items()}
            self._ap_of = self.A
        return self._ap

    def emit_partial(self, om, ampL, ampR, ampM, nomf, non, noff, fa, re, ch, logr, logrA, aft, sus, cv, cc, crl, sj, csc, gr, cr, ph0=0.0,
                     _place=None):
        # _place is (delL, delR, px, pz) for an image source; None means the
        # direct sound, which also emits the images.
        if self.reverse is not None and _place is None:
            self._reverse_partial(om, ampL, ampR, ampM, nomf, non, fa, ch, logr, logrA, aft, sus, cv, cc,
                             crl, sj, csc, gr, cr, ph0)
            return
        om = om * self.jitter_scale
        if self.transposed and om >= self._NYQ_OM:
            return          # a transposition (_XP) carried it past Nyquist
        dl, dr, px, pz = _place if _place else (self._DL[0], self._DL[1], self.pos_x, self.pos_z)
        _am0 = ampM
        _rst = None             # the voice's room state (_refl_state), made once a partial
        if _place is None:
            self.azimuth = math.atan2(px, max(self.props.radiation_distance, 1e-6))
            # FURTHER AWAY, THE SAME BALANCE: a channel's distance multiple
            # (_src_dist -- CC91, or the voice's own) moves the source out
            # along its own ray, so the reflections below follow it and the
            # direct path crosses the extra air -- its top end, a few dB at 8-16
            # kHz over ten metres. Its LEVEL stays as the mix wrote it: that is
            # the normalisation that makes the send a distance, not a fader
            # (roomtail sets the tail by the same multiple).
            # the part this mix channel belongs to (gsefx.part_of, for an int)
            _part = (int(self.channel) % _GSX.VIRT) % _GSX.TONE_SEG
            _dm = self._src_dist(_part, self.props)
            if _dm != 1.0:
                _r0 = math.sqrt(px * px + self.props.radiation_distance ** 2 + pz * pz)
                _ga = 10.0 ** (-self.props.air_absorption_db_per_m(nomf) * (_dm - 1.0) * _r0 / 20.0)
                # ...AND THE PART AS LOUD AS IT WAS. Further out the direct
                # weakens against its own images, so holding the direct alone
                # left a part sent to 127 1.5-3 dB louder (measured over an
                # octave: flute, piano, strings). The direct and its early
                # images are held to the energy they had at the voice's own
                # distance: the ratio between them moves, which is the cue
                if self.REFLECT and not self.no_reflections:
                    _rst = _refl_state(self.props)
                    _ga *= self._refl_norm(nomf, px, pz, _dm, _rst)
                ampL *= _ga; ampR *= _ga; ampM *= _ga
            # THE FILE'S GS EQ, on the parts that have it on (gs_eq_gain):
            # the partial at its frequency, its reflections with it
            if _GS_EQ and _part not in _GS_EQ['off']:
                _ge = gs_eq_gain(nomf, _GS_EQ['eq'])
                ampL *= _ge; ampR *= _ge; ampM *= _ge
            # THE INSERTION EFFECT's compressor (gsefx), before its OD: its
            # sustain the decay slowed (logr, logrA), its makeup a gain. Its
            # EQ is after the OD and the amp: the speaker pass (_EFXEQ_CH)
            _ex = self._EFXN[0]
            if _ex is not None:
                if _ex['comp'] is not None:
                    logr = logr * _ex['comp'][0]
                    logrA = logrA * _ex['comp'][0]
                    ampL *= _ex['comp'][1]; ampR *= _ex['comp'][1]; ampM *= _ex['comp'][1]
                    # ...and its attack: the onset risen over it (gsefx.CMP_ATTACK_MS)
                    if _ex['comp'][2] > 0.0:
                        fa = max(fa, _ex['comp'][2] * SR)
            # A HAMMER-ON / PULL-OFF (hammer_legato): no pick -- the string
            # rings on from the note that was picked, so each partial starts
            # where its own decay (the compressor's, if any) has got to since
            # that pick (the kernel's two-stage law: logr, then the
            # aftersound's logrA), less what the fretting finger costs
            # (HAMMER_LOSS_DB)
            if self.hammer_on > 0.0:
                _hg = (((1.0 - aft) * math.exp(-logr * self.hammer_on) + aft * math.exp(-logrA * self.hammer_on))
                       * HAMMER_GAIN)
                ampL *= _hg; ampR *= _hg; ampM *= _hg
        # THE EAR DELAY MOVES THE CARRIER, NOT JUST THE ENVELOPE. A path length
        # delays the whole signal; delaying only the envelope leaves both ears
        # with identical carrier phase, so a held note has no interaural time
        # difference at all -- and below ~500 Hz, where the head casts no shadow
        # (0.01 dB at C2), ITD is the ONLY cue there is. Measured on a C2 string
        # chord, sustain-only peak IACC: 0.9978 as a point source, 0.9926 with
        # the players seated but the carrier shared, 0.8382 with both. The seats
        # supply the positions; this is what turns a position into an arrival.
        # p0 = -om*(non + d) + ph0, i.e. exactly "this partial, delayed by d".
        #
        # THE SAME PLATE STRUCK AGAIN (fold_restrike: a gong). The new strike
        # does not erase the old ring, it adds to it -- and both are the same
        # modes, at the same frequencies, each decaying at its own one rate
        # (no aftersound: a single exponential). So from the re-strike on the
        # old mode IS its value then, decaying on the new note's clock, and the
        # two sum as phasors into one row: exact, and a roll costs one strike's
        # rows however long it runs. The old strike's direct rows (and its
        # bloom's, once risen) end at the re-strike, fading over the new
        # attack; the new strike's direct rows take them in. Reflections are
        # made from the direct row below, so they fold with it.
        if _place is None and self.fold_in and not self.late_copy and aft == 0.0 and sus == 0.0:
            _old = self.fold_in.pop(round(nomf, 3), None)
            if _old:
                _pl, _pr = -om * (non + dl) + ph0, -om * (non + dr) + ph0
                _zl, _zr, _zm = (ampL * cmath.exp(1j * _pl), ampR * cmath.exp(1j * _pr),
                                 ampM * cmath.exp(1j * _pl))
                for _oL, _oR, _oM, _q0, _q0R, _n1, _lr in _old:
                    _g = math.exp(-_lr * (non - _n1) / SR)
                    _zl += _oL * _g * cmath.exp(1j * _q0)
                    _zr += _oR * _g * cmath.exp(1j * _q0R)
                    _zm += _oM * _g * cmath.exp(1j * _q0)
                ampL, ampR, ampM = abs(_zl), abs(_zr), abs(_zm)
                ph0 = cmath.phase(_zl) + om * (non + dl)
        # (taking in the strike before FIRST, then leaving the sum to the next:
        # in a roll each strike carries all the ones before it)
        if _place is None and self.fold is not None:
            _n2, _xf, _st = self.fold
            if aft == 0.0 and sus == 0.0 and non + fa <= _n2 < noff:
                _st.setdefault(round(nomf, 3), []).append(
                    (ampL, ampR, ampM, -om * (non + dl) + ph0, -om * (non + dr) + ph0, non, logr))
                noff = _n2
                re = _xf
        # the table's columns, their appends bound once (a column is the same
        # object for the whole note loop: the stream trims it in place)
        ap = self._appends()
        _cbw = self._CBW[1]/max(1e-6,nomf) if self._CBW[1] > 0.0 else self._CBW[0]
        # CC77 moves the depth -- adding up to 30 cents where a voice has none,
        # taking a voice's own toward zero downward -- and CC76 the rate.
        _vd0 = self._VB[0]
        if self._SV[0] > 0.0:
            _vd0 = _vd0 + self._SV[0] * (2.0 ** (T.SOUND_VIB_DEPTH_CENTS / 1200.0) - 1.0)
        elif self._SV[0] < 0.0:
            _vd0 = _vd0 * (1.0 + self._SV[0])
        _br = self.bend_row if (self.bend_row >= 0 or self.fader_row < 0) else self.fader_row
        ap['om'](om)
        ap['p0'](-om*(non + dl) + ph0)
        ap['p0R'](-om*(non + dr) + ph0)
        ap['aL'](ampL); ap['aR'](ampR)
        # ampM is this partial BEFORE the head model -- what the instrument
        # radiates, not what an ear receives. aL/aR are ampM times a per-ear
        # hrtf_gain, so keeping it costs one column and makes a source-referenced
        # (object) render exact rather than an un-mixing of the binaural one.
        ap['aM'](ampM); ap['mch'](self.channel)
        ap['px'](px); ap['pz'](pz); ap['az'](self.azimuth)
        # 1 for the sound that goes straight to the listener, 0 for an image.
        # The amplifier distorts BEFORE anything radiates, so its products are
        # formed from the direct signal only -- a product between a direct
        # partial and its own reflection would be two copies of one voltage
        # beating against each other, which happens in the room and not in the
        # valve.
        # ...and a LATE COPY's (the bloom) 0.75 and 0.25: still direct and an
        # image either side of 0.5, as every reader tests, but marked, so the
        # sympathetic pass does not take its late arrivals for new strikes
        ap['dr']((0.75 if self.late_copy else 0.9 if self.ring_rows else 1.0) if _place is None
                 else (0.25 if self.late_copy else 0.1 if self.ring_rows else 0.0))
        ap['nf'](nomf); ap['non'](non); ap['noff'](noff); ap['fa'](fa); ap['re'](re); ap['ch'](ch)
        ap['logr'](logr); ap['logrA'](logrA); ap['aft'](aft); ap['sus'](sus)
        ap['cv'](cv); ap['cc'](cc); ap['crl'](crl); ap['sj'](sj); ap['csc'](csc)
        # index is t*f*gran, so gran IS the fractional width; an absolute
        # width in Hz is that same number divided by where the partial sits.
        ap['cbw'](_cbw)
        ap['tbav'](self._TB[0]); ap['tau'](self._TB[1]); ap['tcut'](self._TB[2])
        # THE GLIDE IS PER NOTE, NOT PER PARTIAL, but it is stamped per partial
        # because that is where the kernel reads it -- and because _TB beside it
        # is NOT per note: mode lock overrides it per partial, which is exactly
        # why portamento could not borrow those three slots and has its own.
        ap['gb'](self._GL[0]); ap['gt'](self._GL[1]); ap['gc'](self._GL[2])
        ap['vd'](_vd0); ap['vr'](self._VB[1] * self._SV[1]); ap['vp'](self._VB[2])
        ap['vdl'](self.vibrato_delay)
        ap['delL'](dl); ap['delR'](dr)
        ap['gr'](gr); ap['cr'](cr); ap['br'](_br); ap['pl'](self.player)
        ap['fx'](self.moog_filter_row); ap['mk'](self.moog_key); ap['rdl'](self.image_delay)
        ap['fmw'](self.fm_omega)
        # the onset's fraction of a sample, which the table's whole-sample
        # `non` drops and the phase anchor above keeps: live needs it to move a
        # partial's frequency without moving its phase (a room image's onset
        # is hardly ever a whole sample)
        ap['nfr'](non - math.floor(non))
        ap['fmp'](-self.fm_omega * (non + dl) + self.fm_phase if self.fm_omega else 0.0)
        ap['fmpR'](-self.fm_omega * (non + dr) + self.fm_phase if self.fm_omega else 0.0)
        if _place is None and ampM > 0.0:
            # Q is how much louder this partial is toward the listener than its
            # own spherical average, so ampM^2/Q is the power it feeds the room.
            # Read at the band centre: the sphere integral is cached per radius
            # and frequency, and per-partial resolution buys nothing here.
            # (the nearest band in log frequency, the first of equals, as
            # min() over the bands picked it)
            _lf = max(nomf, 1e-6)
            bi, _bd = 0, abs(math.log(_lf / self.ROOM_BANDS[0]))
            for _i in range(1, len(self.ROOM_BANDS)):
                _d = abs(math.log(_lf / self.ROOM_BANDS[_i]))
                if _d < _bd:
                    bi, _bd = _i, _d
            try:
                q = self.props.directivity_factor(self.ROOM_BANDS[bi], px, pz, self.radius)
            except Exception:
                q = 1.0
            q *= self.case_q            # (an organ case's projection: its direct sound's, not the hall's)
            e = _am0 * _am0             # the power it feeds the room, before the air
            self._QACC[bi][0] += e
            self._QACC[bi][1] += e / max(q, 1e-6)
        if _place is not None or not self.REFLECT or self.no_reflections:
            return
        _direct_az = math.atan2(px, max(self.props.radiation_distance, 1e-6))
        # THE REFLECTIONS. Each is this same partial heard again off one
        # surface, and every term in it is frequency-dependent, which is why it
        # belongs here and not in a reverb: how much the instrument sent that
        # way (its directivity at the departure angle, not at the listener),
        # what the surface kept, and what the longer path cost in air. A
        # sampled instrument has one radiation pattern and can only delay a
        # copy of it; this sends a different spectrum at the ceiling than at
        # the audience, because that is what the instrument does.
        # The room is a hall, so the source sits at radiation_distance, not at
        # the 2 m listener_distance -- that one is a stage image chosen to give
        # the head model sensible interaural cues, not a claim about where the
        # players are (see the radiation comment in tonelib).
        _dm = self._src_dist(_part, self.props)
        # (the voice's room state, made once a partial: _refl_norm's above if it ran)
        if _rst is None:
            _rst = _refl_state(self.props)
        _rk = (nomf, px, pz, self.radius, _dm) + _rst
        _terms = self._REFL.get(_rk) if PREP_MEMO else None
        PREP_MEMO_STATS[0] += 1
        if _terms is None:
            PREP_MEMO_STATS[1] += 1
            # BOUNDED: Valkyries (16M partials) ran a 7 GB machine into swap
            # with the memo unbounded, and prepared slower than without it.
            # Emptying it changes no result, only what is asked again.
            if len(self._REFL) >= PREP_MEMO_MAX:
                self._REFL.clear()
                PREP_MEMO_STATS[2] += 1
            # THE SOURCE MOVED OUT ALONG ITS RAY by the distance multiple: the
            # same direction (so the same width and pan), the images from where
            # it now stands -- gains and delays still relative to its direct sound
            #
            # AND EACH IMAGE'S EAR DELAYS ON THE DIRECT SOUND'S BASELINE. The
            # direct sound's come from the head model's stage image at
            # listener_distance; an image's hrtf_at counts its whole path from
            # the origin, and rdelay already carries the path it adds -- so the
            # image arrived (path - stage)/c late: 9.1 ms after the direct on a
            # piano's floor bounce whose geometry says 2.1. Each image keeps its
            # interaural difference and loses the path counted twice.
            _sx, _sy, _sz = px * _dm, self.props.radiation_distance * _dm, pz * _dm
            _stage = math.sqrt(px * px + self.props.listener_distance ** 2 + pz * pz)
            _terms = []
            for rg, rdelay, image in self.props.reflection_terms(nomf, _sx, _sy, _sz, self.radius):
                _rli, _rri, _rld, _rrd = self.props.hrtf_at(image[0], image[2], image[1])
                _sh = (math.sqrt(image[0] ** 2 + image[1] ** 2 + image[2] ** 2) - _stage) / self.props.sound_speed
                _terms.append((rg, rdelay, image, (_rli, _rri, _rld - _sh, _rrd - _sh)))
            if PREP_MEMO:
                self._REFL[_rk] = _terms
        # EACH IMAGE IS THIS PARTIAL AGAIN, its own place, delay and ear
        # gains: its row exactly as a call of emit_partial with _place would
        # make it (the same values in the same order -- om through the jitter
        # and back, the Nyquist guard, the image's onset as a whole sample),
        # written here without the call
        _omi = om / self.jitter_scale * self.jitter_scale
        _skip = self.transposed and _omi >= self._NYQ_OM
        _dri = 0.25 if self.late_copy else 0.1 if self.ring_rows else 0.0
        _hg = self.props.hrtf_gain
        _fmw, _fmph = self.fm_omega, self.fm_phase
        for rg, rdelay, image, (rli, rri, rld, rrd) in _terms:
            ix, iy, iz = image
            self.azimuth = math.atan2(ix, max(iy, 1e-6))
            gm = ampM * rg
            # as the table will store it: onsets are kept as whole samples
            self.image_delay = float(int(non + rdelay*SR) - int(non))
            if _skip:
                continue        # a transposition (_XP) carried it past Nyquist
            _gl, _gr = gm*_hg(nomf, rli), gm*_hg(nomf, rri)
            _ni, _fi = non + rdelay*SR, noff + rdelay*SR
            _dli, _dri_ = rld*SR, rrd*SR
            ap['om'](_omi)
            ap['p0'](-_omi*(_ni + _dli) + ph0)
            ap['p0R'](-_omi*(_ni + _dri_) + ph0)
            ap['aL'](_gl); ap['aR'](_gr)
            ap['aM'](gm); ap['mch'](self.channel)
            ap['px'](ix); ap['pz'](iz); ap['az'](self.azimuth)
            ap['dr'](_dri)
            ap['nf'](nomf); ap['non'](_ni); ap['noff'](_fi); ap['fa'](fa); ap['re'](re); ap['ch'](ch)
            ap['logr'](logr); ap['logrA'](logrA); ap['aft'](aft); ap['sus'](sus)
            ap['cv'](cv); ap['cc'](cc); ap['crl'](crl); ap['sj'](sj); ap['csc'](csc)
            ap['cbw'](_cbw)
            ap['tbav'](self._TB[0]); ap['tau'](self._TB[1]); ap['tcut'](self._TB[2])
            ap['gb'](self._GL[0]); ap['gt'](self._GL[1]); ap['gc'](self._GL[2])
            ap['vd'](_vd0); ap['vr'](self._VB[1] * self._SV[1]); ap['vp'](self._VB[2])
            ap['vdl'](self.vibrato_delay)
            ap['delL'](_dli); ap['delR'](_dri_)
            ap['gr'](gr); ap['cr'](cr); ap['br'](_br); ap['pl'](self.player)
            ap['fx'](self.moog_filter_row); ap['mk'](self.moog_key); ap['rdl'](self.image_delay)
            ap['fmw'](_fmw)
            ap['nfr'](_ni - math.floor(_ni))
            ap['fmp'](-_fmw * (_ni + _dli) + _fmph if _fmw else 0.0)
            ap['fmpR'](-_fmw * (_ni + _dri_) + _fmph if _fmw else 0.0)
        self.image_delay = 0.0
        self.azimuth = _direct_az


def _note_class_and_pitch(nt, FREQ, FREQ_E, _BTUN, _DRONE_PC, _F, _MEEND_AT, _MPE_AT, _OTUN, _PN_AT, _dst,
        _pna, _seat, _tilt, stroke_pitch, stroke_tilt):
    """The note's voice and pitch: a drum key's class, pitch, pan and seat from
    the kit and the file's drum setup; or a melodic note's class and f0 from
    its tuning (the bend's fixed part, octave tuning, MPE and per-note pitch,
    a meend) and the Eastern table. Returns (_pna, _seat, _tilt)."""
    if nt.drum is not None:
        nt.freq = FREQ          # a drum's pitch is its own, not a tuning's
        _, nt.pc, nt.f0, dpan = nt.drum
        # THE FILE'S OWN SETTING OF THIS DRUM (GS drum NRPN / drum setup):
        # its pitch in semitones, its pan in place of the kit's (0 random,
        # the same at every render), its level against the preset -- ours
        # taken as Roland's typical 100, the value no preset table gives
        if 'pitch' in _dst:
            nt.f0 *= 2.0 ** (_dst['pitch'] / 12.0)
        if 'pan' in _dst:
            if _dst['pan'] == 0:
                _hv = (nt.ch * 0x9E3779B1) ^ (nt.note * 0x85EBCA6B) ^ (int(nt.on * 1000) * 0xC2B2AE35)
                _hv = ((_hv ^ (_hv >> 15)) * 0x2545F491) & 0xFFFFFFFF
                dpan = 2.0 * (_hv / 4294967295.0) - 1.0
            else:
                dpan = (_dst['pan'] - 64) / 63.0
        nt.f0 *= stroke_pitch.get((nt.note, nt.on), 1.0)   # bell tree: this bar, not the lowest
        _tilt = stroke_tilt.get((nt.note, nt.on))       # a voice's pulse: its tilt, below
        # ...and a key's written pitch that picks a RATE, as the program's
        # note does (sounding_octaves, below): the SFX set's helicopter had
        # run its rotor at 261.6 Hz, four octaves fast -- a buzz
        _so = getattr(nt.pc, 'sounding_octaves', 0.0)
        if _so:
            nt.f0 *= 2.0 ** _so
        nt.organ = False; nt.organ_key = None; nt.chan_vol = (nt.v7*nt.v11)**2
        if 'level' in _dst:
            nt.chan_vol *= (_dst['level'] / 100.0) ** 2
        # THE KIT'S SEAT (or the key's own pan) is where the piece sits in
        # the kit; the part's pan turns the kit (tonelib.stage_angle) --
        # GS's relative part pan on an absolute key pan, as Roland has it
        _seat = dpan
    else:
        nt.pc = _DRONE_PC.get((nt.ch, nt.note, nt.on)) or property_class_for_note(nt.prog, nt.note)
        # A WIDE VOICE (key_pan_spread: GS's "w" tones) spreads its keys
        # across the stereo field, low left and high right, about the
        # channel's pan: the spread at 30 semitones from middle C
        _kps = getattr(nt.pc, 'key_pan_spread', 0.0)
        if _kps:
            _seat = _kps * (nt.note - 60) / 30.0   # within the instrument: a seat
        # ...OR THE VOICE'S OWN SIDE (seat_pan: the divider organ's upper amplifier left,
        # its lower right), the part's pan turning it
        _seat += getattr(nt.pc, 'seat_pan', 0.0) or 0.0
        nt.organ = getattr(nt.pc,'registerable',False)
        nt.organ_key = ((_CONSOLE_KEY.get((nt.ch, nt.note, nt.on)) or (nt.ch, organ_family(nt.pc)))
                        if nt.organ else None)   # its registration tables' key (a console's pipe-key note: its own)
        # An organ's CC7 is its swell shutter and its CC11 half the stop
        # word (or a box's pedal: tonelib.organ_swells, native's swells), so
        # its channel gain is 1 and the swell row does the rest; a
        # voice whose stop word lives elsewhere (the harmonium) keeps the
        # volume and expression every other voice has.
        nt.chan_vol = (1.0 if nt.organ and T.organ_swells(nt.pc)
                    else nt.v7**2 if getattr(nt.pc, 'harmonium_wind', False)    # (its CC11 the wind's)
                    else (nt.v7*nt.v11)**2)
        nt.freq = _F(nt.ch, nt.on)
        if FREQ_E is not None and getattr(nt.pc, 'tuning_family', None) == 'indian':
            nt.freq = FREQ_E         # the secondary tuning: see FREQ_E above
        else:
            nt.freq = natural_for(nt.pc, nt.freq, nt.on) or nt.freq     # its natural tuning (NATURAL), until a reset
        # ...AND ITS OWN DYNAMIC RANGE (tonelib.natural_vel), until a reset too
        _nvp = getattr(nt.pc, 'natural_velocity', 0.0)
        if _nvp and NATURAL_VELOCITY and (_RIG[4] is None or nt.on < _RIG[4]):
            nt.vel = T.natural_vel(nt.vel, _nvp)
        # MIDI 2.0 PER-NOTE PITCH is absolute and outranks the tuner, MTS
        # and the channel's scale/octave table (M2-104 7.4.15); static bend
        # and channel tuning still offset it, below. See _PN_AT.
        _pna = _PN_AT.get((nt.ch, nt.note, nt.on))
        nt.f0 = (440.0 * 2.0 ** ((_pna[0] - 69.0) / 12.0)
              if _pna and _pna[0] is not None else nt.freq[nt.note])
        if _pna:
            nt.f0 *= _pna[1]
        _mpa = _MPE_AT.get((nt.ch, nt.note, nt.on))
        if _mpa:
            nt.f0 *= _mpa[0]           # this note's own MPE bend at Note On
        _mea = _MEEND_AT.get((nt.ch, nt.note, nt.on))
        if _mea:
            nt.f0 *= _mea[0]           # this note's meend at Note On
        # A WRITTEN NOTE IS NOT ALWAYS A PITCH. A helicopter's note chooses
        # a blade passing rate, which is four octaves under where it is
        # written; see SynthProperties.sounding_octaves. Applied HERE,
        # because everything downstream -- the partial frequencies, the
        # stretch, the bore -- is built from f0, and a class that scaled its
        # own frequency instead changed none of them.
        _so = getattr(nt.pc, 'sounding_octaves', 0.0)
        if _so:
            nt.f0 *= 2.0 ** _so
        # A STATIC PITCH BEND IS A TUNING, and it belongs here with the
        # other fixed pitch offsets -- for the reason stated two hundred
        # lines above this one: everything downstream is built from f0.
        # Every voice honours it, a harpsichord included, because a wheel
        # that never moves while anything sounds is a temperament and not
        # a gesture. See the tuning/gesture split in prepare.
        _bt = _BTUN.get(nt.ch)
        if _bt:
            nt.f0 *= _bt
        # ...AND THE CHANNEL'S OWN TEMPERAMENT, if a GM2 Scale/Octave
        # Tuning sysex set one. A sibling of the static bend above: both
        # say "this channel is tuned differently", and both are exact as a
        # fixed factor on f0. MULTIPLICATIVE, so it composes with the
        # instrument's own scale below rather than replacing it -- a
        # retuned channel retunes a chanter too, and the drones follow.
        _ot = _OTUN.get(nt.ch)
        if _ot and not (_pna and _pna[0] is not None):
            nt.f0 *= 2.0 ** (_ot[nt.note % 12] / 1200.0)
        # AN INSTRUMENT WITH HOLES HAS ITS OWN SCALE, and it is not the
        # render's temperament. A chanter is cut once for one tonic and
        # every note of it is tuned to beat cleanly against a fixed drone,
        # which is just intonation and not twelve equal semitones. The
        # TONIC still comes from the temperament -- so the pipe plays with
        # whatever else is in the file -- and only the intervals inside the
        # instrument are its own. See SynthProperties.scale_cents; same
        # mechanism as the brass intonation immediately below, which takes
        # a trumpet's pitch from its valve combination.
        _sc = getattr(nt.pc, 'scale_cents', None)
        _st = getattr(nt.pc, 'scale_tonic_note', None)
        if _sc and _st is not None and _st in nt.freq:
            _tonic = (nt.freq[_st] * (2.0 ** _so if _so else 1.0) * (_bt or 1.0)
                      * (2.0 ** (_ot[_st % 12] / 1200.0) if _ot else 1.0))
            _deg = _sc.get(nt.note - _st)
            if _deg is not None:
                nt.f0 = _tonic * 2.0 ** (_deg / 1200.0)
            # ...AND THE DRONES ARE TUNED TO IT, by ear, before playing.
            # They were absolute Hz, which is right at A=440 and a hundred
            # cents out at `hybrid`'s A=415 -- against the one note they
            # exist to reinforce.
            T.bagpipe_tonic_hz = _tonic
        # BRASS INTONATION FROM THE HORN, not from the temperament. The
        # fingering a player would choose determines the tube length, and
        # that tube does not sound the tempered pitch: valve combinations
        # run sharp (1+3 by 30 cents, 1+2+3 by 54) because each slide is cut
        # for the open horn, and the 5th and 7th partials sit flat of the
        # scale. What survives after the player lips and slides is a
        # tendency of a few cents -- which is part of why a brass section
        # sounds like one and not like an organ.
        kind = ('tuba' if 'Dark' in nt.pc.__name__ else 'trumpet') \
               if nt.pc.__name__.endswith('BrassProperties') else None
        if kind:
            nt.f0 *= 2.0 ** (brass_cents(nt.f0, kind) / 1200.0)
    return (_pna, _seat, _tilt)


def _note_pedal(nt, _DAMP_OPEN, _PEDV_CH, _damper_falls, _damper_lands, _mcut, _nx):
    """THE PEDAL: a note released under the damper rings until the dampers land
    on its key (half-pedal: a damper track for the band between), after the
    one-shot extension and before the choke."""
    if (not getattr(nt.pc, 'one_shot', False) and getattr(nt.pc, 'damper_pedal', True)
            and not _mcut and nt.ch in _PEDV_CH):
        # ...A HALF-PEDALLED CHANNEL: the damper lands where this key's
        # contact is full; a note that meets the band on the way gets a
        # track (closed with its rows, at the next note)
        # (the band across the whole keyboard, as live's: a note above
        # damper_top is damped at key-up as it always was -- the free
        # strings past it are the register's, which knows its own top)
        _top = 128
        _land, _band = _damper_lands(nt.ch, nt.off, nt.note, _top)
        if _nx is not None and _land > nt.off:
            _land = min(_land, max(nt.off, _nx - RETRIGGER_FADE))
        if _band and _land > nt.off:
            _DAMP_OPEN[0] = dict(ch=nt.ch, key=nt.note, on=nt.on, off=nt.off, land=_land, vel=nt.vel,
                                 top=_top, row0=nt.row0)
        nt.off = max(nt.off, _land)
    elif (not getattr(nt.pc, 'one_shot', False) and getattr(nt.pc, 'damper_pedal', True)
            and not _mcut):
        _rel = _damper_falls(nt.ch, nt.off)
        if _rel > nt.off:
            # ...AND NO LONGER THAN UNTIL THIS SAME STRING IS STRUCK AGAIN.
            # Replaying a key drops the damper back onto that string
            # whatever the pedal is doing -- there is only one string, and
            # two copies of it do not sum, they BEAT. Measured on
            # ondine.mid, 2658 of 4579 pedalled notes would otherwise run
            # past their own next onset, so this is the common case and not
            # an edge.
            #
            # The RETRIGGER_FADE margin is load-bearing. Clamp to exactly
            # _nx and the guard below (`if _nx > off`) goes false, the
            # release is never clipped, and the tail runs straight through
            # the re-strike -- the same bug wearing a different hat. One
            # steal-fade of margin keeps that guard true, so the existing
            # clip fires and the tail lands exactly on the new attack.
            if _nx is not None:
                _rel = min(_rel, max(nt.off, _nx - RETRIGGER_FADE))
            nt.off = _rel


def _note_amp_drive(em, props, nt, _AMP_CH, _AMP_IMB, _AMP_LV0, _AMP_REF, _EFXN, ccs):
    """A voice that is its instrument through an amplifier (amp_drive): the
    channel's tube amp, set once."""
    if getattr(props, 'amp_drive', 0.0) and em.channel not in _AMP_CH:
        # TUNING_AMP_DRIVE overrides every voice's drive at once, which is
        # how the stage gets auditioned: the same passage clean, at the
        # edge of breakup and past it, with nothing else changed. It only
        # scales voices that HAVE an amplifier -- setting it does not put
        # one in front of a flute.
        # CC12 IS THE GAIN KNOB (T.WHEEL_CC: Effect Control 1; it was CC1, a GS
        # file's vibrato gesture setting a guitar's amp for the piece -- Feena's
        # distortion guitar clean), for a voice that is not a rotor. Live it
        # already is (see live.py, LIVE_DRIVE_STEPS); offline it was
        # ignored, so a file could not ask for a setting it can ask for
        # live. Same mapping, so a part sounds the same either way:
        # amp_drive * LIVE_DRIVE_RANGE * cc/127, unquantised here because
        # offline has no recompute to economise on.
        #
        # ONE VALUE FOR THE PIECE, taken from the first CC1 on the channel.
        # A player sets an amplifier once and then plays it; the drive is a
        # SETTING offline, where live it is a control being moved. A file
        # with no CC1 keeps the voice's own amp_drive, which is what every
        # file in the corpus does.
        #
        # NOT for a rotor: CC1 offline is the half-moon switch below, and
        # the Hammond examples depend on it. Live resolved that by moving
        # the half-moon to the pitch wheel, which offline has no reason to
        # do: there IS a wheel offline now (bend_blocks integrates a moving
        # one), but a half-moon is read as an EDGE and what makes the flick
        # work is the SPRING RETURN, which a written bend has no reason to
        # have.
        _drv = float(props.amp_drive)
        if not getattr(props, 'leslie', False):
            _c1 = [v for t, cc, v in in_order(ccs.get(_GSX.part_of(em.channel), [])) if cc == T.WHEEL_CC['drive']]
            if _c1:
                _drv *= 4.0 * _c1[0] / 127.0
        _AMP_CH[em.channel] = float(os.environ.get('TUNING_AMP_DRIVE', _drv))
        # THE CHANNEL FADER IS NOT IN FRONT OF THE AMPLIFIER. chan_vol is
        # CC7*CC11 squared and it multiplies into every partial's gain, so
        # by the time tubeamp reads aM the mixer has already been applied
        # -- and turning a channel down was making the valve distort less,
        # which is not what a fader does. It is downstream: the amp is on
        # the instrument's signal path and the fader is after it.
        #
        # Scaling the REFERENCE by the same factor takes it back out. The
        # drive then depends only on how hard the strings are hit, and the
        # products still come out at the faded level because they scale
        # with the input. Measured on Riffsym, whose rhythm guitars sit at
        # CC7 87: they were reaching the valve at 0.37 of the reference,
        # so a nominal drive of 3.0 was rendering as about 1.1 -- the
        # distortion voice arriving at the overdriven setting.
        #
        # VELOCITY IS NOT TAKEN OUT, and must not be: how hard a string is
        # struck IS how hard the valve is driven. That is the whole point
        # of amp_reference. A fader is a different kind of number.
        _ref = getattr(props, 'amp_reference', None)
        _AMP_REF[em.channel] = (_ref * nt.chan_vol / nt.efx_gain) if _ref else None
        _AMP_LV0[em.channel] = _EFXN[0]['level'] if _EFXN[0] is not None else 1.0
        _AMP_IMB[em.channel] = getattr(props, 'amp_imbalance', None)


def _note_insertion_efx(em, props, nt, _AMP_CH, _AMP_IMB, _AMP_LV0, _AMP_REF, _BUS_CH, _CAB_CH, _CHORUS_CH,
        _EFXEQ_CH, _EFXEV, _EFXN, _EFX_CH, _FILTER_CH, _LESLIE_CH, _REVERB_CH, _TREM_CH, notes):
    """THE INSERTION EFFECT'S AMP, SPEAKER AND FLANGER, and its other stages,
    set once for the part from its EFX chain."""
    # THE INSERTION EFFECT's AMP, SPEAKER AND FLANGER, set once for the
    # part at its first note through it: its OD stage a gain in front of
    # the voice's own valve (two stages in series: their gains multiply,
    # through the note's level above) -- a voice with no valve given one
    # at its edge, its reference the Strat's; its cabinet; its chorus or
    # flanger in the CC93 chorus's place, its mix followed note by note
    if _EFXN[0] is not None and _EFX_CH.get(em.channel) is _EFXN[0] and not _EFX_CH.get(('done', em.channel)):
        _EFX_CH[('done', em.channel)] = True
        _ex = _EFXN[0]
        _ev_ = _EFX_CH[('ev', em.channel)]     # the file's timeline, or the tone's own
        if _ex['od_gain'] is not None and em.channel not in _AMP_CH:
            _AMP_CH[em.channel] = _GSX.PEDAL_AMP_DRIVE
            _ref = getattr(props, 'amp_reference', None) or 0.2289
            _AMP_REF[em.channel] = _ref * nt.chan_vol / nt.efx_gain
            _AMP_LV0[em.channel] = _ex['level']
        if _AMP_REF.get(em.channel) and not isinstance(_AMP_REF[em.channel], tuple):
            # ITS LEVEL IS AFTER THE VALVE: the reference follows the
            # file's level timeline (tubeamp.segment), so the level's
            # automation is a level and the OD's gain alone is drive
            _st = sorted({0.0} | {float(t) for t, e in _ev_})
            _AMP_REF[em.channel] = ('steps', _AMP_REF[em.channel] / max(_AMP_LV0.get(em.channel, 1.0), 1e-12),
                                 [t * SR for t in _st],
                                 [((_GSX.chain(_GSX.state_at(_ev_, t)) or _ex)['level'])
                                  for t in _st])
        if _ex['eq'] is not None:
            _EFXEQ_CH[em.channel] = _ex['eq']
        if _ex['cabinet'] and em.channel not in _CAB_CH and os.environ.get('TUNING_CABINET', '1') != '0':
            _CAB_CH[em.channel] = _ex['cabinet']
        if _ex['cf'] is not None:
            # its wet share as the file sets it -- or, the tone's own effect
            # (no event assigns it), the chain's own (gsefx.chain_share)
            _CHORUS_CH[em.channel] = (0.0, _ex['cf'][0], 'gs',
                                   _GSX.chain_share(_ex) if _EFX_CH.get(('tone', em.channel))
                                   else _GSX.mix_share(_ev_, em.channel, SR))
        if _ex.get('rotary') and em.channel not in _LESLIE_CH:
            # a Rotary: the part through our Leslie, its rotors as the type
            # sets them and its speed as the file switches it
            _rs_ = _GSX.rotary_setup(_ev_, em.channel)
            if _rs_ is not None:
                _LESLIE_CH[em.channel] = _rs_
        if _ex.get('filter') and em.channel not in _FILTER_CH:
            # a moving filter (a Phaser, a wah, a Step Flanger, a Humanizer):
            # its control over the file, from the effect's timeline
            _fc_ = _GSX.filter_setup(_ev_, em.channel,
                                     [(_n[2], _n[3], _n[4]) for _n in notes if _n[0] == _GSX.part_of(em.channel)])
            if _fc_ is not None:
                _FILTER_CH[em.channel] = _fc_
        if _ex.get('bus') and _EFX_CH.get(('tone', em.channel)) and _ev_ is not _EFXEV:
            # A TONE's OWN BUS (Bit Hit, Comp Clav.): its rows alone,
            # through its processor over the whole file
            _bs = _GSX.bus_setup(_ev_, em.channel, SR)
            if _bs is not None:
                _BUS_CH[_GSX.TONE_BUS + em.channel] = _bs
        if _ex.get('trem') and em.channel not in _TREM_CH:
            # a Tremolo Chorus's tremolo: the tremolo pass's (rate, depth, stereo)
            _TREM_CH[em.channel] = tuple(_ex['trem'])
        if _ex.get('par'):
            # BRANCH B's part (gsefx.PARALLEL_TYPES), on the virtual channel:
            # the voice's own valve and speaker as A's, B's OD, chorus or
            # flanger, Leslie, moving filter -- and A's reverb send
            _vc, _eb = em.channel + _GSX.VIRT, _ex['par']['B']
            _cv0 = nt.chan_vol / max(_ex['level'] * nt.efx_gain, 1e-12)      # the part's level before the effect
            _ref = getattr(props, 'amp_reference', None)
            if getattr(props, 'amp_drive', 0.0) and em.channel in _AMP_CH:
                _AMP_CH[_vc] = _AMP_CH[em.channel]                    # the voice's own valve, as A's
                _AMP_IMB[_vc] = getattr(props, 'amp_imbalance', None)
            elif _eb['od_gain'] is not None:
                _AMP_CH[_vc] = _GSX.PEDAL_AMP_DRIVE
                _ref = _ref or 0.2289
            if _vc in _AMP_CH and _ref:
                _st = sorted({0.0} | {float(t) for t, e in _ev_})
                _AMP_REF[_vc] = ('steps', _ref * _cv0, [t * SR for t in _st],
                                 [((_GSX.at(_ev_, _vc, t) or _eb)['level']) for t in _st])
                _AMP_LV0[_vc] = _eb['level']
            if _eb['cabinet'] and os.environ.get('TUNING_CABINET', '1') != '0':
                _CAB_CH[_vc] = _eb['cabinet']
            elif getattr(props, 'cabinet', None) and os.environ.get('TUNING_CABINET', '1') != '0':
                _CAB_CH[_vc] = props.cabinet
            if _eb['cf'] is not None:
                _CHORUS_CH[_vc] = (0.0, _eb['cf'][0], 'gs', _GSX.mix_share(_ev_, _vc, SR))
            if _eb.get('rotary'):
                _rs_ = _GSX.rotary_setup(_ev_, _vc)
                if _rs_ is not None:
                    _LESLIE_CH[_vc] = _rs_
            if _eb.get('filter'):
                _fc_ = _GSX.filter_setup(_ev_, _vc,
                                         [(_n[2], _n[3], _n[4]) for _n in notes if _n[0] == _GSX.part_of(em.channel)])
                if _fc_ is not None:
                    _FILTER_CH[_vc] = _fc_
            if em.channel in _REVERB_CH:
                _REVERB_CH[_vc] = _REVERB_CH[em.channel]


def _note_register(em, props, nt, _PEDV_CH, _PED_CH, _REG_CH, _SOST_HELD, _pedal_damping_of, _pedal_spans_of,
        grow_of, rankev_of):
    """THE FREE-STRING REGISTER (register.py): the channel's bank of strings for
    this instrument (one per instrument a channel changes to), and this
    note's strike on them."""
    if REGISTER and (getattr(props, 'register_gain', 0.0)
                     or getattr(props, 'register_knock_gain', 0.0)):
        # A CHANNEL THAT CHANGES INSTRUMENT (a piano, then a harpsichord:
        # program changes, or a GS variation's other stops) gets a bank for
        # each: the strings, the choirs and their bridges are the class's.
        # The first keeps the channel's own key, so a part that never
        # changes is as it was; a later one an int key past it (the knock's
        # phases hash the key)
        _rk = em.channel
        while _rk in _REG_CH and _REG_CH[_rk]['pc'] is not type(props):
            _rk += 100000
        if _rk not in _REG_CH:
            # ITS STRINGS ARE BUILT HERE, at its first note, for both the
            # whole table and the stream: whatever tonelib's per-note state
            # is now (the soft pedal, honky_detune) is the instrument's at
            # its first strike in either -- not "when the register ran".
            import register as _REG
            # (a voice with no damper pedal -- the harpsichord -- frees
            # nothing at CC64, as its notes ignore it)
            _REG_CH[_rk] = dict(pc=type(props), props=props, pan=nt.pan, chan_vol=nt.chan_vol,
                                    table=nt.freq, strikes=[],
                                    pedal=((_pedal_spans_of(nt.ch, int(getattr(props, 'damper_top', 128)))
                                            if nt.ch in _PEDV_CH else _PED_CH.get(nt.ch, []))
                                           if getattr(props, 'damper_pedal', True) else []),
                                    # ...and the felt's residual on its free
                                    # strings, through the band (damper.py)
                                    damping=(_pedal_damping_of(nt.ch, int(getattr(props, 'damper_top', 128)))
                                             if nt.ch in _PEDV_CH and getattr(props, 'damper_pedal', True)
                                             else None),
                                    strings=_REG.Strings(type(props), nt.freq, nt.pan, nt.chan_vol, SR,
                                                         (string_partial, partial_decay,
                                                          unison_partial)))
        _sost = _SOST_HELD.get((nt.ch, nt.note, nt.on))
        em.register_open = dict(key=nt.note, on=nt.on, rows=(nt.row0, None), av=props.attack_volume,
                            held=max(nt.key_off, _sost) if _sost is not None else nt.key_off)
        # THE CHOIRS IT PLUCKS (tonelib string_choirs): the ranks drawn at
        # the key-down, each on its choir's string. Only their rows drive
        # the bridge -- an undrawn rank's are emitted gated shut -- and the
        # key's other choirs are free while it is down.
        _chs = getattr(props, 'string_choirs', None)
        if _chs and nt.organ and nt.organ_key in rankev_of:
            _ci = {c[0]: i for i, c in enumerate(_chs)}
            _drawn = [r[0] for r in props.stop_ranks
                      if next((v for t, v in reversed(rankev_of[nt.organ_key][r[0]]) if t <= nt.on), 0.0) >= 0.5]
            em.register_open['plucked'] = sorted({_ci[props.rank_choirs.get(k, k)] for k in _drawn})
            em.register_open['gr'] = [grow_of[(nt.organ_key, k)] for k in _drawn]
            # ...and each drawn rank's choir, by its gate row: which bridge
            # its partials drive the free strings through
            em.register_open['grc'] = {grow_of[(nt.organ_key, k)]: _ci[props.rank_choirs.get(k, k)] for k in _drawn}
        _REG_CH[_rk]['strikes'].append(em.register_open)


def _note_tremolo(em, props, _TREM_CH, ccs):
    """The channel's tremolo (tremolo_depth), set once."""
    if getattr(props, 'tremolo_depth', 0.0) and em.channel not in _TREM_CH:
        # CC92 IS THE DEPTH KNOB (T.WHEEL_CC: "Effects 2 Depth, formerly
        # Tremolo Depth"; it was CC1). On a Rhodes suitcase and a Wurlitzer the
        # modulation depth is the one panel control a player moves while
        # playing, so the wheel is where it belongs -- and these voices ship
        # amp_drive 0, so the CC1-to-drive path above never fires and the
        # wheel is not being asked to do two jobs at once.
        #
        # A file with no CC1 gets no modulation, which is the panel's own
        # default position and what every file in the corpus will see.
        _c1 = [v for t, cc, v in in_order(ccs.get(_GSX.part_of(em.channel), [])) if cc == T.WHEEL_CC['tremolo']]
        if getattr(props, 'tremolo_intrinsic', False):
            # AN INTRINSIC TREMOLO IS NOT A WHEEL EFFECT. GM 44 is called
            # Tremolo Strings: the stroke is the patch, so it is on at full
            # depth whatever CC1 says. Roland's SC-55 "Tremolo Str" is a
            # recording of a section bowing tremolo (its manual's instrument
            # table, p.66: one partial, no variation) -- the stroke is in
            # the sample and nothing turns it -- and its wheel is the pitch
            # vibrato every GS tone's is. So CC1 here is what it is on the
            # other bowed strings (the vibrato, a gesture: live's, not a
            # file's), and what live's panel says. It had scaled the depth
            # around full, which thinned a file's tremolo wherever it asked
            # for vibrato. A Rhodes is the other case and keeps the
            # behaviour below -- its panel default is off.
            _dep = float(props.tremolo_depth)
        else:
            _dep = float(props.tremolo_depth) * (_c1[0] / 127.0 if _c1 else 0.0)
        if _dep > 0.0:
            _TREM_CH[em.channel] = (float(props.tremolo_hz), _dep,
                            bool(getattr(props, 'tremolo_stereo', False)),
                            float(getattr(props, 'tremolo_scatter', 0.0)))


def _note_chorus_send(em, props, _CHORUS_CH, ccs):
    """The channel's chorus: the file's CC93 timeline, a GS chorus device, or
    the voice's own pedal (chorus_send), set once."""
    if em.channel not in _CHORUS_CH:
        _c93t = [(t, v) for t, cc, v in in_order(ccs.get(_GSX.part_of(em.channel), [])) if cc == 93]
        _c93 = [v for _, v in _c93t]
        if _c93 and len(set(_c93)) > 1 and max(_c93) > 0 and _GS_CHO and not MOOG_NEUTRAL:
            # ...AND ITS CC93 FOLLOWS THE SONG, as CC91 does (send_steps):
            # the share each row's onset finds, through the chorus pass's
            # own per-row share (chorus.expand's fourth)
            def _cshare(v, _l=_GS_CHO['dev']['level']):
                _ca = v / 127.0 * _l
                return _ca * _ca / (1.0 + _ca * _ca)
            _st = (np.array([int(round(t * SR)) for t, _ in _c93t], np.int64),
                   np.array([_cshare(v) for v in _c93], np.float64))
            _CHORUS_CH[em.channel] = (float(_st[1][0]), _GS_CHO['dev'], 'gs',
                                   lambda non, _st=_st: step_at(_st, non))
        elif _c93:
            if _c93[0] > 0 and _GS_CHO and not MOOG_NEUTRAL:
                # A SOUND CANVAS FILE'S CHORUS is its device (chorus.gs_copies).
                # The device ADDS its output, at send x level, to the dry;
                # here the share is that same power taken out of the dry
                # (a^2 / (1 + a^2)), the level held as CC93's is
                _ca = _c93[0] / 127.0 * _GS_CHO['dev']['level']
                _CHORUS_CH[em.channel] = (_ca * _ca / (1.0 + _ca * _ca), _GS_CHO['dev'], 'gs')
            elif _c93[0] > 0:
                _CHORUS_CH[em.channel] = (_c93[0] / 127.0, _CHR.offsets_for(props))
        elif getattr(props, 'chorus_send', None):
            # A VOICE THAT IS ITS INSTRUMENT THROUGH A CHORUS PEDAL (GS's
            # Chorus Gt): the pedal on by default, as the file's CC93 would
            # set it -- and a CC93 the file does send overrides it, 0 for off
            _CHORUS_CH[em.channel] = (float(props.chorus_send), _CHR.offsets_for(props))
        elif getattr(props, 'detuned_pair', None):
            # a DETUNED voice's own pair (chorus._pair): GS's Detuned EP
            # and Organ; a CC93 on the channel is a chorus instead
            _CHORUS_CH[em.channel] = (1.0, tuple(props.detuned_pair), 'pair')


def _note_moog(em, props, nt, A, _CBW, _CMXEV, _MF104, _MOOG_FT, _MOOG_KN, _MOOG_KROW, _MOOG_KVAR, _MOOG_MKI,
        _MOOG_MPC, _MOOG_MPI, _MOOG_MPK, _MOOG_MPKN, _MOOG_MPR, _SND_TL, _VB, _kn_moves, _mmgr, _sbias, _sctl,
        _snd_d, emit_partial, stops):
    """A MOOG VOICE: the note's oscillators, filter rows and keyboard tracking
    (moog.py); its partials emitted here. Returns stops (none: emitted)."""
    if getattr(props, 'moog', False):
        # A MOOG IS NOT A RANK. Its oscillators are its own partial sets,
        # every one tagged with this note's filter row, which carries the
        # contours the kernel evaluates in place of the envelope above --
        # so the envelope columns are neutral (a 1-sample fade, no decay)
        # and the release column only has to cover the release. The rows
        # it is emitted with are the same ones every voice uses: radiation,
        # the head, the room's images.
        import moog as _MG
        # GM's sound controllers are this instrument's knobs (moog.apply_gm),
        # both layers' alike
        _sd = em.sound_pending[2] if em.sound_pending else None
        # A LAYERED VOICE (moog.layers_of) is two Messengers on one channel:
        # the whole note again for each panel, each with its own rows, the
        # two summed. A live template stays ONE knob-neutral set, which
        # live stamps once per layer (live.py, Slab.stamp's layer).
        # ...AND THE CHANNEL's MESSENGER KNOBS at its onset (CC86's mode:
        # blockrender's msgr), on the first layer's panel -- the one Messenger
        _mko = {} if MOOG_NEUTRAL else dict(getattr(em, 'msgr_knobs', None) or {})

        def _panel(_l):
            _p0 = _MG.panel_of(props, layer=_l)
            if _l == 'a' and _mko:
                _p0 = dict(_p0)
                _p0.update(_mko)
            return _p0
        for _lay in (('a',) if MOOG_NEUTRAL else _MG.layers_of(props)):
            _pan = _MG.apply_gm(_panel(_lay), _sd)
            _knr = tuple(_MG.kn_row(_pan))
            _kkey = (nt.ch, _knr)
            if not MOOG_NEUTRAL and _mmgr is None and _kn_moves(nt.ch):
                # THE CHANNEL'S KNOBS OVER TIME: one row for every note of
                # this voice on it, its knobs as the channel's sound
                # controllers stand at each change (the note's own filter
                # of them, as at its onset: what the class grants, its bias)
                _kkey = (nt.ch, 'moves', nt.pc.__name__, _lay, tuple(sorted(_mko.items())) if _lay == 'a' else ())
                if _kkey not in _MOOG_KROW:
                    _kbase = _panel(_lay)

                    def _kn_at(_t):
                        _d = _snd_d(nt.ch, _t)
                        if _sbias:
                            _d = dict(_d)
                            for _bk, _bv in _sbias.items():
                                _d[_bk] = _d.get(_bk, 0.0) + _bv
                        _d = {_k: _v for _k, _v in _d.items() if _k in _sctl} if _sctl else {}
                        return tuple(_MG.kn_row(_MG.apply_gm(_kbase, _d)))
                    _kts = sorted({_et for _et, _q, _cc, _v in _SND_TL.get(nt.ch, ())}
                                  | {_et for _et, _v in _CMXEV['cutoff'].get(nt.ch, ())})
                    _MOOG_KROW[_kkey] = len(_MOOG_KN); _MOOG_KN.append(list(_kn_at(0.0)))
                    _MOOG_KVAR[_MOOG_KROW[_kkey]] = [(0, _kn_at(0.0))] + [
                        (int(_et * SR) // _MG.MG, _kn_at(_et)) for _et in _kts]
            if _kkey not in _MOOG_KROW:
                _MOOG_KROW[_kkey] = len(_MOOG_KN); _MOOG_KN.append(list(_knr))
            # A VALVE AFTER THE LADDER (the charang) hears the filter at its
            # sustain: baked into the partials here, before tubeamp.expand
            # runs on them, and taken back out by the kernel (FT slot 11).
            _pre = bool(getattr(props, 'amp_drive', 0.0))
            _body = getattr(props, 'moog_body', None)       # formants, after it
            em.moog_filter_row = len(_MOOG_FT)
            # THE MOD SECTION'S PITCH: the note's rows, if anything moves OSC 2
            _mpp = _MG.pitch_params(_pan)
            if _mpp is not None:
                _mj0, _mc, _mr = _MG.pitch_rows(_mpp, float(nt.non), float(nt.noff), float(nt.noff) + _MG.release_span(_pan) * SR + 4096.0,
                                                SR, _MG.MG)
                _MOOG_MPI.append([len(_MOOG_MPC), _mj0, len(_mc)])
                _MOOG_MPC.extend(_mc.tolist()); _MOOG_MPR.extend(_mr.tolist())
            else:
                _MOOG_MPI.append([0, 0, 1])
            # ...AND ITS SHAPE ROWS, if a shape moves (moog.shape_rows)
            _msf = _MG.shape_flags(_pan)
            if _msf:
                _mj0, _mn, _mst, _moff, _mdat = _MG.shape_rows(
                    _MG.shape_params(_pan), float(nt.non), float(nt.noff),
                    float(nt.noff) + _MG.release_span(_pan) * SR + 4096.0, SR, _MG.MG)
                _MOOG_MKI.append([_MOOG_MPKN[0], _mj0, _mn, _mst] + _moff)
                _MOOG_MPK.append(_mdat); _MOOG_MPKN[0] += len(_mdat)
            else:
                _MOOG_MKI.append([0, 0, 1, 0, -1, -1, -1])
            _MOOG_FT.append(_MG.ft_row(_pan, nt.f0, _MOOG_KROW[_kkey], _pre,
                                       (_MG.FT_PITCH if _mpp is not None else 0) | _msf))
            _mre = max(1.0, _MG.release_span(_pan) * SR)
            vb = props.voice_vibrato(nt.f0, 0)
            _VB[0], _VB[1], _VB[2] = vb if vb else (0.0, 5.5, 0.0)
            em.player = 0
            if MOOG_NEUTRAL:
                # every harmonic, unit weight, phase 0, at its NOMINAL frequency
                # (OSC 1 and 2 on the key, the SUB an octave under), over
                # Nyquist included: the slab weighs them, and zeroes those the
                # panel's octave and tuning put out of range.
                _mparts = [(_o, _k, _fn * _k, 1.0, 0.0)
                           for _o, _fn, _n in ((_MG.OSC1, nt.f0, _MG.OSC_HARMONICS),
                                               (_MG.OSC2, nt.f0, _MG.OSC_HARMONICS),
                                               (_MG.SUB, nt.f0 * 0.5, _MG.SUB_HARMONICS))
                           for _k in range(1, _n + 1)]
                _mparts += [(_MG.NOISE, _k + 1, float(_MG.NOISE_HZ[_k]), 1.0, 0.0)
                            for _k in range(len(_MG.NOISE_HZ))]
                _mparts.append((_MG.SELF, 1, nt.f0, 1.0, 0.0))    # at the key; the slab moves it
            else:
                _mparts = _MG.partials(_pan, nt.f0, min(_MG.FMAX_HZ, SR / 2.0))
            _cbw = (_CBW[0], _CBW[1])
            # THE MF-104M after it, if the panel has the pedal on: this note's
            # rows, room images and all, are what its repeats are copied from
            _mf0 = len(A['om'])
            _fmi = _MG.fm_index(_pan)
            _fm1 = (2 * math.pi * nt.f0 * _MG.osc_ratio(_pan, _MG.OSC1) / SR) if _fmi else 0.0
            _fmph = cmath.phase(_MG.osc_spectrum(_pan['osc1_wave'], 1)[0]) if _fmi else 0.0
            # THE UNISON (moog.unison: a supersaw's seven saws), each voice its
            # own detune, phase, drift and place; noise and the ladder's own
            # sine sound once, the centre voice's
            _uvs = None if MOOG_NEUTRAL else _MG.unison(getattr(props, 'moog_unison', None), nt.f0)
            _umid = min(range(len(_uvs)), key=lambda i: abs(_uvs[i][0] - 1.0)) if _uvs else 0
            _vb0 = (_VB[0], _VB[1], _VB[2])
            # ...FROM C where the engine has this voice (moog_spec), its
            # unison's voices drawn there as moog.unison draws them
            _mnat = (_moog_native(em, props, nt, ('a', 'b').index(_lay), _mre, _sd,
                                  _mko if _lay == 'a' else None)
                     if (NATIVE_TONE != 'off' and not MOOG_NEUTRAL) else None)
            if _mnat is not None and NATIVE_TONE == 'on':
                NATIVE_STATS[0] += 1
                _rows_into(A, _mnat[0])
                for _i, _pr in enumerate(em._QACC):
                    _pr[0], _pr[1] = float(_mnat[1][2 * _i]), float(_mnat[1][2 * _i + 1])
                em.azimuth = _mnat[2]
            _mrow0 = len(A['om'])
            for _osc, _k, _hf, _amp, _ph, _ur, _ug, _ul, _urr, _udr in (() if (_mnat is not None and NATIVE_TONE == 'on') else
                                                                         (
                    (_o, _k0, _h, _a, _p0 + (2.0 * math.pi * _uv[2] * _k0
                                             if _o in (_MG.OSC1, _MG.OSC2, _MG.SUB) else 0.0),
                     _uv[0], _uv[1], _uv[3], _uv[4], _uv[5])
                    for _o, _k0, _h, _a, _p0 in _mparts
                    for _ui, _uv in enumerate(_uvs or ((1.0, 1.0, 0.0, 1.0, 1.0, None),))
                    if not (_ui != _umid and _o in (_MG.NOISE, _MG.SELF)))):
                if _uvs:
                    # ...the voice's drift in the vibrato slot (the note's
                    # own vibrato where the voice has none)
                    _VB[0], _VB[1], _VB[2] = _udr if _udr else _vb0
                em.moog_key = _osc * 4096 + _k
                em.fm_omega, em.fm_phase = (_fm1, _fmph) if _osc == _MG.OSC2 else (0.0, 0.0)
                # a noise band: its wash bandwidth, NEGATIVE, is what makes the
                # kernel draw it as noise rather than as a tone (moog.NOISE)
                _nz = _osc == _MG.NOISE
                _CBW[0], _CBW[1] = (-_MG.NOISE_BW, 0.0) if _nz else _cbw
                # NOISE GETS NO IMAGES. A reflection of noise is more noise,
                # uncorrelated with the first -- nothing an ear can place --
                # and the images doubled the dearest partials there are (a
                # hash and a sine per sample). The tail still hears it.
                em.no_reflections = _nz
                # THE HEAD, THE RADIATION AND THE BODY AT THE KEY'S HARMONIC: where
                # live's knob-neutral template reads them (moog.weights), so the two
                # agree for a transposed oscillator too -- a fourth up was 8e-3
                # apart. The pitch, and the ladder before a valve, are the true one.
                _hn = (nt.f0 * _k if _osc in (_MG.OSC1, _MG.OSC2) else nt.f0 * 0.5 * _k if _osc == _MG.SUB
                       else nt.f0 if _osc == _MG.SELF else _hf)
                _gM = props.gain * _amp * props.radiation_gain(_hn)
                if _body is not None:
                    _gM *= float(_body(_hn))
                if _pre and not MOOG_NEUTRAL and _osc != _MG.SELF:
                    _gM *= float(_MG.sustain_gain(_pan, nt.f0, _hf))
                emit_partial(2 * math.pi * _hf * _ur / SR, _gM * _ug * _ul * props.hrtf_gain(_hn, nt.li),
                             _gM * _ug * _urr * props.hrtf_gain(_hn, nt.ri), _gM * _ug, _hn, nt.non, nt.noff, 1.0, _mre,
                             nt.chiff, 0.0, 0.0, 0.0, 1.0,
                             0.0 if _nz else nt.cv * props.chiff_harmonic_gain(_k),
                             nt.cc, nt.crl, nt.sjit, nt.csc, -1, 0, ph0=_ph)
            if _mnat is not None and NATIVE_TONE == 'check':
                _rows_check(A, _mrow0, _mnat[0], _mnat[1], _mnat[2], em, 'moog', nt)
            _CBW[0], _CBW[1] = _cbw
            # ...but not into a LIVE template (MOOG_NEUTRAL): live stamps its
            # own repeats, and a template carrying the file's would be echoed twice
            _mfst = None if MOOG_NEUTRAL else _MFD.settings(_pan)
            if _mfst is not None:
                _MF104.append((_mf0, len(A['om']), _mfst))
            em.no_reflections = False
            em.fm_omega = em.fm_phase = 0.0
            em.moog_key = 0
            em.moog_filter_row = -1
            _VB[0], _VB[1], _VB[2] = 0.0, 5.5, 0.0
        em.sound_pending = None      # its CC74/71 moved the ladder, not sound_shape
        stops = ()
    return stops


def _moog_native(em, props, nt, layer, mre, sd=None, over=None):
    """A Moog layer's partials from C (native/tone.c nv_moog_tone): (rows,
    qacc, azimuth), or None (Python plays them). The emitter as _note_moog
    leaves it before them: the note's filter row set, no key, no FM."""
    import native as _NV
    spec = _NV.moog_spec(type(props)) if _NV.kit_drum(type(props)) == 6 else None
    if spec is None or layer >= spec.n_layer:
        return None
    P = props
    if em.pos_x != getattr(P, 'position_x', 0.0):
        return None
    ready = _native_ready(em, P)
    if ready is None:
        return None
    d, snap = ready
    reflect = bool(em.REFLECT and P.reflection_order)
    if reflect:
        imgs, nsurf, surf, img, mir = P._images_for(em.pos_x * 1.0, P.radiation_distance * 1.0, em.pos_z * 1.0)
        if len(imgs) > 64:
            return None
    else:
        imgs, nsurf, surf, img, mir = [], np.zeros(1, np.int32), np.zeros(1, np.int32), np.zeros(3), np.zeros(3)
    t = _tone_in(em, P, nt, P.gain, 0.0, nt.sjit, reflect)
    cap = (32 + 1 + 64 + 64 + 32) * (1 + len(imgs)) * max(1, spec.L[layer].u_n) + 16
    rows = np.empty((cap, len(EMIT_COLS)))
    qacc = np.array([v for pr in em._QACC for v in pr], np.float64)
    az = ctypes.c_double(em.azimuth)
    lay = spec.L[layer]
    if over:
        # ...ITS CHANNEL's MESSENGER KNOBS (blockrender's msgr): the layer
        # built from its panel with them set (native.moog_layer_over)
        lay = _NV.moog_layer_over(type(props), layer, over)
        if lay is None:
            return None
    if sd:
        # ...ITS KNOBS AS GM's SOUND CONTROLLERS TURN THEM (moog.apply_gm): sd
        # as CC71-78's offsets, in T.SOUND_CC's order
        dd = np.ascontiguousarray([float(sd.get(T.SOUND_CC[c], 0.0)) for c in sorted(T.SOUND_CC)], np.float64)
        _lin = lay
        lay = _NV.MoogLayer()
        d.nv_moog_apply(ctypes.byref(_lin), dd.ctypes.data, ctypes.byref(lay))
    n = d.nv_moog_tone(ctypes.byref(snap), ctypes.byref(t), ctypes.byref(lay), float(em.moog_filter_row),
                       float(mre), len(imgs), nsurf.ctypes.data, surf.ctypes.data, img.ctypes.data,
                       mir.ctypes.data, rows.ctypes.data, cap, qacc.ctypes.data, ctypes.byref(az))
    if n < 0:
        return None
    return rows[:n], qacc, az.value


def _octave_interp(pts, f0):
    """(Hz, value) points read at f0, in octaves, flat past the ends."""
    lf = math.log(max(f0, 1.0))
    xs = [math.log(q[0]) for q in pts]
    return float(np.interp(lf, xs, [q[1] for q in pts]))


def _strike_reg(props, f0, sf0):
    """The knock's level across the register (dB): strike_noise_register_db's
    points where a class names them, else the octave law from A4."""
    pts = getattr(props, 'strike_noise_register_db', ()) or ()
    if pts:
        return _octave_interp(pts, f0)
    return getattr(props, 'strike_noise_octave_db', props.strike_noise_slope) * math.log2(max(sf0, 1.0) / 440.0)


def _strike_vel_power(props, f0):
    """The knock's own velocity law: strike_noise_vel_power_register's points
    (Hz, power) where a class names them, else strike_noise_vel_power."""
    pts = getattr(props, 'strike_noise_vel_power_register', ()) or ()
    if pts:
        return _octave_interp(pts, f0)
    return getattr(props, 'strike_noise_vel_power', 0.0) or 0.0


def _note_strike_noise(em, props, nt, _CBW, _VB, _pjit, emit_partial, random):
    """THE STRIKE'S NOISE (strike_noise_db): bursts -- flams, a crowd's claps
    and their hand pitches, a late hit, a tail -- as noise rows. Returns _pjit."""
    if NATIVE_TONE != 'off' and getattr(props, 'strike_noise_db', ()):
        got = _strike_native(em, props, nt)
        if got is not None:
            rows, qacc, az = got
            if NATIVE_TONE == 'on':
                NATIVE_STATS[0] += 1
                _rows_into(em.A, rows)
                for i, pr in enumerate(em._QACC):
                    pr[0], pr[1] = float(qacc[2 * i]), float(qacc[2 * i + 1])
                em.azimuth = az
                # ...the emitter as the Python leaves it after the knock
                em.no_reflections = False
                em.player = 0
                _VB[0], _VB[1], _VB[2] = 0.0, 5.5, 0.0
                return _pjit
            _row0 = len(em.A['om'])
            _r = _note_strike_noise_py(em, props, nt, _CBW, _VB, _pjit, emit_partial, random)
            _rows_check(em.A, _row0, rows, qacc, az, em, 'knock', nt)
            return _r
    return _note_strike_noise_py(em, props, nt, _CBW, _VB, _pjit, emit_partial, random)


def _note_strike_noise_py(em, props, nt, _CBW, _VB, _pjit, emit_partial, random):
    """_note_strike_noise's Python, for every knock the C does not play."""
    if getattr(props, 'strike_noise_db', ()):
        _ppk = None         # the people's hand pitches, if a crowd claps (below)
        # THE HAMMER'S STRIKE (tonelib.GrandPianoProperties.strike_noise_db):
        # the felt's impact, the key bottoming, the board knocked -- a thump
        # under the note and noise between its partials, dying in tens of
        # ms. Without it a piano's attack is its partials alone, which is a
        # pluck (Ben). Noise rows a third octave apart, one to a band, their
        # level (Hz, dB re the note's gain) shifted by strike_noise_slope dB
        # an octave from A4, falling strike_noise_dbs; no room images, as
        # any noise. Emitted beside the note's partials, not instead.
        _cbw = (_CBW[0], _CBW[1])
        _CBW[0], _CBW[1] = -0.25, 0.0
        em.no_reflections = True
        em.player = 0
        _VB[0], _VB[1], _VB[2] = 0.0, 5.5, 0.0
        _slr = math.log(10.0) / 20.0 * props.strike_noise_dbs
        # dB an octave from A4: strike_noise_octave_db where a class names
        # it (the harpsichord's pluck), else strike_noise_slope -- which on
        # SynthProperties also scales the CHIFF by attack_volume, a second
        # meaning a new voice need not inherit
        # ...read within strike_noise_span_hz where a class names one: a
        # slope fitted over a recorded compass is not extrapolated past it
        _sspan = getattr(props, 'strike_noise_span_hz', None)
        _sf0 = min(max(nt.f0, _sspan[0]), _sspan[1]) if _sspan else nt.f0
        _reg = _strike_reg(props, nt.f0, _sf0)
        _sfade = max(1.0, props.strike_noise_fade_s * SR)
        # ...and its length a class may lengthen (strike_noise_len_s): a
        # slower strike than the grand's is still heard at 0.25 s
        _slen = (getattr(props, 'strike_noise_len_s', None) or 0.25) * SR
        # ...and a GATE closes it with the note (gate_time: a gated snare, a
        # drum machine's pad), as an amplifier closing cuts all it passes:
        # the Electronic toms' strike had rung on at -40 to -50 dB past it
        if getattr(props, 'gate_time', None) and getattr(props, 'one_shot', False):
            _slen = min(_slen, max(1.0, nt.noff - nt.non))
        # ONE ROW A BAND, and gone by 0.25 s (62 dB down at its 250 dB/s):
        # two a band, held 0.5 s, took live's ten-note chord past its block
        # budget (99th percentile 2.71 ms of 2.67)
        # A FLAM (strike_flam > 1: an ensemble clap): that many strikes,
        # each at its own offset within strike_flam_s and its own level
        # within strike_flam_db under the loudest -- several hands not quite
        # together. Drawn from the note itself, so a render repeats.
        _bursts = [(0.0, 0.0)]
        _nfl = int(getattr(props, 'strike_flam', 0) or 0)
        # ...OR A CROWD (strike_flam_rate: bursts a second through the
        # whole held note -- an audience's claps), each at its own instant
        # and level within strike_flam_db
        _frate = getattr(props, 'strike_flam_rate', 0.0) or 0.0
        _fspan = props.strike_flam_s
        if _frate > 0.0:
            _fspan = max(0.0, (nt.noff - nt.non) / SR)
            _nfl = max(2, int(round(_frate * _fspan)))
        _fbal = None
        _fpk = None
        if _frate > 0.0 and getattr(props, 'strike_flam_record', False):
            # A RECORD'S CLICKS (tonelib.PhonoNoiseProperties): ONE timeline,
            # drawn second by second of the piece from a seed of that
            # second, so every note of the voice sounding at once meets the
            # same clicks at the same instants -- a speck in the groove is
            # one event under the stylus -- and each click its own place in
            # the BALANCE, the same for all of them: a note's left ear takes
            # cos theta, its right sin theta (power kept). Its levels the
            # draw's, not renormalised a note, so two parts agree.
            _a0, _a1 = nt.non / SR, nt.noff / SR
            _bursts, _fbal = [], []
            for _ct, _cl, _cb in _record_clicks(props, _a1):
                if _a0 <= _ct < _a1:
                    _bursts.append((_ct - _a0, _cl)); _fbal.append(_cb)
            if not _bursts:
                _bursts, _fbal = [(0.0, -200.0)], [0.25 * math.pi]
        elif getattr(props, 'strike_flam_times', None):
            # ...OR A MACHINE'S (strike_flam_times: (s, dB) a burst): a
            # drum machine's clap is one sample, its bursts where its
            # envelope generator put them, the same on every note
            _bursts = [(float(_fb[0]), float(_fb[1])) for _fb in props.strike_flam_times]
            # ...each in its own place in the balance, where it says (a
            # stereo clap: tonelib.RfxStereoClapProperties)
            if all(len(_fb) > 2 for _fb in props.strike_flam_times):
                _fbal = [float(_fb[2]) for _fb in props.strike_flam_times]
        elif getattr(props, 'strike_flam_people', None):
            # ...OR A FEW PEOPLE (strike_flam_people: (n, lowest and
            # highest claps a second, jitter, dB spread)): each clapping
            # at their own steady rate, from their own place in the
            # balance and at their own distance (level) -- coming in
            # raggedly within 0.2 s and each stopping at their own time in
            # the note's last third. Ben: "12 individuals in different
            # positions, clapping at different rates", where claps
            # scattered at a crowd's rate had read too frequent and too
            # broad. Drawn from the note, so a render repeats.
            _pn, _plo, _phi, _pjit, _pdb = props.strike_flam_people
            _prng = random.Random(int(round(nt.on * 1e6)) * 137 + nt.note * 11 + nt.ch)
            _pspan = max(0.0, (nt.noff - nt.non) / SR)
            # ...AND EACH PERSON'S HANDS (strike_flam_people_peak: lowest
            # and highest Hz, dB, Q): the air cupped between their palms
            # ringing at its own pitch on every clap (Repp 1987; single
            # claps measured: Q 7-12 at 1.2-2 kHz, 20-34 dB over the
            # clap's median) -- one colour for all had sounded as rain
            _ppk = getattr(props, 'strike_flam_people_peak', None)
            _bursts, _fbal, _fpk = [], [], []
            for _p in range(int(_pn)):
                _per = 1.0 / _prng.uniform(_plo, _phi)
                _plvl = -_prng.uniform(0.0, _pdb)
                _pang = _prng.uniform(0.08, 0.92) * 0.5 * math.pi
                _phz = _ppk[0] * (_ppk[1] / _ppk[0]) ** _prng.random() if _ppk else None
                _pt = _prng.uniform(0.0, 0.2)
                _pend = _pspan * _prng.uniform(0.67, 1.0)
                while _pt < _pend:
                    _bursts.append((_pt, _plvl + _prng.gauss(0.0, 1.0)))
                    _fbal.append(_pang)
                    _fpk.append(_phz)
                    _pt += _per * max(0.5, _prng.gauss(1.0, _pjit))
            if _bursts:
                _t0 = min(b[0] for b in _bursts); _l0 = max(b[1] for b in _bursts)
                _bursts = [(t - _t0, l - _l0) for t, l in _bursts]
            else:
                _bursts, _fbal, _fpk = [(0.0, 0.0)], [0.25 * math.pi], [None]
        elif _nfl > 1:
            _frng = random.Random(int(round(nt.on * 1e6)) * 131 + nt.note * 7 + nt.ch)
            _fexp = getattr(props, 'strike_flam_exp_db', 0.0) or 0.0
            if _fexp:
                # ...ITS LEVELS EXPONENTIAL in dB under the loudest (a reed's
                # crackle: each dB down ~1.6x as many), held within
                # strike_flam_db
                _bursts = [(_frng.uniform(0.0, _fspan),
                            -min(_frng.expovariate(1.0 / _fexp), props.strike_flam_db))
                           for _ in range(_nfl)]
            else:
                _bursts = [(_frng.uniform(0.0, _fspan), -_frng.uniform(0.0, props.strike_flam_db))
                           for _ in range(_nfl)]
            _t0 = min(b[0] for b in _bursts); _l0 = max(b[1] for b in _bursts)
            # ...the first at the onset (a crowd's first clap is the cue);
            # a reed's crackle (strike_flam_exp_db) keeps its draw's times,
            # not a click on every note's start
            if _fexp:
                _t0 = 0.0
            _bursts = [(t - _t0, l - _l0) for t, l in _bursts]
        # ...AND A LATE ONE (strike_noise_at: a surdo's hand), its table
        # moved strike_noise_cal_db
        _sat = (getattr(props, 'strike_noise_at', 0.0) or 0.0) * SR
        _scal = getattr(props, 'strike_noise_cal_db', 0.0) or 0.0
        # ...AND THE KNOCK GROWS FASTER THAN THE NOTE (strike_noise_vel_power):
        # its power as attack_volume ** (1 + this) where the note's is
        # attack_volume -- a soft blow's felt barely knocks
        _svp = _strike_vel_power(props, nt.f0)
        if _svp:
            _scal += _svp * 10.0 * math.log10(max(props.attack_volume, 1e-6))
        # ...AND A SLOWER TAIL under it (strike_noise_tail: dB re the
        # strike, its own dB/s): the table again, quieter and longer -- a
        # music box's pin snaps off the tooth and is gone in 5 ms, while
        # the comb's own buzz under it lasts tens
        _bal = [(1.0, 1.0)] * len(_bursts) if _fbal is None else \
            [(math.sqrt(2.0) * math.cos(_c), math.sqrt(2.0) * math.sin(_c)) for _c in _fbal]
        _pks = _fpk if _fpk is not None else [None] * len(_bursts)
        _bursts = [(b, d, _slr, g, k) for (b, d), g, k in zip(_bursts, _bal, _pks)]
        _stail = getattr(props, 'strike_noise_tail', None)
        if _stail:
            _bursts += [(b, d + _stail[0], math.log(10.0) / 20.0 * _stail[1], g, k) for b, d, _, g, k in _bursts]
        for _boff, _bdb, _slr, (_bgl, _bgr), _bpk in _bursts:
            _bon = nt.non + _sat + _boff * SR
            for _hf, _db in props.strike_noise_db:
                if _hf >= 0.45 * SR:
                    continue
                _gM = props.gain * 10.0 ** ((_db + _reg + _bdb + _scal) / 20.0)
                emit_partial(2 * math.pi * _hf / SR, _gM * props.hrtf_gain(_hf, nt.li) * _bgl,
                             _gM * props.hrtf_gain(_hf, nt.ri) * _bgr, _gM, _hf, _bon, _bon + _slen,
                             _sfade, 0.01 * SR, nt.chiff, _slr, 0.0, 0.0, 0.0, 0.0, nt.cc, nt.crl, 0.0, nt.csc, -1, 0)
            if _bpk:
                # ...the air between the palms RINGING: a decaying sine at
                # the person's pitch, _ppk[2] dB over the clap's colour
                # there, dying as its Q says (27.3 dB/s a hertz of width)
                _tab = props.strike_noise_db
                _cdb = float(np.interp(math.log(_bpk), [math.log(_r[0]) for _r in _tab],
                                       [_r[1] for _r in _tab]))
                _gM = props.gain * 10.0 ** ((_cdb + _ppk[2] + _reg + _bdb + _scal) / 20.0)
                _plr = math.log(10.0) / 20.0 * 27.29 * _bpk / _ppk[3]
                emit_partial(2 * math.pi * _bpk / SR, _gM * props.hrtf_gain(_bpk, nt.li) * _bgl,
                             _gM * props.hrtf_gain(_bpk, nt.ri) * _bgr, _gM, _bpk, _bon, _bon + _slen,
                             _sfade, 0.01 * SR, nt.chiff, _plr, 0.0, 0.0, 0.0, 0.0, nt.cc, nt.crl, 0.0, nt.csc, -1, 0)
        # ...AND MORE STRUCK THINGS THAN ONE (strike_noise_layers: (table,
        # rise s, dB/s, length s) each): an orchestra hit's bass drum, which
        # BLOOMS -- its boom peaks 50-100 ms in -- and its cymbal, which
        # rings on above the rest. One table has one rise and one fall; a
        # drum and a cymbal do not share them.
        for _ltab, _lrise, _ldbs, _llen in getattr(props, 'strike_noise_layers', ()):
            _lslr = math.log(10.0) / 20.0 * _ldbs
            # ...closed by a gate with the note, as the strike is
            if getattr(props, 'gate_time', None) and getattr(props, 'one_shot', False):
                _llen = min(_llen, max(1.0, nt.noff - nt.non) / SR)
            for _hf, _db in _ltab:
                if _hf >= 0.45 * SR:
                    continue
                _gM = props.gain * 10.0 ** ((_db + _reg) / 20.0)
                emit_partial(2 * math.pi * _hf / SR, _gM * props.hrtf_gain(_hf, nt.li),
                             _gM * props.hrtf_gain(_hf, nt.ri), _gM, _hf, nt.non, nt.non + _llen * SR,
                             max(1.0, _lrise * SR), 0.01 * SR, nt.chiff, _lslr, 0.0, 0.0, 0.0, 0.0,
                             nt.cc, nt.crl, 0.0, nt.csc, -1, 0)
        _CBW[0], _CBW[1] = _cbw
        em.no_reflections = False
    return _pjit


def _note_struck_layer(props, nt, emit_partial, random):
    """A STRUCK, PITCHED LAYER (struck_layer): another instrument struck with the
    note -- an orchestra hit's timpani on its root -- as its own modes."""
    if getattr(props, 'struck_layer', None):
        # A STRUCK, PITCHED LAYER (tonelib.SynthProperties.struck_layer):
        # another instrument struck with the note -- an orchestra hit's
        # TIMPANI on its root -- as that instrument's own modes (a kettle's
        # 1 : 1.488 : 1.963 ..., its measured levels), tuned to the note
        # moved by octaves into the drum's range, with its own rise and
        # fall. A rank cannot do it: a rank's partials sit on the
        # harmonic series whatever class lends them their levels.
        _scls, _sdb, _srise, _sdbs = props.struck_layer
        _lo, _hi = getattr(props, 'struck_layer_range', (73.42, 146.83))
        _ft = nt.f0
        while _ft >= _hi:
            _ft *= 0.5
        while _ft < _lo:
            _ft *= 2.0
        _sp = T.rank_spectrum(_scls)(_ft, nt.pan, 1.0, nt.chan_vol)
        _nm = len(getattr(_sp, 'mode_ratios', None) or ()) or 8
        _hv = [_sp.harmonic_volume(_m) for _m in range(1, _nm + 1)]
        _hmax = max(_hv) if _hv and max(_hv) > 0.0 else 1.0
        _sslr = math.log(10.0) / 20.0 * _sdbs
        _srng = random.Random(int(round(nt.on * 1e6)) * 149 + nt.note * 13 + nt.ch)
        for _m, _h in enumerate(_hv, 1):
            _hf = _ft * _sp.mode_ratio(_m)
            if _h <= 0.0 or _hf >= 0.45 * SR:
                continue
            _gM = props.gain * 10.0 ** (_sdb / 20.0) * _h / _hmax
            emit_partial(2 * math.pi * _hf / SR, _gM * props.hrtf_gain(_hf, nt.li),
                         _gM * props.hrtf_gain(_hf, nt.ri), _gM, _hf, nt.non, nt.non + 1.5 * SR,
                         max(1.0, _srise * SR), nt.rel, 0.0, _sslr, 0.0, 0.0, 0.0, 0.0,
                         nt.cc, nt.crl, 0.0, nt.csc, -1, 0, ph0=_srng.random() * 2.0 * math.pi)


def _note_ring(em, props, nt, A, _RING, _VB, emit_partial, random):
    """THE OTHER TINES (ring_db): fixed frequencies, the instrument's own, rung
    through the bridge by every pluck, each dying at its own rate."""
    if getattr(props, 'ring_db', ()):
        # THE OTHER TINES (tonelib.SynthProperties.ring_db): fixed
        # frequencies, the instrument's own, rung through the bridge by
        # every pluck -- sines, each dying at its own rate. A row on one of
        # this note's own modes is the plucked tine itself: skipped. No
        # damper lifts them: they ring 4 s (76 dB at the slowest, 19 dB/s).
        _own = [nt.f0 * r for r in (props.mode_ratios or (1.0, 2.0))] + [2.0 * nt.f0]
        em.player = 0
        _VB[0], _VB[1], _VB[2] = 0.0, 5.5, 0.0
        # their phases from the note, not the render's seeded stream, which
        # every later note's jitter draws from
        _rrng = random.Random(int(round(nt.on * 1e6)) * 137 + nt.note * 11 + nt.ch)
        # ...AND OFF THE WHEEL: another string, a tine, a drumhead does not
        # move when the played string is bent (no bend row; the fader's
        # still) -- the banjo's G3 string was following a semitone's bend
        _r0, _bkeep = len(A['om']), em.bend_row
        em.bend_row = -1
        em.ring_rows = True
        _rvp = (getattr(props, 'ring_vel_power', 0.0) or 0.0) * 10.0 * math.log10(max(props.attack_volume, 1e-6))
        _rreg = 0.0
        _rpts = getattr(props, 'ring_register_db', ()) or ()
        if _rpts:
            _lf = math.log(nt.f0)
            _rreg = float(np.interp(_lf, [math.log(_q[0]) for _q in _rpts], [_q[1] for _q in _rpts]))
        for _rrow in props.ring_db:
            _hf, _db, _dps = _rrow[0], _rrow[1] + _rreg, _rrow[2]
            # ...a row's own velocity law (a 4th number), else the class's
            _rvp = (_rrow[3] if len(_rrow) > 3 else (getattr(props, 'ring_vel_power', 0.0) or 0.0)) \
                * 10.0 * math.log10(max(props.attack_volume, 1e-6))
            # ...TUNED AS THE NOTES ARE: a row is the nearest key and its
            # offset from 12-TET at A440 (none for the koto's strings, the
            # measured tines' own for the kalimba), so the other strings
            # sit in the tuning the music is played in -- the key's
            # frequency in the table in force at this note's onset
            _rk = int(round(69.0 + 12.0 * math.log2(_hf / 440.0)))
            if _rk in nt.freq and getattr(props, 'ring_tuned', True):
                _hf = nt.freq[_rk] * _hf / (440.0 * 2.0 ** ((_rk - 69.0) / 12.0))
            if _hf >= 0.45 * SR or any(abs(_hf / _q - 1.0) < props.ring_skip for _q in _own):
                continue
            _gM = props.gain * 10.0 ** ((_db + _rvp) / 20.0)
            emit_partial(2 * math.pi * _hf / SR, _gM * props.hrtf_gain(_hf, nt.li),
                         _gM * props.hrtf_gain(_hf, nt.ri), _gM, _hf, nt.non, max(nt.noff, nt.non + 4.0 * SR),
                         nt.fade, nt.rel, nt.chiff, math.log(10.0) / 20.0 * _dps, 0.0, 0.0, 0.0, 0.0,
                         nt.cc, nt.crl, 0.0, nt.csc, -1, 0, ph0=_rrng.random() * 2.0 * math.pi)
        em.bend_row = _bkeep
        em.ring_rows = False
        if len(A['om']) > _r0:
            _RING.append((_r0, len(A['om'])))


def _note_breath_noise(em, props, nt, _CBW, _VB, _slurred, bbrow_of, emit_partial):
    """THE BREATH (breath_noise_db): the jet's own noise held for the note, in
    its own colour, riding the breath's row where the part breathes."""
    if getattr(props, 'breath_noise_db', ()):
        # THE BREATH (tonelib.SynthProperties.breath_noise_db): the jet's
        # own noise, held for the note -- the strike's rows, but sustained
        # and released with the note. Its colour is its own table (a
        # recorder's peaks near 1.3 kHz whatever the note), not skirts on
        # the partials, which put it where the partials are.
        _cbw = (_CBW[0], _CBW[1])
        _CBW[0], _CBW[1] = -0.25, 0.0
        em.no_reflections = True
        em.player = 0
        _VB[0], _VB[1], _VB[2] = 0.0, 5.5, 0.0
        _bfade = max(1.0, props.breath_noise_fade_s * SR)
        # ...and on a SLUR the player never stopped blowing: where the voice
        # says so (breath_noise_slur), the breath takes the legato attack,
        # not its swell from silence
        if _slurred and getattr(props, 'breath_noise_slur', False):
            _bfade = max(1.0, T.slur_attack(props.breath_noise_fade_s, props) * SR)
        # ...wavering on its own gate row (breath_noise_wobble_db), if the
        # channel has one
        _bkeep = em.bend_row
        if nt.ch in bbrow_of and props.breath_noise_wobble_db > 0.0:
            em.bend_row = bbrow_of[nt.ch][1]
        # EACH BAND breath_noise_rows ROWS, spread across it: one noise row
        # keeps its level as it turns, smoother than noise (an ocean drum's
        # hiss read kurtosis 2.5 on one, the takes 3.0); a few summed are not
        _k = int(getattr(props, 'breath_noise_rows', 1))
        for _hf, _db in [(_bf * 2.0 ** ((_j - 0.5 * (_k - 1)) / (3.0 * _k)), _bd - 10.0 * math.log10(_k))
                         for _bf, _bd in props.breath_noise_at(nt.f0) for _j in range(_k)]:
            if _hf >= 0.45 * SR:
                continue
            _gM = props.gain * 10.0 ** (_db / 20.0)
            emit_partial(2 * math.pi * _hf / SR, _gM * props.hrtf_gain(_hf, nt.li),
                         _gM * props.hrtf_gain(_hf, nt.ri), _gM, _hf, nt.non, nt.noff,
                         _bfade, nt.rel, nt.chiff, 0.0, 0.0, 0.0, 1.0, 0.0, nt.cc, nt.crl, 0.0, nt.csc, -1, 0)
        em.bend_row = _bkeep
        _CBW[0], _CBW[1] = _cbw
        em.no_reflections = False


def _note_grains(em, props, nt, A, _CBW, _GL, _GRAIN_ROWS, _VB, bbrow_of, emit_partial, random):
    """GRAINS (grains): sparse damped sines at Poisson instants through the held
    note -- an ocean drum's beads -- each its own pitch and level."""
    if getattr(props, 'grains', ()):
        _hf = None          # each grain's pitch, drawn before it is used
        # GRAINS (tonelib.SynthProperties.grains): sparse damped sines at
        # Poisson instants through the held note -- an ocean drum's beads
        # landing on the head (the drips) and on each other (the ticks).
        # Drawn from the note, so a render repeats; on the breath noise's
        # swell (the beads run as the frame tilts); no room images.
        _cbw = (_CBW[0], _CBW[1])
        _CBW[0], _CBW[1] = 0.0, 0.0
        em.no_reflections = True
        em.player = 0
        _VB[0], _VB[1], _VB[2] = 0.0, 5.5, 0.0
        _bkeep = em.bend_row
        if nt.ch in bbrow_of and props.breath_noise_wobble_db > 0.0:
            em.bend_row = bbrow_of[nt.ch][1]
        _grng = random.Random(int(round(nt.on * 1e6)) * 139 + nt.note * 13 + nt.ch)
        _glkeep = (_GL[0], _GL[1], _GL[2])
        _gr0 = len(A['om'])
        for _row in props.grains:
            _lo, _hi, _rate, _db, _dsc, _dps = _row[:6]
            # ...and a GLIDE where the row carries one (a bubble's ring
            # rising as it nears the surface): it starts at _rise times its
            # pitch and settles onto it in _gtau -- the note glide's own
            # term, each grain its own. Six-field rows (the ocean drum's
            # beads) emit exactly as before.
            if len(_row) > 6:
                _rise, _gtau = _row[6], _row[7]
                _GL[0], _GL[1], _GL[2] = 1.0 / _rise - 1.0, _gtau, _gtau * T.PORTA_SETTLE_TAUS
            # ...ON A CLOCK where the rate is NEGATIVE: one every -1/rate s from
            # the onset, each 7% rms off it (a machine gun's cyclic rate,
            # 4.9 ms on its 69). Poisson rows draw as before
            _per = -1.0 / _rate if _rate < 0.0 else 0.0
            _t = nt.non if _per else nt.non + _grng.expovariate(_rate) * SR
            _glr = math.log(10.0) / 20.0 * _dps
            # ...and a CLUSTER where the row carries a ninth field: that many
            # sines at one instant, each its own pitch across the band, at
            # 1/sqrt(n) -- with random phases a broadband CLICK, as a drop's
            # impact is (a rain drop reads +6 to +11 dB over its hiss in every
            # octave from 500 Hz to 16 kHz). One a grain otherwise, as before.
            _ncl = int(_row[8]) if len(_row) > 8 else 1
            _gcl = 1.0 / math.sqrt(_ncl)
            while _t < nt.noff:
                if _ncl == 1:
                    # the draws in their old order: pitch, then level
                    _hf = _lo * (_hi / _lo) ** _grng.random()
                    _gM0 = props.gain * 10.0 ** ((_db - _grng.uniform(0.0, _dsc)) / 20.0)
                else:
                    _gM0 = props.gain * 10.0 ** ((_db - _grng.uniform(0.0, _dsc)) / 20.0) * _gcl
                for _k in range(_ncl):
                    if _ncl > 1:
                        _hf = _lo * (_hi / _lo) ** _grng.random()
                    _gM = _gM0
                    if _hf < 0.45 * SR:
                        emit_partial(2 * math.pi * _hf / SR, _gM * props.hrtf_gain(_hf, nt.li),
                                     _gM * props.hrtf_gain(_hf, nt.ri), _gM, _hf, _t, _t + 0.1 * SR,
                                     8.0, 0.005 * SR, nt.chiff, _glr, 0.0, 0.0, 0.0, 0.0, nt.cc, nt.crl, 0.0, nt.csc,
                                     -1, 0, ph0=_grng.random() * 2.0 * math.pi)
                _t += (max(0.2 * _per, _grng.gauss(_per, 0.07 * _per)) if _per
                       else _grng.expovariate(_rate)) * SR
            _GL[0], _GL[1], _GL[2] = _glkeep
        _GRAIN_ROWS.append((_gr0, len(A['om'])))
        em.bend_row = _bkeep
        _CBW[0], _CBW[1] = _cbw
        em.no_reflections = False


def _note_shake_noise(em, props, nt, _CBW, _VB, _held, emit_partial, stops):
    """A SHAKE AS SHAPED NOISE (shake_noise): its spectrum as noise bands,
    swelling in and dying away. Returns stops (none: emitted)."""
    if getattr(props, 'shake_noise', False):
        # A SHAKE AS SHAPED NOISE (tonelib.ShakenNoiseProperties): its
        # spectrum as noise bands (a negative wash bandwidth, the kernel's
        # noise row), each band twice -- the shake, swelling in over rise_s
        # and held for shake_frac of the note, then the settle, falling
        # settle_db over settle_s. The settle fades in over the shake's
        # last _xf while the shake fades out over the first half of it, so
        # the two (uncorrelated: their onsets seed them) meet at no more
        # than +1 dB rather than dipping 3. No room images, as any noise.
        _shk = max(props.shake_min_s, _held * props.shake_frac)
        _xf = min(props.shake_xfade_s, 0.5 * _shk)
        _rise = max(1e-4, min(props.rise_s, _shk - _xf)) * SR
        _slr = math.log(10.0) / 20.0 * props.settle_db / props.settle_s
        _sgain = math.exp(_slr * _xf)       # the settle's own fall over its fade, given back
        _son = nt.non + (_shk - _xf) * SR
        _cbw = (_CBW[0], _CBW[1])
        _CBW[0], _CBW[1] = -props.noise_rel, 0.0
        em.no_reflections = True
        em.player = 0
        _VB[0], _VB[1], _VB[2] = 0.0, 5.5, 0.0
        # EACH BAND SEVERAL ROWS, spread across it: a noise row turns its
        # phase but keeps its level, so one a band is smoother than noise
        # (kurtosis 2.5 where the takes read 3.0); a few summed are not
        _k = int(props.noise_rows)
        _rows = [(_bf * 2.0 ** ((_j - 0.5 * (_k - 1)) / (3.0 * _k)), _db - 10.0 * math.log10(_k))
                 for _bf, _db in props.noise_bands for _j in range(_k)]
        for _hf, _db in _rows:
            if _hf >= 0.45 * SR:
                continue
            _gM = props.gain * 10.0 ** (_db / 20.0) * props.radiation_gain(_hf)
            _gl, _gr = props.hrtf_gain(_hf, nt.li), props.hrtf_gain(_hf, nt.ri)
            _om = 2 * math.pi * _hf / SR
            emit_partial(_om, _gM * _gl, _gM * _gr, _gM, _hf, nt.non, nt.non + (_shk - 0.5 * _xf) * SR,
                         _rise, _xf * SR, nt.chiff, 0.0, 0.0, 0.0, 1.0, 0.0, nt.cc, nt.crl, 0.0, nt.csc, -1, 0)
            _g2 = _gM * _sgain
            emit_partial(_om, _g2 * _gl, _g2 * _gr, _g2, _hf, _son,
                         _son + (_xf + 4.0 * props.settle_s) * SR, _xf * SR, 0.02 * SR, nt.chiff,
                         _slr, 0.0, 0.0, 0.0, 0.0, nt.cc, nt.crl, 0.0, nt.csc, -1, 0)
        _CBW[0], _CBW[1] = _cbw
        em.no_reflections = False
        stops = ()
    return stops


def _note_noise_events(em, props, nt, _CBW, _VB, emit_partial):
    """TIMED NOISE BANDS (noise_events): each (Hz, dB, start, end) a noise band
    over its own span of the note -- the heartbeat's blood flow."""
    if getattr(props, 'noise_events', ()):
        # TIMED NOISE BANDS (tonelib.SfxHeartbeatProperties' blood flow):
        # each (Hz, dB, start s, end s) a noise band sounding over its own
        # span of the note, ramped in and out over noise_event_ramp_s --
        # a spectrum whose top follows a curve, built from the bands it
        # reaches. Beside the class's partials, not in place of them. As
        # the shake's rows: several a band, no room images.
        _cbw = (_CBW[0], _CBW[1])
        _CBW[0], _CBW[1] = -props.noise_rel, 0.0
        em.no_reflections = True
        em.player = 0
        _vbk = (_VB[0], _VB[1], _VB[2])
        _VB[0], _VB[1], _VB[2] = 0.0, 5.5, 0.0
        _k = int(props.noise_rows)
        _rmp = props.noise_event_ramp_s * SR
        for _bf, _db, _t0, _t1 in props.noise_events:
            for _j in range(_k):
                _hf = _bf * 2.0 ** ((_j - 0.5 * (_k - 1)) / (3.0 * _k))
                if _hf >= 0.45 * SR:
                    continue
                _gM = props.gain * 10.0 ** ((_db - 10.0 * math.log10(_k)) / 20.0) * props.radiation_gain(_hf)
                _gl, _gr = props.hrtf_gain(_hf, nt.li), props.hrtf_gain(_hf, nt.ri)
                emit_partial(2 * math.pi * _hf / SR, _gM * _gl, _gM * _gr, _gM, _hf, nt.non + _t0 * SR,
                             nt.non + _t1 * SR, _rmp, _rmp, nt.chiff, 0.0, 0.0, 0.0, 1.0, 0.0, nt.cc, nt.crl, 0.0,
                             nt.csc, -1, 0)
        _CBW[0], _CBW[1] = _cbw
        _VB[0], _VB[1], _VB[2] = _vbk
        em.no_reflections = False


def _note_pulse(em, props, nt, _VB, emit_partial, stops):
    """A PRESSURE PULSE (pulse: the gunshot's N-wave): one period of a Fourier
    series, every partial under one gate. Returns stops (none: emitted)."""
    if getattr(props, 'pulse', False):
        # A PRESSURE PULSE (the gunshot's N-wave, tonelib.pulse_series): a
        # waveform written as one period of a Fourier series, every
        # partial under ONE gate. The kernel evaluates a gate at block
        # edges and ramps between them, so the gate is opened a full two
        # blocks before the pulse and shut a block after it, and the
        # period is long enough that the next pulse falls after it has
        # shut. Where it ramps, the series sums to zero -- so the ramps
        # multiply nothing, and the pulse is the waveform exactly. The
        # onset is moved earlier by the lead, so the pulse lands on the
        # note (live: the lead is two of its own short blocks, 5 ms).
        _T = props.pulse_length(nt.f0)
        _lead = 2.0 * BLK
        _rel = 0.002 * SR
        _gate = _lead + _T * SR + BLK
        _per = (_gate + _rel + BLK + 0.002 * SR) / SR
        _pnon = max(0.0, nt.non - _lead)
        # ...AND A NOTE INSIDE THE FIRST TWO BLOCKS keeps its time: the
        # gate cannot open before the render does, so the pulse sits
        # NON into the series rather than a full lead -- where it had
        # landed up to two blocks late (23 ms at the file's 512, 5 ms at
        # live's 128) behind its own blast. Its first block's ramp then
        # touches the pulse; a later note is as before
        _t0 = _lead if nt.non >= _lead else nt.non
        em.player = 0
        _VB[0], _VB[1], _VB[2] = 0.0, 5.5, 0.0
        for _hf, _amp, _ph in T.pulse_series(_T, _t0 / SR, _per, props.pulse_fmax,
                                             props.pulse_taper):
            _gM = props.gain * _amp * props.radiation_gain(_hf)
            emit_partial(2 * math.pi * _hf / SR, _gM * props.hrtf_gain(_hf, nt.li),
                         _gM * props.hrtf_gain(_hf, nt.ri), _gM, _hf, _pnon, _pnon + _gate,
                         1.0, _rel, nt.chiff, 0.0, 0.0, 0.0, 1.0, 0.0,
                         nt.cc, nt.crl, 0.0, nt.csc, -1, 0, ph0=_ph)
        stops = ()
    return stops


# THE TONE IN C (native/tone.c, native.py): a note whose tone is the plain
# one-stop path -- a voice native.py supports, and none of _note_stops' or
# emit_partial's extras in play -- has its rows made in C, bit for bit the
# Python's. TUNING_NATIVE_TONE: 'on' (the default) plays it there, 'check'
# plays it in Python and compares the C's rows (NATIVE_STATS), 'off' never.
NATIVE_TONE = os.environ.get('TUNING_NATIVE_TONE', 'on')
NATIVE_STATS = [0, 0, 0, 0]      # notes played native, notes checked, checks that differed, rows compared
# the columns emit_partial writes, in its order
EMIT_COLS = ("om", "p0", "p0R", "aL", "aR", "aM", "mch", "px", "pz", "az", "dr", "nf", "non", "noff",
             "fa", "re", "ch", "logr", "logrA", "aft", "sus", "cv", "cc", "crl", "sj", "csc", "cbw",
             "tbav", "tau", "tcut", "gb", "gt", "gc", "vd", "vr", "vp", "vdl", "delL", "delR", "gr",
             "cr", "br", "pl", "fx", "mk", "rdl", "fmw", "nfr", "fmp", "fmpR")
_TC_DTYPE = {'f': np.float32, 'd': np.float64, 'i': np.int32}


VOICE_STATS = [0, 0, 0]     # voices built in C, snapshots checked against them, that differed


def _voice_native_begin(cls):
    """Before a voice is constructed: the global random stream ('check'), or
    True ('on'), where native/voice.c builds this class; else None."""
    if NATIVE_TONE == 'off':
        return None
    import native as _NV
    if _NV.lib() is None or not _NV.init_supported(cls):
        return None
    return _NV.random_state()


def _voice_native(props, cls, f0, pan, av, cv, eff, st, nt, seat=0.0, sung=None):
    """The voice as native/voice.c builds it (its VoiceSnap), beside props;
    in 'check', what the note setup reads of props and the random stream
    after it compared with the C's."""
    import native as _NV
    import random as _rnd
    got = _NV.voice(cls, f0, pan, av, cv, eff, state=st if NATIVE_TONE == 'check' else None, seat=seat,
                    rnd=getattr(props, 'rnd_draws', None), sung=sung)
    if got is None:
        return None
    VOICE_STATS[0] += 1
    if NATIVE_TONE == 'check':
        s, o = got
        P = props
        bad = [f for f, py in (('pitch_jitter', P.pitch_jitter), ('attack_jitter', P.attack_jitter),
                              ('pan_angle', P.pan_angle), ('left_incidence', P.left_incidence),
                              ('right_incidence', P.right_incidence), ('left_hrtf_delay', P.left_hrtf_delay),
                              ('right_hrtf_delay', P.right_hrtf_delay), ('tension_bend', P.tension_bend),
                              ('inharmonicity_coefficient', P.inharmonicity_coefficient),
                              ('attack_time', P.attack_time if P.attack_time is not None
                               else P.chiff_max_valve_time), ('chiff_volume', P.chiff_volume),
                              ('sustain_jitter', P.sustain_jitter))
               if getattr(o, f) != py]
        if list(_rnd.getstate()[1]) != list(st.mt) + [st.i]:
            bad.append('stream')
        if P.inharmonicity_dynamic and o.B != P.inharmonicity_coefficient_for_frequency(f0):
            bad.append('B')
        _voice_report(bad, nt)
    return got[0]


def _voice_check(snap, py, nt):
    """'check': the C's VoiceSnap against native.snapshot of the Python voice."""
    import native as _NV
    if py is None:
        return _voice_report(['unsupported'], nt)
    bad = []
    for f, _ in _NV.VoiceSnap._fields_:
        a, b = getattr(py, f), getattr(snap, f)
        if not isinstance(a, (int, float)):
            # (a 2-D field's rows flattened: ctypes rows compare by identity)
            flat = lambda x: [v for r in x for v in (r if not isinstance(r, (int, float)) else (r,))]  # noqa: E731
            a, b = flat(a), flat(b)
        if a != b:
            bad.append(f)
    _voice_report(bad, nt)


def _voice_report(bad, nt):
    VOICE_STATS[1] += 1
    if bad:
        VOICE_STATS[2] += 1
        if VOICE_STATS[2] <= 5:
            print("  native voice DIFFERS%s: %s" % (
                '' if nt is None else ' (ch %d note %d at %.3f s)' % (nt.ch, nt.note, nt.on), ', '.join(bad)))


def _native_ready(em, props, reverse_ok=False, radius_ok=False, piston_ok=False):
    """(library, the voice's VoiceSnap) where the C can emit this voice's rows
    as emit_partial would -- a supported voice, and none of the emitter's
    extras in play (reverse, gong fold, hammer-on, compressor, late copy,
    ring rows, GS EQ, the source moved out, a piston's directivity) -- else None."""
    import native as _NV
    d = _NV.lib()
    P = props
    if d is None or (getattr(P, 'directivity_radius', 0.0) > 0.0 and not piston_ok):
        return None
    if ((em.reverse is not None and not reverse_ok) or em.fold is not None or em.fold_in or em.hammer_on > 0.0
            or em._EFXN[0] is not None or em.late_copy or em.ring_rows or (em.radius is not None and not radius_ok)):
        return None
    _part = (int(em.channel) % _GSX.VIRT) % _GSX.TONE_SEG
    if (_GS_EQ and _part not in _GS_EQ['off']) or em._src_dist(_part, P) != 1.0:
        return None
    snap = getattr(em, 'nsnap', None)
    if snap is not None and getattr(em, 'props', None) is not P:
        snap = None
    if snap is not None:
        snap.soft_pedal_down = int(bool(T.soft_pedal_down))
        if NATIVE_TONE == 'check':
            _voice_check(snap, _NV.snapshot(P), nt=None)
            snap = None
    if snap is None:
        snap = _NV.snapshot(P)
    return None if snap is None else (d, snap)


def _tone_in(em, props, nt, gain, rank_B, sjit_n, reflect):
    """native.ToneIn: the note and the emitter's state for it, now."""
    import native as _NV
    P = props
    t = _NV.ToneIn()
    t.f0, t.B, t.gain = nt.f0, rank_B, gain
    t.dur = nt.off - nt.on
    t.non, t.noff, t.fade, t.rel, t.chiff = nt.non, nt.noff, nt.fade, nt.rel, nt.chiff
    t.cv, t.cc, t.crl, t.sjit, t.csc = nt.cv, nt.cc, nt.crl, sjit_n, nt.csc
    t.li, t.ri, t.sustain_level = nt.li, nt.ri, P.sustain_level
    t.gr, t.cr, t.sr = -1, 0, SR
    t.jitter_scale, t.nyq_om, t.transposed, t.reflect = (em.jitter_scale, em._NYQ_OM, int(bool(em.transposed)),
                                                         int(reflect))
    t.dl, t.dr, t.pos_x0, t.pos_x_props, t.pos_z = (em._DL[0], em._DL[1], em.pos_x, getattr(P, 'position_x', 0.0),
                                                    em.pos_z)
    t.channel = em.channel
    t.hammer_on = em.hammer_on
    t.cbw0, t.cbw1 = em._CBW[0], em._CBW[1]
    t.tb[:] = list(em._TB)
    t.gl[:] = list(em._GL)
    t.sv[:] = list(em._SV)
    t.sound_vib_depth_cents, t.vibrato_delay = T.SOUND_VIB_DEPTH_CENTS, em.vibrato_delay
    t.br = em.bend_row if (em.bend_row >= 0 or em.fader_row < 0) else em.fader_row
    t.fx, t.mk, t.fm_omega, t.fm_phase = em.moog_filter_row, em.moog_key, em.fm_omega, em.fm_phase
    t.listener_distance, t.head_radius = P.listener_distance, P.head_radius
    t.pan_angle = getattr(P, 'pan_angle', 0.0)
    t.room_bands[:] = list(em.ROOM_BANDS)
    t.planes[:] = _NV.room_walls(P)         # (a section's players' images)
    t.order = int(P.reflection_order)
    return t


def _tone_native(em, props, nt, stops, onsets, seats, mls, _als, _hx, _hperc, _pjit, _sir, sjit_n, rank_B):
    """The note's tone from C: (rows, transverse, qacc, azimuth, gain), or
    None where anything in play is not ported (Python plays it)."""
    if len(stops) != 1:
        return None
    key, ratio, gain, *rest = stops[0]
    if rest or ratio != 1.0 or nt.organ or _sir is not None or mls > 0.0:
        return None
    import native as _NV
    if (seats or onsets) and not _NV.harmonic_voice(type(props)):
        return None                         # (a section's players: a bowed string's alone)
    if _als is not None or _hx is not None or _hperc or _pjit or getattr(em, 'hbox', None) is not None:
        return None
    P = props
    if (getattr(P, 'bloom_seconds', 0.0) > 0.0
            or getattr(P, 'speech_harmonic_exp', 0.0) or getattr(P, 'speech_harmonic_exp_per_octave', 0.0)
            or hasattr(P, 'pre_pluck_s') or hasattr(P, 'feedback_harmonic')
            or getattr(P, 'wind_skirt_always', False) or getattr(P, 'unison_spans_part', False)
            or getattr(P, 'unison_drop_late', False) or getattr(P, 'strike_phase_spread', 0.0) > 0.0
            or getattr(P, 'mode_phase', None) is not None or getattr(P, 'partial_phase_spread', 0.0) > 0.0
            or getattr(P, 'stroke_scatter', False) or getattr(P, 'string_choirs', None)
            or getattr(P, 'unison_shares_phase', False)
            or isinstance(P, T.SfxThroatProperties)):       # (a pulse's own: the engine's note alone)
        return None
    if T.choir_of(P, key) or T.rank_detune_cents(P, key, nt.note):
        return None
    if em.pos_x != getattr(P, 'position_x', 0.0):
        return None
    ready = _native_ready(em, P)
    if ready is None:
        return None
    d, snap = ready
    reflect = bool(em.REFLECT and not em.no_reflections and P.reflection_order)
    if reflect:
        imgs, nsurf, surf, img, mir = P._images_for(em.pos_x * 1.0, P.radiation_distance * 1.0, em.pos_z * 1.0)
        if len(imgs) > 64:
            return None
    else:
        imgs, nsurf, surf, img, mir = [], np.zeros(1, np.int32), np.zeros(1, np.int32), np.zeros(3), np.zeros(3)
    t = _tone_in(em, P, nt, gain, rank_B, sjit_n, reflect)
    # (5 a partial: its row -- three under a single string's modes -- a skirt, a late copy)
    cap = (P.max_harmonic + 1) * 5 * max(1, getattr(P, 'section_players', 1)) * (1 + len(imgs)) + 16
    rows = np.empty((cap, len(EMIT_COLS)))
    trans = np.empty((P.max_harmonic + 1, 3))
    ntr = ctypes.c_int(0)
    qacc = np.array([v for pr in em._QACC for v in pr], np.float64)
    az = ctypes.c_double(em.azimuth)
    n = d.nv_tone(ctypes.byref(snap), ctypes.byref(t), len(imgs), nsurf.ctypes.data, surf.ctypes.data,
                  img.ctypes.data, mir.ctypes.data, rows.ctypes.data, cap, trans.ctypes.data,
                  ctypes.byref(ntr), qacc.ctypes.data, ctypes.byref(az))
    if n < 0:
        return None
    return rows[:n], trans[:ntr.value], qacc, az.value, gain


def _strike_native(em, props, nt):
    """The hammer's knock from C (_note_strike_noise with one burst at the
    onset: no flams, crowd, recorded clicks, tail or layers): (rows, qacc,
    azimuth), or None (Python plays it)."""
    P = props
    if (int(getattr(P, 'strike_flam', 0) or 0) > 1 or (getattr(P, 'strike_flam_rate', 0.0) or 0.0) > 0.0
            or getattr(P, 'strike_flam_times', None) or getattr(P, 'strike_flam_people', None)
            or getattr(P, 'strike_noise_tail', None) or getattr(P, 'strike_noise_layers', ())):
        return None
    ready = _native_ready(em, P)
    if ready is None:
        return None
    d, snap = ready
    import native as _NV
    _slr = math.log(10.0) / 20.0 * P.strike_noise_dbs
    _sspan = getattr(P, 'strike_noise_span_hz', None)
    _sf0 = min(max(nt.f0, _sspan[0]), _sspan[1]) if _sspan else nt.f0
    _reg = _strike_reg(P, nt.f0, _sf0)
    _sfade = max(1.0, P.strike_noise_fade_s * SR)
    _slen = (getattr(P, 'strike_noise_len_s', None) or 0.25) * SR
    if getattr(P, 'gate_time', None) and getattr(P, 'one_shot', False):
        _slen = min(_slen, max(1.0, nt.noff - nt.non))
    _sat = (getattr(P, 'strike_noise_at', 0.0) or 0.0) * SR
    _scal = getattr(P, 'strike_noise_cal_db', 0.0) or 0.0
    _svp = _strike_vel_power(P, nt.f0)
    if _svp:                       # (the knock's own velocity law: _note_strike_noise_py's)
        _scal += _svp * 10.0 * math.log10(max(P.attack_volume, 1e-6))
    _bon = nt.non + _sat + 0.0 * SR
    # as the Python sets them for the knock: a noise row's width, no images
    t = _tone_in(em, P, nt, P.gain, 0.0, 0.0, False)
    t.cbw0, t.cbw1 = -0.25, 0.0
    tab = P.strike_noise_db
    hz = np.ascontiguousarray([float(b[0]) for b in tab], np.float64)
    db = np.ascontiguousarray([float(b[1]) for b in tab], np.float64)
    rows = np.empty((len(tab) + 1, len(EMIT_COLS)))
    qacc = np.array([v for pr in em._QACC for v in pr], np.float64)
    az = ctypes.c_double(em.azimuth)
    n = d.nv_strike(ctypes.byref(snap), ctypes.byref(t), len(tab), hz.ctypes.data, db.ctypes.data,
                    _reg, 0.0, _scal, _slr, _sfade, _slen, _bon, em.pos_x, rows.ctypes.data, len(rows),
                    qacc.ctypes.data, ctypes.byref(az))
    if n < 0:
        return None
    return rows[:n], qacc, az.value


def _note_phantoms(em, props, nt, transverse, emit_partial):
    """THE PHANTOM PARTIALS of a low piano note, after its tone: from the C
    where the voice is native (_phantom_native), else _note_phantoms_py."""
    if NATIVE_TONE != 'off' and transverse and getattr(props, 'phantom_coupling', 0.0) > 0.0:
        got = _phantom_native(em, props, nt, transverse)
        if got is not None:
            rows, qacc, az = got
            if NATIVE_TONE == 'on':
                NATIVE_STATS[0] += 1
                _rows_into(em.A, rows)
                for i, pr in enumerate(em._QACC):
                    pr[0], pr[1] = float(qacc[2 * i]), float(qacc[2 * i + 1])
                em.azimuth = az
                return
            _row0 = len(em.A['om'])
            _note_phantoms_py(em, props, nt, transverse, emit_partial)
            _rows_check(em.A, _row0, rows, qacc, az, em, 'phantom', nt)
            return
    _note_phantoms_py(em, props, nt, transverse, emit_partial)


def _phantom_native(em, props, nt, transverse):
    """The phantom partials from C: (rows, qacc, azimuth), or None (Python
    plays them). The emitter as the tone leaves it: player 0, no vibrato,
    the voice at its own place."""
    P = props
    if (em.player != 0 or tuple(em._VB) != (0.0, 5.5, 0.0) or em.pos_x != getattr(P, 'position_x', 0.0)
            or len(transverse) > P.max_harmonic + 1):
        return None
    ready = _native_ready(em, P)
    if ready is None:
        return None
    d, snap = ready
    reflect = bool(em.REFLECT and not em.no_reflections and P.reflection_order)
    if reflect:
        imgs, nsurf, surf, img, mir = P._images_for(em.pos_x * 1.0, P.radiation_distance * 1.0, em.pos_z * 1.0)
        if len(imgs) > 64:
            return None
    else:
        imgs, nsurf, surf, img, mir = [], np.zeros(1, np.int32), np.zeros(1, np.int32), np.zeros(3), np.zeros(3)
    t = _tone_in(em, P, nt, P.gain, 0.0, 0.0, reflect)
    tr = np.ascontiguousarray(transverse, np.float64)
    npar = min(len(transverse), int(getattr(P, 'phantom_max_order', 16)))
    cap = max(1, npar * (npar + 1) // 2) * (1 + len(imgs))
    rows = np.empty((cap, len(EMIT_COLS)))
    qacc = np.array([v for pr in em._QACC for v in pr], np.float64)
    az = ctypes.c_double(em.azimuth)
    n = d.nv_phantom(ctypes.byref(snap), ctypes.byref(t), tr.ctypes.data, len(transverse), len(imgs),
                     nsurf.ctypes.data, surf.ctypes.data, img.ctypes.data, mir.ctypes.data, rows.ctypes.data,
                     cap, qacc.ctypes.data, ctypes.byref(az))
    if n < 0:
        return None
    return rows[:n], qacc, az.value


def _note_phantoms_py(em, props, nt, transverse, emit_partial):
    """_note_phantoms' Python, for every note the C does not play."""
    # Phantom (longitudinal / Conklin) sum-tones for the wound bass: f_i+f_j of
    # the transverse partials, gain ~ coupling * v_i*v_j, decay d_i+d_j; centred
    # (no HRTF gain, like the reference). Off unless phantom_coupling > 0 (piano
    # bass, note <= phantom_note_max_hz).
    coupling = getattr(props,'phantom_coupling',0.0)
    phys = bool(getattr(props, 'phantom_physical', False)) and coupling > 0.0
    fL = 0.0
    if phys:
        # (the string's own: GrandPianoProperties.phantom_physics -- per unit of the partials' summed level)
        coupling, fL = props.phantom_physics(nt.f0)
        _vs = 0.0
        for _, _v, _ in transverse[:getattr(props,'phantom_max_order',16)]:
            _vs += _v
        coupling = coupling / _vs if _vs > 0.0 else 0.0
    power = 0.0 if phys else getattr(props,'phantom_register_power',0.0)
    if power > 0.0: coupling *= (getattr(props,'phantom_ref_hz',65.0)/nt.f0)**power
    if coupling > 0.0 and (phys or nt.f0 <= getattr(props,'phantom_note_max_hz',0.0)) and transverse:
        parents = transverse[:getattr(props,'phantom_max_order',16)]
        floor = getattr(props,'phantom_gain_floor',3e-3)*max(v for _,v,_ in parents)
        # (each pair as its partials' wavenumbers drive the tension: x (m n / ref) ** power)
        _ipow = getattr(props, 'phantom_index_power', 0.0) or 0.0
        _iref = getattr(props, 'phantom_index_ref', 100.0)
        for a in range(len(parents)):
            fa,va,da = parents[a]
            for bb in range(a,len(parents)):
                fb,vb,db_ = parents[bb]
                fph = fa+fb
                if fph >= SR/2: break
                g = coupling*va*vb*(1.0 if a==bb else 2.0)*props.radiation_gain(fph)
                if phys: g *= props.phantom_long_response(fph, fL, a + bb + 2)
                elif _ipow: g *= ((a + 1) * (bb + 1) / _iref) ** _ipow
                if g < floor: continue
                dph = da+db_; lrp = math.log(T.db_ratio(dph)) if dph>0 else 0.0
                aftp, adbp = props.aftersound(nt.f0, dph); lrAp = math.log(T.db_ratio(adbp)) if adbp>0 else 0.0
                emit_partial(2*math.pi*fph/SR, g, g, g, fph, nt.non, nt.noff, nt.fade, nt.rel, nt.chiff,
                             lrp, lrAp, aftp, props.sustain_level, 0.0, 0.0, 0.0, 0.0, nt.csc, -1, 0)


def _plain_pitch(nt, _pna, _press, _XP, _EFXN, _mpe_member, _MPE_AT, _MEEND_AT, FREQ_E):
    """A note whose pitch and level are its channel's alone: no per-note
    pitch, MPE, meend, transposition, pressure or insertion effect, and a
    voice with no sounding octaves, scale, brass law, registration or raga
    table; a drum as its set has it (drum_plain) -- nv_song_pitch_level's."""
    k = (nt.ch, nt.note, nt.on)
    pc = nt.pc
    return ((nt.drum is None or nt.drum_plain) and not nt.organ and not _pna and not _press and _XP == 1.0 and _EFXN[0] is None
            and k not in _mpe_member and k not in _MPE_AT and k not in _MEEND_AT
            and not getattr(pc, 'sounding_octaves', 0.0) and not getattr(pc, 'scale_cents', None)
            and not pc.__name__.endswith('BrassProperties')
            and not (FREQ_E is not None and getattr(pc, 'tuning_family', None) == 'indian')
            and not is_natural(nt.freq))


def _song_check(song, nt, off_key, mcut, nx, damp_open, cargs=None, choked=None):
    """'check': the engine's channels against the Python's for this note --
    its end once the pedals have had their say, its half-pedal band, the
    soft pedal at its onset, its key's next strike."""
    dp = getattr(nt.pc, 'damper_pedal', True) and not getattr(nt.pc, 'one_shot', False)
    off, band = song.note_off(nt.ch, nt.note, nt.on, off_key, dp, mcut, RETRIGGER_FADE)
    bad = []
    if off != nt.off:
        bad.append('off %r vs %r' % (nt.off, off))
    _d = damp_open[0]
    if band != (_d is not None and _d['on'] == nt.on and _d['ch'] == nt.ch and _d['key'] == nt.note):
        bad.append('band')
    if song.soft_at(nt.ch, nt.on) != bool(T.soft_pedal_down):
        bad.append('soft')
    if song.next_same(nt.ch, nt.note, nt.on) != nx:
        bad.append('next')
    if song.choke(nt.ch, nt.note, nt.on) != choked:
        bad.append('choke %r vs %r' % (choked, song.choke(nt.ch, nt.note, nt.on)))
    if cargs is not None:
        # its pitch and level: (f0, velocity, pan, channel volume, effort) as
        # the voice was built with, and a drum's seat
        got = song.pitch_level(nt.song_index, getattr(nt.pc, 'effort_tilt', 0.0))
        if got is None or tuple(got) != tuple(float(x) for x in cargs):
            bad.append('pitch/level %r vs %r' % (cargs, got))
    SONG_STATS[0] += 1
    if bad:
        SONG_STATS[1] += 1
        if SONG_STATS[1] <= 5:
            print("  native channel DIFFERS (ch %d note %d at %.3f s): %s" % (nt.ch, nt.note, nt.on, ', '.join(bad)))


# THE SOUND CONTROLS THE ENGINE TAKES (CC72, 73, 76-78): a note's times and
# vibrato; CC71, 74 and 75 shape its finished rows (_snd_finish), Python's
_NV_SOUND = frozenset(('attack', 'release', 'vib_rate', 'vib_depth', 'vib_delay'))
ORGAN_STATS = [0, 0]    # organ notes whose inputs the engine's song made too, that differed


_ORGAN_PC = {}         # (channel, organ family) -> the class _prep_organ_rows registered it from


def _organ_rows_check(song, rankev_of, Grows, Srows, sh, wrow_of, BRrows, BCrows, _BLrows, nblk):
    """'check': the engine's song given the file's organs (nv_song_organ),
    its gates, swells and law (nv_song_organ_rows) and its chests' wind
    (nv_song_organ_wind) against Python's, with ==."""
    import native as _NV
    if _CONSOLE_HOLD:
        print("  native organ rows: a console organ, not checked (the engine has none yet)")
        return
    d = _NV.lib()
    po = (ctypes.c_void_p * 128)()
    for _p in range(128):
        _pc = property_class_for_program(_p)
        _o = _NV.organ(_pc) if getattr(_pc, 'registerable', False) else None
        po[_p] = ctypes.addressof(_NV.wire_of(_o)) if _o is not None else None
    for (_c, _fam) in rankev_of:
        _pc = _ORGAN_PC[(_c, _fam)]
        _o = _NV.organ(_pc)
        if _o is None:
            print("  native organ: no table for %s" % _fam)
            return
        d.nv_song_organ(song.p, _c, ctypes.addressof(_NV.wire_of(_o)), po)
    w0 = min(wrow_of.values()) if wrow_of else len(BRrows)
    nw = d.nv_song_organ_wind_rows(song.p, w0)
    G = np.zeros((max(1, d.nv_song_n_grows(song.p)), nblk), np.float32)
    S = np.zeros((max(1, d.nv_song_n_organs(song.p)), nblk), np.float32)
    shc = (ctypes.c_double * 4)(0.06, 1.6, 3.5, 1500.0)
    d.nv_song_organ_rows(song.p, nblk, BLK, SR, TAU, G.ctypes.data, S.ctypes.data, shc)
    bad = []
    if len(Grows) != d.nv_song_n_grows(song.p) or not np.array_equal(np.array(Grows, np.float32), G[:len(Grows)]):
        bad.append('gates')
    if not np.array_equal(np.array(Srows, np.float32), S[:len(Srows)]):
        bad.append('swells')
    if tuple(float(x) for x in sh) != tuple(shc):
        bad.append('law %r vs %r' % (tuple(sh), tuple(shc)))
    _nwp = sum(len(_v) for _v in _WIND_ROWS_CH.values())
    if nw != _nwp:
        bad.append('wind rows %d vs %d' % (_nwp, nw))
    elif nw:
        BR = np.ones((nw, nblk), np.float32); BC = np.zeros((nw, nblk)); BL = np.ones((nw, nblk + 1), np.float32)
        d.nv_song_organ_wind(song.p, nblk, BLK, SR, G.ctypes.data, BR.ctypes.data, BC.ctypes.data, BL.ctypes.data)
        for q in range(nw):
            if not np.array_equal(BRrows[w0 + q], BR[q]):
                bad.append('wind %d ratio' % q)
            if not np.array_equal(BCrows[w0 + q], BC[q]):
                bad.append('wind %d phase' % q)
            if not np.array_equal(_BLrows[w0 + q], BL[q]):
                bad.append('wind %d level' % q)
    ORGAN_STATS[0] += 1
    if bad:
        ORGAN_STATS[1] += 1
        print("  native organ rows DIFFER: %s" % ', '.join(bad[:8]))


SONG_STATS = [0, 0]     # notes whose channel questions were checked, that differed
READING_STATS = [0, 0]  # files whose check song is the engine's own reading; whose notes need passes it lacks


def _note_sbox(nt, rev):
    """Each swell box's shutters at a note's onset (tonelib.organ_box_open of
    its pedal row's block, None where open), or None with no box."""
    sb = rev.get('swellbox')
    if sb is None:
        return None
    out = []
    for row in sb:
        o = T.organ_box_open(float(row[min(len(row) - 1, int(nt.on * SR / BLK))]))
        out.append(o if o < 1.0 else None)
    return tuple(out)


def _note_groove(nt, rev):
    """A note's key's groove at its onset (tonelib.groove_pressure): each
    rank's draw state its last registration event at or before the onset (rev:
    rank -> events), as the native note setup reads it: a tuple, one a
    division's chest (tonelib.groove_pressures). (1.0,) with no groove."""
    if not getattr(nt.pc, 'groove_margin', None):
        return (1.0,)

    def _drawn(k):
        cur = 0.0
        for _t, _v in rev.get(k, ()):
            if _t <= nt.on:
                cur = _v
            else:
                break
        return cur
    return T.groove_pressures(nt.pc, nt.note, _drawn)


def _note_native_begin(em, props, nt, stops, onsets, seats, mls, _als, _sir, st, eff, nx, mcut, slurred,
                       slur_out, song=None, key_off=None, from_song=False, seat=0.0, held=0.0, organ=None,
                       press=0.0):
    """A piano note from the engine (native/engine.cpp's nv_note): its knock,
    tone and phantom partials, the voice built there from the note as the
    file and channel give it. (rows, qacc, azimuth, NoteOut, row0, qacc
    before), or None where the note is not the engine's (Python plays it)."""
    import native as _NV
    P = props
    K = _NV.note_class(nt.pc)
    if K is None:
        return None
    if nt.organ:
        # A REGISTERED ORGAN (organ.c): its ranks, as its registration leaves them
        if not K.organ or organ is None or WIND or type(props) is not nt.pc:
            return None
    elif len(stops) != 1 or tuple(stops[0]) != ("_", 1.0, 1.0) or (mls > 0.0 and not _NV.wind_voice(nt.pc)):
        return None
    if _sir is not None or _als is not None:
        return None
    if (seats or onsets) and not (_NV.harmonic_voice(type(P)) or _NV.wind_voice(type(P))):
        return None                         # (a section's players: a bowed string's or a wind's)
    # (an organ's ranks' choirs and detune are organ.c's; a lone stop's are not)
    if ((not nt.organ and (T.choir_of(P, "_") or T.rank_detune_cents(P, "_", nt.note)))
            or em.pos_x != getattr(P, 'position_x', 0.0)):
        return None
    if _native_ready(em, P, reverse_ok=True, radius_ok=bool(nt.organ),
                     piston_ok=bool(nt.organ) or _NV.wind_voice(nt.pc)) is None:
        return None             # (the engine plays a tape backwards, and an organ's aperture is organ.c's: a horn's bell the voice's)
    if em.REFLECT and P.reflection_order and NATIVE_TONE == 'check':
        # the engine makes the room's images itself (nv_images): here, Python's beside them
        imgs, nsurf, surf, img, mir = P._images_for(em.pos_x * 1.0, P.radiation_distance * 1.0, em.pos_z * 1.0)
        got = _NV.images(P, em.pos_x * 1.0, P.radiation_distance * 1.0, em.pos_z * 1.0)
        if got is None or not (len(got[0]) == len(imgs) and all(np.array_equal(a, b) for a, b in
                                                                 zip(got, (nsurf, surf, img, mir)))):
            _voice_report(['images'], nt)
    imgs, nsurf, surf, img, mir = [], np.zeros(1, np.int32), np.zeros(1, np.int32), np.zeros(3), np.zeros(3)
    n = _NV.NoteIn()
    n.f0, n.pan, n.vel, n.chan_vol, n.effort = nt.f0, nt.pan, nt.vel, nt.chan_vol, eff
    n.press = press or 0.0              # (its pressure: the voice's gain leans with it; eff has it already)
    n.on, n.off, n.seat = nt.on, nt.off, seat
    n.ch, n.note = nt.ch, nt.note           # (a flam's draw is the note's)
    n.hammered, n.reslur, n.hammer_on = int(em.hammered), int(em.reslur), em.hammer_on
    if getattr(nt, 'sung', None) is not None:
        n.sung_hz, n.part = float(nt.sung[0]), int(nt.sung[1])     # (a sung part's body)
    n.held = held                           # (a shake's share of the key)
    if hasattr(P, 'rnd_draws'):
        n.rnd_draws[:] = [float(x) for x in P.rnd_draws]       # (an [RND] strike's)
    # (a throat's pulse, as the note set it on the voice)
    n.stroke_tilt = getattr(P, 'stroke_tilt_db', math.nan)
    n.stroke_mouth = getattr(P, 'stroke_formant_scale', math.nan)
    n.stroke_morph = getattr(P, 'stroke_formant_morph', math.nan)
    n.snd_at, n.snd_rt = em.snd_at, em.snd_rt      # (CC73 and CC72's scales)
    n.carry_radius = em.radius if em.radius is not None else math.nan
    if nt.organ:
        # each rank: its gate row, when it speaks, whether it speaks at all,
        # and whether it was pushed in before the key-up (_note_stops')
        rev, grs, cr, wrow, wcombo, bnote = organ
        nt.groove = _note_groove(nt, rev)                   # (its key's groove, as _note_stops reads it)
        nt.sbox = _note_sbox(nt, rev)                       # (the Swell's shutters at its onset)
        aj = getattr(P, 'attack_jitter', 0.0)
        br = em.bend_row if (em.bend_row >= 0 or em.fader_row < 0) else em.fader_row   # (n.br, set below)
        for i, (key, ratio, *_r) in enumerate(stops):
            n.rank_gr[i] = grs[i]
            # the chest's wind: its row from this rank on, as _note_stops sets it
            if (ratio is not None and not (len(_r) > 3 and _r[3] is not None and not (_r[3][0] <= nt.note <= _r[3][1]))
                    and (nt.ch, key) in wrow):
                _w = wrow[(nt.ch, key)]
                br = wcombo.get((bnote, _w), _w) if bnote >= 0 else _w
            n.rank_br[i] = br
            ev = rev[key]
            sp = rank_speak_sec(ev, nt.on, aj)
            n.rank_sp[i] = math.nan if sp is None else sp
            dr = rank_speak_sec(ev, nt.on, 0.0)
            n.rank_skip[i] = int(dr is not None and dr > nt.on and dr >= nt.key_off)
            # (a rank that is nothing until its channel draws it: not there at all)
            if (len(_r) > 1 and _r[1] is not None and getattr(_r[1], 'rank_only_when_drawn', False)
                    and not any(v >= 0.5 for _t, v in ev)):
                n.rank_skip[i] = 1
            if key in _CONSOLE_SKIP.get(nt.organ_key, ()):
                n.rank_skip[i] = 1              # (a console's pipe-key note: a pipe it does not hold)
            _drawn_off = 0.0
            for _t, _tg in ev:
                if _t <= nt.key_off:
                    _drawn_off = _tg
                else:
                    break
            n.rank_drawn_off[i] = int(_drawn_off >= 0.5)      # (its jack clicks at the key-up)
            if dr is not None:
                n.rank_rel1[i] = int(_drawn_off < 0.5)
        n.organ_cr = cr
        # ...and a reed organ's effect stops at its onset (_note_stops' _hx, _hperc)
        _pe = rev.get('percussion')
        _hp = harmonium_note_pressure(em, nt)              # (its wind, Pa: NaN the reference)
        n.organ_hx = _hp if _hp is not None else math.nan
        n.organ_box, n.organ_meta = (harmonium_note_box(em, nt, rev) if 'forte fixe B' in rev
                                     else (0.0, False))
        n.organ_perc = int(_pe is not None and T.stop_drawn_at(_pe, nt.on))
    _sbo = getattr(nt, 'sbox', None) or ()             # (each box's shutters at its onset: 1 open)
    for _b in range(len(n.organ_sbox)):
        n.organ_sbox[_b] = _sbo[_b] if _b < len(_sbo) and _sbo[_b] is not None else 1.0
    _gv = getattr(nt, 'groove', (1.0,))                 # (its key's grooves at its onset, a chest each)
    # (every division the note has room for: four left Audsley's Third Organ and Pedal, divisions 4-6,
    #  without their groove -- the native tone a cent sharp and 0.1 dB up on them, beating in chords)
    for _d in range(len(n.organ_groove)):
        n.organ_groove[_d] = _gv[_d] if _d < len(_gv) else 1.0
    n.has_nx, n.nx = int(nx is not None), (nx if nx is not None else 0.0)
    n.mcut, n.slurred, n.slur_out = int(bool(mcut)), int(bool(slurred)), int(bool(slur_out))
    lo, hi = getattr(nt.pc, 'string_detune_range', (0.0, 0.0))
    if issubclass(nt.pc, T.HonkyTonkProperties):
        lo, hi = lo * T.honky_detune, hi * T.honky_detune
    n.detune_lo, n.detune_hi = lo, hi
    n.soft_pedal_down, n.fixed_touch = int(bool(T.soft_pedal_down)), int(bool(T.FIXED_TOUCH))
    n.sr, n.retrigger_fade, n.channel = SR, RETRIGGER_FADE, em.channel
    n.blk = float(BLK)
    n.xp = getattr(em, 'xp', 1.0)
    n.br = em.bend_row if (em.bend_row >= 0 or em.fader_row < 0) else em.fader_row
    # ...ITS OTHER STRINGS (ring_db: _note_ring), tuned as the notes are, on the fader's row
    n.fbr = em.fader_row if em.fader_row >= 0 else -1
    if getattr(P, 'ring_db', ()):
        n.ring_on = 1
        for _i, _rrow in enumerate(P.ring_db):
            _hf = _rrow[0]
            _rk = int(round(69.0 + 12.0 * math.log2(_hf / 440.0)))
            if _rk in nt.freq and getattr(P, 'ring_tuned', True):
                _hf = nt.freq[_rk] * _hf / (440.0 * 2.0 ** ((_rk - 69.0) / 12.0))
            n.ring_f[_i] = _hf
    # ...and its breath noise's, wobbling on its own row (_note_breath_noise)
    _bbo = getattr(em, 'bbrow_of', {})
    if nt.ch in _bbo and getattr(P, 'breath_noise_wobble_db', 0.0) > 0.0:
        n.bbr_set, n.bbr = 1, _bbo[nt.ch][1]
    n.nyq_om = em._NYQ_OM
    n.sv[:] = list(em._SV)
    n.sound_vib_depth_cents, n.vibrato_delay = T.SOUND_VIB_DEPTH_CENTS, em.vibrato_delay
    n.gl[:] = list(em._GL)
    n.fx, n.mk, n.fm_omega, n.fm_phase = em.moog_filter_row, em.moog_key, em.fm_omega, em.fm_phase
    n.room_bands[:] = list(em.ROOM_BANDS)
    n.reflect, n.no_reflections = int(bool(em.REFLECT)), int(bool(em.no_reflections))
    n.planes[:] = _NV.room_walls(P)
    n.order = int(P.reflection_order)
    mh = P.max_harmonic + 1
    npar = min(mh, int(getattr(P, 'phantom_max_order', 16)))
    _o = int(P.reflection_order) if em.REFLECT else 0
    ni = min(64, sum(6 * 5 ** k for k in range(_o)))      # the images there can be, at most
    if nt.organ:
        # every rank's footages, each partial and its images, twice (the push)
        mh = mh * sum(max(1, len(r[1]) if isinstance(r[1], (list, tuple)) else 1) for r in stops) * 2
    cap = ((K.n_strike * max(1, K.n_flam, K.n_ft) + 1) + sum(K.lay_n[:K.n_layer]) + 2 * K.n_nb * K.noise_rows
           + K.n_bn * K.bn_rows
           + mh * 3 * max(1, getattr(P, 'section_players', 1)) * (1 + ni)) + 16 \
        + max(1, npar * (npar + 1) // 2) * (1 + ni)
    if K.played_backwards:
        cap *= 4                            # (a row reversed: its three decays and the chiff's swell)
    rows = np.empty((cap, len(EMIT_COLS)))
    q0 = [v for pr in em._QACC for v in pr]
    qacc = np.array(q0, np.float64)
    az = ctypes.c_double(em.azimuth)
    out = _NV.NoteOut()
    st = type(st).from_buffer_copy(st)
    if song is not None:
        # the note as its FILE gives it: its key-up, and the channels' answers
        n.ch, n.note, n.key_off = nt.ch, nt.note, key_off
        if NATIVE_TONE == 'check' and nt.song_index is not None:
            # ...and its slurs, as nv_play takes them from the song
            got = song.slur(nt.song_index)
            if got is not None and got != (bool(slurred), bool(slur_out)):
                SONG_STATS[1] += 1
                print("  native channel DIFFERS (ch %d note %d at %.3f s): slur %r vs %r"
                      % (nt.ch, nt.note, nt.on, (bool(slurred), bool(slur_out)), got))
        if (nt.organ and NATIVE_TONE == 'check' and nt.song_index is not None
                and nt.organ_key not in _CONSOLE_HOLD):
            # ...and an organ note's ranks, as the engine's song would give them (not a
            # console's pipe-key note: nvrender's console is checked whole against this
            # renderer, examples/organ_console_check.py)
            _n2 = _NV.NoteIn.from_buffer_copy(n)
            _og = _NV.organ(nt.pc)
            if _NV.lib().nv_song_organ_note(song.p, nt.song_index, _og.family, ctypes.byref(_n2)):
                _nr = len(stops)
                _bad = [f for f in ('rank_gr', 'rank_sp', 'rank_skip', 'rank_rel1', 'rank_br')
                        if not all((a == b) or (a != a and b != b)
                                   for a, b in zip(getattr(n, f)[:_nr], getattr(_n2, f)[:_nr]))]
                if n.organ_cr != _n2.organ_cr:
                    _bad.append('organ_cr')
            else:
                _bad = ['no organ']
            ORGAN_STATS[0] += 1
            if _bad:
                ORGAN_STATS[1] += 1
                if ORGAN_STATS[1] <= 5:
                    print("  native organ note DIFFERS (ch %d note %d at %.3f s): %s" % (nt.ch, nt.note, nt.on,
                                                                                        ', '.join(_bad)))
                    if os.environ.get('TUNING_ORGAN_DEBUG'):
                        for f in _bad:
                            if f.startswith('rank_'):
                                print('   %s py' % f, list(getattr(n, f)[:_nr]), '\n   %s c ' % f,
                                      list(getattr(_n2, f)[:_nr]))
        n.from_song = int(bool(from_song) and nt.song_index is not None)
        n.song_index = nt.song_index if nt.song_index is not None else -1
        n.damper_pedal = K.damper_pedal
        n.off, n.nx, n.has_nx, n.soft_pedal_down = -1.0, -1.0, 0, 0
        band = ctypes.c_int(0)
        k = _NV.lib().nv_song_play(song.p, ctypes.byref(K), ctypes.byref(n), ctypes.byref(st), -1,
                                   nsurf.ctypes.data, surf.ctypes.data, img.ctypes.data, mir.ctypes.data,
                                   rows.ctypes.data, cap, qacc.ctypes.data, ctypes.byref(az), ctypes.byref(out),
                                   ctypes.byref(band))
    else:
        k = _NV.lib().nv_note(ctypes.byref(K), ctypes.byref(n), ctypes.byref(st), -1, nsurf.ctypes.data,
                              surf.ctypes.data, img.ctypes.data, mir.ctypes.data, rows.ctypes.data, cap,
                              qacc.ctypes.data, ctypes.byref(az), ctypes.byref(out))
    if k < 0:
        return None
    return rows[:k], qacc, az.value, out, len(em.A['om']), q0, st


def _note_native_apply(em, props, nt, A, wn, _VB):
    """'on': the engine's note into the table, and the emitter as the
    Python's knock, tone and phantoms leave it."""
    rows, qacc, az, out = wn[:4]
    NATIVE_STATS[0] += 1
    _rows_into(A, rows)
    # what the Python's partials leave: the last one's jitter, and the random
    # stream past the strike signs (a snare's), the bloom's scatter (a
    # crash's) and the modes' scatter (a hand drum's) they drew
    nt.sjit = out.sjit
    if (getattr(props, 'strike_phase_spread', 0.0) > 0.0 or getattr(props, 'stroke_scatter', False)
            or (getattr(props, 'bloom_scatter', 0.0) > 0.0 and getattr(props, 'bloom_gain', 0.0) > 0.0)):
        import native as _NV
        _NV.set_random_state(wn[6])
    for i, pr in enumerate(em._QACC):
        pr[0], pr[1] = float(qacc[2 * i]), float(qacc[2 * i + 1])
    em.azimuth = az
    if out.n_knock:
        em.no_reflections = False
    em.player = 0
    _VB[0], _VB[1], _VB[2] = 0.0, 5.5, 0.0
    if out.n_tone:
        em.radius = None
        em.pos_x = getattr(props, 'position_x', 0.0)
    if nt.organ:
        # (an organ's: its last pipe's radius, its last rank's ears; its push made)
        em.radius = None if math.isnan(out.radius) else out.radius
        nt.li, nt.ri = out.li, out.ri
        em._DL[0], em._DL[1] = out.dl, out.dr
        em.push_pending = None


def _NV_events(cls):
    """Whether the engine's note played cls's timed noise bands itself (native.heartbeat_voice)."""
    import native as _NV
    return _NV.heartbeat_voice(cls)


def _NV_grains(cls):
    """Whether the engine's note played cls's grains itself (native.grains_of)."""
    import native as _NV
    return bool(_NV.grains_of(cls))


def _NV_breath(cls):
    """Whether the engine's note played cls's breath itself (native.breath_noise)."""
    import native as _NV
    return _NV.breath_noise(cls)


def _note_native_check(em, nt, A, wn, B, TBN):
    """'check': the engine's whole note against what the Python made of it --
    its rows, the room's tallies, and the setup's times and bends."""
    rows, qacc, az, out, row0 = wn[:5]
    _rows_check(A, row0, rows, qacc, az, em, 'note', nt)
    py = (nt.non, nt.noff, nt.fade, nt.rel, nt.chiff, em.jitter_scale, em._DL[0], em._DL[1], nt.li, nt.ri,
          em.pos_x, em.pos_z, B, nt.cv, nt.cc, nt.crl, nt.sjit, nt.csc, tuple(TBN), (em._CBW[0], em._CBW[1]))
    c = (out.non, out.noff, out.fade, out.rel, out.chiff, out.jitter_scale, out.dl, out.dr, out.li, out.ri,
         out.pos_x, out.pos_z, out.B, out.cv, out.cc, out.crl, out.sjit, out.csc, tuple(out.tb),
         tuple(out.cbw))
    names = ('non', 'noff', 'fade', 'rel', 'chiff', 'jitter_scale', 'dl', 'dr', 'li', 'ri', 'pos_x', 'pos_z',
             'B', 'cv', 'cc', 'crl', 'sjit', 'csc', 'tb', 'cbw')
    bad = [nm for nm, a, b in zip(names, py, c) if a != b]
    if bad:
        _voice_report(bad, nt)


def _rows_into(A, rows):
    """C-made rows into the table's columns, a column at a time."""
    if not len(rows):
        return
    for j, c in enumerate(EMIT_COLS):
        col = A[c]
        a = getattr(col, 'a', col)
        dt = _TC_DTYPE.get(getattr(a, 'typecode', None))
        if dt is not None:
            a.frombytes(np.ascontiguousarray(rows[:, j]).astype(dt).tobytes())
        else:
            col.extend(rows[:, j].tolist())


def _rows_check(A, row0, rows, qacc, az, em, what, nt):
    """'check': the Python's rows since row0 against the C's, with ==."""
    py = (np.stack([np.asarray(A[c][row0:], np.float64) for c in EMIT_COLS], 1)
          if len(A['om']) > row0 else np.zeros((0, len(EMIT_COLS))))
    cast = (np.stack([rows[:, j].astype(_TC_DTYPE[getattr(getattr(A[c], 'a', A[c]), 'typecode', 'd')])
                      .astype(np.float64) for j, c in enumerate(EMIT_COLS)], 1) if len(rows) else rows)
    qpy = [v for pr in em._QACC for v in pr]
    NATIVE_STATS[1] += 1
    NATIVE_STATS[3] += len(py)
    if py.shape != cast.shape or not np.array_equal(py, cast) or qpy != list(qacc) or em.azimuth != az:
        NATIVE_STATS[2] += 1
        if NATIVE_STATS[2] <= 5:
            _w = ('rows %d vs %d' % (len(py), len(cast)) if py.shape != cast.shape else
                  'columns %s' % sorted({EMIT_COLS[j] for j in np.nonzero(~(py == cast).all(0))[0]}))
            print("  native %s DIFFERS: ch %d note %d at %.3f s: %s%s%s" % (
                what, nt.ch, nt.note, nt.on, _w, '' if qpy == list(qacc) else ', qacc',
                '' if em.azimuth == az else ', azimuth'))


def _tone_apply(em, props, nt, A, got, transverse, _VB, sjit_n):
    """The C's tone into the table and the emitter, as the Python leaves them."""
    rows, trans, qacc, az, gain = got
    _rows_into(A, rows)
    for i, pr in enumerate(em._QACC):
        pr[0], pr[1] = float(qacc[2 * i]), float(qacc[2 * i + 1])
    em.azimuth = az
    if len(trans):
        transverse.extend((float(a), float(b), float(c)) for a, b, c in trans)
        nt.sjit = sjit_n
        em.radius = None
        _VB[0], _VB[1], _VB[2] = 0.0, 5.5, 0.0
        em.player = 0
        em.pos_x = getattr(props, 'position_x', 0.0)
    return gain


def _note_stops(em, props, nt, A, B, _CBW, _DL, _PUSH_SEG, _SPANNED, _TB, _TBN, _VB, _afm, _als, _bnote,
        _hperc, _hx, _phrase_of, _pjit, _sir, crow_of, dur, emit_partial, gain, grow_of, mls, onsets, random,
        rankev_of, seats, sjit_n, stops, transverse, wcombo, wrow_of):
    """THE NOTE'S TONE: for each stop (an organ's ranks, or one for any other
    voice), its harmonics -- unison voices, section players, bloom, mode
    lock, chiff -- emitted. Returns gain, the last stop's."""
    # THE KEY'S GROOVE at its onset (tonelib.groove_pressure): each rank's draw
    # state its last registration event at or before the onset, as the native
    # note setup reads it
    nt.groove = _note_groove(nt, rankev_of.get(nt.organ_key, {})) if nt.organ else (1.0,)
    nt.sbox = _note_sbox(nt, rankev_of.get(nt.organ_key, {})) if nt.organ else None
    if NATIVE_TONE != 'off':
        got = _tone_native(em, props, nt, stops, onsets, seats, mls, _als, _hx, _hperc, _pjit, _sir, sjit_n, B)
        if got is not None and NATIVE_TONE == 'on':
            NATIVE_STATS[0] += 1
            return _tone_apply(em, props, nt, A, got, transverse, _VB, sjit_n)
        if got is not None:
            # 'check': the Python plays it, and the C's rows are compared
            _row0 = len(A['om'])
            _g = _note_stops_py(em, props, nt, A, B, _CBW, _DL, _PUSH_SEG, _SPANNED, _TB, _TBN, _VB, _afm,
                                _als, _bnote, _hperc, _hx, _phrase_of, _pjit, _sir, crow_of, dur,
                                emit_partial, gain, grow_of, mls, onsets, random, rankev_of, seats, sjit_n,
                                stops, transverse, wcombo, wrow_of)
            _rows_check(A, _row0, got[0], got[2], got[3], em, 'tone', nt)
            return _g
    return _note_stops_py(em, props, nt, A, B, _CBW, _DL, _PUSH_SEG, _SPANNED, _TB, _TBN, _VB, _afm, _als,
                          _bnote, _hperc, _hx, _phrase_of, _pjit, _sir, crow_of, dur, emit_partial, gain,
                          grow_of, mls, onsets, random, rankev_of, seats, sjit_n, stops, transverse, wcombo,
                          wrow_of)


def _note_stops_py(em, props, nt, A, B, _CBW, _DL, _PUSH_SEG, _SPANNED, _TB, _TBN, _VB, _afm, _als, _bnote,
        _hperc, _hx, _phrase_of, _pjit, _sir, crow_of, dur, emit_partial, gain, grow_of, mls, onsets, random,
        rankev_of, seats, sjit_n, stops, transverse, wcombo, wrow_of):
    """_note_stops' Python, for every note the C does not play."""
    for key, ratio, gain, *rest in stops:
        # A stop with no pipes (the harmonium's Expression, Percussion,
        # Tremolo) has a gate and no partials; a rank with a key range (its
        # split registers) has none outside it.
        if ratio is None:
            continue
        if len(rest) > 3 and rest[3] is not None and not (rest[3][0] <= nt.note <= rest[3][1]):
            continue
        if key in _CONSOLE_SKIP.get(nt.organ_key, ()):
            continue                    # (a console's pipe-key note: a pipe it does not hold)
        # A RANK THAT IS NOTHING UNTIL DRAWN (rank_only_when_drawn: the
        # tonewheel's percussion taps): on a channel that never draws it,
        # not emitted at all -- gated shut, its rows still moved the voice
        # around them (GM 18 by -28 dB through its driven amplifier)
        if (rest and rest[0] is not None and getattr(rest[0], 'rank_only_when_drawn', False)
                and not any(v >= 0.5 for _t, v in rankev_of[nt.organ_key].get(key, ()))):
            continue
        spec_cls = rest[0] if rest else None   # cross-family stop: borrow this voice's spectrum only
        # the chest's wind (wind.py): this rank's family's row on its channel
        if nt.organ and (nt.ch, key) in wrow_of:
            _w = wrow_of[(nt.ch, key)]
            em.bend_row = wcombo.get((_bnote, _w), _w) if _bnote >= 0 else _w
        _wbase = em.bend_row         # (a Swell rank's first band's row: _sbw)
        # a siren's row of holes turns with its own disc (_SIREN_AT)
        if _sir is not None and len(_sir[0]) > 1:
            em.bend_row = _sir[0][1] if key in getattr(props, 'siren_upper', ()) else _sir[0][0]
        dyn = rest[1] if len(rest) > 1 else False   # force flue-dynamic inharmonicity (hybrid-lock)
        # "BORROW THIS VOICE'S SPECTRUM ONLY" -- and the line under that
        # comment handed the borrowed class a velocity as well, so it also
        # borrowed its TOUCH. A church organ's Gedackt is written as a
        # StoppedPipeProperties, which sits above OrganProperties in the
        # chain and therefore takes SynthProperties' touch-sensitive
        # default: measured, one rank of a patch whose own class says
        # velocity does nothing scaled by (vel/127)^2 while the other seven
        # did not. 33 partials of 491, exactly the odd harmonics of the
        # fundamental, which is what a stopped pipe has.
        #
        # A rank is part of the instrument that draws it. Whose wind chest
        # a pipe stands on is the parent's question, not the spectrum's.
        # This also moves the bagpipe's trumpet rank and the synth lead's
        # flute, both borrowed into voices with no touch of their own.
        _rank_av = ((nt.vel/127.0)**2 if (getattr(props, 'touch_sensitive', True) or not T.FIXED_TOUCH)
                    else 1.0)
        spv = T.rank_spectrum(spec_cls)(nt.f0, nt.pan, _rank_av, nt.chan_vol) if spec_cls else None
        # A CHOIR AT ANOTHER FOOTAGE IS ITS OWN STRING (tonelib string_choirs):
        # the harpsichord's 4' is a string at twice the key's pitch, its
        # spectrum and decay that string's -- not the 8''s read at 2m, which
        # rang it as long as the 8' and coloured it by the key's register.
        # register.Strings builds the same string (tonelib.own_string).
        _ownstr = None
        if (spv is None and getattr(props, 'string_choirs', None)
                and not isinstance(ratio, (list, tuple)) and ratio != 1.0):
            _ownstr = spv = T.own_string(props, nt.f0 * ratio, nt.pan, _rank_av, nt.chan_vol)
        hv_fn = spv.harmonic_volume if spv else props.harmonic_volume
        # A RANK'S REGISTER IS ITS OWN PITCH: a voice with measured series by
        # register (mode_gains_low) takes the table at the rank's sounding
        # pitch, not the key's -- the shape only, its level as the class sets
        # it (the church organ's 4' over a low key is a middle-register pipe)
        # -- and so does a borrowed spectrum with tables of its own (the
        # console's Gedakt and reeds, each simulated as its own pipe)
        _tsrc = spv or props
        if (nt.organ and (getattr(_tsrc, 'mode_gains_low', None) is not None
                       or getattr(_tsrc, 'mode_gains_points', None))
                and not isinstance(ratio, (list, tuple)) and ratio != 1.0):
            _mgn, _mgr = _tsrc.mode_gains_here(), _tsrc.mode_gains_at(nt.f0 * ratio)
            hv_fn = (lambda m, _b=_tsrc.harmonic_volume, _n=_mgn, _r=_mgr:
                     _b(m) * (_r[m - 1] / _n[m - 1]) if m - 1 < len(_n) and _n[m - 1] > 0 else 0.0)
        # ...UNLESS THE BORROWED CLASS IS ITSELF AN ORGAN PIPE, when the rank
        # IS that pipe: its ceiling (where its upperwork breaks back), its
        # decay, its chiff -- a reed has none -- and its sustain are its own,
        # not the host's. The pipe reeds on the church organ's console
        # (tonelib, bits 8-11) need exactly this: borrowing only the
        # spectrum put them 5 dB hot (the flue's zero decay against the
        # reed's own), chiffed, and broken back at the flue's 2100 Hz rather
        # than their 1600 -- 4-8 dB off in the upper octaves. A class opts in
        # with rank_is_pipe (the pipe reed does); NOT "is an OrganProperties",
        # which the brass also is by descent -- the flute (a stopped pipe),
        # the trumpet (brass) and the harpsichord's ranks render as they did.
        # A rank may also NAME its pipe (the sixth element): the console's
        # trumpet is a brass SPECTRUM on a reed PIPE, which is what it was
        # when it stood in the reed organ, whose pipe was its host.
        pipe_cls = rest[2] if len(rest) > 2 else None
        if pipe_cls is not None:
            rp = T.rank_spectrum(pipe_cls)(nt.f0, nt.pan, _rank_av, nt.chan_vol)
        elif spv is not None and (getattr(spv, 'rank_is_pipe', False) or _ownstr is not None):
            rp = spv
        else:
            rp = props
        # EACH PIPE SPEAKS AS ITSELF (props.rank_speech_own_pitch, the church
        # organ): its speech, harmonic order and overshoot are its own
        # class's -- the pipe reed's, or a borrowed spectrum's that says
        # rank_speech (the Gedakt) -- and timed by its OWN pitch, so a 4'
        # over a key speaks as the 4' pipe it is. Otherwise the host's,
        # by the key, as before.
        _own = nt.organ and getattr(props, 'rank_speech_own_pitch', False)
        _sc = (rp if rp is not props else
               spv if (_own and spv is not None and getattr(spv, 'rank_speech', False)) else props)
        _f0s = (nt.f0 * (min(ratio) if isinstance(ratio, (list, tuple)) else ratio)
                if _own and ratio else nt.f0)
        if _own:
            _PUSH_SEG.append((len(A['om']), _sc, _f0s))
        # ...and its CHIFF, the edge's spit: the pipe's own, where it is a
        # pipe of its own (a Gedakt's is not a principal's)
        _cp = _sc if _sc is not props else rp
        cv_r = _cp.chiff_volume if _cp is not props else nt.cv
        cc_r = _cp.chiff_cycle if _cp is not props else nt.cc
        # Its speech too: the attack, release and chiff times were set per
        # NOTE from the host's pipe, so the rank's are the host's scaled by
        # its own speech against the host's -- which keeps whatever the note
        # already folded in (a slur, CC73, the caps).
        if _sc is not props or _f0s != nt.f0:
            def _speech(pp, ff):
                a = pp.attack_time if pp.attack_time is not None else pp.chiff_max_valve_time
                r = pp.release_valve_time if pp.release_valve_time is not None else pp.chiff_max_valve_time
                return pp.speech_time(a, ff), pp.speech_time(r, ff)
            _ha, _hr = _speech(props, nt.f0); _ra, _rr = _speech(_sc, _f0s)
            fade_r = nt.fade * (_ra / _ha) if _ha > 0 else nt.fade
            rel_r = nt.rel * (_rr / _hr) if _hr > 0 else nt.rel
            _hc = props.chiff_time(nt.f0, _ha)
            chiff_r = nt.chiff * (_sc.chiff_time(_f0s, _ra) / _hc) if _hc > 0 else nt.chiff
        else:
            fade_r, rel_r, chiff_r = nt.fade, nt.rel, nt.chiff
        if nt.organ and getattr(nt.pc, 'pallet_gentle_s', None):
            # TOUCH THROUGH THE PALLET (tonelib.touch_speech_scale): the floor of
            # the rank's speech -- at the file's one touch (pallet_file_vel: a
            # file's velocity is its mix, Ben); live rescales by the player's
            fade_r *= T.touch_speech_scale(nt.pc, _sc, _f0s, nt.pc.pallet_file_vel)
        if _hx is not None:                      # (its speech, the wind's at its onset)
            _hp = _hx
            fade_r *= T.harmonium_speech_scale(_sc, _hp)
        # A HARMONIUM'S REED SPEAKS LATE (tonelib.harmonium_onset_delay: its
        # pallet, its cell, its swing growing to catch), the Percussion's hammer
        # starting it at once and sooner the harder the key (harmonium_percussion_rise)
        _hdel = 0.0
        if nt.organ and getattr(_sc, 'onset_points', None):
            _rf = nt.f0 * (min(ratio) if isinstance(ratio, (list, tuple)) else ratio)
            if _hperc and key in getattr(props, 'percussion_ranks', ()):
                fade_r *= T.harmonium_percussion_rise(props, _rf, nt.vel)
            else:
                _hdel = T.harmonium_onset_delay(_sc, _rf, nt.vel, _hx if _hx is not None else T.HARMONIUM_PRESSURE_REF,
                                                fade_r / SR)
        rank_B = (spv or props).inharmonicity_coefficient_for_frequency(nt.f0) if dyn else B
        gr = grow_of[(nt.organ_key,key)] if nt.organ else -1; cr = crow_of[nt.organ_key] if nt.organ else 0
        # A drawn stop speaks (phase + attack fade start) at its draw time, not
        # the note onset -- a fresh pipe, matching the reference. Non-organ voices
        # always speak at note onset.
        if nt.organ:
            sp = rank_speak_sec(rankev_of[nt.organ_key][key], nt.on, getattr(props,'attack_jitter',0.0))
            # A STOP DRAWN AFTER THE KEY LIFTED DOES NOT SPEAK on it: the
            # pallet is shut, as live stamps a drawn rank on the keys still
            # down and no others. Its gate opened on the note's release tail
            # (Ben, BuxWV 161: "registration changes bled a tiny fraction of
            # a second into the releases")
            # The DRAW is compared, not the speech: the attack jitter would
            # otherwise push a short note's rank past its own key-up, and a
            # rank drawn at the onset always speaks.
            _dr = rank_speak_sec(rankev_of[nt.organ_key][key], nt.on, 0.0)
            if _dr is not None and _dr > nt.on and _dr >= nt.key_off:
                continue
            # ...nor one pushed in before the key-up and drawn again in the
            # release: what it had ends at the key-up. Only a rank that
            # spoke: one never drawn for the note is gated silent already,
            # and its release is left exactly as it was.
            if _dr is not None:
                _drawn_off = 0.0
                for _t, _tg in rankev_of[nt.organ_key][key]:
                    if _t <= nt.key_off: _drawn_off = _tg
                    else: break
                if _drawn_off < 0.5:
                    rel_r = 1.0
            # ...and a Hammond's drawbar speaks when ITS contact closes
            # (tonelib.contact_offset_s): the key click
            if sp is not None:
                sp += T.contact_offset_s(props, key, nt.note)
            non_r = sp*SR if sp is not None else nt.non
            # ...AND IT BOUNCES: a burst of noise at that contact, its own
            # drawbar's (its gate row, so a stop pushed in silences it and
            # live stamps it with the rank) -- the click's broadband part
            # (tonelib.TonewheelProperties.contact_noise_db)
            if sp is not None and getattr(props, 'contact_noise_db', ()):
                _cbw = (_CBW[0], _CBW[1])
                _CBW[0], _CBW[1] = -0.25, 0.0
                em.no_reflections = True
                _pl_keep = em.player
                em.player = 0
                _clr = math.log(10.0) / 20.0 * props.contact_noise_dbs
                _cgr = grow_of[(nt.organ_key, key)] if nt.organ else -1
                # dB re THIS DRAWBAR's own fundamental, as the stop sets it
                _cref = hv_fn(1) * gain
                for _hf, _db in props.contact_noise_db:
                    if _hf >= 0.45 * SR:
                        continue
                    _gM = _cref * 10.0 ** (_db / 20.0)
                    emit_partial(2 * math.pi * _hf / SR, _gM * props.hrtf_gain(_hf, nt.li),
                                 _gM * props.hrtf_gain(_hf, nt.ri), _gM, _hf, non_r, non_r + 0.1 * SR,
                                 1.0, 0.002 * SR, 0.0, _clr, 0.0, 0.0, 0.0, 0.0, nt.cc, nt.crl, 0.0, nt.csc,
                                 _cgr, crow_of[nt.organ_key] if nt.organ else 0)
                _CBW[0], _CBW[1] = _cbw
                em.no_reflections = False
                em.player = _pl_keep
        else:
            non_r = nt.non
        if _hdel > 0.0:                          # (the reed's wait: no later than its key-up)
            non_r = min(non_r + _hdel * SR, nt.noff)
        # Place this drawstop at its case position (shared across a compound rank).
        if nt.organ and getattr(props,'spiral_spatial',False):
            _rx = props.rank_position_x(key)
            nt.li,nt.ri,_ld,_rd = props.hrtf_at(_rx)
            _DL[0] = _ld*SR; _DL[1] = _rd*SR; em.pos_x = _rx
        ceiling = getattr(rp,'pipe_ceiling_hz',None); bmode = getattr(rp,'pipe_break_mode','fold')
        # Compound rank (Mixtur): ratio is a LIST of footages; else a scalar. Each
        # sub-footage breaks back on the note's grid past the ceiling (mirrors
        # tonelib._build_registered_partials); only upperwork (>=2) breaks.
        # A HAMMOND'S LEAKAGE (tonelib.TonewheelProperties.drawbar_leak_db):
        # a drawn drawbar's closed contact carries the other wheel
        # positions faintly -- sines at the other drawbars' frequencies,
        # under this one's fundamental, on its own gate and envelope (so a
        # stop pushed in takes its leak with it, and live stamps it with
        # the rank)
        # ...THE DRAWBARS' CONTACTS ONLY: a rank with a class of its own
        # (the percussion taps, tonelib.TonewheelPercussionProperties) is
        # not on a drawbar's busbar -- it neither leaks nor is leaked
        _lk = getattr(props, 'drawbar_leak_db', None)
        if nt.organ and _lk is not None and not isinstance(ratio, (list, tuple)) and spv is None:
            _lrng = random.Random(int(round(nt.on * 1e6)) * 157 + nt.note * 23 + nt.ch + 7 * len(key))
            _lref = hv_fn(1) * gain * 10.0 ** (_lk / 20.0)
            _pl_keep = em.player
            em.player = 0
            for _ok, _orat, *_or in stops:
                if _orat is None or isinstance(_orat, (list, tuple)) or _ok == key:
                    continue
                if len(_or) > 1 and _or[1] is not None:
                    continue
                _lf = nt.f0 * _orat
                if _lf >= 0.45 * SR:
                    continue
                _lg = _lref * props.radiation_gain(_lf, radius=em.radius)
                emit_partial(2*math.pi*_lf/SR, _lg*props.hrtf_gain(_lf, nt.li), _lg*props.hrtf_gain(_lf, nt.ri),
                             _lg, _lf, non_r, nt.noff, fade_r, rel_r, 0.0, 0.0, 0.0, 0.0,
                             props.sustain_level, 0.0, nt.cc, nt.crl, 0.0, nt.csc, gr, cr,
                             ph0=2.0 * math.pi * _lrng.random())
            em.player = _pl_keep
        _subs, _comp = ((T.mixture_ratios(props, key, ratio, nt.f0)) if isinstance(ratio, (list, tuple))
                        else ([ratio], False))
        for sub in _subs:
            eff_ratio = sub
            # ...EACH MIXTURE PIPE ITS OWN REGISTER: the measured tables at
            # the pipe's pitch, as a single rank's are
            hv_sub = hv_fn
            if (nt.organ and isinstance(ratio, (list, tuple)) and getattr(_tsrc, 'mode_gains_points', None)
                    and sub != 1.0):
                _mgn, _mgr = _tsrc.mode_gains_here(), _tsrc.mode_gains_at(nt.f0 * sub)
                hv_sub = (lambda m, _b=_tsrc.harmonic_volume, _n=_mgn, _r=_mgr:
                          _b(m) * (_r[m - 1] / _n[m - 1]) if m - 1 < len(_n) and _n[m - 1] > 0 else 0.0)
            # only a MIXTURE breaks back (tonelib, the same): a single
            # upperwork stop runs the full compass; a composed one is
            # broken back by its composition (tonelib.mixture_ratios)
            if (ceiling and not _comp and isinstance(ratio, (list, tuple)) and sub >= 2.0
                    and nt.f0*sub > ceiling):
                if bmode == 'truncate': continue
                while nt.f0*eff_ratio > ceiling and eff_ratio >= 2.0: eff_ratio *= 0.5
            # ...AND A RANK THE TUNER LEFT A LITTLE OUT (tonelib.rank_detune_cents):
            # each key's own few cents, so its pair with the foundation beats
            _rdt = T.rank_detune_cents(props, key, nt.note)
            if _rdt:
                eff_ratio *= 2.0 ** (_rdt / 1200.0)
            # ...AND ITS KEY'S GROOVE (tonelib.groove_pressure): the rank answers
            # the groove's pressure as its pipe does -- flatter and softer the
            # more stops speak on the key
            _gv = getattr(nt, 'groove', (1.0,))
            _gx = _gv[T.rank_division(nt.pc, key) if len(_gv) > 1 else 0]
            # ...AND THE SWELL'S BOX, on the enclosed ranks: each partial on its
            # octave band's row, its colour corrected at the onset from the
            # band's centre to its own frequency
            _sbx = (T.swell_box(nt.pc, key) if nt.organ and (nt.ch, key) in wrow_of
                    and getattr(nt.pc, 'swell_divisions', None) else None)
            _sbw = _sbx is not None
            # ...AND ITS DIVISION'S CASE (tonelib.organ_case_gain): the planes about its mouths
            _cdv = T.rank_division(nt.pc, key) if nt.organ and getattr(nt.pc, 'case_spread', None) else None
            _sbo = (getattr(nt, 'sbox', None) or (None,) * (_sbx + 1))[_sbx] if _sbw else None
            _gxl = 1.0
            if _gx != 1.0:
                _gwc = T.rank_wind_class(nt.pc, (key, ratio, gain) + tuple(rest))
                eff_ratio *= _gx ** float(_gwc.wind_pitch_exp)
                _gxl = _gx ** float(_gwc.wind_level_exp)
            _pps = getattr(props, 'partial_phase_spread', 0.0)
            _prng = random.Random(int(round(nt.on * 1e6)) * 151 + nt.note * 19 + nt.ch) if _pps > 0.0 else None
            _ushare = getattr(props, 'unison_shares_phase', False)
            # ...AND ON A CLASS WITH CHOIRS, ITS CHOIR'S OWN WIRE (tonelib.
            # choir_stiffness, choir_partial_hz): the same string register.
            # Strings builds, so a free choir and a drawn one are one string
            _cho = T.choir_of(props, key)
            _cB = rank_B * T.choir_stiffness(props, _cho, nt.note) if _cho else rank_B
            for m in range(1, props.max_harmonic+1):
                _hh = string_partial(props, nt.f0, eff_ratio, m, _cB)
                if _hh is None: break
                h, hf = _hh
                if _cho:
                    hf += T.choir_partial_hz(props, _cho, nt.note, m)
                if hf > SR/2: break
                hv = hv_sub(m)
                if hv == 0.0: continue
                # ...an aliasing sweep's harmonic on its own folded row
                if _als is not None:
                    em.bend_row = _als[m - 1] if m - 1 < len(_als) else -1
                # each partial's own jitter where the voice says so (a snare's
                # wires are noise, its head is not); else the note's
                nt.sjit = rp.partial_jitter(m) if _pjit else sjit_n
                # PER-PARTIAL ARRIVAL. A struck plate's middle spectrum
                # arrives hundreds of ms after the strike (see
                # SynthProperties.bloom_delay_for). This DELAYS the partial --
                # its fade and its decay together -- rather than stretching
                # its fade, which would leave it decaying while it faded in.
                pdelay = props.bloom_delay_for(hf)*SR
                pfade = fade_r
                # A PIPE'S UPPER HARMONICS SPEAK FIRST (SynthProperties.
                # speech_harmonic_exp): harmonic m builds in m^-exp of the
                # speech, the fundamental slowest -- the jet catches the
                # upper modes before the pipe settles on its note
                _she = getattr(_sc, 'speech_harmonic_exp', 0.0)
                # ...the exponent moving with the register (tonelib.
                # speech_harmonic_exp_per_octave): a bandoneon's bass
                # blooms, its treble barely
                _sho = getattr(_sc, 'speech_harmonic_exp_per_octave', 0.0)
                if _sho:
                    # ...and never past together: a reed's upper harmonics
                    # do not lead its note, so above where the bloom runs
                    # out they all speak at once
                    _she = min(0.0, _she + _sho * math.log2(max(_f0s, 1.0) / 415.0))
                if _she and m > 1:
                    # ...counted up to speech_harmonic_cap: a reed's whole
                    # upper spectrum waits on its swing together
                    _shc = getattr(_sc, 'speech_harmonic_cap', None)
                    pfade = max(1.0, fade_r * (min(m, _shc) if _shc else m) ** (-_she))
                # ...AND ITS RELEASE IS ITS OWN, band by band (tonelib.
                # release_band_scale): as the wind falls each band rings down at
                # its own mode's rate (and with the scatter a class voices)
                prel = rel_r * T.release_band_scale(_sc, key, nt.note, m) if _own else rel_r
                dbps, logr, aftL, logrA = partial_decay(rp, nt.f0, m)
                # What the instrument radiates toward here: directivity at
                # this partial's frequency, less what the air ate on the way.
                # The head model is applied on top of it, not instead of it.
                # An organ rank's aperture follows its own pipe, not the
                # class: scaling makes ka = 0.105 * harmonic whatever the
                # note, so the fundamentals go everywhere and the upperwork
                # is aimed. Everything else uses its fixed aperture.
                em.radius = (props.pipe_radius(nt.f0*eff_ratio)
                              if nt.organ and hasattr(props, 'pipe_radius') else None)
                gM = hv*gain*props.radiation_gain(hf, radius=em.radius)
                if _gxl != 1.0:
                    gM *= _gxl
                if _hx is not None:              # (its tone at the wind: the stop's answer)
                    gM *= float(T.harmonium_pressure_gain(_sc, m, _hp))
                if _sbw:                         # (the Swell's box: its band's row, its colour)
                    _bk = T.organ_box_band(nt.pc, hf)
                    em.bend_row = _wbase + _bk
                    if _sbo is not None:
                        gM *= float(T.organ_box_gain(nt.pc, hf, _sbo, _sbx)
                                    / T.organ_box_gain(nt.pc, nt.pc.swellbox_band_hz[_bk], _sbo, _sbx))
                if _cdv is not None:             # (its case's planes, and its open front's projection)
                    gM *= T.organ_case_gain(nt.pc, _cdv, hf)
                    em.case_q = T.organ_case_q(nt.pc, _cdv, hf)
                    gM *= math.sqrt(em.case_q)
                if em.hbox is not None:          # (its box's colour and the Metaphone's felt)
                    gM *= float(T.harmonium_box_tone(_sc, hf, em.hbox[0], em.hbox[1],
                                                     getattr(props, 'harmonium_metaphone_hz', None)))
                gL = gM*props.hrtf_gain(hf, nt.li); gR = gM*props.hrtf_gain(hf, nt.ri)
                cvp = cv_r * _cp.chiff_harmonic_gain(h)   # roll chiff off the upper harmonics
                if mls > 0.0:
                    mlo = props.mode_lock_offset_for(m)
                    _TB[0], _TB[1], _TB[2] = (mlo, props.mode_lock_time, props.mode_lock_time*6.0) \
                                             if mlo else _TBN
                vb = props.voice_vibrato(nt.f0, 0)
                _VB[0], _VB[1], _VB[2] = vb if vb else (0.0, 5.5, 0.0)
                # Each player enters at their own instant. `non` is already a
                # PER-PARTIAL column -- the organ has always used it that way,
                # giving each drawn rank its own speech time -- so a section's
                # entry scatter costs nothing but the offset. Capped at a
                # quarter of the note so a short one cannot start after it ends.
                em.player = 0
                non_m = non_r + (min(onsets[0], 0.25*dur)*SR if onsets else 0.0)
                # Each mode's sign comes from where the stick landed relative
                # to its nodes; see SynthProperties.strike_phase_spread.
                sps = props.strike_phase_spread
                mph = (math.pi*random.getrandbits(1)*sps) if sps > 0.0 else 0.0
                # A MODE'S OWN PHASE (SynthProperties.mode_phase): where the
                # waveform puts it -- the electric pianos' harmonics at the
                # phases their pickup gives them, so the wave has its real
                # shape (flat against the slot's maximum, not peaky), and a
                # layer whose term is negative half a turn round, so layers
                # at one pitch sum to a signed envelope
                _mph = getattr(rp, 'mode_phase', None)
                if _mph is not None:
                    mph += _mph(m)
                elif getattr(rp, 'hammer_phase', False) and getattr(rp, 'hammer_model', False):
                    # ...or the hammer's (GrandPianoProperties.hammer_phase): its contact
                    # force's phase at the partial (native/voice.c's mode_phases)
                    mph += rp.hammer_phase_of(m)
                if _prng is not None:
                    # each partial its own phase (SynthProperties.partial_phase_spread)
                    mph += 2.0 * math.pi * _pps * _prng.random()
                _mph_course = mph
                # ...and how hard this stroke caught it (SynthProperties.stroke_scatter)
                if getattr(rp, 'stroke_scatter', False):
                    _ssd = rp.stroke_scatter_db(m)
                    if _ssd > 0.0:
                        _sk = 10.0 ** (random.gauss(0.0, _ssd) / 20.0)
                        gL *= _sk; gR *= _sk; gM *= _sk
                # THE QUILL CATCHES BEFORE IT LETS GO (tonelib.HarpsiBase.
                # pre_pluck_s): the string already moving, quietly, while the
                # plectrum pushes it; the pluck proper at the slip, a snap,
                # its phase continuing the catch's
                if hasattr(rp, 'pre_pluck_s') and m <= rp.pre_pluck_partials:
                    _tp = rp.pre_pluck_s(nt.f0) * SR
                    _gp = 10.0 ** (rp.pre_pluck_db / 20.0)
                    emit_partial(2*math.pi*hf/SR, gL*_gp, gR*_gp, gM*_gp, hf, non_m, non_m + _tp,
                                 _tp, rp.pre_pluck_snap_s*SR, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0,
                                 cc_r, nt.crl, nt.sjit, nt.csc, gr, cr, ph0=mph)
                    mph += 2*math.pi*hf/SR * _tp
                    non_m += _tp
                    pfade = min(pfade, rp.pre_pluck_snap_s*SR)
                elif hasattr(rp, 'pre_pluck_s'):
                    # the partials past the catch's: they start at the slip too
                    _tp = rp.pre_pluck_s(nt.f0) * SR
                    mph += 2*math.pi*hf/SR * _tp
                    non_m += _tp
                    pfade = min(pfade, rp.pre_pluck_snap_s*SR)
                # THE SINGLE STRING's TWO MODES (GrandPianoProperties.polarization):
                # the two-stage decay as the two modes it is, a row each -- the
                # fast with the blow's chiff, the slow at its own rate and
                # frequency -- started in phase
                _pol = getattr(rp, 'polarization', None)
                _pz = _pol(nt.f0, m, dbps, aftL, hf) if (_pol is not None and aftL > 0.0) else None
                if _pz is not None:
                    for _iz, (_shz, _dbz, _dfz) in enumerate(_pz):
                        _hfz = hf + _dfz
                        _lrz = math.log(T.db_ratio(_dbz)) if _dbz > 0 else 0.0
                        emit_partial(2*math.pi*_hfz/SR, gL*_shz, gR*_shz, gM*_shz, _hfz, non_m, nt.noff, pfade, prel,
                                     chiff_r, _lrz, 0.0, 0.0, rp.sustain_level, cvp if _iz == 0 else 0.0, cc_r, nt.crl,
                                     nt.sjit, nt.csc, gr, cr, ph0=mph)
                else:
                    emit_partial(2*math.pi*hf/SR, gL, gR, gM, hf, non_m, nt.noff, pfade, prel, chiff_r,
                                 logr, logrA, aftL, rp.sustain_level, cvp, cc_r, nt.crl, nt.sjit, nt.csc,
                                 gr, cr, ph0=mph)
                em.case_q = 1.0                  # (the case's projection is this partial's alone)
                # THE WIND'S SKIRT on this partial (see WIND): a noise band
                # at its frequency, its envelope and damper, no chiff of its
                # own, no room images (the tail still hears it)
                # WHOSE wind: the rank's own pipe if it has one (a reed, a
                # trumpet on its reed pipe), else the spectrum it borrows if
                # that is a pipe's (the flute 8 is a stopped pipe), else the host's
                _wsrc = rp if rp is not props else (
                    spv if (spv is not None and getattr(spv, 'wind_skirt_db', None) is not None)
                    else rp)
                # ...or a PLAYED pipe's, always (wind_skirt_always: a recorder's
                # harmonics flutter whatever TUNING_WIND says), rising with
                # the harmonic number (wind_skirt_harmonic_db)
                _walw = getattr(_wsrc, 'wind_skirt_always', False)
                _wsk = getattr(_wsrc, 'wind_skirt_db', None) if ((WIND and nt.organ) or _walw) else None
                if _wsk is not None and m <= WIND_PARTIALS:
                    _wg = 10.0 ** ((_wsk + _wsrc.wind_skirt_harmonic_db * math.log2(m)) / 20.0) \
                        * (1.0 if _walw else WIND_SCALE)
                    _cbw_keep = (_CBW[0], _CBW[1])
                    # its width: the wider of a floor in Hz (wind_skirt_hz) and a
                    # fraction of the partial's own frequency (wind_skirt_rel: a
                    # resonance of constant Q is wider the higher it is)
                    _wrel = getattr(_wsrc, 'wind_skirt_rel', None) or 0.0
                    _CBW[0], _CBW[1] = -max(float(_wsrc.wind_skirt_hz) / hf, float(_wrel)), 0.0
                    em.no_reflections = True
                    emit_partial(2*math.pi*hf/SR, gL*_wg, gR*_wg, gM*_wg, hf, non_m, nt.noff, pfade,
                                 prel, chiff_r, logr, logrA, aftL, rp.sustain_level, 0.0, cc_r,
                                 nt.crl, 0.0, nt.csc, gr, cr)
                    # THE ATTACK'S RUSH (wind_attack_db): a reed's tongue
                    # beats before its resonator has hold of it, and the wind
                    # rushes past -- a burst of noise at the onset, louder
                    # than the sustained skirt, wider, and dying away on its
                    # own: a decay with no sustain, so it ends where it should
                    # however long the key is held, live as in a file.
                    _wad = getattr(_wsrc, 'wind_attack_db', None) if WIND_ATTACK else None
                    if _wad is not None:
                        # ...falling up the keyboard (wind_attack_slope, dB an
                        # octave above middle C)
                        _wad = float(_wad) - float(_wsrc.wind_attack_slope) * math.log2(nt.f0 / 261.6)
                        _ag = _wg * 10.0 ** (_wad / 20.0)
                        _CBW[0] = -max(float(_wsrc.wind_skirt_hz) / hf,
                                       float(_wsrc.wind_attack_rel))
                        _alr = math.log(T.db_ratio(float(_wsrc.wind_attack_dbps)))
                        emit_partial(2*math.pi*hf/SR, gL*_ag, gR*_ag, gM*_ag, hf, non_m, nt.noff,
                                     float(_wsrc.wind_attack_fade_s) * SR, rel_r, chiff_r,
                                     _alr, 0.0, 0.0, 0.0, 0.0, cc_r, nt.crl, 0.0, nt.csc, gr, cr)
                    _CBW[0], _CBW[1] = _cbw_keep
                    em.no_reflections = False
                # THE LATE ARRIVAL. A second copy of this partial, quieter
                # and starting pdelay later: the cascade adds energy to the
                # middle of the spectrum rather than holding the middle back.
                # See SynthProperties.bloom_gain.
                if pdelay > 0.0 and props.bloom_gain > 0.0:
                    bg = props.bloom_gain_for(hf)
                    # It SWELLS, it does not spike. Given the same fast onset
                    # as the partial it accompanies, a copy loud enough to
                    # matter simply becomes the loudest thing in the note and
                    # the envelope's peak moves off the hit -- the laggy start
                    # again. Fading it in over its own arrival time lets it
                    # add energy late without ever being an event of its own.
                    # Each late arrival on its own schedule: a band that
                    # rises together is a filter sweep, not a cascade.
                    sc = props.bloom_scatter
                    pd = pdelay*(1.0 - sc + 2.0*sc*random.random()) if sc > 0.0 else pdelay
                    bfade = max(1e-4, min(props.bloom_swell*pd/SR, 0.45*dur))*SR
                    em.late_copy = True
                    # ...AND FALLS AT ITS OWN RATE where the voice sets one
                    # (bloom_decay_dbs: a tanpura's jawari swirl is a burst
                    # in its band, risen and gone within a second while the
                    # string rings on), as the feedback copy below does
                    _bdb = getattr(props, 'bloom_decay_dbs', 0.0)
                    if _bdb > 0.0:
                        _blr = math.log(T.db_ratio(_bdb))
                        emit_partial(2*math.pi*hf/SR, gL*bg, gR*bg, gM*bg, hf, non_m+pd, nt.noff,
                                     bfade, rel_r, chiff_r, _blr, _blr, 0.0, 0.0,
                                     cvp, cc_r, nt.crl, nt.sjit, nt.csc, gr, cr)
                    else:
                        emit_partial(2*math.pi*hf/SR, gL*bg, gR*bg, gM*bg, hf, non_m+pd, nt.noff,
                                     bfade, rel_r, chiff_r, logr, logrA, aftL, rp.sustain_level,
                                     cvp, cc_r, nt.crl, nt.sjit, nt.csc, gr, cr)
                    em.late_copy = False
                # FEEDBACK (tonelib.Feedback: GS 30.8, 31.8): the loop's
                # partial and its own series, a late copy swelling in at the
                # loop's onset and held, sinking at its own rate, until the
                # note is let go -- at the fundamental's pluck level, so it
                # does not inherit this partial's own
                _fbk = props.feedback_harmonic(nt.f0) if hasattr(props, 'feedback_harmonic') else 0
                if _fbk and m % _fbk == 0:
                    _fbs = dict(props.feedback_series).get(m // _fbk, 0.0)
                    _fon = non_m + props.feedback_delay_s * SR
                    if _fbs > 0.0 and _fon < nt.noff and hv > 0.0:
                        _fs = props.feedback_gain * _fbs * hv_sub(1) / hv
                        _fdb = props.feedback_dbs
                        _flr = math.log(T.db_ratio(_fdb)) if _fdb > 0 else 0.0
                        em.late_copy = True
                        emit_partial(2*math.pi*hf/SR, gL*_fs, gR*_fs, gM*_fs, hf, _fon, nt.noff,
                                     max(1e-4, props.feedback_swell_s)*SR, rel_r, chiff_r,
                                     _flr, _flr, 0.0, 0.0, cvp, cc_r, nt.crl, nt.sjit, nt.csc, gr, cr)
                        em.late_copy = False
                transverse.append((hf, hv, dbps))
                # A DRONE IS THE PART, NOT THE NOTE: emit it once for the
                # channel, spanning its whole range, and skip it on every
                # later note. See SynthProperties.unison_spans_part.
                _spans_part = getattr(props, 'unison_spans_part', False)
                _pi, _pspan = _phrase_of(nt.ch, nt.on) if _spans_part else (0, None)
                _uv = () if (_spans_part and (nt.ch, _pi) in _SPANNED) \
                    else props.unison_voices(nt.f0, m, dbps)
                _udrop = getattr(props, 'unison_drop_late', False)
                _ofm = getattr(props, 'unison_onset_fraction_max', 0.25)
                for ui, (gm, off_hz, dr, ud, uph) in enumerate(_uv):
                    # A STRIKE THE NOTE DOES NOT REACH, OR THAT MISSES THIS
                    # MODE, IS NOT EMITTED (unison_drop_late: a telephone's
                    # clapper strikes for as long as the ring is written,
                    # and each stroke rings one gong) -- not moved to the
                    # note's end, where a short ring's later strokes piled
                    if _udrop and (gm <= 0.0 or (onsets and ui + 1 < len(onsets)
                                                 and onsets[ui + 1] >= _ofm * dur)):
                        continue
                    vb = props.voice_vibrato(nt.f0, ui + 1)
                    _VB[0], _VB[1], _VB[2] = vb if vb else (0.0, 5.5, 0.0)
                    uf, ulr = unison_partial(hf, off_hz, dr, ud)
                    if uf <= 0 or uf > SR/2: continue
                    ugL, ugR = gL*gm, gR*gm
                    if seats and ui + 1 < len(seats):
                        # this player's chair, not the section's centre. The
                        # shadow is read at the NOMINAL harmonic, as the main
                        # voice's is -- a few cents of detune moves it by
                        # nothing, and the two renderers must agree.
                        sli, sri, sld, srd = seats[ui + 1]
                        em.pos_x = props.section_position_x(ui + 1)
                        ugL = gM*gm*props.hrtf_gain(hf, sli)
                        ugR = gM*gm*props.hrtf_gain(hf, sri)
                        _DL[0] = sld*SR; _DL[1] = srd*SR
                    em.player = ui + 1
                    # How late an extra voice may enter is a property: a
                    # section's scatter must not begin after a short note
                    # ends, but a telephone's clapper strikes for the whole
                    # ring. See SynthProperties.unison_onset_fraction_max.
                    non_u = non_r + (min(onsets[ui+1], _ofm*dur)*SR
                                     if (onsets and ui+1 < len(onsets)) else 0.0)
                    noff_u = nt.noff
                    if _spans_part:
                        # The channel's whole range, not this note's. Emitted
                        # only once per channel -- see the guard above.
                        non_u = _pspan[0]*SR
                        noff_u = _pspan[1]*SR
                    emit_partial(2*math.pi*uf/SR, ugL, ugR, gM*gm, uf, non_u, noff_u, pfade, nt.rel, nt.chiff,
                                 ulr, logrA, aftL, props.sustain_level, cvp, nt.cc, nt.crl, nt.sjit, nt.csc, gr, cr,
                                 2*math.pi*uph + (_mph_course if _ushare else
                                                  2.0 * math.pi * _pps * _prng.random()
                                                  if _prng is not None else 0.0))
                _VB[0], _VB[1], _VB[2] = 0.0, 5.5, 0.0    # main voice only within this harmonic
                em.player = 0
                em.pos_x = getattr(props,'position_x',0.0)
                if seats:
                    _DL[0] = seats[0][2]*SR; _DL[1] = seats[0][3]*SR
    return gain


def _note_release_click(props, nt, A, _REL_JACKS, cdb, emit_partial, gain, random, rankev_of):
    """THE KEY-UP'S CLICK (release_click_db): the jack's fixed modes at
    note-off, riding the note's gain."""
    if cdb is not None and props.release_click_modes:
        cg = gain * (10.0 ** (cdb / 20.0))
        cdec = math.log(T.db_ratio(props.release_click_decay_db))
        # ONE CLICK A JACK (tonelib.HarpsichordProperties.jack_offset_ms): on
        # a voice with choirs, every stop drawn at the key-up has its own
        # jack falling back, at its own offset and its own phase -- in phase
        # a few ms apart, identical clicks would comb. Otherwise one click.
        _jacks = [(0.0, None)]
        if nt.organ and getattr(props, 'string_choirs', None) and nt.organ_key in rankev_of:
            _jacks = [(T.contact_offset_s(props, r[0], nt.note), r[0]) for r in props.stop_ranks
                      if next((v for t, v in reversed(rankev_of[nt.organ_key][r[0]]) if t <= nt.key_off), 0.0) >= 0.5]
        for _jo, _jr in _jacks:
            _j0 = len(A['om'])
            import zlib as _zl
            _jph = (random.Random(_zl.crc32(("%s|%d|click" % (_jr, nt.note)).encode())).random()
                    * 2.0 * math.pi) if _jr is not None else 0.0
            for chz, camp in props.release_click_modes:
                if chz >= SR / 2:
                    continue
                a_ = cg * camp * props.radiation_gain(chz)
                # A floor of its own, relative to the NOTE's gain rather than an
                # absolute level, so a quiet note does not keep its mechanism
                # after its tone has gone. That is exactly what a voice whose
                # CC11 was misread as expression sounded like -- all clicks and
                # no instrument -- because the note's partials were culled and
                # the mechanism, having no floor, was not.
                if a_ < 3e-3 * gain:
                    continue
                _non = nt.noff + _jo * SR
                emit_partial(2 * math.pi * chz / SR, a_ * props.hrtf_gain(chz, nt.li),
                             a_ * props.hrtf_gain(chz, nt.ri), a_, chz,
                             _non, _non + props.release_click_s * SR,
                             max(1e-4, 0.0005) * SR, max(1e-4, 0.002) * SR, nt.chiff,
                             cdec, cdec, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, nt.csc, -1, 0,
                             ph0=_jph)
            # whose jack: live's organ path stamps the drawn stops' own
            if _jr is not None and len(A['om']) > _j0:
                _REL_JACKS.append((_j0, len(A['om']), _jr, _jo))


def _prepare(path, tuner='hybrid440', sink=None, natural=None):
    """Parse + tune + build the full partial table (the one-time cost). Returns a
    dict of contiguous arrays ready for synth_window(); reused by render() (one
    full window) and play.py (streamed windows)."""
    # THE EMITTER (_Emitter): made first, so the note's settings can be bound
    # on it where they are introduced (em.channel, em.bend_row...)
    em = _Emitter()
    lib = ensure_lib(); lib.synth_voice.restype = None
    import random; random.seed(0)   # per-note pitch/timing jitter, deterministic (as the reference seeds)
    # one directivity cache with the engine's, where it plays notes (tonelib.Q_SHARED)
    if NATIVE_TONE != 'off':
        import native as _NVQ
        _dq = _NVQ.lib()
        T.Q_SHARED = _dq.nv_sphere_mean if _dq is not None else None
    else:
        T.Q_SHARED = None
    T.RND_STREAM.seed(0)            # ...and the [RND] drum strikes' (tonelib.RandomStrike)
    FREQ = tuning_table(tuner)
    FREQ_E = _prep_eastern_tuning(FREQ, tuner)
    _RIG[0], _RIG[1], _RIG[2] = FREQ, tuner, natural
    ch_prog, ch_progs, notes, ccs, total, legato, pws, (ats, pts, sotas, _sys) = parse(path)
    _DEDIT = _sys.get('dedit') or {}
    _EFXEV = (_sys.get('efx') or []) if os.environ.get('TUNING_GS_EFX', '1') not in ('0', 'off', '') else []
    # THE CONTROLLER MATRIX's timelines (parse: ctrlmatrix) -- amplitude, and
    # LFO1 amplitude depth -- per channel
    _CMXEV = _sys.get('cmx') or dict(amp={}, tva={}, pitch={}, cutoff={}, tvf={}, rate={}, vib={})

    def _cmx_at(_k, _c, _t, _d=0.0):
        """The controller matrix's value _k on channel _c in force at _t."""
        _v = _d
        for _et, _ev in _CMXEV[_k].get(_c, ()):
            if _et > _t + 1e-9:
                break
            _v = _ev
        return _v
    _EFXN = [None]          # this note's insertion-effect chain (gsefx.chain), or None
    _EFX_CH = {}            # channel -> its first EFX chain: what is set once (amp, cabinet, flanger)
    # ...and the parts on a type with a bus of its own (efxbus), each over the
    # whole file -- found from the timeline up front, not at a part's first
    # effect note, for a part may come to it later in the song
    _BUS_CH = {}
    if _EFXEV and not MOOG_NEUTRAL:
        for _bc in sorted({ev[1] for _, ev in _EFXEV if ev[0] == 'part'}):
            _bs = _GSX.bus_setup(_EFXEV, _bc, SR)
            if _bs is not None:
                _BUS_CH[_bc] = _bs
    _USET = _sys.get('uset') or {}
    rpns, master, gmon = _sys['rpns'], _sys['master'], _sys['gmon']
    _pwseq = _sys['pwseq']

    _MTS_TL = _prep_gm2_store(_sys, gmon, notes, rpns, tuner)
    _RIG[3] = {id(_tl[0][1]) for _tl in _MTS_TL.values() if _tl}      # (natural_for: a channel not retuned)
    _RIG[4] = min((_t for _t, _q in gmon), default=None)             # (...and the file's first reset: none after it)

    # Read by helpers made below and filled by the note loop: bound here so a
    # pass that makes a helper can hand it the object.
    _SYM_CH = {}                # channel -> the props of its sympathetic strings
    _DAMP_OPEN = [None]         # the half-pedalled note being emitted (damper.py)
    _DAMP_TRACKS = []           # (row0, row1, f0, first block, its track, its rows' onsets)

    (_SND_TL, _snd_d) = _prep_sound_controls(_CMXEV, _cmx_at, _sys, gmon)
    # A MESSENGER-MODE CHANNEL's KNOBS AT AN ONSET (CC86: parse's msgr): each
    # set since the last back-to-its-own (a new tone, a reset), as _snd_d reads
    _MSGR_TL = {_c: sorted(_ev, key=lambda e: (e[0], e[1])) for _c, _ev in _sys.get('msgr', {}).items()}

    def _msgr_at(_c, _t):
        _st = {}
        for _et, _q, _k, _v in _MSGR_TL.get(_c, ()):
            if _et > _t + 1e-9:
                break
            if _k is None:
                _st = {}
            else:
                _st[_k] = _v
        return _st

    def _F(_c, _t):
        """This channel's 128-key table at time _t: FREQ unless under gm2."""
        _tl = _MTS_TL.get(_c)
        if not _tl:
            return FREQ
        _i = _bisect.bisect_right([_x[0] for _x in _tl], _t + 1e-9) - 1
        return _tl[max(0, _i)][1]

    def _F_SYM(c, t):
        """The table a channel's SYMPATHETIC strings are tuned in: _F's, or
        under a secondary tuning the raga's for an Indian instrument (FREQ_E)."""
        if FREQ_E is not None and getattr(_SYM_CH.get(c), 'tuning_family', None) == 'indian':
            return FREQ_E
        _t = _F(c, t)
        return natural_for(_SYM_CH.get(c), _t) or _t

    notes = _prep_notes_off(ccs, notes)

    (_MONO_CUT, _MONO_SLUR, notes) = _prep_mono_mode(ccs, gmon, notes, total)
    notes = _prep_prolongement(ccs, notes, total)


    _OTUN = _prep_octave_tuning(notes, sotas)

    def _pressure_of(ch, note, on, off):
        """This note's pressure, 0..1: the time-weighted MEAN over its span.

        NOT A NOTE-ON SNAPSHOT, which is what CC7/CC11/CC10 get from cv() and
        is wrong here for a reason that is in the name. Pressure is applied
        AFTER the key is already down -- channel aftertouch almost always
        arrives mid-note and polytouch always does -- so a value read at
        note-on is the PREVIOUS note's.

        Collapsing a gesture to one number per note is the honest limit of the
        file path, and it is the same limit CC7 already sits behind: a swell
        WITHIN a held note is not rendered offline. The mean is the collapse
        that preserves the note's energy.
        """
        ev = pts.get((ch, note)) or ats.get(ch)
        if not ev or off <= on:
            return 0.0
        ev = sorted(ev)
        acc = 0.0; v = 0.0; t0 = on
        for t1, val in ev:
            if t1 >= off:
                break
            if t1 > t0:
                acc += v * (t1 - t0); t0 = t1
            elif t1 <= on:
                pass
            v = val / 127.0
            if t1 <= on:
                t0 = on
        acc += v * (off - t0)
        return max(0.0, min(1.0, acc / (off - on)))
    N = int(total*SR) + SR; nblk = N // BLK + 2
    (_lyr, _parts, _tess) = _prep_choir_parts(notes, path)
    notes = _prep_console_notes(ccs, ch_progs, notes, nblk)      # (a console organ: pipe-key notes)
    (Grows, Srows, _laws, crow_of, grow_of, rankev_of, sh) = _prep_organ_rows(_CMXEV, ccs, ch_progs, nblk,
        notes)
    _prep_console_rows(Grows, grow_of, crow_of, rankev_of, nblk)
    sh = _prep_swell_law(Srows, _laws, sh)
    em.hwind = {}                   # (the harmonium's halves' pressures, Pa at block edges: note-on reads them)
    (_WROWS, wrow_key) = _prep_chest_wind(Grows, ch_progs, grow_of, nblk, notes, rankev_of, ccs, em.hwind)
    _BREATH = _prep_breath(ch_progs, crow_of, nblk)
    G = np.ascontiguousarray(np.array(Grows if Grows else [[1.0]],np.float32))
    S = np.ascontiguousarray(np.array(Srows if Srows else [[1.0]],np.float32))

    (_BGEST, _BTUN, _MEEND_CH, _mpe_member, _pitch_stream) = _prep_pitch_bend(_CMXEV, _cmx_at, _pwseq, _sys,
        gmon, master, nblk, notes, pws, rpns)
    (BCrows, BRrows, _MEEND_AT, brow_of) = _prep_bend_rows(FREQ_E, _BGEST, _F, _MEEND_CH, _pwseq, nblk,
        notes, rpns)
    (_BLrows, bbrow_of) = _prep_breath_rows(BCrows, BRrows, _BREATH, brow_of, nblk)
    em.bbrow_of = bbrow_of          # (the engine's note: its breath's own row, NoteIn.bbr)
    wrow_of = _prep_wind_rows(BCrows, BRrows, _BLrows, _WROWS, nblk, wrow_key)
    _MPE_AT = _prep_mpe_pitch(BCrows, BRrows, _mpe_member, _pitch_stream, nblk, notes)
    _PN_AT = _prep_per_note_pitch(BCrows, BRrows, _BGEST, _F, _OTUN, _sys, nblk, notes)
    _prep_class_contour(BCrows, BRrows, _BGEST, _PN_AT, nblk, notes)
    _SIREN_AT = _prep_siren(BCrows, BRrows, _BLrows, _F, _mpe_member, ats, ccs, nblk, notes, pts)
    _SCAN_CH = _prep_scanner_channels(BCrows, BRrows, ccs, nblk, notes)
    _LROW = _prep_channel_fader(BCrows, BRrows, _BLrows, _CMXEV, _MPE_AT, _PN_AT, _SCAN_CH, _SIREN_AT,
        _mpe_member, bbrow_of, brow_of, ccs, nblk, notes)
    wcombo = _prep_wind_combos(BCrows, BRrows, _BLrows, _MEEND_AT, _MPE_AT, _PN_AT, bbrow_of, brow_of, nblk,
        wrow_of)
    _CMX_TREM = _prep_matrix_tremolo(BCrows, BRrows, _BLrows, _CMXEV, _LROW, bbrow_of, brow_of, nblk, wrow_of)
    _ALIAS_AT = _prep_alias_sweep(BCrows, BRrows, nblk, notes)
    (BC, BL, BR) = _prep_bend_arrays(BCrows, BRrows, _BLrows, nblk)
    # partial table
    # THE COLUMNS AS DOUBLES, not lists: a list holds a pointer and a float
    # object a partial (32 bytes), array('d') the 8-byte double itself, and
    # Valkyries' 16M partials ran a 7 GB machine out of memory. A double is
    # what the list's float WAS, so the table converts to the same bits (and an
    # int, a sample index or a row, fits one exactly).
    # STREAMED (sink given): each note's rows go to sink(A, i0, i1) the moment
    # they are final -- when the next note flushes its sound controllers --
    # and the columns can let go of rows behind them (streamrender.PrefixCol,
    # indexed by global row as these are). See streamrender.
    if sink is not None:
        import streamrender as _SR
        _dcol_ = lambda k: _SR.PrefixCol(_dcol(k).typecode)         # noqa: E731
    else:
        _dcol_ = _dcol
    em.stream_row0 = None             # the note being emitted: its first row (streamed only)
    cols = {k:_dcol_(k) for k in ("az","dr","om","p0","aL","aR","aM","mch","px","pz","nf","non","noff","fa","re","ch","logr","logrA","aft","sus","cv","cc","crl","sj","csc","cbw","tbav","tau","tcut","gb","gt","gc","vd","vr","vp","vdl","delL","delR","gr","cr","br","p0R","pl","fx","mk","rdl","fmw","fmp","fmpR","nfr")}
    A = cols  # alias
    em.bend_row = -1               # per-note bend row, -1 = this note does not bend
    _TB = [0.0, 0.28, 1.8]   # per-note [tension_bend*attack_volume, settle_time, settle_cutoff]
    _GL = [0.0, 0.05, 0.0]   # per-note portamento [g = ftgt/fsrc - 1, tau, cutoff]
    _VB = [0.0, 5.5, 0.0]    # per-VOICE vibrato [depth fraction, rate Hz, phase rad]
    em.vibrato_delay = 0.0             # per-note vibrato delay, seconds (CC78); 0 = none
    em.snd_at = em.snd_rt = 0.0        # per-note CC73 and CC72 time scales, for the engine; 0 = none
    em.jitter_scale = 1.0              # per-note pitch-jitter frequency scale (1 + pitch_jitter), times a whole transposition
    _NYQ_OM = 0.98 * math.pi  # 0.49 SR: a transposed note's rows were placed under 0.45 SR before its scale
    em.transposed = False           # this note is transposed whole: only then is the guard on (other
                              # voices emit rows above it, as they always have)
    _DL = [0.0, 0.0]         # per-note per-ear HRTF envelope delay in samples (ITD)
    em.player = 0                # which player of a section this partial belongs to
    em.moog_filter_row = -1               # the Moog filter row of this note (moog.py), -1 = none
    em.moog_key = 0                # a Moog partial's oscillator * 4096 + harmonic, 0 = none
    em.no_reflections = False        # emit no room images for this partial (noise: see below)
    em.nsnap = None          # the voice as the C built it (_voice_native), while props are as built
    em.late_copy = False     # rows of a late copy (bloom): dr 0.75 direct, 0.25 an image -- see sympathetic.expand
    _RING = []          # [(first, end)] of each note's ring rows: off the wheel (live reads them too)
    _GRAIN_ROWS = []    # [(first, end)] of each note's grains: live keeps their own onsets
    _NOTE_ROW0 = []     # (first row, a stroke?) of each note in turn: stroke_rows, below
    em.ring_rows = False    # emitting ring rows: dr 0.9 direct, 0.1 an image -- see sympathetic.expand
    # A ROOM IMAGE'S EXTRA PATH, in samples: how much later than its direct
    # sound it starts and stops. Already in its `non`/`noff` here; recorded on
    # its own because live re-times every onset at stamp (a section's scatter
    # is drawn afresh per press) and has to know which part of an offset is
    # scatter to redraw and which is the room's, to keep.
    em.image_delay = 0.0
    # 1 -> 2 FM: OSC 1's angular frequency and the phase its fundamental partial
    # carries (moog.fm_coeffs), set while an FM'd OSC 2 is emitted. Each partial
    # gets OSC 1's phase anchor for its OWN onset and ear delays -- an image's
    # for an image -- exactly as OSC 1's partial there is anchored.
    em.fm_omega = 0.0; em.fm_phase = 0.0
    _MOOG_FT, _MOOG_KN, _MOOG_KROW = [], [], {}   # per-note rows, per-channel knobs
    # ...a knob row that MOVES (moog: KN, one entry a grid point): {row: [(grid,
    # knob row), ...]} -- a channel whose cutoff or resonance the file turns
    # while notes sound (a GS TVF NRPN sweep, CC74/71, the controller matrix's
    # cutoff), every Moog note on it reading the channel's knobs as they are
    _MOOG_KVAR = {}
    _KMOVES = {}

    def _kn_moves(_c):
        """True for a channel whose cutoff or resonance changes after it is
        first set: its Moog notes read a timeline (_MOOG_KVAR). A channel set
        once, or never, keeps its notes' constant rows."""
        if _c not in _KMOVES:
            _ts = {round(_et, 6) for _et, _q, _cc, _v in _SND_TL.get(_c, ()) if _cc in (71, 74)}
            _ts |= {round(_et, 6) for _et, _v in _CMXEV['cutoff'].get(_c, ())}
            _KMOVES[_c] = len(_ts) > 1
        return _KMOVES[_c]
    _MOOG_MPI, _MOOG_MPC, _MOOG_MPR = [], [], []   # per-note pitch rows (moog.pitch_rows)
    _MOOG_MKI, _MOOG_MPK, _MOOG_MPKN = [], [], [0]  # per-note shape rows (moog.shape_rows)
    _MF104 = []         # (first row, end row, settings): notes through the MF-104M (mf104.py)
    _GSDN = []          # (first row, end row, device, send): notes into the GS delay (gsdelay.py)
    em.gs_delay_open = None  # this note's (first row, send), closed where the next begins
    em.parallel_open = None  # a parallel type's note: (first row, part, its chain) -- copied to branch B where it closes
    _CC94 = {}          # channel -> [(t, value)] of CC94, the GS delay send, in order

    def _gsd_send(c, t):
        """The channel's DELAY SEND (CC94) in force at t, 0-1."""
        if c not in _CC94:
            _CC94[c] = [(et, v) for et, cc, v in in_order(ccs.get(c, [])) if cc == 94]
        v = 0
        for et, cv in _CC94[c]:
            if et > t + 1e-9:
                break
            v = cv
        return v / 127.0
    _CBW = [RAND_GRAN, 0.0]  # wash bandwidth: [fraction of partial f, absolute Hz]
    # Reflections cost about 7x the partials, since every one of them is
    # audible and nothing prunes. Worth it for a render you will listen to,
    # not for a batch. --no-reflect on the command line, or TUNING_REFLECT=0.
    REFLECT = (os.environ.get('TUNING_REFLECT', '1') not in ('0', 'off', '')
               and '--no-reflect' not in sys.argv)
    em.channel = 0               # MIDI channel of the note being emitted (stem/object export)
    _TONE_SEGS = {}          # channel -> its tones in order heard (gsefx.TONE_SEG)
    em.fader_row = -1               # its channel's fader row, if the fader moves under it (THE CHANNEL FADER)
    # Where this partial is actually radiating FROM. A section is not one
    # source: section_position_x seats each player at their own desk, and
    # rank_position_x stands each drawstop at its own place in the case. The
    # binaural mix has always honoured that -- it is where the interaural
    # delays come from -- so an object export that collapses a channel to one
    # point throws away placement the model already has.
    em.pos_x = 0.0; em.pos_z = 0.0  # metres, + = right / up
    # Azimuth of the receiver this partial is travelling to, radians. The
    # listener for a direct partial, the MIRRORED listener for an image. Only
    # the rotating speaker uses it, and only it knows the difference matters.
    em.azimuth = 0.0
    em.radius = None         # radiating aperture for THIS partial (organ ranks vary)
    # THE EARLY REFLECTIONS, REMEMBERED. reflection_terms (and hrtf_at at each
    # image) is a pure function of the partial's frequency, where its source
    # stands, and the values below -- the voice's directivity, the room, the
    # air -- and the same pitch from the same desk asks it the same question
    # every time the note sounds. Keyed by those VALUES, not by the voice
    # object: every note has an object of its own, so an object key never hits
    # (and holds them all alive), and an id() key hits a dead note's recycled
    # id -- which is how a first version of this got 0.2% of Mars's levels
    # wrong. Kept for this render only, where the room cannot change.
    _REFL = {}
    # How much power the sources actually put INTO the room, per octave, which
    # is what the diffuse tail is excited by. Accumulated on the direct partials
    # only: a reflection is that same power heard again, not more of it.
    ROOM_BANDS = (63.0, 125.0, 250.0, 500.0, 1000.0, 2000.0, 4000.0, 8000.0, 16000.0)
    _QACC = [[0.0, 0.0] for _ in ROOM_BANDS]   # [sum a^2, sum a^2/Q] per band
    # PLAYED BACKWARDS (tonelib.ReverseCymbalProperties): (the note's onset,
    # its arrival), in samples, while such a note emits; None otherwise.
    em.reverse = None
    REV_FLOOR = math.log(1e5)    # a reversed decay starts 100 dB under its arrival

    # THE EMITTER (_Emitter, above): the names it reads, handed to it as the
    # same objects; what is bound later is handed over where it is bound.
    em.A = A
    em.REFLECT = REFLECT
    em.REV_FLOOR = REV_FLOOR
    em.ROOM_BANDS = ROOM_BANDS
    em._CBW = _CBW
    em._DL = _DL
    em._EFXN = _EFXN
    em._GL = _GL
    em._NYQ_OM = _NYQ_OM
    em._QACC = _QACC
    em._REFL = _REFL
    em._TB = _TB
    em._VB = _VB
    _reverse_partial = em._reverse_partial
    _reverse_rows = em._reverse_rows
    emit_partial = em.emit_partial


    (_stroked, inner_ridge, notes, stroke_morph, stroke_mouth, stroke_pitch,
        stroke_tilt) = _prep_strokes(notes, _has_marker(path, ROLL_FIRST))

    choke_at = _prep_exclusive_classes(inner_ridge, notes)
    _SINGLE = _sys.get('single') or {}      # (ASSIGN MODE SINGLE's strikes: parse's single)

    _vbase = _prep_effort_baseline(notes)

    # ONE STRING PER NOTE. When a pitch is played again, it is the SAME string:
    # the damper lands, the key comes back down, and the plectrum plucks what it
    # just stopped. Two copies of one pitch cannot sound at once on one
    # instrument, and summing them is not a small error -- they beat against
    # each other and the new attack emerges out of the old note instead of out
    # of silence.
    #
    # It only became audible when the harpsichord's release grew from a 7 ms
    # gate to a 55 ms damper: repeated notes in Bach's writing land 3 ms after
    # their own note-off, so the old release ran 50 ms into the new note. Ben
    # heard it as "every other note having their attack/release squashed", which
    # is exactly what alternating repeated pitches would sound like.
    #
    # Only the RELEASE is clipped, never the note: the player has already lifted
    # the key, so what is cut is a tail the instrument would not have sustained
    # through a re-pluck anyway.
    (_PEDV_CH, _PED_CH) = _prep_damper_pedal(ccs, total)

    _SOFF_CH = _prep_sound_off(ccs)

    (_SOST_HELD, _soft_at) = _prep_sostenuto_soft(ccs, notes, total)

    (_PORTA_CTL, _porta_cc5_at, _porta_on_at) = _prep_portamento(ccs, total)

    _GLIDE_SRC = _prep_glide_sources(_PORTA_CTL, _porta_on_at, notes)

    (_CUT_OF, _GLISS, notes) = _prep_gliss(_F, _GLIDE_SRC, _MONO_SLUR, _porta_cc5_at, notes,
                                           no_cut=_has_marker(path, NO_CUT))

    (_damp_close, _damper_falls, _damper_lands, _pedal_damping_of, _pedal_spans_of,
        _sound_off) = _prep_damper_helpers(A, _DAMP_OPEN, _DAMP_TRACKS, _PEDV_CH, _PED_CH, _SOFF_CH, nblk,
        total)

    # THE STRINGS' NEXT NOTES, by channel (open_string_ring): onsets and the
    # string each note lies on, built the first time a voice asks
    _STR_NOTES = {}

    def _string_free(_c, _k, _on, _open, _cap):
        """When the string that open-string pitch _k is played on next sounds
        on channel _c after _on (a note from its open pitch up to the next
        string's): the string's ring is stopped there, as a re-strike stops it,
        and at the latest _cap s after _on."""
        if _c not in _STR_NOTES:
            _o = sorted((_n[2], _n[1]) for _n in notes if _n[0] == _c)
            _STR_NOTES[_c] = (np.array([x[0] for x in _o], float),
                              np.searchsorted(np.asarray(_open), [x[1] for x in _o], side='right') - 1)
        _t, _si = _STR_NOTES[_c]
        _s = int(np.searchsorted(_open, _k, side='right') - 1)
        _j = np.flatnonzero((_t > _on + 1e-9) & (_si == _s))
        _end = _on + _cap
        if len(_j):
            _end = min(_end, max(_on, _t[_j[0]] - RETRIGGER_FADE))
        return _end

    # (_next_same, each key's next strike: made below, once the drones are in)
    # THE ENGINE'S CHANNELS (native/channel.cpp), from the same events and
    # notes: 'check' asks each note's end, soft pedal and next strike of both
    _SONG = None
    if NATIVE_TONE == 'check':
        import native as _NV
        if _NV.lib() is not None:
            _mid = _NV.Midi(path) if isinstance(path, (str, mido.MidiFile)) else None
            if (_mid is not None and not _mid.error
                    and [_NV._ev_key(_e) for _e in _mid.notes()] != [_NV._ev_key(_e) for _e in notes]):
                # the passes that rewrite the notes past all-notes-off (a drum's
                # strokes, _prep_strokes; glissandi, _prep_gliss) are not the
                # engine's yet: its song from Python's notes, and counted
                READING_STATS[1] += 1
                _mid = None
            if _mid is not None and not _mid.error:
                # THE ENGINE READS THE FILE ITSELF (native/midi.cpp): its song from
                # its own reading, Python's beside it to compare
                READING_STATS[0] += 1
                _SONG = _mid.song(total, lambda _p, _d: program_trim(DrumProgram(_p) if _d else _p, _d,
                                                                   gs=_GS_FILE[0]),
                                  freq=FREQ, mts=_MTS_TL, btun=_BTUN, otun=_OTUN, faders=set(_LROW))
            else:
                _SONG = _NV.Song(ccs, notes, total, freq=FREQ, mts=_MTS_TL, btun=_BTUN, otun=_OTUN,
                                 faders=set(_LROW), trim=lambda _p: program_trim(_p, is_drum(_p), gs=_GS_FILE[0]),
                                 legato=legato, strokes=(stroke_pitch, inner_ridge))
                for (_c, _k), _ts in _SINGLE.items():
                    for _t in _ts:
                        _SONG.add_single(_c, _k, _t)
    if _SONG is not None:
        natural_song(_SONG)
    if _SONG is not None and rankev_of:
        _organ_rows_check(_SONG, rankev_of, Grows, Srows, sh, wrow_of, BRrows, BCrows, _BLrows, nblk)
    # Occurrence index per (channel, note) in ONSET order -- the same key
    # _legato_ticks used, so a note found in seconds here is the note it judged
    # in ticks there.
    _occ = {}
    # CONSONANTS AS THEIR OWN EVENTS. They cannot ride the vowel's partials --
    # a voice has nothing at 6 kHz to scatter into an /s/ -- so each onset
    # consonant becomes a short band of noise of its own, ENDING where the vowel
    # begins. That placement is the point: a singer puts the consonant before
    # the beat so the vowel lands on it, and a consonant played ON the beat
    # drags the whole line late.
    cons_bursts = []
    _CONS_SRC = {}
    _LESLIE_CH = {}
    _LES_MICS = set()           # (the rotary channels whose CC82 timeline is attached)
    _FILTER_CH = {}     # channel -> its moving filter (efxfilter.Channel)
    # THE FREE-STRING REGISTER: channel -> its class's strike list and setup,
    # and the strike whose rows are being emitted (closed at the next note)
    _REG_CH = {}
    em.register_open = None
    _AMP_CH = {}
    _AMP_REF = {}
    _AMP_LV0 = {}       # the EFX level in a part's reference when it was taken (1 if none)
    _AMP_IMB = {}
    _CAB_CH = {}
    _EFXEQ_CH = {}      # a part's insertion-effect EQ, after its valve: {ch: eq}
    _TREM_CH = _prep_tremolo_channels(_CMXEV, _CMX_TREM, _cmx_at)
    # The harmonium's Tremolo stop: channel -> (rate, depth, stereo), and the
    # row spans of the notes that sounded with it drawn. Per NOTE, because it
    # is a stop and not a panel knob -- tremolo.expand takes the row mask.
    _HTREM_CH = {}; _HT_ROWS = []; em.htrem_pending = None
    _CHORUS_CH = {}     # channel -> (CC93 send 0..1, cents tuple)
    _REVERB_CH = {}     # channel -> CC91 send as a DISTANCE MULTIPLE
    _C91D = {}          # channel -> its first CC91 as that multiple, or None
    # ...and the channels whose CC91 moves, by onset (send_steps)
    _REVERB_STEPS = send_steps(ccs, SR, GM_DEFAULT_REVERB)
    em.onset = 0.0     # the onset, seconds, of the note being emitted

    _RNORM = {}

    def _refl_norm(f, px, pz, d, st=None):
        """sqrt(E(1) / E(d)), E = 1 + the images' energy against the direct,
        for the current voice at frequency f moved out by d (_src_dist).
        st: the voice's _refl_state, if the caller has it."""
        k = (round(f, 1), px, pz, em.radius, d) + (_refl_state(em.props) if st is None else st)
        g = _RNORM.get(k)
        if g is None:
            r = em.props.radiation_distance
            e = [1.0 + sum(rg * rg for rg, _, _ in em.props.reflection_terms(f, px * m, r * m, pz * m, em.radius))
                 for m in (1.0, d)]
            if len(_RNORM) >= PREP_MEMO_MAX:
                _RNORM.clear()
            g = _RNORM[k] = math.sqrt(e[0] / e[1])
        return g
    em._refl_norm = _refl_norm

    def _src_dist(ch, pr):
        """The source's distance as a multiple of its voice's own: the channel's
        first CC91 against GM's default 40, else the voice's reverb_distance,
        else 1 -- the number the send bus weights the room by (_REVERB_CH),
        so the reflections and the tail stand at one distance."""
        if ch not in _C91D:
            _c = [v for t, cc, v in in_order(ccs.get(ch, [])) if cc == 91]
            _C91D[ch] = (_c[0] / float(GM_DEFAULT_REVERB)) if _c else None
        d = _C91D[ch]
        if ch in _REVERB_STEPS:          # its CC91 at this note's onset (send_steps)
            d = float(step_at(_REVERB_STEPS[ch], int(round(em.onset * SR))))
        if d is None:
            d = getattr(pr, 'reverb_distance', None)
        return 1.0 if d is None else max(0.1, float(d))
    em._src_dist = _src_dist
    _CLAV_CH = {}
    _DETUNE_CH = {}
    _DRONE_CH = {}          # how many drones, per channel: see below
    (_PHRASE_CH, _SPANNED, _by_ch) = _prep_phrase_spans(notes)
    # THE DRONES ARE NOTES OF THE PART, each its own voice (tonelib
    # BagpipeDroneProperties): under every phrase a bagpipe channel plays, the
    # drones its CC1 leaves uncorked (the first CC1, read once, as below), from
    # the phrase's first note-on to its last note-off, at the velocity of its
    # first note (which sets the strike-in). Each is keyed to its class here:
    # the two tenors share a note, so the second starts a microsecond later.
    _DRONE_PC = {}
    _dnew = []
    for _c, _ph in _PHRASE_CH.items():
        _bpc = None
        for _p in {_e[6] for _e in notes if _e[0] == _c}:
            if getattr(property_class_for_program(_p), 'drone_classes', None):
                _bpc = property_class_for_program(_p)
        # ...OR A VARIATION'S (the pungi, 111.8: the program's class is the
        # shanai's), where the program's own has none
        # (one look a program: a melodic variation's class is the same at
        # every key)
        if _bpc is None:
            for _p, _k in {_e[6]: _e[1] for _e in notes if _e[0] == _c}.items():
                if not is_drum(_p):
                    _vc = property_class_for_note(_p, _k)
                    if getattr(_vc, 'drone_classes', None):
                        _bpc = _vc
                        break
        if _bpc is None or is_drum(next(_e[6] for _e in notes if _e[0] == _c)):
            continue
        _c1 = [v for t, cc, v in in_order(ccs.get(_c, [])) if cc == T.WHEEL_CC['drone note']]
        if getattr(_bpc, 'drone_note_wheel', False):
            if _no_part_drones(path):
                continue          # live's template: live sounds the drone itself
            # THE WHEEL CHOOSES THE DRONE'S NOTE (a pungi): even steps over its
            # choices, its default with no CC1 -- one drone, never corked
            _chs = _bpc.drone_note_choices
            _dsel = (_chs[min(len(_chs) - 1, int(_c1[0]) * len(_chs) // 128)] if _c1
                     else int(_bpc.drone_note_default))
            _dlist = [(_dsel, _bpc.drone_classes[0][1])]
        else:
            # the wheel corks them, in even steps over the drones the class has
            _nd = (int(round(_c1[0] / 127.0 * len(_bpc.drone_classes))) if _c1
                   else len(_bpc.drone_classes))
            _dlist = list(_bpc.drone_classes[:_nd])
        for _a, _b in _ph:
            _first = min((_e for _e in notes if _e[0] == _c and _a <= _e[2] <= _b),
                         key=lambda _e: _e[2])
            for _i, (_dn, _dcls) in enumerate(_dlist):
                _don = _a + 1e-6 * _i
                _dnew.append((_c, _dn, _don, _b, _first[4], _first[5], _first[6]))
                _DRONE_PC[(_c, _dn, _don)] = _dcls
    # THE TAISHOGOTO'S STRUCK DRONE (its last stop, tonelib.TaishoKotoProperties:
    # the channel's first CC1 in even shares of the wheel, read once):
    # the open G2 under every stroke of the channel, re-struck by the next --
    # one string, so each ends where the next begins, the last left to ring --
    # drone_strike_db under the stroke (velocity on the square law)
    _TD_CH = {}

    def _drone_stop(_c, _pc):
        if _c not in _TD_CH:
            _c1t = [v for t, cc, v in in_order(ccs.get(_c, [])) if cc == T.WHEEL_CC['drone stop']]
            _TD_CH[_c] = (min(len(_pc.drone_stops) - 1, int(_c1t[0] * len(_pc.drone_stops) / 128))
                          if _c1t else int(_pc.drone_stop_default))
        return _TD_CH[_c]
    for _c in _by_ch:
        _cn = sorted((_e for _e in notes if _e[0] == _c and not is_drum(_e[6])
                      and getattr(property_class_for_note(_e[6], _e[1]), 'drone_stops', None)),
                     key=lambda _e: _e[2])
        if not _cn:
            continue
        _tpc = property_class_for_note(_cn[0][6], _cn[0][1])
        if _drone_stop(_c, _tpc) < len(_tpc.drone_stops) - 1:
            continue
        _dcls = getattr(T, _tpc.drone_strike_class)
        _dv = 10 ** (_tpc.drone_strike_db / 40.0)
        _starts = sorted({_e[2] for _e in _cn})
        for _e in _cn:
            _nx = [t for t in _starts if t > _e[2]]
            if _e[2] in [_d[2] - 1e-6 for _d in _dnew if _d[0] == _c]:
                continue                  # a chord: one drone stroke
            _doff = min(_nx[0] if _nx else _e[2] + _tpc.drone_strike_ring_s,
                        _e[2] + _tpc.drone_strike_ring_s)
            _don = _e[2] + 1e-6
            _dnew.append((_c, _tpc.drone_strike_note, _don, _doff,
                          max(1, int(round(_e[4] * _dv))), _e[5], _e[6]))
            _DRONE_PC[(_c, _tpc.drone_strike_note, _don)] = _dcls
    notes = notes + _dnew
    # EACH KEY'S NEXT STRIKE (_next_same), made with the drones among the notes
    # -- as the engine's Song.finish makes it, after nv_song_drones: a drone
    # stroke re-struck by the next is cut by it over the retrigger fade (a
    # string struck again does not ring twice over itself: the taishogoto's
    # struck drone), twins at one onset (a bagpipe's tenors) never cutting each
    # other (the rule asks for a strike after the note's end)
    _next_same = {}
    _seen = {}
    for _n in sorted(notes, key=lambda e: -e[2]):
        _k = (_n[0], _n[1])
        if _k in _seen: _next_same[(_k, _n[2])] = _seen[_k]
        _seen[_k] = _n[2]
    # what the last prepare() sounded as drones: (channel, note, on, off, class
    # name), for the selftests to read
    global LAST_DRONES
    LAST_DRONES = sorted((_d[0], _d[1], _d[2], _d[3], _DRONE_PC[(_d[0], _d[1], _d[2])].__name__)
                         for _d in _dnew)

    def _phrase_of(_c, _on):
        """Which phrase a note falls in, and that phrase's span."""
        for _i, (_a, _b) in enumerate(_PHRASE_CH.get(_c, ())):
            if _a <= _on <= _b:
                return _i, (_a, _b)
        return 0, (_on, _on)
    _prep_consonants(_lyr, cons_bursts, notes)
    notes = sorted(notes, key=lambda e: (e[2], e[0], e[1]))
    _SLUR_OUT = _prep_slur_out(legato, notes)

    def _snd_finish(_p):
        """Brightness, resonance and decay on the partials one note made.

        Applied to the note's FINISHED rows -- the slice of the table it
        emitted -- with the same tonelib.sound_shape live applies to its slots,
        so the renderers agree by construction. The gain is power-normalised
        over the note: both are colour, not level.
        """
        if _p is None:
            return
        _i0, _pc, _sd = _p
        _i1 = len(A['om'])
        if _i1 <= _i0:
            return
        _s75 = _sd.get('decay')
        if _s75:
            _k = 1.0 / T.sound_time_scale(_s75)
            for _j in range(_i0, _i1):
                A['logr'][_j] *= _k
                A['logrA'][_j] *= _k
        _d74, _d71 = _sd.get('brightness', 0.0), _sd.get('resonance', 0.0)
        if _d74 or _d71:
            _nf = np.asarray(A['nf'][_i0:_i1], dtype=np.float64)
            _g = T.sound_shape(_pc, _nf, _d74, _d71)
            _g = T.normalise_power(np.asarray(A['aM'][_i0:_i1]), _g)
            for _o, _j in enumerate(range(_i0, _i1)):
                A['aL'][_j] *= float(_g[_o]); A['aR'][_j] *= float(_g[_o])
                A['aM'][_j] *= float(_g[_o])

    em.sound_pending = None
    _SV = [0.0, 1.0]         # per-note CC77 depth offset d, CC76 rate scale
    em._SV = _SV

    def _push_finish(_p):
        """THE BELLOWS' PUSH (tonelib.bellows_push_gain): a note from silence,
        on a voice whose wind is a player's arm, swells over its first tenth of
        a second and eases back -- the reed driven harder, louder and (low
        down) brighter. A transient COPY of the note's finished rows, the
        direct sound and its images, at the same frequency and phase so it adds
        to the note coherently: rising over bellows_push_rise_s, dying at
        bellows_push_dbs to nothing, each partial scaled by
        tonelib.bellows_push_weight. Its rows are recorded (_PUSH_ROWS) so live
        drops them from a legato note."""
        if _p is None:
            return
        _i0, _pc0, _f00, _dt, _sfa = _p
        _i1 = len(A['om'])
        if _i1 <= _i0:
            return
        # A RANK THAT SPEAKS AS ITSELF (_PUSH_SEG) overshoots as itself: its
        # class's push, its harmonics counted from its own pitch
        _segs = [(_i0, _pc0, _f00)] + [g for g in _PUSH_SEG if g[0] >= _i0]
        _keys = list(A.keys())
        _r0 = _i1
        _si = 0
        for _j in range(_i0, _i1):
            while _si + 1 < len(_segs) and _segs[_si + 1][0] <= _j:
                _si += 1
            _pc, _f0 = _segs[_si][1], _segs[_si][2]
            if not getattr(_pc, 'bellows_push_gain', 0.0):
                continue
            _fa = float(_pc.bellows_push_rise_s) * SR
            _w = T.bellows_push_weight(_pc, float(A['nf'][_j]) / max(_f0, 1e-9), _f0)
            # A SLURRED NOTE TAKES THE PUSH OVER where it stands (_dt after it
            # began), rising with the note's own legato attack: the swell is
            # the bellows', not the note's, and it does not stop at a slur
            _env = T.bellows_push_env(_pc, _dt, _w) if _dt > 0.0 else 1.0
            if _w * _env <= 1e-4:
                continue
            for _k in _keys:
                A[_k].append(A[_k][_j])
            A['aL'][-1] *= _w * _env; A['aR'][-1] *= _w * _env; A['aM'][-1] *= _w * _env
            A['fa'][-1] = _fa if _dt <= 0.0 else _sfa
            A['logr'][-1] = T.bellows_push_rate(_pc, _w) * math.log(10.0) / 20.0
            A['logrA'][-1] = 0.0; A['aft'][-1] = 0.0; A['sus'][-1] = 0.0
        if len(A['om']) > _r0:
            _PUSH_ROWS.append((_r0, len(A['om'])))

    em.push_pending = None
    _PUSH_SEG = []          # (first row, speech class, pitch) per rank that speaks as itself
    _PUSH_ROWS = []
    # THE KEY-UP'S OWN ROWS (release_click_*): an event AT note-off, so live
    # leaves them out of the note's stamp and stamps them at the key-up
    _REL_ROWS = []
    _REL_JACKS = []         # (first, end, rank, jack offset s): the click rows of each jack
    _PUSH_T0 = {}           # channel -> when its bellows' push began (a note from silence)
    _HAM_T0 = {}            # channel -> when its string was last PICKED (hammer_legato)
    em.fold = None          # (re-strike sample, crossfade, store) if this note's plate is struck again
    em.fold_in = None        # {mode Hz: [old rows]} the strike before left this one to take in
    _FOLD_STORE = {}        # (ch, note) -> (re-strike time s, store)
    _FOLD_ON = os.environ.get('TUNING_FOLD', '1') not in ('0', 'off', '')
    em.hammer_on = 0.0            # this note's seconds since that pick, if a hammer-on; else 0
    em.hammered = em.reslur = False     # (a hammer-on at all; a mono or gliss slur: the engine's NoteIn)
    _LFLIP = []             # rows on the Leslie rotor their pitch would not pick (the crossover's copies)

    def _mvol():
        """MASTER VOLUME, the device's own fader: every channel, after
        everything. A GM System On puts it back to full. Kept as (sample,
        gain) steps and ramped where it is applied, in synth_window."""
        _mv = [(_t, _q, _v) for _t, _k, _v, _q in master if _k == 'vol']
        _mv += [(_t, _q, 1.0) for _t, _q in gmon]
        _mv.sort(key=lambda e: (e[0], e[1]))
        mv = [(int(round(_t * SR)), float(_g)) for _t, _q, _g in _mv]
        if mv and all(abs(_g - 1.0) < 1e-12 for _, _g in mv):
            mv = []                     # a file that only ever says "full"
        return mv

    def _moog_tables():
        """THE MOOG'S ROWS (moog.py), as far as they have been built. None when
        the file has no Moog note, and the kernel then never reads fx -- every
        other file renders as it did."""
        FT = (np.ascontiguousarray(np.array(_MOOG_FT, np.float32).reshape(-1))
              if _MOOG_FT else None)
        KN = (np.ascontiguousarray(np.array(_MOOG_KN, np.float32).reshape(-1))
              if _MOOG_KN else None)
        knk, kb0 = 1, 0
        if _MOOG_KVAR:
            # MOVING ROWS: every row gets knk entries, grid kb0 on (the kernel
            # clamps outside them), from the first change to the last; a
            # constant row the same entry throughout
            _chg = [_g for _tl in _MOOG_KVAR.values() for _g, _r in _tl[1:]]
            kb0 = max(0, min(_chg) - 1)
            knk = max(_chg) - kb0 + 1
            _kn = np.repeat(np.array(_MOOG_KN, np.float32)[:, None, :], knk, axis=1)
            for _row, _tl in _MOOG_KVAR.items():
                _cur = _tl[0][1]
                for _g, _r in _tl:
                    if _g <= kb0:
                        _cur = _r
                _kn[_row, :, :] = _cur
                for _g, _r in _tl:
                    if _g > kb0:
                        _kn[_row, _g - kb0:, :] = _r
            KN = np.ascontiguousarray(_kn.reshape(-1))
        _mpon = any(int(r[12]) & 1 for r in _MOOG_FT) if _MOOG_FT else False
        MPI = np.ascontiguousarray(np.array(_MOOG_MPI, np.int32).reshape(-1)) if _mpon else None
        MPC = np.ascontiguousarray(np.array(_MOOG_MPC or [0.0], np.float64)) if _mpon else None
        MPR = np.ascontiguousarray(np.array(_MOOG_MPR or [1.0], np.float32)) if _mpon else None
        _mkon = any(int(r[12]) & 14 for r in _MOOG_FT) if _MOOG_FT else False
        MKI = np.ascontiguousarray(np.array(_MOOG_MKI, np.int32).reshape(-1)) if _mkon else None
        MPK = np.ascontiguousarray(np.concatenate(_MOOG_MPK).astype(np.float32)) if _mkon else None
        return dict(FT=FT, KN=KN, knk=knk, kb0=kb0, MPI=MPI, MPC=MPC, MPR=MPR, MKI=MKI, MPK=MPK)

    def _cons_expand(_bi, _b):
        """One burst as its EMISSIONS (see below): a seat each, the room's
        images, a stable id. Shared by the whole-file path and the stream,
        which expands each as soon as its channel has a source -- the
        stream used to mix the raw bursts, and crashed on them."""
        _s, _n, _ctr, _bw, _amp, _gl, _gr, _shape, _bch = _b
        _src = _CONS_SRC.get(_bch)
        _fc = float(_ctr) or 3000.0
        _g = math.sqrt(_gl * _gl + _gr * _gr)
        _emit = []
        _seats = None
        if _src is not None:
            _pr = _src[0]
            try:
                _seats = _pr.section_seats()
            except Exception:
                _seats = None
        if _seats:
            _ns = len(_seats)
            _sc = _g / math.sqrt(_ns)
            for _si, (_li, _ri, _ld, _rd) in enumerate(_seats):
                # deterministic scatter, +-1 of a raised span, no RNG state
                # Deterministic, so a render repeats, but it has to be a real
                # hash: taking three windows of ONE multiply gave three views
                # of the same bits, and the seven "random" offsets came out a
                # straight line -- singers walking in evenly, which is not
                # scatter, it is a canon.
                _j = 0.0
                for _k in range(3):
                    _hv = (_bi * 0x9E3779B1) ^ (_si * 0x85EBCA6B) ^ (_k * 0xC2B2AE35)
                    _hv = (_hv ^ (_hv >> 15)) * 0x2545F491
                    _hv = (_hv ^ (_hv >> 13)) & 0xFFFFFFFF
                    _j += _hv / 4294967295.0 - 0.5
                _dj = int(CONSONANT_SCATTER * SR * (_j / 3.0) * 6.0)
                _emit.append((_s + int(_ld * SR) + _dj, _s + int(_rd * SR) + _dj,
                              _sc * _pr.hrtf_gain(_fc, _li),
                              _sc * _pr.hrtf_gain(_fc, _ri), _si))
        else:
            _emit.append((_s, _s, _gl, _gr, 0))
        if REFLECT and _src is not None:
            _pr, _px, _pz, _rad = _src
            try:
                _dmb = _src_dist(_GSX.part_of(em.channel), _pr)
                _terms = _pr.reflection_terms(_fc, _px * _dmb, _pr.radiation_distance * _dmb,
                                              _pz * _dmb, _rad)
            except Exception:
                _terms = []
            for _ti, (_rg, _rdelay, _image) in enumerate(_terms):
                _ix, _iy, _iz = _image
                _d = math.sqrt(_ix*_ix + _iy*_iy + _iz*_iz) or 1e-9
                _ip = max(-1.0, min(1.0, _ix / _d))
                _rs = _s + int(_rdelay * SR)
                _rgain = _g * float(_rg)
                _emit.append((_rs, _rs,
                              _rgain * math.sqrt(max(0.0, 0.5 * (1.0 - _ip))),
                              _rgain * math.sqrt(max(0.0, 0.5 * (1.0 + _ip))),
                              100 + _ti))
        # AND A STABLE ID. noisegen seeds each burst's noise from its position
        # in the list, so filtering the list for a stem renumbers every burst
        # and it comes out as DIFFERENT noise -- which is why the stems did not
        # sum back to the mix. The index into the full list is the thing that
        # does not move.
        return (_n, _ctr, _bw, _shape, tuple(_emit), _bch, _bi)

    if sink is not None and hasattr(sink, 'begin'):
        # what a streamed render needs besides the rows: the kernel's whole-file
        # rows and side tables, the bursts, the fader, and the per-channel
        # settings the effects read (live dicts: filled as channels first sound)
        sink.begin(dict(mod=sys.modules[__name__], room_bands=ROOM_BANDS,
                        lib=lib, N=N, nblk=nblk, total=total, sh=sh, G=G, S=S, BR=BR, BC=BC, BL=BL,
                        cons_bursts=cons_bursts, cons_expand=_cons_expand, cons_src=_CONS_SRC,
                        mvol=_mvol, moog_tables=_moog_tables,
                        reverb=_REVERB_CH, reverb_steps=_REVERB_STEPS, qacc=_QACC, F=_F_SYM, ht_rows=_HT_ROWS,
                        # the half-pedalled notes' damper tracks, each closed
                        # before its note's rows are flushed (damper.py)
                        damp_tracks=_DAMP_TRACKS,
                        amp_ref=_AMP_REF, amp_imb=_AMP_IMB,
                        moog_ft=_MOOG_FT, moog_mpi=_MOOG_MPI, moog_mki=_MOOG_MKI,
                        effects=dict(sympathetic=_SYM_CH, mf104=_MF104, gsdelay=_GSDN, tubeamp=_AMP_CH,
                                     clavinet=_CLAV_CH, htremolo=_HTREM_CH, tremolo=_TREM_CH,
                                     chorus=_CHORUS_CH, cabinet=_CAB_CH, efxeq=_EFXEQ_CH,
                                     leslie=_LESLIE_CH,
                                     filter=_FILTER_CH,
                                     bus=_BUS_CH,
                                     scanner=_SCAN_CH,
                                     register=_REG_CH, register_scale=REGISTER_SCALE,
                                     register_strings=(string_partial, partial_decay,
                                                       unison_partial))))
    def _par_close(gsw):
        """A PARALLEL TYPE's note closes (gsefx.PARALLEL_TYPES): its rows are
        branch A's, at A's pan; a copy of them, at branch B's level and pan,
        goes on the part's virtual channel (+ gsefx.VIRT), whose own stages
        were set at the part's first note -- B's delay over the copy, or the
        GS delay the note was sent to, as the note's own rows are."""
        po = em.parallel_open; em.parallel_open = None
        if po is None:
            return
        r0, pch, ca = po
        r1 = len(A['om'])
        if r1 <= r0:
            return
        cb, vch = ca['par']['B'], pch + _GSX.VIRT
        fb = (cb['level'] * (cb.get('od_gain') or 1.0)) / max(ca['level'] * (ca.get('od_gain') or 1.0), 1e-12)
        la, ra = _GSX.pan_gains(ca['par']['pan'])
        lb, rb = _GSX.pan_gains(ca['par']['panB'])
        from array import array as _arr
        for k, col in A.items():
            if len(col) != r1:
                continue
            tc = col.typecode if hasattr(col, 'typecode') else col.a.typecode
            seg = np.frombuffer(_arr(tc, col[r0:r1]).tobytes(), dtype=np.dtype(tc)).copy()
            if k == 'mch':
                seg[:] = vch
            elif k in ('aL', 'aR', 'aM'):
                seg = (seg * (fb * {'aL': lb, 'aR': rb}.get(k, 1.0))).astype(seg.dtype)
            col.extend(_arr(tc, seg.tobytes()))
        if la != 1.0 or ra != 1.0:              # A's own pan, on its rows
            for k, gg in (('aL', la), ('aR', ra)):
                col = A[k]
                for i in range(r0, r1):
                    col[i] = col[i] * gg
        if cb.get('dly'):
            _GSDN.append((r1, len(A['om']), cb['dly'], 1.0))
        elif gsw is not None and not ca.get('dly'):
            _GSDN.append((r1, len(A['om']), gsw[2], gsw[1]))
        # ...and what the voice itself does per part, B's as A's
        for _d in (_CLAV_CH, _HTREM_CH, _TREM_CH):
            if pch in _d and vch not in _d:
                _d[vch] = _d[pch]

    def _build_note(_ev):
        """One note of the note loop: its rows, and what it leaves for later passes."""
        nt = _Note()
        (nt.ch, nt.note, nt.on, nt.off, nt.vel, (nt.v7, nt.v11, nt.pan), nt.prog) = _ev
        nt.song_index = _SONG.take(tuple(_ev)) if _SONG is not None else None
        em.onset = nt.on
        _pna = None              # MIDI 2.0 per-note pitch: set where f0 is decided
        _mmgr = None             # MPE: this note's manager channel, if it is on a member
        _snd_finish(em.sound_pending); em.sound_pending = None
        _push_finish(em.push_pending); em.push_pending = None; del _PUSH_SEG[:]
        # the previous strike's rows end where this note's begin -- its own
        # rows (_pre), and after them any parallel type's branch B copy of them
        _pre = len(A['om'])
        _gsw = em.gs_delay_open
        if em.gs_delay_open is not None:
            if _pre > em.gs_delay_open[0]:
                _GSDN.append((em.gs_delay_open[0], _pre, em.gs_delay_open[2], em.gs_delay_open[1]))
            em.gs_delay_open = None
        _par_close(_gsw)
        nt.row0 = len(A['om'])
        _NOTE_ROW0.append((nt.row0, (nt.ch, nt.note, nt.on) in _stroked))
        if em.register_open is not None:
            em.register_open['rows'] = (em.register_open['rows'][0], _pre); em.register_open = None
        if _DAMP_OPEN[0] is not None:
            _damp_close(_pre)
        nt.key_off = nt.off           # when the KEY came up, before any pedal held it
        if em.htrem_pending is not None:
            _HT_ROWS.append((em.htrem_pending, _pre, em.htrem_cfg)); em.htrem_pending = None
        if sink is not None:            # the last note's rows are final
            if em.stream_row0 is not None:
                # ...and every note to come starts at or after this one
                sink(A, em.stream_row0, len(A['om']), int(nt.on * SR))
            em.stream_row0 = len(A['om'])
        _SV[0], _SV[1] = 0.0, 1.0; em.vibrato_delay = 0.0
        em.channel = nt.ch
        # A PROGRAM CHANGE TO ANOTHER TONE IS ANOTHER INSTRUMENT on the part: its
        # own mix channel (gsefx.TONE_SEG), so the channel passes set from a
        # tone -- an amp, a cabinet, a Leslie, a tremolo, its own insertion
        # effect -- are that tone's, never the part's other tones' (Ben: the
        # chorus stayed on after JC Chorus Gt; passac's recorder through the
        # organ's Leslie). The part's first tone keeps the channel itself.
        _tk = (type(nt.prog).__name__, int(nt.prog), repr(sorted(getattr(nt.prog, '__dict__', {}).items())))
        _tsl = _TONE_SEGS.setdefault(nt.ch, [])
        if _tk not in _tsl:
            _tsl.append(_tk)
        if _tsl.index(_tk):
            em.channel = nt.ch + _GSX.TONE_SEG * (_tsl.index(_tk) % _GSX.TONE_SEG)
        em.fader_row = -1
        choked = None
        if (nt.ch, nt.note) in choke_at:
            choked = next((t for t in choke_at[(nt.ch, nt.note)] if t > nt.on + 1e-4), None)
        # ASSIGN MODE SINGLE: the key struck again under it, if it is (parse's single)
        _scut_t = (next((t for t in _SINGLE[(nt.ch, nt.note)] if t > nt.on + 1e-4), None)
                   if (nt.ch, nt.note) in _SINGLE else None)
        _scut = False
        # PERCUSSION (GM channel 10). The note number selects a drum, not a
        # pitch: it takes a fixed base frequency and its own property class, and
        # the tuner never sees it. Without this the whole kit was routed through
        # property_class_for_program and played as PITCHED notes -- a Steinway
        # sounding drum note-numbers -- which is what a GM game cue exposed.
        # The reference (midilib) has always done this; only the block engine
        # did not, so the two disagreed on any file with a drum track.
        # THE DRUM SET is the program, when the note began on a drum channel.
        # A USER DRUM SET's key is another set's key (user_drum): its sound
        # from there, its own settings as the key's preset, the file's drum
        # NRPN / setup edits over them (pitch adding, the rest replacing)
        _ud = (user_drum(_USET, nt.prog, nt.note)
               if (is_drum(nt.prog) and int(nt.prog) in USER_DRUM_SETS and _USET) else None)
        if _ud is not None:
            nt.drum = percussion_for_note(_ud[1], kit_for_program(int(_ud[0])))
        else:
            nt.drum = (percussion_for_note(nt.note, kit_for_program(int(nt.prog)))
                    if is_drum(nt.prog) else None)
        if is_drum(nt.prog) and nt.drum is None:
            return                        # unmapped drum: the reference drops it
        _dst = drum_edit_at(_DEDIT[nt.ch], nt.note, nt.on) if (nt.drum is not None and nt.ch in _DEDIT) else {}
        if _ud is not None:
            _own = dict(_ud[2])
            for _k, _v in _dst.items():
                _own[_k] = _own.get('pitch', 0) + _v if _k == 'pitch' else _v
            _dst = _own
        if _dst.get('rxon', 1) == 0:
            return                        # the kit told not to receive this key
        # a drum as its set has it: no edit, not a user set's, one pitch a stroke
        # (native.kits: the song's pitch for it)
        nt.drum_plain = (nt.drum is not None and _ud is None and not _dst
                         and (nt.note, nt.on) not in stroke_pitch)
        # INTO THE GS DELAY: the part's send at the onset, a drum key's own
        # multiplying it (its 0-127 a share of the part's, preset taken as all)
        # THE INSERTION EFFECT, where this part is assigned to it and its type
        # is built (gsefx.chain): what it is at this note's onset
        del _EFXN[1:]
        _EFXN[0] = None
        if _EFXEV and not MOOG_NEUTRAL and _GSX.assigned(_EFXEV, nt.ch, nt.on):
            _EFXN[0] = _GSX.chain(_GSX.state_at(_EFXEV, nt.on))
        elif nt.drum is None and not MOOG_NEUTRAL:
            # ...or THE TONE'S OWN (insertion_efx: the SC-8850's EP Phase, its
            # Delayed Lead), where the file assigns the part none: (type, its
            # parameters over the type's), as the module's own tone would
            _tefx = getattr(_DRONE_PC.get((nt.ch, nt.note, nt.on)) or property_class_for_note(nt.prog, nt.note),
                            'insertion_efx', None)
            if _tefx is not None:
                _EFXN[0] = _GSX.chain(_GSX.tone_state(*_tefx))
                _EFX_CH[('tone', em.channel)] = True
                _EFXN.append(_tefx)
        # the part's first chain, the file's or the tone's, is the channel's
        # (the tone's: its own mix channel) -- and the timeline its setups
        # read below: the file's, or the tone's own (gsefx.tone_events), for
        # no event in the file puts a tone's moving filter or bus on the part
        if _EFXN[0] is not None and em.channel not in _EFX_CH:
            _EFX_CH[em.channel] = _EFXN[0]
            _EFX_CH[('ev', em.channel)] = (_GSX.tone_events(*_EFXN[1], part=nt.ch) if len(_EFXN) > 1
                                        else _EFXEV)
            # ITS SENDS ARE THE PART'S NOW: the reverb's distance, here
            # before the channel's is read from CC91
            _rv = _EFXN[0]['sends'].get(_GSX.SEND_REV, 40)
            _C91D[nt.ch] = max(0.0, _rv) / float(GM_DEFAULT_REVERB)
            _REVERB_CH.setdefault(em.channel, _C91D[nt.ch])
            _REVERB_STEPS.pop(nt.ch, None)    # the effect's send, not CC91's
        if _GS_DLY and not MOOG_NEUTRAL:
            if _EFXN[0] is not None:
                _gs_s = _EFXN[0]['sends'].get(_GSX.SEND_DLY, 0) / 127.0
            else:
                _gs_s = _gsd_send(nt.ch, nt.on) * (_dst.get('delay', 127) / 127.0 if nt.drum is not None else 1.0)
            if _gs_s > 0.0:
                em.gs_delay_open = (nt.row0, _gs_s, _GS_DLY['dev'])
        if _EFXN[0] is not None and _EFXN[0].get('dly'):
            # a guitar multi's own delay (its Dly stage), in the GS delay's place
            em.gs_delay_open = (nt.row0, 1.0, _EFXN[0]['dly'])
        if _EFXN[0] is not None and _EFXN[0].get('par'):
            em.parallel_open = (nt.row0, nt.ch, _EFXN[0])     # its branch B made where the note closes
        _seat = 0.0                # a seat inside the instrument (below); none
        _tilt = None              # a stroke's pulse tilt, set by the kit or a transposed voice
        (_pna, _seat, _tilt) = _note_class_and_pitch(nt, FREQ, FREQ_E, _BTUN, _DRONE_PC, _F,
                _MEEND_AT, _MPE_AT, _OTUN, _PN_AT, _dst, _pna, _seat, _tilt, stroke_pitch,
                stroke_tilt)
        # attack_volume is (vel/127)^2, so the level deviation in dB is
        # 40*log10(vel/baseline) -- effort in the units effort_tilt expects.
        # Clamped to the range a real dynamic covers (Iowa's pp..ff spans about
        # 20 dB): past that a MIDI velocity is expressing something else.
        _vb = _vbase.get(nt.ch) or nt.vel
        _eff = 0.0
        if getattr(nt.pc, 'effort_tilt', 0.0) and nt.vel and _vb:
            _eff = max(-12.0, min(12.0, 40.0*math.log10(nt.vel/float(_vb))))
        # AFTERTOUCH IS EFFORT, and it arrives in the same units, so the two
        # renderers agree by ALGEBRA rather than by calibration. Live scales
        # each partial by (f/f0)^(press_tilt*p) with press_tilt = effort_tilt *
        # PRESS_DB / 6.0206 (see live._press_tilt); tonelib does
        # attack_dampening -= effort_tilt*effort/6.0206, which is the same
        # expression with effort = PRESS_DB*p. Setting it makes them identical,
        # not merely similar.
        #
        # Added AFTER the velocity clamp on purpose: +/-12 dB is a statement
        # about what a MIDI velocity can be taken to mean, and a player leaning
        # on a key is a separate and explicit request.
        _press = _pressure_of(nt.ch, nt.note, nt.on, nt.off)
        _mmgr = _mpe_member.get((nt.ch, nt.note, nt.on))
        if _mmgr is not None:
            # AN MPE ZONE IS ONE INSTRUMENT. Its notes sit on member channels
            # only so each can bend alone; everything that belongs to the
            # INSTRUMENT -- its amplifier and cabinet, its chorus, its stem --
            # is the zone's. Tagged with the member, every note of an MPE
            # guitar went through an amplifier of its own, and two strings that
            # should intermodulate in one valve stage distorted apart (Ben).
            em.channel = _mmgr
            # MPE: the louder of the note's own and its manager's (Appendix D)
            _press = T.mpe_pressure(_press, _pressure_of(_mmgr, -1, nt.on, nt.off))
        if _press:
            _eff += T.PRESS_DB * _press
        # CC1 IS HOW FAR OUT OF TUNE. 64 -- and no CC1 at all -- is the voice's
        # own range; 0 is a piano just tuned, 127 one nobody has touched.
        #
        # RESOLVED HERE, not in the per-channel block further down, which runs
        # AFTER this loop has already built every note: read there, the scale
        # was always its default and the wheel did nothing. And unlike the
        # clavinet's rockers it cannot be a pass over the finished table at all,
        # because a detune is in the partials' FREQUENCIES.
        if nt.ch not in _DETUNE_CH:
            _c1d = [v for t, cc, v in in_order(ccs.get(nt.ch, [])) if cc == T.WHEEL_CC['detune']]
            _DETUNE_CH[nt.ch] = (_c1d[0] / 64.0) if _c1d else 1.0
        T.honky_detune = _DETUNE_CH[nt.ch] if getattr(nt.pc, 'detune_wheel', False) else 1.0
        # THE DRONES, on the same wheel and by the same rule. A piper corks a
        # drone BEFORE playing, not during -- playing with one tenor corked is
        # ordinary practice -- so this is a setup value read once, as the
        # clavinet's rockers and the amplifier's drive are, and not a control
        # moved mid-phrase. 64 is the voiced default and 0 corks them all.
        #
        # Set HERE, at the props construction site, and not in the per-channel
        # block further down: that block runs after every note is built, which
        # is how the honky-tonk's wheel came to do nothing at all.
        # THE DRONES, and CC1 says HOW MANY -- not how loud. A piper does not
        # turn a drone down, they cork it, so this is a count over the set the
        # instrument has, read ONCE from the channel as the clavinet's rockers
        # and the amplifier's drive are. See tonelib.bagpipe_drones for why the
        # order is (tenor, tenor, bass) and why absence means all three.
        #
        # BUILT HERE, INLINE, exactly as the detune wheel above is. It was first
        # written in the per-channel block far below -- which runs AFTER every
        # note is built, so the wheel did nothing and every CC1 value gave three
        # drones. That is precisely how the honky-tonk's wheel came to be inert,
        # recorded in sources.md, and it was reintroduced within the hour.
        if getattr(nt.pc, 'drone_wheel', False):
            if nt.ch not in _DRONE_CH:
                _c1d2 = [v for t, cc, v in in_order(ccs.get(nt.ch, [])) if cc == T.WHEEL_CC['drones']]
                _DRONE_CH[nt.ch] = (int(round(_c1d2[0] / 127.0 * 3.0)) if _c1d2
                                 # drone_RATIOS, the class's tuple: drone_hz
                                 # became a property (it follows the chanter's
                                 # tuning), and on the CLASS a property is not
                                 # a sequence -- so from 8a86e4a until this
                                 # line, every bagpipe file that never sent a
                                 # CC1 crashed the file renderer. Nothing sent
                                 # one without CC1; the CC121 check did.
                                 else len(getattr(nt.pc, 'drone_ratios', ())))
            T.bagpipe_drones = _DRONE_CH[nt.ch]
        T.soft_pedal_down = _soft_at(nt.ch, nt.on)
        # ...and on a channel whose fader moves under its notes, the note is
        # at unity and the fader is its row (THE CHANNEL FADER, above)
        if not (nt.organ and T.organ_swells(nt.pc)):
            _lk = _mpe_member.get((nt.ch, nt.note, nt.on), nt.ch)
            if _lk in _LROW:
                nt.chan_vol = 1.0
                em.fader_row = _LROW[_lk]
        # THE BANK'S BALANCE (patch_map.PROGRAM_TRIM_DB): the program's own
        # level against GeneralUser GS's, on the channel volume
        nt.chan_vol *= program_trim(nt.prog, nt.drum is not None, gs=_GS_FILE[0])
        # A SOUND TRANSPOSED WHOLE (tonelib transposed_from_hz: the SFX set
        # played from the keyboard, patch_map.melodic_sfx): built at the pitch
        # it was fitted at, and every frequency it emits -- harmonics, the
        # noise table's bands, the grains, all in Hz -- moved by the key's
        # interval, as a sample transposes. Its times stay its own.
        _XP = 1.0
        _xf = getattr(nt.pc, 'transposed_from_hz', None)
        if nt.drum is None and _xf:
            _XP, nt.f0 = nt.f0 / _xf, _xf
            # ...each stroke of it its own pitch and tilt, as on the kit
            nt.f0 *= stroke_pitch.get((nt.note, nt.on), 1.0)
            _tilt = stroke_tilt.get((nt.note, nt.on))
        nt.efx_gain = 1.0
        if _EFXN[0] is not None:
            nt.chan_vol *= _EFXN[0]['level']      # the insertion effect's output level, this note's
            # ITS OD STAGE'S GAIN, in front of the valve: into the note's
            # level, and NOT into the valve's reference below (which takes a
            # fader back out) -- so it drives the valve harder and comes out
            # louder, saturating at the valve's ceiling, as a pedal does
            nt.efx_gain = _EFXN[0].get('od_gain') or 1.0
            nt.chan_vol *= nt.efx_gain
        em.nsnap = None
        # A SUNG PART's body (below): its tessitura and the part its track
        # declares, for the C's voice too (native.voice's sung, NoteIn's)
        nt.sung = None
        if hasattr(nt.pc, '_sung_formants') and (nt.ch in _tess or nt.ch in _parts):
            _sp = _parts.get(nt.ch)
            nt.sung = (_tess.get(nt.ch, nt.f0), 1 + list(T.VOICE_BODIES).index(_sp) if _sp else 0)
        _vst = _voice_native_begin(nt.pc)
        _vst0 = None if _vst is None else type(_vst).from_buffer_copy(_vst)   # the stream, for the engine's note
        props = nt.pc(nt.f0, nt.pan, (nt.vel/127.0)**2, nt.chan_vol, _eff)   # pan = CC10: a turn (tonelib.stage_angle)
        em.props = props
        _cargs = (nt.f0, nt.vel, nt.pan, nt.chan_vol, _eff, _seat if nt.drum is not None else 0.0)
        if _seat:
            # a seat inside the instrument, at the angle its pan names
            props.seat_x = props.listener_distance * math.tan(T.stage_angle(_seat))
            props.place()
        if _vst is not None:
            em.nsnap = _voice_native(props, nt.pc, nt.f0, nt.pan, (nt.vel/127.0)**2, nt.chan_vol, _eff, _vst, nt,
                                     _seat, sung=nt.sung)
        if _EFXN[0] is not None and _EFXN[0].get('pos3d'):
            # THE PART PLACED IN 3D (gsefx: 3D Manual, 3D Auto): its angle the
            # type's, past the speakers and behind, turning at 3D Auto's speed --
            # each note where its onset finds it
            _az, _turn = _EFXN[0]['pos3d']
            props.pan_angle = math.radians(((_az + 360.0 * _turn * nt.on + 180.0) % 360.0) - 180.0)
            props.place()
            em.nsnap = None
        if (nt.drum is not None or _xf) and _tilt is not None:
            # a voice's pulse, darker or brighter as its syllable goes on
            # (percussion_map._voiced; tonelib.SfxThroatProperties)
            props.stroke_tilt_db = _tilt
        if nt.drum is not None or _xf:
            # ...and its MOUTH, opening and closing: its formants moved
            # (tonelib.SfxThroatProperties.stroke_formant_scale)
            _mouth = stroke_mouth.get((nt.note, nt.on))
            if _mouth is not None:
                props.stroke_formant_scale = _mouth
            # ...and its VOWEL moving (stroke_formant_morph)
            _morph = stroke_morph.get((nt.note, nt.on))
            if _morph is not None:
                props.stroke_formant_morph = _morph
        if _press:
            # ...and the LEVEL half of it. `gain` is read lazily inside
            # harmonic_volume, long after construction, so this needs no change
            # to a constructor signature that subclasses override.
            props.gain *= T.db_amplitude(T.PRESS_DB * _press)
            em.nsnap = None
        # HALF-VALVING LOSES SUPPORT, and the dip is the whole tell. Deepest in
        # the middle of the run where the harmonic alignment is worst, back up
        # at either end where a real fingering is being held. A smear without
        # it is just a portamento wearing a staircase.
        _gl = _GLISS.get((nt.ch, nt.note, nt.on))
        if _gl is not None and _gl[0] != 1.0:
            props.gain *= _gl[0]
            em.nsnap = None
        # A sung vowel picks its body from the PART's tessitura, not this note's
        # pitch, so a tenor stays a man across his whole range. See _VocalBody.
        if hasattr(props, '_sung_formants') and (nt.ch in _tess or nt.ch in _parts):
            # If the file carries its text, sing the vowel it asks for; the body
            # (tract length, singer's formant, formant tuning) is applied to that
            # vowel rather than bolted on afterwards.
            vbase = None
            rows = _lyr.get(nt.ch)
            if rows:
                i = _bisect.bisect_right(rows, (nt.on / float(SR) + 1e-3,)) - 1
                if i >= 0:
                    vbase = _VOW.VOWELS.get(rows[i][1])
            # (the part the file declares, else one the TONE declares: GS's
            # Boys Choir is a treble's body, tonelib.VOICE_BODIES 'boy')
            props.formants = props._sung_formants(_tess.get(nt.ch, nt.f0),
                                                  part=_parts.get(nt.ch) or getattr(props, 'voice_part', None),
                                                  base=vbase)
        # how long the key was held, before a one-shot's extension: a shaken
        # noise (tonelib.ShakenNoiseProperties) shakes for a share of it
        _held = nt.off - nt.on
        # A one-shot voice (cymbal, struck drum) ignores note-off and rings out
        # on its own decay; the reference skips release() for these.
        if getattr(nt.pc, 'one_shot', False):
            # ...unless it is GATED, when it stops where the gate closes,
            # whatever the key did: see tonelib.GatedSnareProperties.
            _gate = getattr(nt.pc, 'gate_time', None)
            # A KIT keeps the flat hold: a ride's 1240 partials held to -80 dB
            # (32 s) a hit, on eighths, would fill live's slab
            nt.off = ((max(nt.off, nt.on + _gate) if getattr(nt.pc, 'held_texture', False) else nt.on + _gate)
                   if _gate else max(nt.off, nt.on + (ONE_SHOT_MIN_S if nt.drum is not None
                                                else one_shot_ring(props, nt.f0))))
        # A MELLOTRON'S TAPE RUNS OUT (tonelib.MellotronMixin, tape_length_s):
        # a key held past its strip's length falls silent there
        _tape = getattr(nt.pc, 'tape_length_s', None)
        if _tape and not getattr(nt.pc, 'one_shot', False):
            nt.off = min(nt.off, nt.on + _tape)
        # A SIREN sounds while its rotor does (_SIREN_AT): the fire siren's
        # coast, the Helmholtz siren's air running out
        _sir = _SIREN_AT.get((nt.ch, nt.note, nt.on))
        if _sir is not None:
            nt.off = max(nt.on + 1e-3, _sir[1])
        # A PALM-MUTED OPEN STRING RINGS ON (open_string_ring: the palm is the
        # damper, and it stays on the strings between chugs). A fretted note
        # stops at its key-up -- the finger lifting damps it -- but an open
        # string only has the palm on it: it sounds on at its muted decay
        # until that string is played again, and through a high-gain amp that
        # ring is what fills the rests -- what a rhythm player's gate is for
        _osr = getattr(nt.pc, 'open_string_ring', None)
        if _osr and not getattr(nt.pc, 'one_shot', False) and nt.note in _osr[0]:
            nt.off = max(nt.off, _string_free(nt.ch, nt.note, nt.on, _osr[0], _osr[1]))
        # THE PEDAL, between the two of them on purpose. After the one-shot
        # extension, because a cymbal has no damper to lift and must not be
        # pedalled; before the choke override below, so a closed hi-hat still
        # stops an open one whatever the foot is doing; and before dur = off-on
        # a few lines down, so the longer note also gets the larger release,
        # fade and chiff caps that follow from it.
        #
        # Nothing in the kernel changes: the two-stage decay is measured from
        # note-on and is never reset at note-off, so a later noff simply lets
        # the string's own decay run on under a lifted damper. Which is what
        # actually happens.
        _nx = _next_same.get(((nt.ch, nt.note), nt.on))
        _off_key = nt.off
        _mcut = (nt.ch, nt.note, nt.on) in _MONO_CUT
        _note_pedal(nt, _DAMP_OPEN, _PEDV_CH, _damper_falls, _damper_lands, _mcut, _nx)
        # ...OR AN ORGAN'S SUSTAIN (tonelib sustain_stops: the divider organ's, a tab):
        # a note let go with one drawn decays from the key-up as an exponential,
        # every partial alike, on a damper track of its own (damper.py), until 70 dB
        # down -- then its release, as any note's
        _sus = getattr(nt.pc, 'sustain_stops', None) if nt.organ else None
        if _sus and not _mcut and _DAMP_OPEN[0] is None:
            _rev = rankev_of.get(nt.organ_key, {})
            _t60 = max([_v for _k, _v in _sus.items() if T.stop_drawn_at(_rev.get(_k, ()), nt.off)] or [0.0])
            if _t60 > 0.0:
                _land = nt.off + _t60 * 70.0 / 60.0
                if _nx is not None:
                    _land = min(_land, max(nt.off, _nx - RETRIGGER_FADE))
                if _land > nt.off:
                    _DAMP_OPEN[0] = dict(ch=nt.ch, key=nt.note, on=nt.on, off=nt.off, land=_land, vel=nt.vel,
                                         top=128, row0=nt.row0, organ_t60=_t60)
                    nt.off = _land
        # ...AND THE SOSTENUTO PEDAL, which caught this note only if its key
        # was already down when the pedal went down. Same clamp as the damper:
        # a string re-struck is a string re-damped whatever any pedal is doing.
        _sh = _SOST_HELD.get((nt.ch, nt.note, nt.on))
        if _sh is not None and _sh > nt.off and getattr(nt.pc, 'damper_pedal', True) \
                and not getattr(nt.pc, 'one_shot', False) and not _mcut:
            if _nx is not None:
                _sh = min(_sh, max(nt.off, _nx - RETRIGGER_FADE))
            nt.off = max(nt.off, _sh)
        # ALL SOUND OFF overrides both of them, and the note's own length: it
        # is the one message that means "stop now" rather than "let go".
        _sf = _sound_off(nt.ch, nt.on)
        if _sf is not None and _sf < nt.off:
            nt.off = max(nt.on + RETRIGGER_FADE, _sf)
        # ...but an exclusive class OVERRIDES the ring-out: the point of a choke
        # is that the instrument is physically damped, so it stops even though
        # nothing about its own decay would have stopped it. Applied after the
        # one-shot extension, which would otherwise put the note-off back.
        if _SONG is not None:
            _song_check(_SONG, nt, _off_key, _mcut, _nx, _DAMP_OPEN,
                        _cargs if _plain_pitch(nt, _pna, _press, _XP, _EFXN, _mpe_member, _MPE_AT, _MEEND_AT, FREQ_E)
                        else None, choked)
        if choked is not None and choked < nt.off:
            nt.off = choked
        # ...and GS's ASSIGN MODE SINGLE: the arranger asked for one voice a
        # key, so a key struck again cuts the note still sounding on it, over
        # the steal-fade -- any voice, a ringing one-shot too (Roland: "voice
        # assignment when sounds overlap on identical note numbers")
        if _scut_t is not None and _scut_t < nt.off:
            nt.off = _scut_t
            _scut = True
        if props.inharmonicity_dynamic:
            props.inharmonicity_coefficient = props.inharmonicity_coefficient_for_frequency(nt.f0)
        B = props.inharmonicity_coefficient; dur = nt.off-nt.on
        at = props.attack_time if props.attack_time is not None else props.chiff_max_valve_time
        # A STRIKE-IN SET BY THE HAND: a voice whose onset is how fast something
        # comes up to pressure (a bagpipe drone: the bag) takes it from the
        # velocity, soft to hard (SynthProperties.strike_in_s)
        _si = getattr(props, 'strike_in_s', None)
        if _si:
            at = _si[0] + (_si[1] - _si[0]) * min(1.0, max(0.0, nt.vel / 127.0))
        # SLUR: the previous note on this channel ran up to this one, so the
        # exciter never stopped and there is no onset to make. Only voices with
        # an exciter that can carry declare legato_attack_s; see tonelib.
        # The arithmetic is tonelib's (slur_attack), shared with live, which
        # applies the same slur after stamping a template.
        _ln = _CUT_OF.get((nt.ch, nt.note, nt.on), nt.note)       # a cut: the written note's legato
        _lgk = (nt.ch, _ln, _occ.get((nt.ch, _ln), 0))
        _slurred = _lgk in legato
        if _slurred:
            at = T.slur_attack(at, props)
        # A GUITAR'S LEGATO IS THE FRETTING HAND (hammer_legato: Roland's ":"
        # guitars). A note over the one before is hammered or pulled, not
        # picked: a softer onset, and the string's energy carried on from the
        # last pick (emit_partial); a picked note starts the chain again
        # THE SAME PLATE STRUCK AGAIN (fold_restrike; emit_partial): this
        # strike takes in what the one before left it, and leaves its own to
        # the next strike of the key, if there is one -- a gong's, and a
        # gesture's plain strokes (a roll's, a rasp's: the same strike
        # repeated, no pitch, tilt or voice of its own), the next one plain too
        em.fold = em.fold_in = None
        _fold_cls = getattr(props, 'fold_restrike', False)

        def _plain(t):
            return ((nt.ch, nt.note, t) in _stroked and (nt.note, t) not in stroke_pitch
                    and (nt.note, t) not in stroke_tilt and (nt.note, t) not in stroke_mouth
                    and (nt.note, t) not in stroke_morph)
        if _FOLD_ON and (_fold_cls or _plain(nt.on)):
            _fs = _FOLD_STORE.pop((nt.ch, nt.note), None)
            if _fs is not None and abs(_fs[0] - nt.on) < 1e-6:
                em.fold_in = _fs[1]
            _nx2 = _next_same.get(((nt.ch, nt.note), nt.on))
            if _nx2 is not None and (_fold_cls or _plain(_nx2)):
                _st2 = {}
                em.fold = (int(_nx2 * SR), max(32.0, (props.attack_time or 0.004) * SR), _st2)
                _FOLD_STORE[(nt.ch, nt.note)] = (_nx2, _st2)
        em.hammer_on = 0.0
        em.hammered = False
        if getattr(props, 'hammer_legato', False):
            if _lgk in legato and nt.ch in _HAM_T0:
                em.hammer_on = max(0.0, nt.on - _HAM_T0[nt.ch])
                em.hammered = True
                at = max(at, HAMMER_ATTACK_S)
            else:
                _HAM_T0[nt.ch] = nt.on
        # A GLISS STEP IS NOT RETONGUED. The lips keep buzzing through the whole
        # run -- that is what "blow through the harmonics" means -- so every
        # step takes the legato attack whether or not _legato_ticks saw it.
        # It could not have: these notes did not exist when the file was parsed.
        em.reslur = (nt.ch, nt.note, nt.on) in _GLISS or (nt.ch, nt.note, nt.on) in _MONO_SLUR
        if em.reslur:
            at = T.slur_attack(at, props)
            _slurred = True
        # ...AND A NOTE FROM SILENCE IS A PUSH OF THE BELLOWS (_push_finish); a
        # slurred one is not -- the bellows is already moving
        if getattr(props, 'bellows_push_gain', 0.0) and getattr(props, 'bellows_push_every_note', False):
            # A PIPE'S SPEECH, not a bellows: every pipe that speaks overshoots
            em.push_pending = (nt.row0, props, nt.f0, 0.0, 0.0)
        elif getattr(props, 'bellows_push_gain', 0.0):
            if (_lgk not in legato
                    and (nt.ch, nt.note, nt.on) not in _GLISS and (nt.ch, nt.note, nt.on) not in _MONO_SLUR):
                _PUSH_T0[nt.ch] = nt.on
                em.push_pending = (nt.row0, props, nt.f0, 0.0, 0.0)
            elif nt.ch in _PUSH_T0:
                # ...and carried over a slur, where it has got to
                em.push_pending = (nt.row0, props, nt.f0, nt.on - _PUSH_T0[nt.ch], at * SR)
        if (nt.ch, nt.note, nt.on) not in _CUT_OF:
            _occ[(nt.ch, nt.note)] = _occ.get((nt.ch, nt.note), 0) + 1
        rt = props.release_valve_time if props.release_valve_time is not None else props.chiff_max_valve_time
        # Pipe speech scales with wavelength: add speech_cycles periods of the
        # fundamental to the fixed floor (mirrors tonelib.speech_time -- bass
        # pipes speak slowly, trebles promptly).
        at = props.speech_time(at, nt.f0); rt = props.speech_time(rt, nt.f0)
        # CC71-78: WHAT THIS INSTRUMENT HAS, AND WHAT THE CHANNEL ASKS. Only the
        # controls sound_controls_of grants reach the note; the rest are refused
        # here, silently, as a bend is on a piano.
        _sctl = T.sound_controls_of(nt.pc)
        _sdd = _snd_d(nt.ch, nt.on)
        # ...AND THE VOICE'S OWN STARTING POINT (sound_bias: a GS "d"ark or
        # bright variation), the channel's offsets on top of it
        _sbias = getattr(nt.pc, 'sound_bias', None)
        if _sbias:
            _sdd = dict(_sdd)
            for _bk, _bv in _sbias.items():
                _sdd[_bk] = _sdd.get(_bk, 0.0) + _bv
        if _mmgr is not None:
            # MPE: CC74 per note, the manager's a bias on it (Appendix D)
            _mb = _snd_d(_mmgr, nt.on).get('brightness', 0.0)
            if _mb:
                _sdd = dict(_sdd)
                _sdd['brightness'] = T.mpe_timbre(_sdd.get('brightness', 0.0), _mb)
        _sd = {_k: _d for _k, _d in _sdd.items() if _k in _sctl} if _sctl else {}
        em.snd_at = em.snd_rt = 0.0     # (the engine's: the scales, 0 none)
        if _sd:
            if 'attack' in _sd:
                em.snd_at = T.sound_time_scale(_sd['attack'])
                at *= em.snd_at
            if 'release' in _sd:
                em.snd_rt = T.sound_time_scale(_sd['release'])
                rt *= em.snd_rt
            if 'vib_depth' in _sd:
                _SV[0] = _sd['vib_depth']
            if 'vib_rate' in _sd:
                _SV[1] = T.sound_vib_rate(_sd['vib_rate'])
            if 'vib_delay' in _sd:
                em.vibrato_delay = T.sound_vib_delay(_sd['vib_delay'])
            em.sound_pending = (len(A['om']), nt.pc, _sd)
        # The ATTACK's share of the note is a property, because a reverse cymbal
        # needs almost all of it; see SynthProperties.attack_fraction_max. So is
        # the RELEASE's (release_fraction_max): 0.45 for a damper or a bow, and
        # none for a voice whose release is its own length, whatever the note
        # (a plucked string's ring after the finger lifts, GS's per-tone
        # release). It had been a flat 0.45 "because nothing wants more", and
        # an eighth-note koto was cut dead.
        _afm = getattr(props, 'attack_fraction_max', 0.45)
        _rfm = getattr(props, 'release_fraction_max', 0.45)
        nt.fade = max(1e-4, min(at, _afm*dur))*SR
        nt.rel = max(1e-4, rt if _rfm is None else min(rt, _rfm*dur))*SR
        if (nt.ch, nt.note, nt.on) in _SLUR_OUT and getattr(props, 'slur_cuts_release', False):
            nt.rel = min(nt.rel, max(RETRIGGER_FADE, getattr(props, 'legato_attack_s', 0.0) or 0.0) * SR)
        # ...and no longer than until this same string is plucked again, but
        # never SHORTER than a steal fade. A sampler stealing a voice does not
        # cut it, it fades it over a few milliseconds, because a cut is a step
        # and a step is a click -- the same lesson as the release jitter floor
        # in synthkernel.c. Bach's tightest repeat here leaves 1.3 ms, and five
        # notes in BWV 971 come in under 2, so the floor does real work. Where
        # it exceeds the gap the old note runs a few ms into the new one, which
        # is inaudible and is what a real damper does anyway: felt takes time.
        # _nx was looked up above, before the pedal could move `off`.
        if _nx is not None and _nx > nt.off:
            nt.rel = min(nt.rel, max(RETRIGGER_FADE, _nx - nt.off)*SR)
        # ONE VOICE CANNOT BE IN TWO PLACES. A mono note cut by the next one
        # hands its voice straight over: the release is the steal-fade and not
        # the instrument's own, which would leave the old pitch sounding under
        # the new one for as long as the instrument rings.
        if _mcut or _scut:
            nt.rel = min(nt.rel, RETRIGGER_FADE * SR)
        # chiff burst width: short/capped, decoupled from the slow speech fade
        # A CONSONANT IS NOISE FOR ITS WHOLE LENGTH. The 45% cap is right for
        # a pipe, where chiff is a transient before the tone settles -- but a
        # consonant has no tone to settle into, and capping it left the back
        # 55% of every burst as a pure harmonic series on whatever base
        # frequency the band happened to need: a different pitch per consonant,
        # which is to say a beep. Ben: "sounds like R2D2".
        nt.chiff = max(1e-4, min(props.chiff_time(nt.f0, at), 0.45*dur))*SR
        # per-note timing jitter delays the strike; pitch jitter detunes the whole note
        nt.non = (nt.on + getattr(props,'attack_jitter',0.0))*SR; nt.noff = nt.off*SR
        # a reversed note's partials are emitted backwards, ending at its note-off (_reverse_partial)
        em.reverse = (nt.non, nt.noff) if getattr(props, 'played_backwards', False) else None
        em.jitter_scale = (1.0 + getattr(props,'pitch_jitter',0.0)) * _XP
        em.transposed = _XP != 1.0
        em.xp = _XP                    # (the engine's NoteIn.xp)
        # ...AND WHETHER THIS NOTE CAN BE BENT AT ALL. Per NOTE and not per
        # channel, because a channel can change program mid-piece (passac.mid
        # cycles six of them), so each note is judged by its own class.
        em.bend_row = (brow_of.get(nt.ch, -1)
                  if getattr(nt.pc, 'pitch_bendable', True) else -1)
        if nt.ch in bbrow_of and (props.breath_pitch_cents > 0.0 or props.breath_wobble_db > 0.0):
            em.bend_row = bbrow_of[nt.ch][0]    # the player's breath: the tone's level and pitch
        if _pna and _pna[2] >= 0:
            em.bend_row = _pna[2]            # its own row: per-note pitch that moves
        _mpa = _MPE_AT.get((nt.ch, nt.note, nt.on))
        if _mpa is not None:
            em.bend_row = _mpa[1]            # MPE: the note's own row, or none
        _mea = _MEEND_AT.get((nt.ch, nt.note, nt.on))
        if _mea is not None:
            em.bend_row = _mea[1]            # the meend: the note's own row, or none
        if _sir is not None:
            em.bend_row = _sir[0][0]         # the siren's rotor (its lower disc's, a rank's below)
        _als = _ALIAS_AT.get((nt.ch, nt.note, nt.on))
        _DL[0] = getattr(props,'left_hrtf_delay',0.0)*SR; _DL[1] = getattr(props,'right_hrtf_delay',0.0)*SR
        nt.li, nt.ri = props.left_incidence, props.right_incidence
        # A SECTION IS PEOPLE IN CHAIRS, not a point. Each player is a separate
        # source and gets its own ears; the kernel already carries per-partial
        # aL/aR and delL/delR, so this costs nothing to render -- it is paid once
        # here, at build time. None for anything that is one body (a piano's
        # three strings share a hammer; a drum head's modes share a membrane).
        onsets = (props.section_onsets_at(nt.f0)
                  if hasattr(props, 'section_onsets_at') else None)
        em.pos_x = getattr(props,'position_x',0.0); em.pos_z = getattr(props,'position_z',0.0)
        # The consonant bursts are built before this loop runs, so they never
        # saw a props and never got a room -- see the reflection pass below.
        if _GSX.part_of(em.channel) not in _CONS_SRC:
            # (the part's: its consonant bursts carry its MIDI channel)
            _CONS_SRC[_GSX.part_of(em.channel)] = (props, em.pos_x, em.pos_z, em.radius)
        if getattr(props, 'plunger', False) and em.channel not in _FILTER_CH:
            # A PLUNGER (efxfilter.plunger): the channel's moving filter, the
            # player's hand on the channel's aftertouch -- the part's, as an
            # insertion effect's wah is
            _FILTER_CH[em.channel] = __import__('efxfilter').plunger(ats.get(nt.ch, ()))
        if getattr(props, 'mouth_states', None) and em.channel not in _FILTER_CH:
            # A DIDGERIDOO'S MOUTH (efxfilter.mouth): the player's formants
            # wandering over the drone, the channel's moving filter -- or, when
            # the file moves the mod wheel, set by it ("oo" at 0, "ah" at 127)
            _FILTER_CH[em.channel] = __import__('efxfilter').mouth(
                props.mouth_states, props.mouth_dwell_s, props.mouth_glide_s, props.mouth_floor, seed=int(em.channel),
                wheel=[(_t, _v) for _t, _cc, _v in ccs.get(nt.ch, []) if _cc == T.WHEEL_CC['mouth']])
        _note_amp_drive(em, props, nt, _AMP_CH, _AMP_IMB, _AMP_LV0, _AMP_REF, _EFXN, ccs)
        # A VOICE's OWN GATE (noise_gate: a chugging rhythm guitar's, 28.1):
        # its rows alone through efxbus.NoiseGate over the whole file, on the
        # tone's bus as a tone's own insertion effect is
        _ngk = _GSX.TONE_BUS + em.channel
        if getattr(props, 'noise_gate', None) and _ngk not in _BUS_CH and not MOOG_NEUTRAL:
            _ngkw = dict(props.noise_gate)
            if _ngkw.pop('keyed', False):
                # ...keyed by the channel's keys as played (their own key-ups,
                # before an open string's ring or a pedal held them on)
                _ngkw['keys'] = [(int(round(_n[2] * SR)), int(round(_n[3] * SR))) for _n in notes if _n[0] == nt.ch]
            _BUS_CH[_ngk] = dict(kind='noisegate', kw=_ngkw, spans=[(0, 1 << 62)], mix=(0.0, 1.0))
        _note_insertion_efx(em, props, nt, _AMP_CH, _AMP_IMB, _AMP_LV0, _AMP_REF, _BUS_CH, _CAB_CH,
                _CHORUS_CH, _EFXEQ_CH, _EFXEV, _EFXN, _EFX_CH, _FILTER_CH, _LESLIE_CH, _REVERB_CH,
                _TREM_CH, notes)
        if getattr(props, 'sympathetic_gain', 0.0) and em.channel not in _SYM_CH:
            _SYM_CH[em.channel] = props
        _note_register(em, props, nt, _PEDV_CH, _PED_CH, _REG_CH, _SOST_HELD, _pedal_damping_of,
                _pedal_spans_of, grow_of, rankev_of)
        if getattr(props, 'cabinet', None) and em.channel not in _CAB_CH:
            # TUNING_CABINET=0 takes the speaker out, which is not a setting
            # anyone wants to play through -- it is the A/B that shows what the
            # cabinet is for, since a clipped signal without one has harmonics
            # all the way to Nyquist.
            if os.environ.get('TUNING_CABINET', '1') != '0':
                _CAB_CH[em.channel] = props.cabinet
        if getattr(props, 'clav_panel', False) and em.channel not in _CLAV_CH:
            # CC1 IS THE TONE ROCKERS. Six switches sit left of a D6's keyboard
            # and four of them are the tone section; the wheel sweeps those four
            # darkest to brightest. A file with no CC1 gets the panel at rest,
            # every rocker up, which is what CLAV_FLAT is.
            #
            # ONE VALUE FOR THE PIECE, from the channel's first CC1, the same
            # rule the amplifier's drive follows: a player sets the rockers and
            # then plays, where live it is a control being moved.
            _c1 = [v for t, cc, v in in_order(ccs.get(_GSX.part_of(em.channel), [])) if cc == T.WHEEL_CC['tone']]
            _set = (int(round(_c1[0] / 127.0 * (len(T.CLAV_TONE) - 1)))
                    if _c1 else T.CLAV_FLAT)
            _set = int(os.environ.get('TUNING_CLAV', _set))
            if _set != T.CLAV_FLAT:
                _CLAV_CH[em.channel] = _set
        _note_tremolo(em, props, _TREM_CH, ccs)
        # CC93 CHORUS. The send is the CHANNEL's; the offsets are the VOICE's,
        # because on a string machine or a synth pad the chorus is part of what
        # the instrument is and its comb is already declared. Anything else
        # gets a plain pair, which is a chorus pedal in front of it.
        #
        # Read once per channel, like the other effect settings here: a send
        # that moved mid-note would have to scale the copies' gain per block,
        # and nothing in this file does that to a partial already written.
        # CC91 REVERB SEND IS A DISTANCE. This renderer has no wet/dry knob and
        # never did: roomtail sets the reverberant field against the direct
        # sound at the SOURCE DISTANCE, through the room constant
        # (roomtail.decay_and_level). T60 does not contain r at all; only the
        # ratio does, and it goes as r squared.
        #
        # So the send is how many times the nominal distance this channel
        # stands at, and GM's default of 40 IS that nominal distance -- a file
        # that never sends CC91 renders exactly as it did. 0 puts the source on
        # the microphone and 127 puts it 3.2 times out, which on the hall
        # preset is 11.8 m, past the 6-7.8 m where the room overtakes the
        # direct sound.
        #
        # Because the IR's SHAPE does not depend on r and only its amplitude
        # does, a whole channel's contribution to the tail is one scalar --
        # which is a textbook send bus, arrived at from the room equation
        # rather than bolted onto it.
        if em.channel not in _REVERB_CH:
            _c91 = [v for t, cc, v in in_order(ccs.get(_GSX.part_of(em.channel), [])) if cc == 91]
            if _c91:
                _REVERB_CH[em.channel] = _c91[0] / float(GM_DEFAULT_REVERB)
            elif getattr(props, 'reverb_distance', None) is not None:
                # A VOICE'S OWN DISTANCE, where the file says none: the
                # gunshot stands back (tonelib.GunshotProperties). A CC91 on
                # the channel overrides it, as a desk's send would.
                _REVERB_CH[em.channel] = float(props.reverb_distance)
        _note_chorus_send(em, props, _CHORUS_CH, ccs)
        if getattr(props, 'leslie', False) and em.channel not in _LESLIE_CH:
            # CC1 IS THE HALF-MOON SWITCH: >=64 tremolo, below chorale. A
            # rotor has momentum, so this is a history of requests and not a
            # speed -- leslie.Rotor spends real seconds getting between them.
            import leslie as _LES0
            _req = [(t, _LES0.zone(v)) for t, cc, v in in_order(ccs.get(_GSX.part_of(em.channel), []))
                    if cc == T.WHEEL_CC['leslie']]
            if not _req or _req[0][0] > 0.0:
                _req.insert(0, (0.0, _LES0.TREMOLO
                                if getattr(props, 'leslie_fast', True)
                                else _LES0.CHORALE))
            _LESLIE_CH[em.channel] = _req
        elif getattr(props, 'spectratone', None) and em.channel not in _LESLIE_CH:
            # THE SPECTRA-TONE (spectratone.py): its one rotor, CC80 the
            # THEATER/CATHEDRAL rocker -- below 64 Cathedral (slow)
            import spectratone as _ST0
            _LESLIE_CH[em.channel] = _ST0.channel(
                _ST0.requests([(t, v) for t, cc, v in in_order(ccs.get(_GSX.part_of(em.channel), []))
                               if cc == T.WHEEL_CC['leslie']],
                              getattr(props, 'spectratone_fast', True)),
                props.spectratone)
        # THE ROTARY HEARD (tonelib.ROTARY_CC, CC82): the part's timeline on
        # each of its rotary channels -- an organ's, an insertion Rotary's, a
        # parallel type's branch B -- once
        for _lc in (em.channel, em.channel + _GSX.VIRT):
            _lr = _LESLIE_CH.get(_lc)
            if _lr is None or _lc in _LES_MICS:
                continue
            _LES_MICS.add(_lc)
            _m82 = [(t, v) for t, cc, v in in_order(ccs.get(_GSX.part_of(em.channel), [])) if cc == T.ROTARY_CC]
            if not _m82:
                continue
            if isinstance(_lr, dict):
                _lr['mics'] = _m82
            else:
                import leslie as _LES1
                _lr = _LES1.Requests(_lr)
                _lr.mics = _m82
                _LESLIE_CH[_lc] = _lr
        seats = props.section_seats() if hasattr(props,'section_seats') else None
        if seats:
            nt.li, nt.ri, _sd0, _sd1 = seats[0]
            _DL[0] = _sd0*SR; _DL[1] = _sd1*SR
        nt.cv = props.chiff_volume; nt.cc = props.chiff_cycle
        nt.crl = getattr(props,'chiff_release',1.0) or 0.0; nt.sjit = props.sustain_jitter; nt.csc = nt.f0/440.0
        sjit_n = nt.sjit; _pjit = getattr(props, 'jitter_by_partial', False)
        _CBW[0] = getattr(props,'chiff_bandwidth',None) or RAND_GRAN
        _CBW[1] = getattr(props,'chiff_bandwidth_hz',None) or 0.0
        _TB[0] = getattr(props,'tension_bend',0.0) * props.tension_stroke()
        # ...NOT ON A SLUR where the voice says so (tonelib tension_bend_slurs:
        # a hichiriki's enbai lips up only the note a phrase starts on)
        if _slurred and not getattr(props, 'tension_bend_slurs', True):
            _TB[0] = 0.0
        _TB[1] = getattr(props,'tension_settle_time',0.28) or 0.28
        _TB[2] = getattr(props,'tension_settle_cutoff',1.8)
        # A DRUM MACHINE'S SWEEP (tonelib tension_log): the same start, 1 +
        # bend, but falling evenly in PITCH, as an exponential control voltage
        # does; the kernel takes it as the start's ln-ratio and a NEGATIVE
        # cutoff, scaled down (synthkernel.c tbend_log: the linear lines read
        # it first, as a time, and must find it all but zero)
        if getattr(props, 'tension_log', False) and _TB[0] > -1.0:
            _TB[0] = math.log1p(_TB[0])
            _TB[2] = -abs(_TB[2]) / TBEND_CUT_SCALE
        _TBN = (_TB[0], _TB[1], _TB[2])   # note-level bend, restored per partial

        # ------------------------------------------------ THE GLIDE, per note
        #
        # A SEPARATE SLOT FROM _TB, and the two lines above are why: mode lock
        # overwrites the tension-bend triple PER PARTIAL a few lines down, and
        # mode lock is carried by brass and strings -- exactly the voices that
        # glide. Portamento cannot borrow those three floats because the voices
        # that need them are the voices already using them.
        #
        # THE RATIO CANCELS EVERYTHING THE CHANNEL DID. Source and target are
        # the same channel, so the static bend, the octave transposition and
        # the GM2 scale table are the same multiplier on both and divide out:
        # the tuning table's own ratio is the whole answer, and it is exact.
        _GL[0] = 0.0
        # THE SMEAR IS THE SAME GLIDE TERM, one step at a time: each rung of the
        # run arrives FROM the one below rather than starting on its own pitch.
        # It has to be that way round and not "leans toward the next", because
        # the kernel's curve always ENDS on the pitch the note was built at --
        # a glide here is something a note arrives from, never something it
        # departs toward.
        #
        # At CC5 = 0 tau collapses and every step is clean; opening it stretches
        # each arrival until a step is still moving when the next begins, and a
        # staircase with no flat left on it is a half-valve.
        if _gl is not None and _gl[1] > 0.0 and _gl[2] is not None:
            _stau = _gl[3] * _gl[1] * 0.75
            if _stau > 2e-3 and nt.freq[_gl[2]] > 0.0:
                _GL[0] = T.glide_g(nt.freq[nt.note], nt.freq[_gl[2]])
                _GL[1] = _stau
                _GL[2] = _stau * T.PORTA_SETTLE_TAUS
        _gsrc = _GLIDE_SRC.get((nt.ch, nt.note, nt.on))
        _gmech = getattr(nt.pc, 'glide_mechanism', None)
        if (_GL[0] == 0.0 and _gsrc is not None and _gmech
                and 0 <= _gsrc < len(nt.freq) and nt.freq[_gsrc] > 0.0):
            # CAN THE MECHANISM REACH? A hand and a slide have a compass and a
            # circuit does not, and a valved gliss does not reach at all -- it
            # crosses harmonics, which is a different thing and is handled by
            # the lattice rather than by this test.
            _reach = getattr(nt.pc, 'glide_reach_semitones', None)
            if _reach is None or abs(nt.note - _gsrc) <= _reach + 1e-9:
                _gg = T.glide_g(nt.freq[nt.note], nt.freq[_gsrc])
                _gtau = T.glide_tau(_porta_cc5_at(nt.ch, nt.on),
                                    nt.freq[nt.note], nt.freq[_gsrc], _gmech)
                _GL[0] = _gg
                _GL[1] = _gtau
                _GL[2] = _gtau * T.PORTA_SETTLE_TAUS
        # No _GLN beside _TBN: nothing overwrites the glide per partial, because
        # a glide is a fact about the NOTE. Mode lock is a fact about a partial,
        # which is the whole reason these are two triples and not one.
        # A pipe's passive modes start sharp and are pulled into lock by the drive
        # (mirrors tonelib: mode_lock_offset_for / mode_lock_time). It reuses the
        # kernel's per-partial pitch-bend slot -- a voice never needs both, since
        # tension bend is a struck string and mode lock is a driven air column.
        mls = getattr(props,'mode_lock_spread',0.0)
        stops = props.stop_ranks if nt.organ else [("_",1.0,1.0)]
        # THE HARMONIUM'S EFFECT STOPS, each read at NOTE-ON -- the moment CC11
        # is read for loudness -- from the gate events the stop word made. See
        # tonelib above harmonium_pressure (the Expression) for all three.
        _hx = None; _hperc = False; _hbox = None
        if nt.organ and 'expression' in rankev_of[nt.organ_key]:
            _st = lambda k: T.stop_drawn_at(rankev_of[nt.organ_key].get(k, ()), nt.on)
            _hx = harmonium_note_pressure(em, nt)       # (its half's wind at its onset, Pa)
            _hbox = harmonium_note_box(em, nt, rankev_of[nt.organ_key])   # (its half's box)
            if _hbox == (0.0, False):
                _hbox = None
            _hperc = _st('percussion')
            if _st('tremolo') and getattr(props, 'stop_tremolo_depth', 0.0) > 0.0:
                # (its bellows quicker with the wind, and in the treble half
                # its own smaller one)
                _twind = _hx if _hx is not None else T.HARMONIUM_PRESSURE_REF
                _HTREM_CH[em.channel] = (float(T.harmonium_tremolo_hz(props, _twind, nt.note >= T.HARMONIUM_SPLIT)),
                                 float(props.stop_tremolo_depth), False)
                em.htrem_pending = len(A['om'])
                em.htrem_cfg = _HTREM_CH[em.channel]    # (this note's own: _HT_ROWS keeps it)
        em.hbox = _hbox                 # (its half's box: the tone loop's, harmonium_box_tone)
        transverse = []   # (freq, raw gain, decay dbps) of the main partials, for phantom pairing
        em.msgr_knobs = _msgr_at(nt.ch, nt.on)     # (a Messenger-mode channel's knobs: CC86)
        stops = _note_moog(em, props, nt, A, _CBW, _CMXEV, _MF104, _MOOG_FT, _MOOG_KN, _MOOG_KROW,
                _MOOG_KVAR, _MOOG_MKI, _MOOG_MPC, _MOOG_MPI, _MOOG_MPK, _MOOG_MPKN, _MOOG_MPR,
                _SND_TL, _VB, _kn_moves, _mmgr, _sbias, _sctl, _snd_d, emit_partial, stops)
        _wn = None
        # (the engine's sound controls: a time or the vibrato, not the colour CC71/74/75 shape)
        if (_vst0 is not None and em.nsnap is not None and set(_sd) <= _NV_SOUND and _XP == 1.0
                and (nt.organ or not (_hx or _hperc))):     # (an organ's effect stops are organ.c's)
            _wn = _note_native_begin(em, props, nt, stops, onsets, seats, mls, _als, _sir, _vst0, _eff,
                                     _nx, _mcut or _scut, _slurred, (nt.ch, nt.note, nt.on) in _SLUR_OUT,
                                     _SONG if choked is None and not _scut else None, _off_key,
                                     _plain_pitch(nt, _pna, _press, _XP, _EFXN, _mpe_member, _MPE_AT, _MEEND_AT,
                                                  FREQ_E), _seat, _held, press=_press,
                                     organ=((rankev_of[nt.organ_key], [grow_of[(nt.organ_key, _r[0])] for _r in stops],
                                             crow_of[nt.organ_key], wrow_of, wcombo, em.bend_row)
                                            if nt.organ else None))
        if _wn is not None and NATIVE_TONE == 'on':
            _rb0 = len(A['om'])
            _note_native_apply(em, props, nt, A, _wn, _VB)
            if _wn[3].ring1 > _wn[3].ring0:     # (its other strings: the engine's note made them)
                _RING.append((_rb0 + _wn[3].ring0, _rb0 + _wn[3].ring1))
            if _wn[3].n_push:               # (an organ's push, the tone's last rows: recorded as _push_finish does)
                _PUSH_ROWS.append((len(A['om']) - _wn[3].n_push, len(A['om'])))
        else:
            _pjit = _note_strike_noise(em, props, nt, _CBW, _VB, _pjit, emit_partial, random)
        if not (_wn is not None and NATIVE_TONE == 'on'):      # (the engine's note struck its layer)
            _note_struck_layer(props, nt, emit_partial, random)
        if not (_wn is not None and NATIVE_TONE == 'on'):
            _note_ring(em, props, nt, A, _RING, _VB, emit_partial, random)
        if (getattr(props, 'touch_leak_db', None) is not None and (props.harmonic_touch or 1) > 1
                and not (_wn is not None and NATIVE_TONE == 'on')):     # (the engine's note made them)
            # A TOUCHED STRING'S OTHER MODES (tonelib.SynthProperties.touch_leak_db):
            # the modes the finger kills sound for a moment first, at k/n of
            # the note -- between its harmonics, not on them -- each as the
            # string would have it untouched, dying at touch_leak_dbs. Their
            # phases from the note, as the ring rows' are.
            _n = props.harmonic_touch
            _fs = nt.f0 / _n
            _Bs = (props.inharmonicity_coefficient_for_frequency(_fs)
                   if props.inharmonicity_dynamic else props.inharmonicity_coefficient)
            em.player = 0
            _VB[0], _VB[1], _VB[2] = 0.0, 5.5, 0.0
            _lrng = random.Random(int(round(nt.on * 1e6)) * 149 + nt.note * 17 + nt.ch)
            _llr = math.log(10.0) / 20.0 * props.touch_leak_dbs
            for _k, _a in props.touch_leak_modes():
                _hf = _fs * _k * (1.0 + 0.5 * (_k * _k - 1.0) * _Bs if _Bs > 0 else 1.0)
                if _hf >= 0.45 * SR:
                    continue
                _gM = _a * props.radiation_gain(_hf)
                emit_partial(2 * math.pi * _hf / SR, _gM * props.hrtf_gain(_hf, nt.li),
                             _gM * props.hrtf_gain(_hf, nt.ri), _gM, _hf, nt.non, max(nt.noff, nt.non + 0.5 * SR),
                             nt.fade, nt.rel, nt.chiff, _llr, 0.0, 0.0, 0.0, 0.0,
                             nt.cc, nt.crl, 0.0, nt.csc, -1, 0, ph0=_lrng.random() * 2.0 * math.pi)
        if not (_wn is not None and NATIVE_TONE == 'on' and _NV_breath(nt.pc)):
            _note_breath_noise(em, props, nt, _CBW, _VB, _slurred, bbrow_of, emit_partial)
        if _wn is not None and NATIVE_TONE == 'on' and _NV_grains(nt.pc):
            # (the engine's note dropped them: its rows are in, live's onsets from its own count)
            _GRAIN_ROWS.append((_wn[4] + _wn[3].grain0, _wn[4] + _wn[3].grain1))
            em.no_reflections = False
        else:
            _note_grains(em, props, nt, A, _CBW, _GL, _GRAIN_ROWS, _VB, bbrow_of, emit_partial, random)
        if _wn is not None and NATIVE_TONE == 'on' and getattr(props, 'shake_noise', False):
            stops = ()          # (the engine's note shook: its rows are in)
        else:
            stops = _note_shake_noise(em, props, nt, _CBW, _VB, _held, emit_partial, stops)
        if _wn is not None and NATIVE_TONE == 'on' and _NV_events(nt.pc):
            em.no_reflections = False   # (the engine's note made its timed noise: its rows are in)
        else:
            _note_noise_events(em, props, nt, _CBW, _VB, emit_partial)
        if _wn is not None and NATIVE_TONE == 'on' and getattr(props, 'pulse', False):
            stops = ()              # (the engine's note pulsed: its rows are in)
        else:
            stops = _note_pulse(em, props, nt, _VB, emit_partial, stops)
        _bnote = em.bend_row          # the note's own row, which a chest row multiplies
        # THE NOTE'S GAIN where it has no stops (a Moog, a shaken noise, a
        # pulse): the release click below rides it, and without this it rode
        # whatever note last had stops -- or raised, on the first
        gain = 1.0
        if _wn is not None and NATIVE_TONE == 'on':
            gain = 1.0          # the one stop's (_tone_apply)
        else:
            gain = _note_stops(em, props, nt, A, B, _CBW, _DL, _PUSH_SEG, _SPANNED, _TB, _TBN, _VB, _afm,
                    _als, _bnote, _hperc, _hx, _phrase_of, _pjit, _sir, crow_of, dur, emit_partial, gain,
                    grow_of, mls, onsets, random, rankev_of, seats, sjit_n, stops, transverse, wcombo,
                    wrow_of)
        # MARKED AFTER THE WHOLE NOTE, not inside the harmonic loop: the guard
        # above runs once per harmonic, so marking it there would emit the drone
        # for harmonic 1 and skip it for every other.
        if getattr(props, 'unison_spans_part', False):
            _SPANNED.add((nt.ch, _phrase_of(nt.ch, nt.on)[0]))
        if _wn is None or NATIVE_TONE != 'on':
            _note_phantoms(em, props, nt, transverse, emit_partial)
        # (the engine's note ends with its key-up's click, as the Python's does)
        cdb = getattr(props, 'release_click_db', None)
        _eclick = _wn is not None and cdb is not None and bool(props.release_click_modes)
        if _wn is not None and NATIVE_TONE == 'check':
            if nt.organ and not getattr(props, 'release_click_db', None):
                # (the push, which the next note would make before anything else: the engine's is its own)
                _push_finish(em.push_pending); em.push_pending = None; del _PUSH_SEG[:]
            if _eclick:
                _rel0 = len(A['om'])
                _note_release_click(props, nt, A, _REL_JACKS, cdb, emit_partial, gain, random, rankev_of)
                if len(A['om']) > _rel0:
                    _REL_ROWS.append((_rel0, len(A['om'])))
            _note_native_check(em, nt, A, _wn, B, _TBN)
        # THE MECHANISM LETTING GO. On a harpsichord the key coming up is not
        # only the damper arriving: the jack falls back and its tongue brushes
        # past the string it just plucked. That is a MECHANICAL event, not a
        # string one -- it happens at the same frequencies whatever note was
        # played -- so it cannot be an envelope on the note's own partials, and
        # it is not what chiff does either (chiff is jittered phase ON the
        # partials, so it wears the note's spectrum and fades out with it).
        #
        # It is emitted here as what it is: a separate short event at note-off,
        # at fixed frequencies, riding the note's gain so that a quiet note
        # clicks quietly. Voices that leave release_click_db at None -- every
        # voice but this one -- emit nothing and cost nothing.
        if _eclick and NATIVE_TONE == 'on':
            # the engine's: its last rows, each jack's (rank, offset) as the Python records them
            _o = _wn[3]
            _e = len(A['om'])
            if _o.n_click:
                _REL_ROWS.append((_e - _o.n_click, _e))
            _j0 = _e - _o.n_click
            for _q in range(_o.n_jack):
                _jn = _o.jack_n[_q]
                if _o.jack_rank[_q] >= 0 and _jn:
                    _REL_JACKS.append((_j0, _j0 + _jn, props.stop_ranks[_o.jack_rank[_q]][0], _o.jack_off[_q]))
                _j0 += _jn
        elif not _eclick:
            _rel0 = len(A['om'])
            _note_release_click(props, nt, A, _REL_JACKS, cdb, emit_partial, gain, random, rankev_of)
            if len(A['om']) > _rel0:
                _REL_ROWS.append((_rel0, len(A['om'])))

    for _ev in notes:
        _build_note(_ev)
    em.reverse = None
    em.note_end = len(A['om'])   # the last note's rows end here (stroke_rows)
    _snd_finish(em.sound_pending)      # the last note's CC71/74/75, as the loop gives the others
    _push_finish(em.push_pending)
    if em.htrem_pending is not None:
        _HT_ROWS.append((em.htrem_pending, len(A['om']), em.htrem_cfg)); em.htrem_pending = None
    # the last strike's rows end here -- before the stream hears them
    if em.register_open is not None:
        em.register_open['rows'] = (em.register_open['rows'][0], len(A['om'])); em.register_open = None
    if _DAMP_OPEN[0] is not None:
        _damp_close(len(A['om']))
    _gsw = em.gs_delay_open
    if em.gs_delay_open is not None:
        if len(A['om']) > em.gs_delay_open[0]:
            _GSDN.append((em.gs_delay_open[0], len(A['om']), em.gs_delay_open[2], em.gs_delay_open[1]))
        em.gs_delay_open = None
    _par_close(_gsw)
    if sink is not None:
        if em.stream_row0 is not None:
            sink(A, em.stream_row0, len(A['om']), None)
        # the note rows only, so far: the post-passes and the windowed render
        # are the next phases of the streaming renderer
        return dict(N=N, nblk=nblk, P=len(A['om']), notes=len(notes),
                    # which post-passes this file would run, by channel
                    effects={k: sorted(v) for k, v in (
                        ('sympathetic', _SYM_CH), ('mf104', {i for i, _, _ in _MF104}), ('tubeamp', _AMP_CH),
                        ('clavinet', _CLAV_CH), ('harmonium tremolo', _HTREM_CH), ('tremolo', _TREM_CH),
                        ('chorus', _CHORUS_CH), ('cabinet', _CAB_CH), ('leslie', _LESLIE_CH),
                        ('filter', _FILTER_CH)) if v})

    # A CONSONANT IS SUNG BY THE SECTION, NOT BY A POINT.
    #
    # This is why the consonants sat forward of the choir. A vowel is rendered
    # once per SEAT -- section_seats() gives every singer their own position,
    # their own pair of ear delays, their own onset -- so it arrives as a body
    # of people spread across the stage. The burst was emitted once, at one
    # pan, from one place. Decorrelating its two channels helped and did not
    # fix it, because the problem was never stereo width: it was that eighteen
    # singers made the vowel and one made the consonant.
    #
    # So each burst is now emitted once per seat, with that seat's ear gains
    # and delays, its own noise, and its own small timing scatter -- because
    # singers do not release a /t/ on the same sample, which is precisely why
    # choral consonants are hard to get together. Amplitude divides by the
    # square root of the count, the seats being incoherent.
    #
    # They also get the room, for the same reason: reflections are emitted as
    # partials, and a burst is not a partial, so until now every consonant was
    # dry against voices that each carried their images. Each image is taken
    # at the BURST'S OWN centre frequency -- every term in a reflection is
    # frequency-dependent, and a consonant lives two octaves above a vowel --
    # and panned from the IMAGE's direction, not the source's, which is what
    # makes a reflection widen rather than thicken.
    cons_bursts = [_cons_expand(_bi, _b) for _bi, _b in enumerate(cons_bursts)]

    (_sym0, _sym1) = _prep_sympathetic(A, _F_SYM, _REG_CH, _SYM_CH, sink)

    _pcols = PARTIAL_COLS + ('az', 'dr')
    (_arr, _pcols) = _prep_copy_tracks(A, _DAMP_TRACKS, _pcols)
    N = _prep_delays(A, N, _GSDN, _MF104, _MOOG_FT, _MOOG_MKI, _MOOG_MPI, _pcols)

    N = _prep_ring_length(A, N, total)

    _prep_amplifier(A, _AMP_CH, _AMP_IMB, _AMP_REF, _arr, _pcols)

    _prep_clav_rockers(A, _CLAV_CH)

    _prep_tremolo(A, _HTREM_CH, _HT_ROWS, _TREM_CH, _pcols)

    _prep_scanner(A, _SCAN_CH, _pcols)

    _prep_chorus(A, _CHORUS_CH, _pcols)

    _prep_insertion_eq(A, _EFXEQ_CH)
    _prep_cabinet(A, _CAB_CH, _pcols)

    _prep_rotating_speaker(A, _LESLIE_CH, _LFLIP, _pcols)

    P = len(A["om"])
    def arr(k,dt):
        col = A[k]
        if getattr(col, 'typecode', None) == {'f4': 'f', 'i4': 'i'}.get(dt) and len(col):
            a = np.frombuffer(col, dt)      # stored as it ends: no copy
        else:
            a = np.ascontiguousarray(np.array(col, dt))
        A[k] = None             # each column freed as it is converted: never both at once
        return a
    # Effective Q per band: direct energy over energy fed to the room. One
    # number per octave, derived from what this piece actually radiated rather
    # than guessed once for the whole orchestra.
    room_q = []
    for i, f in enumerate(ROOM_BANDS):
        d, r = _QACC[i]
        room_q.append((f, (d / r) if r > 0.0 else 1.0, d))
    # MASTER VOLUME, the device's own fader: every channel, after everything.
    # A GM System On puts it back to full. Kept as (sample, gain) steps and
    # ramped where it is applied, in synth_window.
    mvol = _mvol()
    _mt = _moog_tables()
    FT, KN, MPI, MPC, MPR, MKI, MPK = (_mt[k] for k in ('FT', 'KN', 'MPI', 'MPC', 'MPR', 'MKI', 'MPK'))
    prep = dict(lib=lib, P=P, N=N, nblk=nblk, total=total, sh=sh, G=G, S=S, BR=BR, BC=BC, BL=BL,
                FT=FT, KN=KN, knk=_mt['knk'], kb0=_mt['kb0'], MPI=MPI, MPC=MPC, MPR=MPR, MKI=MKI, MPK=MPK,
                mvol=mvol,
                cons_bursts=cons_bursts,
                room_q=room_q, reverb_send=dict(_REVERB_CH), reverb_steps=dict(_REVERB_STEPS),
                fader_rows=dict(_LROW),      # THE CHANNEL FADER: {channel: row}
                # which rows are sympathetic strings' (live's meend leaves them
                # at their own pitch: Live._meend_retune)
                sym_rows=(_sym0, _sym1), ring_rows=list(_RING), push_rows=list(_PUSH_ROWS), leslie_flip=list(_LFLIP),
                grain_rows=list(_GRAIN_ROWS),
                # the scanner's rows by channel (live: its slots onto a part's
                # own scanner row -- a template's row index means nothing there)
                scan_rows={c: v[0] for c, v in _SCAN_CH.items()},
                # ...AND A STROKED NOTE'S STROKES (rasp_strokes: a machine gun's
                # train, a bark's pulses, the guiro's ridges): each keeps its
                # place in the note, where live had put them all at the press
                stroke_rows=[(_a, _b) for (_a, _s), (_b, _) in
                             zip(_NOTE_ROW0, _NOTE_ROW0[1:] + [(em.note_end, False)]) if _s and _b > _a],
                rel_rows=list(_REL_ROWS), rel_jacks=list(_REL_JACKS))
    for k,dt in FINAL_DTYPES:
        prep[k] = arr(k, dt)
    # THE HALF-PEDALLED ROWS (damper.py; synth_voice_damp): each row's track
    # and weight, and the tracks end to end, each over its own blocks. Absent
    # (no 'DM') for every file whose pedal is a switch.
    if _DAMP_TRACKS:
        _root = np.asarray(A.pop('dsrc'), np.float64).astype(np.int64)
        if len(_root) != P:
            # (a pass that did not carry the column: the notes' own rows only)
            print("  half-pedal: a pass dropped the copies' source rows; the notes alone")
            _root = np.full(P, -1, np.int64)
            for _x in _DAMP_TRACKS:
                _root[_x[0]:_x[1]] = np.arange(_x[0], _x[1])
        _got = _DMP.onto_tracks(_DMP.Tracks(_DAMP_TRACKS), np.where(fast_rows(prep), -1, _root),
                                _root == np.arange(P), prep['non'], prep['nf'], BLK)
        if _got is not None:
            prep.update(_got[0])
            print("  damper tracks: %d released notes (the half-pedal's band, an organ's sustain)%s"
                  % (len(_DAMP_TRACKS), (", %d copied rows with them" % _got[1]) if _got[1] else ""))
    # THE LESLIE'S LOBE (leslie.lobe_columns): each row's rotor and lobe, and
    # the rotors' angles on the grid -- the kernel swings the level
    if A.get('lsr') is not None:
        import leslie as _LES
        for k, dt, _ in _LES.LOBE_COLS:
            prep[k] = arr(k, dt)
        prep['LANG'] = _LES.angle_table(_LESLIE_CH, _LES.make_rotors(_LESLIE_CH), N, SR, BLK)
    if _FILTER_CH:
        filter_prep(prep, _FILTER_CH, N)
    if _BUS_CH:
        prep['bus'] = dict(_BUS_CH)
    return prep


def filter_prep(prep, channels, n):
    """A MOVING FILTER's columns and control table (efxfilter) on a kernel
    table: the filter columns from its rows' channels, FCT for the file's
    length -- and, where the table has no rotor, the Leslie's columns on no
    rotor, so the lobe kernel (which carries the filter) can take it."""
    import efxfilter as _EF
    import leslie as _LES
    P = len(prep['mch'])
    for k, v in _EF.columns(prep['mch'], channels).items():
        prep[k] = np.ascontiguousarray(v)
    prep['FCT'] = _EF.table(channels, n, SR, _LES.rotor_grid(BLK))[0]
    if prep.get('LANG') is None:
        for k, dt, v in _LES.LOBE_COLS:
            prep[k] = np.full(P, v, dt)
        prep['LANG'] = np.zeros((1, 1), np.float32)

# The table's columns as the kernel takes them (prepare's last step; a
# streamed window's table is converted the same way, streamrender)
FINAL_DTYPES = (("az","f4"),("om","f8"),("p0","f8"),("aL","f4"),("aR","f4"),("aM","f4"),("mch","i4"),("br","i4"),
                ("px","f4"),("pz","f4"),("nf","f4"),
                ("non","i8"),("noff","i8"),("fa","f4"),("re","f4"),("ch","f4"),
                ("logr","f4"),("logrA","f4"),("aft","f4"),("sus","f4"),
                ("cv","f4"),("cc","f4"),("crl","f4"),("sj","f4"),("csc","f4"),("cbw","f4"),
                ("tbav","f4"),("tau","f4"),("tcut","f4"),
                ("gb","f4"),("gt","f4"),("gc","f4"),("vd","f4"),("vdl","f4"),("vr","f4"),("vp","f4"),("delL","f4"),("delR","f4"),
                ("gr","i4"),("cr","i4"),("p0R","f8"),("pl","i4"),("fx","i4"),("mk","i4"),("rdl","f4"),
                ("fmw","f8"),("fmp","f8"),("fmpR","f8"),("nfr","f4"))

# How long a Master Volume change takes to arrive. A step in gain is a step in
# the waveform, and a step is a click -- the same argument RETRIGGER_FADE makes
# for a cut note. Five milliseconds is under anything a fader could be heard
# to glide and over anything a click needs.
MASTER_RAMP_S = 0.005


def master_curve(mvol, n0, n):
    """Master Volume over samples [n0, n0+n), or None if the file never set it.

    Each change ramps linearly from the gain before it over MASTER_RAMP_S.
    """
    if not mvol:
        return None
    ramp = max(1, int(MASTER_RAMP_S * SR))
    g = np.empty(n, np.float32)
    prev = 1.0
    idx = np.arange(n0, n0 + n, dtype=np.int64)
    g[:] = prev
    for s0, v in mvol:
        if s0 >= n0 + n:
            break
        frac = np.clip((idx - s0) / float(ramp), 0.0, 1.0)
        live = idx >= s0
        g[live] = (prev + (v - prev) * frac[live]).astype(np.float32)
        prev = v
    return g


# THE GPU, for a whole file: --gpu or TUNING_GPU=1 (gpurender.FileRenderer).
# Never the default -- it is held to the CPU at ~1e-5, not bit for bit, and
# the corpus and its golden hashes are the CPU's.
# (--gpu is read only when this file is run: live.py --gpu is live's own.)
RENDER_GPU = os.environ.get('TUNING_GPU', '') not in ('', '0')
_GPU = [None]


def _gpu():
    """The OpenCL device, made once; None (and why, once) when there is none."""
    if _GPU[0] is None:
        try:
            import gpurender
            _GPU[0] = gpurender.Gpu()
            print("  gpu: %s" % _GPU[0].name)
        except Exception as e:
            print("  gpu: not available (%s: %s) -- rendering on the CPU" % (type(e).__name__, e))
            _GPU[0] = False
    return _GPU[0] or None


# THE PER-ROW COLUMNS a subset of a kernel table takes (prep_rows): the final
# columns, the rotor's and a moving filter's -- by name, for a table such as
# the Moog's FT is a flat array whose length may happen to equal P
def _row_keys():
    import leslie as _LES, efxfilter as _EF
    return ([k for k, _ in FINAL_DTYPES] + [k for k, _, _ in _LES.LOBE_COLS]
            + [k for k, _, _ in _EF.FILTER_COLS] + ['sw', 'dk', 'dg'])


def prep_rows(prep, mask):
    """prep with only the rows `mask` selects (a part's own bus)."""
    out = dict(prep)
    P = prep['P']
    for k in _row_keys():
        v = prep.get(k)
        if isinstance(v, np.ndarray) and v.ndim == 1 and len(v) == P:
            out[k] = np.ascontiguousarray(v[mask])
    out['P'] = int(np.count_nonzero(mask))
    return out


def render_partials(prep, n0, winlen, L, R):
    """Every partial of prep into L/R over [n0, n0+winlen): on the GPU when
    asked for and the window is the whole file from 0, else synth_partials.
    A PART WITH A BUS OF ITS OWN (prep['bus'], efxbus) renders apart and is
    processed before it joins the rest -- the whole window in one call here,
    so each bus is made fresh (the stream keeps its own across windows)."""
    bus = prep.get('bus')
    if bus:
        import efxbus as _EB
        on = _GSX.bus_mask(prep['mch'], list(bus))    # a part's bus, every tone of it; a tone's, its own
        _render_partials(prep_rows(prep, ~on), n0, winlen, L, R)
        for ch, spec in bus.items():
            m = _GSX.bus_mask(prep['mch'], [ch])
            if not m.any():
                continue
            bL = np.zeros(winlen, np.float32); bR = np.zeros(winlen, np.float32)
            _render_partials(prep_rows(prep, m), n0, winlen, bL, bR)
            oL, oR = _EB.Bus(spec, SR, T.master_gain).process(bL, bR, n0)
            L += oL; R += oR
        return
    _render_partials(prep, n0, winlen, L, R)


def _render_partials(prep, n0, winlen, L, R):
    if prep['P'] == 0:
        return
    if RENDER_GPU and n0 == 0 and _gpu() is not None:
        import gpurender
        gL, gR, _, _ = gpurender.FileRenderer(prep, _gpu()).render(winlen)
        L += gL; R += gR
    else:
        synth_partials(prep, n0, winlen, 0, prep['P'], L, R)


def synth_window(prep, n0, winlen):
    """Synthesise absolute samples [n0, n0+winlen) -> (L, R) float32, gained and
    clipped. Stateless (analytic phase), so a player calls it per audio block."""
    L=np.zeros(winlen,np.float32); R=np.zeros(winlen,np.float32)
    render_partials(prep, n0, winlen, L, R)
    # Friction is not a partial. The consonant bursts are generated and mixed
    # here rather than scheduled as voices -- see noisegen.py for why.
    _NG.mix(L, R, n0, prep.get('cons_bursts'), SR)
    _mg = master_curve(prep.get('mvol'), n0, winlen)
    if _mg is not None:
        L *= _mg; R *= _mg
    L*=T.master_gain; R*=T.master_gain; np.clip(L,-1,1,L); np.clip(R,-1,1,R)
    return L,R

# THE KERNEL'S TIME CHUNKS (its OpenMP splits a window into them) ARE A WHOLE
# NUMBER OF BLOCKS: 86 x 512 = 44 032 samples, just under a second. They were
# a second, 44 100, which no block divides, so the block a chunk edge fell in
# was set up in two halves -- and a note whose onset landed exactly on the
# edge lost the ramp that every other mid-block onset has (its first half was
# a chunk in which the note did not yet exist): 251 blocks of Mars, up to
# 2.4e-2. Whole blocks render alike however a render is cut -- the file, live
# a block at a time, and the GPU.
def _chunk():
    return BLK * max(1, SR // BLK)


def synth_partials(prep, n0, winlen, i0, i1, L, R, SndL=None, SndR=None):
    """Render partials [i0,i1) of `prep` into L/R, with no master gain and no
    clip. Partials are independent and the kernel accumulates into the buffers,
    so a caller can split the table across threads and sum the results -- which
    is what live.py does, because ctypes releases the GIL. Splitting changes the
    ORDER of the float sum and so the last bits of the output; render() takes the
    whole table in one call and is unaffected."""
    a=prep; lib=a['lib']; CHUNK=_chunk()
    fp=lambda x:x.ctypes.data_as(ctypes.POINTER(ctypes.c_float))
    # THE MOOG ROWS WHOSE NOTE LOOPS (or carries on, or has its filter
    # contour scaled: moog.mx_row) render through synth_voice_moogx, the rest
    # as below, row set by row set; a table with none comes straight past
    mxr = moogx_rows(a, i0, i1)
    if len(mxr):
        rest = np.setdiff1d(np.arange(i0, i1), mxr)
        dmr = (rest[a['dk'][rest] >= 0] if a.get('DM') is not None else rest[:0])
        rest = np.setdiff1d(rest, dmr)
        xr = np.intersect1d(_xdec_rows(a, i0, i1), rest)
        _synth_rows(a, np.setdiff1d(rest, xr), n0, winlen, L, R, SndL, SndR, None)
        _synth_rows(a, xr, n0, winlen, L, R, SndL, SndR, ensure_xdec_lib().synth_voice_xdec)
        _synth_damped(a, dmr, n0, winlen, L, R, SndL, SndR, i0, i1)
        _synth_rows(a, mxr, n0, winlen, L, R, SndL, SndR, ensure_moogx_lib().synth_voice_moogx, damp=True, mx=True)
        return
    # ROWS FASTER THAN A BLOCK (_xdec_rows) render through synth_voice_xdec, the
    # rest as they always did; a table with none makes the one call below
    # HALF-PEDALLED ROWS (damper.py) render through synth_voice_damp; the rest
    # as below. A table with none has no 'DM' and comes straight past.
    if a.get('DM') is not None:
        dmr = np.flatnonzero(a['dk'][i0:i1] >= 0) + i0
        if len(dmr):
            rest = np.setdiff1d(np.arange(i0, i1), dmr)
            xr = np.intersect1d(_xdec_rows(a, i0, i1), rest)
            _synth_rows(a, np.setdiff1d(rest, xr), n0, winlen, L, R, SndL, SndR, None)
            _synth_rows(a, xr, n0, winlen, L, R, SndL, SndR, ensure_xdec_lib().synth_voice_xdec)
            _synth_damped(a, dmr, n0, winlen, L, R, SndL, SndR, i0, i1)
            return
    xr = _xdec_rows(a, i0, i1)
    if len(xr):
        keep = np.setdiff1d(np.arange(i0, i1), xr)
        _synth_rows(a, keep, n0, winlen, L, R, SndL, SndR, None)
        _synth_rows(a, xr, n0, winlen, L, R, SndL, SndR, ensure_xdec_lib().synth_voice_xdec)
        return
    if i0 or i1 != a['P']:
        sl = lambda k: a[k][i0:i1]
    else:
        sl = lambda k: a[k]
    # a table with a Leslie: synth_voice_lobe, the rotor rows swung by their lobe
    lobe = a.get('LANG') is not None
    fn = lobe_fn(sl('lsh'), a.get('CONE')) if lobe else lib.synth_voice
    fn(fp(L),fp(R),ctypes.c_long(n0),ctypes.c_long(winlen),
                    *_voice_args(a, sl, i1-i0, lobe),
                    ctypes.c_long(CHUNK),
                    # the live room's send bus: NULL unless asked for (see synthkernel.c)
                    fp(sl('sw')) if SndL is not None else None,
                    fp(SndL) if SndL is not None else None,
                    fp(SndR) if SndL is not None else None)


def _synth_damped(a, rows, n0, winlen, L, R, SndL, SndR, i0, i1):
    """The damped rows (an index array) through damp_fn's kernel -- their own
    rotor test deciding (a cone row among them; live's slab: its CONE), as
    lobe_fn decides for the other rows."""
    if not len(rows):
        return
    fn, lobe = damp_fn(a, (lambda k: a[k][rows]))
    _synth_rows(a, rows, n0, winlen, L, R, SndL, SndR, fn, damp=True, lobe=lobe)


def _synth_rows(a, rows, n0, winlen, L, R, SndL, SndR, fn, damp=False, mx=False, lobe=None):
    """Rows `rows` of the table (an index array) through FN, or through the
    table's own function (synth_voice, or the Leslie's) when FN is None; with
    damp, FN is synth_voice_damp and takes the rows' damper tracks."""
    if not len(rows):
        return
    fp=lambda x:x.ctypes.data_as(ctypes.POINTER(ctypes.c_float))
    sl = lambda k: np.ascontiguousarray(a[k][rows])
    if lobe is None:
        lobe = fn is None and a.get('LANG') is not None
    if fn is None:
        fn = lobe_fn(sl('lsh'), a.get('CONE')) if lobe else a['lib'].synth_voice
    fn(fp(L),fp(R),ctypes.c_long(n0),ctypes.c_long(winlen),
                    *_voice_args(a, sl, len(rows), lobe),
                    ctypes.c_long(_chunk()),
                    fp(sl('sw')) if SndL is not None else None,
                    fp(SndL) if SndL is not None else None,
                    fp(SndR) if SndL is not None else None,
                    *(_damp_args(a, sl) if damp and a.get('DM') is not None else
                      (None,) * 6 if damp else ()),
                    *((fp(a['MX']),) if mx else ()))


def _voice_args(a, sl, P, lobe=True):
    """synth_voice's arguments from BLK to the shutter's four scalars -- the
    run voice_block (the GPU's block setup) takes too, in the same order --
    and with lobe, the Leslie's seven after them and a moving filter's seven
    (synth_voice_lobe and voice_block take them; synth_voice does not)."""
    dp=lambda x:x.ctypes.data_as(ctypes.POINTER(ctypes.c_double)); fp=lambda x:x.ctypes.data_as(ctypes.POINTER(ctypes.c_float))
    lp=lambda x:x.ctypes.data_as(ctypes.POINTER(ctypes.c_long)); ip=lambda x:x.ctypes.data_as(ctypes.POINTER(ctypes.c_int))
    return (BLK,a['nblk'],P,
                    dp(sl('om')),dp(sl('p0')),dp(sl('p0R')),fp(sl('aL')),fp(sl('aR')),fp(sl('nf')),
                    lp(sl('non')),lp(sl('noff')),fp(sl('fa')),fp(sl('re')),fp(sl('ch')),fp(sl('logr')),fp(sl('logrA')),fp(sl('aft')),fp(sl('sus')),
                    fp(sl('cv')),fp(sl('cc')),fp(sl('crl')),fp(sl('sj')),fp(sl('csc')),fp(sl('cbw')),
                    fp(sl('tbav')),fp(sl('tau')),fp(sl('tcut')),
                    fp(sl('gb')),fp(sl('gt')),fp(sl('gc')),
                    fp(sl('vd')),fp(sl('vr')),fp(sl('vp')),fp(sl('vdl')),fp(sl('delL')),fp(sl('delR')),
                    ip(sl('gr')),ip(sl('cr')),fp(a['G']),fp(a['S']),
                    ip(sl('br')),fp(a['BR']),dp(a['BC']),
                    # the wind's level on a bend row, at block edges (wind.py); NULL: none
                    fp(a['BL']) if a.get('BL') is not None else None,
                    # the Moog's filter and contours (moog.py): NULL fx is no
                    # Moog in this table, and the kernel never reads FT or KN
                    ip(sl('fx')) if a.get('FT') is not None else None,
                    fp(a['FT'] if a.get('FT') is not None else _NO_ROWS),
                    fp(a['KN'] if a.get('KN') is not None else _NO_ROWS),
                    ctypes.c_long(a.get('knk', 1)), ctypes.c_long(a.get('kb0', 0)),
                    fp(sl('aLp')) if 'aLp' in a else None, fp(sl('aRp')) if 'aRp' in a else None,
                    ip(sl('mk')) if (a.get('FT') is not None and 'mk' in a) else None,
                    # a Moog note's pitch rows (moog.pitch_rows); NULL: none
                    ip(a['MPI']) if a.get('MPI') is not None else None,
                    dp(a['MPC']) if a.get('MPI') is not None else None,
                    fp(a['MPR']) if a.get('MPI') is not None else None,
                    # its shape rows (moog.shape_rows); NULL: none moves
                    ip(a['MKI']) if a.get('MKI') is not None else None,
                    fp(a['MPK']) if a.get('MKI') is not None else None,
                    # 1 -> 2 FM's OSC 1 angle per partial; NULL: no Moog table
                    dp(sl('fmw')) if (a.get('FT') is not None and 'fmw' in a) else None,
                    dp(sl('fmp')) if (a.get('FT') is not None and 'fmw' in a) else None,
                    dp(sl('fmpR')) if (a.get('FT') is not None and 'fmw' in a) else None,
                    ctypes.c_float(a['sh'][0]),ctypes.c_float(a['sh'][1]),ctypes.c_float(a['sh'][2]),ctypes.c_float(a['sh'][3]),
                    # the Leslie's lobe (leslie.lobe_columns): each row's rotor
                    # and lobe, the rotors' angles; NULL: no rotor in this table
                    # synth_voice_lobe and voice_block's (lobe; synth_voice has none)
                    *(() if not lobe else
                      (ip(sl('lsr')), fp(sl('lph')), fp(sl('lfl')), fp(sl('lsh')), fp(sl('lnm')),
                       fp(a['LANG']), ctypes.c_long(a.get('LGN', a['LANG'].shape[1])))
                      if a.get('LANG') is not None else (None,) * 6 + (ctypes.c_long(0),)),
                    # ...and a moving filter's (efxfilter: FILTER_COLS, FCT); NULL: none
                    *(() if not lobe else
                      (ip(sl('fsr')), ip(sl('fty')), fp(sl('fpa')), fp(sl('fpb')), fp(sl('fpc')),
                       fp(a['FCT']), ctypes.c_long(a['FCT'].shape[1]))
                      if a.get('FCT') is not None else (None,) * 6 + (ctypes.c_long(0),)))

_NO_ROWS = np.zeros(16, np.float32)

_LAST_PREP = {}


# STREAMED by default (streamrender): the partials rendered a window at a time
# as the notes are emitted, so memory is what sounds at once, not the piece --
# bit for bit the whole table's render. TUNING_STREAM=0 builds the whole table;
# a file using a pass the stream does not reproduce yet builds it anyway.
RENDER_STREAM = os.environ.get('TUNING_STREAM', '1') not in ('0', 'off', '')
# THE FREE-STRING REGISTER (register.py): a piano's undamped strings answering
# its strikes -- the pedal's halo, true to the tuning. ON BY DEFAULT: only the
# pianos have a coupling, so nothing else pays for it. TUNING_REGISTER=0 turns
# it off (a pedalled piano piece renders some four times faster without it).
REGISTER = os.environ.get('TUNING_REGISTER', '1') not in ('0', 'off', '')
# THE ORGAN'S WIND, per pipe (examples/organ_wind_measure.py, sources.md): each
# partial of a registered rank wears a narrow band of noise -- the jet's
# turbulence, filtered by the pipe's own resonance -- so it flutters on its own
# a few times a second, as real pipes do (their partials' level wobbles are
# uncorrelated: turbulence, not the bellows). TUNING_WIND=1 turns it on, a
# number scales it; off by default until Ben has heard it.
WIND = os.environ.get('TUNING_WIND', '0') not in ('0', 'off', '')
# ...unset, a pipe organ whose class says shared_wind has it at its own
# flexibility (wind_flex); 0/off turns every chest's swing off
WIND_OFF = os.environ.get('TUNING_WIND') in ('0', 'off')
try:
    WIND_SCALE = float(os.environ.get('TUNING_WIND', '1')) if WIND else 1.0
except ValueError:
    WIND_SCALE = 1.0
WIND_PARTIALS = 16          # the skirts' cost is a row a partial: the lower ones carry it
# ...and the reeds' attack rush with it (wind_attack_db), unless this is 0:
# so the burst can be heard against the wind without it
WIND_ATTACK = os.environ.get('TUNING_WIND_ATTACK', '1') not in ('0', 'off', '')
_VERBOSE_WIND = os.environ.get('TUNING_WIND_VERBOSE', '0') not in ('0', '')
# ...and its LEVEL: TUNING_REGISTER=4 is on, with the class's coupling and
# knock times 4 (Ben's ear set 1, against 4, on Ondine)
try:
    REGISTER_SCALE = float(os.environ.get('TUNING_REGISTER', '1')) if REGISTER else 1.0
except ValueError:
    REGISTER_SCALE = 1.0


def wind_scale_for(pc):
    """THE SHARED WIND's swing scale for an organ class (wind.py): TUNING_WIND
    if set, else the class's own flexibility where it has the shared wind by
    default, else none. Both renderers ask this."""
    if WIND:
        return WIND_SCALE
    if WIND_OFF or not getattr(pc, 'shared_wind', False):
        return 0.0
    return float(getattr(pc, 'wind_flex', 1.0))


_RECORD = {}


def _record_clicks(props, t_end):
    """A RECORD'S CLICKS to t_end s: [(t, dB, balance)] on one timeline for the
    whole render (tonelib.PhonoNoiseProperties), drawn a revolution at a time
    from a seed of that revolution: strike_flam_rate a second at times
    uniform within it, levels from strike_flam_levels' quantiles (percent,
    dB) -- uniform under strike_flam_db where it has none -- and a balance
    uniform over the quarter turn; each of the last revolution's clicks
    clicking AGAIN a revolution on with strike_flam_recur's probability (a
    speck met on the next turn), its balance kept. Cached and extended."""
    import random
    rate = float(props.strike_flam_rate)
    per, pr = getattr(props, 'strike_flam_recur', None) or (1.8, 0.0)
    q = tuple(getattr(props, 'strike_flam_levels', ()) or ())
    key = (rate, per, pr, q, float(props.strike_flam_db))
    st = _RECORD.setdefault(key, {'clicks': [], 'last': [], 'rev': 0})
    while st['rev'] * per < t_end + per:
        r = st['rev']
        rr = random.Random(0xD15C0 + r)
        new = []
        for _t, _l, _b in st['last']:
            if rr.random() < pr:
                new.append((_t + per, _l + rr.uniform(-1.0, 1.0), _b))
        for _ in range(int(round(rate * per))):
            u = rr.random()
            if q:
                lv = float(np.interp(100.0 * u, [a for a, _ in q], [b for _, b in q]))
            else:
                lv = -props.strike_flam_db * u
            new.append((r * per + rr.random() * per, lv, rr.uniform(0.0, 0.5 * math.pi)))
        st['clicks'].extend(new)
        st['last'] = [c for c in new if r * per <= c[0] < (r + 1) * per]
        st['rev'] += 1
    return st['clicks']


_RENDERS = [0]


def render(path, tuner='hybrid440'):
    # THE ENGINE KEEPS EACH CLASS'S TABLES (native._CLASS, _NOTE, ...), made at
    # their first use. A process that renders again may have changed a class
    # in between -- every fit script does, setting a constant and rendering
    # -- so a second render lets them go, or it plays the constants the first
    # one saw (the harpsichord's lute fit walked 40 steps on one rms, 2026-11-20).
    # A file render renders once and keeps its tables.
    if _RENDERS[0]:
        import native as _NV
        _NV.forget()
    _RENDERS[0] += 1
    if RENDER_STREAM:
        import streamrender as _STR
        try:
            t0 = time.time()
            import tubeamp as _TA
            _TA.GPU[0] = _gpu() if RENDER_GPU and os.environ.get("TUNING_GPU_AMP", "1") != "0" else None
            try:
                L, R, s = _STR.render(path, tuner, B=sys.modules[__name__],
                                      gpu=_gpu() if RENDER_GPU else None)
            finally:
                _TA.GPU[0] = None
            kdt = time.time() - t0
            if s.nonfinite:
                print("  WARNING: %d row(s) rendered NaN and were dropped: %s (window s, channel, onset s)"
                      % (len(s.nonfinite), [(round(w / SR, 2), c, round(o / SR, 3))
                                            for w, c, o in s.nonfinite[:8]]))
            _LAST_PREP.clear()
            _LAST_PREP.update(_STR.result(s))
            return L, R, s.ctx['total'], s.rows_total, kdt
        except _STR.NotStreamable as e:
            print("  stream: the %s pass is not streamed yet -- rendering the whole table" % e)
    prep = prepare(path, tuner)
    _LAST_PREP.clear()
    _LAST_PREP.update(prep)
    t0=time.time(); L,R = synth_window(prep, 0, prep['N']); kdt=time.time()-t0
    return L,R,prep['total'],prep['P'],kdt


# ---------------------------------------------------------------- stems/objects
#
# The partial table already separates every source: each row knows which MIDI
# channel it came from, what the instrument radiates (aM) and what each ear
# receives (aL/aR, aM times a per-ear head-shadow gain). So a per-part render is
# a row selection, not a second engine, and an object render is that selection
# with the head model left off.
#
# Which you want depends on who applies the listener model:
#
#   stems    keep the head model. Stereo, and they sum back to the full mix
#            sample for sample. For mixing, and for checking one part in place.
#
#   objects  drop it. Mono, source-referenced, carrying the position the source
#            actually sits at -- what object audio (ADM BWF, Atmos) wants,
#            because there the RENDERER owns the listener. Baking our head into
#            an object would put two head models in series.

def channel_rows(prep):
    """{MIDI channel: row mask} over the partial table -- a parallel type's
    branch B (its virtual channel, gsefx.VIRT) in its part's."""
    mch = _GSX.part_of(prep['mch'])          # its tones' mix channels in it too
    return {int(c): (mch == c) for c in np.unique(mch)}


def source_rows(prep):
    """{(channel, player, rank): row mask}, one entry per physical source.

    Finer than channel_rows by exactly as much as the model already knows: the
    players of a section sit at their own desks (pl) and an organ's drawstops
    stand at their own places in the case (gr), so one channel is usually
    several sources.

    Grouping is by WHO is playing, not by where the sound came from. Position
    is not an identity here: position_x carries a pitch term
    (octave_position * octave_width), so every note of a part sits at a slightly
    different place, and grouping on the coordinate splits one player into one
    source per note -- 812 of them for Neptune, against an Atmos ceiling of 118.
    An object is a thing that persists and moves; the movement belongs in its
    position over time, not in its identity.
    """
    mch = _GSX.part_of(prep['mch'])          # branch B, and its tones, in its part
    pl = prep['pl'].astype(np.int64)
    gr = prep['gr'].astype(np.int64)
    key = (mch << 40) ^ (pl << 20) ^ (gr + 1)
    out = {}
    for k in np.unique(key):
        m = key == k
        out[(int(mch[m][0]), int(pl[m][0]), int(gr[m][0]))] = m
    return out


def source_position(prep, mask):
    """Where a source sits: its partials' mean position, amplitude-weighted so
    the notes it actually projects count for more than the ones it whispers."""
    w = prep['aM'][mask].astype(np.float64)
    s = w.sum()
    if s <= 0:
        return float(prep['px'][mask].mean()), float(prep['pz'][mask].mean())
    return (float((prep['px'][mask] * w).sum() / s),
            float((prep['pz'][mask] * w).sum() / s))


def subset(prep, mask, objectify=False):
    """A prep holding only the masked rows.

    With objectify, the rows are re-pointed at what the instrument radiates:
    both ears get aM, and the interaural delay -- which is a fact about a head,
    not about a source -- is removed from both the envelope and the carrier
    phase. p0R must follow p0 for that; leaving it would keep an ITD in the
    carrier while claiming there is none, the same trap the ear-delay comment
    above describes from the other side.
    """
    out = dict(prep)
    # THE BURSTS ARE NOT PARTIALS AND SO ARE NOT MASKED BY THE ROW SELECTION.
    # dict(prep) carries the whole list into every stem, and synth_window mixes
    # whatever it is handed -- so four choir stems each got all 369 consonants
    # and their sum had them four times over. Silent in a plain render, because
    # there is only one stem; silent in a stems render too, until somebody adds
    # the stems back up, which is exactly what a per-part tract pass does.
    bursts = prep.get('cons_bursts')
    if bursts:
        chans = set(int(c) for c in np.unique(_GSX.part_of(prep['mch'][mask])))
        out['cons_bursts'] = [b for b in bursts
                              if len(b) < 6 or int(b[5]) in chans]
    # By name, not by length: G and S are the registration blocks, not partial
    # columns, and selecting on len(v) == P would take them too on any file
    # whose partial count happened to equal its rank count.
    for k in PARTIAL_COLS:
        out[k] = np.ascontiguousarray(prep[k][mask])
    if prep.get('LANG') is not None:       # the Leslie's lobe, per row
        for k in ('lsr', 'lph', 'lfl', 'lsh', 'lnm'):
            out[k] = np.ascontiguousarray(prep[k][mask])
    if prep.get('DM') is not None:         # the dampers' tracks, per row (damper.py)
        for k in ('dk', 'dg'):
            out[k] = np.ascontiguousarray(prep[k][mask])
    out['P'] = int(mask.sum())
    if objectify:
        out['aL'] = out['aR'] = np.ascontiguousarray(out['aM'])
        out['p0R'] = np.ascontiguousarray(out['p0'])
        z = np.zeros(out['P'], np.float32)
        out['delL'] = z; out['delR'] = z.copy()
    return out


def render_parts(path, tuner='hybrid440', objects=False, by='channel'):
    """Render one signal per part. Yields (key, position, L, R, partials).

    `by` is 'channel' (one per MIDI channel) or 'source' (one per distinct
    radiating point -- each desk of a section, each drawstop of a case).
    R is R for a stem and a copy of L for an object.
    """
    prep = prepare(path, tuner)
    # Same as render(): the directivity this piece measured has to reach
    # roomtail, and a stems render is no less entitled to it than a plain one.
    _LAST_PREP.update(prep)
    if by == 'source':
        groups = [(k[0], source_position(prep, m), m)
                  for k, m in sorted(source_rows(prep).items())]
    else:
        groups = [(ch, None, m) for ch, m in sorted(channel_rows(prep).items())]
    for ch, pos, mask in groups:
        sub = subset(prep, mask, objectify=objects)
        if not sub['P']:
            continue
        L, R = synth_window(sub, 0, sub['N'])
        yield ch, pos, L, R, sub['P']


def write_wav_mono(path, L):
    """One channel, at the rate it was rendered at (see write_wav)."""
    w = wave.open(path, 'wb'); w.setnchannels(1); w.setsampwidth(4); w.setframerate(SR)
    w.writeframes((np.clip(L, -1, 1) * 2147483647.0).astype('<i4').tobytes()); w.close()

def write_wav(path, L, R):
    """Write a stereo render to WAV **at the rate it was rendered at**.

    Use this rather than saving raw and naming the rate by hand. SR is 44100
    offline and 48000 only when a live front end has set it, and the two are
    8.8% apart -- a semitone and a half of pitch, an eighth of every duration.
    Saved through here the rate travels with the file and cannot be got wrong.
    """
    st=np.empty(len(L)*2,np.float64); st[0::2]=L; st[1::2]=R
    # 32-bit signed int: keep full dynamic range for the downstream reverb/normalise
    # pipeline (16-bit at the low pre-normalisation peak would waste ~half the bits).
    w=wave.open(path,'wb'); w.setnchannels(2); w.setsampwidth(4); w.setframerate(SR)
    w.writeframes((np.clip(st,-1,1)*2147483647.0).astype('<i4').tobytes()); w.close()


if __name__=="__main__":
    if '--gpu' in sys.argv:
        RENDER_GPU = True
        sys.argv.remove('--gpu')
    if '--map' in sys.argv:
        # THE STANDARD map 0 plays (DEFAULT_MAP): ours, sc55, sc88, sc88pro,
        # sc8850, or the map's number
        _i = sys.argv.index('--map')
        if sys.argv[_i + 1].strip().lower().replace('-', '') == 'cm64':
            # THE CM-64 SOUND MAP: its parts set, banks in the SC-55 map (CM64)
            CM64, DEFAULT_MAP = True, 1
            os.environ['TUNING_CM64'] = '1'
        else:
            DEFAULT_MAP = map_number(sys.argv[_i + 1])
        os.environ['TUNING_MAP'] = str(DEFAULT_MAP)     # ...for `import blockrender` elsewhere too
        del sys.argv[_i:_i + 2]
    inp,outp=sys.argv[1],sys.argv[2]; tuner=sys.argv[3] if len(sys.argv)>3 else 'hybrid440'
    # Optional 4th argument sets the pitch everything tunes to: "a=432" names the
    # frequency of A4, "c=256" the frequency of middle C. Which end you give
    # matters -- a temperament's own A-to-C ratio is not equal temperament's, so
    # c=256 lands on a different A in each one. Omit it to keep each
    # temperament's own reference. See tunelib.set_reference.
    # eastern=raga:<system>[/<raga>]@<Sa>[:Hz] anywhere after the tuner: the
    # secondary tuning for the Eastern instruments (ragas.py)
    for _a in list(sys.argv[3:]):
        if _a.lower().startswith('eastern='):
            EASTERN = _a.split('=', 1)[1]
            sys.argv.remove(_a)
        elif _a.lower().startswith('natural='):
            # natural=0: every class in the render's tuner (see NATURAL)
            NATURAL = _a.split('=', 1)[1].lower() not in ('0', 'off', 'no', '')
            os.environ['TUNING_NATURAL'] = '1' if NATURAL else '0'
            sys.argv.remove(_a)
    if len(sys.argv)>4 and not sys.argv[4].startswith('--'):
        k,_,v = sys.argv[4].partition('=')
        if k.strip().lower() not in ('a','c') or not v:
            raise SystemExit("pitch reference must be a=<hz> or c=<hz>, e.g. a=432")
        midilib.set_reference(**{k.strip().lower(): float(v)})
    # blockrender.py IN.mid OUT.wav [tuner] [a=440] [eastern=SPEC] [natural=0]
    #                [--stems DIR | --objects DIR [--by-source]] [--no-reflect]
    mode = None; outdir = None
    for i, a in enumerate(sys.argv):
        if a in ('--stems', '--objects') and i + 1 < len(sys.argv):
            mode = a[2:]; outdir = sys.argv[i + 1]
    if mode:
        import os
        os.makedirs(outdir, exist_ok=True)
        base = os.path.splitext(os.path.basename(inp))[0]
        by = 'source' if '--by-source' in sys.argv else 'channel'
        t0 = time.time(); n = 0; tot = 0.0; P = 0; manifest = []
        seen = {}
        if RENDER_STREAM and not RENDER_GPU:
            # STREAMED: every part written as it renders (streamrender.render_stems)
            import streamrender as _STR
            _s, _parts = _STR.render_stems(inp, tuner, outdir, objects=(mode == 'objects'), by=by,
                                           B=sys.modules[__name__])
            _LAST_PREP.clear(); _LAST_PREP.update(_STR.result(_s))
            for ch, pos, f, p in _parts:
                rec = {"file": os.path.basename(f), "channel": ch, "partials": p}
                if pos is not None:
                    rec["x_m"], rec["z_m"] = round(pos[0], 4), round(pos[1], 4)
                manifest.append(rec)
                print("  ch%-3d %s%8d partials -> %s"
                      % (ch, "" if pos is None else "x=%+6.2f z=%+5.2f " % pos, p, f))
                n += 1; P += p
            tot = _s.N / float(SR)
        for ch, pos, L, R, p in (() if (RENDER_STREAM and not RENDER_GPU) else
                                 render_parts(inp, tuner, objects=(mode == 'objects'), by=by)):
            if pos is None:
                name = "%s.ch%02d" % (base, ch)
            else:
                i = seen[ch] = seen.get(ch, -1) + 1
                name = "%s.ch%02d.s%02d" % (base, ch, i)
            f = os.path.join(outdir, name + ".wav")
            if mode == 'objects': write_wav_mono(f, L)
            else: write_wav(f, L, R)
            rec = {"file": name + ".wav", "channel": ch, "partials": p}
            if pos is not None:
                rec["x_m"], rec["z_m"] = round(pos[0], 4), round(pos[1], 4)
            manifest.append(rec)
            print("  ch%-3d %s%8d partials -> %s"
                  % (ch, "" if pos is None else "x=%+6.2f z=%+5.2f " % pos, p, f))
            n += 1; P += p; tot = len(L) / float(SR)
        # Positions travel with the audio, or the objects are just files.
        import json
        # The same sidecar a plain render writes. Without it a stems render fed
        # roomtail nothing and roomtail fell back to a scalar Q: on Vivaldi's
        # Summer that meant Q=2.0 where the piece actually radiated Q=1.0, and
        # the room came out about 3 dB drier than the -3 dB target it was
        # placed for. Silent, and in exactly the quantity the placement tunes.
        _rq = _LAST_PREP.get('room_q')
        if _rq:
            with open(os.path.join(outdir, base + ".room.json"), "w") as fh:
                json.dump({"bands": [{"hz": f, "q": q, "energy": e}
                                     for f, q, e in _rq]}, fh, indent=1)
        with open(os.path.join(outdir, base + ".objects.json"), "w") as fh:
            json.dump({"source": os.path.basename(inp), "sample_rate": SR,
                       "listener_distance_m": T.SynthProperties.listener_distance,
                       "radiation_distance_m": T.SynthProperties.radiation_distance,
                       "objects": manifest}, fh, indent=1)
        dt = time.time() - t0
        print("blockrender %s: %d parts, %d partials, %.1fs audio, %.2fs = %.1fx realtime"
              % (mode, n, P, tot, dt, tot / dt if dt else 0.0))
        raise SystemExit(0)
    t0=time.time()
    _streamed = False
    if RENDER_STREAM:
        # STREAMED TO DISK: the mix and its reverb send written as they render,
        # so memory is what sounds, not the length of the piece; the send kept
        # below only if the channels heard send differently
        import streamrender as _STR
        _send_tmp = os.path.splitext(outp)[0] + '.send.wav.part'
        try:
            _, _, _s = _STR.render(inp, tuner, B=sys.modules[__name__], out=outp, send_out=_send_tmp,
                                   gpu=_gpu() if RENDER_GPU else None)
            _LAST_PREP.clear(); _LAST_PREP.update(_STR.result(_s))
            total, P, kdt = _s.ctx['total'], _s.rows_total, time.time() - t0
            _streamed = True
        except _STR.NotStreamable as e:
            print("  stream: %s -- rendering the whole table" % e)
            if os.path.exists(_send_tmp):
                os.remove(_send_tmp)
    if not _streamed:
        L,R,total,P,kdt=render(inp,tuner)
        write_wav(outp, L, R)
    dt=time.time()-t0
    # THE SOUND CANVAS'S DISPLAY (gsdisplay): what the file writes to the
    # module's LCD, as text beside the render (OUT.display.txt) -- where it
    # writes any
    try:
        import gsdisplay as _GSDISP
        _nd = _GSDISP.write_text(inp, os.path.splitext(outp)[0] + '.display.txt')
        if _nd:
            print("  display: %d lines -> %s" % (_nd, os.path.splitext(outp)[0] + '.display.txt'))
    except Exception as _e:
        print("  display: not read (%s)" % _e)
    _rq = _LAST_PREP.get('room_q')
    _rs = _LAST_PREP.get('reverb_send') or {}
    if _rq:
        import json
        with open(os.path.splitext(outp)[0] + '.room.json', 'w') as fh:
            _sd = {str(k): v for k, v in _rs.items()}
            if _rs:
                _hh = sorted(set(int(_c) for _c in np.unique(_LAST_PREP['mch'])))
                _vv = send_values(_rs, _LAST_PREP.get('reverb_steps'), _hh)
                if len(_vv) == 1:
                    # One number for every channel that sounds: roomtail scales
                    # the mix it already has and nothing extra is rendered.
                    _sd = {str(_c): next(iter(_vv)) for _c in _hh}
            _rx = dict(_GS_ROOM)
            json.dump(dict({'bands': [{'hz': f, 'q': q, 'energy': e} for f, q, e in _rq],
                            'send': _sd}, **_rx), fh, indent=1)
    # THE REVERB SEND BUS. Each channel feeds the room in proportion to how far
    # away it stands, and the room's IR is the same shape for all of them --
    # so the whole send is one weighted sum, convolved once.
    #
    # Rendered only when the channels actually DIFFER. If every channel sends
    # the same amount (which includes the usual case of none of them sending at
    # all), the bus is a scalar multiple of the dry mix and roomtail can scale
    # what it already has. That keeps the common file at exactly one render.
    _mch = _LAST_PREP['mch'] if _rs else None
    if _rs:
        # Uniform against WHAT ACTUALLY SOUNDS, not against the table. A file
        # where one channel sends 100 and the others send nothing is uniform if
        # only that channel has notes -- and comparing the send table alone
        # would call it split and pay for a second render.
        _heard = sorted(set(int(_c) for _c in np.unique(_mch)))
        _vals = send_values(_rs, _LAST_PREP.get('reverb_steps'), _heard)
    _ss = _LAST_PREP.get('stream_send')
    if _rs and len(_vals) > 1 and _ss is not None:
        # streamed: the bus was rendered beside the mix, in the same kernel call
        if isinstance(_ss, str):
            os.replace(_ss, os.path.splitext(outp)[0] + '.send.wav')
        else:
            write_wav(os.path.splitext(outp)[0] + '.send.wav', _ss[0], _ss[1])
        print("  reverb send: %d channel(s) at their own distance, bus written"
              % len(_rs))
    elif _rs and len(_vals) > 1:
        _g = send_weights(_rs, _LAST_PREP.get('reverb_steps'), _mch, _LAST_PREP['non'])
        _sav = (_LAST_PREP['aL'].copy(), _LAST_PREP['aR'].copy())
        _LAST_PREP['aL'] *= _g
        _LAST_PREP['aR'] *= _g
        _bl = np.zeros(_LAST_PREP['N'], np.float32)
        _br = np.zeros(_LAST_PREP['N'], np.float32)
        render_partials(_LAST_PREP, 0, _LAST_PREP['N'], _bl, _br)
        _LAST_PREP['aL'][:], _LAST_PREP['aR'][:] = _sav
        # The room hears the device's output, so a master fader that moves
        # moves the send too -- otherwise fading a piece out would leave its
        # reverb standing at full.
        _mg = master_curve(_LAST_PREP.get('mvol'), 0, _LAST_PREP['N'])
        if _mg is not None:
            _bl *= _mg; _br *= _mg
        # ...and the master gain, as the mix has it (streamrender._emit)
        _bl *= T.master_gain; _br *= T.master_gain
        write_wav(os.path.splitext(outp)[0] + '.send.wav', _bl, _br)
        print("  reverb send: %d channel(s) at their own distance, bus written"
              % len(_rs))
    if _streamed and os.path.exists(_send_tmp):
        os.remove(_send_tmp)            # one send for all: roomtail scales the mix
    print("blockrender: %.1fs audio, %d partials, kernel %.2fs, total %.2fs = %.1fx realtime -> %s"%(total,P,kdt,dt,total/dt,outp))
