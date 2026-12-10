"""THE PIANOS' KNOBS (and the electric guitars' and basses' since: PICK,
STRINGS): the physical controls a player turns on a piano voice
(the GrandPianoProperties family -- the grand, the upright, the honky-tonk,
the electric grand), each a few of the class's own attributes, in the
player's terms and units: the felt's stiffness, the felt left over a worn
hammer's hard layer, the strike point, the unison's spread, the lid, the
soundboard's top, the electric grand's piezo.

A knob's value is absolute (the felt's log10 stiffness, the strike point's
ratio, cents, dB, Hz); a part's setting becomes, for each key's class, an
OFFSET or a RATIO against the class at key 60 -- so a variation whose keys
are other classes moves each the same way. The native engine applies the
same transforms to a copy of the class (live.cpp nv_voicing_apply); this
module is the reference it is checked against (examples/piano_knobs_check.py).

    knobs_of(cls)               -> {index: value}: the knobs cls has, at its values
    transforms(cls, values)     -> (t[N_KNOBS], mask): a setting against cls
    piano_class(base, t, mask)  -> base with the transforms applied (cached)
    voicing(base, felt=..., ...) -> the attributes of base moved by knobs given
                                   as moves (an offset for felt and lid, else a
                                   ratio): a variation as knob positions
"""

HAMMER, WEAR, STRIKE, UNISON, LID, BOARD, PICKUP = range(7)
# THE ELECTRIC PIANOS' (ElectricPianoProperties, played natively: native.ep_voice):
# TINE the Rhodes tine's rest off the pole's centre (pickup_offset, in the
# pole's half-widths), GAP the tine to the pickup (pickup_gap, ditto), SWING
# the hammer's swing (pickup_deflection), TONEBAR its bell (tonebar_gains),
# REED the Wurlitzer reed's rest off the plate's plane (pickup_offset, slot widths)
TINE, GAP, SWING, TONEBAR, REED = range(7, 12)
# THE ELECTRIC GUITARS' AND BASSES' (ElectricGuitarProperties, played natively:
# native.electric_voice, not a Clavinet): PICK where the pick strikes the
# string (strike_point, a share of the string from the bridge, at the open
# string -- a fret moves it as it moves the note's), STRINGS the string's own
# loss, the part that grows with frequency: fresh strings ring bright, old
# ones go dead (harmonic_decay_db; a bass whose decay is its string's physics,
# the winding's visco-elastic loss, winding_loss -- where grime and wear sit)
PICK, STRINGS = 12, 13
# ...and TONE, the tone pot: the share of its resistance in circuit (tone_turn,
# 1 full up; the coil's circuit tonelib._tone_pot_gain), where the class has a
# coil's resonance and a tone control
TONE = 14
# THE HARPSICHORDS' (a registered HarpsiBase: its stops ranks of their own
# strings): PLUCK where every jack's quill plucks, the instrument's whole
# character (strike_point, every rank's by the same ratio, so the nasal upper
# 8' stays nearer the bridge than the lower); DAMPER how long the jacks'
# felts take to stop a string (release_valve_time: VCSL's four harpsichords
# 19-68 ms, four regulations) -- every rank's, and the free strings'
PLUCK, DAMPER = 15, 16
# THE ACOUSTIC GUITARS' (a NylonGuitarProperties -- the classical, the
# steel-string, the 12-string, the mandolin, the ukulele -- played natively):
# PLUCK again, where the finger or pick takes the string (1/plucked_harmonic,
# a share of the string: the comb's null at that harmonic -- by the bridge
# bright and thin, toward the neck round and hollow); STRINGS the strings'
# loss (harmonic_decay_db: nylon eats its highs, fresh steel rings); and BODY,
# the box's size (its lowest resonance, Hz: every formant, antiformant, the
# body trim and the air-coupling cutoff moved by one ratio -- a bigger box,
# lower and boomier)
BODY = 17
# THE BOWED STRINGS' (the violin family and the string sections, played
# natively: native.bowed_voice): BODY again where the box has its resonances;
# BOW the bow's contact -- the slope of the string's own spectrum, the
# Helmholtz corner's sharpness: by the bridge, pressed, bright; over the
# fingerboard, light, sweet (-tonal_dampening, an offset: right is brighter);
# PLAYERS how many play the part (section_players, 1-16, the section's
# loudness kept: each player sqrt(n0/n) of the gain); SPREAD how far apart
# the desks play in tune (section_spread_cents, an offset: a soloist's 0 can
# open); VIBRATO the players' resting depth (section_vibrato_cents)
BOW, PLAYERS, SPREAD, VIBRATO = 18, 19, 20, 21
# THE BRASS' (a BrassProperties played natively through its bore and bell:
# native.brass_voice -- the trumpet, trombone, horn, tuba, flugelhorn, the
# muted trumpet, a brass section), each a dimension a maker builds to (Ben,
# 2026-11-29: "standard bore sizes and standard mouthpiece sizes";
# brass_sizes), moved from the fitted instrument's own (the class's bore_in,
# bell_in, mouthpiece): BUZZ the lips' buzz, the source's slope before the
# bore (-tonal_dampening, an offset: right is a richer, brighter buzz -- the
# bore's norm keeps the level); BELL the bell's diameter, inches (its cutoff
# as one over it: a bigger bell radiates lower, fuller); BORE the bore,
# inches (how far the tone brightens as the player pushes -- effort_tilt, and
# effort_tilt_up -- as (bore0/bore)^BORE_EXP: Myers et al., narrowing a bore
# by a quarter acts as a tenth more brassiness potential; live, the push is
# aftertouch); and the mouthpiece (SynthProperties.mouthpiece, a resonant
# low-pass at its popping frequency): CUP its cup's depth, CUP_WIDTH its
# diameter, THROAT its throat (mm, ratios), SHAPE its cup from a bowl (0) to
# a V (1) (an offset); a section's PLAYERS, SPREAD and VIBRATO, as the bowed
# strings'
BUZZ, CUP, BELL, BORE, CUP_WIDTH, THROAT, SHAPE = 22, 23, 24, 25, 26, 27, 28
BORE_EXP = 0.33131049811958256      # log(1.1) / log(4/3)
# THE SAXOPHONES' (SaxophoneProperties, played natively): the mouthpiece's
# LAY (its facing's length), BAFFLE (its height over the window) and THROAT
# again (its bore into the neck) -- mm, the three Ozdemir et al. found to
# move the brightness (tonelib.sax_mp_slope): each a change of the reed's
# source slope, measured. LAY and THROAT ratios, BAFFLE an offset (a flat
# baffle is 0 mm)
LAY, BAFFLE = 29, 30
# THE FLUTES' (a jet-driven voice: SynthProperties.jet_offset -- the flutes,
# recorders, whistles): JET, the edge's offset from the jet's centre plane in
# the jet's half-widths (tonelib.jet_ratio, Fletcher & Douglas 1980: centred,
# the even harmonics go -- hollow, a recorder's; off centre they come, and the
# odd ones move), an offset, held within 0-2
JET = 31
# ...and AIR, the breath's level (Ben, 2026-11-29: "Breath knob"), in dB
# against the voice's own -- the breath each was fitted with: the concert
# flute's sustained wash (sustain_jitter, fitted to Iowa's flute between its
# harmonics), the others' breath tables (breath_noise_db, and a low
# register's) -- an offset, 0 the voice's own
AIR = 32
# THE DRUMS (Ben, 2026-11-29: a kit's one set, each key's class taking the
# knobs of its family -- native.drum_family): every one RELATIVE, its centre
# the key's own (a kit's keys have no common value to read off key 60).
# TUNE the heads' tension (their modes' frequencies, a ratio; the stick's
# click stays where it is, absolute), MUFFLE their damping (the modes' dB/s,
# a ratio: a kick's thump, its first mode, left as a pillow leaves it),
# STICK the stick's hardness (dB at the click's top band, tilted up the
# bands), WIRES the snare's wires (dB: their level and their noise), TIP a
# cymbal's stick tip (dB an octave across its modes), RING a cymbal's ring
# (a ratio of its time), CLOSED a hi-hat's clutch (a ratio of the contact's
# damping: tighter, shorter)
TUNE, MUFFLE, STICK, WIRES, TIP, RING, CLOSED = range(33, 40)
# THE MALLETS (Ben, 2026-11-30: tuned percussion): MALLET the contact's
# length, a ratio of the voice's own (tonelib's mallet_contact_s, _r: the two
# contacts' spectra at each mode, and the onset as long); RING its bar's,
# plate's or head's ring (a ratio of its time, as a cymbal's); RESONATOR the
# tube or box under the bar (dB on its fundamental); MOTOR a vibraphone's
# fans (Hz: tremolo_hz); DAMPER its damper's time, where it has one
MALLET, RESONATOR, MOTOR = range(40, 43)
# THE FREE REEDS (Ben, 2026-11-30: the accordions, the bandoneon, the
# harmonica -- native.reed_voice): MUSETTE how far the accordion's wet reeds
# are tuned off the dry one, cents at A4 (reed_detune_cents and their slope
# by octave, every wet bank by one ratio: an Italian box's M- and M+ stay
# mirrored; 0 is dry); CASE the box's lid and grille over the reeds, the
# corner where they take the top off, Hz (bore_corner_hz: lower is a closed
# grille or a tone chamber -- a cassotto -- darker); HANDS the harmonica's
# cupped hands, the cavity's resonance, Hz (its first formant and the notch
# over it, by one ratio: cupped tight, low; opened, high); OCTAVE the
# bandoneon's octave reed, dB on its level (reed_bank_gain of a bank an
# octave up); AIR again, the reeds' hiss and the valves' leak (their
# breath tables, dB)
MUSETTE, CASE, HANDS, OCTAVE = range(43, 47)
# THE CHOIR (a sung body, tonelib._VocalBody, played natively: Choir Aahs,
# Voice Oohs and their variations): PHONATION the singers' source -- breathy
# to pressed, the glottal buzz's slope (-tonal_dampening, an offset, dB an
# octave as BOW and BUZZ show it); FORMANT the singer's formant, the trained
# voice's ring near 3 kHz (dB on every formant from the third: the cluster
# the narrowed epilarynx makes -- VocalSet's soloists carry it, Dagstuhl's
# amateur choir about 10 dB less); PLAYERS (the singers), SPREAD, VIBRATO as a
# section's; AIR their breath (its tables, dB)
PHONATION, FORMANT = 47, 48
# THE PLUCKED STRINGS (tonelib's pluck_knobs: the harp, sitar, banjo,
# shamisen, koto, dulcimer, kanun, oud, pizzicato, acoustic bass): POINT
# where the finger or plectrum takes the string, a share of it from the end
# (strike_point -- or, where the note's point is a fixed distance on the
# stopped string, pluck_open: both by one ratio), where the comb has depth;
# STRINGS their loss, BODY the box's or head's resonances, as a guitar's;
# SYMPATHETIC the strings nobody plucks (dB on their drive: a sitar's taraf,
# a shamisen's sawari strings); JAWARI the sitar's curved bridge, the late
# buzzing copy of the partials (bloom_gain, a ratio: 0 a plain bridge); a
# section's PLAYERS, SPREAD, VIBRATO (the pizzicato strings)
POINT, SYMPATHETIC, JAWARI = 49, 50, 51
# THE CLAVINET (native.clav_voice; its tone rockers and pickup switch are the
# AMP card's): STRIKE where the tangent meets the string (strike_point, a
# share of the speaking length -- an estimate, its tip's size unpublished),
# STRINGS their loss, DAMPER the woven yarn's time (release_valve_time), and
# ACTION the mechanism's knock as the key comes up (release_click_db, dB). (Not
# the strike's knock, strike_noise_db: fitted to a D6's strikes, 2026-11-30)
ACTION = 52
# THE TINES, plucked steel tongues (tonelib's tine_knobs): the MUSIC BOX's
# comb -- RING its teeth's ring (as a struck bar's), PIN the cylinder's pin
# snapping off the tooth (strike_noise_cal_db, dB on the snap and the
# comb's buzz under it), TOOTH the tooth an octave below that rings with the
# note on some keys (dB on octave_ring_db) -- and the KALIMBA's -- RING, THUMB
# the thumbnail's click on the tine (strike_noise_cal_db, dB), DAMPER the
# thumb laid back on the tine (release_valve_time). (Not its box: the body's
# filter keeps the voice's power, and a tine is nearly one partial -- moving
# the box moved its fundamental 0.2 dB)
PIN, TOOTH, THUMB = 53, 54, 55
# THE HARMONIUM (its wind a chest of its own, wind.HarmoniumWind; its stops,
# Expression, knees and boxes the STOPS card's): the values set by ear,
# Mustel giving none -- RESERVOIR the reservoir's volume (litres,
# harmonium_reservoir_m3: small, the wind sags and breathes under chords;
# big, steady), TREMOLO the Tremolo stop's bellows (stop_tremolo_hz at 700
# Pa), METAPHONE the felt's corner over the back stops
# (harmonium_metaphone_hz) -- each on the engine's organ copy
# (nv_voicing_apply_organ), as a harpsichord's ranks
RESERVOIR, TREMOLO, METAPHONE = 56, 57, 58
# THE CHOIR's VOWEL (tonelib._VocalBody.SUNG_VOWELS: ee, eh, ah, oh, oo -- the
# mouth's path, front to back; an offset, its own vowel's place): another
# measured sung vowel in place of the class's (sung_vowel), on each note's own
# body, the breath through it as a sung text's; its own, the fitted formants
VOWEL = 59
# THE ORCHESTRA's WOODWINDS (tonelib's woodwind_knobs: the oboe and English
# horn, the bassoon, the clarinets): REED (name 'cane') the reed as made --
# a softer reed or a shorter scrape, the source brighter (tonal_dampening,
# an offset, as BOW's: right is brighter); TONE HOLES the tone-hole
# lattice's cutoff (Benade: bigger holes, a higher cutoff, a brighter
# instrument -- lattice_scale, a ratio; on the card the cutoff, Hz, at its
# table's middle row), and on a clarinet
# the even harmonics' return with it (the lattice opening: its octave law's
# crossover moved by log2 of the ratio, even_harmonic_db_per_octave)
CANE, HOLES = 60, 61
# THE PIPE ORGAN's WIND (its chests, wind.Wind; its stops, Tremulant and Swell
# the STOPS card's), each set by Ben's ear in the rebuild: WIND the shared
# wind's flexibility (wind_flex: a steady modern regulator to a breathing
# wedge bellows -- chords sag held notes), GROOVE the pallet's size over the
# key's full-organ draw (groove_margin: small, one key's big registration
# starves), and the Tremulant's valve (Pykett's), on the indices that mean a
# tremolo's depth and rate elsewhere: VIBRATO its DEPTH, the pressure's swing,
# % (the valve's setting, tremulant_valve_q0: linear in the simulated
# valve, TREM_SWING_PER_Q0), TREMOLO its SPEED, Hz (the vent,
# tremulant_vent: the beat ~ TREM_RATE_A vent^TREM_RATE_B, fitted on the
# simulated valve, 4-7.4 Hz) -- each on the engine's organ copy
# (nv_voicing_apply_organ), as the harmonium's chest
WIND, GROOVE = 62, 63
TREM_SWING_PER_Q0 = 157.48
TREM_RATE_A, TREM_RATE_B = 2.267, 0.2476
# ...and where the Tremulant is a FLAP (Dom Bédos' Tremblant doux, wind.Wind's flap), the same two
# indices: its DEPTH the swing on three pipes, % ~ the root of what flows past it
# (tremulant_flap_leak + 3 tremulant_flap_per_unit, both moved together: the flap's size in its
# trunk), its SPEED ~ FLAP_RATE_A hz^FLAP_RATE_B of its weight on its spring (tremulant_flap_hz)
# -- fitted on the simulated flap, 3.5-6.3 a second. A further tremulant (the fort) has no knob.
FLAP_SWING_PER_ROOT = 6.56
FLAP_RATE_A, FLAP_RATE_B = 2.42, 0.63
# THE TONEWHEEL ORGAN (a Hammond: its contacts and leakage, native.organ's
# n_cn and leak -- not the divider organ's; its drawbars, percussion tabs,
# scanner, cabinet and drive the other cards'), on indices whose meaning it
# shares (the knob mask is full): ACTION its KEY CLICK, the busbar contacts'
# bounce (contact_noise_db, dB: every band by it); SYMPATHETIC its LEAKAGE,
# the other wheels heard through each drawn contact (drawbar_leak_db, dB);
# CANE its FILTERS, the wheels' own harmonics through the generator's filters
# (tonal_dampening, an offset as a reed's: up, aged capacitors, rawer wheels
# -- the percussion's wheels too); RING its PERC DECAY, the percussion tap's
# fall (decay_db, the time a ratio: the console's fast to past its slow;
# on the card the circuit's cut-off, TONEWHEEL_PERC_S x 55 / decay_db s)
TONEWHEEL_PERC_S = 0.55
# AN ORCHESTRA HIT's SECTIONS (native.hit_voice; Ben, 2026-12-01: "the orchestra
# hit variations are toggles and velocity for each part"): SEC1-SEC7 each rank's
# level (stop_ranks' gain, dB: bass, tenor, horn, string, tpt, wind, picc), on
# the engine's organ copy; TIMP and CYMBAL its timpani's (struck_layer's dB) and
# its cymbal's (strike_noise_layers' table) levels, TIMP_ON and CYMBAL_ON each
# on or off (1 / 0) -- the ranks' on and off are their stops (the STOPS card's)
SEC1, SEC2, SEC3, SEC4, SEC5, SEC6, SEC7 = range(64, 71)
NSEC = 7
TIMP, CYMBAL, TIMP_ON, CYMBAL_ON = 71, 72, 73, 74
# A LAYERED VARIATION's LAYERS (patch_map.LAYERED, any program's): each layer's
# level (dB) and on or off, in bank select's expansion (native channel.cpp
# Song::bank) -- the host's, by the part's variation, not a class's
LAYER1, LAYER2, LAYER3, LAYER4 = range(75, 79)
LAYER1_ON, LAYER2_ON, LAYER3_ON, LAYER4_ON = range(79, 83)
# THE PIPE BENCH (19.43, tonelib.VoicedPipeProperties: one pipe as an instrument): the pipe's
# construction as the BUILDER's has it -- its diameter at the 8-foot C (m), the mouth's share of the
# circumference, the cut-up over the mouth, the windway over the diameter -- and its chest's pressure
# (Pa). THE DEVICE's: each setting the pipe simulated again there (native/hostsession.cpp's bench;
# nv_uorgan_rank_voice). This renderer has no pipe simulator of that speed and plays the pipe as built:
# the names are here so a session's knobs keep their places (NAMES is the engine's VK_NAMES)
PIPE_SCALE, PIPE_MOUTH, PIPE_CUTUP, PIPE_WINDWAY, PIPE_PRESSURE = range(83, 88)
# TREBLE STRIKE: the strike point at C8, a share of the string -- the curve bent
# above A4 alone (strike_curve's d), as the top hammers are set on their own;
# STRIKE moves the whole line, this pins its top
STRIKE_TOP = 88
STRIKE_TOP_O = 3.25             # (C8, in octaves from A4)
# DYNAMICS: the instrument's own dynamic range (tonelib natural_velocity: the curve a key's
# velocity goes through, 1 General MIDI's law) -- a ratio; REGISTER: its level tipped about
# middle C, dB an octave (hammer_level_points), right the treble up and the bass down
DYNAMICS = 89
TILT = 90
TILT_HZ = 261.6255653005986     # (middle C)
N_KNOBS = 91                    # (= NV_VK_N; the engine's mask holds up to 128: nv.h NV_VKMASK_BITS)
# (their names in a session -- nv_host::VK_NAMES -- and on the VOICE card:
# FELT the felt's stiffness, log10 of its K; FELT LEFT the soft felt over a
# worn hammer's hard layer, mm at the worn keys -- thin, a soft felt bottoms
# out on it and brightens; thick, a fresh hammer that never does)
NAMES = ('felt', 'felt_left', 'strike', 'unison', 'lid', 'board', 'pickup',
         'tine', 'gap', 'swing', 'tonebar', 'reed', 'pick', 'strings', 'tone', 'pluck', 'damper', 'body',
         'bow', 'players', 'spread', 'vibrato', 'buzz', 'cup', 'bell', 'bore', 'cup_width', 'throat', 'shape',
         'lay', 'baffle', 'jet', 'air', 'tune', 'muffle', 'stick', 'wires', 'tip', 'ring', 'closed',
         'mallet', 'resonator', 'motor', 'musette', 'case', 'hands', 'octave', 'phonation', 'formant', 'point', 'sympathetic', 'jawari', 'action',
         'pin', 'tooth', 'thumb', 'reservoir', 'tremolo', 'metaphone', 'vowel', 'cane', 'holes', 'wind', 'groove',
         'section1', 'section2', 'section3', 'section4', 'section5', 'section6', 'section7',
         'timpani', 'cymbal', 'timpani_on', 'cymbal_on',
         'layer1', 'layer2', 'layer3', 'layer4', 'layer1_on', 'layer2_on', 'layer3_on', 'layer4_on',
         'pipe_scale', 'pipe_mouth', 'pipe_cutup', 'pipe_windway', 'pipe_pressure', 'strike_top',
         'dynamics', 'tilt')
# (how a knob's value moves the class: an offset, or a ratio)
OFFSET = frozenset((TILT, HAMMER, LID, TINE, REED, BOW, SPREAD, BUZZ, SHAPE, BAFFLE, JET, AIR, STICK, WIRES, TIP,
                    RESONATOR, OCTAVE, PHONATION, FORMANT, SYMPATHETIC, ACTION, PIN, TOOTH, THUMB, VOWEL, CANE)
                   + tuple(range(SEC1, CYMBAL + 1)) + (LAYER1, LAYER2, LAYER3, LAYER4))
# (a drum family's knobs: native.drum_family -- shell, kick, snare, cymbal, hat)
_DRUM_KNOBS = {1: (TUNE, MUFFLE, STICK), 2: (TUNE, MUFFLE, STICK), 3: (TUNE, MUFFLE, STICK, WIRES),
               4: (TIP, RING), 5: (TIP, CLOSED)}

_BOARD = {'GrandPianoProperties': 0, 'UprightPianoProperties': 1, 'ElectricGrandProperties': 2}


def _board_kind(cls):
    for k in cls.__mro__:
        if 'soundboard_gain' in k.__dict__:
            return _BOARD.get(k.__name__)
    return None


def _family(cls):
    import tonelib as T
    return issubclass(cls, T.GrandPianoProperties) and bool(getattr(cls, 'hammer_model', False))


def _ep(cls):
    """1 a Rhodes, 2 a Wurlitzer -- as the engine plays them -- else 0."""
    import native as N
    return N.ep_kind(cls) if N.ep_voice(cls) else 0


def _guitar(cls):
    """An electric guitar or bass as the engine plays it (not a Clavinet)."""
    import native as N
    return bool(N.electric_voice(cls)) and not N.clav_voice(cls)


def _string_loss(cls):
    """STRINGS' attribute: the winding's loss where the decay is the string's physics."""
    if getattr(cls, 'string_physics', False) and getattr(cls, 'decay_physics', False):
        return 'winding_loss'
    return 'harmonic_decay_db'


def _acoustic(cls):
    """An acoustic guitar as the engine plays it: a NylonGuitarProperties on
    its pluck comb (native.py's VoiceSnap.ac_gtr)."""
    import tonelib as T
    import native as N
    return (isinstance(cls, type) and issubclass(cls, T.NylonGuitarProperties) and bool(cls.plucked_harmonic)
            and not cls.strike_point and not N.electric_voice(cls))


def _bowed(cls):
    """A bowed string -- the violin family, a string section -- as the engine
    plays it (native.py's VoiceSnap.bowed)."""
    import native as N
    return isinstance(cls, type) and N.bowed_voice(cls)


def _brass(cls):
    """A brass instrument as the engine plays it, through its bore and bell
    (native.py's VoiceSnap.brass)."""
    import native as N
    return isinstance(cls, type) and N.brass_voice(cls)


def _sax(cls):
    """A saxophone as the engine plays it, with its mouthpiece (native.py's VoiceSnap.sax_set)."""
    import native as N
    return isinstance(cls, type) and N.sax_voice(cls)


def _drum(cls):
    """cls's drum family (native.drum_family), 0 none"""
    import native as N
    return N.drum_family(cls) if isinstance(cls, type) else 0


def _retargeted(base, k):
    """base's ring retargeted by k (percussion_map._with_ring's harmonic_decay,
    its first mode's rate times k): the same function, its target moved --
    so the export reads it as it reads the key's (native.decay_target)"""
    own = next((c for c in base.__mro__ if 'harmonic_decay' in c.__dict__), None)
    hd = own.__dict__['harmonic_decay']
    _c0, _t0 = hd.__defaults__

    def harmonic_decay(self, harmonic, _cls=_c0, _t=_t0 * k):
        b = _cls.harmonic_decay(self, harmonic)
        first = _cls.harmonic_decay(self, 1)
        return b * (_t / first) if first > 0 else _t
    return harmonic_decay


def _drum_attrs(base, t, mask, fam):
    """A drum key's class attributes under the kit's knobs (live.cpp
    nv_voicing_apply's drum branch, operation for operation)."""
    import math
    import native as N
    a = {}
    on = lambda i: mask >> i & 1 and i in _DRUM_KNOBS[fam]
    if fam in (1, 2, 3) and (on(TUNE) or on(MUFFLE)):
        r = t[TUNE] if on(TUNE) else 1.0
        m = t[MUFFLE] if on(MUFFLE) and fam != 3 else 1.0
        a['DRUM_MODES'] = tuple((row[0] * r, row[1], row[2] * (m if (fam != 2 or j > 0) else 1.0)) + tuple(row[3:])
                                for j, row in enumerate(base.DRUM_MODES))
        if on(TUNE) and base.tension_bend:
            a['tension_bend'] = base.tension_bend / r
        if on(MUFFLE) and fam == 3:
            a['fund_dbs'] = base.fund_dbs * t[MUFFLE]
            a['head_dbs'] = base.head_dbs * t[MUFFLE]
    if fam in (1, 2, 3) and on(STICK) and len(base.CLICK_DB) > 1:
        n = len(base.CLICK_DB)
        a['CLICK_DB'] = tuple(db + t[STICK] * b / (n - 1) for b, db in enumerate(base.CLICK_DB))
    if fam == 3 and on(WIRES):
        a['click_cal_db'] = base.click_cal_db + t[WIRES]
        a['chiff_volume'] = base.chiff_volume * 10.0 ** (t[WIRES] / 20.0)
    if fam in (4, 5) and on(TIP) and base.mode_gains:
        r0 = float(base.mode_ratios[0])
        a['mode_gains'] = tuple(g * 10.0 ** (t[TIP] * math.log2(float(r) / r0) / 20.0)
                                for g, r in zip(base.mode_gains, base.mode_ratios))
    if fam == 4 and on(RING):
        k = 1.0 / t[RING]
        if N.decay_target(base) is not None:
            a['harmonic_decay'] = _retargeted(base, k)
        else:
            a['ring_decay_floor'] = base.ring_decay_floor * k
            a['ring_decay_below'] = base.ring_decay_below * k
            a['ring_decay_above'] = base.ring_decay_above * k
        a['aftersound_dbs'] = base.aftersound_dbs * k
    if fam == 5 and on(CLOSED):
        k = t[CLOSED]
        a['ring_decay_above'] = base.ring_decay_above * k
        a['aftersound_fraction'] = min(1.0, base.aftersound_fraction / k)
        if N.decay_target(base) is not None:
            a['harmonic_decay'] = _retargeted(base, k)
    return a


def _mallet(cls):
    """A struck bar, plate or membrane with its mallet's contact (tonelib's
    mallet_contact_s; native.py's VoiceSnap.mc_s) -- not a kit's key"""
    return isinstance(cls, type) and bool(getattr(cls, 'mallet_contact_s', None)) and not _drum(cls)


def _stroke(cls):
    """A measured stroke PLAYED AT PITCH, as a program (tonelib's
    PlayedAtPitchMixin: the taiko, the bodhran, the melodic agogo; native's
    VoiceSnap.measured with pap_n) -- not a kit's key"""
    import native as N
    import tonelib as T
    if not (isinstance(cls, type) and issubclass(cls, T.PlayedAtPitchMixin) and issubclass(cls, T.MeasuredStrokeProperties)):
        return False
    nc = N.note_class(cls)
    return nc is not None and nc.dk_fam == 0 and bool(nc.tmpl.measured) and nc.tmpl.pap_n > 0


def _stroke_knobs(cls):
    out = {RING: 1.0}
    if len(cls.CLICK_DB) > 1:
        out[STICK] = 0.0
    return out


def _stroke_attrs(base, t, mask):
    """A played-at-pitch stroke's class attributes under its knobs (live.cpp
    nv_voicing_apply's stroke branch, operation for operation): RING its
    modes' ring (ring_scale, their measured rates' multiple: the time a
    ratio), STICK the kit's own -- the stick's hardness, dB at the impact's
    top band, a tilt across its bands"""
    a = {}
    have = _stroke_knobs(base)
    on = lambda i: mask >> i & 1 and i in have
    if on(RING):
        a['ring_scale'] = base.ring_scale / t[RING]
    if on(STICK):
        n = len(base.CLICK_DB)
        a['CLICK_DB'] = tuple(db + t[STICK] * b / (n - 1) for b, db in enumerate(base.CLICK_DB))
    return a


def _mallet_knobs(cls):
    out = {MALLET: 1.0, RING: 1.0}
    if cls.resonator_tubes:
        out[RESONATOR] = 0.0
    if (getattr(cls, 'tremolo_hz', 0.0) or 0.0) > 0.0 and (getattr(cls, 'tremolo_depth', 0.0) or 0.0) > 0.0:
        out[MOTOR] = float(cls.tremolo_hz)
    if cls.release_valve_time and cls.damper_pedal and not cls.one_shot:
        out[DAMPER] = float(cls.release_valve_time)
    return out


def _mallet_attrs(base, t, mask):
    """A struck bar's class attributes under its knobs (live.cpp
    nv_voicing_apply's mallet branch, operation for operation)."""
    a = {}
    have = _mallet_knobs(base)
    on = lambda i: mask >> i & 1 and i in have
    if on(MALLET):
        a['mallet_contact_r'] = base.mallet_contact_r * t[MALLET]
        # (the contact is the onset: the class's, or where it has none the
        # valve's time the engine reads in its place -- native.py's c.attack_time)
        at = base.attack_time if base.attack_time is not None else base.chiff_max_valve_time
        if at:
            a['attack_time'] = at * t[MALLET]
    if on(RING):
        k = 1.0 / t[RING]
        a['decay_db'] = base.decay_db * k
        a['harmonic_decay_db'] = base.harmonic_decay_db * k
        if getattr(base, 'mode_decays', ()):
            a['mode_decays'] = tuple(d * k for d in base.mode_decays)
        if getattr(base, 'TUBE_MODES', None):
            a['TUBE_MODES'] = tuple(tuple(m[:4]) + (m[4] * k,) + tuple(m[5:]) for m in base.TUBE_MODES)
    if on(RESONATOR):
        g = 10.0 ** (t[RESONATOR] / 20.0)
        import native as N
        if N._owner(base, 'series_volume') == 'TunedBarProperties':
            a['bar_modes'] = tuple((n, x * g) if n == 1 else (n, x) for n, x in base.bar_modes)
        elif base.mode_gains:
            a['mode_gains'] = (base.mode_gains[0] * g,) + tuple(base.mode_gains[1:])
    if on(MOTOR):
        a['tremolo_hz'] = base.tremolo_hz * t[MOTOR]
    if on(DAMPER):
        a['release_valve_time'] = base.release_valve_time * t[DAMPER]
    return a


def _reed(cls):
    """A free reed as the engine plays it (native.reed_voice): the
    accordions, the bandoneon, the harmonica -- not the harmonium's stops"""
    import native as N
    return isinstance(cls, type) and N.reed_voice(cls)


def _banked(cls):
    """An accordion's reed banks (AccordionProperties.unison_voices)"""
    import native as N
    return N._owner(cls, 'unison_voices') == 'AccordionProperties'


def _wet(cls):
    """the banks tuned off the dry reed, at its pitch (MUSETTE's)"""
    return [i for i, (g, c, r) in enumerate(zip(cls.reed_bank_gain, cls.reed_detune_cents, cls.reed_bank_ratio))
            if g > 0.0 and r == 1.0 and c != 0.0]


def _octave_banks(cls):
    """the banks an octave over the dry reed (OCTAVE's)"""
    return [i for i, (g, r) in enumerate(zip(cls.reed_bank_gain, cls.reed_bank_ratio)) if g > 0.0 and r == 2.0]


def _reed_knobs(cls):
    import native as N
    out = {}
    if _banked(cls):
        w = _wet(cls)
        if w:
            out[MUSETTE] = abs(float(cls.reed_detune_cents[w[0]]))
        out[CASE] = float(cls.bore_corner_hz)
        if _octave_banks(cls):
            out[OCTAVE] = 0.0
    if cls.formants:
        out[HANDS] = float(cls.formants[0][0])
    if N.breath_noise(cls):
        out[AIR] = 0.0
    return out


def _reed_attrs(base, t, mask):
    """A free reed's class attributes under its knobs (live.cpp
    nv_voicing_apply's reed branch, operation for operation)."""
    a = {}
    have = _reed_knobs(base)
    on = lambda i: mask >> i & 1 and i in have
    if on(MUSETTE):
        w = _wet(base)
        slope = getattr(base, 'reed_detune_per_octave', None) or (0.0,) * len(base.reed_bank_gain)
        a['reed_detune_cents'] = tuple(c * t[MUSETTE] if i in w else c for i, c in enumerate(base.reed_detune_cents))
        a['reed_detune_per_octave'] = tuple(o * t[MUSETTE] if i in w else o for i, o in enumerate(slope))
    if on(CASE):
        a['bore_corner_hz'] = base.bore_corner_hz * t[CASE]
    if on(OCTAVE):
        g = 10.0 ** (t[OCTAVE] / 20.0)
        o = _octave_banks(base)
        a['reed_bank_gain'] = tuple(x * g if i in o else x for i, x in enumerate(base.reed_bank_gain))
    if on(HANDS):
        r = t[HANDS]
        a['formants'] = tuple((f * r, w * r, x) if i == 0 else (f, w, x) for i, (f, w, x) in enumerate(base.formants))
        a['antiformants'] = tuple((f * r, w * r, x) if i == 0 else (f, w, x)
                                  for i, (f, w, x) in enumerate(base.antiformants))
    if on(AIR):
        if base.breath_noise_db:
            a['breath_noise_db'] = tuple((hz, db + t[AIR]) for hz, db in base.breath_noise_db)
        if getattr(base, 'breath_noise_low_db', None):
            a['breath_noise_low_db'] = tuple((hz, db + t[AIR]) for hz, db in base.breath_noise_low_db)
    return a


def _sung(cls):
    """A sung body as the engine plays it (native.sung_voice, a played pipe's
    kind: Choir Aahs, Voice Oohs) -- not a synth's voice"""
    import native as N
    nc = N.note_class(cls) if isinstance(cls, type) and N.sung_voice(cls) else None
    return nc is not None and nc.tmpl.kind == 4


def _sung_knobs(cls):
    import native as N
    out = {PHONATION: -float(cls.tonal_dampening)}
    if len(cls.formants or ()) > 2:
        out[FORMANT] = 0.0
    if _section(cls):
        out[PLAYERS] = float(cls.section_players)
        out[SPREAD] = float(cls.section_spread_cents)
        out[VIBRATO] = float(cls.section_vibrato_cents)
    if N.breath_noise(cls):
        out[AIR] = 0.0
    own = getattr(cls, 'own_vowel', None)
    if own in getattr(cls, 'SUNG_VOWELS', ()):
        out[VOWEL] = float(cls.SUNG_VOWELS.index(own))
    return out


def _plucked(cls):
    """A plucked string of tonelib's pluck_knobs families as the engine plays
    it (VoiceSnap.plk) -- not the biwa's sawari contact"""
    import native as N
    import tonelib as T
    if not (isinstance(cls, type) and getattr(cls, 'pluck_knobs', False)
            and not issubclass(cls, getattr(T, 'SawariContact', ()))):
        return False
    nc = N.note_class(cls)
    return nc is not None and nc.tmpl.kind == 4


def _pluck_loss(cls):
    """STRINGS' attribute on a plucked string: the dulcimer's law by hertz
    (decay_hz_db, its partials' loss rising with frequency), else the
    strings' own loss"""
    import native as N
    if N._owner(cls, 'harmonic_decay') == 'HammeredDulcimerProperties':
        return 'decay_hz_db'
    return _string_loss(cls)


def _sym_strings(cls):
    """sympathetic strings the card turns: a set of its own, by contact or by
    coincidence, and a drive"""
    return (getattr(cls, 'sympathetic_gain', 0.0) > 0.0 and bool(getattr(cls, 'sympathetic_strings', ()))
            and getattr(cls, 'sympathetic_mode', 'coincidence') in ('contact', 'coincidence'))


def _plucked_knobs(cls):
    out = {}
    # (where the comb notches deep enough to hear the point move: a shallow
    # fitted comb -- the acoustic bass's 0.2 -- moves its harmonics a dB or two)
    if cls.strike_point and cls.strike_depth >= 0.5:
        out[POINT] = float(cls.pluck_open) if getattr(cls, 'pluck_open', None) else float(cls.strike_point)
    x = float(getattr(cls, _pluck_loss(cls)))
    if x > 0.0:
        out[STRINGS] = x
    if cls.formants:
        out[BODY] = float(cls.formants[0][0])
    if _sym_strings(cls):
        out[SYMPATHETIC] = 0.0
    if cls.bloom_gain > 0.0:
        out[JAWARI] = 1.0
    if _section(cls):
        out[PLAYERS] = float(cls.section_players)
        out[SPREAD] = float(cls.section_spread_cents)
        if cls.section_vibrato_cents > 0.0:     # (a pizzicato section has none to scale)
            out[VIBRATO] = float(cls.section_vibrato_cents)
    return out


def _tine(cls):
    """A plucked steel tongue (tonelib's tine_knobs): 'comb', a music box's;
    'thumb', a kalimba's -- None, neither"""
    return getattr(cls, 'tine_knobs', None) if isinstance(cls, type) else None


def _tine_knobs(cls):
    out = {RING: 1.0}
    tn = _tine(cls)
    if cls.strike_noise_db:
        out[PIN if tn == 'comb' else THUMB] = 0.0
    if tn == 'comb' and getattr(cls, 'octave_ring_share', 0.0):
        out[TOOTH] = 0.0
    if tn == 'thumb':
        if cls.release_valve_time and cls.damper_pedal and not cls.one_shot:
            out[DAMPER] = float(cls.release_valve_time)
    return out


def _tine_attrs(base, t, mask):
    """A tine's class attributes under its knobs (live.cpp nv_voicing_apply's
    tine branch, operation for operation)."""
    a = {}
    have = _tine_knobs(base)
    on = lambda i: mask >> i & 1 and i in have
    if on(RING):
        k = 1.0 / t[RING]
        a['decay_db'] = base.decay_db * k
        a['harmonic_decay_db'] = base.harmonic_decay_db * k
        if getattr(base, 'mode_decays', ()):
            a['mode_decays'] = tuple(d * k for d in base.mode_decays)
    if on(PIN):
        a['strike_noise_cal_db'] = (base.strike_noise_cal_db or 0.0) + t[PIN]
    if on(THUMB):
        a['strike_noise_cal_db'] = (base.strike_noise_cal_db or 0.0) + t[THUMB]
    if on(TOOTH):
        a['octave_ring_db'] = tuple(x + t[TOOTH] for x in base.octave_ring_db)
    if on(DAMPER):
        a['release_valve_time'] = base.release_valve_time * t[DAMPER]
    return a


def _harmonium(cls):
    """A harmonium as the engine plays it: a registered reed organ with its
    own chest (native.organ's hwind)"""
    import native as N
    if not (isinstance(cls, type) and getattr(cls, 'harmonium_wind', False) and getattr(cls, 'registerable', False)):
        return False
    o = N.organ(cls)
    return o is not None and bool(o.hwind)


def _harmonium_knobs(cls):
    import tonelib as T
    keys = [r[0] for r in cls.stop_ranks]
    out = {RESERVOIR: float(cls.harmonium_reservoir_m3) * 1000.0}
    if 'tremolo' in keys and (getattr(cls, 'stop_tremolo_depth', 0.0) or 0.0) > 0.0:
        out[TREMOLO] = float(cls.stop_tremolo_hz)
    if 'metaphone B' in keys or 'metaphone T' in keys:
        out[METAPHONE] = float(getattr(cls, 'harmonium_metaphone_hz', T.HARMONIUM_METAPHONE_HZ))
    return out


def _harmonium_attrs(base, t, mask):
    """A harmonium's class attributes under its knobs (live.cpp
    nv_voicing_apply_organ's chest, operation for operation)."""
    a = {}
    have = _harmonium_knobs(base)
    on = lambda i: mask >> i & 1 and i in have
    if on(RESERVOIR):
        a['harmonium_reservoir_m3'] = base.harmonium_reservoir_m3 * t[RESERVOIR]
    if on(TREMOLO):
        a['stop_tremolo_hz'] = base.stop_tremolo_hz * t[TREMOLO]
    if on(METAPHONE):
        a['harmonium_metaphone_hz'] = base.harmonium_metaphone_hz * t[METAPHONE]
    return a


def _hit(cls):
    """An orchestra hit as the engine plays it (native.hit_voice): its ranks
    its sections, through an organ"""
    import native as N
    return isinstance(cls, type) and N.hit_voice(cls) and N.organ(cls) is not None


def _hit_knobs(cls):
    out = {SEC1 + i: 0.0 for i in range(min(NSEC, len(cls.stop_ranks)))}
    if getattr(cls, 'struck_layer', None):
        out[TIMP], out[TIMP_ON] = 0.0, 1.0
    if getattr(cls, 'strike_noise_layers', ()):
        out[CYMBAL], out[CYMBAL_ON] = 0.0, 1.0
    return out


def _hit_attrs(base, t, mask):
    """An orchestra hit's class attributes under its sections' knobs (live.cpp
    nv_voicing_apply's hit branch and nv_voicing_apply_organ's, operation for
    operation): each rank's gain by its dB; the timpani and the cymbal off
    (none) or moved by dB"""
    a = {}
    have = _hit_knobs(base)
    on = lambda i: mask >> i & 1 and i in have
    if any(on(SEC1 + i) for i in range(NSEC)):
        a['stop_ranks'] = [tuple(r[:2]) + (r[2] * 10.0 ** (t[SEC1 + j] / 20.0),) + tuple(r[3:]) if on(SEC1 + j) else r
                           for j, r in enumerate(base.stop_ranks)]
    if on(TIMP_ON) and t[TIMP_ON] == 0.0:
        a['struck_layer'] = None
    elif on(TIMP):
        sl = base.struck_layer
        a['struck_layer'] = (sl[0], sl[1] + t[TIMP], sl[2], sl[3])
    if on(CYMBAL_ON) and t[CYMBAL_ON] == 0.0:
        a['strike_noise_layers'] = ()
    elif on(CYMBAL):
        a['strike_noise_layers'] = tuple((tuple((f, db + t[CYMBAL]) for f, db in tab), rise, dbs, ln)
                                         for tab, rise, dbs, ln in base.strike_noise_layers)
    return a


def _pipe_organ(cls):
    """A registered pipe organ as the engine plays it: its chests' shared wind
    (native.organ's wind, not a harmonium's)"""
    import native as N
    if not (isinstance(cls, type) and getattr(cls, 'registerable', False) and getattr(cls, 'shared_wind', False)):
        return False
    o = N.organ(cls)
    return o is not None and bool(o.wind) and not o.hwind and o.wsc > 0.0


def _pipe_organ_knobs(cls):
    import native as N
    o = N.organ(cls)
    out = {WIND: float(cls.wind_flex)}
    if o.groove_margin > 0.0:
        out[GROOVE] = float(cls.groove_margin)
    if o.trem_rank >= 0 and o.t_kind[0] == 2:
        import math
        out[VIBRATO] = FLAP_SWING_PER_ROOT * math.sqrt(float(cls.tremulant_flap_leak) + 3.0 * float(cls.tremulant_flap_per_unit))
        out[TREMOLO] = FLAP_RATE_A * float(cls.tremulant_flap_hz) ** FLAP_RATE_B
    elif o.trem_rank >= 0 and o.tvalve:
        out[VIBRATO] = float(cls.tremulant_valve_q0) * TREM_SWING_PER_Q0
        out[TREMOLO] = TREM_RATE_A * float(cls.tremulant_vent) ** TREM_RATE_B
    return out


def _pipe_organ_attrs(base, t, mask):
    """A pipe organ's class attributes under its knobs (live.cpp
    nv_voicing_apply_organ's chests, operation for operation)"""
    a = {}
    have = _pipe_organ_knobs(base)
    on = lambda i: mask >> i & 1 and i in have
    if on(WIND):
        a['wind_flex'] = base.wind_flex * t[WIND]
    if on(GROOVE):
        a['groove_margin'] = base.groove_margin * t[GROOVE]
    if getattr(base, 'tremulant_kind', None) == 'flap':
        if on(VIBRATO):
            a['tremulant_flap_per_unit'] = base.tremulant_flap_per_unit * t[VIBRATO] * t[VIBRATO]
            a['tremulant_flap_leak'] = base.tremulant_flap_leak * t[VIBRATO] * t[VIBRATO]
        if on(TREMOLO):
            a['tremulant_flap_hz'] = base.tremulant_flap_hz * t[TREMOLO] ** (1.0 / FLAP_RATE_B)
        return a
    if on(VIBRATO):
        a['tremulant_valve_q0'] = base.tremulant_valve_q0 * t[VIBRATO]
    if on(TREMOLO):
        a['tremulant_vent'] = base.tremulant_vent * t[TREMOLO] ** (1.0 / TREM_RATE_B)
    return a


def _tonewheel(cls):
    """A tonewheel organ as the engine plays it: a registered organ with its
    contacts' bounce and its wheels' leakage (native.organ's n_cn, leak)"""
    import native as N
    if not (isinstance(cls, type) and getattr(cls, 'registerable', False) and getattr(cls, 'contact_noise_db', ())):
        return False
    o = N.organ(cls)
    return o is not None and o.n_cn > 0 and bool(o.leak) and not o.wind


def _perc_classes(cls):
    return [r[3] for r in cls.stop_ranks if len(r) > 3 and isinstance(r[3], type) and r[3].decay_db]


def _tonewheel_knobs(cls):
    out = {ACTION: float(cls.contact_noise_db[0][1]), SYMPATHETIC: float(cls.drawbar_leak_db), CANE: 0.0}
    pc = _perc_classes(cls)
    if pc:
        out[RING] = TONEWHEEL_PERC_S * 55.0 / float(pc[0].decay_db)
    return out


def _wheel_rank_class(c, t, mask):
    """A tonewheel's percussion rank class c with its wheel and decay moved."""
    key = (c, tuple(t), mask & (1 << CANE | 1 << RING))
    got = _MADE.get(key)
    if got is None:
        a = {'section_salt_name': getattr(c, 'section_salt_name', None) or c.__name__ + "Rank"}
        if mask >> CANE & 1:
            a['tonal_dampening'] = c.tonal_dampening - t[CANE]
        if mask >> RING & 1 and c.decay_db:
            a['decay_db'] = c.decay_db / t[RING]
        got = _MADE[key] = type('%s_voiced%d' % (c.__name__, len(_MADE)), (c,), a)
    return got


def _tonewheel_attrs(base, t, mask):
    """A tonewheel organ's class attributes under its knobs (live.cpp's
    nv_voicing_apply, the host's wheels, and nv_voicing_apply_organ, its
    contacts, leakage and percussion pipes -- operation for operation)"""
    a = {}
    have = _tonewheel_knobs(base)
    on = lambda i: mask >> i & 1 and i in have
    if on(ACTION):
        a['contact_noise_db'] = tuple((hz, db + t[ACTION]) for hz, db in base.contact_noise_db)
    if on(SYMPATHETIC):
        a['drawbar_leak_db'] = base.drawbar_leak_db + t[SYMPATHETIC]
    if on(CANE):
        a['tonal_dampening'] = base.tonal_dampening - t[CANE]
    if on(CANE) or on(RING):
        m = mask & ((1 << CANE if on(CANE) else 0) | (1 << RING if on(RING) else 0))
        a['stop_ranks'] = [tuple(_wheel_rank_class(x, t, m) if j >= 3 and isinstance(x, type) else x
                                 for j, x in enumerate(r)) for r in base.stop_ranks]
    return a


def _woodwind(cls):
    """An orchestral woodwind (tonelib's woodwind_knobs) as the engine plays it
    (VoiceSnap.ww)"""
    import native as N
    if not (isinstance(cls, type) and getattr(cls, 'woodwind_knobs', False)):
        return False
    nc = N.note_class(cls)
    return nc is not None and bool(nc.tmpl.ww)


def _lattice_ref(cls):
    """TONE HOLES' value: the lattice's cutoff at its table's middle row, Hz, times its scale
    (live.cpp's lat_hz[lat_n / 2] * lat_scale)"""
    t = cls.lattice_table
    return float(t[len(t) // 2][1]) * float(cls.lattice_scale)


def _holes_attrs(base, r):
    """TONE HOLES at ratio r (the woodwinds' and the saxophones'): the
    lattice's cutoff by the ratio -- and the peak it makes with it, Benade's:
    a formant body's formants and notch moved by the same ratio (the BODY
    transform's, live.cpp's nv_body_scale), their own default untouched"""
    import tonelib as T
    a = {'lattice_scale': base.lattice_scale * r}
    if issubclass(base, T.FormantBody) and base.formants:
        a['formants'] = tuple((f * r, w * r, g) for f, w, g in base.formants)
        a['antiformants'] = tuple((f * r, w * r, g) for f, w, g in base.antiformants)
        if base.body_trim_db:
            a['body_trim_db'] = tuple((f * r, db) for f, db in base.body_trim_db)
        if base.bell_cutoff_hz:
            a['bell_cutoff_hz'] = base.bell_cutoff_hz * r
    return a


def _woodwind_knobs(cls):
    out = {CANE: 0.0}
    if cls.lattice_table:
        out[HOLES] = _lattice_ref(cls)
    if _air(cls):                       # (a folk reed's hiss: the bagpipe's, the shanai's)
        out[AIR] = 0.0
    return out


def _woodwind_attrs(base, t, mask):
    """A woodwind's class attributes under its knobs (live.cpp
    nv_voicing_apply's woodwind branch, operation for operation)."""
    import tonelib as T
    a = {}
    have = _woodwind_knobs(base)
    on = lambda i: mask >> i & 1 and i in have
    if on(CANE):
        a['tonal_dampening'] = base.tonal_dampening - t[CANE]
    if on(HOLES):
        r = t[HOLES]
        a.update(_holes_attrs(base, r))
        if base.even_harmonic_db is not None and base.even_harmonic_db_per_octave:
            a['even_harmonic_db'] = base.even_harmonic_db - base.even_harmonic_db_per_octave * (T._log(r) / T._log(2.0))
    if on(AIR):
        # (the reed's hiss by t dB, as a flute's breath: live.cpp's woodwind branch)
        k = 10.0 ** (t[AIR] / 20.0)
        a['sustain_jitter'] = base.sustain_jitter * k
        if base.breath_noise_db:
            a['breath_noise_db'] = tuple((hz, db + t[AIR]) for hz, db in base.breath_noise_db)
        if getattr(base, 'breath_noise_low_db', None):
            a['breath_noise_low_db'] = tuple((hz, db + t[AIR]) for hz, db in base.breath_noise_low_db)
    return a


def _clav(cls):
    """A Clavinet as the engine plays it (native.clav_voice)"""
    import native as N
    return isinstance(cls, type) and bool(N.clav_voice(cls))


def _clav_knobs(cls):
    out = {STRIKE: float(cls.strike_point)}
    x = float(getattr(cls, _string_loss(cls)))
    if x > 0.0:
        out[STRINGS] = x
    if cls.release_valve_time:
        out[DAMPER] = float(cls.release_valve_time)
    if cls.release_click_db is not None:
        out[ACTION] = 0.0
    return out


def _jet(cls):
    """A jet-driven voice as the engine plays it (native.py's VoiceSnap.jet_set)."""
    import native as N
    return isinstance(cls, type) and N.jet_voice(cls)


def _air(cls):
    """A flute's breath as the engine plays it (native.py's VoiceSnap.air_set)."""
    import native as N
    return isinstance(cls, type) and N.air_voice(cls)


def _section(cls):
    """A section of several players (SectionMixin): its PLAYERS, SPREAD, VIBRATO."""
    import tonelib as T
    return issubclass(cls, T.SectionMixin) and cls.section_players > 1


def _harpsi(cls):
    """A registered harpsichord: its stops ranks of their own strings
    (the engine's organ with choirs)."""
    import tonelib as T
    return (isinstance(cls, type) and issubclass(cls, T.HarpsiBase) and bool(getattr(cls, 'registerable', False))
            and bool(getattr(cls, 'string_choirs', None)))


def knobs_of(cls):
    """The knobs cls has and its value of each (live.cpp nv_voicing_knobs)."""
    fam = _drum(cls)
    if fam:
        return {i: (0.0 if i in OFFSET else 1.0) for i in _DRUM_KNOBS[fam]}
    if _stroke(cls):
        return _stroke_knobs(cls)
    if _mallet(cls):
        return _mallet_knobs(cls)
    if _tine(cls):
        return _tine_knobs(cls)
    if _hit(cls):
        return _hit_knobs(cls)
    if _harmonium(cls):
        return _harmonium_knobs(cls)
    if _pipe_organ(cls):
        return _pipe_organ_knobs(cls)
    if _tonewheel(cls):
        return _tonewheel_knobs(cls)
    if _woodwind(cls):
        return _woodwind_knobs(cls)
    if _reed(cls):
        return _reed_knobs(cls)
    if _sung(cls):
        return _sung_knobs(cls)
    if _plucked(cls):
        return _plucked_knobs(cls)
    if _clav(cls):
        return _clav_knobs(cls)
    if _harpsi(cls):
        out = {}
        if cls.strike_point:
            out[PLUCK] = float(cls.strike_point)
        if cls.release_valve_time:
            out[DAMPER] = float(cls.release_valve_time)
        return out
    if _bowed(cls):
        out = {BOW: -float(cls.tonal_dampening), PLAYERS: float(cls.section_players),
               SPREAD: float(cls.section_spread_cents), VIBRATO: float(cls.section_vibrato_cents)}
        if cls.formants:
            out[BODY] = float(cls.formants[0][0])
        return out
    if _jet(cls) or _air(cls):
        out = {}
        if _jet(cls):
            out[JET] = float(cls.jet_offset)
        if _air(cls):
            out[AIR] = 0.0
        if cls.lattice_table:           # (a flute's tone holes: the woodwinds' TONE HOLES)
            out[HOLES] = _lattice_ref(cls)
        return out
    if _sax(cls):
        lay, baffle, throat = cls.sax_mp
        out = {LAY: float(lay), BAFFLE: float(baffle), THROAT: float(throat)}
        if cls.lattice_table:           # (its tone holes: the woodwinds' TONE HOLES)
            out[HOLES] = _lattice_ref(cls)
        return out
    if _brass(cls):
        out = {BUZZ: -float(cls.tonal_dampening)}
        if cls.bell_in and cls.bell_cutoff_hz:
            out[BELL] = float(cls.bell_in)
        if cls.bore_in:
            out[BORE] = float(cls.bore_in)
        if cls.mouthpiece is not None:
            out[CUP] = float(cls.mouthpiece[1])
            out[CUP_WIDTH] = float(cls.mouthpiece[0])
            out[THROAT] = float(cls.mouthpiece[2])
            out[SHAPE] = float(cls.mouthpiece[4])
        if _section(cls):
            out[PLAYERS] = float(cls.section_players)
            out[SPREAD] = float(cls.section_spread_cents)
            out[VIBRATO] = float(cls.section_vibrato_cents)
        return out
    if _acoustic(cls):
        out = {PLUCK: 1.0 / float(cls.plucked_harmonic), BODY: float(cls.formants[0][0])}
        if cls.harmonic_decay_db > 0.0:
            out[STRINGS] = float(cls.harmonic_decay_db)
        return out
    if _guitar(cls):
        # (no PICK where a slap or pop drives the string into its frets: the
        # contact's modes are the note's, not the pick's comb; no STRINGS on a
        # feedback voice, whose loop picks its partial by the strings' loss,
        # a table the export made: Feedback._fb_table)
        import native as N
        out = {}
        if not getattr(cls, 'fret_contact', None):
            out[PICK] = float(cls.strike_point)
        x = float(getattr(cls, _string_loss(cls)))
        if x > 0.0 and not N.feedback_voice(cls):
            out[STRINGS] = x
        if cls.pickup_resonance_hz and cls.tone_pot_ohms:
            out[TONE] = float(cls.tone_turn)
        return out
    ep = _ep(cls)
    if ep:
        out = {}
        if ep == 1:
            out[TINE] = float(cls.pickup_offset)
            out[GAP] = float(cls.pickup_gap)
            if cls.tonebar_gains and cls.tonebar_gains[0] > 0.0:
                out[TONEBAR] = float(cls.tonebar_gains[0])
        else:
            out[REED] = float(cls.pickup_offset)
        if cls.pickup_deflection > 0.0:
            out[SWING] = float(cls.pickup_deflection)
        return out
    if not _family(cls):
        return {}
    out = {HAMMER: float(cls.hammer_logk)}
    if cls.hammer_core_mm > 0.0 or cls.hammer_core_edge_mm > 0.0:
        out[WEAR] = float(cls.hammer_core_mm)
    sc = getattr(cls, 'strike_curve', None)
    out[STRIKE] = 1.0 / float(sc[0]) if sc else float(cls.strike_point)
    if sc:
        out[STRIKE_TOP] = 1.0 / _curve_top(sc)
    lo, hi = getattr(cls, 'string_detune_range', (0.0, 0.0))
    if hi > 0.0:
        out[UNISON] = float(hi)
    bk = _board_kind(cls)
    if bk == 0 and getattr(cls, 'lid_db', 0.0):
        out[LID] = float(cls.lid_db)
    if bk in (0, 1):
        out[BOARD] = float(cls.board_high_hz)
    if bk == 2:
        out[PICKUP] = float(cls.bridge_corner_hz)
    if getattr(cls, 'natural_velocity', 0.0) > 0.0:
        out[DYNAMICS] = float(cls.natural_velocity)
    if getattr(cls, 'hammer_level_points', None):
        out[TILT] = 0.0
    return out


def _curve_top(sc):
    """a strike curve's ratio (length over strike distance) at C8."""
    o = STRIKE_TOP_O
    return sc[0] + sc[1] * o + sc[2] * o * o + (sc[3] if len(sc) > 3 else 0.0) * o * o


def transforms(cls, values):
    """values {index: absolute value} against cls's own: (t, mask)."""
    have = knobs_of(cls)
    t, mask = [0.0] * N_KNOBS, 0
    for i, v in values.items():
        if i not in have:
            continue
        v0 = have[i]
        if i in OFFSET:
            t[i] = float(v) - v0
        elif v0 > 0.0:
            t[i] = float(v) / v0
        else:
            continue
        mask |= 1 << i
    return t, mask


def _attrs(base, t, mask):
    """The class attributes transforms (t, mask) give base."""
    a = {}
    fam = _drum(base)
    if fam:
        return _drum_attrs(base, t, mask, fam)
    if _stroke(base):
        return _stroke_attrs(base, t, mask)
    if _mallet(base):
        return _mallet_attrs(base, t, mask)
    if _tine(base):
        return _tine_attrs(base, t, mask)
    if _hit(base):
        return _hit_attrs(base, t, mask)
    if _harmonium(base):
        return _harmonium_attrs(base, t, mask)
    if _pipe_organ(base):
        return _pipe_organ_attrs(base, t, mask)
    if _tonewheel(base):
        return _tonewheel_attrs(base, t, mask)
    if _woodwind(base):
        return _woodwind_attrs(base, t, mask)
    if _reed(base):
        return _reed_attrs(base, t, mask)
    if mask >> HAMMER & 1:
        a['hammer_logk'] = base.hammer_logk + t[HAMMER]
    if mask >> WEAR & 1:
        a['hammer_core_mm'] = base.hammer_core_mm * t[WEAR]
        a['hammer_core_edge_mm'] = base.hammer_core_edge_mm * t[WEAR]
    if mask >> STRIKE & 1:
        sc = getattr(base, 'strike_curve', None)
        if sc:
            a['strike_curve'] = tuple(x / t[STRIKE] for x in sc)
        else:
            a['strike_point'] = base.strike_point * t[STRIKE]
    if mask >> STRIKE_TOP & 1 and getattr(base, 'strike_curve', None):
        # (the top pinned: the base's ratio at C8 over the knob's, whatever STRIKE made of the line)
        sc = (tuple(a.get('strike_curve', base.strike_curve)) + (0.0,))[:4]
        o = STRIKE_TOP_O
        a['strike_curve'] = sc[:3] + (sc[3] + (_curve_top(base.strike_curve) / t[STRIKE_TOP] - _curve_top(sc)) / (o * o),)
    if mask >> DYNAMICS & 1:
        a['natural_velocity'] = base.natural_velocity * t[DYNAMICS]
    if mask >> TILT & 1 and getattr(base, 'hammer_level_points', None):
        import math
        a['hammer_level_points'] = tuple((f, v + t[TILT] * math.log2(f / TILT_HZ)) for f, v in base.hammer_level_points)
    if mask >> UNISON & 1:
        lo, hi = base.string_detune_range
        a['string_detune_range'] = (lo * t[UNISON], hi * t[UNISON])
    if mask >> LID & 1:
        a['lid_db'] = base.lid_db + t[LID]
    if mask >> BOARD & 1:
        a['board_high_hz'] = base.board_high_hz * t[BOARD]
    if mask >> PICKUP & 1:
        a['bridge_corner_hz'] = base.bridge_corner_hz * t[PICKUP]
    # (the electric pianos': pickup_gap and pickup_deflection set as they are,
    # not through the Rhodes' millimetres -- a class naming those recomputes
    # both, and a variation's own swing would go)
    if mask >> TINE & 1:
        a['pickup_offset'] = base.pickup_offset + t[TINE]
    if mask >> REED & 1:
        a['pickup_offset'] = base.pickup_offset + t[REED]
    if mask >> GAP & 1:
        a['pickup_gap'] = base.pickup_gap * t[GAP]
    if mask >> SWING & 1:
        a['pickup_deflection'] = base.pickup_deflection * t[SWING]
    if mask >> TONEBAR & 1:
        a['tonebar_gains'] = tuple(g * t[TONEBAR] for g in base.tonebar_gains)
    if mask >> PICK & 1:
        a['strike_point'] = base.strike_point * t[PICK]
    if mask >> STRINGS & 1:
        n = _pluck_loss(base) if _plucked(base) else _string_loss(base)
        a[n] = getattr(base, n) * t[STRINGS]
    if mask >> TONE & 1:
        a['tone_turn'] = base.tone_turn * t[TONE]
    if mask >> PLUCK & 1:
        if _acoustic(base):
            # (a whole share of the string, 1/3 down: the comb's terms change at each
            # whole harmonic, and under 3 it has none -- live.cpp's rint)
            a['plucked_harmonic'] = max(3.0, float(round(base.plucked_harmonic / t[PLUCK])))
        else:
            a['strike_point'] = base.strike_point * t[PLUCK]
    if mask >> BODY & 1:
        r = t[BODY]
        a['formants'] = tuple((f * r, w * r, g) for f, w, g in base.formants)
        a['antiformants'] = tuple((f * r, w * r, g) for f, w, g in base.antiformants)
        if base.body_trim_db:
            a['body_trim_db'] = tuple((f * r, db) for f, db in base.body_trim_db)
        if base.bell_cutoff_hz:
            a['bell_cutoff_hz'] = base.bell_cutoff_hz * r
    if mask >> DAMPER & 1:
        a['release_valve_time'] = base.release_valve_time * t[DAMPER]
    if mask >> BOW & 1:
        a['tonal_dampening'] = base.tonal_dampening - t[BOW]
    if mask >> PLAYERS & 1:
        # (a whole number of players, 1-16 -- live.cpp's rint -- and the
        # section as loud as it was: they add in power)
        n = max(1, min(16, int(round(base.section_players * t[PLAYERS]))))
        a['section_players'] = n
        a['initial_gain'] = base.initial_gain * (base.section_players / n) ** 0.5
    if mask >> SPREAD & 1:
        a['section_spread_cents'] = max(0.0, base.section_spread_cents + t[SPREAD])
    if mask >> VIBRATO & 1:
        a['section_vibrato_cents'] = base.section_vibrato_cents * t[VIBRATO]
    if mask >> BUZZ & 1:
        a['tonal_dampening'] = base.tonal_dampening - t[BUZZ]
    if mask >> BELL & 1:
        a['bell_in'] = base.bell_in * t[BELL]
        a['bell_cutoff_hz'] = base.bell_cutoff_hz / t[BELL]
    if mask >> BORE & 1:
        k = t[BORE] ** -BORE_EXP
        a['bore_in'] = base.bore_in * t[BORE]
        a['effort_tilt'] = base.effort_tilt * k
        if base.effort_tilt_up is not None:
            a['effort_tilt_up'] = base.effort_tilt_up * k
    if mask >> JET & 1 and _jet(base):
        # (the jet's edge moved, held within 0-2 -- live.cpp's nv_voicing_apply)
        a['jet_offset'] = min(2.0, max(0.0, base.jet_offset + t[JET]))
    if mask >> ACTION & 1:
        # (the key-up's knock by t dB -- live.cpp's nv_voicing_apply)
        a['release_click_db'] = base.release_click_db + t[ACTION]
    if mask >> POINT & 1:
        # (where it is plucked: the class's point, and the open string's where
        # the note's is a fixed distance -- live.cpp's nv_voicing_apply)
        a['strike_point'] = base.strike_point * t[POINT]
        if getattr(base, 'pluck_open', None):
            a['pluck_open'] = base.pluck_open * t[POINT]
    if mask >> SYMPATHETIC & 1:
        a['sympathetic_gain'] = base.sympathetic_gain * 10.0 ** (t[SYMPATHETIC] / 20.0)
    if mask >> JAWARI & 1:
        a['bloom_gain'] = base.bloom_gain * t[JAWARI]
    if mask >> PHONATION & 1:
        a['tonal_dampening'] = base.tonal_dampening - t[PHONATION]
    if mask >> VOWEL & 1 and getattr(base, 'own_vowel', None) in getattr(base, 'SUNG_VOWELS', ()):
        # (the nearest of the vowels, rint: live.cpp's; its own, the class's formants)
        vs = base.SUNG_VOWELS
        q = int(min(len(vs) - 1, max(0, round(vs.index(base.own_vowel) + t[VOWEL]))))
        if vs[q] != base.own_vowel:
            a['sung_vowel'] = vs[q]
    if mask >> FORMANT & 1:
        # (every formant from the third, by t dB: live.cpp's nv_voicing_apply --
        # the class's, and a VOWEL's sung in its place)
        g = 10.0 ** (t[FORMANT] / 20.0)
        a['formants'] = tuple((f, w, x * g) if i >= 2 else (f, w, x) for i, (f, w, x) in enumerate(base.formants))
        a['formant_cluster_g'] = getattr(base, 'formant_cluster_g', 1.0) * g
    if mask >> AIR & 1 and (_air(base) or _sung(base)):
        # (the breath by t dB: the wash's level, the tables' every band --
        # live.cpp's nv_voicing_apply, the low register's where it has one)
        k = 10.0 ** (t[AIR] / 20.0)
        a['sustain_jitter'] = base.sustain_jitter * k
        if base.breath_noise_db:
            a['breath_noise_db'] = tuple((hz, db + t[AIR]) for hz, db in base.breath_noise_db)
        if getattr(base, 'breath_noise_low_db', None):
            a['breath_noise_low_db'] = tuple((hz, db + t[AIR]) for hz, db in base.breath_noise_low_db)
    if (_sax(base) or _jet(base) or _air(base)) and mask >> HOLES & 1 and base.lattice_table:
        # (a saxophone's or a flute's tone holes: the woodwinds' TONE HOLES)
        a.update(_holes_attrs(base, t[HOLES]))
    if _sax(base) and mask & (1 << LAY | 1 << BAFFLE | 1 << THROAT):
        # (the saxophone's mouthpiece: its measured slope, the new one's less the
        # voice's own -- live.cpp's nv_voicing_apply; the baffle never under 0)
        import tonelib as T
        lay, baffle, throat = base.sax_mp
        if mask >> LAY & 1:
            lay = lay * t[LAY]
        if mask >> BAFFLE & 1:
            baffle = max(0.0, baffle + t[BAFFLE])
        if mask >> THROAT & 1:
            throat = throat * t[THROAT]
        a['sax_mp'] = (lay, baffle, throat)
        a['tonal_dampening'] = base.tonal_dampening + (T.sax_mp_slope(a['sax_mp']) - T.sax_mp_slope(base.sax_mp))
    elif mask & (1 << CUP | 1 << CUP_WIDTH | 1 << THROAT | 1 << SHAPE):
        # (the mouthpiece moved; its reference, the fitted one, kept -- live.cpp's
        # nv_voicing_apply: the shape within 0-1)
        cup, depth, throat, length, shape = base.mouthpiece
        if mask >> CUP_WIDTH & 1:
            cup = cup * t[CUP_WIDTH]
        if mask >> CUP & 1:
            depth = depth * t[CUP]
        if mask >> THROAT & 1:
            throat = throat * t[THROAT]
        if mask >> SHAPE & 1:
            shape = min(1.0, max(0.0, shape + t[SHAPE]))
        a['mouthpiece'] = (cup, depth, throat, length, shape)
    if _harpsi(base) and mask & (1 << PLUCK | 1 << DAMPER):
        # (its other ranks' strings, each its own class: the same moves --
        # live.cpp nv_voicing_apply_organ's, on the organ's pipes)
        def rk(c):
            return _rank_class(c, t, mask) if isinstance(c, type) else c
        a['stop_ranks'] = [tuple(rk(x) if j >= 3 else x for j, x in enumerate(r)) for r in base.stop_ranks]
        a['string_choirs'] = tuple(tuple(rk(x) if j >= 2 else x for j, x in enumerate(c)) for c in base.string_choirs)
    return a


def _rank_class(c, t, mask):
    """A harpsichord rank's string class c with the pluck and damper moved."""
    key = (c, tuple(t), mask & (1 << PLUCK | 1 << DAMPER))
    got = _MADE.get(key)
    if got is None:
        # (its draws the plain rank's: the organ takes its spectrum through
        # tonelib.rank_spectrum, a subclass named for it, "...Rank")
        a = {'section_salt_name': getattr(c, 'section_salt_name', None) or c.__name__ + "Rank"}
        if mask >> PLUCK & 1 and c.strike_point:
            a['strike_point'] = c.strike_point * t[PLUCK]
        if mask >> DAMPER & 1 and c.release_valve_time:
            a['release_valve_time'] = c.release_valve_time * t[DAMPER]
        got = _MADE[key] = type('%s_voiced%d' % (c.__name__, len(_MADE)), (c,), a)
    return got


def voicing(base, **moves):
    """base's attributes moved by knobs named as in NAMES -- felt and lid an
    offset (log10 K, dB), the rest a ratio: a variation written as the knob
    positions it is (patch_map's dark and bright pianos)."""
    t, mask = [0.0] * N_KNOBS, 0
    have = knobs_of(base)
    for n, x in moves.items():
        i = NAMES.index(n)
        if i not in have:
            raise ValueError("%s has no %s knob" % (base.__name__, n))
        t[i] = float(x)
        mask |= 1 << i
    return _attrs(base, t, mask)


_MADE = {}


def piano_class(base, t, mask):
    """base with transforms (t, mask) applied: a subclass, made once (its
    section_salt_name kept, so its draws are base's)."""
    if not mask or not (_family(base) or _ep(base) or _guitar(base) or _harpsi(base) or _acoustic(base)
                        or _bowed(base) or _brass(base) or _sax(base) or _jet(base) or _air(base) or _drum(base)
                        or _mallet(base) or _reed(base) or _sung(base)
                        or _plucked(base) or _clav(base) or _tine(base) or _harmonium(base)
                        or _woodwind(base) or _pipe_organ(base) or _tonewheel(base) or _stroke(base) or _hit(base)):
        return base
    key = (base, tuple(t), mask)
    got = _MADE.get(key)
    if got is not None:
        return got
    a = dict(_attrs(base, t, mask), section_salt_name=getattr(base, 'section_salt_name', None) or base.__name__)
    # (a sampled break's pitch drop and grit are made once, by its own class:
    # tonelib.SampledBreak.__init_subclass__ would make them again on the copy)
    if getattr(base, '_break_done', False):
        a['_break_done'] = True
    got = type('%s_voiced%d' % (base.__name__, len(_MADE)), (base,), a)
    _MADE[key] = got
    return got
