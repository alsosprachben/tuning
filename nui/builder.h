// THE ORGAN BUILDER CARD, LAYER BY LAYER (Ben 2026-12-05: "orthogonal pipes, ranks, and divisions,
// then a stop assigns the rank to an organ division, which was assigned to an organ"; "Why do we
// select size, pick 32, then select a 32 footer, then get asked the size again?"). Four pages:
//   PIPES      every pipe -- the built-in organs' and yours -- by TYPE and LENGTH; NEW PIPE makes one
//              of yours at that length (the only place a length is asked), from the pipe chosen or the
//              type's base pipe; yours have knobs (its construction), the built-ins' show their values
//   RANKS      every rank; NEW RANK (on a pipe) makes one of yours from it; ADD TO ORGAN places it on
//              a division of the organ open -- the division the only question
//   DIVISIONS  the organ's divisions and every one to add from; yours: wind, keyboard, swell box
//   ORGAN      its stops by division: SOLO (draw it, push the rest), RENAME, REMOVE, CLEAR
// Everything saves as it is made; UNDO (at the top) takes back the last change, of any layer.
// The card opens on the part's organ and never changes the part: a built-in organ is browsed; NEW
// ORGAN makes one of yours in the user bank (019.100 on), the part moving to it at its first stop.
// (native/builderhost.inc; examples/builder_check.py)
#pragma once

#include <cmath>
#include <functional>
#include <set>

#include "app.h"
#include "library.h"
#include "widgets.h"

namespace nui {

struct BuilderUi {
    bool open = false;
    J d;                                // (the open organ: builder_open / draft -- on, divisions, stops, room, the job)
    J L;                                // (layers: every pipe, rank, division)
    int page = 0;                       // (PIPES / RANKS / DIVISIONS / ORGAN)
    bool detail[4] = {};                // (the phone's: the chosen one's page over the list)
    std::string sel[4];                 // (each page's chosen: a pipe's, a rank's, a division's id; a stop's name)
    std::string edit_for;               // (the id the knobs were taken for)
    J base, edit;                       // (its record as it is; as the knobs have it)
    float lvl = 0, tilt = 0;            // (a rank's regulation moved: dB, dB an octave about middle C)
    float scroll[4] = {};
    std::string naming, name, msg;      // (a name being typed: "organ" new, "save", "label"; "pipe", "rank", "division"
                                        //  one of yours; "organ_stop" a new organ, then the rank on its division)
    std::string name_for, pend_rank, pend_div;   // (the one named; ADD TO ORGAN's rank and division, its organ being named)
    double msg_until = 0, del_armed = 0, rm_armed = 0, wait_until = 0;
    bool menu_was = false;              // (the strip's pages menu was open last frame)
    bool was_busy = false;
    std::string add_div;                // (ADD TO ORGAN's division: the one last made or looked at, else the organ's first)
    float div_scroll = 0;               // (the division choices' grid, where it scrolls)
    bool div_open = false;              // (its choices open over the rank's values)
    // (a choice key's menu, open over the chosen one's page: its key, page and one; its words; the
    //  one tapped, for the key to take on its next drawing)
    std::string pick_id, pick_label, pick_sel, pick_done_for;
    int pick_page = -1, pick_now = 0, pick_done = -1;
    std::vector<std::string> pick_names;
    int f_type = -1, f_len = -1;        // (the filter: PIPE_TYPE, LENGTH -- -1 any)
    int finding = 0;                    // (its choices open over the list: 1 the types, 2 the lengths)
};
// (the pipe types, pipe_types.json's -- by construction, examples/pipe_types.py)
static const struct {
    const char *id, *name;
} PIPE_TYPE[] = {{"principal", N_("Principal")}, {"flute", N_("Open flute")},   {"stopped", N_("Stopped flute")},
                 {"chimney", N_("Chimney flute")}, {"conical", N_("Conical")},   {"string", N_("String")},
                 {"trumpet", N_("Trumpet")},       {"oboe", N_("Oboe")},         {"clarinet", N_("Clarinet")},
                 {"vox", N_("Vox humana")}};
static const int N_PIPE_TYPE = 10;
// (the lengths an organist names, 8' = 1: mutations among them)
static const struct {
    const char *name;
    double ratio;
} LENGTH[] = {{"32", 0.25}, {"16", 0.5}, {"10-2/3", 0.75}, {"8", 1.0}, {"5-1/3", 1.5}, {"4", 2.0},
              {"3-1/5", 2.5}, {"2-2/3", 3.0}, {"2", 4.0}, {"1-3/5", 5.0}, {"1-1/3", 6.0}, {"1", 8.0}};
static const int N_LENGTH = 12;
static BuilderUi g_bd;

inline void bd_say(const std::string &m)
{
    g_bd.msg = m;
    g_bd.msg_until = ImGui::GetTime() + 6;
}
inline void bd_name_it(const char *kind, const std::string &id, const std::string &name)   // (one of yours, just made: its name asked)
{
    g_bd.naming = kind;
    g_bd.name_for = id;
    g_bd.name = name;
}

inline std::string bd_len(double r)            // (a length's name: 8' at 1)
{
    for (int i = 0; i < N_LENGTH; i++)
        if (std::fabs(r / LENGTH[i].ratio - 1) < 1e-3)
            return std::string(LENGTH[i].name) + "\xe2\x80\xb2";
    char b[32];
    snprintf(b, sizeof b, "%.3g\xe2\x80\xb2", 8.0 / r);
    return b;
}
inline std::string bd_type(const std::string &id)
{
    for (int i = 0; i < N_PIPE_TYPE; i++)
        if (id == PIPE_TYPE[i].id)
            return T(PIPE_TYPE[i].name);
    return id;
}
inline std::string bd_src(const J &o)          // (where it is from: Audsley's, the church organ's, yours)
{
    const std::string s = str(&o, "source");
    return s == "audsley" ? T("Audsley") : s == "french" ? T("French") : s == "german" ? T("German") : T("yours");
}

inline void bd_take(const J &r)
{
    if (const J *d = r.get("draft"))
        g_bd.d = *d;
}
inline void bd_layers(App &a)
{
    J r = call(a, "{\"call\":\"layers\"}");
    if (const J *l = r.get("layers"))
        g_bd.L = *l;
}
inline const J *bd_list(const char *k) { return g_bd.L.get(k); }
inline const J *bd_find(const char *k, const std::string &id)
{
    const J *l = bd_list(k);
    if (l && l->is(J::ARR))
        for (const J &x : l->a)
            if (str(&x, "id") == id)
                return &x;
    return nullptr;
}

inline void builder_card(App &a, bool open)
{
    BuilderUi &C = g_bd;
    if (open == C.open)
        return;
    C.open = open;
    if (open) {
        bd_take(call(a, "{\"call\":\"builder_open\",\"row\":" + std::to_string(a.row) + "}"));
        bd_layers(a);
        C.edit_for.clear();
        for (bool &d : C.detail)
            d = false;
    } else
        call(a, "{\"call\":\"builder_close\"}");      // (the organ's bank build made again: it saved as it went)
    C.naming.clear();                   // (a name half typed: not kept past the card)
}

// (a construction's number: sec "pipe" / "rank" / "" the build's own)
inline double bd_get(const J &b, const char *sec, const char *key, double d)
{
    const J *o = *sec ? b.get(sec) : &b;
    const J *v = o && o->is(J::OBJ) ? o->get(key) : nullptr;
    if (!v || v->is(J::NUL))
        return d;
    if (v->is(J::BOOL))
        return v->b ? 1.0 : 0.0;
    return v->d(d);
}
inline void bd_set(J &b, const char *sec, const char *key, const J &v)
{
    J *o = &b;
    if (*sec) {
        J &s = b.o[sec];
        if (!s.is(J::OBJ))
            s = sess::obj();
        o = &s;
    }
    o->o[key] = v;
}
inline std::string bd_str(const J &b, const char *sec, const char *key, const std::string &d)
{
    const J *o = *sec ? b.get(sec) : &b;
    const J *v = o && o->is(J::OBJ) ? o->get(key) : nullptr;
    return v && v->is(J::STR) ? v->s : d;
}

inline std::string fmt(const char *f, double v)
{
    char b[64];
    snprintf(b, sizeof b, f, v);
    return b;
}

// A KNOB OF THE CONSTRUCTION: lo..hi (log: equal turns a ratio); def where the build leaves it
// to the simulator (0, or below 0, there); step 1 for whole numbers. Its double tap: as voiced
struct BdKnob {
    const char *id, *sec, *key, *label;
    double lo, hi;
    bool log;
    double def, step;
    std::function<std::string(double)> say;
    bool zero_default = false;          // (0 in the build: the simulator's default)
};

inline void bd_knob(App &a, const BdKnob &k, float cx, float cy, float ks, float lw)
{
    BuilderUi &C = g_bd;
    double v = bd_get(C.edit, k.sec, k.key, k.def);
    if (k.zero_default && v <= 0)
        v = k.def;
    auto pos = [&](double x) {
        x = std::max(k.lo, std::min(k.hi, x));
        return (float)(k.log ? std::log(x / k.lo) / std::log(k.hi / k.lo) : (x - k.lo) / (k.hi - k.lo));
    };
    float t = pos(v);
    const double b0 = bd_get(C.base, k.sec, k.key, k.def);
    const bool moved = std::fabs(v - (k.zero_default && b0 <= 0 ? k.def : b0)) > 1e-12;
    const int f = knob(a, k.id, cx, cy, ks, t, T(k.label), k.say(v), false, {}, lw, moved);
    if (f & K_RESET) {
        const J *o = *k.sec ? C.base.get(k.sec) : &C.base;
        const J *was = o && o->is(J::OBJ) ? o->get(k.key) : nullptr;
        if (was)
            bd_set(C.edit, k.sec, k.key, *was);
        else if (J *e = *k.sec ? &C.edit.o[k.sec] : &C.edit; e->is(J::OBJ))
            e->o.erase(k.key);
    } else if (f & K_CHANGED) {
        double x = k.log ? k.lo * std::pow(k.hi / k.lo, (double)t) : k.lo + (k.hi - k.lo) * t;
        if (k.step > 0)
            x = std::round(x / k.step) * k.step;
        bd_set(C.edit, k.sec, k.key, sess::real(x));
    }
}

// A CHOICE OF THE CONSTRUCTION: its value on a key, a tap its menu (every choice at once, Ben
// 2026-12-05: "All of the cycling buttons should have a selector menu"); its label under it
inline void bd_choice(App &a, const char *id, float cx, float cy, float w, float h, const std::string &label,
                      const std::vector<std::string> &names, int now, int was, const std::function<void(int)> &set)
{
    BuilderUi &C = g_bd;
    const int n = (int)names.size();
    if (C.pick_done_for == id) {                // (chosen in its menu)
        C.pick_done_for.clear();
        if (C.pick_done >= 0 && C.pick_done < n && C.pick_done != now) {
            set(C.pick_done);
            now = C.pick_done;
        }
    }
    const float fs = a.tab ? 21 : 14;   // (a long name -- a division's -- fitted to its key)
    if (button(a, id, cx - w / 2, cy - h / 2, w, h, fit(a, a.bold, fs, now >= 0 && now < n ? names[(size_t)now] : "?", w - 30) + " \xe2\x96\xbe",
               false, true, fs)) {
        C.pick_id = id;
        C.pick_label = label;
        C.pick_names = names;
        C.pick_now = now;
        C.pick_page = C.page;
        C.pick_sel = C.sel[C.page];
    }
    label_c(a, a.bold, 14, cx, cy + h / 2 + 4, SILK_DIM, label, w + 30);
    if (now != was)
        text_c(a, a.font, 14, cx, cy + h / 2 + 6 + a.lh(14), OWN, T("changed"));
}


// THE CHOSEN ONE's RECORD taken for the knobs (a pipe's, a rank's, a division's), when it changed
inline void bd_pick(App &a, const std::string &id)
{
    BuilderUi &C = g_bd;
    if (id == C.edit_for)
        return;
    C.edit_for = id;
    C.base = C.edit = J();
    C.lvl = C.tilt = 0;
    if (id.empty())
        return;
    J r = call(a, "{\"call\":\"layer_get\",\"id\":" + jstr(id) + "}");
    if (const J *x = r.get("layer")) {
        C.base = *x;
        if (C.page == 1) {                      // (a rank: its build's own, its pipe's kind beside it)
            J b = x->get("build") ? *x->get("build") : sess::obj();
            if (const J *p = bd_find("pipes", str(x, "pipe_id")))
                b.o["kind"] = p->get("kind") ? *p->get("kind") : sess::str("flue");
            C.base = b;
        }
        C.edit = C.base;
    }
}

// APPLY: the knobs' changes to the chosen one of yours -- voiced again where the open organ has it
inline void bd_apply(App &a)
{
    BuilderUi &C = g_bd;
    J r;
    if (C.page == 0)
        r = call(a, "{\"call\":\"pipe_set\",\"id\":" + jstr(C.edit_for) + ",\"pipe\":" + sess::dump(C.edit.o["pipe"]) + "}");
    else if (C.page == 1) {
        J ch = sess::obj();
        ch.o["rank"] = C.edit.o["rank"];
        J rg = C.edit.o["regulation"];
        if (rg.is(J::ARR) && (C.lvl != 0 || C.tilt != 0))
            for (J &e : rg.a)
                if (e.is(J::ARR) && e.a.size() == 2)
                    e.a[1] = sess::real(e.a[1].d() + C.lvl + C.tilt * std::log2(e.a[0].d() / 261.63));
        ch.o["regulation"] = rg;
        if (const J *hd = C.edit.get("hold"))
            ch.o["hold"] = *hd;
        r = call(a, "{\"call\":\"rank_set\",\"id\":" + jstr(C.edit_for) + ",\"changes\":" + sess::dump(ch) + "}");
    } else if (C.page == 2) {
        J ch = sess::obj();
        for (const char *k : {"pressure", "keyboard", "box"})
            if (const J *v = C.edit.get(k))
                ch.o[k] = *v;
        r = call(a, "{\"call\":\"division_set\",\"id\":" + jstr(C.edit_for) + ",\"changes\":" + sess::dump(ch) + "}");
    }
    if (r.get("error"))
        bd_say(str(&r, "error"));
    else if (const J *rec = bd_find(C.page == 0 ? "pipes" : C.page == 1 ? "ranks" : "divisions", C.edit_for))
        bd_say(TF("Saved: {0}", {str(rec, "name")}));
    bd_take(r);
    bd_layers(a);
    const std::string id = C.edit_for;
    C.edit_for.clear();
    bd_pick(a, id);
    C.wait_until = ImGui::GetTime() + 30;
}

// ADD TO ORGAN: the rank on that division of the open organ -- the division added first when it is
// not one of the organ's; then the ORGAN page on the stop
inline void bd_place(App &a, const std::string &rank, const std::string &div)
{
    BuilderUi &C = g_bd;
    int at = -1;
    const J *dv = C.d.get("divisions");
    if (dv && dv->is(J::ARR))
        for (size_t i = 0; i < dv->a.size(); i++)
            if (str(&dv->a[i], "id") == div)
                at = (int)i;
    if (at < 0) {
        J r = call(a, "{\"call\":\"organ_division\",\"add\":" + jstr(div) + "}");
        if (r.get("error")) {
            bd_say(str(&r, "error"));
            return;
        }
        bd_take(r);
        dv = C.d.get("divisions");
        at = dv && dv->is(J::ARR) ? (int)dv->a.size() - 1 : -1;
    }
    std::string dn = at >= 0 ? str(&dv->a[(size_t)at], "name") : std::string();
    J r = call(a, "{\"call\":\"stop_add\",\"rank\":" + jstr(rank) + ",\"division\":" + std::to_string(at) + "}");
    if (r.get("error")) {
        bd_say(str(&r, "error"));
        return;
    }
    bd_take(r);
    bd_layers(a);
    bd_say(TF("{0} added to the {1}: SOLO draws it alone.", {str(&r, "name"), dn}));
    C.page = 3;
    C.sel[3] = str(&r, "name");
    C.detail[3] = true;
    C.wait_until = ImGui::GetTime() + 60;
}

// (a read-only record's values: two columns of "label  value" -- a built-in's, not to be turned)
inline void bd_values(App &a, const std::vector<std::pair<std::string, std::string>> &v, float x, float y, float w, int cols = 2)
{
    const float cw = (w - 12 * (cols - 1)) / cols, lh = a.lh(14) + (a.ph ? 2 : 6);
    for (size_t i = 0; i < v.size(); i++) {
        const float cx = x + (i % cols) * (cw + 12), cy = y + (i / cols) * lh;
        text(a, a.font, 14, cx, cy, SILK_DIM, fit(a, a.font, 14, v[i].first, cw * 0.55f));
        text(a, a.font, 14, cx + cw * 0.58f, cy, LCD, fit(a, a.font, 14, v[i].second, cw * 0.42f));
    }
}

// NEW PIPE: one of yours at the length chosen (the only place a length is asked), from the pipe
// chosen, else the type's base pipe; then it is the one chosen
inline void bd_new_pipe(App &a)
{
    BuilderUi &C = g_bd;
    if (C.f_len < 0)
        return;
    const J *sp = bd_find("pipes", C.sel[0]);
    const bool from_sel = sp && (C.f_type < 0 || str(sp, "type") == PIPE_TYPE[C.f_type].id);   // (the chosen, if of the type shown)
    J r = call(a, "{\"call\":\"pipe_new\",\"type\":" + jstr(C.f_type >= 0 ? PIPE_TYPE[C.f_type].id : "") +
                      ",\"length\":" + jnum(LENGTH[C.f_len].ratio) + (from_sel ? ",\"from\":" + jstr(C.sel[0]) : std::string()) + "}");
    if (r.get("error")) {
        bd_say(str(&r, "error"));
        return;
    }
    bd_layers(a);
    const J *np = bd_find("pipes", str(&r, "id"));
    bd_say(TF("Made {0}: yours to voice. NEW RANK puts it in a rank.", {np ? str(np, "name") : str(&r, "id")}));
    bd_name_it("pipe", str(&r, "id"), np ? str(np, "name") : std::string());
    C.f_type = -1;                      // (its type as built: the list shows it)
    for (int i = 0; np && i < N_PIPE_TYPE; i++)
        if (str(np, "type") == PIPE_TYPE[i].id)
            C.f_type = i;
    C.sel[0] = str(&r, "id");
    C.detail[0] = true;
    C.edit_for.clear();
}

inline void draw_builder(App &a)
{
    BuilderUi &C = g_bd;
    const bool IP = a.tab, PH = a.ph;
    if (a.strip) {                      // (the strip's own layout asked for)
        a.tight_req = true;
        a.tight_card = a.card;
    }
    const float X0 = PH ? 14 : IP ? 20 : 34, X1 = IP ? (PH ? card_x1(a) : 1113) : 1886, Y0 = PH ? 160 : IP ? 266 : 394, Y1 = card_y1(a),
                HY = PH ? 120 : IP ? 224 : 356;
    const float BH = IP ? 44 : 46, BS = IP ? 21 : 14;
    const float TX = C.naming.empty() ? heading(a, X0, HY, T("ORGAN BUILDER"), "builder") : X0 + 200;   // (a name's page covers it)
    const bool on = flag(&C.d, "on");
    if (ImGui::GetTime() > C.msg_until)
        C.msg.clear();
    if (C.page < 0 || C.page > 3)
        C.page = 0;

    // THE JOB: polled while it runs, and until the part plays what it built
    const bool busy = flag(&C.d, "busy"), playing = flag(&C.d, "playing");
    static double next_poll = 0;
    if (on && (busy || (!playing && ImGui::GetTime() < C.wait_until))) {
        if (ImGui::GetTime() > next_poll) {
            bd_take(call(a, "{\"call\":\"draft\"}"));
            next_poll = ImGui::GetTime() + 0.25;
        }
        a.animate = true;
    }
    if (C.was_busy && !flag(&C.d, "busy")) {
        if (!str(&C.d, "error").empty())
            bd_say(str(&C.d, "error"));
        else
            bd_say(TF("Voiced in {0} s.", {fmt("%.1f", num(&C.d, "seconds"))}));
        C.wait_until = ImGui::GetTime() + 30;
    }
    C.was_busy = flag(&C.d, "busy");

    // THE HEADING's WORDS: the organ open (its bank: saved as it goes), or the part's built-in one; a message
    {
        std::string s;
        if (on)
            s = str(&C.d, "name") + "  019." + std::to_string((int)num(&C.d, "bank", 100));
        else if (const J *p = part(a, a.row))
            s = PH ? TF("{0}: built in", {str(p, "name")}) : TF("{0}: built in, not changed -- NEW ORGAN builds one of yours", {str(p, "name")});
        if (!C.msg.empty())
            s = C.msg;
        if (!C.naming.empty())
            ;                                   // (the name's own page covers the card)
        else if (!PH)
            text(a, a.font, 14, TX, HY + 1, C.msg.empty() ? SILK_DIM : OWN, fit(a, a.font, 14, s, X1 - TX - 8));
        else if (a.tight && C.page != 3) {      // (the strip's: the organ's keys on its ORGAN page; the words in the head)
            const float mx = std::min(TX + 6, card_x1(a) - 190) + 198, mw = X1 - 90 - mx - (flag(&C.d, "busy") ? 156 : 0);
            const auto ls = wrap_max(a, a.font, 14, s, std::max(40.0f, mw), 2);
            for (size_t i = 0; i < ls.size(); i++)
                text(a, a.font, 14, mx, 116 + i * (a.lh(14) + 2), C.msg.empty() ? SILK_DIM : OWN, ls[i]);
        } else {                                // (the phone's heading row holds its page keys: the words under the organ's keys)
            const auto ls = wrap_max(a, a.font, 14, s, X1 - X0, 1);
            text(a, a.font, 14, X0 + 4, Y0 + BH + 6, C.msg.empty() ? SILK_DIM : OWN, ls.empty() ? std::string() : ls[0]);
        }
        if (!C.msg.empty())
            a.animate = true;
    }

    // A NAME, typed on the screen's own keys
    if (!C.naming.empty()) {
        const float W = IP ? (PH ? 700 : 760) : 900, x = ((IP ? (PH ? 832 : 1133) : 1920) - W) / 2, NTOP = PH ? 106 : Y0;
        look::module(a, x - 20, NTOP, W + 40, Y1 - NTOP, 10);
        const float NY = PH ? NTOP + 26 : Y0 + (IP ? 30 : 44), NH = PH ? 40 : IP ? 48 : 56, NW = PH ? W - 112 : W;
        text(a, a.bold, 14, x, PH ? NTOP + 6 : Y0 + (IP ? 10 : 16), SILK,
             C.naming == "organ" || C.naming == "organ_stop" || C.naming == "organ_div" ? T("THE NEW ORGAN's NAME") : C.naming == "save" ? T("THE ORGAN's NAME")
             : C.naming == "pipe" ? T("THE PIPE's NAME") : C.naming == "rank" ? T("THE RANK's NAME")
             : C.naming == "division" ? T("THE DIVISION's NAME") : T("THE STOP's NAME"));
        look::lcd_window(a, x, NY, NW, NH, true);
        look::lcd_text(a, PH ? 21 : 28, x + 14, NY + (NH - a.lh(PH ? 21 : 28)) / 2, LCD, C.name + "_");
        look::glass(a, x, NY, NW, NH);
        ImGuiIO &io = ImGui::GetIO();
        for (int i = 0; i < io.InputQueueCharacters.Size; i++) {
            const ImWchar c = io.InputQueueCharacters[i];
            if (c >= 32 && c < 127 && C.name.size() < 40)
                C.name += (char)c;
        }
        if (ImGui::IsKeyPressed(ImGuiKey_Backspace) && !C.name.empty())
            C.name.pop_back();
        bool done = ImGui::IsKeyPressed(ImGuiKey_Enter);
        if (ImGui::IsKeyPressed(ImGuiKey_Escape)) {
            C.naming.clear();
            return;
        }
        done = osk(a, C.name, x, NY + NH + (PH ? 8 : IP ? 20 : 30), W, true, T("DONE")) || done;
        if (button(a, "bdnmcancel", PH ? x + W - 104 : x, PH ? NY : Y1 - (IP ? 50 : 64), PH ? 104 : 200, PH ? NH : IP ? 44 : 46, T("CANCEL"),
                   false, true, BS)) {
            C.naming.clear();
            return;
        }
        std::string nm = C.name;
        while (!nm.empty() && nm.back() == ' ')
            nm.pop_back();
        while (!nm.empty() && nm[0] == ' ')
            nm.erase(0, 1);
        if ((!PH && button(a, "bdnmok", x + W - 200, Y1 - (IP ? 50 : 64), 200, IP ? 44 : 46, T("DONE"), !nm.empty(), !nm.empty(), BS)) ||
            (done && !nm.empty())) {
            const std::string what = C.naming;
            C.naming.clear();
            J r;
            if (what == "pipe" || what == "rank" || what == "division") {
                r = what == "division" ? call(a, "{\"call\":\"division_set\",\"id\":" + jstr(C.name_for) + ",\"changes\":{\"name\":" + jstr(nm) + "}}")
                                       : call(a, "{\"call\":\"layer_name\",\"id\":" + jstr(C.name_for) + ",\"name\":" + jstr(nm) + "}");
                if (!r.get("error"))
                    bd_say(TF("Saved as {0}.", {nm}));
                bd_layers(a);
                C.edit_for.clear();
                if (!r.get("draft"))
                    r = J();
            } else if (what == "organ_div") {
                r = call(a, "{\"call\":\"organ_new\",\"name\":" + jstr(nm) + ",\"row\":" + std::to_string(a.row) + "}");
                if (!r.get("error")) {
                    bd_take(r);
                    r = call(a, "{\"call\":\"organ_division\",\"add\":" + jstr(C.pend_div) + "}");
                    if (!r.get("error"))
                        bd_say(TF("{0} is in the user bank at 019.{1}: on RANKS, ADD TO ORGAN puts stops on it.",
                                  {nm, std::to_string((int)num(&C.d, "bank", 100))}));
                }
            } else if (what == "organ_stop") {
                r = call(a, "{\"call\":\"organ_new\",\"name\":" + jstr(nm) + ",\"row\":" + std::to_string(a.row) + "}");
                if (!r.get("error")) {
                    bd_take(r);
                    bd_place(a, C.pend_rank, C.pend_div);
                    return;
                }
            } else if (what == "organ") {
                r = call(a, "{\"call\":\"organ_new\",\"name\":" + jstr(nm) + ",\"row\":" + std::to_string(a.row) + "}");
                if (!r.get("error")) {
                    bd_say(TF("{0} is in the user bank at 019.{1}: add a division, then stops.",
                              {nm, std::to_string((int)num(r.get("draft"), "bank", 100))}));
                    C.page = 2;
                    C.detail[2] = false;
                }
            } else if (what == "save") {
                r = call(a, "{\"call\":\"draft_save\",\"name\":" + jstr(nm) + "}");
                if (!r.get("error"))
                    bd_say(TF("Saved as {0}.", {nm}));
                r = call(a, "{\"call\":\"draft\"}");
                bd_layers(a);
            } else
                r = call(a, "{\"call\":\"stop_label\",\"stop\":" + jstr(C.sel[3]) + ",\"label\":" + jstr(nm) + "}");
            if (r.get("error"))
                bd_say(str(&r, "error"));
            bd_take(r);
        }
        return;
    }

    // THE ORGAN's KEYS: NEW ORGAN; its own -- save, revert, delete (two presses); APPLY at the right
    {
        const float kw = IP ? (PH ? 150 : 170) : 220;
        const bool keys = !a.tight || C.page == 3;      // (the strip's other pages: UNDO alone, in the head)
        if (a.tight && C.menu_was)      // (the pages' menu lies over this line: its keys not under it)
            goto keys_done;
        float x = X0;
        if (keys && button(a, "bdnew", x, Y0, kw, BH, T("NEW ORGAN\xe2\x80\xa6"), false, !busy, BS)) {
            C.naming = "organ";
            C.name = T("My organ");
        }
        x += kw + 6;
        // (every change is saved as it is made: RENAME, UNDO -- the last change, of the organ or of a
        //  pipe, rank or division of yours -- and DELETE)
        const float sw = IP ? (PH ? 100 : 140) : 180;
        if (on && keys) {
            const std::string rn = T("RENAME\xe2\x80\xa6");
            const float rs = text_w(a, a.bold, BS, rn) <= sw - 10 ? BS : 14.0f;   // (a long word a size smaller)
            if (button(a, "bdsave", x, Y0, sw, BH, fit(a, a.bold, rs, rn, sw - 10), false, !busy, rs)) {
                C.naming = "save";
                C.name = str(&C.d, "name");
            }
            x += sw + 6;
        }
        if (button(a, "bdundo", keys ? x : X1 - 84, keys ? Y0 : 112, keys ? sw : 84, keys ? BH : 40, T("UNDO"), false,
                   flag(&C.d, "can_undo") && !busy, keys ? BS : 14)) {
            J r = call(a, "{\"call\":\"undo\"}");
            bd_say(r.get("error") ? str(&r, "error") : std::string(T("The last change taken back.")));
            bd_take(r);
            bd_take(call(a, "{\"call\":\"draft\"}"));
            bd_layers(a);
            C.edit_for.clear();
            C.wait_until = ImGui::GetTime() + 30;
        }
        x += sw + 6;
        if (on && keys) {
            const bool armed = ImGui::GetTime() < C.del_armed;
            if (armed)
                a.animate = true;
            if (button(a, "bddelete", x, Y0, sw, BH, armed ? T("AGAIN") : T("DELETE"), armed && std::fmod(ImGui::GetTime(), 0.8) < 0.4,
                       !busy && !str(&C.d, "id").empty(), BS)) {
                if (armed) {
                    C.del_armed = 0;
                    J r = call(a, "{\"call\":\"organ_delete\",\"id\":" + jstr(str(&C.d, "id")) + "}");
                    bd_say(r.get("error") ? str(&r, "error") : std::string(T("Deleted: the part plays it until another is chosen.")));
                    call(a, "{\"call\":\"draft_close\"}");
                    bd_take(call(a, "{\"call\":\"draft\"}"));
                    bd_layers(a);
                } else
                    C.del_armed = ImGui::GetTime() + 3;
            }
        }
        // A KNOB LET GO: one of yours keeps the change at once (written, its stops in the open organ
        // voiced again, queued behind any voicing) -- no APPLY to forget; the progress at the right
        const bool mine = flag(bd_find(C.page == 0 ? "pipes" : C.page == 1 ? "ranks" : "divisions", C.edit_for), "mine");
        const bool dirty = C.page < 3 && mine && !C.edit_for.empty() && (sess::dump(C.edit) != sess::dump(C.base) || C.lvl != 0 || C.tilt != 0);
        if (dirty && !ImGui::IsMouseDown(0) && !ImGui::IsAnyItemActive())
            bd_apply(a);
        const float vw = IP ? (PH ? 190 : 260) : 360, vx = X1 - vw;
        std::string vl;
        if (busy)
            vl = TF("VOICING {0}%", {std::to_string((int)std::lround(100 * num(&C.d, "progress")))});
        else if (on && !playing && ImGui::GetTime() < C.wait_until)
            vl = T("BUILDING\xe2\x80\xa6");
        if (!vl.empty() && !keys)
            button(a, "bdapply", X1 - 240, 112, 150, 40, vl, true, false, 14);
        else if (!vl.empty() && x + 6 <= vx)
            button(a, "bdapply", vx, Y0, vw, BH, vl, true, false, BS);
    }
keys_done:

    // THE PAGES
    static const char *PG[4] = {N_("PIPES"), N_("RANKS"), N_("DIVISIONS"), N_("ORGAN")};
    float BY = Y0 + BH + 10;
    if (PH) {
        BY += a.lh(14) + 4;                     // (its message line)
        const int h = phone_pages(a, "bdpage", TX, {T(PG[0]), T(PG[1]), T(PG[2]), T(PG[3])}, C.page);
        if (h >= 0 && h != C.page) {
            C.page = h;
            C.finding = 0;
            C.edit_for.clear();
        } else if (h == C.page)
            C.detail[C.page] = false;      // (its key again: back to the list)
        C.menu_was = a.page_menu;
        if (a.page_menu)
            return;
        if (a.tight && C.page != 3)
            BY = Y0;
    } else {
        const float pw = IP ? 170 : 220;
        if (a.script_page >= 0 && a.script_page < 4) {     // (a test's "page N", as on the phone)
            C.page = a.script_page;
            a.script_page = -1;
            C.finding = 0;
            C.edit_for.clear();
        }
        for (int pg = 0; pg < 4; pg++)
            if (button(a, ("bdpage" + std::to_string(pg)).c_str(), X0 + pg * (pw + 6), BY, pw, BH, T(PG[pg]), C.page == pg, true, BS)) {
                C.page = pg;
                C.finding = 0;
                C.edit_for.clear();
            }
        BY += BH + 10;
    }
    const float LW = PH ? X1 - X0 : IP ? 400 : 620;
    const bool show_list = !PH || !C.detail[C.page], show_detail = !PH || C.detail[C.page];
    const float RX = PH ? X0 : X0 + LW + 10, RW = X1 - RX;
    const float rh = IP ? 40 : 46;

    // ---- THE LIST (left; the phone's whole body until one is chosen) ----
    auto row_text = [&](float ry, float w, bool lit, const std::string &name, const std::string &tag, bool dim) {
        look::latch(a, X0 + 8, ry + 2, w - 16, rh - 4, lit);
        const float tw = text_w(a, a.font, 14, tag);
        const float room = w - tw - 56, fs = text_w(a, a.font, 21, name) <= room ? 21 : 14;   // (a long name a size smaller)
        text(a, a.font, fs, X0 + 20, ry + (rh - a.lh(fs)) / 2, dim ? SILK_DIM : LCD, fit(a, a.font, fs, name, room));
        text(a, a.font, 14, X0 + w - 20 - tw, ry + (rh - a.lh(14)) / 2, SILK_DIM, tag);
    };
    auto choose = [&](const std::string &id) {
        C.sel[C.page] = id;
        C.detail[C.page] = true;
        C.edit_for.clear();
    };
    if (show_list) {
        const float LY0 = BY;
        look::tray(a, X0, LY0, LW, Y1 - LY0, 9);
        float ly = LY0 + 8;
        if (C.page <= 1) {
            // TYPE and LENGTH: the list only those; NEW PIPE at that length (the PIPES page's)
            const float fh = IP ? 44 : 40, fw = (LW - 16 - 12) / 3;
            const std::string tl = C.f_type < 0 ? T("ANY TYPE") : T(PIPE_TYPE[C.f_type].name);
            const std::string ll = C.f_len < 0 ? T("ANY LENGTH") : std::string(LENGTH[C.f_len].name) + "\xe2\x80\xb2";
            auto fsz = [&](const std::string &w) { return text_w(a, a.bold, BS, w) <= fw - 10 ? BS : 14.0f; };   // (a long word a size smaller)
            if (button(a, "bdftype", X0 + 8, ly, fw, fh, fit(a, a.bold, fsz(tl), tl, fw - 10), C.finding == 1 || C.f_type >= 0, true, fsz(tl)))
                C.finding = C.finding == 1 ? 0 : 1;
            if (button(a, "bdflen", X0 + 14 + fw, ly, fw, fh, fit(a, a.bold, fsz(ll), ll, fw - 10), C.finding == 2 || C.f_len >= 0, true, fsz(ll)))
                C.finding = C.finding == 2 ? 0 : 2;
            if (C.page == 0) {
                // (from the pipe chosen, else the type's base pipe -- at the length chosen: asked here only)
                const J *sp = bd_find("pipes", C.sel[0]);
                const bool from_sel = sp && (C.f_type < 0 || str(sp, "type") == PIPE_TYPE[C.f_type].id);
                const bool can = C.f_len >= 0 && (from_sel || C.f_type >= 0);
                if (button(a, "bdnewpipe", X0 + 20 + 2 * fw, ly, fw, fh, fit(a, a.bold, fsz(T("NEW PIPE")), T("NEW PIPE"), fw - 10), false, can, fsz(T("NEW PIPE"))))
                    bd_new_pipe(a);
            }
            ly += fh + 8;
            if (C.finding) {                    // (the choices, in place of the list: a tap chooses and shuts them)
                float y = ly + 4;
                std::vector<std::string> words{C.finding == 1 ? T("ANY TYPE") : T("ANY LENGTH")};
                std::vector<bool> lit{(C.finding == 1 ? C.f_type : C.f_len) < 0};
                const int n = C.finding == 1 ? N_PIPE_TYPE : N_LENGTH;
                for (int i = 0; i < n; i++) {
                    words.push_back(C.finding == 1 ? T(PIPE_TYPE[i].name) : std::string(LENGTH[i].name) + "\xe2\x80\xb2");
                    lit.push_back(i == (C.finding == 1 ? C.f_type : C.f_len));
                }
                int h = -1;
                const float ch = IP ? 44 : 34;
                float cx = X0 + 12;
                for (size_t i = 0; i < words.size(); i++) {
                    const float cw = std::max(IP ? 60.0f : 44.0f, text_w(a, a.font, BS, words[i]) + 22);
                    if (cx > X0 + 12 && cx + cw > X0 + LW - 12) {
                        cx = X0 + 12;
                        y += ch + 6;
                    }
                    if (button(a, ((C.finding == 1 ? "bdft" : "bdfl") + std::to_string(i)).c_str(), cx, y, cw, ch, words[i], lit[i], true, BS))
                        h = (int)i;
                    cx += cw + 6;
                }
                if (h >= 0) {
                    (C.finding == 1 ? C.f_type : C.f_len) = h - 1;
                    C.finding = 0;
                    C.scroll[C.page] = 0;
                }
            } else {
                // every pipe (or rank) of that type and length: the built-in organs' and yours, yours first;
                // then (a length chosen, on PIPES) the type's other lengths -- any pipe can start NEW PIPE
                const J *lst = bd_list(C.page == 0 ? "pipes" : "ranks");
                std::vector<const J *> shown, others;
                if (lst && lst->is(J::ARR))
                    for (int pass = 0; pass < 2; pass++)
                        for (const J &x : lst->a) {
                            if (flag(&x, "mine") != (pass == 0))
                                continue;
                            if (C.f_type >= 0 && str(&x, "type") != PIPE_TYPE[C.f_type].id)
                                continue;
                            if (C.f_len >= 0 && std::fabs(num(&x, "length", 0) / LENGTH[C.f_len].ratio - 1) > 1e-3) {
                                if (C.page == 0)
                                    others.push_back(&x);
                                continue;
                            }
                            shown.push_back(&x);
                        }
                const int n_exact = (int)shown.size();
                if (!others.empty()) {
                    shown.push_back(nullptr);           // (the heading's row)
                    shown.insert(shown.end(), others.begin(), others.end());
                }
                float top = ly;
                if (n_exact == 0) {
                    const std::string why = C.page == 0 ? (C.f_type >= 0 && C.f_len >= 0 ? T("None of that type and length: NEW PIPE builds one from the type's base pipe, or from a pipe chosen below.")
                                                                                         : T("None of that type and length."))
                                                        : T("No rank of that type and length: on PIPES, choose one and press NEW RANK.");
                    float y = ly + 6;
                    for (const auto &l : wrap_max(a, a.font, 14, why, LW - 32, 3)) {
                        text(a, a.font, 14, X0 + 16, y, SILK_DIM, l);
                        y += a.lh(14) + 3;
                    }
                    top = y + 6;
                }
                const int tap = scroll_list(a, C.page == 0 ? "bdpipes" : "bdranks", X0 + 8, top, LW - 16, Y1 - top - 8, (int)shown.size(), rh,
                                            C.scroll[C.page], [&](int j, float ry) {
                                                if (!shown[(size_t)j]) {
                                                    text(a, a.bold, 14, X0 + 16, ry + (rh - a.lh(14)) / 2, SILK,
                                                         fit(a, a.bold, 14, T("OTHER LENGTHS: ANY CAN START NEW PIPE"), LW - 40));
                                                    return;
                                                }
                                                const J &x = *shown[(size_t)j];
                                                row_text(ry, LW - 8, str(&x, "id") == C.sel[C.page], str(&x, "name"),
                                                         bd_len(num(&x, "length", 1)) + "  " + bd_src(x), false);
                                            });
                if (tap >= 0 && shown[(size_t)tap])
                    choose(str(shown[(size_t)tap], "id"));
            }
        } else if (C.page == 2) {
            // NEW DIVISION over the list (as NEW PIPE): one of yours from the division chosen, else
            // from the church organ's Hauptwerk -- its name asked; then the list in groups: the
            // organ's (none yet, said), yours, each built-in organ's
            {
                const float fh = IP ? 44 : 40, fw = (LW - 16 - 6) / 2;
                const J *sd = bd_find("divisions", C.sel[2]);
                const std::string nd = T("NEW DIVISION");
                const float fs = text_w(a, a.bold, BS, nd) <= fw - 10 ? BS : 14.0f;
                if (button(a, "bdnewdv0", X0 + 8, ly, fw, fh, fit(a, a.bold, fs, nd, fw - 10), false, true, fs)) {
                    const std::string from = sd ? C.sel[2] : std::string("audsley:div0");
                    J r = call(a, "{\"call\":\"division_new\",\"from\":" + jstr(from) + "}");
                    if (r.get("error"))
                        bd_say(str(&r, "error"));
                    else {
                        bd_layers(a);
                        choose(str(&r, "id"));
                        C.add_div = str(&r, "id");
                        const J *nr = bd_find("divisions", str(&r, "id"));
                        bd_say(on ? T("A division of yours made: ADD TO ORGAN puts it on your organ.")
                                  : T("A division of yours made: its wind, keyboard and box are yours to set."));
                        bd_name_it("division", str(&r, "id"), sd ? (nr ? str(nr, "name") : std::string()) : T("My division"));
                        return;
                    }
                }
                ly += fh + 8;
            }
            const J *dl = bd_list("divisions");
            struct Row {
                std::string id, head;           // (no id: a group's heading)
                bool in = false;
            };
            std::vector<Row> shown;
            std::set<std::string> in;
            if (on) {
                shown.push_back({"", T("ON THIS ORGAN"), false});
                if (const J *dv = C.d.get("divisions"); dv && dv->is(J::ARR))
                    for (const J &x : dv->a) {
                        shown.push_back({str(&x, "id"), "", true});
                        in.insert(str(&x, "id"));
                    }
                if (in.empty())
                    shown.push_back({"", T("None yet: choose one below, and ADD TO ORGAN."), false});
            }
            auto group = [&](const std::string &head, const std::function<bool(const J &)> &want) {
                std::vector<Row> g;
                if (dl && dl->is(J::ARR))
                    for (const J &x : dl->a)
                        if (want(x) && !in.count(str(&x, "id")))
                            g.push_back({str(&x, "id"), "", false});
                if (g.empty())
                    return;
                shown.push_back({"", head, false});
                shown.insert(shown.end(), g.begin(), g.end());
            };
            group(T("YOURS"), [&](const J &x) { return flag(&x, "mine"); });
            group(T("AUDSLEY'S ORGAN"), [&](const J &x) { return str(&x, "source") == "audsley"; });
            group(T("THE FRENCH ORGAN"), [&](const J &x) { return str(&x, "source") == "french"; });
            group(T("THE GERMAN ORGAN"), [&](const J &x) { return str(&x, "source") == "german"; });
            const int tap = scroll_list(a, "bddivs", X0 + 8, ly, LW - 16, Y1 - ly - 8, (int)shown.size(), rh, C.scroll[2], [&](int j, float ry) {
                const Row &w = shown[(size_t)j];
                if (w.id.empty()) {
                    const bool note = !w.in && w.head.size() > 40;       // (the organ's none yet: said, not a heading)
                    const auto &f = note ? a.font : a.bold;
                    text(a, f, 14, X0 + 16, ry + (rh - a.lh(14)) / 2, note ? SILK_DIM : SILK, fit(a, f, 14, w.head, LW - 40));
                    return;
                }
                const J *x = bd_find("divisions", w.id);
                if (!x)
                    return;
                row_text(ry, LW - 8, w.id == C.sel[2], str(x, "name"), w.in ? std::string(T("in the organ")) : bd_src(*x), !w.in && on);
            });
            if (tap >= 0 && !shown[(size_t)tap].id.empty())
                choose(shown[(size_t)tap].id);
        } else {
            // THE ORGAN's STOPS, by division
            std::vector<std::pair<int, int>> rows;     // (division, stop index -1 its heading)
            const J *st = C.d.get("stops");
            const J *dv = C.d.get("divisions");
            const int nd = dv && dv->is(J::ARR) ? (int)dv->a.size() : 0;
            for (int d = 0; on && d < nd; d++) {
                rows.push_back({d, -1});
                if (st && st->is(J::ARR))
                    for (size_t i = 0; i < st->a.size(); i++)
                        if ((int)num(&st->a[i], "division", -1) == d && !str(&st->a[i], "rank").empty())
                            rows.push_back({d, (int)i});
            }
            if (!on || nd == 0) {
                float y = ly + 8;
                for (const auto &l : wrap(a, a.font, 14, on ? T("No divisions yet: on DIVISIONS, add one.") :
                                                      T("A built-in organ is not changed. NEW ORGAN makes one of yours: then add divisions, and ranks to them."), LW - 32)) {
                    text(a, a.font, 14, X0 + 16, y, SILK_DIM, l);
                    y += a.lh(14) + 3;
                }
            }
            const int tap = scroll_list(a, "bdorg", X0 + 8, ly, LW - 16, Y1 - ly - 8, (int)rows.size(), rh, C.scroll[3], [&](int j, float ry) {
                const auto &rw = rows[(size_t)j];
                if (rw.second < 0) {
                    text(a, a.bold, 14, X0 + 16, ry + (rh - a.lh(14)) / 2, SILK, str(&dv->a[(size_t)rw.first], "name"));
                    return;
                }
                const J &s = st->a[(size_t)rw.second];
                const std::string lb = str(&s, "label").empty() ? str(&s, "name") : str(&s, "label");
                row_text(ry, LW - 8, str(&s, "name") == C.sel[3], lb, s.get("length") ? bd_len(num(&s, "length", 1)) : "", false);
            });
            if (tap >= 0 && rows[(size_t)tap].second >= 0)
                choose(str(&st->a[(size_t)rows[(size_t)tap].second], "name"));
        }
        if (PH)
            return;
    }
    if (!show_detail)
        return;

    // ---- THE CHOSEN ONE (right; the phone's body: BACK, its keys beside it, its name under them) ----
    look::tray(a, RX, BY, RW, Y1 - BY, 9);
    const float rowY = BY + (PH ? 8 : 10), KH = PH ? 40 : BH;
    // (a choice key's menu: over the whole page, CANCEL first; a tap chooses and shuts it)
    if (!C.pick_id.empty() && (C.pick_page != C.page || C.pick_sel != C.sel[C.page]))
        C.pick_id.clear();
    if (!C.pick_id.empty()) {
        text(a, a.bold, 14, RX + 12, rowY, SILK, fit(a, a.bold, 14, C.pick_label, RW - 24));
        const int n = (int)C.pick_names.size() + 1;
        const int gc = std::min(n, PH || IP ? 5 : 4);
        const float cw2 = (RW - 24 - (gc - 1) * 8) / gc, ch = PH ? 40 : IP ? 48 : 56, gy = rowY + a.lh(14) + 10;
        for (int i = 0; i < n; i++) {
            const float cx = RX + 12 + (i % gc) * (cw2 + 8), cy = gy + (i / gc) * (ch + 8);
            const std::string w = i == 0 ? T("CANCEL") : C.pick_names[(size_t)i - 1];
            if (button(a, (C.pick_id + ":" + std::to_string(i)).c_str(), cx, cy, cw2, ch, fit(a, a.bold, BS, w, cw2 - 12), i - 1 == C.pick_now, true, BS)) {
                if (i > 0) {
                    C.pick_done_for = C.pick_id;
                    C.pick_done = i - 1;
                }
                C.pick_id.clear();
            }
        }
        return;
    }
    const float kbw = PH ? (C.page == 3 ? 128 : 150) : IP ? 180 : 240;
    if (C.page != 1)
        C.div_open = false;
    const bool choosing = PH && C.page == 1 && C.div_open;    // (the phone's division choices over its keys)
    if (PH && !choosing && button(a, "bdback", RX + 8, rowY, 110, KH, T("BACK"), false, true, BS)) {
        C.detail[C.page] = false;
        return;
    }
    float y = PH ? rowY + KH + 8 : rowY;        // (the words' line)
    const std::string id = C.sel[C.page];
    auto say_lines = [&](const std::string &t) {
        for (const auto &l : PH ? wrap_max(a, a.font, 14, t, RW - 24, 3) : wrap(a, a.font, 14, t, RW - 24)) {
            text(a, a.font, 14, RX + 12, y, SILK_DIM, l);
            y += a.lh(14) + 3;
        }
    };
    // (its name and what it is: two lines; the phone's one, under its keys)
    auto title = [&](const std::string &nm, const std::string &info) {
        if (PH) {
            const float nw = std::min(text_w(a, a.font, 21, nm), (RW - 24) * 0.5f);
            text(a, a.font, 21, RX + 12, y - 2, LCD, fit(a, a.font, 21, nm, nw + 1));
            text(a, a.font, 14, RX + 24 + nw, y + 2, SILK_DIM, fit(a, a.font, 14, info, RW - 36 - nw));
            y += a.lh(21) + 4;
        } else {
            text(a, a.font, 21, RX + 12, y, LCD, fit(a, a.font, 21, nm, RW - 24));
            y += a.lh(21) + 6;
            text(a, a.font, 14, RX + 12, y, SILK_DIM, fit(a, a.font, 14, info, RW - 24));
            y += a.lh(14) + 10;
        }
    };
    // (its keys: from beside BACK on the phone, else under the words; on to the next row where full)
    // (sx_: a key's x -- slot() run before ky is read, as an argument's order is not fixed;
    //  lab_gap: a key's label under it, the next row below that)
    float kx = 0, ky = 0, lab_gap = 0, sx_ = 0;
    auto keys_from = [&]() {
        kx = PH ? RX + 124 : RX + 12;
        ky = PH ? rowY : y;
    };
    auto slot = [&](float w) {
        if (kx + w > RX + RW - 8) {
            kx = RX + 12;
            ky += KH + 8 + lab_gap;
        }
        const float x = kx;
        kx += w + 6;
        return x;
    };
    auto keys_done = [&](float extra) { y = PH ? std::max(y, ky + KH + 8) : ky + KH + extra; };
    if (C.page == 3) {                          // A STOP OF THE ORGAN
        const J *st = C.d.get("stops");
        const J *s = nullptr;
        if (st && st->is(J::ARR))
            for (const J &x : st->a)
                if (str(&x, "name") == id)
                    s = &x;
        std::string lb, dn;
        if (!s) {
            say_lines(on ? T("Choose a stop. A new stop is pushed in: SOLO draws it alone.") : T("No organ of yours open."));
            y += 10;
        } else {
            lb = str(s, "label").empty() ? str(s, "name") : str(s, "label");
            if (const J *dv = C.d.get("divisions"); dv && dv->is(J::ARR) && num(s, "division", -1) >= 0 && num(s, "division", -1) < dv->a.size())
                dn = str(&dv->a[(size_t)num(s, "division", 0)], "name");
            title(lb, bd_type(str(s, "type")) + " " + bd_len(num(s, "length", 1)) + " \xc2\xb7 " + str(s, "rank_name") + " \xc2\xb7 " + dn);
        }
        keys_from();
        if (s) {
            if ((sx_ = slot(kbw), true) && button(a, "bdsolo", sx_, ky, kbw, KH, T("SOLO"), false, true, BS)) {
                J r = call(a, "{\"call\":\"stop_solo\",\"row\":" + std::to_string(a.row) + ",\"stop\":" + jstr(id) + "}");
                bd_say(r.get("error") ? str(&r, "error") : TF("{0} drawn alone.", {lb}));
            }
            if ((sx_ = slot(kbw), true) && button(a, "bdlabel", sx_, ky, kbw, KH, T("RENAME\xe2\x80\xa6"), false, !busy, BS)) {
                C.naming = "label";
                C.name = lb;
            }
            if ((sx_ = slot(kbw), true) && button(a, "bdremove", sx_, ky, kbw, KH, T("REMOVE"), false, !busy, BS)) {
                J r = call(a, "{\"call\":\"stop_remove\",\"stop\":" + jstr(id) + "}");
                bd_say(r.get("error") ? str(&r, "error") : TF("{0} removed: UNDO puts it back.", {lb}));
                bd_take(r);
                C.sel[3].clear();
                C.detail[3] = false;
                C.wait_until = ImGui::GetTime() + 30;
                return;
            }
            // ITS DIVISION's: every stop out
            if (!PH) {
                kx = RX + 12;
                ky += KH + 16;
            }
            if ((sx_ = slot(kbw), true) && button(a, "bdclear", sx_, ky, kbw, KH, fit(a, a.bold, BS, TF("CLEAR {0}", {dn}), kbw - 10), false, !busy, BS)) {
                J r = call(a, "{\"call\":\"stops_clear\",\"division\":" + std::to_string((int)num(s, "division", 0)) + "}");
                bd_say(r.get("error") ? str(&r, "error") : TF("Every stop of the {0} out: UNDO puts them back.", {dn}));
                bd_take(r);
                C.sel[3].clear();
                C.detail[3] = false;
                C.wait_until = ImGui::GetTime() + 30;
                return;
            }
        }
        if (on) {
            if (!PH && s) {
                kx = RX + 12;
                ky += KH + 16;
            }
            keys_done(12);
            const int room = (int)num(&C.d, "room", 0);
            text(a, a.font, 14, RX + 12, y, SILK_DIM, room == 1 ? T("Room for 1 more stop.") : TF("Room for {0} more stops.", {std::to_string(room)}));
        }
        return;
    }
    const J *rec = bd_find(C.page == 0 ? "pipes" : C.page == 1 ? "ranks" : "divisions", id);
    if (!rec) {
        say_lines(C.page == 0 ? T("Choose a pipe, or a type and a length: NEW PIPE makes one of yours.")
                  : C.page == 1 ? T("Choose a rank: ADD TO ORGAN places it on a division of your organ.")
                                : T("Choose a division: ADD TO ORGAN gives your organ that chest (its keyboard, wind and box)."));
        return;
    }
    bd_pick(a, id);
    const bool mine = flag(rec, "mine");
    {
        std::string info;
        if (C.page <= 1)
            info = bd_type(str(rec, "type")) + " " + bd_len(num(rec, "length", 1)) + " \xc2\xb7 " + bd_src(*rec);
        else
            info = bd_src(*rec) + " \xc2\xb7 " + fmt("%.0f mm", num(rec, "pressure", 0) / 9.80665) + " " + T("wind");
        if (C.page == 1)
            if (const J *og = rec->get("organs"); og && og->is(J::ARR) && !og->a.empty())
                info += " \xc2\xb7 " + TF("in {0}", {og->a[0].is(J::STR) ? og->a[0].s : std::string()});
        if (!choosing)
            title(str(rec, "name"), info);
    }

    // ITS KEYS: a pipe's NEW RANK; a rank's ADD TO ORGAN (on a division); a division's ADD / REMOVE / NEW; DELETE
    keys_from();
    bool labelled = false;
    if (C.page == 2 && !id.empty())             // (a division looked at: ADD TO ORGAN's on RANKS)
        C.add_div = id;
    if (!choosing) {
        if (C.page == 0 && C.f_len >= 0 && std::fabs(num(rec, "length", 1) / LENGTH[C.f_len].ratio - 1) > 1e-3) {
            // (a pipe of another length: the start of one of yours at the length chosen)
            const std::string nl = TF("NEW PIPE AT {0}", {std::string(LENGTH[C.f_len].name) + "\xe2\x80\xb2"});
            const float w = std::max(kbw, text_w(a, a.bold, BS, nl) + 24);
            if ((sx_ = slot(w), true) && button(a, "bdnewpipe2", sx_, ky, w, KH, nl, true, true, BS)) {
                bd_new_pipe(a);
                return;
            }
        }
        if (C.page == 0) {
            if ((sx_ = slot(kbw), true) && button(a, "bdnewrank", sx_, ky, kbw, KH, T("NEW RANK"), false, true, BS)) {
                J r = call(a, "{\"call\":\"rank_new\",\"pipe\":" + jstr(id) + "}");
                if (r.get("error"))
                    bd_say(str(&r, "error"));
                else {
                    bd_layers(a);
                    C.page = 1;
                    choose(str(&r, "id"));
                    bd_say(T("A rank of it made: ADD TO ORGAN places it on a division."));
                    const J *nr = bd_find("ranks", str(&r, "id"));
                    bd_name_it("rank", str(&r, "id"), nr ? str(nr, "name") : std::string());
                    return;
                }
            }
        } else if (C.page == 1) {
            // (the divisions: the organ's own, yours, then the built-in organs' -- one not on the organ
            //  joins it with the stop)
            std::vector<std::string> on_ids;
            if (const J *dv = C.d.get("divisions"); on && dv && dv->is(J::ARR))
                for (const J &x2 : dv->a)
                    on_ids.push_back(str(&x2, "id"));
            auto known = [&](const std::string &d) { return !d.empty() && bd_find("divisions", d); };
            if (!known(C.add_div))
                C.add_div = !on_ids.empty() ? on_ids[0] : std::string();
            if (!known(C.add_div))
                if (const J *all = bd_list("divisions"); all && all->is(J::ARR))
                    for (const J &x2 : all->a)
                        if (C.add_div.empty() || (flag(&x2, "mine") && !flag(bd_find("divisions", C.add_div), "mine")))
                            C.add_div = str(&x2, "id");
            if (known(C.add_div)) {
                const J *cur = bd_find("divisions", C.add_div);
                const bool there = std::find(on_ids.begin(), on_ids.end(), C.add_div) != on_ids.end();
                const std::string nm = there ? str(cur, "name") : TF("{0} ({1})", {str(cur, "name"), bd_src(*cur)});
                const float dw = PH ? 170 : IP ? 200 : 300;
                const float dx = slot(dw);
                if (button(a, "bdadddiv", dx, ky, dw, KH, fit(a, a.bold, BS, nm, dw - 12) + " \xe2\x96\xbe", C.div_open, true, BS))
                    C.div_open = !C.div_open;
                if (!PH) {
                    label_c(a, a.bold, 14, dx + dw / 2, ky + KH + 4, SILK_DIM, T("Division"), dw + 30);
                    labelled = true;
                    lab_gap = a.lh(14) + 6;
                }
                const int room = on ? (int)num(&C.d, "room", 0) : 1;
                if ((sx_ = slot(kbw), true) && button(a, "bdaddstop", sx_, ky, kbw, KH, fit(a, a.bold, BS, T("ADD TO ORGAN"), kbw - 10), false, room > 0, BS)) {
                    C.div_open = false;
                    if (busy)
                        bd_say(T("Still voicing: press it again when VOICING is done."));
                    else if (!on) {             // (no organ of yours: its name first, then the stop on it)
                        C.naming = "organ_stop";
                        C.name = T("My organ");
                        C.pend_rank = id;
                        C.pend_div = C.add_div;
                        bd_say(T("An organ of yours first: its name, and the rank goes on it."));
                    } else {
                        bd_place(a, id, C.add_div);
                        return;
                    }
                }
            }
        } else {
            int at = -1;
            if (const J *dv = C.d.get("divisions"); on && dv && dv->is(J::ARR))
                for (size_t i = 0; i < dv->a.size(); i++)
                    if (str(&dv->a[i], "id") == id)
                        at = (int)i;
            if (at < 0) {
                if ((sx_ = slot(kbw), true) && button(a, "bdadddv", sx_, ky, kbw, KH, fit(a, a.bold, BS, T("ADD TO ORGAN"), kbw - 10), false, true, BS)) {
                    if (!on) {                  // (no organ of yours: its name first, then this division on it)
                        C.naming = "organ_div";
                        C.name = T("My organ");
                        C.pend_div = id;
                        bd_say(T("An organ of yours first: its name, and the division goes on it."));
                        return;
                    }
                    J r = busy ? J() : call(a, "{\"call\":\"organ_division\",\"add\":" + jstr(id) + "}");
                    bd_say(busy ? T("Still voicing: press it again when VOICING is done.") : r.get("error") ? str(&r, "error") : TF("The {0} added: on RANKS, ADD TO ORGAN puts stops on it.", {str(rec, "name")}));
                    bd_take(r);
                    C.wait_until = ImGui::GetTime() + 30;
                }
            } else {
                const bool armed = ImGui::GetTime() < C.rm_armed;
                if (armed)
                    a.animate = true;
                if ((sx_ = slot(kbw), true) && button(a, "bdrmdv", sx_, ky, kbw, KH, armed ? T("AGAIN") : T("REMOVE"), armed && std::fmod(ImGui::GetTime(), 0.8) < 0.4, !busy, BS)) {
                    if (armed) {
                        C.rm_armed = 0;
                        J r = call(a, "{\"call\":\"organ_division\",\"remove\":" + std::to_string(at) + "}");
                        bd_say(r.get("error") ? str(&r, "error") : T("Removed with its stops: UNDO puts them back."));
                        bd_take(r);
                        C.wait_until = ImGui::GetTime() + 30;
                    } else {
                        C.rm_armed = ImGui::GetTime() + 3;
                        bd_say(T("Its stops go with it: press again."));
                    }
                }
            }
            if (!mine && (sx_ = slot(kbw), true) && button(a, "bdnewdv", sx_, ky, kbw, KH, fit(a, a.bold, BS, T("NEW DIVISION"), kbw - 10), false, true, BS)) {
                J r = call(a, "{\"call\":\"division_new\",\"from\":" + jstr(id) + "}");
                if (r.get("error"))
                    bd_say(str(&r, "error"));
                else {
                    bd_layers(a);
                    choose(str(&r, "id"));
                    bd_say(T("A division of yours made: its wind, keyboard and box are yours to set."));
                    C.add_div = str(&r, "id");
                    const J *nd = bd_find("divisions", str(&r, "id"));
                    bd_name_it("division", str(&r, "id"), nd ? str(nd, "name") : std::string());
                    return;
                }
            }
        }
        if (mine && C.page < 3 && (sx_ = slot(kbw), true) && button(a, "bdrename", sx_, ky, kbw, KH, T("RENAME\xe2\x80\xa6"), false, true, BS)) {
            bd_name_it(C.page == 0 ? "pipe" : C.page == 1 ? "rank" : "division", id, str(rec, "name"));
            return;
        }
        if (mine && (sx_ = slot(kbw), true) && button(a, "bddel", sx_, ky, kbw, KH, T("DELETE"), false, true, BS)) {
            J r = call(a, "{\"call\":\"layer_delete\",\"id\":" + jstr(id) + "}");
            if (r.get("error"))
                bd_say(str(&r, "error"));
            else {
                bd_layers(a);
                C.sel[C.page].clear();
                C.detail[C.page] = false;
                C.edit_for.clear();
                return;
            }
        }
        keys_done(labelled ? a.lh(14) + 18 : 14);
    }

    // THE DIVISION's CHOICES (a rank's ADD TO ORGAN): every division as a key, in groups -- the organ's,
    // yours, each built-in organ's; the phone's over its keys row, five to a row
    if (C.page == 1 && C.div_open) {
        std::vector<std::string> on_ids;
        if (const J *dv = C.d.get("divisions"); on && dv && dv->is(J::ARR))
            for (const J &x2 : dv->a)
                on_ids.push_back(str(&x2, "id"));
        struct Cell {
            std::string id, label;              // (no id: a group's heading)
        };
        std::vector<Cell> cells;
        if (PH)
            cells.push_back({"-", T("CANCEL")});
        auto group = [&](const std::string &head, const std::function<bool(const J &)> &in) {
            std::vector<Cell> g;
            if (const J *all = bd_list("divisions"); all && all->is(J::ARR))
                for (const J &x2 : all->a)
                    if (in(x2))
                        g.push_back({str(&x2, "id"), str(&x2, "name")});
            if (g.empty())
                return;
            cells.push_back({"", head});
            cells.insert(cells.end(), g.begin(), g.end());
        };
        auto here = [&](const J &x2) { return std::find(on_ids.begin(), on_ids.end(), str(&x2, "id")) != on_ids.end(); };
        group(T("ON THIS ORGAN"), here);
        group(T("YOURS"), [&](const J &x2) { return !here(x2) && flag(&x2, "mine"); });
        group(T("AUDSLEY'S ORGAN"), [&](const J &x2) { return !here(x2) && str(&x2, "source") == "audsley"; });
        group(T("THE FRENCH ORGAN"), [&](const J &x2) { return !here(x2) && str(&x2, "source") == "french"; });
        group(T("THE GERMAN ORGAN"), [&](const J &x2) { return !here(x2) && str(&x2, "source") == "german"; });
        const int gc = PH ? 6 : IP ? 5 : 4;   // (the phone's: the groups run on, a heading a cell -- its body is short)
        const float gx = RX + 12, cw2 = (RW - 24 - (gc - 1) * 6) / gc, ch = PH ? 32 : IP ? 34 : 44;
        const float gy = PH ? rowY : y + 4;
        if (PH)                                  // (its keys row covered)
            look::tray(a, RX, BY, RW, Y1 - BY, 9);
        // (a group's heading starts a row -- unless the rows would run past the page: then they run on)
        int rows = 0, cc = 0;
        for (const Cell &c : cells) {
            if (c.id.empty() && cc) {
                cc = 0;
                rows++;
            }
            if (++cc == gc) {
                cc = 0;
                rows++;
            }
        }
        rows += cc > 0;
        const bool run_on = PH || gy + rows * (ch + 6) > Y1 - 8;
        const int run_rows = ((int)cells.size() + gc - 1) / gc;
        if (run_on && gy + run_rows * (ch + 6) > Y1 - 8) {
            // (more organs' divisions than the page holds even run on: the grid scrolls -- caps alone, no knob in it)
            const float gw = RW - 24;
            const int tap = scroll_list(a, "bddvgrid", gx, gy, gw, Y1 - 8 - gy, run_rows, ch + 6, C.div_scroll, [&](int r, float ry) {
                for (int k = 0; k < gc && r * gc + k < (int)cells.size(); k++) {
                    const Cell &c = cells[(size_t)(r * gc + k)];
                    const float cx = gx + k * (cw2 + 6);
                    if (c.id.empty()) {
                        text(a, a.bold, 14, cx + 2, ry + (ch - a.lh(14)) / 2, SILK_DIM, fit(a, a.bold, 14, c.label, cw2 - 4));
                        continue;
                    }
                    const bool lit = c.id == C.add_div;
                    audit_box(a, cx, ry, cw2, ch);
                    if (lit)
                        look::lit_cap(a, cx, ry, cw2, ch, false);
                    else
                        look::key_cap(a, cx, ry, cw2, ch, false, true);
                    text_c(a, a.bold, 14, cx + cw2 / 2, ry + (ch - a.lh(14)) / 2 - 1, lit ? IM_COL32(0x26, 0x18, 0x02, 255) : SILK,
                           fit(a, a.bold, 14, c.label, cw2 - 10));
                }
            });
            if (tap >= 0) {
                const float mx = (ImGui::GetIO().MousePos.x - a.org.x) / a.k;
                const int k = (int)std::floor((mx - gx) / (cw2 + 6));
                const int j = tap * gc + k;
                if (k >= 0 && k < gc && j < (int)cells.size() && !cells[(size_t)j].id.empty() && mx - gx - k * (cw2 + 6) <= cw2) {
                    if (cells[(size_t)j].id != "-")
                        C.add_div = cells[(size_t)j].id;
                    C.div_open = false;
                }
            }
            return;
        }
        int col = 0;
        float yy = gy;
        for (const Cell &c : cells) {
            if (c.id.empty() && col && !run_on) {
                col = 0;
                yy += ch + 6;
            }
            const float cx = gx + col * (cw2 + 6);
            if (c.id.empty())
                text(a, a.bold, 14, cx + 2, yy + (ch - a.lh(14)) / 2, SILK_DIM, fit(a, a.bold, 14, c.label, cw2 - 4));
            else if (button(a, ("bddv:" + c.id).c_str(), cx, yy, cw2, ch, fit(a, a.bold, 14, c.label, cw2 - 10), c.id == C.add_div, true, 14)) {
                if (c.id != "-")
                    C.add_div = c.id;
                C.div_open = false;
            }
            if (++col == gc) {
                col = 0;
                yy += ch + 6;
            }
        }
        return;
    }

    // ITS VALUES: knobs for yours, the values for a built-in one
    if (!mine && !PH)                           // (the phone's: the values alone -- its keys say it)
        say_lines(C.page == 0 ? T("Built in: NEW PIPE (at a length) makes one of yours from it.")
                  : C.page == 1 ? T("Built in: on PIPES, NEW RANK makes one of yours.")
                                : T("Built in: NEW DIVISION makes one of yours from it."));
    const float KY0 = y + 4;
    const int cols = PH ? 8 : 5;                // (the phone's: one row -- its body is short, and never scrolls a knob)
    const float cw = (RW - 24) / cols, ks = PH ? 44 : IP ? 64 : 84, rowh = PH ? 96 : IP ? 140 : 170;
    int cell = 0;
    auto at = [&](float &cx, float &cy) {
        cx = RX + 12 + cw * (cell % cols + 0.5f);
        cy = KY0 + ks / 2 + 4 + rowh * (cell / cols);
        cell++;
    };
    auto mm = [](double v) { return fmt(v < 0.01 ? "%.1f mm" : "%.0f mm", v * 1000); };
    auto pct = [](double v) { return fmt(v < 0.1 ? "%.1f %%" : "%.0f %%", v * 100); };
    auto times = [](double v) { return fmt("%.2f \xc3\x97", v); };
    std::vector<BdKnob> ks_;
    std::vector<std::pair<std::string, std::string>> vals;
    auto put = [&](const std::vector<BdKnob> &kk) {
        float cx, cy;
        for (const auto &k : kk) {
            if (mine) {
                at(cx, cy);
                bd_knob(a, k, cx, cy, ks, cw - 8);
            } else {
                double v = bd_get(C.edit, k.sec, k.key, k.def);
                if (k.zero_default && v <= 0)
                    v = k.def;
                vals.push_back({T(k.label), k.say(v)});
            }
        }
    };
    const std::string kind = C.page == 0 ? str(&C.edit, "kind") : str(&C.edit, "kind");
    float cx, cy;
    if (C.page == 0 && kind == "flue") {
        const double d0 = bd_get(C.base, "pipe", "d", 0.1);
        ks_ = {{"bdd", "pipe", "d", N_("Scale"), d0 / 2.5, d0 * 2.5, true, d0, 0, mm},
               {"bdmouth", "pipe", "mouth", N_("Mouth"), 0.15, 0.35, false, 0.25, 0, pct},
               {"bdcut", "pipe", "cutup", N_("Cut-up"), 0.12, 0.8, true, 0.3, 0, pct},
               {"bdflue", "pipe", "flue", N_("Windway"), 0.005, 0.04, true, 0.015, 0, pct},
               {"bdsat", "pipe", "sat", N_("Jet limit"), 0.5, 8.0, true, 3.0, 0, [](double v) { return fmt("%.1f", v); }, true}};
        if (bd_get(C.base, "pipe", "vent", 0) > 0)     // (a harmonic flute's: its hole)
            ks_.push_back({"bdvent", "pipe", "vent", N_("Vent"), 0.03, 0.3, true, 0.10, 0, pct, true});
        put(ks_);
        static const char *ENDS[4] = {"open", "stopped", "chimney", "conical"};
        const std::vector<std::string> en = {T("open"), T("stopped"), T("chimney"), T("conical")};
        auto end_ix = [&](const J &b) {
            const std::string e = bd_str(b, "pipe", "end", "open");
            for (int i = 0; i < 4; i++)
                if (e == ENDS[i])
                    return i;
            return 0;
        };
        if (mine) {
            const float bw = std::min(cw - 12, IP ? 150.0f : 170.0f), bh = PH ? 36 : 44;
            at(cx, cy);
            bd_choice(a, "bdend", cx, cy, bw, bh, T("Body"), en, end_ix(C.edit), end_ix(C.base),
                      [&](int i) { bd_set(C.edit, "pipe", "end", sess::str(ENDS[i])); });
            at(cx, cy);
            bd_choice(a, "bdwood", cx, cy, bw, bh, T("Material"), {T("metal"), T("wood")}, (int)bd_get(C.edit, "pipe", "wood", 0),
                      (int)bd_get(C.base, "pipe", "wood", 0), [&](int i) { bd_set(C.edit, "pipe", "wood", sess::boolean(i == 1)); });
            at(cx, cy);
            const int m = bd_get(C.edit, "pipe", "mouths", 1) >= 2 ? 1 : 0, m0 = bd_get(C.base, "pipe", "mouths", 1) >= 2 ? 1 : 0;
            bd_choice(a, "bdmouths", cx, cy, bw, bh, T("Mouths"), {"1", "2"}, m, m0,
                      [&](int i) { bd_set(C.edit, "pipe", "mouths", sess::integer(i + 1)); });
        } else {
            vals.push_back({T("Body"), en[(size_t)end_ix(C.edit)]});
            vals.push_back({T("Material"), bd_get(C.edit, "pipe", "wood", 0) ? T("wood") : T("metal")});
            vals.push_back({T("Mouths"), bd_get(C.edit, "pipe", "mouths", 1) >= 2 ? "2" : "1"});
        }
    } else if (C.page == 0) {                   // a reed's resonator and tongue
        const bool cyl = bd_str(C.edit, "pipe", "form", "cone") == "cylinder";
        const double top0 = bd_get(C.base, "pipe", cyl ? "a_cyl" : "a_top", 0.04), in0 = bd_get(C.base, "pipe", "a_in", 0.01);
        ks_ = {{"bdlen", "pipe", "length", N_("Resonator"), 0.1, 1.2, true, 0.5, 0, times},
               {"bdtop", "pipe", cyl ? "a_cyl" : "a_top", cyl ? N_("Bore") : N_("Bell"), top0 / 2.5, top0 * 2.5, true, top0, 0, mm},
               {"bdin", "pipe", "a_in", N_("Shallot"), in0 / 2.5, in0 * 2.5, true, in0, 0, mm},
               {"bdtt", "pipe", "tongue_tune", N_("Tongue tuning"), 0.7, 1.4, false, 1.02, 0, times, true},
               {"bdbeat", "pipe", "beat", N_("Rest gap"), 0.5, 4.0, true, 2.0, 0, [](double v) { return fmt("%.2f", v); }, true},
               {"bdsth", "pipe", "st_hilaire", N_("Tongue drive"), 0.0, 3.0, false, 0.0, 0, [](double v) { return fmt("%.2f", v); }},
               {"bdts", "pipe", "tongue_scale", N_("Tongue length"), 0.5, 2.0, true, 1.0, 0, times, true}};
        put(ks_);
        const int f0 = bd_str(C.base, "pipe", "form", "cone") == "cylinder" ? 1 : 0;
        if (mine) {
            const float bw = std::min(cw - 12, IP ? 150.0f : 170.0f), bh = PH ? 36 : 44;
            at(cx, cy);
            bd_choice(a, "bdform", cx, cy, bw, bh, T("Resonator form"), {T("cone"), T("cylinder")}, cyl ? 1 : 0, f0, [&](int i) {
                bd_set(C.edit, "pipe", "form", sess::str(i ? "cylinder" : "cone"));
                if (i && bd_get(C.edit, "pipe", "a_cyl", 0) <= 0)      // (a bore where it had a bell)
                    bd_set(C.edit, "pipe", "a_cyl", sess::real(bd_get(C.edit, "pipe", "a_top", 0.04) / 2));
                if (!i && bd_get(C.edit, "pipe", "a_top", 0) <= 0)
                    bd_set(C.edit, "pipe", "a_top", sess::real(bd_get(C.edit, "pipe", "a_cyl", 0.02) * 2));
            });
        } else
            vals.push_back({T("Resonator form"), cyl ? T("cylinder") : T("cone")});
    } else if (C.page == 1) {                   // A RANK: its scaling, its regulation
        ks_ = {{"bdhalve", "rank", "halve", N_("Halving"), 12, 30, false, 17, 1, [](double v) { return TF("on the {0}th", {fmt("%.0f", v)}); }}};
        if (bd_get(C.base, "rank", "harmonic_from", 0) > 0)
            ks_.push_back({"bdharm", "rank", "harmonic_from", N_("Harmonic from"), 100, 3000, true, 500, 0,
                           [](double v) { return fmt("%.0f Hz", v); }});
        if (bd_get(C.base, "rank", "mouths_from", 0) > 0)
            ks_.push_back({"bdmfrom", "rank", "mouths_from", N_("Two mouths from"), 60, 2000, true, 180, 0,
                           [](double v) { return fmt("%.0f Hz", v); }});
        put(ks_);
        const J *rg = C.edit.get("regulation");
        if (mine && rg && rg->is(J::ARR) && !flag(&C.edit, "held")) {
            float t = (C.lvl + 12) / 24;
            at(cx, cy);
            int f = knob(a, "bdlvl", cx, cy, ks, t, T("Level"), fmt("%+.1f dB", C.lvl), true, {0.5f}, cw - 8, C.lvl != 0);
            if (f & K_RESET)
                C.lvl = 0;
            else if (f & K_CHANGED)
                C.lvl = std::round((t * 24 - 12) * 2) / 2;
            t = (C.tilt + 3) / 6;
            at(cx, cy);
            f = knob(a, "bdtilt", cx, cy, ks, t, T("Treble"), TF("{0} dB/oct", {fmt("%+.1f", C.tilt)}), true, {0.5f}, cw - 8, C.tilt != 0);
            if (f & K_RESET)
                C.tilt = 0;
            else if (f & K_CHANGED)
                C.tilt = std::round((t * 6 - 3) * 4) / 4;
        }
        {                                       // HOLD LEVEL (on unless set off): a pipe change heard as colour, its level kept
            auto hold_of = [](const J &b) { const J *h = b.get("hold"); return !h || !h->is(J::BOOL) || h->b ? 0 : 1; };
            if (mine) {
                const float bw = std::min(cw - 12, IP ? 150.0f : 170.0f), bh = PH ? 36 : 44;
                at(cx, cy);
                bd_choice(a, "bdhold", cx, cy, bw, bh, T("Hold level"), {T("on"), T("off")}, hold_of(C.edit), hold_of(C.base),
                          [&](int i) { C.edit.o["hold"] = sess::boolean(i == 0); });
            }                                   // (a built-in's never changes: nothing to hold)
        }
        if (kind == "flue") {
            if (mine) {
                const float bw = std::min(cw - 12, IP ? 150.0f : 170.0f), bh = PH ? 36 : 44;
                at(cx, cy);
                bd_choice(a, "bdvl", cx, cy, bw, bh, T("Treble cut-up"), {T("off"), T("on")}, (int)bd_get(C.edit, "rank", "voice_lower", 1),
                          (int)bd_get(C.base, "rank", "voice_lower", 1), [&](int i) { bd_set(C.edit, "rank", "voice_lower", sess::boolean(i == 1)); });
            } else
                vals.push_back({T("Treble cut-up"), bd_get(C.edit, "rank", "voice_lower", 1) ? T("on") : T("off")});
        }
    } else {                                    // A DIVISION: its wind, keyboard, box
        ks_ = {{"bdpress", "", "pressure", N_("Wind"), 400, 2500, true, 996, 0, [](double v) { return fmt("%.0f mm", v / 9.80665); }}};
        put(ks_);
        static const char *KB[5] = {"I", "II", "III", "IV", "Pedal"};       // i18n-skip
        const std::vector<std::string> kbn = {"I", "II", "III", "IV", T("Pedal")};   // i18n-skip
        auto kb_ix = [&](const J &d) {
            const std::string k = str(&d, "keyboard");
            for (int i = 0; i < 5; i++)
                if (k == KB[i])
                    return i;
            return k.find("Pedal") != std::string::npos ? 4 : k.find("Third") != std::string::npos ? 2 : k.find("Second") != std::string::npos ? 1 : 0;
        };
        auto box_ix = [&](const J &d) { return d.get("box") && d.get("box")->is(J::NUM) ? (int)num(&d, "box", 0) + 1 : 0; };
        const std::vector<std::string> bxn = {T("none"), "1", "2", "3"};
        if (mine) {
            const float bw = std::min(cw - 12, IP ? 150.0f : 170.0f), bh = PH ? 36 : 44;
            at(cx, cy);
            bd_choice(a, "bdkbd", cx, cy, bw, bh, T("Keyboard"), kbn, kb_ix(C.edit), kb_ix(C.base),
                      [&](int i) { C.edit.o["keyboard"] = sess::str(KB[i]); });
            at(cx, cy);
            bd_choice(a, "bdbox", cx, cy, bw, bh, T("Swell box"), bxn, box_ix(C.edit), box_ix(C.base),
                      [&](int i) { C.edit.o["box"] = i ? sess::integer(i - 1) : J(); });
        } else {
            vals.push_back({T("Keyboard"), str(&C.edit, "keyboard").empty() ? T("the organ's one") : str(&C.edit, "keyboard")});
            vals.push_back({T("Swell box"), bxn[(size_t)std::min(box_ix(C.edit), 3)]});
        }
    }
    if (!vals.empty())
        bd_values(a, vals, RX + 12, KY0, RW - 24, PH ? 4 : 2);
}

}  // namespace nui
