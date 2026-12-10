// A SYNTH's NATURAL VOICE (Ben, 2026-12-01): the knobs of the acoustic
// instrument a synth patch imitates -- the same names its VOICE card has --
// each moving several of the synth's panel knobs (moog.PANEL's, NV_MK_*),
// from the patch's own positions. A natural knob x runs -1..+1 (some 0..+1),
// 0 the patch as it is. The models:
//   a saw is a bowed string (the slip-stick's force on the bridge is a
//   sawtooth): the strings' BOW, PLAYERS, SPREAD;
//   a square is a clarinet (a cylinder closed at the reed: odd modes): CANE,
//   HOLES, and BORE -- the pulse narrowed, the even harmonics in, as a cone's;
//   synth brass the brass' BUZZ, BELL, CUP; a synth bass the bass' PICK,
//   STRINGS, TONE.
// Each turns the way its acoustic card's does (nui/voice.h's words): BELL
// up a bigger bell, rounder; PICK up toward the neck, rounder; STRINGS up
// older, duller; CUP up deeper, darker.
// A patch with no natural model (sweeps, sci-fi pads, effects) opens on the
// panel. Knob units: moog.py -- CUTOFF 11.38 octaves over the knob (0.088 an
// octave), OSC 2 FREQ +-7 semitones about 0.5 (0.001 = 1.4 cents), the
// contour times knob_tau's law, EG AMOUNT bipolar about 0.5.
#pragma once
#include <cmath>
#include <cstring>
#include <map>
#include <string>

#include "nv.h"

namespace natural {

enum Kind {
    OFFSET,     // v0 + a x
    SCALE,      // about 0.5 (a bipolar knob's centre): 0.5 + (v0 - 0.5) a^x
    LEVEL,      // x > 0 toward 1, x < 0 toward 0, by |x| a (a in 0..1)
    TOWARD,     // x > 0 toward a, by x
};
struct Move {
    int knob;
    Kind kind;
    double a;
};
struct Knob {
    const char *name;           // (the VOICE card's word: piano_knobs.NAMES)
    double lo, hi;              // (x's range)
    int n;
    Move m[4];
};
struct Model {
    const char *name;           // (its key)
    const char *instrument;     // (the instrument it is modelled on, for the card's line)
    int n;
    Knob k[5];
};

static const Model MODELS[] = {
    {"strings", "violin", 3, {
        // BOW: pressure and speed -- the corner and the contour's reach up,
        // the brightening quicker (both envelopes' attacks shorter)
        {"bow", -1, 1, 4, {{NV_MK_CUTOFF, OFFSET, 0.088}, {NV_MK_EG_AMOUNT, OFFSET, 0.06},
                           {NV_MK_F_ATTACK, OFFSET, -0.08}, {NV_MK_A_ATTACK, OFFSET, -0.06}}},
        // PLAYERS: the second oscillator's level -- at -1 one player alone,
        // the first up a little as it goes (the section about as loud, as the
        // strings' card keeps it)
        {"players", -1, 1, 2, {{NV_MK_OSC2_LEVEL, LEVEL, 1.0}, {NV_MK_OSC1_LEVEL, OFFSET, -0.2}}},
        // SPREAD: the players' tuning apart, x3 at +1, a third at -1
        {"spread", -1, 1, 1, {{NV_MK_OSC2_FREQ, SCALE, 3.0}}},
    }},
    {"clarinet", "clarinet", 3, {
        // CANE: a harder reed, a brighter bite -- the contour's reach and a
        // little resonance
        {"cane", -1, 1, 2, {{NV_MK_EG_AMOUNT, OFFSET, 0.07}, {NV_MK_RESONANCE, OFFSET, 0.08}}},
        // HOLES: the tone holes' cutoff, where the bore stops reflecting --
        // the filter's corner, an octave either way
        {"holes", -1, 1, 1, {{NV_MK_CUTOFF, OFFSET, 0.088}}},
        // BORE: the cylinder opened toward a cone -- the square narrowed to a
        // pulse, the even harmonics in
        {"bore", 0, 1, 1, {{NV_MK_OSC1_WAVE, TOWARD, 0.86}}},
    }},
    {"brass", "trumpet", 3, {
        // BUZZ: the lips' -- the contour's reach (brass brightens as it is blown)
        {"buzz", -1, 1, 2, {{NV_MK_EG_AMOUNT, OFFSET, 0.08}, {NV_MK_F_SUSTAIN, OFFSET, 0.10}}},
        // BELL: its size -- bigger, fuller and rounder (the corner an octave
        // down, the edge off); smaller, thinner and more direct
        {"bell", -1, 1, 2, {{NV_MK_CUTOFF, OFFSET, -0.088}, {NV_MK_RESONANCE, OFFSET, -0.05}}},
        // CUP: a deeper cup, a softer, slower speech
        {"cup", -1, 1, 3, {{NV_MK_F_ATTACK, OFFSET, 0.10}, {NV_MK_A_ATTACK, OFFSET, 0.06},
                           {NV_MK_CUTOFF, OFFSET, -0.03}}},
    }},
    {"bass", "electric bass", 3, {
        // PICK: where it strikes -- up toward the neck, rounder (the contour's
        // reach down, the corner a little); down near the bridge, a brighter,
        // thinner snap
        {"pick", -1, 1, 2, {{NV_MK_EG_AMOUNT, OFFSET, -0.08}, {NV_MK_CUTOFF, OFFSET, -0.03}}},
        // STRINGS: their age -- duller and shorter as they age (+1 old)
        {"strings", -1, 1, 3, {{NV_MK_CUTOFF, OFFSET, -0.05}, {NV_MK_F_DECAY, OFFSET, -0.05},
                               {NV_MK_EG_AMOUNT, OFFSET, -0.04}}},
        // TONE: the bass' tone control -- the corner
        {"tone", -1, 1, 1, {{NV_MK_CUTOFF, OFFSET, 0.07}}},
    }},
    // AN ORGAN PIPE (GS 16.29 "Digi Church"; Ben 2026-12-09: "a pipe builder synth"): the voicer's
    // bench -- the pipe's SCALE, MOUTH and WINDWAY (the BUILDER's pipe's, x = -1..+1 over its range from
    // the pipe as built; its CUT-UP and PRESSURE are not knobs -- Ben 2026-12-09: on the carried jet the
    // pipe's toe and cut are the voicer's, and the two moved its level alone, tone under 1.4 dB, speech
    // under a tenth). NO MOVES: at each turn the pipe is SIMULATED
    // (nv_uorgan_rank_voice) and the panel FITTED to it, least squares (hostsession.cpp's
    // pipe_synth_fit: the two oscillators' waves and mix, the ladder's corner and its key tracking
    // to the pipe's harmonics across the keyboard; the attack its speech, the contour its chiff)
    {"pipe", "organ pipe", 3, {
        {"pipe_scale", -1, 1, 0, {}}, {"pipe_mouth", -1, 1, 0, {}}, {"pipe_windway", -1, 1, 0, {}},
    }},
};
static const int NMODELS = sizeof(MODELS) / sizeof(MODELS[0]);
static const int PIPE = 4;                  // (the pipe's model: fitted, not moved)
static const int PIPE_PROG = 16, PIPE_VAR = 29;

// the model a GM program plays as (its variations alike), -1 none: the panel
inline int model_of(int prog)
{
    switch (prog) {
    case 50: case 51: case 81: case 92:
        return 0;
    case 80:
        return 1;
    case 62: case 63:
        return 2;
    case 38: case 39:
        return 3;
    default:
        return -1;
    }
}

// ...and a variation's own model (the pipe's: GS 16.29 among the drawbar organs)
inline int model_of(int prog, int var)
{
    return prog == PIPE_PROG && (var & 4095) == PIPE_VAR ? PIPE : model_of(prog);
}

inline int knob_index(const Model &M, const std::string &name)
{
    for (int i = 0; i < M.n; i++)
        if (name == M.k[i].name)
            return i;
    return -1;
}

inline double clip01(double v) { return v < 0.0 ? 0.0 : v > 1.0 ? 1.0 : v; }

// the panel under the natural knobs xs (by name): from the patch's own pn0
// into pn, each move in order (two knobs on one synth knob add); touched[k]
// set where any natural knob reaches synth knob k
inline void apply(const Model &M, const std::map<std::string, double> &xs, const double *pn0, double *pn,
                  bool *touched)
{
    for (int k = 0; k < NV_MK_N; k++) {
        pn[k] = pn0[k];
        touched[k] = false;
    }
    for (int i = 0; i < M.n; i++) {
        const Knob &K = M.k[i];
        for (int j = 0; j < K.n; j++)
            touched[K.m[j].knob] = true;
        auto it = xs.find(K.name);
        if (it == xs.end())
            continue;
        const double x = std::fmax(K.lo, std::fmin(K.hi, it->second));
        if (x == 0.0)
            continue;
        for (int j = 0; j < K.n; j++) {
            const Move &m = K.m[j];
            double &v = pn[m.knob];
            switch (m.kind) {
            case OFFSET:
                v = v + m.a * x;
                break;
            case SCALE:
                v = 0.5 + (v - 0.5) * std::pow(m.a, x);
                break;
            case LEVEL:
                v = x > 0 ? v + (1.0 - v) * x * m.a : v + v * x * m.a;
                break;
            case TOWARD:
                v = v + (m.a - v) * std::fmax(0.0, x);
                break;
            }
            v = clip01(v);
        }
    }
}

}   // namespace natural
