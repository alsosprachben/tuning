// THE CHANNELS CARD (Ben, 2026-12-03: "a separate real-time view of channel state. The parts page
// already shows how the keyboard segments map to parts and channels"): the 16 channels as the
// engine holds them, live -- a row each: the sound its last program change chose (or, none sent,
// the part playing there, dim), then volume, expression, pan, mod wheel, the wheel, pressure,
// the pedals, the sends and the keys held. A value away from power-on lit; one just moved orange.
// A row tapped: that channel whole -- its bank and program, tuning, bend and mod ranges, mono,
// portamento, the sound controllers, and every controller it has been sent, by name.
#pragma once

#include "app.h"
#include "library.h"

namespace nui {

struct ChanUi {
    bool open = false;
    J ch;                               // (the channels: uiapi's channels_of)
    J names;                            // (each controller's name, by its number)
    int sel = -1;                       // (the channel shown whole; -1 the grid)
    bool portb = false;                 // (a two-port file's port B in use: the A / B switch shown)
    int port = 0;                       // (the port shown: 0 A, channels 1-16; 1 B, the engine's 16-31)
    std::map<std::string, std::pair<std::string, double>> was;   // (a cell's value as last seen, and when it moved)
};
static ChanUi g_ch;

inline void ch_take(const J &r)
{
    ChanUi &C = g_ch;
    const J *x = r.get("chans");
    if (!x)
        return;
    if (const J *c = x->get("channels"); c && c->is(J::ARR))
        C.ch = *c;
    if (const J *b = x->get("portb"))
        C.portb = b->d() != 0.0;
    if (const J *n = x->get("cc_names"); n && n->is(J::OBJ))
        C.names = *n;
}
inline void channels_card(App &a, bool open)
{
    ChanUi &C = g_ch;
    if (open == C.open)
        return;
    C.open = open;
    ch_take(call(a, std::string("{\"call\":\"channels\",\"open\":") + (open ? "1" : "0") + "}"));
}

// a cell's text drawn: lit away from its power-on value, orange for a moment after it moved
inline void ch_cell(App &a, const std::string &key, float cx, float y, const std::string &s, bool lit, float sz = 14)
{
    ChanUi &C = g_ch;
    const double now = ImGui::GetTime();
    auto &w = C.was[key];
    if (w.first != s) {
        if (!w.first.empty())
            w.second = now;
        w.first = s;
    }
    const bool hot = now - w.second < 0.6;
    if (hot)
        a.animate = true;
    text_c(a, a.font, sz, cx, y, hot ? OWN : lit ? LCD : SILK_DIM, s);
}
inline std::string ch_pan(int v)
{
    return v == 64 ? std::string("C") : v < 64 ? "L" + std::to_string(64 - v) : "R" + std::to_string(v - 64);
}
inline std::string ch_bend(int raw, double range)
{
    char b[24];
    snprintf(b, sizeof b, "%+.2f", raw / 8192.0 * range);
    return raw == 0 ? std::string("0") : std::string(b);
}
// the sound a channel's last program change chose (the library's name), or the part playing
// there where it heard none (dim: a part's own); "" none
inline std::string ch_sound(App &a, const J &e, bool &own)
{
    LibUi &L = g_lib;
    const int prog = (int)num(&e, "prog", -1), c = (int)num(&e, "ch");
    bool dr = num(&e, "drums") != 0;
    for (int r = 0; c >= 16 && r < nparts(a); r++)      // (port B's: a drum set where its part is one -- B10's)
        dr = dr || ((int)num(part(a, r), "channel", -1) == c && flag(part(a, r), "drums"));
    own = prog < 0;
    if (prog >= 0) {
        const int var = std::max(0, (int)num(&e, "var", 0));
        const Patch *best = nullptr;
        for (const Patch &p : L.patches)
            if (p.drums == dr && p.program == prog && (p.variation == var || (!best && p.variation == 0)))
                best = &p;
        return best ? best->name : (dr ? TF("drum set {0}", {std::to_string(prog + 1)}) : TF("program {0}", {std::to_string(prog)}));
    }
    for (int r = 0; r < nparts(a); r++) {
        const J *p = part(a, r);
        const int pc = (int)num(p, "channel", -1);
        if (pc == c || (pc < 0 && c < 16 && flag(p, "drums") == (c == 9)))
            return str(p, "name");
    }
    return "";
}

inline void ch_whole(App &a, int c, float X0, float X1, float Y0, float YB);

inline void draw_channels(App &a)
{
    ChanUi &C = g_ch;
    LibUi &L = g_lib;
    if (!L.loaded)
        lib_load(a);
    if (!C.open)
        channels_card(a, true);
    const bool IP = a.tab, PH = a.ph;
    if (a.strip) {                      // (the strip's own layout asked for)
        a.tight_req = true;
        a.tight_card = a.card;
    }
    const float X0 = PH ? 14 : IP ? 20 : 34, X1 = IP ? (PH ? card_x1(a) : 1113) : 1886, HY = PH ? 120 : IP ? 224 : 356;
    const float Y0 = PH ? 150 : IP ? 256 : 394, YB = card_y1(a) - (PH ? 4 : IP ? 12 : 20);
    const float TX = heading(a, X0, HY, T("CHANNELS"), "channels");
    if (!C.ch.is(J::ARR) || C.ch.a.size() < 16) {
        text(a, a.font, 21, X0, Y0 + 10, SILK_DIM, T("Reading the channels\xe2\x80\xa6"));
        return;
    }
    if (!C.portb || C.ch.a.size() < 32)
        C.port = 0;
    if (C.sel >= 0 && C.sel < (int)C.ch.a.size()) {
        ch_whole(a, C.sel, X0, X1, Y0, YB);
        if (button(a, "chback", X1 - (PH ? 120 : 150), PH ? 112 : HY - 8, PH ? 120 : 150, PH ? 34 : 40, T("ALL CHANNELS")))
            C.sel = -1;
        return;
    }
    text(a, a.font, 14, TX, HY + 1, SILK_DIM, PH ? std::string(T("tap a channel for all of it"))
                                                 : std::string(T("as the engine holds each one, live; tap a channel for all of it")));
    // THE COLUMNS: what each layout has room for (the phone's the essentials)
    enum { C_VOL, C_EXP, C_PAN, C_MOD, C_BEND, C_PRESS, C_SUS, C_SOST, C_SOFT, C_PORTA, C_REV, C_CHO, C_DLY, C_MONO, C_HELD };
    static const char *HEAD[] = {N_("VOL"), N_("EXPR"), N_("PAN"), N_("MOD"), NC_("col", "BEND"), N_("PRESS"), N_("SUST"), N_("SOST"),
                                 N_("SOFT"), N_("PORTA"), N_("REV"), N_("CHO"), N_("DLY"), N_("MONO"), N_("KEYS")};
    std::vector<int> cols;
    if (PH)
        cols = {C_VOL, C_EXP, C_PAN, C_MOD, C_BEND, C_SUS, C_REV, C_CHO, C_HELD};
    else if (IP)
        cols = {C_VOL, C_EXP, C_PAN, C_MOD, C_BEND, C_PRESS, C_SUS, C_SOFT, C_REV, C_CHO, C_DLY, C_HELD};
    else
        cols = {C_VOL, C_EXP, C_PAN, C_MOD, C_BEND, C_PRESS, C_SUS, C_SOST, C_SOFT, C_PORTA, C_REV, C_CHO, C_DLY, C_MONO, C_HELD};
    const float CW = PH ? 36 : IP ? 60 : 72, SW = PH ? 230 : IP ? 300 : 420, NW = PH ? 30 : 50;
    // (the strip's, App::tight: eight channels a view, the other eight by its arrows)
    const bool TI = a.tight;
    static int chpg = 0;
    const int nr = TI ? 8 : 16, c0 = (TI ? chpg * 8 : 0) + 16 * C.port;
    if (C.portb && C.ch.a.size() >= 32) {       // (THE PORT: a two-port file's B beside A)
        const float bw = 52, bx = X1 - 2 * bw - (TI ? 100 : 0), by = TI ? 110 : PH ? 112 : HY - 8, bh = TI ? 36 : PH ? 34 : 40;
        if (button(a, "chpa", bx, by, bw, bh, "A", C.port == 0))
            C.port = 0;
        if (button(a, "chpb", bx + bw, by, bw, bh, "B", C.port == 1))
            C.port = 1;
    }
    if (TI) {
        if (button(a, "chpl", X1 - 92, 110, 44, 36, "\xe2\x97\x80", false, chpg > 0, 21))
            chpg = 0;
        if (button(a, "chpr", X1 - 44, 110, 44, 36, "\xe2\x96\xb6", false, chpg < 1, 21))
            chpg = 1;
    }
    const float hh = PH ? 18 : IP ? 26 : 34, rh = (YB - Y0 - hh) / nr;
    const float sz = 14;
    look::tray(a, X0, Y0, X1 - X0, YB - Y0, 9);
    const float vx0 = X0 + NW + SW;     // (the values' columns, spread over what is left)
    const float cw = std::max(CW, (X1 - 8 - vx0) / (float)cols.size());
    text_c(a, a.bold, sz, X0 + NW / 2 + 4, Y0 + (hh - a.lh(sz)) / 2, SILK, T("CH"));
    text(a, a.bold, sz, X0 + NW + 8, Y0 + (hh - a.lh(sz)) / 2, SILK, T("SOUND"));
    for (size_t j = 0; j < cols.size(); j++)
        text_c(a, a.bold, sz, vx0 + (j + 0.5f) * cw, Y0 + (hh - a.lh(sz)) / 2, SILK,
               fit(a, a.bold, sz, cols[j] == C_BEND ? TC("col", "BEND") : std::string(T(HEAD[cols[j]])), cw - 4));
    for (int c = c0; c < c0 + nr; c++) {
        const J &e = C.ch.a[(size_t)c];
        const float ry = Y0 + hh + (c - c0) * rh, ty = ry + (rh - a.lh(sz)) / 2;
        rect(a, X0 + 6, ry, X1 - X0 - 12, 1, IM_COL32(0x2c, 0x30, 0x35, 255), 0);
        // (the row a key: that channel whole)
        ImGui::SetCursorScreenPos(P(a, X0, ry));
        ImGui::PushID(c);
        if (ImGui::InvisibleButton("chrow", ImVec2((X1 - X0) * a.k, rh * a.k)))
            C.sel = c;
        const bool hov = ImGui::IsItemHovered();
        ImGui::PopID();
        if (hov && !PH)
            rect(a, X0 + 4, ry + 1, X1 - X0 - 8, rh - 2, IM_COL32(0x2e, 0x32, 0x37, 255), 3);
        const bool held = num(&e, "held") > 0;
        text_c(a, a.bold, sz, X0 + NW / 2 + 4, ty, held ? OWN : SILK, c < 16 ? std::to_string(c + 1) : "B" + std::to_string(c - 15));
        bool own = false;
        const std::string snd = ch_sound(a, e, own);
        ch_cell(a, "s" + std::to_string(c), X0 + NW + 8 + text_w(a, a.font, sz, fit(a, a.font, sz, snd, SW - 16)) / 2, ty,
                fit(a, a.font, sz, snd, SW - 16), !own);
        const int k = c;
        auto cc = [&](int n, int d) { const J *m = e.get("cc"); const J *x = m ? m->get(std::to_string(n).c_str()) : nullptr; return x ? (int)x->d() : d; };
        for (size_t j = 0; j < cols.size(); j++) {
            const float cx = vx0 + (j + 0.5f) * cw;
            const std::string key = std::to_string(k) + "." + std::to_string(cols[j]);
            const int vol = (int)num(&e, "vol", 100), ex = (int)num(&e, "expr", 127), pan = (int)num(&e, "pan", 64);
            switch (cols[j]) {
            case C_VOL: ch_cell(a, key, cx, ty, std::to_string(vol), vol != 100); break;
            case C_EXP: ch_cell(a, key, cx, ty, std::to_string(ex), ex != 127); break;
            case C_PAN: ch_cell(a, key, cx, ty, ch_pan(pan), pan != 64); break;
            case C_MOD: ch_cell(a, key, cx, ty, std::to_string(cc(1, 0)), cc(1, 0) != 0); break;
            case C_BEND: {
                const int b = (int)num(&e, "bend");
                ch_cell(a, key, cx, ty, ch_bend(b, num(&e, "range", 2)), b != 0);
                break;
            }
            case C_PRESS: ch_cell(a, key, cx, ty, std::to_string((int)num(&e, "press")), num(&e, "press") != 0); break;
            case C_SUS: ch_cell(a, key, cx, ty, std::to_string((int)num(&e, "sus")), num(&e, "sus") != 0); break;
            case C_SOST: ch_cell(a, key, cx, ty, cc(66, 0) >= 64 ? T("ON") : "-", cc(66, 0) >= 64); break;
            case C_SOFT: ch_cell(a, key, cx, ty, num(&e, "soft") != 0 ? T("ON") : "-", num(&e, "soft") != 0); break;
            case C_PORTA: ch_cell(a, key, cx, ty, num(&e, "porta") != 0 ? std::to_string((int)num(&e, "porta_t")) : "-", num(&e, "porta") != 0); break;
            case C_REV: ch_cell(a, key, cx, ty, std::to_string((int)num(&e, "rev")), num(&e, "rev") != 40); break;
            case C_CHO: ch_cell(a, key, cx, ty, std::to_string((int)num(&e, "cho")), num(&e, "cho") != 0); break;
            case C_DLY: ch_cell(a, key, cx, ty, std::to_string((int)num(&e, "dly")), num(&e, "dly") != 0); break;
            case C_MONO: ch_cell(a, key, cx, ty, num(&e, "mono") != 0 ? T("ON") : "-", num(&e, "mono") != 0); break;
            case C_HELD: ch_cell(a, key, cx, ty, held ? std::to_string((int)num(&e, "held")) : "-", held); break;
            }
        }
    }
}

// ONE CHANNEL WHOLE: its sound, then label-value pairs in columns, then every controller it has
// been sent, by number and name
inline void ch_whole(App &a, int c, float X0, float X1, float Y0, float YB)
{
    ChanUi &C = g_ch;
    const J &e = C.ch.a[(size_t)c];
    const bool PH = a.ph, IP = a.tab;
    const float sz = 14, lh = a.lh(sz) + (PH ? 2 : IP ? 4 : 8);
    look::tray(a, X0, Y0, X1 - X0, YB - Y0, 9);
    bool own = false;
    const std::string snd = ch_sound(a, e, own);
    const int prog = (int)num(&e, "prog", -1);
    float y = Y0 + 8;
    text(a, a.bold, 21, X0 + 12, y, LCD, fit(a, a.bold, 21, TF("channel {0}", {c < 16 ? std::to_string(c + 1) : "B" + std::to_string(c - 15)}) + " \xc2\xb7 " +
                                                              (snd.empty() ? std::string("-") : snd), X1 - X0 - 24));
    y += a.lh(21) + (PH ? 4 : 10);
    const std::string from = prog < 0 ? std::string(T("no program change heard: the part's own"))
                                      : TF("program {0}, bank {1} / {2}", {std::to_string(prog), std::to_string((int)num(&e, "msb")),
                                                                          std::to_string((int)num(&e, "lsb"))}) +
                                            (num(&e, "drums") != 0 ? std::string(" \xc2\xb7 ") + T("drums") : std::string());
    text(a, a.font, sz, X0 + 12, y, SILK_DIM, fit(a, a.font, sz, from, X1 - X0 - 24));
    y += lh;
    auto cc = [&](int n, int d) { const J *m = e.get("cc"); const J *x = m ? m->get(std::to_string(n).c_str()) : nullptr; return x ? (int)x->d() : d; };
    char b[64];
    std::vector<std::pair<std::string, std::string>> kv;
    kv.push_back({T("volume"), std::to_string((int)num(&e, "vol", 100))});
    kv.push_back({T("expression"), std::to_string((int)num(&e, "expr", 127))});
    kv.push_back({T("pan"), ch_pan((int)num(&e, "pan", 64))});
    kv.push_back({T("mod wheel"), std::to_string(cc(1, 0))});
    snprintf(b, sizeof b, "%s (\xc2\xb1%g)", ch_bend((int)num(&e, "bend"), num(&e, "range", 2)).c_str(), num(&e, "range", 2));
    kv.push_back({T("bend (range)"), b});
    kv.push_back({T("pressure"), std::to_string((int)num(&e, "press"))});
    kv.push_back({T("sustain"), std::to_string((int)num(&e, "sus"))});
    kv.push_back({T("sostenuto"), cc(66, 0) >= 64 ? T("on") : T("off")});
    kv.push_back({T("soft"), num(&e, "soft") != 0 ? T("on") : T("off")});
    kv.push_back({T("portamento (time)"), (num(&e, "porta") != 0 ? std::string(T("on")) : std::string(T("off"))) + " (" +
                                              std::to_string((int)num(&e, "porta_t")) + ")"});
    kv.push_back({T("reverb"), std::to_string((int)num(&e, "rev"))});
    kv.push_back({T("chorus"), std::to_string((int)num(&e, "cho"))});
    kv.push_back({T("delay"), std::to_string((int)num(&e, "dly"))});
    kv.push_back({T("mono"), num(&e, "mono") != 0 ? T("on") : T("off")});
    snprintf(b, sizeof b, "%+g c \xc2\xb7 %+d st", num(&e, "fine"), (int)num(&e, "coarse"));
    kv.push_back({T("tuning"), b});
    const double mr = num(&e, "modr", -1);
    kv.push_back({T("mod range"), mr < 0 ? std::string("-") : std::to_string((int)mr) + " c"});
    kv.push_back({T("keys held"), std::to_string((int)num(&e, "held"))});
    static const char *SND[8] = {N_("resonance"), N_("release"), N_("attack"), N_("brightness"), N_("decay"), N_("vibrato rate"),
                                 N_("vibrato depth"), N_("vibrato delay")};
    const J *sn = e.get("snd");
    for (int i = 0; i < 8; i++) {
        const int v = sn && sn->is(J::ARR) && i < (int)sn->a.size() ? (int)sn->a[(size_t)i].d() : 64;
        snprintf(b, sizeof b, "%+d", v - 64);
        kv.push_back({T(SND[i]), v == 64 ? std::string("-") : std::string(b)});
    }
    const int ncol = PH ? 3 : 4;
    const float colw = (X1 - X0 - 24) / ncol;
    const int per = ((int)kv.size() + ncol - 1) / ncol;
    for (size_t i = 0; i < kv.size(); i++) {
        const float x = X0 + 12 + (float)(i / per) * colw, yy = y + (float)(i % per) * lh;
        text(a, a.font, sz, x, yy, SILK_DIM, fit(a, a.font, sz, kv[i].first, colw * 0.58f));
        ch_cell(a, "w" + std::to_string(c) + "." + std::to_string(i), x + colw * 0.6f + text_w(a, a.font, sz, kv[i].second) / 2, yy,
                kv[i].second, true, sz);
    }
    y += per * lh + (PH ? 4 : 12);
    // EVERY CONTROLLER SENT
    text(a, a.bold, sz, X0 + 12, y, SILK, T("EVERY CONTROLLER IT HAS BEEN SENT"));
    y += lh;
    const J *m = e.get("cc");
    std::vector<std::pair<int, int>> sent;
    if (m && m->is(J::OBJ))
        for (const auto &kvp : m->o)
            sent.push_back({atoi(kvp.first.c_str()), (int)kvp.second.d()});
    std::sort(sent.begin(), sent.end());
    if (sent.empty()) {
        text(a, a.font, sz, X0 + 12, y, SILK_DIM, T("none since the start, or since a reset"));
        return;
    }
    const int cn = PH ? 4 : IP ? 4 : 6;
    const float cwid = (X1 - X0 - 24) / cn;
    const int rows = std::max(1, (int)((YB - 6 - y) / lh));
    for (size_t i = 0; i < sent.size(); i++) {
        const int r = (int)i % rows, col = (int)i / rows;
        if (col >= cn) {
            text(a, a.font, sz, X1 - 12 - text_w(a, a.font, sz, "\xe2\x80\xa6"), YB - lh, SILK_DIM, "\xe2\x80\xa6");
            break;
        }
        const float x = X0 + 12 + col * cwid, yy = y + r * lh;
        const J *nm = C.names.get(std::to_string(sent[i].first).c_str());
        const std::string lab = "CC" + std::to_string(sent[i].first) + (nm && nm->is(J::STR) ? " " + nm->s : std::string());
        text(a, a.font, sz, x, yy, SILK_DIM, fit(a, a.font, sz, lab, cwid * 0.8f));
        ch_cell(a, "c" + std::to_string(c) + "." + std::to_string(sent[i].first), x + cwid * 0.88f, yy, std::to_string(sent[i].second), true, sz);
    }
}

}  // namespace nui
