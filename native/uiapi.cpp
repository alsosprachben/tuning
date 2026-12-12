// uiapi.cpp -- THE TOUCH INTERFACE's CALLS (ui/): one JSON request in, one
// JSON answer out, over the host's own calls (host.h) -- the same ones the
// Mac app makes. Every transport uses it: nvlive --ui's WebSocket server
// (uiserve.h) now; a web view's message handler in the app later.
//
// A request: {"call": "synth_set", "row": 0, "knob": 15, "v": 0.42, "id": 7}
// An answer:  {"id": 7, "ok": true, ...}  (or "ok": false and "error")
//
// A WATCH is one viewer's: the part it has selected, and what it was last
// sent, so nv_ui_poll sends only what changed -- the meters while anything
// sounds, the parts and the selected part's knobs when they move (a
// Messenger's knob turned, a program change from a file).
//
// Never on the audio thread: the host's calls post their work to it.
#include <algorithm>
#include <cctype>
#include <cmath>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <cerrno>
#include <climits>
#include <sys/stat.h>
#include <unistd.h>
#include <chrono>
#include <map>
#include <memory>
#include <string>
#include <thread>
#include <atomic>
#include <vector>
#include "natural.h"
#include "hostlive.h"
#include "host.h"
#include "nv.h"
#include "session.h"
#include "cmx.h"

namespace {

using sess::J;

// compact JSON (session.h's dump is for files: indented)
void put(std::string &o, const J &j)
{
    switch (j.t) {
    case J::NUL: o += "null"; break;
    case J::BOOL: o += j.b ? "true" : "false"; break;
    case J::NUM: o += j.num; break;
    case J::STR: sess::quote(o, j.s); break;
    case J::ARR:
        o += '[';
        for (size_t k = 0; k < j.a.size(); k++) {
            if (k)
                o += ',';
            put(o, j.a[k]);
        }
        o += ']';
        break;
    case J::OBJ: {
        o += '{';
        bool first = true;
        for (const auto &kv : j.o) {
            if (!first)
                o += ',';
            first = false;
            sess::quote(o, kv.first);
            o += ':';
            put(o, kv.second);
        }
        o += '}';
        break;
    }
    }
}

J num(double v)
{
    if (!std::isfinite(v))
        return J();
    // (enough digits for a knob or a level; not a file's exactness)
    char b[32];
    snprintf(b, sizeof b, "%.6g", v);
    J j;
    j.t = J::NUM;
    j.num = b;
    return j;
}

// (a number to the last bit: a tuning's cents, which are tested for exact intervals)
static J num_exact(double v)
{
    if (!std::isfinite(v))
        return J();
    char b[40];
    snprintf(b, sizeof b, "%.17g", v);
    J j;
    j.t = J::NUM;
    j.num = b;
    return j;
}

long arg_i(const J &q, const char *k, long d)
{
    const J *v = q.get(k);
    return v ? v->i(d) : d;
}
double arg_d(const J &q, const char *k, double d)
{
    const J *v = q.get(k);
    return v ? v->d(d) : d;
}
std::string arg_s(const J &q, const char *k)
{
    const J *v = q.get(k);
    return v && v->is(J::STR) ? v->s : "";
}

// THE KNOB TABLE (nv_host_synth_knobs), parsed once
struct Knob {
    std::string section, label, kind;
    int knob;
    std::vector<double> steps;
    bool centred;
    std::string column, group, generic;     // (the touch card's: panel.h SYNTH_CARD)
    std::vector<std::string> words;         // (a switch's, a step each)
    int at = -1;                            // (its place on the card)
};
const std::vector<Knob> &knobs()
{
    static std::vector<Knob> ks = [] {
        std::vector<Knob> out;
        std::vector<char> buf(32768);
        nv_host_synth_knobs(buf.data(), (int)buf.size());
        const char *p = buf.data();
        while (*p) {
            const char *e = strchr(p, '\n');
            std::string line(p, e ? (size_t)(e - p) : strlen(p));
            std::vector<std::string> f;
            size_t a = 0;
            for (size_t b; (b = line.find('\t', a)) != std::string::npos; a = b + 1)
                f.push_back(line.substr(a, b - a));
            f.push_back(line.substr(a));
            if (f.size() >= 6) {
                Knob k;
                k.section = f[0];
                k.knob = atoi(f[1].c_str());
                k.label = f[2];
                k.kind = f[3];
                for (size_t s = 0, t; s < f[4].size(); s = t + 1) {
                    t = f[4].find(',', s);
                    if (t == std::string::npos)
                        t = f[4].size();
                    k.steps.push_back(atof(f[4].substr(s, t - s).c_str()));
                }
                k.centred = f[5] == "1";
                if (f.size() >= 10) {
                    k.column = f[6];
                    k.group = f[7];
                    k.generic = f[8];
                    for (size_t s = 0, t; !f[9].empty() && s <= f[9].size(); s = t + 1) {
                        t = f[9].find(',', s);
                        if (t == std::string::npos)
                            t = f[9].size();
                        k.words.push_back(f[9].substr(s, t - s));
                    }
                    if (f.size() >= 11)
                        k.at = atoi(f[10].c_str());
                }
                // a switch without its own words: each step in the knob's
                double pn[NV_MK_N] = {};
                for (size_t i = k.words.size(); i < k.steps.size(); i++) {
                    char b[64] = {};
                    nv_host_synth_fmt(k.kind.c_str(), k.steps[i], pn, b, sizeof b);
                    k.words.push_back(b);
                }
                out.push_back(k);
            }
            if (!e)
                break;
            p = e + 1;
        }
        return out;
    }();
    return ks;
}

J knob_table()
{
    J a = sess::arr();
    for (const Knob &k : knobs()) {
        J o = sess::obj();
        o.o["section"] = sess::str(k.section);
        o.o["knob"] = sess::integer(k.knob);
        o.o["label"] = sess::str(k.label);
        o.o["kind"] = sess::str(k.kind);
        J st = sess::arr();
        for (double v : k.steps)
            st.a.push_back(num(v));
        o.o["steps"] = st;
        o.o["centred"] = sess::boolean(k.centred);
        o.o["column"] = sess::str(k.column);
        o.o["group"] = sess::str(k.group);
        o.o["generic"] = sess::str(k.generic.empty() ? k.label : k.generic);
        J wd = sess::arr();
        for (const auto &x : k.words)
            wd.a.push_back(sess::str(x));
        o.o["words"] = wd;
        o.o["at"] = sess::integer(k.at);
        a.a.push_back(o);
    }
    return a;
}

// THE BUILDER's CHANGES (builderhost.inc): each answers {id?, name?, draft} -- or {error}; false: not one of them
static bool builder_call(nv_host *h, const std::string &call, const J &q, int row, J &r)
{
    static const std::set<std::string> B = {"organ_new", "pipe_new", "pipe_set", "layer_delete", "rank_new", "rank_set",
                                            "division_new", "division_set", "organ_division", "stop_add", "stop_remove",
                                            "stops_clear", "undo", "stop_solo", "stop_label", "layer_name"};
    if (!B.count(call))
        return false;
    auto S = [&](const char *k) {
        const J *v = q.get(k);
        return v && v->is(J::STR) ? v->s : std::string();
    };
    std::string err, id, name;
    bool good = false;
    // (UNDO's: every change but the organ's making, its SOLO and UNDO itself)
    const bool undoable = call != "organ_new" && call != "stop_solo" && call != "undo";
    sess::J before = undoable ? h->b_snapshot() : sess::J();
    if (call == "organ_new")
        h->b_keep();                            // (the organ open before: its bank build as it is now)
    if (call == "organ_new")
        good = h->b_organ_new(S("name").empty() ? std::string("My organ") : S("name"), (size_t)row, err);
    else if (call == "pipe_new")
        good = h->b_pipe_new(S("type"), arg_d(q, "length", 1.0), S("from"), id, err);
    else if (call == "pipe_set")
        good = q.get("pipe") && q.get("pipe")->is(J::OBJ) && h->b_pipe_set(S("id"), *q.get("pipe"), err);
    else if (call == "layer_delete")
        good = h->b_delete(S("id"), err);
    else if (call == "rank_new")
        good = h->b_rank_new(S("pipe"), id, err);
    else if (call == "rank_set")
        good = q.get("changes") && q.get("changes")->is(J::OBJ) && h->b_rank_set(S("id"), *q.get("changes"), err);
    else if (call == "division_new")
        good = h->b_division_new(S("from"), id, err);
    else if (call == "division_set")
        good = q.get("changes") && q.get("changes")->is(J::OBJ) && h->b_division_set(S("id"), *q.get("changes"), err);
    else if (call == "organ_division")
        good = h->b_organ_division(S("add"), (int)arg_i(q, "remove", -1), err);
    else if (call == "stop_add")
        good = h->b_stop_add(S("rank"), (int)arg_i(q, "division", -1), name, err);
    else if (call == "stop_remove")
        good = h->b_stops_out(S("stop"), -1, err);
    else if (call == "stops_clear")
        good = h->b_stops_out("", (int)arg_i(q, "division", -1), err);
    else if (call == "undo")
        good = h->b_hist_undo(err);
    else if (call == "stop_solo")
        good = h->b_solo((size_t)row, S("stop"), err);
    else if (call == "stop_label")
        good = h->b_label(S("stop"), S("label"), err);
    else if (call == "layer_name")
        good = h->b_layer_name(S("id"), S("name"), err);
    if (good && (call == "pipe_new" || call == "rank_new" || call == "division_new" || call == "layer_name"))
        h->mine_write();
    if (good && undoable)
        h->b_hist_push(std::move(before));
    if (good)
        h->b_record_save();                     // (saved as it goes: no SAVE key)
    if (!good)
        r.o["error"] = sess::str(err.empty() ? "not done" : err);
    if (!id.empty())
        r.o["id"] = sess::str(id);
    if (!name.empty())
        r.o["name"] = sess::str(name);
    r.o["draft"] = h->b_state();
    return true;
}

J parts_of(nv_host *h)
{
    int n = nv_host_parts(h, nullptr, 0);
    std::vector<nv_host_partinfo> ps((size_t)std::max(0, n));
    n = nv_host_parts(h, ps.data(), n);
    const std::vector<panel::PartRow> rr = h->part_rows();      // (their whole keys: a user organ in the voicing id)
    J a = sess::arr();
    for (int i = 0; i < n && i < (int)ps.size(); i++) {
        const nv_host_partinfo &p = ps[(size_t)i];
        J o = sess::obj();
        o.o["row"] = sess::integer(p.row);
        int shown_var = p.variation;
        if (const int vid = !p.drums && (size_t)i < rr.size() ? (rr[(size_t)i].var >> 20) & 2047 : 0)
            if (const nv_host::UOrgan *u = h->uorg_by_oid(nv_voicing_oid(vid))) {
                o.o["organ"] = sess::str(u->id);        // (the player's own organ: its id, organs.json's)
                if (u->slot >= 0)                       // (shown in the user bank, never as its frame's)
                    shown_var = nv_host::USER_BANK0 + u->slot;
            }
        o.o["program"] = sess::integer(p.program);
        o.o["variation"] = sess::integer(shown_var);
        o.o["drums"] = sess::boolean(p.drums != 0);
        o.o["channel"] = sess::integer(p.channel);
        o.o["lo"] = sess::integer(p.lo);
        o.o["hi"] = sess::integer(p.hi);
        o.o["transpose"] = sess::integer(p.transpose);
        o.o["level_db"] = num(p.level_db);
        o.o["muted"] = sess::boolean(p.muted != 0);
        o.o["solo"] = sess::integer(p.solo);
        o.o["touch_fixed"] = sess::boolean(p.touch_fixed != 0);
        if (p.keyboard >= 0) {              // a console's part: the keyboard it plays (0 the first: its owner's); a keyboard part's owner's row
            o.o["keyboard"] = sess::integer(p.keyboard);
            if (p.joined >= 0)
                o.o["joined"] = sess::integer(p.joined);
        }
        {                                   // an organ console's keyboards: [the channel each is played on (-1 none)], pedalboards' bits
            int kc[8], ped = 0;
            const int nk = nv_host_keyboards(h, p.row, kc, 8, &ped);
            if (nk > 0) {
                J ka = sess::arr();
                for (int k = 0; k < std::min(nk, 8); k++)
                    ka.a.push_back(sess::integer(kc[k]));
                o.o["keyboards"] = ka;
                o.o["pedalboards"] = sess::integer(ped);
            }
        }
        {                                   // its rotary heard: [mode -1 own way / 0 room / 1 mics, spread degrees (<0 default)]
            double rv[2] = {-1.0, -1.0};
            nv_host_rotary(h, p.row, rv);
            J ra = sess::arr();
            ra.a.push_back(sess::integer((long)rv[0]));
            ra.a.push_back(num(rv[1]));
            o.o["rotary"] = ra;
        }
        {                                   // its cabinet: [chosen (-1 none), now (0 its own), [the choices offered]]
            int ch = -1, now = 0, off[64];
            const int n = nv_host_cabinet(h, p.row, &ch, &now, off, 64);
            J ca = sess::arr(), oa = sess::arr();
            ca.a.push_back(sess::integer(ch));
            ca.a.push_back(sess::integer(now));
            for (int k = 0; k < std::min(n, 64); k++)
                oa.a.push_back(sess::integer(off[k]));
            ca.a.push_back(oa);
            o.o["cabinet"] = ca;
        }
        {                                   // ...its pickup, the same: [chosen, now, [the choices offered]]
            int ch = -1, now = 0, off[8];
            const int n = nv_host_pickup(h, p.row, &ch, &now, off, 8);
            J ca = sess::arr(), oa = sess::arr();
            ca.a.push_back(sess::integer(ch));
            ca.a.push_back(sess::integer(now));
            for (int k = 0; k < std::min(n, 8); k++)
                oa.a.push_back(sess::integer(off[k]));
            ca.a.push_back(oa);
            o.o["pickup"] = ca;
        }
        o.o["name"] = sess::str(p.name);
        // its channel's pan and sends, as a sequencer set them (an every-channel
        // part reads the first channel's: a change goes to all of them)
        o.o["pan"] = sess::integer(nv_host_chan_cc(h, p.channel, 10));
        o.o["reverb"] = sess::integer(nv_host_chan_cc(h, p.channel, 91));
        o.o["chorus"] = sess::integer(nv_host_chan_cc(h, p.channel, 93));
        o.o["delay"] = sess::integer(nv_host_chan_cc(h, p.channel, 94));
        a.a.push_back(o);
    }
    return a;
}

J patches_of(nv_host *h)
{
    int n = nv_host_patches(h, nullptr, 0);
    std::vector<nv_host_patch> ps((size_t)std::max(0, n));
    n = nv_host_patches(h, ps.data(), n);
    J a = sess::arr();
    for (int i = 0; i < n && i < (int)ps.size(); i++) {
        const nv_host_patch &p = ps[(size_t)i];
        if (!p.native)
            continue;
        J o = sess::obj();
        o.o["program"] = sess::integer(p.program);
        o.o["variation"] = sess::integer(p.variation);
        o.o["drums"] = sess::boolean(p.drums != 0);
        o.o["pick"] = sess::integer(p.pick);
        o.o["name"] = sess::str(p.name);
        if (p.pick >= nv_host::UORG_PICK) {     // (the player's own organ: its id)
            std::lock_guard<std::mutex> lk(h->uorg_mu);
            const size_t ui = (size_t)(p.pick - nv_host::UORG_PICK);
            if (ui < h->uorgs.size()) {
                o.o["user"] = sess::boolean(true);
                o.o["organ"] = sess::str(h->uorgs[ui]->id);
            }
        }
        a.a.push_back(o);
    }
    return a;
}

// A PART's PEDALS, read between two blocks (the sostenuto's keys are the
// audio thread's): {sustain 0-127, sostenuto, soft}; false when the audio
// did not answer
bool pedals_of(nv_host *h, int channel, int out[3])
{
    struct Got {
        int v[3] = {0, 0, 0};
        std::atomic<bool> done{false};
    };
    auto got = std::make_shared<Got>();
    void *part = h->part;
    const int ch = channel < 0 ? 0 : channel & 15;
    auto take = [got, part, ch](long long) {
        int sw[5] = {};
        nv_part_switches(part, ch, sw);
        got->v[0] = nv_part_pedal(part, ch);
        got->v[1] = sw[1];
        got->v[2] = sw[2];
        got->done = true;
    };
    if (h->scene_inline)
        take(0);
    else
        h->post(take);
    for (int i = 0; i < 100 && !got->done; i++)
        std::this_thread::sleep_for(std::chrono::milliseconds(1));
    if (!got->done)
        return false;
    for (int k = 0; k < 3; k++)
        out[k] = got->v[k];
    return true;
}

// THE PIANO CARD's: the part's pedals (its channel's; an every-channel part
// the first's), how far each key's damper rests at the sustain's value (A0
// to C8: 1 on the string, 0 lifted -- the bass's bite later), the keys held
// as the sustain pedal (routes from a key to CC64; pushed into, the dampers
// lowered), and whether the sympathetic strings ring (the first part's)
// THE VOICE CARD's (a piano's knobs, piano_knobs.py): each knob the part's
// voice offers -- its value (its own, or the voice's), the voice's, its
// range (round its program's plain voice; log: a ratio's, turned in octaves),
// whether it is the part's own, and its words in its units -- and whether
// the part's patch is being built through a setting just made
// (tonelib.RhodesProperties.pole_halfwidth_mm: the unit of its pickup's
// lengths, the GAP knob's millimetres -- examples/piano_knobs_check.py holds it to the class)
static const double RHODES_POLE_MM = 1.7568;
extern "C" int nv_host_pipe_note(nv_host *h, int row);
J voicing_of(nv_host *h, int row)
{
    J o = sess::obj();
    int n = nv_host_parts(h, nullptr, 0);
    std::vector<nv_host_partinfo> ps((size_t)std::max(0, n));
    n = nv_host_parts(h, ps.data(), n);
    const bool has = row >= 0 && row < n;
    o.o["row"] = sess::integer(row);
    // (the patch the knobs are of: while a program change builds, the new one's)
    char pn[96] = {0};
    if (has)
        nv_host_voicing_name(h, row, pn, (int)sizeof pn);
    o.o["part"] = sess::str(pn);
    o.o["program"] = sess::integer(has ? ps[(size_t)row].program : -1);
    o.o["variation"] = sess::integer(has ? ps[(size_t)row].variation : 0);
    double v[NV_VK_N] = {0}, v0[NV_VK_N] = {0}, cap[NV_VK_N] = {0};
    uint64_t hw[2] = {0, 0}, ow[2] = {0, 0};
    int building = 0;
    if (has)
        nv_host_voicing(h, row, v, v0, cap, hw, ow, &building);
    const nv_vkmask have = nv_vkmask_get(hw), own = nv_vkmask_get(ow);
    o.o["building"] = sess::boolean(building != 0);
    o.o["note"] = sess::integer(has ? nv_host_pipe_note(h, row) : 0);     // (the pipe bench's: hostlive.h psy_note's codes)
    o.o["brass_family"] = sess::integer(has ? nv_host_voicing_family(h, row) : 0);     // (its standard sizes' chips)
    J ks = sess::arr();
    static const char *const *NAMES = nv_host::VK_NAMES;
    // (the rows' own names: an orchestra hit's sections, a layered variation's layers)
    std::vector<std::string> secn, layn;
    if (has && (have >> NV_VK_SEC1 & 1 || have >> NV_VK_LAYER1 & 1)) {
        char lb[2048];
        nv_host_voicing_labels(h, row, lb, (int)sizeof lb);
        std::vector<std::string> *at = &secn;
        std::string cur;
        for (const char *c = lb;; c++) {
            if (*c == '\x1f' || *c == '\x1e' || !*c) {
                if (!cur.empty() || *c == '\x1f')
                    at->push_back(cur);
                cur.clear();
                if (*c == '\x1e')
                    at = &layn;
                if (!*c)
                    break;
            } else
                cur += *c;
        }
    }
    for (int i = 0; have > 0 && i < NV_VK_N; i++) {
        if (!(have >> i & 1))
            continue;
        double lo = 0, hi = 1;
        bool lg = false;
        char t[48];
        lg = nv_voicing_range(i, have, cap, v0, &lo, &hi) != 0;
        switch (i) {
        case NV_VK_HAMMER:  // (the felt's log10 stiffness: a decade and a half either way of the program's)
            snprintf(t, sizeof t, "x%.2g", pow(10.0, v[i] - cap[i]));
            break;
        case NV_VK_WEAR:    // (the soft felt left over the hard layer, mm: worn thin to a fresh hammer's)
            snprintf(t, sizeof t, "%.2f mm", v[i]);
            break;
        case NV_VK_DYNAMICS:    // (soft to loud, velocity 40 to 100, dB: General MIDI's 16)
            snprintf(t, sizeof t, "%.0f dB", 40.0 * v[i] * log10(100.0 / 40.0));
            break;
        case NV_VK_TILT:        // (the register's tilt about middle C, dB an octave)
            snprintf(t, sizeof t, "%+.1f dB/oct", v[i]);
            break;
        case NV_VK_STRIKE_TOP:
        case NV_VK_STRIKE:  // (the strike point at A4, a ratio of the string; at C8, TREBLE STRIKE)
            snprintf(t, sizeof t, "1/%.1f", 1.0 / std::max(1e-6, v[i]));
            break;
        case NV_VK_UNISON:  // (the strings' spread, cents: in tune to three times the program's)
            snprintf(t, sizeof t, "%.1f c", v[i]);
            break;
        case NV_VK_LID:     // (the open lid's shelf, dB: shut to over open)
            snprintf(t, sizeof t, "%+.1f dB", v[i]);
            break;
        case NV_VK_TINE:    // (the tine's rest off the pole's centre, in its half-widths: centred to off its edge)
            snprintf(t, sizeof t, "%.0f%%", 100.0 * v[i]);
            break;
        case NV_VK_REED:    // (the reed's rest off the plate's plane, in slot widths)
            snprintf(t, sizeof t, "%.0f%%", 100.0 * v[i]);
            break;
        case NV_VK_GAP:     // (the tine to the pickup: RhodesProperties.pole_halfwidth_mm the unit)
            snprintf(t, sizeof t, "%.2f mm", v[i] * RHODES_POLE_MM);
            break;
        case NV_VK_SWING:   // (the hammer's swing: a third to two and a half times the program's)
            snprintf(t, sizeof t, "x%.2f", v[i] / std::max(1e-9, cap[i]));
            break;
        case NV_VK_TONEBAR: // (the tone bar's bell: -20 to +12 dB of the program's)
            snprintf(t, sizeof t, "%+.1f dB", 20.0 * log10(std::max(1e-9, v[i] / std::max(1e-9, cap[i]))));
            break;
        case NV_VK_PICK:    // (where the pick strikes the open string, a share of it: at the bridge to over the neck)
            snprintf(t, sizeof t, "1/%.1f", 1.0 / std::max(1e-6, v[i]));
            break;
        case NV_VK_STRINGS: // (the strings' loss: fresh, a third of the program's, to dead, six times it)
            snprintf(t, sizeof t, "x%.2f", v[i] / std::max(1e-12, cap[i]));
            break;
        case NV_VK_PLUCK:
            if (have >> NV_VK_BODY & 1) {
                // (an acoustic guitar's: a whole share of the string, 1/20 to 1/3 -- live.cpp's rint)
                snprintf(t, sizeof t, "1/%.0f", std::max(3.0, rint(1.0 / std::max(1e-6, v[i]))));
            } else {
                // (where the quills pluck: every rank's by the same ratio, the lower 8''s shown)
                snprintf(t, sizeof t, "1/%.1f", 1.0 / std::max(1e-6, v[i]));
            }
            break;
        case NV_VK_BODY:    // (the box's lowest resonance, Hz: a third smaller to two thirds bigger)
            snprintf(t, sizeof t, "%.0f Hz", v[i]);
            break;
        case NV_VK_BOW:     // (the bow's contact: the string spectrum's slope, dB an octave -- over the fingerboard to by the bridge)
            snprintf(t, sizeof t, "%.1f dB/oct", 6.0206 * v[i]);
            break;
        case NV_VK_PLAYERS: // (how many play the part: one to sixteen -- live.cpp's rint)
            snprintf(t, sizeof t, "%.0f", std::max(1.0, std::min(16.0, rint(v[i]))));
            break;
        case NV_VK_SPREAD:  // (the desks' cents apart: in tune to three times the program's)
            snprintf(t, sizeof t, "%.1f c", v[i]);
            break;
        case NV_VK_VIBRATO: // (the players' resting depth: a quarter of the program's to three times it)
            if (have >> NV_VK_WIND & 1)     // (a pipe organ's Tremulant: the pressure's swing)
                snprintf(t, sizeof t, "%.0f%%", v[i]);
            else
                snprintf(t, sizeof t, "%.0f c", v[i]);
            break;
        case NV_VK_BUZZ:    // (the lips' buzz: the source's slope, dB an octave -- relaxed and round to tight and rich)
            snprintf(t, sizeof t, "%.1f dB/oct", 6.0206 * v[i]);
            break;
        case NV_VK_CUP:     // (the mouthpiece cup's depth, mm: a fifth shallower to a third deeper)
            snprintf(t, sizeof t, "%.1f mm", v[i]);
            break;
        case NV_VK_CUP_WIDTH: // (its diameter, mm: a tenth either way -- a trumpet's 15.5 to 18.9)
            snprintf(t, sizeof t, "%.2f mm", v[i]);
            break;
        case NV_VK_THROAT:  // (its throat, mm)
            snprintf(t, sizeof t, "%.2f mm", v[i]);
            break;
        case NV_VK_LAY:     // (a saxophone mouthpiece's lay, mm: the 18-24 built and measured)
            snprintf(t, sizeof t, "%.1f mm", v[i]);
            break;
        case NV_VK_BAFFLE:  // (its baffle's height, mm: flat to the 5 built)
            snprintf(t, sizeof t, "%.1f mm", v[i]);
            break;
        case NV_VK_AIR:     // (the breath, dB against the voice's own)
            snprintf(t, sizeof t, "%+.0f dB", v[i]);
            break;
        case NV_VK_TUNE:    // (a kit's heads' tension: cents against their own)
            snprintf(t, sizeof t, "%+.0f c", 1200.0 * log2(std::max(1e-9, v[i])));
            break;
        case NV_VK_MUFFLE:  // (their damping, the ring's, the cymbals': a ratio of their own)
        case NV_VK_RING:
            if (have >> NV_VK_CANE & 1) {   // (a tonewheel's percussion: its cut-off, s)
                snprintf(t, sizeof t, "%.2f s", v[i]);
                break;
            }
            snprintf(t, sizeof t, "x%.2f", v[i]);
            break;
        case NV_VK_CLOSED:
            snprintf(t, sizeof t, "x%.2f", v[i]);
            break;
        case NV_VK_STICK:   // (the stick's hardness, dB at the click's top)
            snprintf(t, sizeof t, "%+.0f dB", v[i]);
            break;
        case NV_VK_WIRES:   // (the snare's wires, dB: off at the bottom)
            snprintf(t, sizeof t, v[i] <= -29.5 ? "off" : "%+.0f dB", v[i]);
            break;
        case NV_VK_TIP:     // (a cymbal's stick tip, dB an octave)
            snprintf(t, sizeof t, "%+.1f dB/oct", v[i]);
            break;
        case NV_VK_MALLET:  // (a mallet's contact, a ratio of the voice's own)
            snprintf(t, sizeof t, "x%.2f", v[i]);
            break;
        case NV_VK_RESONATOR: // (the tube under the bar, dB on its fundamental)
            snprintf(t, sizeof t, "%+.0f dB", v[i]);
            break;
        case NV_VK_MOTOR:   // (a vibraphone's motor, Hz)
            snprintf(t, sizeof t, "%.1f Hz", v[i]);
            break;
        case NV_VK_MUSETTE: // (an accordion's wet reeds, cents at A4: 0 dry)
            snprintf(t, sizeof t, v[i] < 0.25 ? "dry" : "%.0f c", v[i]);
            break;
        case NV_VK_CASE:    // (the box's lid and grille, its corner)
            snprintf(t, sizeof t, "%.1f kHz", v[i] / 1000.0);
            break;
        case NV_VK_HANDS:   // (the harmonica's cupped hands, the cavity's Hz)
            snprintf(t, sizeof t, "%.0f Hz", v[i]);
            break;
        case NV_VK_OCTAVE:  // (the bandoneon's octave reed, dB on its level)
            snprintf(t, sizeof t, "%+.0f dB", v[i]);
            break;
        case NV_VK_PHONATION: // (the singers' source slope, dB an octave)
            snprintf(t, sizeof t, "%.1f dB/oct", 6.0206 * v[i]);
            break;
        case NV_VK_FORMANT: // (the singer's formant, dB)
            snprintf(t, sizeof t, "%+.0f dB", v[i]);
            break;
        case NV_VK_POINT:   // (where a plucked string is taken, a share of it)
            snprintf(t, sizeof t, "1/%.1f", 1.0 / std::max(1e-6, v[i]));
            break;
        case NV_VK_SYMPATHETIC: // (the strings nobody plucks, dB on their drive)
            snprintf(t, sizeof t, "%+.0f dB", v[i]);
            break;
        case NV_VK_JAWARI:  // (the sitar's bridge, a ratio of its own buzz: 0 a plain bridge)
            snprintf(t, sizeof t, v[i] < 0.02 ? "none" : "x%.2f", v[i]);
            break;
        case NV_VK_ACTION:  // (a Clavinet's key-up knock, dB)
        case NV_VK_PIN:     // (a music box's pin's snap, dB)
        case NV_VK_TOOTH:   // (its comb's octave tooth, dB)
        case NV_VK_THUMB:   // (a kalimba's thumbnail, dB)
            snprintf(t, sizeof t, "%+.0f dB", v[i]);
            break;
        case NV_VK_RESERVOIR: // (a harmonium's reservoir, litres)
            snprintf(t, sizeof t, "%.0f l", v[i]);
            break;
        case NV_VK_WIND:    // (a pipe organ's wind, its flexibility)
            snprintf(t, sizeof t, "x%.2f", v[i]);
            break;
        case NV_VK_GROOVE:  // (its grooves' margin)
            snprintf(t, sizeof t, "x%.1f", v[i]);
            break;
        case NV_VK_TREMOLO: // (its Tremolo's bellows, Hz)
            snprintf(t, sizeof t, "%.1f Hz", v[i]);
            break;
        case NV_VK_METAPHONE: // (its Metaphone's felt, Hz)
            snprintf(t, sizeof t, "%.0f Hz", v[i]);
            break;
        case NV_VK_CANE:    // (a woodwind's reed: dB an octave on the source's slope, right brighter)
            snprintf(t, sizeof t, "%+.1f dB/oct", 6.0206 * v[i]);
            break;
        case NV_VK_HOLES:   // (its tone holes' cutoff, Hz)
            snprintf(t, sizeof t, "%.0f Hz", v[i]);
            break;
        case NV_VK_VOWEL: { // (a choir's vowel: the nearest of _VocalBody.SUNG_VOWELS)
            static const char *const VW[5] = {"ee", "eh", "ah", "oh", "oo"};
            snprintf(t, sizeof t, "%s", VW[(int)std::min(4.0, std::max(0.0, rint(v[i])))]);
            break;
        }
        case NV_VK_JET:     // (a jet's edge offset, in its half-widths)
            snprintf(t, sizeof t, v[i] < 0.005 ? "centred" : "%.2f", v[i]);
            break;
        case NV_VK_SHAPE:   // (its cup, a bowl to a V)
            snprintf(t, sizeof t, "%s", v[i] < 0.05 ? "bowl" : v[i] > 0.95 ? "V" : "bowl/V");
            break;
        case NV_VK_BELL:    // (the bell's diameter, inches: a quarter smaller to a third bigger)
            snprintf(t, sizeof t, "%.2f in", v[i]);
            break;
        case NV_VK_BORE:    // (the bore, inches: a tenth either way -- a trumpet's .413 to .505)
            snprintf(t, sizeof t, ".%03.0f in", 1000.0 * v[i]);
            break;
        case NV_VK_DAMPER:  // (the jacks' felts: a fifth of the program's time to five times it)
            snprintf(t, sizeof t, "%.0f ms", 1000.0 * v[i]);
            break;
        case NV_VK_TONE:    // (the tone pot: its share in circuit, as a log-taper pot's dial reads, 0 to 10)
            snprintf(t, sizeof t, "%.1f", 10.0 * (1.0 + log(std::max(1e-9, v[i])) / log(250.0)));
            break;
        case NV_VK_SEC1: case NV_VK_SEC2: case NV_VK_SEC3: case NV_VK_SEC4: case NV_VK_SEC5: case NV_VK_SEC6:
        case NV_VK_SEC7: case NV_VK_TIMP: case NV_VK_CYMBAL:
        case NV_VK_LAYER1: case NV_VK_LAYER2: case NV_VK_LAYER3: case NV_VK_LAYER4:
            snprintf(t, sizeof t, "%+.1f dB", v[i]);        // (a section's or a layer's level against its own)
            break;
        case NV_VK_TIMP_ON: case NV_VK_CYMBAL_ON:
        case NV_VK_LAYER1_ON: case NV_VK_LAYER2_ON: case NV_VK_LAYER3_ON: case NV_VK_LAYER4_ON:
            snprintf(t, sizeof t, "%s", v[i] >= 0.5 ? "on" : "off");
            break;
        // (the pipe bench: as the BUILDER's pipe says them -- mm at the 8-foot C, shares, mm of water)
        case NV_VK_PIPE_SCALE:
            snprintf(t, sizeof t, "%.0f mm", v[i] * 1000.0);
            break;
        case NV_VK_PIPE_MOUTH: case NV_VK_PIPE_CUTUP:
            snprintf(t, sizeof t, "%.0f%%", v[i] * 100.0);
            break;
        case NV_VK_PIPE_WINDWAY:
            snprintf(t, sizeof t, "%.1f%%", v[i] * 100.0);
            break;
        case NV_VK_PIPE_PRESSURE:
            snprintf(t, sizeof t, "%.0f mm", v[i] / 9.80665);
            break;
        default:            // (the soundboard's top, the piezo's corner, Hz: an octave either way)
            snprintf(t, sizeof t, "%.1f kHz", v[i] / 1000.0);
            break;
        }
        J k = sess::obj();
        // (a switch -- the card's pill, 0 off and 1 on; and a row's own name)
        const bool sw = i == NV_VK_TIMP_ON || i == NV_VK_CYMBAL_ON || (i >= NV_VK_LAYER1_ON && i <= NV_VK_LAYER4_ON);
        k.o["switch"] = sess::boolean(sw);
        if (i >= NV_VK_SEC1 && i <= NV_VK_SEC7 && (size_t)(i - NV_VK_SEC1) < secn.size())
            k.o["label"] = sess::str(secn[(size_t)(i - NV_VK_SEC1)]);
        else if (i >= NV_VK_LAYER1 && i <= NV_VK_LAYER4_ON) {
            const size_t l = (size_t)((i - NV_VK_LAYER1) % NV_VK_NLAYER);
            if (l < layn.size())
                k.o["label"] = sess::str(layn[l]);
        }
        k.o["k"] = sess::integer(i);
        k.o["name"] = sess::str(NAMES[i]);
        k.o["v"] = sess::real(v[i]);
        k.o["v0"] = sess::real(v0[i]);
        k.o["cap"] = sess::real(cap[i]);
        k.o["lo"] = sess::real(lo);
        k.o["hi"] = sess::real(hi);
        k.o["log"] = sess::boolean(lg);
        k.o["own"] = sess::boolean((own >> i & 1) != 0);
        k.o["text"] = sess::str(t);
        ks.a.push_back(k);
    }
    o.o["knobs"] = ks;
    return o;
}

J piano_of(nv_host *h, int row, int learning)
{
    J o = sess::obj();
    int n = nv_host_parts(h, nullptr, 0);
    std::vector<nv_host_partinfo> ps((size_t)std::max(0, n));
    n = nv_host_parts(h, ps.data(), n);
    const bool has = row >= 0 && row < n;
    o.o["row"] = sess::integer(row);
    o.o["part"] = sess::str(has ? ps[(size_t)row].name : "");
    o.o["drums"] = sess::boolean(has && ps[(size_t)row].drums);
    o.o["program"] = sess::integer(has ? ps[(size_t)row].program : -1);
    o.o["variation"] = sess::integer(has ? ps[(size_t)row].variation : 0);
    const int ch = has ? ps[(size_t)row].channel : 0;
    o.o["channel"] = sess::integer(ch);
    int pv[3] = {0, 0, 0};
    o.o["read"] = sess::boolean(has && pedals_of(h, ch, pv));
    o.o["sustain"] = sess::integer(pv[0]);
    o.o["sostenuto"] = sess::boolean(pv[1] != 0);
    o.o["soft"] = sess::boolean(pv[2] != 0);
    J c = sess::arr();
    for (int key = 21; key <= 108; key++)
        c.a.push_back(num(std::round(nv_damper_contact(pv[0], key, 128) * 100.0) / 100.0));
    o.o["contact"] = c;
    J band = sess::arr();                       // (where the dampers leave the strings: A0's, C4's, C8's)
    for (int key : {21, 60, 108}) {
        int lo = 127, hi = 0;
        for (int v = 0; v < 128; v++) {
            const double x = nv_damper_contact(v, key, 128);
            if (x < 0.999 && v < lo) lo = v;
            if (x > 0.001) hi = v;
        }
        J b = sess::arr();
        b.a.push_back(sess::integer(key));
        b.a.push_back(sess::integer(lo));
        b.a.push_back(sess::integer(hi));
        band.a.push_back(b);
    }
    o.o["band"] = band;
    const int nr = nv_host_routes(h, nullptr, 0);
    std::vector<int> rs((size_t)std::max(0, nr) * 7);
    nv_host_routes(h, rs.data(), nr);
    J keys = sess::arr();
    for (int i = 0; i < nr; i++) {
        const int *r = &rs[(size_t)i * 7];
        if (r[0] != 3 || r[2] != 64)
            continue;
        J k = sess::obj();
        k.o["i"] = sess::integer(i);
        k.o["key"] = sess::integer(r[1]);
        k.o["channel"] = sess::integer(r[4]);
        k.o["latch"] = sess::boolean(r[5] != 0);
        k.o["press"] = sess::boolean(r[6] != 0);
        char t[160] = {};
        nv_host_route_text(r, t, sizeof t);
        k.o["text"] = sess::str(t);
        keys.a.push_back(k);
    }
    o.o["keys"] = keys;
    o.o["fixed_key"] = sess::integer(h->pks.empty() ? -1 : atoi(h->pks.c_str()));   // (--pedal-key's: not the session's)
    o.o["learning"] = sess::boolean(learning != 0);
    o.o["strings"] = sess::boolean(h->reg_on);
    return o;
}

// THE DRUM SETS' KEYS (the export's DKEY: "S\tset\tname", "K\tset\tkey\tname"),
// read once: each set's name, and each key's name in it
struct DKeys {
    std::vector<std::pair<int, std::string>> sets;
    std::map<std::pair<int, int>, std::string> keys;
};
const DKeys &dkeys(nv_host *h)
{
    static DKeys d;
    static bool read = false;
    if (read)
        return d;
    read = true;
    const int n = nv_host_udrum_tables(h, nullptr, 0);
    std::vector<char> b((size_t)std::max(0, n) + 1);
    nv_host_udrum_tables(h, b.data(), (int)b.size());
    for (const char *p = b.data(); *p;) {
        const char *e = strchr(p, '\n');
        const std::string line(p, e ? (size_t)(e - p) : strlen(p));
        std::vector<std::string> f;
        for (size_t a = 0;;) {
            const size_t t = line.find('\t', a);
            f.push_back(line.substr(a, t == std::string::npos ? std::string::npos : t - a));
            if (t == std::string::npos)
                break;
            a = t + 1;
        }
        if (f.size() >= 3 && f[0] == "S")
            d.sets.emplace_back(atoi(f[1].c_str()), f[2]);
        else if (f.size() >= 4 && f[0] == "K")
            d.keys[std::make_pair(atoi(f[1].c_str()), atoi(f[2].c_str()))] = f[3];
        if (!e)
            break;
        p = e + 1;
    }
    return d;
}

// THE DRUMS CARD's: the part's kit and its keys by name (a user set's, 64 and
// 65: each key's source set and key, level, pan, received -- -1 not set); the
// sets a user key may take its sound from, once (sets: the first answer's)
J drums_of(nv_host *h, int row, bool with_sets)
{
    J o = sess::obj();
    int n = nv_host_parts(h, nullptr, 0);
    std::vector<nv_host_partinfo> ps((size_t)std::max(0, n));
    n = nv_host_parts(h, ps.data(), n);
    const bool has = row >= 0 && row < n;
    const DKeys &dk = dkeys(h);
    o.o["row"] = sess::integer(row);
    o.o["part"] = sess::str(has ? ps[(size_t)row].name : "");
    const bool drums = has && ps[(size_t)row].drums;
    o.o["drums"] = sess::boolean(drums);
    const int kit = drums ? ps[(size_t)row].program : -1;
    o.o["kit"] = sess::integer(kit);
    o.o["channel"] = sess::integer(has ? ps[(size_t)row].channel : 9);
    J keys = sess::arr();
    if (kit == 64 || kit == 65) {               // (a user set: GS 21's settings)
        std::vector<int> st(128 * 16, -1);
        const bool got = nv_host_udrum_state(h, kit - 64, st.data()) == 0;
        o.o["user"] = sess::integer(kit - 64);
        o.o["read"] = sess::boolean(got);
        for (int k = 0; k < 128; k++) {
            const int *u = &st[(size_t)k * 16];
            J e = sess::arr();
            e.a.push_back(sess::integer(k));
            const int ss = u[0x0B] >= 0 ? u[0x0B] : 0, sk = u[0x0C];
            auto it = sk >= 0 ? dk.keys.find(std::make_pair(ss, sk)) : dk.keys.end();
            e.a.push_back(sess::str(it != dk.keys.end() ? it->second : ""));
            for (int c : {0x0B, 0x0C, 0x02, 0x04, 0x08, 0x01})
                e.a.push_back(sess::integer(c == 0x0B && sk >= 0 ? ss : u[c]));
            keys.a.push_back(e);
        }
    } else if (kit >= 0) {
        for (int k = 0; k < 128; k++) {
            auto it = dk.keys.find(std::make_pair(kit, k));
            if (it == dk.keys.end())
                it = dk.keys.find(std::make_pair(0, k));    // (a set the export has no keys for: Standard's)
            if (it == dk.keys.end())
                continue;
            J e = sess::arr();
            e.a.push_back(sess::integer(k));
            e.a.push_back(sess::str(it->second));
            keys.a.push_back(e);
        }
    }
    o.o["keys"] = keys;
    if (with_sets) {
        J sets = sess::arr();
        for (const auto &x : dk.sets) {
            J e = sess::arr();
            e.a.push_back(sess::integer(x.first));
            e.a.push_back(sess::str(x.second));
            J ks = sess::arr();
            for (int k = 0; k < 128; k++) {
                auto it = dk.keys.find(std::make_pair(x.first, k));
                if (it == dk.keys.end())
                    continue;
                J kk = sess::arr();
                kk.a.push_back(sess::integer(k));
                kk.a.push_back(sess::str(it->second));
                ks.a.push_back(kk);
            }
            e.a.push_back(ks);
            sets.a.push_back(e);
        }
        o.o["sets"] = sets;
    }
    return o;
}

// THE INSERTION EFFECT's TABLES (the export's EFXU: "T num msb lsb name",
// "C first last family", "P msb lsb n name mark read fresh v,v,.. shown\x1fshown..")
// as JSON, read once: types [num, msb, lsb, name], families [first, last,
// name], params {"msb.lsb": [[n, name, mark, fresh, [v..], [shown..]]]}
std::vector<std::string> split(const std::string &t, char c)
{
    std::vector<std::string> f;
    for (size_t a = 0;;) {
        const size_t b = t.find(c, a);
        f.push_back(t.substr(a, b == std::string::npos ? std::string::npos : b - a));
        if (b == std::string::npos)
            break;
        a = b + 1;
    }
    return f;
}
const J &efx_tables(nv_host *h)
{
    static J t;
    static bool read = false;
    if (read)
        return t;
    read = true;
    const int n = nv_host_efx_tables(h, nullptr, 0);
    std::vector<char> b((size_t)std::max(0, n) + 1);
    nv_host_efx_tables(h, b.data(), (int)b.size());
    J types = sess::arr(), fams = sess::arr(), params = sess::obj();
    for (const std::string &line : split(std::string(b.data()), '\n')) {
        const std::vector<std::string> f = split(line, '\t');
        if (f[0] == "T" && f.size() >= 5) {
            J e = sess::arr();
            for (int k = 1; k <= 3; k++)
                e.a.push_back(sess::integer(atoi(f[(size_t)k].c_str())));
            e.a.push_back(sess::str(f[4]));
            types.a.push_back(e);
        } else if (f[0] == "C" && f.size() >= 4) {
            J e = sess::arr();
            e.a.push_back(sess::integer(atoi(f[1].c_str())));
            e.a.push_back(sess::integer(atoi(f[2].c_str())));
            e.a.push_back(sess::str(f[3]));
            fams.a.push_back(e);
        } else if (f[0] == "P" && f.size() >= 10) {
            J e = sess::arr();
            e.a.push_back(sess::integer(atoi(f[3].c_str())));
            e.a.push_back(sess::str(f[4]));
            e.a.push_back(sess::str(f[5]));
            e.a.push_back(sess::integer(atoi(f[7].c_str())));
            J vs = sess::arr(), sh = sess::arr();
            for (const std::string &x : split(f[8], ','))
                if (!x.empty())
                    vs.a.push_back(sess::integer(atoi(x.c_str())));
            for (const std::string &x : split(f[9], '\x1f'))
                sh.a.push_back(sess::str(x));
            e.a.push_back(vs);
            e.a.push_back(sh);
            const std::string key = f[1] + "." + f[2];
            if (!params.get(key))
                params.o[key] = sess::arr();
            params.o[key].a.push_back(e);
        }
    }
    t = sess::obj();
    t.o["types"] = types;
    t.o["families"] = fams;
    t.o["params"] = params;
    return t;
}

// THE EFFECTS CARD's: the insertion effect as it stands (its type, parameters
// -1 the type's own, sends, the channels on it, why it is not played live)
// and the system effects (the reverb, chorus, delay and EQ)
J effects_of(nv_host *h)
{
    J o = sess::obj();
    nv_host_efx e{};
    const bool has = nv_host_efx_state(h, &e) == 0;
    J x = sess::obj();
    x.o["has"] = sess::boolean(has);
    x.o["msb"] = sess::integer(e.msb);
    x.o["lsb"] = sess::integer(e.lsb);
    J p = sess::arr(), sd = sess::arr(), pt = sess::arr();
    for (int k = 0; k < 21; k++)
        p.a.push_back(sess::integer(e.p[k]));
    for (int k = 0; k < 3; k++)
        sd.a.push_back(sess::integer(e.send[k]));
    for (int k = 0; k < e.nparts && k < 32; k++)
        pt.a.push_back(sess::integer(e.parts[k]));
    x.o["p"] = p;
    x.o["send"] = sd;
    x.o["parts"] = pt;
    x.o["why"] = sess::str(e.why);
    o.o["efx"] = x;
    nv_host_sysfx_state ss{};
    if (nv_host_sysfx(h, &ss) == 0) {
        J y = sess::obj();
        y.o["rev"] = sess::arr();
        for (int v : {ss.rev_macro, ss.rev_level, ss.rev_time, ss.rev_fb})
            y.o["rev"].a.push_back(sess::integer(v));
        y.o["room"] = sess::str(ss.room);
        y.o["gs"] = sess::boolean(ss.gs != 0);
        y.o["cho"] = sess::arr();
        for (int k = 0; k < 7; k++)
            y.o["cho"].a.push_back(sess::integer(ss.cho[k]));
        y.o["dly"] = sess::arr();
        for (int k = 0; k < 11; k++)
            y.o["dly"].a.push_back(sess::integer(ss.dly[k]));
        y.o["eq"] = sess::arr();
        for (int k = 0; k < 4; k++)
            y.o["eq"].a.push_back(sess::integer(ss.eq[k]));
        o.o["sys"] = y;
    }
    return o;
}

// THE CONTROLLER MATRIX's TABLES, once: each destination's GS byte range, the
// byte of no effect, and each byte's depth as printed
const J &cmx_tables()
{
    static J t;
    static bool made = false;
    if (made)
        return t;
    made = true;
    t = sess::arr();
    for (int d = 0; d < 11; d++) {
        int lo = 0, hi = 127;
        nv_host_cmx_range(d, &lo, &hi);
        J e = sess::obj();
        e.o["lo"] = sess::integer(lo);
        e.o["hi"] = sess::integer(hi);
        e.o["zero"] = sess::integer(nv_host_cmx_raw(d, 0.0));
        J sh = sess::arr();
        for (int r = lo; r <= hi; r++) {
            char b[48] = {};
            nv_host_cmx_printed(d, nv_host_cmx_depth(d, r), b, sizeof b);
            sh.a.push_back(sess::str(b));
        }
        e.o["shown"] = sh;
        t.a.push_back(e);
    }
    return t;
}

// THE CHANNELS CARD's (Ben, 2026-12-03: "a separate real-time view of channel state"): each of
// the 16 channels as the engine holds it -- the program change it last heard (and its bank, its
// variation key; -1 none since the start or a reset), its drums state, volume, expression, pan,
// pedals, portamento, sends, wheel and range, pressure, tuning, mono, the keys held, the sound
// controllers, and every controller's last value ("cc": {number: value}, those sent). Names: the
// controllers' names, once (the card's first call)
static const char *cc_std_name(int n)
{
    switch (n) {
    case 0: return "bank select"; case 1: return "mod wheel"; case 2: return "breath"; case 4: return "foot";
    case 5: return "portamento time"; case 6: return "data entry"; case 7: return "volume"; case 8: return "balance";
    case 10: return "pan"; case 11: return "expression"; case 32: return "bank select LSB"; case 38: return "data entry LSB";
    case 64: return "sustain"; case 65: return "portamento"; case 66: return "sostenuto"; case 67: return "soft";
    case 68: return "legato"; case 84: return "portamento control"; case 91: return "reverb"; case 93: return "chorus";
    case 94: return "delay"; case 96: return "data increment"; case 97: return "data decrement"; case 98: return "NRPN LSB";
    case 99: return "NRPN MSB"; case 100: return "RPN LSB"; case 101: return "RPN MSB"; case 120: return "all sound off";
    case 121: return "reset controllers"; case 123: return "all notes off"; case 124: return "omni off"; case 125: return "omni on";
    case 126: return "mono"; case 127: return "poly";
    }
    return nullptr;
}
J channels_of(nv_host *h, bool names)
{
    J o = sess::obj();
    const std::vector<double> v = h->chan_view();
    J chs = sess::arr();
    bool portb = false;                     // (port B in use: a part on it, or a program change heard there)
    {
        int n = nv_host_parts(h, nullptr, 0);
        std::vector<nv_host_partinfo> ps((size_t)std::max(0, n));
        n = nv_host_parts(h, ps.data(), n);
        for (int i = 0; i < n; i++)
            portb = portb || ps[(size_t)i].channel >= 16;
    }
    for (int c = 0; c < nv_host::NV_HCH; c++) {
        portb = portb || (c >= 16 && h->ch_prog[c] >= 0);
        J e = sess::obj();
        e.o["ch"] = sess::integer(c);
        e.o["prog"] = sess::integer(h->ch_prog[c]);
        e.o["msb"] = sess::integer(h->ch_msb[c]);
        e.o["lsb"] = sess::integer(h->ch_lsb[c]);
        e.o["var"] = sess::integer(h->ch_var[c]);
        if (v.size() >= (size_t)nv_host::NV_HCH * NV_CV_N) {
            const double *x = v.data() + (size_t)NV_CV_N * c;
            static const std::pair<const char *, int> F[] = {
                {"vol", NV_CV_VOL}, {"expr", NV_CV_EXPR}, {"pan", NV_CV_PAN}, {"sus", NV_CV_SUS}, {"soft", NV_CV_SOFT},
                {"porta", NV_CV_PORTA}, {"porta_t", NV_CV_PORTA_T}, {"rev", NV_CV_REV}, {"cho", NV_CV_CHO}, {"dly", NV_CV_DLY},
                {"bend", NV_CV_BEND}, {"press", NV_CV_PRESS}, {"coarse", NV_CV_COARSE}, {"mono", NV_CV_MONO},
                {"drums", NV_CV_DRUMS}, {"held", NV_CV_HELD}};
            for (const auto &f : F)
                e.o[f.first] = sess::integer((long long)std::lround(x[f.second]));
            e.o["range"] = sess::real(std::round(x[NV_CV_RANGE] * 100.0) / 100.0);
            e.o["fine"] = sess::real(std::round(x[NV_CV_FINE] * 10.0) / 10.0);
            e.o["modr"] = sess::real(std::round(x[NV_CV_MODR]));
            J snd = sess::arr();
            for (int i = 0; i < 8; i++)
                snd.a.push_back(sess::integer((long long)std::lround(x[NV_CV_SND + i])));
            e.o["snd"] = snd;
            J cc = sess::obj();
            for (int k = 0; k < 128; k++)
                if (x[NV_CV_CC + k] >= 0)
                    cc.o[std::to_string(k)] = sess::integer((long long)std::lround(x[NV_CV_CC + k]));
            e.o["cc"] = cc;
        }
        chs.a.push_back(e);
    }
    o.o["channels"] = chs;
    o.o["portb"] = sess::boolean(portb);
    if (names) {
        J nm = sess::obj();
        for (int k = 0; k < 128; k++) {
            const char *l = panel::control_label(k);
            if (!l)
                l = cc_std_name(k);
            if (l)
                nm.o[std::to_string(k)] = sess::str(l);
        }
        o.o["cc_names"] = nm;
    }
    return o;
}

// THE MATRIX CARD's: the part's channel's matrix (an every-channel part's
// first channel: a change goes to all), each cell's GS byte and its
// power-on byte, CC1/CC2's numbers, and the cells a file's GM2 messages set
J cmx_of(nv_host *h, int row, int learning)
{
    J o = sess::obj();
    int n = nv_host_parts(h, nullptr, 0);
    std::vector<nv_host_partinfo> ps((size_t)std::max(0, n));
    n = nv_host_parts(h, ps.data(), n);
    const bool has = row >= 0 && row < n;
    const int ch = has ? ps[(size_t)row].channel : 0;
    o.o["row"] = sess::integer(row);
    o.o["part"] = sess::str(has ? ps[(size_t)row].name : "");
    o.o["channel"] = sess::integer(ch);
    o.o["learning"] = sess::integer(learning);
    nv_host_cmx m{};
    if (!has || nv_host_cmx_state(h, ch, &m) != 0)
        return o;
    o.o["cc1"] = sess::integer(m.cc1);
    o.o["cc2"] = sess::integer(m.cc2);
    J raw = sess::arr(), def = sess::arr();
    for (int r = 0; r < 6; r++) {
        J a = sess::arr(), b = sess::arr();
        for (int d = 0; d < 11; d++) {
            a.a.push_back(sess::integer(nv_host_cmx_raw(d, m.depth[r][d])));
            b.a.push_back(sess::integer(nv_host_cmx_raw(d, nv::cmx_default(r, d))));
        }
        raw.a.push_back(a);
        def.a.push_back(b);
    }
    o.o["raw"] = raw;
    o.o["def"] = def;
    J g = sess::arr();
    for (int k = 0; k < m.ngm2 && k < 32; k++) {
        char b[48] = {};
        nv_host_cmx_printed(m.gm2[k].dest, m.gm2[k].depth, b, sizeof b);
        J e = sess::arr();
        e.a.push_back(sess::integer(m.gm2[k].cc));
        e.a.push_back(sess::integer(m.gm2[k].dest));
        e.a.push_back(sess::str(b));
        g.a.push_back(e);
    }
    o.o["gm2"] = g;
    return o;
}

static int part_channel(nv_host *h, int row)
{
    int n = nv_host_parts(h, nullptr, 0);
    std::vector<nv_host_partinfo> ps((size_t)std::max(0, n));
    n = nv_host_parts(h, ps.data(), n);
    return row >= 0 && row < n ? ps[(size_t)row].channel : -2;
}

// A TUNER's SHAPE (nv_tuning_table): A4's Hz, and each key's cents from
// equal temperament on that A (0 where the tuner has no frequency: a key out
// of its table) -- the card draws an octave's temperament and the stretch
J tuning_shape(const std::string &name)
{
    static std::map<std::string, J> made;
    auto it = made.find(name);
    if (it != made.end())
        return it->second;
    double hz[128];
    int have[128];
    J o = sess::obj();
    if (nv_tuning_table(name.c_str(), -1, 0.0, hz, have) == 0 && have[69] && hz[69] > 0.0) {
        o.o["a4"] = num(std::round(hz[69] * 100.0) / 100.0);
        J c = sess::arr();
        for (int n = 0; n < 128; n++) {
            const double et = hz[69] * std::pow(2.0, (n - 69) / 12.0);
            c.a.push_back(have[n] && hz[n] > 0.0 ? num(std::round(1200.0 * std::log2(hz[n] / et) * 10.0) / 10.0) : sess::null());
        }
        o.o["cents"] = c;
        // (the octave C4-C5 at full precision, cents above C4, and C3-C4's size: the YOUR KEY page's
        //  thirds and fifths, and its test for two chains of pure fifths on pure octaves)
        if (have[48] && have[60] && have[72] && hz[48] > 0.0 && hz[60] > 0.0) {
            J f = sess::arr();
            for (int n = 60; n <= 72; n++)
                f.a.push_back(have[n] && hz[n] > 0.0 ? num_exact(1200.0 * std::log2(hz[n] / hz[60])) : sess::null());
            o.o["fine"] = f;
            o.o["low"] = num_exact(1200.0 * std::log2(hz[60] / hz[48]));
        }
    }
    made[name] = o;
    return o;
}

// THE TUNING CARD's: the tuner asked for and the one playing (they differ
// while the builder makes the patches again in it), its shape, the Eastern
// spec; the tuners, the raga systems and ragas once (lists: the first answer's)
J tuning_of(nv_host *h, bool lists, int row = -1)
{
    J o = sess::obj();
    o.o["natural"] = sess::boolean(nv_host_natural(h) != 0);
    o.o["natural_aside"] = sess::boolean(h->natural_aside);       // (set aside by a file's reset: the card says so)
    o.o["vel_standard"] = sess::boolean(h->vel_standard_now.load());    // (...and the instruments' own dynamic ranges)
    if (row >= 0) {                             // THIS PART: its own choice, what it plays, its voice's own
        char own[128] = {}, plays[160] = {}, nat[64] = {};
        nv_host_part_tuning(h, row, own, sizeof own, plays, sizeof plays);
        nv_host_part_natural(h, row, nat, sizeof nat);
        J p = sess::obj();
        p.o["row"] = sess::integer(row);
        p.o["own"] = sess::str(own);
        std::string pl = plays;                 // (by its tuner's name: "pleyel~440" is the pleyel)
        p.o["plays"] = sess::str(pl.substr(0, pl.find('~')));
        if (!pl.empty())                        // (its shape, as it sounds: at the rig's A; "" the rig's own)
            p.o["shape"] = tuning_shape(pl);
        p.o["natural"] = sess::str(nat);
        char nm[160] = {};
        nv_host_voicing_name(h, row, nm, sizeof nm);
        p.o["name"] = sess::str(nm);
        o.o["part"] = p;
    }
    std::string asked, now;
    {
        std::lock_guard<std::mutex> lk(h->bmu);
        asked = !h->tuner_asked.empty() ? h->tuner_asked : h->tuner_now;
        now = h->tuner_now;
    }
    o.o["tuner"] = sess::str(asked);
    o.o["now"] = sess::str(now);
    // (its shape as it sounds: at the concert pitch, when one is set -- nv_host::with_pitch's rule)
    const double cp = nv_host_pitch(h);
    o.o["pitch"] = num(cp);
    std::string al = asked;
    for (char &ch : al)
        ch = (char)tolower((unsigned char)ch);
    char cps[40];
    snprintf(cps, sizeof cps, "~%.17g", cp);
    o.o["shape"] = tuning_shape(cp > 0 && al.find('~') == std::string::npos && al.compare(0, 5, "raga:") != 0 ? asked + cps : asked);
    char e[256] = {};
    nv_host_eastern(h, e, sizeof e);
    o.o["eastern"] = sess::str(e);
    if (lists) {
        std::vector<char> b(16384);
        nv_host_tuners(b.data(), (int)b.size());
        J ts = sess::arr();
        for (const std::string &line : split(std::string(b.data()), '\n')) {
            const std::vector<std::string> f = split(line, '\t');
            if (f[0].empty())
                continue;
            J t = sess::arr();
            t.a.push_back(sess::str(f[0]));
            t.a.push_back(sess::str(f.size() > 1 ? f[1] : ""));
            ts.a.push_back(t);
        }
        o.o["tuners"] = ts;
        J sy = sess::arr(), rg = sess::arr();
        for (int i = 0; const char *p = nv_raga_system_name(i); i++)
            sy.a.push_back(sess::str(p));
        for (int i = 0; const char *p = nv_raga_name(i, nullptr, nullptr); i++)
            if (strncmp(p, "sung_", 5) != 0)
                rg.a.push_back(sess::str(p));
        o.o["systems"] = sy;
        o.o["ragas"] = rg;
    }
    return o;
}

// THE CONTROL CARD's: the on-screen controls (each its key: a CC, -1 the
// pitch wheel, -2 aftertouch, -3 mono; its kind, channel -1 every one, value,
// a switch's state in the engine), the routes (each nv_rt_add's seven and its
// words), and what a learn caught (learnt: [kind 1 a key / 2 a CC, number])
J control_of(nv_host *h, bool kinds, const int learnt[2])
{
    J o = sess::obj();
    if (kinds) {
        std::vector<char> b(8192);
        nv_host_control_kinds(b.data(), (int)b.size());
        J ks = sess::arr();
        for (const std::string &line : split(std::string(b.data()), '\n')) {
            const std::vector<std::string> f = split(line, '\t');
            if (f.size() < 4)
                continue;
            J k = sess::arr();
            k.a.push_back(sess::integer(atoi(f[0].c_str())));
            k.a.push_back(sess::str(f[1]));
            k.a.push_back(sess::str(f[2]));
            k.a.push_back(sess::integer(atoi(f[3].c_str())));
            ks.a.push_back(k);
        }
        o.o["kinds"] = ks;
    }
    const int n = nv_host_controls(h, nullptr, 0);
    std::vector<nv_host_control> cs((size_t)std::max(0, n));
    nv_host_controls(h, cs.data(), n);
    J ca = sess::arr();
    for (int i = 0; i < n; i++) {
        J c = sess::obj();
        c.o["i"] = sess::integer(i);
        c.o["key"] = sess::integer(cs[(size_t)i].key);
        c.o["channel"] = sess::integer(cs[(size_t)i].channel);
        c.o["value"] = sess::integer(cs[(size_t)i].value);
        c.o["on"] = sess::boolean(cs[(size_t)i].on != 0);
        ca.a.push_back(c);
    }
    o.o["controls"] = ca;
    const int nr = nv_host_routes(h, nullptr, 0);
    std::vector<int> rs((size_t)std::max(0, nr) * 7);
    nv_host_routes(h, rs.data(), nr);
    J ra = sess::arr();
    for (int i = 0; i < nr; i++) {
        const int *r = &rs[(size_t)i * 7];
        J e = sess::obj();
        J a = sess::arr();
        for (int k = 0; k < 7; k++)
            a.a.push_back(sess::integer(r[k]));
        char t[160] = {};
        nv_host_route_text(r, t, sizeof t);
        e.o["i"] = sess::integer(i);
        e.o["r"] = a;
        e.o["text"] = sess::str(t);
        ra.a.push_back(e);
    }
    o.o["routes"] = ra;
    J l = sess::arr();
    l.a.push_back(sess::integer(learnt[0]));
    l.a.push_back(sess::integer(learnt[1]));
    o.o["learnt"] = l;
    return o;
}

// THE SCENES CARD's: the presets (each its parts: program, variation, drums,
// and its tuner) and the scenes (each how many settings), from the files
// beside the session; and the metronome's globals
J scenes_of(nv_host *h)
{
    J o = sess::obj();
    J pa = sess::arr(), sa = sess::arr();
    sess::J d;
    std::set<std::string> dflt, mine;
    if (h->presets_read(d, &dflt, &mine))
        for (const auto &kv : d.o) {
            J e = sess::obj();
            e.o["name"] = sess::str(kv.first);
            e.o["default"] = sess::boolean(dflt.count(kv.first) > 0);   // (shipped: it stays, deleted or not)
            e.o["mine"] = sess::boolean(mine.count(kv.first) > 0);     // (the player's: over a default of its name)
            J parts = sess::arr();
            const J *ps = kv.second.get("parts");
            if (ps && ps->is(J::ARR))
                for (const J &x : ps->a) {
                    J q = sess::arr();
                    const J *pg = x.get("program"), *dr = x.get("drums"), *va = x.get("variation");
                    if (!va)
                        va = x.get("bank");         // (a preset's part keeps its variation as its bank)
                    q.a.push_back(sess::integer(pg ? pg->i(0) : 0));
                    q.a.push_back(sess::integer(va ? va->i(0) : 0));
                    q.a.push_back(sess::boolean(dr && dr->is(J::BOOL) && dr->b));
                    parts.a.push_back(q);
                }
            e.o["parts"] = parts;
            const J *t = ps && ps->is(J::ARR) && !ps->a.empty() ? ps->a[0].get("tuner") : nullptr;
            e.o["tuner"] = sess::str(t && t->is(J::STR) ? t->s : "");
            pa.a.push_back(e);
        }
    sess::J sc;
    if (!h->session_path.empty() && sess::load(h->scenes_path(), sc) && sc.is(J::OBJ))
        for (const auto &kv : sc.o) {
            J e = sess::obj();
            e.o["name"] = sess::str(kv.first);
            const J *ev = kv.second.is(J::OBJ) ? kv.second.get("events") : &kv.second;     // (a scene with knobs: an object)
            e.o["n"] = sess::integer(ev && ev->is(J::ARR) ? (long)ev->a.size() : 0);
            sa.a.push_back(e);
        }
    o.o["presets"] = pa;
    o.o["scenes"] = sa;
    o.o["kept"] = sess::boolean(!h->session_path.empty());
    J m = sess::arr();
    for (int g : {NV_G_METRONOME, NV_G_METRO_RING, NV_G_METRO_DB})
        m.a.push_back(num(nv_host_global(h, g)));
    {                                           // (...and the one tempo, the sequencer's: the metronome's while off)
        std::lock_guard<std::mutex> lk(h->seq_mu);
        m.a.push_back(num(h->seq_state.bpm));
    }
    o.o["metro"] = m;
    return o;
}

// ...one taken out of presets.json or scenes.json
bool forget_named(const std::string &path, const std::string &name)
{
    sess::J d;
    if (!sess::load(path, d) || !d.is(J::OBJ) || !d.o.count(name))
        return false;
    d.o.erase(name);
    return sess::save(path, d);
}

// THE SETUP CARD's: the MIDI inputs (each device plugged in, or wanted and
// gone; on: wanted; open: reading), the Messenger, the globals, the rooms,
// rubato's figures (callbacks that held, frames owed now, time returned)
J globals_of(nv_host *h);
J setup_of(nv_host *h)
{
    J o = sess::obj();
    std::vector<std::pair<std::string, std::string>> want, open;
    std::string err;
    {
        std::lock_guard<std::mutex> lk(h->ins.mu);
        want = h->ins.want;
        open = h->ins.open;
        err = h->ins.err;
    }
    std::vector<std::pair<std::string, std::string>> ds = midi_devices();
    for (const auto &x : want)
        if (std::none_of(ds.begin(), ds.end(), [&](const std::pair<std::string, std::string> &d) { return d.first == x.first; }))
            ds.push_back(x);
    J ins = sess::arr();
    for (const auto &d : ds) {
        J e = sess::obj();
        e.o["path"] = sess::str(d.first);
        std::string nm = d.second;
        while (!nm.empty() && (nm.back() == '\n' || nm.back() == ' '))
            nm.pop_back();
        e.o["name"] = sess::str(nm);
        e.o["on"] = sess::boolean(std::any_of(want.begin(), want.end(), [&](const std::pair<std::string, std::string> &x) { return x.first == d.first; }));
        e.o["open"] = sess::boolean(std::any_of(open.begin(), open.end(), [&](const std::pair<std::string, std::string> &x) { return x.first == d.first; }));
        ins.a.push_back(e);
    }
    o.o["inputs"] = ins;
    o.o["input_err"] = sess::str(err);
    char ml[256] = {};
    nv_host_messenger_line(h, ml, sizeof ml);
    J m = sess::obj();
    m.o["line"] = sess::str(ml);
    m.o["reads"] = sess::boolean(nv_host_messenger_reads(h) != 0);
    m.o["pre107"] = sess::boolean(nv_host_messenger_pre107(h) != 0);
    o.o["messenger"] = m;
    o.o["globals"] = globals_of(h);
    o.o["room"] = sess::str(nv_host_room(h));
    long long st[8] = {};
    nv_host_rubato_stats(h, st);
    J rb = sess::arr();
    for (long long v : st)
        rb.a.push_back(sess::integer((long)v));
    o.o["rubato"] = rb;
    o.o["rubato_on"] = sess::boolean(h->rub_on);
    o.o["rubato_want"] = sess::boolean(h->rub_wish.load());
    o.o["rate"] = sess::integer(nv_host_rate(h));
    o.o["block"] = sess::integer(nv_host_block(h));
    o.o["device"] = h->device_state();          // (THIS DEVICE: its settings, what AUTO is here, the figures to tune by)
    return o;
}

// a part's knobs on a layer: positions, whose they are, and each in its own words
J synth_of(nv_host *h, int row, int layer)
{
    double pn[NV_MK_N] = {};
    char own[NV_MK_N] = {};
    J o = sess::obj();
    int layers = nv_host_synth_get(h, row, layer, pn, own);
    if (layers > 0 && layer >= layers)
        layer = 0;                  // (a one-layer patch picked while on B: what was read is A)
    o.o["row"] = sess::integer(row);
    o.o["layer"] = sess::integer(layer);
    o.o["layers"] = sess::integer(layers);
    if (layers > 0) {
        J v = sess::arr(), w = sess::arr(), t = sess::arr();
        for (int k = 0; k < NV_MK_N; k++) {
            v.a.push_back(num(pn[k]));
            w.a.push_back(sess::integer(own[k]));
        }
        for (const Knob &k : knobs()) {
            char b[64] = {};
            if (k.knob >= 0 && k.knob < NV_MK_N)
                nv_host_synth_fmt(k.kind.c_str(), pn[k.knob], pn, b, sizeof b);
            t.a.push_back(sess::str(b));
        }
        o.o["pn"] = v;
        o.o["own"] = w;
        o.o["text"] = t;            // (in the knob table's order)
    }
    return o;
}

J globals_of(nv_host *h)
{
    J g = sess::arr();
    for (int i = 0; i < nv_host_global_count(); i++)
        g.a.push_back(num(nv_host_global(h, i)));
    return g;
}

// THE FAVOURITES (the library's stars): favourites.json beside the session,
// {"favourites": ["d:program.variation", ...]} -- shared by every viewer and the apps
std::string favourites_path(nv_host *h)
{
    const std::string &sp = h->session_path;
    if (sp.empty())
        return "";
    const size_t k = sp.rfind('/');
    return (k == std::string::npos ? std::string() : sp.substr(0, k + 1)) + "favourites.json";
}

// what the builder is doing: the display's line while a patch builds
J build_of(nv_host *h)
{
    J b = sess::obj();
    long done = 0, total = 0;
    long long est = 0;
    bool over = false;
    std::string name;
    // (the builder's own work only: nv_host_building also counts what is
    // posted to the audio thread -- the cards' reads between two blocks --
    // which made the display say BUILDING for a moment every few seconds)
    int n = h->builder_busy ? 1 : 0;
    {
        std::lock_guard<std::mutex> lk(h->bmu);
        n += (int)h->breq.size() + (int)h->bdone.size() + (h->room_req.empty() ? 0 : 1) + (h->tuner_req.empty() ? 0 : 1)
             + (h->east_req_set ? 1 : 0) + (h->pitch_req >= 0 ? 1 : 0) + (int)h->add_req.size() + (int)h->add_done.size();
    }
    b.o["n"] = sess::integer(n);
    if (n > 0 && h->progress(&done, &total, &name, &est, &over)) {
        b.o["name"] = sess::str(name);
        b.o["done"] = sess::integer(done);
        b.o["total"] = sess::integer(total);
        b.o["est_mb"] = sess::integer((long)(est >> 20));      // (its size, known or sampled: 0 not known)
        b.o["over"] = sess::boolean(over);                    // (more than the patches have room for)
    }
    // A5's ON DEMAND: notes struck late on their own template, on a
    // neighbour's (a stand-in), held now; the octave filling
    b.o["late"] = sess::integer(h->late_n.load(std::memory_order_relaxed));
    b.o["stand"] = sess::integer(h->stand_n.load(std::memory_order_relaxed));
    b.o["held"] = sess::integer(h->held_n.load(std::memory_order_relaxed));
    b.o["lost"] = sess::integer(h->lost_n.load(std::memory_order_relaxed));
    if (h->fill_n.load(std::memory_order_relaxed) > 0) {
        std::lock_guard<std::mutex> lk(h->bmu);
        if (!h->fill_name.empty())
            b.o["fill"] = sess::str(h->fill_name);
    }
    return b;
}

// A PART's ORGAN (livetui's stop rows): its program, its ranks' names, the
// panel's rows (each a list of groups, each group's ranks) and what is
// drawn; program -1 when it is not an organ
// A PART's AMP (the AMP card's: nv_host_amp): the part a tonewheel organ (1),
// another amplified voice (2) or neither; its drive [sounding, the voice's,
// the knob's], the half-moon, a Leslie on it, the mod wheel's scale
J amp_of(nv_host *h, int row)
{
    double ao[10] = {0, 0, 0, 0, 0, 1, 0, 1, -1, 0};
    const int kind = nv_host_amp(h, row, ao);
    J o = sess::obj();
    o.o["row"] = sess::integer(row);
    o.o["kind"] = sess::integer(kind < 0 ? 0 : kind);
    J dv = sess::arr();
    for (int k = 0; k < 3; k++)
        dv.a.push_back(num(ao[k]));
    o.o["drive"] = dv;
    o.o["speed"] = sess::integer((long)ao[3]);
    o.o["leslie"] = sess::boolean(ao[4] != 0.0);
    o.o["wheel"] = num(ao[5]);              // (the mod wheel's scale on the drive: what sounds is the drive times it)
    o.o["spectra"] = sess::integer((long)ao[6]);    // (a Spectra-Tone on it: 1 the rotor, 2 Chorus, 0 none)
    o.o["spectra_fast"] = sess::boolean(ao[7] != 0.0);  // (...its rocker up: Theater)
    o.o["couplers"] = sess::integer((long)ao[8]);       // (a divider organ's coupler switches, -1 none)
    o.o["coupler_offer"] = sess::integer((long)ao[9]);  // (...the ones its manual has: a bit a switch)
    return o;
}

J stops_of(nv_host *h, int row, bool all = false)
{
    J o = sess::obj();
    int n = nv_host_parts(h, nullptr, 0);
    std::vector<nv_host_partinfo> ps((size_t)std::max(0, n));
    n = nv_host_parts(h, ps.data(), n);
    const bool has = row >= 0 && row < n;
    int prog = has && !ps[(size_t)row].drums ? ps[(size_t)row].program : -1;
    int var = has && !ps[(size_t)row].drums ? ps[(size_t)row].variation : 0;   // (a bank's own organ: its stops)
    if (has && !ps[(size_t)row].drums) {        // (...a user organ's: its whole key, the organ in its voicing id)
        const std::vector<panel::PartRow> rr = h->part_rows();
        if ((size_t)row < rr.size() && (rr[(size_t)row].var >> 20))
            var = rr[(size_t)row].var & ~(0xFF000);     // (its cabinet/pickup bits dropped, its vid kept)
    }
    std::vector<char> nb(16384), lb(16384);
    const int nr = prog >= 0 ? nv_host_stop_names_v(h, prog, var, nb.data(), (int)nb.size(), 0) : 0;
    if (nr > 0)
        nv_host_stop_names_v(h, prog, var, lb.data(), (int)lb.size(), 1);
    if (nr <= 0)
        prog = -1;
    o.o["program"] = sess::integer(prog);
    o.o["row"] = sess::integer(row);
    o.o["part"] = sess::str(has ? ps[(size_t)row].name : "");
    J names = sess::arr(), labels = sess::arr(), rows = sess::arr(), drawn = sess::arr();
    if (prog >= 0) {
        for (J *out : {&names, &labels})
            for (const char *p = (out == &names ? nb : lb).data();;) {
                const char *e = strchr(p, '\n');
                out->a.push_back(sess::str(std::string(p, e ? (size_t)(e - p) : strlen(p))));
                if (!e)
                    break;
                p = e + 1;
            }
        const int k = nv_host_stop_rows_v(h, prog, var, nullptr, 0);
        std::vector<int> v((size_t)std::max(0, k));
        if (k > 0)
            nv_host_stop_rows_v(h, prog, var, v.data(), k);
        // A CONSOLE's PART (a keyboard part, or the owner of some): its keyboard's
        // tabs alone -- the stops of its divisions and the couplers onto it --
        // unless the whole jamb is asked for (all); names and drawn stay the organ's
        const int kb = has ? ps[(size_t)row].keyboard : -1;
        const OrganSpec *og = kb >= 0 ? h->organ_of(prog & 127, var) : nullptr;
        if (og && og->console && og->n_kbd > 1 && kb < og->n_kbd) {
            o.o["keyboard"] = sess::integer(kb);
            o.o["keyboards"] = sess::integer(og->n_kbd);
            o.o["pedalboards"] = sess::integer(og->kbd_pedal);
            o.o["all"] = sess::boolean(all);
            if (!all) {
                auto mine = [&](int r) {
                    if (r < 0 || r >= og->n_rank)
                        return false;
                    for (int c = 0; c < og->n_kcpl; c++)
                        if (og->kcpl_rank[c] == r)
                            return og->kcpl_kbd[c] == kb;
                    return ((og->kbd_divs[kb] >> og->rank_div[r]) & 1) != 0;
                };
                std::vector<int> w;     // (the rows again, its tabs only: a group, a row left empty dropped)
                std::vector<int> grp, line;
                auto end_grp = [&](int mark) {
                    if (!grp.empty()) {
                        if (!line.empty())
                            line.push_back(-2);
                        line.insert(line.end(), grp.begin(), grp.end());
                    }
                    grp.clear();
                    if (mark == -1) {
                        if (!line.empty()) {
                            w.insert(w.end(), line.begin(), line.end());
                            w.push_back(-1);
                        }
                        line.clear();
                    }
                };
                for (int x : v) {
                    if (x >= 0) {
                        if (mine(x))
                            grp.push_back(x);
                    } else
                        end_grp(x);
                }
                end_grp(-1);
                v = w;
            }
        }
        J line = sess::arr(), grp = sess::arr();
        for (int x : v) {
            if (x >= 0) {
                grp.a.push_back(sess::integer(x));
                continue;
            }
            if (!grp.a.empty())
                line.a.push_back(grp);
            grp = sess::arr();
            if (x == -1) {
                if (!line.a.empty())
                    rows.a.push_back(line);
                line = sess::arr();
            }
        }
        // A BUILT-IN CONSOLE's ROWS BY NAME: the keyboard a row's first stop is played from, a row
        // of couplers "" with "couplers": true -- where the card shows a row at a time, its page's name
        if (const OrganSpec *og2 = h->organ_of(prog & 127, var); og2 && og2->console && og2->n_kbd > 1 && og2->n_div > 1) {
            h->lib_load();
            std::vector<std::string> kn;
            {
                std::lock_guard<std::mutex> lk(h->lib_mu);
                if (auto it = h->lib_kbd_names.find((prog & 127) * 1000 + var); it != h->lib_kbd_names.end())
                    kn = it->second;
            }
            if ((int)kn.size() == og2->n_kbd) {
                J rn = sess::arr();
                for (const J &ln : rows.a) {
                    std::string nm;
                    const int r0 = !ln.a.empty() && !ln.a[0].a.empty() ? (int)ln.a[0].a[0].d() : -1;
                    bool cpl = false;
                    for (int c = 0; c < og2->n_kcpl; c++)
                        cpl |= og2->kcpl_rank[c] == r0;
                    if (cpl)
                        nm = "*";               // (the card's own word: COUPLERS)
                    else if (r0 >= 0 && r0 < og2->n_rank)
                        for (int k = 0; k < og2->n_kbd; k++)
                            if ((og2->kbd_divs[k] >> og2->rank_div[r0]) & 1) {
                                nm = kn[(size_t)k];
                                break;
                            }
                    rn.a.push_back(sess::str(nm));
                }
                o.o["row_names"] = rn;
            }
        }
        std::vector<char> d((size_t)nr, 0);
        const int got = nv_host_part_drawn(h, row, d.data(), nr);
        for (int i = 0; i < nr; i++)
            drawn.a.push_back(sess::integer(i < got ? d[(size_t)i] : 0));
        // A TONEWHEEL ORGAN: its drive knob (the panel's, livetui.organ_part):
        // in use, the voice's own, the knob's (<0: none, the voice's)
        double od[3] = {};
        if (nv_host_drive(h, row, od) == 1) {
            J dv = sess::arr();
            for (double x : od)
                dv.a.push_back(num(x));
            o.o["drive"] = dv;
        }
    }
    o.o["names"] = names;
    o.o["labels"] = labels;                 // (the card's words: the class's stop_labels)
    o.o["rows"] = rows;
    o.o["drawn"] = drawn;
    return o;
}

// the programs with stops (to put one on a part)
J organs_of(nv_host *h)
{
    J a = sess::arr();
    for (int pg = 0; pg < 128; pg++)
        if (nv_host_stop_names(h, pg, nullptr, 0) > 0)
            a.a.push_back(sess::integer(pg));
    return a;
}

double now_s()
{
    return std::chrono::duration<double>(std::chrono::steady_clock::now().time_since_epoch()).count();
}

}  // namespace

#include "fileplay.h"
#include "module.h"

// THE FILES CARD (fileplay.h): one player and one render for the engine;
// the file export and the renders' folder nvlive names (nv_ui_files_config)
static fileplay::Player g_player;
static fileplay::Render g_render;
static std::string g_file_export, g_renders_dir;
extern "C" void nv_ui_files_config(const char *file_export, const char *renders)
{
    g_file_export = file_export ? file_export : "";
    g_renders_dir = renders ? renders : "";
}
extern "C" void nv_ui_files_dirs(const char *music, const char *tmp)
{
    fileplay::g_music_root = music ? music : "";
    fileplay::g_tmp_root = tmp ? tmp : "";
}
extern "C" void nv_ui_files_shutdown(nv_host *h)
{
    g_player.halt(h);
    g_render.halt();
    module::shutdown();
}
static nv_host *g_files_host = nullptr;     // (the host the Files card's audio player is on: files_state's)
// THE AUDIO PLAYER's state (audioplay.cpp): its file, place, length, playing, the file's rate and channels, its level
static J audio_state(nv_host *h)
{
    J a = sess::obj();
    void *ap = h ? h->aplay.load() : nullptr;
    double at = 0, len = 0, sr = 0, lv = 0;
    int pl = 0, ch = 0;
    if (ap)
        nv_aplay_state(ap, &at, &len, &pl, &sr, &ch, &lv);
    const std::string p = ap ? nv_aplay_path(ap) : "";
    a.o["path"] = sess::str(p);
    a.o["at"] = num(at);
    a.o["len"] = num(len);
    a.o["playing"] = sess::boolean(pl != 0);
    a.o["sr"] = num(sr);
    a.o["ch"] = sess::integer(ch);
    a.o["level_db"] = num(lv);
    return a;
}
static J files_state()
{
    J o = sess::obj();
    o.o["player"] = g_player.state();
    o.o["audio"] = audio_state(g_files_host);
    o.o["render"] = g_render.state();
    o.o["renders"] = sess::str(g_renders_dir);
    o.o["file_export"] = sess::boolean(!g_file_export.empty());
    o.o["mt32_vel"] = sess::boolean(fileplay::mt32_vel);
    return o;
}

struct nv_ui_watch {
    long tr_sent = 0;                           // (the engine's timing resets as last told: one more is told at once)
    int row = 0, layer = 0;
    std::string parts_sent, synth_sent, build_sent, stops_sent, piano_sent;
    int unit_ch = -1;                   // (a unit's viewer: the channel whose parts are all it sees; -1 every part)
    bool stops_all = false;             // (its STOPS card shows a console's whole jamb, not its part's keyboard)
    bool piano = false;                 // (its piano card is open: its pedals read each poll)
    bool voicing = false;               // (its VOICE card is open: the part's knobs, and its rebuild, read)
    std::string voicing_sent;
    bool drums = false;                 // (its drums card is open: the kit, and the keys struck)
    bool seq = false;                   // (its SEQ card is open: the sequencer's step, its state when it moves)
    long seq_pos = -2;
    std::string seq_sent;
    bool effects = false;               // (its effects card is open)
    bool matrix = false;                // (its matrix card is open)
    bool channels = false;              // (its channels card is open: each channel's state pushed as it moves)
    std::string channels_sent;
    bool tuning = false;                // (its tuning card is open)
    bool control = false;               // (its control card is open)
    bool scenes = false;                // (its scenes card is open)
    bool setup = false;                 // (its setup card is open)
    bool files = false;                 // (its files card is open)
    bool amp = false;                   // (its AMP card is open: the amp pushed when it changes)
    long amp_seq = -1;                  // (...the engine's amp changes when last read)
    std::string amp_sent;
    std::string files_sent;
    std::string module_sent;            // (the module mode's state, as last sent)
    std::string setup_sent;
    std::string scenes_sent;
    std::string control_sent;
    int route_learn = 0;                // (a route's source being learnt: 1 a key, 2 a CC -- since then)
    long long route_learn_t = 0;
    int learnt[2] = {0, -1};            // (what it caught: kind, number)
    std::string tuning_sent;
    int tuning_row = -1;                // (the part the tuning card's THIS PART row is about)
    std::string matrix_sent;
    int cmx_learn = 0;                  // (CC1 (4) or CC2 (5) learnt from the next controller moved, since then)
    long long cmx_learn_t = 0;
    std::string effects_sent;
    std::string drums_sent;
    int hit_ch = -1;                    // (the channel whose keys it watches, and their counts as last sent)
    unsigned hit_n[128] = {};
    int learning = 0;                   // (a key being learnt as the sustain pedal)
    bool quiet = false;                 // (the last meters sent were silence: none until something sounds)
    long fig_sent[4] = {-1, -1, -1, -1};    // (...or a figure the display shows moves: the load's percent, the voices,
                                        //  the late blocks and underruns, as last sent)
    long tick = 0;
};

extern "C" nv_ui_watch *nv_ui_watch_new(void) { return new nv_ui_watch(); }
extern "C" void nv_ui_watch_unit(nv_ui_watch *w, int channel) { w->unit_ch = channel; }

// A UNIT's VIEWER: the rig's rows that are its own (its channel's), in order. What it asks by
// row is its own numbering (unit_in: to the rig's); what it is told -- every "row", every list
// of parts -- is put back into it (unit_out). Its selected row is kept on a row of its own.
static std::vector<int> unit_rows(nv_host *h, int ch)
{
    int n = nv_host_parts(h, nullptr, 0);
    std::vector<nv_host_partinfo> ps((size_t)std::max(0, n));
    n = nv_host_parts(h, ps.data(), n);
    std::vector<int> rows;
    for (int i = 0; i < n && i < (int)ps.size(); i++)
        if (ps[(size_t)i].channel == ch)
            rows.push_back(ps[(size_t)i].row);
    return rows;
}
static void unit_keep(nv_ui_watch *w, const std::vector<int> &rows)
{
    if (!rows.empty() && std::find(rows.begin(), rows.end(), w->row) == rows.end()) {
        w->row = rows[0];
        w->layer = 0;
        w->synth_sent.clear();
        w->stops_sent.clear();
    }
}
static void unit_in(nv_ui_watch *w, const std::vector<int> &rows, J &q, const std::string &call)
{
    unit_keep(w, rows);
    auto it = q.o.find("row");
    if (it != q.o.end() && it->second.is(J::NUM) && it->second.i() >= 0 && !rows.empty())
        it->second = sess::integer(rows[(size_t)std::min<long>(it->second.i(), (long)rows.size() - 1)]);
    if (call == "part_set")
        q.o.erase("channel");                   // (its channel is the track's)
}
static void unit_out(J &j, const std::vector<int> &rows)
{
    if (j.is(J::OBJ)) {
        for (auto &kv : j.o) {
            if (kv.first == "row" && kv.second.is(J::NUM)) {
                const auto it = std::find(rows.begin(), rows.end(), (int)kv.second.i());
                kv.second = sess::integer(it == rows.end() ? -1 : (long)(it - rows.begin()));
                continue;
            }
            if (kv.first == "parts" && kv.second.is(J::ARR)) {
                std::vector<J> own;
                for (J &e : kv.second.a) {
                    const J *rw = e.get("row");
                    if (rw && rw->is(J::NUM) && std::find(rows.begin(), rows.end(), (int)rw->i()) == rows.end())
                        continue;
                    own.push_back(std::move(e));
                }
                kv.second.a = std::move(own);
            }
            unit_out(kv.second, rows);
        }
    } else if (j.is(J::ARR)) {
        for (J &e : j.a)
            unit_out(e, rows);
    }
}
extern "C" void nv_ui_watch_free(nv_ui_watch *w) { delete w; }
extern "C" void nv_ui_free(char *s) { free(s); }
extern "C" { void (*nv_ui_quit)(void) = nullptr; }
// (a host's tracks on this engine: the rig's parts were replaced whole -- a preset's)
extern "C" { int (*nv_ui_units)(void) = nullptr; void (*nv_ui_rig_first)(int) = nullptr; }

static char *out_of(const J &j)
{
    std::string s;
    put(s, j);
    char *c = (char *)malloc(s.size() + 1);
    memcpy(c, s.c_str(), s.size() + 1);
    return c;
}

extern "C" char *nv_ui_call(nv_host *h, nv_ui_watch *w, const char *req)
{
    J q, r = sess::obj();
    if (!sess::parse(req ? req : "", q) || !q.is(J::OBJ)) {
        r.o["ok"] = sess::boolean(false);
        r.o["error"] = sess::str("not a JSON object");
        return out_of(r);
    }
    if (const J *id = q.get("id"))
        r.o["id"] = *id;
    const J *c = q.get("call");
    const std::string call = c && c->is(J::STR) ? c->s : "";
    std::vector<int> urows;                     // (a unit's viewer: its own rows)
    if (w && w->unit_ch >= 0) {
        urows = unit_rows(h, w->unit_ch);
        unit_in(w, urows, q, call);
        // (what replaces the whole rig -- every track's parts -- or plays into every channel: not
        //  from one track's panel)
        //  (a preset's parts go to the tracks by their channels, those on every channel to this
        //   track, and a track it leaves with none keeps its own -- nv_ui_rig_changed; a scene's
        //   levels are each channel's; a file plays the tracks' own parts: its mode MY PARTS)
        static const char *RIG[] = {"gs_reset", "module", "input_set", "messenger_set", "quit"};
        if (call == "file_play")
            q.o["mode"] = sess::str("mine");
        for (const char *k : RIG)
            if (call == k) {
                r.o["ok"] = sess::boolean(false);
                r.o["error"] = sess::str("the whole rig's: not from a track's panel");
                return out_of(r);
            }
        if (call == "part_delete" && urows.size() <= 1) {
            r.o["ok"] = sess::boolean(false);
            r.o["error"] = sess::str("a track keeps one part (change its sound or mute it)");
            return out_of(r);
        }
    }
    const int row = (int)arg_i(q, "row", w ? w->row : 0);
    bool ok = true;
    if (call == "hello") {
        {
            std::lock_guard<std::mutex> lk(h->lang_mu);
            r.o["language"] = sess::str(h->lang);
            r.o["ui"] = h->ui.is(J::OBJ) ? h->ui : sess::obj();
        }
        r.o["rate"] = sess::integer(nv_host_rate(h));
        r.o["block"] = sess::integer(nv_host_block(h));
        r.o["globals"] = globals_of(h);
        r.o["knobs"] = knob_table();
        std::vector<char> rb(8192);
        nv_host_rooms(h, rb.data(), (int)rb.size());
        J rooms = sess::arr();
        for (const char *p = rb.data(); *p;) {
            const char *e = strchr(p, '\n');
            rooms.a.push_back(sess::str(std::string(p, e ? (size_t)(e - p) : strlen(p))));
            if (!e)
                break;
            p = e + 1;
        }
        r.o["rooms"] = rooms;
        r.o["room"] = sess::str(nv_host_room(h));
    } else if (call == "parts") {
        r.o["parts"] = parts_of(h);
    } else if (call == "patches") {
        r.o["patches"] = patches_of(h);
    } else if (call == "select") {             // the viewer's part (and layer): the one its knobs follow
        if (w) {
            w->row = row;
            w->layer = (int)arg_i(q, "layer", 0);
            w->synth_sent.clear();
        }
        r.o["synth"] = synth_of(h, row, w ? w->layer : 0);
        r.o["stops"] = stops_of(h, row, w && w->stops_all);
        if (w)
            w->stops_sent.clear();
    } else if (call == "voice_default") {      // THE VOICE CARD's: {"do": "set" | "clear" | "reset" | "state"}
        std::string what = arg_s(q, "do");
        if (what.empty())
            what = "state";
        std::string err;
        if (what != "state" && !h->voice_default((size_t)std::max(0, row), what, err)) {
            ok = false;
            r.o["error"] = sess::str(err);
        }
        J vd = sess::obj();
        vd.o["row"] = sess::integer(row);
        vd.o["has"] = sess::boolean(row >= 0 && h->voice_default_has((size_t)row));
        r.o["voice_default"] = vd;
    } else if (call == "part_pick") {
        if (q.get("keyboard"))              // (onto a console another part holds: the keyboard asked for, before the pick lands)
            nv_host_part_keyboard(h, row, (int)arg_i(q, "keyboard", -1));
        nv_host_part_pick(h, row, (int)arg_i(q, "pick", 0));
    } else if (call == "part_keyboard") {      // a keyboard part's keyboard on its console (-1 the first free)
        nv_host_part_keyboard(h, row, (int)arg_i(q, "keyboard", -1));
    } else if (call == "part_set") {
        int n = nv_host_parts(h, nullptr, 0);
        std::vector<nv_host_partinfo> ps((size_t)std::max(0, n));
        n = nv_host_parts(h, ps.data(), n);
        if (row < 0 || row >= n) {
            ok = false;
            r.o["error"] = sess::str("no part " + std::to_string(row));
        } else {
            const nv_host_partinfo &p = ps[(size_t)row];
            nv_host_part_set(h, row, (int)arg_i(q, "channel", p.channel), (int)arg_i(q, "lo", p.lo),
                             (int)arg_i(q, "hi", p.hi), (int)arg_i(q, "transpose", p.transpose),
                             arg_d(q, "level_db", p.level_db), (int)arg_i(q, "muted", p.muted));
        }
    } else if (call == "part_keyboards") {     // an organ console's keyboards: channels[k], -1 none (the first the part's)
        const J *d = q.get("channels");
        if (!d || !d->is(J::ARR)) {
            ok = false;
            r.o["error"] = sess::str("no channels list");
        } else {
            std::vector<int> chs;
            for (const J &x : d->a)
                chs.push_back((int)x.i(-1));
            nv_host_part_keyboards(h, row, chs.data(), (int)chs.size());
        }
    } else if (call == "part_solo") {
        nv_host_part_solo(h, row);
    } else if (call == "part_touch") {
        nv_host_part_touch(h, row, (int)arg_i(q, "fixed", 0));
    } else if (call == "part_cc") {            // pan (10) and the sends (91 reverb, 93 chorus, 94 delay)
        const int cc = (int)arg_i(q, "cc", -1);
        int n = nv_host_parts(h, nullptr, 0);
        std::vector<nv_host_partinfo> ps((size_t)std::max(0, n));
        n = nv_host_parts(h, ps.data(), n);
        if (row < 0 || row >= n || (cc != 10 && cc != 80 && cc != 91 && cc != 93 && cc != 94)) {     // (80: the Leslie's half-moon)
            ok = false;
            r.o["error"] = sess::str("no part " + std::to_string(row) + " or cc " + std::to_string(cc));
        } else if (cc == 80) {
            // (the rotor's speed straight to the part: on its channel a part
            // reading a Messenger's chart hears CC80 as its filter's switch)
            nv_host_set_rotor(h, row, (int)arg_i(q, "v", 64));
        } else {
            nv_host_chan_cc_send(h, ps[(size_t)row].channel, cc, (int)arg_i(q, "v", 64));
        }
    } else if (call == "part_layer" || call == "part_split" || call == "part_delete") {
        char why[256] = {};
        const int rc = call == "part_layer"   ? nv_host_part_layer_kbd(h, row, (int)arg_i(q, "keyboard", -1))
                       : call == "part_split" ? nv_host_part_split(h, row, why, sizeof why)
                                              : nv_host_part_delete(h, row, why, sizeof why);
        if (rc != 0) {
            ok = false;
            r.o["error"] = sess::str(why[0] ? why : "not done");
        }
        r.o["parts"] = parts_of(h);
    } else if (call == "favourites") {
        J f;
        const std::string fp = favourites_path(h);
        const J *l = !fp.empty() && sess::load(fp, f) ? f.get("favourites") : nullptr;
        r.o["favourites"] = l && l->is(J::ARR) ? *l : sess::arr();
        r.o["kept"] = sess::boolean(!fp.empty());
    } else if (call == "favourites_set") {
        const std::string fp = favourites_path(h);
        const J *l = q.get("favourites");
        if (fp.empty() || !l || !l->is(J::ARR)) {
            ok = false;
            r.o["error"] = sess::str(fp.empty() ? "no session to keep them beside" : "no list");
        } else {
            J f = sess::obj();
            f.o["favourites"] = *l;
            if (!sess::save(fp, f)) {
                ok = false;
                r.o["error"] = sess::str("could not write " + fp);
            }
        }
    } else if (call == "synth") {
        r.o["synth"] = synth_of(h, row, (int)arg_i(q, "layer", w ? w->layer : 0));
    } else if (call == "synth_set" || call == "synth_forget") {
        const int layer = (int)arg_i(q, "layer", w ? w->layer : 0), knob = (int)arg_i(q, "knob", -1);
        if (knob < 0 || knob >= NV_MK_N) {
            ok = false;
            r.o["error"] = sess::str("no knob " + std::to_string(knob));
        } else if (call == "synth_set") {
            // (a knob 0..1 -- -1 kept for the amp velocity's "voice"; a switch
            // one of its steps: the octave's feet, a mode's index)
            double v = arg_d(q, "v", 0.0), lo = -1.0, hi = 1.0;
            for (const Knob &k : knobs())
                if (k.knob == knob && !k.steps.empty()) {
                    lo = *std::min_element(k.steps.begin(), k.steps.end());
                    hi = *std::max_element(k.steps.begin(), k.steps.end());
                }
            v = std::max(lo, std::min(hi, v));
            nv_host_synth_set(h, row, layer, knob, v);
            // ...and its new value in the panel's words (the set is posted:
            // the panel as it stood, this knob moved)
            double pn[NV_MK_N] = {};
            char own[NV_MK_N] = {};
            if (nv_host_synth_get(h, row, layer, pn, own) > 0) {
                pn[knob] = v;
                for (const Knob &k : knobs())
                    if (k.knob == knob) {
                        char b[64] = {};
                        nv_host_synth_fmt(k.kind.c_str(), v, pn, b, sizeof b);
                        r.o["text"] = sess::str(b);
                        break;
                    }
            }
        } else {
            nv_host_synth_forget(h, row, layer, knob);
        }
    } else if (call == "natural") {         // a synth's natural voice: its model, each natural knob
        J o = sess::obj();
        double pn[NV_MK_N] = {};
        char own[NV_MK_N] = {};
        const int layers = nv_host_synth_get(h, row, 0, pn, own);
        const int mi = nv_host_natural_get(h, row, nullptr, nullptr);
        o.o["row"] = sess::integer(row);
        o.o["note"] = sess::integer(nv_host_pipe_note(h, row));     // (a fitted pipe's: hostlive.h psy_note's codes)
        o.o["synth"] = sess::integer(layers);
        if (mi >= 0 && mi < natural::NMODELS) {
            const natural::Model &M = natural::MODELS[mi];
            o.o["model"] = sess::str(M.name);
            o.o["instrument"] = sess::str(M.instrument);
            J ks = sess::arr();
            for (int i = 0; i < M.n; i++) {
                double x = 0.0;
                nv_host_natural_get(h, row, M.k[i].name, &x);
                J k = sess::obj();
                k.o["name"] = sess::str(M.k[i].name);
                k.o["x"] = num(x);
                k.o["lo"] = num(M.k[i].lo);
                k.o["hi"] = num(M.k[i].hi);
                k.o["own"] = sess::integer(x != 0.0);
                ks.a.push_back(k);
            }
            o.o["knobs"] = ks;
        } else
            o.o["model"] = J();
        r.o["natural"] = o;
    } else if (call == "natural_set" || call == "natural_forget") {
        const std::string nm = arg_s(q, "name");
        if (!nv_host_natural_set(h, row, nm.c_str(), arg_d(q, "x", 0.0), call == "natural_forget")) {
            ok = false;
            r.o["error"] = sess::str("no natural knob " + nm);
        }
    } else if (call == "language_set") {     // the interface's language: a code (ja, de ...), or "auto"
        std::lock_guard<std::mutex> lk(h->lang_mu);
        h->lang = arg_s(q, "language");
    } else if (call == "ui_set") {           // one of the interface's preferences: key, value (any JSON), kept in the session
        const std::string key = arg_s(q, "key");
        const J *v = q.get("value");
        if (key.empty() || !v) {
            ok = false;
            r.o["error"] = sess::str("ui_set: key and value");
        } else {
            std::lock_guard<std::mutex> lk(h->lang_mu);
            if (!h->ui.is(J::OBJ))
                h->ui = sess::obj();
            h->ui.o[key] = *v;
        }
    } else if (call == "rubato_set") {         // on: rubato (borrowed time) wanted -- the live loop switches between callbacks
        h->rub_wish = arg_i(q, "on", 1) != 0;
    } else if (call == "device_set") {         // key, value: one of THIS DEVICE's settings ("auto" or its own) -- applied, kept in device.json
        const J *kj = q.get("key"), *v = q.get("value");
        std::string err;
        if (!kj || !kj->is(J::STR) || !v) {
            ok = false;
            r.o["error"] = sess::str("device_set: a key and a value");
        } else if (!h->device_set(kj->s, *v, err)) {
            ok = false;
            r.o["error"] = sess::str(err);
        }
        r.o["setup"] = setup_of(h);
    } else if (call == "global_set") {
        const int i = (int)arg_i(q, "i", -1);
        if (i < 0 || i >= nv_host_global_count()) {
            ok = false;
            r.o["error"] = sess::str("no global " + std::to_string(i));
        } else {
            nv_host_set_global(h, i, arg_d(q, "v", 0.0));
        }
    } else if (call == "amp") {                // (the AMP card: a part's valve, its Leslie's speed; its cabinet in the parts push)
        if (w && q.get("open"))             // (open: pushed whenever it changes -- nv_ui_poll)
            w->amp = arg_i(q, "open", 1) != 0, w->amp_sent.clear();
        r.o["amp"] = amp_of(h, row);
    } else if (call == "stops") {
        if (w && q.get("all"))              // (the whole jamb, or the part's keyboard: the card's ALL)
            w->stops_all = arg_i(q, "all", 0) != 0, w->stops_sent.clear();
        r.o["stops"] = stops_of(h, row, w && w->stops_all);
        r.o["organs"] = organs_of(h);
    } else if (call == "stops_set") {          // the whole registration: drawn[rank] 1
        const J *d = q.get("drawn");
        if (!d || !d->is(J::ARR)) {
            ok = false;
            r.o["error"] = sess::str("no drawn list");
        } else {
            std::vector<char> want;
            for (const J &x : d->a)
                want.push_back(x.i(0) != 0);
            nv_host_part_set_drawn(h, row, want.data(), (int)want.size());
        }
    } else if (call == "organ_layers_check") { // THE LAYERS' CHECK (builder_check): [{ok, what}]
        r.o["checks"] = h->lib_selftest();
    } else if (call == "organs") {             // THE PLAYER's OWN ORGANS (organs.json): id, name, frame, pick
        h->uorgs_load();
        J a = sess::arr();
        std::lock_guard<std::mutex> lk(h->uorg_mu);
        for (size_t j = 0; j < h->uorgs.size(); j++) {
            const auto &u = *h->uorgs[j];
            if (u.gone || u.hidden)
                continue;
            J o = sess::obj(), fr = sess::arr();
            o.o["id"] = sess::str(u.id);
            o.o["name"] = sess::str(u.name);
            fr.a.push_back(sess::integer(u.fp));
            fr.a.push_back(sess::integer(u.fv));
            o.o["frame"] = fr;
            o.o["slot"] = sess::integer(u.slot);
            o.o["bank"] = sess::integer(u.slot >= 0 ? nv_host::USER_BANK0 + u.slot : -1);
            o.o["built"] = sess::boolean(u.og != nullptr);
            if (u.og)
                o.o["pick"] = sess::integer(nv_host::UORG_PICK + (long)j);
            o.o["stops"] = sess::integer((long)u.st.names.size());
            a.a.push_back(o);
        }
        r.o["organs"] = a;
    } else if (call == "organ_get") {          // one's description, as saved
        const J *id = q.get("id");
        const nv_host::UOrgan *u = id && id->is(J::STR) ? h->uorg_by_id(id->s) : nullptr;
        if (!u) {
            ok = false;
            r.o["error"] = sess::str("no such organ");
        } else {
            J de;
            sess::parse(u->desc, de);
            r.o["id"] = sess::str(u->id);
            r.o["name"] = sess::str(u->name);
            J fr = sess::arr();
            fr.a.push_back(sess::integer(u->fp));
            fr.a.push_back(sess::integer(u->fv));
            r.o["frame"] = fr;
            r.o["desc"] = de;
        }
    } else if (call == "organ_save") {         // {id? (none: a new one), name, frame [program, variation], desc}
        const J *id = q.get("id"), *nm = q.get("name"), *fr = q.get("frame"), *de = q.get("desc");
        int fp = 19, fv = 0;
        if (fr && fr->is(J::ARR) && fr->a.size() == 2) {
            fp = fr->a[0].i(19);
            fv = fr->a[1].i(0);
        }
        std::string err, got;
        if (!de || !de->is(J::OBJ)) {
            ok = false;
            r.o["error"] = sess::str("no description");
        } else if (!h->uorg_save(id && id->is(J::STR) ? id->s : "", nm && nm->is(J::STR) ? nm->s : "", fp, fv,
                                 sess::dump(*de), err, got)) {
            ok = false;
            r.o["error"] = sess::str(err.empty() ? "not saved" : err);
        } else {
            r.o["id"] = sess::str(got);
            r.o["pick"] = sess::integer(h->uorg_pick(got));
        }
    } else if (call == "organ_delete") {
        const J *id = q.get("id");
        if (!id || !id->is(J::STR) || !h->uorg_delete(id->s)) {
            ok = false;
            r.o["error"] = sess::str("no such organ");
        } else {                                // (the builder's draft of it: unsaved now, still played)
            std::lock_guard<std::mutex> lk(h->draft_mu);
            if (h->draft.on && h->draft.id == id->s) {
                h->draft.id.clear();
                h->draft.saved.clear();
                h->draft.dirty = true;
            }
        }
    } else if (call == "builder_close") {      // the card shut: the open organ's bank build made again (saved as it went)
        h->b_keep();
        r.o["draft"] = h->b_state();
    } else if (call == "builder_open") {       // THE BUILDER CARD on the row: the part's organ (one of mine: open), never changed
        h->b_keep();
        std::string err;
        if (!h->b_open((size_t)row, err)) {
            ok = false;
            r.o["error"] = sess::str(err.empty() ? "not opened" : err);
        }
        r.o["draft"] = h->b_state();
    } else if (call == "draft") {              // the open organ (its divisions, stops, room) and the job
        r.o["draft"] = h->b_state();
    } else if (call == "layers") {             // every pipe, rank and division: the built-in organs' and mine
        r.o["layers"] = h->b_lists();
    } else if (call == "layer_get") {          // {id}: one pipe, rank or division (its construction)
        const J *id = q.get("id");
        J x = id && id->is(J::STR) ? h->b_get(id->s) : J();
        if (x.is(J::NUL)) {
            ok = false;
            r.o["error"] = sess::str("no such pipe, rank or division");
        } else
            r.o["layer"] = x;
    } else if (builder_call(h, call, q, row, r)) {     // (the builder's changes: builder_call)
        ok = !r.get("error");
    } else if (call == "draft_save") {         // {name?}: written as one of mine (organs.json)
        const J *nm = q.get("name");
        std::string err;
        if (!h->draft_save(nm && nm->is(J::STR) ? nm->s : "", err)) {
            ok = false;
            r.o["error"] = sess::str(err.empty() ? "not saved" : err);
        } else
            r.o["draft"] = h->draft_state(false);
    } else if (call == "draft_revert") {       // every rank back to as opened
        h->draft_revert();
        r.o["draft"] = h->draft_state(true);
    } else if (call == "draft_close") {
        h->draft_close();
        std::lock_guard<std::mutex> lk(h->draft_mu);
        h->draft.on = false;
    } else if (call == "piano") {              // the card opened (or shut: open false)
        if (w) {
            w->piano = arg_i(q, "open", 1) != 0;
            w->piano_sent.clear();
        }
        r.o["piano"] = piano_of(h, row, w ? w->learning : 0);
    } else if (call == "voicing" || call == "voicing_set" || call == "voicing_forget") {
        // THE VOICE CARD (a piano's knobs): voicing opens it (open 0 shuts it)
        // and reads the part's; voicing_set turns knob k to v (its units);
        // voicing_forget puts k back to the voice's (-1 every one)
        if (call == "voicing" && w)
            w->voicing = arg_i(q, "open", 1) != 0;
        const J *many = q.get("set");      // (several at once, one rebuild: [[k, v], ...] -- a chip's)
        if (call == "voicing_set" && many && many->is(J::ARR)) {
            std::vector<int> kk;
            std::vector<double> vv;
            for (const J &e : many->a)
                if (e.is(J::ARR) && e.a.size() == 2) {
                    kk.push_back((int)e.a[0].d(-1));
                    vv.push_back(e.a[1].d(0.0));
                }
            nv_host_set_voicing_many(h, row, kk.data(), vv.data(), (int)kk.size());
        } else if (call == "voicing_set")
            nv_host_set_voicing(h, row, (int)arg_i(q, "k", -1), arg_d(q, "v", 0.0));
        else if (call == "voicing_forget")
            nv_host_forget_voicing(h, row, (int)arg_i(q, "k", -1));
        if (w)
            w->voicing_sent.clear();
        r.o["voicing"] = voicing_of(h, row);
    } else if (call == "pedal_set") {          // the part's sustain (64), sostenuto (66), soft (67)
        const int cc = (int)arg_i(q, "cc", -1);
        int n = nv_host_parts(h, nullptr, 0);
        std::vector<nv_host_partinfo> ps((size_t)std::max(0, n));
        n = nv_host_parts(h, ps.data(), n);
        if (row < 0 || row >= n || (cc != 64 && cc != 66 && cc != 67)) {
            ok = false;
            r.o["error"] = sess::str("no part " + std::to_string(row) + " or cc " + std::to_string(cc));
        } else {
            nv_host_chan_cc_send(h, ps[(size_t)row].channel, cc, (int)arg_i(q, "v", 0));
        }
    } else if (call == "pedal_key_learn") {    // the next key pressed becomes the sustain pedal
        const int on = (int)arg_i(q, "on", 1);
        nv_host_learn_key(h, on);
        if (w)
            w->learning = on;
    } else if (call == "pedal_key_remove") {
        const int i = (int)arg_i(q, "i", -1);
        const int nr = nv_host_routes(h, nullptr, 0);
        std::vector<int> rs((size_t)std::max(0, nr) * 7);
        nv_host_routes(h, rs.data(), nr);
        if (i < 0 || i >= nr || rs[(size_t)i * 7] != 3 || rs[(size_t)i * 7 + 2] != 64) {
            ok = false;
            r.o["error"] = sess::str("no pedal key " + std::to_string(i));
        } else {
            nv_host_route_remove(h, i);
        }
        if (w)
            w->piano_sent.clear();
    } else if (call == "seq" || call == "seq_set" || call == "seq_run") {
        // THE SEQUENCER (eucseq.h): seq opens the card (open 0 shuts it) and reads the state;
        // seq_set changes one field -- lane -1 the whole's (bpm, spb, swing), else the lane's
        // (key, steps, hits, rot, vel, accent, mute, nudge, drift), or "sync" (lane -1: every lane
        // back on the beat); seq_run starts it (on 1, on channel ch)
        // or stops it (on 0). Each answers with the state, as the push sends it.
        if (call == "seq" && w) {
            w->seq = arg_i(q, "open", 1) != 0;
            w->seq_sent.clear();
        }
        if (call == "seq_set") {
            const int ln = (int)arg_i(q, "lane", -1);
            const std::string f = arg_s(q, "f");
            const double v = arg_d(q, "v", 0.0);
            bool known = true;
            {
                std::lock_guard<std::mutex> lk(h->seq_mu);
                nv::Seq &S = h->seq_state;
                if (ln < 0) {
                    if (f == "bpm")
                        S.bpm = std::max(20.0, std::min(300.0, v));
                    else if (f == "spb")
                        S.spb = (int)v;
                    else if (f == "swing")
                        S.swing = v;
                    else if (f == "sync")       // (every lane back on the beat)
                        S.sync++;
                    else
                        known = false;
                } else if (ln < nv::SEQ_LANES) {
                    nv::SeqLane &L = S.lane[ln];
                    int *x = f == "key" ? &L.key : f == "steps" ? &L.steps : f == "hits" ? &L.hits : f == "rot" ? &L.rot
                           : f == "vel" ? &L.vel : f == "accent" ? &L.accent : f == "mute" ? &L.mute
                           : f == "nudge" ? &L.nudge : f == "drift" ? &L.drift : nullptr;
                    if (x)
                        *x = (int)std::lround(v);
                    else
                        known = false;
                } else
                    known = false;
            }
            if (!known) {
                ok = false;
                r.o["error"] = sess::str("seq_set: no lane " + std::to_string(ln) + " field '" + f + "'");
            } else {
                h->seq_apply();
                if (f == "bpm" && nv_host_global(h, NV_G_METRONOME) > 0.0)   // (one tempo: the metronome's too)
                    nv_host_set_global(h, NV_G_METRONOME, h->seq_state.bpm);
            }
        }
        if (call == "seq_run") {
            {
                std::lock_guard<std::mutex> lk(h->seq_mu);
                h->seq_state.on = arg_i(q, "on", 0) != 0;
                if (q.get("ch"))
                    h->seq_state.ch = std::max(0, std::min(15, (int)arg_i(q, "ch", 9)));
            }
            h->seq_apply();
        }
        {
            std::lock_guard<std::mutex> lk(h->seq_mu);
            r.o["seq"] = nv::seq_json(h->seq_state);
        }
        r.o["seq_pos"] = sess::integer(nv_part_seq_pos(h->part));
        long lp[nv::SEQ_LANES];
        nv_part_seq_lane_pos(h->part, lp);
        J la = sess::arr();
        for (long v : lp)
            la.a.push_back(sess::integer(v));
        r.o["seq_lpos"] = la;
    } else if (call == "seq_export") {
        // THE PATTERN AS A MIDI FILE (eucseq.h's seq_midi): bars of beats, into the Files
        // card's folder's Sequences (made if missing) -- the kit's program on the channel,
        // a user set's settings before it; the file's path and name back
        const int bars = (int)arg_i(q, "bars", 4), beats = (int)arg_i(q, "beats", 4);
        nv::Seq S;
        {
            std::lock_guard<std::mutex> lk(h->seq_mu);
            S = h->seq_state;
        }
        int program = -1;
        {
            int n = nv_host_parts(h, nullptr, 0);
            std::vector<nv_host_partinfo> ps((size_t)std::max(0, n));
            n = nv_host_parts(h, ps.data(), n);
            for (int i = 0; i < n && program < 0; i++)         // (the drum part on the channel it plays)
                if (ps[(size_t)i].drums && (ps[(size_t)i].channel == S.ch || (ps[(size_t)i].channel < 0 && S.ch == 9)))
                    program = ps[(size_t)i].program;
        }
        std::vector<std::vector<uint8_t>> exs;
        if (program == 64 || program == 65) {                   // (a user set: its keys' settings, as a sequencer sends them)
            panel::Host::USets u;
            if (h->udrum_read(u))
                for (const auto &kv : u)
                    if (kv.first.first == program - 64)
                        for (const auto &cv : kv.second) {
                            const uint8_t a1 = (uint8_t)((kv.first.first << 4) | (cv.first & 15)), key = (uint8_t)kv.first.second,
                                          v = (uint8_t)(cv.second & 127);
                            const uint8_t cs = (uint8_t)((128 - (0x21 + a1 + key + v) % 128) % 128);
                            exs.push_back({0x41, 0x10, 0x42, 0x12, 0x21, a1, key, v, cs});
                        }
        }
        const std::string dir = fileplay::music_root() + "/Sequences";
        mkdir(dir.c_str(), 0755);
        char nm[128];
        {
            const time_t now = time(nullptr);
            struct tm tmv;
            localtime_r(&now, &tmv);
            char ts[32];
            strftime(ts, sizeof ts, "%Y%m%d-%H%M%S", &tmv);
            snprintf(nm, sizeof nm, "seq-%dbpm-%dx%d-%s.mid", (int)std::lround(S.bpm), std::max(1, bars), std::max(1, beats), ts);
        }
        const std::string path = dir + "/" + nm;
        const std::vector<uint8_t> f = nv::seq_midi(S, bars, beats, program, exs, std::string("Clavitone SEQ ") + nm);
        FILE *fp = fopen(path.c_str(), "wb");
        if (!fp || fwrite(f.data(), 1, f.size(), fp) != f.size()) {
            ok = false;
            r.o["error"] = sess::str("could not write " + path);
        } else {
            r.o["path"] = sess::str(path);
            r.o["name"] = sess::str(nm);
            r.o["bytes"] = sess::integer((long)f.size());
        }
        if (fp)
            fclose(fp);
    } else if (call == "drums") {              // the card opened (or shut: open false); sets: 1 for the user sets' sources
        if (w) {
            w->drums = arg_i(q, "open", 1) != 0;
            w->drums_sent.clear();
        }
        r.o["drums"] = drums_of(h, row, arg_i(q, "sets", 0) != 0);
    } else if (call == "drum_hit") {           // a pad: key, v (0 its release) on the part's channel
        int n = nv_host_parts(h, nullptr, 0);
        std::vector<nv_host_partinfo> ps((size_t)std::max(0, n));
        n = nv_host_parts(h, ps.data(), n);
        const int key = (int)arg_i(q, "key", -1), v = std::max(0, std::min(127, (int)arg_i(q, "v", 0)));
        if (row < 0 || row >= n || key < 0 || key > 127) {
            ok = false;
            r.o["error"] = sess::str("no part " + std::to_string(row) + " or key " + std::to_string(key));
        } else {
            // (a part on ALL CH hears every channel: a pad's note goes on 10, the drums'; the Keys card's --
            //  "free" -- on a channel no other part listens on, so the part alone plays it, not the kit on 10)
            int ch = ps[(size_t)row].channel < 0 ? 9 : ps[(size_t)row].channel;
            if (ps[(size_t)row].channel < 0 && arg_i(q, "free", 0)) {
                ch = 0;
                for (int c = 0; c < 16; c++) {
                    bool taken = c == 9;
                    for (int i = 0; i < n && !taken; i++)
                        taken = i != row && ps[(size_t)i].channel == c;
                    if (!taken) {
                        ch = c;
                        break;
                    }
                }
            }
            const uint8_t m[3] = {(uint8_t)((v ? 0x90 : 0x80) | ch), (uint8_t)key, (uint8_t)(v ? v : 64)};
            nv_host_midi(h, m, 3);
        }
    } else if (call == "key_ctl") {            // the Keys card's finger drawn along: kind "bend" (semis, of the bend
                                               //  range: global 3) or "press" (v 0-127, the channel's aftertouch),
                                               //  on the channel drum_hit "free" plays the part's notes on
        int n = nv_host_parts(h, nullptr, 0);
        std::vector<nv_host_partinfo> ps((size_t)std::max(0, n));
        n = nv_host_parts(h, ps.data(), n);
        const std::string kind = arg_s(q, "kind");
        if (row < 0 || row >= n || (kind != "bend" && kind != "press")) {
            ok = false;
            r.o["error"] = sess::str("key_ctl: no part " + std::to_string(row) + " or kind " + kind);
        } else {
            int ch = ps[(size_t)row].channel;
            if (ch < 0) {                       // (ALL CH: the channel no other part listens on, as drum_hit's "free")
                ch = 0;
                for (int c = 0; c < 16; c++) {
                    bool taken = c == 9;
                    for (int i = 0; i < n && !taken; i++)
                        taken = i != row && ps[(size_t)i].channel == c;
                    if (!taken) {
                        ch = c;
                        break;
                    }
                }
            }
            if (kind == "bend") {
                const double range = std::max(0.01, nv_host_global(h, 3));
                const double semis = q.get("semis") && q.get("semis")->is(J::NUM) ? q.get("semis")->d() : 0.0;
                const int b = std::max(-8192, std::min(8191, (int)std::lround(semis / range * 8192))) + 8192;
                const uint8_t m[3] = {(uint8_t)(0xE0 | ch), (uint8_t)(b & 0x7F), (uint8_t)(b >> 7)};
                nv_host_midi(h, m, 3);
            } else {
                const int v = std::max(0, std::min(127, (int)arg_i(q, "v", 0)));
                const uint8_t m[2] = {(uint8_t)(0xD0 | ch), (uint8_t)v};
                nv_host_midi(h, m, 2);
            }
        }
    } else if (call == "udrum_set") {          // a user set's key: code (GS 21's: 0x0B its source set, 0x0C its key...), v
        const int set = (int)arg_i(q, "set", -1), key = (int)arg_i(q, "key", -1), code = (int)arg_i(q, "code", -1);
        if ((set != 0 && set != 1) || key < 0 || key > 127 || code < 0 || code > 15) {
            ok = false;
            r.o["error"] = sess::str("no user set key");
        } else {
            nv_host_udrum_send(h, set, key, code, (int)arg_i(q, "v", 0));
        }
        if (w)
            w->drums_sent.clear();
    } else if (call == "effects") {            // the card opened (or shut: open false); tables: 1 for the EFX's types
        if (w) {
            w->effects = arg_i(q, "open", 1) != 0;
            w->effects_sent.clear();
        }
        r.o["effects"] = effects_of(h);
        if (arg_i(q, "tables", 0))
            r.o["tables"] = efx_tables(h);
    } else if (call == "efx_send") {           // kind t (a msb, b lsb), p (a = b), s (address a = b), c (channel a on: b)
        const J *k = q.get("kind");
        const std::string kind = k && k->is(J::STR) ? k->s : "";
        if (kind.size() != 1 || std::string("tpsc").find(kind[0]) == std::string::npos) {
            ok = false;
            r.o["error"] = sess::str("no kind '" + kind + "'");
        } else {
            nv_host_efx_send(h, kind[0], (int)arg_i(q, "a", 0), (int)arg_i(q, "b", 0));
        }
        if (w)
            w->effects_sent.clear();
    } else if (call == "sysfx_send") {         // 40 hi lo v (hi 1 the reverb, chorus and delay; 2 the EQ)
        const int hi = (int)arg_i(q, "hi", -1), lo = (int)arg_i(q, "lo", -1);
        if ((hi != 1 && hi != 2) || lo < 0 || lo > 127) {
            ok = false;
            r.o["error"] = sess::str("no system effect address");
        } else {
            nv_host_sysfx_send(h, hi, lo, (int)arg_i(q, "v", 0));
        }
        if (w)
            w->effects_sent.clear();
    } else if (call == "channels") {           // the card opened (or shut: open false): each channel's state, the names
        if (w) {
            w->channels = arg_i(q, "open", 1) != 0;
            w->channels_sent.clear();
        }
        r.o["chans"] = channels_of(h, true);
    } else if (call == "matrix") {             // the card opened (or shut: open false); tables: 1 for the printed depths
        if (w) {
            w->matrix = arg_i(q, "open", 1) != 0;
            w->matrix_sent.clear();
            if (!w->matrix)
                w->cmx_learn = 0;
        }
        r.o["matrix"] = cmx_of(h, row, w ? w->cmx_learn : 0);
        if (arg_i(q, "tables", 0))
            r.o["tables"] = cmx_tables();
    } else if (call == "cmx_set" || call == "cmx_assign" || call == "cmx_learn") {
        const int ch = part_channel(h, row);
        if (ch < -1) {
            ok = false;
            r.o["error"] = sess::str("no part " + std::to_string(row));
        } else if (call == "cmx_set") {        // src 0-5, dest 0-10, raw (a GS byte)
            const int src = (int)arg_i(q, "src", -1), dest = (int)arg_i(q, "dest", -1);
            if (src < 0 || src > 5 || dest < 0 || dest > 10) {
                ok = false;
                r.o["error"] = sess::str("no cell");
            } else {
                nv_host_cmx_cell(h, ch, src, dest, (int)arg_i(q, "raw", 0));
            }
        } else if (call == "cmx_assign") {     // which 4 (CC1) or 5 (CC2) is cc 0-95
            const int which = (int)arg_i(q, "which", 0), cc = (int)arg_i(q, "cc", -1);
            if ((which != 4 && which != 5) || cc < 0 || cc > 95) {
                ok = false;
                r.o["error"] = sess::str("no assignable controller");
            } else {
                nv_host_cmx_assign(h, ch, which, cc);
            }
        } else if (w) {                        // which 4 or 5 learnt (0 stops)
            const int which = (int)arg_i(q, "which", 0);
            w->cmx_learn = which == 4 || which == 5 ? which : 0;
            w->cmx_learn_t = nv_host_now_ns();
        }
        if (w)
            w->matrix_sent.clear();
    } else if (call == "tuning") {             // the card opened (or shut: open false); lists: 1 for the tuners and ragas
        if (w) {
            w->tuning = arg_i(q, "open", 1) != 0;
            w->tuning_sent.clear();
            if (q.get("row"))
                w->tuning_row = arg_i(q, "row", -1);
        }
        r.o["tuning"] = tuning_of(h, arg_i(q, "lists", 0) != 0, w ? w->tuning_row : arg_i(q, "row", -1));
    } else if (call == "tuner_set" || call == "eastern_set") {     // name (a tuner) / spec ("" off)
        const J *v = q.get(call == "tuner_set" ? "name" : "spec");
        const std::string t = v && v->is(J::STR) ? v->s : "";
        if (call == "tuner_set" && t.empty()) {
            ok = false;
            r.o["error"] = sess::str("no tuner");
        } else if (call == "tuner_set") {
            nv_host_set_tuner(h, t.c_str());
        } else {
            nv_host_set_eastern(h, t.c_str());
        }
        if (w)
            w->tuning_sent.clear();
        r.o["tuning"] = tuning_of(h, false, w ? w->tuning_row : -1);
    } else if (call == "part_tuner_set") {     // row, name: a part's own tuning ("" its voice's, "rig" the rig's)
        const J *v = q.get("name");
        const int row = arg_i(q, "row", -1);
        nv_host_set_part_tuner(h, row, v && v->is(J::STR) ? v->s.c_str() : "");
        if (w) {
            w->tuning_row = row;
            w->tuning_sent.clear();
        }
        r.o["tuning"] = tuning_of(h, false, row);
    } else if (call == "pitch_set") {          // hz: concert pitch, A4 for every tuning (0: each its own)
        nv_host_set_pitch(h, arg_d(q, "hz", 0.0));
        if (w)
            w->tuning_sent.clear();
        r.o["tuning"] = tuning_of(h, false, w ? w->tuning_row : -1);
    } else if (call == "natural_set") {        // on: natural tunings (every voice its own) or all in the rig's
        nv_host_set_natural(h, arg_i(q, "on", 1));
        if (w)
            w->tuning_sent.clear();
        r.o["tuning"] = tuning_of(h, false, w ? w->tuning_row : -1);
    } else if (call == "control") {            // the card opened (or shut: open false); kinds: 1 for the controls one may add
        if (w) {
            w->control = arg_i(q, "open", 1) != 0;
            w->control_sent.clear();
        }
        const int none[2] = {0, -1};
        r.o["control"] = control_of(h, arg_i(q, "kinds", 0) != 0, w ? w->learnt : none);
    } else if (call == "control_add") {        // key, channel (-1 every one)
        const int i = nv_host_control_add(h, (int)arg_i(q, "key", 0), (int)arg_i(q, "channel", -1));
        if (i < 0) {
            ok = false;
            r.o["error"] = sess::str("no such control");
        }
        r.o["i"] = sess::integer(i);
        if (w)
            w->control_sent.clear();
    } else if (call == "control_remove") {
        nv_host_control_remove(h, (int)arg_i(q, "i", -1));
        if (w)
            w->control_sent.clear();
    } else if (call == "control_set") {        // i, v (a bend -8192..8191, the rest 0-127): sent past the routes
        nv_host_control_set(h, (int)arg_i(q, "i", -1), (int)arg_i(q, "v", 0));
    } else if (call == "route_add") {          // r: nv_rt_add's seven
        const J *a = q.get("r");
        if (!a || !a->is(J::ARR) || a->a.size() != 7) {
            ok = false;
            r.o["error"] = sess::str("a route is seven numbers");
        } else {
            int r7[7];
            for (int k = 0; k < 7; k++)
                r7[k] = (int)a->a[(size_t)k].i(0);
            nv_host_route_add(h, r7);
        }
        if (w)
            w->control_sent.clear();
    } else if (call == "route_remove") {
        nv_host_route_remove(h, (int)arg_i(q, "i", -1));
        if (w)
            w->control_sent.clear();
    } else if (call == "route_learn") {        // kind 1 the next key pressed, 2 the next controller moved; 0 stops
        const int kind = (int)arg_i(q, "kind", 0);
        if (w) {
            w->route_learn = kind == 1 || kind == 2 ? kind : 0;
            w->route_learn_t = nv_host_now_ns();
            w->learnt[0] = 0;
            w->learnt[1] = -1;
            w->control_sent.clear();
        }
        nv_host_learn_key(h, kind == 1 ? 1 : 0);
    } else if (call == "scenes") {             // the card opened (or shut: open false)
        if (w) {
            w->scenes = arg_i(q, "open", 1) != 0;
            w->scenes_sent.clear();
        }
        r.o["scenes"] = scenes_of(h);
    } else if (call == "preset_save" || call == "preset_load" || call == "preset_delete" || call == "preset_midi"
               || call == "scene_save"
               || call == "scene_recall" || call == "scene_delete") {     // name
        const J *nm = q.get("name");
        const std::string name = nm && nm->is(J::STR) ? nm->s : "";
        char msg[256] = {};
        int rc = -1;
        if (name.empty() || h->session_path.empty()) {
            snprintf(msg, sizeof msg, "%s", name.empty() ? "no name" : "no session: nothing is kept");
        } else if (call == "preset_save") {
            rc = nv_host_preset_save(h, name.c_str(), msg, sizeof msg);
        } else if (call == "preset_load") {
            // FROM A TRACK's PANEL (a host's tracks on this engine): the preset's parts are the
            // tracks' by their channels, those on every channel this track's; a track it has no
            // part for keeps its own, as they are -- one setup made of both, applied whole
            const int uch = w ? w->unit_ch : -1;
            J all_;
            const J *pj = uch >= 0 && nv_ui_units && h->presets_read(all_) ? all_.get(name.c_str()) : nullptr;
            const J *pp = pj && pj->is(J::OBJ) ? pj->get("parts") : nullptr;
            if (pp && pp->is(J::ARR) && !pp->a.empty()) {
                J setup = *pj;
                J &parts = setup.o["parts"];
                int has = 0;
                for (J &e : parts.a) {
                    if (!e.is(J::OBJ))
                        continue;
                    const J *c = e.get("channel");
                    if (!c || !c->is(J::NUM) || c->i() < 0)
                        e.o["channel"] = sess::integer(uch);
                    has |= 1 << ((int)e.o["channel"].i() & 15);
                }
                const int units = nv_ui_units();
                for (int p = 0; p < 16; p++) {
                    if (!(units >> p & 1) || (has >> p & 1))
                        continue;
                    const int n = nv_host_unit_state(h, p, nullptr, 0);
                    std::string t((size_t)std::max(0, n) + 1, '\0');
                    J u;
                    if (n > 0)
                        nv_host_unit_state(h, p, &t[0], n + 1);
                    t.resize((size_t)std::max(0, n));
                    const J *up = n > 0 && sess::parse(t, u) ? u.get("parts") : nullptr;
                    bool any = false;
                    for (size_t i = 0; up && up->is(J::ARR) && i < up->a.size(); i++) {
                        J e = up->a[i];
                        if (!e.is(J::OBJ))
                            continue;
                        e.o["channel"] = sess::integer(p);
                        parts.a.push_back(e);
                        any = true;
                    }
                    if (!any) {                 // (nothing read of it: a piano, as when it came)
                        J e = sess::obj();
                        e.o["program"] = sess::integer(0);
                        e.o["channel"] = sess::integer(p);
                        parts.a.push_back(e);
                    }
                }
                h->apply_setup(setup, false);
                if (nv_ui_rig_first)
                    nv_ui_rig_first((int)parts.a[0].o["channel"].i() & 15);
                snprintf(msg, sizeof msg, "loading '%s'", name.c_str());
                rc = 0;
            } else
                rc = nv_host_preset_load(h, name.c_str(), msg, sizeof msg);
        } else if (call == "preset_midi") {
            // ITS SETUP MEASURE (live.preset_midi) in the music folder's
            // setups/, where the Files card finds it: NAME.mid, the name's
            // letters, digits, spaces and - _ . kept
            std::string fn;
            for (unsigned char c : name)
                fn += isalnum(c) || c == ' ' || c == '-' || c == '_' || c == '.' ? (char)c : '_';
            const std::string dir = fileplay::music_root() + "/setups";
            mkdir(dir.c_str(), 0755);
            rc = nv_preset_midi_file(h, h->presets_path().c_str(), name.c_str(), (dir + "/" + fn + ".mid").c_str());
            snprintf(msg, sizeof msg, rc ? "could not write setups/%s.mid" : "written: setups/%s.mid, on the Files card",
                     fn.c_str());
        } else if (call == "scene_save") {
            rc = nv_host_scene_save(h, name.c_str(), msg, sizeof msg);
        } else if (call == "scene_recall") {
            rc = nv_host_scene_recall(h, name.c_str(), msg, sizeof msg);
        } else {
            const bool pre = call == "preset_delete";
            std::set<std::string> dflt, mine;
            sess::J all_;
            if (pre)
                h->presets_read(all_, &dflt, &mine);
            if (pre && dflt.count(name) && !mine.count(name)) {     // (a shipped one: it stays)
                rc = -1;
                snprintf(msg, sizeof msg, "'%s' is one of the defaults: it stays", name.c_str());
            } else {
                rc = forget_named(pre ? h->presets_path() : h->scenes_path(), name) ? 0 : -1;
                snprintf(msg, sizeof msg, rc ? "could not take '%s' out"
                                         : pre && dflt.count(name) ? "'%s': yours taken out, the default back"
                                                                   : "'%s' taken out", name.c_str());
            }
        }
        ok = rc == 0;
        r.o["msg"] = sess::str(msg);
        if (w)
            w->scenes_sent.clear();
        r.o["scenes"] = scenes_of(h);
    } else if (call == "gs_reset") {
        nv_host_gs_reset(h);
    } else if (call == "setup") {              // the card opened (or shut: open false)
        if (w) {
            w->setup = arg_i(q, "open", 1) != 0;
            w->setup_sent.clear();
        }
        r.o["setup"] = setup_of(h);
    } else if (call == "input_set") {          // path, on: a MIDI input read or not (several at once, merged)
        const J *pj = q.get("path");
        const std::string path = pj && pj->is(J::STR) ? pj->s : "";
        const bool on = arg_i(q, "on", 1) != 0;
        std::vector<std::pair<std::string, std::string>> want;
        {
            std::lock_guard<std::mutex> lk(h->ins.mu);
            want = h->ins.want;
        }
        auto it = std::find_if(want.begin(), want.end(), [&](const std::pair<std::string, std::string> &x) { return x.first == path; });
        if (!on && it != want.end()) {
            want.erase(it);
            h->ins.set(want);
        } else if (on && it == want.end()) {
            for (const auto &d : midi_devices())
                if (d.first == path) {
                    want.push_back(d);
                    h->ins.set(want);
                    break;
                }
        }
        if (w)
            w->setup_sent.clear();
    } else if (call == "messenger_set") {      // reads, pre107: 0/1 (either)
        if (q.get("reads"))
            nv_host_set_messenger_reads(h, (int)arg_i(q, "reads", 0));
        if (q.get("pre107"))
            nv_host_set_messenger_pre107(h, (int)arg_i(q, "pre107", 0));
        if (w)
            w->setup_sent.clear();
    } else if (call == "files") {              // the card opened (or shut); dir: a folder listed
        if (w) {
            w->files = arg_i(q, "open", 1) != 0;
            w->files_sent.clear();
        }
        const J *dj = q.get("dir");
        if (dj && dj->is(J::STR))
            r.o["list"] = fileplay::list_dir(dj->s);
        r.o["files"] = files_state();
    } else if (call == "file_info") {          // path: its length, channels, the mode it asks for
        const J *pj = q.get("path");
        const J *mj = q.get("mode");
        fileplay::Info I = fileplay::inspect(pj && pj->is(J::STR) ? pj->s : "", mj && mj->is(J::STR) ? mj->s : "");
        J o = sess::obj(), ch = sess::arr();
        o.o["ok"] = sess::boolean(I.ok);
        o.o["err"] = sess::str(I.err);
        o.o["total"] = sess::real(I.total);
        for (int c : I.chans)
            ch.a.push_back(sess::integer(c));
        o.o["channels"] = ch;
        o.o["programs"] = sess::integer(I.programs);
        o.o["detected"] = sess::str(I.detected);
        o.o["why"] = sess::str(I.why);
        J fd = sess::arr();
        for (const auto &f : I.findings)
            fd.a.push_back(sess::str(f));
        o.o["findings"] = fd;
        o.o["muxed"] = sess::boolean(I.muxed);
        o.o["suggest"] = sess::str(I.suggest);
        o.o["suggest_why"] = sess::str(I.suggest_why);
        J rp = sess::arr();
        for (const auto &l : I.report)
            rp.a.push_back(sess::str(l));
        o.o["report"] = rp;
        r.o["info"] = o;
    } else if (call == "file_delete") {        // path: a MIDI or audio file in the app's own folders, deleted
        // (only there -- the Music root, the renders' folder, their subfolders -- by
        //  the real path, so no link or ../ reaches outside; only a file the card lists)
        const J *pj = q.get("path");
        const std::string p = pj && pj->is(J::STR) ? pj->s : "";
        std::string why;
        char rp[PATH_MAX];
        if (p.empty() || !realpath(p.c_str(), rp))
            why = N_("no such file");
        else {
            const std::string real = rp;
            auto under = [&](const std::string &root) {
                char rr[PATH_MAX];
                if (root.empty() || !realpath(root.c_str(), rr))
                    return false;
                const std::string r = rr;
                return real.size() > r.size() + 1 && real.compare(0, r.size(), r) == 0 && real[r.size()] == '/';
            };
            std::string low = real;
            for (char &c : low)
                c = (char)tolower((unsigned char)c);
            auto ends = [&](const char *x) { const size_t k = strlen(x); return low.size() > k && low.compare(low.size() - k, k, x) == 0; };
            const bool kind = ends(".mid") || ends(".midi") || ends(".kar") || ends(".smf") || ends(".rmi") || ends(".wav")
                              || ends(".mp3") || ends(".flac");
            struct stat st;
            if (!kind)
                why = N_("not a MIDI or audio file");
            else if (!under(fileplay::music_root()) && !under(g_renders_dir))
                why = N_("not in the app's own folders");
            else if (stat(real.c_str(), &st) != 0 || !S_ISREG(st.st_mode))
                why = N_("not a file");
            else if (unlink(real.c_str()) != 0)
                why = strerror(errno);
            else
                fprintf(stderr, "nvlive: deleted %s\n", real.c_str());
        }
        r.o["ok"] = sess::boolean(why.empty());
        if (!why.empty())
            r.o["error"] = sess::str(why);
        const J *dj = q.get("dir");
        if (dj && dj->is(J::STR))
            r.o["list"] = fileplay::list_dir(dj->s);
        r.o["files"] = files_state();
    } else if (call == "file_opts") {          // mt32_vel: the MT-32's velocity on (1) or off (0)
        if (q.get("mt32_vel"))
            fileplay::mt32_vel = arg_i(q, "mt32_vel", 1) != 0;
        r.o["files"] = files_state();
    } else if (call == "input_bytes") {        // bytes: MIDI as if from an input device (through the module mode; tests)
        static MidiParse in_parse;
        static std::mutex in_mu;
        const J *bj = q.get("bytes");
        std::vector<uint8_t> b;
        if (bj && bj->is(J::ARR))
            for (const J &v : bj->a)
                if (v.is(J::NUM))
                    b.push_back((uint8_t)((int)v.d() & 255));
        std::lock_guard<std::mutex> lk(in_mu);
        in_parse.feed(b.data(), (long)b.size(), [&](Midi &&m) { h->input(std::move(m)); });
    } else if (call == "module") {             // mode: the MIDI input read as that module ("off": the player's parts)
        const J *mj = q.get("mode");
        std::string why;
        if (mj && mj->is(J::STR) && !module::set(h, mj->s, why)) {
            r.o["ok"] = sess::boolean(false);
            r.o["error"] = sess::str(why);
        }
        r.o["module"] = module::state();
    } else if (call == "file_play") {          // path, mode: played live, the parts its own
        module::off_now(h);                     // (the module mode let go first: the file's parts are its own)
        const J *pj = q.get("path"), *mj = q.get("mode");
        g_player.play(h, pj && pj->is(J::STR) ? pj->s : "", mj && mj->is(J::STR) ? mj->s : "auto", arg_d(q, "from", 0.0));
        r.o["files"] = files_state();
    } else if (call == "file_seek") {          // at: the file playing heard from there
        if (!g_player.seek(arg_d(q, "at", 0.0))) {
            r.o["ok"] = sess::boolean(false);
            r.o["error"] = sess::str("nothing playing");
        }
        r.o["files"] = files_state();
    } else if (call == "file_stop") {
        g_player.halt(h);
        r.o["files"] = files_state();
    } else if (call == "file_render") {        // path, mode, kind (heard | best), whole: rendered offline
        const J *pj = q.get("path"), *mj = q.get("mode"), *kj = q.get("kind");
        g_render.start(h, pj && pj->is(J::STR) ? pj->s : "", mj && mj->is(J::STR) ? mj->s : "auto",
                       kj && kj->is(J::STR) && kj->s == "best" ? "best" : "heard", arg_i(q, "whole", 0) != 0,
                       g_renders_dir.empty() ? fileplay::music_root() + "/renders" : g_renders_dir, g_file_export);
        r.o["files"] = files_state();
    } else if (call == "audio_open" || call == "audio_play" || call == "audio_seek" || call == "audio_level"
               || call == "audio_close") {
        // THE AUDIO PLAYER: a file opened (paused at its start), played or paused, its place, its level, closed
        g_files_host = h;
        void *ap = h->aplay_get();
        if (call == "audio_open") {
            char err[160] = {};
            ok = nv_aplay_open(ap, arg_s(q, "path").c_str(), err, sizeof err) == 0;
            if (!ok)
                r.o["error"] = sess::str(err);
        } else if (call == "audio_play")
            nv_aplay_play(ap, (int)arg_i(q, "on", 1));
        else if (call == "audio_seek")
            nv_aplay_seek(ap, arg_d(q, "at", 0.0));
        else if (call == "audio_level")
            nv_aplay_level(ap, arg_d(q, "db", 0.0));
        else
            nv_aplay_close(ap);
        r.o["files"] = files_state();
    } else if (call == "file_render_stop") {
        g_render.halt();
        r.o["files"] = files_state();
    } else if (call == "panic") {
        nv_host_reset(h);                       // (the key is the rendering's reset: hostlive.h)
    } else if (call == "cabinet_set") {        // (a part's cabinet: a CAB_CHOICES index, -1 none -- its own)
        nv_host_set_cabinet(h, row, (int)arg_i(q, "choice", -1));
    } else if (call == "pickup_set") {         // (a part's pickup: a PICKUP_CHOICES index, -1 none -- its own)
        nv_host_set_pickup(h, row, (int)arg_i(q, "choice", -1));
    } else if (call == "rotary_set") {         // (a part's rotary heard: mode -1 its own way, 0 room, 1 mics; spread degrees, <0 the default)
        nv_host_set_rotary(h, row, (int)arg_i(q, "mode", -1), arg_d(q, "spread", -1.0));
    } else if (call == "couplers_set") {      // (a divider organ's coupler switches: COUPLER_CC's bits)
        nv_host_set_couplers(h, row, (int)arg_i(q, "v", 0));
    } else if (call == "drive_set") {          // (a valve's drive, 0..40 -- an organ's to 3, a guitar's past 14; <0 the voice's again)
        nv_host_set_drive(h, row, std::min(40.0, arg_d(q, "v", -1.0)));
        if (w)
            w->stops_sent.clear();
    } else if (call == "quit") {               // (nvlive only: its hook)
        if (nv_ui_quit)
            nv_ui_quit();
        else
            ok = false;
    } else {
        ok = false;
        r.o["error"] = sess::str("no call '" + call + "'");
    }
    r.o["ok"] = sess::boolean(ok);
    if (w && w->unit_ch >= 0) {
        unit_out(r, unit_rows(h, w->unit_ch));  // (read again: a layer or a split has just added one)
        if (J *f = r.get("files") ? &r.o["files"] : nullptr; f && f->is(J::OBJ))
            f->o["only"] = sess::str("mine");   // (a track's panel: a file plays the tracks' own parts)
    }
    return out_of(r);
}

// WHAT CHANGED for this viewer since its last poll (NULL: nothing): the
// meters while anything sounds (a viewer polls ~30 times a second), the
// parts and its part's knobs at a sixth of that
extern "C" char *nv_ui_poll(nv_host *h, nv_ui_watch *w)
{
    if (!w)
        return nullptr;
    J r = sess::obj();
    bool any = false;
    std::vector<int> urows;
    if (w->unit_ch >= 0) {
        urows = unit_rows(h, w->unit_ch);
        unit_keep(w, urows);
    }
    nv_host_snap s;
    nv_host_snapshot(h, &s);
    const double ts = now_s();
    J bars = sess::arr();
    bool loud = s.peak[0] > 1e-5f || s.peak[1] > 1e-5f;
    for (int ch = 0; ch < 16; ch++) {
        double db = -99.0;
        const auto mt = h->meter[(size_t)ch];       // (live.meter: a note's level, and when; the panel's read)
        if (mt.first > 1e-6)
            db = 20.0 * std::log10(mt.first) - 24.0 * (ts - mt.second);       // (falling 24 dB a second)
        db = std::max(-99.0, db);
        loud = loud || db > -60.0;
        bars.a.push_back(num(std::round(db * 10.0) / 10.0));
    }
    // (a timing reset is said though nothing sounds: after a stall nothing may)
    const long tr_now = h->time_resets.load(std::memory_order_relaxed);
    // (THE FIGURES THE DISPLAY SHOWS, sent when they move though nothing sounds: the bars fall under
    //  their floor while the last notes still ring, and the load and the voices told then were the
    //  last told -- the display kept that load for good, never the idle engine's)
    const long fig[4] = {s.budget_ms > 0 ? std::lround(100.0 * s.ms_mean / s.budget_ms) : 0, std::lround(s.eng[0]), (long)s.over,
                         (long)s.underruns};
    bool moved = false;
    for (int i = 0; i < 4; i++)
        moved = moved || fig[i] != w->fig_sent[i];
    if (loud || !w->quiet || tr_now != w->tr_sent || moved) {
        w->tr_sent = tr_now;
        for (int i = 0; i < 4; i++)
            w->fig_sent[i] = fig[i];
        J m = sess::obj();
        m.o["peak"] = sess::arr();
        for (int c = 0; c < 2; c++)
            m.o["peak"].a.push_back(num(s.peak[c] > 0.0f ? 20.0 * std::log10(s.peak[c]) : -99.0));
        m.o["bars"] = bars;
        m.o["ms_max"] = num(s.ms_max);
        m.o["ms_mean"] = num(s.ms_mean);
        m.o["budget_ms"] = num(s.budget_ms);
        m.o["voices"] = num(s.eng[0]);
        m.o["gpu"] = sess::boolean(s.eng[4] > 0.5);
        m.o["over"] = sess::integer((long)s.over);
        m.o["underruns"] = sess::integer((long)s.underruns);
        m.o["time_resets"] = sess::integer(h->time_resets.load(std::memory_order_relaxed));
        {                               // (the device's own underruns, where it tells them -- Android's: the notice's count)
            std::lock_guard<std::mutex> lk(h->out_mu);
            if (h->out_has && h->out_stats.xruns >= 0)
                m.o["xruns"] = sess::integer(h->out_stats.xruns);
        }
        m.o["rt"] = sess::boolean(s.rt != 0);
        m.o["rt_dropped"] = sess::boolean(s.rt_dropped != 0);
        r.o["meters"] = m;
        any = true;
        w->quiet = !loud;
    }
    // THE AMP CARD, open: pushed when the engine's amp state moved (a wheel, a
    // speed, a drive -- nv_host_amp_seq, read for nothing) or each sixth poll
    if (w->amp) {
        const long s = nv_host_amp_seq(h);
        if (s != w->amp_seq || w->tick % 6 == 0) {
            w->amp_seq = s;
            J ao = amp_of(h, w->row);
            std::string as;
            put(as, ao);
            if (as != w->amp_sent) {
                w->amp_sent = as;
                r.o["amp"] = ao;
                any = true;
            }
        }
    }
    if (w->tick++ % 6 == 0) {
        std::string ps;
        put(ps, parts_of(h));
        if (ps != w->parts_sent) {
            w->parts_sent = ps;
            J pj;
            sess::parse(ps, pj);
            r.o["parts"] = pj;
            any = true;
        }
        std::string bs;
        put(bs, build_of(h));
        if (bs != w->build_sent) {
            w->build_sent = bs;
            J bj;
            sess::parse(bs, bj);
            r.o["build"] = bj;
            any = true;
        }
        J st = stops_of(h, w->row, w->stops_all);
        std::string sts;
        put(sts, st);
        if (sts != w->stops_sent) {
            w->stops_sent = sts;
            r.o["stops"] = st;
            any = true;
        }
        if (w->learning) {                      // (a key learnt: the pedal, pushed into to damp -- --pedal-key's)
            int lch = -1, lnote = -1;
            if (nv_host_learnt_key(h, &lch, &lnote)) {
                const int r7[7] = {3, lnote, 64, 0, -1, 0, 1};
                nv_host_route_add(h, r7);
                w->learning = 0;
            }
        }
        J sy = synth_of(h, w->row, w->layer);
        w->layer = (int)sy.o["layer"].d();      // (back on A once the patch has no B)
        std::string ss;
        put(ss, sy);
        if (ss != w->synth_sent) {
            w->synth_sent = ss;
            r.o["synth"] = sy;
            any = true;
        }
    }
    if (w->drums) {                             // (the keys struck on the part's channel since the last poll)
        int ch = 9;
        {
            int n = nv_host_parts(h, nullptr, 0);
            std::vector<nv_host_partinfo> ps((size_t)std::max(0, n));
            n = nv_host_parts(h, ps.data(), n);
            if (w->row >= 0 && w->row < n && ps[(size_t)w->row].channel >= 0 && ps[(size_t)w->row].channel < nv_host::NV_HCH)
                ch = ps[(size_t)w->row].channel;
        }
        J hits = sess::arr();
        for (int k = 0; k < 128; k++) {
            const unsigned c = h->key_hits[(size_t)ch][(size_t)k].load(std::memory_order_relaxed);
            if (ch == w->hit_ch && c != w->hit_n[k]) {
                J e = sess::arr();
                e.a.push_back(sess::integer(k));
                e.a.push_back(sess::integer(h->key_vel[(size_t)ch][(size_t)k]));
                hits.a.push_back(e);
            }
            w->hit_n[k] = c;
        }
        w->hit_ch = ch;
        if (!hits.a.empty()) {
            r.o["hits"] = hits;
            any = true;
        }
        if (w->tick % 6 == 3) {
            J dj = drums_of(h, w->row, false);
            std::string ds;
            put(ds, dj);
            if (ds != w->drums_sent) {
                w->drums_sent = ds;
                r.o["drums"] = dj;
                any = true;
            }
        }
    }
    if (w->seq) {                               // (the sequencer's step as it moves; its state when changed)
        const long sp = nv_part_seq_pos(h->part);
        long lp[nv::SEQ_LANES];
        nv_part_seq_lane_pos(h->part, lp);
        long sig = sp;
        for (long v : lp)
            sig = sig * 31 + v;
        if (sig != w->seq_pos) {                // (the beat's step, and each lane's: they part when one drifts)
            w->seq_pos = sig;
            r.o["seq_pos"] = sess::integer(sp);
            J la = sess::arr();
            for (long v : lp)
                la.a.push_back(sess::integer(v));
            r.o["seq_lpos"] = la;
            any = true;
        }
        if (w->tick % 6 == 5) {
            J sj;
            {
                std::lock_guard<std::mutex> lk(h->seq_mu);
                sj = nv::seq_json(h->seq_state);
            }
            std::string ss;
            put(ss, sj);
            if (ss != w->seq_sent) {
                w->seq_sent = ss;
                r.o["seq"] = sj;
                any = true;
            }
        }
    }
    if (w->setup && w->tick % 15 == 7) {      // (twice a second: an input plugged in, the time borrowed)
        J sj = setup_of(h);
        std::string ss;
        put(ss, sj);
        if (ss != w->setup_sent) {
            w->setup_sent = ss;
            r.o["setup"] = sj;
            any = true;
        }
    }
    if (w->files && w->tick % 6 == 3) {        // (five times a second: the position, a render's stage)
        J fj = files_state();
        std::string fs;
        put(fs, fj);
        if (fs != w->files_sent) {
            w->files_sent = fs;
            if (w->unit_ch >= 0 && fj.is(J::OBJ))
                fj.o["only"] = sess::str("mine");
            r.o["files"] = fj;
            any = true;
        }
    }
    if (w->tick % 6 == 1) {                   // (the module mode, five times a second: AUTO's switch, its stage)
        J mj = module::state();
        std::string ms;
        put(ms, mj);
        if (ms != w->module_sent) {
            w->module_sent = ms;
            r.o["module"] = mj;
            any = true;
        }
    }
    if (w->scenes && w->tick % 30 == 5) {     // (the files, once a second: another app may save)
        J sj = scenes_of(h);
        std::string ss;
        put(ss, sj);
        if (ss != w->scenes_sent) {
            w->scenes_sent = ss;
            r.o["scenes"] = sj;
            any = true;
        }
    }
    if (w->control && w->tick % 3 == 0) {      // (a switch's state, a learn caught)
        if (w->route_learn == 1) {
            int lch = -1, lnote = -1;
            if (nv_host_learnt_key(h, &lch, &lnote)) {
                w->learnt[0] = 1;
                w->learnt[1] = lnote;
                w->route_learn = 0;
            }
        } else if (w->route_learn == 2) {
            long long when = 0;
            const int code = nv_host_last_ctl(h, &when);
            if (code >= 0 && code < 128 && when > w->route_learn_t) {
                w->learnt[0] = 2;
                w->learnt[1] = code;
                w->route_learn = 0;
            }
        }
        if (w->route_learn && nv_host_now_ns() - w->route_learn_t > 10000000000LL) {
            if (w->route_learn == 1)
                nv_host_learn_key(h, 0);
            w->route_learn = 0;
        }
        J cj = control_of(h, false, w->learnt);
        cj.o["learning"] = sess::integer(w->route_learn);
        std::string cs;
        put(cs, cj);
        if (cs != w->control_sent) {
            w->control_sent = cs;
            r.o["control"] = cj;
            any = true;
        }
    }
    if (w->tuning && w->tick % 6 == 4) {       // (the tuner built: asked and playing the same)
        J tj = tuning_of(h, false, w->tuning_row);
        std::string ts;
        put(ts, tj);
        if (ts != w->tuning_sent) {
            w->tuning_sent = ts;
            r.o["tuning"] = tj;
            any = true;
        }
    }
    if (w->channels && w->tick % 2 == 1) {     // (the Channels card: as it moves, a file playing or a hand)
        J cj = channels_of(h, false);
        std::string cs;
        put(cs, cj);
        if (cs != w->channels_sent) {
            w->channels_sent = cs;
            r.o["chans"] = cj;
            any = true;
        }
    }
    if (w->matrix && w->tick % 6 == 2) {
        if (w->cmx_learn) {                     // (the next controller moved, 1-95, within eight seconds)
            long long when = 0;
            const int code = nv_host_last_ctl(h, &when);
            if (code > 0 && code <= 95 && when > w->cmx_learn_t) {
                const int ch = part_channel(h, w->row);
                if (ch >= -1)
                    nv_host_cmx_assign(h, ch, w->cmx_learn, code);
                w->cmx_learn = 0;
            } else if (nv_host_now_ns() - w->cmx_learn_t > 8000000000LL) {
                w->cmx_learn = 0;
            }
        }
        J mj = cmx_of(h, w->row, w->cmx_learn);
        std::string ms;
        put(ms, mj);
        if (ms != w->matrix_sent) {
            w->matrix_sent = ms;
            r.o["matrix"] = mj;
            any = true;
        }
    }
    if (w->effects && w->tick % 6 == 1) {      // (a file's or the keyboard's changes)
        J ej = effects_of(h);
        std::string es;
        put(es, ej);
        if (es != w->effects_sent) {
            w->effects_sent = es;
            r.o["effects"] = ej;
            any = true;
        }
    }
    if (w->voicing && w->tick % 4 == 1) {      // (the part's knobs, and its rebuild, while the card is open)
        J vj = voicing_of(h, w->row);
        std::string vst;
        put(vst, vj);
        if (vst != w->voicing_sent) {
            w->voicing_sent = vst;
            r.o["voicing"] = vj;
            any = true;
        }
    }
    if (w->piano && w->tick % 2 == 0) {        // (the pedals at 15 a second, while the card is open)
        J pj = piano_of(h, w->row, w->learning);
        std::string pst;
        put(pst, pj);
        if (pst != w->piano_sent) {
            w->piano_sent = pst;
            r.o["piano"] = pj;
            any = true;
        }
    }
    if (any && w->unit_ch >= 0)
        unit_out(r, urows);
    return any ? out_of(r) : nullptr;
}
