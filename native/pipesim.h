// pipesim.h -- AN ORGAN PIPE FROM ITS CONSTRUCTION, on the device: the flue
// and reed simulators of examples/fluepipe_sim.py, reedpipe_sim.py and
// pipe_impedance.py, and organ_bake.py's tables from them, in C++ (the ORGAN
// BUILDER card, Ben 2026-12-03: "I want the renderer tech to be the thing that
// sells"). Python stays the reference: examples/pipesim_check.py holds the two
// together. No audio-thread use: a stop is baked on a worker thread, seconds.
#pragma once

#ifdef __cplusplus
extern "C" {
#endif

// A flue stop's construction (fluepipe_sim.STOPS): the scale's diameter at
// 8' C (65.406 Hz) and its halving in semitones, the mouth's width as a share
// of the circumference, the cut-up over the mouth's width, the windway over
// the diameter, the foot pressure (Pa), the end, the lip's offset over the
// windway, the jet's saturation (<0: ETA_SAT), the voicer's treble cut-up
// (voice_lower), a narrow string reached from the principal (morph).
enum { NV_PS_OPEN = 0, NV_PS_STOPPED = 1, NV_PS_CHIMNEY = 2, NV_PS_CONICAL = 3 };
typedef struct {
    double d_c, halve, mouth, cutup, flue, pressure;
    int end;
    double chim_l, chim_r;      // a chimney's length and radius over the body's (0: 0.3, 0.3)
    double taper;               // a conical pipe's top radius over its mouth's (0: 0.5)
    int wood;
    double offset;              // (fluepipe_sim's default 0.1; every stop there sets 1.0)
    double sat;                 // <0: ETA_SAT; 0: none
    int voice_lower;            // 1 as fluepipe_sim's default
    int morph;
    double harmonic_from;       // a harmonic pipe from this sounding Hz up (0: none): double length, a vent
    double mouths;              // mouths (0: 1; 2 a Doppelflöte's)
    double vent;                // the vent's diameter over the pipe's (0: VENT_DIAMETER)
    double mouths_from;         // the mouths from this sounding Hz up (0: every pipe)
    // ---- THE CARRIED JET (fluepipe_sim FLUE_JET=carried, examples/jetwave.py; 2026-12-06): jet 1 the
    // jet marched from the flue and carried across the mouth, the pipe voiced by its own rules; 0 the organ
    // as built (the fields below then unread, but chimney_from)
    int jet;
    double nicks;               // the windway's nicking, 0 smooth .. 1 nicked
    double bridge;              // a harmonic bridge: 0 none, <0 BRIDGE_SLOW, else its own factor
    int roll_own;               // 1: `roll` is the stop's own share of JET_ROLL (else 1, 0 behind a bridge)
    double roll;
    double ising;               // the voicer's most wind as an Ising number (0: by its nicks, bridge, taper)
    double windway_min;         // the thinnest windway, m (0: WINDWAY_MIN_M)
    double jet_phase;           // a late jet, rad (0: none)
    int flute;                  // (FLUTE_PHASE's, a trial's: unread while that is off)
    double lip;                 // the upper lip's thickness over the cut-up (0: metal's)
    double ears, beard;         // their projection over the mouth's width
    double chimney_from;        // a chimney flute's basses plain stopped under this sounding Hz
    double d_min;               // a straight-line scale's least diameter, m (0: 0.6 of its last pipe's)
    int n_line;                 // a STRAIGHT-LINE SCALE (Dom Bédos): 2-4 pipes (d m, Hz), largest first; 0: d_c, halve
    double line_d[4], line_hz[4];
    int n_ww;                   // the pipe maker's widest windway by pitch: rows (longest pipe's Hz, m); 0: none
    double ww_hz[3], ww_m[3];
} NvFlueStop;

// A reed stop's resonator and tongue (reedpipe_sim.STOPS): an inverted cone
// (top and shallot radii at 65.406 Hz) or a cylinder, its length a share of an
// open pipe's, its halving, the pressure; a harmonic resonator from
// harmonic_from Hz (0: none), a short one cut to tune_to x the note, St
// Hilaire's drive, the tongue's tuning (0: TONGUE_TUNE) and the voicer moving
// it to the note (tune_tongue), the rest gap (0: BEAT), the tongue's length scale
// (0: 1).
enum { NV_PS_CONE = 0, NV_PS_CYLINDER = 1 };
typedef struct {
    int form;
    double length, a_top_c, a_in_c, a_cyl_c, halve, pressure;
    double harmonic_from, tune_to, st_hilaire, tongue_tune, beat, tongue_scale;
    int tune_tongue, untuned;
} NvReedStop;

// ---- A STOP IN ITS LAYERS (examples/pipe_layers.py; the ORGAN BUILDER's pipe -> rank ->
// stop -> organ): the voicer's ONE PIPE, drawn at a pitch of its own (at_hz sounding, 0:
// NV_PS_REF_HZ) with its dimensions THERE; the RANK's scaling over the compass; the CHEST's
// pressure. compose gives the flat stop above -- the simulators' input -- a dimension
// carried to NV_PS_REF_HZ by the rank's halving (exactly itself where at_hz is REF).
#define NV_PS_REF_HZ 65.406
typedef struct {
    double at_hz, d;            // drawn at (sounding Hz), its diameter there (m)
    int end;                    // NV_PS_OPEN ..
    double chim_l, chim_r, taper;
    int wood;
    double mouth, mouths, cutup, flue, offset, sat, vent;
    int morph;
    // (the carried jet's: NvFlueStop's, the voicer's)
    int jet;
    double nicks, bridge;
    int roll_own;
    double roll, ising, windway_min, jet_phase, lip, ears, beard;
} NvFluePipe;
typedef struct {
    int form;                   // NV_PS_CONE, NV_PS_CYLINDER
    double at_hz, a_top, a_in, a_cyl;   // drawn at, the resonator's radii there (m)
    double length, tune_to, st_hilaire, tongue_tune, beat, tongue_scale;
    int tune_tongue, untuned;
} NvReedPipe;
typedef struct {
    double halve;               // semitones the scale halves over
    double harmonic_from;       // sounding Hz a harmonic length starts (0: none)
    double mouths_from;         // (flue) sounding Hz the mouths start (0: every pipe)
    int voice_lower;            // (flue) the voicer's treble cut-up (1 as fluepipe_sim's default)
    // (flue) a straight-line scale in place of the halving (the pipe's d then unread), the widest windways by
    // pitch, a chimney flute's first chimneyed pipe: NvFlueStop's
    double chimney_from, d_min;
    int n_line;
    double line_d[4], line_hz[4];
    int n_ww;
    double ww_hz[3], ww_m[3];
} NvRankScale;
void nv_ps_compose_flue(const NvFluePipe *pipe, const NvRankScale *rank, double pressure, NvFlueStop *out);
void nv_ps_compose_reed(const NvReedPipe *pipe, const NvRankScale *rank, double pressure, NvReedStop *out);
// ---- THE ORGAN BUILT IN ITS SEQUENCE (examples/organ_construct.py) ----
// STEP 1, THE PIPE: one pipe at sounding f0 on its chest's wind -- the voicer's bench. A
// narrow pipe (morph) is reached from ref's solution (a principal; null: solved cold).
typedef struct {
    int ok;                     // it speaks its fundamental
    double played_hz, level_db, db[32];     // the steady tone, harmonics dB re h1
    double radius;              // a flue's body, a reed's resonator (its top or its bore), m
    double mouth_w, cutup_h, flue_h, foot_p;   // (flue) at this key: the voicer's cut-up, the toe's pressure
    double closed;              // (reed) the share of each cycle the tongue lies shut
    double seconds;
} NvPipeVoice;
int nv_pb_voice_flue(const NvFluePipe *pipe, const NvRankScale *rank, double pressure, double f0,
                     const NvFlueStop *ref, NvPipeVoice *out);
int nv_pb_voice_reed(const NvReedPipe *pipe, const NvRankScale *rank, double pressure, double f0, NvPipeVoice *out);
// ---- the pieces, for the check against Python ----
// Z(f) of a chain of cylinders (L, a, loss each) from its driven end, the far
// end 0 open, 1 closed, 2 a chimney (end_l, end_a); out: n complex (re, im)
void nv_ps_impedance(const double *f, int n, const double *secs, int nsec, int end, double end_l, double end_a,
                     double *out);
// the flue's steady tone by harmonic balance at f0 (pressure <= 0: its own),
// started from guess (2*32 values, or null); out: played Hz, cost, level dB,
// db[32] re h1, sol[64] (the solution), L; returns nfev
int nv_ps_flue_steady(const NvFlueStop *s, double f0, double pressure, const double *guess, double *fr,
                      double *cost, double *lvl, double *db, double *sol, double *L);
// the reed's tone with its tongue tuned (reedpipe_sim.tuned_tone): played Hz,
// db[32], level dB, share of time shut; secs held
void nv_ps_reed_tone(const NvReedStop *s, double f0, double secs, double *fr, double *db, double *lvl,
                     double *closed);

void nv_ps_flue_speech(const NvFlueStop *s, double f0, double dt, double *rises, double *cycles, double *exp, double *fr);

// ---- a stop baked (organ_bake.simulate / wind_response / organ_levels.simulate) ----
typedef struct {
    int n_pts;
    double pts_hz[8], pts_g[8][32];     // the radiated harmonics (amplitude re h1) at the anchors
    double cycles, exp;                 // speech: the fundamental's build in periods, the uppers' lead
    int n_cyc;
    double cyc_hz[6], cyc_all[6], exp_all[6];   // ...key by key (written C2..C7 at the rank's pitch)
    double wind_a, wind_b;              // pitch ~ p^a, level ~ p^b about the voiced pressure
    double draw_at_unit, draw_exp;      // the draw m^3/s at 261.6 Hz, ~ (f/261.6)^e
    int n_lvl;
    double lvl_hz[8], lvl_db[8];        // the radiated level at written C1..C7 x ratio (simulator dB)
    double seconds;                     // how long it took
    int ok;                             // 0: did not sound anywhere
} NvBakedStop;

// speech: 0 none, 1 by the onset (principals), 2 by the modes (flutes,
// strings: the reference principal's speech scaled by mode time constants),
// 3 by the tongue (reeds). The reference (2) is ref + ref_cycles/ref_exp.
// progress (may be null) is called with 0..1; cancel (may be null) stops it.
int nv_ps_bake_flue(const NvFlueStop *s, double ratio, const double *anchors, int n_anch, int speech,
                    const NvFlueStop *ref, double ref_cycles, double ref_exp, NvBakedStop *out,
                    void (*progress)(void *, double), void *ctx, const volatile int *cancel);
// ...with the two references apart (morph's, the "modes" speech's)
int nv_ps_bake_flue2(const NvFlueStop *s, double ratio, const double *anchors, int n_anch, int speech,
                     const NvFlueStop *mref, const NvFlueStop *sref, double ref_cycles, double ref_exp,
                     NvBakedStop *out, void (*progress)(void *, double), void *ctx, const volatile int *cancel);
int nv_ps_bake_reed(const NvReedStop *s, double ratio, const double *anchors, int n_anch, NvBakedStop *out,
                    void (*progress)(void *, double), void *ctx, const volatile int *cancel);

// STEP 2, THE RANK: its place -- pitch over the unison, a celeste's detuning (its tuning,
// not its pipes), compass (written keys; 0, 0: C2-C7), speech (NV_PB_*) -- and the keys
// it is baked at: every written C over the compass and its top key, at the rank's pitch
enum { NV_PB_SPEECH_NONE = 0, NV_PB_SPEECH_ONSET = 1, NV_PB_SPEECH_MODES = 2, NV_PB_SPEECH_REED = 3 };
typedef struct {
    double ratio, detune_cents;
    int lo, hi;
    int speech;
} NvRankPlace;
int nv_pb_rank_anchors(const NvRankPlace *place, double *hz, int max);
// the rank baked (nv_ps_bake_flue/reed at its anchors); a "modes" flue's speech scaled from
// the reference principal's (ref, ref_cycles, ref_exp -- the base organ's), ref also the
// solution a narrow pipe is reached from
int nv_pb_bake_flue_rank(const NvFluePipe *pipe, const NvRankScale *rank, double pressure, const NvRankPlace *place,
                         const NvFlueStop *ref, double ref_cycles, double ref_exp, NvBakedStop *out,
                         void (*progress)(void *, double), void *ctx, const volatile int *cancel);
int nv_pb_bake_reed_rank(const NvReedPipe *pipe, const NvRankScale *rank, double pressure, const NvRankPlace *place,
                         NvBakedStop *out, void (*progress)(void *, double), void *ctx, const volatile int *cancel);
// THE RANK AT ITS LEVEL (organ_construct.level_rank): bare's tables (its pts, amplitude
// re h1) scaled to its simulated level at each anchor (bare's lvl, sorted by Hz), re its
// own at the written keys where its balance is held (keys, at ratio), with the voicer's
// regulation over it (reg_hz/reg_db, nreg 0: none); the anchors grown to fill gaps over
// an octave (to 8). out: bare with those tables; moved[8] (or null): dB each anchor moved.
// Returns the anchors, 0 when bare has no tables or no levels.
int nv_pb_level_rank(const NvBakedStop *bare, double ratio, const int *keys, int nkeys, const double *reg_hz,
                     const double *reg_db, int nreg, NvBakedStop *out, double *moved);

// a baked rank's table at sounding f, its anchors' blended as the engine blends them
// (organ_construct.blend); g[32]
void nv_pb_table_at(const NvBakedStop *t, double f, double *g);

// THE RANK'S BALANCE LEVEL (organ_construct.balance_level): its pipe's simulated level, mean
// power at written C3 C4 C5 at ratio, the voicer's toe open; *db. Returns 1, 0 where silent
int nv_pb_balance_flue(const NvFluePipe *pipe, const NvRankScale *rank, double pressure, double ratio,
                       const NvFlueStop *ref, double *db, const volatile int *cancel);
int nv_pb_balance_reed(const NvReedPipe *pipe, const NvRankScale *rank, double pressure, double ratio, double *db);

#ifdef __cplusplus
}
#endif
