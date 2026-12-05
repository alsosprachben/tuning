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

#include <algorithm>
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
    if (!nvh::read_export(export_path, E) || E.prog_organ.size() < 20 || E.prog_organ[19] < 0) {
        say(out, outlen, "cannot read " + std::string(export_path) + " or it has no organ at program 19");
        return -1;
    }
    const OrganSpec *base = &E.organs[(size_t)E.prog_organ[19]];
    rep += "GM 19: " + std::to_string(base->n_rank) + " ranks, " + std::to_string(base->n_pipe) + " pipes\n";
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

// THE CHECK OF A BAKED RANK'S PIPE: each of another organ's ranks (pairs: "its rank=GM 19's
// rank of its kind;...", Audsley's) rebuilt as its kind's pipe in GM 19 voiced with its own
// tables, gain and speech (nv_uorgan_voice_pipe) is its own pipe, every table's bytes and
// every field (the template's gain aside: each note sets it)
extern "C" int nv_uorgan_voice_selftest(const char *export_path, const char *pairs, char *out, int outlen)
{
    std::string rep;
    int wrong = 0, n = 0;
    static nvh::Export E;
    if (!nvh::read_export(export_path, E) || E.prog_organ.size() < 20 || E.prog_organ[19] < 0) {
        say(out, outlen, "cannot read " + std::string(export_path));
        return -1;
    }
    const OrganSpec *base = &E.organs[(size_t)E.prog_organ[19]];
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
