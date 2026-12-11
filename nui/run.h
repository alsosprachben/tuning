// run.h -- THE INTERFACE IN PARTS, for a caller with its own window, events and frame clock (a
// host's view: the Audio Unit's). nui.cpp's nui_run -- the app's loop on SDL -- is made of the same
// parts. A frame, as the caller turns it:
//
//     dirty = (an input arrived: its mouse and keys given to ImGui's io, its fingers to ui_finger...)
//     if (ui_step(u, dirty)) {            // the state moved on; false: nothing to draw
//         (the safe area into the App, the renderer's and the platform's NewFrame)
//         shot = ui_draw(u);              // the frame into ImGui: ImGui::GetDrawData() to present
//         (present; shot non-NULL: this frame's pixels into that file first)
//         ui_drawn(u);
//     }
//
// Each Ui has an ImGui context of its own, made current by every call here.
#pragma once

struct nv_host;

namespace nui {

struct Ui;

Ui *ui_create();                                            // the context made; then the renderer started on it
void ui_unit(Ui *u, int channel);                           // (before ui_load: an Audio Unit's panel, its track's parts alone -- nv_ui_watch_unit)
bool ui_load(Ui *u, nv_host *h, const char *fonts_dir);     // its fonts (code7's BDFs in fonts_dir), the engine's state
void ui_finger(Ui &u, unsigned long long id, float x, float y, bool down);   // a finger, in window points
void ui_finger_up(Ui &u, unsigned long long id, bool canceled);
void ui_leave(Ui &u);                                       // the view left: every finger, key and pad let go
void ui_current(Ui &u);                                     // its ImGui context made the current one (before the caller's own io calls)
bool ui_step(Ui &u, bool dirty);
const char *ui_draw(Ui &u);
void ui_drawn(Ui &u);
void ui_safe(Ui &u, float x, float y, float w, float h);     // the rect the layout fits (w 0: the whole view)
void ui_stop(Ui *u);                                        // the end: this, the renderer shut down, then ui_destroy
void ui_destroy(Ui *u);

}  // namespace nui
