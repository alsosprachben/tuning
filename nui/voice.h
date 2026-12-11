// THE VOICE CARD (Ben, 2026-11-27: knobs for an instrument's physical
// properties, as synths have knobs -- "a huge selling feature of physical
// modeling"): the selected part's voice as the physics it is modelled by,
// each knob a physical variable in the player's terms and units. Pianos
// first (the GrandPianoProperties family: piano_knobs.py) -- the felt's
// stiffness, the felt left over a worn hammer's hard layer, the strike
// point, the unison's spread, the lid, the soundboard's top, the electric
// grand's piezo. A knob's value is the variation's own until turned; turned,
// the part's own (its colour), the patch rebuilt through it -- heard from the
// next note; a double-tap puts it back. The engine's calls: voicing (the card
// open: its knobs pushed as they change), voicing_set, voicing_forget.
#pragma once

#include <cmath>

#include "app.h"
#include "widgets.h"
#include "brasssizes.h"
#include "stops.h"
#include "synth.h"

namespace nui {

struct VoiceUi {
    bool open = false;
    J st;                               // ("voicing": row, part, program, variation, building, knobs[...])
    // (a knob let go: shown at its value until the engine has it)
    std::map<int, std::pair<double, double>> mine;     // (knob -> value, until)
    double acted = -1e9;                // (when a knob was last set or put back: a rebuild then is the knobs')
    int group = -1;                     // (a mixer's: 0 a hit's sections, 1 a variation's layers; -1 the layers where any)
    // A SYNTH PART (native/natural.h): its natural voice ("natural": synth,
    // model, instrument, knobs), for which row and part; the view -- 0
    // NATURAL VOICE, 1 PANEL (the synth's knobs), -1 the natural voice where
    // the patch has one
    J nat;
    int nat_row = -1;
    std::string nat_part;
    int view = -1;
    // THE VOICE's DEFAULT (the engine's voice_default): has one, for which row and patch; asked again
    // after a while, and soon after a key here (the knobs are put back between two blocks)
    bool vd_has = false;
    int vd_row = -1;
    std::string vd_part;
    double vd_at = -1e9, vd_again = 0;
};
static VoiceUi g_voice;

inline void voice_take(App &a, const J &st)
{
    if ((int)num(&st, "row", -1) == a.row)
        g_voice.st = st;
}
// the card up or down (nui.cpp): the engine pushes the knobs only while it is open
inline void voice_card(App &a, bool open)
{
    VoiceUi &V = g_voice;
    if (open == V.open)
        return;
    V.open = open;
    J r = call(a, std::string("{\"call\":\"voicing\",\"open\":") + (open ? "1" : "0") + "}");
    if (const J *p = r.get("voicing"))
        voice_take(a, *p);
}

// a knob's words as the engine says them (uiapi's voicing_of), for a value being turned
inline std::string voice_words(const std::string &name, double v, double cap, bool guitar = false, bool pipe = false,
                               bool wheel = false)
{
    char t[48];
    if (name == "ring" && wheel)            // (a tonewheel's percussion: its cut-off -- uiapi's voicing_of)
        snprintf(t, sizeof t, "%.2f s", v);
    else if (name == "vibrato" && pipe)          // (a pipe organ's Tremulant: the pressure's swing -- uiapi's voicing_of)
        snprintf(t, sizeof t, "%.0f%%", v);
    else if (name == "pipe_scale")          // (the pipe bench: uiapi's voicing_of)
        snprintf(t, sizeof t, "%.0f mm", v * 1000.0);
    else if (name == "pipe_mouth")
        snprintf(t, sizeof t, "%.0f%%", v * 100.0);
    else if (name == "pipe_windway")
        snprintf(t, sizeof t, "%.1f%%", v * 100.0);
    else if (name == "wind")
        snprintf(t, sizeof t, "x%.2f", v);
    else if (name == "groove")
        snprintf(t, sizeof t, "x%.1f", v);
    else if (name == "felt")
        snprintf(t, sizeof t, "x%.2g", std::pow(10.0, v - cap));
    else if (name == "felt_left")
        snprintf(t, sizeof t, "%.2f mm", v);
    else if (name == "pluck" && guitar)    // (an acoustic guitar's: a whole share of the string, live.cpp's rint)
        snprintf(t, sizeof t, "1/%.0f", std::max(3.0, std::rint(1.0 / std::max(1e-6, v))));
    else if (name == "body")
        snprintf(t, sizeof t, "%.0f Hz", v);
    else if (name == "bow" || name == "buzz" || name == "phonation")
        snprintf(t, sizeof t, "%.1f dB/oct", 6.0206 * v);
    else if (name == "cup" || name == "lay" || name == "baffle")
        snprintf(t, sizeof t, "%.1f mm", v);
    else if (name == "cup_width" || name == "throat")
        snprintf(t, sizeof t, "%.2f mm", v);
    else if (name == "shape")
        snprintf(t, sizeof t, "%s", v < 0.05 ? "bowl" : v > 0.95 ? "V" : "bowl/V");
    else if (name == "bell")
        snprintf(t, sizeof t, "%.2f in", v);
    else if (name == "air")
        snprintf(t, sizeof t, "%+.0f dB", v);
    else if (name == "tune")                // (a kit's: uiapi's voicing_of, the same words)
        snprintf(t, sizeof t, "%+.0f c", 1200.0 * std::log2(std::max(1e-9, v)));
    else if (name == "muffle" || name == "ring" || name == "closed" || name == "mallet")
        snprintf(t, sizeof t, "x%.2f", v);
    else if (name == "stick" || name == "resonator")
        snprintf(t, sizeof t, "%+.0f dB", v);
    else if (name == "motor" || name == "tremolo")
        snprintf(t, sizeof t, "%.1f Hz", v);
    else if (name == "reservoir")
        snprintf(t, sizeof t, "%.0f l", v);
    else if (name == "vowel") {             // (the nearest of the five: uiapi's voicing_of, the same words)
        static const char *const VW[5] = {"ee", "eh", "ah", "oh", "oo"};
        snprintf(t, sizeof t, "%s", VW[(int)std::min(4.0, std::max(0.0, std::rint(v)))]);
    }
    else if (name == "metaphone" || name == "holes")
        snprintf(t, sizeof t, "%.0f Hz", v);
    else if (name == "cane")
        snprintf(t, sizeof t, "%+.1f dB/oct", 6.0206 * v);
    else if (name == "jawari")
        snprintf(t, sizeof t, v < 0.02 ? "none" : "x%.2f", v);
    else if (name == "musette")
        snprintf(t, sizeof t, v < 0.25 ? "dry" : "%.0f c", v);
    else if (name == "hands")
        snprintf(t, sizeof t, "%.0f Hz", v);
    else if (name == "octave" || name == "formant" || name == "sympathetic" || name == "action" || name == "pin"
             || name == "tooth" || name == "thumb")
        snprintf(t, sizeof t, "%+.0f dB", v);
    else if (name == "wires")
        snprintf(t, sizeof t, v <= -29.5 ? "off" : "%+.0f dB", v);
    else if (name == "tip")
        snprintf(t, sizeof t, "%+.1f dB/oct", v);
    else if (name == "jet")
        snprintf(t, sizeof t, v < 0.005 ? "centred" : "%.2f", v);
    else if (name == "bore")
        snprintf(t, sizeof t, ".%03.0f in", 1000.0 * v);
    else if (name == "players")
        snprintf(t, sizeof t, "%.0f", std::max(1.0, std::min(16.0, std::rint(v))));
    else if (name == "spread")
        snprintf(t, sizeof t, "%.1f c", v);
    else if (name == "vibrato")
        snprintf(t, sizeof t, "%.0f c", v);
    else if (name == "strike" || name == "strike_top" || name == "pick" || name == "pluck" || name == "point")
        snprintf(t, sizeof t, "1/%.1f", 1.0 / std::max(1e-6, v));
    else if (name == "dynamics")
        snprintf(t, sizeof t, "%.0f dB", 40.0 * v * std::log10(100.0 / 40.0));
    else if (name == "tilt")
        snprintf(t, sizeof t, "%+.1f dB/oct", v);
    else if (name == "unison")
        snprintf(t, sizeof t, "%.1f c", v);
    else if (name == "lid")
        snprintf(t, sizeof t, "%+.1f dB", v);
    else if (name == "tine" || name == "reed")
        snprintf(t, sizeof t, "%.0f%%", 100.0 * v);
    else if (name == "gap")
        snprintf(t, sizeof t, "%.2f mm", v * 1.7568);      // (uiapi's RHODES_POLE_MM)
    else if (name == "swing" || name == "strings")
        snprintf(t, sizeof t, "x%.2f", v / std::max(1e-12, cap));
    else if (name == "damper")
        snprintf(t, sizeof t, "%.0f ms", 1000.0 * v);
    else if (name == "tone")
        snprintf(t, sizeof t, "%.1f", 10.0 * (1.0 + std::log(std::max(1e-9, v)) / std::log(250.0)));
    else if (name == "tonebar")
        snprintf(t, sizeof t, "%+.1f dB", 20.0 * std::log10(std::max(1e-9, v / std::max(1e-9, cap))));
    else
        snprintf(t, sizeof t, "%.1f kHz", v / 1000.0);
    return t;
}
inline const char *voice_label(const std::string &name, bool sung = false, bool pipe = false, bool wheel = false,
                               bool ww = false)
{
    if (wheel && name == "action") return N_("KEY CLICK");
    if (wheel && name == "sympathetic") return N_("LEAKAGE");
    if (wheel && name == "cane") return N_("FILTERS");
    if (wheel && name == "ring") return N_("PERC DECAY");
    if (name == "vibrato" && pipe) return N_("TREMULANT DEPTH");
    if (name == "tremolo" && pipe) return N_("TREMULANT SPEED");
    if (name == "wind") return N_("WIND");
    if (name == "groove") return N_("GROOVE");
    if (name == "pipe_scale") return N_("SCALE");
    if (name == "pipe_mouth") return N_("MOUTH");
    if (name == "pipe_windway") return N_("WINDWAY");
    if (name == "players" && sung) return N_("SINGERS");
    if (name == "phonation") return N_("PHONATION");
    if (name == "formant") return N_("SINGER'S FORMANT");
    if (name == "point") return N_("PLUCK POINT");
    if (name == "sympathetic") return N_("SYMPATHETIC");
    if (name == "jawari") return N_("JAWARI");
    if (name == "action") return N_("KEY-UP KNOCK");
    if (name == "pin") return N_("PIN");
    if (name == "tooth") return N_("OCTAVE TOOTH");
    if (name == "thumb") return N_("THUMB");
    if (name == "reservoir") return N_("RESERVOIR");
    if (name == "tremolo") return N_("TREMOLO");
    if (name == "metaphone") return N_("METAPHONE");
    if (name == "vowel") return N_("VOWEL");
    if (name == "cane") return N_("REED");
    if (name == "holes") return N_("TONE HOLES");
    if (name == "felt") return N_("FELT");
    if (name == "felt_left") return N_("FELT LEFT");
    if (name == "strike") return N_("STRIKE POINT");
    if (name == "strike_top") return N_("TREBLE STRIKE");
    if (name == "dynamics") return N_("DYNAMICS");
    if (name == "tilt") return N_("BASS/TREBLE");
    if (name == "unison") return N_("UNISON");
    if (name == "lid") return N_("LID");
    if (name == "board") return N_("SOUNDBOARD");
    if (name == "tine") return N_("TINE OFFSET");
    if (name == "reed") return N_("REED OFFSET");
    if (name == "gap") return N_("PICKUP GAP");
    if (name == "swing") return N_("HAMMER SWING");
    if (name == "tonebar") return N_("TONE BAR");
    if (name == "pick") return N_("PICK");
    if (name == "strings") return N_("STRING AGE");
    if (name == "tone") return N_("TONE");
    if (name == "pluck") return N_("PLUCK");
    if (name == "damper") return N_("DAMPER");
    if (name == "body") return N_("BODY");
    if (name == "bow") return N_("BOW");
    if (name == "players") return N_("PLAYERS");
    if (name == "spread") return N_("SPREAD");
    if (name == "vibrato") return N_("VIBRATO");
    if (name == "buzz") return N_("BUZZ");
    if (name == "cup") return N_("CUP DEPTH");
    if (name == "cup_width") return N_("CUP WIDTH");
    if (name == "throat") return N_("THROAT");
    if (name == "shape") return N_("CUP SHAPE");
    if (name == "bell") return N_("BELL");
    if (name == "bore") return N_("BORE");
    if (name == "lay") return N_("LAY");
    if (name == "jet") return N_("JET OFFSET");
    if (name == "air") return N_("AIR");
    if (name == "tune") return N_("TUNE");
    if (name == "muffle") return N_("MUFFLE");
    if (name == "stick") return N_("STICK");
    if (name == "wires") return N_("WIRES");
    if (name == "tip") return N_("TIP");
    if (name == "ring") return N_("RING");
    if (name == "closed") return N_("CLOSED");
    if (name == "mallet") return N_("MALLET");
    if (name == "resonator") return N_("RESONATOR");
    if (name == "motor") return N_("MOTOR");
    if (name == "phonation") return N_("The singers' voices: breathy and soft to pressed and bright -- how firmly the vocal folds close each cycle.");
    if (name == "formant") return N_("The trained singer's ring near 3 kHz. Down, an amateur choir's softer sound; up, more ring and carry.");
    if (name == "players" && sung) return N_("How many sing the part, from a soloist to a large choir. The choir stays as loud.");
    if (name == "spread" && sung) return N_("How far apart the singers are in tune. Wider is a bigger, looser choir.");
    if (name == "vibrato" && sung) return N_("How deep the singers' own vibrato is at rest. The mod wheel adds to it.");
    if (name == "air" && sung) return N_("How much breath is heard in the singers' voices, against the voice's own.");
    if (name == "point") return N_("Where the string is plucked. Toward its end, bright and thin; toward the middle, round and hollow.");
    if (name == "sympathetic") return N_("The strings nobody plucks, ringing in sympathy with the notes played. Down, a plain instrument; up, a shimmering halo.");
    if (name == "jawari") return N_("The sitar's wide, curved bridge, which keeps the string buzzing. None is a plain bridge; up, more of the buzz.");
    if (name == "musette") return N_("MUSETTE");
    if (name == "case") return N_("CASE");
    if (name == "hands") return N_("HANDS");
    if (name == "octave") return N_("OCTAVE REED");
    if (name == "baffle") return N_("BAFFLE");
    return N_("PICKUP");
}
inline const char *voice_about(const std::string &name, bool guitar = false, bool sax = false, bool mallet = false,
                               bool reed = false, bool sung = false, bool clav = false, bool tine = false,
                               bool pipe = false, bool wheel = false, bool ww = false)
{
    if (ww && name == "air") return N_("The reed's hiss under the tone, against the voice's own.");
    if (wheel && name == "action") return N_("The contacts' bounce as each key closes its nine busbars. Down, clean new contacts; up, a worn console's dirty click.");
    if (wheel && name == "sympathetic") return N_("The other wheels heard faintly through each drawn drawbar. Down, a clean generator; up, an old console's leaky hum.");
    if (wheel && name == "cane") return N_("The tone generator's filters over the wheels. Down, fresh filters and pure sine wheels; up, aged capacitors letting the wheels' own harmonics through.");
    if (wheel && name == "ring") return N_("How long the percussion tap rings: the console's fast setting, or longer toward its slow one.");
    if (name == "wind") return N_("How the organ's wind gives under the music. Down, a steady modern regulator; up, an old wedge bellows that breathes, chords pulling the held notes flat.");
    if (name == "pipe_scale") return N_("The pipe's width, as its diameter at the 8-foot C. Wide, a rounder, fuller fundamental; narrow, keener, toward a string. The pipe is simulated again when you let go.");
    if (name == "pipe_mouth") return N_("The mouth's width as a share of the pipe's circumference. Wider, louder and brighter.");
    if (name == "pipe_windway") return N_("The slot the wind leaves by, against the pipe's diameter. Wider, more wind: louder and fuller.");
    if (name == "groove") return N_("The size of each key's wind channel against the full organ's draw. Small, a big registration starves on one key: flatter and softer as it speaks.");
    if (name == "vibrato" && pipe) return N_("How deeply the Tremulant beats the Swell and Positive wind, as the pressure's swing. Heard with the Tremulant drawn.");
    if (name == "tremolo" && pipe) return N_("How fast the Tremulant's valve beats. Heard with the Tremulant drawn.");
    if (name == "pin") return N_("The cylinder's pin snapping off the tooth, and the comb's buzz after it. Down, a soft worn pin; up, a sharp snap.");
    if (name == "tooth") return N_("The tooth an octave below, ringing with the note on some keys. Down, a clean comb; up, a halo under the notes.");
    if (name == "thumb") return N_("The thumbnail's click on the tine. Down, the soft pad of the thumb; up, a hard nail.");
    if (name == "cane") return N_("The reed as it was made. Up, a softer reed or a short scrape: brighter and buzzier. Down, a harder reed or a long scrape: darker and rounder.");
    if (name == "holes") return N_("The size of the tone holes, by the frequency above which the bore stops holding the sound. Bigger holes, a brighter, more open instrument; smaller, darker and covered.");
    if (name == "vowel") return N_("The vowel the choir sings: ee, eh, ah, oh or oo -- the mouth's shape moving from front to back.");
    if (name == "reservoir") return N_("The wind's reservoir. Small, the wind sags and breathes as chords draw on it; large, it stays steady.");
    if (name == "tremolo") return N_("How fast the Tremolo stop's bellows flutters the wind. It still quickens as you press harder.");
    if (name == "metaphone") return N_("Where the Metaphone's felt softens the back stops when drawn. Down, a heavy felt and a muffled tone; up, a light one.");
    if (name == "ring" && tine) return N_("How long the steel tongue rings after it is plucked: from half to twice its own.");
    if (name == "damper" && tine) return N_("How quickly the thumb laid back on the tine stops it after the key comes up.");
    if (name == "action") return N_("The mechanism's knock as the key comes up and the tangent leaves the string.");
    if (name == "strike" && clav) return N_("Where the tangent meets the string, by the anvil. Further along, darker and rounder; at the very end, the buzz.");
    if (name == "damper" && clav) return N_("How long the woven yarn takes to stop a string after the key comes up. Worn yarn lets it ring on.");
    if (name == "phonation") return N_("The singers' voices: breathy and soft to pressed and bright -- how firmly the vocal folds close each cycle.");
    if (name == "formant") return N_("The trained singer's ring near 3 kHz. Down, an amateur choir's softer sound; up, more ring and carry.");
    if (name == "players" && sung) return N_("How many sing the part, from a soloist to a large choir. The choir stays as loud.");
    if (name == "spread" && sung) return N_("How far apart the singers are in tune. Wider is a bigger, looser choir.");
    if (name == "vibrato" && sung) return N_("How deep the singers' own vibrato is at rest. The mod wheel adds to it.");
    if (name == "air" && sung) return N_("How much breath is heard in the singers' voices, against the voice's own.");
    if (name == "point") return N_("Where the string is plucked. Toward its end, bright and thin; toward the middle, round and hollow.");
    if (name == "sympathetic") return N_("The strings nobody plucks, ringing in sympathy with the notes played. Down, a plain instrument; up, a shimmering halo.");
    if (name == "jawari") return N_("The sitar's wide, curved bridge, which keeps the string buzzing. None is a plain bridge; up, more of the buzz.");
    if (name == "musette") return N_("How far the wet reeds are tuned from the dry one: 0 is dry, about 8 cents American, 16 French musette, past 25 Scottish.");
    if (name == "case") return N_("The box's grille and lid over the reeds. Down, as a closed grille or a tone chamber: darker and softer. Up, open and bright.");
    if (name == "hands") return N_("The cavity the cupped hands make round the harmonica. Cupped tight, low and dark; opened out, higher and brighter.");
    if (name == "octave") return N_("The level of the reed an octave above each note. Down, a darker, plainer tone; up, brighter and more piercing.");
    if (name == "air" && reed) return N_("The hiss of the air past the reeds and the valves' leak, against the voice's own.");
    if (name == "mallet") return N_("The mallet's hardness, by how long it stays on the bar: harder, more of the upper modes; softer, rounder.");
    if (name == "resonator") return N_("The tuned tube or box under each bar, which carries its note: down, covered and thin; up, fuller.");
    if (name == "motor") return N_("How fast the vibraphone's fans turn. The mod wheel sets how deep the pulse is.");
    if (name == "ring" && mallet) return N_("How long it rings after the strike: from half to twice its own.");
    if (name == "damper" && mallet) return N_("How long the damper takes to stop the note after the key comes up.");
    if (name == "throat" && sax) return N_("The mouthpiece's throat into the neck. An open 8 mm throat is much darker; 7 mm is the brightest.");
    if (name == "lay") return N_("The length of the mouthpiece's facing. A longer lay is brighter and blows more freely.");
    if (name == "air") return N_("How much breath is heard with the tone, against the voice's own. Up, airy; down, pure.");
    if (name == "tune") return N_("The heads' tension, on every drum of the kit: tighter, higher. The stick's click stays where it is.");
    if (name == "muffle") return N_("The heads' damping: up, shorter and drier -- a towel on the toms, a pillow in the kick, its thump left.");
    if (name == "stick") return N_("The stick's hardness: harder, more of the strike's top end; softer, a rounder strike.");
    if (name == "wires") return N_("The snare's wires against its head: down to off, the drum alone; up, more buzz.");
    if (name == "tip") return N_("The cymbals' stick tip: up, a wooden tip's bright ping; down, a felt mallet's darker wash.");
    if (name == "ring") return N_("How long the cymbals ring: from half to twice their own.");
    if (name == "closed") return N_("The hi-hat's clutch and foot: tighter, shorter and drier; looser, more of a wash.");
    if (name == "jet") return N_("Where the air jet meets the edge. Centred, the even harmonics go: hollow, a recorder's. Off centre, fuller.");
    if (name == "baffle") return N_("The baffle's height over the reed. High is bright and cutting; flat is round.");
    if (name == "pluck" && guitar) return N_("Where the string is plucked. By the bridge, bright and thin; toward the soundhole and the neck, round and hollow.");
    if (name == "body") return N_("The body's size, by its lowest resonance. A bigger box is lower and boomier; a smaller one, tighter.");
    if (name == "bow") return N_("The bow on the string. Pressed near the bridge, bright and edgy; light over the fingerboard, sweet and veiled.");
    if (name == "players") return N_("How many play the part, from a soloist to a full section. The section stays as loud.");
    if (name == "spread") return N_("How far apart the players are in tune. Wider is a bigger, looser section.");
    if (name == "vibrato") return N_("How deep the players' own vibrato is at rest. The mod wheel adds to it.");
    if (name == "buzz") return N_("The lips' buzz. Relaxed, round and warm; tight, rich and bright.");
    if (name == "cup") return N_("The mouthpiece cup's depth. Deeper is darker and fuller; shallower, brighter and easier up high.");
    if (name == "cup_width") return N_("The mouthpiece cup's diameter. Wider is bigger and darker; narrower, brighter and tighter.");
    if (name == "throat") return N_("The mouthpiece's throat. Open is freer and brighter; tight, more resistance and darker.");
    if (name == "shape") return N_("The cup's shape: a bowl rings bright and focused; a V, as a flugelhorn's, is soft and round.");
    if (name == "bell") return N_("The bell's diameter. A bigger bell is fuller and rounder; a smaller one, thinner and more direct.");
    if (name == "bore") return N_("The bore. Smaller brightens more as the player pushes; larger stays broader and opens up.");
    if (name == "felt") return N_("The hammer felt's stiffness. Harder is brighter.");
    if (name == "felt_left") return N_("Soft felt over a worn hammer's hard layer. Thin, a hard blow reaches it and rings bright.");
    if (name == "strike") return N_("Where the hammer meets the string. Each place silences its own partials.");
    if (name == "strike_top") return N_("Where the top hammers meet their strings, set on their own. Nearer the end is thinner.");
    if (name == "dynamics") return N_("How far soft playing is from loud. A piano's own range is wider than General MIDI's 16 dB, which a file's reset brings back.");
    if (name == "tilt") return N_("Tips the keyboard's balance about middle C. Right lifts the treble and lowers the bass.");
    if (name == "unison") return N_("How far a note's strings are tuned apart.");
    if (name == "lid") return N_("The lid: shut is darker, open is brighter.");
    if (name == "board") return N_("The highest the soundboard radiates.");
    if (name == "tine") return N_("The tine's rest off the pickup's centre. Centred is a thin bell; off centre, warm with bark.");
    if (name == "reed") return N_("The reed's rest off the plate's slot. Further off, more bark at every touch.");
    if (name == "gap") return N_("The tine to the pickup. Closer is louder and barks sooner.");
    if (name == "swing") return N_("How far the hammer throws the tine or reed. Wider barks and buzzes.");
    if (name == "tonebar") return N_("The tone bar's ring in the attack: the bell.");
    if (name == "pick") return N_("Where the pick strikes the string. Near the bridge is bright and thin; toward the neck, round.");
    if (name == "strings") return N_("How fast the strings lose their highs. Fresh strings ring bright; old ones go dull.");
    if (name == "pluck") return N_("Where the quills pluck the strings. Near the string's end is nasal and bright; further along, round and full.");
    if (name == "damper") return N_("How long the felts on the jacks take to stop a string after the key comes up.");
    if (name == "tone") return N_("The guitar's tone knob: 10 is full up; turned down, a capacitor darkens the pickup until it only honks."); 
    return N_("The piezo pickup's top.");
}

// THE BRASS' STANDARD SIZES (Ben, 2026-11-29): rows of chips -- the setups, the
// mouthpieces, the bores, the bells of the part's family -- each one a set of
// knob positions (one rebuild: voicing_set's "set"); lit where the knobs stand
// at it. Under them the words of the setup or mouthpiece last touched, or lit.
inline void voice_brass_chips(App &a, const J *ks, int fam, float y, float X0, float X1)
{
    VoiceUi &V = g_voice;
    const bool PH = a.ph, IP = a.tab;
    std::map<std::string, std::pair<int, double>> kv;      // (name -> knob, value now)
    for (const J &k : ks->a)
        kv[str(&k, "name")] = {(int)num(&k, "k", -1), num(&k, "v", 0)};
    auto mine = [&](const std::string &n, double v, double tol) {
        auto it = kv.find(n);
        if (it == kv.end())
            return false;
        auto m = V.mine.find(it->second.first);
        const double now = m != V.mine.end() && ImGui::GetTime() < m->second.second ? m->second.first : it->second.second;
        return std::fabs(now - v) <= tol;
    };
    auto send = [&](const std::vector<std::pair<std::string, double>> &set) {
        std::string q = "{\"call\":\"voicing_set\",\"row\":" + std::to_string(a.row) + ",\"set\":[";
        bool first = true;
        const double now = ImGui::GetTime();
        for (const auto &e : set) {
            auto it = kv.find(e.first);
            if (it == kv.end())
                continue;
            q += (first ? "[" : ",[") + std::to_string(it->second.first) + "," + jnum(e.second) + "]";
            first = false;
            V.mine[it->second.first] = {e.second, now + 4.0};
        }
        q += "]}";
        V.acted = now;
        if (!first)
            call(a, q);
    };
    const float LW = PH ? 84 : IP ? 130 : 170, ch = PH ? 28 : 40, gap = PH ? 4 : 8, fs = 14;
    static std::string said;            // (the words of the chip last touched -- this part's, this program's)
    static long long said_for = -1;
    const long long here = (long long)a.row * 100000 + (long long)num(&V.st, "program", -1) * 1000 + fam;
    if (here != said_for)
        said.clear(), said_for = here;
    std::string lit_words;
    float xe = -1;                      // (where a row left off: an inline row may follow on its line)
    auto row = [&](const char *label, int count, auto chip_label, auto lit, auto press, auto words, bool inl = false) {
        float x = X0 + LW;
        if (inl && xe > 0) {                // (beside the row before, where it all fits: the phone's bores and bells)
            float need = text_w(a, a.font, fs, T(label)) + 12;
            for (int i = 0; i < count; i++)
                need += text_w(a, a.font, fs, chip_label(i)) + (PH ? 18 : 26) + gap;
            if (xe + 24 + need <= X1) {
                y -= ch + gap * 2;
                text(a, a.font, fs, xe + 24, y + ch * 0.5f - a.lh(fs) * 0.5f, SILK_DIM, T(label));
                x = xe + 24 + text_w(a, a.font, fs, T(label)) + 12;
            } else
                inl = false;
        } else
            inl = false;
        if (!inl)
            text(a, a.font, fs, X0, y + ch * 0.5f - a.lh(fs) * 0.5f, SILK_DIM, T(label));
        for (int i = 0; i < count; i++) {
            const std::string l = chip_label(i);
            const float w = text_w(a, a.font, fs, l) + (PH ? 18 : 26);
            if (x + w > X1) {
                x = X0 + LW;
                y += ch + gap;
            }
            const bool on = lit(i);
            const std::string id = std::string("voice_bc_") + label + std::to_string(i);
            if (button(a, id.c_str(), x, y, w, ch, l, on, true, fs)) {
                press(i);
                said = words(i);
            }
            if (on && lit_words.empty())
                lit_words = words(i);
            x += w + gap;
        }
        xe = x;
        y += ch + gap * 2;
    };
    // the setups
    std::vector<const BrassSetup *> su;
    for (int i = 0; i < BRASS_SETUPS_N; i++)
        if (BRASS_SETUPS[i].fam == fam)
            su.push_back(&BRASS_SETUPS[i]);
    if (!su.empty())
        row(N_("SETUPS"), (int)su.size(), [&](int i) { return std::string(T(su[(size_t)i]->label)); },
            [&](int i) {
                for (int j = 0; j < su[(size_t)i]->n; j++)
                    if (!mine(su[(size_t)i]->knob[j], su[(size_t)i]->v[j], 0.0005))
                        return false;
                return true;
            },
            [&](int i) {
                std::vector<std::pair<std::string, double>> set;
                for (int j = 0; j < su[(size_t)i]->n; j++)
                    set.emplace_back(su[(size_t)i]->knob[j], su[(size_t)i]->v[j]);
                send(set);
            },
            [&](int i) { return std::string(T(su[(size_t)i]->about)); });
    // the mouthpieces
    const BrassMp *mp = BRASS_MPS[fam];
    row(N_("MOUTHPIECE"), BRASS_MPS_N[fam], [&](int i) { return std::string(mp[i].size) + " " + T(mp[i].depth); },
        [&](int i) {
            return mine("cup", mp[i].cup, 0.005) && mine("cup_width", mp[i].width, 0.005) &&
                   mine("throat", mp[i].throat, 0.005) && mine("shape", mp[i].shape, 0.005);
        },
        [&](int i) { send({{"cup", mp[i].cup}, {"cup_width", mp[i].width}, {"throat", mp[i].throat}, {"shape", mp[i].shape}}); },
        [&](int i) {
            char b[200];
            snprintf(b, sizeof b, T("A %.2f mm cup, %.2f mm deep, a %.2f mm throat (its maker likens it to: %s)."),
                     mp[i].width, mp[i].cup, mp[i].throat, mp[i].like);
            return std::string(b);
        });
    // the bores and bells
    const double *bo = BRASS_BORES[fam], *be = BRASS_BELLS[fam];
    if (kv.count("bore"))
        row(N_("BORE"), BRASS_BORES_N[fam], [&](int i) { char b[16]; snprintf(b, sizeof b, ".%03.0f", 1000.0 * bo[i]); return std::string(b); },
            [&](int i) { return mine("bore", bo[i], 0.0004); }, [&](int i) { send({{"bore", bo[i]}}); },
            [&](int) { return std::string(); });
    if (kv.count("bell"))
        row(N_("BELL"), BRASS_BELLS_N[fam], [&](int i) { char b[16]; snprintf(b, sizeof b, "%.3g\"", be[i]); return std::string(b); },
            [&](int i) { return mine("bell", be[i], 0.004); }, [&](int i) { send({{"bell", be[i]}}); },
            [&](int) { return std::string(); }, PH);
    const std::string &w = !said.empty() ? said : lit_words;
    if (!w.empty() && !PH) {            // (the phone has no room under the chips: the chips' own words say enough)
        const auto ls = wrap(a, a.font, fs, w, X1 - X0 - LW);
        for (size_t j = 0; j < ls.size() && j < 3; j++)
            text(a, a.font, fs, X0 + LW, y + j * (a.lh(fs) + 2), SILK_DIM, ls[j]);
    }
}

// AN ORCHESTRA HIT's SECTIONS AND A LAYERED VARIATION's LAYERS (Ben,
// 2026-12-01: "the orchestra hit variations are toggles and velocity for each
// part"): a mixer -- each part its name, a switch and its level. A hit's
// ranks' switches are its stops (stops_set: the STOPS card's, and CC11's
// stop word's); its timpani's and cymbal's and the layers' are VOICE knobs
inline const char *voice_section_word(const std::string &key)
{
    if (key == "bass") return N_("BASSES");
    if (key == "tenor") return N_("TROMBONES");
    if (key == "horn") return N_("HORNS");
    if (key == "string") return N_("STRINGS");
    if (key == "tpt") return N_("TRUMPETS");
    if (key == "wind") return N_("WINDS");
    if (key == "picc") return N_("PICCOLO");
    return nullptr;
}
inline bool voice_mixed(const J *ks)
{
    for (const J &k : ks->a) {
        const std::string n = str(&k, "name");
        if (n.rfind("section", 0) == 0 || n.rfind("layer", 0) == 0 || n == "timpani" || n == "cymbal")
            return true;
    }
    return false;
}
// (the mixer, from y top: true where any of its settings is the part's own)
inline bool draw_voice_mix(App &a, const J *ks, float X0, float X1, float top)
{
    VoiceUi &V = g_voice;
    const bool IP = a.tab, PH = a.ph;
    struct Col {
        std::string label;
        const J *lvl = nullptr, *sw = nullptr;
        int stop = -1;                  // (a rank's: its stop among the STOPS card's names)
    };
    std::map<std::string, const J *> by;
    for (const J &k : ks->a)
        by[str(&k, "name")] = &k;
    auto has = [&](const std::string &n) -> const J * {
        auto it = by.find(n);
        return it == by.end() ? nullptr : it->second;
    };
    auto upper = [](std::string s) {
        for (char &c : s)
            c = (char)toupper((unsigned char)c);
        return s;
    };
    // (the ranks' stops, for their switches: the STOPS card's state)
    if (has("section1") && g_stops.for_row != a.row) {
        J r = call(a, "{\"call\":\"stops\",\"row\":" + std::to_string(a.row) + "}");
        if (const J *s = r.get("stops"))
            stops_take(*s, a);
    }
    std::vector<std::string> snames;
    if (const J *x = g_stops.st.get("names"); x && x->is(J::ARR) && g_stops.for_row == a.row)
        for (const J &v : x->a)
            snames.push_back(v.s);
    std::vector<Col> secs, lays;
    for (int i = 1; i <= 7; i++)
        if (const J *k = has("section" + std::to_string(i))) {
            Col c;
            c.lvl = k;
            const std::string key = str(k, "label");
            const char *w = voice_section_word(key);
            c.label = w ? T(w) : upper(key);
            for (size_t j = 0; j < snames.size(); j++)
                if (snames[j] == key)
                    c.stop = (int)j;
            secs.push_back(c);
        }
    if (const J *k = has("timpani"))
        secs.push_back(Col{T("TIMPANI"), k, has("timpani_on"), -1});
    if (const J *k = has("cymbal"))
        secs.push_back(Col{T("CYMBAL"), k, has("cymbal_on"), -1});
    for (int l = 1; l <= 4; l++)
        if (const J *k = has("layer" + std::to_string(l))) {
            const std::string lb = str(k, "label");
            lays.push_back(Col{lb.empty() ? TF("LAYER {0}", {std::to_string(l)}) : lb, k,
                               has("layer" + std::to_string(l) + "_on"), -1});
        }
    int g = V.group < 0 ? (lays.empty() ? 0 : 1) : V.group;
    if (lays.empty())
        g = 0;
    if (secs.empty())
        g = 1;
    float y = top;
    if (!secs.empty() && !lays.empty()) {   // (both: a tab each, pinned)
        const float bw = PH ? 180 : 240, bh = PH ? 36 : 46;
        if (button(a, "voice_g0", X0, y, bw, bh, T("SECTIONS"), g == 0, true, PH ? 14 : 21))
            V.group = g = 0;
        if (button(a, "voice_g1", X0 + bw + 12, y, bw, bh, T("LAYERS"), g == 1, true, PH ? 14 : 21))
            V.group = g = 1;
        y += bh + (PH ? 10 : 18);
    }
    const std::vector<Col> &cols = g ? lays : secs;
    const int n = (int)cols.size();
    if (!n)
        return false;
    const float cw = (X1 - X0) / n;
    // (the strip's, App::tight: a name's line, the switch without its word, the knob with its figure alone)
    const bool TI = a.tight;
    const float KS = TI ? 48 : PH ? 56 : IP ? 72 : 96;
    const float ly = y, sy = TI ? ly + a.lh(14) + 16 : ly + 2 * (a.lh(14) + 2) + (PH ? 18 : 26),
                ky = TI ? sy + 22 + KS / 2 : sy + (PH ? 40 : 56) + KS / 2;
    const double now = ImGui::GetTime();
    bool any_own = false;
    static std::map<int, float> drag;   // (a level being turned: its position, the words follow it)
    for (int i = 0; i < n; i++) {
        const Col &c = cols[(size_t)i];
        const float cx = X0 + cw * (i + 0.5f);
        if (TI)
            text_c(a, a.bold, 14, cx, ly, SILK, fit(a, a.bold, 14, c.label, cw - 4));
        else
        label_c(a, a.bold, 14, cx, ly, SILK, c.label, cw - 8);
        // (its switch: a rank's stop, or a VOICE knob's 0 / 1)
        if (c.stop >= 0) {
            std::vector<int> drawn = stops_drawn();
            drawn.resize(snames.size(), 0);
            const bool on = drawn[(size_t)c.stop] != 0;
            const std::string id = "voice_st" + std::to_string(i);
            const int f = toggle(a, id.c_str(), cx, sy, on, TI ? "" : on ? T("on") : T("off"), false, cw - 8);
            if (f & K_TAP) {
                drawn[(size_t)c.stop] = !on;
                g_stops.mine = drawn;
                g_stops.mine_until = now + 0.6;
                std::string d = "[";
                for (size_t j = 0; j < drawn.size(); j++)
                    d += (j ? "," : "") + std::to_string(drawn[j]);
                call(a, "{\"call\":\"stops_set\",\"row\":" + std::to_string(a.row) + ",\"drawn\":" + d + "]}");
            }
        } else if (c.sw) {
            const int kn = (int)num(c.sw, "k", -1);
            double v = num(c.sw, "v", 1);
            bool own = num(c.sw, "own", 0) != 0;
            if (auto mt = V.mine.find(kn); mt != V.mine.end()) {
                if (now < mt->second.second && std::fabs(mt->second.first - v) > 1e-9)
                    v = mt->second.first, own = true;
                else
                    V.mine.erase(mt);
            }
            any_own = any_own || own;
            const bool on = v >= 0.5;
            const std::string id = "voice_sw" + std::to_string(kn);
            const int f = toggle(a, id.c_str(), cx, sy, on, TI ? "" : on ? T("on") : T("off"), own, cw - 8);
            if (f & K_RESET) {
                V.mine.erase(kn);
                V.acted = now;
                call(a, "{\"call\":\"voicing_forget\",\"row\":" + std::to_string(a.row) + ",\"k\":" + std::to_string(kn) + "}");
            } else if (f & K_TAP) {
                V.mine[kn] = {on ? 0.0 : 1.0, now + 4.0};
                V.acted = now;
                call(a, "{\"call\":\"voicing_set\",\"row\":" + std::to_string(a.row) + ",\"k\":" + std::to_string(kn) +
                            ",\"v\":" + std::string(on ? "0" : "1") + "}");
            }
        }
        // (its level, dB against its own)
        const J &k = *c.lvl;
        const int kn = (int)num(&k, "k", -1);
        double v = num(&k, "v", 0);
        const double lo = num(&k, "lo", -24), hi = num(&k, "hi", 12);
        bool own = num(&k, "own", 0) != 0;
        if (auto mt = V.mine.find(kn); mt != V.mine.end()) {
            if (now < mt->second.second && std::fabs(mt->second.first - v) > 1e-9)
                v = mt->second.first, own = true;
            else
                V.mine.erase(mt);
        }
        any_own = any_own || own;
        float v01 = (float)std::max(0.0, std::min(1.0, (v - lo) / (hi - lo)));
        auto dg = drag.find(kn);
        if (dg != drag.end())
            v01 = dg->second;
        const double shown = lo + (hi - lo) * v01;
        char w[24];
        snprintf(w, sizeof w, "%+.1f dB", dg != drag.end() ? shown : v);
        const std::string id = "voice_lv" + std::to_string(kn);
        const int f = knob(a, id.c_str(), cx, ky, KS, v01, TI ? "" : T("LEVEL"), w, false, {(float)((0.0 - lo) / (hi - lo))},
                           cw - 10, own);
        if (f & K_ACTIVE)
            drag[kn] = v01;
        if ((f & K_ENDED) || ((f & K_CHANGED) && !(f & K_ACTIVE))) {
            const double nv = lo + (hi - lo) * v01;
            drag.erase(kn);
            V.mine[kn] = {nv, now + 4.0};
            V.acted = now;
            call(a, "{\"call\":\"voicing_set\",\"row\":" + std::to_string(a.row) + ",\"k\":" + std::to_string(kn) +
                        ",\"v\":" + jnum(nv) + "}");
        } else if (!(f & K_ACTIVE))
            drag.erase(kn);
        if (f & K_RESET) {
            drag.erase(kn);
            V.mine.erase(kn);
            V.acted = now;
            call(a, "{\"call\":\"voicing_forget\",\"row\":" + std::to_string(a.row) + ",\"k\":" + std::to_string(kn) + "}");
        }
    }
    return any_own;
}

// (the instruments a synth's natural voice is modelled on: native/natural.h's, for the catalogue)
inline void nat_refresh(App &a);

// SET DEFAULT, RESET, CLEAR DEFAULT (Ben, 2026-12-03): the knobs as they are kept as the voice's
// default -- any part picking it starts there -- RESET back to it (none: the voice as built), and the
// default let go. A synth's covers its natural voice and its panel. At the card's foot, from x
inline void voice_default_keys(App &a, float x, float y, float h, bool any_own)
{
    VoiceUi &V = g_voice;
    const J *p = part(a, a.row);
    const std::string pn = p ? str(p, "name") : std::string();
    const double now = ImGui::GetTime();
    auto ask = [&](const char *what) {
        J r = call(a, std::string("{\"call\":\"voice_default\",\"row\":") + std::to_string(a.row) + ",\"do\":\"" + what + "\"}");
        if (const J *d = r.get("voice_default"))
            V.vd_has = num(d, "has", 0) != 0;
        V.vd_row = a.row;
        V.vd_part = pn;
        V.vd_at = now;
    };
    if (V.vd_row != a.row || V.vd_part != pn || now - V.vd_at > 2.0)
        ask("state");
    if (V.vd_again > 0 && now > V.vd_again) {       // (the knobs put back: the card's views read again)
        V.vd_again = 0;
        V.mine.clear();
        J r = call(a, "{\"call\":\"voicing\",\"open\":1,\"row\":" + std::to_string(a.row) + "}");
        if (const J *s = r.get("voicing"))
            voice_take(a, *s);
        nat_refresh(a);
        syn_refresh(a);
    }
    const bool PH = a.ph;
    const float f = PH ? 14 : 21, gap = 6;
    const float w0 = a.tight ? 130 : PH ? 168 : 230, w1 = a.tight ? 80 : PH ? 110 : 150, w2 = a.tight ? 150 : PH ? 180 : 250;
    if (button(a, "vdef_set", x, y, w0, h, T("SET DEFAULT"), false, any_own || V.vd_has, f)) {
        ask("set");
        V.acted = now;
    }
    if (button(a, "vdef_reset", x + w0 + gap, y, w1, h, T("RESET"), false, any_own || V.vd_has, f)) {
        ask("reset");
        V.acted = now;
        V.vd_again = now + 0.25;
    }
    if (V.vd_has && button(a, "vdef_clear", x + w0 + w1 + 2 * gap, y, w2, h, T("CLEAR DEFAULT"), false, true, f))
        ask("clear");
}

[[maybe_unused]] static const char *NAT_INSTRUMENTS[] = {N_("violin"), N_("clarinet"), N_("trumpet"), N_("electric bass"),
                                                        N_("organ pipe")};

// WHAT THE CARD TELLS OF A VOICED PIPE (the engine's "note": hostlive.h psy_note's codes) -- in the place of a
// line the card already has, so nothing beside it moves
inline const char *pipe_note_text(int code)
{
    return code == 1   ? N_("SIMULATING THE PIPE...")
           : code == 2 ? N_("THIS PIPE DOES NOT SPEAK: THE SOUND STAYS AS IT WAS")
           : code == 3 ? N_("THIS PIPE COULD NOT BE VOICED: THE SOUND STAYS AS IT WAS")
                       : "";
}

inline void nat_refresh(App &a)
{
    VoiceUi &V = g_voice;
    J r = call(a, "{\"call\":\"natural\",\"row\":" + std::to_string(a.row) + "}");
    if (const J *n = r.get("natural"))
        V.nat = *n;
    const J *p = part(a, a.row);
    const std::string pn = p ? str(p, "name") : std::string();
    if (V.nat_row >= 0 && (V.nat_row != a.row || V.nat_part != pn))
        V.view = -1;                    // (another part or patch: its own way in)
    V.nat_row = a.row;
    V.nat_part = pn;
}

// A SYNTH PART's VOICE (Ben, 2026-12-01): NATURAL VOICE -- the knobs of the
// instrument the patch imitates, by that instrument's VOICE card's names,
// each moving several of the synth's knobs from the patch's own -- or PANEL,
// the synth's knobs themselves (the SYNTH card's body). True where drawn.
inline bool draw_synth_voice(App &a)
{
    VoiceUi &V = g_voice;
    const J *p = part(a, a.row);
    if (V.nat_row != a.row || V.nat_part != (p ? str(p, "name") : std::string()))
        nat_refresh(a);
    if (num(&V.nat, "synth", 0) <= 0)
        return false;
    const J *ks = V.nat.get("knobs");
    const bool has = ks && ks->is(J::ARR) && !ks->a.empty();
    // (a synth with no natural instrument: its first key DEFAULT -- view 2, the default's keys --
    //  where NATURAL VOICE would be; the PANEL's own head has no room for them)
    const int view = !has ? (V.view == 2 ? 2 : 1) : V.view < 0 ? 0 : V.view;
    const bool IP = a.tab, PH = a.ph;
    // (the switch, in the title's place)
    auto head = [&](float HX, float HY, float BY, float BH) -> float {
        const float bw = PH || IP ? 134 : 220;
        if (a.tight) {                  // (the strip's: the keys as wide as their words)
            if (has ? button(a, "vnat0", HX, BY, 128, BH, T("NATURAL VOICE"), view == 0, true, 14)
                    : button(a, "vdef_page", HX, BY, 128, BH, T("DEFAULT"), view == 2, true, 14))
                V.view = has ? 0 : 2;
            if (button(a, "vnat1", HX + 132, BY, 66, BH, T("PANEL"), view == 1, true, 14))
                V.view = 1;
            return HX + 198;
        }
        const float y = PH || IP ? BY : HY - 12;
        const float h = PH || IP ? BH : 40;
        if (has ? button(a, "vnat0", HX, y, bw, h, T("NATURAL VOICE"), view == 0, true, 14)
                : button(a, "vdef_page", HX, y, bw, h, T("DEFAULT"), view == 2, true, 14))
            V.view = has ? 0 : 2;
        if (button(a, "vnat1", HX + bw + 4, y, bw, h, T("PANEL"), view == 1, true, 14))
            V.view = 1;
        return HX + 2 * bw + 4;
    };
    if (view == 1) {
        draw_synth(a, head);
        return true;
    }
    if (view == 2) {
        const float X0 = PH ? 14 : IP ? 20 : 34, X1 = PH ? card_x1(a) : IP ? 1113 : 1886, HY = PH ? 120 : IP ? 224 : 356;
        const float BY = PH ? 112 : IP ? 216 : 346, BH = PH ? 40 : IP ? 44 : 38;
        head(PH ? 14 : IP ? 22 : 34, HY, BY, BH);
        const auto ls = wrap(a, a.font, PH ? 14 : 21,
                             T("SET DEFAULT keeps this synth's panel as it is as its voice's default: any part that picks it starts there. RESET puts the panel back to the default, or to the patch where it has none."),
                             X1 - X0);
        const float ty = PH ? 172 : IP ? 290 : 440;
        for (size_t i = 0; i < ls.size(); i++)
            text(a, a.font, PH ? 14 : 21, X0, ty + i * (a.lh(PH ? 14 : 21) + 4), SILK_DIM, ls[i]);
        int own = 0;
        for (const Knob &k : g_syn.knobs)
            own += syn_own(k);
        const float bh = PH ? 40 : 46, by = PH ? card_y1(a) - bh : IP ? card_y1(a) - bh - 10 : 980;
        voice_default_keys(a, X0, by, bh, own > 0);
        return true;
    }
    const float X0 = PH ? 14 : IP ? 20 : 34, X1 = PH ? card_x1(a) : IP ? 1113 : 1886, HY = PH ? 120 : IP ? 224 : 356;
    const float BY = PH ? 112 : IP ? 216 : 346, BH = PH ? 40 : IP ? 44 : 38;
    const float TX = head(PH ? 14 : IP ? 22 : 34, HY, BY, BH);   // (where the panel's draws it: no jump between the two)
    const bool TI = a.tight;
    const float NX = TI ? TX + 104 : X0, NY = TI ? 126 : PH ? 168 : IP ? 276 : 424;   // (its line: the strip's in the head)
    if (!PH)
        text(a, a.font, 14, TX + 16, HY + 1, OWN,
             fit(a, a.font, 14, TF("part {0} \xc2\xb7 {1}", {pad2(a.row + 1), V.nat_part}), IP ? 300 : 700));
    const std::string ins = str(&V.nat, "instrument");
    const int note = (int)num(&V.nat, "note", 0);
    if (note) {                         // (a fitted pipe's: where the line below would be)
        text(a, a.font, PH ? 14 : 21, NX, NY, note == 1 ? LCD : OWN,
             fit(a, a.font, PH ? 14 : 21, T(pipe_note_text(note)), X1 - NX));
        static double again = 0;
        if (note == 1 && ImGui::GetTime() > again) {    // (being simulated: asked again until it is not)
            again = ImGui::GetTime() + 0.4;
            nat_refresh(a);
        }
    } else
        text(a, a.font, PH ? 14 : 21, NX, NY, SILK_DIM,
             fit(a, a.font, PH ? 14 : 21, TF("Modelled on the {0}'s VOICE card.", {T(ins.c_str())}), X1 - NX));
    const int n = (int)ks->a.size();
    // (the strip's, App::tight: as many knobs as the width holds a page, the pages' arrows in the head)
    static int npg = 0;
    const int per = TI ? std::max(1, (int)((X1 - X0) / 122)) : n, pages = (n + per - 1) / per;
    npg = TI ? std::max(0, std::min(npg, pages - 1)) : 0;
    if (TI && pages > 1) {
        if (button(a, "npgl", (TX + 6), 112, 44, 40, "\xe2\x97\x80", false, npg > 0, 21) && npg > 0)
            npg--;
        if (button(a, "npgr", (TX + 6) + 48, 112, 44, 40, "\xe2\x96\xb6", false, npg + 1 < pages, 21) && npg + 1 < pages)
            npg++;
    }
    const float cw = (X1 - X0) / std::min(n, per);
    const float KS = PH ? 64 : IP ? 84 : 110;
    const float ky = TI ? 162 + KS / 2 : PH ? 214 + KS / 2 : IP ? 330 + KS / 2 : 490 + KS / 2;
    const double now = ImGui::GetTime();
    static std::map<std::string, float> drag;
    static std::map<std::string, std::pair<double, double>> mine;   // (let go: shown at its value till the engine has it)
    bool any_own = false, acted = false;
    for (int i = 0; i < n; i++) {
        const J &k = ks->a[(size_t)i];
        const std::string nm = str(&k, "name");
        const double lo = num(&k, "lo", -1), hi = num(&k, "hi", 1);
        double x = num(&k, "x", 0);
        bool own = num(&k, "own", 0) != 0;
        if (auto mt = mine.find(nm); mt != mine.end()) {
            if (now < mt->second.second && std::fabs(mt->second.first - x) > 1e-9)
                x = mt->second.first, own = x != 0.0;
            else
                mine.erase(mt);
        }
        any_own = any_own || own;
        if (i / per != npg)
            continue;
        float v01 = (float)std::max(0.0, std::min(1.0, (x - lo) / (hi - lo)));
        auto dg = drag.find(nm);
        if (dg != drag.end())
            v01 = dg->second;
        const double shown = dg != drag.end() ? lo + (hi - lo) * v01 : x;
        char w[24];
        snprintf(w, sizeof w, "%+.0f%%", 100.0 * shown);
        const std::string id = "vnat_" + nm;
        const float cx = X0 + cw * (i - npg * per + 0.5f);
        const int f = knob(a, id.c_str(), cx, ky, KS, v01, T(voice_label(nm)), w, false,
                           {(float)((0.0 - lo) / (hi - lo))}, cw - 10, own);
        if (f & K_ACTIVE)
            drag[nm] = v01;
        if ((f & K_ENDED) || ((f & K_CHANGED) && !(f & K_ACTIVE))) {
            double nx = lo + (hi - lo) * v01;
            if (std::fabs(nx) < 0.02)       // (the detent: the patch's own)
                nx = 0.0;
            drag.erase(nm);
            mine[nm] = {nx, now + 4.0};
            call(a, "{\"call\":\"natural_set\",\"row\":" + std::to_string(a.row) + ",\"name\":\"" + nm +
                        "\",\"x\":" + jnum(nx) + "}");
            acted = true;
        } else if (!(f & K_ACTIVE))
            drag.erase(nm);
        if (f & K_RESET) {
            drag.erase(nm);
            mine.erase(nm);
            call(a, "{\"call\":\"natural_forget\",\"row\":" + std::to_string(a.row) + ",\"name\":\"" + nm + "\"}");
            acted = true;
        }
    }
    {
        const float bh = PH ? 40 : 46, by = PH ? card_y1(a) - bh : IP ? card_y1(a) - bh - 10 : 980;
        voice_default_keys(a, X0, by, bh, any_own);
    }
    if (any_own) {
        const float bw = a.tight ? 180 : PH ? 200 : 260, bh = PH ? 40 : 46, by = PH ? card_y1(a) - bh : IP ? card_y1(a) - bh - 10 : 980;
        if (button(a, "vnat_back", X1 - bw, by, bw, bh, T("ALL AS THE PATCH"), false, true, PH ? 14 : 21)) {
            mine.clear();
            call(a, "{\"call\":\"natural_forget\",\"row\":" + std::to_string(a.row) + ",\"name\":\"\"}");
            acted = true;
        }
    }
    if (acted)
        nat_refresh(a);
    return true;
}

inline void draw_voice(App &a)
{
    VoiceUi &V = g_voice;
    if (a.strip) {                      // (the strip's own layout: the knobs in pages)
        a.tight_req = true;
        a.tight_card = a.card;
    }
    if (draw_synth_voice(a))
        return;
    if ((int)num(&V.st, "row", -1) != a.row) {
        J r = call(a, "{\"call\":\"voicing\",\"open\":1,\"row\":" + std::to_string(a.row) + "}");
        if (const J *p = r.get("voicing"))
            voice_take(a, *p);
    }
    const bool IP = a.tab, PH = a.ph;
    const float X0 = PH ? 14 : IP ? 20 : 34, X1 = PH ? card_x1(a) : IP ? 1113 : 1886, HY = PH ? 120 : IP ? 224 : 356;
    const bool TI = a.tight;
    const float TX = TI ? X0 + 90 : heading(a, X0, HY, T("VOICE"), "voice");
    const J *ks = V.st.get("knobs");
    const std::string part = str(&V.st, "part");
    const bool building = num(&V.st, "building", 0) != 0;
    // (the part, and what is happening: a rebuild through a setting just made)
    {
        const float ty = TI ? 126 : PH ? HY - a.lh(14) * 0.5f : HY + 4;
        float x = TX + 16;
        text(a, a.font, 14, x, ty, SILK_DIM, part);
        x += text_w(a, a.font, 14, part) + 18;
        const int note = (int)num(&V.st, "note", 0);
        if (building && ImGui::GetTime() - V.acted < 30.0)     // (a program's own build is not the card's to tell)
            text(a, a.font, 14, x, ty, LCD, T("BUILDING THE NEW SOUND..."));
        else if (note)                          // (the pipe bench's: its pipe being simulated, or one that does not speak)
            text(a, a.font, 14, x, ty, note == 1 ? LCD : OWN, fit(a, a.font, 14, T(pipe_note_text(note)), X1 - x));
    }
    if (!ks || !ks->is(J::ARR) || ks->a.empty()) {
        const float y = PH ? 180 : IP ? 290 : 440;
        const auto ls = wrap(a, a.font, 21, T("This voice has no physical knobs yet. Pianos, electric pianos, electric guitars and basses, and harpsichords have them first; other families follow."), X1 - X0 - 40);
        for (size_t i = 0; i < ls.size(); i++)
            text(a, a.font, 21, X0 + 20, y + i * (a.lh(21) + 4), SILK_DIM, ls[i]);
        return;
    }
    auto back_button = [&](bool any_own) {  // (every knob back to the variation's, where any is the part's own)
        {
            const float bh = PH ? 40 : 46, by = PH ? card_y1(a) - bh : IP ? card_y1(a) - bh - 10 : 980;
            voice_default_keys(a, X0, by, bh, any_own);
        }
        if (!any_own)
            return;
        const float bw = a.tight ? 180 : PH ? 200 : 260, bh = PH ? 40 : 46, by = PH ? card_y1(a) - bh : IP ? card_y1(a) - bh - 10 : 980;
        if (button(a, "voice_back", X1 - bw, by, bw, bh, T("ALL AS THE VOICE"), false, true, PH ? 14 : 21)) {
            V.acted = ImGui::GetTime();
            V.mine.clear();
            call(a, "{\"call\":\"voicing_forget\",\"row\":" + std::to_string(a.row) + ",\"k\":-1}");
        }
    };
    if (voice_mixed(ks)) {
        back_button(draw_voice_mix(a, ks, X0, X1, PH ? 160 : IP ? 280 : 430));
        return;
    }
    const int n = (int)ks->a.size();
    // (the strip's, App::tight: as many knobs as the width holds a page, the pages' arrows in the head)
    static int vpg = 0;
    // (a brass instrument's sizes: a page of their own, the last)
    const bool brass_pg = TI && num(&V.st, "brass_family", 0) > 0 && num(&V.st, "brass_family", 0) <= BRASS_FAMILIES;
    const int per = TI ? std::max(1, (int)((X1 - X0) / 122)) : n, pages = (n + per - 1) / per + (brass_pg ? 1 : 0);
    vpg = TI ? std::max(0, std::min(vpg, pages - 1)) : 0;
    if (TI && pages > 1) {
        if (button(a, "vpgl", X0, 112, 44, 40, "\xe2\x97\x80", false, vpg > 0, 21) && vpg > 0)
            vpg--;
        if (button(a, "vpgr", X0 + 48, 112, 44, 40, "\xe2\x96\xb6", false, vpg + 1 < pages, 21) && vpg + 1 < pages)
            vpg++;
    }
    const float W = X1 - X0, cw = W / std::min(n, per);
    const float KS = PH ? 64 : IP ? 84 : 110;
    const float ky = TI ? 162 + KS / 2 : PH ? 172 + KS / 2 : IP ? 300 + KS / 2 : 470 + KS / 2;
    bool any_own = false;
    const double now = ImGui::GetTime();
    bool guitar = false;                // (an acoustic guitar's knobs: its BODY among them -- PLUCK its own words)
    bool sax = false;                   // (a saxophone's knobs: its LAY among them -- THROAT its own words)
    bool mallet = false;                // (a struck bar's: its MALLET among them -- RING and DAMPER its own words)
    bool reed = false;                  // (a free reed's: its CASE or HANDS among them -- AIR its own words)
    bool sung = false;                  // (a choir's: its PHONATION among them -- the section's knobs its singers')
    bool clav = false;                  // (a Clavinet's: its KEY-UP KNOCK among them -- STRIKE and DAMPER its own words)
    bool tine = false;                  // (a music box's or a kalimba's: its PIN or THUMB among them -- RING and DAMPER its own words)
    bool pipe = false;                  // (a pipe organ's: its WIND among them -- VIBRATO and TREMOLO its Tremulant's)
    bool has_action = false, has_cane = false;
    for (const J &k : ks->a) {
        pipe = pipe || str(&k, "name") == "wind";
        has_action = has_action || str(&k, "name") == "action";
        has_cane = has_cane || str(&k, "name") == "cane";
        clav = clav || str(&k, "name") == "action";
        tine = tine || str(&k, "name") == "pin" || str(&k, "name") == "thumb";
        sung = sung || str(&k, "name") == "phonation";
        reed = reed || str(&k, "name") == "case" || str(&k, "name") == "hands";
        guitar = guitar || str(&k, "name") == "body";
        sax = sax || str(&k, "name") == "lay";
        mallet = mallet || str(&k, "name") == "mallet";
    }
    const bool wheel = has_action && has_cane;  // (a tonewheel organ's: its KEY CLICK and FILTERS among them)
    const bool ww = has_cane && !has_action;    // (a reed's: its REED among them -- AIR its hiss)
    // (a brass instrument's standard sizes: its family's chips, under the knobs, in
    // place of the knobs' words -- brass_sizes.py, nui/brasssizes.h)
    const int fam = (int)num(&V.st, "brass_family", 0);
    const bool chips = fam > 0 && fam <= BRASS_FAMILIES;
    for (int i = 0; i < n; i++) {
        const J &k = ks->a[(size_t)i];
        const int kn = (int)num(&k, "k", -1);
        const std::string name = str(&k, "name");
        double v = num(&k, "v", 0), lo = num(&k, "lo", 0), hi = num(&k, "hi", 1);
        const double cap = num(&k, "cap", 0);
        const bool lg = num(&k, "log", 0) != 0 && lo > 0;
        bool own = num(&k, "own", 0) != 0;
        auto mt = V.mine.find(kn);
        if (mt != V.mine.end()) {
            if (now < mt->second.second && std::fabs(mt->second.first - v) > 1e-9 * std::max(1.0, std::fabs(v))) {
                v = mt->second.first;
                own = true;
            } else
                V.mine.erase(mt);
        }
        any_own = any_own || own;
        if (i / per != vpg)
            continue;
        auto to01 = [&](double x) {
            const double t = lg ? std::log(x / lo) / std::log(hi / lo) : (x - lo) / (hi - lo);
            return (float)std::max(0.0, std::min(1.0, t));
        };
        auto from01 = [&](float t) { return lg ? lo * std::pow(hi / lo, (double)t) : lo + (hi - lo) * t; };
        float v01 = to01(v);
        const std::string id = "voice_k" + name;
        const float cx = X0 + cw * (i - vpg * per + 0.5f);
        static std::map<int, float> drag;   // (a knob being turned: its position, the words follow it)
        auto dg = drag.find(kn);
        if (dg != drag.end())
            v01 = dg->second;
        const double shown = from01(v01);
        // (a measure, not a share: its range's ends at the ring's -- the number alone, its unit the value's;
        //  where the cell has the room for both)
        std::string e0, e1;
        {
            const std::string now_w = voice_words(name, dg != drag.end() ? shown : v, cap, guitar, pipe, wheel);
            auto bare = [](std::string w) {
                const size_t sp = w.find(' ');
                return sp == std::string::npos ? w : w.substr(0, sp);
            };
            const bool numeric = now_w.find('%') == std::string::npos && now_w.find_first_of("0123456789") != std::string::npos;
            if (numeric) {
                e0 = bare(voice_words(name, lo, cap, guitar, pipe, wheel));
                e1 = bare(voice_words(name, hi, cap, guitar, pipe, wheel));
                const bool num01 = e0.find_first_of("0123456789") != std::string::npos && e1.find_first_of("0123456789") != std::string::npos;
                if (!num01 || e0.size() > 6 || e1.size() > 6 ||
                    cw - 10 < KS + 2 * (std::max(text_w(a, a.font, 14, e0), text_w(a, a.font, 14, e1)) + 6))
                    e0.clear(), e1.clear();
            }
        }
        const int f = knob(a, id.c_str(), cx, ky, KS, v01, T(voice_label(name, sung, pipe, wheel, ww)),
                           voice_words(name, dg != drag.end() ? shown : v, cap, guitar, pipe, wheel), false, {}, cw - 10, own, true, e0, e1);
        if (f & K_ACTIVE)
            drag[kn] = v01;
        if ((f & K_ENDED) || ((f & K_CHANGED) && !(f & K_ACTIVE))) {
            const double nv = from01(v01);
            drag.erase(kn);
            V.mine[kn] = {nv, now + 4.0};
            V.acted = now;
            call(a, "{\"call\":\"voicing_set\",\"row\":" + std::to_string(a.row) + ",\"k\":" + std::to_string(kn) +
                        ",\"v\":" + jnum(nv) + "}");
        } else if (!(f & K_ACTIVE))
            drag.erase(kn);
        if (f & K_RESET) {
            drag.erase(kn);
            V.mine.erase(kn);
            V.acted = now;
            call(a, "{\"call\":\"voicing_forget\",\"row\":" + std::to_string(a.row) + ",\"k\":" + std::to_string(kn) + "}");
        }
        if (!chips) {                       // (what it is, under it)
            const float ay = ky + KS / 2 + 14 + 2 * (a.lh(14) + 2) + (PH ? 6 : 10);
            const auto ls = wrap(a, a.font, 14, T(voice_about(name, guitar, sax, mallet, reed, sung, clav, tine, pipe, wheel, ww)), cw - 16);
            const float room = (PH ? card_y1(a) - 46 : IP ? card_y1(a) - 70 : 960) - ay;
            const size_t most = (size_t)std::max(1.0f, room / (a.lh(14) + 2));
            for (size_t j = 0; j < ls.size() && j < most; j++)
                text_c(a, a.font, 14, cx, ay + j * (a.lh(14) + 2), SILK_DIM, ls[j]);
        }
    }
    if (chips && (!TI || vpg == pages - 1))
        voice_brass_chips(a, ks, fam, TI ? 164 : ky + KS / 2 + 14 + 2 * (a.lh(14) + 2) + (PH ? 4 : 10), X0, X1);
    back_button(any_own);
}

}  // namespace nui
