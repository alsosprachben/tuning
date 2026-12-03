// THE PLAY CARD (Ben 2026-12-02: "The drums and keys cards are mutually exclusive. They should
// merge. And the touch sub-card of the setup card should be there"): the parts played by touch --
// a keyboard for the selected part (keys.h), the kit's pads for the drum part (drums.h; its KEY
// panel kits.h) -- each with VEL, how hard a touch plays (touchvel.h's play_touch: the keys and pads
// alike, or each its own way). The kits themselves are LIBRARY's.
//
// Not quite exclusive (Ben, the same day: "Only issue is the drum channel/part"): the kit usually
// has a part of its own beside the instrument selected, so the pads play THE DRUM PART -- the
// selected part when it is a kit, else the first that is (drums.h's pads_row, SEQ's rule) -- and a
// key at the heading turns to the other view: PADS on the keyboard, KEYS on the pads. Choosing a
// part turns the card to its kind.
#pragma once

#include "keys.h"
#include "kits.h"

namespace nui {

struct PlayUi {
    bool pads = false;
    int row_was = -2;
};
static PlayUi g_play;

// (the view: the selected part's kind when the part changes, else as chosen)
inline bool play_pads(App &a)
{
    PlayUi &P = g_play;
    if (P.row_was != a.row) {
        P.row_was = a.row;
        P.pads = flag(part(a, a.row), "drums");
    }
    return P.pads;
}
// the heading's key to the other view (keys.h, drums.h)
inline void play_switch(App &a) { g_play.pads = !g_play.pads; }

// open or shut, and which of the two is open: what the other held let go
inline void play_card(App &a, bool open)
{
    const bool pads = open && play_pads(a);
    keys_card(a, open && !pads);
    if (!pads && !g_drums.F.held.empty())
        drums_release(a);
}

inline void draw_play(App &a)
{
    if (play_pads(a))
        draw_drums(a);
    else
        draw_keys_card(a);
}

}  // namespace nui
