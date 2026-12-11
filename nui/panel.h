// THE FRONT PANEL (the web's #lcd and its keys): the display -- the part,
// its program, its seven fields, the meters, the engine's load -- the part
// keys, PANIC, and the jog dial that turns the field selected.
// A field: tap selects it, a drag moves it, a double-tap puts it back.
#pragma once

#include "app.h"
#include "widgets.h"
#include "look.h"

namespace nui {

// THE DISPLAY's PATCH WORDS beside the name, whole: at their size on the
// name's baseline if they fit, else a size down, else on two lines filling
// the name's height (the words are capped at two lines' worth)
inline void display_desc(App &a, const std::string &pd, float x, float y, float row_h, float w, float size)
{
    ImFont *f = a.lcd ? a.lcd : a.font;
    if (text_w(a, f, size, pd) <= w) {
        look::lcd_text(a, size, x, y + row_h - a.lh(size) - 2, LCD, pd);
        return;
    }
    const float small = size > 14 ? 14 : size;
    if (text_w(a, f, small, pd) <= w) {
        look::lcd_text(a, small, x, y + row_h - a.lh(small) - 2, LCD, pd);
        return;
    }
    const auto ls = wrap(a, f, small, pd, w);
    const float lh = a.lh(small) + 2, y0 = y + row_h - 2 - lh * std::min<size_t>(2, ls.size());
    for (size_t i = 0; i < ls.size() && i < 2; i++)
        look::lcd_text(a, small, x, y0 + i * lh, LCD, ls[i]);
}

static const char *FAMILIES[16] = {N_("PIANO"), N_("CHROMATIC PERC."), N_("ORGAN"), N_("GUITAR"), N_("BASS"),
                                   N_("STRINGS"), N_("ENSEMBLE"), N_("BRASS"), N_("REED"), N_("PIPE"), N_("SYNTH LEAD"),
                                   N_("SYNTH PAD"), N_("SYNTH EFFECTS"), N_("ETHNIC"), N_("PERCUSSIVE"),
                                   N_("SOUND EFFECTS")};

// THE SEVEN FIELDS (the retired web interface's FIELDS): in field units (LEVEL in half dB)
struct Field {
    const char *label;
    int lo, hi, reset;                  // (reset INT32_MIN: none)
};
static const Field FIELDS[7] = {{N_("LEVEL"), -60, 20, 0}, {N_("PAN"), 0, 127, 64}, {N_("REVERB"), 0, 127, 40},
                                {N_("CHORUS"), 0, 127, 0}, {N_("DELAY"), 0, 127, 0}, {N_("KEY"), -24, 24, 0},
                                {N_("CH"), 0, 16, INT32_MIN}};
inline int field_get(App &a, int i)
{
    const int r = a.row;
    switch (i) {
    case 0: return (int)std::lround(pv(a, r, "level_db") * 2);
    case 1: return (int)pv(a, r, "pan", 64);
    case 2: return (int)pv(a, r, "reverb", 40);
    case 3: return (int)pv(a, r, "chorus");
    case 4: return (int)pv(a, r, "delay");
    case 5: return (int)pv(a, r, "transpose");
    default: return (int)pv(a, r, "channel", -1) + 1;
    }
}
inline void field_set(App &a, int i, int v)
{
    const int r = a.row;
    v = std::max(FIELDS[i].lo, std::min(FIELDS[i].hi, v));
    switch (i) {
    case 0: part_set(a, r, "level_db", v / 2.0); break;
    case 1: part_cc(a, r, 10, "pan", v); break;
    case 2: part_cc(a, r, 91, "reverb", v); break;
    case 3: part_cc(a, r, 93, "chorus", v); break;
    case 4: part_cc(a, r, 94, "delay", v); break;
    case 5: part_set(a, r, "transpose", v); break;
    default: part_set(a, r, "channel", v - 1); break;
    }
}
// (a field's label: LEVEL and KEY a console's on a keyboard part -- console_label)
inline std::string field_label(App &a, int i)
{
    return i == 0 || i == 5 ? console_label(a, a.row, T(FIELDS[i].label)) : std::string(T(FIELDS[i].label));
}
inline std::string field_text(int i, int v)
{
    switch (i) {
    case 0: return db_text(v / 2.0);
    case 1: return pan_text(v);
    case 5: return signed_text(v);
    case 6: return v ? std::to_string(v) : std::string(T("ALL"));
    default: return std::to_string(v);
    }
}

// THE DISPLAY's FLOOR: its dark amber, lighter where the light behind it is
// (a grid of cells, each corner shaded: the light's pool, not a flat fill)
inline void lcd_floor(App &a, float x, float y, float w, float h)
{
    ImDrawList *d = dl();
    const int nx = 24, ny = 8;
    auto col = [&](float u, float v) {
        const float dx = (u - 0.5f) * 1.6f, dy = (v - 0.42f) * 1.5f;
        return look::mix(IM_COL32(0x33, 0x23, 0x08, 255), IM_COL32(0x1b, 0x12, 0x04, 255), std::sqrt(dx * dx + dy * dy));
    };
    for (int j = 0; j < ny; j++)
        for (int i = 0; i < nx; i++) {
            const float u0 = (float)i / nx, u1 = (float)(i + 1) / nx, v0 = (float)j / ny, v1 = (float)(j + 1) / ny;
            const ImVec2 p0(a.org.x + (x + u0 * w) * a.k, a.org.y + (y + v0 * h) * a.k),
                p1(a.org.x + (x + u1 * w) * a.k, a.org.y + (y + v1 * h) * a.k);
            d->AddRectFilledMultiColor(p0, p1, col(u0, v0), col(u1, v0), col(u1, v1), col(u0, v1));
        }
}
// A METER's SEGMENT: lit, glowing; unlit, its dark lens
inline void meter_seg(App &a, float x, float y, float w, float h, bool lit)
{
    if (lit) {
        rect(a, x - 1.5f, y - 1.5f, w + 3, h + 3, look::alpha(LCD, 0.18f), 1.5f);
        rect(a, x, y, w, h, LCD, 0.0f);
    } else {
        rect(a, x, y, w, h, LCD_OFF, 0.0f);
    }
}

// THE DISPLAY's HEALTH LINE (the web's #health): a held note that never
// sounded (MISSED), a stand-in note (a key
// whose template was not built yet, played on its neighbour's, retuned)
// in red for 4 s, a note played late for 2 s, else a build, an octave
// filling as played, underruns; warn: red
inline std::string health_line(App &a, const J *m, bool &warn)
{
    const double now = ImGui::GetTime();
    const long lt = (long)num(&a.build, "late"), st = (long)num(&a.build, "stand"), ls = (long)num(&a.build, "lost");
    if (a.seen_lost >= 0 && ls > a.seen_lost) {     // (a held note that never sounded: worst first)
        a.warn = ls - a.seen_lost > 1 ? TF("MISSED x{0}", {std::to_string(ls - a.seen_lost)}) : T("MISSED NOTE");
        a.warn_red = true;
        a.warn_until = now + 4.0;
    } else if (a.seen_stand >= 0 && st > a.seen_stand) {
        a.warn = st - a.seen_stand > 1 ? TF("STAND-IN x{0}", {std::to_string(st - a.seen_stand)}) : T("STAND-IN");
        a.warn_red = true;
        a.warn_until = now + 4.0;
    } else if (a.seen_late >= 0 && lt > a.seen_late && (now >= a.warn_until || !a.warn_red)) {
        a.warn = lt - a.seen_late > 1 ? TF("LATE x{0}", {std::to_string(lt - a.seen_late)}) : T("LATE NOTE");
        a.warn_red = false;
        a.warn_until = now + 2.0;
    }
    a.seen_late = lt;
    a.seen_stand = st;
    a.seen_lost = ls;
    warn = false;
    if (now < a.warn_until) {
        warn = a.warn_red;
        return a.warn;
    }
    if (num(&a.build, "n") > 0) {
        const double tot = num(&a.build, "total"), done = num(&a.build, "done"), mb = num(&a.build, "est_mb");
        // (its size beside the percent, known or sampled; over the budget, the middle octaves first)
        const std::string size = mb >= 1024 ? " \xc2\xb7 " + std::to_string((int)std::lround(mb / 1024.0)) + " GB"
                               : mb > 0 ? " \xc2\xb7 " + std::to_string((int)mb) + " MB" : "";
        return tot > 0 ? TF("BUILDING {0}%", {std::to_string((int)std::lround(100 * done / tot))}) + size +
                             (flag(&a.build, "over") ? " \xc2\xb7 " + std::string(T("TOO BIG: MIDDLE FIRST")) : "")
                       : std::string(T("BUILDING"));
    }
    const std::string fill = str(&a.build, "fill");
    if (!fill.empty())
        return TF("FILL {0}", {fill});
    warn = true;
    if (num(m, "underruns") > 0)
        return TF("UNDERRUNS {0}", {std::to_string((int)num(m, "underruns"))});
    if (flag(m, "rt_dropped"))
        return T("RT DROPPED");
    warn = false;
    return "";
}

// ---- THE ENGINE's LOAD (the web's #cpu, #voices): the block's time taken of
// its length, the voices sounding. NUMBERS THAT HOLD THEIR PLACE (Ben,
// 2026-11-12, -16 and 2026-12-02: "the words around the CPU and voice totals
// move, because the numbers don't have padding"): each number has a place as
// wide as its widest and is drawn right-aligned in it, its label apart from it
// -- a digit more, a longer word in another language, "CPU" for "GPU+CPU"
// moves nothing beside it. And the numbers END WHERE THE DISPLAY's TEXT ENDS,
// as far from its right edge as its text starts from its left, in each layout.
inline int load_cpu(const J *m)
{
    const double bud = num(m, "budget_ms"), mean = num(m, "ms_mean");
    return bud > 0 ? std::min(999, (int)std::lround(100.0 * mean / bud)) : 0;
}
// THE LAPTOP's AND THE iPad's: a block of three lines, pitch apart -- the load,
// the voices, the health line (cut to the block) -- its right edge at xr.
// Its width: the longest label, a space, the widest number -- and min_w at
// least, what the health line is given (fifteen letters)
inline float load_block_w(App &a, float min_w)
{
    ImFont *f = a.lcd ? a.lcd : a.font;
    const float wl = std::max(text_w(a, f, 14, "GPU+CPU"), text_w(a, f, 14, T("VOICES")));     // i18n-skip
    const float wn = std::max(text_w(a, f, 14, "999%"), text_w(a, f, 14, "99999"));
    return std::max(min_w, wl + text_w(a, f, 14, " ") + wn);
}
inline void load_block(App &a, const J *m, float xr, float y, float pitch, float w)
{
    ImFont *f = a.lcd ? a.lcd : a.font;
    const std::string n0 = std::to_string(load_cpu(m)) + "%",
                      n1 = std::to_string((int)std::min(99999.0, num(m, "voices")));
    look::lcd_text(a, 14, xr - w, y, LCD, flag(m, "gpu") ? "GPU+CPU" : "CPU");      // i18n-skip
    look::lcd_text(a, 14, xr - text_w(a, f, 14, n0), y, LCD, n0);
    look::lcd_text(a, 14, xr - w, y + pitch, LCD, T("VOICES"));
    look::lcd_text(a, 14, xr - text_w(a, f, 14, n1), y + pitch, LCD, n1);
    bool warn = false;
    const std::string health = health_line(a, m, warn);
    look::lcd_text(a, 14, xr - w, y + 2 * pitch, warn ? BAD : LCD, fit(a, f, 14, health, w));
}
// THE PHONE's: one line ending at xr -- "GPU 100% · 9999 V", each number in
// places for its widest (the display's letters are all one width) -- and a
// warning, red, BEFORE it, never in its place (Ben, 2026-12-02: "when the
// amber shows underruns on the iPhone, the cpu display is overwritten" -- and
// an underrun's count stays, so the load was gone for good). Returns the left
// edge of what it drew: the part's line takes what is left.
inline float load_line(App &a, const J *m, float xr, float y, float warn_w)
{
    ImFont *f = a.lcd ? a.lcd : a.font;
    std::string fmt = T("%s %d%% \xc2\xb7 %d V");
    size_t at = fmt.find("%d");         // (the translated line's two numbers: three places, five -- a GPU's voices pass 9999)
    if (at != std::string::npos) {
        fmt.replace(at, 2, "%3d");
        at = fmt.find("%d", at + 3);
        if (at != std::string::npos)
            fmt.replace(at, 2, "%5d");
    }
    char b[96];
    snprintf(b, sizeof b, fmt.c_str(), flag(m, "gpu") ? "GPU" : "CPU", load_cpu(m),     // i18n-skip
             (int)std::min(99999.0, num(m, "voices")));
    float x = xr - text_w(a, f, 14, b);
    look::lcd_text(a, 14, x, y, LCD, b);
    bool warn = false;
    const std::string health = health_line(a, m, warn);
    if (warn) {
        const std::string h = fit(a, f, 14, health, warn_w);
        x -= text_w(a, f, 14, h) + 2 * text_w(a, f, 14, " ");
        look::lcd_text(a, 14, x, y, BAD, h);
    }
    return x;
}

std::string patch_desc(App &a, const J *part);   // (library.h: the part's patch's few words)

inline void draw_display(App &a)
{
    const float X = 26, Y = 22, W = 1424, H = 232;
    look::plate(a, 0, 0, a.W, 266);     // (the front panel's plate, under the display, keys and dial)
    look::well(a, X - 8, Y - 8, W + 16, H + 16, 10.0f, IM_COL32(0x0b, 0x0c, 0x0e, 255));
    lcd_floor(a, X, Y, W, H);
    const J *p = part(a, a.row);
    look::lcd_text(a, 14, X + 14, Y + 14, LCD, T("PART"));
    std::string fam;
    if (p) {
        const int prog = (int)num(p, "program"), var = (int)num(p, "variation"), ch = (int)pv(a, a.row, "channel", -1);
        char b[96];
        if (flag(p, "drums"))
            snprintf(b, sizeof b, T("DRUM SET %d"), prog);
        else
            snprintf(b, sizeof b, T("PROGRAM %03d%s \xc2\xb7 %s"), prog, var ? ("." + std::to_string(var)).c_str() : "",
                     !str(p, "organ").empty() ? T("USER") : var == 127 ? "MT-32" : var == 126 ? "CM-64 PCM" : T(FAMILIES[(prog >> 3) & 15]));  // i18n-skip
        fam = std::string(b) + " \xc2\xb7 " + (ch < 0 ? std::string(T("ALL CH")) : TF("CH {0}", {std::to_string(ch + 1)}));
    }
    // (after PART -- a language's longer word moves it on, never back from where the name starts)
    look::lcd_text(a, 14, std::max(X + 92, X + 14 + text_w(a, a.lcd ? a.lcd : a.font, 14, T("PART")) + 18), Y + 14, LCD, fam);
    look::lcd_text(a, 35, X + 14, Y + 34, LCD, p ? pad2(a.row + 1) : "--");
    // (the engine's load, at the display's right: the name and its words stop short of it)
    const J *m = a.meters.is(J::OBJ) ? &a.meters : nullptr;
    const float lw = load_block_w(a, 180), lx = X + W - 14 - lw;
    // (the name, and after it the patch's few words -- "Hammond: 16 5-1/3 8 1, Leslie fast")
    const std::string nm = p ? fit(a, a.font, 35, str(p, "name"), lx - 34 - (X + 92)) : "";
    look::lcd_text(a, 35, X + 92, Y + 34, LCD, nm);
    if (p) {
        const float dx = X + 92 + text_w(a, a.lcd ? a.lcd : a.font, 35, nm) + 28, dw = lx - 16 - dx;
        const std::string pd = patch_desc(a, p);
        if (!pd.empty() && dw > 80)
            display_desc(a, pd, dx, Y + 34, a.lh(35), dw, 21);
    }
    load_block(a, m, X + W - 14, Y + 14, 16, lw);
    // the seven fields
    const float fw = (W - 28 - 6 * 8) / 7.0f;
    for (int i = 0; i < 7 && p; i++) {
        const float fx = X + 14 + i * (fw + 8), fy = Y + 80;
        float v = (float)field_get(a, i);
        const int f = lcd_field(a, FIELDS[i].label, fx, fy, fw, 52, v, (float)FIELDS[i].lo, (float)FIELDS[i].hi,
                                field_label(a, i), field_text(i, (int)v), a.field == i, 21, i == 0 ? 0.5f : 1.0f);
        if (i == 0 || i == 5)               // (a keyboard part's: its console's, greyed)
            console_veil(a, a.row, fx, fy, fw, 52);
        if (f & (K_TAP | K_ACTIVE))
            a.field = i;
        if (f & K_CHANGED)
            field_set(a, i, (int)v);
        if ((f & K_RESET) && FIELDS[i].reset != INT32_MIN)
            field_set(a, i, FIELDS[i].reset);
    }
    // the meters: sixteen channels, ten steps of 4 dB from -40
    const J *bars = m ? m->get("bars") : nullptr;
    const float mx = X + 14, my = Y + 144, mw = (W - 28) / 16.0f;
    for (int ch = 0; ch < 16; ch++) {
        const double db = bars && bars->is(J::ARR) && ch < (int)bars->a.size() ? bars->a[(size_t)ch].d(-120) : -120;
        const int lit = (int)std::lround((db + 40) / 40 * 10);
        for (int s = 0; s < 10; s++)
            meter_seg(a, mx + ch * mw + 4, my + 54 - s * 6, mw - 8, 4, s < lit);
        look::lcd_text_c(a, 14, mx + ch * mw + mw / 2, my + 64, LCD, std::to_string(ch + 1));
    }
    look::glass(a, X, Y, W, H);
}

inline void draw_keys(App &a)
{
    const J *p = part(a, a.row);
    const int n = nparts(a);
    const float X = 1466, Y = 22;
    if (look::key(a, "prev", X, Y, 118, 48, T("\xe2\x97\x80 PART"), false, a.row > 0, 14, false))
        select(a, a.row - 1);
    if (look::key(a, "next", X + 128, Y, 118, 48, T("PART \xe2\x96\xb6"), false, a.row + 1 < n, 14, false))
        select(a, a.row + 1);
    const bool muted = pv(a, a.row, "muted") != 0;
    if (look::key(a, "mute", X, Y + 58, 118, 48, T("MUTE"), muted) && p)
        part_set(a, a.row, "muted", muted ? 0 : 1);
    if (look::key(a, "solo", X + 128, Y + 58, 118, 48, T("SOLO"), num(p, "solo") == 1) && p)
        take_parts(a, call(a, "{\"call\":\"part_solo\",\"row\":" + std::to_string(a.row) + "}"));
    if (look::key(a, "panic", X, Y + 116, 246, 48, T("PANIC"), false, true, 14, false))
        call(a, "{\"call\":\"panic\"}");
    // (no QUIT: the window closes, or Ctrl+Q / Cmd+Q -- the session is kept as it goes)
    // THE JOG DIAL: the selected field, a step each 15 degrees (45 fine)
    const float cx = 1810, cy = 112, r = 74;
    const int steps = dial(a.K, a.jog, "jog", P(a, cx, cy), r * a.k);
    if (steps && p)
        field_set(a, a.field, field_get(a, a.field) + steps);
    look::dial_cap(a, cx, cy, r, a.jog.rot);
    text_c(a, a.bold, 14, cx, cy + r + 10, LCD, field_label(a, a.field));
}

// ---- THE iPad's PANEL (App::tab: a 1133x744-point canvas, its text half
// the design sizes): the display shorter -- the name line, the seven
// fields, the meters a strip -- and the keys beside it, three rows of two,
// with the jog dial
inline void draw_display_tab(App &a)
{
    const float X = 14, Y = 12, W = 790, H = 140;
    look::plate(a, 0, 0, a.W, 156);
    look::well(a, X - 4, Y - 4, W + 8, H + 8, 6.0f, IM_COL32(0x0b, 0x0c, 0x0e, 255));
    lcd_floor(a, X, Y, W, H);
    const J *p = part(a, a.row);
    std::string fam;
    if (p) {
        const int prog = (int)num(p, "program"), var = (int)num(p, "variation"), ch = (int)pv(a, a.row, "channel", -1);
        char b[96];
        if (flag(p, "drums"))
            snprintf(b, sizeof b, T("DRUM SET %d"), prog);
        else
            snprintf(b, sizeof b, T("PROGRAM %03d%s \xc2\xb7 %s"), prog, var ? ("." + std::to_string(var)).c_str() : "",
                     !str(p, "organ").empty() ? T("USER") : var == 127 ? "MT-32" : var == 126 ? "CM-64 PCM" : T(FAMILIES[(prog >> 3) & 15]));  // i18n-skip
        fam = std::string(b) + " \xc2\xb7 " + (ch < 0 ? std::string(T("ALL CH")) : TF("CH {0}", {std::to_string(ch + 1)}));
    }
    // (the part and its name 4x code7; the rest 2x)
    look::lcd_text(a, 14, X + 8, Y + 6, LCD, std::string(T("PART")) + "  " + fam);
    look::lcd_text(a, 28, X + 8, Y + 18, LCD, p ? pad2(a.row + 1) : "--");
    const float nx = X + 8 + text_w(a, a.font, 28, "00") + 10;
    // (the engine's load, at the display's right: the name and its words stop short of it)
    const J *m = a.meters.is(J::OBJ) ? &a.meters : nullptr;
    const float lw = load_block_w(a, 90), lx = X + W - 8 - lw;
    const std::string nm = p ? fit(a, a.font, 28, str(p, "name"), lx - 32 - nx) : "";
    look::lcd_text(a, 28, nx, Y + 18, LCD, nm);
    if (p) {                            // (...and after it the patch's few words)
        const float dx = nx + text_w(a, a.lcd ? a.lcd : a.font, 28, nm) + 16, dw = lx - 8 - dx;
        const std::string pd = patch_desc(a, p);
        if (!pd.empty() && dw > 60)
            display_desc(a, pd, dx, Y + 18, a.lh(28), dw, 14);
    }
    load_block(a, m, X + W - 8, Y + 6, 10, lw);
    // the seven fields: 44 points tall, their values 3x
    const float fw = (W - 16 - 6 * 5) / 7.0f;
    for (int i = 0; i < 7 && p; i++) {
        const float fx = X + 8 + i * (fw + 5), fy = Y + 50;
        float v = (float)field_get(a, i);
        const int f = lcd_field(a, FIELDS[i].label, fx, fy, fw, 46, v, (float)FIELDS[i].lo, (float)FIELDS[i].hi,
                                field_label(a, i), field_text(i, (int)v), a.field == i, 21, i == 0 ? 0.5f : 1.0f);
        if (i == 0 || i == 5)               // (a keyboard part's: its console's, greyed)
            console_veil(a, a.row, fx, fy, fw, 46);
        if (f & (K_TAP | K_ACTIVE))
            a.field = i;
        if (f & K_CHANGED)
            field_set(a, i, (int)v);
        if ((f & K_RESET) && FIELDS[i].reset != INT32_MIN)
            field_set(a, i, FIELDS[i].reset);
    }
    // the meters, a strip: sixteen channels, ten steps of 4 dB from -40
    const J *bars = m ? m->get("bars") : nullptr;
    const float mx = X + 8, my = Y + 102, mw = (W - 16) / 16.0f;
    for (int ch = 0; ch < 16; ch++) {
        const double db = bars && bars->is(J::ARR) && ch < (int)bars->a.size() ? bars->a[(size_t)ch].d(-120) : -120;
        const int lit = (int)std::lround((db + 40) / 40 * 10);
        for (int s = 0; s < 10; s++)
            meter_seg(a, mx + ch * mw + 2 + s * (mw - 22) / 10, my + 2, (mw - 22) / 10 - 1, 14, s < lit);
        look::lcd_text(a, 14, mx + ch * mw + mw - 18, my + 4, LCD_DIM, std::to_string(ch + 1));
    }
    rect(a, X + 8, my + 24, W - 16, 1, LCD_OFF, 0);
    look::glass(a, X, Y, W, H);
}
// THE PHONE's PANEL: the display's two lines and the part keys; under them
// (the card's key drawn by the frame) the seven fields and PANIC
inline void draw_display_phone(App &a)
{
    look::plate(a, -400, -100, a.W + 800, 206);         // (under the safe area's edges too)
    // (the strip's: the whole width, its keys in the strip's column; a jog dial under the fields)
    const float X = 6, Y = 4, W = a.strip ? 820 : 560, H = 48;
    look::well(a, X - 2, Y - 2, W + 4, H + 4, 5.0f, IM_COL32(0x0b, 0x0c, 0x0e, 255));
    lcd_floor(a, X, Y, W, H);
    const J *p = part(a, a.row);
    std::string fam;
    if (p) {
        const int prog = (int)num(p, "program"), var = (int)num(p, "variation"), ch = (int)pv(a, a.row, "channel", -1);
        char b[96];
        if (flag(p, "drums"))
            snprintf(b, sizeof b, T("DRUM SET %d"), prog);
        else
            snprintf(b, sizeof b, T("PROGRAM %03d%s \xc2\xb7 %s"), prog, var ? ("." + std::to_string(var)).c_str() : "",
                     !str(p, "organ").empty() ? T("USER") : var == 127 ? "MT-32" : var == 126 ? "CM-64 PCM" : T(FAMILIES[(prog >> 3) & 15]));  // i18n-skip
        fam = std::string(b) + " \xc2\xb7 " + (ch < 0 ? std::string(T("ALL CH")) : TF("CH {0}", {std::to_string(ch + 1)}));
    }
    // (the engine's load at the line's right end, a warning before it; the part's line takes what is left)
    const J *m = a.meters.is(J::OBJ) ? &a.meters : nullptr;
    const float lx = load_line(a, m, X + W - 8, Y + 5, 150);
    look::lcd_text(a, 14, X + 8, Y + 5, LCD,
                   fit(a, a.lcd ? a.lcd : a.font, 14, std::string(T("PART")) + "  " + fam, lx - 12 - (X + 8)));
    look::lcd_text(a, 28, X + 8, Y + 19, LCD, p ? pad2(a.row + 1) : "--");
    const float nx = X + 8 + text_w(a, a.font, 28, "00") + 12;      // (a letter's width after the number: 8 read as one word)
    const std::string nm = p ? fit(a, a.font, 28, str(p, "name"), W - (nx - X) - 12) : "";
    look::lcd_text(a, 28, nx, Y + 19, LCD, nm);
    if (p) {
        const float dx = nx + text_w(a, a.lcd ? a.lcd : a.font, 28, nm) + 12, dw = X + W - 8 - dx;
        const std::string pd = patch_desc(a, p);
        if (!pd.empty() && dw > 80)
            display_desc(a, pd, dx, Y + 19, a.lh(28), dw, 14);
    }
    look::glass(a, X, Y, W, H);
    // the part keys
    if (!a.strip) {
    const int n = nparts(a);
    const float KX = 572, bw = 60, g = 4;
    if (look::key(a, "prev", KX, Y, bw, 44, T("\xe2\x97\x80 PART"), false, a.row > 0, 21, false))
        select(a, a.row - 1);
    if (look::key(a, "next", KX + bw + g, Y, bw, 44, T("PART \xe2\x96\xb6"), false, a.row + 1 < n, 21, false))
        select(a, a.row + 1);
    const bool muted = pv(a, a.row, "muted") != 0;
    if (look::key(a, "mute", KX + 2 * (bw + g), Y, bw, 44, T("MUTE"), muted, true, 21) && p)
        part_set(a, a.row, "muted", muted ? 0 : 1);
    if (look::key(a, "solo", KX + 3 * (bw + g), Y, bw, 44, T("SOLO"), num(p, "solo") == 1, true, 21) && p)
        take_parts(a, call(a, "{\"call\":\"part_solo\",\"row\":" + std::to_string(a.row) + "}"));
    }
    // the seven fields: dragged, or held for their sheet (no jog dial: no room)
    const float FX = a.strip ? 6 : 162, FY = 56, FW = a.strip ? 820 : 526;
    look::well(a, FX - 2, FY - 2, FW + 4, 48, 5.0f, IM_COL32(0x0b, 0x0c, 0x0e, 255));
    lcd_floor(a, FX, FY, FW, 44);
    const float fw = (FW - 8 - 6 * 4) / 7.0f;
    for (int i = 0; i < 7 && p; i++) {
        const float fx = FX + 4 + i * (fw + 4);
        float v = (float)field_get(a, i);
        const int f = lcd_field(a, FIELDS[i].label, fx, FY + 4, fw, 36, v, (float)FIELDS[i].lo, (float)FIELDS[i].hi,
                                field_label(a, i), field_text(i, (int)v), a.field == i, 21, i == 0 ? 0.5f : 1.0f);
        if (i == 0 || i == 5)               // (a keyboard part's: its console's, greyed)
            console_veil(a, a.row, fx, FY + 4, fw, 36);
        if (f & (K_TAP | K_ACTIVE))
            a.field = i;
        if (f & K_CHANGED)
            field_set(a, i, (int)v);
        if ((f & K_RESET) && FIELDS[i].reset != INT32_MIN)
            field_set(a, i, FIELDS[i].reset);
    }
    look::glass(a, FX, FY, FW, 44);
    // (PANIC where QUIT was too: an app leaves as the system has it -- Apple's rule)
    if (a.strip) {                      // THE STRIP's JOG DIAL: the field selected, its name and value beside it
        const float cx = 416, cy = 200, r = 84;
        const int steps = dial(a.K, a.jog, "jog", P(a, cx, cy), r * a.k);
        if (steps && p)
            field_set(a, a.field, field_get(a, a.field) + steps);
        look::dial_cap(a, cx, cy, r, a.jog.rot);
        if (p) {
            text(a, a.bold, 21, cx + r + 28, cy - 24, LCD, field_label(a, a.field));
            text(a, a.font, 28, cx + r + 28, cy - 4, LCD, field_text(a.field, field_get(a, a.field)));
        }
        return;
    }
    if (look::key(a, "panic", 694, 56, 132, 44, T("PANIC"), false, true, 21, false))
        call(a, "{\"call\":\"panic\"}");
}
// THE PHONE's JOG WHEEL, in the screen's bottom-right corner: outside the safe
// area (the panel and cards never there), a wheel whose rim is the corner's own
// curve -- its edge showing round the corner, as if under the panel; a thumb
// swept along the corner turns it (the strips beside and under the safe area,
// by the angle round its centre), stepping the display's chosen field
inline void draw_corner_jog(App &a)
{
    const ImGuiIO &io = ImGui::GetIO();
    const float W = io.DisplaySize.x, H = io.DisplaySize.y;
    const float sr = a.safe_w > 0 ? a.safe_x + a.safe_w : W, sb = a.safe_h > 0 ? a.safe_y + a.safe_h : H;
    const float side = W - sr;          // (the strip beside the safe area: 62 points on a 16 Pro Max)
    if (side < 24)
        return;
    // (the corner's radius: near the side inset, which iOS sets to clear it and the island)
    const float Rc = 0.92f * side, cx = W - Rc, cy = H - Rc;
    const int steps = dial_zone(a.K, a.jog, "cjog1", ImVec2(cx, cy), ImVec2(sr, H * 0.4f), ImVec2(W, H)) +
                      dial_zone(a.K, a.jog, "cjog2", ImVec2(cx, cy), ImVec2(W * 0.55f, sb), ImVec2(sr, H));
    const J *p = part(a, a.row);
    if (steps && p)
        field_set(a, a.field, field_get(a, a.field) + steps);
    // (drawn as the panel's dial, once, before the card: the card's tray over its inner part)
    const float k = a.k;
    const float dcx = (cx - a.org.x) / k, dcy = (cy - a.org.y) / k, dr = Rc / k;
    dl()->PushClipRect(ImVec2(0, 0), ImVec2(W, H), false);
    look::dial_cap(a, dcx, dcy, dr, a.jog.rot);
    dl()->PopClipRect();
    // (the field it turns, small, above it in the strip)
    const std::string lb = field_label(a, a.field);
    const float tw = text_w(a, a.bold, 14, lb) * k;
    text(a, a.bold, 14, (sr + (W - sr - tw) / 2 - a.org.x) / k, (cy - Rc - 6 - a.lh(14) * k - a.org.y) / k, LCD, lb);
}
inline void draw_keys_tab(App &a)
{
    const J *p = part(a, a.row);
    const int n = nparts(a);
    const float X = 814, Y = 10, bw = 98, bh = 44, g = 4;
    if (look::key(a, "prev", X, Y, bw, bh, T("\xe2\x97\x80 PART"), false, a.row > 0, 21, false))
        select(a, a.row - 1);
    if (look::key(a, "next", X + bw + g, Y, bw, bh, T("PART \xe2\x96\xb6"), false, a.row + 1 < n, 21, false))
        select(a, a.row + 1);
    const bool muted = pv(a, a.row, "muted") != 0;
    if (look::key(a, "mute", X, Y + bh + g, bw, bh, T("MUTE"), muted, true, 21) && p)
        part_set(a, a.row, "muted", muted ? 0 : 1);
    if (look::key(a, "solo", X + bw + g, Y + bh + g, bw, bh, T("SOLO"), num(p, "solo") == 1, true, 21) && p)
        take_parts(a, call(a, "{\"call\":\"part_solo\",\"row\":" + std::to_string(a.row) + "}"));
    // (PANIC where QUIT was too: an app leaves as the system has it -- Apple's rule)
    if (look::key(a, "panic", X, Y + 2 * (bh + g), 2 * bw + g, bh, T("PANIC"), false, true, 21, false))
        call(a, "{\"call\":\"panic\"}");
    // THE JOG DIAL
    const float cx = 1123 - 50, cy = 64, r = 48;   // (clear of the keys: they end at 1014)
    const int steps = dial(a.K, a.jog, "jog", P(a, cx, cy), r * a.k);
    if (steps && p)
        field_set(a, a.field, field_get(a, a.field) + steps);
    look::dial_cap(a, cx, cy, r, a.jog.rot);
    text_c(a, a.bold, 14, cx, cy + r + 6, LCD, field_label(a, a.field));
}

}  // namespace nui
