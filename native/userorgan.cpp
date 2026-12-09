// userorgan.cpp -- A USER'S ORGAN (the ORGAN BUILDER card, Ben 2026-12-03: "people can define
// their own stops"): an OrganSpec assembled at run time from a base organ's ranks -- GM 19's,
// as the export holds it -- in the order the user's description gives, each renamed as it
// says; later, ranks of its own baked from their construction (pipesim.cpp).
//
// An organ holds at most 24 pipes and 64 ranks (nv.h), and GM 19 uses 23 of its pipes: so a
// user's organ is not GM 19 with more stops but ITS OWN stops alone -- the ranks taken, their
// pipes compacted, and every table that follows a rank (its wind's exponents and draw, its
// division, its touch, the crescendo's order, the tremulant's rank, the default stops, the
// couplers and level stops where an organ has them) moved to the rank's new place.
//
// The copy's tables are its own (nvown.h's own_all: kept past the export they came from);
// a moved rank shares its source's until it is written (NV_OWN).
#include "nv.h"
#include "nvown.h"
#include "pipesim.h"
#include "session.h"
#include "organlib.h"

#include <algorithm>
#include <cmath>
#include <cstdio>
#include <cstring>
#include <set>
#include <string>
#include <vector>

namespace {

// a rank index through the map (-1: not taken)
inline int remap(const std::vector<int> &to, int r)
{
    return r >= 0 && r < (int)to.size() ? to[(size_t)r] : -1;
}

inline long long remap_mask(const std::vector<int> &to, long long m)
{
    long long out = 0;
    for (int r = 0; r < (int)to.size() && r < 63; r++)
        if ((m >> r) & 1LL && to[(size_t)r] >= 0)
            out |= 1LL << to[(size_t)r];
    return out;
}

template <class T> void move_ranked(T *dst, const T *src, const int *take, int n, int cap)
{
    std::vector<T> keep(src, src + cap);
    for (int i = 0; i < cap; i++)
        dst[i] = i < n ? keep[(size_t)take[i]] : T();
}

void say(char *err, int errlen, const std::string &s)
{
    if (err && errlen > 0)
        snprintf(err, (size_t)errlen, "%s", s.c_str());
}

}  // namespace

extern "C" {

// The organ of base's ranks take[0..n) in that order, named names[i] where given (null or ""
// keeps the rank's own): a new OrganSpec, every table its own; null and why in err where it
// cannot be (a rank out of range or twice, more than the stop word reaches, too many pipes).
OrganSpec *nv_uorgan_take(const OrganSpec *base, const int *take, int n, const char *const *names, char *err,
                          int errlen)
{
    if (!base || n <= 0 || n > NV_MAX_RANK) {
        say(err, errlen, "no ranks, or more than an organ holds");
        return nullptr;
    }
    // (a live template draws every rank by the stop word: 7 bits a CC, n_wccs of them)
    const int reach = base->n_wccs > 0 ? 7 * base->n_wccs : NV_MAX_RANK;
    if (n > reach) {
        say(err, errlen, "more stops than the stop word reaches (" + std::to_string(reach) + ")");
        return nullptr;
    }
    std::set<int> seen;
    for (int i = 0; i < n; i++) {
        if (take[i] < 0 || take[i] >= base->n_rank || !seen.insert(take[i]).second) {
            say(err, errlen, "rank " + std::to_string(take[i]) + " out of range or taken twice");
            return nullptr;
        }
    }
    // the rank map, old -> new
    std::vector<int> to((size_t)NV_MAX_RANK, -1);
    for (int i = 0; i < n; i++)
        to[(size_t)take[i]] = i;
    // the pipes the ranks use (the host's, 0, always), compacted in their old order
    std::vector<int> pto(NV_MAX_PIPE, -1);
    std::vector<int> pipes = {0};
    pto[0] = 0;
    for (int i = 0; i < n; i++)
        for (int p : {base->rank[take[i]].spec, base->rank[take[i]].pipe})
            if (p > 0 && p < NV_MAX_PIPE && pto[(size_t)p] < 0) {
                pto[(size_t)p] = (int)pipes.size();
                pipes.push_back(p);
            }
    std::sort(pipes.begin() + 1, pipes.end());
    for (size_t k = 0; k < pipes.size(); k++)
        pto[(size_t)pipes[k]] = (int)k;
    OrganSpec *o = new OrganSpec(*base);
    nv::own::own_all(o);
    // pipes and ranks moved (their tables o's own, as own_all left them, shared where moved)
    {
        std::vector<OrganPipe> pk(o->pipe, o->pipe + NV_MAX_PIPE);
        for (size_t k = 0; k < pipes.size(); k++)
            o->pipe[k] = pk[(size_t)pipes[k]];
        o->n_pipe = (int)pipes.size();
        std::vector<OrganRank> rk(o->rank, o->rank + NV_MAX_RANK);
        for (int i = 0; i < n; i++) {
            OrganRank &r = o->rank[i];
            r = rk[(size_t)take[i]];
            r.spec = r.spec >= 0 ? pto[(size_t)r.spec] : -1;
            r.pipe = r.pipe >= 0 ? pto[(size_t)r.pipe] : -1;
            if (names && names[i] && names[i][0]) {
                char *key = NV_OWN(r, OrganRank, key);
                memset(key, 0, 64);
                snprintf(key, 64, "%s", names[i]);
                r.keylen = (int)strlen(key);
            }
        }
        o->n_rank = n;
    }
    // the tables that follow a rank
#define NV_UO_MOVE(field, T)                                                                   \
    move_ranked<T>(NV_OWN(*o, OrganSpec, field), base->field, take, n, NV_MAX_RANK)
    NV_UO_MOVE(fam_a, double);
    NV_UO_MOVE(fam_b, double);
    NV_UO_MOVE(draw_u, double);
    NV_UO_MOVE(draw_e, double);
    NV_UO_MOVE(rank_div, int);
    NV_UO_MOVE(touch_cyc, double);
    NV_UO_MOVE(touch_att, double);
    NV_UO_MOVE(rank_choir, int);
    NV_UO_MOVE(rank_half, int);
    NV_UO_MOVE(rank_hpipe, int);
    NV_UO_MOVE(cpl_tab, int);
    NV_UO_MOVE(cpl_bit, int);
    NV_UO_MOVE(cpl_want, int);
#undef NV_UO_MOVE
    {                                   // the level stops' table: a column a rank
        double (*lv)[NV_MAX_RANK] = NV_OWN(*o, OrganSpec, lvl_db);
        for (int g = 0; g < 8; g++) {
            std::vector<double> row(base->lvl_db[g], base->lvl_db[g] + NV_MAX_RANK);
            for (int i = 0; i < NV_MAX_RANK; i++)
                lv[g][i] = i < n ? row[(size_t)take[i]] : 0.0;
        }
        long long *lm = NV_OWN(*o, OrganSpec, lvl_mask);
        for (int g = 0; g < 8; g++)
            lm[g] = remap_mask(to, base->lvl_mask[g]);
    }
    {                                   // the crescendo's order, the ranks taken alone
        int *ord = NV_OWN(*o, OrganSpec, order);
        int k = 0;
        for (int j = 0; j < base->n_order; j++)
            if (remap(to, base->order[j]) >= 0)
                ord[k++] = remap(to, base->order[j]);
        for (int j = k; j < NV_MAX_RANK; j++)
            ord[j] = 0;
        o->n_order = k;
    }
    // THE CONSOLE (keyboards, couplers, borrowed pipes): a user organ has none
    // -- one keyboard, its stops their own pipes (its base's indices would not
    // survive the remap)
    o->console = o->n_kbd = o->kbd_pedal = o->n_kcpl = 0;
    {
        int *ps = NV_OWN(*o, OrganSpec, pipe_src1), *pm = NV_OWN(*o, OrganSpec, pipe_semis);
        for (int i = 0; i < NV_MAX_RANK; i++)
            ps[i] = pm[i] = 0;
    }
    // a rank's index held as a scalar, and the masks a bit a rank
    o->trem_rank = remap(to, base->trem_rank);
    for (int k = 0; k < base->n_trem_more && k < 2; k++)
        o->trem_more_rank[k] = remap(to, base->trem_more_rank[k]);
    o->expr_rank = remap(to, base->expr_rank);
    o->perc_rank = remap(to, base->perc_rank);
    o->htrem_rank = remap(to, base->htrem_rank);
    o->prolong_rank = remap(to, base->prolong_rank);
    o->gj_rank = remap(to, base->gj_rank);
    o->n_bring = 0;             // (a stop's brought ranks: those that survive the remap)
    for (int q = 0; q < base->n_bring; q++) {
        const int br = remap(to, base->bring_rank[q]);
        const long long bm = remap_mask(to, base->bring_mask[q]);
        if (br >= 0 && bm) {
            o->bring_rank[o->n_bring] = br;
            o->bring_mask[o->n_bring++] = bm;
        }
    }
    for (int k = 0; k < 4; k++)
        o->sus_rank[k] = remap(to, base->sus_rank[k]);
    for (int k = 0; k < 8; k++)
        o->lvl_rank[k] = remap(to, base->lvl_rank[k]);
    for (int k = 0; k < 2; k++) {
        o->fixe_rank[k] = remap(to, base->fixe_rank[k]);
        o->fexpr_rank[k] = remap(to, base->fexpr_rank[k]);
        o->meta_rank[k] = remap(to, base->meta_rank[k]);
    }
    o->default_stops = remap_mask(to, base->default_stops);
    o->siren_up = (int)remap_mask(to, (long long)(unsigned)base->siren_up);
    o->gj_mask = remap_mask(to, base->gj_mask);
    say(err, errlen, "");
    return o;
}

// ---- A BAKED RANK'S PIPE (organ_construct.rank_class): its kind's pipe -- an open
// principal's, a stopped flute's, a string's, a reed's: the base organ's, everything a
// voice is but its tone -- with what the rank brings, and nothing else (Audsley's 40 ranks
// are GM 19's kinds with exactly these: userorgan_check)
typedef struct {
    char name[64];                      // its pipe's class name, its players' seed: a rank's, its
                                        // class's + "Rank" (tonelib.rank_spectrum); the host's, its own
    double initial_gain;                // its balance
    double speech_cycles, speech_exp;   // its speech (the bake's)
    double attack_s;                    // the pallet's floor (organ_bake.SPEECH_FLOOR_S)
} NvRankVoice;

// pipe from copied to the end of o's pipes (o's own tables): the new index, -1 when full
int nv_uorgan_add_pipe(OrganSpec *o, int from)
{
    if (!o || from < 0 || from >= o->n_pipe || o->n_pipe >= NV_MAX_PIPE)
        return -1;
    const int k = o->n_pipe++;
    o->pipe[k] = o->pipe[from];         // (sharing from's tables until written: NV_OWN)
    return k;
}

static unsigned crc32_of(const char *s)
{
    unsigned c = 0xFFFFFFFFu;
    for (; *s; s++) {
        c ^= (unsigned char)*s;
        for (int b = 0; b < 8; b++)
            c = (c >> 1) ^ (0xEDB88320u & (0u - (c & 1u)));
    }
    return ~c;
}

// o's pipe k voiced as the baked rank: its tables (t's pts: tonelib mode_gains_points, the
// last its mode_gains, no low register), the table at the prototype's 261.6 Hz (mm_gain),
// its gain, speech, attack and seed. 0 where it cannot be (k out of range, no tables)
int nv_uorgan_voice_pipe(OrganSpec *o, int k, const NvBakedStop *t, const NvRankVoice *v)
{
    if (!o || !t || !v || k < 0 || k >= o->n_pipe || t->n_pts < 1 || t->n_pts > 8)
        return 0;
    OrganPipe &q = o->pipe[k];
    VoiceSnap &m = q.tmpl;
    const double g0 = q.init.initial_gain;
    q.init.initial_gain = v->initial_gain;
    // (the template's gain: the prototype's, its initial_gain's share -- every note sets its own)
    m.gain = g0 != 0.0 ? m.gain / g0 * v->initial_gain : 0.0;
    m.section_salt = (long long)(crc32_of(v->name) & 0xFFFF);
    double *hz = NV_OWN(m, VoiceSnap, pts_hz);
    double(*pg)[64] = (double(*)[64])NV_OWN(m, VoiceSnap, pts_g);
    memset(hz, 0, NV_BYTES_VoiceSnap_pts_hz);
    memset(pg, 0, NV_BYTES_VoiceSnap_pts_g);
    m.n_pts = t->n_pts;
    m.n_ptg = 32;
    for (int i = 0; i < 8; i++)
        m.pts_n[i] = i < t->n_pts ? 32 : 0;
    for (int i = 0; i < t->n_pts; i++) {
        hz[i] = t->pts_hz[i];
        for (int h = 0; h < 32; h++)
            pg[i][h] = t->pts_g[i][h];
    }
    double *pipe = NV_OWN(m, VoiceSnap, pipe_g);
    memset(pipe, 0, NV_BYTES_VoiceSnap_pipe_g);
    for (int h = 0; h < 32; h++)
        pipe[h] = t->pts_g[t->n_pts - 1][h];
    m.n_pipe = 32;
    m.low_set = 0;
    m.n_low = 0;
    double *mm = NV_OWN(m, VoiceSnap, mm_gain);
    memset(mm, 0, NV_BYTES_VoiceSnap_mm_gain);
    double g[32];
    nv_pb_table_at(t, 261.6, g);
    for (int h = 0; h < 32; h++)
        mm[h] = g[h];
    m.n_mm = 32;
    q.speech_cycles = v->speech_cycles;
    q.speech_harmonic_exp = v->speech_exp;
    q.attack_set = 1;
    q.attack_time = v->attack_s;
    return 1;
}

// ---- STEP 4, THE ORGAN BUILT FROM ITS DESCRIPTION (organ_construct.build_organ) ----
// console: an organ whose console it takes (its divisions, keyboards, stop word, boxes, case,
// wind); kinds: the organ whose pipes are the kinds (GM 19's: an open principal, a stopped
// flute, a string, its reeds); json: describe_organ's. Every rank, pipe and rank-indexed table
// made again from the description: the organ's own, or null and why in err.
namespace {

struct KindRank {
    const char *cls, *rank;
};
const KindRank KIND_RANKS[] = {{"FlueOrganProperties", "principal 8"},      {"OrganGedaktProperties", "flute 8"},
                               {"OrganGambaProperties", "gamba 8"},         {"OrganTrumpetProperties", "trumpet 8"},
                               {"OrganClarionProperties", "reed 4"},        {"OrganCromorneProperties", "reed 8"},
                               {"OrganOboeProperties", "oboe 8"},           {"OrganBassonProperties", "reed 16"},
                               {"OrganVoxHumanaProperties", "vox humana 8"}};

int named_rank(const OrganSpec *o, const std::string &n)
{
    for (int i = 0; i < o->n_rank; i++)
        if (n == o->rank[i].key)
            return i;
    return -1;
}

// the kinds organ's rank of a kind (its class's name), -1 none
int kind_rank(const OrganSpec *kinds, const std::string &cls)
{
    for (const KindRank &k : KIND_RANKS)
        if (cls == k.cls)
            return named_rank(kinds, k.rank);
    return -1;
}

double num(const sess::J *j, double d = 0.0) { return j ? j->d(d) : d; }

// a rank's fields (RANK_FIELDS) as the pipe's tables and voice
bool rank_tables(const sess::J &f, NvBakedStop &t, NvRankVoice &v, const std::string &name, std::string &why)
{
    const sess::J *pts = f.get("mode_gains_points");
    if (!pts || !pts->is(sess::J::ARR) || pts->a.empty() || pts->a.size() > 8) {
        why = name + ": its tables (1 to 8)";
        return false;
    }
    t = NvBakedStop{};
    t.n_pts = (int)pts->a.size();
    for (int i = 0; i < t.n_pts; i++) {
        const sess::J &pt = pts->a[(size_t)i];
        if (pt.a.size() != 2 || pt.a[1].a.size() != 32) {
            why = name + ": a table of 32 harmonics";
            return false;
        }
        t.pts_hz[i] = pt.a[0].d();
        for (int h = 0; h < 32; h++)
            t.pts_g[i][h] = pt.a[1].a[(size_t)h].d();
    }
    v = NvRankVoice{};
    snprintf(v.name, sizeof v.name, "%s", name.c_str());
    v.initial_gain = num(f.get("initial_gain"));
    v.speech_cycles = num(f.get("speech_cycles"));
    v.speech_exp = num(f.get("speech_harmonic_exp"));
    v.attack_s = num(f.get("attack_time"));
    return true;
}

}  // namespace

// ONE STOP OF AN ORGAN VOICED AGAIN (the pipe bench, hostsession.cpp: GS 16.29): frame's copy, every
// table its own, with the stop's pipe the rank rank_json describes (a rank's fields: its tables, gain,
// speech, wind) -- its pipe's body, release, seed and attack as they were, so a rank given back as it
// is, is the organ as it is. Null and why where it cannot be (no such stop, the organ's own rank --
// its pipe is its note's class, not the organ's)
extern "C" OrganSpec *nv_uorgan_revoice(const OrganSpec *frame, const char *stop, const char *rank_json, char *err, int errlen)
{
    sess::J f;
    if (!frame || !stop || !rank_json || !sess::parse(rank_json, f) || !f.is(sess::J::OBJ)) {
        say(err, errlen, "no organ, or no rank");
        return nullptr;
    }
    int i = -1;
    for (int r = 0; r < frame->n_rank; r++)
        if (!strcmp(frame->rank[r].key, stop))
            i = r;
    const int k = i >= 0 ? frame->rank[i].spec : -1;
    if (k < 0 || k >= frame->n_pipe) {
        say(err, errlen, std::string(stop) + ": no such stop, or the organ's own rank");
        return nullptr;
    }
    NvBakedStop t;
    NvRankVoice v;
    std::string why;
    if (!rank_tables(f, t, v, stop, why)) {
        say(err, errlen, why);
        return nullptr;
    }
    OrganSpec *o = new OrganSpec(*frame);
    nv::own::own_all(o);
    OrganPipe &q = o->pipe[k];
    const long long salt = q.tmpl.section_salt;
    const int aset = q.attack_set;
    const double atime = q.attack_time;
    nv_uorgan_voice_pipe(o, k, &t, &v);
    q.tmpl.section_salt = salt;
    q.attack_set = aset;
    q.attack_time = atime;
    NV_OWN(*o, OrganSpec, fam_a)[i] = num(f.get("wind_pitch_exp"));
    NV_OWN(*o, OrganSpec, fam_b)[i] = num(f.get("wind_level_exp"));
    NV_OWN(*o, OrganSpec, draw_u)[i] = num(f.get("wind_draw_units"), 1.0);
    NV_OWN(*o, OrganSpec, draw_e)[i] = num(f.get("wind_draw_exp"), frame->draw_e[i]);
    NV_OWN(*o, OrganSpec, touch_cyc)[i] = num(f.get("speech_cycles"));
    return o;
}

// A TREMULANT TAB's OWN NUMBERS (organ_construct.describe_stops "tremulant": its kind, the sine's, the valve's,
// the flap's -- native.py's export of wind.Wind's sets): the k-th tremulant of the organ being built is the one
// placed in it, not its frame's. The first's live in v_* / f_* (the VOICE knobs'), its sets only the ramp; a
// further one with none is the first's (kind 3); a first with none keeps the frame's (a description from before)
static void trem_set(OrganSpec *o, int k, const sess::J *t)
{
    if (k > 2)
        return;
    double (*tv)[7] = NV_OWN(*o, OrganSpec, t_valve), (*tf)[7] = NV_OWN(*o, OrganSpec, t_flap);
    const bool own = t && t->is(sess::J::OBJ);
    if (!own && k == 0)
        return;
    const sess::J *kd = own ? t->get("kind") : nullptr;
    const std::string kind = kd && kd->is(sess::J::STR) ? kd->s : "";
    const int ki = !own ? 3 : kind == "valve" ? 1 : kind == "flap" ? 2 : 0;
    double v[7] = {}, f[7] = {}, sn[2] = {};
    auto read = [&](const char *nm, double *to, size_t n) {
        const sess::J *a = own ? t->get(nm) : nullptr;
        for (size_t q = 0; a && a->is(sess::J::ARR) && q < n && q < a->a.size(); q++)
            to[q] = a->a[q].d();
    };
    read("valve", v, 7);
    read("flap", f, 7);
    read("sine", sn, 2);
    o->t_kind[k] = ki;
    for (int q = 0; q < 7; q++) {
        tv[k][q] = k && ki == 1 ? v[q] : 0.0;
        tf[k][q] = k && ki == 2 ? f[q] : 0.0;
    }
    if (k == 0) {
        tv[0][6] = ki == 1 ? v[6] : 0.0;        // (the ramp)
        o->v_w = v[0], o->v_zeta = v[1], o->v_gain = v[2], o->v_q0 = v[3], o->v_tau = v[4], o->v_vent = v[5];
        o->f_hz = own && t->get("flap_hz") ? t->get("flap_hz")->d() : 0.0;
        o->f_zeta = f[1], o->f_gain = f[2], o->f_q0 = f[3], o->f_g = f[4], o->f_unit = f[5], o->f_leak = f[6];
        o->trem_hz = sn[0], o->trem_depth = sn[1];     // (its decay a block's: the frame's)
    }
    o->has_valve = 0;
    for (int q = 0; q < 3; q++)
        o->has_valve = o->has_valve || o->t_kind[q] == 1;
}

OrganSpec *nv_uorgan_build(const OrganSpec *console, const OrganSpec *kinds, const char *json, char *err, int errlen)
{
    sess::J d;
    std::string why;
    auto fail = [&](const std::string &w) -> OrganSpec * {
        say(err, errlen, w);
        return nullptr;
    };
    if (!console || !kinds || !json || !sess::parse(json, d) || !d.is(sess::J::OBJ))
        return fail("no console, no kinds, or the description is not a JSON object");
    const sess::J *stops = d.get("stops"), *ranks = d.get("ranks"), *hr = d.get("host_rank");
    const std::string oname = d.get("name") ? d.get("name")->s : "", hkind = d.get("kind") ? d.get("kind")->s : "";
    if (!stops || !stops->is(sess::J::ARR) || !ranks || !ranks->is(sess::J::OBJ))
        return fail("a description has its stops (a list) and its ranks (an object)");
    const int n = (int)stops->a.size();
    if (n < 1 || n > NV_MAX_RANK || n > 7 * console->n_wccs)
        return fail("stops: " + std::to_string(n) + " (1 to " + std::to_string(std::min(NV_MAX_RANK, 7 * console->n_wccs))
                    + ", the stop word's reach)");
    const int hk = kind_rank(kinds, hkind);
    if (hk < 0)
        return fail("the host's kind " + hkind + " is not one of the kinds");
    OrganSpec *o = new OrganSpec(*console);
    nv::own::own_all(o);
    const OrganRank blank_r = kinds->rank[NV_MAX_RANK - 1];
    const OrganPipe blank_p = kinds->pipe[NV_MAX_PIPE - 1];
    // THE PIPES: the host's (its kind's, voiced as its own rank), then each rank's at its first stop
    std::vector<std::string> pipe_cls = {oname};
    for (int k = 0; k < NV_MAX_PIPE; k++)
        o->pipe[k] = blank_p;
    o->pipe[0] = kinds->pipe[std::max(kinds->rank[hk].spec, 0)];
    o->n_pipe = 1;
    NvBakedStop t;
    NvRankVoice v;
    if (hr && hr->is(sess::J::OBJ)) {
        if (!rank_tables(*hr, t, v, oname, why)) {
            delete o;
            return fail(why);
        }
        nv_uorgan_voice_pipe(o, 0, &t, &v);
    }
    // THE RANK-INDEXED TABLES, every one made again (nothing of the console's ranks kept)
    {
#define NV_UB_ZERO(field, T)                                                                   \
    {                                                                                          \
        T *a_ = NV_OWN(*o, OrganSpec, field);                                                  \
        for (int i_ = 0; i_ < NV_MAX_RANK; i_++)                                               \
            a_[i_] = T();                                                                      \
    }
        NV_UB_ZERO(fam_a, double);
        NV_UB_ZERO(fam_b, double);
        NV_UB_ZERO(draw_u, double);
        NV_UB_ZERO(draw_e, double);
        NV_UB_ZERO(rank_div, int);
        NV_UB_ZERO(touch_cyc, double);
        NV_UB_ZERO(touch_att, double);
        NV_UB_ZERO(rank_choir, int);
        NV_UB_ZERO(rank_half, int);
        NV_UB_ZERO(rank_hpipe, int);
        NV_UB_ZERO(cpl_tab, int);
        NV_UB_ZERO(cpl_bit, int);
        NV_UB_ZERO(cpl_want, int);
        NV_UB_ZERO(order, int);
        NV_UB_ZERO(pipe_src1, int);
        NV_UB_ZERO(pipe_semis, int);
#undef NV_UB_ZERO
        int *kr = NV_OWN(*o, OrganSpec, kcpl_rank), *kd = NV_OWN(*o, OrganSpec, kcpl_divs);
        int *kk = NV_OWN(*o, OrganSpec, kcpl_kbd), *ks = NV_OWN(*o, OrganSpec, kcpl_semis);
        for (int i = 0; i < NV_MAX_KCPL; i++)
            kr[i] = kd[i] = kk[i] = ks[i] = 0;
        double(*lv)[NV_MAX_RANK] = NV_OWN(*o, OrganSpec, lvl_db);
        long long *lm = NV_OWN(*o, OrganSpec, lvl_mask);
        for (int g = 0; g < 8; g++) {
            for (int i = 0; i < NV_MAX_RANK; i++)
                lv[g][i] = 0.0;
            lm[g] = 0;
            o->lvl_rank[g] = 0;
        }
        o->n_lvl = 0;
        o->n_sus = 0;
        for (int q = 0; q < 4; q++)
            o->sus_rank[q] = 0;
    }
    for (int i = 0; i < NV_MAX_RANK; i++)
        o->rank[i] = blank_r;
    std::vector<std::string> names;
    for (const sess::J &sd : stops->a)
        names.push_back(sd.get("name") ? sd.get("name")->s : "");
    double *fa = NV_OWN(*o, OrganSpec, fam_a), *fb = NV_OWN(*o, OrganSpec, fam_b);
    double *du = NV_OWN(*o, OrganSpec, draw_u), *de = NV_OWN(*o, OrganSpec, draw_e);
    double *tc = NV_OWN(*o, OrganSpec, touch_cyc), *ta = NV_OWN(*o, OrganSpec, touch_att);
    int *rd = NV_OWN(*o, OrganSpec, rank_div), *ct = NV_OWN(*o, OrganSpec, cpl_tab);
    int *ps = NV_OWN(*o, OrganSpec, pipe_src1), *pm = NV_OWN(*o, OrganSpec, pipe_semis);
    int *kcr = NV_OWN(*o, OrganSpec, kcpl_rank), *kcd = NV_OWN(*o, OrganSpec, kcpl_divs);
    int *kck = NV_OWN(*o, OrganSpec, kcpl_kbd), *kcs = NV_OWN(*o, OrganSpec, kcpl_semis);
    int *ord = NV_OWN(*o, OrganSpec, order);
    int trem = -1, n_more = 0, n_kcpl = 0;
    long long dflt = 0;
    for (int i = 0; i < n; i++) {
        const sess::J &sd = stops->a[(size_t)i];
        const std::string kind = sd.get("kind") ? sd.get("kind")->s : "";
        OrganRank &r = o->rank[i];
        char *key = NV_OWN(r, OrganRank, key);
        memset(key, 0, 64);
        if (names[(size_t)i].size() >= 64) {
            delete o;
            return fail(names[(size_t)i] + ": a stop's name under 64 bytes");
        }
        snprintf(key, 64, "%s", names[(size_t)i].c_str());
        r.keylen = (int)names[(size_t)i].size();
        r.gain = num(sd.get("gain"));
        const sess::J *cp = sd.get("compass");
        r.lo = cp && cp->is(sess::J::ARR) ? (int)cp->a[0].i() : 0;
        r.hi = cp && cp->is(sess::J::ARR) ? (int)cp->a[1].i() : 127;
        rd[i] = (int)num(sd.get("division"));
        ct[i] = -1;
        if (sd.get("default") && sd.get("default")->b)
            dflt |= 1LL << i;
        if (kind == "coupler" || kind == "tremulant") {
            r.n_ratio = 0;
            r.spec = r.pipe = 0;
            r.no_leak = 0;
            if (kind == "coupler") {
                if (n_kcpl >= NV_MAX_KCPL) {
                    delete o;
                    return fail("more than " + std::to_string(NV_MAX_KCPL) + " couplers");
                }
                int m = 0;
                for (const sess::J &x : sd.get("from_divisions")->a)
                    m |= 1 << (int)x.i();
                kcr[n_kcpl] = i;
                kcd[n_kcpl] = m;
                kck[n_kcpl] = (int)num(sd.get("to_keyboard"));
                kcs[n_kcpl] = (int)num(sd.get("semis"));
                n_kcpl++;
            } else if (trem < 0) {
                trem = i;
                trem_set(o, 0, sd.get("tremulant"));
                const sess::J *dv = sd.get("divisions");
                int m = 0;
                for (int q = 0; q < o->n_div; q++) {
                    bool in = !dv || dv->is(sess::J::NUL);
                    if (dv && dv->is(sess::J::ARR))
                        for (const sess::J &x : dv->a)
                            in = in || x.i() == q;
                    m |= (int)in << q;
                }
                o->trem_div_mask = m;
            } else {
                if (n_more >= 2) {
                    delete o;
                    return fail("more than three tremulants");
                }
                int m = 0;
                for (const sess::J &x : sd.get("divisions")->a)
                    m |= 1 << (int)x.i();
                o->trem_more_rank[n_more] = i;
                o->trem_more_mask[n_more] = m;
                n_more++;
                trem_set(o, n_more, sd.get("tremulant"));
            }
            continue;
        }
        if (kind != "rank" && kind != "mixture") {
            delete o;
            return fail(names[(size_t)i] + ": a stop's kind is rank, mixture, tremulant or coupler");
        }
        // the rank's class: its pipe (the kind's, voiced as it), or the host's own
        const sess::J *rc = sd.get("rank");
        const bool own = rc && rc->is(sess::J::STR);
        const sess::J *rf = own ? ranks->get(rc->s) : nullptr;
        const std::string rkind = rf && rf->get("kind") ? rf->get("kind")->s : hkind;
        const int tk = kind_rank(kinds, rkind);
        if ((own && !rf) || tk < 0) {
            delete o;
            return fail(names[(size_t)i] + ": its rank " + (own ? rc->s : std::string("(the host's)")) + " or its kind");
        }
        r = kinds->rank[tk];               // (its kind's release, band by band, and the rest of a pipe rank)
        key = NV_OWN(r, OrganRank, key);
        memset(key, 0, 64);
        snprintf(key, 64, "%s", names[(size_t)i].c_str());
        r.keylen = (int)names[(size_t)i].size();
        r.gain = num(sd.get("gain"));
        r.lo = cp && cp->is(sess::J::ARR) ? (int)cp->a[0].i() : 0;
        r.hi = cp && cp->is(sess::J::ARR) ? (int)cp->a[1].i() : 127;
        double *ra = NV_OWN(r, OrganRank, ratio);
        int *cn = NV_OWN(r, OrganRank, comp_n);
        double *ch = NV_OWN(r, OrganRank, comp_hz);
        double(*cr)[8] = (double(*)[8])NV_OWN(r, OrganRank, comp_r);
        memset(ra, 0, NV_BYTES_OrganRank_ratio);
        memset(cn, 0, NV_BYTES_OrganRank_comp_n);
        memset(ch, 0, NV_BYTES_OrganRank_comp_hz);
        memset(cr, 0, NV_BYTES_OrganRank_comp_r);
        r.n_comp = 0;
        if (kind == "mixture") {
            const sess::J *pp = sd.get("pitches");
            r.compound = 1;
            r.n_ratio = (int)pp->a.size();
            for (int q = 0; q < r.n_ratio && q < 8; q++)
                ra[q] = pp->a[(size_t)q].d();
            const sess::J *br = sd.get("breaks");
            if (br && br->is(sess::J::ARR)) {
                r.n_comp = (int)br->a.size();
                for (int q = 0; q < r.n_comp && q < 64; q++) {
                    ch[q] = br->a[(size_t)q].a[0].d();
                    cn[q] = (int)br->a[(size_t)q].a[1].a.size();
                    for (int j = 0; j < cn[q] && j < 8; j++)
                        cr[q][j] = br->a[(size_t)q].a[1].a[(size_t)j].d();
                }
            }
        } else {
            r.compound = 0;
            r.n_ratio = 1;
            const double dc = num(sd.get("detune_cents"));
            ra[0] = dc != 0.0 ? num(sd.get("pitch")) * std::pow(2.0, dc / 1200.0) : num(sd.get("pitch"));
        }
        // its pipe: the host's (-1), or its class's, added at its first stop
        int spec = -1;
        if (own) {
            auto it = std::find(pipe_cls.begin(), pipe_cls.end(), rc->s);
            if (it != pipe_cls.end())
                spec = (int)(it - pipe_cls.begin());
            else {
                spec = nv_uorgan_add_pipe(o, 0);
                if (spec < 0) {
                    delete o;
                    return fail("more than " + std::to_string(NV_MAX_PIPE) + " pipes");
                }
                o->pipe[spec] = kinds->pipe[std::max(kinds->rank[tk].spec, 0)];
                if (!rank_tables(*rf, t, v, rc->s + "Rank", why)) {
                    delete o;
                    return fail(why);
                }
                nv_uorgan_voice_pipe(o, spec, &t, &v);
                pipe_cls.push_back(rc->s);
            }
        }
        r.spec = spec;
        r.pipe = -1;
        r.no_leak = own ? 1 : 0;
        r.only_drawn = 0;
        if (o->spiral) {
            const sess::J *sp = sd.get("spatial");
            r.sp_off = sp ? sp->a[0].d() : o->spatial_default[0];
            r.sp_split = sp ? sp->a[1].d() : o->spatial_default[1];
        }
        // its wind: its class's (every kind answers its own), the host's for the host's rank
        const sess::J *wf = own ? rf : hr;
        if (wf) {
            fa[i] = num(wf->get("wind_pitch_exp"));
            fb[i] = num(wf->get("wind_level_exp"));
            du[i] = num(wf->get("wind_draw_units"), 1.0);
            de[i] = num(wf->get("wind_draw_exp"), kinds->draw_exp);
            tc[i] = num(wf->get("speech_cycles"));
            ta[i] = num(wf->get("attack_time"));
        } else {                            // (a plain host: its kind's own rank's)
            fa[i] = kinds->fam_a[hk], fb[i] = kinds->fam_b[hk], du[i] = kinds->draw_u[hk], de[i] = kinds->draw_e[hk];
            tc[i] = kinds->touch_cyc[hk], ta[i] = kinds->touch_att[hk];
        }
        const sess::J *bw = sd.get("borrow");
        if (bw && bw->is(sess::J::ARR)) {
            const auto it = std::find(names.begin(), names.end(), bw->a[0].s);
            if (it == names.end()) {
                delete o;
                return fail(names[(size_t)i] + ": borrows a stop the organ has not: " + bw->a[0].s);
            }
            ps[i] = (int)(it - names.begin()) + 1;
            pm[i] = (int)bw->a[1].i();
        }
    }
    o->n_rank = n;
    // the scalars a rank's index: the Tremulant's (by its name, as the export), the others none
    auto idx = [&](const char *nm) {
        const auto it = std::find(names.begin(), names.end(), nm);
        return it == names.end() ? -1 : (int)(it - names.begin());
    };
    o->trem_rank = idx("tremulant");
    if (trem < 0)
        o->trem_div_mask = 0;
    o->n_trem_more = n_more;
    for (int q = n_more; q < 2; q++)
        o->trem_more_rank[q] = o->trem_more_mask[q] = 0;
    o->expr_rank = idx("expression");
    o->perc_rank = idx("percussion");
    o->htrem_rank = idx("tremolo");
    o->prolong_rank = idx("prolongement");
    o->gj_rank = -1;
    o->gj_mask = 0;
    // (A STOP THAT BRINGS ON RANKS, its description's "brings": a Cornet its Bourdon row --
    //  tonelib stop_brings, organ_construct.describe_stops; one it names that the organ has not is left)
    o->n_bring = 0;
    for (int i = 0; i < n && o->n_bring < 4; i++) {
        const sess::J *bg = stops->a[(size_t)i].get("brings");
        if (!bg || !bg->is(sess::J::ARR))
            continue;
        long long m = 0;
        for (const sess::J &x : bg->a) {
            const int q = idx(x.s.c_str());
            if (q >= 0)
                m |= 1LL << q;
        }
        if (m) {
            o->bring_rank[o->n_bring] = i;
            o->bring_mask[o->n_bring++] = m;
        }
    }
    for (int q = 0; q < 2; q++)             // (a harmonium's stops: a pipe organ has none, as the export leaves them)
        o->fixe_rank[q] = o->fexpr_rank[q] = o->meta_rank[q] = 0;
    o->siren_up = 0;
    o->n_kcpl = n_kcpl;
    o->default_stops = dflt;
    // the crescendo's order (every stop in its order where the description gives none)
    {
        const sess::J *co = d.get("crescendo_order");
        int k = 0;
        if (co && co->is(sess::J::ARR)) {
            for (const sess::J &x : co->a) {
                const auto it = std::find(names.begin(), names.end(), x.s);
                if (it == names.end()) {
                    delete o;
                    return fail("the crescendo names a stop the organ has not: " + x.s);
                }
                ord[k++] = (int)(it - names.begin());
            }
        } else
            for (; k < n; k++)
                ord[k] = k;
        o->n_order = k;
    }
    say(err, errlen, "");
    return o;
}

// THE CONSOLE FROM DIVISIONS (organlib.h NvConsolePlan): the base organ's copy, its own tables, then
// its divisions, keyboards, boxes, case and stop word as the plan has them -- each division's case
// and each box's constants its source's. The ranks nv_uorgan_build puts in after. nullptr: why in err.
OrganSpec *nv_uorgan_console(const NvConsolePlan *pl, char *err, int errlen)
{
    if (!pl || !pl->base || pl->n_div < 1 || pl->n_div > NV_MAX_DIV || pl->n_kbd < 0 || pl->n_kbd > NV_MAX_KBD ||
        pl->n_box < 0 || pl->n_box > NV_MAX_BOX || pl->n_wccs < 1 || pl->n_wccs > NV_MAX_WCC) {
        say(err, errlen, "a console of 1 to " + std::to_string(NV_MAX_DIV) + " divisions, " + std::to_string(NV_MAX_KBD) +
                             " keyboards, " + std::to_string(NV_MAX_BOX) + " swell boxes");
        return nullptr;
    }
    for (int d = 0; d < pl->n_div; d++)
        if (!pl->src[d] || pl->src_div[d] < 0 || pl->src_div[d] >= std::max(pl->src[d]->n_div, 1) ||
            pl->kbd[d] >= pl->n_kbd || pl->box[d] >= pl->n_box) {
            say(err, errlen, "division " + std::to_string(d) + ": its source, keyboard or box");
            return nullptr;
        }
    OrganSpec *o = new OrganSpec(*pl->base);
    nv::own::own_all(o);
    o->n_div = pl->n_div;
    // its keyboards
    o->console = pl->n_kbd > 0;
    o->n_kbd = pl->n_kbd;
    o->kbd_pedal = pl->kbd_pedal;
    for (int k = 0; k < NV_MAX_KBD; k++)
        o->kbd_divs[k] = 0;
    for (int d = 0; d < pl->n_div; d++)
        if (pl->kbd[d] >= 0)
            o->kbd_divs[pl->kbd[d]] |= 1 << d;
    // its swell boxes: each its source box's constants, on its pedal
    o->n_box = pl->n_box;
    for (int d = 0; d < NV_MAX_DIV; d++)
        o->div_box1[d] = d < pl->n_div && pl->box[d] >= 0 ? pl->box[d] + 1 : 0;
    for (int b = 0; b < NV_MAX_BOX; b++) {
        const OrganSpec *bs = b < pl->n_box ? pl->box_src[b] : nullptr;
        const int bi = b < pl->n_box ? pl->box_src_i[b] : 0;
        o->box_cc[b] = b < pl->n_box ? pl->box_cc[b] : 0;
        if (bs && bi >= 0 && bi < NV_MAX_BOX) {
            o->sb_surf[b] = bs->sb_surf[bi], o->sb_alpha[b] = bs->sb_alpha[bi], o->sb_alpha_hz[b] = bs->sb_alpha_hz[bi];
            o->sb_gap[b] = bs->sb_gap[bi], o->sb_shutter[b] = bs->sb_shutter[bi], o->sb_wall[b] = bs->sb_wall[bi];
        }
    }
    if (pl->n_box > 0 && pl->box_src[0] && pl->box_src[0]->n_box > 0) {     // (the bands: every box's alike)
        double *fc = NV_OWN(*o, OrganSpec, sb_fc), *ed = NV_OWN(*o, OrganSpec, sb_edge);
        const double *sfc = pl->box_src[0]->sb_fc, *sed = pl->box_src[0]->sb_edge;
        std::copy(sfc, sfc + 9, fc);
        std::copy(sed, sed + 8, ed);
    }
    // its case: each division's its source division's
    o->has_case = o->has_caseq = 0;
    for (int d = 0; d < pl->n_div; d++)
        o->has_case |= pl->src[d]->has_case, o->has_caseq |= pl->src[d]->has_caseq;
    {
        double(*cd)[156] = (double(*)[156])NV_OWN(*o, OrganSpec, case_db);
        double(*cq)[156] = (double(*)[156])NV_OWN(*o, OrganSpec, caseq_db);
        for (int d = 0; d < NV_MAX_DIV; d++)
            for (int i = 0; i < 156; i++)
                cd[d][i] = cq[d][i] = 0.0;
        for (int d = 0; d < pl->n_div; d++) {
            const OrganSpec *s = pl->src[d];
            const double(*sd)[156] = s->case_db;
            const double(*sq)[156] = s->caseq_db;
            if (s->has_case)
                std::copy(sd[pl->src_div[d]], sd[pl->src_div[d]] + 156, cd[d]);
            if (s->has_caseq)
                std::copy(sq[pl->src_div[d]], sq[pl->src_div[d]] + 156, cq[d]);
        }
    }
    // its stop word (and CC7: a swell's pedal where its first box is on it)
    o->n_wccs = pl->n_wccs;
    for (int c = 0; c < NV_MAX_WCC; c++)
        o->wccs[c] = c < pl->n_wccs ? pl->wccs[c] : 0;
    o->swells = (pl->wccs[0] == 11) || (pl->n_box > 0 && pl->box_cc[0] == 7);
    say(err, errlen, "");
    return o;
}

void nv_uorgan_free(OrganSpec *o) { delete o; }

// Two organs the same in value, their tables' bytes included (the identity's check): 1 the
// same, 0 not -- and where in why
int nv_uorgan_same(const OrganSpec *a, const OrganSpec *b, char *why, int whylen)
{
    OrganSpec x = *a, y = *b;
    for (int i = 0; i < NV_NSLOTS_OrganSpec; i++) {
        const NvSlot &s = NV_SLOTS_OrganSpec[i];
        const void *pa = *(const void *const *)((const char *)a + s.off);
        const void *pb = *(const void *const *)((const char *)b + s.off);
        if ((pa != pb) && memcmp(pa, pb, s.bytes) != 0) {
            say(why, whylen, "a table at offset " + std::to_string(s.off) + " (" + std::to_string(s.bytes) + " bytes)");
            return 0;
        }
        *(const void **)((char *)&x + s.off) = nullptr;
        *(const void **)((char *)&y + s.off) = nullptr;
    }
    const unsigned char *px = (const unsigned char *)&x, *py = (const unsigned char *)&y;
    for (size_t k = 0; k < sizeof(OrganSpec); k++)
        if (px[k] != py[k]) {
            say(why, whylen, "the struct at byte " + std::to_string(k));
            return 0;
        }
    say(why, whylen, "");
    return 1;
}

}  // extern "C"

// ---- THE CHECK (examples/userorgan_check.py): an export's GM 19 (program 19's organ) taken
// whole -- the same organ, every table's bytes -- and four of its ranks out of order, one
// renamed -- each with its own pipe's tables and gain, its wind's exponents and draw, its
// division, the tremulant's index and the default stops moved with them
#include "hostint.h"

namespace {
// THE PIPE KINDS in an export (GM 19 bank 99: patch_map.PIPE_KINDS_BANK, the host's PIPE_KINDS_BANK) --
// GM 19's own organ in an export made before the church organ became a pull of Audsley's
const OrganSpec *pipe_kinds(const nvh::Export &E)
{
    if (!E.vgs.empty()) {
        const int en = E.vgs[((size_t)0 * 128 + 19) * 128 + 99];
        if (en > 0 && E.vents[en].pcls >= 0 && E.cls_organ[E.vents[en].pcls] >= 0)
            return &E.organs[(size_t)E.cls_organ[E.vents[en].pcls]];
    }
    return E.prog_organ.size() > 19 && E.prog_organ[19] >= 0 ? &E.organs[(size_t)E.prog_organ[19]] : nullptr;
}


int rank_named(const OrganSpec *o, const char *name)
{
    for (int i = 0; i < o->n_rank; i++)
        if (!strcmp(o->rank[i].key, name))
            return i;
    return -1;
}

void want_line(std::string &rep, int &wrong, bool ok, const std::string &what)
{
    rep += std::string(ok ? "  ok    " : "  WRONG ") + what + "\n";
    wrong += !ok;
}

// the class name a rank of the pairs stands for: given after a '|' in its name ("rank|Class"),
// else the name itself
std::string class_name_of(const std::string &s)
{
    const size_t b = s.find('|');
    return b == std::string::npos ? s : s.substr(b + 1);
}

}  // namespace

// whether byte off of an OrganSpec lies in a table's pointer (a slot)
bool nv_uorgan_slot_ptr(size_t off)
{
    for (int i = 0; i < NV_NSLOTS_OrganSpec; i++)
        if (off >= NV_SLOTS_OrganSpec[i].off && off < NV_SLOTS_OrganSpec[i].off + sizeof(void *))
            return true;
    return false;
}

namespace {

// pipe ka of a and kb of b the same, every table (its slots in OrganSpec) and byte -- the
// template's gain aside (each note sets its own): where they differ in at
bool same_pipe_bytes(const OrganSpec *a, int ka, const OrganSpec *b, int kb, std::string &at)
{
    const size_t base_off = offsetof(OrganSpec, pipe), sz = sizeof(OrganPipe);
    const size_t oa = base_off + (size_t)ka * sz, ob = base_off + (size_t)kb * sz;
    OrganPipe x = a->pipe[ka], y = b->pipe[kb];
    for (int i = 0; i < NV_NSLOTS_OrganSpec; i++) {
        const NvSlot &s = NV_SLOTS_OrganSpec[i];
        if (s.off < oa || s.off >= oa + sz)
            continue;
        const size_t rel = s.off - oa;
        const void *pa = *(const void *const *)((const char *)a + s.off);
        const void *pb = *(const void *const *)((const char *)b + ob + rel);
        if (pa != pb && memcmp(pa, pb, s.bytes) != 0) {
            at = "a table at pipe offset " + std::to_string(rel) + " (" + std::to_string(s.bytes) + " bytes)";
            return false;
        }
        *(const void **)((char *)&x + rel) = nullptr;
        *(const void **)((char *)&y + rel) = nullptr;
    }
    x.tmpl.gain = y.tmpl.gain = 0.0;
    const unsigned char *px = (const unsigned char *)&x, *py = (const unsigned char *)&y;
    for (size_t i = 0; i < sz; i++)
        if (px[i] != py[i]) {
            at = "byte " + std::to_string(i) + " of the pipe (template at " + std::to_string(offsetof(OrganPipe, tmpl))
                 + ", init at " + std::to_string(offsetof(OrganPipe, init)) + ")";
            return false;
        }
    return true;
}

bool same_pipe(const OrganPipe &a, const OrganPipe &b)
{
    if (a.tmpl.n_pts != b.tmpl.n_pts || a.init.initial_gain != b.init.initial_gain || a.speech_cycles != b.speech_cycles
        || a.speech_harmonic_exp != b.speech_harmonic_exp || a.attack_time != b.attack_time)
        return false;
    for (int k = 0; k < a.tmpl.n_pts; k++) {
        if (a.tmpl.pts_hz[k] != b.tmpl.pts_hz[k])
            return false;
        for (int h = 0; h < 64; h++)
            if (a.tmpl.pts_g[k][h] != b.tmpl.pts_g[k][h])
                return false;
    }
    return true;
}

}  // namespace

extern "C" int nv_uorgan_selftest(const char *export_path, char *out, int outlen)
{
    std::string rep;
    int wrong = 0;
    auto want = [&](bool ok, const std::string &what) {
        rep += std::string(ok ? "  ok    " : "  WRONG ") + what + "\n";
        wrong += !ok;
    };
    static nvh::Export E;               // (kept: its map is what the organs' tables point into)
    if (!nvh::read_export(export_path, E) || !pipe_kinds(E)) {
        say(out, outlen, "cannot read " + std::string(export_path) + " or it has no organ at program 19");
        return -1;
    }
    const OrganSpec *base = pipe_kinds(E);
    rep += "the pipe kinds: " + std::to_string(base->n_rank) + " ranks, " + std::to_string(base->n_pipe) + " pipes\n";
    char why[256];
    {                                   // 1. whole: the same organ
        std::vector<int> all;
        for (int i = 0; i < base->n_rank; i++)
            all.push_back(i);
        OrganSpec *o = nv_uorgan_take(base, all.data(), (int)all.size(), nullptr, why, sizeof why);
        want(o != nullptr, std::string("taken whole ") + why);
        if (o) {
            const int same = nv_uorgan_same(base, o, why, sizeof why);
            want(same == 1, std::string("taken whole, the same organ") + (same ? "" : std::string(": differs at ") + why));
            nv_uorgan_free(o);
        }
    }
    {                                   // 2. four, out of order, one renamed
        const char *pick[4] = {"flute 8", "tremulant", "principal 8", "octave 4"};
        const char *names[4] = {"", "", "Prestant 8", ""};
        int take[4];
        bool found = true;
        for (int k = 0; k < 4; k++)
            found = found && (take[k] = rank_named(base, pick[k])) >= 0;
        want(found, "the four ranks found by name");
        OrganSpec *o = found ? nv_uorgan_take(base, take, 4, names, why, sizeof why) : nullptr;
        want(o != nullptr, std::string("four taken ") + why);
        if (o) {
            want(o->n_rank == 4, "four ranks");
            want(!strcmp(o->rank[2].key, "Prestant 8") && !strcmp(o->rank[0].key, "flute 8"),
                 std::string("named: ") + o->rank[0].key + ", " + o->rank[1].key + ", " + o->rank[2].key + ", " + o->rank[3].key);
            int moved = 0, n_ok = 0;
            for (int k = 0; k < 4; k++) {
                const OrganRank &a = o->rank[k], &b = base->rank[take[k]];
                bool ok = a.n_ratio == b.n_ratio && a.gain == b.gain && a.lo == b.lo && a.hi == b.hi;
                for (int j = 0; ok && j < a.n_ratio; j++)
                    ok = a.ratio[j] == b.ratio[j];
                for (int nt = 0; ok && nt < 128; nt++)
                    ok = a.rel_band[nt][0] == b.rel_band[nt][0] && a.rel_band[nt][2] == b.rel_band[nt][2];
                ok = ok && o->fam_a[k] == base->fam_a[take[k]] && o->fam_b[k] == base->fam_b[take[k]]
                     && o->draw_u[k] == base->draw_u[take[k]] && o->draw_e[k] == base->draw_e[take[k]]
                     && o->rank_div[k] == base->rank_div[take[k]] && o->touch_cyc[k] == base->touch_cyc[take[k]];
                for (int which = 0; ok && which < 2; which++) {
                    const int pa = which ? a.pipe : a.spec, pb = which ? b.pipe : b.spec;
                    ok = (pa < 0) == (pb < 0) && (pa < 0 || same_pipe(o->pipe[pa], base->pipe[pb]));
                }
                n_ok += ok;
                moved += a.spec != b.spec;
            }
            want(n_ok == 4, "each rank's ratio, gain, compass, release, wind, draw, division, touch and pipes its own ("
                                + std::to_string(n_ok) + " of 4; " + std::to_string(moved) + " pipes renumbered)");
            want(o->n_pipe <= base->n_pipe && o->n_pipe >= 2, "pipes compacted: " + std::to_string(o->n_pipe) + " of " +
                                                                 std::to_string(base->n_pipe));
            want(o->trem_rank == (base->trem_rank >= 0 ? 1 : -1),
                 "the tremulant's rank " + std::to_string(base->trem_rank) + " -> " + std::to_string(o->trem_rank));
            int dflt = 0;
            for (int k = 0; k < 4; k++)
                dflt |= (int)((base->default_stops >> take[k]) & 1) << k;
            want(o->default_stops == dflt, "the default stops moved (" + std::to_string(o->default_stops) + ")");
            nv_uorgan_free(o);
        }
    }
    {                                   // 3. refused: a rank twice, out of range
        int twice[2] = {0, 0}, far[1] = {base->n_rank};
        const bool r1 = !nv_uorgan_take(base, twice, 2, nullptr, why, sizeof why);
        want(r1, std::string("a rank twice refused: ") + why);
        const bool r2 = !nv_uorgan_take(base, far, 1, nullptr, why, sizeof why);
        want(r2, std::string("a rank out of range refused: ") + why);
    }
    say(out, outlen, rep);
    return wrong;
}

// THE CHECK OF A DESCRIBED ORGAN BUILT: json (Audsley's organ described) built on GM 19's kinds,
// its console from his organ SCRAMBLED (every rank-indexed table reversed: a field the build
// forgot would keep the reversed one), must be his organ to the byte, every table
extern "C" int nv_uorgan_build_selftest(const char *export_path, const char *json, char *out, int outlen)
{
    std::string rep;
    int wrong = 0;
    static nvh::Export E;
    if (!nvh::read_export(export_path, E) || !pipe_kinds(E)) {
        say(out, outlen, "cannot read " + std::string(export_path));
        return -1;
    }
    const OrganSpec *gm = pipe_kinds(E), *aud = nullptr;
    for (const OrganSpec &o : E.organs)
        if (&o != gm && rank_named(&o, "major principal 8") >= 0)
            aud = &o;
    if (!aud) {
        say(out, outlen, "no Audsley organ in the export");
        return -1;
    }
    char why[256];
    std::vector<int> rev;
    for (int i = aud->n_rank - 1; i >= 0; i--)
        rev.push_back(i);
    OrganSpec *scr = nv_uorgan_take(aud, rev.data(), (int)rev.size(), nullptr, why, sizeof why);
    want_line(rep, wrong, scr != nullptr, std::string("his organ scrambled ") + why);
    if (!scr) {
        say(out, outlen, rep);
        return wrong;
    }
    // (the console's own fields, take's clearing undone: they are not the stops')
    scr->console = aud->console, scr->n_kbd = aud->n_kbd, scr->kbd_pedal = aud->kbd_pedal;
    for (int k = 0; k < NV_MAX_KBD; k++)
        scr->kbd_divs[k] = aud->kbd_divs[k];
    OrganSpec *b = nv_uorgan_build(scr, gm, json, why, sizeof why);
    want_line(rep, wrong, b != nullptr, std::string("built from the description ") + why);
    if (b) {
        int same = nv_uorgan_same(aud, b, why, sizeof why);
        std::string at = why;
        if (!same) {                    // (where: a rank, a pipe, or the organ's own)
            for (int i = 0; i < NV_MAX_RANK && same == 0; i++) {
                const unsigned char *x = (const unsigned char *)&aud->rank[i], *y = (const unsigned char *)&b->rank[i];
                for (size_t q = 0; q < sizeof(OrganRank); q++)
                    if (x[q] != y[q] && !nv_uorgan_slot_ptr(offsetof(OrganSpec, rank) + (size_t)i * sizeof(OrganRank) + q)) {
                        at += "; rank " + std::to_string(i) + " (" + aud->rank[i].key + ") byte " + std::to_string(q);
                        break;
                    }
                if (at != why)
                    break;
            }
            for (int k = 0; k < NV_MAX_PIPE && at == why; k++) {
                std::string w;
                if (!same_pipe_bytes(aud, k, b, k, w))
                    at += "; pipe " + std::to_string(k) + ": " + w;
            }
        }
        want_line(rep, wrong, same == 1, std::string("Audsley's organ built from its description on GM 19's kinds is his organ")
                                              + (same ? ", to the byte" : ": differs at " + at));
        nv_uorgan_free(b);
    }
    nv_uorgan_free(scr);
    say(out, outlen, rep);
    return wrong;
}

// THE CHECK OF A BAKED RANK'S PIPE: each of another organ's ranks (pairs: "its rank=GM 19's
// rank of its kind;...", Audsley's) rebuilt as its kind's pipe in GM 19 voiced with its own
// tables, gain and speech (nv_uorgan_voice_pipe) is its own pipe, every table's bytes and
// every field (the template's gain aside: each note sets it)
extern "C" int nv_uorgan_voice_selftest(const char *export_path, const char *pairs, char *out, int outlen)
{
    std::string rep;
    int wrong = 0, n = 0;
    static nvh::Export E;
    if (!nvh::read_export(export_path, E) || !pipe_kinds(E)) {
        say(out, outlen, "cannot read " + std::string(export_path));
        return -1;
    }
    const OrganSpec *base = pipe_kinds(E);
    std::vector<std::pair<std::string, std::string>> pr;
    for (const char *p = pairs; *p;) {
        const char *e = strchr(p, ';');
        std::string item(p, e ? (size_t)(e - p) : strlen(p));
        const size_t eq = item.find('=');
        if (eq != std::string::npos)
            pr.emplace_back(item.substr(0, eq), item.substr(eq + 1));
        if (!e)
            break;
        p = e + 1;
    }
    const OrganSpec *other = nullptr;
    for (const OrganSpec &o : E.organs)
        if (&o != base && !pr.empty() && rank_named(&o, pr[0].first.substr(0, pr[0].first.find('|')).c_str()) >= 0)
            other = &o;
    if (!other) {
        say(out, outlen, "no organ with a rank named " + (pr.empty() ? std::string("?") : pr[0].first));
        return -1;
    }
    char why[256];
    std::vector<int> all;
    for (int i = 0; i < base->n_rank; i++)
        all.push_back(i);
    for (const auto &[mine, kind] : pr) {
        const std::string rname = mine.substr(0, mine.find('|'));
        const int ra = rank_named(other, rname.c_str()), rb = rank_named(base, kind.c_str());
        if (ra < 0 || rb < 0) {
            want_line(rep, wrong, false, rname + " or " + kind + " not found");
            continue;
        }
        const int pa = std::max(other->rank[ra].spec, 0), pb = std::max(base->rank[rb].spec, 0);
        const OrganPipe &src = other->pipe[pa];
        OrganSpec *o = nv_uorgan_take(base, all.data(), (int)all.size(), nullptr, why, sizeof why);
        const int k = nv_uorgan_add_pipe(o, pb);
        NvBakedStop t{};
        t.n_pts = src.tmpl.n_pts;
        for (int i = 0; i < t.n_pts; i++) {
            t.pts_hz[i] = src.tmpl.pts_hz[i];
            for (int h = 0; h < 32; h++)
                t.pts_g[i][h] = src.tmpl.pts_g[i][h];
        }
        NvRankVoice v{};
        snprintf(v.name, sizeof v.name, "%s%s", class_name_of(mine).c_str(), pa ? "Rank" : "");
        v.initial_gain = src.init.initial_gain;
        v.speech_cycles = src.speech_cycles;
        v.speech_exp = src.speech_harmonic_exp;
        v.attack_s = src.attack_time;
        nv_uorgan_voice_pipe(o, k, &t, &v);
        std::string at;
        const bool same = same_pipe_bytes(o, k, other, pa, at);
        want_line(rep, wrong, same, rname + ": GM 19's " + kind + " pipe voiced as it" + (same ? "" : ", differs at " + at));
        n++;
        nv_uorgan_free(o);
    }
    rep += std::to_string(n) + " ranks rebuilt\n";
    say(out, outlen, rep);
    return wrong;
}

// ---- A RANK VOICED AGAIN FROM ITS CONSTRUCTION (the builder card): a description's rank
// "build" (organ_construct.organ_builds) and its organ's "voicing" -- the pipe composed with
// its rank's scaling on its chest's wind, baked at its anchors (the two references apart:
// morph's principal, the "modes" speech's reference), levelled with its regulation at its
// level keys (a held rank: its bake as it is), and its pipe's simulated balance level ----
namespace {

sess::J rnum(double v) { return std::isfinite(v) ? sess::real(v) : sess::null(); }

bool flue_pipe_of(const sess::J &p, NvFluePipe &o)
{
    o = NvFluePipe{};
    const sess::J *d = p.get("d");          // (none: a straight-line scale's pipe, its diameters the rank's)
    o.at_hz = num(p.get("at_hz"), NV_PS_REF_HZ);
    o.d = d ? d->d() : 0.0;
    const sess::J *e = p.get("end");
    const std::string en = e && e->is(sess::J::STR) ? e->s : "open";
    o.end = en == "stopped" ? NV_PS_STOPPED : en == "chimney" ? NV_PS_CHIMNEY : en == "conical" ? NV_PS_CONICAL : NV_PS_OPEN;
    if (const sess::J *c = p.get("chimney"); c && c->is(sess::J::ARR) && c->a.size() == 2) {
        o.chim_l = c->a[0].d();
        o.chim_r = c->a[1].d();
    }
    o.taper = num(p.get("taper"));
    o.wood = num(p.get("wood")) != 0.0;
    o.mouth = num(p.get("mouth"));
    o.mouths = num(p.get("mouths"));
    o.cutup = num(p.get("cutup"));
    o.flue = num(p.get("flue"));
    o.offset = num(p.get("offset"), 0.1);
    o.sat = num(p.get("sat"), -1.0);
    o.vent = num(p.get("vent"));
    o.morph = num(p.get("morph")) != 0.0;
    // the carried jet's (pipe_layers FLUE "pipe"): the pipe's own model and the voicer's parts
    const sess::J *jt = p.get("jet");
    o.jet = jt && jt->is(sess::J::STR) && jt->s == "carried";
    o.nicks = num(p.get("nicks"));
    const sess::J *br = p.get("bridge");    // (true: the standing bridge; a number: the voicer's placing of it)
    o.bridge = !br || br->is(sess::J::NUL) ? 0.0 : br->is(sess::J::BOOL) ? (br->b ? -1.0 : 0.0) : br->d();
    o.roll_own = p.get("roll") != nullptr;
    o.roll = num(p.get("roll"));
    o.ising = num(p.get("ising"));
    o.windway_min = num(p.get("windway_min"));
    o.jet_phase = num(p.get("jet_phase"));
    o.lip = num(p.get("lip"));
    o.ears = num(p.get("ears"));
    o.beard = num(p.get("beard"));
    return o.mouth > 0 && o.cutup > 0 && o.flue > 0;
}

bool reed_pipe_of(const sess::J &p, NvReedPipe &o)
{
    o = NvReedPipe{};
    const sess::J *f = p.get("form");
    o.form = f && f->is(sess::J::STR) && f->s == "cylinder" ? NV_PS_CYLINDER : NV_PS_CONE;
    o.at_hz = num(p.get("at_hz"), NV_PS_REF_HZ);
    o.a_top = num(p.get("a_top"));
    o.a_in = num(p.get("a_in"));
    o.a_cyl = num(p.get("a_cyl"));
    o.length = num(p.get("length"));
    o.tune_to = num(p.get("tune_to"));
    o.st_hilaire = num(p.get("st_hilaire"));
    o.tongue_tune = num(p.get("tongue_tune"));
    o.beat = num(p.get("beat"));
    o.tongue_scale = num(p.get("tongue_scale"));
    o.tune_tongue = num(p.get("tune_tongue")) != 0.0;
    o.untuned = num(p.get("untuned")) != 0.0;
    return o.length > 0;
}

void rank_scale_of(const sess::J *r, NvRankScale &o)
{
    o = NvRankScale{};
    o.halve = r ? num(r->get("halve"), 17.0) : 17.0;
    o.harmonic_from = r ? num(r->get("harmonic_from")) : 0.0;
    o.mouths_from = r ? num(r->get("mouths_from")) : 0.0;
    o.voice_lower = r ? num(r->get("voice_lower"), 1.0) != 0.0 : 1;
    if (!r)
        return;
    o.chimney_from = num(r->get("chimney_from"));
    o.d_min = num(r->get("d_min"));
    if (const sess::J *ln = r->get("d_line"); ln && ln->is(sess::J::ARR))
        for (const sess::J &pt : ln->a)
            if (o.n_line < 4 && pt.is(sess::J::ARR) && pt.a.size() == 2) {
                o.line_d[o.n_line] = pt.a[0].d();
                o.line_hz[o.n_line++] = pt.a[1].d();
            }
    if (const sess::J *ww = r->get("windway_max"); ww && ww->is(sess::J::ARR))
        for (const sess::J &pt : ww->a)
            if (o.n_ww < 3 && pt.is(sess::J::ARR) && pt.a.size() == 2) {
                o.ww_hz[o.n_ww] = pt.a[0].d();
                o.ww_m[o.n_ww++] = pt.a[1].d();
            }
}

// layers (pipe_layers: kind, pipe, rank, chest) as a flat flue stop; false where not a flue
bool flue_stop_of(const sess::J *lay, NvFlueStop &s)
{
    NvFluePipe p;
    NvRankScale r;
    const sess::J *pp = lay ? lay->get("pipe") : nullptr;
    if (!pp || !flue_pipe_of(*pp, p))
        return false;
    rank_scale_of(lay->get("rank"), r);
    if (!pp->get("d") && r.n_line < 2)
        return false;                       // (a diameter or a line: one of them)
    const sess::J *ch = lay->get("chest");
    nv_ps_compose_flue(&p, &r, ch ? num(ch->get("pressure")) : num(lay->get("pressure")), &s);
    return true;
}

void put_pts(sess::J &o, const char *key, const NvBakedStop &t)
{
    sess::J a = sess::arr();
    for (int i = 0; i < t.n_pts; i++) {
        sess::J pt = sess::arr(), g = sess::arr();
        pt.a.push_back(rnum(t.pts_hz[i]));
        for (int h = 0; h < 32; h++)
            g.a.push_back(rnum(t.pts_g[i][h]));
        pt.a.push_back(g);
        a.a.push_back(pt);
    }
    o.o[key] = a;
}

}  // namespace

// build_json: the rank's build; voicing_json: its organ's voicing. out: JSON -- ok, points (its
// tables, levelled), bare, speech_cycles, speech_exp, wind_a, wind_b, draw_at_unit, draw_exp,
// balance_db, seconds -- or {"error"}. Returns 1 voiced, 0 not (out says why). Seconds of work:
// a worker's, never the audio thread's
extern "C" int nv_uorgan_rank_voice(const char *build_json, const char *voicing_json, char *out, int outlen,
                                    void (*progress)(void *, double), void *ctx, const volatile int *cancel)
{
    sess::J b, v, o = sess::obj();
    auto give = [&](int ok) {
        const std::string s = sess::dump(o);
        if (out && outlen > 0)
            snprintf(out, (size_t)outlen, "%s", s.c_str());
        return out && (int)s.size() < outlen ? ok : 0;
    };
    auto fail = [&](const std::string &why) {
        o.o["error"] = sess::str(why);
        return give(0);
    };
    if (!sess::parse(build_json ? build_json : "", b) || !b.is(sess::J::OBJ))
        return fail("no build");
    sess::parse(voicing_json ? voicing_json : "{}", v);
    const sess::J *kind = b.get("kind"), *pipe = b.get("pipe"), *place = b.get("place");
    if (!kind || !kind->is(sess::J::STR) || !pipe || !place)
        return fail("a build needs kind, pipe and place");
    const bool reed = kind->s == "reed";
    NvRankScale rank;
    rank_scale_of(b.get("rank"), rank);
    const double pressure = num(b.get("pressure"));
    const double ratio = num(place->get("ratio"), 1.0);
    const sess::J *sp = place->get("speech");
    const std::string speech = sp && sp->is(sess::J::STR) ? sp->s : reed ? "reed" : "modes";
    // its anchors: the description's own (the tables it holds were baked there), else rank_plan's
    double anc[8];
    int na = 0;
    if (const sess::J *an = place->get("anchors"); an && an->is(sess::J::ARR))
        for (const sess::J &x : an->a)
            if (na < 8)
                anc[na++] = x.d();
    if (!na) {
        NvRankPlace pl{};
        pl.ratio = ratio;
        if (const sess::J *c = place->get("compass"); c && c->is(sess::J::ARR) && c->a.size() == 2) {
            pl.lo = (int)c->a[0].d();
            pl.hi = (int)c->a[1].d();
        }
        na = nv_pb_rank_anchors(&pl, anc, 8);
    }
    if (na < 1)
        return fail("no anchors (a compass of more than 8 written Cs?)");
    NvBakedStop bare{};
    NvFluePipe fp{};
    NvReedPipe rp{};
    NvFlueStop mref{}, sref{};
    const bool have_m = flue_stop_of(v.get("morph_ref"), mref), have_s = flue_stop_of(v.get("speech_ref"), sref);
    if (reed) {
        if (!reed_pipe_of(*pipe, rp))
            return fail("a reed pipe needs its resonator's length");
        NvReedStop s;
        nv_ps_compose_reed(&rp, &rank, pressure, &s);
        nv_ps_bake_reed(&s, ratio, anc, na, &bare, progress, ctx, cancel);
    } else {
        if (!flue_pipe_of(*pipe, fp))
            return fail("a flue pipe needs its diameter, mouth, cut-up and windway");
        NvFlueStop s;
        nv_ps_compose_flue(&fp, &rank, pressure, &s);
        const int spn = speech == "onset" ? 1 : speech == "modes" ? 2 : 0;
        if (spn == 2 && !have_s)
            return fail("a \"modes\" speech needs the organ's reference pipe");
        // (its reference speech: the one its tables were scaled from where the build keeps it, else the organ's)
        double rc = num(v.get("speech_cycles")), re = num(v.get("speech_exp"));
        if (const sess::J *sr = place->get("speech_ref"); sr && sr->is(sess::J::ARR) && sr->a.size() == 2) {
            rc = sr->a[0].d();
            re = sr->a[1].d();
        }
        nv_ps_bake_flue2(&s, ratio, anc, na, spn, have_m ? &mref : nullptr, have_s ? &sref : nullptr, rc, re, &bare,
                         progress, ctx, cancel);
    }
    if (cancel && *cancel)
        return fail("cancelled");
    if (!bare.ok || bare.n_pts < 1)
        return fail("the pipe does not speak");
    // ITS LEVEL: a held rank's bake as it is, else levelled at its keys with its regulation
    NvBakedStop lev = bare;
    if (num(b.get("held")) == 0.0) {
        std::vector<int> keys;
        if (const sess::J *k = b.get("level_keys"); k && k->is(sess::J::ARR))
            for (const sess::J &x : k->a)
                keys.push_back((int)x.d());
        if (keys.empty())
            keys = {48, 60, 72};
        std::vector<double> rh, rd;
        if (const sess::J *r = b.get("regulation"); r && r->is(sess::J::ARR))
            for (const sess::J &x : r->a)
                if (x.is(sess::J::ARR) && x.a.size() == 2) {
                    rh.push_back(x.a[0].d());
                    rd.push_back(x.a[1].d());
                }
        if (nv_pb_level_rank(&bare, ratio, keys.data(), (int)keys.size(), rh.empty() ? nullptr : rh.data(),
                             rd.empty() ? nullptr : rd.data(), (int)rh.size(), &lev, nullptr) < 1)
            return fail("its tables could not be levelled");
    }
    // ITS BALANCE LEVEL (the pipe's simulated level at C3 C4 C5, the toe open)
    double bdb = 0.0;
    const int bok = reed ? nv_pb_balance_reed(&rp, &rank, pressure, ratio, &bdb)
                         : nv_pb_balance_flue(&fp, &rank, pressure, ratio, have_m ? &mref : nullptr, &bdb, cancel);
    o.o["ok"] = sess::boolean(true);
    put_pts(o, "points", lev);
    put_pts(o, "bare", bare);
    o.o["speech_cycles"] = rnum(bare.cycles);
    o.o["speech_exp"] = rnum(bare.exp);
    o.o["wind_a"] = rnum(bare.wind_a);
    o.o["wind_b"] = rnum(bare.wind_b);
    o.o["draw_at_unit"] = rnum(bare.draw_at_unit);
    o.o["draw_exp"] = rnum(bare.draw_exp);
    if (bok)
        o.o["balance_db"] = rnum(bdb);
    o.o["seconds"] = rnum(bare.seconds);
    return give(1);
}
