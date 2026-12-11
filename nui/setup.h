// THE SETUP CARD (the retired web interface's): the MIDI inputs (each plugged-in device on
// or off, merged), playing as a module (the input read as a sound module
// reads it, your parts set aside and put back), the Messenger, the globals
// every part plays through (livetui's GLOBALS), the room, how program
// changes are read, and rubato's borrowed time. (QUIT is the front panel's.)
#pragma once

#include "app.h"
#include "effects.h"
#include "files.h"
#include "touchvel.h"

extern "C" int nui_bt_midi_available(void);     // (nui.cpp's weak defaults; an app shell's own)
extern "C" int nui_power_save(void);            // (the system's battery saver: 1 on, 0 off, under 0 not told)
extern "C" void nui_bt_midi_pair(void);

namespace nui {

// (the rooms' names as the engine gives them, said with spaces: for the catalogue -- T() where shown)
[[maybe_unused]] static const char *ROOM_WORDS[] = {N_("dry"),    N_("booth"),       N_("studio"), N_("chamber"),  N_("large chamber"),
                                                    N_("chapel"), N_("hall"),        N_("grand hall"), N_("church"), N_("outdoors"),
                                                    N_("plate"),  N_("delay"),       N_("pan delay")};

struct SetupUi {
    bool open = false;
    J s, mod;                           // (setup_of: rate, block, globals, inputs, messenger, room, rubato, device; module_of)
    std::vector<std::string> rooms;
    J dev_base;                         // (THIS DEVICE's figures as they stood at the last change made here: counted from it)
    std::string version;                // (this build: ui/version.json's version; ui/build.json's build number, commit and day)
    bool version_read = false;
};
static SetupUi g_su;

inline void su_take(const J &r)
{
    if (const J *s = r.get("setup"))
        g_su.s = *s;
    if (const J *m = r.get("module"))
        g_su.mod = *m;
}
inline void setup_card(App &a, bool open)
{
    SetupUi &U = g_su;
    if (open == U.open)
        return;
    U.open = open;
    su_take(call(a, std::string("{\"call\":\"setup\",\"open\":") + (open ? "1" : "0") + "}"));
    if (open) {
        su_take(call(a, "{\"call\":\"module\"}"));
        if (U.rooms.empty()) {              // (the reply held: a pointer into a temporary dies with it)
            const J hr = call(a, "{\"call\":\"hello\"}");
            if (const J *rs = hr.get("rooms"); rs && rs->is(J::ARR))
                for (const J &r : rs->a)
                    U.rooms.push_back(r.is(J::STR) ? r.s : "");
        }
    }
}

inline void draw_setup(App &a)
{
    SetupUi &U = g_su;
    if (!U.s.is(J::OBJ)) {
        U.open = false;
        setup_card(a, true);
    }
    // (the iPad's: its card from y 210 to card_y1 + 6, three pages -- the input; the sound; this device.
    //  The phone's: five, each the card's height, none scrolled where a knob or field is -- the input
    //  and the Messenger; the module; the sound's knobs; the room, the standard and the language;
    //  this device, borrowed time in it (Ben 2026-12-03: TIMING and DEVICE merged -- the settings that
    //  need BORROW TIME beside it). TOUCH is the PLAY card's VEL. The pages of buttons alone scroll under their keys where they must)
    const bool IP = a.tab, PH = a.ph;
    static int page = 0, ppage = 0;     // (the iPad's page, the phone's)
    if (a.goto_device) {                // (the underruns' notice: its key opens THIS DEVICE)
        page = 2, ppage = 4;
        a.goto_device = false;
    }
    if (a.strip) {                      // (the strip's own layout asked for)
        a.tight_req = true;
        a.tight_card = a.card;
    }
    const float X0 = PH ? 14 : IP ? 20 : 34, X1 = IP ? (PH ? card_x1(a) : 1113) : 1886, Y0 = PH ? 160 : IP ? 266 : 394, Y1 = card_y1(a),
                HY = PH ? 120 : IP ? 224 : 356;
    const float LH = a.lh(14) + (IP ? 3 : 4);
    const float TX = heading(a, X0, HY, T("SETUP"), "setup");
    if (PH) {
        const int h = phone_pages(a, "suppage", TX,
                                  {T("INPUT"), T("MODULE"), T("SOUND"), T("ROOM"), T("DEVICE")}, ppage);
        if (h >= 0)
            ppage = h;
        if (a.page_menu)
            return;
    } else if (IP)
        for (int pg = 0; pg < 3; pg++) {
            const std::string id = "supage" + std::to_string(pg);
            if (button(a, id.c_str(), page_kx(a, 3, pg, 300), 216, page_kw(a, 3), 44,
                       pg == 2 ? T("DEVICE") : pg ? T("SOUND") : T("INPUT"), page == pg, true, 21))
                page = pg;
        }
    if (!U.s.is(J::OBJ))
        return;
    const double rate = num(&U.s, "rate"), block = num(&U.s, "block");
    char inf[256];
    snprintf(inf, sizeof inf, T("%.0f Hz \xc2\xb7 %.0f frames a block (%.2f ms)"), rate, block, rate > 0 ? 1000 * block / rate : 0.0);
    if (IP) {                           // (shorter, beside the pages)
        char sh[160];
        snprintf(sh, sizeof sh, T("%.0f Hz \xc2\xb7 %.0f frames"), rate, block);
        if (!a.ph)                      // (beside the heading: the pages take the middle)
            text(a, a.font, 14, TX, HY + 1, SILK_DIM, fit(a, a.font, 14, sh, page_kx(a, 3, 0, 300) - TX - 8));
    } else
        text(a, a.font, 14, TX, HY + 1, SILK_DIM, inf);
    const J *g = U.s.get("globals");
    auto gv = [&](size_t i) { return g && g->is(J::ARR) && i < g->a.size() ? g->a[i].d() : 0.0; };
    auto gset = [&](int i, double v) {
        call(a, "{\"call\":\"global_set\",\"i\":" + std::to_string(i) + ",\"v\":" + jnum(v) + "}");
        J &gg = U.s.o["globals"];      // (shown at once; the push confirms)
        if (gg.is(J::ARR) && (size_t)i < gg.a.size()) {
            J n;
            n.t = J::NUM;
            n.num = jnum(v);
            gg.a[(size_t)i] = n;
        }
    };

    // MIDI IN, PLAY AS A MODULE, THE MESSENGER
    // (the iPad's SOUND page its whole width: borrowed time, its third column, is THIS DEVICE's now)
    const float AW = IP ? X1 - X0 : 760, BW = PH || IP ? X1 - X0 : 640, gap = IP ? 6 : 10, AX = X0, BX = IP ? X0 : AX + AW + gap,
                CX = PH ? X0 : BX + BW + gap, CW = X1 - CX;
    // (what shows: the phone's page its own part of the iPad's)
    // (TOUCH was here, the phone's sixth page and the iPad's third: the PLAY card's VEL since 2026-12-02)
    const bool show_in = PH ? ppage <= 1 : !IP || page == 0, show_snd = PH ? ppage >= 2 && ppage <= 3 : !IP || page == 1;
    const bool p_dev = !PH || ppage == 0, p_mod = !PH || ppage == 1, p_knobs = !PH || ppage == 2, p_room = !PH || ppage == 3;
    // (THIS DEVICE: the phone's fifth page, the iPad's third -- the whole card's width; the
    //  laptop's is its right column)
    const bool show_this = PH ? ppage == 4 : IP && page == 2;
    if (PH)
        look::tray(a, X0, Y0, X1 - X0, Y1 - Y0, 9);
    else
        for (const auto &b : {std::pair<float, float>{AX, AW}, {BX, BW}, {CX, CW}}) {
            if ((b.first == AX && b.second == AW && !show_in && !show_this)
                || (!(b.first == AX && b.second == AW) && !show_snd) || b.second <= 0.0f)
                continue;
            look::tray(a, b.first, Y0, b.second, Y1 - Y0, 9);
        }
    // (the phone's pages of buttons alone: their body scrolls, under the keys)
    // (...and THIS DEVICE's on the tablet: buttons alone as well, and an Android's rows are more than fit)
    const bool scroll_ip = IP && show_this;
    PhoneBodyScope body(a, (PH && (ppage == 0 || ppage == 1 || ppage == 3 || ppage == 4)) || scroll_ip,
                        scroll_ip ? std::string("sudev") : "su" + std::to_string(ppage), scroll_ip ? AX + 2 : X0 + 2, Y0 + 2,
                        scroll_ip ? AX + AW - 2 : X1 - 2, Y1 - 2);
    auto head = [&](float x, float &y, const char *h, const char *sub, const char *key) {
        const float hx = heading(a, x + 12, y, h, key);
        if (sub)
            text(a, a.font, 14, hx, y + 1, LCD, fit(a, a.font, 14, sub, x + (x == AX ? AW : x == BX ? BW : CW) - 12 - hx));
        y += 26;
    };
    // ---- BORROWED TIME (rubato), in THIS DEVICE under its buffers (Ben 2026-12-03: TIMING
    // and DEVICE merged): its switch, and its figures -- two to a line where the width allows,
    // each figure at its own place (a changing number moves nothing beside it)
    auto draw_timing = [&](float x, float w, float &y) {
        head(x, y, T("BORROWED TIME"), T("rubato"), "su:rubato");   // i18n-skip (the help key)
        const J *r = U.s.get("rubato");
        auto rv = [&](size_t i) { return r && r->is(J::ARR) && i < r->a.size() ? r->a[i].d() : 0.0; };
        auto ms = [&](double f) {
            char b[32];
            snprintf(b, sizeof b, "%.1f ms", rate > 0 ? 1000 * f / rate : 0.0);
            return std::string(b);
        };
        {                               // (the switch: on by default, kept in the session)
            const bool want = flag(&U.s, "rubato_want");
            const int h = flow_buttons(a, "surub", x + 12, y, w - 24, {T("BORROW TIME WHEN LATE")}, {want});
            if (h == 0) {
                call(a, std::string("{\"call\":\"rubato_set\",\"on\":") + (want ? "false" : "true") + "}");
                U.s.o["rubato_want"] = sess::boolean(!want);   // (shown at once; the push confirms)
            }
            y += 8;
        }
        std::string note;
        if (flag(&U.s, "rubato_on")) {
            const std::pair<std::string, std::string> rows[6] = {{T("Callbacks that waited"), jnum(rv(0))},
                                                                 {T("Time held, ever"), ms(rv(1))},
                                                                 {T("Owed now"), ms(rv(2))},
                                                                 {T("Time returned"), ms(rv(6))},
                                                                 {T("Cuts"), jnum(rv(5))},
                                                                 {T("Held by ringing notes"), ms(rv(7))}};
            const int cols = w >= 600 ? 2 : 1;
            const float cw = (w - 24) / cols;
            const float vw = text_w(a, a.font, 14, "00000.0 ms");     // (each figure's own room, right-aligned in it)
            for (int i = 0; i < 6; i++) {
                const int c = i % cols;
                const float cx0 = x + 12 + c * cw, cx1 = cx0 + cw - (c + 1 < cols ? 24 : 0);
                text(a, a.font, 14, cx0, y, SILK_DIM, fit(a, a.font, 14, rows[i].first, cx1 - cx0 - vw - 8));
                text(a, a.font, 14, cx1 - text_w(a, a.font, 14, rows[i].second), y, LCD, rows[i].second);
                if (c + 1 == cols || i == 5)
                    y += IP ? LH + 6 : 24;
            }
            y += 8;
            note = T("When a block is late, the sound already playing is held on and the time is borrowed; it is given back where no note falls.");
        } else
            note = T("Off: a block that is late drops out, a click.");
        for (const auto &l : wrap(a, a.font, 14, note, w - 24)) {
            text(a, a.font, 14, x + 12, y, SILK_DIM, l);
            y += LH;
        }
        y += 12;
    };
    // ---- THIS DEVICE (Ben, 2026-12-02: "androids vary a lot. People will need to tune it"):
    // how this device's audio output, memory and GPU are used -- each AUTO (what the app does
    // unasked: an iPad's measured, an Android phone's guessed) or the player's own, kept on the
    // device (the engine's device.json, never the session) and applied at once where it can be.
    // BUTTONS ONLY: the phone's page scrolls. Under them the figures to tune by, counted from
    // the last change made here.
    auto draw_device = [&](float x, float w, float &y) {
        head(x, y, T("THIS DEVICE"), T("set by hand"), "su:device");   // i18n-skip (the help key)
        // THE BUILD (Ben 2026-12-09: "How do I know what version I have"): the store's version, the build's
        // number where the store counts one, and the commit and day it was built from -- one line, never changing
        if (!U.version_read) {
            U.version_read = true;
            J v, b;
            if (sess::load(a.ui_dir + "/version.json", v) && v.is(J::OBJ) && v.get("version") && v.get("version")->is(J::STR))
                U.version = v.get("version")->s;
            if (sess::load(a.ui_dir + "/build.json", b) && b.is(J::OBJ)) {
                const J *c = b.get("code"), *g = b.get("commit"), *d = b.get("date");
                if (c && c->is(J::STR) && !c->s.empty())
                    U.version += " (" + c->s + ")";
                for (const J *e : {g, d})
                    if (e && e->is(J::STR) && !e->s.empty())
                        U.version += (U.version.empty() ? "" : "  ") + e->s;
            }
        }
        if (!U.version.empty()) {
            text(a, a.bold, 14, x + 12, y, SILK, T("VERSION"));
            const std::string fig = fit(a, a.font, 14, U.version, w - 24);
            const float fw = text_w(a, a.font, 14, fig);
            if (text_w(a, a.bold, 14, T("VERSION")) + fw + 24 > w - 24)
                y += LH;                        // (under its label where the two do not fit one line: the laptop's column)
            text(a, a.font, 14, x + w - 12 - fw, y, LCD, fig);
            y += IP ? 18 : 24;
        }
        const J *dv = U.s.get("device");
        if (!dv || !dv->is(J::OBJ))
            return;
        const J *set = dv->get("set"), *au = dv->get("auto"), *now = dv->get("now"), *rd = dv->get("read"), *aud = dv->get("audio");
        std::string do_key, do_val;             // (one change a frame, made once the section is drawn: its reply replaces U.s)
        auto is_auto = [&](const char *k) {
            const J *v = set ? set->get(k) : nullptr;
            return !v || (v->is(J::STR) && v->s == "auto");
        };
        auto base = [&](const char *k) { return num(&U.dev_base, k); };   // (nothing changed here yet: 0, since the start)
        auto n0 = [](double v) {
            char b[32];
            snprintf(b, sizeof b, "%.0f", v);
            return std::string(b);
        };
        auto n2 = [](double v) {                // (at most two decimals, none it does not need: 0.25, 1.5, 2)
            char b[32];
            snprintf(b, sizeof b, "%.2f", v);
            std::string t = b;
            while (!t.empty() && t.back() == '0')
                t.pop_back();
            if (!t.empty() && t.back() == '.')
                t.pop_back();
            return t;
        };
        auto n1 = [&](double v) { return n2(std::round(v * 10.0) / 10.0); };
        auto row = [&](const std::string &label, const std::string &fig0, bool bad_, const std::string &id,
                       const std::vector<std::string> &words, const std::vector<bool> &lit) {
            text(a, a.bold, 14, x + 12, y, SILK, label);
            if (!fig0.empty()) {
                const std::string fig = fit(a, a.font, 14, fig0, w - 24);
                const float fw = text_w(a, a.font, 14, fig);
                if (text_w(a, a.bold, 14, label) + fw + 24 > w - 24)
                    y += LH;                    // (the figure under its label where the two do not fit one line)
                text(a, a.font, 14, x + w - 12 - fw, y, bad_ ? BAD : LCD, fig);
            }
            y += IP ? 18 : 24;
            int h = -1;
            if (!words.empty())
                h = flow_buttons(a, id, x + 12, y, w - 24, words, lit);
            y += 6;
            return h;
        };
        {                                       // AUDIO BUFFER: how much sound is kept ready ahead of the device
            static const double MS[9] = {5, 10, 20, 40, 80, 160, 240, 320, 480};    // (the long ones: a phone that plays files on a deep queue)
            const double setv = is_auto("buffer_ms") ? -1.0 : num(set, "buffer_ms"), nowv = num(now, "buffer_ms"),
                         autov = num(au, "buffer_ms");
            std::vector<std::string> words = {TF("AUTO: {0}", {TF("{0} ms", {n1(autov)})})};
            std::vector<bool> lit = {setv < 0.0};
            for (double m : MS) {
                words.push_back(TF("{0} ms", {n1(m)}));
                lit.push_back(setv == m);
            }
            const double target = setv < 0.0 ? autov : setv, floorv = aud ? num(aud, "floor_ms") : 0.0;
            const bool live = flag(dv, "buffer_live");
            // (a choice under what the device's own buffer leaves room for -- Android's -- is said: the
            //  figure stays where it is, and DEVICE BUFFER is the row that moves it)
            const std::string fig = !live && std::fabs(target - nowv) > 0.05 ? TF("{0} ms now, {1} ms on restart", {n1(nowv), n1(target)})
                                    : live && floorv > 0.0 && target < floorv - 0.05
                                          ? TF("{0} ms, the least with this device buffer", {n1(nowv)})
                                          : TF("{0} ms", {n1(nowv)});
            const int h = row(T("AUDIO BUFFER"), fig, false, "sudbuf", words, lit);
            if (h >= 0)
                do_key = "buffer_ms", do_val = h == 0 ? "\"auto\"" : jnum(MS[h - 1]);
        }
        if (aud && num(aud, "burst") > 0) {     // DEVICE BUFFER (Android's own, between the app and the speaker), in bursts
            const double burst = num(aud, "burst"), fr = num(aud, "device_frames");
            const double setv = is_auto("device_bursts") ? 0.0 : num(set, "device_bursts");
            std::vector<std::string> words = {T("AUTO")};
            std::vector<bool> lit = {setv == 0.0};
            static const int BN[6] = {1, 2, 3, 4, 6, 8};        // (the device grants what it can: the figure says)
            for (int n : BN) {
                words.push_back(std::to_string(n));
                lit.push_back(setv == n);
            }
            // ("960 frames, 1 x 960": the bursts and a burst's frames -- no plural to get wrong at 1)
            const int h = row(T("DEVICE BUFFER, IN BURSTS"), TF("{0} frames, {1} \xc3\x97 {2}", {n0(fr), n1(fr / burst), n0(burst)}), false,
                              "sudbur", words, lit);
            if (h >= 0)
                do_key = "device_bursts", do_val = h == 0 ? "\"auto\"" : std::to_string(BN[h - 1]);
        }
        y += 6;
        draw_timing(x, w, y);                   // BORROWED TIME: what a late block does, beside the buffers
        {                                       // MEMORY FOR SOUNDS: the most the sounds may take
            static const double MB[6] = {256, 512, 1024, 1536, 2048, 3072};
            const double setv = is_auto("memory_mb") ? -1.0 : num(set, "memory_mb"), nowv = num(now, "memory_mb"),
                         autov = num(au, "memory_mb"), mx = num(dv, "mem_max_mb"), held = num(rd, "held_mb");
            auto size = [&](double mb) {
                return mb <= 0.0 ? std::string(T("no limit")) : TF("{0} GB", {mb >= 1024.0 ? n1(mb / 1024.0) : n2(mb / 1024.0)});
            };
            std::vector<std::string> words = {TF("AUTO: {0}", {size(autov)})};
            std::vector<bool> lit = {setv < 0.0};
            std::vector<double> vals;
            for (double m : MB)
                if (mx <= 0.0 || m <= mx) {     // (none above what the device has)
                    words.push_back(size(m));
                    lit.push_back(setv == m);
                    vals.push_back(m);
                }
            const int h = row(T("MEMORY FOR SOUNDS"),
                              nowv > 0.0 ? TF("{0} of {1} MB held", {n0(held), n0(nowv)}) : TF("{0} MB held, no limit", {n0(held)}),
                              nowv > 0.0 && held > nowv, "sudmem", words, lit);
            if (h >= 0)
                do_key = "memory_mb", do_val = h == 0 ? "\"auto\"" : jnum(vals[(size_t)h - 1]);
        }
        {                                       // CPU THREADS: the processor's partials split over this many of its cores
            static const int TN[6] = {1, 2, 3, 4, 6, 8};
            const J *cpu = dv->get("cpu");
            const long cores = cpu ? (long)num(cpu, "n") : 0, fastn = cpu ? (long)num(cpu, "fast_n") : 0;
            const bool s_auto = is_auto("cpu_threads");
            const int setn = s_auto ? 0 : (int)num(set, "cpu_threads"), nown = (int)num(now, "cpu_threads");
            std::vector<std::string> words = {TF("AUTO: {0}", {n0(num(au, "cpu_threads"))})};
            std::vector<bool> lit = {s_auto};
            std::vector<int> vals;
            // (the count of the fast cores -- FAST CORES ONLY's -- always a choice, and marked: one
            //  thread a fast core, none waiting on a slow one)
            std::vector<int> ns(TN, TN + 6);
            if (fastn > 0 && fastn <= 16 && std::find(ns.begin(), ns.end(), (int)fastn) == ns.end())
                ns.insert(std::upper_bound(ns.begin(), ns.end(), (int)fastn), (int)fastn);
            for (int n : ns)
                if (cores <= 0 || n <= cores) {         // (none past the cores there are)
                    words.push_back(n == fastn ? TF("{0} FAST", {std::to_string(n)}) : std::to_string(n));
                    lit.push_back(setn == n);
                    vals.push_back(n);
                }
            const std::string fig = cores <= 0 ? std::to_string(nown)
                                    : fastn > 0 ? TF("{0} of {1} cores, {2} fast", {std::to_string(nown), std::to_string(cores), std::to_string(fastn)})
                                    : TF("{0} of {1} cores", {std::to_string(nown), std::to_string(cores)});
            const int h = row(T("CPU THREADS"), fig, false, "sudthr", words, lit);
            if (h >= 0)
                do_key = "cpu_threads", do_val = h == 0 ? "\"auto\"" : std::to_string(vals[(size_t)h - 1]);
        }
        {                                       // THE GPU: never, or from how many voices sounding (the display's VOICES)
            static const long GN[7] = {1, 25, 50, 100, 200, 400, 800};
            if (!flag(dv, "gpu_have")) {
                row(T("THE GPU"), T("none on this device"), false, "sudgpu", {}, {});
            } else {
                const J *sg = set ? set->get("gpu") : nullptr, *ng = now ? now->get("gpu") : nullptr;
                const bool s_auto = is_auto("gpu"), s_off = sg && sg->is(J::STR) && sg->s == "off";
                const long setn = s_auto || s_off ? 0 : (long)num(set, "gpu"), nown = ng && !ng->is(J::STR) ? (long)num(now, "gpu") : 0;
                // ("100+ voices": one text for every number -- no plural to get wrong at 1 -- and short
                //  enough to stay on its label's line in the laptop's column in every language)
                const std::string fig = nown <= 0 ? std::string(T("OFF")) : TF("{0}+ voices", {std::to_string(nown)});
                const J *ag = au ? au->get("gpu") : nullptr;
                std::vector<std::string> words = {TF("AUTO: {0}", {ag && ag->is(J::STR) ? std::string(T("OFF")) : n0(num(au, "gpu"))}), T("OFF")};
                std::vector<bool> lit = {s_auto, s_off};
                for (long n : GN) {
                    words.push_back(std::to_string(n));
                    lit.push_back(setn == n);
                }
                const int h = row(T("THE GPU"), fig + " \xc2\xb7 " + str(dv, "gpu_api"), false, "sudgpu", words, lit);   // i18n-skip
                if (h >= 0)
                    do_key = "gpu", do_val = h == 0 ? "\"auto\"" : h == 1 ? "\"off\"" : std::to_string(GN[h - 2]);
            }
        }
        if (flag(dv, "gpu_have")) {             // GPU MATH: exact (the CPU's own draws, precise trig) or fast (a phone's GPU)
            const std::string sv = set ? str(set, "gpu_math") : std::string(), nw = str(now, "gpu_math");
            const std::string am = str(au, "gpu_math") == "fast" ? "fast" : "exact";     // (what AUTO is here: a phone's FAST)
            const std::string want = sv == "fast" || sv == "exact" ? sv : am;
            auto word = [&](const std::string &m) { return std::string(m == "fast" ? T("FAST") : T("EXACT")); };
            const std::string fig = want != nw ? TF("{0} now, {1} on restart", {word(nw), word(want)}) : word(nw);
            const int h = row(T("GPU MATH"), fig, false, "sudmath", {TF("AUTO: {0}", {word(am)}), T("EXACT"), T("FAST")},
                              {sv.empty() || sv == "auto", sv == "exact", sv == "fast"});
            if (h >= 0)
                do_key = "gpu_math", do_val = h == 0 ? "\"auto\"" : h == 1 ? "\"exact\"" : "\"fast\"";
        }
        if (flag(dv, "gpu_have") && (str(dv, "gpu_api") == "OpenCL" || str(dv, "gpu_api") == "Metal")) {     // SAMPLES PER GPU THREAD: a work-item's, VSPL each
            static const int SP[4] = {1, 2, 4, 8};
            const J *sv = set ? set->get("gpu_spl") : nullptr;
            const bool s_auto = is_auto("gpu_spl");
            const int autn = std::max(1, (int)num(au, "gpu_spl"));     // (what AUTO is here: a phone's 4)
            const int setn = s_auto ? 0 : (int)num(set, "gpu_spl"), nown = (int)num(now, "gpu_spl"), want = s_auto ? autn : setn;
            (void)sv;
            const std::string fig = want != nown ? TF("{0} now, {1} on restart", {std::to_string(nown), std::to_string(want)}) : std::to_string(nown);
            std::vector<std::string> words = {TF("AUTO: {0}", {std::to_string(autn)})};   // i18n-skip
            std::vector<bool> lit = {s_auto};
            for (int n : SP) {
                words.push_back(std::to_string(n));
                lit.push_back(setn == n);
            }
            const int h = row(T("SAMPLES PER GPU THREAD"), fig, false, "sudspl", words, lit);
            if (h >= 0)
                do_key = "gpu_spl", do_val = h == 0 ? "\"auto\"" : std::to_string(SP[h - 1]);
        }
        if (flag(dv, "gpu_have")) {             // BLOCKS PER GPU TRIP: several blocks set up and launched at once
            static const int TP[3] = {1, 2, 4};       // (8 x 128 is past a GPU block's 512 samples: host.cpp)
            const bool s_auto = is_auto("gpu_trip");
            const int setn = s_auto ? 0 : (int)num(set, "gpu_trip"), nown = (int)num(now, "gpu_trip"), want = s_auto ? 1 : setn;
            const J *cpu = dv->get("cpu");
            std::string fig = want != nown ? TF("{0} now, {1} on restart", {std::to_string(nown), std::to_string(want)}) : std::to_string(nown);
            if (nown > 1 && cpu && !flag(cpu, "rubato"))
                fig = T("needs BORROW TIME WHEN LATE");
            std::vector<std::string> words = {TF("AUTO: {0}", {"1"})};   // i18n-skip
            std::vector<bool> lit = {s_auto};
            for (int n : TP) {
                words.push_back(std::to_string(n));
                lit.push_back(setn == n);
            }
            const int h = row(T("BLOCKS PER GPU TRIP"), fig, false, "sudtrip", words, lit);
            if (h >= 0)
                do_key = "gpu_trip", do_val = h == 0 ? "\"auto\"" : std::to_string(TP[h - 1]);
        }
        {                                       // SILENT PARTIALS: a synth note's slots of no weight dropped at its start, or kept
            const std::string sv = set ? str(set, "cull") : std::string(), nw = str(now, "cull");
            const int h = row(T("SILENT PARTIALS"), nw == "keep" ? T("KEPT") : T("DROPPED"), false, "sudcull",
                              {TF("AUTO: {0}", {T("DROP")}), T("DROP"), T("KEEP")}, {sv.empty() || sv == "auto", sv == "drop", sv == "keep"});
            if (h >= 0)
                do_key = "cull", do_val = h == 0 ? "\"auto\"" : h == 1 ? "\"drop\"" : "\"keep\"";
        }
        {                                       // MOST VOICES: the voices -- partials -- that may sound at once (the display's VOICES)
            static const long VN[7] = {500, 1000, 2000, 3000, 4000, 8000, 16000};
            const J *sv = set ? set->get("voices") : nullptr;
            const bool s_auto = is_auto("voices"), s_none = sv && sv->is(J::STR) && sv->s == "none";
            const long setn = s_auto || s_none ? 0 : (long)num(set, "voices"), nown = (long)num(now, "voices"), autov = (long)num(au, "voices");
            auto said = [&](long n) { return n > 0 ? std::to_string(n) : std::string(T("no limit")); };
            std::vector<std::string> words = {TF("AUTO: {0}", {said(autov)}), T("NO LIMIT")};
            std::vector<bool> lit = {s_auto, s_none};
            bool own = setn > 0;
            for (long n : VN) {
                words.push_back(std::to_string(n));
                lit.push_back(setn == n);
                own = own && setn != n;
            }
            // ANY NUMBER: the sheet, its slider (log, 64 to the slab's slots) and its pad (Ben's brother: "a slider")
            words.push_back(own ? std::to_string(setn) + " \xe2\x80\xa6" : std::string(T("ANY NUMBER\xe2\x80\xa6")));
            lit.push_back(own);
            const int h = row(T("MOST VOICES"), nown > 0 ? TF("{0} at once", {std::to_string(nown)}) : std::string(T("no limit")), false,
                              "sudvox", words, lit);
            const double top = std::max(64.0, num(dv, "slots"));
            if (h == (int)words.size() - 1) {
                open_sheet(a, "sudvoxn", T("MOST VOICES"), nown > 0 ? TF("{0} at once", {std::to_string(nown)}) : std::string(T("no limit")),
                           (double)(setn > 0 ? setn : nown > 0 ? nown : 4000), 64.0, top, 0, T("Voices at once"),
                           T("The partials that may sound at once; past them the quietest are let go."), false);
                sheet_slider(a, true);
            } else if (h >= 0)
                do_key = "voices", do_val = h == 0 ? "\"auto\"" : h == 1 ? "\"none\"" : std::to_string(VN[h - 2]);
            double vn = 0;
            if (take_sheet(a, "sudvoxn", vn) && vn >= 64.0)
                do_key = "voices", do_val = std::to_string((long)std::lround(vn));
        }
        {                                       // DROP PARTIALS BELOW: at the voice cap, those this far under the loudest let go
            static const double DB[5] = {40, 50, 60, 70, 80};
            const double setv = is_auto("drop_db") ? -1.0 : num(set, "drop_db"), nowv = num(now, "drop_db");
            std::vector<std::string> words = {TF("AUTO: {0}", {TF("{0} dB", {"60"})})};
            std::vector<bool> lit = {setv < 0.0};
            for (double v : DB) {
                words.push_back(TF("{0} dB", {n0(v)}));
                lit.push_back(setv == v);
            }
            const int h = row(T("DROP PARTIALS BELOW"), TF("{0} dB under the loudest", {n0(nowv)}), false, "suddrop", words, lit);
            if (h >= 0)
                do_key = "drop_db", do_val = h == 0 ? "\"auto\"" : jnum(DB[h - 1]);
        }
        {                                       // THIN THE SOUND UNDER LOAD: when the governor starts letting partials go
            static const double PC[2] = {70, 85};       // (no 100% of its own: that is what AUTO is, everywhere)
            const J *tv = set ? set->get("thin") : nullptr;
            const bool never = tv && tv->is(J::STR) && tv->s == "never";
            const double setv = is_auto("thin") ? -1.0 : never ? 0.0 : num(set, "thin");
            const double nowv = num(now, "thin");
            const int h = row(T("THIN THE SOUND UNDER LOAD"), nowv > 0.0 ? n0(nowv) + "%" : std::string(T("NEVER")), false, "sudthin",
                              {TF("AUTO: {0}", {"100%"}), T("NEVER"), "70%", "85%"},   // i18n-skip
                              {setv < 0.0, setv == 0.0, setv == 70.0, setv == 85.0});
            if (h >= 0)
                do_key = "thin", do_val = h == 0 ? "\"auto\"" : h == 1 ? "\"never\"" : jnum(PC[h - 2]);
        }
        // KEEPING THE PROCESSOR UP TO THE MUSIC (Android: cpuperf.h, host.cpp's rub_loop) -- on battery
        // a phone lets its cores' speed fall the moment the music's thread looks idle
        const J *cpu = dv->get("cpu");
        if (cpu && flag(cpu, "rows")) {
            {                                   // KEEP THE PROCESSOR BUSY: that share of its time, while notes sound
                static const int HP[3] = {25, 50, 75};
                const J *sv = set ? set->get("cpu_hold") : nullptr;
                const bool s_auto = is_auto("cpu_hold"), s_off = sv && sv->is(J::STR) && sv->s == "off";
                const int setn = s_auto || s_off ? 0 : (int)num(set, "cpu_hold"), nown = (int)num(now, "cpu_hold"),
                          autov = (int)num(au, "cpu_hold");
                const std::string fig = !flag(cpu, "rubato") ? std::string(T("needs BORROW TIME WHEN LATE"))
                                        : nown > 0 ? TF("{0} while notes sound", {std::to_string(nown) + "%"})
                                        : s_auto && autov > 0 && !flag(cpu, "prio") ? std::string(T("off: the thread was refused its priority"))
                                        : std::string(T("OFF"));
                std::vector<std::string> words = {TF("AUTO: {0}", {autov > 0 ? std::to_string(autov) + "%" : std::string(T("OFF"))}), T("OFF")};
                std::vector<bool> lit = {s_auto, s_off};
                for (int v : HP) {
                    words.push_back(std::to_string(v) + "%");
                    lit.push_back(setn == v);
                }
                const int h = row(T("KEEP THE PROCESSOR BUSY"), fig, false, "sudhold", words, lit);
                if (h >= 0)
                    do_key = "cpu_hold", do_val = h == 0 ? "\"auto\"" : h == 1 ? "\"off\"" : std::to_string(HP[h - 2]);
            }
            {                                   // PERFORMANCE HINTS: the thread and its deadline told to Android
                const std::string nw = str(now, "perf_hints"), sv = set ? str(set, "perf_hints") : std::string();
                const std::string fig = nw == "on" ? T("ON") : nw != "none" ? T("OFF")
                                        : flag(cpu, "hints_have") ? T("this device gives none") : T("needs Android 13");
                const int h = row(T("PERFORMANCE HINTS"), fig, false, "sudhint", {TF("AUTO: {0}", {T("ON")}), T("OFF")},
                                  {sv != "off", sv == "off"});
                if (h >= 0)
                    do_key = "perf_hints", do_val = h == 0 ? "\"auto\"" : "\"off\"";
            }
            {                                   // FAST CORES ONLY: the music's thread kept off the slowest kind
                const std::string nw = str(now, "fast_cores"), sv = set ? str(set, "fast_cores") : std::string(), cs = str(cpu, "cores");
                if (!flag(cpu, "kinds")) {
                    row(T("FAST CORES ONLY"), cs.empty() ? T("the cores' speeds are not told") : T("the cores are all alike"), false, "sudcore",
                        {}, {});
                } else {
                    const int h = row(T("FAST CORES ONLY"), cs, nw == "refused", "sudcore", {TF("AUTO: {0}", {T("OFF")}), T("ON")},   // i18n-skip
                                      {sv != "on", sv == "on"});
                    if (h >= 0)
                        do_key = "fast_cores", do_val = h == 0 ? "\"auto\"" : "\"on\"";
                }
            }
        }
        // the figures to tune by
        y += 2;
        auto line = [&](const std::string &l, const std::string &v0, bool bad_) {
            text(a, a.font, 14, x + 12, y, SILK_DIM, l);
            // (the value under its label where the two do not fit one line, and over as many lines
            //  as it needs: the laptop's column, a language's longer words)
            const auto vs = wrap(a, a.font, 14, v0, w - 24);
            if (!vs.empty() && (vs.size() > 1 || text_w(a, a.font, 14, l) + text_w(a, a.font, 14, vs[0]) + 12 > w - 24))
                y += LH;
            for (size_t i = 0; i < vs.size(); i++) {
                text(a, a.font, 14, x + w - 12 - text_w(a, a.font, 14, vs[i]), y, bad_ ? BAD : LCD, vs[i]);
                if (i + 1 < vs.size())
                    y += LH;
            }
            y += IP ? LH + 6 : 24;
        };
        {
            const double dry = num(rd, "underruns") - base("underruns"), low = num(rd, "low_ms");
            const double blocks = num(rd, "blocks") - base("blocks"), late = num(rd, "over") - base("over"),
                         shed = num(rd, "shed") - base("shed");
            char pc[32];
            snprintf(pc, sizeof pc, "%.1f%%", blocks > 0.0 ? 100.0 * late / blocks : 0.0);
            line(T("Underruns"), n0(dry), dry > 0.0);
            {   // (the supervisor's: a stall of more than half a second, the time it was behind let go -- said, counted here)
                const double tr = num(rd, "time_resets") - base("time_resets");
                const double ms = num(rd, "time_forgiven_ms") - base("time_forgiven_ms");
                line(T("Timing resets after a stall"), tr > 0.0 ? TF("{0} ({1} s let go)", {n0(tr), n1(ms / 1000.0)}) : n0(tr), tr > 0.0);
            }
            line(T("Blocks late"), pc, false);
            line(T("Partials thinned"), n0(shed), false);
            {
                const double dr = num(rd, "dropped") - base("dropped");
                line(T("Notes with no room"), n0(dr), dr > 0.0);    // (MOST VOICES reached: those notes did not sound)
                line(T("Silent partials dropped"), n0(num(rd, "culled") - base("culled")), false);
                line(T("Partials let go for room"), n0(num(rd, "room_freed") - base("room_freed")), false);
            }
            if (low >= 0.0)
                line(T("Least left as the device asked"), TF("{0} ms", {n1(low)}), low < 1.0);
            if (num(rd, "xruns") >= 0.0) {
                const double xr = num(rd, "xruns") - std::max(0.0, base("xruns"));
                line(T("The device's own underruns"), n0(xr), xr > 0.0);
            }
            // (Android's battery saver holds the processor back, and switches itself off on the charger:
            //  "much better when plugged in" may be nothing else)
            if (const int ps = nui_power_save(); ps >= 0)
                line(T("Battery saver"), ps ? T("ON: the processor is held back") : T("off"), ps > 0);
            if (aud)
                line(T("Audio device"),
                     TF("{0} Hz, burst {1}, {2}",
                        {n0(num(aud, "rate")), n0(num(aud, "burst")), flag(aud, "low_latency") ? T("low latency") : T("not low latency")}),
                     false);
        }
        y += 4;
        const bool aside = flag(dv, "set_aside");
        for (const auto &l : wrap(a, a.font, 14,
                                  aside ? T("The last starts did not finish, so every setting here is AUTO again.")
                                        : T("Kept on this device, not in the session. The figures count from your last change here."),
                                  w - 24)) {
            text(a, a.font, 14, x + 12, y, aside ? BAD : SILK_DIM, l);
            y += LH;
        }
        if (!do_key.empty()) {
            su_take(call(a, "{\"call\":\"device_set\",\"key\":\"" + do_key + "\",\"value\":" + do_val + "}"));
            const J *d2 = U.s.get("device");
            if (const J *r2 = d2 ? d2->get("read") : nullptr)
                U.dev_base = *r2;
        }
    };
    float y = Y0 + 10;
    if (show_this) {
        draw_device(AX, AW, y);
        return;
    }
    if (show_in) {
    if (p_dev) {
    head(AX, y, T("MIDI IN"), T("several at once, merged; kept in the session"), "su:midi");   // i18n-skip (the help key)
    const J *ins = U.s.get("inputs");
    if (!ins || !ins->is(J::ARR) || ins->a.empty()) {
        text(a, a.font, 14, AX + 12, y, SILK_DIM, T("No MIDI devices connected."));
        y += 24;
    } else
        for (const J &d : ins->a) {
            const bool on = flag(&d, "on");
            const std::string path = str(&d, "path"), id = "suin" + path;
            ImGui::SetCursorScreenPos(P(a, AX + 12, y));
            if (ImGui::InvisibleButton(id.c_str(), ImVec2((AW - 24) * a.k, 50 * a.k))) {
                call(a, "{\"call\":\"input_set\",\"path\":" + jstr(path) + ",\"on\":" + (on ? "0" : "1") + "}");
                for (J &x : U.s.o["inputs"].a)
                    if (str(&x, "path") == path)
                        x.o["on"] = sess::boolean(!on);
            }
            tap_yields(a);
            look::latch(a, AX + 12, y, AW - 24, 50, on);
            text(a, a.font, 14, AX + 24, y + (IP ? 7 : 8), on ? LCD : SILK, str(&d, "name"));
            std::string p = path;
            if (p.rfind("/dev/snd/", 0) == 0)
                p = p.substr(9);
            text(a, a.font, 14, AX + 24, y + (IP ? 11 : 12) + LH, SILK_DIM, p + " \xc2\xb7 " + (on ? (flag(&d, "open") ? T("reading") : T("wanted, not open")) : T("off")));
            y += 56;
        }
    // (a wireless keyboard or adapter: the system's pairing, where the app's
    //  shell has one -- paired, it is in the list above to switch on)
    if (nui_bt_midi_available()) {
        const float bh = IP ? 44 : 40;
        if (button(a, "subtmidi", AX + 12, y, AW - 24, bh, T("BLUETOOTH MIDI\xe2\x80\xa6")))
            nui_bt_midi_pair();
        y += bh + 8;
    }
    if (!str(&U.s, "input_err").empty()) {
        text(a, a.font, 14, AX + 12, y, BAD, fit(a, a.font, 14, str(&U.s, "input_err"), AW - 24));
        y += 22;
    }
    y += 10;
    }
    if (p_mod) {
    head(AX, y, T("PLAY AS A MODULE"), T("a sequencer or DAW sending whole songs"), "su:module");   // i18n-skip (the help key)
    {
        static const std::vector<std::pair<std::string, std::string>> MODS = {
            {"off", N_("OFF: MY PARTS")}, {"auto", N_("AUTO")}, {"gm", "GM"}, {"ours", N_("GS: OURS")},
            {"sc55", "GS: SC-55"}, {"sc88", "GS: SC-88"}, {"sc88pro", "GS: SC-88Pro"}, {"sc8850", "GS: SC-8850"},   // i18n-skip (the modules' names)
            {"cm64", N_("GS: INIT CM-64")}, {"mt32", "MT-32"}, {"cm64u", "CM-64"}};
        const std::string mode = U.mod.is(J::OBJ) ? str(&U.mod, "mode") : "off", eff = str(&U.mod, "eff"), stage = T(str(&U.mod, "stage"));
        const bool busy = flag(&U.mod, "busy");
        std::vector<std::string> w;
        std::vector<bool> lit;
        for (const auto &m : MODS) {
            std::string t = T(m.second);
            if (m.first == "auto" && mode == "auto" && !eff.empty())
                t += ": " + (eff == "gs" ? std::string("GS") : eff == "leaving" ? std::string(T("leaving")) : fl_mode_label(eff));
            w.push_back(t);
            lit.push_back(m.first == mode);
        }
        const int h = flow_buttons(a, "sumod", AX + 12, y, AW - 24, w, lit);
        if (h >= 0 && !busy)
            su_take(call(a, "{\"call\":\"module\",\"mode\":\"" + MODS[(size_t)h].first + "\"}"));
        if (busy)
            a.animate = true;
        std::string st = mode == "off" ? T("Off: the input plays your own parts.")
                                       : (stage.empty() ? "" : (char)toupper((unsigned char)stage[0]) + stage.substr(1) + ". ") +
                                             T("Sixteen parts, one per channel; OFF puts your parts back.");
        for (const auto &l : wrap(a, a.font, 14, st, AW - 24)) {
            text(a, a.font, 14, AX + 12, y, SILK_DIM, l);
            y += LH;
        }
        if (const J *rep = U.mod.get("report"); rep && rep->is(J::ARR) && !rep->a.empty()) {
            text(a, a.bold, 14, AX + 12, y + 4, SILK, T("What the MT-32 did with the input"));
            y += 26;
            static float rs = 0;
            lines_box(a, "sumodrep", AX + 12, y, AW - 24, 110, *rep, rs);
            y += 118;
        }
    }
    y += 10;
    }
    if (p_dev) {
    head(AX, y, T("THE MESSENGER"), nullptr, "su:msgr");   // i18n-skip (the help key)
    {
        const J *m = U.s.get("messenger");
        const std::string line = str(m, "line");
        text(a, a.font, 14, AX + 12, y, SILK_DIM,
             line.empty() ? T("None set.") : line == "-" ? T("Looked for when the program is a Messenger patch.") : TF("On {0}.", {line}));
        y += 24;
        const bool reads = flag(m, "reads"), pre = flag(m, "pre107");
        const int h = flow_buttons(a, "sumsg", AX + 12, y, AW - 24, {T("READ ITS KNOBS"), T("FIRMWARE BEFORE 1.0.7")}, {reads, pre});
        if (h >= 0) {
            const char *k = h ? "pre107" : "reads";
            const bool v = h ? pre : reads;
            call(a, std::string("{\"call\":\"messenger_set\",\"") + k + "\":" + (v ? "0" : "1") + "}");
            U.s.o["messenger"].o[k] = sess::boolean(!v);
        }
    }
    }
    }
    // SOUND: the globals every part plays through
    if (!show_snd)
        return;
    y = Y0 + 10;
    if (p_knobs || p_room)
        head(BX, y, T("SOUND"), T("every part"), "su:sound");   // i18n-skip (the help key)
    struct Gl {
        int i;
        const char *label;
        double lo, hi, step;
        int fmt;                        // (0 dB, 1 plain, 2 st, 3 cents, 4 percent, 5 ms with 0 off)
    };
    static const Gl GLOB[8] = {{0, N_("Master"), -60, 0, 0.5, 0},   {1, N_("Headroom"), 0, 24, 0.5, 0}, {2, N_("Limiter knee"), 0.1, 1, 0.02, 1},
                               {3, N_("Bend range"), 0, 24, 0.5, 2}, {4, N_("Mod depth"), 0, 200, 5, 3}, {9, N_("Mod rate"), 0, 1.5, 0.05, 4},
                               {5, N_("Aftertouch"), 0, 24, 0.5, 0}, {14, N_("Stand-in"), 0, 100, 5, 5}};
    const int NK = IP ? 8 : 4;          // (the iPad's eight to a row)
    const float kcw = (BW - 24) / NK;
    for (int k = 0; k < 8 && p_knobs; k++) {
        const Gl &q = GLOB[k];
        const int n = (int)std::lround((q.hi - q.lo) / q.step);
        std::vector<int> vals = irange(0, n);
        std::vector<std::string> shown;
        for (int j = 0; j <= n; j++) {
            const double v = q.lo + j * q.step;
            char b[32];
            if (q.fmt == 0)
                snprintf(b, sizeof b, "%.1f dB", v);
            else if (q.fmt == 1)
                snprintf(b, sizeof b, "%.2f", v);
            else if (q.fmt == 2)
                snprintf(b, sizeof b, "%.1f st", v);
            else if (q.fmt == 3)
                snprintf(b, sizeof b, "%.0f c", v);
            else if (q.fmt == 5)
                snprintf(b, sizeof b, v > 0 ? "%.0f ms" : T("OFF"), v);
            else
                snprintf(b, sizeof b, "+%.0f%%", v * 100);
            shown.push_back(b);
        }
        const int cur = fx_val(a, "g" + std::to_string(q.i), (int)std::lround((gv((size_t)q.i) - q.lo) / q.step));
        int picked;
        list_knob(a, "sug" + std::to_string(q.i), BX + 12 + (k % NK + 0.5f) * kcw, y + 34 + (k / NK) * 112, IP ? 48 : 50, vals, shown, cur,
                  T(q.label), false, kcw - 6, picked);
        if (picked != cur) {
            fx_mine(a, "g" + std::to_string(q.i), picked);
            call(a, "{\"call\":\"global_set\",\"i\":" + std::to_string(q.i) + ",\"v\":" + jnum(std::round((q.lo + picked * q.step) * 1e4) / 1e4) + "}");
        }
    }
    if (p_knobs) {
    y += IP ? 116 : 240;
    {
        // (THE GPU was here, on or off: now in THIS DEVICE, with when it is used, and kept)
        const bool tail = gv(7) > 0.5;
        if (a.tight) {                  // (the strip's: beside the heading, the knobs' line the body)
            const float w = text_w(a, a.bold, 14, T("THE ROOM'S TAIL")) + 28;
            if (button(a, "suswt", BX + BW - 12 - w, y - 116 - 36, w, 32, T("THE ROOM'S TAIL"), tail, true, 14))
                gset(7, tail ? 0 : 1);
        } else {
        const int h = flow_buttons(a, "susw", BX + 12, y, BW - 24, {T("THE ROOM'S TAIL")}, {tail});
        if (h == 0)
            gset(7, tail ? 0 : 1);
        }
    }
    }
    if (p_room) {
    y += 6;
    text(a, a.bold, 14, BX + 12, y, SILK, T("THE ROOM"));
    y += IP ? 18 : 24;
    {
        std::vector<bool> lit;
        for (const auto &r : U.rooms)
            lit.push_back(r == str(&U.s, "room"));
        std::vector<std::string> rn;     // (their names as said: "large chamber")
        for (std::string r : U.rooms) {
            std::replace(r.begin(), r.end(), '_', ' ');
            rn.push_back(T(r));
        }
        const int h = flow_buttons(a, "suroom", BX + 12, y, BW - 24, rn, lit, 30, IP ? 14 : 0);
        if (h >= 0) {
            gset(8, h);
            U.s.o["room"] = sess::str(U.rooms[(size_t)h]);
        }
    }
    y += 6;
    text(a, a.bold, 14, BX + 12, y, SILK, T("PROGRAM CHANGES READ AS"));
    y += IP ? 18 : 24;
    {
        static const std::vector<std::string> STDS = {N_("OURS"), "SC-55", "SC-88", "SC-88Pro", "SC-8850"};
        std::vector<std::string> stds;
        for (const std::string &s : STDS)
            stds.push_back(T(s));
        std::vector<bool> lit;
        for (int i = 0; i < 5; i++)
            lit.push_back((int)std::lround(gv(13)) == i);
        const int h = flow_buttons(a, "sustd", BX + 12, y, BW - 24, stds, lit);
        if (h >= 0)
            gset(13, h);
    }
    y += 6;
    text(a, a.bold, 14, BX + 12, y, SILK, T("LANGUAGE"));
    y += IP ? 18 : 24;
    {                                   // (AUTO: the system's; each other by its own name; kept in the session)
        int n;
        const Lang *L = langs(&n);
        std::vector<std::string> ln = {T("AUTO")};
        std::vector<std::string> codes = {"auto"};
        for (int i = 0; i < n; i++)
            ln.push_back(L[i].name), codes.push_back(L[i].code);
        std::vector<bool> lit;
        for (const auto &c : codes)
            lit.push_back(c == a.lang_pref);
        const int h = flow_buttons(a, "sulang", BX + 12, y, BW - 24, ln, lit);
        if (h >= 0) {
            a.lang_pref = codes[(size_t)h];
            call(a, "{\"call\":\"language_set\",\"language\":" + sess::dump(sess::str(a.lang_pref)) + "}");
            lang_apply(a);
        }
    }
    }
    // THIS DEVICE: the laptop's right column (the phone's and the iPad's its own page, above)
    if (PH || IP)
        return;
    y = Y0 + 10;
    {
        // (the column scrolls -- buttons alone: an Android's rows are more than fit)
        PhoneBodyScope dbody(a, true, "sudev", CX + 2, y - 2, CX + CW - 2, Y1 - 2);
        draw_device(CX, CW, y);
    }
}

}  // namespace nui
