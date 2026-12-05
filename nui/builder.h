// THE ORGAN BUILDER CARD (Ben, 2026-12-04: "make the builder card. Are we going to be able
// to change the voicing properties?"): an organ opened to be voiced -- a copy of Audsley's
// or the church organ, or one of mine -- played at once on the part; its stops listed; the
// chosen stop's pipe (its construction), its rank (scaling, wind, regulation) and the stop
// itself on pages of knobs; VOICE voices the rank again on the device (seconds: the pipe
// simulated, baked, levelled, balanced) and the part plays the new organ as soon as it is
// built. SAVE keeps it as one of mine (organs.json); REVERT takes it back to as opened.
#pragma once

#include <cmath>
#include <functional>

#include "app.h"
#include "library.h"
#include "widgets.h"

namespace nui {

struct BuilderUi {
    bool open = false;
    J d;                                // (draft: the host's draft_state, full)
    J mine;                             // (organs: the player's own)
    int sel = -1;                       // (the chosen stop: its index in d.stops)
    std::string rank;                   // (the rank it voices, "" none)
    J base, edit;                       // (that rank's construction as voiced; as the knobs have it)
    float lvl = 0, tilt = 0;            // (its regulation moved: dB, dB an octave about middle C)
    int page = 0, ppage = 0;            // (PIPE / RANK / STOP; the phone's LIST first)
    float scroll = 0, scroll_o = 0;
    bool choose = false;                // (the organs to open shown)
    std::string naming, name, msg;      // (a name being typed: "save" or "label")
    double msg_until = 0, del_armed = 0, rm_armed = 0, wait_until = 0;
    bool was_busy = false;
    int add_pitch = 5, add_div = -1;    // (a new stop's pitch -- LENGTH, 4' -- and division, -1 the template's)
    int f_type = -1, f_len = -1;        // (the LIST's filter: PIPE_TYPE, LENGTH -- -1 any)
    std::string add_for;                // (the stop the STOP page's length and division keys started from)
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
    g_bd.msg_until = ImGui::GetTime() + 5;
}

inline const J *bd_stops() { return g_bd.d.get("stops"); }

// the chosen stop's rank's construction taken afresh (after a voicing, a revert, an open)
inline void bd_pick_rank()
{
    BuilderUi &C = g_bd;
    C.rank.clear();
    C.base = C.edit = J();
    C.lvl = C.tilt = 0;
    const J *st = bd_stops();
    if (!st || !st->is(J::ARR) || C.sel < 0 || C.sel >= (int)st->a.size())
        return;
    C.rank = str(&st->a[(size_t)C.sel], "voice");
    const J *rk = C.d.get("ranks");
    const J *r = rk && !C.rank.empty() ? rk->get(C.rank) : nullptr;
    if (const J *b = r ? r->get("build") : nullptr) {
        C.base = *b;
        C.edit = *b;
    } else
        C.rank.clear();
}

inline void bd_take(const J &r)
{
    BuilderUi &C = g_bd;
    const J *d = r.get("draft");
    if (!d)
        return;
    if (d->get("stops")) {
        C.d = *d;
        const J *st = bd_stops();
        if (C.sel >= (int)(st && st->is(J::ARR) ? st->a.size() : 0))
            C.sel = -1;
        bd_pick_rank();
    } else                              // (the job's alone: busy, progress, playing)
        for (const auto &kv : d->o)
            C.d.o[kv.first] = kv.second;
}

inline void builder_card(App &a, bool open)
{
    BuilderUi &C = g_bd;
    if (open == C.open)
        return;
    C.open = open;
    if (open) {
        bd_take(call(a, "{\"call\":\"draft\"}"));
        J o = call(a, "{\"call\":\"organs\"}");
        C.mine = o.get("organs") ? *o.get("organs") : J();
        C.choose = !flag(&C.d, "on");
    }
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

inline bool bd_dirty()
{
    BuilderUi &C = g_bd;
    return !C.rank.empty() && (sess::dump(C.edit) != sess::dump(C.base) || C.lvl != 0 || C.tilt != 0);
}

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

// A CHOICE OF THE CONSTRUCTION: its value on a key, a tap the next one; its label under it
inline void bd_choice(App &a, const char *id, float cx, float cy, float w, float h, const std::string &label,
                      const std::vector<std::string> &names, int now, int was, const std::function<void(int)> &set)
{
    const int n = (int)names.size();
    const float fs = a.tab ? 21 : 14;   // (a long name -- a division's -- fitted to its key)
    if (button(a, id, cx - w / 2, cy - h / 2, w, h, fit(a, a.bold, fs, now >= 0 && now < n ? names[(size_t)now] : "?", w - 14), false, true, fs))
        set((now + 1) % n);
    label_c(a, a.bold, 14, cx, cy + h / 2 + 4, SILK_DIM, label, w + 30);
    if (now != was)
        text_c(a, a.font, 14, cx, cy + h / 2 + 6 + a.lh(14), OWN, T("changed"));
}

inline void bd_voice(App &a)
{
    BuilderUi &C = g_bd;
    J b = C.edit;
    if (C.lvl != 0 || C.tilt != 0)
        if (J &rg = b.o["regulation"]; rg.is(J::ARR))
            for (J &e : rg.a)
                if (e.is(J::ARR) && e.a.size() == 2)
                    e.a[1] = sess::real(e.a[1].d() + C.lvl + C.tilt * std::log2(e.a[0].d() / 261.63));
    J r = call(a, "{\"call\":\"rank_voice\",\"rank\":" + jstr(C.rank) + ",\"build\":" + sess::dump(b) + "}");
    if (r.get("error"))
        bd_say(str(&r, "error"));
    else {
        C.d.o["busy"] = sess::boolean(true);
        C.d.o["progress"] = sess::real(0.0);
    }
}

inline void draw_builder(App &a)
{
    BuilderUi &C = g_bd;
    const bool IP = a.tab, PH = a.ph;
    const float X0 = PH ? 14 : IP ? 20 : 34, X1 = IP ? (PH ? 818 : 1113) : 1886, Y0 = PH ? 160 : IP ? 266 : 394, Y1 = card_y1(a),
                HY = PH ? 120 : IP ? 224 : 356;
    const float BH = IP ? 44 : 46, BS = IP ? 21 : 14, LH = a.lh(14) + (IP ? 3 : 4);
    const float TX = heading(a, X0, HY, T("ORGAN BUILDER"), "builder");
    const bool on = flag(&C.d, "on");
    if (ImGui::GetTime() > C.msg_until)
        C.msg.clear();

    // THE JOB: polled while it runs, and until the part plays what it built
    const bool busy = flag(&C.d, "busy"), playing = flag(&C.d, "playing");
    if (on && (busy || (!playing && ImGui::GetTime() < C.wait_until))) {
        bd_take(call(a, "{\"call\":\"draft\",\"full\":0}"));
        a.animate = true;
    }
    if (C.was_busy && !flag(&C.d, "busy")) {
        bd_take(call(a, "{\"call\":\"draft\"}"));
        if (!str(&C.d, "error").empty())
            bd_say(str(&C.d, "error"));
        else
            bd_say(TF("Voiced in {0} s.", {fmt("%.1f", num(&C.d, "seconds"))}));
        C.wait_until = ImGui::GetTime() + 30;
    }
    C.was_busy = flag(&C.d, "busy");

    // the heading's words: the organ, the part playing it (the phone's: its page keys there -- the
    // organ's name on the display, unsaved a lit SAVE, a message on the VOICE key)
    if (!PH || !on || C.choose) {
        std::string s;
        if (on)
            s = str(&C.d, "name") + (flag(&C.d, "dirty") ? std::string(" \xc2\xb7 ") + T("not saved") : "");
        const J *p = part(a, a.row);
        if (p && !PH)
            s += (s.empty() ? "" : "   ") + TF("part {0}", {pad2(a.row + 1)});
        if (!C.msg.empty())
            s = C.msg;
        const float right = X1;
        text(a, a.font, 14, TX, HY + 1, C.msg.empty() ? SILK_DIM : OWN, fit(a, a.font, 14, s, right - TX - 8));
        if (!C.msg.empty())
            a.animate = true;
    }

    // A NAME, typed on the screen's own keys
    if (!C.naming.empty()) {
        const float W = IP ? (PH ? 700 : 760) : 900, x = ((IP ? (PH ? 832 : 1133) : 1920) - W) / 2, NTOP = PH ? 106 : Y0;
        look::module(a, x - 20, NTOP, W + 40, Y1 - NTOP, 10);
        const float NY = PH ? NTOP + 26 : Y0 + (IP ? 30 : 44), NH = PH ? 40 : IP ? 48 : 56, NW = PH ? W - 112 : W;
        text(a, a.bold, 14, x, PH ? NTOP + 6 : Y0 + (IP ? 10 : 16), SILK, C.naming == "save" ? T("SAVE THIS ORGAN AS") : T("THE STOP's NAME"));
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
            if (what == "save") {
                r = call(a, "{\"call\":\"draft_save\",\"name\":" + jstr(nm) + "}");
                if (!r.get("error")) {
                    bd_say(TF("Saved as {0}.", {nm}));
                    J o = call(a, "{\"call\":\"organs\"}");
                    C.mine = o.get("organs") ? *o.get("organs") : J();
                }
            } else if (const J *st = bd_stops(); st && C.sel >= 0 && C.sel < (int)st->a.size())
                r = call(a, "{\"call\":\"draft_stop\",\"stop\":" + jstr(str(&st->a[(size_t)C.sel], "name")) + ",\"label\":" + jstr(nm) + "}");
            if (r.get("error"))
                bd_say(str(&r, "error"));
            bd_take(r.get("draft") ? r : call(a, "{\"call\":\"draft\"}"));
        }
        return;
    }

    // THE ORGANS TO OPEN: a copy of a built-in one, or one of mine
    if (C.choose || !on) {
        look::tray(a, X0, Y0, X1 - X0, Y1 - Y0, 9);
        float y = Y0 + 12;
        const std::string why = T("COPY: a built-in organ to voice; the built-in one is never changed. EMPTY: only its console "
                                  "(keyboards, divisions, couplers), no ranks: build it from scratch.");
        for (const auto &l : wrap(a, a.font, 14, why, X1 - X0 - 24)) {
            text(a, a.font, 14, X0 + 12, y, SILK_DIM, l);
            y += LH;
        }
        y += 6;
        const float bw = (X1 - X0 - 24 - 3 * 8) / 4;
        auto open = [&](const std::string &req) {
            J r = call(a, req);
            if (r.get("error"))
                bd_say(str(&r, "error"));
            else {
                C.choose = false;
                C.sel = -1;
                bd_take(r);
                C.wait_until = ImGui::GetTime() + 30;
            }
        };
        static const struct {
            const char *id, *label, *frame;
            bool empty;
        } NEWS[4] = {{"bdnewaud", N_("COPY: AUDSLEY"), "[19,40]", false}, {"bdnewch", N_("COPY: CHURCH"), "[19,0]", false},
                     {"bdemptyaud", N_("EMPTY: AUDSLEY"), "[19,40]", true}, {"bdemptych", N_("EMPTY: CHURCH"), "[19,0]", true}};
        for (int i = 0; i < 4; i++)
            if (button(a, NEWS[i].id, X0 + 12 + i * (bw + 8), y, bw, BH, fit(a, a.bold, BS, T(NEWS[i].label), bw - 10), false, true, BS)) {
                open("{\"call\":\"organ_draft\",\"row\":" + std::to_string(a.row) + ",\"frame\":" + NEWS[i].frame +
                     (NEWS[i].empty ? ",\"empty\":1}" : "}"));
                if (NEWS[i].empty) {            // (nothing to choose yet: the LIST's FIND row, its types open)
                    C.ppage = 0;
                    C.finding = 1;
                }
            }
        y += BH + 12;
        text(a, a.bold, 14, X0 + 12, y, SILK, T("MY ORGANS"));
        y += LH + 4;
        const int n = C.mine.is(J::ARR) ? (int)C.mine.a.size() : 0;
        const float rh = IP ? 44 : 50, lh = Y1 - y - (on ? BH + 20 : 10);
        if (!n)
            text(a, a.font, 14, X0 + 12, y, SILK_DIM, T("None yet: open a new one, voice it, save it."));
        const int tap = scroll_list(a, "bdmine", X0 + 12, y, X1 - X0 - 24, lh, n, rh, C.scroll_o, [&](int i, float ry) {
            const J &o = C.mine.a[(size_t)i];
            look::latch(a, X0 + 12, ry + 2, X1 - X0 - 32, rh - 4, false);
            text(a, a.font, 21, X0 + 24, ry + (rh - a.lh(21)) / 2, LCD, fit(a, a.font, 21, str(&o, "name"), X1 - X0 - 200));
            text(a, a.font, 14, X1 - 160, ry + (rh - a.lh(14)) / 2, SILK_DIM, TF("{0} stops", {std::to_string((int)num(&o, "stops"))}));
        });
        if (tap >= 0)
            open("{\"call\":\"organ_draft\",\"row\":" + std::to_string(a.row) + ",\"id\":" + jstr(str(&C.mine.a[(size_t)tap], "id")) + "}");
        if (on && button(a, "bdback", X0 + 12, Y1 - BH - 10, IP ? 200 : 240, BH, T("BACK"), false, true, BS))
            C.choose = false;
        return;
    }

    // THE ORGAN's KEYS: open another, save, revert, delete (two presses)
    const bool dirty_d = flag(&C.d, "dirty"), saved = !str(&C.d, "id").empty();
    {
        const float kw = IP ? (PH ? 112 : 150) : 200;
        float x = X0;
        if (button(a, "bdopen", x, Y0, kw, BH, T("ORGANS\xe2\x80\xa6"), false, !busy, BS)) {
            C.choose = true;
            J o = call(a, "{\"call\":\"organs\"}");
            C.mine = o.get("organs") ? *o.get("organs") : J();
        }
        x += kw + 6;
        if (button(a, "bdsave", x, Y0, kw, BH, T("SAVE\xe2\x80\xa6"), PH && dirty_d, !busy, BS)) {
            C.naming = "save";
            C.name = str(&C.d, "name");
        }
        x += kw + 6;
        if (button(a, "bdrevert", x, Y0, kw, BH, T("REVERT"), false, !busy && dirty_d, BS)) {
            bd_take(call(a, "{\"call\":\"draft_revert\"}"));
            C.wait_until = ImGui::GetTime() + 30;
            bd_say(T("Back to the organ as opened."));
        }
        x += kw + 6;
        const bool armed = ImGui::GetTime() < C.del_armed;
        if (armed)
            a.animate = true;
        if (button(a, "bddelete", x, Y0, kw, BH, armed ? T("AGAIN") : T("DELETE"), armed && std::fmod(ImGui::GetTime(), 0.8) < 0.4,
                   saved && !busy, BS)) {
            if (armed) {
                C.del_armed = 0;
                J r = call(a, "{\"call\":\"organ_delete\",\"id\":" + jstr(str(&C.d, "id")) + "}");
                bd_say(r.get("error") ? str(&r, "error") : std::string(T("Deleted: the part plays it until another is opened.")));
                bd_take(call(a, "{\"call\":\"draft\"}"));
            } else
                C.del_armed = ImGui::GetTime() + 3;
        }
    }

    // VOICE: at the keys' right, its progress on it while it runs
    const bool dirty = bd_dirty();
    {
        const float vw = IP ? (PH ? 230 : 300) : 420, vx = X1 - vw;
        std::string vl = TC("builder", NC_("builder", "VOICE"));   // (to voice: the VOICE card's word is a noun)
        if (busy)
            vl = TF("VOICING {0}%", {std::to_string((int)std::lround(100 * num(&C.d, "progress")))});
        else if (!playing && ImGui::GetTime() < C.wait_until)
            vl = T("BUILDING\xe2\x80\xa6");
        else if (PH && !C.msg.empty() && !dirty)
            vl = fit(a, a.bold, BS, C.msg, vw - 12);
        if (button(a, "bdvoice", vx, Y0, vw, BH, vl, busy || dirty, dirty && !busy, BS))
            bd_voice(a);
    }

    // THE STOPS (the phone's LIST page; else at the card's left)
    if (PH) {
        const int h = phone_pages(a, "bdppage", TX + 0, {T("LIST"), T("PIPE"), T("RANK"), TC("builder", NC_("builder", "STOP"))}, C.ppage);
        if (h >= 0)
            C.ppage = h;
    }
    const float CY = Y0 + BH + 10;
    const float LW = PH ? X1 - X0 : IP ? 340 : 520;
    const J *st = bd_stops();
    const int ns = st && st->is(J::ARR) ? (int)st->a.size() : 0;
    if (!PH || C.ppage == 0) {
        look::tray(a, X0, CY, LW, Y1 - CY, 9);
        const float rh = IP ? 40 : 46;
        // FIND: a type and a length -- the list only those; NEW one built up from the type's base pipe
        const float fy = CY + 8, fh = IP ? 44 : 40, fw = (LW - 16 - 12) / 3;
        const std::string tl = C.f_type < 0 ? T("ANY TYPE") : T(PIPE_TYPE[C.f_type].name);
        const std::string ll = C.f_len < 0 ? T("ANY LENGTH") : std::string(LENGTH[C.f_len].name) + "\xe2\x80\xb2";
        if (button(a, "bdftype", X0 + 8, fy, fw, fh, fit(a, a.bold, BS, tl, fw - 10), C.finding == 1 || C.f_type >= 0, true, BS))
            C.finding = C.finding == 1 ? 0 : 1;
        if (button(a, "bdflen", X0 + 14 + fw, fy, fw, fh, fit(a, a.bold, BS, ll, fw - 10), C.finding == 2 || C.f_len >= 0, true, BS))
            C.finding = C.finding == 2 ? 0 : 2;
        const bool can_new = C.f_type >= 0 && C.f_len >= 0 && !busy && num(&C.d, "room", 64) > 0;
        if (button(a, "bdnew", X0 + 20 + 2 * fw, fy, fw, fh, T("NEW"), false, can_new, BS)) {
            // (on the selected stop's division -- the keyboard being played -- else its level's rank's)
            const int dv = C.sel >= 0 && C.sel < ns ? (int)num(&st->a[(size_t)C.sel], "division", -1) : -1;
            J r = call(a, "{\"call\":\"draft_new\",\"type\":" + jstr(PIPE_TYPE[C.f_type].id) + ",\"pitch\":" +
                          jnum(LENGTH[C.f_len].ratio) + ",\"division\":" + std::to_string(dv) + "}");
            if (r.get("error"))
                bd_say(str(&r, "error"));
            else {
                const std::string nm = str(&r, "name");
                bd_take(r);
                if (const J *st2 = bd_stops())
                    for (size_t i = 0; i < st2->a.size(); i++)
                        if (str(&st2->a[i], "name") == nm)
                            C.sel = (int)i;
                bd_pick_rank();
                C.d.o["busy"] = sess::boolean(true);
                C.wait_until = ImGui::GetTime() + 60;
                std::string dn;
                if (const J *st2 = bd_stops(); st2 && C.sel >= 0 && C.sel < (int)st2->a.size())
                    if (const J *dvs = C.d.get("divisions"); dvs && dvs->is(J::ARR)) {
                        const int d = (int)num(&st2->a[(size_t)C.sel], "division", -1);
                        if (d >= 0 && d < (int)dvs->a.size() && dvs->a[(size_t)d].is(J::STR))
                            dn = dvs->a[(size_t)d].s;
                    }
                bd_say(dn.empty() ? TF("Added {0}: voicing it for its pitch.", {nm})
                                  : TF("Added {0} to the {1}: voicing it for its pitch.", {nm, dn}));
                C.page = 0;
                if (PH)
                    C.ppage = 1;
                return;
            }
        }
        const float ly = fy + fh + 8;
        if (C.finding) {                // (the choices, in place of the list: a tap chooses and shuts them)
            float y = ly + 4;
            std::vector<std::string> words{C.finding == 1 ? T("ANY TYPE") : T("ANY LENGTH")};
            std::vector<bool> lit{(C.finding == 1 ? C.f_type : C.f_len) < 0};
            const int n = C.finding == 1 ? N_PIPE_TYPE : N_LENGTH;
            for (int i = 0; i < n; i++) {
                words.push_back(C.finding == 1 ? T(PIPE_TYPE[i].name) : std::string(LENGTH[i].name) + "\xe2\x80\xb2");
                lit.push_back(i == (C.finding == 1 ? C.f_type : C.f_len));
            }
            // (the card's own keys, wrapped as the words need)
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
                C.scroll = 0;
            }
            if (PH)
                return;
        } else {
        // (the stops that match: a filter set, only ranks of that type and length)
        std::vector<int> shown;
        for (int i = 0; i < ns; i++) {
            const J &s = st->a[(size_t)i];
            if (C.f_type >= 0 && str(&s, "type") != PIPE_TYPE[C.f_type].id)
                continue;
            if (C.f_len >= 0 && (str(&s, "type").empty() || std::fabs(num(&s, "pitch", 0) / LENGTH[C.f_len].ratio - 1) > 1e-3))
                continue;
            shown.push_back(i);
        }
        if (shown.empty()) {
            float y = ly + 8;
            for (const auto &l : wrap(a, a.font, 14, C.f_type >= 0 && C.f_len >= 0
                                                         ? T("None on this organ: NEW builds one from the type's base pipe.")
                                                         : T("None on this organ."), LW - 32)) {
                text(a, a.font, 14, X0 + 16, y, SILK_DIM, l);
                y += a.lh(14) + 3;
            }
        }
        const int tap0 = scroll_list(a, "bdstops", X0 + 8, ly, LW - 16, Y1 - ly - 8, (int)shown.size(), rh, C.scroll, [&](int j, float ry) {
            const J &s = st->a[(size_t)shown[(size_t)j]];
            const bool sel = shown[(size_t)j] == C.sel, voiceable = !str(&s, "voice").empty();
            look::latch(a, X0 + 8, ry + 2, LW - 24, rh - 4, sel);
            std::string lb = str(&s, "label");
            if (lb.empty())
                lb = str(&s, "name");
            text(a, a.font, 21, X0 + 20, ry + (rh - a.lh(21)) / 2, voiceable ? LCD : SILK_DIM, fit(a, a.font, 21, lb, LW - 120));
            const std::string k = flag(&s, "voiced") ? T("voiced") : str(&s, "kind") == "coupler" ? T("coupler")
                                                                  : str(&s, "kind") == "tremulant" ? T("tremulant") : "";
            if (!k.empty())
                text(a, a.font, 14, X0 + LW - 24 - text_w(a, a.font, 14, k) - 8, ry + (rh - a.lh(14)) / 2,
                     flag(&s, "voiced") ? OWN : SILK_DIM, k);
        });
        const int tap = tap0 >= 0 ? shown[(size_t)tap0] : -1;
        if (tap >= 0 && tap != C.sel) {
            C.sel = tap;
            bd_pick_rank();
            if (PH)
                C.ppage = 1;
        }
        }
        if (PH)
            return;
    }

    // THE PAGES: PIPE / RANK / STOP (the laptop's and the iPad's keys over the knobs)
    const float RX = PH ? X0 : X0 + LW + 10, RW = X1 - RX;
    int page = PH ? C.ppage - 1 : C.page;
    look::tray(a, RX, CY, RW, Y1 - CY, 9);
    float KY0 = CY + 10;
    if (!PH) {
        static const char *PG[3] = {N_("PIPE"), N_("RANK"), NC_("builder", "STOP")};   // (an organ's stop, not a transport's)
        const float pw = IP ? 150 : 200;
        for (int pg = 0; pg < 3; pg++)
            if (button(a, ("bdpage" + std::to_string(pg)).c_str(), RX + 12 + pg * (pw + 6), CY + 10, pw, IP ? 40 : 40, pg == 2 ? TC("builder", PG[pg]) : T(PG[pg]), page == pg, true, BS))
                C.page = page = pg;
        KY0 = CY + 60;
    }
    if (C.sel < 0) {
        for (const auto &l : wrap(a, a.font, 14, T("Choose a stop, or a type and a length: NEW builds one from its pipe."), RW - 24)) {
            text(a, a.font, 14, RX + 12, KY0 + 6, SILK_DIM, l);
            KY0 += a.lh(14) + 3;
        }
        return;
    }
    const J &s = st->a[(size_t)C.sel];
    if (page == 2) {                    // THE STOP: its name; taken out (two presses)
        // (the phone's: its name beside its keys, one row)
        float y = KY0 + 4;
        std::string lb = str(&s, "label");
        const float bw = PH ? 140 : IP ? 200 : 240, kx = PH ? RX + RW - 2 * bw - 18 : RX + 12;
        std::string shown = lb.empty() ? str(&s, "name") : lb;
        if (PH && !lb.empty())              // (renamed: its real length beside the label)
            for (int i = 0; i < N_LENGTH; i++)
                if (!str(&s, "type").empty() && std::fabs(num(&s, "pitch", 0) / LENGTH[i].ratio - 1) < 1e-3)
                    shown += std::string(" (") + LENGTH[i].name + "\xe2\x80\xb2)";
        text(a, a.font, 21, RX + 12, PH ? y + (BH - a.lh(21)) / 2 : y, LCD, fit(a, a.font, 21, shown, PH ? kx - RX - 24 : RW - 24));
        if (!PH) {
            y += a.lh(21) + 8;
            std::string info = str(&s, "kind");
            if (!str(&s, "type").empty()) {     // (its pipe's type and its real length: a RENAME leaves both)
                info += " \xc2\xb7 ";
                for (int i = 0; i < N_PIPE_TYPE; i++)
                    if (str(&s, "type") == PIPE_TYPE[i].id)
                        info += T(PIPE_TYPE[i].name);
                for (int i = 0; i < N_LENGTH; i++)
                    if (std::fabs(num(&s, "pitch", 0) / LENGTH[i].ratio - 1) < 1e-3)
                        info += std::string(" ") + LENGTH[i].name + "\xe2\x80\xb2";
            }
            if (!C.rank.empty())
                info += " \xc2\xb7 " + C.rank;
            text(a, a.font, 14, RX + 12, y, SILK_DIM, fit(a, a.font, 14, info, RW - 24));
            y += LH + 10;
        }
        if (button(a, "bdlabel", kx, y, bw, BH, T("RENAME\xe2\x80\xa6"), false, !busy, BS)) {
            C.naming = "label";
            C.name = lb.empty() ? str(&s, "name") : lb;
        }
        const bool armed = ImGui::GetTime() < C.rm_armed;
        if (armed)
            a.animate = true;
        if (button(a, "bdremove", kx + bw + 6, y, bw, BH, armed ? T("AGAIN") : T("REMOVE"), armed && std::fmod(ImGui::GetTime(), 0.8) < 0.4,
                   !busy, BS)) {
            if (armed) {
                C.rm_armed = 0;
                J r = call(a, "{\"call\":\"draft_stop\",\"stop\":" + jstr(str(&s, "name")) + ",\"remove\":1}");
                if (r.get("error"))
                    bd_say(str(&r, "error"));
                C.sel = -1;
                bd_take(r.get("draft") ? r : call(a, "{\"call\":\"draft\"}"));
                C.wait_until = ImGui::GetTime() + 30;
                return;                         // (its stop is gone: nothing more of it to draw)
            } else
                C.rm_armed = ImGui::GetTime() + 3;
        }
        // ITS LENGTH AND DIVISION: the keys start at the stop's own; CHANGE re-voices this stop at
        // them, COPY makes a new stop of its rank at them (Ben 2026-12-05: two size keys read as one)
        y += BH + (PH ? 10 : IP ? 18 : 24);
        if (str(&s, "kind") == "rank" && !C.rank.empty()) {
            const int room = (int)num(&C.d, "room", 64);
            const float cw2 = IP ? 120 : 150, dw2 = PH ? 250 : 300, bh = BH, kw = PH ? 150 : IP ? 170 : 190;
            std::vector<std::string> pn;
            for (int i = 0; i < N_LENGTH; i++)          // (32' to 1', the mutations too: the NEW row's)
                pn.push_back(std::string(LENGTH[i].name) + "\xe2\x80\xb2");
            const J *dv = C.d.get("divisions");
            std::vector<std::string> dn;
            if (dv && dv->is(J::ARR))
                for (const J &x : dv->a)
                    dn.push_back(x.is(J::STR) ? x.s : "?");
            if (dn.empty())
                dn.push_back("I");
            const int sdiv = std::min(std::max((int)num(&s, "division", 0), 0), (int)dn.size() - 1);
            int slen = -1;
            for (int i = 0; i < N_LENGTH; i++)
                if (std::fabs(num(&s, "pitch", 1.0) / LENGTH[i].ratio - 1) < 1e-3)
                    slen = i;
            if (C.add_for != str(&s, "name")) {    // (another stop chosen: the keys at its own)
                C.add_for = str(&s, "name");
                C.add_pitch = slen >= 0 ? slen : 3;
                C.add_div = sdiv;
            }
            const float cy2 = y + bh / 2;
            bd_choice(a, "bdaddp", RX + 12 + cw2 / 2, cy2, cw2, bh, T("Length"), pn, C.add_pitch, slen,
                      [&](int i) { C.add_pitch = i; });
            bd_choice(a, "bdaddd", RX + 24 + cw2 + dw2 / 2, cy2, dw2, bh, T("Division"), dn, C.add_div, sdiv,
                      [&](int i) { C.add_div = i; });
            const bool moved = C.add_pitch != slen || C.add_div != sdiv;
            const float bx = RX + 36 + cw2 + dw2;
            if (button(a, "bdchange", bx, y, kw, bh, T("CHANGE"), moved && !busy, moved && !busy, BS)) {
                J r = call(a, "{\"call\":\"draft_restop\",\"stop\":" + jstr(str(&s, "name")) + ",\"pitch\":" +
                              jnum(LENGTH[C.add_pitch].ratio) + ",\"division\":" + std::to_string(C.add_div) + "}");
                if (r.get("error"))
                    bd_say(str(&r, "error"));
                else {
                    const bool relen = C.add_pitch != slen;
                    bd_take(r);
                    C.add_for.clear();
                    if (relen) {
                        C.d.o["busy"] = sess::boolean(true);
                        bd_say(TF("Voicing it again at {0}.", {std::string(LENGTH[C.add_pitch].name) + "\xe2\x80\xb2"}));
                    }
                    C.wait_until = ImGui::GetTime() + 60;
                }
            }
            if (button(a, "bdadd", bx + kw + 6, y, kw, bh, T("COPY"), false, room > 0 && !busy, BS)) {
                J r = call(a, "{\"call\":\"draft_add\",\"stop\":" + jstr(str(&s, "name")) + ",\"pitch\":" +
                              jnum(LENGTH[C.add_pitch].ratio) + ",\"division\":" + std::to_string(C.add_div) + "}");
                if (r.get("error"))
                    bd_say(str(&r, "error"));
                else {
                    const std::string nm = str(&r, "name");
                    bd_take(r);
                    if (const J *st2 = bd_stops())
                        for (size_t i = 0; i < st2->a.size(); i++)
                            if (str(&st2->a[i], "name") == nm)
                                C.sel = (int)i;
                    bd_pick_rank();
                    C.d.o["busy"] = sess::boolean(true);
                    C.wait_until = ImGui::GetTime() + 60;
                    bd_say(TF("Copied as {0}: voicing it for its length.", {nm}));
                }
            }
            y += bh + a.lh(14) + (PH ? 16 : 14);
            text(a, a.font, 14, RX + 12, y, SILK_DIM, fit(a, a.font, 14, room > 0 ? (room == 1 ? T("Room for 1 more stop.") :
                 TF("Room for {0} more stops.", {std::to_string(room)})) : T("No room for more stops: the organ's stop word is full."), RW - 24));
        }
        return;
    }
    if (C.rank.empty()) {
        text(a, a.font, 14, RX + 12, KY0 + 6, SILK_DIM, fit(a, a.font, 14, T("This stop has no pipes of its own to voice."), RW - 24));
        return;
    }

    // THE KNOBS: five to a row
    const int cols = 5;
    const float cw = (RW - 24) / cols, ks = PH ? 50 : IP ? 64 : 92, rowh = PH ? 96 : IP ? 140 : 190;
    int cell = 0;
    auto at = [&](float &cx, float &cy) {
        cx = RX + 12 + cw * (cell % cols + 0.5f);
        cy = KY0 + ks / 2 + 4 + rowh * (cell / cols);
        cell++;
    };
    const std::string kind = str(&C.edit, "kind");
    auto mm = [](double v) { return fmt(v < 0.01 ? "%.1f mm" : "%.0f mm", v * 1000); };
    auto pct = [](double v) { return fmt(v < 0.1 ? "%.1f %%" : "%.0f %%", v * 100); };
    auto times = [](double v) { return fmt("%.2f \xc3\x97", v); };
    std::vector<BdKnob> ks_;
    float cx, cy;
    if (page == 0 && kind == "flue") {
        const double d0 = bd_get(C.base, "pipe", "d", 0.1);
        ks_ = {{"bdd", "pipe", "d", N_("Scale"), d0 / 2.5, d0 * 2.5, true, d0, 0, mm},
               {"bdmouth", "pipe", "mouth", N_("Mouth"), 0.15, 0.35, false, 0.25, 0, pct},
               {"bdcut", "pipe", "cutup", N_("Cut-up"), 0.12, 0.8, true, 0.3, 0, pct},
               {"bdflue", "pipe", "flue", N_("Windway"), 0.005, 0.04, true, 0.015, 0, pct},
               {"bdsat", "pipe", "sat", N_("Jet limit"), 0.5, 8.0, true, 3.0, 0, [](double v) { return fmt("%.1f", v); }, true}};
        if (bd_get(C.edit, "rank", "harmonic_from", 0) > 0)
            ks_.push_back({"bdvent", "pipe", "vent", N_("Vent"), 0.03, 0.3, true, 0.10, 0, pct, true});
        for (const auto &k : ks_) {
            at(cx, cy);
            bd_knob(a, k, cx, cy, ks, cw - 8);
        }
        const float bw = std::min(cw - 12, IP ? 150.0f : 170.0f), bh = PH ? 36 : 44;
        static const char *ENDS[4] = {"open", "stopped", "chimney", "conical"};
        const std::vector<std::string> en = {T("open"), T("stopped"), T("chimney"), T("conical")};
        auto end_ix = [&](const J &b) {
            const std::string e = bd_str(b, "pipe", "end", "open");
            for (int i = 0; i < 4; i++)
                if (e == ENDS[i])
                    return i;
            return 0;
        };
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
    } else if (page == 0) {             // a reed's resonator and tongue
        const bool cyl = bd_str(C.edit, "pipe", "form", "cone") == "cylinder";
        const double top0 = bd_get(C.base, "pipe", cyl ? "a_cyl" : "a_top", 0.04), in0 = bd_get(C.base, "pipe", "a_in", 0.01);
        ks_ = {{"bdlen", "pipe", "length", N_("Resonator"), 0.1, 1.2, true, 0.5, 0, times},
               {"bdtop", "pipe", cyl ? "a_cyl" : "a_top", cyl ? N_("Bore") : N_("Bell"), top0 / 2.5, top0 * 2.5, true, top0, 0, mm},
               {"bdin", "pipe", "a_in", N_("Shallot"), in0 / 2.5, in0 * 2.5, true, in0, 0, mm},
               {"bdtt", "pipe", "tongue_tune", N_("Tongue tuning"), 0.7, 1.4, false, 1.02, 0, times, true},
               {"bdbeat", "pipe", "beat", N_("Rest gap"), 0.5, 4.0, true, 2.0, 0, [](double v) { return fmt("%.2f", v); }, true},
               {"bdsth", "pipe", "st_hilaire", N_("Tongue drive"), 0.0, 3.0, false, 0.0, 0, [](double v) { return fmt("%.2f", v); }},
               {"bdts", "pipe", "tongue_scale", N_("Tongue length"), 0.5, 2.0, true, 1.0, 0, times, true}};
        for (const auto &k : ks_) {
            at(cx, cy);
            bd_knob(a, k, cx, cy, ks, cw - 8);
        }
        const float bw = std::min(cw - 12, IP ? 150.0f : 170.0f), bh = PH ? 36 : 44;
        at(cx, cy);
        const int f0 = bd_str(C.base, "pipe", "form", "cone") == "cylinder" ? 1 : 0;
        bd_choice(a, "bdform", cx, cy, bw, bh, T("Resonator form"), {T("cone"), T("cylinder")}, cyl ? 1 : 0, f0, [&](int i) {
            bd_set(C.edit, "pipe", "form", sess::str(i ? "cylinder" : "cone"));
            if (i && bd_get(C.edit, "pipe", "a_cyl", 0) <= 0)      // (a bore where it had a bell)
                bd_set(C.edit, "pipe", "a_cyl", sess::real(bd_get(C.edit, "pipe", "a_top", 0.04) / 2));
            if (!i && bd_get(C.edit, "pipe", "a_top", 0) <= 0)
                bd_set(C.edit, "pipe", "a_top", sess::real(bd_get(C.edit, "pipe", "a_cyl", 0.02) * 2));
        });
    } else {                            // THE RANK: its scaling, its wind, its regulation
        ks_ = {{"bdhalve", "rank", "halve", N_("Halving"), 12, 30, false, 17, 1, [](double v) { return TF("on the {0}th", {fmt("%.0f", v)}); }},
               {"bdpress", "", "pressure", N_("Wind"), 400, 2500, true, 996, 0, [](double v) { return fmt("%.0f mm", v / 9.80665); }}};
        if (bd_get(C.base, "rank", "harmonic_from", 0) > 0)
            ks_.push_back({"bdharm", "rank", "harmonic_from", N_("Harmonic from"), 100, 3000, true, 500, 0,
                           [](double v) { return fmt("%.0f Hz", v); }});
        if (bd_get(C.base, "rank", "mouths_from", 0) > 0)
            ks_.push_back({"bdmfrom", "rank", "mouths_from", N_("Two mouths from"), 60, 2000, true, 180, 0,
                           [](double v) { return fmt("%.0f Hz", v); }});
        for (const auto &k : ks_) {
            at(cx, cy);
            bd_knob(a, k, cx, cy, ks, cw - 8);
        }
        const J *rg = C.edit.get("regulation");
        if (rg && rg->is(J::ARR) && !flag(&C.edit, "held")) {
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
        if (kind == "flue") {
            const float bw = std::min(cw - 12, IP ? 150.0f : 170.0f), bh = PH ? 36 : 44;
            at(cx, cy);
            bd_choice(a, "bdvl", cx, cy, bw, bh, T("Treble cut-up"), {T("off"), T("on")}, (int)bd_get(C.edit, "rank", "voice_lower", 1),
                      (int)bd_get(C.base, "rank", "voice_lower", 1), [&](int i) { bd_set(C.edit, "rank", "voice_lower", sess::boolean(i == 1)); });
        }
    }
}

}  // namespace nui
