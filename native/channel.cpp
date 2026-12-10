// channel.cpp -- the native engine's CHANNELS: a file's controller events
// and notes in, the questions a note asks of its channel answered.
//
// blockrender's channel passes for the pedals and the note list, as the
// note loop reads them:
//
//   damper pedal (CC64)   _prep_damper_pedal: its down/up spans (64 the
//                         switch point), and, where the channel ever stands
//                         between 0 and 127, its values (half-pedalling)
//   sostenuto (CC66)      _prep_sostenuto_soft: the keys down when it went
//                         down, held to its rise
//   soft pedal (CC67)     ...in at a note's onset or not
//   all sound off         _prep_sound_off: CC120, 126, 127
//   the next strike       _next_same: when this key is struck again
//
// and _note_pedal's arithmetic on them: a note's end once the pedals have
// had their say (Song::note_off). The half-pedal's contact law is damper.py's
// (band, contact). Events keep the file's order within a tick (in_order: a
// stable sort on the time alone).

#include <algorithm>
#include <cstdio>
#include <array>
#include <cmath>
#include <cstdlib>
#include <cstring>
#include <strings.h>
#include <map>
#include <mutex>
#include <set>
#include <string>
#include <tuple>
#include <utility>
#include <vector>

#include "pycompat.h"          // a stroke train's random.Random, sum()

namespace nv {

static double pymin(double a, double b) { return b < a ? b : a; }
static double pymax(double a, double b) { return b > a ? b : a; }

// damper.py
namespace damper {
const double BAND_TREBLE[2] = {24.0, 88.0};
const double BAND_BASS[2] = {40.0, 104.0};
const int LOW_KEY = 21;

static void band(int key, int top, double *lo, double *hi)
{
    double x = pymin(pymax((key - LOW_KEY) / (double)(top - LOW_KEY > 1 ? top - LOW_KEY : 1), 0.0), 1.0);
    *lo = BAND_BASS[0] + (BAND_TREBLE[0] - BAND_BASS[0]) * x;
    *hi = BAND_BASS[1] + (BAND_TREBLE[1] - BAND_BASS[1]) * x;
}

static double contact(int p, int key, int top)
{
    if (key >= top)
        return 0.0;
    double lo, hi;
    band(key, top, &lo, &hi);
    double x = pymin(pymax(((double)p - lo) / (hi - lo), 0.0), 1.0);
    return 1.0 - x * x * (3.0 - 2.0 * x);
}
}  // namespace damper

struct CC {
    double t;
    int cc, v;
};

typedef std::pair<double, double> Span;

// One channel's controllers, as the note loop asks of them.
struct Channel {
    std::vector<CC> ccs;                // in the file's order, then in_order
    std::vector<Span> ped, sost, soft;  // CC64, 66, 67 down/up spans
    std::vector<double> pv_t;           // a half-pedalled channel's CC64 times...
    std::vector<int> pv_v;              // ...and values (empty: a switch)
    std::vector<double> soff;           // all sound off, sorted

    std::vector<Span> spans(int cc, double total) const
    {
        std::vector<Span> segs;
        bool down = false;
        double dn = 0.0;
        for (const CC &e : ccs) {
            if (e.cc != cc)
                continue;
            if (e.v >= 64 && !down) {
                down = true;
                dn = e.t;
            } else if (e.v < 64 && down) {
                segs.push_back(Span(dn, e.t));
                down = false;
            }
        }
        if (down)
            segs.push_back(Span(dn, total));
        return segs;
    }

    void finish(double total)
    {
        std::stable_sort(ccs.begin(), ccs.end(), [](const CC &a, const CC &b) { return a.t < b.t; });
        ped = spans(64, total);
        sost = spans(66, total);
        soft = spans(67, total);
        bool half = false;
        for (const CC &e : ccs)
            if (e.cc == 64) {
                pv_t.push_back(e.t);
                pv_v.push_back(e.v);
                if (e.v > 0 && e.v < 127)
                    half = true;
            }
        if (!half) {
            pv_t.clear();
            pv_v.clear();
        }
        for (const CC &e : ccs)     // sorted() of the file-order times: the same set
            if (e.cc == 120 || e.cc == 126 || e.cc == 127)
                soff.push_back(e.t);
        std::sort(soff.begin(), soff.end());
    }

    // _damper_falls: when the damper lands for a key released at t
    double damper_falls(double t) const
    {
        // bisect_right(segs, (t, 1e18)) - 1: the last span starting at or before t
        int i = (int)(std::upper_bound(ped.begin(), ped.end(), Span(t, 1e18)) - ped.begin()) - 1;
        if (i >= 0 && ped[i].first <= t && t < ped[i].second)
            return ped[i].second;
        return t;
    }

    // _damper_lands: (when this key's damper lands, released at t; whether
    // the pedal stood in its band on the way)
    double damper_lands(double t, int key, int top, double total, bool *in_band) const
    {
        *in_band = false;
        int i = (int)(std::upper_bound(pv_t.begin(), pv_t.end(), t) - pv_t.begin()) - 1;
        double tt = t;
        int v = i >= 0 ? pv_v[i] : 0;
        for (int j = i;; j++) {
            if (j > i) {
                if (j >= (int)pv_t.size())
                    break;
                tt = pv_t[j];
                v = pv_v[j];
            }
            double k = damper::contact(v, key, top);
            if (k >= 1.0)
                return tt;
            if (k > 0.0)
                *in_band = true;
        }
        return pymax(total, t);
    }

    bool soft_at(double t) const
    {
        for (const Span &s : soft)
            if (s.first <= t && t < s.second)
                return true;
        return false;
    }

    // _sound_off: the first all-sound-off strictly after t (has: one exists)
    double sound_off(double t, bool *has) const
    {
        auto it = std::upper_bound(soff.begin(), soff.end(), t);
        *has = it != soff.end();
        return *has ? *it : 0.0;
    }
};

struct NoteKey {
    long long ch;
    int note;
    double on;
    bool operator<(const NoteKey &o) const
    {
        if (ch != o.ch)
            return ch < o.ch;
        if (note != o.note)
            return note < o.note;
        return on < o.on;
    }
};

// K's region of the maps' own drum sets (a drum program 128 + j's keys): the
// export's, after the variations (nv_song_mapk_base)
static int g_k_mapk = 0;

struct Ev {
    long long ch;
    int note;
    double on, off;
    int vel;
    double v7, v11, pan, trim;          // the channel's CC7, CC11, CC10 at its onset; its program's trim
    int prog, drum;                     // its program, and whether a drum set's
    double ratio = 1.0;                 // a stroke's pitch (stroke_pitch: a bell tree's bar)
    int inner = 0;                      // a ridge after a scrape's first (inner_ridge: it chokes nothing)
    // a throat's pulse (stroke_tilt, stroke_mouth, stroke_morph): NaN, none
    double tilt = NAN, mouth = NAN, morph = NAN;
    int stroked = 0;                    // one of a gesture's strokes (_prep_strokes' _stroked)
    int mcut = 0, mslur = 0;            // mono mode's: cut by the next, arrived by a slur
    int cut_of = -1;                    // a cut's flick: the written note it opens (_CUT_OF), -1 none
    // a valved gliss's step (_GLISS): its level, the smear, the step it
    // arrives from (-1 none) and the step's time; gl 0 not one
    int gl = 0, gl_prev = -1;
    double gl_lv = 1.0, gl_sm = 0.0, gl_dt = 0.0;
    int slot = -1;                      // its variation's slot (bank select: K[NV_K_VAR + 128 x slot + key]), -1 none
    int kover = -1;                     // its class's own index in K (a drone's: _DRONE_PC), -1 none
    int cab = 0;                        // its cabinet (a file's CC83, patch_map.CAB_CHOICES): nv_song_cab_resolve's
    // A USER DRUM SET's key (user_drum): its source's kit index (128 set +
    // key, -1 none) and its own settings, as dst's (a bit a parameter: 0
    // pitch, 1 level, 2 pan, 6 rx note on), the file's edits over them
    int uq = -1, umask = 0;
    int uv[9] = {0};
    // its class's index in K: a drum set's key, a variation's, a program's
    int kidx() const
    {
        return kover >= 0 ? kover : drum ? (prog < 128 ? NV_K_DRUMS + 128 * prog : g_k_mapk + 128 * (prog - 128)) + note
                                         : slot >= 0 ? NV_K_VAR + 128 * slot + note : 128 * prog + note;
    }
    // ...and the TONE it is on its part (_TONE_SEGS' key: the program, or
    // the variation -- a layered one's each layer -- as its own; and through
    // a cabinet or a pickup its voice offers, that variant as its own, as
    // blockrender's VariationProgram key has it: nv_song_cab_resolve's code)
    int tone() const
    {
        return (slot >= 0 ? 1024 + slot : prog) + (drum ? 0 : cab << 16);
    }
};

// A file's channels and notes.
struct Song {
    std::map<long long, Channel> ch;
    std::vector<Ev> notes;
    // BANK SELECT (nv_song_vars): each entry's layers (slot, semitones,
    // lowest and highest velocity) and trim; GS's table [map][program][msb],
    // GM 2's [program][lsb] -- entry 0 the capital tone
    std::vector<std::vector<std::array<int, 4>>> vls;
    std::vector<double> vtrim;
    std::vector<int> vgs, vgm2;
    // ...and each layer's gain, a part's VOICE knobs (NV_VK_LAYER1 ...: a
    // live template's, nv_song_layer_gains): 0 the layer off
    double lgain[NV_VK_NLAYER] = {1.0, 1.0, 1.0, 1.0};
    // each channel's keys as the file wrote them (_prep_choir_parts reads
    // the notes before a layered variation or a stroke expands them)
    std::map<long long, std::vector<int>> wkeys;
    // the last note's bank (the reader's bsel): its variation's slot -- a
    // LAYERED one (patch_map.LAYERED) the note again for each layer, at its
    // semitones, where the key is on the keyboard and the velocity in its
    // range (_prep_strokes, before anything else sees the note); 0 refused
    // (no table), 1 played
    int bank(int bsel)
    {
        // (its cabinet first, the file's CC83 over bit 16: its voice's once K
        // is known, nv_song_cab_resolve -- whatever the bank, and with no
        // tables at all: a live template's capital through a cabinet)
        // ...and its PICKUP, the file's CC85 over bit 20: the variant code
        // (nv_variant's) the cabinet in its low 4 bits, the pickup over them
        const int cab = ((bsel >> 16) & 15) | (((bsel >> 20) & 7) << 4);
        bsel &= 0xFFFF;
        if (!notes.empty() && !notes.back().drum)
            notes.back().cab = cab;
        if (!bsel)
            return 1;
        if (vgs.empty())
            return 0;
        Ev e = notes.back();
        if (e.prog < 0 || e.prog > 127)
            return 1;
        int en = !bsel ? 0 : bsel <= 640 ? vgs[((size_t)((bsel - 1) / 128) * 128 + e.prog) * 128 + (bsel - 1) % 128]
                                         : vgm2[(size_t)e.prog * 128 + (bsel - 641)];
        if (en <= 0) {                      // (a variation not built: the capital, as a Sound Canvas)
            notes.back().cab = cab;         // (...its cabinet, the file's CC83: its voice's, once K is known)
            return 1;
        }
        notes.pop_back();
        for (size_t li = 0; li < vls[en].size(); li++) {
            const auto &l = vls[en][li];
            int k = e.note + l[1];
            const double g = li < NV_VK_NLAYER ? lgain[li] : 1.0;
            if (k < 0 || k > 127 || e.vel < l[2] || e.vel > l[3] || g <= 0.0)
                continue;
            Ev x = e;
            x.note = k;
            x.slot = l[0];
            x.cab = cab;                    // (its cabinet: nv_song_cab_resolve's, once K is known)
            x.trim = g == 1.0 ? vtrim[en] : vtrim[en] * g;
            notes.push_back(x);
        }
        return 1;
    }
    std::map<NoteKey, double> next_same, sost_held;
    std::map<long long, int> vbase;     // each channel's median velocity (_vbase)
    std::map<long long, int> parts;     // a sung part's voice part, by its track's name (nv_voice_body)
    // the rows of each played note that is a gesture's stroke (nv_prepare's:
    // blockrender's stroke_rows), [first, end)
    std::vector<std::pair<long long, long long>> stroke_rows;
    // a reed organ's notes struck with its Tremolo stop drawn (by note), and
    // their rows (_HT_ROWS, nv_prepare's)
    mutable std::vector<char> htrem_note;
    mutable std::vector<std::array<double, 2>> htrem_cfg;      // (each note's: its stop's rate and depth)
    std::vector<std::pair<long long, long long>> htrem_rows;
    std::vector<std::array<double, 2>> htrem_rows_cfg;
    // the rotating speakers (_LESLIE_CH): each channel as its first Leslie
    // note came, and how it starts (1 chorale, 2 tremolo)
    std::vector<std::pair<long long, int>> leslie;
    // a voice's tremolos (_TREM_CH, an ordinary voice's): each channel's
    // (rate, depth, stereo, scatter), the first note's to set one
    std::vector<std::pair<long long, std::vector<double>>> trems;
    // the speaker cabinets (_CAB_CH): each channel's, its first note's to have one
    std::vector<std::pair<long long, const NoteClass *>> cabs;
    std::vector<std::pair<long long, int>> clavs;      // (_CLAV_CH: a Clavinet's channel, its rockers)
    // the valve amplifiers (_AMP_CH): each channel as its first amplified
    // note came, its voice's drive, and whether it is on a rotor
    std::vector<std::pair<long long, std::pair<double, int>>> amp;
    std::vector<std::pair<double, double>> amp_cfg;     // (its reference peak, 0 none; its imbalance)
    std::vector<double> amp_lv0;    // ...its insertion effect's level when it came (_AMP_LV0), 1 none
    // ...its reference following that level (tubeamp.segment's 'steps'): base, starts, levels
    std::map<int, std::pair<double, std::pair<std::vector<double>, std::vector<double>>>> amp_steps;
    // A FILE'S INSERTION EFFECT (nvrender's chains): the chains (NV_FXN each),
    // each note's chain (-1 none, -2 on the effect with none), each note
    // first through a chain on its mix channel, the cabinets, and each mix
    // channel's level steps (starts in samples, levels)
    std::vector<double> fx;
    std::vector<int> note_fx;
    std::vector<unsigned char> fx_first;
    const NoteClass *fx_cab[2] = {nullptr, nullptr};
    const double *fx_place = nullptr, *fx_pans = nullptr;
    std::map<long long, std::pair<std::vector<double>, std::vector<double>>> fx_steps;
    // ...and of each note's bellows push (blockrender's push_rows), [first, end)
    std::vector<std::pair<long long, long long>> push_rows;
    // ...and of each jack's key-up click (blockrender's rel_jacks): first, end, rank, offset (s)
    std::vector<double> rel_jacks;
    // ...and each note's key-up rows, [first, end) (blockrender's rel_rows)
    std::vector<long long> rel_rows;
    // ...and its grains' (_GRAIN_ROWS: live keeps their own onsets), [first, end)
    std::vector<long long> grain_rows;
    double total = 0.0;
    // ITS TUNING: the file's table, a channel's MIDI Tuning Standard tables
    // from their times (_MTS_TL), its fixed bend (_BTUN) and octave tuning (_OTUN)
    std::vector<double> freq = std::vector<double>(128, 0.0);
    std::map<long long, std::vector<std::pair<double, std::vector<double>>>> mts;
    std::map<long long, double> btun;
    std::map<long long, std::vector<double>> otun;
    std::map<long long, int> fader;     // channels whose fader is a row (_LROW): their volume 1
    // THE DRUM SETS (percussion_for_note at kit_for_program): each drum
    // program's key, its pitch (0: no drum the engine knows) and its seat
    std::vector<double> kit_f0, kit_seat;
    // ...and its EXCLUSIVE CLASSES (percussion_map.choke_group): each drum
    // program's key, the keys a strike on it stops (bits, two words), and
    // from them (finish) each drum channel's key's later strikes that stop
    // it (_prep_exclusive_classes' choke_at)
    std::vector<unsigned long long> kit_choke;
    std::map<std::pair<long long, int>, std::vector<double>> choke_at;
    // GS's ASSIGN MODE SINGLE (parse's single): each key's onsets struck under
    // it, in time order -- an earlier note of the key is cut at the first
    std::map<std::pair<long long, int>, std::vector<double>> single_at;
    // ITS SLURS: _legato_ticks' (channel, key, k), and from them (finish)
    // each note's -- slurred, and a slur leaving it (_prep_slur_out)
    std::set<std::tuple<long long, int, int>> legato;
    std::vector<char> slurred, slur_out;
    // ITS SOUND CONTROLS (sndev, and gmon's resets: ch -1, cc -1), in the
    // file's order
    struct Snd {
        long long ch;
        double t;
        int cc, v;
    };
    std::vector<Snd> snd;
    std::vector<long long> mix;     // each note's mix channel (nv_song_mix), made at the first ask
    // A MESSENGER-MODE CHANNEL's KNOBS (CC86: the reader's msgr), in message
    // order: (channel, t, NV_MK_* knob or -1 back to its own, value)
    struct Msgr {
        long long ch;
        double t;
        int knob;
        double v;
    };
    std::vector<Msgr> msgr;
    // ITS MOOGS' ROWS (_MOOG_FT, _MOOG_KN, _MOOG_KROW): each layer of each
    // Moog note its filter row, in the notes' order; the knob rows, one a
    // channel and panel (a row's slot 9 its index)
    std::vector<std::array<double, 30>> mft;
    std::vector<std::array<double, 9>> mkn;
    std::map<std::pair<long long, std::array<double, 9>>, int> mkrow;
    // ...and each filter row's panel, onset, release and end (its pitch and
    // shape rows: moog.pitch_rows, shape_rows)
    std::vector<const MoogLayer *> mlay;
    std::vector<std::array<double, 3>> mspan;
    // ...and THE MF-104M's notes (_MF104): each layer's rows and its panel
    struct Mf {
        long long r0, r1;
        const MoogLayer *L;
    };
    std::vector<Mf> mf104;
    // ...and a REPEAT's own filter row (_prep_delays' _mf_dup): a note whose
    // pitch or shape rows move (FT slot 12's flags 1 | 14) has each repeat D
    // samples late read a copy of its row, its pitch and shape rows D / GRID
    // grid points later -- one a (row, D), appended: row -> (its parent, the
    // pitch rows' offset, the shape rows')
    std::map<int, std::array<long long, 3>> mdup;
    std::map<std::pair<int, long long>, int> mdupk;
    // ...and a channel whose cutoff or resonance moves (_kn_moves): one knob
    // row a channel, class and layer, its knobs at each of the channel's
    // sound controls (_MOOG_KVAR: grid point, knob row)
    std::map<std::tuple<long long, const void *, int>, int> mkmove;
    std::map<int, std::vector<std::pair<long long, std::array<double, 9>>>> mkvar;

    // WHAT A PLAY APPENDS (nv_play), as it stood before the first: a play
    // again (register.cpp's, a bigger row store) rewinds to it
    struct PlayMark {
        bool set = false;
        size_t push, jacks, rel, grain, mft, mkn, mlay, mspan, mf;
        std::map<std::pair<long long, std::array<double, 9>>, int> mkrow;
        std::map<std::tuple<long long, const void *, int>, int> mkmove;
        std::map<int, std::vector<std::pair<long long, std::array<double, 9>>>> mkvar;
    } pmark;
    void play_mark()
    {
        PlayMark &m = pmark;
        if (!m.set) {
            m.set = true;
            m.push = push_rows.size(); m.jacks = rel_jacks.size(); m.rel = rel_rows.size();
            m.grain = grain_rows.size(); m.mft = mft.size(); m.mkn = mkn.size(); m.mlay = mlay.size();
            m.mspan = mspan.size(); m.mf = mf104.size();
            m.mkrow = mkrow; m.mkmove = mkmove; m.mkvar = mkvar;
            return;
        }
        push_rows.resize(m.push); rel_jacks.resize(m.jacks); rel_rows.resize(m.rel);
        grain_rows.resize(m.grain); mft.resize(m.mft); mkn.resize(m.mkn); mlay.resize(m.mlay);
        mspan.resize(m.mspan); mf104.resize(m.mf);
        mkrow = m.mkrow; mkmove = m.mkmove; mkvar = m.mkvar;
        for (auto it = mdup.begin(); it != mdup.end();)     // (a repeat's rows: past the mark, gone)
            it = it->first >= (int)m.mft ? mdup.erase(it) : std::next(it);
        for (auto it = mdupk.begin(); it != mdupk.end();)
            it = it->second >= (int)m.mft ? mdupk.erase(it) : std::next(it);
    }
    // ITS GLIDES (_prep_glide_sources, from finish): each note's source key, -1 none
    std::vector<int> glide_src;

    // ITS REGISTERED ORGANS (_prep_organ_rows: one a channel and family): the
    // organ's table, its ranks' gate rows from g0 and its swell row, its
    // stop word's events -- each rank's (time, target) and the swell's --
    // and each rank's wind row (_prep_wind_rows; -1 none)
    struct Organ {
        long long ch;
        const OrganSpec *spec;
        int g0, cr;
        std::vector<std::vector<std::pair<double, double>>> rank_ev;
        std::vector<std::pair<double, double>> swell_ev;
        std::vector<int> wrow;
        std::vector<int> wband;     // (a boxed rank's rows: one an octave band from wrow, organ_box_band)
        std::vector<std::pair<double, double>> box_ev[NV_MAX_BOX];     // (each swell box's pedal, as swell_ev)
        std::vector<float> box[NV_MAX_BOX];     // (each box's pedal travel a block, the kernel's row left open)
        double box_sr = 0.0;
        int box_blk = 0;
    };
    std::vector<Organ> organs;
    int n_grows = 0;
    // THE ORGAN CONSOLE's PIPE-KEY NOTES (nvrender's console pass; blockrender's
    // _prep_console_rows): each by (home channel, pipe key, onset) -- its
    // holders (each its pipe's rank, the route's stop and coupler tab, -1
    // none, its key's span); then each rank's gate row (-1 unheld: skipped),
    // whether that row is its own to fill (the largest of its holders'), and
    // its events (rank_speak_sec's: _route_events)
    struct ConHold {
        int prank, stop, tab;
        double h0, h1;
    };
    struct ConNote {
        long long home;
        int pkey;
        double on, off;
        std::vector<ConHold> h;
        int org = -1;
        std::vector<int> gr;
        std::vector<char> fill, has_ev;
        std::vector<std::vector<std::pair<double, double>>> ev;
    };
    std::vector<ConNote> cons;
    std::map<NoteKey, size_t> con_of;
    const ConNote *con_find(long long ch, int note, double on) const
    {
        auto it = con_of.find(NoteKey{ch, note, on});
        return it == con_of.end() ? nullptr : &cons[it->second];
    }
    // A HARMONIUM'S WIND (_prep_harmonium_wind): each channel's halves'
    // pressures at the block edges ((nblk + 1) x 2, Pa), what its notes read
    std::map<long long, std::vector<double>> hedge;
    long hw_nblk = 0;
    int hw_blk = 0;
    double hw_sr = 0.0;

    // registration_blocks' events for an organ on channel ch: its stop word
    // (and the crescendo, and the swell) from the channel's controllers, a
    // program change to another of its tones recalling that tone's default
    // (recalls: the notes' programs, prog_organ[program] their organ)
    void organ_add(long long ch, const OrganSpec *spec, const OrganSpec *const *prog_organ)
    {
        Organ o;
        o.ch = ch;
        o.spec = spec;
        o.g0 = n_grows;
        o.cr = (int)organs.size();
        n_grows += spec->n_rank;
        int nr = spec->n_rank;
        o.rank_ev.assign(nr, {});
        o.wrow.assign(nr, -1);
        o.wband.assign(nr, 0);
        // the recalls: the channel's notes by onset, a tone of this family whose default differs
        std::vector<int> idx;
        for (size_t i = 0; i < notes.size(); i++)
            if (notes[i].ch == ch)
                idx.push_back((int)i);
        std::stable_sort(idx.begin(), idx.end(), [&](int a, int b) { return notes[a].on < notes[b].on; });
        std::vector<std::pair<double, long long>> recalls;
        long long ds = spec->default_stops;
        for (int i : idx) {
            const Ev &e = notes[i];
            // (voice_classes' first of this family: a layer's organ too)
            const OrganSpec *q = porg(e);
            if (e.slot >= 0 && e.slot < (int)slot_orgs.size())
                for (const OrganSpec *c : slot_orgs[e.slot])
                    if (c->family == spec->family) {
                        q = c;
                        break;
                    }
            if (q && q->family == spec->family) {
                if (q->default_stops != ds) {
                    recalls.push_back(std::make_pair(e.on - 1e-4, q->default_stops));
                    ds = q->default_stops;
                }
            }
        }
        int nw = spec->n_wccs;
        int wb[NV_MAX_WCC];
        for (int i = 0; i < nw; i++)
            wb[i] = (spec->default_stops >> (7 * i)) & 0x7F;
        double cres = 0.0, vol = 1.0, boxv[NV_MAX_BOX] = {1.0, 1.0, 1.0};
        int cpl = spec->cpl_default;                // (the coupler switches: COUPLER_CC's bits)
        auto emit = [&](double t) {
            long long mask = 0;
            for (int i = 0; i < nw; i++)
                mask |= (long long)wb[i] << (7 * i);
            int nd = (int)(cres * spec->n_order + 1e-9);
            bool base[NV_MAX_RANK];
            for (int ri = 0; ri < nr; ri++) {
                bool drawn = false;
                for (int q = 0; q < nd && q < spec->n_order; q++)
                    if (spec->order[q] == ri)
                        drawn = true;
                base[ri] = ((mask >> ri) & 1) || drawn;
            }
            // (a harmonium's GRAND-JEU, tonelib.grand_jeu_on: its full stops sound)
            if (spec->gj_rank >= 0 && base[spec->gj_rank])
                for (int ri = 0; ri < nr; ri++)
                    if ((spec->gj_mask >> ri) & 1)
                        base[ri] = true;
            for (int q = 0; q < spec->n_bring; q++)     // (a stop's ranks with no tab: stop_brings)
                if (spec->bring_rank[q] < nr && base[spec->bring_rank[q]])
                    for (int ri = 0; ri < nr; ri++)
                        if ((spec->bring_mask[q] >> ri) & 1)
                            base[ri] = true;
            // (THE COUPLER SWITCHES, tonelib.coupled_on: a copy sounds with its tab
            //  and its switch, a coupled tab not under its manual's 8' Off)
            for (int ri = 0; ri < nr; ri++) {
                bool on = base[ri];
                if (spec->has_cpl && spec->cpl_tab[ri] >= 0)
                    on = base[spec->cpl_tab[ri]] && (((cpl >> spec->cpl_bit[ri]) & 1) != 0) == (spec->cpl_want[ri] != 0);
                o.rank_ev[ri].push_back(std::make_pair(t, on ? 1.0 : 0.0));
            }
            // (a LEVEL STOP drawn raises the ranks it names: tonelib.level_gain, its
            //  groups' loudest summed in the order they first come)
            if (spec->n_lvl)
                for (int ri = 0; ri < nr; ri++) {
                    double &tg = o.rank_ev[ri].back().second;
                    if (tg == 0.0)
                        continue;
                    int gid[8];
                    double gmax[8];
                    int ng = 0;
                    for (int q = 0; q < spec->n_lvl; q++) {
                        if (!(spec->lvl_mask[q] >> ri & 1) || o.rank_ev[spec->lvl_rank[q]].back().second == 0.0)
                            continue;
                        int k = 0;
                        while (k < ng && gid[k] != spec->lvl_group[q])
                            k++;
                        if (k == ng) {
                            gid[ng] = spec->lvl_group[q];
                            gmax[ng++] = 0.0;
                        }
                        gmax[k] = pymax(gmax[k], spec->lvl_db[q][ri]);
                    }
                    double d = 0.0;
                    for (int k = 0; k < ng; k++)
                        d += gmax[k];
                    if (d != 0.0)
                        tg = pow(10.0, d / 20.0);
                }
            o.swell_ev.push_back(std::make_pair(t, vol));
            for (int b = 0; b < spec->n_box && b < NV_MAX_BOX; b++)
                o.box_ev[b].push_back(std::make_pair(t, boxv[b]));
        };
        emit(0.0);
        struct Ce {
            double t;
            int cc;
            long long v;        // (a CC's value, or a recall's whole stop word: past 31 ranks)
        };
        std::vector<Ce> ev;
        const Channel *C = get(ch);
        if (C)
            for (const CC &e : C->ccs)
                ev.push_back(Ce{e.t, e.cc, e.v});
        for (auto &r : recalls)
            ev.push_back(Ce{r.first, -1, r.second});
        if (!recalls.empty())
            std::stable_sort(ev.begin(), ev.end(), [](const Ce &a, const Ce &b) { return a.t < b.t; });
        for (const Ce &e : ev) {
            int wi = -1;
            for (int i = 0; i < nw; i++)
                if (spec->wccs[i] == e.cc) {
                    wi = i;
                    break;
                }
            if (e.cc == -1) {
                for (int i = 0; i < nw; i++)
                    wb[i] = (e.v >> (7 * i)) & 0x7F;
            } else if (wi >= 0)
                wb[wi] = e.v;
            else if (e.cc == 87 && spec->has_cpl)      // (tonelib.COUPLER_CC)
                cpl = e.v;
            else if (nv_obox_cc(spec, (int)e.cc) >= 0) {   // (a swell box's pedal; CC7 the swell's too)
                boxv[nv_obox_cc(spec, (int)e.cc)] = e.v / 127.0;
                if (e.cc == 7 && spec->swells)
                    vol = e.v / 127.0;
            } else if (e.cc == 4)
                cres = e.v / 127.0;
            else if (e.cc == 7 && spec->swells)
                vol = e.v / 127.0;
            else
                continue;
            emit(e.t);
        }
        organs.push_back(std::move(o));
    }

    const OrganSpec *prog_organ[128] = {nullptr};
    std::vector<const OrganSpec *> slot_organ;      // each variation slot's organ (its tone's class's), NULL none
    // ...and every organ its tone brings (voice_classes: its class's, each layer's), for the recalls
    std::vector<std::vector<const OrganSpec *>> slot_orgs;

    // the organ of note e's PROGRAM CLASS (property_class_for_program: a
    // variation's its own), NULL none
    const OrganSpec *porg(const Ev &e) const
    {
        if (e.drum || e.prog < 0 || e.prog > 127)
            return nullptr;
        if (e.slot >= 0)
            return e.slot < (int)slot_organ.size() ? slot_organ[e.slot] : nullptr;
        return prog_organ[e.prog];
    }

    // onepole_blocks: events (the first the default) at the nblk block centres
    static void onepole(const std::vector<std::pair<double, double>> &ev, long nblk, int blk, double sr, double tau,
                        float *out)
    {
        double v = ev[0].second;
        long b = 0;
        for (size_t k = 0; k < ev.size(); k++) {
            double t0 = k == 0 ? 0.0 : ev[k].first, target = ev[k].second;
            double t1 = k + 1 < ev.size() ? ev[k + 1].first : 1e18;
            for (long q = 0; q < nblk; q++) {
                double bc = ((double)q + 0.5) * blk / sr;
                if (bc >= t0 && bc < t1)
                    out[q] = (float)(target + (v - target) * exp(-(bc - t0) / tau));
            }
            if (t1 < 1e17)
                v = target + (v - target) * exp(-(t1 - t0) / tau);
            (void)b;
        }
    }

    // the wind rows' places (_prep_chest_wind, _prep_wind_rows): each
    // channel's first organ, a pipe organ's, with its shared wind or its
    // Tremulant drawn: a row a family of its ranks, from row0; the count
    int organ_wind_rows(int row0)
    {
        int r = row0;
        std::set<long long> seen;
        for (Organ &o : organs) {
            if (seen.count(o.ch))
                continue;
            seen.insert(o.ch);
            const OrganSpec *sp = o.spec;
            if (sp->hwind) {                // (a harmonium's: a row a (half, stop), _prep_harmonium_wind)
                std::vector<std::pair<int, int>> keys;
                std::vector<int> krow;
                for (int ri = 0; ri < sp->n_rank; ri++) {
                    if (sp->rank[ri].n_ratio == 0)
                        continue;
                    std::pair<int, int> k(sp->rank_half[ri], sp->rank_hpipe[ri]);
                    int f = -1;
                    for (size_t q = 0; q < keys.size(); q++)
                        if (keys[q] == k)
                            f = (int)q;
                    if (f < 0) {
                        keys.push_back(k);
                        krow.push_back(r++);
                        f = (int)keys.size() - 1;
                    }
                    o.wrow[ri] = krow[f];
                }
                continue;
            }
            if (!sp->wind)
                continue;
            bool trem = false;
            for (int k = -1; k < sp->n_trem_more; k++) {
                const int tr = k < 0 ? sp->trem_rank : sp->trem_more_rank[k];
                if (tr >= 0)
                    for (auto &e : o.rank_ev[tr])
                        if (e.second >= 0.5)
                            trem = true;
            }
            trem = trem && sp->trem_class_depth > 0.0;
            if (!(sp->wsc != 0.0 || trem || sp->n_box > 0))   // (the swell boxes ride these rows too)
                continue;
            std::vector<std::tuple<int, double, double>> fams;     // (division, a, b)
            std::vector<int> frow;
            for (int ri = 0; ri < sp->n_rank; ri++) {
                if (sp->rank[ri].n_ratio == 0)
                    continue;
                const int dv = sp->n_div > 1 ? sp->rank_div[ri] : 0;
                const bool boxed = nv_obox_of(sp, dv) >= 0;
                // (a Swell family: a row an octave band, in order -- keyed apart from an open one's)
                std::tuple<int, double, double> ab(boxed ? -1 - dv : dv, sp->fam_a[ri], sp->fam_b[ri]);
                int f = -1;
                for (size_t q = 0; q < fams.size(); q++)
                    if (fams[q] == ab)
                        f = (int)q;
                if (f < 0) {
                    fams.push_back(ab);
                    frow.push_back(r);
                    r += boxed ? 9 : 1;
                    f = (int)fams.size() - 1;
                }
                o.wrow[ri] = frow[f];
                o.wband[ri] = boxed ? 9 : 0;
            }
        }
        return r - row0;
    }

    // A NOTE RIDES ONE BEND ROW (_prep_wind_combos): (its own row, its rank's
    // wind row) -> the row of their product, where a note with a row of its own
    // sits on an organ chest
    std::map<std::pair<long long, long long>, long long> wcombo;
    // the wind rows of channel ch's organ (organ_wind_rows'), each once
    std::vector<int> wind_rows_of(long long ch) const
    {
        std::vector<int> out;
        for (const Organ &o : organs)
            if (o.ch == ch)
                for (size_t ri = 0; ri < o.wrow.size(); ri++) {
                    int w = o.wrow[ri];
                    if (w >= 0 && std::find(out.begin(), out.end(), w) == out.end())
                        for (int k = 0; k < (o.wband[ri] ? o.wband[ri] : 1); k++)
                            out.push_back(w + k);
                }
        return out;
    }

    const Organ *organ_of(long long ch, int family) const
    {
        for (const Organ &o : organs)
            if (o.ch == ch && o.spec->family == family)
                return &o;
        return nullptr;
    }

    // THE CONTROLLER MATRIX's sums (_CMXEV): (kind, channel) -> [(t, value)]
    std::map<std::pair<int, long long>, std::vector<std::pair<double, double>>> cmx;
    // _cmx_at: its value k on channel c in force at t (d before any); has: any at all
    double cmx_at(int k, long long c, double t, double d, bool *has) const
    {
        auto it = cmx.find(std::make_pair(k, c));
        *has = it != cmx.end();
        double v = d;
        if (*has)
            for (const auto &e : it->second) {
                if (e.first > t + 1e-9)
                    break;
                v = e.second;
            }
        return v;
    }

    // _snd_d: CC71-78's d (sound_offset) in force on channel c at t, 0 none --
    // and the controller matrix's: its cutoff as brightness, its LFO1 rate as
    // the voice's vibrato rate (x 2^d)
    void sound_at(long long c, double t, double *d) const
    {
        sound_cc_at(c, t, d);
        bool has;
        double v = cmx_at(3, c, t, 0.0, &has);
        if (has)
            d[3] = std::max(-1.0, std::min(1.0, d[3] + v / 9600.0));
        v = cmx_at(5, c, t, 0.0, &has);
        if (has)
            d[5] = d[5] + log2(std::max(0.1, 1.0 + v / 5.5));
    }

    void sound_cc_at(long long c, double t, double *d) const
    {
        for (int i = 0; i < 8; i++)
            d[i] = 0.0;
        for (const Snd &e : snd) {
            if (e.ch != c && e.ch != -1)
                continue;
            if (e.t > t + 1e-9)
                break;
            if (e.cc < 0)
                for (int i = 0; i < 8; i++)
                    d[i] = 0.0;
            else
                d[e.cc - 71] = ((double)e.v - 64.0) / 64.0;
        }
    }

    // bisect.bisect_right(a, (t, 128)) on a list of (time, value) pairs
    static int bisect_tv(const std::vector<std::pair<double, int>> &a, double t)
    {
        int lo = 0, hi = (int)a.size();
        while (lo < hi) {
            int mid = (lo + hi) / 2;
            if (t < a[mid].first || (t == a[mid].first && 128 < a[mid].second))
                hi = mid;
            else
                lo = mid + 1;
        }
        return lo;
    }

    // _porta_cc5_at: the CC5 in force on channel c at t (0 before any)
    int cc5_at(long long c, double t) const
    {
        const Channel *C = get(c);
        if (!C)
            return 0;
        std::vector<std::pair<double, int>> ev;
        for (const CC &e : C->ccs)
            if (e.cc == 5)
                ev.push_back(std::make_pair(e.t, e.v));
        if (ev.empty())
            return 0;
        int i = bisect_tv(ev, t) - 1;
        return i >= 0 ? ev[i].second : 0;
    }

    // _prep_glide_sources: where each note glides from -- the channel's
    // latest CC84 since its last note (spent once, CC84_CANCEL none), else
    // under CC65 its last note's key from a strictly earlier onset
    // _prep_gliss, its valved part: a note a valve's class glides to
    // (glide_mech 3, _GLIDE_SRC) over two semitones or more, as the run it
    // walks -- a step a semitone from the source, evenly over its CC5's time
    // (glide_tau 'slide', PORTA_SETTLE_TAUS; a real hold left to land on:
    // max(GLISS_ARRIVAL_S, GLISS_ARRIVAL_FRAC of it)), each its level
    // (quietest in the middle, by the smear CC5 opens) and the step before
    // it; the note proper from where the run arrives. A run under 12 ms a
    // step plays clean. The steps after the rest, as the Python appends
    // them; what follows the gliss in the Python (the slurs' occurrences,
    // next_same) made again on them, the glide sources carried
    // THE DRONES (_prep_phrase_spans, _DRONE_PC): each channel's phrases --
    // its notes by onset, a gap past its programs' part_break_s (2 s) a new
    // one -- and where a program's class has drones, under each phrase the
    // ones its first CC1 leaves uncorked (round(cc / 127 x n); all without
    // one), from its first note-on (each a microsecond after the last) to
    // its last note-off, at the phrase's first note's velocity, levels and
    // program, each its own class; appended in channel, phrase, drone order
    bool drones_done = false;
    // A LIVE TEMPLATE's one note (blockrender's markers NO_PART_DRONES,
    // NO_CUT): the pungi's drone and the uilleann's cut are live's own
    bool no_part_drones = false, no_cut = false;
    bool roll_first = false;        // (ROLL_FIRST: a held roll's live template, its first stroke alone)
    int drones(const NoteClass *const *K)
    {
        if (drones_done)
            return 0;
        drones_done = true;
        std::vector<long long> chs;
        std::map<long long, std::vector<int>> byc;
        for (size_t i = 0; i < notes.size(); i++) {
            if (!byc.count(notes[i].ch))
                chs.push_back(notes[i].ch);
            byc[notes[i].ch].push_back((int)i);
        }
        std::vector<Ev> add;
        for (long long c : chs) {
            const std::vector<int> &ix = byc[c];
            const NoteClass *bpc = nullptr;
            double gap = NAN;
            for (int i : ix) {
                // (the PROGRAM's class, property_class_for_program: a drone's
                // own key on the part still has the chanter's drones)
                const Ev &e = notes[i];
                if (e.drum || e.prog < 0 || e.prog > 127)
                    continue;
                const NoteClass *k = K[e.slot >= 0 ? NV_K_VAR + 128 * e.slot + 60 : 128 * e.prog + 60];
                if (!k)
                    continue;
                if (std::isnan(gap))
                    gap = k->part_break_s;
                else if (gap != k->part_break_s)
                    return -1;                  // (programs whose phrases break differently: Python's set order)
                if (k->n_drone) {
                    if (bpc && bpc != k)
                        return -1;              // (two drone classes on one channel: Python's set order)
                    bpc = k;
                }
            }
            if (!bpc || notes[ix[0]].drum)
                continue;
            if (bpc->n_dchoice && no_part_drones)
                continue;                       // (live's template: live sounds the drone itself)
            if (std::isnan(gap))
                gap = 2.0;
            std::vector<std::pair<double, double>> on_off;
            for (int i : ix)
                on_off.push_back(std::make_pair(notes[i].on, notes[i].off));
            std::sort(on_off.begin(), on_off.end());
            std::vector<std::pair<double, double>> ph;
            for (auto &p : on_off) {
                if (!ph.empty() && p.first - ph.back().second <= gap)
                    ph.back().second = std::max(ph.back().second, p.second);
                else
                    ph.push_back(p);
            }
            int nd = bpc->n_drone;
            int dsel = bpc->n_dchoice ? bpc->dchoice_def : -1;
            auto it = ch.find(c);
            if (it != ch.end())
                for (const CC &e : it->second.ccs)
                    if (e.cc == NV_CC_DRONES) {
                        if (bpc->n_dchoice)     // (CC18 chooses the pungi's note: even steps)
                            dsel = bpc->dchoice[std::min(bpc->n_dchoice - 1, (int)e.v * bpc->n_dchoice / 128)];
                        else                    // (the wheel corks them: even shares)
                            nd = (int)nearbyint(e.v / 127.0 * bpc->n_drone);
                        break;
                    }
            if (bpc->n_dchoice)
                nd = 1;                         // (one drone, never corked)
            for (auto &p : ph) {
                int first = -1;
                for (int i : ix)
                    if (p.first <= notes[i].on && notes[i].on <= p.second && (first < 0 || notes[i].on < notes[first].on))
                        first = i;
                for (int d = 0; d < nd; d++) {
                    Ev x = notes[first];
                    x.note = dsel >= 0 ? dsel : bpc->drone_note[d];
                    x.on = p.first + 1e-6 * d;
                    x.off = p.second;
                    x.kover = bpc->drone_k[d];
                    x.ratio = 1.0;              // (none of the first note's stroke: the drone's own note and onset)
                    x.inner = 0;
                    x.tilt = x.mouth = x.morph = NAN;
                    x.slot = -1;
                    x.mcut = x.mslur = 0;
                    x.cut_of = -1;
                    x.gl = 0;
                    x.stroked = 0;
                    add.push_back(x);
                }
            }
        }
        // THE TAISHOGOTO's STRUCK DRONE (its last stop: the channel's first
        // CC1 in even shares, its default with none): the open string under
        // every stroke, a chord's one, re-struck by the next, the last left
        // to ring; drone_strike_db under the stroke (velocity, square law)
        for (long long c : chs) {
            std::vector<int> cn;
            for (int i : byc[c]) {
                const Ev &e = notes[i];
                const NoteClass *k = e.drum ? nullptr : K[e.kidx()];
                if (k && k->n_dstop)
                    cn.push_back(i);
            }
            if (cn.empty())
                continue;
            std::stable_sort(cn.begin(), cn.end(), [&](int a, int b) { return notes[a].on < notes[b].on; });
            const NoteClass *tk = K[notes[cn[0]].kidx()];
            int stop = tk->dstop_def;
            auto it = ch.find(c);
            if (it != ch.end())
                for (const CC &e : it->second.ccs)
                    if (e.cc == NV_CC_DRONES) {
                        stop = std::min(tk->n_dstop - 1, (int)(e.v * tk->n_dstop / 128));
                        break;
                    }
            if (stop < tk->n_dstop - 1)
                continue;
            const double dv = pow(10.0, tk->dstr_db / 40.0);
            std::vector<double> starts;
            for (int i : cn)
                starts.push_back(notes[i].on);
            std::sort(starts.begin(), starts.end());
            starts.erase(std::unique(starts.begin(), starts.end()), starts.end());
            for (int i : cn) {
                const Ev &e = notes[i];
                bool chord = false;             // (a drone already at this onset: _d[2] - 1e-6 == the onset)
                for (const Ev &d : add)
                    if (d.ch == c && d.on - 1e-6 == e.on)
                        chord = true;
                if (chord)
                    continue;
                auto nx = std::upper_bound(starts.begin(), starts.end(), e.on);
                const double ring = e.on + tk->dstr_ring;
                const double doff = std::min(nx != starts.end() ? *nx : ring, ring);
                Ev x = e;
                x.note = tk->dstr_note;
                x.on = e.on + 1e-6;
                x.off = doff;
                x.vel = std::max(1, (int)nearbyint(e.vel * dv));
                x.kover = tk->dstr_k;
                x.ratio = 1.0;
                x.inner = 0;
                x.tilt = x.mouth = x.morph = NAN;
                x.mcut = x.mslur = 0;
                x.cut_of = -1;
                x.gl = 0;
                x.stroked = 0;
                add.push_back(x);
            }
        }
        if (add.empty())
            return 0;
        for (const Ev &x : add) {
            notes.push_back(x);
            glide_src.push_back(-1);
        }
        // (the slurs again -- the note loop counts a drone's occurrence, and
        // _SLUR_OUT reads them -- but not next_same: _prepare's was made
        // before the drones, so a tenor is not cut by its twin)
        mix.clear();
        slurs();
        return 0;
    }

    // _GLISS_DROP: every note of e's (channel, key, onset)
    void drop_key(std::vector<char> &drop, const Ev &e) const
    {
        for (size_t j = 0; j < notes.size(); j++)
            if (notes[j].ch == e.ch && notes[j].note == e.note && notes[j].on == e.on)
                drop[j] = 1;
    }

    bool gliss_done = false;
    void gliss(const NoteClass *const *K)
    {
        if (gliss_done)
            return;
        gliss_done = true;
        std::vector<Ev> steps;
        std::vector<char> drop(notes.size(), 0);
        std::vector<int> gsrc_keep;
        bool any = false;
        for (size_t i = 0; i < notes.size(); i++) {
            const Ev &e = notes[i];
            int gs = i < glide_src.size() ? glide_src[i] : -1;
            if (gs < 0 || e.drum || e.prog < 0 || e.prog > 127)
                continue;
            const NoteClass *k = K[e.kidx()];
            if (!k || k->glide_mech != 3)
                continue;
            int step = e.note > gs ? 1 : -1;
            std::vector<int> path;
            for (int p = gs; p != e.note; p += step)
                path.push_back(p);
            if (path.size() < 2 || e.off - e.on <= 0.0)
                continue;
            int cc5 = cc5_at(e.ch, e.on);
            const std::vector<double> &F = table(e.ch, e.on);
            double ft = F[e.note], fs = F[gs];
            double v = pymin(127.0, pymax(0.0, (double)cc5)) / 127.0;
            double t1 = k->porta_fast * pow(k->porta_slow / k->porta_fast, v);
            double T = pymax(1e-4, t1 * fabs(1.0 / fs - 1.0 / ft) / k->porta_d_semi) * k->porta_settle;
            double dur = e.off - e.on;
            T = pymin(T, dur - pymax(0.06, 0.2 * dur));      // GLISS_ARRIVAL_S, GLISS_ARRIVAL_FRAC
            double dt = T > 0.0 ? T / (double)path.size() : 0.0;
            if (dt < 0.012)
                continue;                   // faster than a valve moves: played clean
            double sm = pymin(1.0, pymax(0.0, cc5 / 127.0));
            int n = (int)path.size();
            for (int q = 0; q < n; q++) {
                double t0 = e.on + q * dt;
                double mid = 1.0 - fabs((q + 0.5) / n * 2.0 - 1.0);
                Ev x = e;
                x.note = path[q];
                x.on = t0;
                x.off = t0 + dt * 1.35;
                x.gl = 1;
                x.gl_lv = 1.0 - 0.45 * sm * mid;
                x.gl_sm = sm;
                x.gl_prev = q ? path[q - 1] : -1;
                x.gl_dt = dt;
                steps.push_back(x);
            }
            Ev x = e;
            x.on = e.on + T;
            x.gl = 1;
            x.gl_lv = 1.0;
            x.gl_sm = sm;
            x.gl_prev = path.back();
            x.gl_dt = dt;
            steps.push_back(x);
            // (the Python drops every note of this (channel, key, onset))
            drop_key(drop, e);
            any = true;
        }
        // A FALL IS A GLISS DOWN (fall_cents: _prep_gliss's falls): the note
        // held fall_at_s, then down the lattice a semitone a step over fall_s,
        // each step fading fall_fade_db across the run; a key let go before
        // the fall begins releases as any note does
        const size_t nn = notes.size();
        for (size_t i = 0; i < nn; i++) {
            const Ev &e = notes[i];
            if (drop[i] || e.drum || e.prog < 0 || e.prog > 127)
                continue;
            const NoteClass *k = K[e.kidx()];
            if (!k || !k->fall_cents)
                continue;
            double tf = e.on + k->fall_at_s;
            if (e.off <= tf)
                continue;
            int ns = (int)nearbyint(k->fall_cents / 100.0);
            ns = ns > 2 ? ns : 2;
            double dt = k->fall_s / ns;
            drop_key(drop, e);
            Ev x = e;
            x.off = tf;
            steps.push_back(x);
            for (int q = 0; q < ns; q++) {
                int p = e.note - 1 - q;
                if (p < 0)
                    break;
                double t0 = tf + q * dt;
                Ev y = e;
                y.note = p;
                y.on = t0;
                y.off = t0 + dt * 1.35;
                y.gl = 1;
                y.gl_lv = pow(10.0, -k->fall_fade_db * (double)(q + 1) / ns / 20.0);
                y.gl_sm = k->fall_smear;
                y.gl_prev = e.note - q;
                y.gl_dt = dt;
                steps.push_back(y);
            }
            any = true;
        }
        // ...AND A RIP, the fall's mirror (rip_cents): from the onset up the
        // lattice from rip_cents below over rip_s, crescendoing from
        // rip_start_db under; the note proper from where the run arrives
        for (size_t i = 0; i < nn; i++) {
            const Ev &e = notes[i];
            if (drop[i] || e.drum || e.prog < 0 || e.prog > 127)
                continue;
            const NoteClass *k = K[e.kidx()];
            if (!k || !k->rip_cents)
                continue;
            int ns = (int)nearbyint(k->rip_cents / 100.0);
            ns = ns > 2 ? ns : 2;
            double T = k->rip_s;
            if (e.off <= e.on + T)
                continue;                   // a note shorter than its rip: played plain
            double dt = T / ns;
            drop_key(drop, e);
            for (int q = 0; q < ns; q++) {
                int p = e.note - ns + q;
                if (p < 0)
                    continue;
                double t0 = e.on + q * dt;
                Ev y = e;
                y.note = p;
                y.on = t0;
                y.off = t0 + dt * 1.35;
                y.gl = 1;
                y.gl_lv = pow(10.0, -k->rip_start_db * (double)(ns - q) / ns / 20.0);
                y.gl_sm = k->rip_smear;
                y.gl_prev = q ? p - 1 : -1;
                y.gl_dt = dt;
                steps.push_back(y);
            }
            Ev y = e;
            y.on = e.on + T;
            y.gl = 1;
            y.gl_lv = 1.0;
            y.gl_sm = k->rip_smear;
            y.gl_prev = e.note - 1;
            y.gl_dt = dt;
            steps.push_back(y);
            any = true;
        }
        // ...AND TREMOLO PICKING (tremolo_pick_hz): a held note re-struck at
        // the picking rate, each stroke a note of its own, down and up
        // alternating (the up softer), its time scattered -- seeded by the
        // note, so a render repeats
        for (size_t i = 0; i < nn; i++) {
            const Ev &e = notes[i];
            if (drop[i] || e.drum || e.prog < 0 || e.prog > 127)
                continue;
            const NoteClass *k = K[e.kidx()];
            if (!k || !k->tp_hz || e.off - e.on < 1.5 / k->tp_hz)
                continue;
            PyRandom rg;
            pyr_seed(&rg, 0x7E3D + (long long)e.note * 977 + (long long)(e.on * 1000));
            double per = 1.0 / k->tp_hz, jit = k->tp_jit, up = pow(10.0, k->tp_up_db / 20.0);
            std::vector<double> ts{e.on};
            while (ts.back() + per < e.off - 0.25 * per)
                ts.push_back(e.on + (double)ts.size() * per + pyr_uniform(&rg, -jit, jit) * per);
            drop_key(drop, e);
            for (size_t q = 0; q < ts.size(); q++) {
                Ev y = e;
                if (q % 2) {
                    int v = (int)nearbyint(e.vel * up);
                    y.vel = v > 1 ? v : 1;
                }
                y.on = ts[q];
                y.off = q + 1 == ts.size() ? e.off : pymin(e.off, ts[q + 1] + 0.02);
                steps.push_back(y);
            }
            any = true;
        }
        // ...AND A CUT (cut_semi: the uilleann's ornament): a flicked upper
        // finger -- the note cut_semi above for cut_s at the onset, slurred
        // into the note (a chanter never stops), which then sounds from there
        for (size_t i = 0; i < nn; i++) {
            const Ev &e = notes[i];
            if (drop[i] || e.drum || e.prog < 0 || e.prog > 127)
                continue;
            const NoteClass *k = K[e.kidx()];
            if (no_cut || !k || !k->cut_semi || e.off - e.on < 3.0 * k->cut_s || e.note + k->cut_semi < 0
                || e.note + k->cut_semi > 127)
                continue;
            drop_key(drop, e);
            Ev y = e;                       // the flick: the written note's onset and legato
            y.note = e.note + k->cut_semi;
            y.off = e.on + k->cut_s;
            y.mcut = y.mslur = 0;
            y.cut_of = e.note;
            steps.push_back(y);
            Ev w = e;                       // the note, arrived by slur
            w.on = e.on + k->cut_s;
            w.mcut = 0;
            w.mslur = 1;
            steps.push_back(w);
            any = true;
        }
        if (!any)
            return;
        std::vector<Ev> out;
        std::vector<int> gs2;
        for (size_t i = 0; i < notes.size(); i++)
            if (!drop[i]) {
                out.push_back(notes[i]);
                gs2.push_back(i < glide_src.size() ? glide_src[i] : -1);
            }
        for (const Ev &x : steps) {
            out.push_back(x);
            gs2.push_back(-1);              // (the lattice replaces the smooth glide)
        }
        notes.swap(out);
        glide_src.swap(gs2);
        mix.clear();
        slurs();
        next_same.clear();
        std::vector<int> idx(notes.size());
        for (size_t i = 0; i < idx.size(); i++)
            idx[i] = (int)i;
        std::stable_sort(idx.begin(), idx.end(), [&](int a, int b) { return -notes[a].on < -notes[b].on; });
        std::map<std::pair<long long, int>, double> seen;
        for (int i : idx) {
            const Ev &e = notes[i];
            auto kk = std::make_pair(e.ch, e.note);
            auto it = seen.find(kk);
            if (it != seen.end())
                next_same[NoteKey{e.ch, e.note, e.on}] = it->second;
            seen[kk] = e.on;
        }
    }

    void glides()
    {
        std::map<long long, std::vector<std::pair<double, double>>> on;     // CC65's spans
        std::map<long long, std::vector<std::pair<double, int>>> ctl;       // CC84's
        for (auto &c : ch) {
            double dn = -1.0;
            bool down = false;
            for (const CC &e : c.second.ccs) {
                if (e.cc == 84)
                    ctl[c.first].push_back(std::make_pair(e.t, e.v));
                if (e.cc != 65)
                    continue;
                if (e.v >= 64 && !down) {
                    dn = e.t;
                    down = true;
                } else if (e.v < 64 && down) {
                    on[c.first].push_back(std::make_pair(dn, e.t));
                    down = false;
                }
            }
            if (down)
                on[c.first].push_back(std::make_pair(dn, total));
        }
        glide_src.assign(notes.size(), -1);
        std::vector<int> idx;
        for (size_t i = 0; i < notes.size(); i++)
            if (!notes[i].inner && !notes[i].stroked)
                idx.push_back((int)i);
        std::stable_sort(idx.begin(), idx.end(), [&](int a, int b) {
            const Ev &x = notes[a], &y = notes[b];
            if (x.on != y.on)
                return x.on < y.on;
            if (x.ch != y.ch)
                return x.ch < y.ch;
            return x.note < y.note;
        });
        std::map<long long, std::pair<double, int>> prev;     // the channel's last note started
        std::map<long long, int> used;                          // ...and its last CC84 spent
        for (int i : idx) {
            const Ev &e = notes[i];
            int src = -1;
            auto ct = ctl.find(e.ch);
            if (ct != ctl.end()) {
                int j = bisect_tv(ct->second, e.on) - 1;
                auto u = used.find(e.ch);
                if (j >= 0 && j != (u == used.end() ? -1 : u->second)) {
                    auto pv = prev.find(e.ch);
                    if (pv == prev.end() || ct->second[j].first >= pv->second.first) {
                        used[e.ch] = j;
                        if (ct->second[j].second != 128)
                            src = ct->second[j].second;
                    }
                }
            }
            if (src < 0) {
                bool down = false;
                auto o = on.find(e.ch);
                if (o != on.end())
                    for (const auto &sg : o->second)
                        if (sg.first <= e.on && e.on < sg.second) {
                            down = true;
                            break;
                        }
                auto pv = prev.find(e.ch);
                if (down && pv != prev.end() && pv->second.first < e.on)
                    src = pv->second.second;
            }
            if (src >= 0 && src != e.note)
                glide_src[i] = src;
            auto pv = prev.find(e.ch);
            if (pv == prev.end() || e.on >= pv->second.first)
                prev[e.ch] = std::make_pair(e.on, e.note);
        }
    }

    bool in_group(int prog, int key, int k) const
    {
        const unsigned long long *m = &kit_choke[2 * (128 * prog + key)];
        return (m[k >> 6] >> (k & 63)) & 1ULL;
    }

    void exclusive_classes()
    {
        choke_at.clear();
        if (kit_choke.empty())
            return;
        // the notes in a choke group, by channel and key, and the set each
        // (channel, key) was last struck in
        std::map<std::pair<long long, int>, int> kit_on;
        std::map<std::pair<long long, int>, std::vector<double>> ons;
        for (const Ev &e : notes) {
            if (!e.drum || e.prog < 0 || 2 * (size_t)(128 * e.prog + e.note) >= kit_choke.size())
                continue;
            const unsigned long long *m = &kit_choke[2 * (128 * e.prog + e.note)];
            if (!(m[0] | m[1]))
                continue;
            auto k = std::make_pair(e.ch, e.note);
            kit_on[k] = e.prog;
            if (!e.inner)
                ons[k].push_back(e.on);
        }
        for (auto &a : ons) {
            int prog = kit_on[a.first];
            std::vector<double> later;
            for (auto &b : ons)
                if (b.first.first == a.first.first && in_group(prog, a.first.second, b.first.second))
                    later.insert(later.end(), b.second.begin(), b.second.end());
            std::sort(later.begin(), later.end());
            choke_at[a.first] = later;
        }
    }

    // The notes in the note loop's order (onset, channel, key), each key's
    // k-th a slur where legato has it; and a note a slurred onset on its
    // channel follows, sounding up to it or ending within 20 ms before
    void slurs()
    {
        size_t n = notes.size();
        slurred.assign(n, 0);
        slur_out.assign(n, 0);
        if (legato.empty())
            return;
        std::vector<int> idx(n);
        for (size_t i = 0; i < n; i++)
            idx[i] = (int)i;
        std::stable_sort(idx.begin(), idx.end(), [&](int a, int b) {
            const Ev &x = notes[a], &y = notes[b];
            if (x.on != y.on) return x.on < y.on;
            if (x.ch != y.ch) return x.ch < y.ch;
            return x.note < y.note;
        });
        std::map<std::pair<long long, int>, int> occ, pocc;
        std::map<long long, std::vector<double>> sl_on;
        for (int i : idx) {
            const Ev &e = notes[i];
            // the note's own slur (the note loop's _occ): a cut's flick is its
            // written note's, and no occurrence of its own pitch
            const int wn = e.cut_of >= 0 ? e.cut_of : e.note;
            int &k = occ[std::make_pair(e.ch, wn)];
            if (legato.count(std::make_tuple(e.ch, wn, k)))
                slurred[i] = 1;
            if (e.cut_of < 0)
                k++;
            // ...and the slurs that end notes (_prep_slur_out): every note counted
            int &pk = pocc[std::make_pair(e.ch, e.note)];
            if (legato.count(std::make_tuple(e.ch, e.note, pk)))
                sl_on[e.ch].push_back(e.on);
            pk++;
        }
        for (auto &v : sl_on)
            std::sort(v.second.begin(), v.second.end());
        for (size_t i = 0; i < n; i++) {
            auto it = sl_on.find(notes[i].ch);
            if (it == sl_on.end())
                continue;
            auto q = std::upper_bound(it->second.begin(), it->second.end(), notes[i].on);
            if (q != it->second.end() && notes[i].off >= *q - 0.02)
                slur_out[i] = 1;
        }
        // (the Python's is a set of (channel, key, onset): two strikes of one
        // key at one onset share it -- either one's slur leaves both)
        std::map<std::tuple<long long, int, double>, char> by_key;
        for (size_t i = 0; i < n; i++)
            if (slur_out[i])
                by_key[std::make_tuple(notes[i].ch, notes[i].note, notes[i].on)] = 1;
        for (size_t i = 0; i < n; i++)
            if (!slur_out[i] && by_key.count(std::make_tuple(notes[i].ch, notes[i].note, notes[i].on)))
                slur_out[i] = 1;
    }

    // A STRUCK OR SCRAPED GESTURE'S STROKES (percussion_map.rasp_strokes, as
    // _prep_strokes expands them): each drum note whose set's key has a
    // gesture (kind[q]: 1 a rasp, 2 a cascade, 3 an impact train, 4 a roll,
    // 5 a pattern, 6 a voice's pulses, 7 a machine roll that swells;
    // par[NV_SPAR q..])
    // replaced by its strokes -- each its own onset, end, velocity
    // (max(1, int(velocity x level))), pitch and, past the first, an inner
    // ridge. AND A KEY THAT ALSO STRIKES ANOTHER'S SOUND (key_layers:
    // par[NV_SPAR (q + 1) - 4] of them, the keys after): each struck as
    // the note is, before it, as _prep_strokes expands them
    void strokes(const int *kind, const double *par, const NoteClass *const *K = nullptr)
    {
        std::vector<Ev> out;
        for (const Ev &e : notes) {
            bool in = e.drum && e.prog >= 0 && e.prog < (int)(kit_f0.size() / 128) && e.note >= 0 && e.note < 128;
            int q = 128 * e.prog + e.note, kn = e.note;
            // ...A MELODIC SFX's (sfx_strokes_of): its kit key's table, the key its generator's
            const NoteClass *mk = (!e.drum && K) ? K[e.kidx()] : nullptr;
            bool mel = mk && mk->sfx_prog >= 0 && e.note >= 0 && e.note < 128;
            if (mel) {
                kn = mk->sfx_key >= 0 ? mk->sfx_key : e.note;
                q = 128 * mk->sfx_prog + kn;
            }
            for (int l = 0; in && l < (int)par[NV_SPAR * (q + 1) - 4]; l++) {
                Ev x = e;
                x.note = (int)par[NV_SPAR * (q + 1) - 3 + l];
                out.push_back(x);
            }
            int kd = (in || mel) ? kind[q] : 0;
            if (!kd) {
                out.push_back(e);
                continue;
            }
            const double *p = par + NV_SPAR * q;
            if (kd == 6) {
                // a voice's pulses: each its tilt, mouth and vowel too
                std::vector<std::array<double, 7>> vs;
                voiced(kn, e.on, p, vs);
                for (size_t k = 0; k < vs.size(); k++) {
                    Ev x = e;
                    x.on = vs[k][0];
                    x.off = vs[k][1];
                    long v = (long)(e.vel * vs[k][2]);
                    x.vel = (int)(v > 1 ? v : 1);
                    x.ratio = 1.0;
                    x.inner = k > 0;
                x.stroked = 1;
                    x.stroked = 1;
                    x.tilt = vs[k][4]; x.mouth = vs[k][5]; x.morph = vs[k][6];
                    out.push_back(x);
                }
                continue;
            }
            std::vector<std::array<double, 4>> st;     // (on, off, level, pitch)
            if (kd == 1)
                rasp(e.on, e.off, p, st);
            else if (kd == 2)
                cascade(e.on, e.off, p, st);
            else if (kd == 3)
                train(kn, e.on, p, st);
            else if (kd == 4)
                roll(kn, e.on, e.off, p, st);
            else if (kd == 7)
                build(kn, e.on, e.off, p, st);
            else
                pattern(e.on, p, st);
            if (roll_first && st.size() > 1)
                st.resize(1);               // (a held roll's live template: its first hit, ROLL_FIRST)
            for (size_t k = 0; k < st.size(); k++) {
                Ev x = e;
                x.on = st[k][0];
                x.off = st[k][1];
                long v = (long)(e.vel * st[k][2]);
                x.vel = (int)(v > 1 ? v : 1);
                x.ratio = st[k][3] != 1.0 ? st[k][3] : 1.0;
                x.inner = k > 0;
                x.stroked = 1;
                out.push_back(x);
            }
        }
        notes.swap(out);
    }

    static double shape_db(const double *shape, int n, double frac)
    {
        double x = frac * n - 0.5;
        if (x <= 0.0)
            return shape[0];
        if (x >= n - 1)
            return shape[n - 1];
        int i = (int)x;
        return shape[i] + (shape[i + 1] - shape[i]) * (x - i);
    }

    // the guiro's ridges: (dur, n, shape's length, its dB...)
    static void rasp(double on, double off, const double *p, std::vector<std::array<double, 4>> &out)
    {
        double dur = p[0];
        int n = (int)p[1], ns = (int)p[2];
        double span = off > on ? pymax(dur, (off - on) * 0.5) : dur;
        if (n < 2) {
            out.push_back({on, on + span, 1.0, 1.0});
            return;
        }
        std::vector<double> w;
        for (int k = 0; k < n - 1; k++) {
            double frac = k / (double)(n - 1);
            double g = 1.260 - 0.330 * frac;
            if (frac > 0.80)
                g += 0.62 * (frac - 0.80) / 0.20;
            w.push_back(g);
        }
        double scale = span / pysum(w.data(), (int)w.size());
        double t = on;
        for (int k = 0; k < n; k++) {
            double frac = k / (double)(n - 1);
            double jitter = ((double)(((unsigned long long)k * 2654435761ULL) % 1000ULL) / 1000.0 - 0.5) * 0.05;
            double level = (0.318 + 0.400 * frac) / 0.638;
            if (frac > 0.80)
                level *= 1.0 - 0.30 * (frac - 0.80) / 0.20;
            if (ns)
                level *= pow(10.0, shape_db(p + 3, ns, frac) / 40.0);
            double step = (k < n - 1 ? w[k] : w.back()) * scale;
            out.push_back({t + step * jitter, t + step * 0.9, level, 1.0});
            t += step;
        }
    }

    // the bell tree's sweep: (span, n, semitones)
    static void cascade(double on, double off, const double *p, std::vector<std::array<double, 4>> &out)
    {
        double span = p[0], semis = p[2];
        int n = (int)p[1];
        if (off > on)
            span = pymax(span, (off - on) * 0.6);
        for (int k = 0; k < n; k++) {
            double frac = n > 1 ? k / (double)(n - 1) : 0.0;
            double t = on + span * pow(frac, 0.85);
            double jitter = ((double)(((unsigned long long)k * 2654435761ULL) % 1000ULL) / 1000.0 - 0.5) * 0.35
                            * (span / (n > 1 ? n : 1));
            double level = 0.55 + 0.45 * pow(1.0 - fabs(frac - 0.45) / 0.55, 2.0);
            double ratio = pow(2.0, semis * frac / 12.0);
            out.push_back({pymax(on, t + jitter), t + span / n, level, ratio});
        }
    }

    // a held roll (_snare_roll): (rate, bounces, bounce s, bounce dB, the
    // other hand's dB, jitter, scatter dB, the least span, the body's, the
    // first stroke's and the last's dB) -- every bounce a stroke, sorted
    static void roll(int note, double on, double off, const double *p, std::vector<std::array<double, 4>> &out)
    {
        double rate = p[0], bounce_s = p[2], bounce_db = p[3], hand_db = p[4], jit = p[5], sc = p[6];
        double body_db = p[8], first_db = p[9], last_db = p[10];
        int bounces = (int)p[1];
        PyRandom r;
        pyr_seed(&r, (long long)note * 7919LL + (long long)nearbyint(on * 1e4));
        double span = pymax(p[7], off - on);
        double last_t = span - 0.5 / rate;      // the last stroke lands as it ends
        size_t first = out.size();
        auto stroke = [&](double t, double base, int nb) {
            for (int b = 0; b < nb; b++) {
                double tb = t + b * bounce_s * (1.0 + pyr_uniform(&r, -0.15, 0.15));
                double db = base - bounce_db * b + pyr_uniform(&r, -sc, sc);
                out.push_back({on + tb, on + tb + 0.8 * bounce_s, pow(10.0, db / 40.0), 1.0});
            }
        };
        int k = 0;
        double t = 0.0;
        while (t < last_t) {
            double hand = k % 2 ? -hand_db : 0.0;
            stroke(t, k == 0 ? first_db : body_db + hand, bounces);
            k++;
            t = k / rate + pyr_uniform(&r, -jit, jit) / rate;
        }
        stroke(pymax(last_t, 0.0), last_db, 2);
        std::sort(out.begin() + first, out.end());
    }

    // a held machine roll that swells (_build_roll): (rate, the swell's s,
    // its first dB and its top, scatter dB, a flam's chance, its delay and
    // dB, the least span, the closing hit's dB) -- sorted
    static void build(int note, double on, double off, const double *p, std::vector<std::array<double, 4>> &out)
    {
        double rate = p[0], swell_s = p[1], lo_db = p[2], hi_db = p[3], sc = p[4];
        double flam_p = p[5], flam_s = p[6], flam_db = p[7], last_db = p[9];
        PyRandom r;
        pyr_seed(&r, (long long)note * 7919LL + (long long)nearbyint(on * 1e4));
        double span = pymax(p[8], off - on);
        size_t first = out.size();
        double t = 0.0;
        while (t + 1.0 / rate < span) {         // (the closing hit is the step that reaches the lift)
            double db = lo_db + (hi_db - lo_db) * pymin(1.0, t / swell_s) + pyr_uniform(&r, -sc, sc);
            out.push_back({on + t, on + t + 0.8 / rate, pow(10.0, db / 40.0), 1.0});
            if (pyr_uniform(&r, 0.0, 1.0) < flam_p)
                out.push_back({on + t + flam_s, on + t + flam_s + 0.8 / rate, pow(10.0, (db + flam_db) / 40.0), 1.0});
            t += 1.0 / rate;
        }
        out.push_back({on + t, on + t + 0.8 / rate, pow(10.0, last_db / 40.0), 1.0});
        std::sort(out.begin() + first, out.end());
    }

    // a set's pattern (_pattern): (n, then each stroke's time, dB, semitones
    // and length -- NaN: to the next, the last 0.3 s)
    static void pattern(double on, const double *p, std::vector<std::array<double, 4>> &out)
    {
        int n = (int)p[0];
        for (int k = 0; k < n; k++) {
            const double *st = p + 1 + 4 * k;
            double end = !std::isnan(st[3]) ? st[0] + st[3] : k + 1 < n ? st[4] : st[0] + 0.3;
            out.push_back({on + st[0], on + end, pow(10.0, st[1] / 40.0), pow(2.0, st[2] / 12.0)});
        }
    }

    // a contour's value at t ((s, value) pairs, n of them: _voiced's along)
    static double along(const double *pts, int n, double t)
    {
        if (t <= pts[0])
            return pts[1];
        for (int i = 0; i + 1 < n; i++) {
            double ta = pts[2 * i], sa = pts[2 * i + 1], tb = pts[2 * i + 2], sb = pts[2 * i + 3];
            if (t <= tb)
                return sa + (sb - sa) * (t - ta) / (tb - ta);
        }
        return pts[2 * n - 1];
    }

    // a pitch's shape (native.stroke_spec): 0, bend octaves, time constant;
    // or 1, n, its (s, semitones) contour -- the octaves it moves at t; the
    // numbers it took
    static int shape_at(const double *p, double t, double *oct)
    {
        if (p[0] == 0.0) {
            *oct = p[1] * exp(-t / p[2]);
            return 3;
        }
        int n = (int)p[1];
        *oct = along(p + 2, n, t) / 12.0;
        return 2 + 2 * n;
    }

    // a voice's pulses (_voiced): (f0, dur, rise, fall dB, jitter, shimmer
    // dB, the shape, n syllables of (time, dB, semitones, own: 0 or 1 and
    // its shape and length), then the bright, mouth, level and morph
    // contours, n pairs each) -- each pulse (on, off, level, 1, its tilt,
    // mouth and vowel: NaN where the stroke names none)
    static void voiced(int note, double on, const double *p, std::vector<std::array<double, 7>> &out)
    {
        PyRandom r;
        pyr_seed(&r, (long long)note * 7919LL + (long long)nearbyint(on * 1e4));
        double f0 = p[0], dur = p[1], rise = p[2], fall_db = p[3], jitter = p[4], shimmer = p[5];
        double oct;
        const double *shape = p + 6;
        int c = 6 + shape_at(shape, 0.0, &oct);
        int nsyl = (int)p[c++];
        const double *syl = p + c;
        // skip past the syllables to the contours
        for (int s = 0; s < nsyl; s++) {
            c += 3;
            if (p[c++] != 0.0) {
                c += shape_at(p + c, 0.0, &oct);
                c++;
            }
        }
        const double *ct[4];
        int cn[4];
        for (int i = 0; i < 4; i++) {
            cn[i] = (int)p[c];
            ct[i] = p + c + 1;
            c += 1 + 2 * cn[i];
        }
        const double *bright = ct[0], *mouth = ct[1], *level = ct[2], *morph = ct[3];
        const double *q = syl;
        for (int s = 0; s < nsyl; s++) {
            double ts = q[0], db = q[1], semis = q[2];
            const double *sh = shape;
            double dn = dur;
            q += 3;
            if (*q++ != 0.0) {
                sh = q;
                q += shape_at(q, 0.0, &oct);
                dn = *q++;
            }
            double t = 0.0;
            while (t < dn) {
                shape_at(sh, t, &oct);
                double f = f0 * pow(2.0, semis / 12.0 + oct);
                double env = cn[2] ? along(level, cn[2], t)
                    : t < rise ? 20.0 * log10(pymax(t / rise, 0.03)) : -fall_db * (t - rise) / pymax(dn - rise, 1e-6);
                double per = pymax(0.3, pyr_gauss(&r, 1.0, jitter)) / f;
                double lvl = db + env + (shimmer != 0.0 ? pyr_gauss(&r, 0.0, shimmer) : 0.0);
                double tilt = NAN, mo = NAN, mr = NAN;
                if (cn[3]) {
                    tilt = cn[0] ? along(bright, cn[0], t) : 0.0;
                    mo = cn[1] ? along(mouth, cn[1], t) : 1.0;
                    mr = along(morph, cn[3], t);
                } else if (cn[1]) {
                    tilt = cn[0] ? along(bright, cn[0], t) : 0.0;
                    mo = along(mouth, cn[1], t);
                } else if (cn[0]) {
                    tilt = along(bright, cn[0], t);
                }
                out.push_back({on + ts + t, on + ts + t + per, pow(10.0, lvl / 40.0), 1.0, tilt, mo, mr});
                t += per;
            }
        }
    }

    // the vibraslap's impacts (_impact_train): (rate, secs, fall dB, jitter,
    // scatter dB, the strike's dB, side_db set, side_db, side_slope)
    static void train(int note, double on, const double *p, std::vector<std::array<double, 4>> &out)
    {
        double rate = p[0], secs = p[1], fall = p[2], jit = p[3], sc = p[4], strike = p[5];
        bool has_side = p[6] != 0.0;
        double side_db = p[7], side_slope = p[8];
        PyRandom r;
        pyr_seed(&r, (long long)note * 1000003LL + (long long)nearbyint(on * 1e4));
        int n = (int)(rate * secs);
        for (int k = 0; k < n; k++) {
            double t = (k + pyr_uniform(&r, -jit, jit)) / rate;
            double swing = -fall * t / secs;
            double far = (has_side && k % 2) ? pymax(0.0, -swing - side_db) * side_slope : 0.0;
            double level = pow(10.0, (swing - far + pyr_uniform(&r, -sc, sc) + (k == 0 ? strike : 0.0)) / 20.0);
            double t0 = pymax(0.0, t);
            out.push_back({on + t0, on + t0 + 0.9 / rate, level, pow(2.0, pyr_uniform(&r, -0.1, 0.1))});
        }
    }

    void finish(double total_)
    {
        total = total_;
        exclusive_classes();
        slurs();
        for (auto &c : ch)
            c.second.finish(total);
        glides();
        // _next_same: the notes by onset, latest first (stable), each key's
        // next strike the one seen before it
        std::vector<int> idx(notes.size());
        for (size_t i = 0; i < idx.size(); i++)
            idx[i] = (int)i;
        std::stable_sort(idx.begin(), idx.end(), [&](int a, int b) { return -notes[a].on < -notes[b].on; });
        std::map<std::pair<long long, int>, double> seen;
        for (int i : idx) {
            const Ev &e = notes[i];
            auto k = std::make_pair(e.ch, e.note);
            auto it = seen.find(k);
            if (it != seen.end())
                next_same[NoteKey{e.ch, e.note, e.on}] = it->second;
            seen[k] = e.on;
        }
        // _vbase: each channel's median velocity, sorted()[len // 2]
        std::map<long long, std::vector<int>> vs;
        for (const Ev &e : notes)
            vs[e.ch].push_back(e.vel);
        for (auto &v : vs) {
            std::sort(v.second.begin(), v.second.end());
            vbase[v.first] = v.second[v.second.size() / 2];
        }
        // _SOST_HELD: each sostenuto span catches the keys down as it went down
        for (auto &c : ch)
            for (const Span &s : c.second.sost)
                for (const Ev &e : notes)
                    if (e.ch == c.first && e.on <= s.first && s.first < e.off) {
                        NoteKey k{e.ch, e.note, e.on};
                        auto it = sost_held.find(k);
                        sost_held[k] = pymax(s.second, it == sost_held.end() ? 0.0 : it->second);
                    }
    }

    // _F: this channel's 128-key table at t
    const std::vector<double> &table(long long c, double t) const
    {
        auto it = mts.find(c);
        if (it == mts.end() || it->second.empty())
            return freq;
        const auto &tl = it->second;
        int i = 0;
        for (int j = 0; j < (int)tl.size(); j++)        // bisect_right on the starts, of t + 1e-9
            if (tl[j].first <= t + 1e-9)
                i = j + 1;
        i -= 1;
        return tl[i > 0 ? i : 0].second;
    }

    // THE SECONDARY TUNING (FREQ_E: an 'indian' class's table, empty none),
    // and the raga in force (T.raga_sa_note, -1 none; T.raga_spec's swaras)
    std::vector<double> freq_e;
    std::map<long long, std::vector<unsigned char>> sym_drv;    // each mix channel's strings' driver (_SYM_CH)
    std::map<NoteKey, std::pair<double, double>> meend;         // _MEEND_AT: (its ratio at Note On, its row or -1)
    // MPE's MEMBER NOTES (_MPE_AT, _mpe_member): its ratio at Note On, its
    // row or -1, its manager (whose fader it rides)
    std::map<NoteKey, std::array<double, 3>> mpe;
    // MIDI 2.0's PER-NOTE PITCH (_PN_AT): its absolute pitch at Note On in
    // semitones (NAN none: the tuner's), its per-note bend's ratio, its row or -1
    std::map<NoteKey, std::array<double, 3>> pn;
    std::map<NoteKey, std::pair<double, double>> siren;         // _SIREN_AT: (its row, its rotor's end)
    std::map<NoteKey, double> siren_up;                         // ...its upper disc's row (the crank's)
    std::map<NoteKey, std::vector<double>> alias;               // _ALIAS_AT: its harmonics' rows (-1 none)
    // a part's insertion effect: (each mix channel's first effect note's onset, distance), in the note loop's order
    std::map<long long, std::vector<std::pair<double, double>>> efx_part;
    double gs_eq[4] = {0.0, 0.0, 0.0, 0.0};     // the file's GS EQ (gs_eq_gain), [0] 0 none
    std::set<long long> gs_eq_off;              // ...the parts that have it off
    // the file's GS delay (gsdelay.device, packed as NoteClass.dly_p) and its
    // outputs' places (K_GSPLACE); gs_dly_set 0 none
    int gs_dly_set = 0;
    // the drum instruments' own (dedit): (channel or -1, time, key or -1 a reset, parameter, value)
    struct DEd {
        long long ch;
        double t;
        int key, par, v;
    };
    std::vector<DEd> dedit;
    // drum_edit_at: what is in force for key `key` of channel ch at t -- a bit
    // a parameter set, v[par] its value
    int dst(long long c, int key, double t, int *v) const
    {
        int m = 0;
        for (int q = 0; q < 9; q++)
            v[q] = 0;
        for (const DEd &e : dedit) {
            if (e.t > t + 1e-9)
                break;
            if (e.ch != -1 && e.ch != c)
                continue;
            if (e.key < 0)
                m = 0;
            else if (e.key == key) {
                m |= 1 << e.par;
                v[e.par] = e.v;
            }
        }
        return m;
    }
    // ...and a USER SET's key's: its own settings, the file's over them
    // (pitch adding), as blockrender's _own -- else dst's alone
    int udst(const Ev &e, double t, int *v) const
    {
        int m = dst(e.ch, e.note, t, v);
        if (e.uq < 0)
            return m;
        int w[9];
        for (int q = 0; q < 9; q++)
            w[q] = (e.umask >> q) & 1 ? e.uv[q] : 0;
        if (m & 1)
            w[0] = ((e.umask & 1) ? e.uv[0] : 0) + v[0];
        for (int q = 1; q < 9; q++)
            if ((m >> q) & 1)
                w[q] = v[q];
        for (int q = 0; q < 9; q++)
            v[q] = w[q];
        return m | e.umask;
    }
    double gs_dly[24] = {}, gs_dly_place[13] = {};
    // ITS PRESSURE (ats, pts): a channel's aftertouch (key -1), a key's polytouch, in message order
    std::map<std::pair<long long, int>, std::vector<std::pair<double, int>>> press;
    int raga_sa = -1;
    bool raga_on = false;
    std::vector<double> raga_sw;
    // NATURAL TUNINGS (blockrender.natural_for): a class with a natural tuner
    // plays its table at the render's A4 (name~Hz), on a channel whose tuning
    // the file does not own (the render's own table, not an MTS store) --
    // each named one made when the song is told (nv_song_natural), so a
    // note's table is a lookup: its class's code (tcode) 0 the channel's, 1
    // the Eastern (an 'indian' class), 2 + i natural table i
    bool natural_on = false;
    // ...UNTIL THE FILE's FIRST RESET (blockrender.natural_for's _RIG[4]; < 0: none): from it on
    // every part plays the render's tuner -- nv_song_natural_until, nv_midi_song
    double natural_until = -1.0;
    bool natural_vel_done = false;              // (nv_song_natural_vel: once)
    std::map<std::string, int> nat_ix;
    std::vector<std::vector<double>> nat;
    int tcode(const NoteClass *K) const
    {
        if (!K)
            return 0;
        if (K->indian)
            return 1;
        if (natural_on && K->ntuner[0]) {
            auto it = nat_ix.find(std::string(K->ntuner, strnlen(K->ntuner, sizeof K->ntuner)));
            if (it != nat_ix.end())
                return 2 + it->second;
        }
        return own_code(K);
    }
    // THE RIG's TUNER ON EACH INSTRUMENT's OWN OCTAVES (blockrender.natural_spec:
    // chains/<bridge>/own...): a piano class's table on its strings' law, at
    // the song's A4 -- made the first time a note asks (OWN_MAX of them, kept
    // where they are: a note's table is read while another class's is made)
    static const int OWN_MAX = 32;
    std::string own_rig;                            // (the rig's name, its pitch off; "" not own)
    mutable std::mutex own_mu;
    mutable std::map<std::string, int> own_ix;      // (a law token's table)
    mutable std::array<std::vector<double>, OWN_MAX> own_tab;
    mutable int own_n = 0;
    int own_code(const NoteClass *K) const;
    const std::vector<double> &note_table(long long c, double t, int code) const
    {
        if (code == 1)
            return !freq_e.empty() ? freq_e : table(c, t);
        const std::vector<double> &tab = table(c, t);
        if (code < 2 || (size_t)(code - 2) >= nat.size() + OWN_MAX)
            return tab;
        // (a channel the file has not retuned: the render's own table, or gm2's
        //  store as it starts -- its timeline's first)
        bool own = &tab == &freq;
        if (!own) {
            auto it = mts.find(c);
            own = it != mts.end() && !it->second.empty() && &tab == &it->second[0].second;
        }
        if (!own)
            return tab;
        if ((size_t)(code - 2) < nat.size() && natural_until >= 0.0 && t >= natural_until)
            return tab;                             // (a reset before it: the render's tuner)
        return (size_t)(code - 2) < nat.size() ? nat[(size_t)(code - 2)] : own_tab[(size_t)(code - 2) - nat.size()];
    }

    // _note_class_and_pitch for a melodic note with none of its extras (no
    // per-note pitch, MPE, meend, sounding octaves, scale or brass law): f0
    // A CLASS'S OWN SCALE (scale_cents, _note_class_and_pitch): the tonic the
    // table's tonic note x the sounding octaves x the bend x the octave
    // tuning, in that order; a degree the scale has, the tonic x its cents
    double scaled(long long c, int note, double on, const NoteClass *K, double f0) const
    {
        const int st = K->scale_tonic;
        double tonic = note_table(c, on, tcode(K))[st] * (K->sounding_oct != 0.0 ? pow(2.0, K->sounding_oct) : 1.0);
        auto b = btun.find(c);
        tonic = tonic * ((b != btun.end() && b->second != 0.0) ? b->second : 1.0);
        auto o = otun.find(c);
        tonic = tonic * ((o != otun.end() && !o->second.empty()) ? pow(2.0, o->second[st % 12] / 1200.0) : 1.0);
        for (int q = 0; q < K->scale_n; q++)
            if (K->scale_off[q] == note - st)
                return tonic * pow(2.0, K->scale_c[q] / 1200.0);
        return f0;
    }

    double pitch(long long c, int note, double on, int code = 0, double so = 0.0) const
    {
        // MIDI 2.0's per-note pitch is absolute and outranks the tuner, MTS and
        // the channel's scale (M2-104 7.4.15); its bend, the static bend and the
        // channel's tuning still offset it
        auto pq = pn.find(NoteKey{c, note, on});
        const bool own = pq != pn.end() && !std::isnan(pq->second[0]);
        double f0 = own ? 440.0 * pow(2.0, (pq->second[0] - 69.0) / 12.0) : note_table(c, on, code)[note];
        if (pq != pn.end())
            f0 *= pq->second[1];
        auto mp = mpe.find(NoteKey{c, note, on});
        if (mp != mpe.end())
            f0 *= mp->second[0];            // this note's own MPE bend at Note On
        auto me = meend.find(NoteKey{c, note, on});
        if (me != meend.end())
            f0 *= me->second.first;         // this note's meend at Note On
        if (so != 0.0)
            f0 *= pow(2.0, so);             // its voice's sounding octaves (a helicopter's rotor)
        auto b = btun.find(c);
        if (b != btun.end() && b->second != 0.0)
            f0 *= b->second;
        auto o = otun.find(c);
        if (o != otun.end() && !o->second.empty() && !own)
            f0 *= pow(2.0, o->second[note % 12] / 1200.0);
        return f0;
    }

    const Channel *get(long long c) const
    {
        auto it = ch.find(c);
        return it == ch.end() ? nullptr : &it->second;
    }

    // _note_pedal, the sostenuto and all sound off on a note's key-up (the
    // one-shot extension and the choke are the caller's): its end.
    // damper_pedal: the voice has dampers; mcut: a mono note cut by the next.
    // *band: a half-pedalled note that meets the band (its damper track is
    // the caller's).
    // AN ORGAN's SUSTAIN at a key-up at t on channel c (blockrender, after _note_pedal):
    // the longest T60 of its sustain stops drawn then, 0 none
    double organ_sustain(long long c, double t) const
    {
        double best = 0.0;
        for (const Organ &o : organs) {
            if (o.ch != c || !o.spec->n_sus)
                continue;
            for (int q = 0; q < o.spec->n_sus; q++) {
                double cur = 0.0;
                for (auto &e : o.rank_ev[o.spec->sus_rank[q]]) {
                    if (e.first <= t)
                        cur = e.second;
                    else
                        break;
                }
                if (cur >= 0.5 && o.spec->sus_t60[q] > best)
                    best = o.spec->sus_t60[q];
            }
        }
        return best;
    }

    double note_off(long long c, int note, double on, double off, bool damper_pedal, bool mcut,
                    double retrigger_fade, bool *band) const
    {
        *band = false;
        const Channel *C = get(c);
        auto nx_it = next_same.find(NoteKey{c, note, on});
        bool has_nx = nx_it != next_same.end();
        double nx = has_nx ? nx_it->second : 0.0;
        // ...AN ORGAN's SUSTAIN (blockrender: its damper track, 70 dB in 70/60 of its T60)
        if (!damper_pedal && !mcut) {
            double t60 = organ_sustain(c, off);
            if (t60 > 0.0) {
                double land = off + t60 * 70.0 / 60.0;
                if (has_nx)
                    land = pymin(land, pymax(off, nx - retrigger_fade));
                if (land > off) {
                    *band = true;
                    off = land;
                }
            }
        }
        if (damper_pedal && !mcut && C && !C->pv_t.empty()) {
            const int top = 128;
            double land = C->damper_lands(off, note, top, total, band);
            if (has_nx && land > off)
                land = pymin(land, pymax(off, nx - retrigger_fade));
            if (!(land > off))
                *band = false;
            off = pymax(off, land);
        } else if (damper_pedal && !mcut) {
            double rel = C ? C->damper_falls(off) : off;
            if (rel > off) {
                if (has_nx)
                    rel = pymin(rel, pymax(off, nx - retrigger_fade));
                off = rel;
            }
        }
        auto sh = sost_held.find(NoteKey{c, note, on});
        if (sh != sost_held.end() && sh->second > off && damper_pedal && !mcut) {
            double h = sh->second;
            if (has_nx)
                h = pymin(h, pymax(off, nx - retrigger_fade));
            off = pymax(off, h);
        }
        bool has_sf = false;
        double sf = C ? C->sound_off(on, &has_sf) : 0.0;
        if (has_sf && sf < off)
            off = pymax(on + retrigger_fade, sf);
        return off;
    }
};

}  // namespace nv

extern "C" {

void *nv_song_new(void) { return new nv::Song(); }
void nv_song_live_template(void *s, int no_cut, int no_part_drones)
{
    ((nv::Song *)s)->no_cut = no_cut != 0;
    ((nv::Song *)s)->no_part_drones = no_part_drones != 0;
}
void nv_song_roll_first(void *s) { ((nv::Song *)s)->roll_first = true; }
void nv_song_free(void *s) { delete (nv::Song *)s; }

void nv_song_cc(void *s, long long ch, double t, int cc, int v)
{
    ((nv::Song *)s)->ch[ch].ccs.push_back(nv::CC{t, cc, v});
}

void nv_song_note(void *s, long long ch, int note, double on, double off, int vel, double v7, double v11,
                  double pan, double trim, int prog, int drum)
{
    ((nv::Song *)s)->notes.push_back(nv::Ev{ch, note, on, off, vel, v7, v11, pan, trim, prog, drum});
    ((nv::Song *)s)->wkeys[ch].push_back(note);
}

int nv_song_n_notes(void *s) { return (int)((nv::Song *)s)->notes.size(); }

// _prep_choir_parts' _tess: a channel's median key (the upper of two), in Hz
double nv_song_tess(void *s, long long ch)
{
    auto it = ((nv::Song *)s)->wkeys.find(ch);
    if (it == ((nv::Song *)s)->wkeys.end())
        return 0.0;
    std::vector<int> k = it->second;
    if (k.empty())
        return 0.0;
    std::sort(k.begin(), k.end());
    return 440.0 * pow(2.0, (k[k.size() / 2] - 69) / 12.0);
}

void nv_song_set_part(void *s, long long ch, int part) { ((nv::Song *)s)->parts[ch] = part; }

void nv_song_note_mono(void *s, int i, int mcut, int mslur)
{
    nv::Song *S = (nv::Song *)s;
    if (i >= 0 && i < (int)S->notes.size()) {
        S->notes[i].mcut = mcut;
        S->notes[i].mslur = mslur;
    }
}

void nv_song_gliss(void *s, const NoteClass *const *K) { ((nv::Song *)s)->gliss(K); }

int nv_song_drones(void *s, const NoteClass *const *K) { return ((nv::Song *)s)->drones(K); }

int nv_song_gliss_note(void *s, int i, double *out)
{
    const nv::Song *S = (nv::Song *)s;
    if (i < 0 || i >= (int)S->notes.size() || !S->notes[i].gl)
        return 0;
    const nv::Ev &e = S->notes[i];
    out[0] = e.gl_lv; out[1] = e.gl_sm; out[2] = e.gl_prev; out[3] = e.gl_dt;
    return 1;
}

int nv_song_mono(void *s, int i, int *mcut, int *mslur)
{
    const nv::Song *S = (nv::Song *)s;
    if (i < 0 || i >= (int)S->notes.size())
        return 0;
    *mcut = S->notes[i].mcut;
    *mslur = S->notes[i].mslur;
    return 1;
}

int nv_song_part(void *s, long long ch)
{
    const auto &m = ((nv::Song *)s)->parts;
    auto it = m.find(ch);
    return it == m.end() ? 0 : it->second;
}

// a sound controller (CC71-78) on channel ch at t, in the file's order; ch -1
// and cc -1: GM System On or GS Reset, every channel's back to 64
void nv_song_snd(void *s, long long ch, double t, int cc, int v)
{
    ((nv::Song *)s)->snd.push_back(nv::Song::Snd{ch, t, cc, v});
}

// whether channel ch has a sound controller of its own (CC71-78, or GS's
// sound NRPNs): a Moog there turns its knobs (moog.apply_gm, Python's)
int nv_song_snd_any(void *s, long long ch)
{
    for (const nv::Song::Snd &e : ((nv::Song *)s)->snd)
        if (e.ch == ch && e.cc >= 0)
            return 1;
    return 0;
}

// _kn_moves: whether channel ch's cutoff or resonance (CC74, CC71) changes
// after it is first set -- events at more than one time (to the microsecond)
int nv_song_snd_moves(void *s, long long ch)
{
    std::set<std::string> ts;           // (round(t, 6): the exact value's decimal, as %.6f is)
    const nv::Song *g = (nv::Song *)s;
    for (const nv::Song::Snd &e : g->snd)
        if (e.ch == ch && (e.cc == 71 || e.cc == 74)) {
            char b[64];
            snprintf(b, sizeof b, "%.6f", e.t);
            ts.insert(b);
        }
    auto cm = g->cmx.find(std::make_pair(3, ch));   // ...and the controller matrix's cutoff (_CMXEV['cutoff'])
    if (cm != g->cmx.end())
        for (const auto &e : cm->second) {
            char b[64];
            snprintf(b, sizeof b, "%.6f", e.first);
            ts.insert(b);
        }
    return ts.size() > 1;
}

// A MOOG NOTE's layer's filter row (moog.ft_row, its slot 9 the layer's), on
// channel ch with knob row kn: the knob row found or added for the channel
// (_MOOG_KROW) and set in slot 9, the filter row added. The next filter row's
// index, before: nv_song_moog_n
int nv_song_moog_n(void *s) { return (int)((nv::Song *)s)->mft.size(); }

// a Moog row's 30 values (FT), 0 where there is no row i
int nv_song_moog_ft(void *s, int i, double *out)
{
    const nv::Song *S = (nv::Song *)s;
    if (i < 0 || i >= (int)S->mft.size())
        return 0;
    for (int j = 0; j < 30; j++)
        out[j] = S->mft[i][j];
    return 1;
}

void nv_song_moog_add(void *s, long long ch, const double *ft, const double *kn, const MoogLayer *L, double a0,
                      double toff, double end)
{
    nv::Song *g = (nv::Song *)s;
    g->mlay.push_back(L);
    g->mspan.push_back({a0, toff, end});
    std::array<double, 9> k;
    std::copy(kn, kn + 9, k.begin());
    auto key = std::make_pair(ch, k);
    auto it = g->mkrow.find(key);
    int row;
    if (it == g->mkrow.end()) {
        row = (int)g->mkn.size();
        g->mkrow[key] = row;
        g->mkn.push_back(k);
    } else {
        row = it->second;
    }
    std::array<double, 30> f;
    std::copy(ft, ft + 30, f.begin());
    f[9] = (double)row;
    g->mft.push_back(f);
}

// ...A MOVING CHANNEL's (_kn_moves): the filter row on the knob row of its
// channel, class (cls) and layer, made the first time -- the base panel L's
// knobs as the channel's sound controls stand at 0 and at each of its
// events and GM resets (_kn_at: their offsets and the class's bias, those it
// answers, mask), each at its grid point (int(t * sr) // 128)
void nv_song_moog_add_moving(void *s, long long ch, const double *ft, const MoogLayer *L, const void *cls,
                             int layer, const double *bias, int mask, double sr, double a0, double toff, double end)
{
    nv::Song *g = (nv::Song *)s;
    auto key = std::make_tuple(ch, cls, layer);
    auto it = g->mkmove.find(key);
    int row;
    if (it == g->mkmove.end()) {
        auto kn_at = [&](double t) {
            double d[8];
            g->sound_at(ch, t, d);
            for (int q = 0; q < 8; q++) {
                d[q] += bias[q];
                if (!((mask >> q) & 1))
                    d[q] = 0.0;
            }
            MoogLayer La;
            nv_moog_apply(L, d, &La);
            std::array<double, 9> k;
            std::copy(La.kn, La.kn + 9, k.begin());
            return k;
        };
        std::set<double> ts;
        bool own = false;
        for (const nv::Song::Snd &e : g->snd)
            own = own || e.ch == ch;
        for (const nv::Song::Snd &e : g->snd)
            if (e.ch == ch || (own && e.ch == -1 && e.cc == -1))
                ts.insert(e.t);
        auto cm = g->cmx.find(std::make_pair(3, ch));   // (the matrix's cutoff moves: _kts's)
        if (cm != g->cmx.end())
            for (const auto &e : cm->second)
                ts.insert(e.first);
        row = (int)g->mkn.size();
        g->mkmove[key] = row;
        std::array<double, 9> k0 = kn_at(0.0);
        g->mkn.push_back(k0);
        auto &tl = g->mkvar[row];
        tl.push_back(std::make_pair(0LL, k0));
        for (double t : ts)
            tl.push_back(std::make_pair((long long)(t * sr) / 128, kn_at(t)));
    } else {
        row = it->second;
    }
    g->mlay.push_back(L);
    g->mspan.push_back({a0, toff, end});
    std::array<double, 30> f;
    std::copy(ft, ft + 30, f.begin());
    f[9] = (double)row;
    g->mft.push_back(f);
}

// A NOTE'S LAYER THROUGH THE MF-104M (_MF104): its rows [r0, r1) and its panel;
// the i-th of them (returns 0 past the last; i < 0: how many)
void nv_song_add_mf104(void *s, long long r0, long long r1, const MoogLayer *L)
{
    ((nv::Song *)s)->mf104.push_back(nv::Song::Mf{r0, r1, L});
}

int nv_song_mf104(void *s, int i, long long *r0, long long *r1, const MoogLayer **L)
{
    nv::Song *g = (nv::Song *)s;
    if (i < 0)
        return (int)g->mf104.size();
    if (i >= (int)g->mf104.size())
        return 0;
    *r0 = g->mf104[i].r0;
    *r1 = g->mf104[i].r1;
    *L = g->mf104[i].L;
    return 1;
}

// A REPEAT's filter row (mf104.expand's dup_fx, _prep_delays' _mf_dup): -1
// where row fx's note has no pitch or shape rows (the repeat keeps fx), else
// a copy of it -- one a (fx, D), D / mf104.GRID grid points later
int nv_song_moog_dup(void *s, int fx, long long d)
{
    nv::Song *g = (nv::Song *)s;
    if (fx < 0 || fx >= (int)g->mft.size())
        return -1;
    const int fl = (int)(float)g->mft[fx][12];
    if (!(fl & (1 | 14)))
        return -1;
    auto key = std::make_pair(fx, d);
    auto it = g->mdupk.find(key);
    if (it != g->mdupk.end())
        return it->second;
    const long long gq = d / 128;           // (d // mf104.GRID: d a whole number of them)
    const int r = (int)g->mft.size();
    g->mft.push_back(g->mft[fx]);
    g->mlay.push_back(g->mlay[fx]);
    g->mspan.push_back(g->mspan[fx]);
    g->mdup[r] = {fx, fl & 1 ? gq : 0, fl & 14 ? gq : 0};
    g->mdupk[key] = r;
    return r;
}

// ...and whether row r is one: its parent, its pitch rows' offset and its shape rows'
int nv_song_moog_dup_of(void *s, int r, int *parent, long long *gp, long long *gs)
{
    nv::Song *g = (nv::Song *)s;
    auto it = g->mdup.find(r);
    if (it == g->mdup.end())
        return 0;
    *parent = (int)it->second[0];
    *gp = it->second[1];
    *gs = it->second[2];
    return 1;
}

// filter row i's panel (*L) and its note's onset, release and end (a0t[3])
int nv_song_moog_rows(void *s, int i, const MoogLayer **L, double *a0t)
{
    nv::Song *g = (nv::Song *)s;
    if (i < 0 || i >= (int)g->mlay.size())
        return 0;
    *L = g->mlay[i];
    for (int q = 0; q < 3; q++)
        a0t[q] = g->mspan[i][q];
    return 1;
}

// the filter rows and knob rows as the kernel reads them (float32, flat):
// how many filter rows, knob rows, and each knob row's entries (knk, from
// grid point kb0: one, a table with no moving row) -- a moving row's from
// its first change to the last of any (blockrender's KN), a constant row
// the same entry throughout; out NULL just counts
int nv_song_moog_tables(void *s, float *ft, float *kn, int *nkn, long *knk, long *kb0)
{
    nv::Song *g = (nv::Song *)s;
    long k0 = 0, nk = 1;
    if (!g->mkvar.empty()) {
        long long lo = 0, hi = 0;
        bool first = true;
        for (auto &rv : g->mkvar)
            for (size_t q = 1; q < rv.second.size(); q++) {
                long long gp = rv.second[q].first;
                lo = first || gp < lo ? gp : lo;
                hi = first || gp > hi ? gp : hi;
                first = false;
            }
        k0 = (long)std::max(0LL, lo - 1);
        nk = (long)(hi - k0 + 1);
    }
    if (ft)
        for (size_t r = 0; r < g->mft.size(); r++)
            for (int j = 0; j < 30; j++)
                ft[30 * r + j] = (float)g->mft[r][j];
    if (kn) {
        for (size_t r = 0; r < g->mkn.size(); r++)
            for (long e = 0; e < nk; e++)
                for (int j = 0; j < 9; j++)
                    kn[(r * nk + e) * 9 + j] = (float)g->mkn[r][j];
        for (auto &rv : g->mkvar) {
            const auto &tl = rv.second;
            float *row = kn + (size_t)rv.first * nk * 9;
            std::array<double, 9> cur = tl[0].second;
            for (auto &e : tl)
                if (e.first <= k0)
                    cur = e.second;
            for (long e = 0; e < nk; e++)
                for (int j = 0; j < 9; j++)
                    row[e * 9 + j] = (float)cur[j];
            for (auto &e : tl)
                if (e.first > k0)
                    for (long x = e.first - k0; x < nk; x++)
                        for (int j = 0; j < 9; j++)
                            row[x * 9 + j] = (float)e.second[j];
        }
    }
    *nkn = (int)g->mkn.size();
    *knk = nk;
    *kb0 = k0;
    return (int)g->mft.size();
}

// CC71-78's d in force on channel ch at t (d[0] CC71's), 0 none
void nv_song_sound(void *s, long long ch, double t, double *d) { ((nv::Song *)s)->sound_at(ch, t, d); }

// THE CONTROLLER MATRIX's sums as they move (the reader's): kind, channel, time, value
void nv_song_cmx(void *s, int kind, long long ch, double t, double v)
{
    ((nv::Song *)s)->cmx[std::make_pair(kind, ch)].push_back(std::make_pair(t, v));
}

// numpy's default_rng(seed).standard_normal(n) (native/npyrandom.c)
extern "C" void nv_npy_normals(unsigned long long seed, long n, double *out);

// A REGISTERED ORGAN on channel ch (_prep_organ_rows, in its order: the
// channels as ch_progs has them, each its organs as its programs bring
// them), its table spec; prog_organ[program]: each program's organ, NULL
// none (the recalls). Its registration's events, from the finished song
// each variation slot's organ (n of them: its tone's class's, NULL none)
void nv_song_slot_organs(void *s, int n, const OrganSpec *const *so)
{
    ((nv::Song *)s)->slot_organ.assign(so, so + n);
}

// ...and each slot's every organ (n slots; slot i's from off[i] to off[i + 1] of og)
void nv_song_slot_orgs(void *s, int n, const int *off, const OrganSpec *const *og)
{
    nv::Song *S = (nv::Song *)s;
    S->slot_orgs.assign(n, {});
    for (int i = 0; i < n; i++)
        S->slot_orgs[i].assign(og + off[i], og + off[i + 1]);
}

void nv_song_organ(void *s, long long ch, const OrganSpec *spec, const OrganSpec *const *prog_organ)
{
    nv::Song *S = (nv::Song *)s;
    for (int p = 0; p < 128; p++)
        S->prog_organ[p] = prog_organ[p];
    S->organ_add(ch, spec, prog_organ);
}

int nv_song_n_organs(void *s) { return (int)((nv::Song *)s)->organs.size(); }

// THE ORGAN CONSOLE (nvrender's console pass): one holder of pipe-key note
// (home, pkey, on) -- its pipe's rank, the route's stop and tab (-1 none),
// its key's span; the note's own span (on, off)
void nv_song_console_hold(void *s, long long home, int pkey, double on, double off, int prank, int stop, int tab,
                          double h0, double h1)
{
    nv::Song *S = (nv::Song *)s;
    nv::NoteKey k{home, pkey, on};
    auto it = S->con_of.find(k);
    if (it == S->con_of.end()) {
        nv::Song::ConNote c;
        c.home = home;
        c.pkey = pkey;
        c.on = on;
        c.off = off;
        it = S->con_of.emplace(k, S->cons.size()).first;
        S->cons.push_back(c);
    }
    S->cons[it->second].h.push_back(nv::Song::ConHold{prank, stop, tab, h0, h1});
}

// _prep_console_rows, the organs made: each pipe-key note's ranks -- unheld
// (skipped), one holder on its own stop over the note's span (that stop's
// row), else a row of its own (filled by nv_song_organ_rows) -- and their
// events (_route_events). Before nv_song_n_grows is read.
void nv_song_console_prep(void *s)
{
    nv::Song *S = (nv::Song *)s;
    for (auto &cn : S->cons) {
        for (size_t oi = 0; oi < S->organs.size(); oi++)
            if (S->organs[oi].ch == cn.home && S->organs[oi].spec->console) {
                cn.org = (int)oi;
                break;
            }
        if (cn.org < 0)
            continue;
        const nv::Song::Organ &o = S->organs[(size_t)cn.org];
        const int nr = o.spec->n_rank;
        cn.gr.assign(nr, -1);
        cn.fill.assign(nr, 0);
        cn.has_ev.assign(nr, 0);
        cn.ev.assign(nr, {});
        for (int ri = 0; ri < nr; ri++) {
            if (o.spec->rank[ri].n_ratio == 0) {
                cn.gr[ri] = o.g0 + ri;          // (a pipeless stop -- a Tremulant, a coupler's tab: the console's)
                continue;
            }
            std::vector<const nv::Song::ConHold *> hs;
            for (const auto &h : cn.h)
                if (h.prank == ri)
                    hs.push_back(&h);
            if (hs.empty()) {
                cn.has_ev[ri] = 1;
                cn.ev[ri].push_back(std::make_pair(0.0, 0.0));
                continue;                       // (unheld: skipped, gate -1)
            }
            if (hs.size() == 1 && hs[0]->stop == ri && hs[0]->tab < 0 && hs[0]->h0 <= cn.on && hs[0]->h1 >= cn.off) {
                cn.gr[ri] = o.g0 + ri;          // (one holder on its own stop, the note's span: its row)
                continue;
            }
            cn.gr[ri] = S->n_grows++;
            cn.fill[ri] = 1;
            cn.has_ev[ri] = 1;
            // _route_events: its holders' largest target at every change in the note
            std::vector<double> ts{cn.on};
            for (auto *h : hs) {
                for (auto &x : o.rank_ev[h->stop])
                    if (cn.on < x.first && x.first < cn.off)
                        ts.push_back(x.first);
                if (h->tab >= 0)
                    for (auto &x : o.rank_ev[h->tab])
                        if (cn.on < x.first && x.first < cn.off)
                            ts.push_back(x.first);
                if (h->h0 > cn.on)
                    ts.push_back(h->h0);
                if (h->h1 < cn.off)
                    ts.push_back(h->h1);
            }
            std::sort(ts.begin(), ts.end());
            ts.erase(std::unique(ts.begin(), ts.end()), ts.end());
            auto at = [](const std::vector<std::pair<double, double>> &ev, double t) {
                double cur = 0.0;
                for (auto &x : ev) {
                    if (x.first > t)
                        break;
                    cur = x.second;
                }
                return cur;
            };
            auto &out = cn.ev[ri];
            for (double t : ts) {
                double v = 0.0;
                for (auto *h : hs) {
                    if ((h->h0 > cn.on && t < h->h0) || (h->h1 < cn.off && t >= h->h1))
                        continue;
                    double g = at(o.rank_ev[h->stop], t);
                    if (h->tab >= 0)
                        g *= at(o.rank_ev[h->tab], t);
                    v = std::max(v, g);
                }
                if (out.empty() || out.back().second != v)
                    out.push_back(std::make_pair(t, v));
            }
            if (!out.empty() && out[0].first > 0.0)
                out[0].first = 0.0;             // (from time 0, as registration's events)
        }
    }
}

// whether an organ's tremolo would sound -- its Tremolo stop drawn at any
// time, or its wheel's on a channel that moves CC1 (tremolo.expand, Python's)
int nv_song_organ_tremolo(void *s)
{
    nv::Song *S = (nv::Song *)s;
    for (const auto &o : S->organs) {
        if (o.spec->htrem_rank >= 0)
            for (auto &x : o.rank_ev[o.spec->htrem_rank])
                if (x.second >= 0.5)
                    return 1;
        int v;
        if (o.spec->wheel_trem > 0.0 && nv_song_first_cc(s, o.ch, NV_CC_TREMOLO, &v))
            return 1;
    }
    return 0;
}

// note i's program trim (the factor its channel volume carries)
double nv_song_note_trim(void *s, int i) { return ((nv::Song *)s)->notes[i].trim; }
int nv_song_n_grows(void *s) { return ((nv::Song *)s)->n_grows; }

// the wind rows from row0 (_prep_chest_wind's channels, a row a family): how many
int nv_song_organ_wind_rows(void *s, int row0) { return ((nv::Song *)s)->organ_wind_rows(row0); }

// channel ch's organ's wind rows into out (up to cap): how many
int nv_song_wind_rows_of(void *s, long long ch, int *out, int cap)
{
    const std::vector<int> w = ((nv::Song *)s)->wind_rows_of(ch);
    for (int i = 0; i < (int)w.size() && i < cap; i++)
        out[i] = w[i];
    return (int)w.size();
}

// (a note's own row, a wind row) -> their product's row (_prep_wind_combos)
void nv_song_wind_combo(void *s, long long base, long long wind, long long row)
{
    ((nv::Song *)s)->wcombo[std::make_pair(base, wind)] = row;
}

// THE ORGANS' ROWS, the song's length known: each rank's gate and each
// organ's swell (onepole_blocks of their events, nblk each, in G and S);
// sh the swell law (_prep_swell_law: the first organ's whose floor is under
// 1, else the last's; sh left as given with none) -- ONE LAW A RENDER, EVERY
// ORGAN ITS OWN LEVEL: an organ whose law is another has its row re-mapped
// so the law gives the level its own would,
//     L = f_i + (1 - f_i) s^p_i,   s' = ((L - f_g) / (1 - f_g))^(1/p_g)
// (open where the law has no range)
int nv_song_organ_rows(void *s, long nblk, int blk, double sr, double tau, float *G, float *S, double *sh)
{
    nv::Song *Sg = (nv::Song *)s;
    const double *law = nullptr, *first = nullptr;
    std::vector<std::pair<long, const double *>> laws;      // (its swell row, its law), in the organs' order
    for (auto &o : Sg->organs) {
        for (int ri = 0; ri < o.spec->n_rank; ri++)
            nv::Song::onepole(o.rank_ev[ri], nblk, blk, sr, tau, G + (long)(o.g0 + ri) * nblk);
        nv::Song::onepole(o.swell_ev, nblk, blk, sr, tau, S + (long)o.cr * nblk);
        if (o.spec->n_box > 0) {
            // THE SWELL BOXES: each pedal's travel kept for its box, the
            // kernel's whole-organ shutter left open (ones, no law)
            float *row = S + (long)o.cr * nblk;
            for (int b = 0; b < o.spec->n_box && b < NV_MAX_BOX; b++) {
                o.box[b].assign((size_t)nblk, 1.0f);
                nv::Song::onepole(o.box_ev[b], nblk, blk, sr, tau, o.box[b].data());
            }
            o.box_sr = sr;
            o.box_blk = blk;
            for (long q = 0; q < nblk; q++)
                row[q] = 1.0f;
            continue;
        }
        if (!o.spec->swells)
            continue;
        law = o.spec->swell_law;
        laws.emplace_back((long)o.cr, law);
        if (!first && law[0] < 1.0)
            first = law;
    }
    // THE CONSOLE's PIPE-KEY NOTES' OWN GATES (_prep_console_rows): each the
    // largest of its holders' -- the stop's row times its tab's, times its
    // key's window (a one-pole) where that edge is not the note's -- in float,
    // as numpy's float32 rows
    for (const auto &cn : Sg->cons) {
        if (cn.org < 0)
            continue;
        const nv::Song::Organ &o = Sg->organs[(size_t)cn.org];
        std::vector<float> w((size_t)nblk);
        for (int ri = 0; ri < (int)cn.fill.size(); ri++) {
            if (!cn.fill[ri])
                continue;
            float *row = G + (long)cn.gr[ri] * nblk;
            bool firsth = true;
            for (const auto &h : cn.h) {
                if (h.prank != ri)
                    continue;
                const float *gs = G + (long)(o.g0 + h.stop) * nblk;
                const float *gt = h.tab >= 0 ? G + (long)(o.g0 + h.tab) * nblk : nullptr;
                const bool win = h.h0 > cn.on || h.h1 < cn.off;
                if (win) {
                    std::vector<std::pair<double, double>> we{std::make_pair(0.0, h.h0 > cn.on ? 0.0 : 1.0)};
                    if (h.h0 > cn.on)
                        we.push_back(std::make_pair(h.h0, 1.0));
                    if (h.h1 < cn.off)
                        we.push_back(std::make_pair(h.h1, 0.0));
                    nv::Song::onepole(we, nblk, blk, sr, tau, w.data());
                }
                for (long b = 0; b < nblk; b++) {
                    float g = gs[b];
                    if (gt)
                        g = g * gt[b];
                    if (win)
                        g = g * w[(size_t)b];
                    row[b] = firsth ? g : std::max(row[b], g);
                }
                firsth = false;
            }
        }
    }
    const double *use = first ? first : law;
    if (use) {
        for (int q = 0; q < 4; q++)
            sh[q] = use[q];
        const double fg = use[0], pg = use[1];
        auto clip = [](double x) { return x < 0.0 ? 0.0 : (x > 1.0 ? 1.0 : x); };
        for (auto &lw : laws) {
            const double fi = lw.second[0], pi = lw.second[1];
            if (fi == fg && pi == pg)
                continue;
            float *row = S + lw.first * nblk;
            for (long q = 0; q < nblk; q++) {
                double L = fi + (1.0 - fi) * pow(clip((double)row[q]), pi);
                row[q] = fg < 1.0 ? (float)pow(clip((L - fg) / (1.0 - fg)), 1.0 / pg) : 1.0f;
            }
        }
    }
    return 0;
}

static double wind_sat(double x, double m) { return m > 0.0 ? m * tanh(x / m) : x; }

// THE CHEST'S WIND (_prep_chest_wind, wind.Wind.blocks, wind.pitch_level):
// for each channel organ_wind_rows gave rows, its pipes' demand under their
// gates (G), the pressure block by block -- the wander (numpy's normals,
// seeded by the channel), the sag and the regulator, the Tremulant -- and a
// row a family: its ratio (BR, nblk), its phase (BC, nblk) and its level at
// the block edges (BL, nblk + 1), in organ_wind_rows' order
// THE HARMONIUM'S WIND (_prep_harmonium_wind, wind.HarmoniumWind.blocks,
// wind.harmonium_rows): organ o's chest under its reeds' draw (each rank's
// stop's, under its gate), the feet (CC11, the Expression stop), the knees
// (CC21/22) -- its rows from `row` on, its halves' edges kept for its notes
static void harmonium_edges(nv::Song *Sg, const nv::Song::Organ &o, long nblk, int blk, double sr, const float *G,
                            std::vector<double> &edge, std::vector<double> &pts)
{
    const OrganSpec *sp = o.spec;
    // the feet's aim, the Expression, the knees: a step a block (in_order: by time, stably)
    std::vector<double> e11(nblk, 127 / 127.0);
    std::vector<double> knee((size_t)nblk * 2, INFINITY);
    const nv::Channel *C = Sg->get(o.ch);
    if (C) {
        std::vector<nv::CC> ev(C->ccs.begin(), C->ccs.end());
        std::stable_sort(ev.begin(), ev.end(), [](const nv::CC &a, const nv::CC &b) { return a.t < b.t; });
        for (const nv::CC &e : ev) {
            int k = e.cc == 21 ? 0 : (e.cc == 22 ? 1 : -1);
            if (e.cc != 11 && e.cc != 121 && k < 0)
                continue;
            double v = k < 0 ? (e.cc == 11 ? e.v : 127) / 127.0 : nv_hknee(sp, e.v);
            for (long b = 0; b < nblk; b++)
                if (((double)b + 0.5) * blk / sr >= e.t) {
                    if (k < 0)
                        e11[b] = v;
                    else
                        knee[(size_t)b * 2 + k] = v;
                }
        }
    }
    std::vector<double> expr(nblk, 0.0);
    if (sp->expr_rank >= 0)
        for (auto &e : o.rank_ev[sp->expr_rank])
            for (long b = 0; b < nblk; b++)
                if (((double)b + 0.5) * blk / sr >= e.first)
                    expr[b] = e.second;
    // the reeds' draw at the reference, each half's, under each stop's gate
    std::vector<double> q7((size_t)nblk * 2, 0.0);
    for (const auto &e : Sg->notes) {
        if (e.ch != o.ch || Sg->porg(e) != sp)
            continue;
        double f = 440.0 * pow(2.0, (e.note - 69) / 12.0);
        long b0 = std::min(nblk, (long)(e.on * sr / blk)), b1 = std::min(nblk, (long)(e.off * sr / blk) + 1);
        if (b1 <= b0)
            continue;
        for (int ri = 0; ri < sp->n_rank; ri++) {
            const OrganRank &rk = sp->rank[ri];
            if (rk.n_ratio == 0 || e.note < rk.lo || e.note > rk.hi)
                continue;
            const OrganPipe *q = &sp->pipe[sp->rank_hpipe[ri]];
            double d[8];
            for (int k = 0; k < rk.n_ratio; k++)
                d[k] = nv_hdraw(q, f * rk.ratio[k]);
            float wf = (float)pysum(d, rk.n_ratio);
            const float *g = G + (long)(o.g0 + ri) * nblk;
            int h = sp->rank_half[ri];
            for (long b = b0; b < b1; b++)
                q7[(size_t)b * 2 + h] += (double)(wf * g[b]);
        }
    }
    // the chest
    NvHWind w;
    nv_hwind_init(&w, sp);
    edge.assign((size_t)(nblk + 1) * 2, 0.0);
    pts.assign((size_t)nblk * 2 * 9, 0.0);
    for (long b = 0; b < nblk; b++) {
        double out[2];
        double aim = nv_haim(sp, e11[b], expr[b] >= 0.5);
        nv_hwind_step(&w, sp, &q7[(size_t)b * 2], aim, expr[b] >= 0.5, &knee[(size_t)b * 2], out);
        for (int h = 0; h < 2; h++) {
            double e0 = w.edge[h];
            edge[(size_t)b * 2 + h] = e0;
            for (int j = 0; j <= 8; j++)
                pts[((size_t)b * 2 + h) * 9 + j] = e0 + (out[h] - e0) * (j / 8.0);
        }
        w.edge[0] = out[0];
        w.edge[1] = out[1];
    }
    edge[(size_t)nblk * 2] = w.edge[0];
    edge[(size_t)nblk * 2 + 1] = w.edge[1];
    Sg->hedge[o.ch] = edge;
    Sg->hw_nblk = nblk;
    Sg->hw_blk = blk;
    Sg->hw_sr = sr;
}

static int harmonium_wind(nv::Song *Sg, const nv::Song::Organ &o, long nblk, int blk, double sr, const float *G,
                          float *BR, double *BC, float *BL, int row)
{
    const OrganSpec *sp = o.spec;
    std::vector<double> edge, pts;
    harmonium_edges(Sg, o, nblk, blk, sr, G, edge, pts);
    // each half's lids at each edge (harmonium_box_open: the Fortes, a step a block)
    std::vector<double> open_((size_t)(nblk + 1) * 2, 0.0);
    for (int h = 0; h < 2; h++) {
        std::vector<double> fx(nblk, 0.0), fe(nblk, 0.0);
        const int rr[2] = {sp->fixe_rank[h], sp->fexpr_rank[h]};
        for (int k = 0; k < 2; k++)
            if (rr[k] >= 0)
                for (auto &e : o.rank_ev[rr[k]])
                    for (long b = 0; b < nblk; b++)
                        if (((double)b + 0.5) * blk / sr >= e.first)
                            (k ? fe : fx)[b] = e.second;
        for (long b = 0; b <= nblk; b++) {
            long bb = std::min(b, nblk - 1);
            open_[(size_t)b * 2 + h] = nv_hbox_open(sp, edge[(size_t)b * 2 + h], fx[bb] >= 0.5, fe[bb] >= 0.5);
        }
    }
    // a row a (half, stop): its ratio, phase and level (harmonium_rows) -- a
    // back stop's times its box's
    std::vector<std::pair<int, int>> keys;
    for (int ri = 0; ri < sp->n_rank; ri++) {
        if (o.wrow[ri] < 0)
            continue;
        std::pair<int, int> k(sp->rank_half[ri], sp->rank_hpipe[ri]);
        if (std::find(keys.begin(), keys.end(), k) != keys.end())
            continue;
        keys.push_back(k);
        const OrganPipe *q = &sp->pipe[k.second];
        int h = k.first;
        float *R = BR + (long)row * nblk;
        double *Cc = BC + (long)row * nblk;
        float *L = BL + (long)row * (nblk + 1);
        double acc = 0.0;
        for (long b = 0; b < nblk; b++) {
            double sum = 0.0;
            for (int j = 0; j < 8; j++)
                sum = sum + nv_hratio(sp, q, pts[((size_t)b * 2 + h) * 9 + j]);
            R[b] = (float)(sum / 8.0);
            Cc[b] = acc;
            acc += ((double)R[b] - 1.0) * blk;
            L[b] = (float)(q->box_back ? nv_hlevel_gain(q, edge[(size_t)b * 2 + h])
                                             * nv_hbox_level(sp, open_[(size_t)b * 2 + h])
                                       : nv_hlevel_gain(q, edge[(size_t)b * 2 + h]));
        }
        L[nblk] = (float)(q->box_back ? nv_hlevel_gain(q, edge[(size_t)nblk * 2 + h])
                                            * nv_hbox_level(sp, open_[(size_t)nblk * 2 + h])
                                      : nv_hlevel_gain(q, edge[(size_t)nblk * 2 + h]));
        row++;
    }
    return row;
}

// THE HARMONIUMS' WIND BEFORE THE NOTES (Python builds the chests' wind before
// any note: harmonium_note_pressure reads it at each onset): each harmonium
// channel's halves' pressures, its ranks' gates made here as nv_song_organ_rows
// makes them
void nv_song_harmonium_pre(void *s, long nblk, int blk, double sr, double tau)
{
    nv::Song *Sg = (nv::Song *)s;
    // ...AND THE SWELL'S BOX BEFORE THE NOTES (Python keeps the pedal's travel
    // from registration_blocks, before any note: _note_sbox reads it at each
    // onset): the swell row as nv_song_organ_rows makes it, kept for the box
    for (auto &o : Sg->organs) {
        if (o.spec->n_box <= 0)
            continue;
        for (int b = 0; b < o.spec->n_box && b < NV_MAX_BOX; b++) {
            o.box[b].assign((size_t)nblk, 1.0f);
            nv::Song::onepole(o.box_ev[b], nblk, blk, sr, tau, o.box[b].data());
        }
        o.box_sr = sr;
        o.box_blk = blk;
    }
    std::set<long long> seen;
    std::vector<float> G;
    for (const auto &o : Sg->organs) {
        if (seen.count(o.ch))
            continue;
        seen.insert(o.ch);
        if (!o.spec->hwind)
            continue;
        if (G.empty()) {
            G.assign((size_t)std::max(1, Sg->n_grows) * nblk, 1.0f);
            for (const auto &q : Sg->organs)
                for (int ri = 0; ri < q.spec->n_rank; ri++)
                    nv::Song::onepole(q.rank_ev[ri], nblk, blk, sr, tau, G.data() + (long)(q.g0 + ri) * nblk);
        }
        std::vector<double> edge, pts;
        harmonium_edges(Sg, o, nblk, blk, sr, G.data(), edge, pts);
    }
}

void nv_song_organ_wind(void *s, long nblk, int blk, double sr, const float *G, float *BR, double *BC, float *BL)
{
    nv::Song *Sg = (nv::Song *)s;
    std::set<long long> seen;
    int row = 0;
    for (const auto &o : Sg->organs) {
        if (seen.count(o.ch))
            continue;
        seen.insert(o.ch);
        const OrganSpec *sp = o.spec;
        int any = 0;
        for (int ri = 0; ri < sp->n_rank; ri++)
            any |= o.wrow[ri] >= 0;
        if (!any)
            continue;
        if (sp->hwind) {
            row = harmonium_wind(Sg, o, nblk, blk, sr, G, BR, BC, BL, row);
            continue;
        }
        // the demand: every note of this organ's class on the channel, each rank
        // under its gate, on its own division's chest (tonelib.divisions)
        const int nd = sp->n_div > 1 ? sp->n_div : 1;
        std::vector<std::vector<double>> demd(nd, std::vector<double>(nblk + 1, 0.0));
        for (const auto &e : Sg->notes) {
            if (e.ch != o.ch || Sg->porg(e) != sp)
                continue;
            double f = 440.0 * pow(2.0, (e.note - 69) / 12.0);
            long b0 = std::min(nblk, (long)(e.on * sr / blk)), b1 = std::min(nblk, (long)(e.off * sr / blk) + 1);
            if (b1 <= b0)
                continue;
            // (a console's pipe-key note: its own gates, its pipes alone -- a pipe draws once)
            const nv::Song::ConNote *cn = Sg->con_find(e.ch, e.note, e.on);
            if (cn && cn->org < 0)
                cn = nullptr;
            for (int ri = 0; ri < sp->n_rank; ri++) {
                const OrganRank &rk = sp->rank[ri];
                if (rk.n_ratio == 0 || (cn && cn->gr[ri] < 0))
                    continue;
                double d[8];
                for (int q = 0; q < rk.n_ratio; q++)
                    d[q] = sp->draw_u[ri] * pow(std::max(f * rk.ratio[q], 8.0) / sp->unit_hz, sp->draw_e[ri]);
                double w = pysum(d, rk.n_ratio);
                const float *g = G + (long)(cn ? cn->gr[ri] : o.g0 + ri) * nblk;
                float wf = (float)w;        // (numpy: a Python float times a float32 row is float32)
                std::vector<double> &dem = demd[nd > 1 ? sp->rank_div[ri] : 0];
                for (long b = b0; b < b1; b++)
                    dem[b] += (double)(wf * g[b]);
            }
        }
        // the Tremulant's draw, a step a block
        std::vector<double> trem(nblk, 0.0), still(nblk, 0.0);
        if (sp->trem_rank >= 0)
            for (auto &e : o.rank_ev[sp->trem_rank])
                for (long b = 0; b < nblk; b++)
                    if (((double)b + 0.5) * blk / sr >= e.first)
                        trem[b] = e.second;
        // the pressure (Wind.blocks), SUB 8 points a block: a chest a division, the
        // first keeping the channel's seed, the Tremulant only on its divisions
        auto chest = [&](int dv, const std::vector<double> &dem, const std::vector<double> &trw) {
        std::vector<double> p((size_t)nblk * 9);
        std::vector<double> noise;
        if (sp->wander_rms > 0.0) {
            noise.resize(nblk);
            nv_npy_normals(0x5EED + (unsigned long long)(o.ch + 7919LL * dv), nblk, noise.data());
        }
        double w1 = 0.0, w2 = 0.0, s1 = 0.0, s2 = 0.0, d1 = 0.0, r1 = 0.0, te = 0.0, tph = 0.0;
        double vv = 0.0, vu = 0.0, vq = 0.0, vr = 0.0;
        double fx = 0.0, fu = 0.0, fq = 0.0, v_on = 0.0;    // (the flap; how long the valve has been drawn)
        bool was_on = false;
        auto dev = [&]() {
            double d = s1 - (sp->has_ra ? sp->reg_restore * r1 : 0.0);
            return wind_sat(d, sp->sag_max);
        };
        for (long b = 0; b < nblk; b++) {
            double w0 = w2;
            if (!noise.empty()) {
                w1 = sp->wa * w1 + (1.0 - sp->wa) * noise[b];
                w2 = sp->wa * w2 + (1.0 - sp->wa) * w1;
            }
            double s0 = dev();
            if (sp->sag_per_unit > 0.0) {
                double sn = sp->c1 * s1 + sp->c2 * s2 + sp->g * d1;
                s2 = s1;
                s1 = sn;
                d1 = dem[b] * sp->sag_per_unit;
                if (sp->has_ra)
                    r1 = sp->ra * r1 + (1.0 - sp->ra) * s1;
            }
            double sv1 = dev();
            bool on = trw[b] >= 0.5;
            if (on && !was_on && te < 1e-4)
                tph = 0.0;
            was_on = on;
            double tgt = on ? 1.0 : 0.0;
            double e0 = te;
            te = tgt + (te - tgt) * sp->tdecay;
            if (!on && te < 1e-6)
                te = 0.0;
            bool tr = e0 > 0.0 || te > 0.0;
            double tq[9];
            // WHICH tremulant (wind.Wind's tp): the flap's part (tf), then the valve's
            const int ti_ = on ? std::min(1 + sp->n_trem_more, (int)(trw[b] + 0.5)) - 1 : 0;
            const int ti = sp->t_kind[ti_] == 3 ? 0 : ti_;      // (a further one with no numbers of its own: the first's)
            const bool flap = sp->t_kind[ti] == 2;
            const double FL0[7] = {2.0 * M_PI * sp->f_hz, sp->f_zeta, sp->f_gain, sp->f_q0, sp->f_g, sp->f_unit, sp->f_leak};
            const double *FL = ti ? sp->t_flap[ti] : FL0;   // (the first's its own, which the VOICE knobs move)
            double tf[9];
            const bool has_tf = flap || fq > 0.0;
            if (has_tf) {                       // the flap, SUB steps; lifted, the fall dies away
                double dt = sp->blk_s / 8;
                tf[0] = -fq;
                double dn = FL[6] + FL[5] * dem[b];
                for (int j = 1; j <= 8; j++) {
                    if (flap) {
                        double w = FL[0];
                        fu += dt * (w * w * (FL[2] * (fq - FL[3]) - fx) - 2.0 * FL[1] * w * fu);
                        fx += dt * fu;
                        if (fx < 0.0) {
                            fx = 0.0;
                            fu = 0.0;
                        } else if (fx > 1.0) {
                            fx = 1.0;
                            fu = 0.0;
                        }
                        fq += dt * (dn - FL[4] * fx * sqrt(std::max(fq, 0.0)));
                        if (fq < 0.0)
                            fq = 0.0;
                    } else {
                        fx = 0.0;
                        fu = 0.0;
                        fq -= dt * fq / 0.06;
                        if (fq < 1e-9)
                            fq = 0.0;
                    }
                    tf[j] = -fq;
                }
            }
            const bool von = on && sp->t_kind[ti] == 1;
            v_on = von ? v_on + sp->blk_s : 0.0;
            // (the first's numbers the spec's own, which the VOICE knob moves; a further one's its set's)
            const double *VL = sp->t_valve[ti];
            const double tw_ = ti ? VL[0] : sp->v_w, tzeta_ = ti ? VL[1] : sp->v_zeta, tgain_ = ti ? VL[2] : sp->v_gain;
            const double tq0_ = ti ? VL[3] : sp->v_q0, ttau_ = ti ? VL[4] : sp->v_tau, tvent_ = ti ? VL[5] : sp->v_vent;
            const double vq0 = von && VL[6] > 0.0 ? tq0_ * std::min(1.0, v_on / VL[6]) : tq0_;
            if (sp->has_valve) {                // the Tremulant's valve, SUB steps (wind.Wind)
                double dt = sp->blk_s / 8;
                tq[0] = vq - (sp->has_vra ? sp->reg_restore * vr : 0.0);
                for (int j = 1; j <= 8; j++) {
                    if (von) {
                        double w = tw_;
                        vu += dt * (w * w * (tgain_ * (vq + vq0) - vv) - 2.0 * tzeta_ * w * vu);
                        vv += dt * vu;
                        if (vv < 0.0) {
                            vv = 0.0;
                            vu = 0.0;
                        } else if (vv > 1.0) {
                            vv = 1.0;
                            vu = 0.0;
                        }
                    } else {
                        vv = 0.0;
                        vu = 0.0;
                    }
                    vq += dt * (-vq / ttau_ - tvent_ * vv);
                    if (sp->has_vra) {
                        vr = sp->v_ra * vr + (1.0 - sp->v_ra) * vq;
                        tq[j] = vq - sp->reg_restore * vr;
                    } else {
                        tq[j] = vq;
                    }
                }
            }
            for (int j = 0; j <= 8; j++) {
                double fr = j / 8.0;
                double wv = (w0 + (w2 - w0) * fr) * (sp->wgain * sp->wander_rms);
                double sv = s0 + (sv1 - s0) * fr;
                double tv = 0.0;
                if (sp->has_valve) {
                    tv = tq[j];
                } else if (tr) {
                    double ev = e0 + (te - e0) * fr;
                    tv = sp->trem_depth * ev * sin(2.0 * M_PI * (tph + sp->trem_hz * sp->blk_s * fr));
                }
                p[(size_t)b * 9 + j] = 1.0 + wv - sv + tv + (has_tf ? tf[j] : 0.0);
            }
            tph = fmod(tph + sp->trem_hz * sp->blk_s, 1.0);
        }
        return p;
        };
        // (more tremulants: a division's chest shaken while any of its own is drawn)
        std::vector<std::vector<double>> tmore;
        for (int k = 0; k < sp->n_trem_more; k++) {
            tmore.emplace_back(nblk, 0.0);
            if (sp->trem_more_rank[k] >= 0)
                for (auto &e : o.rank_ev[sp->trem_more_rank[k]])
                    for (long b = 0; b < nblk; b++)
                        if (((double)b + 0.5) * blk / sr >= e.first)
                            tmore[k][b] = e.second;
        }
        std::vector<std::vector<double>> pd;
        for (int dv = 0; dv < nd; dv++) {
            const bool first = (sp->trem_div_mask >> dv) & 1 || nd == 1;
            std::vector<const std::vector<double> *> on;
            std::vector<double> onk;            // (WHICH: the row's value k + 2, wind.Wind's own numbers each)
            for (int k = 0; k < sp->n_trem_more; k++)
                if ((sp->trem_more_mask[k] >> dv) & 1 || nd == 1) {
                    on.push_back(&tmore[k]);
                    onk.push_back(k + 2.0);
                }
            if (on.empty()) {
                pd.push_back(chest(dv, demd[dv], first ? trem : still));
                continue;
            }
            std::vector<double> tw = first ? trem : still;
            for (size_t q = 0; q < on.size(); q++)
                for (long b = 0; b < nblk; b++)
                    tw[b] = std::max(tw[b], (*on[q])[b] * onk[q]);
            pd.push_back(chest(dv, demd[dv], tw));
        }
        // a row a (division, family) (pitch_level): the ratio, its phase, the level at the edges
        std::vector<std::tuple<int, double, double>> fams;
        for (int ri = 0; ri < sp->n_rank; ri++) {
            if (o.wrow[ri] < 0)
                continue;
            const int dv = nd > 1 ? sp->rank_div[ri] : 0;
            std::tuple<int, double, double> key(dv, sp->fam_a[ri], sp->fam_b[ri]);
            if (std::find(fams.begin(), fams.end(), key) != fams.end())
                continue;
            fams.push_back(key);
            const std::vector<double> &p = pd[dv];
            std::pair<double, double> ab(sp->fam_a[ri], sp->fam_b[ri]);
            float *R = BR + (long)row * nblk;
            double *Cc = BC + (long)row * nblk;
            float *L = BL + (long)row * (nblk + 1);
            double acc = 0.0;
            for (long b = 0; b < nblk; b++) {
                double sum = pow(p[(size_t)b * 9], ab.first);
                for (int j = 1; j < 8; j++)
                    sum = sum + pow(p[(size_t)b * 9 + j], ab.first);
                R[b] = (float)(sum / 8.0);
                Cc[b] = acc;
                acc += ((double)R[b] - 1.0) * blk;
                L[b] = (float)pow(p[(size_t)b * 9], ab.second);
            }
            L[nblk] = (float)pow(p[(size_t)(nblk - 1) * 9 + 8], ab.second);
            row++;
            const int sbx = nv_obox_of(sp, dv);
            if (o.wband[ri] && sbx >= 0 && !o.box[sbx].empty()) {
                // ITS DIVISION'S SWELL BOX (organ_box_gain): a row an octave
                // band, the first's ratio and phase, each edge its block's
                // opening at the band's centre
                std::vector<double> op((size_t)nblk + 1);
                for (long e = 0; e <= nblk; e++)
                    op[(size_t)e] = nv_obox_open((double)o.box[sbx][std::min(e, nblk - 1)]);
                std::vector<float> L0(L, L + nblk + 1);
                for (int k = 0; k < o.wband[ri]; k++) {
                    float *Rk = BR + (long)(row - 1 + k) * nblk;
                    double *Ck = BC + (long)(row - 1 + k) * nblk;
                    float *Lk = BL + (long)(row - 1 + k) * (nblk + 1);
                    if (k) {
                        std::copy(R, R + nblk, Rk);
                        std::copy(Cc, Cc + nblk, Ck);
                    }
                    for (long e = 0; e <= nblk; e++) {
                        double lv = pow(e < nblk ? p[(size_t)e * 9] : p[(size_t)(nblk - 1) * 9 + 8], ab.second);
                        Lk[e] = (float)(lv * nv_obox_gain(sp, sbx, sp->sb_fc[k], op[(size_t)e]));
                    }
                }
                row += o.wband[ri] - 1;
            }
        }
    }
}

// AN ORGAN NOTE'S RANKS (note i of the song; its organ's family): each
// rank's gate row, when it speaks (rank_speak_sec), whether it is drawn only
// after the key lifted, or pushed in before the key-up, and its bend row --
// its chest's wind where it has one, else the note's own (n->br); the swell
// row. 0 if its channel has no such organ
int nv_song_organ_note(void *s, int i, int family, NoteIn *n)
{
    const nv::Song *S = (nv::Song *)s;
    const nv::Ev &e = S->notes[i];
    const nv::Song::Organ *o = S->organ_of(e.ch, family);
    if (!o)
        return 0;
    double on = n->on, koff = n->key_off, br = n->br;
    // (its own row -- per-note pitch, MPE, a meend, the gesture, the breath --
    // not the fader's: a chest's wind row multiplies it, _prep_wind_combos)
    const long long bnote = n->br != n->fbr && n->br >= 0.0 ? (long long)n->br : -1;
    // (a console's pipe-key note: each rank its own gate and events, an unheld one skipped)
    const nv::Song::ConNote *cn = S->con_find(e.ch, e.note, e.on);
    if (cn && cn->org < 0)
        cn = nullptr;
    auto rev = [&](int ri) -> const std::vector<std::pair<double, double>> & {
        return cn && cn->has_ev[ri] ? cn->ev[ri] : o->rank_ev[ri];
    };
    for (int ri = 0; ri < o->spec->n_rank; ri++) {
        const auto &ev = rev(ri);
        n->rank_gr[ri] = cn && cn->gr[ri] >= 0 ? cn->gr[ri] : o->g0 + ri;
        // rank_speak_sec(events, on, 0.0)
        double cur = 0.0;
        for (auto &x : ev) {
            if (x.first <= on)
                cur = x.second;
            else
                break;
        }
        double sp = NAN;
        if (cur >= 0.5)
            sp = on + 0.0;
        else
            for (auto &x : ev)
                if (x.first > on && x.second >= 0.5) {
                    sp = x.first + 0.0;
                    break;
                }
        n->rank_sp[ri] = sp;
        n->rank_skip[ri] = !std::isnan(sp) && sp > on && sp >= koff;
        if (o->spec->rank[ri].only_drawn) {     // (nothing until its channel draws it: not there at all)
            bool any = false;
            for (auto &x : ev)
                any = any || x.second >= 0.5;
            if (!any)
                n->rank_skip[ri] = 1;
        }
        if (cn && o->spec->rank[ri].n_ratio && cn->gr[ri] < 0)
            n->rank_skip[ri] = 1;               // (a pipe this pipe-key note does not hold)
        double doff = 0.0;                      // (drawn at the key-up: its jack clicks)
        for (auto &x : ev) {
            if (x.first <= koff)
                doff = x.second;
            else
                break;
        }
        n->rank_drawn_off[ri] = doff >= 0.5;
        n->rank_rel1[ri] = 0;
        if (!std::isnan(sp)) {
            double drawn = 0.0;
            for (auto &x : ev) {
                if (x.first <= koff)
                    drawn = x.second;
                else
                    break;
            }
            n->rank_rel1[ri] = drawn < 0.5;
        }
        // (em.bend_row: a rank with pipes and the note in its range takes its
        // wind's row, and every rank after keeps it until the next does)
        const OrganRank &rk = o->spec->rank[ri];
        if (rk.n_ratio && e.note >= rk.lo && e.note <= rk.hi && o->wrow[ri] >= 0) {
            br = (double)o->wrow[ri];
            if (bnote >= 0) {
                auto wc = S->wcombo.find(std::make_pair(bnote, (long long)o->wrow[ri]));
                if (wc != S->wcombo.end())
                    br = (double)wc->second;
            }
        }
        n->rank_br[ri] = br;
    }
    // THE KEY'S GROOVE at its onset (tonelib.groove_pressure, line for line):
    // each rank's draw on this key, under its state at the onset, against the
    // key's draw with every stop out; 1 / (1 + r^2)
    for (int dv = 0; dv < NV_MAX_DIV; dv++)
        n->organ_groove[dv] = 1.0;
    for (int bx = 0; bx < NV_MAX_BOX; bx++) {     // (each box's shutters at its onset: _note_sbox)
        n->organ_sbox[bx] = 1.0;
        if (bx < o->spec->n_box && !o->box[bx].empty()) {
            long b = std::min((long)o->box[bx].size() - 1, (long)(e.on * o->box_sr / o->box_blk));
            double ob = nv_obox_open((double)o->box[bx][b]);
            n->organ_sbox[bx] = ob < 1.0 ? ob : 1.0;
        }
    }
    if (o->spec->groove_margin > 0.0) {
        const OrganSpec *gs = o->spec;
        const int nd = gs->n_div > 1 ? gs->n_div : 1;
        double f = 440.0 * pow(2.0, (e.note - 69) / 12.0);
        for (int dv = 0; dv < nd && dv < NV_MAX_DIV; dv++) {
            std::vector<double> qd, qf;
            for (int ri = 0; ri < gs->n_rank; ri++) {
                const OrganRank &rk = gs->rank[ri];
                if (!rk.n_ratio || !(e.note >= rk.lo && e.note <= rk.hi))
                    continue;
                if (nd > 1 && gs->rank_div[ri] != dv)
                    continue;                   // (another chest's groove)
                double d[8];
                for (int q = 0; q < rk.n_ratio; q++)
                    d[q] = gs->draw_u[ri] * pow(std::max(f * rk.ratio[q], 8.0) / gs->unit_hz, gs->draw_e[ri]);
                double w = pysum(d, rk.n_ratio);
                double cur = 0.0;
                for (auto &x : rev(ri)) {
                    if (x.first <= on)
                        cur = x.second;
                    else
                        break;
                }
                qf.push_back(w);
                qd.push_back(w * cur);
            }
            double sf = pysum(qf.data(), (int)qf.size());
            if (!(sf != 0.0)) { n->organ_groove[dv] = 1.0; continue; }   // (no pipe of this chest on the key)
            double rr = pysum(qd.data(), (int)qd.size()) / (gs->groove_margin * sf);
            n->organ_groove[dv] = 1.0 / (1.0 + rr * rr);
        }
    }
    n->organ_cr = o->cr;
    // a reed organ's effect stops at its onset (stop_drawn_at): the
    // Expression's bellows (the note's CC11), the Percussion
    auto drawn_at = [&](int ri) {
        if (ri < 0)
            return false;
        double cur = 0.0;
        for (auto &x : o->rank_ev[ri]) {
            if (x.first <= on)
                cur = x.second;
            else
                break;
        }
        return cur >= 0.5;
    };
    // a harmonium's wind at its onset (harmonium_note_pressure: its half's, Pa; NaN the reference)
    n->organ_hx = NAN;
    if (o->spec->hwind) {
        auto he = S->hedge.find(e.ch);
        if (he != S->hedge.end() && S->hw_blk > 0) {
            long b = std::min(S->hw_nblk, (long)(e.on * S->hw_sr / S->hw_blk));
            double p = he->second[(size_t)b * 2 + (e.note < o->spec->split ? 0 : 1)];
            if (p != o->spec->pres_ref)
                n->organ_hx = p;
        }
        // ...and its half's box (harmonium_note_box)
        int h = e.note < o->spec->split ? 0 : 1;
        n->organ_box = nv_hbox_open(o->spec, std::isnan(n->organ_hx) ? o->spec->pres_ref : n->organ_hx,
                                    drawn_at(o->spec->fixe_rank[h]), drawn_at(o->spec->fexpr_rank[h]));
        n->organ_meta = drawn_at(o->spec->meta_rank[h]);
    } else {
        n->organ_box = 0.0;
        n->organ_meta = 0;
    }
    n->organ_perc = drawn_at(o->spec->perc_rank);
    // ...and its Tremolo stop (_HTREM_CH: the notes struck with it drawn)
    if (S->htrem_note.size() < S->notes.size())
        S->htrem_note.resize(S->notes.size(), 0);
    S->htrem_note[i] = o->spec->expr_rank >= 0 && o->spec->htrem_depth > 0.0 && drawn_at(o->spec->htrem_rank);
    if (S->htrem_cfg.size() < S->notes.size())
        S->htrem_cfg.resize(S->notes.size());
    // (the note's own: _HT_ROWS keeps it -- its bellows quicker with the wind,
    // the feet's or the reservoir's, the treble half's its own)
    S->htrem_cfg[i] = {nv_htremolo_hz(o->spec, o->spec->htrem_hz,
                                      std::isnan(n->organ_hx) ? o->spec->pres_ref : n->organ_hx,
                                      e.note),
                       o->spec->htrem_depth};
    return 1;
}

// A LESLIE'S CHANNEL, as its first note on a rotating speaker arrives (kind:
// 1 starting on chorale, 2 on tremolo); a channel already there is left
void nv_song_add_leslie(void *s, long long ch, int kind)
{
    nv::Song *S = (nv::Song *)s;
    for (const auto &x : S->leslie)
        if (x.first == ch)
            return;
    S->leslie.push_back(std::make_pair(ch, kind));
}

// AN AMPLIFIER'S CHANNEL, as its first amplified note arrives (its voice's
// amp_drive, and whether the voice is on a rotor); a channel already there is left
void nv_song_add_amp(void *s, long long ch, double drive, int rotor, double reference, double imbalance,
                     double lv0)
{
    nv::Song *S = (nv::Song *)s;
    for (const auto &x : S->amp)
        if (x.first == ch)
            return;
    S->amp.push_back(std::make_pair(ch, std::make_pair(drive, rotor)));
    S->amp_cfg.push_back(std::make_pair(reference, imbalance));
    S->amp_lv0.push_back(lv0);
}

// A FILE'S CHAIN FIRST ON CHANNEL ch (_note_insertion_efx): its amp's
// reference, if it has one and it is not following yet, follows the
// channel's level steps -- base the reference over its level when it came
void nv_song_amp_steps(void *s, long long ch)
{
    nv::Song *S = (nv::Song *)s;
    auto st = S->fx_steps.find(ch);
    if (st == S->fx_steps.end())
        return;
    for (size_t k = 0; k < S->amp.size(); k++) {
        if (S->amp[k].first != ch)
            continue;
        if (S->amp_cfg[k].first != 0.0 && !S->amp_steps.count((int)k)) {
            double lv = S->amp_lv0[k] > 1e-12 ? S->amp_lv0[k] : 1e-12;
            S->amp_steps[(int)k] = std::make_pair(S->amp_cfg[k].first / lv, st->second);
        }
        return;
    }
}

// ...A PARALLEL TYPE's BRANCH B's (its virtual channel: _AMP_REF[_vc]): its
// reference follows its level steps from a base given whole (_ref * _cv0)
void nv_song_amp_steps_base(void *s, long long ch, double base)
{
    nv::Song *S = (nv::Song *)s;
    auto st = S->fx_steps.find(ch);
    if (st == S->fx_steps.end())
        return;
    for (size_t k = 0; k < S->amp.size(); k++)
        if (S->amp[k].first == ch) {
            S->amp_steps[(int)k] = std::make_pair(base, st->second);
            return;
        }
}

// amp channel k's reference steps: how many (0 none), base, starts, levels
int nv_song_amp_steps_of(void *s, int k, double *base, const double **starts, const double **levels)
{
    const nv::Song *S = (nv::Song *)s;
    auto it = S->amp_steps.find(k);
    if (it == S->amp_steps.end())
        return 0;
    *base = it->second.first;
    *starts = it->second.second.first.data();
    *levels = it->second.second.second.data();
    return (int)it->second.second.first.size();
}

void nv_song_fx(void *s, int nchain, const double *chains, int nnote, const int *note_fx, const unsigned char *first,
                const NoteClass *cab0, const NoteClass *cab1)
{
    nv::Song *S = (nv::Song *)s;
    S->fx.assign(chains, chains + (size_t)NV_FXN * nchain);
    S->note_fx.assign(note_fx, note_fx + nnote);
    S->fx_first.assign(first, first + nnote);
    S->fx_cab[0] = cab0;
    S->fx_cab[1] = cab1;
}

// note i's chain: its index (*chain its NV_FXN doubles), -1 none, -2 its part on the effect with none
int nv_song_note_fx(void *s, int i, const double **chain)
{
    const nv::Song *S = (nv::Song *)s;
    if (i < 0 || i >= (int)S->note_fx.size())
        return -1;
    int q = S->note_fx[i];
    if (q >= 0 && chain)
        *chain = S->fx.data() + (size_t)NV_FXN * q;
    return q;
}

int nv_song_note_fx_first(void *s, int i)
{
    const nv::Song *S = (nv::Song *)s;
    return i >= 0 && i < (int)S->fx_first.size() ? S->fx_first[i] : 0;
}

void nv_song_fx_place(void *s, const double *place, const double *pans)
{
    ((nv::Song *)s)->fx_place = place;
    ((nv::Song *)s)->fx_pans = pans;
}

const double *nv_song_fx_place_of(void *s, const double **pans)
{
    *pans = ((nv::Song *)s)->fx_pans;
    return ((nv::Song *)s)->fx_place;
}

const NoteClass *nv_song_fx_cab(void *s, int which)
{
    return which >= 1 && which <= 2 ? ((nv::Song *)s)->fx_cab[which - 1] : nullptr;
}

void nv_song_fx_steps(void *s, long long ch, int n, const double *starts, const double *levels)
{
    ((nv::Song *)s)->fx_steps[ch] = std::make_pair(std::vector<double>(starts, starts + n),
                                                   std::vector<double>(levels, levels + n));
}

// the amplifier channel k's reference peak (0 none) and its valve's imbalance
void nv_song_amp_cfg(void *s, int k, double *reference, double *imbalance)
{
    const nv::Song *S = (nv::Song *)s;
    *reference = S->amp_cfg[k].first;
    *imbalance = S->amp_cfg[k].second;
}

// the amplifier channel k's drive (*ch, *rotor), or how many with k < 0
double nv_song_amp(void *s, int k, long long *ch, int *rotor)
{
    const nv::Song *S = (nv::Song *)s;
    if (k < 0)
        return (double)S->amp.size();
    *ch = S->amp[k].first;
    *rotor = S->amp[k].second.second;
    return S->amp[k].second.first;
}

// A VOICE'S TREMOLO on a channel (rate, depth, stereo, scatter), the first
// to arrive; a channel already set is left
void nv_song_add_trem(void *s, long long ch, const double *cfg)
{
    nv::Song *S = (nv::Song *)s;
    for (const auto &x : S->trems)
        if (x.first == ch)
            return;
    S->trems.push_back(std::make_pair(ch, std::vector<double>(cfg, cfg + 4)));
}

// A CABINET on a channel (its first note's voice's); a channel already set is left
void nv_song_add_cab(void *s, long long ch, const NoteClass *k)
{
    nv::Song *S = (nv::Song *)s;
    for (const auto &x : S->cabs)
        if (x.first == ch)
            return;
    S->cabs.push_back(std::make_pair(ch, k));
}

// A CLAVINET's TONE ROCKERS on a channel (CLAV_TONE's index); a channel already set is left
void nv_song_add_clav(void *s, long long ch, int setting)
{
    nv::Song *S = (nv::Song *)s;
    for (const auto &x : S->clavs)
        if (x.first == ch)
            return;
    S->clavs.push_back(std::make_pair(ch, setting));
}

// the rockers: channels and settings; how many
int nv_song_clavs(void *s, long long *ch, int *setting, int cap)
{
    const nv::Song *S = (nv::Song *)s;
    int n = (int)S->clavs.size();
    for (int q = 0; q < n && q < cap; q++) {
        ch[q] = S->clavs[q].first;
        setting[q] = S->clavs[q].second;
    }
    return n;
}

// the cabinets: channels and the classes carrying them; how many
int nv_song_cabs(void *s, long long *ch, const NoteClass **k, int cap)
{
    const nv::Song *S = (nv::Song *)s;
    int n = (int)S->cabs.size();
    for (int q = 0; q < n && q < cap; q++) {
        ch[q] = S->cabs[q].first;
        k[q] = S->cabs[q].second;
    }
    return n;
}

// the voices' tremolos: channels and (rate, depth, stereo, scatter) each; how many
int nv_song_trems(void *s, long long *ch, double *cfg, int cap)
{
    const nv::Song *S = (nv::Song *)s;
    int n = (int)S->trems.size();
    for (int q = 0; q < n && q < cap; q++) {
        ch[q] = S->trems[q].first;
        std::copy(S->trems[q].second.begin(), S->trems[q].second.end(), cfg + 4 * q);
    }
    return n;
}

// the Leslie channel k's (its kind; *ch), or how many with k < 0
int nv_song_leslie(void *s, int k, long long *ch)
{
    const nv::Song *S = (nv::Song *)s;
    if (k < 0)
        return (int)S->leslie.size();
    *ch = S->leslie[k].first;
    return S->leslie[k].second;
}

// a channel's controller cc, in order (in_order): times and values, how many
int nv_song_ccs(void *s, long long ch, int cc, double *t, int *v, int cap)
{
    const nv::Channel *C = ((nv::Song *)s)->get(ch);
    int n = 0;
    if (!C)
        return 0;
    for (const nv::CC &e : C->ccs)
        if (e.cc == cc) {
            if (n < cap) {
                t[n] = e.t;
                v[n] = e.v;
            }
            n++;
        }
    return n;
}

// note i struck with its reed organ's Tremolo stop drawn
int nv_song_htrem(void *s, int i)
{
    const nv::Song *S = (nv::Song *)s;
    return i >= 0 && i < (int)S->htrem_note.size() && S->htrem_note[i];
}

void nv_song_add_htrem_rows(void *s, long long a, long long b, int note)
{
    nv::Song *Sn = (nv::Song *)s;
    Sn->htrem_rows_cfg.push_back(note >= 0 && note < (int)Sn->htrem_cfg.size() ? Sn->htrem_cfg[note]
                                                                             : std::array<double, 2>{0.0, 0.0});
    ((nv::Song *)s)->htrem_rows.push_back(std::make_pair(a, b));
}

// the stop's rows, [first, end) a note (ab: 2 each), how many
int nv_song_n_htrem_rows(void *s, long long *ab, int cap)
{
    const nv::Song *S = (nv::Song *)s;
    int n = (int)S->htrem_rows.size();
    for (int q = 0; q < n && q < cap; q++) {
        ab[2 * q] = S->htrem_rows[q].first;
        ab[2 * q + 1] = S->htrem_rows[q].second;
    }
    return n;
}

// ...and each one's setting: its note's stop's rate and depth (2 a span)
int nv_song_htrem_rows_cfg(void *s, double *cfg2, int cap)
{
    const nv::Song *S = (nv::Song *)s;
    int n = (int)S->htrem_rows_cfg.size();
    for (int q = 0; q < n && q < cap; q++) {
        cfg2[2 * q] = S->htrem_rows_cfg[q][0];
        cfg2[2 * q + 1] = S->htrem_rows_cfg[q][1];
    }
    return n;
}

// THE ORGANS' TREMOLOS (tremolo.expand's channels), each channel's
// (rate, depth, stereo, scatter) in cfg (4 a channel, ch[] its channel):
// which = 0 the Tremolo stops' (_HTREM_CH: the stop's rate and depth, mono),
// 1 the wheels' (_note_tremolo: the voice's tremolo at its depth times the
// channel's first CC1, none without one). How many.
int nv_song_organ_tremolos(void *s, int which, int *ch, double *cfg, int cap)
{
    nv::Song *S = (nv::Song *)s;
    int n = 0;
    for (const auto &o : S->organs) {
        const OrganSpec *sp = o.spec;
        double hz = 0.0, dep = 0.0, st = 0.0, sc = 0.0;
        if (which == 0) {
            if (sp->expr_rank < 0 || sp->htrem_depth <= 0.0)
                continue;
            hz = sp->htrem_hz;
            dep = sp->htrem_depth;
        } else {
            int v;
            if (sp->wheel_trem <= 0.0 || !nv_song_first_cc(s, o.ch, NV_CC_TREMOLO, &v))
                continue;
            hz = sp->wtrem_hz;
            dep = sp->wheel_trem * (v / 127.0);
            st = sp->wtrem_stereo ? 1.0 : 0.0;
            sc = sp->wtrem_scatter;
            if (dep <= 0.0)
                continue;
        }
        if (n < cap) {
            ch[n] = (int)o.ch;
            cfg[4 * n] = hz; cfg[4 * n + 1] = dep; cfg[4 * n + 2] = st; cfg[4 * n + 3] = sc;
        }
        n++;
    }
    return n;
}

// note i's glide: the key it glides from (-1 none), and through *cc5 the CC5 in force at its onset
int nv_song_glide(void *s, int i, int *cc5)
{
    const nv::Song *S = (nv::Song *)s;
    if (i < 0 || i >= (int)S->glide_src.size() || S->glide_src[i] < 0)
        return -1;
    *cc5 = S->cc5_at(S->notes[i].ch, S->notes[i].on);
    return S->glide_src[i];
}

// note i one of a gesture's strokes (_stroked)
int nv_song_stroked(void *s, int i) { return ((nv::Song *)s)->notes[i].stroked; }

// a jack's click rows, [first, end), its rank and offset (rel_jacks)
void nv_song_add_rel_jack(void *s, long long a, long long b, int rank, double jo)
{
    std::vector<double> &v = ((nv::Song *)s)->rel_jacks;
    v.push_back((double)a); v.push_back((double)b); v.push_back((double)rank); v.push_back(jo);
}

// a note's grains' rows, [first, end) (_GRAIN_ROWS); and all of them, n pairs into ab (NULL: count)
void nv_song_add_grain_rows(void *s, long long a, long long b)
{
    std::vector<long long> &v = ((nv::Song *)s)->grain_rows;
    v.push_back(a);
    v.push_back(b);
}

int nv_song_n_grain_rows(void *s, long long *ab, int cap)
{
    const std::vector<long long> &v = ((nv::Song *)s)->grain_rows;
    int n = (int)(v.size() / 2);
    for (int k = 0; ab && k < n && k < cap; k++) {
        ab[2 * k] = v[2 * k];
        ab[2 * k + 1] = v[2 * k + 1];
    }
    return n;
}

// a note's key-up rows, [first, end) (rel_rows)
void nv_song_add_rel_rows(void *s, long long a, long long b)
{
    std::vector<long long> &v = ((nv::Song *)s)->rel_rows;
    v.push_back(a);
    v.push_back(b);
}

int nv_song_n_rel_rows(void *s, long long *out, int cap)
{
    const std::vector<long long> &v = ((nv::Song *)s)->rel_rows;
    int n = (int)v.size() / 2;
    for (int k = 0; k < 2 * n && k < 2 * cap; k++)
        out[k] = v[k];
    return n;
}

int nv_song_n_rel_jacks(void *s, double *out, int cap)
{
    const std::vector<double> &v = ((nv::Song *)s)->rel_jacks;
    int n = (int)v.size() / 4;
    for (int k = 0; k < 4 * n && k < 4 * cap; k++)
        out[k] = v[k];
    return n;
}

// a note's push rows, [first, end), as nv_play made them (push_rows)
void nv_song_add_push_rows(void *s, long long a, long long b)
{
    ((nv::Song *)s)->push_rows.push_back(std::make_pair(a, b));
}

int nv_song_n_push_rows(void *s, long long *ab, int cap)
{
    const nv::Song *S = (nv::Song *)s;
    int n = (int)S->push_rows.size();
    for (int k = 0; k < n && k < cap; k++) {
        ab[2 * k] = S->push_rows[k].first;
        ab[2 * k + 1] = S->push_rows[k].second;
    }
    return n;
}

// the stroke notes' rows, [first, end), as nv_prepare found them
void nv_song_add_stroke_rows(void *s, long long a, long long b)
{
    ((nv::Song *)s)->stroke_rows.push_back(std::make_pair(a, b));
}

int nv_song_n_stroke_rows(void *s, long long *ab, int cap)
{
    const nv::Song *S = (nv::Song *)s;
    int n = (int)S->stroke_rows.size();
    for (int k = 0; k < n && k < cap; k++) {
        ab[2 * k] = S->stroke_rows[k].first;
        ab[2 * k + 1] = S->stroke_rows[k].second;
    }
    return n;
}

// note i as given: (channel, key, velocity, program, drum) ints; (on, off) doubles
void nv_song_layer_gains(void *s, const double *g)
{
    for (int i = 0; i < NV_VK_NLAYER; i++)
        ((nv::Song *)s)->lgain[i] = g[i];
}
void nv_song_vars(void *s, int nent, const int *nls, const int *ls, const double *trim, const int *gs, const int *gm2)
{
    nv::Song *g = (nv::Song *)s;
    g->vls.assign(nent, {});
    g->vtrim.assign(trim, trim + nent);
    for (int e = 0, q = 0; e < nent; e++)
        for (int l = 0; l < nls[e]; l++, q++)
            g->vls[e].push_back(std::array<int, 4>{ls[4 * q], ls[4 * q + 1], ls[4 * q + 2], ls[4 * q + 3]});
    g->vgs.assign(gs, gs + 5 * 128 * 128);
    g->vgm2.assign(gm2, gm2 + 128 * 128);
}

int nv_song_note_bank(void *s, int bsel) { return ((nv::Song *)s)->bank(bsel); }

// THE CABINET's VOICES (a file's CC83 on a note: Song::bank's cab), once K
// is known: each such note's class index through cb(ctx, its index, its
// choice) -- the renderer's, its voice through the cabinet put in its K
// (nv_cab_variant) -- the note's own (kover) where it differs
// (cb: the class note-class q plays through variant code c, and in *ec the
// code its voice offers of it -- the cabinet's bits, the pickup's, or none --
// which the note keeps as its tone's: blockrender's VariationProgram key)
void nv_song_cab_resolve(void *s, int (*cb)(void *, int, int, int *), void *ctx)
{
    nv::Song *g = (nv::Song *)s;
    for (auto &e : g->notes)
        if (e.cab > 0 && !e.drum && e.kover < 0) {
            int ec = e.cab;
            const int q = e.kidx(), r = cb(ctx, q, e.cab, &ec);
            if (r != q)
                e.kover = r;
            e.cab = r != q ? ec : 0;
            g->mix.clear();
        }
}

// EVERY MELODIC NOTE's CLASS through cb (a part's knobs: each key's class
// to its voiced copy, Cache::cab_prep's -- a cabinet note's too, its speaker kept)
void nv_song_class_remap(void *s, int (*cb)(void *, int), void *ctx)
{
    nv::Song *g = (nv::Song *)s;
    for (auto &e : g->notes)
        if (!e.drum && e.kover < 0) {
            const int q = e.kidx(), r = cb(ctx, q);
            if (r != q) {
                e.kover = r;
                g->mix.clear();
            }
        }
}

// ...and A KIT's (its knobs: each key's class through its voiced copy --
// a drum note's own; one a user set's key or a drone gave its own, kept)
void nv_song_class_remap_drums(void *s, int (*cb)(void *, int), void *ctx)
{
    nv::Song *g = (nv::Song *)s;
    for (auto &e : g->notes)
        if (e.drum && e.kover < 0) {
            const int q = e.kidx(), r = cb(ctx, q);
            if (r != q) {
                e.kover = r;
                g->mix.clear();
            }
        }
}

// A USER SET's KEYS through the kit's knobs: each note a user key plays (its
// borrowed class, kover: nv_song_user_drum) to cb's class, made as asked
void nv_song_class_remap_user(void *s, int (*cb)(void *, int), void *ctx)
{
    nv::Song *g = (nv::Song *)s;
    for (auto &e : g->notes)
        if (e.drum && e.uq >= 0 && e.kover >= 0) {
            const int r = cb(ctx, e.kover);
            if (r != e.kover) {
                e.kover = r;
                g->mix.clear();
            }
        }
}

void nv_song_msgr(void *s, long long ch, double t, int knob, double v)
{
    ((nv::Song *)s)->msgr.push_back(nv::Song::Msgr{ch, t, knob, v});
}

// EACH NOTE ON A MESSENGER-MODE CHANNEL (CC86): the knobs set on it by its
// onset since it was last its voice's own (blockrender's _msgr_at: in time
// order, a tie in message order, t + 1e-9 counted) -- cb(ctx, its class,
// their count, the knobs, their values) the class it plays them on, -1 none
// the engine can build (returned: the file refused), else 0
int nv_song_msgr_resolve(void *s, int (*cb)(void *, int, int, const int *, const double *), void *ctx)
{
    nv::Song *g = (nv::Song *)s;
    if (g->msgr.empty())
        return 0;
    std::vector<nv::Song::Msgr> tl = g->msgr;
    std::stable_sort(tl.begin(), tl.end(), [](const nv::Song::Msgr &a, const nv::Song::Msgr &b) { return a.t < b.t; });
    for (auto &e : g->notes) {
        if (e.drum)
            continue;
        std::map<int, double> st;
        for (const auto &m : tl) {
            if (m.ch != e.ch && m.ch != -1)
                continue;
            if (m.t > e.on + 1e-9)
                break;
            if (m.knob < 0)
                st.clear();
            else
                st[m.knob] = m.v;
        }
        if (st.empty())
            continue;
        std::vector<int> ks;
        std::vector<double> vs;
        for (const auto &kv : st) {
            ks.push_back(kv.first);
            vs.push_back(kv.second);
        }
        const int q = e.kidx(), r = cb(ctx, q, (int)ks.size(), ks.data(), vs.data());
        if (r < 0)
            return -1;
        if (r != q)
            e.kover = r;
    }
    g->mix.clear();
    return 0;
}

int nv_song_kidx(void *s, int i) { return ((nv::Song *)s)->notes[i].kidx(); }

int nv_song_tone(void *s, int i) { return ((nv::Song *)s)->notes[i].tone(); }

// NOTE i A USER SET's KEY (user_drum): its source's kit index (128 set + key)
// for its class and pitch, and its own settings (a bit a parameter, dst's)
void nv_song_user_drum(void *s, int i, int uq, int umask, const int *uv)
{
    nv::Ev &e = ((nv::Song *)s)->notes[i];
    e.uq = uq;
    e.kover = NV_K_DRUMS + uq;
    e.umask = umask;
    for (int q = 0; q < 9; q++)
        e.uv[q] = uv[q];
}

// AN ORGAN's SUSTAIN on channel ch at a key-up at t: its T60 (s), 0 none (Song::organ_sustain)
double nv_song_organ_sustain(void *s, long long ch, double t)
{
    return ((nv::Song *)s)->organ_sustain(ch, t);
}

void nv_song_get_note(void *s, int i, long long *ch, int *iv, double *dv)
{
    const nv::Ev &e = ((nv::Song *)s)->notes[i];
    *ch = e.ch;
    iv[0] = e.note; iv[1] = e.vel; iv[2] = e.prog; iv[3] = e.drum;
    dv[0] = e.on; dv[1] = e.off;
}

// NOTE i's MIX CHANNEL (the note loop's em.channel, gsefx.TONE_SEG): a
// channel's first program keeps the channel, each other one heard on it --
// in the note loop's order (onset, channel, key), every note counted -- is
// ch + 256 x its place. What belongs to the TONE keys on it (an amp, a
// cabinet, a rotor, a tremolo, a scanner); what belongs to the part reads
// ch % 256 (gsefx.part_of)
long long nv_song_mix(void *s, int i)
{
    nv::Song *g = (nv::Song *)s;
    if (g->mix.size() != g->notes.size()) {
        size_t nn = g->notes.size();
        std::vector<int> order(nn);
        for (size_t q = 0; q < nn; q++)
            order[q] = (int)q;
        std::stable_sort(order.begin(), order.end(), [&](int a, int b) {
            const nv::Ev &x = g->notes[a], &y = g->notes[b];
            if (x.on != y.on)
                return x.on < y.on;
            if (x.ch != y.ch)
                return x.ch < y.ch;
            return x.note < y.note;
        });
        g->mix.assign(nn, 0);
        std::map<long long, std::vector<int>> tones;
        for (int q : order) {
            const nv::Ev &e = g->notes[q];
            std::vector<int> &tl = tones[e.ch];
            size_t ti = std::find(tl.begin(), tl.end(), e.tone()) - tl.begin();
            if (ti == tl.size())
                tl.push_back(e.tone());
            g->mix[q] = e.ch + (ti ? 256LL * (long long)(ti % 256) : 0LL);
        }
    }
    return i >= 0 && i < (int)g->mix.size() ? g->mix[i] : -1;
}

// note i's pulse, a throat's (Ev: tilt, mouth, morph; NaN none)
// a stroke with a shape of its own -- its own pitch (stroke_pitch), or a
// throat's tilt, mouth or vowel (stroke_tilt, _mouth, _morph: given, not
// NaN) -- which a plain stroke's fold leaves alone
int nv_song_note_shaped(void *s, int i)
{
    const nv::Ev &e = ((nv::Song *)s)->notes[i];
    return e.ratio != 1.0 || !std::isnan(e.tilt) || !std::isnan(e.mouth) || !std::isnan(e.morph);
}

void nv_song_note_voice(void *s, int i, double *out)
{
    const nv::Ev &e = ((nv::Song *)s)->notes[i];
    out[0] = e.tilt; out[1] = e.mouth; out[2] = e.morph;
}

// the held-key end the sostenuto gives this note, if it caught it
int nv_song_sost(void *s, long long ch, int note, double on, double *out)
{
    const nv::Song *S = (nv::Song *)s;
    auto it = S->sost_held.find(nv::NoteKey{ch, note, on});
    if (it == S->sost_held.end())
        return 0;
    *out = it->second;
    return 1;
}

// _F: the channel's 128-key table at t
void nv_song_table(void *s, long long ch, double t, double *out)
{
    const std::vector<double> &tab = ((nv::Song *)s)->table(ch, t);
    for (int k = 0; k < 128; k++)
        out[k] = tab[k];
}

double nv_song_total(void *s) { return ((nv::Song *)s)->total; }

// the damper pedal's down/up spans (seconds), up to cap; the count
int nv_song_ped_spans(void *s, long long ch, double *out, int cap)
{
    const nv::Channel *C = ((nv::Song *)s)->get(ch);
    if (!C)
        return 0;
    int n = (int)C->ped.size();
    for (int i = 0; i < n && i < cap; i++) {
        out[2 * i] = C->ped[i].first;
        out[2 * i + 1] = C->ped[i].second;
    }
    return n;
}

// a half-pedalled channel's CC64 (times, values), up to cap; 0 for a switch
int nv_song_pedal_values(void *s, long long ch, double *t, int *v, int cap)
{
    const nv::Channel *C = ((nv::Song *)s)->get(ch);
    if (!C)
        return 0;
    int n = (int)C->pv_t.size();
    for (int i = 0; i < n && i < cap; i++) {
        t[i] = C->pv_t[i];
        v[i] = C->pv_v[i];
    }
    return n;
}

// damper.contact
double nv_damper_contact(int p, int key, int top) { return nv::damper::contact(p, key, top); }

// the channel's first value of controller cc in time order (in_order), if any
int nv_song_first_cc(void *s, long long ch, int cc, int *v)
{
    const nv::Channel *C = ((nv::Song *)s)->get(ch);
    if (!C)
        return 0;
    for (const nv::CC &e : C->ccs)
        if (e.cc == cc) {
            *v = e.v;
            return 1;
        }
    return 0;
}

// the file's tuning (ch < 0, at 0) or a channel's MTS table from t
int nv_song_raga_sa(void *s) { return ((nv::Song *)s)->raga_sa; }

void nv_song_eastern(void *s, const double *freq_e, int raga_on, int sa, const double *sw, int nsw)
{
    nv::Song *S = (nv::Song *)s;
    S->freq_e.clear();
    if (freq_e)
        S->freq_e.assign(freq_e, freq_e + 128);
    S->raga_on = raga_on != 0;
    S->raga_sa = sa;
    S->raga_sw.assign(sw, sw + (nsw > 0 ? nsw : 0));
}

void *nv_song_sym_driver(void *s, long long mix, int size)
{
    nv::Song *S = (nv::Song *)s;
    if (S->sym_drv.count(mix))
        return nullptr;
    std::vector<unsigned char> &b = S->sym_drv[mix];
    b.assign((size_t)size, 0);
    return b.data();
}

const void *nv_song_sym_get(void *s, long long mix)
{
    nv::Song *S = (nv::Song *)s;
    auto it = S->sym_drv.find(mix);
    return it == S->sym_drv.end() ? nullptr : it->second.data();
}

void nv_song_sym_reset(void *s) { ((nv::Song *)s)->sym_drv.clear(); }

// a channel's aftertouch (key -1) or a key's polytouch, in message order
void nv_song_pressure_events(void *s, long long ch, int key, int n, const double *t, const int *v)
{
    auto &e = ((nv::Song *)s)->press[std::make_pair(ch, key)];
    for (int i = 0; i < n; i++)
        e.push_back(std::make_pair(t[i], v[i]));
}

// blockrender._pressure_of: the note's pressure, 0..1 -- its key's polytouch,
// else its channel's aftertouch, the time-weighted mean over [on, off)
double nv_song_pressure(void *s, long long ch, int note, double on, double off)
{
    const nv::Song *S = (nv::Song *)s;
    auto it = S->press.find(std::make_pair(ch, note));
    if (it == S->press.end() || it->second.empty())
        it = S->press.find(std::make_pair(ch, -1));
    if (it == S->press.end() || it->second.empty() || off <= on)
        return 0.0;
    std::vector<std::pair<double, int>> ev = it->second;
    std::sort(ev.begin(), ev.end());
    double acc = 0.0, v = 0.0, t0 = on;
    for (const auto &e : ev) {
        double t1 = e.first;
        if (t1 >= off)
            break;
        if (t1 > t0) {
            acc += v * (t1 - t0);
            t0 = t1;
        }
        v = e.second / 127.0;
        if (t1 <= on)
            t0 = on;
    }
    acc += v * (off - t0);
    double x = acc / (off - on);
    double m = x < 1.0 ? x : 1.0;           // (max(0.0, min(1.0, x)))
    return m > 0.0 ? m : 0.0;
}

// A PART'S INSERTION EFFECT (blockrender's _C91D at its first note): its
// reverb send the part's distance from that onset on; 0 none
void nv_song_efx_part(void *s, long long part, double on, double dist)
{
    ((nv::Song *)s)->efx_part[part].push_back(std::make_pair(on, dist));
}

int nv_song_efx_dist(void *s, long long part, double on, double *dist)
{
    // (_C91D: the last effect note's send before this one -- each mix
    // channel's first sets it, a tone's or the file's chain)
    const nv::Song *S = (nv::Song *)s;
    auto it = S->efx_part.find(part);
    if (it == S->efx_part.end())
        return 0;
    int got = 0;
    for (const auto &e : it->second) {
        if (on < e.first)
            break;
        *dist = e.second;
        got = 1;
    }
    return got;
}

// THE FILE'S GS EQ (prepare's _GS_EQ): its corners and gains, and the parts
// that switched it off
void nv_song_gs_eq(void *s, const double *eq, int noff, const int *off)
{
    nv::Song *S = (nv::Song *)s;
    for (int i = 0; i < 4; i++)
        S->gs_eq[i] = eq[i];
    for (int i = 0; i < noff; i++)
        S->gs_eq_off.insert(off[i]);
}

// THE FILE'S GS DELAY (prepare's _GS_DLY): its device, its outputs' places
void nv_song_gs_delay(void *s, const double *dev, const double *place)
{
    nv::Song *S = (nv::Song *)s;
    S->gs_dly_set = 1;
    memcpy(S->gs_dly, dev, sizeof S->gs_dly);
    memcpy(S->gs_dly_place, place, sizeof S->gs_dly_place);
}

const double *nv_song_gs_delay_of(void *s, const double **place)
{
    nv::Song *S = (nv::Song *)s;
    *place = S->gs_dly_place;
    return S->gs_dly_set ? S->gs_dly : nullptr;
}

// THE DRUM INSTRUMENTS' OWN (the reader's dedit), in message order
void nv_song_dedit(void *s, int n, const int *iv, const double *t)
{
    nv::Song *S = (nv::Song *)s;
    for (int i = 0; i < n; i++)
        S->dedit.push_back(nv::Song::DEd{iv[4 * i], t[i], iv[4 * i + 1], iv[4 * i + 2], iv[4 * i + 3]});
}

int nv_song_dst(void *s, long long ch, int key, double on, int *v)
{
    return ((nv::Song *)s)->dst(ch, key, on, v);
}

// ...on a note of part `part`: 1 and eq where it has it
int nv_song_gs_eq_of(void *s, long long part, double *eq)
{
    const nv::Song *S = (nv::Song *)s;
    if (S->gs_eq[0] <= 0.0 || S->gs_eq_off.count(part))
        return 0;
    for (int i = 0; i < 4; i++)
        eq[i] = S->gs_eq[i];
    return 1;
}

// AN ALIASING SWEEP's note (_ALIAS_AT): its harmonics' rows, by harmonic (-1 none)
void nv_song_alias(void *s, long long ch, int note, double on, const double *rows, int n)
{
    ((nv::Song *)s)->alias[nv::NoteKey{ch, note, on}] = std::vector<double>(rows, rows + n);
}

// note i's: how many (0 none), up to cap into out
int nv_song_alias_of(void *s, int i, double *out, int cap)
{
    const nv::Song *S = (nv::Song *)s;
    if (i < 0 || i >= (int)S->notes.size())
        return 0;
    auto it = S->alias.find(nv::NoteKey{S->notes[i].ch, S->notes[i].note, S->notes[i].on});
    if (it == S->alias.end())
        return 0;
    int n = (int)it->second.size();
    for (int q = 0; q < n && q < cap; q++)
        out[q] = it->second[q];
    return n < cap ? n : cap;
}

// A SIREN's note (_SIREN_AT): its rotor's row, and where it ends
void nv_song_siren(void *s, long long ch, int note, double on, double row, double end)
{
    ((nv::Song *)s)->siren[nv::NoteKey{ch, note, on}] = std::make_pair(row, end);
}

// note i's siren row and end (out[0], out[1]); 0 if it is no siren's
int nv_song_siren_of(void *s, int i, double *out)
{
    const nv::Song *S = (nv::Song *)s;
    if (i < 0 || i >= (int)S->notes.size())
        return 0;
    auto it = S->siren.find(nv::NoteKey{S->notes[i].ch, S->notes[i].note, S->notes[i].on});
    if (it == S->siren.end())
        return 0;
    out[0] = it->second.first;
    out[1] = it->second.second;
    auto iu = S->siren_up.find(it->first);
    out[2] = iu == S->siren_up.end() ? -1.0 : iu->second;
    return 1;
}

// ...a double siren's upper disc's row
void nv_song_siren_up(void *s, long long ch, int note, double on, double row)
{
    ((nv::Song *)s)->siren_up[nv::NoteKey{ch, note, on}] = row;
}

// a channel's controller cc's events, in its order: up to cap, their count
int nv_song_cc_get(void *s, long long ch, int cc, int cap, double *t, int *v)
{
    const nv::Song *S = (nv::Song *)s;
    auto it = S->ch.find(ch);
    if (it == S->ch.end())
        return 0;
    int n = 0;
    for (const nv::CC &e : it->second.ccs)
        if (e.cc == cc) {
            if (n < cap) {
                t[n] = e.t;
                v[n] = e.v;
            }
            n++;
        }
    return n;
}

// a key's pressure events (key -1: its channel's aftertouch), sorted as
// Python's tuples sort: up to cap of them, their count
int nv_song_press_get(void *s, long long ch, int key, int cap, double *t, int *v)
{
    const nv::Song *S = (nv::Song *)s;
    auto it = S->press.find(std::make_pair(ch, key));
    if (it == S->press.end())
        return 0;
    std::vector<std::pair<double, int>> ev = it->second;
    std::sort(ev.begin(), ev.end());
    int n = 0;
    for (const auto &e : ev) {
        if (n < cap) {
            t[n] = e.first;
            v[n] = e.second;
        }
        n++;
    }
    return n;
}

// a play's start (nv_play): the song's play-made rows as they were before the first
void nv_song_play_mark(void *s) { ((nv::Song *)s)->play_mark(); }

void nv_song_meend(void *s, long long ch, int note, double on, double r0, double row)
{
    ((nv::Song *)s)->meend[nv::NoteKey{ch, note, on}] = std::make_pair(r0, row);
}

// MPE: a member's note -- its ratio at Note On, its row (-1 none), its manager
void nv_song_mpe(void *s, long long ch, int note, double on, double r0, double row, int mgr)
{
    ((nv::Song *)s)->mpe[nv::NoteKey{ch, note, on}] = std::array<double, 3>{r0, row, (double)mgr};
}

// ...note i's: 1 and its row and manager if it is one, else 0
// MIDI 2.0's per-note pitch (_PN_AT): a note's (absolute semitones or NAN,
// bend ratio at Note On, row or -1); and note i's row, 1 where it has one
void nv_song_pn(void *s, long long ch, int note, double on, double p0, double b0, double row)
{
    ((nv::Song *)s)->pn[nv::NoteKey{ch, note, on}] = std::array<double, 3>{p0, b0, row};
}

int nv_song_pn_row(void *s, int i, double *row)
{
    const nv::Song *S = (const nv::Song *)s;
    if (i < 0 || i >= (int)S->notes.size())
        return 0;
    auto it = S->pn.find(nv::NoteKey{S->notes[i].ch, S->notes[i].note, S->notes[i].on});
    if (it == S->pn.end())
        return 0;
    *row = it->second[2];
    return 1;
}

int nv_song_mpe_of(void *s, int i, double *row, int *mgr)
{
    const nv::Song *S = (nv::Song *)s;
    if (i < 0 || i >= (int)S->notes.size())
        return 0;
    auto it = S->mpe.find(nv::NoteKey{S->notes[i].ch, S->notes[i].note, S->notes[i].on});
    if (it == S->mpe.end())
        return 0;
    *row = it->second[1];
    *mgr = (int)it->second[2];
    return 1;
}

int nv_song_meend_row(void *s, int i, double *row)
{
    const nv::Song *S = (nv::Song *)s;
    if (i < 0 || i >= (int)S->notes.size())
        return 0;
    auto it = S->meend.find(nv::NoteKey{S->notes[i].ch, S->notes[i].note, S->notes[i].on});
    if (it == S->meend.end())
        return 0;
    *row = it->second.second;
    return 1;
}

int nv_song_has_eastern(void *s) { return !((nv::Song *)s)->freq_e.empty(); }

// NATURAL TUNINGS on for this song (blockrender.natural_for): each of the
// tuner names NAMES ('\n' between) the song's classes may name, its table at
// the song's A4 -- unless it is the render's own tuner RIG (any pitch). The
// song's table first (nv_song_tuning).
int nv_tuning_table(const char *name, int ref_note, double ref_hz, double *out, int *have);    // (tuner.cpp)
void nv_song_natural(void *s, int on, const char *rig, const char *names)
{
    nv::Song *S = (nv::Song *)s;
    S->natural_on = on != 0;
    S->nat_ix.clear();
    S->nat.clear();
    {                                           // (the rig's own-octave chains: its name, pitch off)
        std::lock_guard<std::mutex> lk(S->own_mu);
        S->own_ix.clear();
        S->own_n = 0;
        std::string rn = rig ? rig : "", rl = rn;
        for (char &ch : rl)
            ch = (char)tolower((unsigned char)ch);
        const size_t sl = rl.compare(0, 7, "chains/") == 0 ? rl.find('/', 7) : std::string::npos;
        S->own_rig = sl != std::string::npos && rl.compare(sl, 4, "/own") == 0
                             && (sl + 4 == rl.size() || strchr("/@:~", rl[sl + 4]))
                         ? rn.substr(0, rn.find_first_of(":~"))
                         : std::string();
    }
    if (!on || !names || S->freq.size() < 70 || !(S->freq[69] > 0.0))
        return;
    std::string r = rig ? rig : "";
    for (char &c : r)
        c = (char)tolower((unsigned char)c);
    r = r.substr(0, r.find_first_of("~:@"));
    std::string all = names;
    size_t a = 0;
    while (a <= all.size()) {
        size_t b = all.find('\n', a);
        const std::string nm = all.substr(a, b == std::string::npos ? std::string::npos : b - a);
        a = b == std::string::npos ? all.size() + 1 : b + 1;
        if (nm.empty() || nm == r || S->nat_ix.count(nm))
            continue;
        char spec[96];
        if (nm.find('~') != std::string::npos)      // (a natural tuner at its own pitch: the bagpipe's)
            snprintf(spec, sizeof spec, "%s", nm.c_str());
        else
            snprintf(spec, sizeof spec, "%s~%.17g", nm.c_str(), S->freq[69]);
        double F[128];
        int have[128];
        if (nv_tuning_table(spec, -1, 0.0, F, have) != 0)
            continue;
        std::vector<double> t(128, 0.0);
        for (int n = 0; n < 128; n++)
            t[(size_t)n] = have[n] ? F[n] : 0.0;
        S->nat_ix[nm] = (int)S->nat.size();
        S->nat.push_back(t);
    }
}

int nv::Song::own_code(const NoteClass *K) const
{
    if (own_rig.empty() || freq.size() < 70 || !(freq[69] > 0.0))
        return 0;
    char tok[4096];
    if (nv_class_law_token(K, tok, sizeof tok) <= 0)
        return 0;
    std::lock_guard<std::mutex> lk(own_mu);
    auto it = own_ix.find(tok);
    if (it != own_ix.end())
        return it->second < 0 ? 0 : 2 + (int)nat.size() + it->second;
    char nm[5120], spec[5200];
    nv_own_name(own_rig.c_str(), K, nm, sizeof nm);
    snprintf(spec, sizeof spec, "%s~%.17g", nm, freq[69]);
    double F[128];
    int have[128];
    if (own_n >= OWN_MAX || nv_tuning_table(spec, -1, 0.0, F, have) != 0) {
        own_ix[tok] = -1;
        return 0;
    }
    std::vector<double> &t = own_tab[(size_t)own_n];
    t.assign(128, 0.0);
    for (int n = 0; n < 128; n++)
        t[(size_t)n] = have[n] ? F[n] : 0.0;
    own_ix[tok] = own_n;
    return 2 + (int)nat.size() + own_n++;
}

void nv_song_natural_until(void *s, double t) { ((nv::Song *)s)->natural_until = t; }
void nv_song_natural_vel(void *s, const NoteClass *const *K)
{
    nv::Song *S = (nv::Song *)s;
    if (S->natural_vel_done || !K)
        return;
    S->natural_vel_done = true;
    const char *sw = getenv("TUNING_NATURAL_VELOCITY");
    if (sw && (!*sw || !strcmp(sw, "0") || !strcasecmp(sw, "off") || !strcasecmp(sw, "no")))
        return;
    for (nv::Ev &e : S->notes) {
        if (e.drum || (S->natural_until >= 0.0 && e.on >= S->natural_until))
            continue;
        const NoteClass *k = K[e.kidx()];
        if (k && k->nat_vel > 0.0)
            e.vel = nv_natural_vel(e.vel, k->nat_vel);
    }
}
int nv_song_tcode(void *s, const NoteClass *K) { return ((nv::Song *)s)->tcode(K); }

int nv_class_law_token(const NoteClass *K, char *out, int cap)
{
    if (!K || K->init.kind != 0 || !K->init.inharmonicity_dynamic || K->init.b_law < 0 || K->init.b_law > 2
        || !K->tmpl.hammer_model)
        return 0;
    const VoiceInit &c = K->init;
    double p[8];
    int n;
    if (c.b_law == 1) {
        const double q[5] = {c.wound_k, c.wound_p, c.plain_k, c.plain_p, c.break_hz};
        n = 5;
        std::copy(q, q + 5, p);
    } else {
        const double q[8] = {c.ia, c.ib, c.ic, c.id, c.ie, c.scale_constant_hz_m, c.reference_string_max_m, c.case_string_max_m};
        n = c.b_law == 2 ? 8 : 5;
        std::copy(q, q + n, p);
    }
    std::string s = "b" + std::to_string(c.b_law) + (K->tmpl.stretch_exact ? "x" : "") + "=";
    for (int i = 0; i < n; i++) {
        char b[40];
        snprintf(b, sizeof b, "%s%.17g", i ? "," : "", p[i]);
        s += b;
    }
    if (c.b_law == 0)                           /* (its measured keys after the law: tunelib.chain_law_token) */
        for (int i = 0; i < c.bt_n; i++) {
            char b[80];
            snprintf(b, sizeof b, ",%.17g,%.17g", c.bt_key[i], c.bt_B[i]);
            s += b;
        }
    snprintf(out, (size_t)cap, "%s", s.c_str());
    return (int)s.size();
}

int nv_own_name(const char *name, const NoteClass *K, char *out, int cap)
{
    std::string nm = name ? name : "";
    std::string lo = nm;
    for (char &ch : lo)
        ch = (char)tolower((unsigned char)ch);
    char tok[4096];
    size_t sl;
    if (lo.compare(0, 7, "chains/") == 0 && (sl = lo.find('/', 7)) != std::string::npos
        && lo.compare(sl, 4, "/own") == 0 && (sl + 4 == lo.size() || strchr("/@:~", lo[sl + 4]))
        && nv_class_law_token(K, tok, sizeof tok) > 0)
        nm = nm.substr(0, sl + 1) + tok + nm.substr(sl + 4);
    snprintf(out, (size_t)cap, "%s", nm.c_str());
    return (int)nm.size();
}
int nv_song_raga_sw(void *s, double *sw) {
    const nv::Song *S = (nv::Song *)s;
    if (!S->raga_on)
        return -1;
    for (size_t i = 0; i < S->raga_sw.size(); i++)
        sw[i] = S->raga_sw[i];
    return (int)S->raga_sw.size();
}

void nv_song_note_table(void *s, long long ch, double t, int indian, double *out)
{
    const std::vector<double> &tab = ((nv::Song *)s)->note_table(ch, t, indian);
    for (int k = 0; k < 128; k++)
        out[k] = tab[k];
}

void nv_song_tuning(void *s, long long ch, double t, const double *freq)
{
    nv::Song *S = (nv::Song *)s;
    if (ch < 0)
        S->freq.assign(freq, freq + 128);
    else
        S->mts[ch].push_back(std::make_pair(t, std::vector<double>(freq, freq + 128)));
}

void nv_song_channel(void *s, long long ch, double btun, const double *otun, int fader)
{
    nv::Song *S = (nv::Song *)s;
    if (btun != 0.0)
        S->btun[ch] = btun;
    if (otun)
        S->otun[ch] = std::vector<double>(otun, otun + 12);
    if (fader)
        S->fader[ch] = 1;
}

// The drum sets' keys: f0[128 * program + key] (0 where the engine has no
// drum) and seat[...] (the drum's pan in its set)
void nv_song_kits(void *s, const double *f0, const double *seat)
{
    nv::Song *S = (nv::Song *)s;
    nv_song_kits_n(s, f0, seat, 16384);
}

// ...the maps' own sets' after the 128 (n keys in all)
void nv_song_kits_n(void *s, const double *f0, const double *seat, int n)
{
    nv::Song *S = (nv::Song *)s;
    S->kit_f0.assign(f0, f0 + n);
    S->kit_seat.assign(seat, seat + n);
}

// A note's pitch and level as its channel gives them: f0, velocity, pan,
// channel volume ((CC7 CC11)^2, its program's trim; 1 under a fader row),
// effort (40 log10 of its velocity over the channel's median, +-12, where
// the voice has an effort tilt), and a drum's seat in its set. The note by
// its index in the song's notes (two can share a key, an onset and a
// key-up). 0 if there is no such note (or a drum the sets lack); 2 for a
// drum: its pitch its set's, not a tuning's.
int nv_song_pitch_level_k(void *s, int i, int effort_tilt, int indian, double *out)
{
    return nv_song_pitch_level_ks(s, i, effort_tilt, indian, 0.0, out);
}

int nv_song_pitch_level_kc(void *s, int i, int effort_tilt, const NoteClass *K, double *out)
{
    const nv::Song *S = (nv::Song *)s;
    int r = nv_song_pitch_level_ks(s, i, effort_tilt, S->tcode(K), K->sounding_oct, out);
    if (r == 2 && K->sounding_oct != 0.0)
        out[0] *= pow(2.0, K->sounding_oct);   // a drum's sounding octaves (the helicopter's rotor), after its stroke's pitch
    if (r == 1 && K->scale_n && K->scale_tonic >= 0 && K->scale_tonic < 128)
        out[0] = S->scaled(S->notes[i].ch, S->notes[i].note, S->notes[i].on, K, out[0]);
    return r;
}

// Whether a note is received: 0 for a drum key its set or the file's drum
// setup turns off (Rx. Note On, rxon 0) -- Python's prep drops it, as it
// drops an unmapped drum
int nv_song_received(void *s, int i)
{
    const nv::Song *S = (nv::Song *)s;
    const nv::Ev &e = S->notes[i];
    if (!e.drum)
        return 1;
    int dv[9];
    return !((S->udst(e, e.on, dv) & 64) && dv[6] == 0);
}

int nv_song_pitch_level_ks(void *s, int i, int effort_tilt, int indian, double so, double *out)
{
    const nv::Song *S = (nv::Song *)s;
    if (i < 0 || i >= (int)S->notes.size())
        return 0;
    long long ch = S->notes[i].ch;
    int note = S->notes[i].note;
    double on = S->notes[i].on;
    const nv::Ev &e = S->notes[i];
    int r = 1;
    out[5] = 0.0;
    if (e.drum) {
        int q = e.uq >= 0 ? e.uq : 128 * e.prog + note;     // (a user set's key: its source's)
        if (S->kit_f0.empty() || e.prog < 0 || (size_t)q >= S->kit_f0.size() || S->kit_f0[q] == 0.0)
            return 0;
        int dv[9];
        int dm = S->udst(e, on, dv);            // (the file's own setting of this drum: _dst)
        if ((dm & 64) && dv[6] == 0)
            return 0;                           // the kit told not to receive this key
        out[0] = S->kit_f0[q];
        if (dm & 1)
            out[0] *= pow(2.0, dv[0] / 12.0);
        out[0] *= e.ratio;
        out[5] = S->kit_seat[q];
        if (dm & 4) {
            if (dv[2] == 0) {                   // (0: a pan of its own, the same every render)
                unsigned long long hv = ((unsigned long long)ch * 0x9E3779B1ULL)
                                        ^ ((unsigned long long)note * 0x85EBCA6BULL)
                                        ^ ((unsigned long long)(long long)(on * 1000.0) * 0xC2B2AE35ULL);
                hv = ((hv ^ (hv >> 15)) * 0x2545F491ULL) & 0xFFFFFFFFULL;
                out[5] = 2.0 * ((double)hv / 4294967295.0) - 1.0;
            } else {
                out[5] = (dv[2] - 64) / 63.0;
            }
        }
        r = 2;
    } else {
        out[0] = S->pitch(ch, note, on, indian, so);       // (indian: the class's table code, tcode)
    }
    out[1] = e.vel;
    out[2] = e.pan;
    const OrganSpec *hog_ = S->porg(e);
    double cv = hog_ && hog_->hwind ? pow(e.v7, 2.0) : pow(e.v7 * e.v11, 2.0);   // (a harmonium's CC11 is its wind)
    if (e.drum) {
        int dv[9];
        if (S->udst(e, on, dv) & 2)
            cv *= pow(dv[1] / 100.0, 2.0);      // (its level against the preset's 100)
    }
    {                                   // (a member's note: its manager's fader -- _mpe_member)
        auto mp = S->mpe.find(nv::NoteKey{ch, note, on});
        if (S->fader.count(mp != S->mpe.end() ? (long long)mp->second[2] : ch))
            cv = 1.0;
    }
    out[3] = cv * e.trim;
    double eff = 0.0;
    auto vb = S->vbase.find(ch);
    int b = vb != S->vbase.end() ? vb->second : 0;
    if (!b)
        b = e.vel;
    if (effort_tilt && e.vel && b)
        eff = nv::pymax(-12.0, nv::pymin(12.0, 40.0 * log10(e.vel / (double)b)));
    out[4] = eff;
    return r;
}

int nv_song_pitch_level(void *s, int i, int effort_tilt, double *out)
{
    return nv_song_pitch_level_k(s, i, effort_tilt, 0, out);
}

void nv_song_finish(void *s, double total) { ((nv::Song *)s)->finish(total); }

double nv_song_note_off(void *s, long long ch, int note, double on, double off, int damper_pedal, int mcut,
                        double retrigger_fade, int *band)
{
    bool b = false;
    double r = ((nv::Song *)s)->note_off(ch, note, on, off, damper_pedal, mcut, retrigger_fade, &b);
    *band = b;
    return r;
}

int nv_song_soft_at(void *s, long long ch, double t)
{
    const nv::Channel *C = ((nv::Song *)s)->get(ch);
    return C && C->soft_at(t);
}

// The drum sets' gestures expanded into their strokes (Song::strokes;
// before nv_song_finish, after the passes that read the notes as written)
void nv_song_strokes_k(void *s, const NoteClass *const *K, const int *kind, const double *par)
{
    ((nv::Song *)s)->strokes(kind, par, K);
}

double nv_song_note_ratio(void *s, int i)
{
    const nv::Song *S = (nv::Song *)s;
    return (i >= 0 && i < (int)S->notes.size()) ? S->notes[i].ratio : 1.0;
}

void nv_song_strokes(void *s, const int *kind, const double *par)
{
    ((nv::Song *)s)->strokes(kind, par);
}

// Note i a stroke of a struck or scraped gesture (_prep_strokes): its pitch
// ratio, and whether it is a ridge after the scrape's first
void nv_song_note_stroke(void *s, int i, double ratio, int inner)
{
    nv::Song *S = (nv::Song *)s;
    if (i >= 0 && i < (int)S->notes.size()) {
        S->notes[i].ratio = ratio;
        S->notes[i].inner = inner;
    }
}

// A slurred note, as _legato_ticks found it: channel ch's key's k-th (before nv_song_finish)
void nv_song_legato(void *s, long long ch, int note, int k)
{
    ((nv::Song *)s)->legato.insert(std::make_tuple(ch, note, k));
}

// Note i's slurs: out[0] it is slurred, out[1] a slur leaves it. 0 past the notes
int nv_song_slur(void *s, int i, int *out)
{
    const nv::Song *S = (nv::Song *)s;
    if (i < 0 || i >= (int)S->slurred.size())
        return 0;
    out[0] = S->slurred[i];
    out[1] = S->slur_out[i];
    return 1;
}

// The drum sets' exclusive classes: choke[2 * (128 * program + key) + w],
// bit k of word w set where a strike on key stops key 64 w + k (before
// nv_song_finish)
void nv_song_chokes(void *s, const unsigned long long *choke)
{
    nv_song_chokes_n(s, choke, 16384);
}

void nv_song_mapk_base(int base) { nv::g_k_mapk = base; }

void nv_song_chokes_n(void *s, const unsigned long long *choke, int n)
{
    ((nv::Song *)s)->kit_choke.assign(choke, choke + 2 * (size_t)n);
}

// Where a later strike in its exclusive class stops this note (the first
// past its onset): 1 and *out, else 0
// ASSIGN MODE SINGLE: a key's onset struck under it (added in time order)
void nv_song_add_single(void *s, long long ch, int note, double t)
{
    ((nv::Song *)s)->single_at[std::make_pair(ch, note)].push_back(t);
}

// ...and where the key is next struck under it after this note's onset, 1 if it is
int nv_song_single(void *s, long long ch, int note, double on, double *out)
{
    const nv::Song *S = (const nv::Song *)s;
    auto it = S->single_at.find(std::make_pair(ch, note));
    if (it == S->single_at.end())
        return 0;
    for (double t : it->second)
        if (t > on + 1e-4) {
            *out = t;
            return 1;
        }
    return 0;
}

int nv_song_choke(void *s, long long ch, int note, double on, double *out)
{
    const nv::Song *S = (nv::Song *)s;
    auto it = S->choke_at.find(std::make_pair(ch, note));
    if (it == S->choke_at.end())
        return 0;
    for (double t : it->second)
        if (t > on + 1e-4) {
            *out = t;
            return 1;
        }
    return 0;
}

// A PALM-MUTED OPEN STRING (blockrender._string_free): when the string open
// pitch `note` lies on (open[], ascending: the last at or under it) next
// sounds on channel ch after `on` -- a note from its open pitch up to the
// next string's -- fade before it, at most cap s after on
double nv_song_string_free(void *s, long long ch, int note, double on, const double *open, int nopen, double cap,
                           double fade)
{
    const nv::Song *S = (nv::Song *)s;
    auto str = [&](int k) { return (int)(std::upper_bound(open, open + nopen, (double)k) - open) - 1; };
    const int si = str(note);
    double end = on + cap;
    bool any = false;
    double t = 0.0;
    for (const nv::Ev &e : S->notes)        // (the channel's notes by (onset, key): the first on the string)
        if (e.ch == ch && e.on > on + 1e-9 && str(e.note) == si && (!any || e.on < t)) {
            t = e.on;
            any = true;
        }
    if (any) {
        double x = t - fade;
        x = x > on ? x : on;                // max(_on, t - RETRIGGER_FADE)
        end = x < end ? x : end;
    }
    return end;
}

int nv_song_next_same(void *s, long long ch, int note, double on, double *out)
{
    const nv::Song *S = (nv::Song *)s;
    auto it = S->next_same.find(nv::NoteKey{ch, note, on});
    if (it == S->next_same.end())
        return 0;
    *out = it->second;
    return 1;
}

}  // extern "C"
