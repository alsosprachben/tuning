// THE BUILDER CARD, LAYER BY LAYER (Ben 2026-12-05; organlib.h): included at hostsession.cpp's end.
//
// PIPES, RANKS and DIVISIONS are lists of their own: the built-in organs' (read-only, "audsley:..",
// "church:..") and the player's (layers.json, "my:p1", "my:r1", "my:d1"). A new one starts from any
// of them. Each question is asked at its own layer and nowhere else: a pipe's TYPE and LENGTH when it
// is made; a stop's DIVISION when a rank is placed. An ORGAN is a slot in the user bank (program 19,
// banks 100-125) with the player's name: its divisions and its stops.
//
// The card opens on the part's organ and never changes the part: on a built-in organ it browses and
// builds pipes and ranks; NEW ORGAN makes an empty one of the player's (the part moves to it at its
// first stop). The draft is the organ open: its record (draft.layout) compiled into the description
// the voicer and the gain rule work on (draft.desc), each voiced rank kept in the record (voiced).

static std::string jstr_of(const sess::J *o, const char *k)
{
    const sess::J *v = o ? o->get(k) : nullptr;
    return v && v->is(sess::J::STR) ? v->s : std::string();
}

// (the organ record's stops that place a rank: index, rank id)
static std::vector<std::pair<size_t, std::string>> placed(const sess::J &lay)
{
    std::vector<std::pair<size_t, std::string>> out;
    if (const sess::J *ss = lay.get("stops"); ss && ss->is(sess::J::ARR))
        for (size_t i = 0; i < ss->a.size(); i++) {
            const std::string k = jstr_of(&ss->a[i], "kind");
            if (k == "rank" || k == "mixture")
                out.push_back({i, jstr_of(&ss->a[i], "rank")});
        }
    return out;
}

// the class a rank id has in the draft's description, and back
static std::string rid_of_class(const sess::J &lay, const std::string &cls)
{
    for (auto &p : placed(lay))
        if (olib::class_of(p.second) == cls)
            return p.second;
    return "";
}

// a name not yet taken in a list (a stop's in an organ, a pipe's among mine): "x", "x (2)" ...
static std::string free_name(const std::string &base, const std::function<bool(const std::string &)> &taken)
{
    std::string n = base;
    for (int k = 2; taken(n); k++)
        n = base + " (" + std::to_string(k) + ")";
    return n;
}

// ---- the record's description: compiled, its ranks' firsts, what needs voicing ----
// (draft_mu held) the record compiled; each rank new to the draft its first its level's template
// (the gain rule's "old"); the ranks to voice: never voiced as they are placed (a new rank, a rank on
// a chest of other wind) -- queued, in their order
bool nv_host::b_recompile(std::vector<std::pair<std::string, std::string>> &to_voice, std::string &err)
{
    olib::Libs L = lib_with_mine_locked();
    sess::J d;
    if (!olib::compile(draft.layout, L, d, err))
        return false;
    d.o["name"] = sess::str(draft.name);
    // (the voicing as the reference moved it)
    if (const sess::J *v = draft.desc.get("voicing"); v && draft.desc.is(sess::J::OBJ))
        d.o["voicing"] = *v;
    if (!draft.first.is(sess::J::OBJ))
        draft.first = sess::obj();
    if (!draft.first.get("voicing") && d.get("voicing"))
        draft.first.o["voicing"] = *d.get("voicing");
    if (!draft.first.get("ranks"))
        draft.first.o["ranks"] = sess::obj();
    const sess::J *vo = draft.layout.get("voiced");
    std::set<std::string> seen;
    for (auto &p : placed(draft.layout)) {
        const std::string cls = olib::class_of(p.second);
        if (!seen.insert(cls).second)
            continue;
        sess::J *r = rank_in(d, cls);
        if (!r)
            continue;
        const sess::J *rec = L.ranks.get(p.second);
        if (!rank_in(draft.first, cls)) {       // (its first: its level's template's rank as it was baked -- its own wind)
            const std::string lf = jstr_of(rec, "level_from").empty() ? p.second : jstr_of(rec, "level_from");
            const sess::J *lrec = L.ranks.get(lf);
            const sess::J *lbk = lrec ? lrec->get("baked_at") : nullptr;
            sess::J f;
            std::string e2;
            if (!olib::rank_object(L, lf, lbk && lbk->is(sess::J::NUM) ? lbk : nullptr, f, e2))
                f = *r;
            if (!f.get("kind") && d.get("kind"))
                f.o["kind"] = *d.get("kind");
            draft.first.o["ranks"].o[cls] = f;
            draft.fresh.insert(cls);
        }
        const bool voiced_here = vo && vo->get(p.second);
        const sess::J *bk = rec ? rec->get("baked_at") : nullptr;
        const sess::J *pz = r->get("build") ? r->get("build")->get("pressure") : nullptr;
        const bool unvoiced = rec && rec->get("voiced") && rec->get("voiced")->is(sess::J::BOOL) && !rec->get("voiced")->b;
        const bool other_wind = bk && pz && bk->is(sess::J::NUM) && pz->is(sess::J::NUM) && std::fabs(bk->d() - pz->d()) > 1e-6;
        if (!voiced_here && (unvoiced || other_wind))
            to_voice.push_back({cls, sess::dump(*r->get("build"))});
    }
    draft.desc = d;
    return true;
}

// (draft_mu held) each rank of the draft as voiced into the record: the ones that differ from their
// layers' (a voicing, a gain the rule moved) kept in its "voiced", the rest dropped from it
void nv_host::b_sync()
{
    if (!draft.layered)
        return;
    olib::Libs L = lib_with_mine_locked();
    sess::J vo = sess::obj();
    const sess::J *dv = draft.layout.get("divisions");
    for (auto &p : placed(draft.layout)) {
        const std::string cls = olib::class_of(p.second);
        const sess::J *r = rank_in(draft.desc, cls);
        if (!r || vo.get(p.second))
            continue;
        // (its layers' own, at its home chest's wind)
        const sess::J &st = draft.layout.get("stops")->a[p.first];
        const int hd = (int)jnum(st.get("division"), 0.0);
        const sess::J *pz = nullptr;
        if (dv && dv->is(sess::J::ARR) && hd >= 0 && (size_t)hd < dv->a.size())
            if (const sess::J *rec = L.divisions.get(dv->a[(size_t)hd].s))
                pz = rec->get("pressure");
        sess::J base;
        std::string e;
        if (!olib::rank_object(L, p.second, pz, base, e) || sess::dump(base) != sess::dump(*r))
            vo.o[p.second] = *r;
    }
    if (vo.o.empty())
        draft.layout.o.erase("voiced");
    else
        draft.layout.o["voiced"] = vo;
    if (const sess::J *v = draft.desc.get("voicing"))
        draft.layout.o["voicing"] = *v;
}

olib::Libs nv_host::lib_with_mine_locked()
{
    // (lib_mu is the layers' own: draft_mu callers take it inside)
    return lib_with_mine();
}

// the record changed (draft_mu not held): compiled, played where it has a stop, its new ranks voiced
bool nv_host::b_changed(std::string &err, bool keep_undo)
{
    std::vector<std::pair<std::string, std::string>> tv;
    bool buildable;
    {
        std::lock_guard<std::mutex> lk(draft_mu);
        if (!b_recompile(tv, err))
            return false;
        draft.dirty = true;
        (void)keep_undo;
        buildable = !placed(draft.layout).empty();
    }
    if (buildable && !draft_install(err))
        return false;
    for (auto &v : tv) {
        sess::J b;
        sess::parse(v.second, b);
        std::string e2;
        draft_voice(v.first, b, e2);
    }
    return true;
}

// (draft_mu held) the record as it was, for UNDO
void nv_host::b_mark()
{
    draft.undo.push_back(draft.layout);
    if (draft.undo.size() > 20)
        draft.undo.erase(draft.undo.begin());
}

// ---- THE CARD OPENS: on the part's organ, never changing it ----
// one of the player's: its draft (the part plays it as it is); a built-in: no draft -- the lists
// alone. A new organ not yet sounding (no stop yet) stays open on the row it was made on
bool nv_host::b_open(size_t row, std::string &err)
{
    uorgs_load();
    std::string id;
    bool on_draft = false;
    {
        const std::vector<panel::PartRow> rr = part_rows();
        if (row < rr.size() && !rr[row].drums)
            if (const int vid = (rr[row].var >> 20) & 2047)
                if (const UOrgan *u = uorg_by_oid(nv_voicing_oid(vid))) {
                    on_draft = u->hidden && u->id == "~draft";
                    id = on_draft ? std::string() : u->id;
                }
    }
    {
        std::lock_guard<std::mutex> lk(draft_mu);
        if (draft.on && draft.layered && (on_draft || (!id.empty() && id == draft.id)))
            return true;                        // (the one open, playing: as it is)
        if (draft.on && draft.layered && id.empty() && !on_draft && draft.row == (int)row && draft.uidx < 0)
            return true;                        // (new, no stop yet: kept open)
    }
    if (id.empty()) {
        if (!on_draft) {                        // (a built-in organ: nothing open -- the lists alone)
            draft_close();
            std::lock_guard<std::mutex> lk(draft_mu);
            draft.reset();
        }
        return true;
    }
    const UOrgan *u = uorg_by_id(id);
    sess::J lay, d;
    if (!u || !sess::parse(u->layout, lay) || !sess::parse(u->desc, d)) {
        err = "that organ has no layers";
        return false;
    }
    draft_close();
    {
        std::lock_guard<std::mutex> lk(draft_mu);
        draft.reset();
        draft.on = draft.layered = true;
        draft.id = u->id;
        draft.name = u->name;
        draft.fp = u->fp;
        draft.fv = u->fv;
        draft.slot = u->slot;
        draft.row = (int)row;
        draft.layout = lay;
        draft.desc = d;
        draft.first = d;
        draft.fresh.clear();
        draft.saved = draft.built = sess::dump(lay);
    }
    return draft_install(err);
}

// NEW ORGAN: an empty one of the player's in the next free slot of the user bank, named; the card
// opens on it (the part moves to it at its first stop)
bool nv_host::b_organ_new(const std::string &name, size_t row, std::string &err)
{
    uorgs_load();
    lib_load();
    sess::J lay = sess::obj();
    lay.o["name"] = sess::str(name);
    lay.o["kind"] = lib_organs.count("audsley") ? *lib_organs["audsley"].get("kind") : sess::str("principal");
    lay.o["divisions"] = sess::arr();
    lay.o["stops"] = sess::arr();
    lay.o["stop_rows"] = sess::arr();
    lay.o["crescendo_order"] = sess::arr();
    sess::J con = sess::obj(), w = sess::arr();
    for (int c : {11, 43, 44, 45, 102, 103, 104, 105, 106})
        w.a.push_back(sess::integer(c));
    con.o["stop_word_ccs"] = w;
    con.o["swell_box_ccs"] = sess::arr();
    for (int c : {7, 11, 3})
        con.o["swell_box_ccs"].a.push_back(sess::integer(c));
    if (lib_organs.count("audsley"))
        if (const sess::J *rs = lib_organs["audsley"].get("console")->get("rank_spatial_default"))
            con.o["rank_spatial_default"] = *rs;
    lay.o["console"] = con;
    std::string got;
    if (!uorg_save("", name, 19, 0, "{}", err, got, sess::dump(lay)))
        return false;
    const UOrgan *u = uorg_by_id(got);
    draft_close();
    std::lock_guard<std::mutex> lk(draft_mu);
    draft.reset();
    draft.on = draft.layered = true;
    draft.id = got;
    draft.name = name;
    draft.fp = 19;
    draft.fv = 0;
    draft.slot = u ? u->slot : -1;
    draft.row = (int)row;
    draft.layout = lay;
    draft.desc = sess::obj();
    draft.first = sess::obj();
    draft.fresh.clear();
    draft.saved = draft.built = sess::dump(lay);
    return true;
}

// ---- THE LISTS ----
sess::J nv_host::b_lists()
{
    olib::Libs L = lib_with_mine();
    sess::J o = sess::obj(), ps = sess::arr(), rs = sess::arr(), ds = sess::arr();
    std::map<std::string, int> pipe_used;
    std::map<std::string, std::vector<std::string>> rank_in_organs;
    {
        std::lock_guard<std::mutex> lk(uorg_mu);
        for (const auto &u : uorgs) {
            if (u->gone || u->hidden)
                continue;
            sess::J lay;
            if (sess::parse(u->layout, lay))
                for (auto &p : placed(lay))
                    rank_in_organs[p.second].push_back(u->name);
        }
    }
    for (auto &kv : L.ranks.o)
        pipe_used[jstr_of(&kv.second, "pipe_id")]++;
    for (auto &kv : L.pipes.o) {
        sess::J e = sess::obj();
        e.o["id"] = sess::str(kv.first);
        for (const char *k : {"name", "type", "length", "kind", "source"})
            if (const sess::J *v = kv.second.get(k))
                e.o[k] = *v;
        e.o["mine"] = sess::boolean(kv.first.compare(0, 3, "my:") == 0);
        e.o["ranks"] = sess::integer(pipe_used[kv.first]);
        ps.a.push_back(e);
    }
    for (auto &kv : L.ranks.o) {
        sess::J e = sess::obj();
        e.o["id"] = sess::str(kv.first);
        for (const char *k : {"name", "source"})
            if (const sess::J *v = kv.second.get(k))
                e.o[k] = *v;
        const std::string pid = jstr_of(&kv.second, "pipe_id");
        e.o["pipe"] = sess::str(pid);
        if (const sess::J *p = L.pipes.get(pid)) {
            e.o["type"] = p->get("type") ? *p->get("type") : sess::str("");
            e.o["length"] = p->get("length") ? *p->get("length") : sess::real(1.0);
        }
        e.o["mine"] = sess::boolean(kv.first.compare(0, 3, "my:") == 0);
        sess::J used = sess::arr();
        for (auto &n : rank_in_organs[kv.first])
            used.a.push_back(sess::str(n));
        e.o["organs"] = used;
        rs.a.push_back(e);
    }
    for (auto &kv : L.divisions.o) {
        sess::J e = sess::obj();
        e.o["id"] = sess::str(kv.first);
        for (const char *k : {"name", "source", "keyboard", "pressure", "box"})
            if (const sess::J *v = kv.second.get(k))
                e.o[k] = *v;
        e.o["mine"] = sess::boolean(kv.first.compare(0, 3, "my:") == 0);
        ds.a.push_back(e);
    }
    o.o["pipes"] = ps;
    o.o["ranks"] = rs;
    o.o["divisions"] = ds;
    return o;
}

sess::J nv_host::b_get(const std::string &id)
{
    olib::Libs L = lib_with_mine();
    for (const sess::J *lst : {&L.pipes, &L.ranks, &L.divisions})
        if (const sess::J *x = lst->get(id)) {
            sess::J e = *x;
            e.o.erase("mode_gains");            // (the tables: not the card's)
            e.o.erase("mode_gains_points");
            e.o.erase("mode_gains_low");
            e.o["id"] = sess::str(id);
            return e;
        }
    return sess::J();
}

// ---- PIPES ----
// a new pipe of the player's: TYPE and LENGTH (8' = 1) -- the only place a length is asked -- its
// construction the template pipe's (any pipe), else its type's base pipe (pipe_types.json)
bool nv_host::b_pipe_new(const std::string &type, double length, const std::string &from, std::string &id, std::string &err)
{
    if (!(length > 0.02 && length < 20.0)) {
        err = "no such length";
        return false;
    }
    olib::Libs L = lib_with_mine();
    sess::J p = sess::obj();
    if (!from.empty()) {
        const sess::J *t = L.pipes.get(from);
        if (!t) {
            err = "no pipe " + from;
            return false;
        }
        p = *t;
    } else {
        sess::J pt;
        const sess::J *bp = sess::load(ui_file("organs/pipe_types.json"), pt) && pt.get("base") ? pt.get("base")->get(type) : nullptr;
        if (!bp) {
            err = "no base pipe for " + type;
            return false;
        }
        p.o["kind"] = bp->get("kind") ? *bp->get("kind") : sess::str("flue");
        p.o["pipe"] = bp->get("pipe") ? *bp->get("pipe") : sess::obj();
    }
    sess::J b = sess::obj();
    b.o["kind"] = p.o["kind"];
    b.o["pipe"] = p.o["pipe"];
    p.o["type"] = sess::str(olib::pipe_type(b));
    p.o["length"] = sess::real(length);
    p.o["source"] = sess::str("mine");
    if (!from.empty())
        p.o["from"] = sess::str(from);
    else
        p.o.erase("from");
    std::lock_guard<std::mutex> lk(lib_mu);
    const std::string nm = type + " " + pitch_name(length);
    p.o["name"] = sess::str(free_name(nm, [&](const std::string &n) {
        for (auto &kv : mine.pipes.o)
            if (jstr_of(&kv.second, "name") == n)
                return true;
        return false;
    }));
    id = mine_id(mine.pipes, 'p');
    mine.pipes.o[id] = p;
    return true;
}

// (the ranks of the open organ a change to a pipe or rank of the player's moves: their builds, new)
bool nv_host::b_revoice(const std::function<bool(const std::string &rid, sess::J &build)> &edit, std::string &err)
{
    std::vector<std::pair<std::string, std::string>> tv;
    {
        std::lock_guard<std::mutex> lk(draft_mu);
        if (!draft.on || !draft.layered)
            return true;
        std::set<std::string> seen;
        for (auto &p : placed(draft.layout)) {
            const std::string cls = olib::class_of(p.second);
            if (!seen.insert(cls).second)
                continue;
            sess::J *r = rank_in(draft.desc, cls);
            if (!r || !r->get("build"))
                continue;
            sess::J b = *r->get("build");
            if (edit(p.second, b))
                tv.push_back({cls, sess::dump(b)});
        }
    }
    for (auto &v : tv) {
        sess::J b;
        sess::parse(v.second, b);
        if (!draft_voice(v.first, b, err))
            return false;
    }
    return true;
}

bool nv_host::b_pipe_set(const std::string &id, const sess::J &pipe, std::string &err)
{
    if (id.compare(0, 3, "my:") != 0) {
        err = "a built-in pipe is not changed: NEW PIPE makes one of yours from it";
        return false;
    }
    sess::J kind;
    {
        std::lock_guard<std::mutex> lk(lib_mu);
        auto it = mine.pipes.o.find(id);
        if (it == mine.pipes.o.end()) {
            err = "no pipe " + id;
            return false;
        }
        it->second.o["pipe"] = pipe;
        sess::J b = sess::obj();
        b.o["kind"] = it->second.o["kind"];
        b.o["pipe"] = pipe;
        it->second.o["type"] = sess::str(olib::pipe_type(b));
        kind = it->second.o["kind"];
        // (its ranks: never voiced with this pipe)
        for (auto &kv : mine.ranks.o)
            if (jstr_of(&kv.second, "pipe_id") == id)
                kv.second.o["voiced"] = sess::boolean(false);
    }
    mine_write();
    olib::Libs L = lib_with_mine();
    return b_revoice([&](const std::string &rid, sess::J &b) {
        const sess::J *r = L.ranks.get(rid);
        if (!r || jstr_of(r, "pipe_id") != id)
            return false;
        b.o["pipe"] = pipe;
        return true;
    }, err);
}

bool nv_host::b_delete(const std::string &id, std::string &err)
{
    if (id.compare(0, 3, "my:") != 0) {
        err = "a built-in one is not deleted";
        return false;
    }
    olib::Libs L = lib_with_mine();
    // (in use: refused, naming what uses it)
    if (L.pipes.get(id))
        for (auto &kv : L.ranks.o)
            if (jstr_of(&kv.second, "pipe_id") == id) {
                err = "the rank " + jstr_of(&kv.second, "name") + " uses it";
                return false;
            }
    {
        std::lock_guard<std::mutex> lk(uorg_mu);
        for (const auto &u : uorgs) {
            if (u->gone || u->hidden)
                continue;
            sess::J lay;
            if (!sess::parse(u->layout, lay))
                continue;
            for (auto &p : placed(lay))
                if (p.second == id) {
                    err = "the organ " + u->name + " has a stop of it";
                    return false;
                }
            if (const sess::J *dv = lay.get("divisions"))
                for (const auto &x : dv->a)
                    if (x.s == id) {
                        err = "the organ " + u->name + " has it";
                        return false;
                    }
        }
    }
    {
        std::lock_guard<std::mutex> lk(draft_mu);
        if (draft.on && draft.layered) {
            for (auto &p : placed(draft.layout))
                if (p.second == id) {
                    err = "the open organ has a stop of it";
                    return false;
                }
            if (const sess::J *dv = draft.layout.get("divisions"))
                for (const auto &x : dv->a)
                    if (x.s == id) {
                        err = "the open organ has it";
                        return false;
                    }
        }
    }
    {
        std::lock_guard<std::mutex> lk(lib_mu);
        mine.pipes.o.erase(id);
        mine.ranks.o.erase(id);
        mine.divisions.o.erase(id);
    }
    return mine_write() || session_path.empty();
}

// ---- RANKS ----
// a new rank of the player's from a pipe: its scaling, regulation, level keys and wind from the
// pipe's own rank (a built-in pipe's), else the rank of the pipe it was made from, else the rank of
// the same type nearest its length (else the same kind) -- carried to its length; voiced when placed
bool nv_host::b_rank_new(const std::string &pipe, std::string &id, std::string &err)
{
    olib::Libs L = lib_with_mine();
    const sess::J *p = L.pipes.get(pipe);
    if (!p) {
        err = "no pipe " + pipe;
        return false;
    }
    const double len = jnum(p->get("length"), 1.0);
    std::string tmpl;
    for (std::string q = pipe; tmpl.empty() && !q.empty();) {   // (the pipe's own rank, else its template's)
        for (auto &kv : L.ranks.o)
            if (jstr_of(&kv.second, "pipe_id") == q && kv.second.get("build"))
                tmpl = kv.first;
        const sess::J *qp = L.pipes.get(q);
        q = tmpl.empty() && qp ? jstr_of(qp, "from") : "";
    }
    if (tmpl.empty()) {                         // (the nearest of its type, else of its kind -- built-in or mine)
        double best = 1e9;
        int tier = 9;
        for (auto &kv : L.ranks.o) {
            const sess::J *rp = L.pipes.get(jstr_of(&kv.second, "pipe_id"));
            if (!rp || jstr_of(rp, "kind") != jstr_of(p, "kind") || !kv.second.get("build"))
                continue;
            const int t = jstr_of(rp, "type") == jstr_of(p, "type") ? 0 : 1;
            const double dd = std::fabs(std::log(jnum(rp->get("length"), 1.0) / len));
            if (t < tier || (t == tier && dd < best)) {
                tier = t;
                best = dd;
                tmpl = kv.first;
            }
        }
    }
    if (tmpl.empty()) {
        err = "no rank to take a level from";
        return false;
    }
    const sess::J &tr = *L.ranks.get(tmpl);
    const sess::J *tp = L.pipes.get(jstr_of(&tr, "pipe_id"));
    const double f0 = len / jnum(tp ? tp->get("length") : nullptr, len);
    sess::J r = tr;
    r.o["pipe_id"] = sess::str(pipe);
    r.o["source"] = sess::str("mine");
    r.o["level_from"] = sess::str(tmpl);
    r.o["voiced"] = sess::boolean(pipe == jstr_of(&tr, "pipe_id"));   // (its template's own pipe: its tables are its own)
    sess::J &b = r.o["build"];
    if (std::fabs(f0 - 1.0) > 1e-9) {           // (at its length: its anchors the device's, its regulation's keys carried)
        b.o["place"].o.erase("anchors");
        if (sess::J *rg = &b.o["regulation"]; rg->is(sess::J::ARR))
            for (auto &e : rg->a)
                if (e.is(sess::J::ARR) && e.a.size() == 2)
                    e.a[0] = sess::real(e.a[0].d() * f0);
    }
    if (const sess::J *bl = b.get("balance"); bl && bl->is(sess::J::STR) && bl->s == "reference")
        b.o["balance"] = sess::str("sim");      // (a copy of the reference: an ordinary rank, its level simulated)
    std::lock_guard<std::mutex> lk(lib_mu);
    r.o["name"] = sess::str(free_name(jstr_of(p, "name"), [&](const std::string &n) {
        for (auto &kv : mine.ranks.o)
            if (jstr_of(&kv.second, "name") == n)
                return true;
        return false;
    }));
    id = mine_id(mine.ranks, 'r');
    mine.ranks.o[id] = r;
    return true;
}

// a rank of the player's changed: its scaling (rank), regulation, level keys -- what the card gives
bool nv_host::b_rank_set(const std::string &id, const sess::J &changes, std::string &err)
{
    if (id.compare(0, 3, "my:") != 0) {
        err = "a built-in rank is not changed: NEW RANK makes one of yours from its pipe";
        return false;
    }
    {
        std::lock_guard<std::mutex> lk(lib_mu);
        auto it = mine.ranks.o.find(id);
        if (it == mine.ranks.o.end()) {
            err = "no rank " + id;
            return false;
        }
        for (auto &kv : changes.o)
            if (kv.first == "rank" || kv.first == "regulation" || kv.first == "level_keys" || kv.first == "hold")
                it->second.o["build"].o[kv.first] = kv.second;
        it->second.o["voiced"] = sess::boolean(false);
    }
    mine_write();
    return b_revoice([&](const std::string &rid, sess::J &b) {
        if (rid != id)
            return false;
        for (auto &kv : changes.o)
            if (kv.first == "rank" || kv.first == "regulation" || kv.first == "level_keys" || kv.first == "hold")
                b.o[kv.first] = kv.second;
        return true;
    }, err);
}

// ---- DIVISIONS ----
// a pipe's or a rank's of the player's own name (a division's: b_division_set's "name")
bool nv_host::b_layer_name(const std::string &id, const std::string &name, std::string &err)
{
    if (id.compare(0, 3, "my:") != 0 || id.size() < 5 || (id[3] != 'p' && id[3] != 'r')) {
        err = "only a pipe or a rank of yours is named here";
        return false;
    }
    if (name.empty()) {
        err = "no name";
        return false;
    }
    std::lock_guard<std::mutex> lk(lib_mu);
    sess::J &lib = id[3] == 'p' ? mine.pipes : mine.ranks;
    auto it = lib.o.find(id);
    if (it == lib.o.end()) {
        err = "no " + id;
        return false;
    }
    for (auto &kv : lib.o)
        if (kv.first != id && jstr_of(&kv.second, "name") == name) {
            err = "another of yours is named " + name;
            return false;
        }
    it->second.o["name"] = sess::str(name);
    return true;
}

// ---- SAVED AS IT GOES: UNDO's history, the record written, the bank's build ----
sess::J nv_host::b_snapshot()
{
    sess::J s = sess::obj();
    std::lock_guard<std::mutex> lk(draft_mu);
    if (draft.on && draft.layered) {
        s.o["layout"] = draft.layout;
        s.o["slot"] = sess::integer(draft.slot);
    }
    std::lock_guard<std::mutex> lk2(lib_mu);
    s.o["pipes"] = mine.pipes;
    s.o["ranks"] = mine.ranks;
    s.o["divisions"] = mine.divisions;
    return s;
}

void nv_host::b_hist_push(sess::J s)
{
    std::lock_guard<std::mutex> lk(draft_mu);
    b_hist.push_back(std::move(s));
    if (b_hist.size() > 30)
        b_hist.erase(b_hist.begin());
}

// UNDO: the last change taken back -- the player's layers as they were, and the organ's record when it
// is the same organ open; its build made again (the voicings as they were, in its record)
bool nv_host::b_hist_undo(std::string &err)
{
    sess::J e;
    bool organ = false;
    {
        std::lock_guard<std::mutex> lk(draft_mu);
        if (draft.busy) {
            err = "still voicing";
            return false;
        }
        if (b_hist.empty()) {
            err = "nothing to undo";
            return false;
        }
        e = std::move(b_hist.back());
        b_hist.pop_back();
        {
            std::lock_guard<std::mutex> lk2(lib_mu);
            for (const char *k : {"pipes", "ranks", "divisions"})
                if (const sess::J *x = e.get(k); x && x->is(sess::J::OBJ))
                    (k[0] == 'p' ? mine.pipes : k[0] == 'r' ? mine.ranks : mine.divisions) = *x;
        }
        if (draft.on && draft.layered) {
            const sess::J *l = e.get("layout");
            if (l && (int)jnum(e.get("slot"), -2.0) == draft.slot)
                draft.layout = *l;
            draft.desc = sess::obj();
            organ = true;
        }
    }
    mine_write();
    return !organ || b_changed(err);
}

// (each change: the open organ's record into organs.json as it is -- its entry's build untouched)
void nv_host::b_record_save()
{
    std::string id, nm, lay, desc;
    {
        std::lock_guard<std::mutex> lk(draft_mu);
        if (!draft.on || !draft.layered || draft.id.empty())
            return;
        draft.layout.o["name"] = sess::str(draft.name);
        lay = sess::dump(draft.layout);
        if (lay == draft.saved)
            return;
        id = draft.id;
        nm = draft.name;
        desc = sess::dump(draft.desc);
    }
    bool found = false;
    {
        std::lock_guard<std::mutex> lk(uorg_mu);
        for (auto &u : uorgs)
            if (!u->gone && !u->hidden && u->id == id) {
                u->layout = lay;
                u->name = nm;
                u->desc = desc;
                found = true;
            }
    }
    if (found && (uorgs_write() || session_path.empty())) {
        std::lock_guard<std::mutex> lk(draft_mu);
        draft.saved = lay;
    }
}

// (the card closed: the bank's entry built again from its record, when it changed -- or when the
//  voicing ends)
void nv_host::b_keep()
{
    {
        std::lock_guard<std::mutex> lk(draft_mu);
        if (!draft.on || !draft.layered)
            return;
        if (draft.busy) {
            draft.keep = true;
            return;
        }
        draft.keep = false;
        if (sess::dump(draft.layout) == draft.built)
            return;
    }
    std::string err;
    if (draft_save("", err)) {
        std::lock_guard<std::mutex> lk(draft_mu);
        draft.built = draft.saved;
    }
}

bool nv_host::b_division_new(const std::string &from, std::string &id, std::string &err)
{
    olib::Libs L = lib_with_mine();
    const sess::J *t = L.divisions.get(from);
    if (!t) {
        err = "no division " + from;
        return false;
    }
    sess::J d = *t;
    d.o["source"] = sess::str("mine");
    if (jstr_of(&d, "keyboard").empty())        // (a chest of the organ's one keyboard: the first, as the card shows it)
        d.o["keyboard"] = sess::str("I");
    std::lock_guard<std::mutex> lk(lib_mu);
    d.o["name"] = sess::str(free_name(jstr_of(t, "name"), [&](const std::string &n) {
        for (auto &kv : mine.divisions.o)
            if (jstr_of(&kv.second, "name") == n)
                return true;
        return false;
    }));
    id = mine_id(mine.divisions, 'd');
    mine.divisions.o[id] = d;
    return true;
}

// a division of the player's: its name, keyboard (a name: "I", "Pedal"...), wind (Pa), box (-1 none)
bool nv_host::b_division_set(const std::string &id, const sess::J &changes, std::string &err)
{
    if (id.compare(0, 3, "my:") != 0) {
        err = "a built-in division is not changed: NEW DIVISION makes one of yours from it";
        return false;
    }
    bool wind = false;
    {
        std::lock_guard<std::mutex> lk(lib_mu);
        auto it = mine.divisions.o.find(id);
        if (it == mine.divisions.o.end()) {
            err = "no division " + id;
            return false;
        }
        for (auto &kv : changes.o) {
            if (kv.first == "box")
                it->second.o["box"] = kv.second.is(sess::J::NUM) && kv.second.i() >= 0 ? kv.second : sess::J();
            else if (kv.first == "name" || kv.first == "keyboard" || kv.first == "pressure")
                it->second.o[kv.first] = kv.second;
            wind = wind || kv.first == "pressure";
        }
    }
    mine_write();
    (void)wind;
    {
        std::lock_guard<std::mutex> lk(draft_mu);
        if (!draft.on || !draft.layered)
            return true;
        b_mark();
    }
    return b_changed(err);
}

// ---- THE OPEN ORGAN: its divisions and stops ----
bool nv_host::b_organ_division(const std::string &add, int remove_at, std::string &err)
{
    {
        std::lock_guard<std::mutex> lk(draft_mu);
        if (!draft.on || !draft.layered || draft.busy) {
            err = !draft.on || !draft.layered ? "no organ of yours open: NEW ORGAN first" : "still voicing";
            return false;
        }
        b_mark();
        sess::J &dv = draft.layout.o["divisions"];
        if (!dv.is(sess::J::ARR))
            dv = sess::arr();
        if (!add.empty()) {
            if (dv.a.size() >= NV_MAX_DIV) {
                err = "an organ has at most " + std::to_string(NV_MAX_DIV) + " divisions";
                draft.undo.pop_back();
                return false;
            }
            olib::Libs L = lib_with_mine();
            const sess::J *rec = L.divisions.get(add);
            if (!rec) {
                err = "no division " + add;
                draft.undo.pop_back();
                return false;
            }
            dv.a.push_back(sess::str(add));
            // (an organ's voicing -- its reference principal, its speech -- its first division's organ's)
            if (!draft.layout.get("voicing") || draft.layout.get("voicing")->is(sess::J::NUL)) {
                const sess::J *fr = rec->get("from");
                const std::string src = add.substr(0, add.find(':')) == "mine" || !lib_organs.count(add.substr(0, add.find(':')))
                                            ? (fr && fr->a.size() == 3 && fr->a[1].i() == 41 ? "french" : fr && fr->a.size() == 3 && fr->a[1].i() == 42 ? "german" : "audsley")
                                            : add.substr(0, add.find(':'));
                if (lib_organs.count(src))
                    draft.layout.o["voicing"] = *lib_organs[src].get("voicing");
                if (fr && fr->a.size() == 3) {
                    draft.fp = (int)fr->a[0].i();
                    draft.fv = (int)fr->a[1].i();
                }
            }
            // ITS TREMULANTS WITH IT (a built-in organ's division: the tabs that shake it there, each with its
            // own kind and numbers -- a Tremblant doux stays a flap): one already here from the same tab takes
            // the new division too; the organ's first is named "tremulant" (the engine's first by that name)
            {
                const std::string src = add.substr(0, add.find(':'));
                const int at = (int)dv.a.size() - 1;
                const int from_div = src.size() + 4 < add.size() && add.compare(src.size(), 4, ":div") == 0 ? atoi(add.c_str() + src.size() + 4) : -1;
                sess::J &st = draft.layout.o["stops"];
                if (!st.is(sess::J::ARR))
                    st = sess::arr();
                if (lib_organs.count(src) && from_div >= 0)
                    for (const auto &t : lib_organs[src].get("stops")->a) {
                        if (jstr_of(&t, "kind") != "tremulant")
                            continue;
                        const sess::J *td = t.get("divisions");
                        bool in = !td || td->is(sess::J::NUL);
                        if (td && td->is(sess::J::ARR))
                            for (const auto &x : td->a)
                                in = in || (int)x.i() == from_div;
                        if (!in)
                            continue;
                        const std::string id = src + ":" + jstr_of(&t, "name");
                        int n_trem = 0;
                        sess::J *have = nullptr;
                        for (auto &x : st.a)
                            if (jstr_of(&x, "kind") == "tremulant") {
                                n_trem++;
                                if (jstr_of(&x, "from") == id)
                                    have = &x;
                            }
                        if (have) {
                            have->o["divisions"].a.push_back(sess::integer(at));
                            continue;
                        }
                        if (n_trem >= 3)
                            continue;
                        sess::J s = sess::obj();
                        s.o["kind"] = sess::str("tremulant");
                        s.o["from"] = sess::str(id);
                        s.o["gain"] = t.get("gain") ? *t.get("gain") : sess::real(0.0);
                        if (const sess::J *lb = t.get("label"))
                            s.o["label"] = *lb;
                        s.o["division"] = sess::integer(at);
                        sess::J ds = sess::arr();
                        ds.a.push_back(sess::integer(at));
                        s.o["divisions"] = ds;
                        // (its numbers: its own; a further one of its organ with none had its first's)
                        const sess::J *own = t.get("tremulant");
                        if (!own)
                            for (const auto &f : lib_organs[src].get("stops")->a)
                                if (!own && jstr_of(&f, "kind") == "tremulant")
                                    own = f.get("tremulant");
                        if (own)
                            s.o["tremulant"] = *own;
                        const std::string nm = free_name(n_trem ? jstr_of(&t, "name") : std::string("tremulant"), [&](const std::string &n) {
                            for (const auto &x : st.a)
                                if (jstr_of(&x, "name") == n)
                                    return true;
                            return false;
                        });
                        s.o["name"] = sess::str(nm);
                        st.a.push_back(s);
                        sess::J row = sess::arr();
                        row.a.push_back(sess::str(nm));
                        draft.layout.o["stop_rows"].a.push_back(row);
                    }
            }
        } else {
            if (remove_at < 0 || (size_t)remove_at >= dv.a.size()) {
                err = "no such division";
                draft.undo.pop_back();
                return false;
            }
            dv.a.erase(dv.a.begin() + remove_at);
            // (its stops with it; the stops after it on the next division down; tabs naming it go)
            sess::J keep = sess::arr();
            for (sess::J s : draft.layout.o["stops"].a) {
                const int d = (int)jnum(s.get("division"), 0.0);
                const std::string k = jstr_of(&s, "kind");
                if (k == "coupler")
                    continue;
                if (k == "tremulant") {         // (the divisions it still shakes; with none, gone)
                    sess::J ds = sess::arr();
                    if (const sess::J *o = s.get("divisions"); o && o->is(sess::J::ARR))
                        for (const auto &x : o->a)
                            if ((int)x.i() != remove_at)
                                ds.a.push_back(sess::integer((int)x.i() > remove_at ? (int)x.i() - 1 : (int)x.i()));
                    if (ds.a.empty())
                        continue;
                    s.o["divisions"] = ds;
                    s.o["division"] = ds.a[0];
                    keep.a.push_back(s);
                    continue;
                }
                if (d == remove_at)
                    continue;
                if (d > remove_at)
                    s.o["division"] = sess::integer(d - 1);
                keep.a.push_back(s);
            }
            {                                   // (the first tremulant left is the one named "tremulant")
                bool named = false;
                for (const auto &s : keep.a)
                    named = named || (jstr_of(&s, "kind") == "tremulant" && jstr_of(&s, "name") == "tremulant");
                for (auto &s : keep.a)
                    if (!named && jstr_of(&s, "kind") == "tremulant") {
                        const std::string was = jstr_of(&s, "name");
                        s.o["name"] = sess::str("tremulant");
                        for (auto &row : draft.layout.o["stop_rows"].a)
                            for (auto &n : row.a)
                                if (n.is(sess::J::STR) && n.s == was)
                                    n = sess::str("tremulant");
                        named = true;
                    }
            }
            draft.layout.o["stops"] = keep;
            b_tidy_rows();
        }
        draft.desc = sess::obj();               // (the console moves: compiled anew)
    }
    return b_changed(err);
}

// (draft_mu held) the rows and the crescendo: only stops there are; each stop on a row
void nv_host::b_tidy_rows()
{
    std::set<std::string> names;
    for (const auto &s : draft.layout.o["stops"].a)
        names.insert(jstr_of(&s, "name"));
    for (const char *key : {"stop_rows", "crescendo_order"}) {
        sess::J &x = draft.layout.o[key];
        if (!x.is(sess::J::ARR))
            x = sess::arr();
        if (std::string(key) == "crescendo_order") {
            sess::J k = sess::arr();
            for (auto &n : x.a)
                if (n.is(sess::J::STR) && names.count(n.s))
                    k.a.push_back(n);
            x = k;
            continue;
        }
        sess::J rows = sess::arr();
        for (auto &row : x.a) {
            sess::J r = sess::arr();
            if (row.is(sess::J::ARR))
                for (auto &n : row.a)
                    if (n.is(sess::J::STR) && (n.s == "|" || names.count(n.s)))
                        r.a.push_back(n);
            if (!r.a.empty())
                rows.a.push_back(r);
        }
        x = rows;
    }
}

// ADD STOP: a rank on a division -- the division the only question; its stop's shape (single,
// mixture, celeste) its rank's own stop's in the organ it came from, its pitch its pipe's length
bool nv_host::b_stop_add(const std::string &rid, int division, std::string &name, std::string &err)
{
    olib::Libs L = lib_with_mine();
    const sess::J *rec = L.ranks.get(rid);
    if (!rec) {
        err = "no rank " + rid;
        return false;
    }
    const sess::J *pp = L.pipes.get(jstr_of(rec, "pipe_id"));
    // (its shape: the stop that drew it -- or its level's template -- in its organ)
    sess::J shape;
    std::string shape_src;
    for (const std::string &q : {rid, jstr_of(rec, "level_from")}) {
        if (shape.is(sess::J::OBJ) || q.empty())
            continue;
        const std::string src = q.substr(0, q.find(':'));
        if (!lib_organs.count(src))
            continue;
        for (const auto &s : lib_organs[src].get("stops")->a)
            if (jstr_of(&s, "rank") == q && !s.get("borrow")) {
                shape = s;
                shape_src = src;
                break;
            }
    }
    {
        std::lock_guard<std::mutex> lk(draft_mu);
        if (!draft.on || !draft.layered || draft.busy) {
            err = !draft.on || !draft.layered ? "no organ of yours open: NEW ORGAN first" : "still voicing";
            return false;
        }
        const sess::J *dv = draft.layout.get("divisions");
        if (!dv || division < 0 || (size_t)division >= dv->a.size()) {
            err = "no such division: add a division first";
            return false;
        }
        b_mark();
        sess::J s = sess::obj();
        const double len = jnum(pp ? pp->get("length") : nullptr, 1.0);
        if (shape.is(sess::J::OBJ)) {
            for (const char *k : {"kind", "pitches", "breaks", "detune_cents", "compass", "spatial", "gain"})
                if (const sess::J *v = shape.get(k))
                    s.o[k] = *v;
            const double dc = jnum(shape.get("detune_cents"));
            s.o["pitch"] = sess::real(dc != 0.0 ? len * std::pow(2.0, dc / 1200.0) : len);
        } else {
            s.o["kind"] = sess::str("rank");
            s.o["pitch"] = sess::real(len);
            s.o["detune_cents"] = sess::real(0.0);
            s.o["compass"] = sess::J();
            s.o["gain"] = sess::real(1.0);
        }
        if (jstr_of(&s, "kind") == "mixture" && !s.get("pitches"))
            s.o["kind"] = sess::str("rank");
        s.o["rank"] = sess::str(rid);
        s.o["division"] = sess::integer(division);
        sess::J &st = draft.layout.o["stops"];
        name = free_name(jstr_of(rec, "name"), [&](const std::string &n) {
            for (const auto &x : st.a)
                if (jstr_of(&x, "name") == n)
                    return true;
            return false;
        });
        s.o["name"] = sess::str(name);
        // THE ROWS IT BRINGS (a Cornet its Bourdon row -- its organ's stops of those names): placed with it,
        // on no row of the card, drawn when it is; they go when it goes ("brought_by")
        sess::J brought = sess::arr(), more = sess::arr();
        if (const sess::J *bg = shape.is(sess::J::OBJ) ? shape.get("brings") : nullptr; bg && bg->is(sess::J::ARR))
            for (const auto &b : bg->a)
                for (const auto &x : lib_organs[shape_src].get("stops")->a)
                    if (b.is(sess::J::STR) && jstr_of(&x, "name") == b.s && x.get("rank")) {
                        sess::J s2 = sess::obj();
                        for (const char *k : {"kind", "pitch", "pitches", "breaks", "detune_cents", "compass", "spatial", "gain", "rank"})
                            if (const sess::J *v = x.get(k))
                                s2.o[k] = *v;
                        s2.o["division"] = sess::integer(division);
                        const std::string n2 = free_name(b.s, [&](const std::string &n) {
                            if (n == name)
                                return true;
                            for (const auto &y : st.a)
                                if (jstr_of(&y, "name") == n)
                                    return true;
                            for (const auto &y : more.a)
                                if (jstr_of(&y, "name") == n)
                                    return true;
                            return false;
                        });
                        s2.o["name"] = sess::str(n2);
                        s2.o["brought_by"] = sess::str(name);
                        brought.a.push_back(sess::str(n2));
                        more.a.push_back(s2);
                    }
        if (!brought.a.empty())
            s.o["brings"] = brought;
        st.a.push_back(s);
        for (auto &s2 : more.a)
            st.a.push_back(s2);
        // (on the card's rows: with its division's stops, else a row of its own)
        sess::J &rows = draft.layout.o["stop_rows"];
        bool put = false;
        for (auto &row : rows.a)
            for (size_t j = 0; !put && j < row.a.size(); j++)
                for (const auto &x : st.a)
                    if (!put && row.a[j].is(sess::J::STR) && jstr_of(&x, "name") == row.a[j].s && x.get("division") &&
                        (int)x.get("division")->d() == division && jstr_of(&x, "name") != name) {
                        row.a.push_back(sess::str(name));
                        put = true;
                    }
        if (!put) {
            sess::J row = sess::arr();
            row.a.push_back(sess::str(name));
            rows.a.push_back(row);
        }
    }
    if (!b_changed(err)) {                      // (refused -- the stop word's reach, the pipe kinds: undone)
        std::lock_guard<std::mutex> lk(draft_mu);
        if (!draft.undo.empty()) {
            draft.layout = draft.undo.back();
            draft.undo.pop_back();
        }
        std::vector<std::pair<std::string, std::string>> tv;
        std::string e2;
        b_recompile(tv, e2);
        return false;
    }
    return true;
}

// a stop out (remove), or every stop of a division (clear): UNDO puts them back
bool nv_host::b_stops_out(const std::string &stop, int clear_division, std::string &err)
{
    {
        std::lock_guard<std::mutex> lk(draft_mu);
        if (!draft.on || !draft.layered || draft.busy) {
            err = !draft.on || !draft.layered ? "no organ of yours open" : "still voicing";
            return false;
        }
        b_mark();
        sess::J keep = sess::arr();
        size_t gone = 0;
        for (const auto &s : draft.layout.o["stops"].a) {
            const bool ranked = jstr_of(&s, "kind") == "rank" || jstr_of(&s, "kind") == "mixture";
            const bool out = clear_division >= 0 ? ranked && (int)jnum(s.get("division"), -1) == clear_division
                                                 : jstr_of(&s, "name") == stop || (!stop.empty() && jstr_of(&s, "brought_by") == stop);
            if (out)
                gone++;
            else
                keep.a.push_back(s);
        }
        if (!gone) {
            draft.undo.pop_back();
            err = clear_division >= 0 ? "that division has no stops" : "no such stop";
            return false;
        }
        draft.layout.o["stops"] = keep;
        b_tidy_rows();
        // (a rank no stop draws now: out of the voiced too)
        if (sess::J *vo = &draft.layout.o["voiced"]; vo->is(sess::J::OBJ)) {
            std::set<std::string> still;
            for (auto &p : placed(draft.layout))
                still.insert(p.second);
            for (auto it = vo->o.begin(); it != vo->o.end();)
                it = still.count(it->first) ? std::next(it) : vo->o.erase(it);
        }
    }
    return b_changed(err);
}

// SOLO: the stop drawn alone on the part, every other pushed in
bool nv_host::b_solo(size_t row, const std::string &stop, std::string &err)
{
    std::vector<std::string> names;
    {
        std::lock_guard<std::mutex> lk(draft_mu);
        if (!draft.on || !draft.layered) {
            err = "no organ of yours open";
            return false;
        }
        for (const auto &s : draft.desc.o["stops"].a)
            names.push_back(jstr_of(&s, "name"));
    }
    std::vector<char> want(names.size(), 0);
    bool found = false;
    for (size_t i = 0; i < names.size(); i++)
        if (names[i] == stop)
            want[i] = 1, found = true;
    if (!found) {
        err = "no such stop";
        return false;
    }
    nv_host_part_set_drawn(this, (int)row, want.data(), (int)want.size());
    return true;
}

// the stop's label (the console's name for it)
bool nv_host::b_label(const std::string &stop, const std::string &label, std::string &err)
{
    {
        std::lock_guard<std::mutex> lk(draft_mu);
        if (!draft.on || !draft.layered) {
            err = "no organ of yours open";
            return false;
        }
        bool found = false;
        for (auto &s : draft.layout.o["stops"].a)
            if (jstr_of(&s, "name") == stop) {
                s.o["label"] = sess::str(label);
                found = true;
            }
        if (!found) {
            err = "no such stop";
            return false;
        }
        b_mark();
    }
    return b_changed(err);
}

// the open organ for the card: its record's divisions (names, keyboards, wind), its stops (rank,
// type, length, division), room, the job
sess::J nv_host::b_state()
{
    sess::J o = draft_state(false);
    std::lock_guard<std::mutex> lk(draft_mu);
    o.o["can_undo"] = sess::boolean(!b_hist.empty());
    if (!draft.on || !draft.layered)
        return o;
    // (looked up in place, mine first: the card polls this while it voices)
    std::lock_guard<std::mutex> lk2(lib_mu);
    struct Find {
        const olib::Libs &a, &b;
        const sess::J *get(const sess::J olib::Libs::*m, const std::string &id) const
        {
            const sess::J *x = (a.*m).get(id);
            return x ? x : (b.*m).get(id);
        }
    } F{mine, lib};
    struct {
        const Find &f;
        struct L1 {
            const Find &f;
            const sess::J olib::Libs::*m;
            const sess::J *get(const std::string &id) const { return f.get(m, id); }
        } pipes{f, &olib::Libs::pipes}, ranks{f, &olib::Libs::ranks}, divisions{f, &olib::Libs::divisions};
    } L{F};
    o.o["slot"] = sess::integer(draft.slot);
    o.o["bank"] = sess::integer(draft.slot >= 0 ? USER_BANK0 + draft.slot : -1);
    sess::J dv = sess::arr();
    if (const sess::J *ds = draft.layout.get("divisions"))
        for (const auto &x : ds->a) {
            sess::J e = sess::obj();
            e.o["id"] = x;
            if (const sess::J *rec = L.divisions.get(x.s))
                for (const char *k : {"name", "keyboard", "pressure", "box", "source"})
                    if (const sess::J *v = rec->get(k))
                        e.o[k] = *v;
            dv.a.push_back(e);
        }
    o.o["divisions"] = dv;
    sess::J st = sess::arr();
    std::set<std::string> own;
    long n_brought = 0;
    for (const auto &s : draft.layout.o["stops"].a) {
        sess::J e = sess::obj();
        for (const char *k : {"name", "label", "kind", "division", "rank", "pitch", "brings"})
            if (const sess::J *v = s.get(k))
                e.o[k] = *v;
        const std::string rid = jstr_of(&s, "rank");
        if (s.get("brought_by")) {              // (a Cornet's Bourdon row: its stop's, not a stop of the card's)
            own.insert(rid);
            n_brought++;
            continue;
        }
        if (!rid.empty()) {
            own.insert(rid);
            if (const sess::J *rec = L.ranks.get(rid)) {
                e.o["rank_name"] = rec->get("name") ? *rec->get("name") : sess::str(rid);
                if (const sess::J *p = L.pipes.get(jstr_of(rec, "pipe_id"))) {
                    e.o["type"] = p->get("type") ? *p->get("type") : sess::str("");
                    e.o["length"] = p->get("length") ? *p->get("length") : sess::real(1.0);
                    e.o["pipe"] = sess::str(jstr_of(rec, "pipe_id"));
                }
            }
            e.o["voiced"] = sess::boolean(draft.delta.count(olib::class_of(rid)) > 0);
        }
        st.a.push_back(e);
    }
    o.o["stops"] = st;
    const long by_word = std::min((long)NV_MAX_RANK, 7L * NV_MAX_WCC) - (long)st.a.size() - n_brought;
    const long by_pipe = (long)NV_MAX_PIPE - 1 - (long)own.size();
    o.o["room"] = sess::integer(std::max(0L, std::min(by_word, by_pipe)));
    return o;
}
