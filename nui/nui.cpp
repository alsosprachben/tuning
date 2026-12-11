// nui.cpp -- CLAVITONE's NATIVE INTERFACE: the touch UI drawn by us on the
// GPU, in the engine's own process (nvlive --app), the web UI (ui/) its
// reference. SDL3 the window, touch and pen; Dear ImGui the layout, text and
// input; every control ours, in the front panel's colours and Ben's code7
// bitmap font (bdf.h). It talks to the engine as the web page does -- the
// same JSON calls (nv_ui_call) and pushes (nv_ui_poll) -- with no server,
// no browser, no socket.
//
// LIGHT AT REST: a frame is drawn only when something changed (an input, a
// push that differs from the last); otherwise the loop waits on events.
//
// TESTS (NUI_SCRIPT=FILE): a line each, "wait MS", "tap X Y" (a finger down
// and up there, in the 1920x1080 design's units), "shot PATH" (the frame as
// a PPM), "key ctrl+q" (a key pressed through SDL's queue), "page N" (a phone
// card's page, by number), "call JSON" (an API call), "meters JSON" (the
// display's load figures from here on, over the engine's), "quit" -- with
// SDL_VIDEODRIVER=offscreen, headless.
// NUI_HOSTED: the interface inside another program's view (the Audio Unit's panel, au/Panel.mm) --
// no SDL at all (it cannot run in an app extension on iOS), no window and no loop of ours: the
// parts of nui/run.h alone, the host's view their caller.
#ifndef NUI_HOSTED
#include <SDL3/SDL.h>
#else
#include <CoreFoundation/CoreFoundation.h>
#endif
#ifdef __APPLE__
#include <TargetConditionals.h>
#endif

#include <algorithm>
#include <chrono>
#include <functional>
#include <cmath>
#include <cstdio>
#include <fstream>
#include <sstream>
#include <string>
#include <thread>
#include <vector>

#include "imgui.h"
#ifndef NUI_HOSTED
#include "backends/imgui_impl_sdl3.h"
#endif

#ifndef NUI_HOSTED
#include "gfx.h"
#endif
#include "run.h"

#include "app.h"
#include "bdf.h"
#include "panel.h"
#include "parts.h"
#include "library.h"
#include "synth.h"
#include "stops.h"
#include "builder.h"
#include "piano.h"
#include "drums.h"
#include "kits.h"
#include "play.h"
#include "seq.h"
#include "keys.h"
#include "effects.h"
#include "amp.h"
#include "voice.h"
#include "matrix.h"
#include "channels.h"
#include "tuning.h"
#include "control.h"
#include "scenes.h"
#include "files.h"
#include "setup.h"
#include "help.h"
#include "sheet.h"

namespace nui {
// (a finger iOS cancelled: whatever it held on the keys or the pads let go)
static void touch_cancel(App &a, unsigned long long finger)
{
    keys_lift(a, finger);
    drums_lift(a, finger);
}
}  // namespace nui

namespace nui {

// (the system's languages, most wanted first: the first that has a table)
std::string lang_system()
{
#ifdef NUI_HOSTED
    // (hosted, on Apple's systems: the user's languages as the system lists them, "ja-JP" read as "ja")
    std::string hr = "en";
    if (CFArrayRef ls = CFLocaleCopyPreferredLanguages()) {
        for (CFIndex i = 0; i < CFArrayGetCount(ls); i++) {
            char buf[32] = "";
            if (!CFStringGetCString((CFStringRef)CFArrayGetValueAtIndex(ls, i), buf, sizeof buf, kCFStringEncodingUTF8))
                continue;
            std::string code(buf);
            code = code.substr(0, code.find('-'));
            if (lang_known(code.c_str())) {
                hr = code;
                break;
            }
        }
        CFRelease(ls);
    }
    return hr;
#else
    int n = 0;
    SDL_Locale **ls = SDL_GetPreferredLocales(&n);
    std::string r = "en";
    for (int i = 0; ls && i < n; i++)
        if (ls[i] && ls[i]->language && lang_known(ls[i]->language)) {
            r = ls[i]->language;
            break;
        }
    SDL_free(ls);
    return r;
#endif
}

// (SCENES after PARTS: a setup's parts arranged, then saved and brought back -- Ben 2026-11-25)
static const char *CARDS[][2] = {{"parts", N_("PARTS")}, {"scenes", N_("SCENES")}, {"library", N_("LIBRARY")},
                                 {"stops", N_("STOPS")}, {"builder", N_("BUILDER")}, {"piano", N_("PEDALS")},
                                 {"voice", N_("VOICE")}, {"play", N_("PLAY")}, {"seq", N_("SEQ")}, {"amp", N_("AMP")}, {"effects", N_("EFFECTS")},
                                 {"matrix", N_("MATRIX")}, {"channels", N_("CHANNELS")}, {"tuning", N_("TUNING")}, {"control", N_("CONTROL")},
                                 {"files", N_("FILES")}, {"setup", N_("SETUP")}};
// (each card's name on its tab, where a language may need a short form: the catalogue's "tab|..." texts)
[[maybe_unused]] static const char *TAB_NAMES[] = {
    NC_("tab", "PARTS"), NC_("tab", "SCENES"), NC_("tab", "LIBRARY"), NC_("tab", "STOPS"), NC_("tab", "BUILDER"),
    NC_("tab", "PEDALS"), NC_("tab", "VOICE"), NC_("tab", "PLAY"),    NC_("tab", "SEQ"),     NC_("tab", "AMP"),     NC_("tab", "EFFECTS"),
    NC_("tab", "MATRIX"), NC_("tab", "CHANNELS"), NC_("tab", "TUNING"), NC_("tab", "CONTROL"), NC_("tab", "FILES"), NC_("tab", "SETUP")};


extern "C" int nui_pick_wants_files(void);

// THE UNDERRUNS' NOTICE (Ben, 2026-12-09: the devices start on the settings that play fastest,
// "and we can pull back if the playing warrants" -- "when an underrun is reported, check the
// statistics for how often, and if a reasonable threshold is reached, give a non-interfering
// notice (like on the bottom-left), that goes away after, like 3 seconds, with a button to go
// to the device setup card, to fix it"). HOW OFTEN: the app's own underruns and the device's
// counted together; a DROPOUT is a rise of that count, rises within half a second one dropout
// (a single stall is several short callbacks); THREE DROPOUTS IN FIFTEEN SECONDS and the
// notice shows -- one at a start or a change of sound says nothing. Three seconds, at the
// bottom left over the card; then none for a minute, so it never nags. Its key is given to
// ImGui BEFORE the cards (the first item under a finger takes it) and drawn after them.
struct UrBox {
    bool on = false, hit = false;
    float x = 0, y = 0, w = 0, h = 0, bx = 0, bw = 0, tx = 0;
};
static UrBox underrun_notice(App &a)
{
    static constexpr double EVERY = 0.5, SPAN = 15.0, SHOW = 3.0, QUIET = 60.0;
    static constexpr int MANY = 3;
    UrBox b;
    const double now = ImGui::GetTime();
    if (a.meters.is(J::OBJ)) {
        const double tot = num(&a.meters, "underruns") + std::max(0.0, num(&a.meters, "xruns"));
        if (a.ur_seen >= 0.0 && tot > a.ur_seen && (a.ur_at.empty() || now - a.ur_at.back() >= EVERY))
            a.ur_at.push_back(now);
        a.ur_seen = tot;                // (a count that fell -- PANIC's reset, the output opened again -- begins again)
        // (the engine's supervisor let a debt go after a stall: said at once, each time)
        const double tr = num(&a.meters, "time_resets");
        if (a.tr_seen >= 0.0 && tr > a.tr_seen) {
            a.ur_show_until = now + 2 * SHOW;
            a.ur_timing = true;
        }
        a.tr_seen = tr;
    }
    while (!a.ur_at.empty() && now - a.ur_at.front() > SPAN)
        a.ur_at.erase(a.ur_at.begin());
    if ((int)a.ur_at.size() >= MANY && now >= a.ur_quiet_until && now >= a.ur_show_until) {
        a.ur_timing = false;
        a.ur_show_until = now + SHOW;
        a.ur_quiet_until = now + QUIET;
        a.ur_at.clear();
    }
    if (now >= a.ur_show_until && !a.ur_held)
        return b;
    a.animate = true;                   // (frames until it is gone)
    const std::string word = a.ur_timing ? T("TIMING RESET AFTER A STALL") : T("UNDERRUNS"), key = T("DEVICE SETUP");
    b.on = true;
    const float sz = 21;                // (a key's letters, as the cards')
    b.h = 56;
    b.tx = 12;
    b.bw = text_w(a, a.bold, sz, key) + 28;
    b.w = b.tx + text_w(a, a.bold, sz, word) + 12 + b.bw + 6;
    b.x = 6;
    b.y = a.H - 6 - b.h;
    b.bx = b.x + b.w - 6 - b.bw;
    ImGui::SetCursorScreenPos(P(a, b.bx, b.y + 6));
    b.hit = ImGui::InvisibleButton("urkey", ImVec2(b.bw * a.k, (b.h - 12) * a.k));
    a.ur_held = ImGui::IsItemActive();
    ImGui::SetCursorScreenPos(P(a, b.x, b.y));          // (the rest of it: a touch there goes to nothing under it)
    ImGui::InvisibleButton("urbox", ImVec2(b.w * a.k, b.h * a.k));
    if (b.hit) {
        a.card = "setup";
        a.cards_open = false;
        a.goto_device = true;
        a.ur_show_until = 0.0;
        a.ur_held = false;
    }
    return b;
}
static void underrun_notice_draw(App &a, const UrBox &b)
{
    if (!b.on || b.hit)
        return;
    const float sz = 21;
    rect(a, b.x - 1, b.y - 1, b.w + 2, b.h + 2, BAD, 7.0f);
    rect(a, b.x, b.y, b.w, b.h, PAGE, 6.0f);
    audit_box(a, b.x, b.y, b.w - b.bw - 6, b.h);
    text(a, a.bold, sz, b.x + b.tx, b.y + (b.h - a.lh(sz)) / 2 - 1, BAD, a.ur_timing ? T("TIMING RESET AFTER A STALL") : T("UNDERRUNS"));
    audit_box(a, b.bx, b.y + 6, b.bw, b.h - 12);
    look::key_cap(a, b.bx, b.y + 6, b.bw, b.h - 12, a.ur_held, true);
    text_c(a, a.bold, sz, b.bx + b.bw / 2, b.y + 6 + (a.ur_held ? look::cap_sink(b.h - 12) : 0.0f) + (b.h - 12 - a.lh(sz)) / 2 - 1, SILK,
           T("DEVICE SETUP"));
}

static void draw(App &a)
{
    const ImGuiIO &io = ImGui::GetIO();
    // (the rect the layout fits: the safe area where the window has one, else the whole)
    const float sx = a.safe_w > 0 ? a.safe_x : 0.0f, sy = a.safe_w > 0 ? a.safe_y : 0.0f;
    const ImVec2 ds = a.safe_w > 0 ? ImVec2(a.safe_w, a.safe_h) : io.DisplaySize;
    // THE LAYOUT: the iPad's where the screen is its shape (narrower than 16:10.5) or NUI_LAYOUT=ipad says so
    {
        const char *lay = getenv("NUI_LAYOUT");
        // (the phone's: NUI_LAYOUT=phone, or a screen under 500 points tall -- a phone in landscape)
#ifdef __ANDROID__
        // (Android's window is in pixels: its height in points, the display's density out)
        const float dens = std::max(1.0f, SDL_GetDisplayContentScale(SDL_GetPrimaryDisplay()));
        a.ph = lay ? !strcmp(lay, "phone") : ds.y / dens < 500.0f;
        // ANDROID's TABLETS are wider than an iPad: 16:10 and 5:3, their safe
        // areas ~1.7-1.8 -- at the desktop's 1.45 they took the laptop's layout
        // drawn at 0.62-0.67. The tablet's to 1.9 where under 1000 dp tall (a
        // 16:10 at ~1.0, the iPad mini's canvas with bars at the sides); a big
        // one (a 14.6-inch's 1848x1107) keeps the laptop's, at its own size
        const bool droid_tab = ds.x / std::max(1.0f, ds.y) < 1.9f && ds.y / dens < 1000.0f;
#else
        a.ph = lay ? !strcmp(lay, "phone") : ds.y < 500.0f;
#endif
        // (the iPad's on an iPad's shape; a Mac's or a desktop's window keeps the laptop's down
        //  to 1.45 -- a 16:10 screen, a window with its title bar -- its cards as tall as the window)
#if defined(NUI_HOSTED)
        // (hosted -- a panel in another program's window, never a whole screen: the iPad's layout at
        //  any shape, the laptop's being for 1920 points across)
        const float narrow = 1.0e6f;
#elif defined(__APPLE__) && TARGET_OS_IPHONE
        const float narrow = 1.65f;
#else
        const float narrow = 1.45f;
#endif
#ifdef __ANDROID__
        a.tab = a.ph || (lay ? !strcmp(lay, "ipad") : droid_tab);
        (void)narrow;
#else
        a.tab = a.ph || (lay ? !strcmp(lay, "ipad") : ds.x / std::max(1.0f, ds.y) < narrow);
#endif
        a.W = a.ph ? 832.0f : a.tab ? 1133.0f : 1920.0f;
        // (the iPad's as tall as the screen's shape: 744 on an iPad mini's
        //  1133x744, 787 on an 11-inch iPad's 1180x820 -- the cards' feet follow, card_y1)
        a.H = a.ph ? std::max(400.0f, std::floor(832.0f * ds.y / std::max(1.0f, ds.x)))
            : a.tab ? std::max(744.0f, std::floor(1133.0f * ds.y / std::max(1.0f, ds.x)))
                    : std::min(1324.0f, std::max(1080.0f, std::floor(1920.0f * ds.y / std::max(1.0f, ds.x))));
        a.ts = a.tab ? 0.5f : 1.0f;
    }
    a.k = std::min(ds.x / a.W, ds.y / a.H);
    // THE STRIP: the phone's layout shrunk to such an area's height drew at 0.59 (Ben, 2026-12-11:
    // "the pixels are too small"). A column of keys at the left, a point a unit; the card beside
    // it -- its own layout for the area where it has one (App::tight), else the phone's card
    // shrunk to fit. (A sheet or the help: the whole layout.)
    a.strip = a.ph && ds.x / std::max(1.0f, ds.y) > 2.5f && !a.sheet.open && a.help.empty();
    a.tight = a.strip && a.tight_req && a.tight_card == a.card && !a.cards_open && !a.strip_disp;
    a.cw = 820.0f;
    const float strip_col = 88.0f;
    float strip_k = 1.0f;
    ImVec2 strip_card(0, 0), strip_disp_org(0, 0);
    if (a.strip) {
        strip_k = std::min((ds.x - strip_col) / 832.0f, ds.y / 300.0f);
        const float cx = sx + strip_col + (ds.x - strip_col - 832.0f * strip_k) / 2, cy = sy + (ds.y - 300.0f * strip_k) / 2;
        strip_card = ImVec2(std::floor(cx), std::floor(cy - 100.0f * strip_k));     // (the card's top, 106, at 6)
        strip_disp_org = ImVec2(std::floor(cx), std::floor(cy + 6.0f * strip_k));
        if (a.tight) {
            strip_k = 1.0f;
            a.cw = ds.x - strip_col - 2.0f;
            a.H = ds.y + 106.0f;
            strip_card = ImVec2(std::floor(sx + strip_col - 6.0f), std::floor(sy + 3.0f - 106.0f));
        }
        a.k = 1.0f;                     // (the column's)
    }
    a.K.k = a.k;
    a.org = ImVec2(std::floor(sx + (ds.x - a.W * a.k) / 2), std::floor(sy + (ds.y - a.H * a.k) / 2));
    if (a.strip)
        a.org = ImVec2(std::floor(sx), std::floor(sy));
    ImGui::SetNextWindowPos(ImVec2(0, 0));
    ImGui::SetNextWindowSize(io.DisplaySize);
    ImGui::PushStyleVar(ImGuiStyleVar_WindowPadding, ImVec2(0, 0));
    ImGui::PushStyleVar(ImGuiStyleVar_WindowBorderSize, 0.0f);
    ImGui::PushStyleColor(ImGuiCol_WindowBg, ImGui::ColorConvertU32ToFloat4(PAGE));
    ImGui::Begin("clavitone", nullptr, ImGuiWindowFlags_NoDecoration | ImGuiWindowFlags_NoMove |
                                            ImGuiWindowFlags_NoBringToFrontOnFocus | ImGuiWindowFlags_NoScrollWithMouse);
    // (the bitmap font's pixels sampled as pixels)
    dl()->AddCallback(ImGui::GetPlatformIO().DrawCallback_SetSamplerNearest, nullptr);
    if (!a.help.empty() && a.help[0] == '@')        // (a ? touched: the viewer opened at its topic)
        help_open(a, a.help.substr(1));
    if (a.sheet.open) {                 // A CONTROL's SHEET, over everything while it is open
        draw_sheet(a);
        ImGui::End();
        ImGui::PopStyleColor();
        ImGui::PopStyleVar(2);
        return;
    }
    if (!a.help.empty()) {              // THE HELP, over everything while it is open
        draw_help(a);
        ImGui::End();
        ImGui::PopStyleColor();
        ImGui::PopStyleVar(2);
        return;
    }
    const UrBox ub = underrun_notice(a);            // (its key first: what is under it does not take the touch)
    const int nc = (int)(sizeof CARDS / sizeof CARDS[0]);
    if (a.ph) {                         // THE PHONE's: two rows, then the card (or the cards' menu over it)
        std::string title;
        for (int i = 0; i < nc; i++)
            if (a.card == CARDS[i][0])
                title = T(CARDS[i][1]);
        if (a.strip) {
            // THE STRIP's COLUMN: the cards' menu, the part keys, PANIC, and the display's page
            const ImVec2 col_org = a.org;
            const float bx = 3, bw = strip_col - 6, bh = 44, st = std::max(45.0f, (ds.y - 6.0f - bh) / 4.0f);
            auto card_scale = [&](const ImVec2 &o) {
                a.k = a.K.k = strip_k;
                a.org = o;
            };
            if (a.strip_disp && !a.cards_open) {    // (the display and its seven fields, where the card was:
                                                    //  first, its plate under the column's keys)
                card_scale(strip_disp_org);
                draw_display_phone(a);
                a.k = a.K.k = 1.0f;
                a.org = col_org;
            }
            const J *p = part(a, a.row);
            const int n = nparts(a);
            if (button(a, "cards", bx, 3, bw, bh, fit(a, a.bold, 14, title, bw - 22) + " \xe2\x96\xbe", a.cards_open, true, 14))
                a.cards_open = !a.cards_open;
            if (look::key(a, "prev", bx, 3 + st, (bw - 4) / 2, bh, "\xe2\x97\x80", false, a.row > 0, 21, false))
                select(a, a.row - 1);
            if (look::key(a, "next", bx + (bw + 4) / 2, 3 + st, (bw - 4) / 2, bh, "\xe2\x96\xb6", false, a.row + 1 < n, 21, false))
                select(a, a.row + 1);
            const bool muted = pv(a, a.row, "muted") != 0;
            if (look::key(a, "mute", bx, 3 + 2 * st, (bw - 4) / 2, bh, T("MUTE"), muted, true, 14) && p)
                part_set(a, a.row, "muted", muted ? 0 : 1);
            if (look::key(a, "solo", bx + (bw + 4) / 2, 3 + 2 * st, (bw - 4) / 2, bh, T("SOLO"), num(p, "solo") == 1, true, 14) && p)
                take_parts(a, call(a, "{\"call\":\"part_solo\",\"row\":" + std::to_string(a.row) + "}"));
            if (look::key(a, "panic", bx, 3 + 3 * st, bw, bh, T("PANIC"), false, true, 21, false))
                call(a, "{\"call\":\"panic\"}");
            if (button(a, "strip_disp", bx, 3 + 4 * st, bw, bh, T("PART"), a.strip_disp, true, 21))
                a.strip_disp = !a.strip_disp;
            if (a.strip_disp && !a.cards_open) {
                ImGui::End();
                ImGui::PopStyleColor();
                ImGui::PopStyleVar(2);
                return;
            }
            card_scale(strip_card);
        } else {
        draw_display_phone(a);
        draw_corner_jog(a);
        if (button(a, "cards", 6, 56, 150, 44, title + " \xe2\x96\xbe", a.cards_open, true, 21))
            a.cards_open = !a.cards_open;
        }
        look::module(a, 6, 106, a.cw, a.H - 112, 6.0f);
        if (a.cards_open) {             // (every card a key, and the help: one tap away)
            const float gx = 14, gy = 114, cw = (804 - 4 * 8) / 5.0f, ch = 56;
            for (int i = 0; i <= nc; i++) {
                const float x = gx + (i % 5) * (cw + 8), y = gy + (i / 5) * (ch + 8);
                if (i == nc) {
                    if (button(a, "help", x, y, cw, ch, T("HELP"), false, true, 21)) {
                        a.cards_open = false;
                        help_open(a, "basics");
                    }
                } else if (button(a, CARDS[i][0], x, y, cw, ch, T(CARDS[i][1]), a.card == CARDS[i][0], true, 21)) {
                    a.card = CARDS[i][0];
                    a.cards_open = false;
                }
            }
            ImGui::End();
            ImGui::PopStyleColor();
            ImGui::PopStyleVar(2);
            return;
        }
        a.page_menu = false;
        a.tight_req = false;            // (asked again by the card drawn now, where it has the strip's own layout)
    } else if (a.tab) {                        // THE iPad's: the panel shorter, the tabs 44 points tall, the card below
        draw_display_tab(a);
        draw_keys_tab(a);
        const float X = 10, Y = 160, gap = 4, w = (1113 - gap * nc - 44) / nc;
        float tsz = 21;                 // (one size along the row: the larger only if every name fits it)
        for (int i = 0; i < nc; i++)
            if (text_w(a, a.bold, 21, TC("tab", CARDS[i][1])) > w - 8)
                tsz = 14;
        for (int i = 0; i < nc; i++)
            if (button(a, CARDS[i][0], X + i * (w + gap), Y, w, 44, TC("tab", CARDS[i][1]), a.card == CARDS[i][0], true, tsz))
                a.card = CARDS[i][0];
        if (button(a, "help", X + nc * (w + gap), Y, 44, 44, "?", false, true, 21))
            help_open(a, "basics");
        look::module(a, 10, 210, 1113, a.H - 220, 6.0f);
    } else {
        draw_display(a);
        draw_keys(a);
        // THE CARD TABS, and the card (each built from the web's in turn)
        const float X = 14, Y = 276, gap = 8, w = (1892 - gap * nc - 56) / nc;
        for (int i = 0; i < nc; i++)
            if (button(a, CARDS[i][0], X + i * (w + gap), Y, w, 46, TC("tab", CARDS[i][1]), a.card == CARDS[i][0]))
                a.card = CARDS[i][0];
        if (button(a, "help", X + nc * (w + gap), Y, 56, 46, "?"))
            help_open(a, "basics");
        look::module(a, 14, 338, 1892, a.H - 352, 10.0f);     // (to the window's foot: 728 at 1080)
    }
    // (a file the system handed the app -- Android's "open with": the FILES card, where it is chosen)
    if (nui_pick_wants_files())
        a.card = "files";
    piano_card(a, a.card == "piano");   // (the engine pushes the pedals only while it is open)
    voice_card(a, a.card == "voice");   // (...and the part's knobs)
    if (a.card != "amp")
        amp_open(a, false);             // (...and the amp's only while its card is)
    // (the cards' names before PLAY: the keyboard, the pads and the kits -- a test's, a tour's -- are PLAY's)
    if (a.card == "keys" || a.card == "drums" || a.card == "kits")
        a.card = "play";
    drums_card(a, a.card == "play" || a.card == "seq");   // (...and the kit and its hits)
    seq_card(a, a.card == "seq");       // (...and the sequencer's step)
    play_card(a, a.card == "play");     // (the keyboard or the pads: what the other held let go)
    effects_card(a, a.card == "effects");
    matrix_card(a, a.card == "matrix");
    channels_card(a, a.card == "channels");   // (the engine pushes each channel's state while it is open)
    tuning_card(a, a.card == "tuning");
    control_card(a, a.card == "control");
    scenes_card(a, a.card == "scenes" || a.card == "control");   // (the metronome is on the Control card)
    files_card(a, a.card == "files");
    setup_card(a, a.card == "setup");
    builder_card(a, a.card == "builder");
    // (on the iPad, a card not yet laid out for it says so)
    static const std::set<std::string> TAB_READY = {"parts", "library", "synth", "stops", "builder", "piano", "voice", "play", "seq", "amp", "effects", "matrix", "channels", "tuning", "control", "scenes", "files", "setup"};
    // (on the phone, a card not laid out for its height: the iPad's height, the
    //  phone's width, scrolled -- a drag on the card's empty ground, or the wheel)
    static const std::set<std::string> PHONE_READY = {"parts", "library", "synth", "stops", "builder", "amp", "piano", "voice", "matrix", "channels", "tuning", "play", "seq", "setup", "effects", "control", "files", "scenes"};
    static std::map<std::string, float> card_scroll, card_foot;     // (the foot: as drawn last frame, in iPad units)
    const bool virt = a.ph && !PHONE_READY.count(a.card);
    const ImVec2 org0 = a.org;
    float vscroll = 0, vmax = 0;
    a.vcard_push = 0;
    a.vcard_grab = false;
    if (virt) {
        float &sc = card_scroll[a.card];
        const float top = 106, bot = a.H - 6, view = bot - top - 4;
        const auto ft = card_foot.find(a.card);
        const float content = (ft != card_foot.end() ? std::min(728.0f, ft->second) : 728.0f) + 8 - 210;
        vmax = std::max(0.0f, content - view);
        if (const char *s0 = getenv("NUI_CARD_SCROLL"))     // (the tour's: a card shown scrolled to its foot)
            sc = (float)atof(s0) * vmax;
        sc = std::max(0.0f, std::min(sc, vmax));
        vscroll = sc;
        ImGui::PushClipRect(P(a, 6, top + 2), P(a, 826, bot - 2), true);
        a.org.y = std::floor(a.org.y + (top - 210 - sc) * a.k);
        a.vcard = true;
    }
    if (a.card == "synth") {            // (the SYNTH card is the VOICE card's PANEL now: help, a session, a tour)
        a.card = "voice";
        g_voice.view = 1;
    }
    const int vtx0 = dl()->VtxBuffer.Size;  // (what the card draws: its lowest point, for its scroll's reach)
    if (a.ph && !virt) {
    } else if (a.tab && !TAB_READY.count(a.card)) {
        text(a, a.font, 21, 24, 226, SILK_DIM, T("This card's iPad layout is still to come; the laptop's has it."));
    } else if (a.card == "parts") {
        draw_parts(a);
    } else if (a.card == "library") {
        draw_library(a);
    } else if (a.card == "synth") {
        draw_synth(a);
    } else if (a.card == "stops") {
        draw_stops(a);
    } else if (a.card == "builder") {
        draw_builder(a);
    } else if (a.card == "piano") {
        draw_piano(a);
    } else if (a.card == "voice") {
        draw_voice(a);
    } else if (a.card == "play") {
        draw_play(a);
    } else if (a.card == "seq") {
        draw_seq(a);
    } else if (a.card == "amp") {
        draw_amp(a);                    // (amp_open: the engine pushes the card's state while it is up)
    } else if (a.card == "effects") {
        draw_effects(a);
    } else if (a.card == "matrix") {
        draw_matrix(a);
    } else if (a.card == "channels") {
        draw_channels(a);
    } else if (a.card == "tuning") {
        draw_tuning(a);
    } else if (a.card == "control") {
        draw_control(a);
    } else if (a.card == "scenes") {
        draw_scenes(a);
    } else if (a.card == "files") {
        draw_files(a);
    } else if (a.card == "setup") {
        draw_setup(a);
    } else {
        std::string title;
        for (int i = 0; i < nc; i++)
            if (a.card == CARDS[i][0])
                title = T(CARDS[i][1]);
        text(a, a.bold, 14, 34, 356, SILK, title);
        text(a, a.font, 21, 34, 400, SILK_DIM, T("Not built in the native interface yet: the web interface has it (nvlive --ui)."));
    }
    if (a.ph && !virt) {                // (the phone's own cards)
        if (a.card == "parts")
            draw_parts(a);
        else if (a.card == "library")
            draw_library(a);
        else if (a.card == "synth")
            draw_synth(a);
        else if (a.card == "stops")
            draw_stops(a);
        else if (a.card == "builder")
            draw_builder(a);
        else if (a.card == "amp")
            draw_amp(a);
        else if (a.card == "piano")
            draw_piano(a);
        else if (a.card == "voice")
            draw_voice(a);
        else if (a.card == "matrix")
            draw_matrix(a);
        else if (a.card == "channels")
            draw_channels(a);
        else if (a.card == "tuning")
            draw_tuning(a);
        else if (a.card == "play")
            draw_play(a);
        else if (a.card == "seq")
            draw_seq(a);
        else if (a.card == "setup")
            draw_setup(a);
        else if (a.card == "effects")
            draw_effects(a);
        else if (a.card == "control")
            draw_control(a);
        else if (a.card == "files")
            draw_files(a);
        else if (a.card == "scenes")
            draw_scenes(a);
    }
    if (virt) {                         // (the scrolled card's place: a rail at its right edge)
        // (its scroll: a touch on the card that no control took, dragged; or the wheel off a control --
        //  judged after the card, so a control under the finger always has it first)
        static bool sdrag = false;
        static float sy0 = 0, ss0 = 0;
        float &sc = card_scroll[a.card];
        const ImGuiIO &io = ImGui::GetIO();
        const float my = (io.MousePos.y - org0.y) / a.k, mx = (io.MousePos.x - org0.x) / a.k;
        const bool in = mx >= 6 && mx < 826 && my >= 106 && my < a.H - 6;
        if ((ImGui::IsMouseClicked(0) && in && !ImGui::IsAnyItemActive()) || (a.vcard_grab && !sdrag)) {
            sdrag = true;               // (a button's press dragged comes here too: from where the finger is now)
            sy0 = my;
            ss0 = sc;
        }
        if (sdrag && ImGui::IsMouseDown(0))
            sc = std::max(0.0f, std::min(vmax, ss0 - (my - sy0)));
        else
            sdrag = false;
        if (a.vcard_push != 0)          // (what a list or the pads could not scroll: the card's)
            sc = std::max(0.0f, std::min(vmax, sc + a.vcard_push));
        if (in && io.MouseWheel != 0 && !ImGui::IsAnyItemHovered())
            sc = std::max(0.0f, std::min(vmax, sc - io.MouseWheel * 40));
        if (sdrag)
            a.animate = true;
        {
            float lo = 0;
            const ImDrawList *d = dl();
            for (int i = vtx0; i < d->VtxBuffer.Size; i++)
                lo = std::max(lo, d->VtxBuffer[i].pos.y);
            const float foot = (lo - a.org.y) / a.k;            // (in the card's own units)
            if (std::fabs(card_foot[a.card] - foot) > 1)
                a.animate = true;                               // (its reach changed: drawn again with it)
            card_foot[a.card] = foot;
        }
        a.org = org0;
        a.vcard = false;
        ImGui::PopClipRect();
        if (vmax > 0) {
            const float top = 110, h = a.H - 6 - 4 - top, th = std::max(30.0f, h * h / (h + vmax));
            rect(a, 821, top, 3, h, IM_COL32(0x2b, 0x2f, 0x34, 255), 1.5f);
            rect(a, 821, top + (h - th) * vscroll / vmax, 3, th, SILK_DIM, 1.5f);
        }
    }
    underrun_notice_draw(a, ub);
    ImGui::End();
    ImGui::PopStyleColor();
    ImGui::PopStyleVar(2);
}

// (the tests': a script's "meters JSON" -- these figures over the engine's from then on, so a
//  shot can show the display's load at its widest, a warning lit: examples/nui_load_check.py)
static J g_test_meters;
static void test_meters_over(App &a)
{
    if (!g_test_meters.is(J::OBJ))
        return;
    if (!a.meters.is(J::OBJ))
        a.meters = sess::obj();
    for (const auto &kv : g_test_meters.o)
        a.meters.o[kv.first] = kv.second;
}
// ...and the engine's pushes: true if the screen should change
static bool poll(App &a)
{
    char *s = nv_ui_poll(a.h, a.w);
    if (!s)
        return false;
    J m;
    sess::parse(s, m);
    nv_ui_free(s);
    bool changed = false;
    if (const J *x = m.get("meters")) {
        std::string t = sess::dump(*x);
        if (t != a.last_meters) {
            a.last_meters = t;
            a.meters = *x;
            test_meters_over(a);
            changed = true;
        }
    }
    if (const J *x = m.get("build")) {
        a.build = *x;
        changed = true;
    }
    if (const J *x = m.get("synth")) {     // (the part's synth as the engine has it: the Messenger's knobs, a preset)
        if ((int)num(x, "row", -1) == a.row && (int)num(x, "layer") == g_syn.layer) {
            g_syn.synth = *x;
            g_syn.for_row = a.row;
            g_syn.text.clear();
            changed = true;
        }
    }
    if (m.get("setup") || m.get("module")) {
        su_take(m);
        changed = true;
    }
    if (m.get("files") || m.get("list")) {
        fl_take(m);
        changed = true;
    }
    if (m.get("scenes")) {
        sc_take(m);
        changed = true;
    }
    if (m.get("control")) {
        ct_take(m);
        changed = true;
    }
    if (m.get("tuning")) {
        tn_take(m);
        changed = true;
    }
    if (m.get("matrix")) {
        mx_take(a, m);
        changed = true;
    }
    if (m.get("chans")) {
        ch_take(m);
        changed = true;
    }
    if (const J *x = m.get("effects")) {
        g_fx.e = *x;
        changed = true;
    }
    if (const J *x = m.get("drums")) {
        drums_take(a, *x);
        changed = true;
    }
    if (m.get("seq") || m.get("seq_pos")) {     // (the sequencer: its state, the step it is on)
        seq_take(m);
        changed = true;
    }
    if (const J *x = m.get("hits")) {      // (the pads lit as they are played)
        drums_hits(*x);
        changed = true;
    }
    if (const J *x = m.get("piano")) {
        piano_take(a, *x);
        changed = true;
    }
    if (const J *x = m.get("voicing")) {   // (the VOICE card's: the part's knobs, its rebuild)
        voice_take(a, *x);
        changed = true;
    }
    if (const J *x = m.get("amp")) {       // (the AMP card's: its valve, its Leslie, as a wheel or a file moves them)
        amp_take(a, *x);
        changed = true;
    }
    if (const J *x = m.get("stops")) {     // (the part's registration: a file's, a preset's, a new organ)
        stops_take(*x, a);
        changed = true;
    }
    if (const J *x = m.get("parts")) {
        a.parts = *x;
        a.row = std::min(a.row, std::max(0, nparts(a) - 1));
        changed = true;
    }
    return changed;
}

// ---- tests: the text audit's report on a shot (NUI_TEXT_AUDIT): appended,
// a "== SHOT" line and then CUT, OVERLAP and SPILL lines, tab-separated
static void audit_write(const char *path, const std::string &shot)
{
    const Audit &A = audit();
    FILE *f = fopen(path, "a");
    if (!f)
        return;
    fprintf(f, "== %s\n", shot.c_str());
    for (const auto &c : A.cuts)
        fprintf(f, "CUT\t%s\n", c.c_str());
    if (getenv("NUI_TEXT_AUDIT_ALL"))       // (every text box, for a probe)
        for (const auto &t : A.texts)
            fprintf(f, "TEXT\t%s\t%.1f,%.1f %.1fx%.1f\n", t.s.c_str(), t.x0, t.y0, t.x1 - t.x0, t.y1 - t.y0);
    const float m = 1.0f;               // (a pixel's touch is not an overlap)
    const auto &T = A.texts;
    for (size_t i = 0; i < T.size(); i++)
        for (size_t j = i + 1; j < T.size(); j++) {
            const auto &p = T[i], &q = T[j];
            if (p.s == q.s && std::fabs(p.x0 - q.x0) < 3 && std::fabs(p.y0 - q.y0) < 3)
                continue;               // (the same text drawn twice: a shadow, an engraving)
            if (p.x0 + m < q.x1 && q.x0 + m < p.x1 && p.y0 + m < q.y1 && q.y0 + m < p.y1)
                fprintf(f, "OVERLAP\t%s\t%s\t%.0f,%.0f\n", p.s.c_str(), q.s.c_str(), p.x0, p.y0);
            // (two texts on one line closer than a space: read as one -- "LEVEL FEEDBACK")
            else if (std::fabs((p.y1 - p.y0) - (q.y1 - q.y0)) < 1 &&
                     std::min(p.y1, q.y1) - std::max(p.y0, q.y0) > 2.0f) {
                // (two texts of one size: a big number beside its name is set apart by its size)
                // (side by side, at all level with each other)
                const float gap = p.x0 < q.x0 ? q.x0 - p.x1 : p.x0 - q.x1;
                if (gap >= -m && gap < std::min(10.0f, 0.6f * (p.y1 - p.y0)))
                    fprintf(f, "CROWD\t%s\t%s\t%.0f,%.0f\tgap %.1f\n", p.s.c_str(), q.s.c_str(), p.x0, p.y0, gap);
            }
        }
    for (const auto &t : T) {
        // (the smallest box its centre is in: a button, a pocket, a plate)
        const float cx = (t.x0 + t.x1) / 2, cy = (t.y0 + t.y1) / 2;
        const Audit::Box *in = nullptr;
        for (const auto &b : A.boxes)
            if (cx >= b.x0 && cx <= b.x1 && cy >= b.y0 && cy <= b.y1 &&
                (!in || (b.x1 - b.x0) * (b.y1 - b.y0) < (in->x1 - in->x0) * (in->y1 - in->y0)))
                in = &b;
        if (in && (t.x0 < in->x0 - m || t.x1 > in->x1 + m || t.y0 < in->y0 - m || t.y1 > in->y1 + m))
            fprintf(f, "SPILL\t%s\t%.0f,%.0f\tbox %.0f,%.0f %.0fx%.0f\n", t.s.c_str(), t.x0, t.y0, in->x0, in->y0,
                    in->x1 - in->x0, in->y1 - in->y0);
    }
    fclose(f);
}

// ---- tests: the script's steps (NUI_SCRIPT)
struct Step {
    std::string op, arg;
    float x = 0, y = 0, x1 = 0, y1 = 0;
    int ms = 0;
};
// (a path from "~/": under HOME -- iOS's app container, where a test's script and shots go)
static std::string home_path(const std::string &p)
{
    const char *h = getenv("HOME");
    return p.rfind("~/", 0) == 0 && h ? std::string(h) + p.substr(1) : p;
}
static std::vector<Step> load_script(const char *path)
{
    std::vector<Step> out;
    std::ifstream f(path);
    std::string l;
    while (std::getline(f, l)) {
        std::istringstream s(l);
        Step st;
        s >> st.op;
        if (st.op == "wait")
            s >> st.ms;
        else if (st.op == "tap")
            s >> st.x >> st.y;
        else if (st.op == "drag")             // (drag X0 Y0 X1 Y1 MS: a finger down, moved there, up)
            s >> st.x >> st.y >> st.x1 >> st.y1 >> st.ms;
        else if (st.op == "press") {          // (press X Y MS: a finger held still there, then up -- a long-press)
            s >> st.x >> st.y >> st.ms;
            st.op = "drag";
            st.x1 = st.x;
            st.y1 = st.y;
        } else if (st.op == "fingers")          // (fingers N: N fingers resting -- fine mode at 2)
            s >> st.ms;
        else if (st.op == "shot" || st.op == "key" || st.op == "card")   // (card NAME: that card shown; key ctrl+q: a key pressed, its modifier held -- through SDL's queue)
            s >> st.arg;
        else if (st.op == "page")             // (page N: the phone card's page N, wherever its key is in this language)
            s >> st.ms;
        else if (st.op == "prog")             // (prog P V: the selected part given program P's variation V, as a LIBRARY tile's tap;
            s >> st.ms >> st.x >> st.arg;     //  prog N 0 kit: drum set N)
        else if (st.op == "call" || st.op == "meters")    // (call JSON: an API call, as a card makes it -- the rest of the line;
            std::getline(s >> std::ws, st.arg);           //  meters JSON: the display's load figures from here on, over the engine's)
        if (!st.op.empty() && st.op[0] != '#')
            out.push_back(st);
    }
    return out;
}
}  // namespace nui

// THE SYSTEM's FILE PICKER (iOS's: the app shell's, ios/main.mm, defines
// these over the defaults here -- none elsewhere): whether there is one, open
// it for MIDI files, and take a file picked (copied into the app's own
// folders; its path into buf: 1, else 0)
extern "C" __attribute__((weak)) int nui_pick_available(void) { return 0; }
extern "C" __attribute__((weak)) void nui_pick_midi(void) {}
extern "C" __attribute__((weak)) int nui_pick_take(char *, int) { return 0; }
// (a file waiting that came from outside the picker -- Android's "open with":
//  1 shows the FILES card, which takes it; Android's shell defines it)
extern "C" __attribute__((weak)) int nui_pick_wants_files(void) { return 0; }
// THE SYSTEM's BLUETOOTH MIDI PAIRING (the Setup card's BLUETOOTH MIDI: iOS's
// and the Mac's CABTMIDICentralViewController, Android's scan -- each app
// shell's; none on Linux, where the desktop pairs): whether there is one, open it
extern "C" __attribute__((weak)) int nui_bt_midi_available(void) { return 0; }
extern "C" __attribute__((weak)) void nui_bt_midi_pair(void) {}
// (the system's battery saver: 1 on, 0 off, under 0 not told -- Android's shell asks its PowerManager;
//  NUI_POWER_SAVE=0|1 a test's, to see the Setup card's line)
extern "C" __attribute__((weak)) int nui_power_save(void)
{
    const char *e = getenv("NUI_POWER_SAVE");
    return e ? atoi(e) : -1;
}

// THE WINDOW, on the calling thread until it closes: 0, or why it could not open
// (stopped: the host's own stop -- Ctrl-C, the engine ending -- asked each turn)
// THE INTERFACE IN PARTS (nui/run.h). nui_run below is the app's: SDL's window, SDL's events, a
// loop of its own. A HOST's VIEW (the Audio Unit's, later) has its own window, events and frame
// clock, so what is not SDL's is here, callable from either: the context and its fonts made
// (ui_create, ui_load), the fingers and the leaving told (ui_finger, ui_finger_up, ui_leave), the
// state moved on and "is there a frame to draw" answered (ui_step), the frame drawn into ImGui
// (ui_draw: the caller presents it, then ui_drawn), and the end (ui_stop, ui_destroy). The loop's
// own variables are the Ui's members; the code is the loop's, moved.
namespace nui {

struct Ui {
    int unit_ch = -1;                       // (ui_unit)
    ImGuiContext *ctx = nullptr;
    App a;
    Bdf c7, c7w, c7sc, c7t, fb;             // (the fonts' sources: the atlas reads them while it lives)
    std::vector<Step> script;               // (NUI_SCRIPT: a test's steps)
    size_t si = 0;
    std::chrono::steady_clock::time_point t_wait;
    int settle = 3;                         // (frames to draw after a change: ImGui's own state settles)
    int pending_up = 0;
    float tap_x = 0, tap_y = 0;
    bool dragging = false;                  // (a scripted drag in progress: from, to, its frames left and all)
    ImVec2 d0, d1;
    int dframes = 0, dleft = 0;
    int script_fingers = 0;
    std::string shot_path;                  // (a shot: the third frame drawn after its step, read before it is shown)
    int shot_in = 0;
    bool shoot = false;
    std::function<void(const std::string &)> key;     // (a scripted key press, as the platform sends one)
};

Ui *ui_create()
{
    Ui *u = new Ui;
    IMGUI_CHECKVERSION();
    u->ctx = ImGui::CreateContext();
    ImGui::SetCurrentContext(u->ctx);
    ImGuiIO &io = ImGui::GetIO();
    io.IniFilename = nullptr;
    // (lines smoothed by their geometry, not by the font texture's baked rows: the texture is sampled
    //  as pixels, for the bitmap font, and a knob's ring drawn through it came out in steps -- Ben
    //  2026-12-10: "antialias the circular yellow and black value curves around the knobs")
    ImGui::GetStyle().AntiAliasedLinesUseTex = false;
    io.ConfigFlags |= ImGuiConfigFlags_NoMouseCursorChange;
    return u;
}

// (after the renderer is started on the context: the fonts, the engine's state, the test's script)
void ui_unit(Ui *u, int channel) { u->unit_ch = channel; }

bool ui_load(Ui *u, nv_host *h, const char *fonts_dir)
{
    ImGui::SetCurrentContext(u->ctx);
    ImGuiIO &io = ImGui::GetIO();
    App &a = u->a;
    Bdf &c7 = u->c7, &c7w = u->c7w, &c7sc = u->c7sc, &c7t = u->c7t, &fb = u->fb;
    // THE FONT: code7, its wide glyphs merged in; small caps for the bold
    auto load = [&](const char *name, Bdf &b) {
        std::ifstream f(std::string(fonts_dir) + "/" + name, std::ios::binary);
        std::stringstream ss;
        ss << f.rdbuf();
        return bdf_parse(ss.str(), b);
    };
    if (!load("code7.bdf", c7) || !load("code7sc.bdf", c7sc)) {
        fprintf(stderr, "nvlive: --app: code7's BDFs are not in %s\n", fonts_dir);
        return false;
    }
    c7.marks = c7sc.marks = true;
    a.h = h;
    a.ui_dir = std::string(fonts_dir).substr(0, std::string(fonts_dir).rfind('/'));
    a.w = nv_ui_watch_new();
    if (u->unit_ch >= 0)
        nv_ui_watch_unit(a.w, u->unit_ch);
    // (after code7w, a FALLBACK for what code7 lacks: Fusion Pixel 8px
    //  (OFL; Misaki's Japanese, Galmuri's Hangul, Boutique Bitmap's Chinese),
    //  its CJK drawn 7x7 -- code7's height -- so Japanese, Korean and Chinese
    //  names show in the same pixels. Its cell taken as code7's (an 8-pixel
    //  cell would scale apart at 5x), its wide glyphs centred in code7w's 12)
    // (and before it code7t: code7's Thai and Devanagari, a 6x9 cell -- code7's 7 rows and one above and one
    //  below, for their marks -- set to code7's cell, so its glyphs reach a row past the line each way)
    if (load("code7t.bdf", c7t)) {
        c7t.ascent = c7.ascent;
        c7t.descent = c7.descent;
        c7t.marks = true;
    }
    if (load("fusion-pixel-8px-monospaced-ja.bdf", fb)) {
        fb.ascent = c7.ascent;
        fb.descent = c7.descent;
        fb.wide_from = 8;
        fb.wide_dw = 12;
    }
    auto merge = [&](unsigned flags) {
        if (c7w.g.size())
            bdf_add(io.Fonts, &c7w, flags ? "code7wdots" : "code7w", true, flags);
        if (c7t.g.size())
            bdf_add(io.Fonts, &c7t, flags ? "code7tdots" : "code7t", true, flags);
        if (fb.g.size())
            bdf_add(io.Fonts, &fb, flags ? "fusiondots" : "fusion", true, flags);
    };
    load("code7w.bdf", c7w);
    a.font = bdf_add(io.Fonts, &c7, "code7", false);
    merge(0);
    a.lcd = bdf_add(io.Fonts, &c7, "code7dots", false, BDF_DOTS);     // (the display's: its pixels dots)
    merge(BDF_DOTS);
    a.bold = bdf_add(io.Fonts, &c7sc, "code7sc", false);
    merge(0);
    io.FontDefault = a.font;

    // the engine's state, as the web page asks it at its start
    {
        const J hello = call(a, "{\"call\":\"hello\"}");
        // THE LANGUAGE: NUI_LANG (the tours'), else the session's, else (auto) the system's first with a table
        std::string lc = getenv("NUI_LANG") ? getenv("NUI_LANG") : str(&hello, "language");
        a.lang_pref = lc.empty() ? "auto" : lc;
        touch_load(hello.get("ui"));
        lang_apply(a);
    }
    {                                       // (the reply held: a pointer into a temporary dies with it)
        const J pr = call(a, "{\"call\":\"parts\"}");
        if (const J *ps = pr.get("parts"))
            a.parts = *ps;
    }

    const char *sp = getenv("NUI_SCRIPT");
    u->script = sp ? load_script(home_path(sp).c_str()) : std::vector<Step>();
    u->t_wait = std::chrono::steady_clock::now();
    return true;
}

// a finger where it is, in window points (down: its first touch)
void ui_finger(Ui &u, unsigned long long id, float x, float y, bool down)
{
    if (down)
        u.a.K.fingers++;                    // (the fingers down: a second one resting makes a drag fine)
    u.a.touches[id] = ImVec2(x, y);
    u.a.touch_seen = true;
}

// a finger lifted, or taken by the system (canceled: the swipe to the app switcher, Control Centre --
// its key or pad let go now; the app stops drawing as it leaves, so the next frame would come too late)
void ui_finger_up(Ui &u, unsigned long long id, bool canceled)
{
    if (u.a.K.fingers > 0)
        u.a.K.fingers--;
    u.a.touches.erase(id);
    if (canceled)
        touch_cancel(u.a, id);
}

// leaving (the background, the focus lost): every finger lifted, every key and pad let go -- SUSTAIN
// as the player left it
void ui_leave(Ui &u)
{
    ImGui::SetCurrentContext(u.ctx);
    App &a = u.a;
    for (const auto &t : std::map<unsigned long long, ImVec2>(a.touches))
        touch_cancel(a, t.first);
    touch_cancel(a, ~0ull);
    a.touches.clear();
    a.K.fingers = 0;
    ImGui::GetIO().AddMouseButtonEvent(0, false);
}

// the state moved on (the engine's news, the script's next step); dirty: an input arrived.
// True: a frame is to be drawn
bool ui_step(Ui &u, bool dirty)
{
    ImGui::SetCurrentContext(u.ctx);
    ImGuiIO &io = ImGui::GetIO();
    App &a = u.a;
    auto &script = u.script;
    auto &si = u.si;
    auto &t_wait = u.t_wait;
    auto &settle = u.settle;
    auto &pending_up = u.pending_up;
    auto &tap_x = u.tap_x;
    auto &tap_y = u.tap_y;
    auto &dragging = u.dragging;
    auto &d0 = u.d0;
    auto &d1 = u.d1;
    auto &dframes = u.dframes;
    auto &dleft = u.dleft;
    auto &script_fingers = u.script_fingers;
    auto &shot_path = u.shot_path;
    auto &shot_in = u.shot_in;
    if (poll(a))
        dirty = true;
    // the script's next step, when its wait is over
    if (dragging) {                     // (a scripted drag: a step of it each frame)
        const float t = 1.0f - (float)dleft / dframes;
        io.AddMousePosEvent(d0.x + (d1.x - d0.x) * t, d0.y + (d1.y - d0.y) * t);
        if (dleft-- <= 0) {
            io.AddMouseButtonEvent(0, false);
            dragging = false;
        }
        dirty = true;
    } else if (si < script.size() && std::chrono::steady_clock::now() >= t_wait && !pending_up && shot_path.empty()) {
        const Step &st = script[si++];
        if (st.op == "wait")
            t_wait = std::chrono::steady_clock::now() + std::chrono::milliseconds(st.ms);
        else if (st.op == "tap") {
            tap_x = a.org.x + st.x * a.k;
            tap_y = a.org.y + st.y * a.k;
            io.AddMousePosEvent(tap_x, tap_y);
            io.AddMouseButtonEvent(0, true);
            pending_up = 2;
        } else if (st.op == "drag") {
            d0 = ImVec2(a.org.x + st.x * a.k, a.org.y + st.y * a.k);
            d1 = ImVec2(a.org.x + st.x1 * a.k, a.org.y + st.y1 * a.k);
            io.AddMousePosEvent(d0.x, d0.y);
            io.AddMouseButtonEvent(0, true);
            dframes = dleft = std::max(2, st.ms / 16);
            dragging = true;
        } else if (st.op == "fingers") {
            a.K.fingers += st.ms - script_fingers;
            script_fingers = st.ms;
        } else if (st.op == "shot") {
            shot_path = home_path(st.arg);
            shot_in = 3;
        } else if (st.op == "card") {
            a.card = st.arg;
            a.cards_open = false;
        } else if (st.op == "page") {
            a.script_page = st.ms;
        } else if (st.op == "prog") {
            if (!g_lib.loaded)
                lib_load(a);
            for (const Patch &p : g_lib.patches)
                if (p.drums == (st.arg == "kit") && p.program == st.ms && p.variation == (int)st.x) {
                    take_parts(a, call(a, "{\"call\":\"part_pick\",\"row\":" + std::to_string(a.row) + ",\"pick\":" + std::to_string(p.pick) + "}"));
                    break;
                }
        } else if (st.op == "key") {
            if (u.key)
                u.key(st.arg);
        } else if (st.op == "call") {
            const J r = call(a, st.arg);
            fprintf(stderr, "nui: call %s -> %s\n", st.arg.c_str(), sess::dump(r).substr(0, 4000).c_str());
        } else if (st.op == "meters") {
            g_test_meters = J();
            sess::parse(st.arg, g_test_meters);
            test_meters_over(a);
        } else if (st.op == "quit")
            a.quit = true;
        dirty = true;
    } else if (pending_up && --pending_up == 0) {
        io.AddMouseButtonEvent(0, false);
        dirty = true;
    }
    if (a.animate) {
        a.animate = false;
        dirty = true;
    }
    if (a.K.active && !a.K.moved && !a.K.long_fired)
        dirty = true;               // (a press held still: timed for its long-press)
    if (dirty)
        settle = 3;
    if (settle <= 0)
        return false;
    settle--;
    return true;
}

// the frame into ImGui (after the platform's and the renderer's NewFrame): the PPM a test's shot
// asks of this frame, or NULL -- the caller presents the frame, then ui_drawn
const char *ui_draw(Ui &u)
{
    ImGui::SetCurrentContext(u.ctx);
    ImGui::NewFrame();
    {
        Audit &A = audit();
        A.texts.clear();
        A.boxes.clear();
        A.cuts.clear();
    }
    draw(u.a);
    ImGui::Render();
    u.shoot = !u.shot_path.empty() && --u.shot_in <= 0;
    if (u.shoot && audit().on)
        audit_write(getenv("NUI_TEXT_AUDIT"), u.shot_path);
    return u.shoot ? u.shot_path.c_str() : nullptr;
}

void ui_drawn(Ui &u)
{
    if (u.shoot)
        u.shot_path.clear();
}

void ui_current(Ui &u)
{
    ImGui::SetCurrentContext(u.ctx);
}

// the rect the layout fits, in the view's points (a host's view: the whole of it, or clear of its corners)
void ui_safe(Ui &u, float x, float y, float w, float h)
{
    u.a.safe_x = x;
    u.a.safe_y = y;
    u.a.safe_w = w;
    u.a.safe_h = h;
}

// the end: the engine's watch let go (ui_stop), then -- the renderer shut down between -- the context
void ui_stop(Ui *u)
{
    nv_ui_watch_free(u->a.w);
}

void ui_destroy(Ui *u)
{
    ImGui::SetCurrentContext(u->ctx);
    ImGui::DestroyContext(u->ctx);
    delete u;
}

}  // namespace nui

#ifndef NUI_HOSTED
extern "C" int nui_run(nv_host *h, const char *fonts_dir, int windowed, int (*stopped)(void))
{
    using namespace nui;
    if (!SDL_Init(SDL_INIT_VIDEO)) {
        fprintf(stderr, "nvlive: --app: no window (%s)\n", SDL_GetError());
        return 1;
    }
    // (the window's size: NUI_SIZE=WxH, for the layouts of other screens -- the iPad mini's 1133x744)
    int ww = 1920, wh = 1080;
    if (const char *sz = getenv("NUI_SIZE"))
        sscanf(sz, "%dx%d", &ww, &wh);
#if !(defined(__APPLE__) && TARGET_OS_IPHONE)
    else if (windowed) {                // (a desktop's window: most of the screen it opens on, clear of the menu bar and Dock)
        SDL_Rect ub;
        if (SDL_GetDisplayUsableBounds(SDL_GetPrimaryDisplay(), &ub) && ub.w > 0 && ub.h > 0) {
            // (no wider than 16:9, the laptop layout's widest: a wider window would have bands at its sides)
            wh = std::min(1324, (int)(ub.h * 0.92f));
            ww = std::min({1920, (int)(ub.w * 0.92f), (int)(wh * 16.0f / 9.0f)});
        }
    }
#endif
    // (its graphics: OpenGL on Linux, Metal on macOS and iOS -- gfx.h)
    SDL_Window *win = gfx_window("Clavitone", ww, wh,
                                 SDL_WINDOW_RESIZABLE | SDL_WINDOW_HIGH_PIXEL_DENSITY | (windowed ? 0 : SDL_WINDOW_FULLSCREEN));
    if (!win) {
        SDL_Quit();
        return 1;
    }
    Ui *u = ui_create();
    if (!gfx_init(win)) {
        fprintf(stderr, "nvlive: --app: its renderer would not start\n");
        SDL_DestroyWindow(win);
        SDL_Quit();
        return 1;
    }
    if (!ui_load(u, h, fonts_dir))
        return 1;
    App &a = u->a;
    u->key = [](const std::string &ka) {    // (a script's key: pressed through SDL's queue)
        SDL_Event k{};
        k.type = SDL_EVENT_KEY_DOWN;
        k.key.mod = ka.find("ctrl+") != std::string::npos ? SDL_KMOD_LCTRL : ka.find("cmd+") != std::string::npos ? SDL_KMOD_LGUI : 0;
        k.key.key = SDL_GetKeyFromName(ka.substr(ka.rfind('+') + 1).c_str());
        k.key.down = true;
        SDL_PushEvent(&k);
    };
    while (!a.quit && !(stopped && stopped())) {
        bool dirty = false;
        SDL_Event e;
        if (SDL_WaitEventTimeout(&e, 33)) {
            do {
                ImGui_ImplSDL3_ProcessEvent(&e);
                if (e.type == SDL_EVENT_QUIT || e.type == SDL_EVENT_WINDOW_CLOSE_REQUESTED)
                    a.quit = true;
#if !(defined(__APPLE__) && TARGET_OS_IPHONE)
                // (no QUIT key on the panel: Ctrl+Q or Ctrl+W, Cmd on a Mac -- the window full-screen has no close box)
                if (e.type == SDL_EVENT_KEY_DOWN && (e.key.key == SDLK_Q || e.key.key == SDLK_W) &&
                    (e.key.mod & (SDL_KMOD_CTRL | SDL_KMOD_GUI)))
                    a.quit = true;
#endif
                // (the fingers, each where it is in window points: SDL gives it as a fraction of the window)
                if (e.type == SDL_EVENT_FINGER_DOWN || e.type == SDL_EVENT_FINGER_MOTION) {
                    int ww = 0, wh = 0;
                    SDL_GetWindowSize(win, &ww, &wh);
                    ui_finger(*u, (unsigned long long)e.tfinger.fingerID, e.tfinger.x * ww, e.tfinger.y * wh,
                              e.type == SDL_EVENT_FINGER_DOWN);
                } else if (e.type == SDL_EVENT_FINGER_UP || e.type == SDL_EVENT_FINGER_CANCELED)
                    ui_finger_up(*u, (unsigned long long)e.tfinger.fingerID, e.type == SDL_EVENT_FINGER_CANCELED);
                if (e.type == SDL_EVENT_WILL_ENTER_BACKGROUND || e.type == SDL_EVENT_DID_ENTER_BACKGROUND ||
                    e.type == SDL_EVENT_WINDOW_FOCUS_LOST || e.type == SDL_EVENT_TERMINATING)
                    ui_leave(*u);
                dirty = true;
            } while (SDL_PollEvent(&e));
        }
        if (!ui_step(*u, dirty))
            continue;
        {                               // (the safe area: the screen's corners and home indicator kept clear)
            SDL_Rect r;
            if (const char *sa = getenv("NUI_SAFE"))
                sscanf(sa, "%d,%d,%d,%d", &r.x, &r.y, &r.w, &r.h);
            if ((getenv("NUI_SAFE") || SDL_GetWindowSafeArea(win, &r)) && r.w > 0 && r.h > 0) {
#if defined(__APPLE__) && TARGET_OS_IPHONE
                // (an iPad's rounded corners: clear of their curve; a phone's safe area clears its own
                //  -- the Dynamic Island's side, the corners -- and its height has none to spare)
                const float m = r.h < 500 ? 0.0f : 12.0f;
#else
                const float m = 0.0f;
#endif
                a.safe_x = r.x + m;
                a.safe_y = r.y + m;
                a.safe_w = r.w - 2 * m;
                a.safe_h = r.h - 2 * m;
            }
        }
        if (!gfx_begin(win, 0.106f, 0.114f, 0.125f)) {
            // (nothing to draw into -- in the background: no frame, and a rest,
            //  not a spin; drawn again when it comes back)
            SDL_Delay(100);
            u->settle = std::max(u->settle, 1);
            continue;
        }
        ImGui_ImplSDL3_NewFrame();
        const char *shot = ui_draw(*u);
        gfx_end(win, shot);
        ui_drawn(*u);
    }
    ui_stop(u);
    gfx_shutdown(win);
    ui_destroy(u);
    SDL_DestroyWindow(win);
    SDL_Quit();
    return 0;
}
#endif  // NUI_HOSTED
