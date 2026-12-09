#!/usr/bin/env python3
"""THE ORGANS THE BUILD KNOWS (examples/organ_build.py --organ=NAME): each a
description -- its host voice in tonelib and how it is played, its stops (each
a class, the construction it is simulated from, its rank), where its data
lives, and its voicing school (how the voicer regulates it). The scripts of
the build (organ_bake, organ_levels, organ_regulate) read the one chosen
(ORGAN_BUILD in the environment, which organ_build sets; default "baroque").

A new organ (Ben: "for when we want to build the romantic one") is a new
entry: its host class and stop classes in tonelib, its stops' constructions
in fluepipe_sim / reedpipe_sim, its own data files, its voicing.
"""
import os

# class -> (fluepipe_sim.STOPS key, the rank's name on GM 19, writes speech?,
# its level: "hold" = where the console has it (set by ear), "sim" = the
# simulated pipe's radiated level against the simulated principal 8's, both
# on the same wind -- for the ranks whose level was a recording's balance)
BAROQUE_CLASSES = {
    "FlueOrganProperties": ("principal", "principal 8", True, "hold"),
    "PrincipalOctave4Properties": ("octave", "octave 4", False, "hold"),
    "PrincipalOctave2Properties": ("superoctave", "super octave 2", False, "hold"),
    "OrganQuintProperties": ("quint", "quint 2-2/3", True, "hold"),
    "OrganPrincipal16Properties": ("principal16", "principal 16", True, "hold"),
    "OrganQuint513Properties": ("quint513", "quint 5-1/3", True, "hold"),
    "OrganGedaktProperties": ("gedakt", "flute 8", "modes", "hold"),
    "OrganBourdonProperties": ("bourdon16", "bourdon 16", "modes", "hold"),
    "OrganKoppelfluteProperties": ("rohrflute", "koppelflute 4", "modes", "sim"),
    "OrganWaldfluteProperties": ("waldflute", "waldflute 2", "modes", "sim"),
    "OrganNazardProperties": ("rohrflute", "nazard 2-2/3", "modes", "sim"),
    "OrganTierceProperties": ("tierce", "tierce 1-3/5", "modes", "sim"),
    "OrganSubbassProperties": ("subbass16", "subbass 16", "modes", "sim"),
    "OrganGambaProperties": ("gamba", "gamba 8", "modes", "sim"),
    "OrganCelesteProperties": ("gamba", "celeste 8", "modes", "sim"),
    # THE REEDS (examples/reedpipe_sim.py: the beating tongue against its
    # resonator's modes, in time; tone and speech both from it)
    "OrganTrumpetProperties": ("reed:trumpet", "trumpet 8", "reed", "hold"),
    "OrganClarionProperties": ("reed:clarion", "reed 4", "reed", "hold"),
    "OrganCromorneProperties": ("reed:cromorne", "reed 8", "reed", "hold"),
    "OrganBassonProperties": ("reed:basson", "reed 16", "reed", "hold"),
    "OrganTrompetteProperties": ("reed:trompette", "trompette 8", "reed", "sim"),
    "OrganOboeProperties": ("reed:oboe", "oboe 8", "reed", "sim"),
    "OrganContrabassoonProperties": ("reed:contrabassoon", "contrabassoon 32", "reed", "sim"),
    "OrganVoxHumanaProperties": ("reed:voxhumana", "vox humana 8", "reed", "sim"),
}


# AUDSLEY'S ORGAN (GM 19 bank 40, tonelib.AudsleyOrganProperties): his stops on
# their divisions' winds (fluepipe_sim / reedpipe_sim a_*). Every level the
# physics' (no balance by ear yet): the simulated pipe against the Major
# Principal's, each on its own wind
AUDSLEY_CLASSES = {
    "AudsleyDoublePrincipalProperties": ("a_dprincipal16", "double principal 16", True, "sim"),
    "AudsleyGrandPrincipalProperties": ("a_gprincipal8", "grand principal 8", True, "sim"),
    "AudsleyOrganProperties": ("a_mprincipal8", "major principal 8", True, "sim"),
    "AudsleyGrandViolProperties": ("a_grandviol8", "grand viol 8", 'modes', "sim"),
    "AudsleyMajorOctaveProperties": ("a_moctave4", "major octave 4", True, "sim"),
    "AudsleyMajorFluteProperties": ("a_majorflute8", "major flute 8", 'modes', "sim"),
    "AudsleyMinorFluteProperties": ("a_minorflute4", "minor flute 4", 'modes', "sim"),
    "AudsleyOctaveQuintProperties": ("a_oquint", "octave quint 2-2/3", True, "sim"),
    "AudsleySuperOctaveProperties": ("a_soctave2", "super-octave 2", True, "sim"),
    "AudsleyGrandCornetProperties": ("a_gcornet", "grand cornet V", 'modes', "sim"),
    "AudsleyDoubleTrumpetProperties": ("reed:a_dtrumpet16", "double trumpet 16", 'reed', "sim"),
    "AudsleyTrumpetProperties": ("reed:a_trumpet8", "trumpet 8", 'reed', "sim"),
    "AudsleyClarionProperties": ("reed:a_clarion4", "clarion 4", 'reed', "sim"),
    "AudsleyLieblichgedeckt16Properties": ("a_lgedeckt16", "lieblichgedeckt 16", 'modes', "sim"),
    "AudsleyGeigenprincipalProperties": ("a_geigen8", "geigenprincipal 8", True, "sim"),
    "AudsleyLieblichgedeckt8Properties": ("a_lgedeckt8", "lieblichgedeckt 8", 'modes', "sim"),
    "AudsleyLieblichfloteProperties": ("a_lflote4", "lieblichflote 4", 'modes', "sim"),
    "AudsleyDolceCornetProperties": ("a_dcornet", "dolce cornet V", 'modes', "sim"),
    "AudsleyDulcianaProperties": ("a_dulciana8", "dulciana 8", 'modes', "sim"),
    "AudsleyViolaDaGambaProperties": ("a_gamba8", "viola da gamba 8", 'modes', "sim"),
    "AudsleyViolaDamoreProperties": ("a_vdamore8", "viola d'amore 8", 'modes', "sim"),
    "AudsleyClarinetProperties": ("reed:a_clarinet8", "orchestral clarinet 8", 'reed', "sim"),
    "AudsleyVoxHumanaProperties": ("reed:a_voxhumana8", "vox humana 8", 'reed', "sim"),
    "AudsleyDolceProperties": ("a_dolce8", "dolce 8", 'modes', "sim"),
    "AudsleyFlautoDamoreProperties": ("a_flautodamore8", "flauto d'amore 8", 'modes', "sim"),
    "AudsleyOrchestralFluteProperties": ("a_orchflute4", "orchestral flute 4", 'modes', "sim"),
    "AudsleyPiccoloProperties": ("a_piccolo2", "orchestral piccolo 2", 'modes', "sim"),
    "AudsleyOboeProperties": ("reed:a_oboe8", "orchestral oboe 8", 'reed', "sim"),
    "AudsleyMinorPrincipalProperties": ("a_mprincipal8b", "minor principal 8", True, "sim"),
    "AudsleyVioloncelloProperties": ("a_cello8", "violoncello 8", 'modes', "sim"),
    "AudsleyConcertViolinProperties": ("a_violin8", "concert violin 8", 'modes', "sim"),
    "AudsleyCornoDiBassettoProperties": ("reed:a_bassetto8", "corno di bassetto 8", 'reed', "sim"),
    "AudsleyContrafagottoProperties": ("reed:a_contrafagotto16", "contrafagotto 16", 'reed', "sim"),
    "AudsleyDoublePrincipal32Properties": ("a_dprincipal32", "double principal 32", 'modes', "sim"),
    "AudsleyGrandPrincipal16Properties": ("a_gprincipal16", "grand principal 16", 'modes', "sim"),
    "AudsleyContraBassoProperties": ("a_contrabasso16", "contra-basso 16", 'modes', "sim"),
    "AudsleyDulciana16Properties": ("a_dulciana16", "dulciana 16", 'modes', "sim"),
    "AudsleyBourdonProperties": ("a_bourdon16", "bourdon 16", 'modes', "sim"),
    "AudsleyCompensatingMixtureProperties": ("a_compmixture", "compensating mixture III", 'modes', "sim"),
    "AudsleyTromboneProperties": ("reed:a_trombone16", "trombone 16", 'reed', "sim"),
}


# THE FRENCH ORGAN (GM 19 bank 41, tonelib.SaintGuilhemOrganProperties): Saint-Guilhem as a Dom Bédos organ,
# every stop on the organ's one wind; every level the physics' (the simulated pipe against the Montre's)
SAINT_GUILHEM_CLASSES = {
    'SaintGuilhemOrganProperties': ('sg_go_montre8', 'montre 8', True, "sim"),
    'SaintGuilhemBourdonProperties': ('sg_go_bourdon8', 'bourdon 8', 'modes', "sim"),
    'SaintGuilhemFluteProperties': ('sg_go_flute8', 'flute 8', 'modes', "sim"),
    'SaintGuilhemPrestantProperties': ('sg_go_prestant4', 'prestant 4', True, "sim"),
    'SaintGuilhemNazardProperties': ('sg_go_nazard223', 'nazard 2-2/3', 'modes', "sim"),
    'SaintGuilhemDoubletteProperties': ('sg_go_doublette2', 'doublette 2', True, "sim"),
    'SaintGuilhemQuarteProperties': ('sg_go_quarte2', 'quarte 2', 'modes', "sim"),
    'SaintGuilhemTierceProperties': ('sg_go_tierce135', 'tierce 1-3/5', 'modes', "sim"),
    'SaintGuilhemFournitureProperties': ('sg_go_fournitureiii', 'fourniture III', 'modes', "sim"),
    'SaintGuilhemCymbaleProperties': ('sg_go_cymbaleiv', 'cymbale IV', 'modes', "sim"),
    'SaintGuilhemGrandCornetProperties': ('sg_go_grandcornetv', 'grand cornet V', 'modes', "sim"),
    'SaintGuilhemTrompetteProperties': ('reed:sg_go_trompette8', 'trompette 8', 'reed', "sim"),
    'SaintGuilhemCromorneProperties': ('reed:sg_go_cromorne8', 'cromorne 8', 'reed', "sim"),
    'SaintGuilhemVoixHumaineProperties': ('reed:sg_go_voixhumaine8', 'voix humaine 8', 'reed', "sim"),
    'SaintGuilhemClaironProperties': ('reed:sg_go_clairon4', 'clairon 4', 'reed', "sim"),
    'SaintGuilhemPositifBourdonProperties': ('sg_pos_bourdon8', 'positif bourdon 8', 'modes', "sim"),
    'SaintGuilhemPositifPrestantProperties': ('sg_pos_prestant4', 'positif prestant 4', True, "sim"),
    'SaintGuilhemPositifNazardProperties': ('sg_pos_nazard223', 'positif nazard 2-2/3', 'modes', "sim"),
    'SaintGuilhemPositifDoubletteProperties': ('sg_pos_doublette2', 'positif doublette 2', True, "sim"),
    'SaintGuilhemPositifTierceProperties': ('sg_pos_tierce135', 'positif tierce 1-3/5', 'modes', "sim"),
    'SaintGuilhemLarigotProperties': ('sg_pos_larigot113', 'larigot 1-1/3', 'modes', "sim"),
    'SaintGuilhemPleinJeuProperties': ('sg_pos_pleinjeuiv', 'plein-jeu IV', 'modes', "sim"),
    'SaintGuilhemPositifTrompetteProperties': ('reed:sg_pos_trompette8', 'positif trompette 8', 'reed', "sim"),
    'SaintGuilhemPositifCromorneProperties': ('reed:sg_pos_cromorne8', 'positif cromorne 8', 'reed', "sim"),
    'SaintGuilhemRecitCornetProperties': ('sg_rec_cornetv', 'recit cornet V', 'modes', "sim"),
    'SaintGuilhemGrandCornetBourdonProperties': ('sg_go_grandcornetvbourdon', 'grand cornet bourdon', 'modes', "sim"),
    'SaintGuilhemRecitCornetBourdonProperties': ('sg_rec_cornetvbourdon', 'recit cornet bourdon', 'modes', "sim"),
    'SaintGuilhemPedaleFluteProperties': ('sg_ped_flute8', 'pedale flute 8', 'modes', "sim"),
    'SaintGuilhemPedaleTrompetteProperties': ('reed:sg_ped_trompette8', 'pedale trompette 8', 'reed', "sim"),
}


# THE GERMAN ORGAN (GM 19 bank 42, tonelib.GermanOrganProperties): Piteå's layout as a Töpfer organ, every
# stop on his wind at the mouth; every level the physics' (the simulated pipe against the Principal's)
GERMAN_CLASSES = {
    'GermanOrganProperties': ('de_hw_principal8', 'principal 8', True, "sim"),
    'GermanQuintaton16Properties': ('de_hw_quintaton16', 'quintaton 16', 'modes', "sim"),
    'GermanDoppelflote8Properties': ('de_hw_doppelflote8', 'doppelflote 8', 'modes', "sim"),
    'GermanOktave4Properties': ('de_hw_oktave4', 'oktave 4', True, "sim"),
    'GermanOktave2Properties': ('de_hw_oktave2', 'oktave 2', True, "sim"),
    'GermanMixturIVProperties': ('de_hw_mixturiv', 'mixtur IV', 'modes', "sim"),
    'GermanCornettVProperties': ('de_hw_cornettv', 'cornett V', 'modes', "sim"),
    'GermanTrompete8Properties': ('reed:de_hw_trompete8', 'trompete 8', 'reed', "sim"),
    'GermanLieblichGedackt8Properties': ('de_pos_lieblichgedackt8', 'lieblich gedackt 8', 'modes', "sim"),
    'GermanFlautoAmabile8Properties': ('de_pos_flautoamabile8', 'flauto amabile 8', 'modes', "sim"),
    'GermanRohrflote4Properties': ('de_pos_rohrflote4', 'rohrflote 4', 'modes', "sim"),
    'GermanPrincipal4Properties': ('de_pos_principal4', 'principal 4', True, "sim"),
    'GermanQuinte223Properties': ('de_pos_quinte223', 'quinte 2-2/3', 'modes', "sim"),
    'GermanWaldflote2Properties': ('de_pos_waldflote2', 'waldflote 2', 'modes', "sim"),
    'GermanTerz135Properties': ('de_pos_terz135', 'terz 1-3/5', 'modes', "sim"),
    'GermanScharfIIIProperties': ('de_pos_scharfiii', 'scharf III', 'modes', "sim"),
    'GermanCromorne8Properties': ('reed:de_pos_cromorne8', 'cromorne 8', 'reed', "sim"),
    'GermanBordun16Properties': ('de_sw_bordun16', 'bordun 16', 'modes', "sim"),
    'GermanBordun8Properties': ('de_sw_bordun8', 'bordun 8', 'modes', "sim"),
    'GermanFluteHarmonique8Properties': ('de_sw_fluteharmonique8', 'flute harmonique 8', 'modes', "sim"),
    'GermanGamba8Properties': ('de_sw_gamba8', 'gamba 8', 'modes', "sim"),
    'GermanVoixCeleste8Properties': ('de_sw_voixceleste8', 'voix celeste 8', 'modes', "sim"),
    'GermanFluteOctaviante4Properties': ('de_sw_fluteoctaviante4', 'flute octaviante 4', 'modes', "sim"),
    'GermanPiccolo2Properties': ('de_sw_piccolo2', 'piccolo 2', 'modes', "sim"),
    'GermanMixturVProperties': ('de_sw_mixturv', 'mixtur V', 'modes', "sim"),
    'GermanOboe8Properties': ('reed:de_sw_oboe8', 'oboe 8', 'reed', "sim"),
    'GermanTrompetteHarmonique8Properties': ('reed:de_sw_trompetteharmonique8', 'trompette harmonique 8', 'reed', "sim"),
    'GermanClairon4Properties': ('reed:de_sw_clairon4', 'clairon 4', 'reed', "sim"),
    'GermanSubbass16Properties': ('de_ped_subbass16', 'subbass 16', 'modes', "sim"),
    'GermanOktavbass8Properties': ('de_ped_oktavbass8', 'oktavbass 8', True, "sim"),
    'GermanGedacktbass8Properties': ('de_ped_gedacktbass8', 'gedacktbass 8', 'modes', "sim"),
    'GermanPedalOktave4Properties': ('de_ped_oktave4', 'pedal oktave 4', True, "sim"),
    'GermanPosaune16Properties': ('reed:de_ped_posaune16', 'posaune 16', 'reed', "sim"),
    'GermanPedalTrompete8Properties': ('reed:de_ped_trompete8', 'pedal trompete 8', 'reed', "sim"),
    'GermanPedalClairon4Properties': ('reed:de_ped_clairon4', 'pedal clairon 4', 'reed', "sim"),
    'GermanCornettRohrfloteProperties': ('de_hw_cornettvrohr', 'cornett rohrflote', 'modes', "sim"),
}


ORGANS = {
    # GM 19's church organ: the lean European console of 25 stops, Audsley's
    # constructions, regulated even (Ben 2026-11-24/25)
    "baroque": dict(
        host="FlueOrganProperties", program=19, bank=0,
        classes=BAROQUE_CLASSES,
        reference_class="FlueOrganProperties", reference_rank="principal 8",
        bare="organ_bare_tables.json", regulation="organ_regulation.json",
        # where a rank's balance was set by ear, written keys: the manuals', the Pedal's
        level_keys=(48, 60, 72), pedal_level_keys=(36, 43, 48), pedal_division="Pedal",
        # stops whose level is by ear alone (the simulation not credible): tables as they are
        held=("OrganVoxHumanaProperties",),
        # THE VOICING SCHOOL (organ_regulate): the reference loudness, phons an
        # octave up the compass, how far a voicer can move a pipe
        ref_spl=72.0, treble_ascendancy_db=0.0, reg_max_db=12.0,
        # (above reg_top_hz, sounding, a voicer lifts the smallest pipes up to reg_max_top_db: Ben
        #  2026-12-06, the 2' ranks' tops simulated and 4-7 dB under the rank at +12, "Go with 2")
        reg_max_top_db=24.0, reg_top_hz=4700.0,
        # THE BALANCE (organ_bake --balance, the build's last step; 2026-12-03, from the organ Ben
        # approved): the principal 8's level where its balance is held (its render alone, dB, over
        # organ_levels.level_keys), and every other rank's re it there -- the Vox Humana's 20 dB
        # under, Ben's ear's, among them. A rank left out takes the physics's (its simulated pipe
        # against the principal's on full chest wind)
        reference_db=-34.641,
        balance_db={
        "PrincipalOctave4Properties": -4.705,
        "PrincipalOctave2Properties": -2.257,
        "OrganQuintProperties": -6.903,
        "OrganPrincipal16Properties": 6.902,
        "OrganQuint513Properties": -8.179,
        "OrganGedaktProperties": -0.854,
        "OrganBourdonProperties": 3.927,
        "OrganKoppelfluteProperties": -18.821,
        "OrganWaldfluteProperties": -15.900,
        "OrganNazardProperties": -17.990,
        "OrganTierceProperties": -15.979,
        "OrganSubbassProperties": 12.850,
        "OrganGambaProperties": -17.555,
        "OrganCelesteProperties": -7.439,
        "OrganTrumpetProperties": 1.499,
        "OrganClarionProperties": -3.429,
        "OrganCromorneProperties": 1.594,
        "OrganBassonProperties": 1.789,
        "OrganTrompetteProperties": -5.498,
        "OrganOboeProperties": -10.699,
        "OrganContrabassoonProperties": 8.541,
        "OrganVoxHumanaProperties": -19.726,
        },
    ),
    "audsley": dict(
        host="AudsleyOrganProperties", program=19, bank=40,
        classes=AUDSLEY_CLASSES,
        reference_class="AudsleyOrganProperties", reference_rank="major principal 8",
        # (the flue jet its pipes are built with -- fluepipe_sim's FLUE_JET: organ_construct marks each pipe with it,
        #  which the device's pipe model reads; a description made under another model is refused)
        jet="carried",
        bare="audsley_bare_tables.json", regulation="audsley_regulation.json",
        level_keys=(48, 60, 72), pedal_level_keys=(36, 43, 48), pedal_division="Pedal",
        held=(),
        # (his voicing school: the English and American practice he writes for -- the
        #  regulation as GM 19's, until Ben's ear says otherwise)
        ref_spl=72.0, treble_ascendancy_db=0.0, reg_max_db=12.0,
        # (above reg_top_hz, sounding, a voicer lifts the smallest pipes up to reg_max_top_db: Ben
        #  2026-12-06, the 2' ranks' tops simulated and 4-7 dB under the rank at +12, "Go with 2")
        reg_max_top_db=12.0, reg_top_hz=4700.0,      # (TRIAL, jet-trial: the stand-in lift off)
        reference_db=-34.641,       # (the Major Principal where GM 19's principal 8 stands)
        balance_db={
        # the reed model radiates the Vox Humana's short capped tube ~20 dB too loud (GM 19's
        # build notes the same, "+34 dB"): it takes the place Ben gave GM 19's by ear, re the
        # principal 8. Every other stop: its physics, against the Major Principal's.
        "AudsleyVoxHumanaProperties": -19.726,
        },
    ),
    "saintguilhem": dict(
        host="SaintGuilhemOrganProperties", program=19, bank=41,
        classes=SAINT_GUILHEM_CLASSES, builder="Dom Bédos'",
        reference_class="SaintGuilhemOrganProperties", reference_rank="montre 8",
        jet="carried",
        bare="saint_guilhem_bare_tables.json", regulation="saint_guilhem_regulation.json",
        level_keys=(48, 60, 72), pedal_level_keys=(36, 43, 48), pedal_division="Pédale",
        held=(),
        # (his voicing: "on bouche un peu le pied" -- regulated at the toe, as the others, until Ben's ear says otherwise)
        ref_spl=72.0, treble_ascendancy_db=0.0, reg_max_db=12.0,
        reg_max_top_db=12.0, reg_top_hz=4700.0,
        reference_db=-34.641,       # (the Montre where GM 19's principal 8 stands)
        balance_db={
        # (the reed model's short capped tube, ~20 dB too loud: where Ben's ear put GM 19's -- see Audsley's)
        # (Ben 2026-12-07, four takes 6 dB apart in Bédos' registration with the tremblant doux: 6 dB up, "Use b")
        "SaintGuilhemVoixHumaineProperties": -13.726,
        },
    ),
    "german": dict(
        host="GermanOrganProperties", program=19, bank=42,
        classes=GERMAN_CLASSES, builder="Töpfer's",
        reference_class="GermanOrganProperties", reference_rank="principal 8",
        jet="carried",
        bare="german_bare_tables.json", regulation="german_regulation.json",
        level_keys=(48, 60, 72), pedal_level_keys=(36, 43, 48), pedal_division="Pedal",
        held=(),
        ref_spl=72.0, treble_ascendancy_db=0.0, reg_max_db=12.0,
        reg_max_top_db=12.0, reg_top_hz=4700.0,
        reference_db=-34.641,       # (the Principal where GM 19's principal 8 stands)
        balance_db={},
    ),
}


def name():
    return os.environ.get("ORGAN_BUILD", "baroque")


def current():
    """The chosen organ's description."""
    return ORGANS[name()]
