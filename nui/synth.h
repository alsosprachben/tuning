// THE SYNTH CARD (the retired web interface's): the part's synth as the Messenger's panel
// lays it out -- its sections in columns (LFO 1 with the left hand under
// it, the oscillators, mixer, filter, envelopes, delay), each control at its
// place ("row.col[.rows]" in the engine's knob table). A knob, a wave knob
// with its scope, a switch or a segmented one; the engine answers each move
// with its words; a double-tap gives the patch's back; a changed control's
// value is its own colour. LAYER A / B where the patch has two.
#pragma once

#include <functional>

#include "app.h"
#include "widgets.h"

namespace nui {

// THE KNOB TABLE (hello's "knobs"): what each control is
struct Knob {
    int knob = 0, at = 0, row = 1, col = 1, rows = 1;
    std::string column, generic, kind;
    bool centred = false;
    std::vector<double> steps;
    std::vector<std::string> words;
};

struct SynthUi {
    bool loaded = false;
    std::vector<Knob> knobs;
    J synth;                            // ({row, layer, layers, pn[knob], text[i], own[knob]})
    int layer = 0, for_row = -1;
    std::map<int, std::string> text;   // (a knob's words, as the engine last answered a move)
};
static SynthUi g_syn;

// THE WAVES, as the engine makes them (kit.js's Wave: moog.py _osc_parts, _sub_cached)
static const double W_TRI = 0.335, W_SAW = 0.5, W_SQUARE = 0.68, W_FOLD_MAX = 5, W_PULSE_MIN = 0.025, W_SUB_SQUARE = 0.3,
                    W_SUB_PULSE_MIN = 0.0033;
inline double w_reflect(double x)
{
    x = std::fmod(std::fmod(x + 1, 4) + 4, 4);
    return x <= 2 ? x - 1 : 3 - x;
}
inline double w_tri(double x) { return x < 0.5 ? -1 + 4 * x : 3 - 4 * x; }
inline double w_pulse(double d, double c, double x) { return x >= c - d / 2 && x < c + d / 2 ? 1 : -1; }
inline double w_osc(double s, double x)
{
    if (s < W_TRI)
        return w_reflect((1 + (W_FOLD_MAX - 1) * (W_TRI - s) / W_TRI) * w_tri(x));
    if (s < W_SAW) {
        const double a = (s - W_TRI) / (W_SAW - W_TRI);
        return (1 - a) * w_tri(x) + a * (-1 + 2 * x);
    }
    if (s < W_SQUARE) {
        const double a = (s - W_SAW) / (W_SQUARE - W_SAW);
        return (1 - a) * (-1 + 2 * x) + a * w_pulse(0.5, 0.75, x);
    }
    return w_pulse(0.5 - (0.5 - W_PULSE_MIN) * (s - W_SQUARE) / (1 - W_SQUARE), 0.75, x);
}
inline double w_sub(double s, double x)
{
    if (s < W_SUB_SQUARE) {
        const double a = s / W_SUB_SQUARE;
        return (1 - a) * w_tri(x) + a * w_pulse(0.5, 0.5, x);
    }
    return w_pulse(0.5 - (0.5 - W_SUB_PULSE_MIN) * (s - W_SUB_SQUARE) / (1 - W_SUB_SQUARE), 0.5, x);
}
// (two periods across the scope, fine enough for a 2% pulse)
inline void scope(App &a, float x, float y, float w, float h, bool sub, double s)
{
    rect(a, x, y, w, h, IM_COL32(0x15, 0x17, 0x1a, 255), 4);
    dl()->AddLine(P(a, x + 2, y + h / 2), P(a, x + w - 2, y + h / 2), IM_COL32(0x33, 0x36, 0x3a, 255), 1);
    const int N = 400;
    dl()->PathClear();
    for (int i = 0; i <= N; i++) {
        const double ph = std::fmod(2.0 * i / N, 1.0);
        const double v = sub ? w_sub(s, i == N ? 0.9999 : ph) : w_osc(s, i == N ? 0.9999 : ph);
        dl()->PathLineTo(ImVec2(a.org.x + (x + 3 + (float)i / N * (w - 6)) * a.k,
                                a.org.y + (y + h / 2 - (float)v * (h / 2 - 4)) * a.k));
    }
    dl()->PathStroke(LCD, 0, 1.5f * a.k);
}

inline void syn_load(App &a)
{
    SynthUi &Y = g_syn;
    Y.loaded = true;
    J h = call(a, "{\"call\":\"hello\"}");
    if (const J *ks = h.get("knobs"); ks && ks->is(J::ARR))
        for (const J &x : ks->a) {
            Knob k;
            k.knob = (int)num(&x, "knob");
            k.at = (int)num(&x, "at");
            k.column = str(&x, "column");
            k.generic = str(&x, "generic");
            k.kind = str(&x, "kind");
            k.centred = flag(&x, "centred");
            sscanf(str(&x, "group").c_str(), "%d.%d.%d", &k.row, &k.col, &k.rows);
            if (const J *st = x.get("steps"); st && st->is(J::ARR))
                for (const J &v : st->a)
                    k.steps.push_back(v.d());
            if (const J *ws = x.get("words"); ws && ws->is(J::ARR))
                for (const J &v : ws->a)
                    k.words.push_back(v.is(J::STR) ? v.s : "");
            Y.knobs.push_back(k);
        }
}
inline void syn_refresh(App &a)
{
    SynthUi &Y = g_syn;
    J r = call(a, "{\"call\":\"synth\",\"row\":" + std::to_string(a.row) + ",\"layer\":" + std::to_string(Y.layer) + "}");
    if (const J *s = r.get("synth")) {
        Y.synth = *s;
        Y.for_row = a.row;
        Y.text.clear();
    }
}
inline double syn_pn(App &a, const Knob &k)
{
    const std::string key = "syn" + std::to_string(g_syn.layer) + ":" + std::to_string(k.knob);
    auto it = a.hold.find(key);
    if (it != a.hold.end() && ImGui::GetTime() < it->second.second)
        return it->second.first;
    const J *pn = g_syn.synth.get("pn");
    return pn && pn->is(J::ARR) && k.knob < (int)pn->a.size() ? pn->a[(size_t)k.knob].d() : 0.0;
}
inline bool syn_own(const Knob &k)
{
    const J *o = g_syn.synth.get("own");
    return o && o->is(J::ARR) && k.knob < (int)o->a.size() && o->a[(size_t)k.knob].d() != 0;
}
inline void syn_set(App &a, const Knob &k, int i, double v)
{
    a.hold["syn" + std::to_string(g_syn.layer) + ":" + std::to_string(k.knob)] = {v, ImGui::GetTime() + 0.6};
    J r = call(a, "{\"call\":\"synth_set\",\"row\":" + std::to_string(a.row) + ",\"layer\":" + std::to_string(g_syn.layer) +
                      ",\"knob\":" + std::to_string(k.knob) + ",\"v\":" + jnum(v) + "}");
    if (const J *t = r.get("text"); t && t->is(J::STR))
        g_syn.text[i] = t->s;
    // (marked changed at once: the engine's own mark comes with the next push)
    J &own = g_syn.synth.o["own"];
    if (own.is(J::ARR) && k.knob < (int)own.a.size())
        own.a[(size_t)k.knob] = sess::integer(1);
}
inline void syn_forget(App &a, const Knob &k)
{
    call(a, "{\"call\":\"synth_forget\",\"row\":" + std::to_string(a.row) + ",\"layer\":" + std::to_string(g_syn.layer) +
                ",\"knob\":" + std::to_string(k.knob) + "}");
    a.hold.erase("syn" + std::to_string(g_syn.layer) + ":" + std::to_string(k.knob));
    syn_refresh(a);
}

// A SWITCH (off / on): a pill; a tap flips it, a double-tap the patch's
inline int toggle(App &a, const char *id, float cx, float cy, bool on, const std::string &label, bool own, float lw = 0)
{
    float dummy = 0;
    const int f = gesture(a.K, id, P(a, cx - 32, cy - 18), P(a, cx + 32, cy + 34), dummy, Range());
    look::switch_(a, cx, cy, on);
    label_c(a, a.bold, 14, cx, cy + 20, own ? OWN : SILK_DIM, label, lw);
    return f;
}
// SEGMENTS: one of the words lit; vertical where they are many or long
inline int segments(App &a, const std::string &id, float cx, float cy, const std::vector<std::string> &words, int sel,
                    const std::string &label, bool own, int &picked, float lw = 0, float xmin = -1e9f, float xmax = 1e9f)
{
    bool vert = words.size() > (a.ph ? 3u : 2u);
    for (const auto &w : words)
        vert = vert || w.size() > 6;
    float maxw = 0;
    for (const auto &w : words)
        maxw = std::max(maxw, text_w(a, a.font, 14, w));
    // (a row too wide for its cell stacks)
    vert = vert || (lw > 0 && std::max(40.0f, maxw + 16) * words.size() > lw);
    const float bw = std::max(vert ? 54.0f : 40.0f, maxw + 16), bh = vert ? (a.tab ? 30 : 23) : (a.tab ? 44 : 38);   // (the iPad's taller: fingers)
    const int n = (int)words.size();
    const float W = vert ? bw : bw * n, H = vert ? bh * n : bh, y0 = cy - H / 2;
    // (kept within its section; a stack wider than its cell clear of the one before)
    const float x0 = std::max(xmin, std::min(cx - W / 2, xmax - W));
    cx = x0 + W / 2;
    picked = -1;
    int flags = 0;
    for (int i = 0; i < n; i++) {
        const float x = vert ? x0 : x0 + i * bw, y = vert ? y0 + i * bh : y0;
        const std::string bid = id + "_" + std::to_string(i);
        float dummy = 0;
        const int f = gesture(a.K, bid.c_str(), P(a, x, y), P(a, x + bw, y + bh), dummy, Range());
        if (f & K_TAP)
            picked = i;
        flags |= f;
        rect(a, x, y, bw - 1, bh - 1, i == sel ? (own ? OWN : SILK) : IM_COL32(0x2a, 0x2e, 0x33, 255), 3);
        text_c(a, a.font, 14, x + bw / 2, y + (bh - 14) / 2, i == sel ? PANEL : SILK_DIM, words[(size_t)i]);
    }
    label_c(a, a.bold, 14, cx, y0 + H + 6, own ? OWN : SILK_DIM, label, lw);
    return flags;
}

// ONE CONTROL of the synth's, centred at (ccx, ccy) in a cell cellw wide (its stack's left cl,
// the section's left gx and right xmax): a switch, segments, or a knob (a wave's with its scope)
inline void syn_ctl(App &a, size_t i, float ccx, float ccy, float cellw, float cl, float gx, float xmax)
{
    SynthUi &Y = g_syn;
    const Knob &k = Y.knobs[i];
    const bool own = syn_own(k);
    const std::string id = "k" + std::to_string(k.knob);
    const double pn = syn_pn(a, k);
    const J *tx = Y.synth.get("text");
    std::string words = Y.text.count((int)i) ? Y.text[(int)i]
                        : tx && tx->is(J::ARR) && i < tx->a.size() && tx->a[i].is(J::STR) ? tx->a[i].s : "";
    if (!k.steps.empty()) {
        // a switch: off/on a pill; else segments
        int sel = 0;
        for (size_t s = 0; s < k.steps.size(); s++)
            if (std::fabs(k.steps[s] - pn) < 1e-6)
                sel = (int)s;
        std::string label = k.generic;
        for (char &ch : label)
            ch = (char)toupper((unsigned char)ch);
        if (k.steps.size() == 2 && k.words.size() == 2 && k.words[0] == "off" && k.words[1] == "on") {
            const int f = toggle(a, id.c_str(), ccx, ccy - 10, sel == 1, label, own, cellw - 24);
            if (f & K_RESET)
                syn_forget(a, k);
            else if (f & K_TAP)
                syn_set(a, k, (int)i, k.steps[sel == 1 ? 0 : 1]);
        } else {
            int picked;
            // (a stack wider than its cell starts at its cell's left, so it clears the control before)
            const int f = segments(a, id, ccx, ccy - 10, k.words, sel, label, own, picked, a.ph ? cellw - 8 : cellw - 24,
                                   k.words.size() > 2 ? cl : gx, xmax);
            if (f & K_RESET)
                syn_forget(a, k);
            else if (picked >= 0 && picked != sel)
                syn_set(a, k, (int)i, k.steps[(size_t)picked]);
        }
        return;
    }
    // a knob: a wave's with its scope; the cutoff big
    const bool wave = k.kind == "wave" || k.kind == "subwave", big = k.kind == "hz";
    float v01 = (float)pn;
    std::vector<float> det;
    if (k.kind == "wave")
        det = {(float)W_TRI, (float)W_SAW, (float)W_SQUARE};
    else if (k.kind == "subwave")
        det = {(float)W_SUB_SQUARE};
    else if (k.centred)
        det = {0.5f};
    const float size = std::max(a.tab ? 44.0f : 0.0f, big ? std::min(110.0f, cellw * 0.8f) : std::min(56.0f, cellw * 0.6f));   // (44 points the least on the iPad)
    float ky = ccy - (big ? 20 : 14);
    if (wave) {
        const float sw = std::min(96.0f, cellw - 10);
        scope(a, ccx - sw / 2, ky - size / 2 - 50, sw, 36, k.kind == "subwave", pn);
        ky += 12;
    }
    std::string label = k.generic;
    for (char &ch : label)
        ch = (char)toupper((unsigned char)ch);
    const int f = knob(a, id.c_str(), ccx, ky, size, v01, label, words, k.centred, det, cellw - 24, own);
    if (f & K_CHANGED)
        syn_set(a, k, (int)i, v01);
    if (f & K_RESET)
        syn_forget(a, k);
}

// A CONTROL's LEAST WIDTH on the phone's line: a knob's, a wave's (its scope), the cutoff's;
// a switch's; segments in a row (three short words at most) or stacked
inline float syn_minw(App &a, const Knob &k)
{
    if (k.steps.empty())
        return k.kind == "wave" || k.kind == "subwave" ? 84 : k.kind == "hz" ? 96 : 68;
    if (k.steps.size() == 2 && k.words.size() == 2 && k.words[0] == "off" && k.words[1] == "on")
        return 68;
    float maxw = 0;
    bool vert = k.words.size() > 3;
    for (const auto &w : k.words) {
        maxw = std::max(maxw, text_w(a, a.font, 14, w));
        vert = vert || w.size() > 6;
    }
    const float bw = std::max(vert ? 54.0f : 40.0f, maxw + 16);
    return (vert ? bw : bw * k.words.size()) + 10;
}

// THE PHONE's SYNTH PAGE: its sections side by side, each a tray the page's height; a
// section's iPad rows laid along a line (the phone short, wide), a line or two of them --
// each control as wide as it needs, the rest shared; its rows' groups named, a rule between
inline void syn_phone_page(App &a, int page)
{
    SynthUi &Y = g_syn;
    struct Sec {
        const char *name;
        std::vector<std::vector<int>> lines;        // (each line: the iPad's rows along it)
    };
    static const std::vector<std::vector<Sec>> PP = {
        {{N_("Oscillators"), {{1, 2, 3}}}},     // (the engine's section names, compared; translated where drawn)
        {{N_("Mixer"), {{1, 2}}}, {N_("Filter"), {{1, 2, 3}}}},
        {{N_("Envelopes"), {{1, 2}, {3}}}},
        {{N_("LFO 1"), {{1, 2, 3}}}, {N_("Left hand"), {{1, 2}}}},
        {{N_("Delay"), {{1, 2, 3, 4}}}}};
    auto group = [](const std::string &sec, int row) -> const char * {
        if (sec == "Oscillators")
            return row == 1 ? T("OSC 1") : row == 2 ? T("OSC 2") : "1\xe2\x86\x92" "2";
        if (sec == "Envelopes")
            return row == 1 ? T("FILTER") : row == 2 ? T("AMPLIFIER") : "";
        return "";
    };
    const auto &secs = PP[(size_t)std::max(0, std::min(page, (int)PP.size() - 1))];
    struct Cell {
        size_t i;
        int row;
        float w;
    };
    std::vector<std::vector<std::vector<Cell>>> cells(secs.size());
    std::vector<float> need(secs.size(), 0);
    for (size_t s = 0; s < secs.size(); s++)
        for (const auto &line : secs[s].lines) {
            std::vector<Cell> cl;
            float sum = 0;
            for (int r : line) {
                std::vector<size_t> ks;
                for (size_t i = 0; i < Y.knobs.size(); i++)
                    if (Y.knobs[i].column == secs[s].name && Y.knobs[i].row == r)
                        ks.push_back(i);
                std::sort(ks.begin(), ks.end(), [&](size_t x, size_t y) { return Y.knobs[x].col < Y.knobs[y].col; });
                for (size_t i : ks) {
                    const float w = syn_minw(a, Y.knobs[i]);
                    cl.push_back({i, r, w});
                    sum += w;
                }
            }
            cells[s].push_back(cl);
            need[s] = std::max(need[s], sum + 12);
        }
    const float X0 = 14, X1 = 818, gap = 6, top = 160, bottom = card_y1(a);
    float tot = 0;
    for (float n : need)
        tot += n;
    const float avail = X1 - X0 - gap * (secs.size() - 1);
    float cx0 = X0;
    for (size_t s = 0; s < secs.size(); s++) {
        const float cw = avail * need[s] / std::max(1.0f, tot);
        look::tray(a, cx0, top, cw, bottom - top, 8);
        a.lab_x0 = cx0 + 4;
        a.lab_x1 = cx0 + cw - 4;
        std::string up = T(secs[s].name);
        for (char &ch : up)
            ch = (char)toupper((unsigned char)ch);
        heading(a, cx0 + 12, top + 10, up, std::string("synth:") + secs[s].name);
        const size_t nl = cells[s].size();
        const float gy = top + 34, lh = (bottom - top - 40) / std::max<size_t>(1, nl);
        for (size_t li = 0; li < nl; li++) {
            const auto &cl = cells[s][li];
            float sum = 0;
            for (const Cell &c : cl)
                sum += c.w;
            const float gx = cx0 + 6, gw = cw - 12, k = sum > 0 ? gw / sum : 1, ly = gy + li * lh;
            if (li > 0)
                rect(a, cx0 + 10, ly - 2, cw - 20, 1, IM_COL32(0x33, 0x36, 0x3a, 255), 0);
            float x = gx;
            int prow = -1;
            bool named = false;
            for (const Cell &c : cl) {
                const float w = c.w * k;
                if (c.row != prow) {            // (a new row's group: a rule before it, its name over it)
                    if (prow >= 0)
                        rect(a, x - 1, ly + 6, 1, lh - 12, IM_COL32(0x33, 0x36, 0x3a, 255), 0);
                    const char *g = group(secs[s].name, c.row);
                    if (*g) {
                        text(a, a.bold, 14, x + 6, ly + 2, SILK_DIM, g);
                        named = true;
                    }
                    prow = c.row;
                }
                syn_ctl(a, c.i, x + w / 2, ly + lh / 2 + (named ? 6 : 0), w, x, gx, gx + gw);
                x += w;
            }
        }
        cx0 += cw + gap;
        a.lab_x0 = a.lab_x1 = 0;
    }
}

// THE STRIP's SYNTH PAGES (App::tight): a line of controls each, at the phone's own sizes --
// a section's rows cut where the area's width ends, the Oscillators' and the Envelopes' rows
// pages of their own; the page chosen from a menu of them all, one key in the head
struct SynPage {
    std::string name;
    std::vector<size_t> ks;
    std::vector<float> w;
};
inline float syn_tminw(App &a, const Knob &k)
{
    if (k.steps.empty())
        return k.kind == "wave" || k.kind == "subwave" ? 104 : k.kind == "hz" ? 112 : 96;
    return std::max(84.0f, syn_minw(a, k) + 8);
}
inline std::vector<SynPage> syn_tight_pages(App &a, float avail)
{
    SynthUi &Y = g_syn;
    static const char *SECS[] = {N_("Oscillators"), N_("Mixer"), N_("Filter"), N_("Envelopes"), N_("LFO 1"), N_("Left hand"), N_("Delay")};
    std::vector<SynPage> pages;
    for (const char *sec : SECS) {
        std::vector<size_t> ks;
        for (size_t i = 0; i < Y.knobs.size(); i++)
            if (Y.knobs[i].column == sec)
                ks.push_back(i);
        std::sort(ks.begin(), ks.end(), [&](size_t x, size_t y) {
            return Y.knobs[x].row != Y.knobs[y].row ? Y.knobs[x].row < Y.knobs[y].row : Y.knobs[x].col < Y.knobs[y].col;
        });
        std::string up = T(sec);
        for (char &ch : up)
            ch = (char)toupper((unsigned char)ch);
        const std::string s = sec;
        SynPage cur;
        float sum = 0;
        for (size_t i : ks) {
            const int row = Y.knobs[i].row;
            const std::string g = s == "Oscillators" ? (row == 1 ? T("OSC 1") : row == 2 ? T("OSC 2") : "1\xe2\x86\x92" "2")
                                  : s == "Envelopes" && row <= 2 ? (row == 1 ? T("FILTER ENV") : T("AMP ENV")) : up;
            const float w = syn_tminw(a, Y.knobs[i]);
            if (!cur.ks.empty() && (g != cur.name || sum + w > avail)) {
                pages.push_back(cur);
                cur = SynPage();
                sum = 0;
            }
            cur.name = g;
            cur.ks.push_back(i);
            cur.w.push_back(w);
            sum += w;
        }
        if (!cur.ks.empty())
            pages.push_back(cur);
    }
    // (a name over several pages: numbered)
    for (size_t i = 0; i + 1 < pages.size(); i++)
        if (pages[i + 1].name == pages[i].name) {
            const std::string base = pages[i].name;
            int n = 1;
            for (size_t j = i; j < pages.size() && pages[j].name == base; j++)
                pages[j].name = base + " " + std::to_string(n++);
        }
    return pages;
}
inline void syn_tight_page(App &a, const SynPage &pg)
{
    const float X0 = 14, X1 = card_x1(a), top = 158, bottom = card_y1(a);
    look::tray(a, X0, top, X1 - X0, bottom - top, 8);
    a.lab_x0 = X0 + 4;
    a.lab_x1 = X1 - 4;
    float sum = 0;
    for (float w : pg.w)
        sum += w;
    const float gx = X0 + 6, gw = X1 - X0 - 12, k = std::min(1.5f, sum > 0 ? gw / sum : 1.0f);
    float x = gx + (gw - sum * k) / 2;
    const float cy = (top + bottom) / 2 + 8;
    for (size_t c = 0; c < pg.ks.size(); c++) {
        const float w = pg.w[c] * k;
        syn_ctl(a, pg.ks[c], x + w / 2, cy, w, x, gx, gx + gw);
        x += w;
    }
    a.lab_x0 = a.lab_x1 = 0;
}

// (head: the VOICE card's -- a synth part's NATURAL VOICE | PANEL switch in
// the title's place, its right end returned; none, the card's own title)
inline void draw_synth(App &a, const std::function<float(float, float, float, float)> &head = nullptr)
{
    SynthUi &Y = g_syn;
    if (!Y.loaded)
        syn_load(a);
    if (Y.for_row != a.row)
        syn_refresh(a);
    const J *p = part(a, a.row);
    const int layers = (int)num(&Y.synth, "layers");
    const bool T = a.tab;               // (the iPad's: its card from y 210 to card_y1 + 6, two pages)
    const bool PH = a.ph;               // (the phone's: its own card from y 106, five pages)
    if (a.strip) {                      // (the strip's own layout: asked for each frame drawn)
        a.tight_req = true;
        a.tight_card = a.card;
    }
    const bool TI = a.tight;
    const float HX = PH ? 14 : T ? 22 : 34, HY = PH ? 120 : T ? 224 : 356, BY = PH ? 112 : T ? 216 : 346, BH = PH ? 40 : T ? 44 : 38,
                HX1 = PH ? card_x1(a) : T ? 1105 : 1886;
    const float TX = head ? head(HX, HY, BY, BH)
                          : heading(a, HX, HY, nui::T("SYNTH"), "synth");   // (nui::T: the bool T here is the iPad's)
    if (layers <= 0) {
        text(a, a.font, 21, HX, PH ? 166 : T ? 270 : 400, SILK_DIM,
             layers < 0 ? std::string(nui::T("Reading the part\xe2\x80\xa6"))
                        : TF("{0} is not a synth.", {p ? str(p, "name") : std::string(nui::T("This part"))}));
        text(a, a.font, 14, HX, PH ? 196 : T ? 300 : 432, SILK_DIM,
             nui::T("The synth programs (Synth Lead, Synth Pad, the synth basses, brass and strings) bring their knobs here."));
        return;
    }
    if (!PH && !(head && T))            // (the phone's display names the part; its row is the pages')
        text(a, a.font, 14, TX + (head ? 16 : 0), HY + 1, OWN, fit(a, a.font, 14, TF("part {0} \xc2\xb7 {1}", {pad2(a.row + 1), p ? str(p, "name") : std::string()}), head ? 520 : T ? 200 : 900));
    // (the iPad's two pages: the sound's sources and shaping; its movement and time)
    static int page = 0, ppage = 0, tpage = 0;
    static bool tmenu = false;
    std::vector<SynPage> tpages;
    if (TI) {                           // (the strip's: one key, the page's name -- its menu over the body)
        tpages = syn_tight_pages(a, card_x1(a) - 14 - 12);
        tpage = std::max(0, std::min(tpage, (int)tpages.size() - 1));
        const std::string nm = tpages.empty() ? std::string() : tpages[(size_t)tpage].name + " \xe2\x96\xbe";
        if (button(a, "sytpage", TX + 6, BY, 150, BH, nm, tmenu, true, text_w(a, a.bold, 21, nm) <= 138 ? 21 : 14))
            tmenu = !tmenu;
    } else if (PH) {                           // (the phone's five: a section or two each, a line of controls)
        static const char *PN[5] = {N_("OSC"), N_("MIX \xc2\xb7 FILTER"), N_("ENV"), N_("LFO"), N_("DELAY")};
        static const float PW[5] = {62, 118, 62, 62, 78};
        float px_ = TX + 6;
        for (int pg = 0; pg < 5; pg++) {
            const std::string id = "syppage" + std::to_string(pg);
            if (button(a, id.c_str(), px_, BY, PW[pg], BH, nui::T(PN[pg]), ppage == pg, true, 21))
                ppage = pg;
            px_ += PW[pg] + 4;
        }
    } else if (T)
        for (int pg = 0; pg < 2; pg++) {
            const std::string id = "sypage" + std::to_string(pg);
            if (button(a, id.c_str(), 300 + pg * 214, BY, 208, BH,
                       pg ? nui::T("LFO \xc2\xb7 ENV \xc2\xb7 DELAY") : nui::T("OSC \xc2\xb7 MIX \xc2\xb7 FILTER"), page == pg, true, 21))
                page = pg;
        }
    // the head: back to the patch (how many changed), the layers
    int changed = 0;
    for (const Knob &k : Y.knobs)
        changed += syn_own(k);
    const float bbw = TI ? 112 : a.ph ? 124 : T ? (layers >= 2 ? 200 : 360) : 420;
    if (button(a, "synback", HX1 - bbw, BY, bbw, BH,
               changed ? PH ? TF("{0} \xc2\xb7 BACK", {std::to_string(changed)})
                            : T && layers >= 2 ? TF("{0} CHANGED \xc2\xb7 BACK", {std::to_string(changed)})
                                               : TF("{0} CHANGED \xc2\xb7 BACK TO THE PATCH", {std::to_string(changed)})
                       : std::string(nui::T("AS THE PATCH")), false, changed > 0, T ? 21 : 14)) {
        for (const Knob &k : Y.knobs)
            if (syn_own(k))
                call(a, "{\"call\":\"synth_forget\",\"row\":" + std::to_string(a.row) + ",\"layer\":" +
                            std::to_string(Y.layer) + ",\"knob\":" + std::to_string(k.knob) + "}");
        syn_refresh(a);
    }
    if (layers >= 2)
        for (int l = 0; l < 2; l++) {
            const std::string id = "layer" + std::to_string(l);
            if (button(a, id.c_str(), HX1 - bbw - (TI ? 92 : a.ph ? 116 : T ? 176 : 260) + l * (TI ? 44 : a.ph ? 56 : T ? 86 : 124), BY,
                       TI ? 40 : a.ph ? 52 : T ? 82 : 120, BH, a.ph ? (l ? "B" : "A") : l ? nui::T("LAYER B") : nui::T("LAYER A"),
                       Y.layer == l, true, T ? 14 : 14)) {
                Y.layer = l;
                take_parts(a, call(a, "{\"call\":\"select\",\"row\":" + std::to_string(a.row) + ",\"layer\":" + std::to_string(l) + "}"));
                syn_refresh(a);
            }
        }

    if (TI) {
        if (tmenu) {                    // (every page a key)
            const float X0 = 14, gap = 6, kw = (card_x1(a) - X0 - 3 * gap) / 4, kh = 40;
            for (size_t i = 0; i < tpages.size(); i++) {
                const std::string id = "sytp" + std::to_string(i);
                if (button(a, id.c_str(), X0 + (i % 4) * (kw + gap), 158 + (i / 4) * (kh + gap), kw, kh, tpages[i].name,
                           (int)i == tpage, true, text_w(a, a.bold, 21, tpages[i].name) <= kw - 12 ? 21 : 14)) {
                    tpage = (int)i;
                    tmenu = false;
                }
            }
        } else if (!tpages.empty())
            syn_tight_page(a, tpages[(size_t)tpage]);
        return;
    }
    if (PH) {
        syn_phone_page(a, ppage);
        return;
    }
    // THE COLUMNS: the panel's sections, their widths in proportion
    struct Col {
        const char *name;
        float weight;
        int label_col;                  // (a first column for the rows' names)
    };
    // (in proportion to the controls side by side in each: a row's number a half)
    // (labels wrap a little short of their cell, so a neighbour's one long word has room beside them)
    static const Col COLS[] = {{N_("LFO 1"), 3.1f, 0}, {N_("Oscillators"), 5.4f, 1}, {N_("Mixer"), 1.55f, 0},
                               {N_("Filter"), 3.1f, 0}, {N_("Envelopes"), 5.4f, 1}, {N_("Delay"), 2.4f, 0}};
    // (the iPad's pages: the left hand a column of its own, LFO 1 the full height for its stacks)
    static const Col PAGES[2][4] = {{{N_("Oscillators"), 5.6f, 1}, {N_("Mixer"), 1.8f, 0}, {N_("Filter"), 2.4f, 0}, {nullptr, 0, 0}},
                                    {{N_("LFO 1"), 2.2f, 0}, {N_("Left hand"), 2.3f, 0}, {N_("Envelopes"), 4.4f, 1}, {N_("Delay"), 1.8f, 0}}};
    std::vector<Col> cols;
    if (T) {
        for (const Col &c : PAGES[page])
            if (c.name)
                cols.push_back(c);
    } else
        cols.assign(std::begin(COLS), std::end(COLS));
    float tot = 0;
    for (const Col &c : cols)
        tot += c.weight;
    const float X0 = T ? 18 : 22, X1 = T ? (a.ph ? 820 : 1115) : 1898, gap = T ? 6 : 5, top = T ? 266 : 394, bottom = card_y1(a);
    const float avail = X1 - X0 - gap * (cols.size() - 1);
    float cx0 = X0;
    for (const Col &col : cols) {
        const float cw = avail * col.weight / tot;
        look::tray(a, cx0, top, cw, bottom - top, 8);
        a.lab_x0 = cx0 + 4;             // (its labels kept inside it)
        a.lab_x1 = cx0 + cw - 4;
        // a column's sections: itself, and what stacks under it (the left hand under LFO 1)
        std::vector<std::pair<std::string, std::pair<float, float>>> secs;   // (name, (y0, y1))
        if (std::string(col.name) == "LFO 1" && !T) {   // i18n-skip (the engine's section name, compared)
            secs.push_back({N_("LFO 1"), {top, top + 0.62f * (bottom - top)}});
            secs.push_back({N_("Left hand"), {top + 0.62f * (bottom - top), bottom}});
        } else
            secs.push_back({col.name, {top, bottom}});
        for (const auto &sec : secs) {
            const float sy0 = sec.second.first, sy1 = sec.second.second;
            if (sy0 > top)
                rect(a, cx0 + 10, sy0, cw - 20, 1, IM_COL32(0x33, 0x36, 0x3a, 255), 0);
            std::string up = nui::T(sec.first);
            for (char &ch : up)
                ch = (char)toupper((unsigned char)ch);
            heading(a, cx0 + 12, sy0 + 10, up, "synth:" + sec.first);
            // its grid: rows and columns from the controls' places
            int nr = 1, nc = 1;
            for (const Knob &k : Y.knobs)
                if (k.column == sec.first) {
                    nr = std::max(nr, k.row + k.rows - 1);
                    nc = std::max(nc, k.col);
                }
            const int lc = sec.first == "Oscillators" || sec.first == "Envelopes" ? 1 : 0;
            const float gx = cx0 + 6, gy = sy0 + 34, gw = cw - 12, gh = sy1 - sy0 - 40;
            // (the Oscillators' row numbers a narrow column of their own; the knobs share the rest)
            const float numw_ = sec.first == "Oscillators" ? 0.55f : 0.0f;
            const float cellw = gw / (nc + numw_), cellh = gh / nr, gxk = gx + numw_ * cellw;
            (void)lc;
            // the rows' names
            if (sec.first == "Oscillators")
                for (int r = 1; r <= 2; r++)
                    text_c(a, a.font, 35, gx + numw_ * cellw * 0.5f, gy + (r - 1) * cellh + cellh / 2 - 20, SILK_DIM, std::to_string(r));
            if (sec.first == "Envelopes") {
                static const char *ENV[2] = {N_("FILTER"), N_("AMPLIFIER")};
                for (int r = 0; r < 2; r++) {
                    text(a, a.bold, 14, gx + 4, gy + r * cellh + cellh / 2 - 16, SILK_DIM, nui::T(ENV[r]));
                    text(a, a.bold, 14, gx + 4, gy + r * cellh + cellh / 2, SILK_DIM, nui::T("ENVELOPE"));
                }
            }
            for (size_t i = 0; i < Y.knobs.size(); i++) {
                const Knob &k = Y.knobs[i];
                if (k.column != sec.first)
                    continue;
                const int c = k.col;
                const float ccx = gxk + (c - 0.5f) * cellw, ccy = gy + (k.row - 1) * cellh + k.rows * cellh / 2;
                const float cl = gxk + (c - 1) * cellw;
                syn_ctl(a, i, ccx, ccy, cellw, cl, gx, gx + gw);
            }
        }
        cx0 += cw + gap;
        a.lab_x0 = a.lab_x1 = 0;
    }
}

}  // namespace nui
