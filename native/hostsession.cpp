// hostsession.cpp -- the host's SESSION, SCENES AND PRESETS (live's
// session.json, scenes.json, presets.json): moved here from nvlive.cpp so
// the library has them -- an app (app/, host.h's nv_host_* calls) saves and
// loads the presets nvlive and live.py do, the same files, the same keys.
// nvlive, the terminal client, links them from the library as before.
#include <dlfcn.h>
#include <unistd.h>
#include "uorgfile.h"
#include "selfexe.h"
#include <algorithm>
#include <cmath>
#include <chrono>
#include "pipesim.h"
#include <map>
#include <set>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <memory>
#include <thread>
#include "hostlive.h"
#include "natural.h"
#include "host.h"

// ---- THE SESSION (session.h): live's session.json, shared with live.py ----

// a live.Route as Route.to_dict writes it, from nv_rt_add's seven; a null
// for one whose destination live has no name for (-99)
static sess::J route_dict(const std::array<int, 7> &a)
{
    static const char *HALF[3] = {"up", "down", "both"};
    sess::J src = sess::arr();
    switch (a[0]) {
    case 0: src.a = {sess::str("cc"), sess::integer(a[1])}; break;
    case 1: src.a = {sess::str("bend"), sess::str(HALF[std::max(0, std::min(2, a[1]))])}; break;
    case 2: src.a = {sess::str("pressure")}; break;
    default: src.a = {sess::str("note"), sess::integer(a[1])}; break;
    }
    if (a[2] == -99)
        return sess::null();
    sess::J d = sess::obj();
    d.o["src"] = src;
    if (a[2] >= NV_DST_VOICE && a[2] < NV_DST_VOICE + NV_VK_N)      // (a VOICE knob, by its name: "voice:bell")
        d.o["dst"] = sess::str(std::string("voice:") + nv_host::VK_NAMES[a[2] - NV_DST_VOICE]);
    else
        d.o["dst"] = a[2] == -1 ? sess::str("bend") : a[2] == -2 ? sess::str("pressure") : a[2] == -3 ? sess::str("mono")
                                                                                        : sess::integer(a[2]);
    d.o["keep"] = sess::boolean(a[3] != 0);
    d.o["channel"] = a[4] < 0 ? sess::null() : sess::integer(a[4]);
    d.o["latch"] = sess::boolean(a[5] != 0);
    d.o["press"] = sess::boolean(a[6] != 0);
    return d;
}

// ...and back (native.route_args): false for one nvlive cannot take
bool route_args(const sess::J &d, std::array<int, 7> &a)
{
    const sess::J *src = d.get("src"), *dst = d.get("dst");
    if (!src || !src->is(sess::J::ARR) || src->a.empty() || !src->a[0].is(sess::J::STR) || !dst)
        return false;
    const std::string k = src->a[0].s;
    const sess::J *arg = src->a.size() > 1 ? &src->a[1] : nullptr;
    if (k == "cc" && arg)
        a = {0, (int)arg->i(), 0, 0, -1, 0, 1};
    else if (k == "bend")
        a = {1, !arg || arg->s == "up" ? 0 : arg->s == "down" ? 1 : 2, 0, 0, -1, 0, 1};
    else if (k == "pressure")
        a = {2, 0, 0, 0, -1, 0, 1};
    else if (k == "note" && arg)
        a = {3, (int)arg->i(), 0, 0, -1, 0, 1};
    else
        return false;
    a[2] = dst->is(sess::J::STR) ? (dst->s == "bend" ? -1 : dst->s == "pressure" ? -2 : dst->s == "mono" ? -3 : -99)
                                 : (int)dst->i();
    if (dst->is(sess::J::STR) && dst->s.rfind("voice:", 0) == 0)    // (a VOICE knob, by name)
        for (int k = 0; k < NV_VK_N; k++)
            if (dst->s.compare(6, std::string::npos, nv_host::VK_NAMES[k]) == 0)
                a[2] = NV_DST_VOICE + k;
    const sess::J *x;
    a[3] = (x = d.get("keep")) && x->d() != 0.0;
    a[4] = (x = d.get("channel")) && x->is(sess::J::NUM) ? (int)x->i() : -1;
    a[5] = (x = d.get("latch")) && x->d() != 0.0;
    a[6] = (x = d.get("press")) ? x->d() != 0.0 : 1;
    return true;
}

// what the session holds that the part takes once playing (live.apply_preset):
// the globals, the room, the insertion effect (efx_recall's messages), the
// organ's drawn stops, and each channel's mix (the scene: recall_scene)
void nv_host::session_apply()
{
    if (session.is(sess::J::OBJ))
        apply_setup(session, true);
}

// ---- SCENES AND PRESETS (live's) ----

// THE CABINET CHOICES by name (patch_map.CAB_CHOICES -- the same order: an
// index is CC83's value: FIXED, a new one at the end), 0 "own", and a session's name's index (-1 none)
static const char *const CAB_NAMES[] = {"own", "direct", "leslie", "hammond", "guitar12", "guitar412", "jc120",
                                        "bass410", "rhodes", "wurlitzer", "spectra", "spectra_chorus"};
static int cab_index(const std::string &s)
{
    for (int i = 0; i < (int)(sizeof CAB_NAMES / sizeof CAB_NAMES[0]); i++)
        if (s == CAB_NAMES[i])
            return i;
    return -1;
}
// ...THE PICKUP CHOICES' NAMES (patch_map.PICKUP_CHOICES; 0 "own"), the same
static const char *const PK_NAMES[] = {"own", "neck", "neck+middle", "middle", "middle+bridge", "bridge", "neck+bridge",
                                       "anti"};
static int pk_index(const std::string &s)
{
    for (int i = 0; i < (int)(sizeof PK_NAMES / sizeof PK_NAMES[0]); i++)
        if (s == PK_NAMES[i])
            return i;
    return -1;
}

// RENAMED RANKS (tonelib.RANK_RENAMES, rank_rename): a preset's or a
// session's old name as the voice with ranks NAMES calls it today -- only
// where the new name is one of its ranks and the old one is not
static std::string rank_rename(const std::string &name, const std::vector<std::string> &names)
{
    static const char *const R[][2] = {{"16", "principal 16"}, {"8", "principal 8"}, {"4", "octave 4"},
                                       {"2", "super octave 2"}, {"2-2/3", "quint 2-2/3"}, {"5-1/3", "quint 5-1/3"},
                                       {"flute", "flute 8"}, {"mixture", "mixture III"}, {"trumpet", "trumpet 8"}};
    // (tonelib.CHURCH_RENAMES: the church organ's old stops as Audsley's organ names their nearest --
    //  GM 19 a pull of his organ; after the first table, so "8" still reaches the Major Principal)
    static const char *const C[][2] = {
        {"principal 8", "major principal 8"},
        {"octave 4", "major octave 4"},
        {"super octave 2", "super-octave 2"},
        {"quint 2-2/3", "octave quint 2-2/3"},
        {"principal 16", "double principal 16"},
        {"mixture III", "grand cornet V"},
        {"flute 8", "major flute 8"},
        {"reed 16", "double trumpet 16"},
        {"reed 8", "orchestral clarinet 8"},
        {"reed 4", "clarion 4"},
        {"subbass 16", "bourdon 16"},
        {"koppelflute 4", "minor flute 4"},
        {"waldflute 2", "orchestral piccolo 2"},
        {"nazard 2-2/3", "octave quint 2-2/3"},
        {"contrabassoon 32", "contrafagotto 16"},
        {"gamba 8", "viola da gamba 8"},
        {"celeste 8", "viola d'amore 8"},
        {"oboe 8", "orchestral oboe 8"},
        {"trompette 8", "trumpet 8"}};
    auto has = [&](const std::string &n) { return std::find(names.begin(), names.end(), n) != names.end(); };
    if (has(name))
        return name;
    std::string n1 = name;
    for (const auto &r : R)
        if (name == r[0])
            n1 = r[1];
    std::string n2 = n1;
    for (const auto &r : C)
        if (n1 == r[0])
            n2 = r[1];
    return has(n1) ? n1 : has(n2) ? n2 : name;
}

static std::string beside(const std::string &path, const char *name)
{
    size_t k = path.rfind('/');
    return (k == std::string::npos ? std::string(".") : path.substr(0, k)) + "/" + name;
}
// THE ORGAN a program plays under a GS variation (live._organ_class): the
// variation's entry's where it has one, else the program's; null none
extern "C" OrganSpec *nv_uorgan_build(const OrganSpec *console, const OrganSpec *kinds, const char *json, char *err, int errlen);
extern "C" OrganSpec *nv_uorgan_revoice(const OrganSpec *frame, const char *stop, const char *rank_json, char *err, int errlen);
extern "C" int nv_uorgan_same(const OrganSpec *a, const OrganSpec *b, char *why, int whylen);

const OrganSpec *nv_host::organ_of(int prog, int var) const
{
    if (prog < 0 || prog > 127)
        return nullptr;
    if (const int oid = var >> 20 ? nv_voicing_oid((var >> 20) & 2047) : 0)   // (a user organ, on its frame's key)
        if (const OrganSpec *u = nv_uorgan_of(oid))
            return u;
    var &= 4095;
    const int msb = var & 127, mp = var >> 7;
    if (msb && !E.vgs.empty()) {
        const int en = E.vgs[((size_t)(mp >= 1 && mp <= 4 ? mp : 0) * 128 + prog) * 128 + msb];
        if (en > 0 && E.vents[en].pcls >= 0 && E.cls_organ[E.vents[en].pcls] >= 0)
            return &E.organs[E.cls_organ[E.vents[en].pcls]];
    }
    return (size_t)prog < E.prog_organ.size() && E.prog_organ[prog] >= 0 ? &E.organs[E.prog_organ[prog]] : nullptr;
}

const Export::Stops *nv_host::stops_for(int prog, int var) const
{
    if (const int oid = var >> 20 ? nv_voicing_oid((var >> 20) & 2047) : 0)
        if (const UOrgan *u = uorg_by_oid(oid))
            return &u->st;
    return E.stops_for(prog, var & 4095);
}

// ---- USER ORGANS: organs.json beside the session ----
// {"organs": [{"id", "name", "frame": [program, variation], "desc": {...}}, ...]}
std::string nv_host::uorgs_path() const { return session_path.empty() ? std::string() : beside(session_path, "organs.json"); }

// (the controllers a user organ's stop word takes beyond its frame's: Audsley's console's, KEYBOARD_CC 110 left out)
static const int USER_STOP_WORD_MORE[] = {102, 103, 104, 105, 106, 107, 108, 109, 111};

// (an organ record with no stop drawing a rank yet: saved, not built)
static bool layout_empty(const std::string &layout)
{
    sess::J lay;
    if (layout.empty() || !sess::parse(layout, lay))
        return false;
    if (const sess::J *ss = lay.get("stops"); ss && ss->is(sess::J::ARR))
        for (const sess::J &x : ss->a)
            if (const sess::J *k = x.get("kind"); k && k->is(sess::J::STR) && (k->s == "rank" || k->s == "mixture"))
                return false;
    return true;
}

static std::string sget_str(const sess::J &o, const char *k)
{
    const sess::J *v = o.get(k);
    return v && v->is(sess::J::STR) ? v->s : std::string();
}

// THE CHURCH ORGAN's PIPES RETIRED (Ben 2026-12-09: GM 19 a pull of Audsley's organ; "retire the old
// pipes"): a record of the player's that names one of them -- a layout's rank or division, a division's
// frame -- names Audsley's nearest instead, once, where it is read; then written back so.
static bool church_retired(sess::J &j, const char *key = nullptr)
{
    static const struct {
        const char *was, *is;
    } M[] = {{"FlueOrganProperties", "AudsleyOrganProperties"},
             {"PrincipalOctave4Properties", "AudsleyMajorOctaveProperties"},
             {"PrincipalOctave2Properties", "AudsleySuperOctaveProperties"},
             {"OrganQuintProperties", "AudsleyOctaveQuintProperties"},
             {"OrganPrincipal16Properties", "AudsleyDoublePrincipalProperties"},
             {"OrganQuint513Properties", "AudsleyOctaveQuintProperties"},
             {"OrganGedaktProperties", "AudsleyLieblichgedeckt8Properties"},
             {"OrganCromorneProperties", "AudsleyClarinetProperties"},
             {"OrganBassonProperties", "AudsleyContrafagottoProperties"},
             {"OrganClarionProperties", "AudsleyClarionProperties"},
             {"OrganTrumpetProperties", "AudsleyTrumpetProperties"},
             {"OrganBourdonProperties", "AudsleyBourdonProperties"},
             {"OrganKoppelfluteProperties", "AudsleyLieblichfloteProperties"},
             {"OrganWaldfluteProperties", "AudsleyPiccoloProperties"},
             {"OrganNazardProperties", "AudsleyOctaveQuintProperties"},
             {"OrganTierceProperties", "AudsleySuperOctaveProperties"},
             {"OrganSubbassProperties", "AudsleyBourdonProperties"},
             {"OrganContrabassoonProperties", "AudsleyContrafagottoProperties"},
             {"OrganGambaProperties", "AudsleyViolaDaGambaProperties"},
             {"OrganCelesteProperties", "AudsleyViolaDamoreProperties"},
             {"OrganOboeProperties", "AudsleyOboeProperties"},
             {"OrganVoxHumanaProperties", "AudsleyVoxHumanaProperties"},
             {"OrganTrompetteProperties", "AudsleyTrumpetProperties"},
             // (its Hauptwerk the First Organ, its Positiv and Swell the Second's two boxes, its Pedal the Pedal)
             {"div0", "div0"}, {"div1", "div2"}, {"div2", "div3"}, {"div3", "div6"}};
    static const int DIV[] = {0, 2, 3, 6};
    bool any = false;
    if (j.is(sess::J::STR)) {
        if (j.s.rfind("church:", 0) == 0) {
            const std::string was = j.s.substr(7);
            std::string is = "AudsleyOrganProperties";
            for (const auto &m : M)
                if (was == m.was)
                    is = m.is;
            j.s = "audsley:" + is;
            any = true;
        }
    } else if (j.is(sess::J::ARR)) {
        // (a division's frame: [19, 0, its division] the church organ's)
        if (key && !strcmp(key, "from") && j.a.size() == 3 && j.a[0].is(sess::J::NUM) && j.a[1].is(sess::J::NUM) && j.a[2].is(sess::J::NUM) &&
            j.a[0].i() == 19 && j.a[1].i() == 0) {
            const int d = (int)j.a[2].i();
            j.a[1] = sess::integer(40);
            j.a[2] = sess::integer(d >= 0 && d < 4 ? DIV[d] : 0);
            return true;
        }
        for (sess::J &x : j.a)
            any = church_retired(x) || any;
    } else if (j.is(sess::J::OBJ)) {
        for (auto &kv : j.o)
            any = church_retired(kv.second, kv.first.c_str()) || any;
    }
    return any;
}

std::string nv_host::layers_path() const { return session_path.empty() ? std::string() : beside(session_path, "layers.json"); }

void nv_host::mine_load()
{
    sess::J d;
    const std::string path = layers_path();
    if (path.empty() || !sess::load(path, d) || !d.is(sess::J::OBJ))
        return;
    std::lock_guard<std::mutex> lk(lib_mu);
    for (const char *k : {"pipes", "ranks", "divisions"})
        if (const sess::J *x = d.get(k); x && x->is(sess::J::OBJ))
            (k[0] == 'p' ? mine.pipes : k[0] == 'r' ? mine.ranks : mine.divisions) = *x;
    mine_church = church_retired(mine.pipes) | church_retired(mine.ranks) | church_retired(mine.divisions);
}

bool nv_host::mine_write()
{
    const std::string path = layers_path();
    if (path.empty())
        return false;
    sess::J d = sess::obj();
    {
        std::lock_guard<std::mutex> lk(lib_mu);
        d.o["pipes"] = mine.pipes;
        d.o["ranks"] = mine.ranks;
        d.o["divisions"] = mine.divisions;
    }
    return sess::save(path, d);
}

int nv_host::free_slot() const
{
    for (int s = 0; s < USER_SLOTS; s++) {
        bool taken = false;
        for (const auto &u : uorgs)
            taken = taken || (!u->gone && !u->hidden && u->slot == s);
        if (!taken)
            return s;
    }
    return -1;
}

// (a new id for the player's own: "my:<letter><n>", the first n free)
static std::string mine_id(const sess::J &lib, char letter)
{
    for (int n = 1;; n++) {
        std::string id = std::string("my:") + letter + std::to_string(n);
        if (!lib.get(id))
            return id;
    }
}

sess::J nv_host::legacy_layout(const sess::J &desc, int fp, int fv)
{
    lib_load();
    olib::Libs L;
    sess::J org;
    olib::split(desc, "old", L, org, fp, fv);
    std::lock_guard<std::mutex> lk(lib_mu);
    auto same = [](sess::J a, sess::J b) {
        for (const char *k : {"name", "source", "pipe_id", "from"}) {
            a.o.erase(k);
            b.o.erase(k);
        }
        return sess::dump(a) == sess::dump(b);
    };
    std::map<std::string, std::string> rmap, dmap;
    // its divisions: the built-in's division it was, unchanged, else one of mine
    for (auto &kv : L.divisions.o) {
        std::string hit;
        for (auto &b : lib.divisions.o)
            if (sess::dump(*b.second.get("from")) == sess::dump(*kv.second.get("from")) && same(b.second, kv.second))
                hit = b.first;
        if (hit.empty()) {
            hit = mine_id(mine.divisions, 'd');
            sess::J dv = kv.second;
            dv.o["source"] = sess::str("mine");
            mine.divisions.o[hit] = dv;
        }
        dmap[kv.first] = hit;
    }
    // its ranks (and their pipes) a stop plays: a built-in's of the same class, unchanged, else mine
    std::set<std::string> played;
    for (const sess::J &st : org.get("stops")->a)
        if (const sess::J *rk = st.get("rank"); rk && rk->is(sess::J::STR))
            played.insert(rk->s);
    for (auto &kv : L.ranks.o) {
        if (!played.count(kv.first))
            continue;
        const std::string cls = olib::class_of(kv.first);
        const sess::J &pipe = L.pipes.o[kv.second.get("pipe_id")->s];
        std::string hit;
        for (const char *src : {"audsley:", "french:", "german:"}) {
            auto b = lib.ranks.o.find(src + cls);
            if (b != lib.ranks.o.end() && same(b->second, kv.second) && same(lib.pipes.o[b->second.get("pipe_id")->s], pipe))
                hit = b->first;
        }
        if (hit.empty()) {
            const std::string pid = mine_id(mine.pipes, 'p');
            hit = mine_id(mine.ranks, 'r');
            sess::J p = pipe, r = kv.second;
            p.o["source"] = r.o["source"] = sess::str("mine");
            r.o["pipe_id"] = sess::str(pid);
            mine.pipes.o[pid] = p;
            mine.ranks.o[hit] = r;
        }
        rmap[kv.first] = hit;
    }
    sess::J dv = sess::arr();
    for (const sess::J &x : org.get("divisions")->a)
        dv.a.push_back(sess::str(dmap[x.s]));
    org.o["divisions"] = dv;
    for (sess::J &st : org.o["stops"].a)
        if (const sess::J *rk = st.get("rank"); rk && rk->is(sess::J::STR) && rmap.count(rk->s)) {
            st.o["rank"] = sess::str(rmap[rk->s]);
            st.o.erase("host_null");
        }
    org.o.erase("host");
    return org;
}

bool nv_host::uorg_compile(UOrgan &u, std::string &err)
{
    sess::J lay, d;
    if (!sess::parse(u.layout, lay)) {
        err = "its layout is not JSON";
        return false;
    }
    if (!olib::compile(lay, lib_with_mine(), d, err))
        return false;
    d.o["name"] = sess::str(u.name);
    u.desc = sess::dump(d);
    return true;
}

// ---- THE BUILDER's LAYERS: the built-in organs split once ----
void nv_host::lib_load()
{
    std::lock_guard<std::mutex> lk(lib_mu);
    if (lib_read)
        return;
    lib_read = true;
    static const struct {
        const char *src, *file;
        int fp, fv;
    } B[] = {{"audsley", "organs/audsley.json", 19, 40},
             {"french", "organs/saintguilhem.json", 19, 41}, {"german", "organs/german.json", 19, 42}};
    for (const auto &b : B) {
        sess::J d, o;
        if (!sess::load(ui_file(b.file), d) || !d.is(sess::J::OBJ))
            continue;
        if (const sess::J *c = d.get("console"); c && c->is(sess::J::OBJ))
            if (const sess::J *k = c->get("keyboards"); k && k->is(sess::J::ARR))
                for (const sess::J &x : k->a)
                    lib_kbd_names[b.fp * 1000 + b.fv].push_back(x.is(sess::J::ARR) && !x.a.empty() && x.a[0].is(sess::J::STR) ? x.a[0].s : "");
        olib::split(d, b.src, lib, o, b.fp, b.fv);
        lib_organs[b.src] = o;
    }
}

olib::Libs nv_host::lib_with_mine()
{
    lib_load();
    std::lock_guard<std::mutex> lk(lib_mu);
    olib::Libs L = lib;
    for (auto &kv : mine.pipes.o)
        L.pipes.o[kv.first] = kv.second;
    for (auto &kv : mine.ranks.o)
        L.ranks.o[kv.first] = kv.second;
    for (auto &kv : mine.divisions.o)
        L.divisions.o[kv.first] = kv.second;
    return L;
}

// THE CONSOLE OF AN ORGAN RECORD: its divisions in order, each on its keyboard (by name; a
// division with none on its own, unless none has one -- then one keyboard opens them all, the
// church organ's), its box (each source box once), the stop word the record gives
bool nv_host::lib_plan(const sess::J &organ, const olib::Libs &L, NvConsolePlan &pl, std::string &err)
{
    pl = NvConsolePlan{};
    const sess::J *dv = organ.get("divisions");
    if (!dv || !dv->is(sess::J::ARR) || dv->a.empty() || dv->a.size() > NV_MAX_DIV) {
        err = "an organ has 1 to " + std::to_string(NV_MAX_DIV) + " divisions";
        return false;
    }
    std::vector<const sess::J *> recs;
    bool any_kb = false;
    for (const sess::J &x : dv->a) {
        auto it = L.divisions.o.find(x.s);
        if (it == L.divisions.o.end()) {
            err = "no division " + x.s;
            return false;
        }
        recs.push_back(&it->second);
        const sess::J *kb = it->second.get("keyboard");
        any_kb = any_kb || (kb && kb->is(sess::J::STR));
    }
    std::vector<std::string> kbn;
    std::vector<std::pair<const OrganSpec *, int>> boxes;
    for (size_t d = 0; d < recs.size(); d++) {
        const sess::J &r = *recs[d];
        const sess::J *fr = r.get("from");
        if (!fr || !fr->is(sess::J::ARR) || fr->a.size() != 3) {
            err = "division " + std::to_string(d) + " has no source";
            return false;
        }
        const OrganSpec *s = organ_of((int)fr->a[0].i() & 127, (int)fr->a[1].i() & 4095);
        const int si = (int)fr->a[2].i();
        if (!s || !s->wind) {
            err = "division " + std::to_string(d) + ": its organ is not a pipe organ";
            return false;
        }
        if (!d)
            pl.base = s;
        pl.src[d] = s;
        pl.src_div[d] = si;
        // its keyboard
        pl.kbd[d] = -1;
        if (any_kb) {
            const sess::J *kb = r.get("keyboard");
            const std::string nm = kb && kb->is(sess::J::STR) ? kb->s : sget_str(r, "name");
            size_t k = std::find(kbn.begin(), kbn.end(), nm) - kbn.begin();
            if (k == kbn.size()) {
                if (kbn.size() >= NV_MAX_KBD) {
                    err = "more than " + std::to_string(NV_MAX_KBD) + " keyboards";
                    return false;
                }
                kbn.push_back(nm);
                bool ped = nm.find("Pedal") != std::string::npos || nm.find("P\xc3\xa9" "dal") != std::string::npos;    // (a pedalboard: its source's, else by its name)
                for (int q = 0; q < s->n_kbd; q++)
                    if ((s->kbd_divs[q] >> si) & 1)
                        ped = (s->kbd_pedal >> q) & 1;
                if (ped)
                    pl.kbd_pedal |= 1 << (int)k;
            }
            pl.kbd[d] = (int)k;
        }
        // its box: its source's, each source box once
        pl.box[d] = -1;
        const sess::J *bx = r.get("box");
        if (bx && bx->is(sess::J::NUM)) {
            const int sb = si < NV_MAX_DIV && s->div_box1[si] > 0 ? s->div_box1[si] - 1 : (int)bx->i();
            auto key = std::make_pair(s, sb);
            size_t b = std::find(boxes.begin(), boxes.end(), key) - boxes.begin();
            if (b == boxes.size()) {
                if (boxes.size() >= NV_MAX_BOX) {
                    err = "more than " + std::to_string(NV_MAX_BOX) + " swell boxes";
                    return false;
                }
                boxes.push_back(key);
            }
            pl.box[d] = (int)b;
        }
    }
    pl.n_div = (int)recs.size();
    pl.n_kbd = (int)kbn.size();
    pl.n_box = (int)boxes.size();
    const sess::J *con = organ.get("console");
    const sess::J *bcc = con ? con->get("swell_box_ccs") : nullptr;
    static const int DEF_CC[NV_MAX_BOX] = {7, 11, 3};
    for (int b = 0; b < pl.n_box; b++) {
        pl.box_src[b] = boxes[(size_t)b].first;
        pl.box_src_i[b] = boxes[(size_t)b].second;
        pl.box_cc[b] = bcc && bcc->is(sess::J::ARR) && (size_t)b < bcc->a.size() ? (int)bcc->a[(size_t)b].i() : DEF_CC[b];
    }
    const sess::J *w = con ? con->get("stop_word_ccs") : nullptr;
    if (w && w->is(sess::J::ARR))
        for (const sess::J &x : w->a)
            if (pl.n_wccs < NV_MAX_WCC)
                pl.wccs[pl.n_wccs++] = (int)x.i();
    if (!pl.n_wccs)
        for (int c : {11, 43, 44, 45})
            pl.wccs[pl.n_wccs++] = c;
    return true;
}

// THE LAYERS' CHECK (builder_check's first cases): each built-in compiled from its layers and built
// with its console made from its divisions == built on its frame, to the byte; and an organ of two
// sources (the church organ's manuals, Audsley's Pedal) built and played
static std::string sget_kind(const sess::J &x)
{
    const sess::J *k = x.get("kind");
    return k && k->is(sess::J::STR) ? k->s : std::string();
}
sess::J nv_host::lib_selftest()
{
    lib_load();
    sess::J out = sess::arr();
    olib::Libs L = lib_with_mine();
    auto say = [&](bool ok, const std::string &what) {
        sess::J r = sess::obj();
        r.o["ok"] = sess::boolean(ok);
        r.o["what"] = sess::str(what);
        out.a.push_back(r);
    };
    for (const auto &b : {std::make_tuple("audsley", 19, 40), std::make_tuple("french", 19, 41),
                          std::make_tuple("german", 19, 42)}) {
        const sess::J &org = lib_organs[std::get<0>(b)];
        sess::J d;
        std::string err;
        if (!olib::compile(org, L, d, err)) {
            say(false, std::string(std::get<0>(b)) + ": " + err);
            continue;
        }
        UOrgan a, c;
        a.fp = c.fp = std::get<1>(b);
        a.fv = c.fv = std::get<2>(b);
        a.desc = c.desc = sess::dump(d);
        std::string ea, ec;
        const bool ba = uorg_build(a, ea);
        sess::J lay = org, w = sess::arr();     // (the stop word the frame's build gives a user organ)
        for (int q = 0; ba && q < a.og->n_wccs; q++)
            w.a.push_back(sess::integer(a.og->wccs[q]));
        lay.o["console"].o["stop_word_ccs"] = w;
        c.layout = sess::dump(lay);
        const bool bc = ba && uorg_build(c, ec);
        char why[256] = {};
        const bool same = ba && bc && nv_uorgan_same(a.og, c.og, why, sizeof why);
        say(same, std::string(std::get<0>(b)) + ": its console from its " + std::to_string(org.get("divisions")->a.size()) +
                      " divisions " + (same ? "== built on its frame, to the byte" : "differs: " + (ba ? (bc ? std::string(why) : ec) : ea)));
        // (its tremulants' numbers, read from their tabs: the export's own)
        if (ba) {
            const OrganSpec *fr = organ_of(std::get<1>(b), std::get<2>(b));
            bool eq = fr != nullptr && fr->has_valve == a.og->has_valve;
            if (fr) {
                for (int k = 0; k < 3; k++) {
                    eq = eq && fr->t_kind[k] == a.og->t_kind[k];
                    for (int q = 0; q < 7; q++)
                        eq = eq && fr->t_valve[k][q] == a.og->t_valve[k][q] && fr->t_flap[k][q] == a.og->t_flap[k][q];
                }
                eq = eq && fr->v_w == a.og->v_w && fr->v_zeta == a.og->v_zeta && fr->v_gain == a.og->v_gain && fr->v_q0 == a.og->v_q0 &&
                     fr->v_tau == a.og->v_tau && fr->v_vent == a.og->v_vent && fr->f_hz == a.og->f_hz && fr->f_zeta == a.og->f_zeta &&
                     fr->f_gain == a.og->f_gain && fr->f_q0 == a.og->f_q0 && fr->f_g == a.og->f_g && fr->f_unit == a.og->f_unit &&
                     fr->f_leak == a.og->f_leak && fr->trem_hz == a.og->trem_hz && fr->trem_depth == a.og->trem_depth && fr->tdecay == a.og->tdecay;
            }
            say(eq, std::string(std::get<0>(b)) + ": its tremulants' kinds and numbers from their tabs " + (eq ? "== the export's" : "differ from the export's") +
                        " (kinds " + std::to_string(a.og->t_kind[0]) + " " + std::to_string(a.og->t_kind[1]) + " " + std::to_string(a.og->t_kind[2]) + ")");
        }
    }
    // two sources: the German organ's Hauptwerk, Positiv, Schwellwerk and Audsley's Pedal (with its own stops)
    {
        sess::J org = lib_organs["german"];
        sess::J dv = sess::arr();
        for (const char *x : {"german:div0", "german:div1", "german:div2", "audsley:div6"})
            dv.a.push_back(sess::str(x));
        org.o["divisions"] = dv;
        sess::J st = sess::arr();
        for (const sess::J &x : org.get("stops")->a) {
            const sess::J *dvn = x.get("division");
            const std::string k = x.get("kind") ? x.get("kind")->s : "";
            if ((k == "rank" || k == "mixture") && dvn && dvn->is(sess::J::NUM) && dvn->i() == 3)
                continue;                       // (the German organ's own Pedal stops out)
            if (k == "tremulant" || k == "coupler")
                continue;
            st.a.push_back(x);
        }
        int pedal = 0;
        for (const sess::J &x : lib_organs["audsley"].get("stops")->a) {
            const sess::J *dvn = x.get("division");
            const std::string k = x.get("kind") ? x.get("kind")->s : "";
            if (k == "rank" && dvn && dvn->i() == 6 && !x.get("borrow")) {
                sess::J y = x;
                y.o["division"] = sess::integer(3);
                st.a.push_back(y);
                pedal++;
            }
        }
        org.o["stops"] = st;
        org.o["stop_rows"] = sess::arr();
        org.o["crescendo_order"] = sess::arr();
        org.o["console"].o["stop_word_ccs"] = sess::arr();
        for (int cc : {102, 103, 104, 105, 106, 107, 108, 109, 111})
            org.o["console"].o["stop_word_ccs"].a.push_back(sess::integer(cc));
        sess::J d;
        std::string err;
        UOrgan m;
        m.fp = 19, m.fv = 42;
        const bool cok = olib::compile(org, L, d, err);
        m.desc = sess::dump(d);
        m.layout = sess::dump(org);
        const bool bok = cok && uorg_build(m, err);
        say(bok && m.og->n_div == 4 && m.og->n_kbd == 4 && m.og->kbd_pedal == 8 && m.og->n_box == 1 && m.og->div_box1[2] == 1,
            "the German manuals + Audsley's Pedal (" + std::to_string(pedal) + " of its stops): " +
                (bok ? std::to_string(m.og->n_div) + " divisions, " + std::to_string(m.og->n_kbd) + " keyboards (pedal bits " +
                           std::to_string(m.og->kbd_pedal) + "), " + std::to_string(m.og->n_box) + " box"
                     : err));
    }
    // the French organ's two tremblants placed on the German organ's frame: the tremblants placed, not the frame's valve
    if (lib_organs.count("german") && lib_organs.count("french")) {
        sess::J org = lib_organs["german"], st = sess::arr();
        for (const sess::J &x : org.get("stops")->a)
            if (sget_kind(x) != "tremulant")
                st.a.push_back(x);
        for (const sess::J &x : lib_organs["french"].get("stops")->a)
            if (sget_kind(x) == "tremulant")
                st.a.push_back(x);
        org.o["stops"] = st;
        sess::J d;
        std::string err;
        UOrgan m;
        m.fp = 19, m.fv = 42;
        const bool cok = olib::compile(org, L, d, err);
        m.desc = sess::dump(d);
        const bool bok = cok && uorg_build(m, err);
        const OrganSpec *fr = organ_of(19, 41);
        const bool ok = bok && fr && m.og->t_kind[0] == 2 && m.og->t_kind[1] == 1 && !m.og->has_valve == false && m.og->f_hz == fr->f_hz &&
                        m.og->f_q0 == fr->f_q0 && m.og->t_valve[1][0] == fr->t_valve[1][0] && m.og->t_valve[1][6] == fr->t_valve[1][6] &&
                        m.og->trem_rank >= 0 && m.og->n_trem_more == 1;
        say(ok, std::string("the French tremblants on the German organ's frame: ") +
                    (bok ? "the first a flap (" + std::to_string(m.og->f_hz) + " Hz), the second a valve with its ramp, as the French organ's" +
                               (ok ? "" : " -- NOT so")
                         : err));
    }
    return out;
}

// (built on its frame's organ -- console, divisions, wind, boxes -- with the PIPE KINDS'
//  ranks (GM 19 bank 99, no picker's: patch_map.PIPE_KINDS_BANK) as the kinds; its card's stops: its ranks' keys, the description's labels
//  and rows, live.py's rows of nine where the rows are not every tab once)
bool nv_host::uorg_build(UOrgan &u, std::string &err)
{
    const OrganSpec *frame = organ_of(u.fp & 127, u.fv & 4095);
    const OrganSpec *kinds = organ_of(19, PIPE_KINDS_BANK);
    if (!frame || !kinds || !frame->wind || frame->hwind) {
        err = "its frame is not a pipe organ";
        return false;
    }
    // (a user organ's stop word all NV_MAX_WCC controllers long, the frame's first -- the church organ's
    //  four reach 28 stops -- then CC102 on, Audsley's, free on the frame: room to build)
    char e[512] = {};
    std::unique_ptr<OrganSpec> wide;
    if (!u.layout.empty()) {                    // (a layered organ: its console from its divisions)
        sess::J lay;
        NvConsolePlan pl;
        lib_load();
        if (!sess::parse(u.layout, lay) || !lib_plan(lay, lib_with_mine(), pl, err))
            return err.empty() ? (err = "its layout is not an organ", false) : false;
        OrganSpec *c = nv_uorgan_console(&pl, e, sizeof e);
        if (!c) {
            err = e;
            return false;
        }
        wide.reset(c);
    } else {
        wide = std::make_unique<OrganSpec>(*frame);
        for (int c : USER_STOP_WORD_MORE)
            if (wide->n_wccs < NV_MAX_WCC && std::find(wide->wccs, wide->wccs + wide->n_wccs, c) == wide->wccs + wide->n_wccs)
                wide->wccs[wide->n_wccs++] = c;
    }
    OrganSpec *og = nv_uorgan_build(wide.get(), kinds, u.desc.c_str(), e, sizeof e);
    if (!og) {
        err = e[0] ? e : "not built";
        return false;
    }
    const int oid = nv_uorgan_register(og);
    if (oid <= 0) {
        err = "too many organs built this run";
        return false;
    }
    sess::J d;
    sess::parse(u.desc, d);
    Export::Stops st;
    std::map<std::string, std::string> lab;
    if (const sess::J *ss = d.get("stops"); ss && ss->is(sess::J::ARR))
        for (const sess::J &x : ss->a)
            if (const sess::J *n = x.get("name"), *l = x.get("label"); n && l && n->is(sess::J::STR) && l->is(sess::J::STR))
                lab[n->s] = l->s;
    std::map<std::string, int> idx;
    for (int i = 0; i < og->n_rank; i++) {
        st.names.push_back(og->rank[i].key);
        st.labels.push_back(lab.count(og->rank[i].key) ? lab[og->rank[i].key] : std::string(og->rank[i].key));
        idx[og->rank[i].key] = i;
    }
    std::vector<int> seen;
    if (const sess::J *rs = d.get("stop_rows"); rs && rs->is(sess::J::ARR))
        for (const sess::J &r : rs->a) {
            std::vector<int> row, brk;
            if (r.is(sess::J::ARR))
                for (const sess::J &x : r.a) {
                    if (!x.is(sess::J::STR))
                        continue;
                    if (x.s == "|") {
                        if (!row.empty())
                            brk.push_back((int)row.size());
                    } else if (idx.count(x.s)) {
                        row.push_back(idx[x.s]);
                        seen.push_back(idx[x.s]);
                    }
                }
            st.rows.push_back(row);
            st.breaks.push_back(brk);
        }
    std::sort(seen.begin(), seen.end());
    bool every = (int)seen.size() == og->n_rank;
    for (int i = 0; every && i < og->n_rank; i++)
        every = seen[(size_t)i] == i;
    if (!every) {                               // (live.py's: rows of nine, in rank order)
        st.rows.clear();
        st.breaks.clear();
        for (int i = 0; i < og->n_rank; i += 9) {
            std::vector<int> row;
            for (int k = i; k < og->n_rank && k < i + 9; k++)
                row.push_back(k);
            st.rows.push_back(row);
            st.breaks.push_back({});
        }
    }
    std::lock_guard<std::mutex> lk(uorg_mu);
    u.og = og;
    u.oid = oid;
    u.st = std::move(st);
    return true;
}

void nv_host::uorgs_load()
{
    if (uorgs_path().empty())                   // (no session yet: read when there is one)
        return;
    {
        std::lock_guard<std::mutex> lk(uorg_mu);
        if (uorgs_read)
            return;
        uorgs_read = true;
    }
    sess::J d;
    const std::string path = uorgs_path();
    mine_load();
    if (path.empty() || !sess::load(path, d))
        return;
    bool converted = mine_church;
    if (const sess::J *os = d.get("organs"); os && os->is(sess::J::ARR))
        for (const sess::J &x : os->a) {
            auto u = std::make_unique<UOrgan>();
            const sess::J *id = x.get("id"), *nm = x.get("name"), *fr = x.get("frame"), *de = x.get("desc");
            if (!id || !id->is(sess::J::STR) || !de || !de->is(sess::J::OBJ))
                continue;
            u->id = id->s;
            u->name = nm && nm->is(sess::J::STR) ? nm->s : id->s;
            if (fr && fr->is(sess::J::ARR) && fr->a.size() == 2) {
                u->fp = (int)fr->a[0].d();
                u->fv = (int)fr->a[1].d();
            }
            u->desc = sess::dump(*de);
            std::string err;
            if (const sess::J *sl = x.get("slot"); sl && sl->is(sess::J::NUM))
                u->slot = (int)sl->i();
            if (const sess::J *ly = x.get("layout"); ly && ly->is(sess::J::OBJ))
                u->layout = sess::dump(*ly);
            else {                              // (saved before the layers: its record made once, written back)
                u->layout = sess::dump(legacy_layout(*de, u->fp, u->fv));
                converted = true;
            }
            {
                // (the church organ's pipes retired: Audsley's nearest, and his organ its frame)
                sess::J l2;
                if (sess::parse(u->layout, l2) && (church_retired(l2) | (u->fp == 19 && u->fv == 0))) {
                    if (u->fp == 19 && u->fv == 0)
                        u->fv = 40;
                    u->layout = sess::dump(l2);
                    converted = true;
                    fprintf(stderr, "nvlive: my organ %s: the church organ's pipes are retired -- Audsley's nearest in their place\n", u->id.c_str());
                }
            }
            if (!uorg_compile(*u, err))
                fprintf(stderr, "nvlive: my organ %s not compiled: %s\n", u->id.c_str(), err.c_str());
            {
                std::lock_guard<std::mutex> lk(uorg_mu);
                if (u->slot < 0 || u->slot >= USER_SLOTS)
                    u->slot = free_slot();
            }
            if (!layout_empty(u->layout) && !uorg_build(*u, err))
                fprintf(stderr, "nvlive: my organ %s not built: %s\n", u->id.c_str(), err.c_str());
            std::lock_guard<std::mutex> lk(uorg_mu);
            uorgs.push_back(std::move(u));
        }
    if (converted) {
        {
            std::lock_guard<std::mutex> lk(lib_mu);    // (a record made here from a church frame: its divisions')
            church_retired(mine.pipes), church_retired(mine.ranks), church_retired(mine.divisions);
        }
        mine_write();
        uorgs_write();
    }
}

bool nv_host::uorgs_write() const
{
    const std::string path = uorgs_path();
    if (path.empty())
        return false;
    sess::J d = sess::obj(), os = sess::arr();
    {
        std::lock_guard<std::mutex> lk(uorg_mu);
        for (const auto &u : uorgs) {
            if (u->gone || u->hidden)
                continue;
            sess::J o = sess::obj(), fr = sess::arr(), de;
            o.o["id"] = sess::str(u->id);
            o.o["name"] = sess::str(u->name);
            fr.a.push_back(sess::integer(u->fp));
            fr.a.push_back(sess::integer(u->fv));
            o.o["frame"] = fr;
            o.o["slot"] = sess::integer(u->slot);
            if (!u->layout.empty()) {
                sess::J ly;
                sess::parse(u->layout, ly);
                o.o["layout"] = ly;
            }
            sess::parse(u->desc, de);
            o.o["desc"] = de;                   // (kept beside its layout: an older build still plays it)
            os.a.push_back(o);
        }
    }
    d.o["organs"] = os;
    return sess::save(path, d);
}

// A USER ORGAN's REGISTRATION REMEMBERED (Ben 2026-12-05): the stops last drawn on a part
// playing it, its default -- what a file's bank select (live, as heard, best quality) draws
// where the file draws none, as a built-in organ's default registration. Read from the parts
// as the session writes them (session_state); kept in organs.json (its stops' "default")
void nv_host::uorg_remember(const sess::J &parts)
{
    if (!parts.is(sess::J::ARR))
        return;
    // (a record's stops -- a layout's, a description's -- "default" as drawn)
    auto flag = [](sess::J &d, const std::set<std::string> &on) {
        sess::J *ss = d.get("stops") ? &d.o["stops"] : nullptr;
        if (!ss || !ss->is(sess::J::ARR))
            return;
        for (sess::J &st : ss->a) {
            const sess::J *nm = st.get("name");
            if (nm && nm->is(sess::J::STR) && on.count(nm->s))
                st.o["default"] = sess::boolean(true);
            else
                st.o.erase("default");
        }
    };
    auto flag_s = [&](std::string &js, const std::set<std::string> &on) {
        sess::J d;
        if (js.empty() || !sess::parse(js, d))
            return;
        flag(d, on);
        js = sess::dump(d);
    };
    bool changed = false;
    for (const sess::J &pd : parts.a) {
        const sess::J *oj = pd.get("organ"), *dn = pd.get("drawn");
        if (!oj || !oj->is(sess::J::STR) || !dn || !dn->is(sess::J::ARR) || dn->a.empty())
            continue;
        std::set<std::string> on;
        for (const sess::J &x : dn->a)
            if (x.is(sess::J::STR))
                on.insert(x.s);
        bool here = false;
        {
            std::lock_guard<std::mutex> lk(uorg_mu);
            for (auto &u : uorgs) {
                if (u->gone || u->hidden || u->id != oj->s || !u->og)
                    continue;
                long long m = 0;
                for (int i = 0; i < u->og->n_rank && i < 63; i++)
                    if (on.count(std::string(u->og->rank[i].key, (size_t)std::max(0, u->og->rank[i].keylen))))
                        m |= 1LL << i;
                if (!m || m == u->og->default_stops)
                    continue;
                u->og->default_stops = m;
                flag_s(u->layout, on);
                flag_s(u->desc, on);
                here = changed = true;
            }
        }
        if (here) {                             // (the builder's open organ: its record likewise, kept at its next save)
            std::lock_guard<std::mutex> lk(draft_mu);
            if (draft.id == oj->s)
                flag(draft.layout, on);
        }
    }
    if (changed)
        uorgs_write();
}

// THE USER BANK FOR A RENDER (best quality: nvrender --user-organs): each built organ with its
// slot and frame, written as uorgfile.h has it. How many; -1 not written
int nv_host::uorgs_pack(const std::string &path)
{
    uorgs_load();
    std::vector<nvuo::Entry> es;
    std::vector<const OrganSpec *> os;
    std::lock_guard<std::mutex> lk(uorg_mu);
    for (const auto &u : uorgs)
        if (!u->gone && !u->hidden && u->og && u->slot >= 0 && u->slot < USER_SLOTS) {
            nvuo::Entry e;
            e.slot = u->slot, e.fp = u->fp, e.fv = u->fv, e.name = u->name;
            es.push_back(e);
            os.push_back(u->og);
        }
    if (es.empty())
        return 0;
    return nvuo::write(path, es, os) ? (int)es.size() : -1;
}

const nv_host::UOrgan *nv_host::uorg_by_id(const std::string &id)
{
    uorgs_load();
    std::lock_guard<std::mutex> lk(uorg_mu);
    for (const auto &u : uorgs)
        if (!u->gone && !u->hidden && u->id == id)
            return u.get();
    return nullptr;
}

const nv_host::UOrgan *nv_host::uorg_by_oid(int oid) const
{
    std::lock_guard<std::mutex> lk(uorg_mu);
    for (const auto &u : uorgs)
        if (u->oid == oid && oid > 0)
            return u.get();
    return nullptr;
}

int nv_host::uorg_pick(const std::string &id)
{
    uorgs_load();
    std::lock_guard<std::mutex> lk(uorg_mu);
    for (size_t i = 0; i < uorgs.size(); i++)
        if (!uorgs[i]->gone && uorgs[i]->id == id && uorgs[i]->og)
            return UORG_PICK + (int)i;
    return -1;
}

// (a new organ, or one edited: built first -- refused with the builder's words --
//  then kept, and organs.json written; an edited organ is a new build, a new oid:
//  the parts on the old one keep playing it until picked again)
bool nv_host::uorg_save(const std::string &id, const std::string &name, int fp, int fv, const std::string &desc,
                        std::string &err, std::string &id_out, const std::string &layout)
{
    uorgs_load();
    auto u = std::make_unique<UOrgan>();
    u->name = name.empty() ? std::string("My organ") : name;
    u->fp = fp;
    u->fv = fv;
    u->desc = desc;
    u->layout = layout;
    if (!layout.empty() && !uorg_compile(*u, err))
        return false;
    if (!layout_empty(layout) && !uorg_build(*u, err))     // (no stop yet: kept, not built -- nothing to play)
        return false;
    {
        std::lock_guard<std::mutex> lk(uorg_mu);
        std::string nid = id;
        for (const auto &o : uorgs)             // (its place in the user bank: its old one, else the first free)
            if (!o->gone && !o->hidden && !nid.empty() && o->id == nid)
                u->slot = o->slot;
        if (u->slot < 0)
            u->slot = free_slot();
        if (u->slot < 0) {
            err = "the user bank is full (" + std::to_string(USER_SLOTS) + " organs): delete one first";
            return false;
        }
        if (nid.empty()) {                      // (a new one: "organ-N", the first N free)
            for (int n = 1;; n++) {
                nid = "organ-" + std::to_string(n);
                bool taken = false;
                for (const auto &o : uorgs)
                    taken = taken || (!o->gone && o->id == nid);
                if (!taken)
                    break;
            }
        }
        for (auto &o : uorgs)
            if (!o->gone && o->id == nid)
                o->gone = true;                 // (the old build kept for the parts still on it)
        u->id = nid;
        id_out = nid;
        uorgs.push_back(std::move(u));
    }
    return uorgs_write() || session_path.empty();
}

bool nv_host::uorg_delete(const std::string &id)
{
    uorgs_load();
    bool found = false;
    {
        std::lock_guard<std::mutex> lk(uorg_mu);
        for (auto &o : uorgs)
            if (!o->gone && o->id == id) {
                o->gone = true;
                found = true;
            }
    }
    return found && (uorgs_write() || session_path.empty());
}

// THE MOOG a program plays under a GS variation (live._moog_class): its
// first layer's panel into pn (NV_MK_N), false if it is not one
bool nv_host::moog_pn_of(int prog, int var, double *pn) const
{
    if (prog < 0 || prog > 127)
        return false;
    long long q = 128LL * prog + 60;
    const int msb = var & 127, mp = var >> 7;
    if (msb && !E.vgs.empty()) {
        const int en = E.vgs[((size_t)(mp >= 1 && mp <= 4 ? mp : 0) * 128 + prog) * 128 + msb];
        if (en > 0 && !E.vents[en].ls.empty() && E.vents[en].ls[0][0] >= 0)
            q = NV_K_VAR + 128LL * E.vents[en].ls[0][0] + 60;
    }
    const NoteClass *k = q >= 0 && q < (long long)K.size() ? K[q] : nullptr;
    if (!k || k->moog->n_layer < 1)
        return false;
    for (int i = 0; i < NV_MK_N; i++)
        pn[i] = k->moog->L[0].pn[i];
    return true;
}

std::string nv_host::presets_path() const { return beside(session_path, "presets.json"); }
// (ui/presets_default.json beside the engine's library -- the repository's, the
// iPad app's binary, the Mac bundle's Frameworks -- else beside the program)
std::string nv_host::presets_default_path() const
{
    auto in = [](const std::string &f) {
        const size_t k = f.rfind('/');
        return (k == std::string::npos ? std::string(".") : f.substr(0, k)) + "/ui/presets_default.json";
    };
    Dl_info di;
    if (dladdr((const void *)&nv_host_presets, &di) && di.dli_fname) {
        const std::string p = in(di.dli_fname);
        if (access(p.c_str(), R_OK) == 0)
            return p;
    }
    // (a Mac app's: its Resources, beside its program's folder -- a bundle's Frameworks hold code only)
    const std::string self = nv_self_exe();
    const size_t k = self.rfind('/');
    if (k != std::string::npos) {
        const std::string r = self.substr(0, k) + "/../Resources/ui/presets_default.json";
        if (access(r.c_str(), R_OK) == 0)
            return r;
    }
    return in(self);
}
bool nv_host::presets_read(sess::J &d, std::set<std::string> *defaults, std::set<std::string> *mine) const
{
    d = sess::obj();
    sess::J df, u;
    if (sess::load(presets_default_path(), df) && df.is(sess::J::OBJ))
        for (const auto &kv : df.o) {
            d.o[kv.first] = kv.second;
            if (defaults)
                defaults->insert(kv.first);
        }
    if (!session_path.empty() && sess::load(presets_path(), u) && u.is(sess::J::OBJ))
        for (const auto &kv : u.o) {
            d.o[kv.first] = kv.second;
            if (mine)
                mine->insert(kv.first);
        }
    return !d.o.empty();
}
std::string nv_host::scenes_path() const { return beside(session_path, "scenes.json"); }

static std::string cc_text(int ch, int c, int v)
{
    return "control_change channel=" + std::to_string(ch) + " control=" + std::to_string(c) + " value="
           + std::to_string(std::max(0, std::min(127, v))) + " time=0";
}

// live._rpn_events: an RPN set, then the null RPN
static void rpn_text(std::vector<std::string> &ev, int ch, int lsb, int msb_val, int lsb_val)
{
    ev.push_back(cc_text(ch, 101, 0));
    ev.push_back(cc_text(ch, 100, lsb));
    ev.push_back(cc_text(ch, 6, msb_val));
    if (lsb_val >= 0)
        ev.push_back(cc_text(ch, 38, lsb_val));
    ev.push_back(cc_text(ch, 101, 127));
    ev.push_back(cc_text(ch, 100, 127));
}

// a channel's controller matrix out of the engine (nv_part_cmx): a reset's
// where nothing set it; false where the channel has none
static bool cmx_take(void *part, int ch, nv::Cmx &m)
{
    static thread_local int src[512], col[512], cc[2];
    static thread_local double dep[512];
    const int n = nv_part_cmx(part, ch, src, col, dep, 512, cc);
    m = nv::Cmx();
    if (n < 0)
        return false;
    m.gs.clear();
    for (int i = 0; i < n; i++)
        m.gs.push_back({{src[i], col[i]}, dep[i]});
    m.cc1 = cc[0];
    m.cc2 = cc[1];
    return true;
}

static std::string sysex_text(const std::vector<uint8_t> &d)
{
    std::string t = "sysex data=(";
    for (size_t i = 0; i < d.size(); i++)
        t += (i ? "," : "") + std::to_string(d[i]);
    return t + ") time=0";
}

// THE CONTROLLER MATRIX of channel ch as in effect (live.cmx_state), read
// between two blocks
bool nv_host::cmx_read(int ch, nv::Cmx &m)
{
    struct Got {
        nv::Cmx m;
        std::atomic<bool> done{false};
    };
    auto got = std::make_shared<Got>();
    auto take = [this, got, ch](long long) {
        cmx_take(part, ch, got->m);
        got->done = true;
    };
    if (scene_inline)
        take(0);
    else
        post(take);
    for (int i = 0; i < 200 && !got->done && !stopping(); i++)
        std::this_thread::sleep_for(std::chrono::milliseconds(1));
    if (!got->done)
        return false;
    m = got->m;
    return true;
}

// THE CHANNELS CARD's state (nv_part_chanview), read between two blocks without
// waiting: the snapshot last taken handed back, the next one asked for (inline
// when the audio is not running); the first one waited for, up to 100 ms
std::vector<double> nv_host::chan_view()
{
    auto take = [this](long long) {
        std::vector<double> v((size_t)NV_HCH * NV_CV_N);
        nv_part_chanview(part, v.data());
        {
            std::lock_guard<std::mutex> lk(cv_mu);
            cv_now.swap(v);
        }
        cv_asked = false;
    };
    if (scene_inline)
        take(0);
    else if (!cv_asked.exchange(true))
        post(take);
    // (the first: waited for, a block or so -- the card opens with them)
    for (int i = 0; i < 100 && !stopping(); i++) {
        {
            std::lock_guard<std::mutex> lk(cv_mu);
            if (!cv_now.empty())
                return cv_now;
        }
        std::this_thread::sleep_for(std::chrono::milliseconds(1));
    }
    std::lock_guard<std::mutex> lk(cv_mu);
    return cv_now;
}

// THE USER DRUM SETS as set (live.udrum_state: the host's copy), read
// between two blocks
bool nv_host::udrum_read(panel::Host::USets &u)
{
    struct Got {
        panel::Host::USets u;
        std::atomic<bool> done{false};
    };
    auto got = std::make_shared<Got>();
    auto take = [this, got](long long) {
        got->u = huset;
        got->done = true;
    };
    if (scene_inline)
        take(0);
    else
        post(take);
    for (int i = 0; i < 200 && !got->done && !stopping(); i++)
        std::this_thread::sleep_for(std::chrono::milliseconds(1));
    if (!got->done)
        return false;
    u = got->u;
    return true;
}

// a user drum set's setting as a sequencer sends it (live.udrum_send: GS 21
// dp rr), into the input -- the host's own path, its template asked
void nv_host::udrum_queue(int s, int key, int code, int v)
{
    const uint8_t a = 0x21, b = (uint8_t)(((s & 1) << 4) | (code & 15)), c = (uint8_t)(key & 127),
                  d = (uint8_t)std::max(0, std::min(127, v));
    std::vector<uint8_t> x{0x41, 0x10, 0x42, 0x12, a, b, c, d, (uint8_t)((128 - (a + b + c + d) % 128) % 128)};
    enqueue(Midi{6, 0, 0, 0, x});
}

// THE SCENE NOW (live.scene_from), in mido's text form: the captured
// controls as they reached the part, then each channel's sound controllers,
// its tuning RPNs and mono, read from the engine between two blocks -- the
// last one taken when the audio is not running. An organ's mod wheel (the
// crescendo: its registration is the part's drawn stops) left out
std::vector<std::string> nv_host::scene_now()
{
    struct Got {
        std::vector<double> st = std::vector<double>(16 * 13, 0.0);
        std::map<std::pair<int, int>, int> latch;
        std::map<int, nv::Cmx> cmx;
        std::atomic<bool> done{false};
    };
    auto got = std::make_shared<Got>();
    auto take = [this, got](long long) {
        nv_part_chanstate(part, got->st.data());
        got->latch = chanlatch;
        for (int ch = 0; ch < 16; ch++) {
            nv::Cmx m;
            if (cmx_take(part, ch, m))
                got->cmx[ch] = m;
        }
        got->done = true;
    };
    if (scene_inline)
        take(0);
    else
        post(take);
    for (int i = 0; i < 200 && !got->done && !stopping(); i++)
        std::this_thread::sleep_for(std::chrono::milliseconds(1));
    if (!got->done)
        return scene_cached;
    const int sp = shown_program;
    const bool cres = sp < 128 && !E.stops[sp].names.empty();
    std::vector<std::string> ev;
    for (const auto &kv : got->latch) {
        const int ch = kv.first.first, c = kv.first.second;
        if (c == 1 && cres && (pats[0].channel < 0 || pats[0].channel == ch))
            continue;
        ev.push_back(cc_text(ch, c, kv.second));
    }
    static const int SND_BY_NAME[8] = {73, 74, 75, 72, 71, 78, 77, 76};    // (attack .. vib_rate: sorted by name)
    for (int ch = 0; ch < 16; ch++) {
        const double *o = got->st.data() + 13 * ch;
        for (int c : SND_BY_NAME)
            if (o[c - 71] != 0.0)
                ev.push_back(cc_text(ch, c, (int)std::nearbyint(o[c - 71] * 64.0 + 64.0)));
        if (o[8] >= 0.0) {
            int msb = (int)o[8], lsb = (int)std::nearbyint((o[8] - msb) * 100.0);
            rpn_text(ev, ch, 0, msb, lsb ? lsb : -1);
        }
        if (o[9] != 0.0) {
            int code = std::max(0, std::min(16383, (int)std::nearbyint(o[9] / 100.0 * 8192.0) + 8192));
            rpn_text(ev, ch, 1, code >> 7, code & 127);
        }
        if (o[10] != 0.0)
            rpn_text(ev, ch, 2, std::max(0, std::min(127, (int)std::nearbyint(o[10]) + 64)), -1);
        if (o[11] >= 0.0) {
            int msb = (int)std::floor(o[11] / 100.0), lsb = (int)std::nearbyint((o[11] - msb * 100.0) / (100.0 / 128.0));
            rpn_text(ev, ch, 5, msb, lsb ? lsb : -1);
        }
        if (o[12] != 0.0)
            ev.push_back(cc_text(ch, 126, 1));
    }
    // THE CONTROLLER MATRIX: each channel's, as the exclusives that set it
    // from a reset's (ctrlmatrix.scene_messages)
    for (const auto &kv : got->cmx)
        for (const auto &d : nv::cmx_scene(kv.first, kv.second))
            ev.push_back(sysex_text(d));
    scene_cached = ev;
    return ev;
}

// A SCENE PUT BACK (live.recall_scene): its events past the routes (they are
// already what the part received), mono changed only where it differs (both
// mode messages carry an All Sounds Off), a channel the scene leaves
// polyphonic put back to poly; an organ's mod wheel never replayed
int nv_host::scene_recall(const std::vector<std::string> &events)
{
    std::vector<std::array<int, 3>> cc;
    std::vector<std::vector<uint8_t>> sx;       // (the controller matrix's exclusives)
    for (const auto &e : events) {
        int ch, c, v;
        if (sscanf(e.c_str(), "control_change channel=%d control=%d value=%d", &ch, &c, &v) == 3)
            cc.push_back({ch & 31, c, v});      // (port B's stay port B's)
        else if (!e.compare(0, 12, "sysex data=(")) {
            std::vector<uint8_t> d;
            const char *p = e.c_str() + 12;
            while (*p && *p != ')') {
                char *end;
                const long b = strtol(p, &end, 10);
                if (end == p)
                    break;
                d.push_back((uint8_t)std::max(0L, std::min(127L, b)));
                p = *end == ',' ? end + 1 : end;
            }
            sx.push_back(d);
        }
    }
    const int sp = shown_program;
    const bool cres = sp < 128 && !E.stops[sp].names.empty();
    const int pch = pats[0].channel;
    post([this, cc, cres, pch, sx](long long) {
        // the scene's exclusives (live.inject's), then a matrix it does not
        // name back to a reset's (ctrlmatrix.undo_messages)
        std::vector<std::vector<uint8_t>> undo;
        for (int ch = 0; ch < 16; ch++) {
            nv::Cmx m;
            if (cmx_take(part, ch, m))
                for (auto &d : nv::cmx_undo(ch, m, sx))
                    undo.push_back(d);
        }
        double st[16 * 13];
        nv_part_chanstate(part, st);
        bool want_mono[32] = {};
        for (const auto &m : cc)
            if (m[1] == 126)
                want_mono[m[0]] = true;
        for (const auto &m : cc) {
            if (m[1] == 1 && cres && (pch < 0 || pch == m[0]))
                continue;
            if (m[1] == 126 || m[1] == 127) {
                if (m[0] >= 16 || (m[1] == 126) != (st[13 * m[0] + 12] != 0.0))     // (port B's: sent as it is)
                    engine_event(2, m[0], m[1], m[2]);
                continue;
            }
            engine_event(2, m[0], m[1], m[2]);
        }
        for (int ch = 0; ch < 16; ch++)
            if (st[13 * ch + 12] != 0.0 && !want_mono[ch])
                engine_event(2, ch, 127, 0);
        for (const auto &d : sx)                // (after the controls, as the scene lists them)
            nv_part_sysex(part, d.data(), (int)d.size());
        for (const auto &d : undo)
            nv_part_sysex(part, d.data(), (int)d.size());
    });
    int n = (int)sx.size();
    for (const auto &m : cc)
        n += !(m[1] == 1 && cres && (pch < 0 || pch == m[0]));
    return n;
}

// A SETUP TAKEN (live.apply_preset): a session's at the start (the part's
// program already taken, the routes already the router's), or a preset's
// while playing -- then the parts set again (every one but the first and the
// drums nvlive keeps beside it taken away, the first's program asked for,
// the rest added), the routes replaced, the tuner switched; the stops for
// the first part's organ once it is in
void nv_host::apply_setup(const sess::J &setup, bool at_start)
{
    uorgs_load();                               // (the user bank's organs, before a bank select asks for one on the block's thread)
    const sess::J *x;
    const sess::J &session = setup;         // (the code below reads it by the session's name)
    if (!at_start) {
        // THE PARTS AWAY: all but the first and the drums kept beside it
        std::vector<size_t> away;
        {
            std::lock_guard<std::mutex> lk(parts_mu);
            for (size_t i = 0; i < pats.size(); i++)
                if (!pats[i].gone && pats[i].pi != 0 && pats[i].pid != 2 && pats[i].pid != 3
                    && (apply_unit < 0 || pats[i].channel == apply_unit))      // (a unit's state: its own parts alone)
                    away.push_back(i);
        }
        std::string why;
        for (size_t i : away)
            part_delete(i, why);
        if (apply_unit < 0 || apply_unit_globals) {     // (what every track shares: the unit that sets it, alone)
        // ...THE ROUTES REPLACED (--pedal-key's own kept)
        if ((x = setup.get("routes")) && x->is(sess::J::ARR)) {
            std::vector<std::array<int, 7>> rs;
            for (const sess::J &r : x->a) {
                std::array<int, 7> a;
                if (route_args(r, a))
                    rs.push_back(a);
            }
            const size_t had = E.routes.size() + (pks.empty() ? 0 : 1);
            std::vector<std::array<int, 7>> all = rs;
            if (!pks.empty())
                all.push_back(pedal_route);
            post([this, had, all](long long) {
                for (size_t q = had; q-- > 0;)
                    nv_rt_del(router, (int)q);
                for (const auto &a : all)
                    nv_rt_add(router, a[0], a[1], a[2], a[3], a[4], a[5], a[6]);
            });
            E.routes = rs;
            routes_replaced = all;
        }
        // ...THE EASTERN TUNING (live.apply_preset: before the parts it tunes)
        const sess::J *ea = setup.get("eastern");
        if (ea && (ea->is(sess::J::STR) || ea->is(sess::J::NUL))) {
            std::string want = ea->is(sess::J::STR) ? ea->s : std::string(), cur;
            {
                std::lock_guard<std::mutex> lk(bmu);
                cur = east_req_set ? east_asked : east_now;
            }
            if (want != cur)
                set_eastern(want);
        }
        // ...NATURAL TUNINGS (absent: on)
        {
            const sess::J *nt = setup.get("natural_tunings");
            const bool want = !(nt && nt->is(sess::J::BOOL) && !nt->b);
            bool cur;
            {
                std::lock_guard<std::mutex> lk(bmu);
                cur = nat_asked;
            }
            if (want != cur || natural_aside)       // (a session loaded: a reset's setting aside ends)
                set_natural(want);
            vel_nat_req.store(true);                // (...and General MIDI's velocity law with it)
        }
        // ...CONCERT PITCH (absent: each tuning's own A)
        {
            const sess::J *cp = setup.get("concert_pitch");
            const double want = cp && cp->is(sess::J::NUM) && cp->d() > 0 ? cp->d() : 0.0;
            double cur;
            {
                std::lock_guard<std::mutex> lk(bmu);
                cur = pitch_req >= 0 ? pitch_req : pitch_asked;
            }
            if (want != cur)
                set_pitch(want);
        }
        // ...THE TUNER (the first part's, live's per part; nvlive's one)
        const sess::J *ps = setup.get("parts");
        const sess::J *tn = ps && ps->is(sess::J::ARR) && !ps->a.empty() ? ps->a[0].get("tuner") : nullptr;
        if (tn && tn->is(sess::J::STR) && !tn->s.empty()) {
            std::string cur;
            {
                std::lock_guard<std::mutex> lk(bmu);
                cur = tuner_now;
            }
            if (tn->s != cur)
                set_tuner(tn->s);
        }
        }
    }
    static const char *KEYS[6] = {"master_db", "headroom_db", "thresh", "bend_range", "mod_cents", "press_db"};
    for (int i = 0; i < 6; i++)
        if ((x = session.get(KEYS[i])) && x->is(sess::J::NUM)) {
            double v = std::max(panel::GLOBAL_RANGE[i][0], std::min(panel::GLOBAL_RANGE[i][1], x->d()));
            if (v != gval[i])
                set_global(i, v);
        }
    if ((x = session.get("rubato")) && x->is(sess::J::BOOL))
        rub_wish = x->d() != 0.0;               // (borrowed time: on unless the session turned it off)
    if ((x = session.get("language")) && x->is(sess::J::STR)) {
        std::lock_guard<std::mutex> lk(lang_mu);
        lang = x->s;
    }
    if ((x = session.get("ui")) && x->is(sess::J::OBJ)) {
        std::lock_guard<std::mutex> lk(lang_mu);
        ui = *x;
    }
    if (at_start && (x = session.get("voice_defaults")) && x->is(sess::J::OBJ)) {     // (the session's: a preset leaves them)
        std::lock_guard<std::mutex> lk(vd_mu);
        voice_defaults = *x;
    }
    if ((x = session.get("spectra_fast")) && x->is(sess::J::BOOL)) {   // (the Spectra-Tone's rocker, as left)
        const int sf = x->d() != 0.0 ? 1 : 0;
        post([this, sf](long long) { nv_part_set_spectra_fast(part, sf); });
    }
    if ((x = session.get("stand_in_ms")) && x->is(sess::J::NUM) && x->d() != gval[NV_G_STAND_IN])
        set_global(NV_G_STAND_IN, x->d());      // (a held note's stand-in after, ms: 0 none)
    if ((x = session.get("messenger_firmware")) && x->is(sess::J::STR)        // THE MESSENGER's CHART (live's)
        && (x->s == "pre-1.0.7") != msgr_pre107) {
        msgr_pre107 = x->s == "pre-1.0.7";
        const double v = msgr_pre107 ? 1.0 : 0.0;
        post([this, v](long long) { nv_part_set(part, 9, v); });
    }
    if ((x = session.get("controls")) && x->is(sess::J::ARR)) {        // THE ON-SCREEN CONTROLS (live's)
        screen_controls.clear();
        for (const sess::J &c : x->a) {
            const sess::J *k = c.get("key"), *ch = c.get("channel"), *v = c.get("value"), *hk = c.get("hotkey");
            if (!k)
                continue;
            int key;
            if (k->is(sess::J::NUM))
                key = (int)k->i();
            else if (k->is(sess::J::STR) && (k->s == "mono" || k->s == "bend" || k->s == "pressure"))
                key = k->s == "mono" ? -3 : k->s == "bend" ? -1 : -2;
            else
                continue;
            if (!panel::control_label(key))
                continue;                       // (not the catalogue's)
            panel::ScreenControl sc;
            sc.key = key;
            sc.channel = ch && ch->is(sess::J::NUM) ? (int)ch->i() & 15 : -1;
            sc.value = v && v->is(sess::J::NUM) ? (int)v->i() : panel::control_default(key);
            sc.hotkey = hk && hk->is(sess::J::STR) && hk->s.size() == 1 ? (unsigned char)hk->s[0] : 0;
            screen_controls.push_back(sc);
        }
    }
    if ((x = session.get("std_map")) && x->is(sess::J::NUM))           // THE STANDARD (live.std_map)
        set_global(13, x->d());
    if ((x = session.get("mod_rate")) && x->is(sess::J::NUM)) {       // (the host's ninth: live.mod_rate)
        double v = std::max(panel::GLOBAL_RANGE[9][0], std::min(panel::GLOBAL_RANGE[9][1], x->d()));
        if (v != gval[9])
            set_global(9, v);
    }
    // THE MIDI INPUTS (live.saved_inputs): the session's, those plugged in
    // now -- by device name, before any colon (live's "USB Midi:USB Midi MIDI
    // 1" is our "USB Midi") -- unless --port or --midi named one
    if (at_start && !cli_port && (x = session.get("midi_inputs")) && x->is(sess::J::ARR) && !x->a.empty()) {
        auto devname = [](std::string n) {
            n = n.substr(0, n.find(':'));
            while (!n.empty() && n.back() == ' ')
                n.pop_back();
            for (char &ch : n)
                ch = (char)tolower((unsigned char)ch);
            return n;
        };
        std::vector<std::pair<std::string, std::string>> w;
        for (const auto &d : midi_devices())
            for (const auto &j : x->a)
                if (j.is(sess::J::STR) && devname(j.s) == devname(d.second)) {
                    w.push_back(d);
                    break;
                }
        if (!w.empty())
            ins.set(w);
    }
    if ((x = session.get("room")) && x->is(sess::J::STR))
        for (size_t q = 0; q < E.rooms.size(); q++)
            if (E.rooms[q].name == x->s && (int)q != room_idx)
                set_global(8, (double)q);           // (the builder's: every patch built again in it)
    if ((x = session.get("efx")) && x->is(sess::J::OBJ)) {
        auto send = [&](char kind, int a, int b) {
            std::vector<uint8_t> m = panel::efx_message(kind, a, b);
            post([this, m](long long) { nv_part_sysex(part, m.data(), (int)m.size()); });
        };
        const sess::J *t = x->get("type");
        if (t && t->is(sess::J::ARR) && t->a.size() == 2)
            send('t', (int)t->a[0].i(), (int)t->a[1].i());
        for (const char *k : {"p", "send", "ctl"})
            if (const sess::J *l = x->get(k))
                for (const sess::J &kv : l->a)
                    if (kv.is(sess::J::ARR) && kv.a.size() == 2)
                        send(k[0] == 'p' ? 'p' : 's', (int)kv.a[0].i(), (int)kv.a[1].i());
        std::vector<int> want;
        if (const sess::J *l = x->get("parts"))
            for (const sess::J &c : l->a)
                want.push_back((int)c.i());
        for (int ch = 0; ch < 32; ch++)         // (port B's parts too: 16-31)
            send('c', ch, std::find(want.begin(), want.end(), ch) != want.end());
    }
    // THE USER DRUM SETS (live.udrum_recall): each setting sent again
    if ((x = session.get("user_drums")) && x->is(sess::J::ARR))
        for (const sess::J &r : x->a)
            if (r.is(sess::J::ARR) && r.a.size() == 4)
                udrum_queue((int)r.a[0].i(), (int)r.a[1].i(), (int)r.a[2].i(), (int)r.a[3].i());
    // THE SEQUENCER's pattern (eucseq.h): as kept, stopped
    if ((x = session.get("seq")) && x->is(sess::J::OBJ)) {
        {
            std::lock_guard<std::mutex> lk(seq_mu);
            seq_state = nv::seq_default();
            nv::seq_from(seq_state, *x);
            seq_state.on = 0;
        }
        seq_apply();
    }
    // THE PARTS (live.Part.to_dict's): the first's place, level and mute on
    // the part; each after it added -- a drum set on channel 10 the drums
    // nvlive keeps beside the part (its own, not live's: never written back)
    const sess::J *parts = session.get("parts");
    if (parts && parts->is(sess::J::ARR))
        for (size_t k = 0; k < parts->a.size(); k++) {
            const sess::J &pd = parts->a[k];
            if (!pd.is(sess::J::OBJ))
                continue;
            auto num = [&](const char *key, double dflt) {
                const sess::J *v = pd.get(key);
                return v && v->is(sess::J::NUM) ? v->d() : dflt;
            };
            const sess::J *chv = pd.get("channel"), *dv = pd.get("drums"), *mv = pd.get("muted");
            PartSpec sp;
            sp.program = (int)num("program", 0) & 127;
            sp.var = (int)num("bank", 0);
            sp.drums = dv && dv->d() != 0.0;
            // (a map's own set: found again by its map and program -- 128 + j, or the
            //  capital's where this export has no such set)
            const int base = sp.program;
            sp.map = sp.drums ? std::max(0, (int)num("map", 0)) : 0;
            if (sp.map > 0)
                sp.program = kit_in_map(base, sp.map);
            sp.channel = chv && chv->is(sess::J::NUM) ? (int)chv->i() & 31 : -1;      // (16-31: a two-port file's port B)
            // (a unit's state: every part of it on the unit's channel; the first onto the rig's
            //  first part only where the unit holds that)
            const bool first = k == 0 && (apply_unit < 0 || apply_unit_first);
            if (apply_unit >= 0)
                sp.channel = apply_unit;
            if (const sess::J *kb = sp.channel >= 0 && apply_unit < 0 ? pd.get("keyboards") : nullptr)  // (an organ console's: live's Part.keyboards)
                if (kb->is(sess::J::ARR))
                    for (const sess::J &x : kb->a)
                        if (x.is(sess::J::NUM) && sp.kbd.size() < 6)
                            sp.kbd.push_back(x.i() < 0 ? -1 : (int)x.i() & 31);
            if (!sp.kbd.empty())
                sp.kbd[0] = sp.channel;
            sp.keyboard = sp.drums ? -1 : (int)num("keyboard", -1);     // (a keyboard part: its keyboard on the console)
            sp.lo = std::max(0, std::min(127, (int)num("lo", 0)));
            sp.hi = std::max(sp.lo, std::min(127, (int)num("hi", 127)));
            sp.tr = std::max(-48, std::min(48, (int)num("transpose", 0)));
            sp.level = std::max(panel::LEVEL_DB_MIN, std::min(panel::LEVEL_DB_MAX, num("level_db", 0.0)));
            sp.muted = mv && mv->d() != 0.0;
            {                                   // its fixed touch (live's part.fixed_touch; absent, the patch's way)
                const sess::J *ft = pd.get("fixed_touch");
                sp.fixed = ft && (ft->is(sess::J::BOOL) || ft->is(sess::J::NUM)) ? (ft->d() != 0.0 ? 1 : 0) : -1;
                const sess::J *ro = pd.get("rotary");   // (its rotary heard: live's Part.rotary, "room" or "mics")
                sp.rot_mode = ro && ro->is(sess::J::STR) ? (ro->s == "mics" ? 1 : ro->s == "room" ? 0 : -1) : -1;
                const sess::J *rs = pd.get("rotary_spread");    // (...degrees; absent, the default)
                sp.rot_sep = rs && rs->is(sess::J::NUM) ? std::max(0.0, std::min(180.0, rs->d())) * M_PI / 180.0 : -1.0;
                const sess::J *cb = pd.get("cabinet");  // (its cabinet, chosen: live's Part.cab by name; absent, none)
                sp.cab = cb && cb->is(sess::J::STR) ? cab_index(cb->s) : -1;
                const sess::J *pu = pd.get("pickup");   // (...its pickup: live's Part.pk by name)
                sp.pk = pu && pu->is(sess::J::STR) ? pk_index(pu->s) : -1;
                if (!sp.drums)
                    sp.var = with_cab(sp.program, sp.var, std::max(0, sp.cab), std::max(0, sp.pk));
                // ITS KNOBS (a piano's: piano_knobs.NAMES, each in its units), the
                // setting's id over its key's bit 20 -- an added part's patch built through it
                if (const sess::J *vo = pd.get("voicing"))     // (a kit's too: its knobs, relative)
                    if (vo->is(sess::J::OBJ))
                        for (int vi = 0; vi < NV_VK_N; vi++)
                            if (const sess::J *x = vo->get(VK_NAMES[vi]))
                                if (x->is(sess::J::NUM)) {
                                    sp.vk[(size_t)vi] = x->d();
                                    sp.vmask |= NV_VK_BIT(vi);
                                }
                // ITS NATURAL VOICE (a synth's: native/natural.h) -- each natural
                // knob's x, and the panel knobs set by hand; the panel's own
                // values come with "synth"
                if (const sess::J *nv = sp.drums ? nullptr : pd.get("natural"))
                    if (nv->is(sess::J::OBJ))
                        for (const auto &kv : nv->o)
                            if (kv.second.is(sess::J::NUM) && kv.second.d() != 0.0)
                                sp.nat[kv.first] = kv.second.d();
                if (const sess::J *nh = sp.drums ? nullptr : pd.get("natural_hand"))
                    if (nh->is(sess::J::ARR))
                        for (const sess::J &x : nh->a)
                            if (x.is(sess::J::STR) && panel::mk_index(x.s.c_str()) >= 0)
                                sp.hand.insert(panel::mk_index(x.s.c_str()));
                // ...AND ITS OWN TUNING (live's Part.own_tuner: absent, its voice's), in the same id
                if (const sess::J *ot = sp.drums ? nullptr : pd.get("own_tuner"))
                    if (ot->is(sess::J::STR))
                        sp.own = ot->s;
                // ...AND A USER ORGAN (organs.json's, by id) in place of its frame's: in the same id
                int oid = 0;
                if (const sess::J *og = sp.drums ? nullptr : pd.get("organ"); og && og->is(sess::J::STR)) {
                    const UOrgan *u = uorg_by_id(og->s);
                    if (u && u->og && u->fp == (sp.program & 127) && u->fv == (sp.var & 4095))
                        oid = u->oid;
                    else
                        fprintf(stderr, "nvlive: my organ %s: %s -- its frame plays\n", og->s.c_str(),
                                u ? "built on another frame" : "not in organs.json");
                }
                sp.oid = oid;
                if (sp.vmask || !sp.own.empty() || oid) {
                    const int vid = voicing_vid(sp.program, sp.var, sp.vk, sp.vmask, sp.own, sp.drums, oid);
                    if (vid > 0)
                        sp.var = with_voice(sp.var, vid);
                }
                const sess::J *dr = pd.get("drive");    // (an organ's drive knob: live's Part.drive; absent, the voice's)
                sp.drive = dr && dr->is(sess::J::NUM) ? std::max(0.0, dr->d()) : -1.0;
                const sess::J *cm = pd.get("cc_map");   // (a Messenger read on it: nvlive reads one on every part)
                if (cm && cm->is(sess::J::STR) && cm->s == "messenger" && !msgr_reads)
                    messenger_reading(true);
            }
            // ITS KNOBS (live.Part's synth, synth_b): by moog.PANEL's names, in
            // the measured Messenger's units (synth_units 6) -- older ones live
            // converts once on load, which nvlive leaves to it
            {
                const sess::J *su = pd.get("synth_units");
                const int units = su && su->is(sess::J::NUM) ? (int)su->i() : 1;
                bool any = false;
                for (int lay = 0; lay < 2; lay++) {
                    const sess::J *sy = pd.get(lay ? "synth_b" : "synth");
                    if (!sy || !sy->is(sess::J::OBJ))
                        continue;
                    for (const auto &kv : sy->o) {
                        const int mk = panel::mk_index(kv.first.c_str());
                        if (mk >= 0 && (kv.second.is(sess::J::NUM) || kv.second.is(sess::J::BOOL))) {
                            sp.syn[lay][mk] = kv.second.d();
                            any = true;
                        }
                    }
                }
                if (any && units < 6) {
                    fprintf(stderr, "nvlive: part %zu's knobs are in older units (synth_units %d): left as the patch's "
                                    "-- open the session in live.py once to convert them\n", k + 1, units);
                    sp.syn[0].clear();
                    sp.syn[1].clear();
                }
            }
            if (first) {                       // (its natural voice: for the program it is to play)
                std::lock_guard<std::mutex> lk(parts_mu);
                if (!pats.empty()) {
                    pats[0].nat = sp.nat;
                    pats[0].hand = sp.hand;
                    pats[0].nat_prog = sp.drums ? -1 : sp.program;
                    pats[0].nat_var = sp.var & 4095;
                }
            }
            if (first) {                       // (its knobs, behind its program: posted after its swap)
                for (int lay = 0; lay < 2; lay++)
                    for (const auto &kv : sp.syn[lay]) {
                        const int mk = kv.first, l = lay;
                        const double v = kv.second;
                        post([this, l, mk, v](long long) { nv_part_synth_set_later(part, pats[0].pi, l, mk, v); });
                    }
            }
            if (first && sp.oid && at_start) { // (a user organ: its whole key asked, knobs and organ in its id)
                const int p = sp.program, v = sp.var;
                post([this, p, v](long long) {
                    if (!pats.empty() && !pats[0].is(p, false, v))
                        ask(0, p, false, v);
                });
            }
            if (first) {                       // (at the start its program is the part's already)
                part_set(0, sp.channel, sp.lo, sp.hi, sp.tr, sp.level, sp.muted);
                part_keyboards(0, sp.kbd);
                if (at_start && sp.program >= 128)      // (...but a map's own set: picked, its knobs posted after)
                    pick_row(0, 128 + base, sp.map);
                part_touch(0, sp.fixed);
                part_rotary(0, sp.rot_mode, sp.rot_sep);
                if (at_start) {                 // (its cabinet and pickup: at the start, their own rebuild --
                    {                           //  else after the pick below, which puts them back to its own)
                        std::lock_guard<std::mutex> lk(parts_mu);
                        pats[0].cab = sp.cab;
                        pats[0].pk = sp.pk;
                    }
                    if (sp.cab >= 0 && !sp.drums)
                        set_cabinet(0, sp.cab);
                    if (sp.pk >= 0 && !sp.drums)
                        set_pickup(0, sp.pk);
                    if (sp.vmask)
                        set_voicings(0, sp.vk, sp.vmask);
                    if (!sp.own.empty() && !sp.drums)
                        set_part_tuner(0, sp.own);
                }
                if (at_start)                   // (else after the pick's swap, below: a new program clears it)
                    part_drive(0, sp.drive);
                if (!at_start) {
                    int code = (sp.drums ? 128 : 0) + (sp.drums ? base : sp.program);
                    for (size_t j = 0; j < E.vpv.size() && sp.var && !sp.drums; j++)
                        if (E.vpv[j][0] == sp.program && E.vpv[j][1] == (sp.var & 4095))
                            code = 256 + (int)j;
                    if (const UOrgan *u = sp.oid ? uorg_by_oid(sp.oid) : nullptr)    // (a user organ: its own pick)
                        code = std::max(code, uorg_pick(u->id));
                    pick_row(0, code, sp.drums && sp.map > 0 ? sp.map : -1);
                    if (sp.cab >= 0 && !sp.drums)       // (posted after the pick: its program on its way)
                        set_cabinet(0, sp.cab);
                    if (sp.pk >= 0 && !sp.drums)
                        set_pickup(0, sp.pk);
                    if (sp.vmask)
                        set_voicings(0, sp.vk, sp.vmask);
                    if (!sp.own.empty() && !sp.drums)
                        set_part_tuner(0, sp.own);
                    if (sp.drive >= 0.0) {      // (its drive knob, behind the swap that brings its program in)
                        const double dv = sp.drive;
                        {
                            std::lock_guard<std::mutex> lk(parts_mu);
                            pats[0].drive = dv;
                        }
                        post([this, dv](long long) { nv_part_drive_later(part, pats[0].pi, dv); });
                    }
                }
                continue;
            }
            size_t beside = pats.size();
            for (size_t i = 0; i < pats.size(); i++)
                if (pats[i].pid == 2 && sp.drums && sp.channel == 9)
                    beside = i;
            if (beside < pats.size()) {
                part_set(beside, 9, sp.lo, sp.hi, sp.tr, sp.level, sp.muted);
                pick_row(beside, 128 + base, sp.map > 0 ? sp.map : -1);
                continue;
            }
            sp.excl = sp.channel < 0 ? pats[0].excl : 0u;
            if (sp.drums)
                sp.var = 0;
            if (const sess::J *dn = sp.drums ? nullptr : pd.get("drawn"))     // (its stops: once its organ is in)
                if (dn->is(sess::J::ARR)) {
                    std::vector<std::string> rk;    // (its ranks' names today: an old name renamed, rank_rename)
                    if (const OrganSpec *og = organ_of(sp.program & 127, sp.var))
                        for (int r = 0; r < og->n_rank; r++)
                            rk.push_back(og->rank[r].key);
                    for (const sess::J &n : dn->a)
                        if (n.is(sess::J::STR))
                            sp.drawn.push_back(rank_rename(n.s, rk));
                }
            part_add(sp);
        }
    // THE ORGAN's STOPS: drawn as the part's were (parts[0].drawn, by name) --
    // now if the organ is in, else once it is swapped in (pending_drawn)
    if (parts && parts->is(sess::J::ARR) && !parts->a.empty() && (apply_unit < 0 || apply_unit_first)) {
        const sess::J *dn = parts->a[0].get("drawn"), *pg = parts->a[0].get("program"), *dv = parts->a[0].get("drums");
        const int want_p = pg && pg->is(sess::J::NUM) ? (int)pg->i() & 127 : -1;
        // (its organ's ranks, its VARIATION's where it is one -- the 60's organs are
        //  bank 16's: their tabs, not the Drawbar Organ's, E.stops_for)
        const sess::J *bk = parts->a[0].get("bank");
        const int want_v = bk && bk->is(sess::J::NUM) ? (int)bk->i() & 4095 : 0;
        const auto *wst = want_p >= 0 ? E.stops_for(want_p, want_v) : nullptr;
        bool mine = false;                      // (a user organ's: its own stops, once it is swapped in)
        int mine_oid = 0;
        if (const sess::J *og = parts->a[0].get("organ"); og && og->is(sess::J::STR))
            if (const UOrgan *u = uorg_by_id(og->s); u && u->og && u->fp == want_p && u->fv == want_v) {
                wst = &u->st;
                mine = true;
                mine_oid = u->oid;
            }
        if (dn && dn->is(sess::J::ARR) && wst && !(dv && dv->d() != 0.0) && !wst->names.empty()) {
            const auto &names = wst->names;
            std::vector<char> want(names.size(), 0);
            for (size_t ri = 0; ri < names.size(); ri++)
                for (const sess::J &n : dn->a)
                    want[ri] = want[ri] || (n.is(sess::J::STR) && rank_rename(n.s, names) == names[ri]);   // (old names too)
            if (want_p == shown_program && !mine)
                post([this, want](long long) { nv_part_set_drawn(part, 0, want.data(), (int)want.size()); });
            // ...and its COUPLER SWITCHES (live's from_dict "couplers"), its organ in
            const sess::J *cj = parts->a[0].get("couplers");
            if (cj && cj->is(sess::J::NUM) && want_p == shown_program) {
                const int cv = (int)cj->i() & 15;
                post([this, cv](long long n0) { nv_part_set_couplers(part, 0, cv, n0); });
            }
            if (!at_start || want_p != shown_program || mine) {
                std::vector<std::string> w;
                for (size_t ri = 0; ri < names.size(); ri++)
                    if (want[ri])
                        w.push_back(names[ri]);
                post([this, w, want_p, want_v, mine_oid](long long) {     // (the swap reads it, on this thread)
                    pending_drawn = w;
                    pending_drawn_prog = want_p;
                    pending_drawn_var = want_v;
                    pending_drawn_oid = mine_oid;
                    pending_drawn_in = false;
                });
            }
        }
    }
    // EACH CHANNEL's MIX (live.recall_scene): past the routes
    if ((x = session.get("chanstate")) && x->is(sess::J::ARR)) {
        std::vector<std::string> ev;
        for (const sess::J &e : x->a)
            if (e.is(sess::J::STR))
                ev.push_back(e.s);
        scene_recall(ev);
    }
}

// the session as it stands: what nvlive owns set, every other key kept
sess::J nv_host::session_state(const std::vector<std::array<int, 7>> &routes)
{
    sess::J j = session.is(sess::J::OBJ) ? session : sess::obj();
    j.o["master_db"] = sess::real(std::round(gval[0] * 100.0) / 100.0);
    static const char *KEYS[6] = {"master_db", "headroom_db", "thresh", "bend_range", "mod_cents", "press_db"};
    for (int i = 1; i < 6; i++)
        j.o[KEYS[i]] = sess::real(gval[i]);
    j.o["mod_rate"] = sess::real(gval[9]);
    rotary_read = {};                           // (its parts' rotary as they stand: a CC82's too)
    rotary_refresh();
    j.o["stand_in_ms"] = sess::real(gval[NV_G_STAND_IN]);
    j.o["rubato"] = sess::boolean(rub_wish.load());
    {
        std::lock_guard<std::mutex> lk(lang_mu);
        if (!lang.empty())
            j.o["language"] = sess::str(lang);
        if (ui.is(sess::J::OBJ) && !ui.o.empty())
            j.o["ui"] = ui;
    }
    {                                           // (the VOICE card's defaults: each voice's knobs, by program:variation)
        std::lock_guard<std::mutex> lk(vd_mu);
        if (!voice_defaults.o.empty())
            j.o["voice_defaults"] = voice_defaults;
        else
            j.o.erase("voice_defaults");
    }
    {                                           // the Spectra-Tone's rocker (live's preset "spectra_fast")
        const int sf = part ? nv_part_spectra_fast(part) : -1;
        if (sf >= 0)
            j.o["spectra_fast"] = sess::boolean(sf != 0);
    }
    j.o["std_map"] = sess::integer(default_map);
    {                                           // the rig's Eastern tuning (live.preset_from's: "" off)
        std::lock_guard<std::mutex> lk(bmu);
        j.o["eastern"] = sess::str(east_req_set ? east_asked : east_now);
        if (!nat_asked)                         // (natural tunings: saved only when off)
            j.o["natural_tunings"] = sess::boolean(false);
        else
            j.o.erase("natural_tunings");
        if (pitch_asked > 0)                    // (concert pitch: saved only when set)
            j.o["concert_pitch"] = sess::real(pitch_asked);
        else
            j.o.erase("concert_pitch");
    }
    {                                           // the on-screen controls (live's screen_controls, as dicts)
        sess::J cs = sess::arr();
        for (const auto &c : screen_controls) {
            sess::J d = sess::obj();
            d.o["key"] = c.key >= 0 ? sess::integer(c.key) : sess::str(c.key == -3 ? "mono" : c.key == -1 ? "bend" : "pressure");
            d.o["channel"] = c.channel < 0 ? sess::null() : sess::integer(c.channel);
            d.o["value"] = sess::integer(c.value);
            d.o["hotkey"] = c.hotkey ? sess::str(std::string(1, (char)c.hotkey)) : sess::null();
            cs.a.push_back(d);
        }
        j.o["controls"] = cs;
    }
    const int rm = room_asked >= 0 ? (int)room_asked : (int)room_idx;    // (one asked for is the room, building or not)
    if (rm >= 0 && rm < (int)E.rooms.size())
        j.o["room"] = sess::str(E.rooms[rm].name);
    j.o["messenger_firmware"] = sess::str(msgr_pre107 ? "pre-1.0.7" : "1.0.7+");
    {                                           // the Messenger set (live's messenger_port): "none" off
        const std::string w = msgr && msgr->fd.load() >= 0 ? msgr->where() : "";
        j.o["messenger_port"] = !w.empty() ? sess::str(w) : msgr_auto || !msgr_out.empty() ? sess::null() : sess::str("none");
    }
    {                                           // the MIDI inputs open (live's midi_inputs), by name
        sess::J mi = sess::arr();
        std::lock_guard<std::mutex> lk(ins.mu);
        for (auto &d : ins.want)
            mi.a.push_back(sess::str(d.second));
        j.o["midi_inputs"] = mi;
    }
    sess::J ra = sess::arr();
    for (const auto &a : routes) {
        sess::J d = route_dict(a);
        if (d.is(sess::J::OBJ))
            ra.a.push_back(d);
    }
    j.o["routes"] = ra;
    // each channel's mix (live.scene_from)
    {
        sess::J cs = sess::arr();
        for (const auto &e : scene_now())
            cs.a.push_back(sess::str(e));
        j.o["chanstate"] = cs;
    }
    // the insertion effect (live.efx_from), as the audio thread last showed it
    std::vector<int> st;
    {
        std::lock_guard<std::mutex> lk(pmu);
        st = snap.efx;
    }
    panel::EfxView v(st);
    if (v.has) {
        sess::J e = sess::obj(), ps = sess::arr(), sd = sess::arr(), ct = sess::arr(), pa = sess::arr();
        e.o["type"] = sess::arr();
        e.o["type"].a = {sess::integer(v.msb), sess::integer(v.lsb)};
        auto pair = [](int k, int x) {
            sess::J p = sess::arr();
            p.a = {sess::integer(k), sess::integer(x)};
            return p;
        };
        for (int q = 1; q <= 20; q++)
            if (v.p[q] >= 0)
                ps.a.push_back(pair(q, v.p[q]));
        for (int q = 0; q < 3; q++)
            sd.a.push_back(pair(panel::EFX_SEND[q], v.snd[q]));
        for (int q = 0; q < 4; q++)
            ct.a.push_back(pair(panel::EFX_CTL_SRC1 + q, v.ctl[q]));
        std::vector<int> on = v.parts;
        std::sort(on.begin(), on.end());
        for (int c : on)
            pa.a.push_back(sess::integer(c));
        e.o["p"] = ps;
        e.o["send"] = sd;
        e.o["ctl"] = ct;
        e.o["parts"] = pa;
        j.o["efx"] = e;
    }
    // THE USER DRUM SETS (live.udrum_from): [set, key, code, value], every
    // setting made
    {
        panel::Host::USets u;
        if (udrum_read(u)) {
            sess::J ud = sess::arr();
            for (const auto &kv : u)
                for (const auto &cv : kv.second) {
                    sess::J r = sess::arr();
                    r.a = {sess::integer(kv.first.first), sess::integer(kv.first.second), sess::integer(cv.first),
                           sess::integer(cv.second)};
                    ud.a.push_back(r);
                }
            j.o["user_drums"] = ud;
        }
    }
    {                                           // THE SEQUENCER's pattern (kept stopped: loaded so)
        std::lock_guard<std::mutex> lk(seq_mu);
        nv::Seq c = seq_state;
        c.on = 0;
        j.o["seq"] = nv::seq_json(c);
    }
    // THE PARTS (live.Part.to_dict): each one's program, set or variation,
    // its place, level and mute, the first's stops; each one's other keys as
    // they were -- the drums nvlive keeps beside the part not among them
    // (its own: live's rig has none)
    sess::J &parts = j.o["parts"];
    if (!parts.is(sess::J::ARR))
        parts = sess::arr();
    // AN ORGAN's DRAWN STOPS (live's Part.drawn: its ranks' names, sorted), on
    // patch pi playing program prog; none an empty list; as written when the
    // audio does not answer
    auto put_drawn = [this](sess::J &pd, int pi, int prog, int var) {
        sess::J dn = sess::arr();
        const auto *st = prog >= 0 && prog < 128 ? stops_for(prog, var) : nullptr;   // (a variation's own: the 60's organs; a user organ's)
        if (st && !st->names.empty()) {
            const auto &names = st->names;
            std::vector<char> d;
            if (!drawn_of(pi, d))
                return;
            std::vector<std::string> on;
            for (size_t ri = 0; ri < names.size() && ri < d.size(); ri++)
                if (d[ri])
                    on.push_back(names[ri]);
            std::sort(on.begin(), on.end());
            for (auto &n : on)
                dn.a.push_back(sess::str(n));
        }
        pd.o["drawn"] = dn;
    };
    std::vector<PartAt> rows;
    std::vector<size_t> at;                     // (each one's index: its knobs read by it)
    {
        std::lock_guard<std::mutex> lk(parts_mu);
        for (size_t i = 0; i < pats.size(); i++)
            if (!pats[i].gone && pats[i].pid != 2 && pats[i].pid != 3) {
                rows.push_back(pats[i]);
                at.push_back(i);
            }
    }
    parts.a.resize(rows.size());
    for (size_t k = 0; k < rows.size(); k++) {
        sess::J &pd = parts.a[k];
        if (!pd.is(sess::J::OBJ)) {
            pd = sess::obj();
            pd.o["tuner"] = sess::str("gm2");
            pd.o["drawn"] = sess::arr();
        }
        const PartAt &pa = rows[k];
        // (the GS variation alone: a cabinet's or a pickup's choice over bit 12 is saved by name, below -- live's to_dict)
        const int vk = (pa.drums ? 0 : (k == 0 ? (shown_program >= 128 ? 0 : shown_var.load()) : pa.var)) & 4095;
        pd.o["program"] = sess::integer((k == 0 ? shown_program.load() : pa.program) & 127);
        pd.o["drums"] = sess::boolean(k == 0 ? shown_program >= 128 : pa.drums);
        // (a map's own set: its program in that map, and the map -- 128 + j is the export's order)
        if ((k == 0 ? shown_program >= 128 : pa.drums) && pa.program >= 128 && map_of(pa.program) > 0) {
            pd.o["program"] = sess::integer(map_base(pa.program));
            pd.o["map"] = sess::integer(map_of(pa.program));
        } else
            pd.o.erase("map");
        if (vk)
            pd.o["bank"] = sess::integer(vk);
        else
            pd.o.erase("bank");
        pd.o["channel"] = pa.channel < 0 ? sess::null() : sess::integer(pa.channel);
        if (!pa.kbd.empty()) {                  // (an organ console's keyboards: live writes them only when set)
            sess::J kb = sess::arr();
            for (int c : pa.kbd)
                kb.a.push_back(sess::integer(c));
            pd.o["keyboards"] = kb;
        } else
            pd.o.erase("keyboards");
        if (pa.joined >= 0)                     // (a keyboard part: the keyboard it plays on its console)
            pd.o["keyboard"] = sess::integer(pa.keyboard);
        else
            pd.o.erase("keyboard");
        pd.o["lo"] = sess::integer(pa.lo);
        pd.o["hi"] = sess::integer(pa.hi);
        pd.o["transpose"] = sess::integer(pa.tr);
        pd.o["level_db"] = sess::real(pa.level);
        pd.o["muted"] = sess::boolean(pa.muted);
        if (pa.fixed >= 0)                      // (live writes it only when set)
            pd.o["fixed_touch"] = sess::boolean(pa.fixed != 0);
        else
            pd.o.erase("fixed_touch");
        if (pa.cab >= 0 && pa.cab < (int)(sizeof CAB_NAMES / sizeof CAB_NAMES[0]))     // (its cabinet, chosen: live's likewise, by name)
            pd.o["cabinet"] = sess::str(CAB_NAMES[pa.cab]);
        else
            pd.o.erase("cabinet");
        if (pa.pk >= 0 && pa.pk < (int)(sizeof PK_NAMES / sizeof PK_NAMES[0]))      // (...its pickup, the same)
            pd.o["pickup"] = sess::str(PK_NAMES[pa.pk]);
        else
            pd.o.erase("pickup");
        if (pa.vmask) {                         // (its knobs: each set one by name, in its units -- a kit's relative)
            sess::J vo = sess::obj();
            for (int vi = 0; vi < NV_VK_N; vi++)
                if (pa.vmask >> vi & 1)
                    vo.o[nv_host::VK_NAMES[vi]] = sess::real(pa.vk[(size_t)vi]);
            pd.o["voicing"] = vo;
        } else
            pd.o.erase("voicing");
        if (!pa.nat.empty() && !pa.drums) {     // (a synth's natural voice: each knob's x, the panel's set by hand)
            sess::J no = sess::obj();
            for (const auto &kv : pa.nat)
                no.o[kv.first] = sess::real(kv.second);
            pd.o["natural"] = no;
            sess::J hh = sess::arr();
            for (int q : pa.hand)
                if (q >= 0 && q < NV_MK_N)
                    hh.a.push_back(sess::str(panel::MK_NAMES[q]));
            pd.o["natural_hand"] = hh;
        } else {
            pd.o.erase("natural");
            pd.o.erase("natural_hand");
        }
        if (!pa.own.empty() && !pa.drums)       // (its own tuning: only when chosen)
            pd.o["own_tuner"] = sess::str(pa.own);
        else
            pd.o.erase("own_tuner");
        // (a USER ORGAN: its id in organs.json -- its program and bank its frame's, so an
        //  older build plays the frame)
        const UOrgan *u = pa.drums || !(pa.var >> 20) ? nullptr : uorg_by_oid(nv_voicing_oid((pa.var >> 20) & 2047));
        std::string uid = u ? u->id : "";
        if (u && u->hidden) {                   // (the builder's draft: the organ of mine it was saved as, if it was)
            std::lock_guard<std::mutex> lk(draft_mu);
            uid = draft.id;
        }
        if (!uid.empty())
            pd.o["organ"] = sess::str(uid);
        else
            pd.o.erase("organ");
        if (pa.rot_mode >= 0)                   // (its rotary heard, live's likewise: only when set)
            pd.o["rotary"] = sess::str(pa.rot_mode ? "mics" : "room");
        else
            pd.o.erase("rotary");
        if (pa.rot_sep >= 0.0)
            pd.o["rotary_spread"] = sess::real(std::round(pa.rot_sep * 180.0 / M_PI * 1000.0) / 1000.0);
        else
            pd.o.erase("rotary_spread");
        if (pa.drive >= 0.0)                    // (an organ's drive knob, live's likewise)
            pd.o["drive"] = sess::real(pa.drive);
        else
            pd.o.erase("drive");
        if (msgr_reads && k == 0)               // (a Messenger read: the first part's cc_map, live's per part)
            pd.o["cc_map"] = sess::str("messenger");
        else if (!msgr_reads)
            pd.o.erase("cc_map");
        // ITS OWN KNOBS (live's synth, synth_b, synth_units 6), by moog.PANEL's
        // names: a switch as live keeps it (on/off a bool; an octave, a mode,
        // a shape an int), a knob a float -- a value already there kept as written
        bool anyk = false;
        for (int lay = 0; lay < 2; lay++) {
            double pn[NV_MK_N];
            char own[NV_MK_N];
            const char *key = lay ? "synth_b" : "synth";
            const int n = pa.drums ? 0 : synth_state(at[k], lay, pn, own);
            if (n < 0)                          // (never read, and the audio does not answer: as they were)
                continue;
            if (n <= lay) {                     // (not a Moog, or no layer B)
                pd.o.erase(key);
                continue;
            }
            sess::J sy = sess::obj();
            const sess::J *had = pd.get(key);
            for (int q = 0; q < NV_MK_N; q++) {
                if (!own[q])
                    continue;
                const char *nm = panel::MK_NAMES[q];
                const sess::J *old = had ? had->get(nm) : nullptr;
                if (old && (old->is(sess::J::NUM) || old->is(sess::J::BOOL)) && old->d() == pn[q]) {
                    sy.o[nm] = *old;
                    continue;
                }
                std::string kind;
                for (int i = 0; i < panel::NSYNTH; i++)
                    if (!strcmp(panel::SYNTH_KNOBS[i][1], nm))
                        kind = panel::SYNTH_KNOBS[i][3];
                if (kind == "onoff")
                    sy.o[nm] = sess::boolean(pn[q] != 0.0);
                else if (kind == "foot" || kind == "mode" || kind == "lfoshape" || kind == "lfodest" || kind == "moddest"
                         || kind == "mfrange")
                    sy.o[nm] = sess::integer((long)pn[q]);
                else
                    sy.o[nm] = sess::real(pn[q]);
            }
            if (sy.o.empty()) {
                pd.o.erase(key);
            } else {
                pd.o[key] = sy;
                anyk = true;
            }
        }
        if (k > 0)                              // (the first's below: its program as shown)
            put_drawn(pd, pa.pi, pa.drums ? -1 : pa.program & 127, pa.drums ? 0 : pa.var);
            {                                   // (its coupler switches: live's to_dict "couplers")
                const int cv = pa.drums ? -1 : nv_part_couplers(part, pa.pi);
                if (cv >= 0)
                    pd.o["couplers"] = sess::integer(cv);
                else
                    pd.o.erase("couplers");
            }
        if (anyk)
            pd.o["synth_units"] = sess::integer(6);
        else if (!pd.get("synth") && !pd.get("synth_b"))
            pd.o.erase("synth_units");
    }
    if (parts.a.empty())
        return j;
    sess::J &p0 = parts.a[0];
    const int sp = shown_program, sv = sp >= 128 ? 0 : shown_var.load() & 4095;     // (the GS variation alone)
    p0.o["program"] = sess::integer(sp & 127);
    {                                           // (the tuner it plays: the session's, --tuner's, the panel's)
        std::lock_guard<std::mutex> lk(bmu);
        p0.o["tuner"] = sess::str(!tuner_asked.empty() ? tuner_asked : tuner_now);
    }
    p0.o["drums"] = sess::boolean(sp >= 128);
    if (sp >= 128 && !rows.empty() && rows[0].program >= 128 && map_of(rows[0].program) > 0)
        p0.o["program"] = sess::integer(map_base(rows[0].program));    // (a map's own set: as above)
    if (sv)
        p0.o["bank"] = sess::integer(sv);
    else
        p0.o.erase("bank");
    put_drawn(p0, rows.empty() ? 0 : rows[0].pi, sp < 128 ? sp : -1, sp < 128 ? shown_var.load() : 0);
    uorg_remember(parts);
    // A MODULE MODE ON (module.h): what it changes -- the parts, the
    // standard, each channel's mix, the insertion effect, the user drum sets,
    // the room (a sequencer's GS reverb sets it) -- are the module's, not the player's: the setup it set aside is what
    // the session keeps, and what leaving it puts back
    if (module_on.load(std::memory_order_acquire)) {
        std::lock_guard<std::mutex> lk(module_mu);
        if (module_saved.is(sess::J::OBJ))
            for (const char *k : {"parts", "std_map", "chanstate", "efx", "user_drums", "room"}) {
                if (const sess::J *v = module_saved.get(k))
                    j.o[k] = *v;
                else
                    j.o.erase(k);
            }
    }
    return j;
}

// written when it changed (live.save_session: atomically; never raises). The
// first write over a session nvlive did not make keeps it beside, once.
bool nv_host::session_save(const std::vector<std::array<int, 7>> &routes)
{
    if (!session_on)
        return false;
    sess::J j = session_state(routes);
    std::string text = sess::dump(j);
    if (text == session_written)
        return true;
    if (session_written.empty() && access(session_path.c_str(), F_OK) == 0) {
        const std::string bak = session_path + ".before-nvlive";
        if (access(bak.c_str(), F_OK) != 0) {
            sess::J old;
            if (sess::load(session_path, old))
                sess::save(bak, old);
        }
    }
    if (!sess::save(session_path, j))
        return false;
    session_written = text;
    session = j;
    return true;
}


// ---- THE LIBRARY's CALLS (host.h): parts, presets, the session ----

// the routes in force for the library's presets: the last preset's or
// session's (an app has no route editor yet: they pass through unchanged;
// nvlive saves its panel's own)
static std::vector<std::array<int, 7>> lib_routes(nv_host *h)
{
    return !h->routes_replaced.empty() ? h->routes_replaced : h->session_routes;
}

static int copy_out(const std::string &m, char *buf, int cap)
{
    if (buf && cap > 0)
        snprintf(buf, (size_t)cap, "%s", m.c_str());
    return (int)m.size();
}

extern "C" {

int nv_host_parts(nv_host *h, nv_host_partinfo *out, int cap)
{
    const std::vector<panel::PartRow> rows = h->part_rows();
    for (int i = 0; out && i < cap && i < (int)rows.size(); i++) {
        const panel::PartRow &r = rows[(size_t)i];
        nv_host_partinfo &o = out[i];
        o.row = i;
        o.program = r.program;
        o.variation = r.var & 4095;     // (its GS variation: a cabinet choice rides over bit 12, nv_host_cabinet's)
        o.drums = r.drums;
        o.channel = r.channel;
        o.lo = r.lo;
        o.hi = r.hi;
        o.transpose = r.tr;
        o.level_db = r.level;
        o.muted = r.muted;
        o.solo = r.solo;
        o.touch_fixed = r.touch_fixed;
        snprintf(o.name, sizeof o.name, "%s", r.name.c_str());
        o.joined = r.joined;
        o.keyboard = r.keyboard;
    }
    return (int)rows.size();
}

// (rows as nv_host_parts lists them; the host's own index behind each)
static bool row_index(nv_host *h, int row, size_t &idx)
{
    const std::vector<panel::PartRow> rows = h->part_rows();
    if (row < 0 || row >= (int)rows.size())
        return false;
    idx = (size_t)rows[(size_t)row].index;
    return true;
}

void nv_host_part_set(nv_host *h, int row, int channel, int lo, int hi, int transpose, double level_db, int muted)
{
    size_t i;
    if (row_index(h, row, i))
        h->part_set(i, channel, lo, hi, transpose, level_db, muted != 0);
}

int nv_host_keyboards(nv_host *h, int row, int *chs, int cap, int *pedal)
{
    size_t i;
    if (pedal)
        *pedal = 0;
    if (!row_index(h, row, i))
        return 0;
    std::vector<int> kb;
    int prog, var, channel;
    {
        std::lock_guard<std::mutex> lk(h->parts_mu);
        const nv_host::PartAt *pp = &h->pats[i];
        if (pp->joined >= 0)                  // (a keyboard part: its console's keyboards, the owner's)
            for (const auto &q : h->pats)
                if (!q.gone && q.pid == pp->joined)
                    pp = &q;
        const nv_host::PartAt &pa = *pp;
        if (pa.drums)
            return 0;
        prog = pa.want >= 0 ? pa.want : pa.program;
        var = pa.want >= 0 ? pa.want_var : pa.var;
        kb = pa.kbd;
        channel = pa.channel;
    }
    const OrganSpec *og = h->organ_of(prog & 127, var);
    if (!og || !og->console || og->n_kbd < 1)
        return 0;
    if (pedal)
        *pedal = og->kbd_pedal;
    for (int k = 0; k < og->n_kbd && k < cap; k++)
        chs[k] = k < (int)kb.size() ? kb[(size_t)k] : (k == 0 ? channel : -1);
    return og->n_kbd;
}

void nv_host_part_keyboards(nv_host *h, int row, const int *chs, int n)
{
    size_t i;
    if (!row_index(h, row, i))
        return;
    std::vector<int> kb(chs, chs + std::max(0, n));     // (-1 a keyboard on no channel of its own)
    while (!kb.empty() && kb.back() < 0)
        kb.pop_back();
    h->part_keyboards(i, kb);
}

void nv_host_part_keyboard(nv_host *h, int row, int k)
{
    size_t i;
    if (row_index(h, row, i))
        h->part_keyboard(i, k);
}

void nv_host_part_pick(nv_host *h, int row, int pick)
{
    size_t i;
    if (row_index(h, row, i))
        h->pick_row(i, pick);
}

int nv_host_part_layer(nv_host *h, int row)
{
    size_t i;
    return row_index(h, row, i) && h->part_layer(i) ? 0 : -1;
}

int nv_host_part_layer_kbd(nv_host *h, int row, int keyboard)
{
    size_t i;
    return row_index(h, row, i) && h->part_layer(i, keyboard) ? 0 : -1;
}

int nv_host_part_split(nv_host *h, int row, char *why, int cap)
{
    size_t i;
    std::string w = "no such part";
    if (row_index(h, row, i) && h->part_split(i, w))
        return 0;
    copy_out(w, why, cap);
    return -1;
}

int nv_host_part_delete(nv_host *h, int row, char *why, int cap)
{
    size_t i;
    std::string w = "no such part";
    if (row_index(h, row, i) && h->part_delete(i, w))
        return 0;
    copy_out(w, why, cap);
    return -1;
}

void nv_host_part_solo(nv_host *h, int row)
{
    size_t i;
    if (row_index(h, row, i))
        h->part_solo(i);
}

void nv_host_part_touch(nv_host *h, int row, int fixed)
{
    size_t i;
    if (row_index(h, row, i))
        h->part_touch(i, fixed ? 1 : 0);
}

void nv_host_set_session_path(nv_host *h, const char *path)
{
    h->session_path = path ? path : "";
    h->session_on = path && *path;
}

int nv_host_presets(nv_host *h, char *names, int cap)
{
    sess::J d;
    std::string all;
    if (h->presets_read(d))
        for (const auto &kv : d.o)
            all += (all.empty() ? "" : "\n") + kv.first;
    return copy_out(all, names, cap);
}

int nv_host_preset_save(nv_host *h, const char *name, char *msg, int cap)
{
    if (!name || !*name || h->session_path.empty())
        return copy_out("no name, or no session path (nv_host_set_session_path)", msg, cap), -1;
    sess::J d;
    if (!sess::load(h->presets_path(), d))
        d = sess::obj();
    d.o[name] = h->session_state(lib_routes(h));
    if (!sess::save(h->presets_path(), d))
        return copy_out("could not write " + h->presets_path(), msg, cap), -1;
    copy_out(std::string("saved '") + name + "'", msg, cap);
    return 0;
}

int nv_host_preset_load(nv_host *h, const char *name, char *msg, int cap)
{
    sess::J d;
    const sess::J *p = name && h->presets_read(d) ? d.get(name) : nullptr;
    if (!p || !p->is(sess::J::OBJ))
        return copy_out(std::string("no preset '") + (name ? name : "") + "'", msg, cap), -1;
    h->apply_setup(*p, false);
    copy_out(std::string("loading '") + name + "'", msg, cap);
    return 0;
}

// ---- A PRESET AS A MIDI SETUP MEASURE (live.preset_midi: the same bytes) ----

// a text event's bytes: printable ASCII kept, every other byte '?'
static std::string ascii_text(const std::string &s)
{
    std::string o;
    for (unsigned char c : s)
        o += c >= 32 && c < 127 ? (char)c : '?';
    return o;
}

// a type-0 Standard MIDI File as mido writes one (running status; a sysex
// F0, its length, its data, F7; a meta FF, type, length, data)
struct SmfOut {
    std::vector<uint8_t> d;
    int run = -1;
    long long at = 0;
    void vlq(unsigned long v)
    {
        uint8_t b[5];
        int n = 0;
        b[n++] = v & 0x7F;
        while (v >>= 7)
            b[n++] = 0x80 | (v & 0x7F);
        while (n)
            d.push_back(b[--n]);
    }
    void when(long long t)
    {
        vlq((unsigned long)(t - at));
        at = t;
    }
    void meta(long long t, int type, const std::string &x)
    {
        when(t);
        d.push_back(0xFF);
        d.push_back((uint8_t)type);
        vlq(x.size());
        d.insert(d.end(), x.begin(), x.end());
        run = -1;
    }
    void sysex(long long t, const std::vector<uint8_t> &x)
    {
        when(t);
        d.push_back(0xF0);
        vlq(x.size() + 1);
        d.insert(d.end(), x.begin(), x.end());
        d.push_back(0xF7);
        run = -1;
    }
    void msg(long long t, int status, int a, int b = -1)
    {
        when(t);
        if (status != run)
            d.push_back((uint8_t)status);
        d.push_back((uint8_t)a);
        if (b >= 0)
            d.push_back((uint8_t)b);
        run = status;
    }
};

static std::vector<uint8_t> gs_dt1(int a0, int a1, int a2, int v)
{
    const int sum = a0 + a1 + a2 + v;
    return {0x41, 0x10, 0x42, 0x12, (uint8_t)a0, (uint8_t)a1, (uint8_t)a2, (uint8_t)v, (uint8_t)((128 - sum % 128) % 128)};
}

// (h: the engine whose organs' stops the parts draw -- their stop words; null none)
std::string preset_smf(const sess::J &p, const std::string &name, const nv_host *h)
{
    const long long GAP = 48, END = 1920;      // (live's SETUP_GAP_TICKS, SETUP_END_TICKS)
    SmfOut o;
    o.meta(0, 0x03, ascii_text(name));
    o.meta(0, 0x51, std::string("\x07\xA1\x20", 3));       // set_tempo 500000
    o.sysex(0, {0x41, 0x10, 0x42, 0x12, 0x40, 0x00, 0x7F, 0x00, 0x41});   // GS Reset
    const long long t = GAP;
    // THE CHANNELS' CONTROLS (the preset's scene): their bank aside
    if (const sess::J *cs = p.get("chanstate"))
        if (cs->is(sess::J::ARR))
            for (const sess::J &e : cs->a) {
                if (!e.is(sess::J::STR))
                    continue;
                int ch, c, v;
                if (sscanf(e.s.c_str(), "control_change channel=%d control=%d value=%d", &ch, &c, &v) == 3) {
                    if (c != 0 && c != 32)
                        o.msg(t, 0xB0 | (ch & 15), c & 127, v & 127);
                } else if (!e.s.compare(0, 12, "sysex data=(")) {
                    std::vector<uint8_t> d;
                    const char *q = e.s.c_str() + 12;
                    while (*q && *q != ')') {
                        char *end;
                        const long b = strtol(q, &end, 10);
                        if (end == q)
                            break;
                        d.push_back((uint8_t)std::max(0L, std::min(127L, b)));
                        q = *end == ',' ? end + 1 : end;
                    }
                    o.sysex(t, d);
                }
            }
    std::vector<const sess::J *> parts;
    if (const sess::J *ps = p.get("parts"))
        if (ps->is(sess::J::ARR))
            for (const sess::J &x : ps->a)
                if (x.is(sess::J::OBJ))
                    parts.push_back(&x);
    auto has = [](const sess::J *x, const char *k) { const sess::J *v = x->get(k); return v && !v->is(sess::J::NUL); };
    auto num = [](const sess::J *x, const char *k, double d) { const sess::J *v = x->get(k); return v ? v->d(d) : d; };
    std::set<int> taken;
    for (const sess::J *x : parts)
        if (has(x, "channel"))
            taken.insert((int)x->get("channel")->i() & 15);
    std::map<int, int> owner;
    for (size_t i = 0; i < parts.size(); i++) {
        const sess::J *x = parts[i];
        const bool drums = num(x, "drums", 0.0) != 0.0;
        int ch = -1;
        if (has(x, "channel"))
            ch = (int)x->get("channel")->i() & 15;
        else if (drums && !owner.count(9) && !taken.count(9))
            ch = 9;
        else
            for (int c = 0; c < 16 && ch < 0; c++)
                if (c != 9 && !taken.count(c) && !owner.count(c))
                    ch = c;
        const int lo = (int)num(x, "lo", 0), hi = (int)num(x, "hi", 127), tr = (int)num(x, "transpose", 0);
        char tx[160];
        if (ch < 0 || owner.count(ch)) {
            if (ch < 0)
                snprintf(tx, sizeof tx, "part %zu: no channel left", i + 1);
            else
                snprintf(tx, sizeof tx, "part %zu: shares channel %d with part %d", i + 1, ch + 1, owner[ch] + 1);
            o.meta(t, 0x01, ascii_text(tx));
            continue;
        }
        owner[ch] = (int)i;
        if (tr)
            snprintf(tx, sizeof tx, "part %zu: channel %d, keys %d-%d, transpose %+d", i + 1, ch + 1, lo, hi, tr);
        else
            snprintf(tx, sizeof tx, "part %zu: channel %d, keys %d-%d", i + 1, ch + 1, lo, hi);
        o.meta(t, 0x01, ascii_text(tx));
        int prog = (int)num(x, "program", 0);
        if (drums != (ch == 9)) {               // (GS's Use For Rhythm Part: channel 10 block 0, 1-9 1-9, 11-16 A-F)
            const int blk = ch == 9 ? 0 : ch < 9 ? ch + 1 : ch;
            o.sysex(t, gs_dt1(0x40, 0x10 | blk, 0x15, drums ? 1 : 0));
        }
        int b0, b32;
        if (drums) {
            b0 = 0;
            b32 = prog >= 128 ? prog / 128 : 0;
            prog %= 128;
        } else {
            const int v = (int)num(x, "bank", 0) & 4095;       // (patch_map.bank_select)
            b0 = v & 0x7F;
            b32 = v >> 7;
        }
        o.msg(t, 0xB0 | ch, 0, b0);
        o.msg(t, 0xB0 | ch, 32, b32);
        o.msg(t, 0xC0 | ch, prog & 127);
        if (!drums) {
            const sess::J *cb = x->get("cabinet"), *pu = x->get("pickup");
            const int cab = cb && cb->is(sess::J::STR) ? cab_index(cb->s) : -1, pk = pu && pu->is(sess::J::STR) ? pk_index(pu->s) : -1;
            if (cab > 0)
                o.msg(t, 0xB0 | ch, 83, cab);
            if (pk > 0)
                o.msg(t, 0xB0 | ch, 85, pk);
            // ...AN ORGAN's STOPS: its drawn ranks as the voice's stop word
            // (live._organ_class: the variation's organ where it has one)
            const sess::J *dn = x->get("drawn");
            const OrganSpec *og = h && dn && dn->is(sess::J::ARR) ? h->organ_of(prog & 127, (int)num(x, "bank", 0) & 4095)
                                                                 : nullptr;
            if (og) {
                std::vector<std::string> names;
                for (int r = 0; r < og->n_rank; r++)
                    names.push_back(og->rank[r].key);
                long long w = 0;
                for (int r = 0; r < og->n_rank; r++)
                    for (const sess::J &nm : dn->a)
                        if (nm.is(sess::J::STR) && rank_rename(nm.s, names) == names[(size_t)r])     // (its old names too)
                            w |= 1LL << r;
                for (int j = 0; j < og->n_wccs; j++)
                    o.msg(t, 0xB0 | ch, og->wccs[j] & 127, (int)((w >> (7 * j)) & 0x7F));
            }
            // ...A MOOG's PANEL (live.preset_midi): CC86's Messenger mode,
            // then the chart's CCs in its order, coarse halves first -- the
            // voice's knobs, the part's own over them (in synth_units 6;
            // older ones left as the voice's, as a session's load leaves them)
            double pn[NV_MK_N];
            if (h && h->moog_pn_of(prog & 127, (int)num(x, "bank", 0) & 4095, pn)) {
                const sess::J *su = x->get("synth_units"), *sy = x->get("synth");
                if (su && su->is(sess::J::NUM) && su->i() >= 6 && sy && sy->is(sess::J::OBJ))
                    for (const auto &kv : sy->o) {
                        const int mk = panel::mk_index(kv.first.c_str());
                        if (mk >= 0 && (kv.second.is(sess::J::NUM) || kv.second.is(sess::J::BOOL)))
                            pn[mk] = kv.second.d();
                    }
                o.msg(t, 0xB0 | ch, 86, 127);
                for (int cc = 0; cc < 128; cc++) {
                    int k, kind, lo;
                    nv_msgr_chart(cc, 0, &k, &kind);
                    if (k < 0 || (k == NV_MK_A_VEL && pn[k] < 0.0))
                        continue;
                    o.msg(t, 0xB0 | ch, cc, nv_msgr_cc_value(kind, pn[k], &lo));
                    if (lo >= 0)
                        o.msg(t, 0xB0 | ch, cc + 32, lo);
                }
            }
        }
        const int vol = num(x, "muted", 0.0) != 0.0 ? 0
                        : (int)std::max(0.0, std::min(127.0, std::nearbyint(127.0 * pow(10.0, num(x, "level_db", 0.0) / 40.0))));
        o.msg(t, 0xB0 | ch, 7, vol);
        if (has(x, "pan"))
            o.msg(t, 0xB0 | ch, 10, std::max(0, std::min(127, (int)x->get("pan")->i())));
    }
    o.meta(END, 0x2F, "");
    std::string f = "MThd";
    const uint8_t hd[10] = {0, 0, 0, 6, 0, 0, 0, 1, 480 >> 8, 480 & 255};
    f.append((const char *)hd, 10);
    f += "MTrk";
    const size_t n = o.d.size();
    const uint8_t ln[4] = {(uint8_t)(n >> 24), (uint8_t)(n >> 16), (uint8_t)(n >> 8), (uint8_t)n};
    f.append((const char *)ln, 4);
    f.append((const char *)o.d.data(), n);
    return f;
}

// A PRESET's SETUP MEASURE written to OUT (live.preset_midi), its organs'
// stops H's (null: none): 0, or -1 (no such preset, or not written)
extern "C" int nv_preset_midi_file(const nv_host *h, const char *presets_path, const char *name, const char *out)
{
    sess::J d;
    // (the player's presets file: the defaults under it; another file as it is)
    const bool ours = h && presets_path && h->presets_path() == presets_path;
    const sess::J *p = presets_path && name && (ours ? h->presets_read(d) : sess::load(presets_path, d)) ? d.get(name) : nullptr;
    if (!p || !p->is(sess::J::OBJ) || !out)
        return -1;
    const std::string f = preset_smf(*p, name, h);
    FILE *fh = fopen(out, "wb");
    if (!fh)
        return -1;
    const bool ok = fwrite(f.data(), 1, f.size(), fh) == f.size();
    return fclose(fh) == 0 && ok ? 0 : -1;
}

int nv_host_session_load(nv_host *h)
{
    sess::J d;
    if (h->session_path.empty() || !sess::load(h->session_path, d) || !d.is(sess::J::OBJ))
        return -1;
    h->session = d;
    h->apply_setup(d, false);
    return 0;
}

int nv_host_session_save(nv_host *h)
{
    return h->session_path.empty() || !h->session_save(lib_routes(h)) ? -1 : 0;
}

int nv_host_session_text(nv_host *h, char *buf, int cap)
{
    const std::string t = sess::dump(h->session_state(lib_routes(h)));
    if (buf && cap > 0) {
        const size_t n = std::min(t.size(), (size_t)cap - 1);
        memcpy(buf, t.data(), n);
        buf[n] = 0;
    }
    return (int)t.size();
}

// A UNIT's STATE (several Audio Units on one engine, each a track: nvlive.cpp's hosted loop).
// What a unit says of itself: the session as it stands with only the parts on ITS channel --
// what every track shares (the tuning, the room, the levels) is in each unit's copy. Given
// back: its parts replace the parts on its channel (first: the unit holds the rig's first
// part); what is shared is taken only where globals says so (the first unit of a song to be
// given its state -- the others' copies say the same, or are older).
int nv_host_unit_state(nv_host *h, int channel, char *buf, int cap)
{
    sess::J j = h->session_state(lib_routes(h));
    if (sess::J *ps = j.is(sess::J::OBJ) && j.o.count("parts") ? &j.o["parts"] : nullptr; ps && ps->is(sess::J::ARR)) {
        std::vector<sess::J> own;
        for (sess::J &pd : ps->a) {
            const sess::J *c = pd.get("channel");
            if (c && c->is(sess::J::NUM) && (int)c->i() == channel)
                own.push_back(std::move(pd));
        }
        ps->a = std::move(own);
    }
    const std::string t = sess::dump(j);
    if (buf && cap > 0) {
        const size_t n = std::min(t.size(), (size_t)cap - 1);
        memcpy(buf, t.data(), n);
        buf[n] = 0;
    }
    return (int)t.size();
}

int nv_host_unit_apply(nv_host *h, int channel, int first, int globals, const char *text)
{
    sess::J d;
    if (!text || !sess::parse(text, d) || !d.is(sess::J::OBJ))
        return -1;
    sess::J setup = d;
    if (!globals) {                             // (its parts alone)
        setup = sess::obj();
        if (const sess::J *ps = d.get("parts"))
            setup.o["parts"] = *ps;
    } else {
        if (!h->session.is(sess::J::OBJ))
            h->session = sess::obj();
        for (const auto &kv : d.o)
            if (kv.first != "parts")
                h->session.o[kv.first] = kv.second;
    }
    h->apply_unit = channel;
    h->apply_unit_first = first != 0;
    h->apply_unit_globals = globals != 0;
    h->apply_setup(setup, false);
    h->apply_unit = -1;
    return 0;
}

int nv_host_session_apply_text(nv_host *h, const char *text)
{
    sess::J d;
    if (!text || !sess::parse(text, d) || !d.is(sess::J::OBJ))
        return -1;
    h->session = d;
    h->apply_setup(d, false);
    return 0;
}

// AN ORGAN's STOPS (the export's LSTOP: livetui's stop rows)
int nv_host_stop_names_v(nv_host *h, int program, int variation, char *names, int cap, int labels)
{
    const auto *st = h->stops_for(program, variation);
    if (!st)
        return 0;
    const auto &nm = labels && st->labels.size() == st->names.size() ? st->labels : st->names;
    std::string all;
    for (size_t i = 0; i < nm.size(); i++)
        all += (i ? "\n" : "") + nm[i];
    copy_out(all, names, cap);
    return (int)nm.size();
}

int nv_host_stop_names(nv_host *h, int program, char *names, int cap)
{
    return nv_host_stop_names_v(h, program, 0, names, cap, 0);
}

int nv_host_stop_rows_v(nv_host *h, int program, int variation, int *out, int cap)
{
    const auto *stp = h->stops_for(program, variation);
    if (!stp)
        return 0;
    const auto &st = *stp;
    std::vector<int> v;
    for (size_t r = 0; r < st.rows.size(); r++) {
        for (size_t i = 0; i < st.rows[r].size(); i++) {
            if (r < st.breaks.size() && std::find(st.breaks[r].begin(), st.breaks[r].end(), (int)i) != st.breaks[r].end())
                v.push_back(-2);
            v.push_back(st.rows[r][i]);
        }
        v.push_back(-1);
    }
    for (int i = 0; out && i < cap && i < (int)v.size(); i++)
        out[i] = v[(size_t)i];
    return (int)v.size();
}

int nv_host_stop_rows(nv_host *h, int program, int *out, int cap)
{
    return nv_host_stop_rows_v(h, program, 0, out, cap);
}

// (the patch behind a row, as nv_host_parts lists them: -1 none)
static int row_pi(nv_host *h, int row)
{
    size_t idx;
    if (!row_index(h, row, idx))
        return -1;
    std::lock_guard<std::mutex> lk(h->parts_mu);
    if (idx >= h->pats.size() || h->pats[idx].gone)
        return -1;
    if (h->pats[idx].joined >= 0)           // (a keyboard part: its console's -- the owner's patch, its stops)
        for (const auto &pa : h->pats)
            if (!pa.gone && pa.pid == h->pats[idx].joined)
                return pa.pi;
    return h->pats[idx].pi;
}

int nv_host_drawn(nv_host *h, char *out, int cap) { return nv_host_part_drawn(h, 0, out, cap); }

int nv_host_part_drawn(nv_host *h, int row, char *out, int cap)
{
    const int pi = row_pi(h, row);
    std::vector<char> d;
    if (pi < 0 || !h->drawn_of(pi, d))
        return 0;
    for (int i = 0; out && i < cap && i < (int)d.size(); i++)
        out[i] = d[(size_t)i];
    return (int)d.size();
}

void nv_host_toggle_stop(nv_host *h, int rank)
{
    const int pi = row_pi(h, 0);
    if (pi < 0)
        return;
    h->post([h, pi, rank](long long n) {
        if (pi == 0)
            h->pending_drawn_prog = -1;         // (a stop drawn by hand: a preset's no longer)
        nv_part_toggle_stop(h->part, pi, rank, n);
    });
}

void nv_host_part_set_drawn(nv_host *h, int row, const char *want, int n)
{
    const int pi = row_pi(h, row);
    if (pi < 0)
        return;
    std::vector<char> w(want, want + std::max(0, n));
    h->post([h, pi, w](long long) {
        if (pi == 0)
            h->pending_drawn_prog = -1;
        nv_part_set_drawn(h->part, pi, w.data(), (int)w.size());
    });
}

}  // extern "C"

// ---- TUNING (the panel's t and E: livetui's tuners, the Eastern tuning) ----
extern "C" {

int nv_host_tuners(char *out, int cap)
{
    std::string all;
    for (int i = 0; i < panel::NTUNERS; i++)
        all += std::string(i ? "\n" : "") + panel::TUNERS[i][0] + "\t" + panel::TUNERS[i][1];
    return copy_out(all, out, cap);
}

int nv_host_tuner(nv_host *h, char *out, int cap)
{
    std::string t;
    {
        std::lock_guard<std::mutex> lk(h->bmu);
        t = !h->tuner_asked.empty() ? h->tuner_asked : h->tuner_now;
    }
    return copy_out(t, out, cap);
}

void nv_host_set_tuner(nv_host *h, const char *name)
{
    if (name && *name)
        h->set_tuner(name);
}

int nv_host_eastern(nv_host *h, char *out, int cap)
{
    std::string e;
    {
        std::lock_guard<std::mutex> lk(h->bmu);
        e = h->east_req_set ? h->east_asked : h->east_now;
    }
    return copy_out(e, out, cap);
}

void nv_host_set_eastern(nv_host *h, const char *spec) { h->set_eastern(spec ? spec : ""); }

// A PART's TUNING: its own choice into own ("" its voice's natural one,
// "rig", a tuner's name), and the name it plays (the return's text: "" the
// rig's tuner)
int nv_host_part_tuning(nv_host *h, int row, char *own, int ocap, char *out, int cap)
{
    std::string o;
    const std::string r = row >= 0 ? h->part_tuning_of((size_t)row, &o) : std::string();
    if (own && ocap > 0)
        copy_out(o, own, ocap);
    return copy_out(r, out, cap);
}

int nv_host_part_natural(nv_host *h, int row, char *out, int cap)
{
    std::string n;
    if (row >= 0)
        h->part_tuning_of((size_t)row, nullptr, &n);
    return copy_out(n, out, cap);
}

void nv_host_set_part_tuner(nv_host *h, int row, const char *own)
{
    if (row >= 0)
        h->set_part_tuner((size_t)row, own ? own : "");
}

int nv_host_natural(nv_host *h)
{
    std::lock_guard<std::mutex> lk(h->bmu);
    return h->nat_req >= 0 ? h->nat_req : h->nat_asked ? 1 : 0;
}

void nv_host_set_natural(nv_host *h, int on) { h->set_natural(on != 0); }

// CONCERT PITCH: A4 for every tuning (0: each its own)
double nv_host_pitch(nv_host *h)
{
    std::lock_guard<std::mutex> lk(h->bmu);
    return h->pitch_req >= 0 ? h->pitch_req : h->pitch_asked;
}

void nv_host_set_pitch(nv_host *h, double hz) { h->set_pitch(hz); }

}  // extern "C"

// ---- THE EFFECTS (the panel's x and G: the insertion effect, the system effects) ----
extern "C" {

int nv_host_efx_tables(nv_host *h, char *out, int cap) { return copy_out(h->E.efxu, out, cap); }

int nv_host_efx_state(nv_host *h, nv_host_efx *s)
{
    std::vector<int> o;
    std::string why;
    {
        std::lock_guard<std::mutex> lk(h->pmu);
        o = h->snap.efx;
        why = h->snap.efx_why;
    }
    panel::EfxView v(o);
    s->has = v.has;
    s->msb = v.msb;
    s->lsb = v.lsb;
    for (int q = 0; q < 21; q++)
        s->p[q] = v.p[q];
    for (int q = 0; q < 3; q++)
        s->send[q] = v.snd[q];
    for (int q = 0; q < 4; q++)
        s->ctl[q] = v.ctl[q];
    s->nparts = 0;
    for (int c : v.parts)
        if (s->nparts < 32)
            s->parts[s->nparts++] = c;
    s->status = v.status;
    snprintf(s->why, sizeof s->why, "%s", why.c_str());
    return v.has ? 0 : -1;
}

void nv_host_efx_send(nv_host *h, int kind, int a, int b)
{
    const std::vector<uint8_t> m = panel::efx_message((char)kind, a, b);
    h->post([h, m](long long) { nv_part_sysex(h->part, m.data(), (int)m.size()); });
}

int nv_host_sysfx(nv_host *h, nv_host_sysfx_state *s)
{
    struct Got {
        std::map<int, int> rev, eq;
        int cho[7] = {}, dly[11] = {};
        bool gs = false;
        std::atomic<bool> done{false};
    };
    auto got = std::make_shared<Got>();
    auto take = [h, got](long long) {
        got->rev = h->gs_rev;
        got->eq = h->gs_eq;
        got->gs = nv_part_gs_fx(h->part, got->cho, got->dly) != 0;
        got->done = true;
    };
    h->post(take);
    for (int i = 0; i < 200 && !got->done && !h->stopping(); i++)
        std::this_thread::sleep_for(std::chrono::milliseconds(1));
    if (!got->done)
        return -1;
    static const int TIME[8] = {80, 56, 64, 72, 64, 88, 32, 64};
    auto at = [](const std::map<int, int> &m, int k, int d) {
        auto it = m.find(k);
        return it != m.end() ? it->second : d;
    };
    s->rev_macro = at(got->rev, 0x30, -1);
    s->rev_level = at(got->rev, 0x33, 64);
    s->rev_time = at(got->rev, 0x34, TIME[s->rev_macro >= 0 && s->rev_macro < 8 ? s->rev_macro : 4]);
    s->rev_fb = s->rev_macro == 6 || s->rev_macro == 7 ? at(got->rev, 0x35, s->rev_macro == 6 ? 40 : 32) : -1;
    snprintf(s->room, sizeof s->room, "%s", h->room_now.c_str());
    s->gs = got->gs;
    for (int k = 0; k < 7; k++)
        s->cho[k] = got->cho[k];
    for (int k = 0; k < 11; k++)
        s->dly[k] = got->dly[k];
    for (int k = 0; k < 4; k++)
        s->eq[k] = at(got->eq, k, k % 2 ? 0x40 : 0);
    return 0;
}

void nv_host_sysfx_send(nv_host *h, int hi, int lo, int v)
{
    std::vector<uint8_t> x{0x41, 0x10, 0x42, 0x12, 0x40, (uint8_t)hi, (uint8_t)lo, (uint8_t)std::max(0, std::min(127, v))};
    x.push_back((uint8_t)((128 - (0x40 + hi + lo + x[7]) % 128) % 128));
    h->enqueue(Midi{6, 0, 0, 0, x});
}

int nv_host_synth_knobs(char *out, int cap)
{
    std::string all;
    for (int i = 0; i < panel::NSYNTH; i++) {
        const char **k = panel::SYNTH_KNOBS[i];
        std::string st;
        for (double v : panel::synth_steps(k[3])) {
            char b[24];
            snprintf(b, sizeof b, "%s%g", st.empty() ? "" : ",", v);
            st += b;
        }
        // (then the touch card's: its column, group, generic label, a switch's words -- panel::SYNTH_CARD)
        int at = -1;
        const char *const *c = panel::synth_card(k[1], &at);
        all += std::string(k[0]) + "\t" + std::to_string(panel::mk_index(k[1])) + "\t" + k[2] + "\t" + k[3] + "\t" + st
               + "\t" + (panel::synth_centred(k[3]) ? "1" : "0") + "\t" + (c ? c[1] : "") + "\t" + (c ? c[2] : k[0])
               + "\t" + (c ? c[3] : k[2]) + "\t" + (c ? c[4] : "") + "\t" + std::to_string(at) + "\n";
    }
    return copy_out(all, out, cap);
}

// (a row is a shown part: its place in pats skips the removed ones -- row_index)
int nv_host_synth_get(nv_host *h, int row, int layer, double *pn, char *own)
{
    size_t i;
    return row_index(h, row, i) ? h->synth_state(i, layer, pn, own) : 0;
}
void nv_host_synth_set(nv_host *h, int row, int layer, int knob, double v)
{
    size_t i;
    if (knob >= 0 && knob < NV_MK_N && row_index(h, row, i)) h->synth_set(i, layer, knob, v);
}
int nv_host_natural_get(nv_host *h, int row, const char *name, double *x)
{
    size_t i;
    if (x)
        *x = 0.0;
    if (!row_index(h, row, i))
        return -1;
    std::map<std::string, double> xs;
    const int mi = h->natural_state(i, xs);
    if (x && name) {
        auto it = xs.find(name);
        if (it != xs.end())
            *x = it->second;
    }
    return mi;
}
int nv_host_natural_set(nv_host *h, int row, const char *name, double x, int forget)
{
    size_t i;
    return row_index(h, row, i) && h->natural_set(i, name ? name : "", x, forget != 0) ? 1 : 0;
}
void nv_host_synth_forget(nv_host *h, int row, int layer, int knob)
{
    size_t i;
    if (knob >= 0 && knob < NV_MK_N && row_index(h, row, i)) h->synth_forget(i, layer, knob);
}
int nv_host_synth_send(nv_host *h, int row)
{
    size_t i;
    return row_index(h, row, i) ? h->synth_send(i) : 0;
}
int nv_host_synth_fmt(const char *kind, double v, const double *pn, char *out, int cap)
{
    return copy_out(panel::synth_fmt(kind, v, pn), out, cap);
}

int nv_host_messenger_line(nv_host *h, char *out, int cap)
{
    const std::string w = h->msgr && h->msgr->fd.load() >= 0 ? h->msgr->where() : h->msgr_out;
    return copy_out(w.empty() ? std::string(h->msgr_auto ? "-" : "") : w, out, cap);
}
int nv_host_messenger_reads(nv_host *h) { return h->msgr_reads ? 1 : 0; }
void nv_host_set_messenger_reads(nv_host *h, int on)
{
    h->msgr_reads_set = true;               // (the player's: kept over a Messenger's input opening)
    h->messenger_reading(on != 0);
}
int nv_host_messenger_pre107(nv_host *h) { return h->msgr_pre107 ? 1 : 0; }
void nv_host_set_messenger_pre107(nv_host *h, int on)
{
    h->msgr_pre107 = on != 0;
    const double v = on ? 1.0 : 0.0;
    h->post([h, v](long long) { nv_part_set(h->part, 9, v); });
}
// A PART's ROTARY HEARD: out[0] the mode (-1 its own way, 0 room, 1 mics),
// [1] the mics' spread in degrees (<0 the default); 0 no such row
int nv_host_rotary(nv_host *h, int row, double *out)
{
    size_t i;
    if (!row_index(h, row, i))
        return 0;
    h->rotary_refresh();
    std::lock_guard<std::mutex> lk(h->parts_mu);
    if (i >= h->pats.size())
        return 0;
    out[0] = h->pats[i].rot_mode;
    out[1] = h->pats[i].rot_sep < 0.0 ? -1.0 : h->pats[i].rot_sep * 180.0 / M_PI;
    return 1;
}
// A PART's CABINET (live.set_cabinet): *chosen its choice (-1 none: the
// voice's own), *now the one it plays through (0 its own), offer[] the
// choices its voice offers (patch_map.cab_choices) -- how many; -1 no such row
int nv_host_cabinet(nv_host *h, int row, int *chosen, int *now, int *offer, int cap)
{
    size_t i;
    if (!row_index(h, row, i))
        return -1;
    std::lock_guard<std::mutex> lk(h->parts_mu);
    if (i >= h->pats.size())
        return -1;
    const nv_host::PartAt &pa = h->pats[i];
    const int v = pa.want >= 0 ? pa.want_var : pa.var, p = pa.want >= 0 ? pa.want : pa.program;
    const bool dr = pa.want >= 0 ? pa.want_dr : pa.drums;
    *chosen = pa.cab;
    *now = dr ? 0 : (v >> 12) & 15;
    int n = 0;
    for (int c = 1; !dr && c < 16; c++)
        if (((h->with_cab(p, v, c) >> 12) & 15) == c) {
            if (n < cap)
                offer[n] = c;
            n++;
        }
    return n;
}
int nv_host_voicing(nv_host *h, int row, double *v, double *v0, double *cap, uint64_t have_[2], uint64_t own[2], int *building)
{
    have_[0] = have_[1] = own[0] = own[1] = 0;
    size_t i;
    if (!row_index(h, row, i))
        return 0;             // (no such part: no knobs)
    int p, var;
    nv_vkmask vmask;
    bool dr;
    std::array<double, NV_VK_N> vk;
    {
        std::lock_guard<std::mutex> lk(h->parts_mu);
        if (i >= h->pats.size())
            return 0;             // (no such part: no knobs)
        const nv_host::PartAt &pa = h->pats[i];
        const bool w = pa.want >= 0;
        p = w ? pa.want : pa.program;
        var = w ? pa.want_var : pa.var;
        dr = w ? pa.want_dr : pa.drums;
        vk = pa.vk;
        vmask = pa.vmask;
        *building = w ? 1 : 0;
    }
    if (!dr && !h->cls60)
        return 0;
    // (a kit: its keys' families' knobs, relative -- nv_host::kit_knobs)
    const NoteClass *k = dr ? nullptr : h->cls60(p & 127, var & 4095), *kc = dr ? nullptr : h->cls60(p & 127, 0);
    nv_vkmask have = dr ? h->kit_knobs(p, v0) : k ? nv_voicing_knobs(k, v0) : 0;
    if (!dr)
        have |= h->layer_knobs(p, var, v0) | h->bench_knobs(p, var, v0);
    double c0[NV_VK_N];
    const nv_vkmask hc = kc ? nv_voicing_knobs(kc, c0) : 0;
    for (int j = 0; j < NV_VK_N; j++) {
        if (!(have >> j & 1))
            continue;
        cap[j] = (hc >> j & 1) ? c0[j] : v0[j];
        v[j] = (vmask >> j & 1) ? vk[(size_t)j] : v0[j];
    }
    nv_vkmask_put(vmask & have, own);
    nv_vkmask_put(have, have_);
    return have != 0;
}
void nv_host_voicing_name(nv_host *h, int row, char *out, int cap)
{
    size_t i;
    if (cap <= 0)
        return;
    out[0] = 0;
    if (!row_index(h, row, i))
        return;
    int p, var;
    bool dr;
    {
        std::lock_guard<std::mutex> lk(h->parts_mu);
        if (i >= h->pats.size())
            return;
        const nv_host::PartAt &pa = h->pats[i];
        const bool w = pa.want >= 0;
        p = w ? pa.want : pa.program;
        var = w ? pa.want_var : pa.var;
        dr = w ? pa.want_dr : pa.drums;
    }
    snprintf(out, (size_t)cap, "%s", h->patch_name(p, dr ? 0 : var & 4095, dr).c_str());
}
void nv_host_voicing_labels(nv_host *h, int row, char *out, int cap)
{
    size_t i;
    if (cap <= 0)
        return;
    out[0] = 0;
    if (!row_index(h, row, i))
        return;
    int p, var;
    bool dr;
    {
        std::lock_guard<std::mutex> lk(h->parts_mu);
        if (i >= h->pats.size())
            return;
        const nv_host::PartAt &pa = h->pats[i];
        const bool w = pa.want >= 0;
        p = w ? pa.want : pa.program;
        var = w ? pa.want_var : pa.var;
        dr = w ? pa.want_dr : pa.drums;
    }
    if (dr)
        return;
    std::string s;
    const NoteClass *k = h->cls60 ? h->cls60(p & 127, var & 4095) : nullptr;
    if (k && k->organ && k->organ->hit)
        for (int r = 0; r < k->organ->n_rank && r < NV_VK_NSEC; r++)
            s += (r ? "\x1f" : "") + std::string(k->organ->rank[r].key, (size_t)k->organ->rank[r].keylen);
    s += '\x1e';
    const int en = h->var_entry_of && var ? h->var_entry_of(p & 127, var) : 0;
    if (en > 0 && en < (int)h->E.vents.size())
        for (size_t l = 0; l < h->E.vents[(size_t)en].lnames.size(); l++)
            s += (l ? "\x1f" : "") + h->E.vents[(size_t)en].lnames[l];
    snprintf(out, (size_t)cap, "%s", s.c_str());
}
void nv_host_set_voicing(nv_host *h, int row, int knob, double v)
{
    size_t i;
    if (row_index(h, row, i) && knob >= 0 && knob < NV_VK_N)
        h->set_voicing(i, knob, v, false);
}
void nv_host_set_voicing_many(nv_host *h, int row, const int *knob, const double *v, int n)
{
    size_t i;
    if (!row_index(h, row, i) || n <= 0)
        return;
    std::vector<std::pair<int, double>> kv;
    for (int j = 0; j < n; j++)
        kv.emplace_back(knob[j], v[j]);
    h->set_voicing_many(i, kv);
}
int nv_host_voicing_family(nv_host *h, int row)
{
    size_t i;
    if (!row_index(h, row, i) || !h->cls60)
        return 0;
    int p, var;
    bool dr;
    {
        std::lock_guard<std::mutex> lk(h->parts_mu);
        if (i >= h->pats.size())
            return 0;
        const nv_host::PartAt &pa = h->pats[i];
        const bool w = pa.want >= 0;
        p = w ? pa.want : pa.program;
        var = w ? pa.want_var : pa.var;
        dr = w ? pa.want_dr : pa.drums;
    }
    const NoteClass *k = dr ? nullptr : h->cls60(p & 127, var & 4095);
    return k ? k->tmpl.brass_fam : 0;
}
void nv_host_forget_voicing(nv_host *h, int row, int knob)
{
    size_t i;
    if (row_index(h, row, i))
        h->set_voicing(i, knob, 0.0, true);
}
void nv_host_set_cabinet(nv_host *h, int row, int choice)
{
    size_t i;
    if (row_index(h, row, i))
        h->set_cabinet(i, choice);
}
// A PART's PICKUP (live.set_pickup), as nv_host_cabinet: *chosen (-1 none),
// *now the one it plays through (0 its own), offer[] the PICKUP_CHOICES its
// voice offers (patch_map.pk_choices) -- how many; -1 no such row
int nv_host_pickup(nv_host *h, int row, int *chosen, int *now, int *offer, int cap)
{
    size_t i;
    if (!row_index(h, row, i))
        return -1;
    std::lock_guard<std::mutex> lk(h->parts_mu);
    if (i >= h->pats.size())
        return -1;
    const nv_host::PartAt &pa = h->pats[i];
    const int v = pa.want >= 0 ? pa.want_var : pa.var, p = pa.want >= 0 ? pa.want : pa.program;
    const bool dr = pa.want >= 0 ? pa.want_dr : pa.drums;
    *chosen = pa.pk;
    *now = dr ? 0 : (v >> 16) & 7;
    int n = 0;
    for (int c = 1; !dr && c < 8; c++)
        if (((h->with_cab(p, v, 0, c) >> 16) & 7) == c) {
            if (n < cap)
                offer[n] = c;
            n++;
        }
    return n;
}
void nv_host_set_pickup(nv_host *h, int row, int choice)
{
    size_t i;
    if (row_index(h, row, i))
        h->set_pickup(i, choice);
}

void nv_host_set_rotary(nv_host *h, int row, int mode, double spread_deg)
{
    size_t i;
    if (row_index(h, row, i))
        h->part_rotary(i, mode, spread_deg < 0.0 ? -1.0 : std::min(180.0, spread_deg) * M_PI / 180.0);
}

long nv_host_amp_seq(nv_host *h) { return nv_part_amp_seq(h->part); }
int nv_host_amp(nv_host *h, int row, double *out)
{
    size_t i;
    return row_index(h, row, i) ? h->amp_state(i, out) : 0;
}
int nv_host_drive(nv_host *h, int row, double *out)
{
    size_t i;
    return row_index(h, row, i) ? h->drive_state(i, out) : 0;
}
void nv_host_set_drive(nv_host *h, int row, double v)
{
    size_t i;
    if (row_index(h, row, i)) h->part_drive(i, v);
}

void nv_host_set_couplers(nv_host *h, int row, int v)
{
    size_t i;
    if (row_index(h, row, i)) h->part_couplers(i, v & 15);
}

void nv_host_set_rotor(nv_host *h, int row, int v)
{
    size_t i;
    if (row_index(h, row, i)) h->part_rotor(i, std::max(0, std::min(127, v)));
}

int nv_host_cmx_state(nv_host *h, int channel, nv_host_cmx *out)
{
    nv::Cmx m;
    if (!h->cmx_read(channel < 0 ? 0 : channel, m))
        return -1;
    memset(out, 0, sizeof *out);
    out->cc1 = m.cc1;
    out->cc2 = m.cc2;
    for (int r = 0; r < 6; r++)
        for (int c = 0; c < 11; c++) {
            const double *d = nv::cmx_find(m, r, c);
            out->depth[r][c] = d ? *d : nv::cmx_default(r, c);
        }
    for (const auto &e : nv::cmx_gm2_cells(m))
        if (e.second != 0.0 && out->ngm2 < 32) {
            out->gm2[out->ngm2].cc = e.first.first - 100;
            out->gm2[out->ngm2].dest = e.first.second;
            out->gm2[out->ngm2].depth = e.second;
            out->ngm2++;
        }
    return 0;
}

static void cmx_post(nv_host *h, int channel, const std::function<std::vector<uint8_t>(int)> &msg)
{
    for (int c = channel < 0 ? 0 : channel; c < (channel < 0 ? 16 : channel + 1); c++)
        h->enqueue(Midi{6, 0, 0, 0, msg(c)});
}
void nv_host_cmx_cell(nv_host *h, int channel, int src, int dest, int raw)
{
    if (src < 0 || src > 5 || dest < 0 || dest > 10) return;
    cmx_post(h, channel, [&](int c) { return nv::cmx_cell_message(c, src, dest, raw); });
}
void nv_host_cmx_assign(nv_host *h, int channel, int which, int cc)
{
    if (which != 4 && which != 5) return;
    cmx_post(h, channel, [&](int c) { return nv::cmx_assign_message(c, which, cc); });
}
void nv_host_cmx_range(int dest, int *lo, int *hi)
{
    *lo = dest == 0 ? 0x28 : 0;
    *hi = dest == 0 ? 0x58 : 127;
}
double nv_host_cmx_depth(int dest, int raw) { return nv::cmx_gs_depth(dest, raw); }
int nv_host_cmx_raw(int dest, double depth) { return nv::cmx_gs_raw(dest, depth); }
int nv_host_cmx_printed(int dest, double depth, char *out, int cap) { return copy_out(nv::cmx_printed(dest, depth), out, cap); }
int nv_host_last_ctl(nv_host *h, long long *when_ns)
{
    if (when_ns) *when_ns = h->last_ctl_ns.load();
    return h->last_ctl_code.load();
}
long long nv_host_now_ns(void)
{
    return std::chrono::duration_cast<std::chrono::nanoseconds>(std::chrono::steady_clock::now().time_since_epoch()).count();
}

int nv_host_udrum_tables(nv_host *h, char *out, int cap) { return copy_out(h->E.dkey, out, cap); }
int nv_host_udrum_state(nv_host *h, int set, int *out)
{
    panel::Host::USets u;
    if (!h->udrum_read(u))
        return -1;
    for (int i = 0; i < 128 * 16; i++)
        out[i] = -1;
    for (const auto &kv : u)
        if (kv.first.first == set && kv.first.second >= 0 && kv.first.second < 128)
            for (const auto &cv : kv.second)
                if (cv.first >= 0 && cv.first < 16)
                    out[kv.first.second * 16 + cv.first] = cv.second;
    return 0;
}
void nv_host_udrum_send(nv_host *h, int set, int key, int code, int v) { h->udrum_queue(set, key, code, v); }

int nv_host_chan_cc(nv_host *h, int channel, int cc)
{
    const int c = channel < 0 ? 0 : channel & 15;
    if (cc == 10) {                             // (as the part was sent it, before master pan)
        auto pr = h->gs_pan_raw.find(c);
        if (pr != h->gs_pan_raw.end())
            return pr->second;
    }
    return nv_part_chan_cc(h->part, c, cc);
}
void nv_host_chan_cc_send(nv_host *h, int channel, int cc, int v)
{
    v = std::max(0, std::min(127, v));
    for (int c = channel < 0 ? 0 : channel; c < (channel < 0 ? 16 : channel + 1); c++) {
        if (cc == NV_HOST_VSENSE) {             // (GS's 40 1x 1A, as a sequencer sends it)
            const int blk = c == 9 ? 0 : c < 9 ? c + 1 : c;
            std::vector<uint8_t> x{0x41, 0x10, 0x42, 0x12, 0x40, (uint8_t)(0x10 | blk), 0x1A, (uint8_t)v};
            x.push_back((uint8_t)((128 - (0x40 + x[5] + 0x1A + v) % 128) % 128));
            h->enqueue(Midi{6, 0, 0, 0, x});
        } else if (cc >= 0 && cc < 128)
            h->enqueue(Midi{2, c, cc, v, {}});
    }
}

int nv_host_control_kinds(char *out, int cap)
{
    std::string all;
    for (const auto &c : panel::CONTROLS)
        all += std::to_string(c.first) + "\t" + c.second + "\t" + panel::control_kind(c.first) + "\t"
               + std::to_string(panel::control_default(c.first)) + "\n";
    return copy_out(all, out, cap);
}
int nv_host_controls(nv_host *h, nv_host_control *out, int cap)
{
    const auto &cs = h->screen_controls;
    for (int i = 0; out && i < cap && i < (int)cs.size(); i++) {
        const auto &c = cs[(size_t)i];
        int sw[5] = {0, 0, 0, 0, 0};
        if (panel::control_switch(c.key))
            nv_part_switches(h->part, c.channel < 0 ? 0 : c.channel, sw);
        out[i].key = c.key;
        out[i].channel = c.channel;
        out[i].value = c.value;
        out[i].hotkey = c.hotkey;
        out[i].on = c.key == 64 ? sw[0] != 0 : c.key == 66 ? sw[1] != 0 : c.key == 67 ? sw[2] != 0
                  : c.key == 65 ? sw[3] != 0 : c.key == -3 ? sw[4] != 0 : 0;
    }
    return (int)cs.size();
}
int nv_host_control_add(nv_host *h, int key, int channel)
{
    if (!panel::control_label(key))
        return -1;
    h->screen_controls.push_back(panel::ScreenControl{key, channel < 0 ? -1 : channel & 15, panel::control_default(key), 0});
    return (int)h->screen_controls.size() - 1;
}
void nv_host_control_remove(nv_host *h, int index)
{
    if (index >= 0 && index < (int)h->screen_controls.size())
        h->screen_controls.erase(h->screen_controls.begin() + index);
}
void nv_host_control_set(nv_host *h, int index, int v)
{
    if (index < 0 || index >= (int)h->screen_controls.size())
        return;
    panel::ScreenControl &c = h->screen_controls[(size_t)index];
    c.value = panel::control_kind(c.key) == "bend" ? std::max(-8192, std::min(8191, v)) : std::max(0, std::min(127, v));
    h->control_send(c.key, c.value, c.channel);
}
void nv_host_control_hotkey(nv_host *h, int index, int key)
{
    if (index < 0 || index >= (int)h->screen_controls.size())
        return;
    for (auto &o : h->screen_controls)          // (a key is one control's)
        if (key && o.hotkey == key)
            o.hotkey = 0;
    h->screen_controls[(size_t)index].hotkey = key;
}

// THE ROUTES: the library's list (the session's or a preset's), the router
// built again from it -- as a preset's routes replace them (apply_setup)
static void set_routes(nv_host *h, const std::vector<std::array<int, 7>> &rs)
{
    const size_t had = h->E.routes.size() + (h->pks.empty() ? 0 : 1);
    std::vector<std::array<int, 7>> all = rs;
    if (!h->pks.empty())
        all.push_back(h->pedal_route);
    h->post([h, had, all](long long) {
        for (size_t q = had; q-- > 0;)
            nv_rt_del(h->router, (int)q);
        for (const auto &a : all)
            nv_rt_add(h->router, a[0], a[1], a[2], a[3], a[4], a[5], a[6]);
    });
    h->E.routes = rs;
    h->routes_replaced = all;
    h->session_routes = rs;
    h->session_routes_set = true;
}
int nv_host_routes(nv_host *h, int *out7, int cap)
{
    const auto &rs = h->E.routes;
    for (int i = 0; out7 && i < cap && i < (int)rs.size(); i++)
        for (int k = 0; k < 7; k++)
            out7[i * 7 + k] = rs[(size_t)i][(size_t)k];
    return (int)rs.size();
}
int nv_host_route_text(const int *r7, char *out, int cap)
{
    std::array<int, 7> a;
    for (int k = 0; k < 7; k++)
        a[(size_t)k] = r7[k];
    std::string t = panel::describe(a);
    if (a[2] >= NV_DST_VOICE && a[2] < NV_DST_VOICE + NV_VK_N) {     // (a VOICE knob: its name, not its key)
        const std::string num = "\xe2\x86\x92 " + std::to_string(a[2]);
        const size_t at = t.find(num);
        if (at != std::string::npos)
            t.replace(at, num.size(), std::string("\xe2\x86\x92 voice ") + nv_host::VK_NAMES[a[2] - NV_DST_VOICE]);
    }
    return copy_out(t, out, cap);
}
void nv_host_route_add(nv_host *h, const int *r7)
{
    std::vector<std::array<int, 7>> rs = h->E.routes;
    std::array<int, 7> a;
    for (int k = 0; k < 7; k++)
        a[(size_t)k] = r7[k];
    rs.push_back(a);
    set_routes(h, rs);
}
void nv_host_route_remove(nv_host *h, int index)
{
    std::vector<std::array<int, 7>> rs = h->E.routes;
    if (index < 0 || index >= (int)rs.size())
        return;
    rs.erase(rs.begin() + index);
    set_routes(h, rs);
}
void nv_host_learn_key(nv_host *h, int on)
{
    h->learnt_ch = -1;
    h->learnt_note = -1;
    h->learning = on ? 1 : 0;
}
int nv_host_learnt_key(nv_host *h, int *channel, int *note)
{
    if (h->learning != 2)
        return 0;
    if (channel) *channel = h->learnt_ch;
    if (note) *note = h->learnt_note;
    h->learning = 0;
    return 1;
}

// ---- THE VOICE CARD's DEFAULTS, AND A SCENE's KNOBS (hostlive.h's voice_defaults, scene_take) ----

bool nv_host::voice_of(size_t row, int &program, int &var)
{
    std::lock_guard<std::mutex> lk(parts_mu);
    if (row >= pats.size() || pats[row].gone)
        return false;
    const PartAt &pa = pats[row];
    const bool w = pa.want >= 0;
    if (w ? pa.want_dr : pa.drums)
        return false;
    program = (w ? pa.want : pa.program) & 127;
    var = (w ? pa.want_var : pa.var) & 4095;
    return true;
}

// a part's knobs as the session keeps them (only those it has made its own; none: the voice as built)
sess::J nv_host::knobs_of(size_t row)
{
    sess::J k = sess::obj();
    std::map<std::string, double> xs;
    if (natural_state(row, xs) >= 0 && !xs.empty()) {      // (a synth's natural voice, for the program it plays)
        sess::J no = sess::obj();
        for (const auto &kv : xs)
            no.o[kv.first] = sess::real(kv.second);
        k.o["natural"] = no;
    }
    PartAt pa;
    {
        std::lock_guard<std::mutex> lk(parts_mu);
        if (row >= pats.size() || pats[row].gone || pats[row].drums)
            return k;
        pa = pats[row];
    }
    if (pa.vmask) {
        sess::J vo = sess::obj();
        for (int vi = 0; vi < NV_VK_N; vi++)
            if (pa.vmask >> vi & 1)
                vo.o[nv_host::VK_NAMES[vi]] = sess::real(pa.vk[(size_t)vi]);
        k.o["voicing"] = vo;
    }
    if (k.get("natural")) {
        sess::J hh = sess::arr();
        for (int q : pa.hand)
            if (q >= 0 && q < NV_MK_N)
                hh.a.push_back(sess::str(panel::MK_NAMES[q]));
        k.o["natural_hand"] = hh;
    }
    for (int lay = 0; lay < 2; lay++) {
        double pn[NV_MK_N];
        char own[NV_MK_N];
        if (synth_state(row, lay, pn, own) <= lay)
            continue;
        sess::J sy = sess::obj();
        for (int q = 0; q < NV_MK_N; q++)
            if (own[q])
                sy.o[panel::MK_NAMES[q]] = sess::real(pn[q]);
        if (!sy.o.empty())
            k.o[lay ? "synth_b" : "synth"] = sy;
    }
    return k;
}

// a part's knobs made exactly these (every other the voice's own): between two blocks, the engine's
// own calls -- after a program's swap the patch is the new one
void nv_host::knobs_put(size_t row, const sess::J &k, bool fresh)
{
    std::array<double, NV_VK_N> vk{};
    nv_vkmask vm = 0;
    if (const sess::J *vo = k.get("voicing"))
        for (int vi = 0; vi < NV_VK_N && vo->is(sess::J::OBJ); vi++)
            if (const sess::J *x = vo->get(VK_NAMES[vi]))
                if (x->is(sess::J::NUM)) {
                    vk[(size_t)vi] = x->d();
                    vm |= NV_VK_BIT(vi);
                }
    std::map<std::string, double> nat;
    if (const sess::J *no = k.get("natural"))
        for (const auto &kv : no->o)
            if (kv.second.is(sess::J::NUM) && kv.second.d() != 0.0)
                nat[kv.first] = kv.second.d();
    std::set<int> hand;
    if (const sess::J *nh = k.get("natural_hand"))
        for (const sess::J &x : nh->a)
            if (x.is(sess::J::STR) && panel::mk_index(x.s.c_str()) >= 0)
                hand.insert(panel::mk_index(x.s.c_str()));
    std::map<int, double> syn[2];
    for (int lay = 0; lay < 2; lay++)
        if (const sess::J *sy = k.get(lay ? "synth_b" : "synth"))
            for (const auto &kv : sy->o) {
                const int mk = panel::mk_index(kv.first.c_str());
                if (mk >= 0 && (kv.second.is(sess::J::NUM) || kv.second.is(sess::J::BOOL)))
                    syn[lay][mk] = kv.second.d();
            }
    post([this, row, vk, vm, nat, hand, syn, fresh](long long) {
        if (row >= pats.size() || pats[row].gone || pats[row].drums)
            return;
        const int pi = pats[row].pi;
        {
            std::lock_guard<std::mutex> lk(parts_mu);
            PartAt &pa = pats[row];
            nat_sync(pa);
            pa.nat = nat;
            pa.hand = hand;
        }
        for (int lay = 0; lay < 2; lay++) {
            double pn[NV_MK_N];
            char own[NV_MK_N];
            // (a voice just picked: its swap is queued in the part -- run at the next block -- so its
            //  knobs go behind it, a session's way; a fresh patch has none of its own to let go)
            if (fresh || nv_part_synth_get(part, pi, lay, pn, own) <= lay) {
                for (const auto &kv : syn[lay])
                    nv_part_synth_set_later(part, pi, lay, kv.first, kv.second);
                continue;
            }
            for (int q = 0; q < NV_MK_N; q++) {
                auto it = syn[lay].find(q);
                if (it != syn[lay].end())
                    nv_part_synth_set(part, pi, lay, q, it->second);
                else if (own[q])
                    nv_part_synth_forget(part, pi, lay, q);
            }
        }
        voicing_apply(row, vk, vm);
    });
}

bool nv_host::voice_default_has(size_t row)
{
    int p, v;
    if (!voice_of(row, p, v))
        return false;
    std::lock_guard<std::mutex> lk(vd_mu);
    return voice_defaults.get(voice_key(p, v)) != nullptr;
}

bool nv_host::voice_default(size_t row, const std::string &what, std::string &err)
{
    int p, v;
    if (!voice_of(row, p, v)) {
        err = "no part " + std::to_string(row) + ", or a drum set";
        return false;
    }
    const std::string key = voice_key(p, v);
    if (what == "set") {
        const sess::J k = knobs_of(row);
        std::lock_guard<std::mutex> lk(vd_mu);
        if (k.o.empty())
            voice_defaults.o.erase(key);        // (the voice as built: no default to keep)
        else
            voice_defaults.o[key] = k;
    } else if (what == "clear") {
        std::lock_guard<std::mutex> lk(vd_mu);
        voice_defaults.o.erase(key);
    } else if (what == "reset") {
        sess::J k = sess::obj();
        {
            std::lock_guard<std::mutex> lk(vd_mu);
            if (const sess::J *d = voice_defaults.get(key))
                k = *d;
        }
        knobs_put(row, k);
    } else {
        err = "voice_default: \"set\", \"clear\" or \"reset\"";
        return false;
    }
    return true;
}

// (a part picked to a voice: its default, if it has one -- the swap's, or the pick's when already that voice)
void nv_host::default_apply(size_t row, int program, int var, bool fresh)
{
    sess::J k;
    {
        std::lock_guard<std::mutex> lk(vd_mu);
        const sess::J *d = voice_defaults.get(voice_key(program, var));
        if (!d)
            return;
        k = *d;
    }
    knobs_put(row, k, fresh);
}

sess::J nv_host::scene_take()
{
    sess::J s = sess::obj(), ev = sess::arr(), parts = sess::arr();
    for (const auto &e : scene_now())
        ev.a.push_back(sess::str(e));
    s.o["events"] = ev;
    size_t n;
    {
        std::lock_guard<std::mutex> lk(parts_mu);
        n = pats.size();
    }
    for (size_t r = 0; r < n; r++) {
        int p, v;
        if (!voice_of(r, p, v))
            continue;
        sess::J e = sess::obj();
        e.o["row"] = sess::integer((long)r);
        e.o["program"] = sess::integer(p);
        e.o["variation"] = sess::integer(v);
        e.o["knobs"] = knobs_of(r);
        parts.a.push_back(e);
    }
    s.o["parts"] = parts;
    std::lock_guard<std::mutex> lk(vd_mu);
    s.o["voice_defaults"] = voice_defaults;
    return s;
}

// a scene put back: its events; each part's knobs where that part plays the voice they are of; the
// voices' defaults it keeps over those of the same voices (others left)
std::string nv_host::scene_put(const sess::J &scene)
{
    std::vector<std::string> ev;
    const sess::J *ea = scene.is(sess::J::ARR) ? &scene : scene.get("events");
    if (ea && ea->is(sess::J::ARR))
        for (const auto &e : ea->a)
            if (e.is(sess::J::STR))
                ev.push_back(e.s);
    std::string said = std::to_string(scene_recall(ev)) + " events";
    if (!scene.is(sess::J::OBJ))
        return said;
    if (const sess::J *vd = scene.get("voice_defaults"); vd && vd->is(sess::J::OBJ)) {
        std::lock_guard<std::mutex> lk(vd_mu);
        for (const auto &kv : vd->o)
            voice_defaults.o[kv.first] = kv.second;
    }
    int put = 0;
    if (const sess::J *ps = scene.get("parts"); ps && ps->is(sess::J::ARR))
        for (const sess::J &e : ps->a) {
            const sess::J *r = e.get("row"), *pg = e.get("program"), *va = e.get("variation"), *k = e.get("knobs");
            int p, v;
            if (!r || !pg || !k || !k->is(sess::J::OBJ) || r->i(-1) < 0 || !voice_of((size_t)r->i(), p, v))
                continue;
            if (p != (int)pg->i(-1) || v != (int)(va ? va->i(0) : 0))
                continue;                   // (another voice there now: its knobs are not this one's)
            knobs_put((size_t)r->i(), *k);
            put++;
        }
    return said + ", " + std::to_string(put) + " part(s)' knobs";
}

int nv_host_scenes(nv_host *h, char *names, int cap)
{
    std::string all;
    sess::J d;
    if (!h->session_path.empty() && sess::load(h->scenes_path(), d))
        for (const auto &kv : d.o)
            all += (all.empty() ? "" : "\n") + kv.first;
    return copy_out(all, names, cap);
}
int nv_host_scene_save(nv_host *h, const char *name, char *msg, int cap)
{
    if (!name || !*name || h->session_path.empty())
        return copy_out("no name, or no session path (nv_host_set_session_path)", msg, cap), -1;
    const sess::J sc = h->scene_take();
    sess::J d;
    if (!sess::load(h->scenes_path(), d))
        d = sess::obj();
    d.o[name] = sc;
    if (!sess::save(h->scenes_path(), d))
        return copy_out("could not write " + h->scenes_path(), msg, cap), -1;
    const sess::J *ev = sc.get("events"), *ps = sc.get("parts");
    copy_out("scene '" + std::string(name) + "': " + std::to_string(ev ? ev->a.size() : 0) + " events, "
             + std::to_string(ps ? ps->a.size() : 0) + " part(s)' knobs", msg, cap);
    return 0;
}
int nv_host_scene_recall(nv_host *h, const char *name, char *msg, int cap)
{
    sess::J d;
    const sess::J *p = name && !h->session_path.empty() && sess::load(h->scenes_path(), d) ? d.get(name) : nullptr;
    if (!p || !(p->is(sess::J::ARR) || p->is(sess::J::OBJ)))
        return copy_out(std::string("no scene '") + (name ? name : "") + "'", msg, cap), -1;
    copy_out("scene '" + std::string(name) + "': " + h->scene_put(*p), msg, cap);
    return 0;
}

void nv_host_gs_reset(nv_host *h)
{
    std::vector<uint8_t> x{0x41, 0x10, 0x42, 0x12, 0x40, 0x00, 0x7F, 0x00, 0x41};
    h->enqueue(Midi{6, 0, 0, 0, x});
}

// libnative's own directory (relocate.h): where the library holding this is
const char *nv_native_dir(void)
{
    static std::string dir;
    static bool done = false;
    if (!done) {
        Dl_info di;
        if (dladdr((const void *)&nv_native_dir, &di) && di.dli_fname) {
            char real[4096];
            std::string p = realpath(di.dli_fname, real) ? std::string(real) : std::string(di.dli_fname);
            dir = p.substr(0, p.rfind('/') == std::string::npos ? 0 : p.rfind('/'));
        }
        done = true;
    }
    return dir.c_str();
}

}  // extern "C"

// ---- THE BUILDER CARD's DRAFT (see hostlive.h Draft) ----
extern "C" int nv_uorgan_rank_voice(const char *build_json, const char *voicing_json, char *out, int outlen,
                                    void (*progress)(void *, double), void *ctx, const volatile int *cancel);

std::string nv_host::ui_file(const char *rel) const
{
    const std::string p = presets_default_path();
    const size_t k = p.rfind("/ui/");
    return (k == std::string::npos ? std::string("ui/") : p.substr(0, k + 4)) + rel;
}

namespace {

// a description's rank by its class (the host's own: its host_rank), null none
sess::J *rank_in(sess::J &desc, const std::string &cls)
{
    auto nm = desc.o.find("name");
    if (nm != desc.o.end() && nm->second.is(sess::J::STR) && nm->second.s == cls) {
        auto h = desc.o.find("host_rank");
        return h != desc.o.end() && h->second.is(sess::J::OBJ) ? &h->second : nullptr;
    }
    auto rs = desc.o.find("ranks");
    if (rs == desc.o.end() || !rs->second.is(sess::J::OBJ))
        return nullptr;
    auto r = rs->second.o.find(cls);
    return r != rs->second.o.end() && r->second.is(sess::J::OBJ) ? &r->second : nullptr;
}

// every rank with a build: (class, its object)
std::vector<std::pair<std::string, sess::J *>> ranks_in(sess::J &desc)
{
    std::vector<std::pair<std::string, sess::J *>> out;
    if (auto rs = desc.o.find("ranks"); rs != desc.o.end() && rs->second.is(sess::J::OBJ))
        for (auto &kv : rs->second.o)
            if (kv.second.get("build"))
                out.push_back({kv.first, &kv.second});
    auto nm = desc.o.find("name");
    if (nm != desc.o.end() && nm->second.is(sess::J::STR))
        if (sess::J *h = rank_in(desc, nm->second.s); h && h->get("build"))
            out.push_back({nm->second.s, h});
    return out;
}

double jnum(const sess::J *j, double d = 0.0) { return j ? j->d(d) : d; }

// the mean power of a rank's tables at its level keys (its points blended as the engine blends
// them, nv_pb_table_at), dB
double table_power_db(const sess::J *pts, const sess::J &build)
{
    NvBakedStop t{};
    if (!pts || !pts->is(sess::J::ARR))
        return 0.0;
    for (const sess::J &p : pts->a) {
        if (t.n_pts >= 8 || p.a.size() != 2)
            continue;
        t.pts_hz[t.n_pts] = p.a[0].d();
        for (int h = 0; h < 32 && h < (int)p.a[1].a.size(); h++)
            t.pts_g[t.n_pts][h] = p.a[1].a[(size_t)h].d();
        t.n_pts++;
    }
    const sess::J *pl = build.get("place");
    const double ratio = pl ? jnum(pl->get("ratio"), 1.0) : 1.0;
    std::vector<int> keys;
    if (const sess::J *k = build.get("level_keys"); k && k->is(sess::J::ARR))
        for (const sess::J &x : k->a)
            keys.push_back((int)x.d());
    if (keys.empty())
        keys = {48, 60, 72};
    double sum = 0.0;
    for (int k : keys) {
        double g[32], pw = 0.0;
        nv_pb_table_at(&t, 440.0 * std::pow(2.0, (k - 69) / 12.0) * ratio, g);
        for (double x : g)
            pw += x * x;
        sum += pw;
    }
    return 10.0 * std::log10(std::max(sum / (double)keys.size(), 1e-30));
}

struct VoiceCtx {
    nv_host *h;
    double p0, p1;
};
void voice_progress(void *c, double f)
{
    VoiceCtx *v = (VoiceCtx *)c;
    std::lock_guard<std::mutex> lk(v->h->draft_mu);
    v->h->draft.job_prog = v->p0 + (v->p1 - v->p0) * std::min(1.0, std::max(0.0, f));
}

}  // namespace

void nv_host::draft_close()
{
    {
        std::lock_guard<std::mutex> lk(draft_mu);
        draft.cancel = 1;
    }
    if (voicer.joinable())
        voicer.join();
    std::lock_guard<std::mutex> lk(draft_mu);
    draft.busy = false;
    draft.cancel = 0;
}

// (the pipe bench's thread stopped: at shutdown)
void nv_host::bench_close()
{
    {
        std::lock_guard<std::mutex> lk(bench.mu);
        bench.cancel = 1;
        bench.want.clear();
    }
    if (bench.th.joinable())
        bench.th.join();
    if (psy_th.joinable())
        psy_th.join();
}

bool nv_host::draft_install(std::string &err)
{
    auto u = std::make_unique<UOrgan>();
    {
        std::lock_guard<std::mutex> lk(draft_mu);
        if (!draft.on) {
            err = "no organ open";
            return false;
        }
        u->id = "~draft";
        u->name = draft.name;
        u->fp = draft.fp;
        u->fv = draft.fv;
        u->desc = sess::dump(draft.desc);
        if (draft.layered) {
            u->layout = sess::dump(draft.layout);
            u->slot = draft.slot;               // (shown in its bank while it is voiced)
        }
        u->hidden = true;
    }
    if (!uorg_build(*u, err))
        return false;
    int saved_oid = 0, old_uidx;
    size_t idx;
    std::string did;
    {
        std::lock_guard<std::mutex> lk(draft_mu);
        old_uidx = draft.uidx;
        did = draft.id;
    }
    {
        std::lock_guard<std::mutex> lk(uorg_mu);
        if (old_uidx >= 0 && (size_t)old_uidx < uorgs.size())
            uorgs[(size_t)old_uidx]->gone = true;
        // (the organ it was saved as: a part moved to it by the save plays the draft's changes too)
        if (!did.empty())
            for (const auto &o : uorgs)
                if (!o->gone && !o->hidden && o->id == did)
                    saved_oid = o->oid;
        uorgs.push_back(std::move(u));
        idx = uorgs.size() - 1;
    }
    {
        std::lock_guard<std::mutex> lk(draft_mu);
        draft.uidx = (int)idx;
    }
    std::vector<size_t> rows;
    // (the parts playing the draft -- any of its organs so far, a pick to one still on its way, or the
    //  organ it was saved as: picked to it as it is now, each one's stops drawn again by name)
    std::map<int, std::vector<std::string>> mine;     // (oid -> its stops' names)
    int new_oid = 0;
    {
        std::lock_guard<std::mutex> lk(uorg_mu);
        for (size_t i = 0; i < uorgs.size(); i++)
            if (i != idx && ((uorgs[i]->hidden && uorgs[i]->id == "~draft") || (saved_oid && uorgs[i]->oid == saved_oid)))
                mine[uorgs[i]->oid] = uorgs[i]->st.names;
        new_oid = uorgs[idx]->oid;
    }
    std::vector<int> row_oid;
    {
        std::lock_guard<std::mutex> lk(parts_mu);
        for (size_t i = 0; i < pats.size(); i++) {
            const PartAt &pa = pats[i];
            const int v = pa.want >= 0 ? pa.want_var : pa.var;
            if (pa.gone || (pa.want >= 0 ? pa.want_dr : pa.drums) || !(v >> 20))
                continue;
            const int o = nv_voicing_oid((v >> 20) & 2047);
            if (mine.count(o)) {
                rows.push_back(i);
                row_oid.push_back(o);
            }
        }
    }
    // (...and a row picked to the draft at its last install whose pick has not come in yet -- two changes with no
    //  block between them: the part's row still shows what it played before, and that pick, when it runs, finds
    //  its organ gone. Picked again to this one; its drawn stops as that install kept them)
    std::vector<size_t> pending;
    {
        std::lock_guard<std::mutex> lk(draft_mu);
        for (auto &kv : draft.sent)
            if (std::find(rows.begin(), rows.end(), kv.first) == rows.end())
                pending.push_back(kv.first);
    }
    // (a pick sent: counted until it has run -- the posts run in order)
    auto send = [&](size_t r) {
        {
            std::lock_guard<std::mutex> lk(draft_mu);
            draft.sent[r]++;
        }
        pick_row(r, UORG_PICK + (int)idx);
        post([this, r](long long) {
            std::lock_guard<std::mutex> lk(draft_mu);
            auto it = draft.sent.find(r);
            if (it != draft.sent.end() && --it->second <= 0)
                draft.sent.erase(it);
        });
    };
    for (size_t r : pending) {
        {
            std::lock_guard<std::mutex> lk(keep_mu);
            if (r < pats.size() && pats[r].keep_oid)
                pats[r].keep_oid = new_oid;
        }
        send(r);
    }
    for (size_t ri = 0; ri < rows.size(); ri++) {
        const size_t r = rows[ri];
        const std::vector<std::string> &names = mine[row_oid[ri]];
        int pi;
        {
            std::lock_guard<std::mutex> lk(parts_mu);
            pi = pats[r].pi;
        }
        std::vector<char> d;
        drawn_of(pi, d);
        std::vector<std::string> keep;
        for (size_t i = 0; i < d.size() && i < names.size(); i++)
            if (d[i])
                keep.push_back(names[i]);
        {
            std::lock_guard<std::mutex> lk(keep_mu);
            pats[r].keep_drawn = keep;
            pats[r].keep_oid = keep.empty() ? 0 : new_oid;
        }
        send(r);
    }
    // (an organ of the player's sounding for the first time: on the row it was made on)
    int first_row = -1;
    {
        std::lock_guard<std::mutex> lk(draft_mu);
        if (draft.layered && old_uidx < 0 && rows.empty())
            first_row = draft.row;
    }
    if (first_row >= 0)
        send((size_t)first_row);
    return true;
}

// EVERY RANK's GAIN, the gain rule: its first gain moved by its own simulated balance level's move,
// less its tables' power move at its level keys -- the reference's too (voiced louder, it is
// louder). A rank pinned at a level against the reference (balance a number: the Vox Humana) moves
// with the reference instead. A rank HOLDING ITS LEVEL (draft_job: its "own" its loudness as before
// each change) keeps it. An untouched rank keeps its first gain to the bit
void nv_host::draft_gains()
{
    for (auto &rk : ranks_in(draft.desc)) {
        const sess::J *f = rank_in(draft.first, rk.first);
        const sess::J *b = rk.second->get("build");
        if (!f || !b)
            continue;
        const sess::J *bal = b->get("balance");
        const bool pinned = bal && bal->is(sess::J::NUM);
        auto dl = draft.delta.find(rk.first);
        const double own = dl != draft.delta.end() ? dl->second.first : 0.0;
        const double dp = dl != draft.delta.end() ? dl->second.second : 0.0;
        const double move = (pinned ? draft.ref_shift : own) - dp;
        const double g0 = jnum(f->get("initial_gain"));
        rk.second->o["initial_gain"] = move == 0.0 ? f->o.at("initial_gain") : sess::real(g0 * std::pow(10.0, move / 20.0));
    }
}

bool nv_host::draft_voice(const std::string &rank, const sess::J &build, std::string &err)
{
    {
        std::lock_guard<std::mutex> lk(draft_mu);
        if (!draft.on) {
            err = "no organ open";
            return false;
        }
        if (draft.busy) {                   // (one after another: queued -- a rank's newer change in its place)
            for (auto &q : draft.queue)
                if (q.first == rank) {
                    q.second = sess::dump(build);
                    return true;
                }
            draft.queue.push_back({rank, sess::dump(build)});
            return true;
        }
        sess::J *r = rank_in(draft.desc, rank);
        if (!r || !r->get("build")) {
            err = "that rank has no construction to voice";
            return false;
        }
        draft.busy = true;
        draft.job_rank = rank;
        draft.job_err.clear();
        draft.job_prog = 0.0;
        draft.cancel = 0;
    }
    if (voicer.joinable())
        voicer.join();
    const std::string b = sess::dump(build);
    voicer = std::thread([this, rank, b] {
        std::string rk = rank, bj = b;
        for (;;) {
            draft_job(rk, bj);
            std::lock_guard<std::mutex> lk(draft_mu);
            if (draft.queue.empty() || !draft.on || !draft.job_err.empty()) {
                draft.queue.clear();
                return;
            }
            rk = draft.queue.front().first;
            bj = draft.queue.front().second;
            draft.queue.pop_front();
            draft.busy = true;
            draft.job_rank = rk;
            draft.job_prog = 0.0;
            draft.cancel = 0;
        }
    });
    return true;
}

void nv_host::draft_job(const std::string &rank, const std::string &build)
{
    auto t0 = std::chrono::steady_clock::now();
    std::string first_v, err;
    {
        std::lock_guard<std::mutex> lk(draft_mu);
        const sess::J *v = draft.first.get("voicing");
        first_v = v ? sess::dump(*v) : "{}";
    }
    auto finish = [&](const std::string &e) {
        std::lock_guard<std::mutex> lk(draft_mu);
        draft.busy = false;
        draft.job_err = e;
        draft.job_prog = 1.0;
        draft.job_s = std::chrono::duration<double>(std::chrono::steady_clock::now() - t0).count();
    };
    // (a voicing's own buffer and error: the followers' run side by side, each on a thread of its own)
    struct Run {
        std::vector<char> buf = std::vector<char>(1 << 20);
        std::string err;
    };
    Run main_run;
    std::string &err_main = main_run.err;
    auto run = [&](Run &R, const std::string &bj, const std::string &vj, sess::J &out, double p0, double p1) {
        std::string &err = R.err;
        VoiceCtx c{this, p0, p1};
        const int ok = nv_uorgan_rank_voice(bj.c_str(), vj.c_str(), R.buf.data(), (int)R.buf.size(),
                                            p1 > p0 ? voice_progress : nullptr, &c, &draft.cancel);
        sess::parse(R.buf.data(), out);
        if (!ok) {
            const sess::J *e = out.get("error");
            err = e && e->is(sess::J::STR) ? e->s : "not voiced";
        }
        return ok != 0;
    };
    // ONE RANK VOICED from build under the organ's voicing vj, over p0..p1 of the job: its first
    // (its first construction under the first voicing: the gain rule's "old", kept) against its now;
    // back to both firsts, exactly its first rank. base/now given back (now empty when the first)
    auto voice_one = [&](Run &R, const std::string &rk, const std::string &bj, const std::string &vj, double p0, double p1,
                         sess::J &base, sess::J &now) {
        std::string orig;
        bool have_base;
        {
            std::lock_guard<std::mutex> lk(draft_mu);
            const sess::J *f = rank_in(draft.first, rk);
            const sess::J *fb = f ? f->get("build") : nullptr;
            orig = fb ? sess::dump(*fb) : "";
            have_base = draft.base.count(rk) > 0;
            if (have_base)
                base = draft.base[rk];
        }
        const bool same = bj == orig && vj == first_v;
        now = sess::J();
        if (!same) {
            const double pm = have_base ? p0 : (p0 + p1) / 2;
            if (!have_base) {
                if (!run(R, orig, first_v, base, p0, pm))
                    return false;
                std::lock_guard<std::mutex> lk(draft_mu);
                draft.base[rk] = base;
            }
            if (!run(R, bj, vj, now, pm, p1))
                return false;
        }
        std::lock_guard<std::mutex> lk(draft_mu);
        sess::J *r = rank_in(draft.desc, rk);
        const sess::J *f = rank_in(draft.first, rk);
        if (!r || !f)
            return true;
        sess::J nb;
        sess::parse(bj, nb);
        const sess::J *bal = nb.get("balance");
        const bool is_ref = bal && bal->is(sess::J::STR) && bal->s == "reference";
        if (same) {
            *r = *f;
            draft.delta.erase(rk);
            if (is_ref)
                draft.ref_shift = 0.0;
            return true;
        }
        double own = jnum(now.get("balance_db")) - jnum(base.get("balance_db"));
        const double dp = table_power_db(now.get("points"), nb) - table_power_db(base.get("points"), nb);
        // HOLD LEVEL (build "hold", absent true -- Ben 2026-12-05: a voicer regulates a changed pipe back
        // to its place): its loudness as before this change. "own" is the loudness move against its first
        // (draft_gains moves its gain by own - dp: the tables' power cancelled), so it is kept -- a pipe's,
        // a rank's or a wind's change heard as colour. Not the reference (the others follow it), and not a
        // rank's first voicing where it was placed (from its template: the physics' level)
        const sess::J *hd = nb.get("hold");
        if (!is_ref && (!hd || !hd->is(sess::J::BOOL) || hd->b)) {
            auto pd = draft.delta.find(rk);
            if (pd != draft.delta.end())
                own = pd->second.first;
            else if (!draft.fresh.count(rk))
                own = 0.0;
        }
        draft.delta[rk] = {own, dp};
        if (is_ref)
            draft.ref_shift = own;
        r->o["mode_gains_points"] = now.o["points"];
        if (const sess::J *pts = now.get("points"); pts && !pts->a.empty())
            r->o["mode_gains"] = pts->a.back().a[1];
        // (its speech and wind moved as its construction moved them: the device's first against its now)
        auto moved = [&](const char *field, const char *k, bool ratio) {
            const sess::J *fv = f->get(field), *a = now.get(k), *b0 = base.get(k);
            if (!fv || !fv->is(sess::J::NUM) || !a || !b0 || !a->is(sess::J::NUM) || !b0->is(sess::J::NUM))
                return;
            const double x = ratio ? (b0->d() != 0.0 ? fv->d() * a->d() / b0->d() : fv->d()) : fv->d() + a->d() - b0->d();
            r->o[field] = sess::real(x);
        };
        moved("speech_cycles", "speech_cycles", true);
        moved("speech_harmonic_exp", "speech_exp", false);
        moved("wind_pitch_exp", "wind_a", false);
        moved("wind_level_exp", "wind_b", false);
        moved("wind_draw_units", "draw_at_unit", true);
        moved("wind_draw_exp", "draw_exp", false);
        r->o["build"] = nb;
        return true;
    };

    // THE RANK, and -- the reference's -- the ranks whose speech is scaled from its (place.speech
    // "modes"): its speech moved by its construction (the device's first against its now), so theirs
    std::string cur_v;
    std::vector<std::string> deps;
    bool is_ref = false;
    {
        std::lock_guard<std::mutex> lk(draft_mu);
        const sess::J *v = draft.desc.get("voicing");
        cur_v = v ? sess::dump(*v) : "{}";
        sess::J nb;
        sess::parse(build, nb);
        const sess::J *bal = nb.get("balance");
        is_ref = bal && bal->is(sess::J::STR) && bal->s == "reference";
        if (is_ref)
            for (auto &kv : ranks_in(draft.desc)) {
                const sess::J *pl = kv.second->get("build")->get("place");
                const sess::J *sp = pl ? pl->get("speech") : nullptr;
                if (kv.first != rank && sp && sp->is(sess::J::STR) && sp->s == "modes")
                    deps.push_back(kv.first);
            }
    }
    const double share = 1.0 / (1.0 + 0.5 * (double)deps.size());   // (a follower: half a rank's time, its first known)
    sess::J base, now;
    // (the reference under the first voicing: its own speech is its own, and back to its first construction
    // it is its first rank -- the followers then back to theirs)
    if (!voice_one(main_run, rank, build, is_ref ? first_v : cur_v, 0.0, share, base, now))
        return finish(err_main);
    if (is_ref && !deps.empty()) {
        // the organ's voicing: its speech reference the reference's pipe as now, its speech as moved
        sess::J fv, nv, nb;
        sess::parse(first_v, fv);
        sess::parse(build, nb);
        nv = fv;
        double rc = 1.0, re = 0.0;
        if (!now.is(sess::J::NUL)) {
            const double b0 = jnum(base.get("speech_cycles"), 0.0), a0 = jnum(now.get("speech_cycles"), 0.0);
            rc = b0 > 0.0 && a0 > 0.0 ? a0 / b0 : 1.0;
            re = jnum(now.get("speech_exp")) - jnum(base.get("speech_exp"));
            sess::J lay = sess::obj(), ch = sess::obj();
            lay.o["kind"] = sess::str("flue");
            if (const sess::J *pp = nb.get("pipe"))
                lay.o["pipe"] = *pp;
            if (const sess::J *rr = nb.get("rank"))
                lay.o["rank"] = *rr;
            ch.o["pressure"] = sess::real(jnum(nb.get("pressure")));
            lay.o["chest"] = ch;
            nv.o["speech_ref"] = lay;
            nv.o["speech_cycles"] = sess::real(jnum(fv.get("speech_cycles")) * rc);
            nv.o["speech_exp"] = sess::real(jnum(fv.get("speech_exp")) + re);
        }
        const std::string nvj = sess::dump(nv);
        {
            std::lock_guard<std::mutex> lk(draft_mu);
            draft.desc.o["voicing"] = nv;
        }
        // (side by side: a few threads, the audio's cores left -- each takes the next follower)
        std::vector<std::string> bjs(deps.size());
        {
            std::lock_guard<std::mutex> lk(draft_mu);
            for (size_t i = 0; i < deps.size(); i++) {
                sess::J b = *rank_in(draft.desc, deps[i])->get("build");
                const sess::J *f = rank_in(draft.first, deps[i]);
                const sess::J *fsr = f->get("build")->get("place")->get("speech_ref");
                if (fsr && fsr->is(sess::J::ARR) && fsr->a.size() == 2) {
                    sess::J sr = sess::arr();
                    sr.a.push_back(now.is(sess::J::NUL) ? fsr->a[0] : sess::real(fsr->a[0].d() * rc));
                    sr.a.push_back(now.is(sess::J::NUL) ? fsr->a[1] : sess::real(fsr->a[1].d() + re));
                    b.o["place"].o["speech_ref"] = sr;
                }
                bjs[i] = sess::dump(b);
            }
            draft.job_rank = rank;
        }
        const unsigned hw = std::thread::hardware_concurrency();
        const size_t nt = std::min<size_t>(deps.size(), hw > 3 ? std::min(4u, hw - 2) : 1u);
        std::atomic<size_t> next{0}, done{0};
        std::vector<std::string> errs(nt);
        std::vector<std::thread> pool;
        for (size_t t = 0; t < nt; t++)
            pool.emplace_back([&, t] {
                Run R;
                for (size_t i; (i = next.fetch_add(1)) < deps.size();) {
                    sess::J b2, n2;
                    if (!voice_one(R, deps[i], bjs[i], nvj, 0.0, 0.0, b2, n2)) {
                        errs[t] = deps[i] + ": " + R.err;
                        next = deps.size();         // (the rest left: the job fails)
                        return;
                    }
                    const size_t k = ++done;
                    std::lock_guard<std::mutex> lk(draft_mu);
                    draft.job_prog = share + (1.0 - share) * (double)k / (double)deps.size();
                }
            });
        for (auto &th : pool)
            th.join();
        for (const auto &e : errs)
            if (!e.empty())
                return finish(e);
        std::lock_guard<std::mutex> lk(draft_mu);
        draft.job_rank = rank;
    }
    {
        std::lock_guard<std::mutex> lk(draft_mu);
        draft_gains();
        b_sync();
        draft.dirty = draft.layered ? sess::dump(draft.layout) != draft.saved : sess::dump(draft.desc) != draft.saved;
    }
    if (!draft_install(err))
        return finish(err);
    finish("");
    b_record_save();                    // (its voicings into the record; the bank's build, the card closed)
    bool keep;
    {
        std::lock_guard<std::mutex> lk(draft_mu);
        keep = draft.keep && draft.queue.empty();
    }
    if (keep)
        b_keep();
}

// (a pitch's name: 8' at 1, 2-2/3 at 3 -- an organist's)
static std::string pitch_name(double p)
{
    static const struct {
        double r;
        const char *n;
    } N[] = {{0.25, "32"}, {0.5, "16"}, {2.0 / 3.0, "10-2/3"}, {1.0, "8"}, {1.5, "5-1/3"}, {2.0, "4"}, {2.5, "3-1/5"},
             {3.0, "2-2/3"}, {4.0, "2"}, {5.0, "1-3/5"}, {6.0, "1-1/3"}, {8.0, "1"}};
    for (const auto &x : N)
        if (std::fabs(p / x.r - 1.0) < 1e-6)
            return x.n;
    char b[32];
    snprintf(b, sizeof b, "%.3g", 8.0 / p);
    return b;
}

// A PIPE's TYPE by its construction alone -- examples/pipe_types.py's type_of, kept the same
static std::string pipe_type_of(const sess::J *b)
{
    if (!b)
        return "";
    const sess::J *p = b->get("pipe");
    const sess::J *k = b->get("kind");
    if (!p || !k || !k->is(sess::J::STR))
        return "";
    auto str_of = [&](const char *f, const char *dflt) {
        const sess::J *v = p->get(f);
        return v && v->is(sess::J::STR) ? v->s : std::string(dflt);
    };
    auto flag_of = [&](const char *f) {
        const sess::J *v = p->get(f);
        return v && ((v->is(sess::J::BOOL) && v->b) || (v->is(sess::J::NUM) && v->d() != 0.0));
    };
    if (k->s == "reed") {
        if (str_of("form", "cone") == "cylinder")
            return jnum(p->get("length"), 0.5) > 0.35 ? "clarinet" : "vox";
        return p->get("curve") || jnum(p->get("a_top"), 0.05) < 0.035 ? "oboe" : "trumpet";
    }
    const std::string end = str_of("end", "open");
    if (end == "stopped" || end == "chimney" || end == "conical")
        return end;
    if (flag_of("wood"))
        return flag_of("morph") ? "principal" : "flute";
    if (flag_of("morph"))
        return "string";
    // (its diameter at C2 by the normal scale, halving on the 17th note)
    const double dn = jnum(p->get("d")) * std::pow(jnum(p->get("at_hz"), 65.406) / 65.406, 0.75);
    return dn < 0.105 ? "flute" : "principal";
}

bool nv_host::draft_save(const std::string &name, std::string &err)
{
    std::string id, desc, got;
    int fp, fv;
    {
        std::lock_guard<std::mutex> lk(draft_mu);
        if (!draft.on || draft.busy) {
            err = draft.on ? "still voicing" : "no organ open";
            return false;
        }
        if (!name.empty())
            draft.name = name;
        id = draft.id;
        desc = sess::dump(draft.desc);
        fp = draft.fp;
        fv = draft.fv;
    }
    std::string nm;
    {
        std::lock_guard<std::mutex> lk(draft_mu);
        nm = draft.name;
    }
    std::string lay;
    {
        std::lock_guard<std::mutex> lk(draft_mu);
        if (draft.layered) {
            draft.layout.o["name"] = sess::str(nm);
            lay = sess::dump(draft.layout);
        }
    }
    if (!uorg_save(id, nm, fp, fv, desc, err, got, lay))
        return false;
    std::lock_guard<std::mutex> lk(draft_mu);
    draft.id = got;
    draft.saved = draft.layered ? lay : desc;
    if (draft.layered)
        draft.built = lay;              // (its bank build made from it, just now)
    draft.dirty = false;
    return true;
}

void nv_host::draft_revert()
{
    {
        std::lock_guard<std::mutex> lk(draft_mu);
        if (!draft.on || draft.busy)
            return;
        if (draft.layered) {                // (the record as saved, compiled; its voicings as saved)
            sess::parse(draft.saved, draft.layout);
            draft.undo.clear();
            draft.delta.clear();
            draft.base.clear();
            draft.ref_shift = 0.0;
            draft.desc = sess::obj();
        } else {
            draft.desc = draft.first;
            draft.delta.clear();
            draft.ref_shift = 0.0;
            draft.dirty = sess::dump(draft.desc) != draft.saved;
        }
    }
    std::string err;
    bool layered;
    {
        std::lock_guard<std::mutex> lk(draft_mu);
        layered = draft.layered;
    }
    if (layered) {
        b_changed(err);
        std::lock_guard<std::mutex> lk(draft_mu);
        draft.dirty = false;
        return;
    }
    draft_install(err);
}

// (the draft as it is now sounding on a part: its swap come in -- the card's BUILDING until then;
// draft_mu held)
bool nv_host::draft_playing()
{
    int oid = 0;
    {
        std::lock_guard<std::mutex> lk(uorg_mu);
        if (draft.uidx >= 0 && (size_t)draft.uidx < uorgs.size())
            oid = uorgs[(size_t)draft.uidx]->oid;
    }
    std::lock_guard<std::mutex> lk(parts_mu);
    for (const PartAt &pa : pats)
        if (!pa.gone && !pa.drums && (pa.posted_var >> 20) && nv_voicing_oid((pa.posted_var >> 20) & 2047) == oid)
            return true;
    return false;
}

sess::J nv_host::draft_state(bool full)
{
    std::lock_guard<std::mutex> lk(draft_mu);
    sess::J o = sess::obj();
    o.o["on"] = sess::boolean(draft.on);
    if (!draft.on)
        return o;
    o.o["id"] = sess::str(draft.id);
    o.o["name"] = sess::str(draft.name);
    sess::J fr = sess::arr();
    fr.a.push_back(sess::integer(draft.fp));
    fr.a.push_back(sess::integer(draft.fv));
    o.o["frame"] = fr;
    o.o["dirty"] = sess::boolean(draft.dirty);
    o.o["busy"] = sess::boolean(draft.busy);
    o.o["rank"] = sess::str(draft.job_rank);
    o.o["progress"] = sess::real(draft.job_prog);
    o.o["seconds"] = sess::real(draft.job_s);
    o.o["playing"] = sess::boolean(draft_playing());
    if (!draft.job_err.empty())
        o.o["error"] = sess::str(draft.job_err);
    if (!full)
        return o;
    // its stops (as the console lists them) and every voiceable rank's construction
    sess::J st = sess::arr();
    if (const sess::J *ss = draft.desc.get("stops"); ss && ss->is(sess::J::ARR))
        for (const sess::J &x : ss->a) {
            sess::J e = sess::obj();
            for (const char *k : {"name", "label", "kind", "division", "rank"})
                if (const sess::J *v = x.get(k))
                    e.o[k] = *v;
            const sess::J *rc = x.get("rank");
            const sess::J *nm = draft.desc.get("name");
            const std::string cls = rc && rc->is(sess::J::STR) ? rc->s : nm && nm->is(sess::J::STR) ? nm->s : "";
            const sess::J *kd = x.get("kind");
            const bool ranked = kd && kd->is(sess::J::STR) && (kd->s == "rank" || kd->s == "mixture");
            if (ranked) {
                e.o["voice"] = sess::str(cls);  // (the rank it voices: the host's own where it names none)
                e.o["voiced"] = sess::boolean(draft.delta.count(cls) > 0);
                const sess::J *r = rank_in(draft.desc, cls);
                if (kd->s == "rank" && r) {     // (its pipe's type and its pitch: the LIST's filter)
                    e.o["type"] = sess::str(pipe_type_of(r->get("build")));
                    e.o["pitch"] = sess::real(jnum(x.get("pitch"), 1.0));
                }
            }
            st.a.push_back(e);
        }
    o.o["stops"] = st;
    // (room for more: the stop word's reach, 7 stops a controller, less the stops there are -- and a
    //  pipe kind for each rank of its own, NV_MAX_PIPE less the host's)
    if (const sess::J *c = draft.desc.get("console"))
        if (const sess::J *w = c->get("stop_word_ccs"); w && w->is(sess::J::ARR)) {
            std::set<std::string> own;
            for (const sess::J &x : st.a)
                if (const sess::J *rk2 = x.get("rank"); rk2 && rk2->is(sess::J::STR))
                    own.insert(rk2->s);
            const long by_word = std::min((long)NV_MAX_RANK, 7L * (long)w->a.size()) - (long)st.a.size();
            const long by_pipe = (long)NV_MAX_PIPE - 1 - (long)own.size();
            o.o["room"] = sess::integer(std::max(0L, std::min(by_word, by_pipe)));
        }
    sess::J rk = sess::obj();
    for (auto &kv : ranks_in(draft.desc)) {
        sess::J e = sess::obj();
        e.o["build"] = *kv.second->get("build");
        e.o["voiced"] = sess::boolean(draft.delta.count(kv.first) > 0);
        e.o["gain"] = kv.second->o["initial_gain"];
        rk.o[kv.first] = e;
    }
    o.o["ranks"] = rk;
    if (const sess::J *c = draft.desc.get("console"))
        if (const sess::J *dv = c->get("divisions"))
            o.o["divisions"] = *dv;
    return o;
}

// ---- THE PIPE BENCH (hostlive.h: 19.43, one pipe as an instrument) ----
namespace {
const char *const BENCH_KEYS[4] = {"d", "mouth", "cutup", "flue"};       // (the pipe's, in NV_VK_PIPE_SCALE.. order)
// the bench's knobs: SCALE, MOUTH, WINDWAY. Its CUT-UP and PRESSURE are not (Ben 2026-12-09): on the carried jet
// the toe and the cut are the voicer's, and the two moved the pipe's level alone (tone under 1.4 dB, speech under
// a tenth) -- their places in NV_VK_PIPE_* stay, a saved setting of either is not read
const bool BENCH_KNOB[5] = {true, true, false, true, false};
// (the bench's pipe: his Grand Principal 8 -- a rank with a pipe of its own in the organ; the Major Principal, the
//  organ's own rank, is its note's class and cannot be voiced again in place. tonelib.VoicedPipeProperties' stop)
const char *const BENCH_RANK = "AudsleyGrandPrincipalProperties", *const BENCH_STOP = "grand principal 8";

std::string bench_key(const double *v)
{
    char t[160];
    snprintf(t, sizeof t, "%.6g/%.4f/%.4f/%.5f/%.1f", v[0], v[1], v[2], v[3], v[4]);
    return t;
}
}  // namespace

// (his organ's description and its own rank's pipe as built: read once)
void nv_host::bench_read() const
{
    std::lock_guard<std::mutex> lk(bench.mu);
    if (bench.read)
        return;
    bench.read = true;
    sess::J d;
    if (!sess::load(ui_file("organs/audsley.json"), d) || !d.is(sess::J::OBJ))
        return;
    const sess::J *rs = d.get("ranks"), *hr = rs ? rs->get(BENCH_RANK) : nullptr, *b = hr ? hr->get("build") : nullptr,
                  *pp = b ? b->get("pipe") : nullptr;
    if (!pp || !d.get("voicing"))
        return;
    for (int i = 0; i < 4; i++)
        bench.v0[i] = jnum(pp->get(BENCH_KEYS[i]));
    bench.v0[4] = jnum(b->get("pressure"), 996.36);
    if (!(bench.v0[0] > 0.0 && bench.v0[1] > 0.0 && bench.v0[2] > 0.0 && bench.v0[3] > 0.0 && bench.v0[4] > 0.0))
        return;
    bench.desc = d;
}

nv_vkmask nv_host::bench_knobs(int prog, int var, double *v0) const
{
    if (!bench_is(prog, var))
        return 0;
    bench_read();
    std::lock_guard<std::mutex> lk(bench.mu);
    if (!bench.desc.is(sess::J::OBJ))
        return 0;                               // (no description: the pipe as built, no bench)
    nv_vkmask m = 0;
    for (int i = 0; i < 5; i++) {
        if (!BENCH_KNOB[i])
            continue;
        v0[NV_VK_PIPE_SCALE + i] = bench.v0[i];
        m |= NV_VK_BIT(NV_VK_PIPE_SCALE + i);
    }
    return m;
}

// the setting's organ: 0 the pipe as built; a built setting's; otherwise `now` (what the part
// plays), the setting asked of the bench's thread -- the newest asked wins, and when it is built
// every bench part's setting is applied again (bench_job)
int nv_host::bench_oid(const std::array<double, NV_VK_N> &vk, nv_vkmask vmask, int now) const
{
    bench_read();
    double v[5];
    bool any = false;
    std::lock_guard<std::mutex> lk(bench.mu);
    if (!bench.desc.is(sess::J::OBJ))
        return now;
    for (int i = 0; i < 5; i++) {
        const bool set = BENCH_KNOB[i] && (vmask >> (NV_VK_PIPE_SCALE + i) & 1);
        v[i] = set ? vk[(size_t)(NV_VK_PIPE_SCALE + i)] : bench.v0[i];
        any = any || (set && std::fabs(v[i] / bench.v0[i] - 1.0) > 1e-6);
    }
    if (!any) {
        bench.err.clear();
        return 0;
    }
    const std::string key = bench_key(v);
    auto it = bench.oid.find(key);
    if (it != bench.oid.end()) {
        // (a setting that could not be built: as it plays, and the card told why -- pipe_note)
        bench.err = it->second > 0 ? "" : bench.err.empty() ? key + ": not built" : bench.err;
        return it->second > 0 ? it->second : now;
    }
    bench.want = key;
    std::copy(v, v + 5, bench.want_v);
    if (!bench.busy) {
        bench.busy = true;
        nv_host *self = const_cast<nv_host *>(this);
        if (bench.th.joinable())
            bench.th.join();
        bench.th = std::thread([self] { self->bench_job(); });
    }
    return now;
}

void nv_host::bench_job()
{
    for (;;) {
        std::string key;
        double v[5];
        {
            std::lock_guard<std::mutex> lk(bench.mu);
            if (bench.want.empty() || bench.cancel) {
                bench.busy = false;
                return;
            }
            key = bench.want;
            std::copy(bench.want_v, bench.want_v + 5, v);
            bench.want.clear();
        }
        int oid = 0;
        std::string err;
        const auto t0 = std::chrono::steady_clock::now();
        const bool ok = bench_build(v, oid, err);
        {
            std::lock_guard<std::mutex> lk(bench.mu);
            if (bench.cancel) {
                bench.busy = false;
                return;
            }
            bench.oid[key] = ok ? oid : -1;
            bench.err = ok ? "" : key + ": " + err;
        }
        fprintf(stderr, "nvlive: the pipe bench: %s %s (%.1f s)\n", key.c_str(), ok ? "voiced" : ("not built -- " + err).c_str(),
                std::chrono::duration<double>(std::chrono::steady_clock::now() - t0).count());
        // (every part on the bench: its setting applied again -- the one just built heard)
        post([this](long long) {
            for (size_t r = 0; r < pats.size(); r++) {
                const PartAt &pa = pats[r];
                const bool w = pa.want >= 0;
                if (pa.gone || (w ? pa.want_dr : pa.drums) || !bench_is(w ? pa.want : pa.program, w ? pa.want_var : pa.var))
                    continue;
                voicing_apply(r, pa.vk, pa.vmask);
            }
        });
    }
}

// THE PIPE AT v (d, mouth, cutup, flue; the chest's pressure) VOICED, and his organ built with it:
// as the BUILDER voices a changed rank (draft_job) -- the pipe as built and the pipe now both
// simulated the same way (speech from the reference's modes), the tables the pipe's now, its
// speech and wind moved as the construction moved them, its gain by the gain rule (its balance
// level's move less its tables' power: a wider mouth is louder, as the reference's is)
bool nv_host::bench_rank(const double *v, sess::J &rank, double &own_db, std::string &err)
{
    sess::J d, base;
    bool have_base;
    {
        std::lock_guard<std::mutex> lk(bench.mu);
        d = bench.desc;
        have_base = bench.have_base;
        base = bench.base;
    }
    sess::J &hr = d.o["ranks"].o[BENCH_RANK];
    const std::string vj = sess::dump(d.o["voicing"]);
    sess::J b0 = hr.o["build"];
    b0.o["place"].o["speech"] = sess::str("modes");
    sess::J nb = b0;
    for (int i = 0; i < 4; i++)
        nb.o["pipe"].o[BENCH_KEYS[i]] = sess::real(v[i]);
    nb.o["pressure"] = sess::real(v[4]);
    std::vector<char> buf(1 << 20);
    auto run = [&](const sess::J &bj, sess::J &out) {
        const int ok = nv_uorgan_rank_voice(sess::dump(bj).c_str(), vj.c_str(), buf.data(), (int)buf.size(), nullptr, nullptr,
                                            &bench.cancel);
        sess::parse(buf.data(), out);
        if (!ok) {
            const sess::J *e = out.get("error");
            err = e && e->is(sess::J::STR) ? e->s : "not voiced";
        }
        return ok != 0;
    };
    if (!have_base) {
        if (!run(b0, base))
            return false;
        std::lock_guard<std::mutex> lk(bench.mu);
        bench.base = base;
        bench.have_base = true;
    }
    sess::J now;
    if (!run(nb, now))
        return false;
    const sess::J *pts = now.get("points");
    if (!pts || !pts->is(sess::J::ARR) || pts->a.empty()) {
        err = "no tables";
        return false;
    }
    const sess::J f = hr;                       // (the rank as built: the moves are from it)
    // ITS TABLES MOVED, not replaced: the rank's own, each harmonic by the pipe's move on the bench
    // (now against the pipe as built, both simulated here) -- as its speech and wind are below. The
    // device's simulation of the pipe as built is not the rank's tables to the decibel (his Grand
    // Principal's: 2 dB on most harmonics, 13.6 dB on one, 2026-12-09), so its tables outright would
    // be another pipe at the first hair's turn. A harmonic the simulation has next to none of moves
    // with the floor (1e-4 of the table's largest); no move past 40 dB.
    const sess::J *bpts = base.get("points"), *fpts = f.get("mode_gains_points");
    if (!bpts || !fpts || bpts->a.size() != pts->a.size() || fpts->a.size() != pts->a.size()) {
        err = "its tables are not the simulation's anchors";
        return false;
    }
    sess::J mp = *fpts;
    for (size_t i = 0; i < mp.a.size(); i++) {
        const sess::J &ng = pts->a[i].a[1], &bg = bpts->a[i].a[1];
        sess::J &fg = mp.a[i].a[1];
        double top = 0.0;
        for (size_t h = 0; h < bg.a.size(); h++)
            top = std::max(top, std::max(bg.a[h].d(), ng.a[h].d()));
        const double eps = 1e-4 * top;
        for (size_t h = 0; h < fg.a.size() && h < ng.a.size() && h < bg.a.size(); h++) {
            const double m = eps > 0.0 ? (ng.a[h].d() + eps) / (bg.a[h].d() + eps) : 1.0;
            fg.a[h] = sess::real(fg.a[h].d() * std::max(0.01, std::min(100.0, m)));
        }
    }
    hr.o["mode_gains_points"] = mp;
    hr.o["mode_gains"] = mp.a.back().a[1];
    auto moved = [&](const char *field, const char *k, bool ratio) {
        const sess::J *fv = f.get(field), *a = now.get(k), *b = base.get(k);
        if (!fv || !fv->is(sess::J::NUM) || !a || !b || !a->is(sess::J::NUM) || !b->is(sess::J::NUM))
            return;
        hr.o[field] = sess::real(ratio ? (b->d() != 0.0 ? fv->d() * a->d() / b->d() : fv->d()) : fv->d() + a->d() - b->d());
    };
    moved("speech_cycles", "speech_cycles", true);
    moved("speech_harmonic_exp", "speech_exp", false);
    moved("wind_pitch_exp", "wind_a", false);
    moved("wind_level_exp", "wind_b", false);
    moved("wind_draw_units", "draw_at_unit", true);
    moved("wind_draw_exp", "draw_exp", false);
    const double own = jnum(now.get("balance_db")) - jnum(base.get("balance_db"));
    // (the gain rule on the tables it plays: the rank's, moved)
    const double dp = table_power_db(&mp, nb) - table_power_db(fpts, nb);
    hr.o["initial_gain"] = sess::real(jnum(f.get("initial_gain")) * std::pow(10.0, (own - dp) / 20.0));
    hr.o["build"] = nb;
    rank = hr;
    own_db = own;
    return true;
}

bool nv_host::bench_build(const double *v, int &oid, std::string &err)
{
    sess::J hr;
    double own = 0.0;
    if (!bench_rank(v, hr, own, err))
        return false;
    // (the part's own organ with this pipe in the stop's place: every other rank, the console, the wind as they are)
    const OrganSpec *frame = organ_of(BENCH_PROG, BENCH_VAR);
    char e[512] = {};
    OrganSpec *og = frame ? nv_uorgan_revoice(frame, BENCH_STOP, sess::dump(hr).c_str(), e, sizeof e) : nullptr;
    if (!og) {
        err = e[0] ? e : "no organ under the bench's program";
        return false;
    }
    oid = nv_uorgan_register(og);
    if (oid <= 0) {
        err = "too many organs built this run";
        return false;
    }
    return true;
}

// ---- THE PIPE AS A SYNTH (natural.h's pipe model): THE PANEL FITTED TO A RANK ----
// rank: a rank's fields (its tables at its anchors, its speech); level_db: its loudness against the pipe
// as built. Least squares, exhaustive over a grid (no search that moves a guess about):
//   the pipe's harmonics 1-16 at each anchor from C2 to C6, in dB against the key's own level (a
//   free gain a key: the synth's levels across the keyboard are its filter's), weighted by the
//   harmonic's share of the key's amplitude (floor 0.02), against
//   | L1 c1(OSC 1 WAVE) + L2 c2(OSC 2 WAVE) | (both at the key, in phase) x the ladder's 24 dB low-pass
//   at CUTOFF x (key / middle C)^KB TRACK (off or on, the hardware's two) x the output stage.
// OSC 1 and 2 WAVE over 0.20-1.00 by 0.02; OSC 2's share 0, 1/4, 1/2, 3/4, 1 of OSC 1's; CUTOFF
// 0.45-1.00 by 0.01.
// pn: the knobs' positions; set[k] 1 where it gives knob k. 0 where the rank has no tables to fit.
// base_json (or none): THE PIPE AS BUILT's rank, and then what is fitted is the pipe's CHANGE from it -- the target
// the patch's own harmonics (the fit of the pipe as built: sc88_synth's 16.29) moved by the rank's against the
// base's, dB by key and harmonic. So the pipe as built is the patch exactly, and a turn's small change in the
// tone is not lost under the 1-2 dB the synth stands off the pipe at (fitted whole, a pipe narrowed by a third
// moved the sound 0.2 dB, 2026-12-09).
extern "C" int nv_pipe_synth_fit(const char *rank_json, const char *base_json, double level_db, double *pn, int *set)
{
    namespace mf = panel::moogfmt;
    sess::J r;
    for (int k = 0; k < NV_MK_N; k++)
        set[k] = 0;
    if (!rank_json || !sess::parse(rank_json, r))
        return 0;
    const sess::J *pts = r.get("mode_gains_points");
    if (!pts || !pts->is(sess::J::ARR))
        return 0;
    const int NH = 16;
    struct Key {
        double f0, t[NH], w[NH];
        int n;
    };
    std::vector<Key> keys;
    for (const sess::J &pt : pts->a) {
        if (!pt.is(sess::J::ARR) || pt.a.size() != 2 || pt.a[1].a.size() < (size_t)NH)
            continue;
        Key k{};
        k.f0 = pt.a[0].d();
        if (k.f0 < 60.0 || k.f0 > 1100.0)
            continue;
        double top = 0.0;
        for (int h = 0; h < NH; h++)
            top = std::max(top, pt.a[1].a[(size_t)h].d());
        if (top <= 0.0)
            continue;
        k.n = 0;
        for (int h = 0; h < NH && (h + 1) * k.f0 <= 10000.0; h++) {
            const double a = pt.a[1].a[(size_t)h].d() / top;
            k.t[h] = 20.0 * std::log10(std::max(a, 1e-3));
            k.w[h] = std::max(a, 0.02);
            k.n = h + 1;
        }
        keys.push_back(k);
    }
    if (keys.empty())
        return 0;
    // the sources: OSC 1 alone, then OSC 1 with OSC 2 at each share -- dB by harmonic
    const int NW = 41, NR = 4;
    static const double RS[NR] = {0.25, 0.5, 0.75, 1.0};
    std::vector<std::array<double, 2 * NH>> cw((size_t)NW);
    for (int i = 0; i < NW; i++)
        if (!nv_moog_osc_at(0.20 + 0.02 * i, NH, cw[(size_t)i].data()))
            return 0;
    struct Src {
        int w1, w2, ri;
        double db[NH];
    };
    std::vector<Src> srcs;
    srcs.reserve((size_t)(NW + NW * NW * NR));
    for (int i = 0; i < NW; i++)
        for (int j = -1; j < NW; j++)
            for (int q = 0; q < (j < 0 ? 1 : NR); q++) {
                Src s{i, j, j < 0 ? -1 : q, {}};
                const double rr = j < 0 ? 0.0 : RS[q];
                for (int h = 0; h < NH; h++) {
                    const double re = cw[(size_t)i][2 * h] + (j < 0 ? 0.0 : rr * cw[(size_t)j][2 * h]);
                    const double im = cw[(size_t)i][2 * h + 1] + (j < 0 ? 0.0 : rr * cw[(size_t)j][2 * h + 1]);
                    s.db[h] = 20.0 * std::log10(std::max(std::sqrt(re * re + im * im), 1e-6));
                }
                srcs.push_back(s);
            }
    // the filters: CUTOFF x KB TRACK -- dB by key and harmonic. (RESONANCE is not fitted -- NRES 1, the knob at 0:
    // tried to 0.4, 2026-12-09, for a wide pipe's round tone; it did not take it, and moved the pipe as built)
    const int NCUT = 56, NRES = 1, NC = NCUT * NRES, NK = (int)keys.size();
    auto ladder_db = [](double f, double fc, double kk) {
        const double x = f / std::max(fc, 1.0);
        const double re4 = 1.0 - 6.0 * x * x + x * x * x * x, im4 = 4.0 * x - 4.0 * x * x * x;
        const double lad = 1.0 / std::sqrt((re4 + kk) * (re4 + kk) + im4 * im4);
        const double out = 1.0 / std::sqrt(1.0 + (f / 12500.0) * (f / 12500.0));
        return 20.0 * std::log10(std::max(lad * out, 1e-6));
    };
    std::vector<double> fdb((size_t)(NC * 2 * NK * NH));
    for (int c = 0; c < NC; c++)
        for (int kb = 0; kb < 2; kb++)
            for (int k = 0; k < NK; k++) {
                const double fc = mf::knob_cutoff(0.45 + 0.01 * (c % NCUT)) * (kb ? keys[(size_t)k].f0 / 261.6256 : 1.0);
                for (int h = 0; h < NH; h++)
                    fdb[(size_t)((((c * 2 + kb) * NK) + k) * NH + h)] =
                        ladder_db((h + 1) * keys[(size_t)k].f0, fc, 5.7 * 0.1 * (c / NCUT));
            }
    if (base_json) {
        sess::J br;
        const sess::J *bp = sess::parse(base_json, br) ? br.get("mode_gains_points") : nullptr;
        if (!bp || !bp->is(sess::J::ARR))
            return 0;
        for (Key &K : keys) {
            const sess::J *row = nullptr, *now = nullptr;
            for (const sess::J &pt : bp->a)
                if (pt.is(sess::J::ARR) && pt.a.size() == 2 && std::fabs(pt.a[0].d() / K.f0 - 1.0) < 1e-6)
                    row = &pt.a[1];
            for (const sess::J &pt : pts->a)
                if (pt.is(sess::J::ARR) && pt.a.size() == 2 && std::fabs(pt.a[0].d() / K.f0 - 1.0) < 1e-6)
                    now = &pt.a[1];
            if (!row || !now || row->a.size() < (size_t)NH)
                return 0;
            double tb = 0.0, tn = 0.0;
            for (int h = 0; h < NH; h++)
                tb = std::max(tb, row->a[(size_t)h].d()), tn = std::max(tn, now->a[(size_t)h].d());
            const double fc = mf::knob_cutoff(0.64) * K.f0 / 261.6256;
            for (int h = 0; h < K.n; h++) {
                const double re = cw[27][2 * h] + 0.5 * cw[30][2 * h], im = cw[27][2 * h + 1] + 0.5 * cw[30][2 * h + 1];
                const double own = 20.0 * std::log10(std::max(std::sqrt(re * re + im * im), 1e-6)) + ladder_db((h + 1) * K.f0, fc, 0.0);
                const double a = std::max(now->a[(size_t)h].d() / tn, 1e-3), b = std::max(row->a[(size_t)h].d() / tb, 1e-3);
                K.t[h] = std::max(own, -60.0) + 20.0 * std::log10(a / b);
            }
        }
    }
    double best = 1e300;
    int bs = 0, bc = 0, bkb = 0;
    for (size_t si = 0; si < srcs.size(); si++)
        for (int c = 0; c < NC; c++)
            for (int kb = 0; kb < 2; kb++) {
                double e = 0.0;
                for (int k = 0; k < NK && e < best; k++) {
                    const Key &K = keys[(size_t)k];
                    const double *F = &fdb[(size_t)((((c * 2 + kb) * NK) + k) * NH)];
                    double sw = 0.0, sd = 0.0, sdd = 0.0;
                    for (int h = 0; h < K.n; h++) {
                        const double d = std::max(srcs[si].db[h] + F[h], -60.0) - K.t[h];
                        sw += K.w[h], sd += K.w[h] * d, sdd += K.w[h] * d * d;
                    }
                    e += sdd - sd * sd / sw;        // (the key's free gain taken out)
                }
                if (e < best)
                    best = e, bs = (int)si, bc = c, bkb = kb;
            }
    const Src &S = srcs[(size_t)bs];
    const double rr = S.ri < 0 ? 0.0 : RS[S.ri];
    // ITS LEVEL: the fitted panel's power at middle C (OSC 1 at 1) against the patch's own there (the pipe as
    // built: sc88_synth's 16.29 -- OSC 1 0.74 at 0.7, OSC 2 0.80 at 0.35, CUTOFF 0.64 tracking, no resonance),
    // then the pipe's own move, level_db
    auto power = [&](int w1, int w2, double r2, double cut, double res) {
        double pw = 0.0;
        for (int h = 0; h < NH; h++) {
            const double re = cw[(size_t)w1][2 * h] + (w2 < 0 ? 0.0 : r2 * cw[(size_t)w2][2 * h]);
            const double im = cw[(size_t)w1][2 * h + 1] + (w2 < 0 ? 0.0 : r2 * cw[(size_t)w2][2 * h + 1]);
            const double fl = std::pow(10.0, ladder_db((h + 1) * 261.6256, mf::knob_cutoff(cut), 5.7 * res) / 20.0);
            pw += (re * re + im * im) * fl * fl;
        }
        return pw;
    };
    const double p_own = 0.7 * 0.7 * power(27, 30, 0.5, 0.64, 0.0);
    const double p_fit = power(S.w1, S.w2, rr, 0.45 + 0.01 * (bc % NCUT), 0.1 * (bc / NCUT));
    const double l1 = std::min(1.0, std::sqrt(p_own / std::max(p_fit, 1e-12)) * std::pow(10.0, level_db / 20.0));
    auto put = [&](int k, double v) { pn[k] = v, set[k] = 1; };
    put(NV_MK_OSC1_WAVE, 0.20 + 0.02 * S.w1);
    put(NV_MK_OSC2_WAVE, S.w2 < 0 ? 0.20 + 0.02 * S.w1 : 0.20 + 0.02 * S.w2);
    put(NV_MK_OSC1_LEVEL, l1);
    put(NV_MK_OSC2_LEVEL, l1 * rr);
    put(NV_MK_CUTOFF, 0.45 + 0.01 * (bc % NCUT));
    put(NV_MK_RESONANCE, 0.1 * (bc / NCUT));
    put(NV_MK_KB_TRACK, bkb ? 1.0 : 0.0);
    // (a knob for a time: the law inverted by halving, the knob's own steps)
    auto knob_for = [](double (*law)(double), double sec) {
        double lo = 0.0, hi = 1.0;
        for (int i = 0; i < 40; i++) {
            const double m = 0.5 * (lo + hi);
            (law(m) < sec ? lo : hi) = m;
        }
        return 0.5 * (lo + hi);
    };
    const double speech = std::max(0.004, sess::J(r).o.count("speech_cycles") ? r.o["speech_cycles"].d() / 261.6256 : 0.08);
    const double lead = r.o.count("speech_harmonic_exp") ? r.o["speech_harmonic_exp"].d() : 0.0;
    const double oct = std::max(0.0, std::min(1.5, 2.0 * lead));
    put(NV_MK_A_ATTACK, knob_for(mf::knob_attack, speech));
    put(NV_MK_EG_AMOUNT, 0.5 + std::sqrt(oct / 45.0));
    put(NV_MK_F_ATTACK, 0.0);
    put(NV_MK_F_DECAY, knob_for(mf::knob_time, speech));
    put(NV_MK_F_SUSTAIN, 0.0);
    return 1;
}

int nv_host::pipe_note(size_t row)
{
    int p, v;
    {
        std::lock_guard<std::mutex> lk(parts_mu);
        if (row >= pats.size() || pats[row].gone || pats[row].drums)
            return 0;
        const PartAt &pa = pats[row];
        p = pa.want >= 0 ? pa.want : pa.program;
        v = (pa.want >= 0 ? pa.want_var : pa.var) & 4095;
    }
    std::lock_guard<std::mutex> lk(bench.mu);
    if (bench_is(p, v))
        return bench.busy ? 1 : bench.err.empty() ? 0 : bench.err.find("speak") != std::string::npos ? 2 : 3;
    auto it = psy_note.find(row);
    return it == psy_note.end() || natural::model_of(p, v) != natural::PIPE ? 0 : it->second;
}
extern "C" int nv_host_pipe_note(nv_host *h, int row)
{
    size_t i;
    return row_index(h, row, i) ? h->pipe_note(i) : 0;
}

void nv_host::pipe_synth_ask(size_t row, const std::map<std::string, double> &xs, const std::set<int> &hand)
{
    bench_read();
    static const char *const NM[5] = {"pipe_scale", "pipe_mouth", "pipe_cutup", "pipe_windway", "pipe_pressure"};
    PipeAsk a;
    a.hand = hand;
    bool any = false;
    {
        std::lock_guard<std::mutex> lk(bench.mu);
        if (!bench.desc.is(sess::J::OBJ))
            return;
        // (x over the BUILDER's pipe's range from the pipe as built: nv_voicing_range's NV_VK_PIPE_*)
        const double lo[5] = {bench.v0[0] / 2.5, std::min(0.15, bench.v0[1]), 0.12, 0.005, 400.0};
        const double hi[5] = {bench.v0[0] * 2.5, std::max(0.35, bench.v0[1] * 1.25), 0.8, 0.04, 2500.0};
        for (int i = 0; i < 5; i++) {
            auto it = xs.find(NM[i]);
            const double x = it == xs.end() || !BENCH_KNOB[i] ? 0.0 : std::max(-1.0, std::min(1.0, it->second));
            a.v[i] = bench.v0[i] * std::pow((x >= 0.0 ? hi[i] : lo[i]) / bench.v0[i], std::fabs(x));
            any = any || x != 0.0;
        }
        if (any) {
            psy_note[row] = 1;
            psy_want[row] = a;
            if (!psy_busy) {
                psy_busy = true;
                if (psy_th.joinable())
                    psy_th.join();
                psy_th = std::thread([this] { pipe_synth_job(); });
            }
            return;
        }
        psy_want.erase(row);
        psy_note.erase(row);
    }
    // (every knob at the pipe as built: the patch's own panel, where no hand has set one)
    std::vector<int> fg;
    for (int k : {NV_MK_OSC1_WAVE, NV_MK_OSC2_WAVE, NV_MK_OSC1_LEVEL, NV_MK_OSC2_LEVEL, NV_MK_CUTOFF, NV_MK_RESONANCE, NV_MK_KB_TRACK,
                  NV_MK_A_ATTACK, NV_MK_EG_AMOUNT, NV_MK_F_ATTACK, NV_MK_F_DECAY, NV_MK_F_SUSTAIN})
        if (!hand.count(k))
            fg.push_back(k);
    synth_set_many(row, {}, fg);
}

void nv_host::pipe_synth_job()
{
    for (;;) {
        size_t row;
        PipeAsk a;
        {
            std::lock_guard<std::mutex> lk(bench.mu);
            if (psy_want.empty() || bench.cancel) {
                psy_busy = false;
                return;
            }
            row = psy_want.begin()->first;
            a = psy_want.begin()->second;
            psy_want.erase(psy_want.begin());
        }
        const auto t0 = std::chrono::steady_clock::now();
        sess::J rank;
        double own = 0.0, pn[NV_MK_N] = {};
        int set[NV_MK_N] = {};
        std::string err;
        bool ok = bench_rank(a.v, rank, own, err);
        std::string held;
        {
            std::lock_guard<std::mutex> lk(bench.mu);
            held = sess::dump(bench.desc.o["ranks"].o[BENCH_RANK]);
        }
        if (ok && !nv_pipe_synth_fit(sess::dump(rank).c_str(), held.c_str(), own, pn, set))
            ok = false, err = "no fit";
        fprintf(stderr, "nvlive: the pipe's synth: %s %s (%.1f s)\n", bench_key(a.v).c_str(),
                ok ? "fitted" : ("not fitted -- " + err).c_str(),
                std::chrono::duration<double>(std::chrono::steady_clock::now() - t0).count());
        {
            std::lock_guard<std::mutex> lk(bench.mu);
            if (psy_want.count(row) || bench.cancel)
                continue;                       // (a newer turn waits: that one is heard, and told of)
            if (ok)
                psy_note.erase(row);
            else
                psy_note[row] = err.find("speak") != std::string::npos ? 2 : 3;
        }
        if (!ok)
            continue;
        std::vector<std::pair<int, double>> st;
        for (int k = 0; k < NV_MK_N; k++)
            if (set[k] && !a.hand.count(k))
                st.emplace_back(k, pn[k]);
        synth_set_many(row, st, {});
    }
}

#include "builderhost.inc"
