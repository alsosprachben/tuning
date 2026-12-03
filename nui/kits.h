// THE STRUCK PAD's PANEL (the PLAY card's KEY, over its pads -- drums.h): what the key is (about.json's
// notes), or, on a user set (GS's two), where its sound comes from and its own pitch, level, pan and
// mute (GS 21's 01, 02, 04, 08 -- the settings the engine honours; its sends, group and note-off
// switch it does not, so they are not offered). It was the KITS card's right column until Ben merged
// the cards (2026-12-02): the kits themselves are LIBRARY's "Drum kits", the pads PLAY's.
#pragma once

#include "drums.h"

namespace nui {

struct KitsUi {
    std::map<std::string, float> scroll;
    bool edited = false;                // (a value changed by a drag: the key struck when it ends)
};
static KitsUi g_kits;

inline void draw_drum_key(App &a, float DX, float Y0, float DW, float Y1)
{
    DrumsUi &D = g_drums;
    KitsUi &KU = g_kits;
    LibUi &L = g_lib;
    const bool IP = a.tab, PH = a.ph;
    const bool user = D.d.get("user") != nullptr;
    const int kit = (int)num(&D.d, "kit", -1);
    auto strike = [&](int key) {
        const int pr = pads_row(a);
        call(a, "{\"call\":\"drum_hit\",\"row\":" + std::to_string(pr) + ",\"key\":" + std::to_string(key) + ",\"v\":100}");
        call(a, "{\"call\":\"drum_hit\",\"row\":" + std::to_string(pr) + ",\"key\":" + std::to_string(key) + ",\"v\":0}");
    };
    const float LH = a.lh(14) + (IP ? 3 : 4), PX = DX + 12, PW = DW - 24;
    if (D.sel < 0) {
        const auto ls = wrap(a, a.font, 14, T("Strike a pad, then KEY: what it is, and on a user set its sound and settings."), PW);
        for (size_t i = 0; i < ls.size(); i++)
            text(a, a.font, 14, PX, Y0 + 12 + i * LH, LCD_DIM, ls[i]);
        return;
    }
    DrumKey *ep = nullptr;
    for (auto &k : D.keys)
        if (k.key == D.sel)
            ep = &k;
    DrumKey e0;
    e0.key = D.sel;
    DrumKey &e = ep ? *ep : e0;
    float y = Y0 + 10;
    if (!user) {
        for (const auto &l : wrap(a, a.bold, 14, note_name_sharp(e.key) + "  " + std::to_string(e.key) + "  " + e.name, PW)) {
            text(a, a.bold, 14, PX, y, SILK, l);
            y += LH;
        }
        const J *rn = drum_note(L.about, kit, e.key);
        const std::string w = rn && rn->is(J::STR) ? rn->s : std::string(T("its own sound"));
        for (const auto &l : wrap(a, a.font, 14, w, PW)) {
            if (y + LH > Y1)
                break;
            text(a, a.font, 14, PX, y + 4, w.rfind("stand-in", 0) == 0 ? LCD : SILK_DIM, l);   // i18n-skip (the engine's note, compared)
            y += LH;
        }
        return;
    }
    // (a user set's key)
    const int u = (int)num(&D.d, "user");
    auto usend = [&](int code, int v) {
        call(a, "{\"call\":\"udrum_set\",\"set\":" + std::to_string(u) + ",\"key\":" + std::to_string(D.sel) +
                    ",\"code\":" + std::to_string(code) + ",\"v\":" + std::to_string(v) + "}");
    };
    const int ss = e.skey >= 0 ? e.set : -1;
    std::string ssname = TF("set {0}", {std::to_string(ss)});
    if (D.sets.is(J::ARR))
        for (const J &x : D.sets.a)
            if ((int)x.a[0].d() == ss)
                ssname = x.a[1].s;
    {
        const float kx = heading(a, PX, y, TF("KEY {0}", {note_name_sharp(D.sel)}), "drums:user");   // i18n-skip (a help key)
        text(a, a.font, 14, kx, y, LCD, std::to_string(D.sel));
        y += std::max(LH, 22.0f) + 6;     // (past the heading's ? ring)
        text(a, a.font, 14, PX, y, SILK_DIM,
             fit(a, a.font, 14, e.skey >= 0 ? TF("Plays {0} from {1}.", {e.name, ssname}) : std::string(T("No sound yet: choose one below.")), PW));
        y += LH + 4;
    }
    if (e.skey >= 0) {                  // (its own settings, once it has a sound)
        const float fh = PH ? 44 : IP ? 46 : 52, fg = 6, fw = (PW - 3 * fg) / 4;
        bool ended = false;
        auto fld = [&](const char *id, float fx, int code, int &val, int dflt, int lo, int hi, int off, const std::string &label,
                       const std::string &shown_) {
            float v = (float)(val >= 0 ? val - off : dflt);
            const int f = lcd_field(a, id, fx, y, fw, fh, v, (float)lo, (float)hi, label, shown_, false);
            if ((f & K_CHANGED) && (int)v + off != val) {
                val = (int)v + off;
                usend(code, val);
                KU.edited = true;
                if (!(f & K_ACTIVE))
                    ended = true;
            }
            if (f & K_ENDED)
                ended = true;
        };
        const int pitch = e.play >= 0 ? e.play - e.skey : 0;
        fld("ktpitch", PX, 0x01, e.play, 0, std::max(-24, -e.skey), std::min(24, 127 - e.skey), e.skey, T("PITCH"), signed_text(pitch));
        fld("ktlevel", PX + fw + fg, 0x02, e.level, 127, 0, 127, 0, T("LEVEL"),
            e.level >= 0 ? std::to_string(e.level) : std::string("\xe2\x80\x94"));
        fld("ktpan", PX + 2 * (fw + fg), 0x04, e.pan, 64, 0, 127, 0, T("PAN"),
            e.pan < 0 ? std::string("\xe2\x80\x94") : e.pan == 0 ? std::string(T("random")) : pan_text(e.pan));
        if (button(a, "ktmute", PX + 3 * (fw + fg), y, fw, fh, T("MUTE"), e.rxon == 0, true)) {
            e.rxon = e.rxon == 0 ? 1 : 0;
            usend(0x08, e.rxon);
        }
        if (ended && KU.edited) {
            KU.edited = false;
            strike(D.sel);
        }
        y += fh + 10;
    }
    // ...and where its sound comes from: a set, then its key
    if (!D.sets.is(J::ARR))
        return;
    const int bs = D.browse >= 0 ? D.browse : ss;
    const J *set = nullptr;
    for (const J &x : D.sets.a)
        if ((int)x.a[0].d() == bs)
            set = &x;
    y += 4;
    text(a, a.bold, 14, PX, y, SILK_DIM, T("ITS SOUND FROM"));
    y += LH;
    const float lh = Y1 - 8 - y, cw = (PW - 8) / 2, LR = IP ? 48 : 30, LB = IP ? 44 : 27;
    const int ns = (int)D.sets.a.size();
    const int ts = scroll_list(a, "uksets", PX, y, cw, lh, ns, LR, KU.scroll["uksets"], [&](int i, float yy) {
        const J &x = D.sets.a[(size_t)i];
        const bool on = (int)x.a[0].d() == bs;
        look::chip(a, PX, yy, cw - 8, LB, on);
        text(a, a.font, 14, PX + 6, yy + (LB - a.lh(14)) / 2, on ? LCD_BG : SILK, fit(a, a.font, 14, x.a[1].s, cw - 20));
    });
    if (ts >= 0)
        D.browse = (int)D.sets.a[(size_t)ts].a[0].d();
    const float kx0 = PX + cw + 8;
    if (!set) {
        text(a, a.font, 14, kx0, y + 6, SILK_DIM, T("Choose a set."));
        return;
    }
    const J &sk = set->a[2];
    const int tk = scroll_list(a, "ukkeys", kx0, y, cw, lh, (int)sk.a.size(), LR, KU.scroll["ukkeys"], [&](int i, float yy) {
        const J &x = sk.a[(size_t)i];
        const bool on = (int)set->a[0].d() == ss && (int)x.a[0].d() == e.skey;
        look::chip(a, kx0, yy, cw - 8, LB, on);
        const std::string nn = note_name_sharp((int)x.a[0].d());
        text(a, a.bold, 14, kx0 + 6, yy + (LB - a.lh(14)) / 2, on ? LCD_BG : SILK, nn);
        text(a, a.font, 14, kx0 + 22 + text_w(a, a.bold, 14, nn), yy + (LB - a.lh(14)) / 2, on ? LCD_BG : SILK_DIM,
             fit(a, a.font, 14, x.a[1].s, cw - 40 - text_w(a, a.bold, 14, nn)));
    });
    if (tk >= 0) {
        usend(0x0B, (int)set->a[0].d());
        usend(0x0C, (int)sk.a[(size_t)tk].a[0].d());
        strike(D.sel);
        J rr = call(a, drums_call(a, ""));
        if (const J *x = rr.get("drums"))
            drums_take(a, *x);
    }
}

}  // namespace nui
