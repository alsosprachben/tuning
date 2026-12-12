#!/usr/bin/env python3
"""Audit an MT-32-era MIDI file before rendering it as GM.

Sequences written for the Roland MT-32 (and its LA-synthesis relatives) look
like General MIDI but are not, and the ways they differ all present as *voice*
problems -- an instrument too loud, too quiet, or the wrong timbre -- which
invites a fix in the renderer's gain tables that is really chasing a
file-preparation bug.  This reports the file-level causes so they can be ruled
out first.

What it checks, and why each one has bitten us:

  shadowed programs   Several program_change messages for one channel at tick 0,
                      in different tracks.  Only the last survives; the others
                      are what the file *says* it wants.  Holst's Neptune stacks
                      Oboe, Harp and VoiceOoh on channel 5.

  reused channels     One channel carrying two different instruments at
                      different times.  MT-32 sequences do this constantly to
                      stay inside the part limit.  Profiled by note density and
                      duration per window: a stretch of 0.06 s notes spanning
                      four octaves is figuration, a stretch of 2 s notes inside
                      three semitones is a held voice, and no single GM program
                      is right for both.

  drum-channel pitch  Channel 9 is percussion in GM, but an MT-32 file may put a
                      real pitched part there.  Jupiter's timpani were written
                      as G2-G3 on channel 9 and came out as toms and hi-hats.
                      Track names are the tell, so they are printed.

  controller sharing  Two tracks writing controllers to the same channel fight,
                      last write wins, and the dynamics end up wrong for one of
                      them.

  extreme CC7         GM reads volume as 40*log10(v/127), so small values are
                      drastic: CC7=5 is -56 dB, effectively silence.  Worth
                      seeing before concluding a voice is broken.

  range vs program    Notes outside what the assigned instrument can play --
                      a chorus part running to E8, say -- means the program is
                      wrong, not the voice.

Usage:  python3 mt32check.py FILE.mid [FILE.mid ...]
"""

import sys
import statistics
from collections import defaultdict

import mido

GM_NAMES = [
    "AcGrPiano", "BrAcPiano", "ElGrPiano", "HonkyTonk", "ElPiano1", "ElPiano2",
    "Harpsi", "Clav", "Celesta", "Glocken", "MusicBox", "Vibra", "Marimba",
    "Xylo", "TubeBell", "Dulcimer", "DrawOrgan", "PercOrgan", "RockOrgan",
    "ChurchOrg", "ReedOrgan", "Acordion", "Harmonica", "TangoAcd", "NylonGtr",
    "SteelGtr", "JazzGtr", "CleanGtr", "MutedGtr", "OverdrvGtr", "DistGtr",
    "GtrHarm", "AcBass", "FngrBass", "PickBass", "FretlessB", "SlapBass1",
    "SlapBass2", "SynBass1", "SynBass2", "Violin", "Viola", "Cello",
    "Contrabas", "TremStr", "PizzStr", "Harp", "Timpani", "StrEns1", "StrEns2",
    "SynStr1", "SynStr2", "ChoirAah", "VoiceOoh", "SynVoice", "OrchHit",
    "Trumpet", "Trombone", "Tuba", "MutedTrp", "FrHorn", "BrasSect",
    "SynBrass1", "SynBrass2", "SopSax", "AltoSax", "TenorSax", "BariSax",
    "Oboe", "EngHorn", "Bassoon", "Clarinet", "Piccolo", "Flute", "Recorder",
    "PanFlute", "Blownbtl", "Shakuhach", "Whistle", "Ocarina", "Lead1Square",
    "Lead2Sawth", "Lead3Calio", "Lead4Chiff", "Lead5Charg", "Lead6Voice",
    "Lead7Fifth", "Lead8Bass", "Pad1NewAge", "Pad2Warm", "Pad3Poly",
    "Pad4Choir", "Pad5Bowed", "Pad6Metal", "Pad7Halo", "Pad8Sweep",
    "FX1Rain", "FX2Sndtrk", "FX3Crystal", "FX4Atmosp", "FX5Bright",
    "FX6Goblins", "FX7Echoes", "FX8SciFi", "Sitar", "Banjo", "Shamisen",
    "Koto", "Kalimba", "Bagpipe", "Fiddle", "Shanai", "TinkleBell",
    "Agogo", "SteelDrums", "Woodblock", "TaikoDrum", "MelodicTom",
    "SynthDrum", "RevCymbal", "GtrFretNz", "BreathNoise", "Seashore",
    "BirdTweet", "TelephRing", "Helicopter", "Applause", "Gunshot",
]

# Playable compass per program, as MIDI note numbers.  Deliberately generous --
# this is here to catch a part that is on the wrong program, not to police
# a composer writing at the extremes.
RANGES = {
    40: (55, 103), 41: (48, 93), 42: (36, 81), 43: (28, 67),   # strings
    46: (24, 104),                                             # harp
    47: (40, 55),                                              # timpani
    51: (48, 84), 52: (48, 84),                                # choir/voice
    53: (48, 84),
    56: (54, 87), 57: (40, 77), 58: (28, 65), 59: (54, 87),    # brass
    60: (34, 77),
    68: (58, 92), 69: (52, 84), 70: (34, 75), 71: (50, 91),    # winds
    72: (74, 108), 73: (60, 96),
}

GATE = 12  # notes below this per window are too few to characterise


def _seconds_fn(mid):
    """Return tick -> seconds, honouring every tempo change in the file."""
    tempos = []
    for track in mid.tracks:
        now = 0
        for msg in track:
            now += msg.time
            if msg.type == 'set_tempo':
                tempos.append((now, msg.tempo))
    tempos.sort()
    if not tempos or tempos[0][0] > 0:
        tempos.insert(0, (0, 500000))

    def sec(tick):
        total, prev, cur = 0.0, 0, tempos[0][1]
        for at, tempo in tempos:
            if at >= tick:
                break
            total += mido.tick2second(at - prev, mid.ticks_per_beat, cur)
            prev, cur = at, tempo
        return total + mido.tick2second(tick - prev, mid.ticks_per_beat, cur)

    return sec



def _registerable(program):
    """Does this GM program map to a voice that reads CC11 as drawn stops?"""
    try:
        import patch_map
        cls = patch_map.PROGRAM_CLASS[int(program)]
        return bool(getattr(cls, 'registerable', False))
    except Exception:
        return False


def _port_b(ch):
    return 'port B ' if ch >= 16 else ''


def _gather(mid, sec):
    """Collect per-channel notes, programs, controllers and track names."""
    notes = defaultdict(list)          # channel -> [(onset, duration, note)]
    programs = defaultdict(list)       # channel -> [(seconds, program, track)]
    volumes = defaultdict(list)        # channel -> [(seconds, value)]
    expression = defaultdict(list)     # channel -> [(seconds, value)] for CC11
    names = defaultdict(set)           # channel -> {track name}
    ctrl_tracks = defaultdict(set)     # channel -> {track index writing CC}
    track_names = []

    for ti, track in enumerate(mid.tracks):
        now = 0
        label = ''
        port = 0        # (a two-port file's: port B's channels 16-31, parts of their own)
        held = {}
        for msg in track:
            now += msg.time
            if msg.type == 'midi_port':
                port = 1 if msg.port else 0
            ch = getattr(msg, 'channel', 0) + 16 * port
            if msg.type == 'track_name':
                label = msg.name.strip()
                track_names.append(label)
            elif msg.type == 'program_change':
                programs[ch].append((sec(now), msg.program, label))
            elif msg.type == 'control_change':
                ctrl_tracks[ch].add(ti)
                if msg.control == 7:
                    volumes[ch].append((sec(now), msg.value))
                elif msg.control == 11:
                    expression[ch].append((sec(now), msg.value))
            elif msg.type == 'note_on' and msg.velocity:
                held.setdefault((ch, msg.note), []).append(now)
                if label:
                    names[ch].add(label)
            elif msg.type in ('note_off', 'note_on'):
                stack = held.get((ch, msg.note))
                if stack:
                    on = stack.pop(0)
                    notes[ch].append(
                        (sec(on), sec(now) - sec(on), msg.note))
    return notes, programs, volumes, expression, names, ctrl_tracks, track_names


def _resets(mid):
    """Does the file reset the device (GM System On, GM 2 System On, a GS Reset or the SC-88's
    mode set)? Its CC11 is then expression on every voice (tonelib.FILE_EXPRESSION)."""
    for track in mid.tracks:
        for msg in track:
            if msg.type != 'sysex':
                continue
            d = tuple(msg.data)
            if len(d) >= 4 and d[0] == 0x7E and d[2] == 0x09 and d[3] in (0x01, 0x03):
                return True
            if (len(d) >= 8 and d[0] == 0x41 and d[2] == 0x42 and d[3] == 0x12
                    and (d[4:8] == (0x40, 0x00, 0x7F, 0x00) or d[4:7] == (0x00, 0x00, 0x7F))):
                return True
    return False


def _multiplexed(mid):
    """True if this file stamps each note with its own patch.

    blockrender's parse() snapshots the program and the CCs at note-on, so one
    channel can carry any number of instruments provided they never sound the
    same pitch at once. A file prepared that way puts a program_change a tick or
    two before every note, and then a per-channel reading of it is meaningless:
    'the' program of a channel is whatever its last note happened to select.
    """
    stamped = notes = 0
    for track in mid.tracks:
        pending = {}
        now = 0
        for msg in track:
            now += msg.time
            if msg.type == 'program_change':
                pending[msg.channel] = now
            elif msg.type == 'note_on' and msg.velocity:
                notes += 1
                if now - pending.get(msg.channel, -999) <= 4:
                    stamped += 1
    return notes > 0 and stamped >= 0.9 * notes


def _character(window):
    """Call a window of notes 'figuration', 'sustained', or neither."""
    median = statistics.median(d for _, d, _ in window)
    spread = max(n for _, _, n in window) - min(n for _, _, n in window)
    if median <= 0.15 and spread >= 18:
        return 'figuration'
    if median >= 1.0 and spread <= 8:
        return 'sustained'
    return None


def check(path, window=60.0):
    mid = mido.MidiFile(path)
    sec = _seconds_fn(mid)
    notes, programs, volumes, expression, names, ctrl_tracks, track_names = _gather(mid, sec)

    print("== %s" % path)
    muxed = _multiplexed(mid)
    if muxed:
        print("   per-note patch stamping: every note carries its own program and"
              " CCs,\n   so a channel is a multiplexing slot, not an instrument."
              " Reported per part.")
    if any(n.lower().startswith('master parameters') for n in track_names):
        print("   MT-32 file (a 'Master Parameters' track is the tell)"
              " -- programs are not GM")

    findings = []

    for ch in sorted(set(notes) | set(programs)):
        chosen = programs[ch][-1] if programs[ch] else None
        label = ("%d %s" % (chosen[1], GM_NAMES[chosen[1]])
                 if chosen and chosen[1] < len(GM_NAMES) else "(none)")
        parts = sorted(names[ch])
        if muxed:
            print("   %sch%-3d %5d notes   %s"
                  % (_port_b(ch), ch % 16, len(notes[ch]), ", ".join(parts) or "(unnamed)"))
        else:
            print("   %sch%-3d %-18s %5d notes   %s"
                  % (_port_b(ch), ch % 16, label, len(notes[ch]),
                     ", ".join(parts[:3]) + (" ..." if len(parts) > 3 else "")))

        # -- programs that never take effect
        at_zero = [p for p in programs[ch] if p[0] <= 0.0]
        if len(at_zero) > 1 and not muxed:
            shadowed = ", ".join(
                "%d %s%s" % (p, GM_NAMES[p] if p < len(GM_NAMES) else '?',
                             " [%s]" % t if t else "")
                for _, p, t in at_zero[:-1])
            findings.append(
                "%sch%d: %d program changes at tick 0; only the last takes "
                "effect. Shadowed: %s" % (_port_b(ch), ch % 16, len(at_zero), shadowed))

        # -- one channel, two instruments
        if notes[ch] and not muxed:
            seen = []
            span = max(o for o, _, _ in notes[ch])
            start = 0.0
            while start < span:
                win = [x for x in notes[ch] if start <= x[0] < start + window]
                if len(win) >= GATE:
                    kind = _character(win)
                    if kind:
                        seen.append((start, kind, len(win),
                                     statistics.median(d for _, d, _ in win)))
                start += window
            kinds = {k for _, k, _, _ in seen}
            if len(kinds) > 1:
                detail = "; ".join(
                    "%.0f-%.0fs %s (%d notes, median %.3fs)"
                    % (s, s + window, k, n, d) for s, k, n, d in seen)
                findings.append(
                    "%sch%d carries both figuration and sustained writing -- "
                    "one program cannot be right for both: %s" % (_port_b(ch), ch % 16, detail))

        # -- pitched material on the drum channel.  Two ways it shows up: the
        #    whole channel is one pitched part, or (worse, because the drums
        #    around it look fine) a named instrument shares the channel with a
        #    real kit.  Read the track names before the note numbers.
        if ch % 16 == 9 and notes[ch]:
            pitches = sorted({n for _, _, n in notes[ch]})
            if len(pitches) >= 5 and max(pitches) - min(pitches) <= 24:
                findings.append(
                    "%sch9 (GM percussion) holds %d notes across %d pitches "
                    "spanning %d semitones -- looks like a pitched part. "
                    "Tracks: %s"
                    % (_port_b(ch), len(notes[ch]), len(pitches),
                       max(pitches) - min(pitches),
                       ", ".join(sorted(names[ch])) or "(unnamed)"))
            strangers = [n for n in sorted(names[ch])
                         if not any(w in n.lower() for w in
                                    ('perc', 'drum', 'kit', 'cymb', 'snare',
                                     'tom', 'hat', 'rhythm', 'batt'))]
            if strangers:
                findings.append(
                    "%sch9 (GM percussion) carries named instrument part%s %s -- "
                    "GM will read their pitches as kit sounds. Check the score "
                    "before deleting them as stray drums."
                    % (_port_b(ch), "" if len(strangers) == 1 else "s",
                       ", ".join(repr(s) for s in strangers)))

        # -- controller fights
        if len(ctrl_tracks[ch]) > 1 and len(names[ch]) > 1 and not muxed:
            findings.append(
                "%sch%d: %d tracks write controllers to it (last write wins), "
                "and it carries %d named parts -- their dynamics will be "
                "wrong for one of them: %s"
                % (_port_b(ch), ch % 16, len(ctrl_tracks[ch]), len(names[ch]),
                   ", ".join(sorted(names[ch]))))

        # -- volumes that mean silence, but only where they actually bite.
        #    A file may set CC7=5 and then 96 at the same tick; reporting the
        #    first is a confident, specific, false claim, and Jupiter's had
        #    already been chased once. Flag a value only if some note sounds
        #    while it is still the one in force.
        onsets = sorted(o for o, _, _ in notes[ch])
        vols = sorted(volumes[ch])
        for i, (when, value) in enumerate(vols):
            if value > 16:
                continue
            until = vols[i + 1][0] if i + 1 < len(vols) else float('inf')
            if not any(when <= o < until for o in onsets):
                continue
            db = (40 * __import__('math').log10(value / 127)) if value else float('-inf')
            findings.append(
                "%sch%d: CC7=%d from %.1fs is %s in GM, and notes sound under it"
                % (_port_b(ch), ch % 16, value, when, "silence" if not value else "%.0f dB" % db))

        # -- CC11 on a REGISTERED voice is a stop bitfield, not expression.
        #    An organ or harpsichord here reads CC11 as which stops are drawn
        #    (bit 0 = the first rank, and so on), so a file that sweeps CC11 as
        #    a swell -- which is what GM means by it -- silently draws and
        #    undraws ranks instead. A value of 100 is not "79% volume", it is
        #    bits 2, 5 and 6: the 4' alone, plus two ranks that do not exist.
        #    The reverse mistake bites too: a voice that is NOT registerable
        #    reads CC11 as expression, so a stop mask of 7 becomes 7/127 and the
        #    instrument nearly vanishes. Both have happened here.
        if chosen and expression[ch] and notes[ch]:
            vals = sorted({v for _, v in expression[ch]})
            #    Judged on how MANY distinct values there are, not how large.
            #    A large value is perfectly good registration -- 64 is bit 6,
            #    the seventh rank -- and testing `max(value) > 15` reported the
            #    correctly-registered BWV 542 as broken. A stop mask takes a few
            #    values over and over (the registered Italian Concerto uses two,
            #    BWV 542 three); a swell takes many.
            if _registerable(chosen[1]) and len(vals) > 6 and not _resets(mid):
                findings.append(
                    "%sch%d: %d CC11 events with %d distinct values (%s...) -- this "
                    "voice reads CC11 as a STOP BITFIELD, so these draw ranks "
                    "rather than set a level"
                    % (_port_b(ch), ch % 16, len(expression[ch]), len(vals),
                       ", ".join(str(v) for v in vals[:5])))

        # -- notes the assigned instrument cannot play.  When this fires, the
        #    file's own shadowed program is very often the right answer: a
        #    name-driven remapper has nothing to match on for an unnamed track
        #    and will assign something anyway.
        if chosen and notes[ch] and chosen[1] in RANGES and not muxed:
            lo, hi = RANGES[chosen[1]]
            out = [n for _, _, n in notes[ch] if n < lo or n > hi]
            if len(out) > max(4, 0.02 * len(notes[ch])):
                written_lo = min(n for _, _, n in notes[ch])
                written_hi = max(n for _, _, n in notes[ch])
                fits = [p for _, p, _ in at_zero[:-1]
                        if p in RANGES
                        and RANGES[p][0] <= written_lo
                        and RANGES[p][1] >= written_hi]
                hint = ""
                if fits:
                    hint = ("  The file's own shadowed program %s covers it -- "
                            "try that first."
                            % " / ".join("%d %s" % (p, GM_NAMES[p]) for p in fits))
                elif not names[ch]:
                    hint = ("  No track on this channel is named, so a "
                            "name-driven remap had nothing to go on.")
                findings.append(
                    "%sch%d: %d of %d notes lie outside %s (%d-%d); "
                    "written range is %d-%d -- wrong program?%s"
                    % (_port_b(ch), ch % 16, len(out), len(notes[ch]),
                       GM_NAMES[chosen[1]], lo, hi,
                       written_lo, written_hi, hint))

    if findings:
        print("\n   %d finding%s:" % (len(findings), "" if len(findings) == 1 else "s"))
        for f in findings:
            print("     - %s" % f)
    else:
        print("\n   nothing to report")
    print()
    return findings


def main(argv):
    if len(argv) < 2:
        print(__doc__.strip().splitlines()[-1])
        return 2
    total = 0
    for path in argv[1:]:
        total += len(check(path))
    return 1 if total else 0


if __name__ == '__main__':
    sys.exit(main(sys.argv))
