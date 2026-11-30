// bend.cpp -- the file renderer's bend passes, for the notes the engine plays:
// blockrender's _prep_pitch_bend and _prep_channel_fader over the native
// reading (midi.cpp's pitch stream and controllers) and its song's notes.
//
// A CHANNEL'S PITCH RATIO (_pitch_stream): the wheel over its range (RPN 0),
// the channel's coarse and fine tuning (RPN 2, 1), GM System On or GS Reset
// putting them back -- in the order the file sent them, ties at one tick by
// the message's place -- as tonelib.channel_pitch_ratio makes it (no master
// tuning: the reader refuses its exclusive). The ratio in force at the
// channel's first note is its TUNING, folded into every note's f0 (_BTUN);
// what moves after is a gesture, which only a voice that can be bent takes
// -- and no piano class can (pitch_bendable), so here it goes nowhere, as in
// blockrender.
//
// THE CHANNEL FADER (_prep_channel_fader): a channel whose CC7 or CC11 moves
// while one of its notes sounds (its release with it, FADER_TAIL) has its
// level as a row -- its notes at unity, the level (CC7 x CC11, squared) at
// each block edge, glided over TAU (onepole_edges) -- unless it is a stamped
// channel (mt32mux: a CC7 a tick before nearly every note).

#include <algorithm>
#include <tuple>
#include <cstdio>
#include <cstdlib>
#include <cmath>
#include <map>
#include <set>
#include <vector>

extern "C" {
int nv_midi_n_pitch(void *p);
void nv_midi_pitch(void *p, int i, int *iv, long *seq, double *t, double *v);
int nv_midi_master(void *p);
int nv_midi_n_ccs(void *p);
void nv_midi_cc(void *p, int i, int *iv, double *t);
int nv_midi_n_cmx(void *p);
void nv_midi_cmx(void *p, int i, int *iv, double *dv);
int nv_midi_n_notes(void *p);
void nv_midi_note(void *p, int i, int *iv, double *dv);
double nv_midi_total(void *p);
}

// the render's block grid, for the matrix's vibrato (a point a block): its
// block and rate, given before the bend passes; and the matrix's LFO rate at
// rest (blockrender's TREMOLO_MATRIX_HZ)
static int g_blk = 0;
static double g_sr = 0.0;
static const double TREMOLO_MATRIX_HZ = 5.5;
extern "C" void nv_bend_grid(int blk, double sr)
{
    g_blk = blk;
    g_sr = sr;
}

namespace nv {
namespace bend {

struct P {
    double t;
    long seq;
    int kind;
    double v;
};

}  // namespace bend
}  // namespace nv

// EACH CHANNEL'S PITCH STREAM (_pitch_stream): (t, ratio) at each of its
// events, for the channels with a wheel or an RPN; and each channel's first
// note (the notes as the file wrote them -- before a gesture's strokes, as
// blockrender's passes read them)
static void streams(void *midi, double bend_range, std::map<int, std::vector<std::pair<double, double>>> &out,
                    std::map<long long, double> &first_on, long nblk)
{
    using nv::bend::P;
    int nn = nv_midi_n_notes(midi);
    for (int i = 0; i < nn; i++) {
        int iv[5];
        double dv[5];
        nv_midi_note(midi, i, iv, dv);
        long long ch = iv[0];
        auto it = first_on.find(ch);
        if (it == first_on.end() || dv[0] < it->second)
            first_on[ch] = dv[0];
    }
    // the channels with a wheel or an RPN (pws, rpns), and every channel's stream
    std::map<int, std::vector<P>> by;
    std::vector<P> gmon, mst;           // GM System On; the master's fine and coarse (every channel's)
    std::set<int> chans;
    int np = nv_midi_n_pitch(midi);
    for (int i = 0; i < np; i++) {
        int iv[2];
        long seq;
        double t, v;
        nv_midi_pitch(midi, i, iv, &seq, &t, &v);
        if (iv[0] == -2) {
            mst.push_back(P{t, seq, iv[1], v});
            continue;
        }
        if (iv[0] < 0) {
            gmon.push_back(P{t, seq, 9, 0.0});
            continue;
        }
        chans.insert(iv[0]);
        if (iv[1] <= 3)                     // the wheel, range, fine, coarse
            by[iv[0]].push_back(P{t, seq, iv[1], v});
    }
    if (nv_midi_master(midi))              // a master message: every channel that plays (_first_on)
        for (auto &kv : first_on)
            chans.insert((int)kv.first);
    // ...and the channels the controller matrix moves in pitch or vibrato
    // (_CMXEV's), each [(t, value)] in order, its LFO rate with them
    std::map<int, std::vector<std::pair<double, double>>> cpit, cvib, crate;
    for (int i = 0, n = nv_midi_n_cmx(midi); i < n; i++) {
        int civ[2];
        double cdv[2];
        nv_midi_cmx(midi, i, civ, cdv);
        auto *m = civ[0] == 2 ? &cpit : civ[0] == 6 ? &cvib : civ[0] == 5 ? &crate : nullptr;
        if (m)
            (*m)[civ[1]].push_back(std::make_pair(cdv[0], cdv[1]));
        if (civ[0] == 2 || civ[0] == 6)
            chans.insert(civ[1]);
    }
    if (!cvib.empty() && nblk <= 0 && g_blk > 0)
        nblk = (long)(nv_midi_total(midi) * g_sr / g_blk) + 2;     // (before the render's length: the file's)
    for (int c : chans) {
        std::vector<P> ev = by[c];
        ev.insert(ev.end(), mst.begin(), mst.end());
        ev.insert(ev.end(), gmon.begin(), gmon.end());
        std::stable_sort(ev.begin(), ev.end(), [](const P &a, const P &b) {
            return a.t < b.t || (a.t == b.t && a.seq < b.seq);
        });
        double range = bend_range, wheel = 0.0, coarse = 0.0, fine = 0.0, mcoarse = 0.0, mfine = 0.0;
        bool hr = false, hw = false, hc = false, hf = false, hmc = false, hmf = false;
        std::vector<std::pair<double, double>> &o = out[c];
        for (const P &e : ev) {
            if (e.kind == 9) {
                hr = hw = hc = hf = hmc = hmf = false;
            } else if (e.kind == 10) {
                mfine = e.v;
                hmf = true;
            } else if (e.kind == 11) {
                mcoarse = e.v;
                hmc = true;
            } else if (e.kind == 0) {
                wheel = e.v;
                hw = true;
            } else if (e.kind == 1) {
                range = e.v;
                hr = true;
            } else if (e.kind == 2) {
                fine = e.v;
                hf = true;
            } else {
                coarse = e.v;
                hc = true;
            }
            // tonelib.channel_pitch_ratio, the master's with it
            double st = (hr ? range : bend_range) * (hw ? wheel : 0.0) / 8192.0 + (hc ? coarse : 0.0)
                        + (hf ? fine : 0.0) / 100.0 + (hmc ? mcoarse : 0.0) + (hmf ? mfine : 0.0) / 100.0;
            o.push_back(std::make_pair(e.t, pow(2.0, st / 12.0)));
        }
        // ...TIMES THE CONTROLLER MATRIX's PITCH (a source other than the
        // bend into pitch, semitones), each change a ratio event; and its
        // VIBRATO (LFO1 pitch depth) as a sine on the same stream, a point a
        // block wherever its depth is up
        auto cp = cpit.find(c), cv = cvib.find(c);
        if (cp == cpit.end() && cv == cvib.end())
            continue;
        static const std::vector<std::pair<double, double>> none;
        const auto &pit = cp != cpit.end() ? cp->second : none;
        std::vector<std::pair<double, double>> mev;
        for (auto &e : pit)
            mev.push_back(std::make_pair(e.first, pow(2.0, e.second / 12.0)));
        if (cv != cvib.end()) {
            const auto &vev = cv->second;
            auto cr = crate.find(c);
            auto rate_at = [&](double t) {      // (_cmx_at('rate'): 0 before any)
                double v = 0.0;
                if (cr != crate.end())
                    for (auto &e : cr->second) {
                        if (e.first > t + 1e-9)
                            break;
                        v = e.second;
                    }
                return v;
            };
            double pv = 0.0, psemi = 0.0, bdt2 = (double)g_blk / g_sr;
            size_t vi = 0, pj = 0;
            bool was = false;
            for (long kb = 0; kb < nblk; kb++) {
                double tb = (kb + 0.5) * bdt2;
                while (vi < vev.size() && vev[vi].first <= tb)
                    pv = vev[vi++].second;
                while (pj < pit.size() && pit[pj].first <= tb)
                    psemi = pit[pj++].second;
                if (pv <= 0.0) {
                    if (was)                    // (back to the plain pitch as it stops)
                        mev.push_back(std::make_pair(kb * bdt2, pow(2.0, psemi / 12.0)));
                    was = false;
                    continue;
                }
                was = true;
                double hz = std::max(0.5, TREMOLO_MATRIX_HZ + rate_at(tb));
                mev.push_back(std::make_pair(kb * bdt2,
                                             pow(2.0, (psemi * 100.0 + pv * sin(2.0 * M_PI * hz * tb)) / 1200.0)));
            }
            std::sort(mev.begin(), mev.end());
        }
        // the stream's and the matrix's, sorted (t, which, ratio): each the product of the two in force
        std::vector<std::tuple<double, int, double>> all;
        for (auto &e : o)
            all.push_back(std::make_tuple(e.first, 0, e.second));
        for (auto &e : mev)
            all.push_back(std::make_tuple(e.first, 1, e.second));
        std::sort(all.begin(), all.end());
        double rb = 1.0, rm = 1.0;
        o.clear();
        for (auto &e : all) {
            if (std::get<1>(e) == 0)
                rb = std::get<2>(e);
            else
                rm = std::get<2>(e);
            o.push_back(std::make_pair(std::get<0>(e), rb * rm));
        }
    }
}

// the ratio in force at the channel's first note (the last event at or
// before it): its TUNING; 1 where it has none
static double tuning_of(const std::vector<std::pair<double, double>> &ev, double first)
{
    double tun = 1.0;
    for (auto &e : ev)
        if (e.first <= first + 1e-6)
            tun = e.second;
    return tun;
}

// bend_blocks: per block its mean ratio of the step function (float32)
// and the extra phase in samples at its start, the running sum of the same
// means (C[b+1] = C[b] + (r[b]-1) BLK by construction)
static void blocks(std::vector<std::pair<double, double>> ev, long nblk, int blk, double sr, float *BR, double *BC)
{
    std::sort(ev.begin(), ev.end());
    size_t m = ev.size() + 1;
    std::vector<double> ts(m), rs(m), acc(m + 1);
    ts[0] = 0.0;
    rs[0] = 1.0;
    for (size_t k = 0; k < ev.size(); k++) {
        ts[k + 1] = ev[k].first;
        rs[k + 1] = ev[k].second;
    }
    double e_last = (double)nblk * blk / sr;
    double app = (ts[m - 1] > e_last ? ts[m - 1] : e_last) + 1.0;          // max(edges[-1], ts[-1]) + 1
    acc[0] = 0.0;
    for (size_t k = 0; k < m; k++) {
        double seg = (k + 1 < m ? ts[k + 1] : app) - ts[k];
        acc[k + 1] = acc[k] + (rs[k] - 1.0) * seg;                         // np.cumsum, in order
    }
    std::vector<double> C(nblk + 1);
    for (long j = 0; j <= nblk; j++) {
        double e = (double)j * blk / sr;
        size_t i = (size_t)(std::upper_bound(ts.begin(), ts.end(), e) - ts.begin()) - 1;
        C[j] = (acc[i] + (rs[i] - 1.0) * (e - ts[i])) * sr;
    }
    for (long j = 0; j < nblk; j++) {
        BR[j] = (float)(1.0 + (C[j + 1] - C[j]) / (double)blk);
        BC[j] = C[j];
    }
}

// tonelib.meend_detents: the swaras a pull from a note at nc (cents re Sa) can
// reach -- 0 first, then each swara in every octave more than a cent and up
// to range_c above the note -- each rounded to a millionth (round(x, 6): the
// decimal's, printf's), once, ascending
static std::vector<double> meend_detents(double nc, const double *sw, int nsw, double range_c)
{
    std::vector<double> out(1, 0.0);
    for (int k = -1; k < 4; k++)
        for (int i = 0; i < nsw; i++) {
            double d = sw[i] + 1200.0 * k - nc;
            if (1.0 < d && d <= range_c + 1e-6)
                out.push_back(d);
        }
    for (double &x : out) {
        char buf[64];
        snprintf(buf, sizeof buf, "%.6f", x);
        x = strtod(buf, nullptr);
    }
    std::sort(out.begin(), out.end());
    out.erase(std::unique(out.begin(), out.end()), out.end());
    return out;
}

// tonelib.meend_cents: a pull of pull cents across the detents, each span's
// ends held strength/2 each, the middle on a smoothstep; past the last, held
static double meend_cents(double pull, const std::vector<double> &det, double strength)
{
    if (pull <= 0.0 || det.empty())
        return 0.0;
    if (strength <= 0.0)
        return pull;
    for (size_t i = 0; i + 1 < det.size(); i++) {
        double a = det[i], b = det[i + 1];
        if (pull <= b) {
            double u = (pull - a) / (b - a > 1e-9 ? b - a : 1e-9);
            double h = 0.5 * (strength < 0.98 ? strength : 0.98);
            if (u <= h)
                return a;
            if (u >= 1.0 - h)
                return b;
            double v = (u - h) / (1.0 - 2.0 * h);
            return a + (b - a) * v * v * (3.0 - 2.0 * v);
        }
    }
    return det.back();
}

extern "C" {

// _BTUN: each channel's tuning (out[256]; 0 where it has none), from the
// reader's pitch stream and its first notes; the bend range a channel
// starts at, GM's
int nv_bend_btun(void *midi, void *song, double bend_range, double *out)
{
    (void)song;
    for (int c = 0; c < 256; c++)
        out[c] = 0.0;
    std::map<int, std::vector<std::pair<double, double>>> st;
    std::map<long long, double> first_on;
    streams(midi, bend_range, st, first_on, 0);
    int n = 0;
    for (auto &kv : st) {
        auto f = first_on.find(kv.first);
        if (f == first_on.end() || kv.second.empty())
            continue;                       // tuning a silent channel
        double tun = tuning_of(kv.second, f->second);
        if (fabs(tun - 1.0) > 1e-12) {
            out[kv.first & 255] = tun;
            n++;
        }
    }
    return n;
}

// _BGEST and bend_blocks for channel ch: 1 if its pitch MOVES while it
// sounds -- the stream after its first note, over its tuning -- and then,
// BR and BC not NULL, its row: each block's mean ratio (float32) and the
// extra phase in samples at its start, the running sum of those same means
// (C[b+1] = C[b] + (r[b]-1) BLK by construction); else 0
int nv_bend_gesture(void *midi, void *song, double bend_range, int ch, long nblk, int blk, double sr, float *BR,
                    double *BC)
{
    (void)song;
    std::map<int, std::vector<std::pair<double, double>>> st;
    std::map<long long, double> first_on;
    streams(midi, bend_range, st, first_on, nblk);
    auto s = st.find(ch);
    auto f = first_on.find(ch);
    if (s == st.end() || f == first_on.end() || s->second.empty())
        return 0;
    double tun = tuning_of(s->second, f->second);
    std::vector<std::pair<double, double>> ev;
    bool moves = false;
    for (auto &e : s->second)
        if (e.first > f->second + 1e-6) {
            double r = e.second / tun;
            ev.push_back(std::make_pair(e.first, r));
            moves = moves || fabs(r - 1.0) > 1e-9;
        }
    if (!moves)
        return 0;
    if (!BR)
        return 1;
    blocks(ev, nblk, blk, sr, BR, BC);
    return 1;
}

// _BGEST's events for channel ch -- (t, its ratio over the channel's tuning)
// after its first note -- where its pitch moves, into t and r up to cap; how
// many (0: it does not move)
int nv_bend_gesture_ev(void *midi, double bend_range, int ch, long nblk, double *t, double *r, int cap)
{
    std::map<int, std::vector<std::pair<double, double>>> st;
    std::map<long long, double> first_on;
    streams(midi, bend_range, st, first_on, nblk);
    auto s = st.find(ch);
    auto f = first_on.find(ch);
    if (s == st.end() || f == first_on.end() || s->second.empty())
        return 0;
    double tun = tuning_of(s->second, f->second);
    std::vector<std::pair<double, double>> ev;
    bool moves = false;
    for (auto &e : s->second)
        if (e.first > f->second + 1e-6) {
            double rr = e.second / tun;
            ev.push_back(std::make_pair(e.first, rr));
            moves = moves || fabs(rr - 1.0) > 1e-9;
        }
    if (!moves)
        return 0;
    for (int i = 0; i < (int)ev.size() && i < cap; i++) {
        t[i] = ev[i].first;
        r[i] = ev[i].second;
    }
    return (int)ev.size();
}

// _prep_channel_fader for channel ch: 1 and its level at the nblk + 1 block
// edges in L if its fader is a row, else 0. swell[i]: the reader's note i an
// organ's, whose CC7 is its swell (NULL none). The reader's notes give the spans
// (each to its key-up plus fader_tail); the reader's controllers, in time
// order (in_order), the level; tau the glide
// EACH NOTE's FADER CHANNEL where it is not its own (MPE: a member's note
// rides its manager's -- blockrender's _mpe_member in _prep_channel_fader):
// the reader's note i's, -1 its own
static std::vector<int> g_fch;
void nv_bend_fader_channels(const int *fch, int n) { g_fch.assign(fch, fch + n); }

int nv_bend_fader(void *midi, void *song, int ch, long nblk, int blk, double sr, double tau, double fader_tail,
                  double stamp_s, double stamped_share, int vol0, int expr0, float *L, const unsigned char *swell)
{
    std::vector<std::pair<double, double>> spans;
    std::vector<double> ons;
    bool wind11 = false;
    int nn = nv_midi_n_notes(midi);
    for (int i = 0; i < nn; i++) {
        int iv[5];
        double dv[5];
        nv_midi_note(midi, i, iv, dv);
        const int fc = i < (int)g_fch.size() && g_fch[i] >= 0 ? g_fch[i] : iv[0];
        if (fc != ch)
            continue;
        // (not an organ's note whose CC7 is its swell: _plain; a harmonium's
        // is, its channel's CC11 its wind: _wind11)
        if (!(swell && swell[i] == 1))
            spans.push_back(std::make_pair(dv[0], dv[1] + fader_tail));
        if (swell && swell[i] == 2)
            wind11 = true;
        ons.push_back(dv[0]);
    }
    if (spans.empty())
        return 0;
    struct E {
        double t;
        int cc, v;
    };
    std::vector<E> ccs;
    int nc = nv_midi_n_ccs(midi);
    for (int i = 0; i < nc; i++) {
        int iv[3];
        double t;
        nv_midi_cc(midi, i, iv, &t);
        if (iv[0] == ch)
            ccs.push_back(E{t, iv[1], iv[2]});
    }
    std::stable_sort(ccs.begin(), ccs.end(), [](const E &a, const E &b) { return a.t < b.t; });
    // ...NOT A STAMPED CHANNEL: a CC7 within stamp_s before nearly every note
    std::vector<double> t7;
    for (const E &e : ccs)
        if (e.cc == 7)
            t7.push_back(e.t);
    std::sort(t7.begin(), t7.end());
    std::sort(ons.begin(), ons.end());
    if (!t7.empty()) {
        long hit = 0;
        for (double o : ons) {
            long k = (long)(std::upper_bound(t7.begin(), t7.end(), o + 1e-9) - t7.begin()) - 1;
            hit += k >= 0 && (o - t7[std::max(k, 0L)]) <= stamp_s;
        }
        if ((double)hit / (double)ons.size() >= stamped_share)
            return 0;
    }
    double v7 = vol0, v11 = expr0;
    double lv = pow((v7 / 127.0) * (v11 / 127.0), 2.0);
    bool moves = false;
    std::vector<std::pair<double, double>> fev;
    // ...and the controller matrix's AMPLITUDE (ctrlmatrix), a gain moved by
    // the mod wheel, a CC or the pressure -- after the CC at its instant,
    // whose change it follows (sorted by time, then CCs first, then order)
    struct F {
        double t;
        int k, i, cc, v;
        double g;
    };
    std::vector<F> evs;
    for (size_t i = 0; i < ccs.size(); i++)
        evs.push_back(F{ccs[i].t, 0, (int)i, ccs[i].cc, ccs[i].v, 0.0});
    size_t na = 0;
    for (int i = 0, n = nv_midi_n_cmx(midi); i < n; i++) {
        int civ[2];
        double cdv[2];
        nv_midi_cmx(midi, i, civ, cdv);
        if (civ[0] == 0 && civ[1] == ch)
            evs.push_back(F{cdv[0], 1, (int)na++, -1, 0, cdv[1]});
    }
    if (na)
        std::sort(evs.begin(), evs.end(), [](const F &a, const F &b) {
            return std::make_tuple(a.t, a.k, a.i) < std::make_tuple(b.t, b.k, b.i);
        });
    double ag = 1.0;
    for (const F &e : evs) {
        if (e.k == 1)
            ag = e.g;
        else if (e.cc == 7)
            v7 = e.v;
        else if (e.cc == 11)
            v11 = wind11 ? 127 : e.v;
        else if (e.cc == 121)
            v11 = 127;                      // reset: expression back up, volume kept
        else
            continue;
        double g = pow((v7 / 127.0) * (v11 / 127.0), 2.0);
        if (ag != 1.0)
            g = g * ag;
        if (g != lv)
            for (auto &s : spans)
                if (s.first < e.t && e.t < s.second) {
                    moves = true;
                    break;
                }
        fev.push_back(std::make_pair(e.t, g));
        lv = g;
    }
    if (!moves)
        return 0;
    // onepole_edges: each segment's target approached over tau, edge by edge
    double dflt = pow(((double)vol0 / 127.0) * ((double)expr0 / 127.0), 2.0);
    std::vector<std::pair<double, double>> segs;
    segs.push_back(std::make_pair(0.0, dflt));
    segs.insert(segs.end(), fev.begin(), fev.end());
    double v = dflt;
    for (size_t k = 0; k < segs.size(); k++) {
        double t0 = segs[k].first, target = segs[k].second;
        double t1 = k + 1 < segs.size() ? segs[k + 1].first : 1e18;
        for (long q = 0; q <= nblk; q++) {
            double te = (double)(q * (long)blk) / sr;
            if (te >= t0 && te < t1)
                L[q] = (float)(target + (v - target) * exp(-(te - t0) / tau));
        }
        if (t1 < 1e17)
            v = target + (v - target) * exp(-(t1 - t0) / tau);
    }
    return 1;
}

// tonelib.meend_cents over meend_detents: the cents a pull of pull cents puts
// a note at nc cents re Sa, across the swaras sw within range_c (live's)
double nv_meend_cents(double nc, const double *sw, int nsw, double range_c, double pull, double strength)
{
    using namespace nv::bend;
    return meend_cents(pull, meend_detents(nc, sw, nsw, range_c), strength);
}

// _MEEND_AT for one note: its ratio at Note On (*r0) and 1 with its row (BR,
// BC: nblk; NULL just to ask) if the wheel moves while it sounds, else 0 --
// the channel's wheel (wt, wp: nw, in message order), the note's pitch re Sa
// (nc cents), the swaras' cents (sw), the range (semitones), the strength
int nv_meend_note(const double *wt, const int *wp, int nw, double on, double off, double nc, const double *sw,
                  int nsw, double rst, double strength, long nblk, int blk, double sr, double *r0, float *BR,
                  double *BC)
{
    using namespace nv::bend;
    std::vector<double> det = meend_detents(nc, sw, nsw, 100.0 * rst);
    auto ratio = [&](double w) { return pow(2.0, meend_cents(100.0 * rst * w / 8192.0, det, strength) / 1200.0); };
    std::vector<std::pair<double, int>> ws;             // sorted((t, p)): by time, then value
    for (int i = 0; i < nw; i++)
        ws.push_back(std::make_pair(wt[i], wp[i]));
    std::sort(ws.begin(), ws.end());
    int w0 = 0;
    for (auto &w : ws)
        if (w.first <= on + 1e-9)
            w0 = w.second;
    *r0 = ratio((double)w0);
    std::vector<std::pair<double, double>> mv;
    bool moves = false;
    for (auto &w : ws)
        if (on + 1e-9 < w.first && w.first <= off) {
            double r = ratio((double)w.second) / *r0;
            mv.push_back(std::make_pair(w.first, r));
            moves = moves || fabs(r - 1.0) > 1e-9;
        }
    if (!moves)
        return 0;
    if (BR)
        blocks(mv, nblk, blk, sr, BR, BC);
    return 1;
}

// A CHANNEL's PITCH STREAM as blockrender's _pitch_stream has it: (t, ratio)
// at each of its wheel, RPN (range, fine, coarse), master (with_master) and
// GM System On events, in message order -- tonelib.channel_pitch_ratio; no
// controller matrix (the MPE note's: _prep_mpe_pitch). n written (cap)
int nv_bend_stream(void *midi, int ch, int with_master, double bend_range, double *t, double *r, int cap)
{
    using nv::bend::P;
    std::vector<P> ev;
    for (int i = 0, np = nv_midi_n_pitch(midi); i < np; i++) {
        int iv[2];
        long seq;
        double tt, v;
        nv_midi_pitch(midi, i, iv, &seq, &tt, &v);
        if (iv[0] == -2) {
            if (with_master)
                ev.push_back(P{tt, seq, iv[1], v});
        } else if (iv[0] < 0)
            ev.push_back(P{tt, seq, 9, 0.0});
        else if (iv[0] == ch && iv[1] <= 3)
            ev.push_back(P{tt, seq, iv[1], v});
    }
    std::stable_sort(ev.begin(), ev.end(), [](const P &a, const P &b) {
        return a.t < b.t || (a.t == b.t && a.seq < b.seq);
    });
    double range = bend_range, wheel = 0.0, coarse = 0.0, fine = 0.0, mcoarse = 0.0, mfine = 0.0;
    bool hr = false, hw = false, hc = false, hf = false, hmc = false, hmf = false;
    int n = 0;
    for (const P &e : ev) {
        if (e.kind == 9) {
            hr = hw = hc = hf = hmc = hmf = false;
        } else if (e.kind == 10) {
            mfine = e.v;
            hmf = true;
        } else if (e.kind == 11) {
            mcoarse = e.v;
            hmc = true;
        } else if (e.kind == 0) {
            wheel = e.v;
            hw = true;
        } else if (e.kind == 1) {
            range = e.v;
            hr = true;
        } else if (e.kind == 2) {
            fine = e.v;
            hf = true;
        } else {
            coarse = e.v;
            hc = true;
        }
        double st = (hr ? range : bend_range) * (hw ? wheel : 0.0) / 8192.0 + (hc ? coarse : 0.0)
                    + (hf ? fine : 0.0) / 100.0 + (hmc ? mcoarse : 0.0) + (hmf ? mfine : 0.0) / 100.0;
        if (n < cap) {
            t[n] = e.t;
            r[n] = pow(2.0, st / 12.0);
        }
        n++;
    }
    return n;
}

// A CLASS's PITCH CONTOUR (blockrender.contour_integral, operation for
// operation): the integral from the onset to t seconds of (2^(st/12) - 1),
// the n points (s[i], st[i]) joined straight in semitones, held before the
// first and past the last
extern "C" double nv_contour_integral(const double *s, const double *st, int n, double t)
{
    if (t <= 0.0 || n <= 0)
        return 0.0;
    double acc = 0.0, a = 0.0;
    const double u = st[0];
    if (s[0] > 0.0) {
        const double b = s[0] < t ? s[0] : t;
        acc += (pow(2.0, u / 12.0) - 1.0) * (b - a);
        a = b;
        if (a >= t)
            return acc;
    }
    for (int i = 0; i < n - 1; i++) {
        const double s0 = s[i], u0 = st[i], s1 = s[i + 1], u1 = st[i + 1];
        if (s1 <= s0)
            continue;
        if (t <= s0)
            break;
        const double b = s1 < t ? s1 : t;
        const double ub = u0 + (u1 - u0) * (b - s0) / (s1 - s0);
        if (ub - u0 == 0.0)
            acc += (pow(2.0, u0 / 12.0) - 1.0) * (b - s0);
        else
            acc += (b - s0) * 12.0 / ((ub - u0) * 0.6931471805599453) * (pow(2.0, ub / 12.0) - pow(2.0, u0 / 12.0)) - (b - s0);
        a = b;
        if (a >= t)
            return acc;
    }
    if (a < s[n - 1])
        a = s[n - 1];
    if (t > a)
        acc += (pow(2.0, st[n - 1] / 12.0) - 1.0) * (t - a);
    return acc;
}

// ...a contour note's own row (blockrender.contour_row): the contour from
// the onset ON (seconds) relative to its first value, times rg (the
// channel's gesture, nv_bend_rows' BR; NULL none) -- BR the block's exact
// mean, BC the running sum of (r - 1) * blk
extern "C" void nv_contour_row(const double *s, const double *st, int n, double on, long nblk, int blk, double sr,
                               const float *rg, float *BR, double *BC)
{
    double rel[16];
    const int m = n < 16 ? n : 16;
    for (int i = 0; i < m; i++)
        rel[i] = st[i] - st[0];
    double c = 0.0;
    double prev = nv_contour_integral(s, rel, m, 0.0 * blk / sr - on);
    for (long b = 0; b < nblk; b++) {
        const double nxt = nv_contour_integral(s, rel, m, (double)((b + 1) * (long)blk) / sr - on);
        const double rc = 1.0 + (nxt - prev) * sr / blk;
        prev = nxt;
        const double rr = rg ? rc * (double)rg[b] : rc;
        BR[b] = (float)rr;
        BC[b] = c;
        c = c + (rr - 1.0) * blk;
    }
}

// bend_blocks over (t, ratio) events: a row's BR and BC (nblk each)
void nv_bend_rows(const double *t, const double *r, int n, long nblk, int blk, double sr, float *BR, double *BC)
{
    std::vector<std::pair<double, double>> ev;
    for (int i = 0; i < n; i++)
        ev.push_back(std::make_pair(t[i], r[i]));
    blocks(ev, nblk, blk, sr, BR, BC);
}

}  // extern "C"
