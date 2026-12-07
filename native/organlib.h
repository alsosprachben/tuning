// THE BUILDER's LAYERS (Ben 2026-12-05: "orthogonal pipes, ranks, and divisions, then a stop assigns
// the rank to an organ division, which was assigned to an organ"): an organ's description
// (organ_construct.describe_organ's, ui/organs/*.json) split into its layers, and compiled back.
//
//   PIPE      one pipe's construction: kind (flue|reed), type, LENGTH (the rank's pitch: 1.0 = 8'),
//             the pipe drawn at its own at_hz
//   RANK      a pipe made into a compass: its pipe's id, scaling, compass, speech, anchors,
//             regulation, level keys, balance -- and its tables as last baked (at "baked_at" Pa)
//   DIVISION  a chest: keyboard (name), wind pressure, swell box (name), case
//   ORGAN     its divisions (by id), boxes, stop word, and its STOPS: each a rank on a division
//             (by index), and the console's tabs (couplers, tremulants), rows, crescendo
//
// A rank is voiced at its HOME division's pressure (its first stop's): a stop on another division
// borrows the same pipes (Audsley's derived Pedal), as on a real chest. A pipe's length is the
// only length; a stop sounds its rank at the rank's pitch (an octave borrow keeps its own "pitch").
//
// compile(split(d)) == d to the byte (examples/builder_check.py's first case, both built-ins).
#pragma once
#include <cctype>
#include <cstring>
#include "nv.h"
#include "session.h"
#include <cmath>
#include <map>
#include <set>
#include <string>
#include <vector>

// A CONSOLE MADE FROM DIVISIONS (nv_uorgan_console): each division where it came from -- a built-in
// organ's (src) division (src_div) -- the keyboard it sits on, its swell box; each box where its
// constants come from; the stop word. The case, the box constants, pedal-ness: the source's own.
struct NvConsolePlan {
    const OrganSpec *base;              // (the organ-wide rest: wind, swell law, family -- the first division's organ)
    int n_div;
    const OrganSpec *src[NV_MAX_DIV];
    int src_div[NV_MAX_DIV];
    int kbd[NV_MAX_DIV];                // (its keyboard, -1 none: every division on one)
    int n_kbd, kbd_pedal;               // (kbd_pedal: a bit a keyboard)
    int box[NV_MAX_DIV];                // (its box, -1 open)
    int n_box, box_cc[NV_MAX_BOX];
    const OrganSpec *box_src[NV_MAX_BOX];
    int box_src_i[NV_MAX_BOX];
    int n_wccs, wccs[NV_MAX_WCC];
};
extern "C" OrganSpec *nv_uorgan_console(const NvConsolePlan *plan, char *err, int errlen);

namespace olib {
using sess::J;

struct Libs {
    J pipes = sess::obj(), ranks = sess::obj(), divisions = sess::obj();   // (id -> object)
};

inline const J *child(const J &o, const char *k) { return o.get(k); }
inline std::string sget(const J *o, const char *k)
{
    const J *v = o ? o->get(k) : nullptr;
    return v && v->is(J::STR) ? v->s : std::string();
}

// the ten pipe types by construction alone (examples/pipe_types.py type_of; the same rule)
inline std::string pipe_type(const J &build)
{
    const J *p = build.get("pipe");
    auto num = [&](const char *k, double d) {
        const J *v = p ? p->get(k) : nullptr;
        return v && v->is(J::NUM) ? v->d() : d;
    };
    auto str = [&](const char *k, const char *d) {
        const J *v = p ? p->get(k) : nullptr;
        return v && v->is(J::STR) ? v->s : std::string(d);
    };
    auto truthy = [&](const char *k) {
        const J *v = p ? p->get(k) : nullptr;
        return v && ((v->is(J::BOOL) && v->b) || (v->is(J::NUM) && v->d() != 0) || v->is(J::OBJ) || v->is(J::STR));
    };
    if (sget(&build, "kind") == "reed") {
        if (str("form", "cone") == "cylinder")
            return num("length", 0.5) > 0.35 ? "clarinet" : "vox";
        return truthy("curve") || num("a_top", 0.05) < 0.035 ? "oboe" : "trumpet";
    }
    const std::string end = str("end", "open");
    if (end == "stopped" || end == "chimney" || end == "conical")
        return end;
    if (truthy("wood"))
        return truthy("morph") ? "principal" : "flute";
    if (truthy("morph"))
        return "string";
    double d = num("d", 0.0);
    if (d <= 0.0) {
        // (a straight-line scale's pipe -- the French organ's: its diameter at its own pitch from its rank's line,
        //  as pipe_types.py; with no line either, a principal)
        const J *rk = build.get("rank");
        const J *ln = rk ? rk->get("d_line") : nullptr;
        if (!ln || !ln->is(J::ARR) || ln->a.size() < 2)
            return "principal";
        const double f0 = num("at_hz", 65.406);
        size_t i = ln->a.size() - 2;
        for (size_t j = 0; j + 1 < ln->a.size(); j++)
            if (f0 <= ln->a[j + 1].a[1].d()) {
                i = j;
                break;
            }
        const double da = ln->a[i].a[0].d(), fa = ln->a[i].a[1].d(), db = ln->a[i + 1].a[0].d(), fb = ln->a[i + 1].a[1].d();
        d = db + (da - db) * (1.0 / f0 - 1.0 / fb) / (1.0 / fa - 1.0 / fb);
    }
    const double scale = d * std::pow(num("at_hz", 65.406) / 65.406, std::log2(std::pow(2.0, 12.0 / 16.0)));
    return scale < 0.105 ? "flute" : "principal";
}

// ---- SPLIT: a built-in organ's description into the layers, ids "<src>:<class>" ----
// (a rank no stop names: its class in words -- "AudsleyTrumpetProperties" at 8' is "trumpet 8")
inline std::string plain_name(std::string c, double ratio)
{
    for (const char *pre : {"Audsley", "Church", "Baroque"})
        if (c.compare(0, strlen(pre), pre) == 0 && c.size() > strlen(pre))
            c = c.substr(strlen(pre));
    if (c.size() > 10 && c.compare(c.size() - 10, 10, "Properties") == 0)
        c.resize(c.size() - 10);
    std::string o;
    for (size_t i = 0; i < c.size(); i++) {
        if (i && isupper((unsigned char)c[i]))
            o += ' ';
        o += (char)tolower((unsigned char)c[i]);
    }
    char b[32];
    const double ft = 8.0 / ratio;
    if (std::fabs(ft - std::round(ft)) < 1e-6)
        snprintf(b, sizeof b, " %d", (int)std::lround(ft));
    else
        snprintf(b, sizeof b, " %.3g", ft);
    return o + b;
}

inline void split(const J &d, const std::string &src, Libs &L, J &organ, int frame_p = 19, int frame_v = 0)
{
    organ = sess::obj();
    const std::string host = sget(&d, "name");
    J ranks = d.get("ranks") ? *d.get("ranks") : sess::obj();
    if (const J *h = d.get("host_rank"); h && h->is(J::OBJ))
        ranks.o[host] = *h;
    const J *stops = d.get("stops");
    const J *con = d.get("console");
    const J *dvn = con ? con->get("divisions") : nullptr;
    const int nd = dvn && dvn->is(J::ARR) ? (int)dvn->a.size() : 0;
    // each rank's home division and the name its first stop gives it
    std::map<std::string, int> home;
    std::map<std::string, std::string> first_name;
    if (stops && stops->is(J::ARR))
        for (const J &s : stops->a) {
            const std::string k = sget(&s, "kind");
            if (k != "rank" && k != "mixture")
                continue;
            const J *rc = s.get("rank");
            const std::string cls = rc && rc->is(J::STR) ? rc->s : host;
            if (!home.count(cls)) {
                home[cls] = (int)s.get("division")->d();
                first_name[cls] = sget(&s, "name");
            }
        }
    // the divisions: a chest's pressure is its home ranks' (the commonest, should they differ)
    std::vector<std::map<std::string, int>> pr((size_t)nd);
    std::map<std::string, std::string> pr_text;
    for (auto &kv : ranks.o)
        if (const J *b = kv.second.get("build"); b && home.count(kv.first) && home[kv.first] < nd) {
            const J *p = b->get("pressure");
            if (p && p->is(J::NUM)) {
                pr[(size_t)home[kv.first]][p->num]++;
            }
        }
    std::vector<std::string> div_ids;
    const J *kbs = con ? con->get("keyboards") : nullptr;
    const J *sdv = con ? con->get("swell_divisions") : nullptr;
    const J *sbo = con ? con->get("swell_box_of") : nullptr;
    const J *cs = con ? con->get("case_spread") : nullptr;
    const J *cp = con ? con->get("case_projection") : nullptr;
    for (int i = 0; i < nd; i++) {
        J dv = sess::obj();
        dv.o["name"] = dvn->a[(size_t)i];
        dv.o["source"] = sess::str(src);
        J fr = sess::arr();                 // (where its case and box come from: that organ's division)
        fr.a.push_back(sess::integer(frame_p));
        fr.a.push_back(sess::integer(frame_v));
        fr.a.push_back(sess::integer(i));
        dv.o["from"] = fr;
        J kb;
        if (kbs && kbs->is(J::ARR))
            for (const J &k : kbs->a)
                for (const J &x : k.a[1].a)
                    if ((int)x.d() == i)
                        kb = k.a[0];
        dv.o["keyboard"] = kb;
        J box;
        if (sdv && sdv->is(J::ARR))
            for (size_t j = 0; j < sdv->a.size(); j++)
                if ((int)sdv->a[j].d() == i)
                    box = sess::integer(sbo && sbo->is(J::ARR) ? sbo->a[j].i() : 0);
        dv.o["box"] = box;
        J pz;
        int best = -1;
        for (auto &kv : pr[(size_t)i])
            if (kv.second > best) {
                best = kv.second;
                pz.t = J::NUM;
                pz.num = kv.first;
            }
        dv.o["pressure"] = pz;
        dv.o["case_spread"] = cs && cs->is(J::ARR) && (size_t)i < cs->a.size() ? cs->a[(size_t)i] : J();
        dv.o["case_projection"] = cp && cp->is(J::ARR) && (size_t)i < cp->a.size() ? cp->a[(size_t)i] : J();
        const std::string id = src + ":div" + std::to_string(i);
        L.divisions.o[id] = dv;
        div_ids.push_back(id);
    }
    // the pipes and the ranks: one of each a class
    for (auto &kv : ranks.o) {
        const J *b = kv.second.get("build");
        if (!b)
            continue;
        const std::string pid = src + ":" + kv.first, rid = pid;
        J p = sess::obj();
        p.o["kind"] = b->get("kind") ? *b->get("kind") : J();
        p.o["type"] = sess::str(pipe_type(*b));
        const J *pl = b->get("place");
        p.o["length"] = pl && pl->get("ratio") ? *pl->get("ratio") : sess::real(1.0);
        p.o["pipe"] = b->get("pipe") ? *b->get("pipe") : sess::obj();
        p.o["name"] = sess::str(first_name.count(kv.first) ? first_name[kv.first] : plain_name(kv.first, p.o["length"].d(1.0)));
        p.o["source"] = sess::str(src);
        L.pipes.o[pid] = p;
        J r = kv.second;                 // (its tables and the rest as they are)
        J bd = *b;
        bd.o.erase("pipe");
        bd.o.erase("kind");
        if (bd.o.count("place"))
            bd.o["place"].o.erase("ratio");
        // (its pressure: the home chest's unless its own)
        const int hd = home.count(kv.first) ? home[kv.first] : -1;
        const J *dp = hd >= 0 && hd < nd ? L.divisions.o[div_ids[(size_t)hd]].get("pressure") : nullptr;
        const J *bp = b->get("pressure");
        if (dp && bp && dp->is(J::NUM) && bp->is(J::NUM) && dp->num == bp->num)
            bd.o.erase("pressure");
        r.o["build"] = bd;
        r.o["pipe_id"] = sess::str(pid);
        r.o["name"] = p.o["name"];
        r.o["source"] = sess::str(src);
        r.o["baked_at"] = bp ? *bp : J();
        L.ranks.o[rid] = r;
    }
    // the organ: divisions by id, its console's own (boxes, stop word, spatial), stops by rank id
    organ.o["name"] = d.get("name") ? *d.get("name") : J();
    organ.o["kind"] = d.get("kind") ? *d.get("kind") : J();
    organ.o["voicing"] = d.get("voicing") ? *d.get("voicing") : J();
    organ.o["host"] = sess::str(src + ":" + host);
    J ids = sess::arr();
    for (auto &id : div_ids)
        ids.a.push_back(sess::str(id));
    organ.o["divisions"] = ids;
    J oc = con ? *con : sess::obj();
    for (const char *k : {"divisions", "keyboards", "swell_divisions", "swell_box_of", "case_spread", "case_projection"})
        oc.o.erase(k);
    organ.o["console"] = oc;
    J st = sess::arr();
    if (stops && stops->is(J::ARR))
        for (J s : stops->a) {
            const std::string k = sget(&s, "kind");
            if (k == "rank" || k == "mixture") {
                const J *rc = s.get("rank");
                const bool null_rank = !rc || !rc->is(J::STR);
                const std::string cls = null_rank ? host : rc->s;
                s.o["rank"] = sess::str(src + ":" + cls);
                if (null_rank)
                    s.o["host_null"] = sess::boolean(true);   // (written null: the description's host rank)
            }
            st.a.push_back(s);
        }
    organ.o["stops"] = st;
    organ.o["stop_rows"] = d.get("stop_rows") ? *d.get("stop_rows") : sess::arr();
    organ.o["crescendo_order"] = d.get("crescendo_order") ? *d.get("crescendo_order") : sess::arr();
}

// a rank id's class in a compiled description ("audsley:AudsleyFlute4Properties" -> its class; "my:r3" -> "r3")
inline std::string class_of(const std::string &rid) { return rid.substr(rid.find(':') + 1); }

// ONE RANK as a description holds it: its record, its pipe's construction, kind and length back in
// its build, its wind the given pressure's unless its own. false: why in err
inline bool rank_object(const Libs &L, const std::string &rid, const J *pressure, J &r, std::string &err)
{
    auto ri = L.ranks.o.find(rid);
    if (ri == L.ranks.o.end()) {
        err = "no rank " + rid;
        return false;
    }
    const std::string pid = sget(&ri->second, "pipe_id");
    auto pi = L.pipes.o.find(pid);
    if (pi == L.pipes.o.end()) {
        err = "no pipe " + pid;
        return false;
    }
    r = ri->second;
    for (const char *x : {"pipe_id", "name", "source", "baked_at", "level_from", "voiced"})
        r.o.erase(x);
    J b = r.o["build"];
    b.o["kind"] = pi->second.get("kind") ? *pi->second.get("kind") : J();
    b.o["pipe"] = pi->second.get("pipe") ? *pi->second.get("pipe") : sess::obj();
    b.o["place"].o["ratio"] = pi->second.get("length") ? *pi->second.get("length") : sess::real(1.0);
    if (!b.get("pressure"))
        b.o["pressure"] = pressure ? *pressure : sess::real(996.36);
    r.o["build"] = b;
    return true;
}

// ---- COMPILE: an organ and the layers it names into a description nv_uorgan_build takes ----
inline bool compile(const J &organ, const Libs &L, J &d, std::string &err)
{
    d = sess::obj();
    const J *dvs = organ.get("divisions");
    std::vector<const J *> div;
    if (dvs && dvs->is(J::ARR))
        for (const J &x : dvs->a) {
            auto it = L.divisions.o.find(x.s);
            if (it == L.divisions.o.end()) {
                err = "no division " + x.s;
                return false;
            }
            div.push_back(&it->second);
        }
    // the console: the organ's own, then what its divisions give
    J con = organ.get("console") ? *organ.get("console") : sess::obj();
    J names = sess::arr(), cs = sess::arr(), cp = sess::arr(), sdv = sess::arr(), sbo = sess::arr();
    std::vector<std::pair<std::string, J>> kbs;
    bool any_kb = false;
    int max_box = -1;
    for (size_t i = 0; i < div.size(); i++) {
        const J &dv = *div[i];
        names.a.push_back(dv.get("name") ? *dv.get("name") : sess::str("?"));
        cs.a.push_back(dv.get("case_spread") ? *dv.get("case_spread") : J());
        cp.a.push_back(dv.get("case_projection") ? *dv.get("case_projection") : J());
        const J *kb = dv.get("keyboard");
        if (kb && kb->is(J::STR)) {
            any_kb = true;
            size_t k = 0;
            while (k < kbs.size() && kbs[k].first != kb->s)
                k++;
            if (k == kbs.size())
                kbs.push_back({kb->s, sess::arr()});
            kbs[k].second.a.push_back(sess::integer((long)i));
        }
        const J *bx = dv.get("box");
        if (bx && bx->is(J::NUM)) {
            sdv.a.push_back(sess::integer((long)i));
            sbo.a.push_back(*bx);
            max_box = std::max(max_box, (int)bx->i());
        }
    }
    con.o["divisions"] = names;
    if (any_kb) {
        J k = sess::arr();
        for (auto &kv : kbs) {
            J e = sess::arr();
            e.a.push_back(sess::str(kv.first));
            e.a.push_back(kv.second);
            k.a.push_back(e);
        }
        con.o["keyboards"] = k;
    } else
        con.o["keyboards"] = J();
    con.o["swell_divisions"] = sdv;
    con.o["swell_box_of"] = max_box >= 1 ? sbo : J();       // (one box: none needed)
    con.o["case_spread"] = cs;
    con.o["case_projection"] = cp;
    d.o["console"] = con;
    for (const char *k : {"name", "kind", "voicing", "stop_rows", "crescendo_order"})
        if (const J *v = organ.get(k))
            d.o[k] = *v;
    // the ranks the stops name: each class once, its build whole again
    const std::string host_id = sget(&organ, "host");
    const std::string host_cls = sget(&organ, "name");
    J ranks = sess::obj(), stops = sess::arr();
    std::set<std::string> done;
    const J *ss = organ.get("stops");
    if (ss && ss->is(J::ARR))
        for (J s : ss->a) {
            const std::string k = sget(&s, "kind");
            if (k == "rank" || k == "mixture") {
                const std::string rid = sget(&s, "rank");
                const bool hn = s.get("host_null") && s.get("host_null")->b;
                s.o.erase("host_null");
                auto ri = L.ranks.o.find(rid);
                if (ri == L.ranks.o.end()) {
                    err = "no rank " + rid;
                    return false;
                }
                const std::string pid = sget(&ri->second, "pipe_id");
                auto pi = L.pipes.o.find(pid);
                if (pi == L.pipes.o.end()) {
                    err = "no pipe " + pid;
                    return false;
                }
                const bool is_host = rid == host_id;
                const std::string cls = is_host ? host_cls : class_of(rid);
                s.o["rank"] = hn ? J() : sess::str(cls);
                const J *vo = organ.get("voiced") ? organ.get("voiced")->get(rid) : nullptr;
                if (!done.count(rid) && vo && vo->is(J::OBJ)) {
                    done.insert(rid);           // (voiced in this organ -- its wind, its pipe as edited: as it was voiced)
                    if (is_host)
                        d.o["host_rank"] = *vo;
                    else
                        ranks.o[cls] = *vo;
                } else if (!done.count(rid)) {
                    done.insert(rid);
                    const int hd = (int)s.get("division")->d();
                    const J *pz = hd >= 0 && hd < (int)div.size() ? div[(size_t)hd]->get("pressure") : nullptr;
                    J r;
                    if (!rank_object(L, rid, pz, r, err))
                        return false;
                    if (is_host)
                        d.o["host_rank"] = r;
                    else
                        ranks.o[cls] = r;
                }
            }
            stops.a.push_back(s);
        }
    d.o["ranks"] = ranks;
    d.o["stops"] = stops;
    return true;
}
}  // namespace olib
