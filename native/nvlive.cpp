// nvlive.cpp -- the native live engine: a MIDI keyboard in, audio out, no
// Python at runtime.
//
//     nvlive EXPORT.nvx [--program=N [--drums]] [--port=NAME | --midi=/dev/snd/midiCxDy] [--device=default] [--latency-ms=10]
//                       [--cpu | --gpu[=cl|c]] [--no-pipeline] [--slots=N]
//                       [--drum-set=P | --no-drums] [--split=N [--split-channel=C] [--split-transpose=T]]
//                       [--no-register] [--pedal-key=N] [--press-db=DB] [--gpu[=cl|c]] [--gpu-min=N]
//                       [--no-rt] [--rt-prio=N] [--reg-sync] [--no-governor] [--dry] [--no-panel]
//                       [--tuner=NAME [--a=HZ | --c=HZ]] [--eastern=SPEC] [--eastern-at=S:SPEC] [--stops=WORD] [--stops-at=S:WORD] [--keyboards=C,C,...]
//                       [--file-export=PATH]   (the Files card's best-quality renders: native_export.py's file export)
//     nvlive EXPORT.nvx --test IN.mid OUT.wav [--program=N] [--seconds=S] [--no-register] [--pedal-key=N]
//                       [--rt] [--reg-async] [--async] [--busy=N] [--govern] [--paced] [--build-async] [--tuner-at=S:NAME] [--preset-at=S:NAME] [--metronome=BPM[:RING]]
//
// EXPORT.nvx is examples/native_export.py --live's. At start the part's
// templates are built (live.Patch.warm: every key 21-108 at each velocity
// bucket, natively), then live's callback runs block by block, 128 samples
// at 48 kHz: the block's MIDI applied at its start, the sweep, the reap,
// the render (native/slab.cpp: bit for bit live.Live's on the CPU), out to
// ALSA. MIDI is read raw from the keyboard's device file; ALSA's PCM is
// loaded at run time (libasound.so.2), so nothing needs its headers.
//
// --test: no devices. IN.mid's notes and controllers (native/midi.cpp, in
// message order) each applied at the start of the block its time falls in,
// each block's output (live's callback: the render, the room, the limiter)
// written to OUT.wav as float32 -- what examples/nvlive_check.py compares
// with live.Live fed the same events.
//
// THE REGISTER (the free strings answering, live's _reg_*) when the export
// has the program's (its LREG section), unless --no-register. Playing, its
// jobs are answered on a thread of their own, off the audio thread, and
// placed when ready -- as live's worker process does (--reg-sync: answered
// as they are sent, in the block); --test answers them in step, as the
// checks do, so its output is the same every run.
//
// REAL-TIME when playing (live's rtsched, its default): the audio thread
// SCHED_RR 18, directly or through rtkit, guarded against a runaway block
// (--no-rt or TUNING_RT=0: not). On Ctrl-C it reports its blocks over
// budget and ALSA's underruns.
//
// THE DAMPERS IN BETWEEN (live._damp_block): a pedal value in damper.py's
// band takes a pedalled key down by its level, through synth_voice_damp.
// THE ROUTES (live.Route): the session's, from the export, ahead of the
// part (slab.cpp's Router) -- and --pedal-key=N, MIDI key N as the sustain
// pedal, pushed into to lower the dampers: held, CC64 127; channel
// aftertouch while it is held, 127 - pressure; up, 0.
//
// THE GPU, by default (live's --gpu; --cpu: none): live.GpuRenderer's
// block -- its setup on the CPU (voice_block, from the export's LGPU
// builds), the samples on OpenCL (native/gpu.cpp, gpukernel.cl) -- for a
// block with 100 busy slots or more (--gpu-min; live's GPU_MIN is 1000, set
// for Python's costs). PIPELINED on OpenCL (live's TUNING_GPU_PIPELINE;
// --no-pipeline: not): every block a block late, the CPU's setup of the
// next while the GPU renders this one. --gpu=c runs the samples through the
// C reference (voice_samples) instead, to check the setup without a GPU.
//
// THE SLAB: --slots (65536, live's capacity: a vibraslap's strike is 16524
// rows).
//
// PRESSURE (channel aftertouch): the notes on its channel lifted by the
// export's press_db (tonelib.PRESS_DB; --press-db=DB for Ben's session's) at
// full, as live's Slab.press does a piano (no tilt: effort_tilt 0).
//
// THE GOVERNOR when playing (live's; --no-governor: none): when blocks run
// over 95% of their time (the second smallest of the last four), the
// highest tenth of what sounds is faded out over 5 ms; --test takes
// --govern to time it, its output then the machine's.
//
// THE WHEELS: the pitch wheel over GM's 2 semitones (live._repitch); the mod
// wheel on a honky-tonk picks its detune, and on the other pianos does
// nothing, as live's (a hammered string takes no vibrato).
//
// AFTER THE RENDER, as live's callback: the room's late tail on the send
// (the export's room, live's convolver; --dry: none) and the soft limiter.
// The export takes the session's room, master level, headroom, pressure,
// knee and wheel range, as live starts.
//
// THE RPNs as live reads them: the bend range, fine and coarse tuning (the
// notes sounding moved), the mod range; CC121; sostenuto (CC66).
//
// ALL SOUND OFF, ALL NOTES OFF and the channel modes (CC120, 123, 124-127):
// MONO (126) one voice a channel, handed over to each new key and back to
// the last one held, POLY (127) as many as are played.
//
// PORTAMENTO (CC5, 65, 84) is ignored, as live ignores it on a piano: a
// glide is a voice's mechanism (live._glide), and no piano class has one.
//
// THE PANEL (native/panel.h), playing on a terminal (--no-panel: none, and
// Ctrl-C to stop): live's for this piano -- the globals, the controls and
// routes (added and taken away here, kept beside the export in
// EXPORT.nvx.routes and read back next time), the output's meters, panic.
// The audio runs on its own thread; the panel's changes are done between
// two blocks.

#include <poll.h>
#include "nvz.h"
#include "selfexe.h"
#ifdef __APPLE__
#include <TargetConditionals.h>
#endif
#include "hostlive.h"
#include "rtjoin.h"
#include "host.h"
#ifdef NV_NATIVE_UI
extern "C" int nui_run(nv_host *h, const char *fonts_dir, int windowed, int (*stopped)(void));   // (nui/nui.cpp)
static int nui_stopped(void) { return g_stop ? 1 : 0; }    // (Ctrl-C, the engine's end: the window closes)
#endif
#include <spawn.h>
#include <sys/stat.h>
#include <sys/wait.h>
#include <dirent.h>

// --stall=EVERY:MS[:FROM:TO]'s last two: the music's seconds the stalls fall between, as frames
// (none given: to < 0, throughout)
static void stall_window(const std::string &st, double sr, long long *from, long long *to)
{
    *from = 0;
    *to = -1;
    const size_t c2 = st.find(':');
    const size_t c3 = c2 == std::string::npos ? c2 : st.find(':', c2 + 1);
    const size_t c4 = c3 == std::string::npos ? c3 : st.find(':', c3 + 1);
    if (c4 == std::string::npos)
        return;
    *from = (long long)(atof(st.c_str() + c3 + 1) * sr);
    *to = (long long)(atof(st.c_str() + c4 + 1) * sr);
}

// AN IN-PROCESS AS-HEARD RENDER's STOP (nv_live_render_stop, from the Files card's
// thread): looked at between blocks, the run ended -2 -- the live host's g_stop
// not touched; cleared as each such render begins
static std::atomic<bool> g_heard_stop{false};
extern "C" void nv_live_render_stop(void) { g_heard_stop = true; }
// (the app's audio route changed -- iOS's observer: the output's workgroup read again)
extern "C" void nv_live_route_changed(void)
{
#ifdef __APPLE__
    macio::route_changed();
#endif
}

// HOSTED (--app-hosted, with --device=host: the Audio Unit's, nv_live_hosted_start below): the
// app's whole loop -- its audio thread and queue, rubato, THIS DEVICE's settings, the session's
// saver, the Files card -- with no window of its own (the unit draws the interface in the host's
// view, au/Panel.mm) and no MIDI input of its own (the host gives the notes: nv_host_midi). The
// host's render call reads the queue as a device's callback would.
static std::atomic<nv_host *> g_hosted{nullptr};    // (the hosted loop's host, once it plays)
static bool arg_hosted(int argc, char **argv)
{
    for (int i = 1; i < argc; i++)
        if (!strcmp(argv[i], "--app-hosted"))
            return true;
    return false;
}

int nv_host::run(int argc, char **argv)
{
    int rc = open(argc, argv);
    if (rc != -1)
        return rc;
    // --fixed-touch=0|1 (live's part.fixed_touch on the first part)
    {
        std::string ft = opt(argc, argv, "fixed-touch", "");
        if (!ft.empty())
            part_touch(0, atoi(ft.c_str()) ? 1 : 0);
    }
    // --stops=WORD (live.set_stops on the first part): its organ's registration, bit i rank i
    {
        std::string sw = opt(argc, argv, "stops", "");
        if (!sw.empty()) {
            int pi;
            {
                std::lock_guard<std::mutex> lk(parts_mu);
                pi = pats.empty() ? -1 : pats[0].pi;
            }
            long long w = strtoll(sw.c_str(), nullptr, 0);
            if (pi >= 0)
                post([this, pi, w](long long) { nv_part_post_stops(part, pi, w); });
        }
    }
    // --rotary=room|mics[:DEG] (live.set_rotary on the first part): its rotary
    // heard -- the cabinet in the room, or two mics DEG apart (none: the default)
    {
        std::string ro = opt(argc, argv, "rotary", "");
        if (!ro.empty()) {
            const size_t c = ro.find(':');
            const std::string m = ro.substr(0, c);
            part_rotary(0, m == "mics" ? 1 : m == "room" ? 0 : -1,
                        c == std::string::npos ? -1.0 : atof(ro.c_str() + c + 1) * M_PI / 180.0);
        }
    }
    // --metronome=BPM[:RING] (live's): its part built now, before the first
    // block -- so it strikes from beat one there, as live's set before its first callback
    {
        std::string mt = opt(argc, argv, "metronome", "");
        if (!mt.empty() && atof(mt.c_str()) > 0.0) {
            size_t c = mt.find(':');
            gval[10] = atof(mt.c_str());
            gval[11] = c == std::string::npos ? 0.0 : (double)atoi(mt.c_str() + c + 1);
            PartSpec sp;
            sp.drums = true;
            sp.channel = 9;
            sp.metro = true;
            part_added(sp, build(0, true, 0));
            fprintf(stderr, "nvlive: the metronome at %g bpm, the bell every %g\n", gval[10], gval[11]);
        }
    }
    // --programs (--test): the file's program changes followed, as live's
    // builder in step (examples/patchsync.py); else, as before, not
    follow = false;
    for (int i = 1; i < argc; i++)
        follow = follow || !strcmp(argv[i], "--programs");
    // --test: a file's events, block by block, to the dry blocks
    for (int i = 1; i + 2 < argc; i++)
        if (!strcmp(argv[i], "--test")) {
            FILE *mf = fopen(argv[i + 1], "rb");
            if (!mf) {
                fprintf(stderr, "nvlive: cannot read %s\n", argv[i + 1]);
                return 1;
            }
            std::vector<uint8_t> bytes;
            for (int c; (c = fgetc(mf)) != EOF;)
                bytes.push_back((uint8_t)c);
            fclose(mf);
            int err = 0;
            void *m = nv_midi_read(bytes.data(), (long long)bytes.size(), &err);
            if (!m) {
                fprintf(stderr, "nvlive: the reader refused %s (%d)\n", argv[i + 1], err);
                return 2;
            }
            if (nv_midi_banked(m) && !follow) {     // (followed, its banks are live's: bank select)
                fprintf(stderr, "nvlive: refused: %s selects a bank (only with --programs)\n", argv[i + 1]);
                return 2;
            }
            // ...ITS STAMPED CHANNELS (a muxed file's, mt32mux or the reader's
            // TUNING_PARTS): the onset rule kept there, as the file render keeps it
            nv_part_stamped(part, getenv("NV_NO_STAMPED") ? 0u : nv_midi_stamped(m, E.k[K_STAMP_S], E.k[K_STAMPED_SHARE]));
            // --file-octaves (with --programs): only the octaves the file's notes
            // use built, as the Files card's PLAY LIVE builds them (A5)
            for (int q = 1; q < argc; q++)
                if (!strcmp(argv[q], "--file-octaves")) {
                    bool merged = false;            // (the melodic part on every channel: one program for all)
                    for (const auto &pa : pats)
                        merged = merged || (!pa.gone && !pa.drums && pa.channel < 0);
                    file_octaves(m, merged);
                }
            // --late: a note with no template held for it and struck when built
            // (live's A5 on demand, here in step: a block late); --octaves=HEX
            // every patch built in those octaves only (bit n: keys 12n..12n+11),
            // to make such notes
            for (int q = 1; q < argc; q++) {
                if (!strcmp(argv[q], "--late"))
                    late_test = true;
                if (!strncmp(argv[q], "--octaves=", 10)) {
                    std::lock_guard<std::mutex> lk(oct_mu);
                    oct_on = true;
                    oct_rooms.clear();
                    oct_any.fill((unsigned)strtoul(argv[q] + 10, nullptr, 16));
                }
            }
            int ne = nv_midi_n_events(m);
            double secs = atof(opt(argc, argv, "seconds", "0").c_str());
            if (secs <= 0)
                secs = nv_midi_total(m) + 3.0;
            long long nb = (long long)(secs * SR) / BLK;
            // timing as played: --reg-async (the register off this thread; the
            // output then varies run to run) and --rt (this thread real-time)
            for (int q = 1; q < argc; q++) {
                if (!strcmp(argv[q], "--reg-async"))
                    nv_part_reg_async(part);
                if (!strcmp(argv[q], "--async")) {         // ...and the scanner's and valve's workers, as played
                    nv_part_scan_async(part);
                    nv_part_amp_async(part);
                    nv_part_rt_prepare(part, BLK);
                }
                if (!strncmp(argv[q], "--busy=", 7))      // the busy-worker test (slab.cpp's rt_lock)
                    nv_part_busy_test(part, atoi(argv[q] + 7));
                if (!strcmp(argv[q], "--rt")) {
                    rub_rt_prio = rt::PRIO;         // (...and --rubato's render thread, as the live loop's)
                    std::string why = rt::promote(rt::PRIO);
                    fprintf(stderr, "nvlive: %s\n", why.empty() ? "real-time, SCHED_RR 18" : ("not real-time: " + why).c_str());
                }
            }
            bool tgov = false;
            for (int q = 1; q < argc; q++)
                tgov = tgov || !strcmp(argv[q], "--govern");
            govern = tgov;
            // --paced: each block started at its time as played (a block's
            // length after the one before), not as soon as the last ends --
            // the machine idling between them, as it does under a keyboard
            bool paced = false;
            for (int q = 1; q < argc; q++)
                paced = paced || !strcmp(argv[q], "--paced");
            // --build-async (with --programs): the programs built on the
            // builder thread, as played -- swapped in when ready, the blocks
            // going on meanwhile (best --paced; the output then varies run to run)
            bool basync = false;
            for (int q = 1; q < argc; q++)
                basync = basync || !strcmp(argv[q], "--build-async");
            if (basync)
                start();
            if (session_on) {                   // (--session=PATH named: taken, and written at the end)
                globals_init();
                session_apply();
            }
            std::string trec = opt(argc, argv, "record", "");      // (--record: written at the end)
            recording = !trec.empty();
            const auto tstart = std::chrono::steady_clock::now();
            asks = follow;
            std::vector<float> out;
            std::vector<float> buf(2 * BLK);
            std::vector<double> ms, msr, mss, msg;      // each block's events, step and render, ms; its render;
                                                        // a GPU block's setup and samples
            std::vector<double> mstep, mcpu;            // the step (events, register, dampers); a CPU block's render
            std::vector<double> bset, bsam;             // (each block's GPU setup and wait for its samples, 0 on the CPU: NV_BLOCK_TIMES)
            int e = 0;
            // ONE BLOCK: its events and switches, then its render -- the plain
            // loop's below, or with --rubato the render thread's
            auto one_block = [&](long long b, float *bufp) {
                auto t0 = std::chrono::steady_clock::now();
                long long n0 = b * BLK;
                g_msgr_blk = b;                         // (--messenger-log's block)
                const std::string *room_want = nullptr;     // (two in a block: the last, as live's queue)
                const double *room_want_tl = nullptr;
                for (const auto &ra : room_at)
                    if (ra.first == b)
                        room_want = &ra.second;
                // ...or a sequencer's GS reverb, heard in the block before
                // (gs_reverb): switched here, in step, as live's check does
                std::string gs_room;
                double gs_tl[3];
                if (!room_want && gs_want) {
                    gs_room = gs_want_room;
                    for (int q = 0; q < 3; q++)
                        gs_tl[q] = gs_want_tl[q];
                    room_want = &gs_room;
                    room_want_tl = gs_want_tl_on ? gs_tl : nullptr;
                    gs_want = false;
                } else if (room_want) {         // (a scripted room: the user's, over a sequencer's reverb)
                    user_room = *room_want;
                    gs_rev.clear();
                    gs_want = false;
                }
                {                                       // --preset-at=S:NAME: a preset loaded (presets.json beside the session)
                    std::string pa = opt(argc, argv, "preset-at", "");
                    size_t c = pa.find(':');
                    if (session_on && c != std::string::npos && (long long)(atof(pa.substr(0, c).c_str()) * SR) / BLK == b) {
                        sess::J d;
                        const sess::J *p = presets_read(d) ? d.get(pa.substr(c + 1)) : nullptr;
                        if (p && p->is(sess::J::OBJ)) {
                            apply_setup(*p, false);
                            fprintf(stderr, "nvlive: preset %s at block %lld\n", pa.substr(c + 1).c_str(), b);
                        }
                    }
                }
                {                                       // --pick-at=S:P[.V][@ROW][,...]: a part's tone picked (the first's unless @ROW), as the picker does (P.V a variation; 128+K a kit)
                    std::string pk = opt(argc, argv, "pick-at", "");
                    for (size_t a = 0; a < pk.size();) {
                        size_t z = pk.find(',', a);
                        std::string one = pk.substr(a, z == std::string::npos ? std::string::npos : z - a);
                        a = z == std::string::npos ? pk.size() : z + 1;
                        size_t c = one.find(':');
                        if (c == std::string::npos || (long long)(atof(one.substr(0, c).c_str()) * SR) / BLK != b)
                            continue;
                        std::string t = one.substr(c + 1);
                        size_t row = 0;
                        if (t.find('@') != std::string::npos) {
                            row = (size_t)atoi(t.c_str() + t.find('@') + 1);
                            t = t.substr(0, t.find('@'));
                        }
                        const size_t d = t.find('.');
                        int sp = atoi(t.c_str());
                        if (d != std::string::npos) {
                            const int v = atoi(t.c_str() + d + 1);
                            sp = -1;
                            for (size_t j = 0; j < E.vpv.size(); j++)
                                if (E.vpv[j][0] == atoi(t.c_str()) && (E.vpv[j][1] & 4095) == v)
                                    sp = 256 + (int)j;
                        }
                        if (sp >= 0)
                            pick_row(row, sp);
                        fprintf(stderr, "nvlive: pick %s (%d) on row %zu at block %lld\n", t.c_str(), sp, row, b);
                    }
                }
                {                                       // --tuner-at=S:NAME: a tuner switched to, in step
                    std::string ta = opt(argc, argv, "tuner-at", "");
                    size_t c = ta.find(':');
                    if (c != std::string::npos && (long long)(atof(ta.substr(0, c).c_str()) * SR) / BLK == b) {
                        int nb_ = 0;
                        tuner_switch(ta.substr(c + 1), [&](size_t i_, int p_, bool d_, int v_, void *c_) {
                            swap(i_, p_, d_, v_, c_);
                            nb_++;
                        });
                        fprintf(stderr, "nvlive: tuner %s at block %lld (%d patch(es))\n", ta.substr(c + 1).c_str(), b, nb_);
                    }
                }
                if (b == 0) {                           // --keyboards=C,C,...: the first part an organ console on those channels
                    std::string ka = opt(argc, argv, "keyboards", "");
                    if (!ka.empty()) {
                        std::vector<int> kc;
                        for (size_t a = 0; a < ka.size();) {
                            size_t z = ka.find(',', a);
                            kc.push_back(atoi(ka.substr(a, z == std::string::npos ? std::string::npos : z - a).c_str()));
                            a = z == std::string::npos ? ka.size() : z + 1;
                        }
                        int pi;
                        {
                            std::lock_guard<std::mutex> lk(parts_mu);
                            pi = pats.empty() ? -1 : pats[0].pi;
                        }
                        if (pi >= 0)
                            nv_part_patch_keyboards(part, pi, (int)kc.size(), kc.data());
                    }
                }
                {                                       // --stops-at=S:WORD[,S:WORD...]: the first part's organ registered, as its panel posts it
                    std::string sa = opt(argc, argv, "stops-at", "");
                    for (size_t a = 0; a < sa.size();) {
                        size_t z = sa.find(',', a);
                        std::string one = sa.substr(a, z == std::string::npos ? std::string::npos : z - a);
                        a = z == std::string::npos ? sa.size() : z + 1;
                        size_t c = one.find(':');
                        if (c == std::string::npos || (long long)(atof(one.substr(0, c).c_str()) * SR) / BLK != b)
                            continue;
                        int pi;
                        {
                            std::lock_guard<std::mutex> lk(parts_mu);
                            pi = pats.empty() ? -1 : pats[0].pi;
                        }
                        if (pi >= 0)
                            nv_part_post_stops(part, pi, strtoll(one.substr(c + 1).c_str(), nullptr, 0));
                    }
                }
                {                                       // --eastern-at=S:SPEC: the Eastern tuning switched to, in step ("off": none)
                    std::string ea = opt(argc, argv, "eastern-at", "");
                    size_t c = ea.find(':');
                    if (c != std::string::npos && (long long)(atof(ea.substr(0, c).c_str()) * SR) / BLK == b) {
                        std::string sp = ea.substr(c + 1);
                        int nb_ = 0;
                        east_switch(sp == "off" ? std::string() : sp, [&](size_t i_, int p_, bool d_, int v_, void *c_) {
                            swap(i_, p_, d_, v_, c_);
                            nb_++;
                        });
                        fprintf(stderr, "nvlive: eastern %s at block %lld (%d patch(es))\n", sp.c_str(), b, nb_);
                    }
                }
                if (room_want) {
                    void *room_new = nullptr;
                    if (room_switch(*room_want, room_want_tl, &room_new, [&](size_t i_, int p_, bool d_, int v_, void *c_) {
                            swap(i_, p_, d_, v_, c_);
                        })) {
                        step_room = room_new;
                        step_room_go = true;
                        fprintf(stderr, "nvlive: room %s at block %lld\n", room_want->c_str(), b);
                    } else {
                        fprintf(stderr, "nvlive: room %s: not this export's, or the room already\n", room_want->c_str());
                    }
                }
                // the block's events, to the queue the keyboard's go to
                {
                    while (e < ne) {
                        int iv[4];
                        double et;
                        nv_midi_event(m, e, iv, &et);
                        if ((long long)(et * SR) / BLK > b)
                            break;                      // a later block's
                        Midi ev{iv[0], iv[1], iv[2], iv[3], {}};
                        ev.v = nv_midi_event_x(m, e);       // (MIDI 2.0's: a Note On's Pitch 7.9, a per-note value)
                        bool keep = true;
                        if (iv[0] == 6) {               // an exclusive: its bytes
                            std::vector<uint8_t> xb(65536);
                            int xn = nv_midi_sysex(m, iv[2], xb.data(), (int)xb.size());
                            keep = xn > 0 && xn <= (int)xb.size();
                            if (keep)
                                ev.x.assign(xb.begin(), xb.begin() + xn);
                        }
                        if (keep)
                            enqueue(std::move(ev));
                        e++;
                    }
                }
                render_block(n0, bufp, !basync);
                msr.push_back(last_out_ms);
                mstep.push_back(last_step_ms);
                if (!nv_part_on_gpu(part))
                    mcpu.push_back(msr.back());
                if (nv_part_on_gpu(part)) {
                    double g2[2];
                    nv_part_gpu_ms(part, g2);
                    mss.push_back(g2[0]);
                    msg.push_back(g2[1]);
                    bset.push_back(g2[0]);
                    bsam.push_back(g2[1]);
                } else {
                    bset.push_back(0.0);
                    bsam.push_back(0.0);
                }
                ms.push_back(std::chrono::duration<double, std::milli>(std::chrono::steady_clock::now() - t0).count());
            };
            // --rubato=FRAMES[:WAIT] (best --paced): an app's callback of FRAMES
            // pulling through nv_host_pull with rubato on -- the blocks on the
            // render thread, the callback waiting WAIT of its length (0.75)
            // before it holds; --stall=EVERY:MS[:FROM:TO] sleeps the render
            // thread MS after every EVERY-th block (a late block, made to
            // order) -- between the music's seconds FROM and TO, if given: a
            // machine behind for a while, then not
            const std::string rubo = opt(argc, argv, "rubato", "");
            // --outs=N (a check's): SEPARATE OUTPUTS, part c in group c mod N; each group's sound
            // to OUT.wav.gK.raw (float32, interleaved) beside the mix
            const int outs_n = std::max(0, std::min(16, atoi(opt(argc, argv, "outs", "0").c_str())));
            std::vector<std::vector<float>> gout((size_t)outs_n);
            if (outs_n) {
                signed char of[256];
                for (int c = 0; c < 256; c++)
                    of[c] = (signed char)(c % outs_n);
                nv_part_outs(part, outs_n, of);
            }
            if (rubo.empty()) {
                for (long long b = 0; b < nb; b++) {
                    if (g_heard_stop) {         // (an in-process render stopped: nothing written)
                        nv_midi_free(m);
                        fprintf(stderr, "nvlive: --test: stopped at block %lld of %lld\n", b, nb);
                        return -2;
                    }
                    if (paced)
                        std::this_thread::sleep_until(tstart + std::chrono::nanoseconds((long long)((double)(b * BLK) * 1e9 / SR)));
                    one_block(b, buf.data());
                    out.insert(out.end(), buf.begin(), buf.end());
                    for (int g = 0; g < outs_n; g++) {
                        const float *gl = nv_part_out(part, g, 0), *gr = nv_part_out(part, g, 1);
                        for (long long k = 0; k < BLK; k++) {
                            gout[(size_t)g].push_back(gl[k]);
                            gout[(size_t)g].push_back(gr[k]);
                        }
                    }
                }
                for (int g = 0; g < outs_n; g++) {
                    const std::string gp = std::string(argv[i + 2]) + ".g" + std::to_string(g) + ".raw";
                    if (FILE *gf = fopen(gp.c_str(), "wb")) {
                        fwrite(gout[(size_t)g].data(), 4, gout[(size_t)g].size(), gf);
                        fclose(gf);
                    }
                }
            } else {
                const int cbf = std::max(1, atoi(rubo.c_str()));
                const size_t c = rubo.find(':');
                const double wait = c == std::string::npos ? 0.75 : atof(rubo.c_str() + c + 1);
                const std::string st = opt(argc, argv, "stall", "");
                if (!st.empty()) {
                    rub_stall_every = atol(st.c_str());
                    const size_t c2 = st.find(':');
                    rub_stall_ms = c2 == std::string::npos ? 10.0 : atof(st.c_str() + c2 + 1);
                    stall_window(st, SR, &rub_stall_from, &rub_stall_to);
                }
                {                               // --rubato-piece=S: the most returned in one cut (0: all that is owed, as it was)
                    const std::string pc = opt(argc, argv, "rubato-piece", "");
                    if (!pc.empty())
                        nv_host_set_rubato_piece(this, atof(pc.c_str()));
                }
                rub_block = [&](long long n0_, float *bufp) {
                    const int e0 = e;
                    one_block(n0_ / BLK, bufp);
                    return e != e0;                 // (it took the file's events)
                };
                {
                    bool keep = false;
                    for (int q = 1; q < argc; q++)
                        keep = keep || !strcmp(argv[q], "--rubato-keep");
                    nv_host_set_rubato_return(this, !keep);
                    for (int q = 1; q < argc; q++)
                        rub_silent = rub_silent || !strcmp(argv[q], "--rubato-silent");
                }
                nv_host_set_rubato(this, 1, wait);
                std::vector<float> cl(cbf), cr(cbf);
                const long long total = nb * BLK;
                long long dev = 0;
                long holds_seen = 0, returns_seen = 0;
                long long ahead_max = 0;                // (the furthest made past what was handed out: what a key played then waits)
                for (long long k = 0; dev < total; k++) {
                    if (paced)
                        std::this_thread::sleep_until(tstart + std::chrono::nanoseconds((long long)((double)dev * 1e9 / SR)));
                    long long rs[8];
                    nv_host_rubato_stats(this, rs);     // (as the callback comes: a key played now is made after all this)
                    ahead_max = std::max(ahead_max, rs[3] - rs[4]);
                    nv_host_pull(this, cl.data(), cr.data(), cbf);
                    for (int q = 0; q < cbf; q++) {
                        out.push_back(cl[q]);
                        out.push_back(cr[q]);
                    }
                    nv_host_rubato_stats(this, rs);
                    ahead_max = std::max(ahead_max, rs[3] - rs[4]);
                    if (rs[0] > holds_seen) {
                        holds_seen = rs[0];
                        fprintf(stderr, "nvlive: rubato held at device frame %lld (owed %lld frames)\n", dev, rs[2]);
                    }
                    if (rs[5] > returns_seen) {
                        returns_seen = rs[5];
                        fprintf(stderr, "nvlive: rubato returned at device frame %lld (owed %lld frames)\n", dev, rs[2]);
                    }
                    dev += cbf;
                }
                nv_host_set_rubato(this, 0, wait);
                rub_block = nullptr;
                long long rs[8];
                nv_host_rubato_stats(this, rs);
                fprintf(stderr, "nvlive: rubato: callbacks of %d frames, waiting %.2f; %lld held, %lld frames borrowed, "
                        "%lld returned in %lld, %lld owed at the end; %lld frames rung on (the GPU's partials); %lld rendered, %lld handed out; "
                        "at most %lld ahead\n",
                        cbf, wait, rs[0], rs[1], rs[6], rs[5], rs[2], rs[7], rs[3], rs[4], ahead_max);
                if (hold_pc.load() > 0)        // (the render thread kept busy: cpu_hold_check.py reads it)
                    fprintf(stderr, "nvlive: the render thread kept busy %.2f s at %d%%\n", hold_ns.load() / 1e9, hold_pc.load());
                out.resize(2 * (size_t)total);
            }
            // every block's time, its render's, and on the GPU its setup's and
            // its wait for the samples, one line a block, for a comparison of
            // the worst (NV_BLOCK_TIMES=FILE; examples/blocktimes.py)
            if (const char *tf = getenv("NV_BLOCK_TIMES")) {
                if (FILE *f = fopen(tf, "w")) {
                    for (size_t i = 0; i < ms.size(); i++)
                        fprintf(f, "%.4f %.4f %.4f %.4f\n", ms[i], i < msr.size() ? msr[i] : 0.0, i < bset.size() ? bset[i] : 0.0,
                                i < bsam.size() ? bsam[i] : 0.0);
                    fclose(f);
                }
            }
            // the blocks' times against the block's own length
            if (!ms.empty()) {
                std::vector<double> o = ms;
                std::sort(o.begin(), o.end());
                double sum = 0.0, budget = 1000.0 * BLK / SR;
                long over = 0;
                for (double x : o) {
                    sum += x;
                    over += x > budget;
                }
                fprintf(stderr, "nvlive: blocks %.3f ms mean, %.3f p99, %.3f worst; %ld of %zu over %.2f ms\n",
                        sum / o.size(), o[o.size() * 99 / 100], o.back(), over, o.size(), budget);
                // ...the render's share, and a GPU block's two halves
                auto stat = [&](const char *what, std::vector<double> v) {
                    if (v.empty())
                        return;
                    std::sort(v.begin(), v.end());
                    double t = 0.0;
                    for (double x : v)
                        t += x;
                    fprintf(stderr, "nvlive:   %s %.3f ms mean, %.3f p99, %.3f worst (%zu blocks)\n", what,
                            t / v.size(), v[v.size() * 99 / 100], v.back(), v.size());
                };
                stat("render", msr);
                stat("step", mstep);
                stat("CPU render", mcpu);
                stat("GPU setup", mss);
                stat("GPU samples", msg);
                if (tgov)
                    fprintf(stderr, "nvlive:   the governor shed %ld partials\n", nv_part_partials_shed(part));
            }
            {                                   // the hand-offs' counts (busy: what the busy-worker test made)
                long bs[19];
                nv_part_busy_stats(part, bs);
                fprintf(stderr, "nvlive: hand-offs tried/missed: scanner %ld/%ld, its positions %ld/%ld, valve "
                        "answers %ld/%ld, valve jobs %ld/%ld, register jobs %ld/%ld, register answers %ld/%ld\n",
                        bs[0], bs[6], bs[1], bs[7], bs[2], bs[8], bs[3], bs[9], bs[4], bs[10], bs[5], bs[11]);
                fprintf(stderr, "nvlive: jobs made/sent: scanner %ld/%ld, valve %ld/%ld, register %ld/%ld; "
                        "scanner presses ready %ld\n", bs[12], bs[15], bs[13], bs[16], bs[14], bs[17], bs[18]);
            }
            nv_midi_free(m);
            if (session_on) {
                std::vector<std::array<int, 7>> rs(E.routes.begin(), E.routes.end());
                scene_inline = true;            // (the blocks are done: the scene read here)
                session_save(rs);
            }
            if (basync) {
                g_stop = true;
                bcv.notify_all();
                builder.join();
            }
            if (recording)
                if (FILE *rf = fopen(trec.c_str(), "w")) {
                    for (auto &l : recq)
                        fprintf(rf, "%s\n", l.c_str());
                    fclose(rf);
                }
            if (follow)
                fprintf(stderr, "nvlive: %ld program change(s) followed\n", step_swaps);
            {                                   // (the patch cache: what was let go and freed, what a part still reaches)
                int nc;
                {
                    std::lock_guard<std::mutex> lk(cmu);
                    nc = (int)caches.size();
                    if (getenv("NV_PATCH_SIZES")) {         // (each patch's bytes: examples/mem_measure.py)
                        double tot = 0;
                        for (const auto &kv : caches) {
                            const double mb = nv_tcache_bytes(kv.second) / 1048576.0;
                            long nt = 0;
                            long long rows = 0;
                            nv_tcache_shape(kv.second, &nt, &rows);
                            tot += mb;
                            fprintf(stderr, "nvlive: patch %d (%s%d var %d): %.1f MB, %ld templates, %lld rows\n", kv.first,
                                    kv.first & 128 ? "drums " : "program ", kv.first & 127, kv.first >> 8, mb, nt, rows);
                        }
                        fprintf(stderr, "nvlive: patches %.1f MB in all\n", tot);
                    }
                }
                fprintf(stderr, "nvlive: patches: %d kept, %d freed, %d let go and still reached\n", nc,
                        cache_freed + nv_part_cache_reap(part), nv_part_cache_retiring(part));
                fprintf(stderr, "nvlive: %ld note(s) asked of a template not built\n", nv_part_misses(part));
                {
                    long lc[4];
                    nv_part_late_counts(part, lc);
                    if (nv_part_culled(part))      // (SILENT PARTIALS: a synth note's slots of no weight freed at its stamp)
                        fprintf(stderr, "nvlive: %ld silent partials dropped\n", nv_part_culled(part));
                    fprintf(stderr, "nvlive: %ld note(s) struck late, %ld on a stand-in, %ld still held, %ld never sounded\n",
                            lc[0], lc[1], lc[2], lc[3]);
                }
            }
            FILE *wf = fopen(argv[i + 2], "wb");
            if (!wf)
                return 1;
            uint32_t data = (uint32_t)(out.size() * 4);
            auto u32 = [&](uint32_t v) { fwrite(&v, 4, 1, wf); };
            auto u16 = [&](uint16_t v) { fwrite(&v, 2, 1, wf); };
            fwrite("RIFF", 1, 4, wf); u32(36 + data); fwrite("WAVE", 1, 4, wf);
            fwrite("fmt ", 1, 4, wf); u32(16); u16(3); u16(2); u32((uint32_t)SR); u32((uint32_t)SR * 8); u16(8);
            u16(32);
            fwrite("data", 1, 4, wf); u32(data);
            fwrite(out.data(), 4, out.size(), wf);
            fclose(wf);
            fprintf(stderr, "nvlive: %lld blocks -> %s\n", nb, argv[i + 2]);
            nv_part_stop_workers(part);         // (none left running into the exit)
            return 0;
        }
    // LIVE: the keyboard in, ALSA out
    // THE KEYBOARD (live.pick_port): --midi=/dev/snd/midiCxDy, else the raw
    // MIDI device whose name (/proc/asound/cardC/midiD's first line, as ALSA
    // names it) holds --port=NAME, any case -- else the first that is not a
    // loopback; a --port that matches nothing says so
    dev = opt(argc, argv, "midi", "");
    std::string port_name;
    cli_port = !dev.empty() || !opt(argc, argv, "port", "").empty();
    if (dev.empty()) {
        const std::vector<std::pair<std::string, std::string>> ds = midi_devices();
        auto lower = [](std::string x) {
            for (char &ch : x)
                ch = (char)tolower((unsigned char)ch);
            return x;
        };
        const std::string want = lower(opt(argc, argv, "port", ""));
        for (const auto &d : ds)
            if (!want.empty() && lower(d.second).find(want) != std::string::npos) {
                dev = d.first;
                port_name = d.second;
                break;
            }
        if (dev.empty()) {
            for (const auto &d : ds)
                if (lower(d.second).find("midi through") == std::string::npos) {
                    dev = d.first;
                    port_name = d.second;
                    break;
                }
            if (dev.empty() && !ds.empty()) {
                dev = ds[0].first;
                port_name = ds[0].second;
            }
            if (!want.empty()) {
                std::string all;
                for (const auto &d : ds)
                    all += (all.empty() ? "" : ", ") + d.second;
                fprintf(stderr, "nvlive: no MIDI input matches '%s'; using %s (inputs: %s)\n",
                        opt(argc, argv, "port", "").c_str(), port_name.empty() ? "none" : port_name.c_str(), all.c_str());
            }
        }
    }
    // (none: the panel's I opens one once it is plugged in; no panel, nothing to play)
    // (--app: the native interface instead of the panel; its Setup card opens
    // an input once one is plugged in)
    bool no_panel = !isatty(1), with_ui = false;
    for (int i = 1; i < argc; i++) {
        no_panel = no_panel || !strcmp(argv[i], "--no-panel");
        with_ui = with_ui || !strcmp(argv[i], "--app") || !strcmp(argv[i], "--app-windowed") || !strcmp(argv[i], "--app-hosted");
    }
    if (arg_hosted(argc, argv))                 // (the host's notes alone: a keyboard opened here as well would play twice)
        dev.clear();
    if (dev.empty() || !midi_exists(dev)) {
        if (with_ui) {
            fprintf(stderr, "nvlive: no MIDI input yet -- the Setup card opens one\n");
            dev.clear();
        } else if (no_panel) {
            fprintf(stderr, "nvlive: no MIDI input (%s); --midi=/dev/snd/midiCxDy\n", dev.c_str());
            return 1;
        } else {
            fprintf(stderr, "nvlive: no MIDI input yet -- I on the panel opens one\n");
            dev.clear();
        }
    } else {
        ins.set({std::make_pair(dev, port_name.empty() ? dev : port_name)});
    }
    if (!A.load()) {
        fprintf(stderr, "nvlive: cannot load libasound.so.2\n");
        return 1;
    }
    pcmdev = opt(argc, argv, "device", "default");
#ifdef __APPLE__
    A.frames = (unsigned)BLK;                   // (CoreAudio's ring: at least two blocks)
#endif
    // (--latency-ms: the command line's, or the Setup card's AUDIO BUFFER kept in device.json;
    //  unasked, this build's 10 ms -- what the card calls AUTO)
    auto_lat_us = (unsigned)(1000 * atof(opt(argc, argv, "auto-latency-ms", "10").c_str()));
    lat = (unsigned)(1000 * atof(opt(argc, argv, "latency-ms", std::to_string(auto_lat_us / 1000.0).c_str()).c_str()));
    r = A.open(&A.pcm, pcmdev.c_str(), 0 /* playback */, 0);
    if (r >= 0)
        r = A.set_params(A.pcm, 14 /* FLOAT_LE */, 3 /* RW_INTERLEAVED */, 2, (unsigned)SR, 1, lat);
    if (r < 0) {
        fprintf(stderr, "nvlive: ALSA %s: %s\n", pcmdev.c_str(), A.strerror(r));
        return 1;
    }
    {
        // THE OUTPUT's OWN WORD (Android's): the device's buffer set in bursts where asked
        // (--device-bursts, the card's DEVICE BUFFER), and the queue as it really is -- its
        // least may be more than was asked (a callback's worth and a burst), and the rubato
        // wait below goes by it
        const int nb = atoi(opt(argc, argv, "device-bursts", "0").c_str());
        int fr = 0;
        if (nb > 0 && A.set_bursts(nb, &fr))
            device_frames_now = fr;
        unsigned eff = lat;
        buffer_live = A.set_fill(lat, &eff);
        lat_eff = buffer_live ? eff : lat;
        OutStats st;
        std::lock_guard<std::mutex> lk(out_mu);
        out_has = A.stats(st);
        out_stats = st;
        if (out_has && !device_frames_now.load())
            device_frames_now = st.device_frames;
    }
    signal(SIGINT, on_signal);
    signal(SIGTERM, on_signal);
    ins.opened = [this](const std::string &p, const std::string &n) { input_opened(p, n); };     // (a Messenger's input: its knobs read --
    ins.identity = [this](const std::string &p, const std::string &n, const std::vector<uint8_t> &x) { input_identity(p, n, x); };  //  by its name, or its answer)
    {
        // A COLD START (--cold-start=BLOCKS; the Apple apps pass 1, as the retired SwiftUI app
        // set): a phrase after a second at rest heard a block later, the same for all its notes,
        // and the waiting block keeps the core busy so it is up to speed for the first note (a
        // slowed core after a rest: the underrun Ben heard on the iPad)
        const int cb = atoi(opt(argc, argv, "cold-start", "0").c_str());
        if (cb > 0) {
            nv_host_set_cold_start(this, cb, 1.0, 0.6);
            fprintf(stderr, "nvlive: cold start: a phrase after 1 s at rest %d block%s later, the core warmed meanwhile\n",
                    cold_blocks, cold_blocks == 1 ? "" : "s");
        }
    }
    reader = std::thread(midi_reader_ins, &ins, [this](Midi &&m) { input(std::move(m)); });
    // the register's jobs on their own thread, off the audio one (--reg-sync: in step)
    rsync = false; nort = getenv("TUNING_RT") && !strcmp(getenv("TUNING_RT"), "0"); nopanel = !isatty(1);
    for (int i = 1; i < argc; i++) {
        rsync = rsync || !strcmp(argv[i], "--reg-sync");
        nort = nort || !strcmp(argv[i], "--no-rt");
        nopanel = nopanel || !strcmp(argv[i], "--no-panel") || !strcmp(argv[i], "--ui") || !strncmp(argv[i], "--ui=", 5)
                  || !strcmp(argv[i], "--app") || !strcmp(argv[i], "--app-windowed") || !strcmp(argv[i], "--app-hosted");
    }
    fprintf(stderr, "nvlive: playing (MIDI %s, audio %s, %u us); %s\n", dev.c_str(), pcmdev.c_str(), lat,
            nopanel ? "Ctrl-C to stop" : "the panel (q to stop)");
    start();                                      // the workers and the builder
    // MIDI 2.0 (live --midi2, --midi2-pitch, --midi2-play, --ump, --ump-from):
    // the bridge; a Clip File or raw UMP stream played in on a thread of its
    // own, each packet at its time; a MIDI 2.0 port in the ALSA sequencer,
    // read on another -- each decoded to the engine's events and queued as
    // the keyboard's are, past the routes and the bridge (live.on_ump)
    std::thread m2play, umpthr;
    nv::ump::AlsaUmp uc;
    {
        bool want_bridge = false, want_ump = false;
        for (int i = 1; i < argc; i++) {
            want_bridge = want_bridge || !strcmp(argv[i], "--midi2");
            want_ump = want_ump || !strcmp(argv[i], "--ump");
        }
        const std::string spec = opt(argc, argv, "midi2-pitch", "");
        if (want_bridge || !spec.empty()) {
            if (!spec.empty() && !m2b.pt.parse(spec)) {
                fprintf(stderr, "nvlive: --midi2-pitch: 'just:<tonic>' (just:C, just:Eb, ...) or 'et'\n");
                return 1;
            }
            m2b.on = true;
            midi2_label = "MIDI 2.0 (bridged" + (spec.empty() ? std::string() : ", " + spec) + ")";
            fprintf(stderr, "nvlive: %s\n", midi2_label.c_str());
        }
        auto queue_ump = [this](const std::vector<uint32_t> &pk, std::map<int, std::vector<uint8_t>> &sxb) {
            std::vector<nv::ump::Ev> evs;
            nv::ump::decode(pk.data(), sxb, evs, &m2b.ignored);
            for (auto &e : evs) {
                Midi m{e.type, e.ch, e.a, e.b, e.x};
                m.v = e.v;
                m.ump = true;
                enqueue(std::move(m));
            }
        };
        const std::string playf = opt(argc, argv, "midi2-play", "");
        if (!playf.empty()) {
            std::vector<uint8_t> fb;
            if (FILE *f = fopen(playf.c_str(), "rb")) {
                uint8_t chunk[65536];
                size_t n;
                while ((n = fread(chunk, 1, sizeof chunk, f)) > 0)
                    fb.insert(fb.end(), chunk, chunk + n);
                fclose(f);
            }
            std::vector<std::pair<double, std::vector<uint32_t>>> tl;
            if (!nv::ump::read_timeline(fb, tl)) {
                fprintf(stderr, "nvlive: --midi2-play: %s is not a MIDI Clip File or raw UMP stream\n", playf.c_str());
                return 1;
            }
            m2play = std::thread([tl, playf, queue_ump]() {
                std::map<int, std::vector<uint8_t>> sxb;
                const auto t0 = std::chrono::steady_clock::now() + std::chrono::milliseconds(500);
                for (const auto &e : tl) {
                    const auto at = t0 + std::chrono::duration_cast<std::chrono::steady_clock::duration>(
                                             std::chrono::duration<double>(e.first));
                    while (!g_stop && std::chrono::steady_clock::now() < at)
                        std::this_thread::sleep_for(std::min<std::chrono::steady_clock::duration>(
                            at - std::chrono::steady_clock::now(), std::chrono::milliseconds(50)));
                    if (g_stop)
                        return;
                    queue_ump(e.second, sxb);
                }
                fprintf(stderr, "nvlive: %s: played %zu UMPs\n", playf.c_str(), tl.size());
            });
        }
        const std::string from = opt(argc, argv, "ump-from", "");
        if (want_ump || !from.empty()) {
            if (!uc.open("tuning") || (!from.empty() && !uc.connect_from(from))) {
                fprintf(stderr, "nvlive: --ump: %s\n", uc.err.c_str());
                return 1;
            }
            if (!from.empty()) {
                ins.set({});                    // (the keyboard comes through the kernel, not opened as well)
                midi2_label = "MIDI 2.0 (kernel bridge from " + from + ")";
            } else if (midi2_label.empty()) {
                midi2_label = "MIDI 2.0 port " + std::to_string(uc.client) + ":" + std::to_string(uc.port);
            }
            fprintf(stderr, "nvlive: ALSA MIDI 2.0 port %d:%d%s\n", uc.client, uc.port,
                    from.empty() ? "" : (", from " + from).c_str());
            umpthr = std::thread([this, &uc, queue_ump]() {
                std::map<int, std::vector<uint8_t>> sxb;
                std::vector<int> fds = uc.fds();
                std::vector<pollfd> pf;
                for (int fd : fds)
                    pf.push_back(pollfd{fd, POLLIN, 0});
                while (!g_stop) {
                    if (poll(pf.data(), pf.size(), 100) <= 0)
                        continue;
                    std::vector<std::vector<uint32_t>> got;
                    uc.read_pending(got);
                    for (auto &pk : got)
                        queue_ump(pk, sxb);
                }
            });
        }
    }
    std::thread recorder;
    std::string recf = opt(argc, argv, "record", "");
    if (!recf.empty()) {
        if (FILE *rf = fopen(recf.c_str(), "w")) {
            recording = true;
            recorder = std::thread([this, rf]() {
                while (true) {
                    bool last = g_stop;
                    std::vector<std::string> got;
                    {
                        std::lock_guard<std::mutex> lk(rec_mu);
                        got.swap(recq);
                    }
                    for (auto &l : got)
                        fprintf(rf, "%s\n", l.c_str());
                    fflush(rf);
                    if (last)
                        break;
                    std::this_thread::sleep_for(std::chrono::milliseconds(200));
                }
                fclose(rf);
            });
        } else {
            fprintf(stderr, "nvlive: cannot write %s\n", recf.c_str());
        }
    }
    // THE AUDIO THREAD: real-time (--no-rt, TUNING_RT=0: not), block by block
    audio = [&]() {
        if (!nort) {
            int prio = atoi(opt(argc, argv, "rt-prio", std::to_string(rt::PRIO).c_str()).c_str());
            rt::set_period((int)BLK, (double)SR);       // (macOS's time-constraint policy: a block's time)
            std::string why = rt::promote(prio);
            rt_on = why.empty();
            if (nopanel) {
                if (!why.empty())
                    fprintf(stderr, "nvlive: not real-time (%s)\n", why.c_str());
#ifdef __APPLE__
                else
                    fprintf(stderr, "nvlive: real-time, Mach time-constraint (%.2f ms a block)\n", rt::period_ms);
#else
                else
                    fprintf(stderr, "nvlive: real-time, SCHED_RR %d\n", prio);
#endif
            }
        }
        std::vector<float> buf(2 * BLK);
        long long n0 = 0;
        // RUBATO (Linux live): this thread is the device, FRAMES at a time
        // through the rubato callback (nv_host_pull: the blocks on the render
        // thread, held past a deadline -- the partials ringing on with
        // --gpu-span -- time bent and given back), written to ALSA, whose
        // blocking write is the clock; off, a block at a time as before.
        // ON BY DEFAULT (Ben, 2026-11-18): the Setup card's switch (rub_wish,
        // the session's "rubato") turns it on and off between callbacks --
        // on, the render thread starts at the block the plain loop reached;
        // off, the plain loop goes on from the render thread's next block (what
        // it had made ahead and not handed out, a few ms, skipped). --no-rubato
        // starts it off; --rubato=FRAMES sets its callback
        const std::string rubo = opt(argc, argv, "rubato", "");
        for (int q = 1; q < argc; q++)
            if (!strcmp(argv[q], "--no-rubato"))
                rub_wish = false;
        const int P = rubo.empty() ? 256 : std::max(16, atoi(rubo.c_str()));
        rub_rt_prio = nort ? -1 : atoi(opt(argc, argv, "rt-prio", std::to_string(rt::PRIO).c_str()).c_str());
        {                                           // (--stall=N:MS: late blocks made to order, as --test's)
            const std::string st = opt(argc, argv, "stall", "");
            if (!st.empty()) {
                rub_stall_every = atol(st.c_str());
                const size_t c2 = st.find(':');
                rub_stall_ms = c2 == std::string::npos ? 10.0 : atof(st.c_str() + c2 + 1);
                stall_window(st, SR, &rub_stall_from, &rub_stall_to);
            }
        }
        std::vector<float> l(P), r(P), out(2 * P);
        // ITS WAIT, as long as the device has queued: this loop's callback is
        // ours, its write blocking on a buffer of --latency-ms (ALSA's, or
        // macio's ring on macOS and iOS) -- full as each pull starts, so the
        // music may run that late before anything is heard late. Four fifths of
        // it (and never under the 0.75 of a callback the library's own callers
        // take): a block a little over 4 ms on an iPad held at 0.75 of 5.33,
        // once a second under a full organ, where the queue had 10 ms -- the
        // holds Ben heard, rubato off clean
        // (...the queue as it IS, where the output says: Android's is never under a callback's
        //  worth and a burst, 110 ms on a phone without the low-latency path, and the wait
        //  went by the 10 ms asked -- holding long before that queue was in any danger)
        double rub_wait = std::max(0.75, 0.8 * (double)lat_eff.load() * 1e-6 * SR / P);
        fprintf(stderr, "nvlive: rubato waits %.2f ms (the device's %.1f ms queued)\n", 1000.0 * rub_wait * P / SR,
                lat_eff.load() / 1000.0);
        bool rubbing = false;
        unsigned lat_asked = lat;
        long stat_tick = 0;
        const long long wg_told_at = (long long)(3.0 * SR);     // (the workgroup's members, said once)
        long long wg_frames = 0;
        while (!g_stop) {
            NV_RT_HELPER();                             // (this thread too: the output's audio workgroup, where there is one)
            if (wg_frames >= 0 && (wg_frames += P) >= wg_told_at) {
                wg_frames = -1;
                if (nv::rtj::g_wg.load())
                    fprintf(stderr, "nvlive: %d threads in the output's audio workgroup\n", nv::rtj::g_joined.load());
            }
            // THE CARD's AUDIO BUFFER AND DEVICE BUFFER, CHANGED (THIS DEVICE; this thread owns
            // the output): the queue's depth moved where the output can while it plays, the
            // rubato wait and the recovery's cushion with it
            {
                const unsigned lw = lat_want.exchange(0, std::memory_order_acq_rel);
                const int bw = bursts_want.exchange(-1, std::memory_order_acq_rel);
                // (...and where a callback has asked more than the queue's least allowed: the least raised)
                const bool fm = (stat_tick & 63) == 0 && A.floor_moved();
                if (lw || bw >= 0 || fm) {
                    int fr = 0;
                    if (bw >= 0 && A.set_bursts(bw, &fr))
                        device_frames_now = fr;
                    if (lw)
                        lat_asked = lw;
                    unsigned eff = lat_asked;
                    if (A.set_fill(lat_asked, &eff)) {
                        lat = eff;
                        lat_eff = eff;
                        rub_wait = std::max(0.75, 0.8 * (double)eff * 1e-6 * SR / P);
                        if (rubbing)
                            nv_host_set_rubato(this, 1, rub_wait);  // (on already: only its wait is taken)
                        fprintf(stderr, "nvlive: the audio buffer %.1f ms (asked %.1f); rubato waits %.2f ms\n", eff / 1000.0,
                                lat_asked / 1000.0, 1000.0 * rub_wait * P / SR);
                    }
                }
                if ((stat_tick++ & 63) == 0) {          // (the card's readout: a few times a second)
                    OutStats st;
                    const bool has = A.stats(st);
                    std::lock_guard<std::mutex> lk(out_mu);
                    out_has = has;
                    out_stats = st;
                }
            }
            // PANIC's RESET (hostlive.h): this thread makes or pulls the blocks and owns the
            // output -- the timelines and queues begun again (rubbing: at the pull below), the
            // output restarted with nothing queued, this thread's real-time given back where the
            // guard took it
            if (!rubbing && reset_time.exchange(false, std::memory_order_acq_rel))
                render_reset();
            if (reset_dev.exchange(false, std::memory_order_acq_rel)) {
                OutStats st;
                const bool has = A.stats(st);
                const int e = A.reset(A.pcm);
                const bool rtb = !nort && rt::repromote();
                if (rtb)
                    rt_on = true;
                if (has)
                    fprintf(stderr, "nvlive: PANIC: the output restarted%s: its queue's target was %.1f ms, the least left in the "
                            "last seconds %.1f ms, %ld dry callback(s), %ld device underrun(s), the device's buffer %d frames%s\n",
                            e < 0 ? " (it would not)" : "", 1000.0 * st.fill / st.rate, 1000.0 * st.low / st.rate, st.dry, st.xruns,
                            st.device_frames, rtb ? "; real-time given back" : "");
                else
                    fprintf(stderr, "nvlive: PANIC: the output restarted%s%s\n", e < 0 ? " (it would not)" : "",
                            rtb ? "; real-time given back" : "");
                if (e >= 0 && has) {                    // (what the device says of itself now: the card's readout)
                    OutStats s2;
                    if (A.stats(s2)) {
                        std::lock_guard<std::mutex> lk(out_mu);
                        out_stats = s2;
                        device_frames_now = s2.device_frames;
                    }
                }
            }
#if defined(__APPLE__) || defined(__ANDROID__)
            // THE TRACKS CHANGED (a unit came or went: nv_live_hosted_attach): the engine's separate
            // outputs and their queues set here, between two blocks -- the rubato's thread at rest
            // for it (begun again just below)
            if (og_req.exchange(false, std::memory_order_acq_rel)) {
                int gn;
                signed char of[256];
                {
                    std::lock_guard<std::mutex> lk(og_req_mu);
                    gn = og_req_n;
                    memcpy(of, og_req_of, sizeof(of));
                }
                if (rubbing) {
                    nv_host_set_rubato(this, 0, rub_wait);
                    n0 = play_n0;
                    rubbing = false;
                }
                outs_set(gn, of);
                A.groups(gn);
                fprintf(stderr, "nvlive: %s\n", gn ? "several tracks: an output and a queue for each" : "one track: the one queue");
            }
#define NV_MARK(next) A.host_mark(next)
#define NV_GROUPS (A.hg_n.load(std::memory_order_relaxed) > 0 && og_n > 0)
#define NV_PUT(mix, n, src, stride) (NV_GROUPS ? A.put_groups(src, stride, n) : A.writei(A.pcm, mix, n))
#else
#define NV_MARK(next) (void)0
#define NV_GROUPS false
#define NV_PUT(mix, n, src, stride) A.writei(A.pcm, mix, n)
#endif
            const bool want = rub_wish.load(std::memory_order_relaxed);
            if (want != rubbing) {
                if (want) {
                    play_n0 = n0;
                    pull_pos = -1;
                    nv_host_set_rubato(this, 1, rub_wait);
                    fprintf(stderr, "nvlive: rubato on, %d frames a callback (%.2f ms)\n", P, 1000.0 * P / SR);
                } else {
                    nv_host_set_rubato(this, 0, rub_wait);
                    n0 = play_n0;
                    fprintf(stderr, "nvlive: rubato off\n");
                }
                rubbing = want;
            }
            if (rubbing) {
                // (the guard watches this thread: its pull is bounded by its deadline)
                rt::busy_since = rt::now_ns();
                nv_host_pull(this, l.data(), r.data(), P);
                rt::busy_since = 0;
                for (int k = 0; k < P; k++) {
                    out[2 * k] = l[k];
                    out[2 * k + 1] = r[k];
                }
                long w = NV_PUT(out.data(), (unsigned long)P, og_pull.data(), (size_t)og_pull_n);
                if (w < 0) {
                    underruns += w == -32;
                    if (A.recover(A.pcm, (int)w, 1) >= 0)
                        NV_PUT(out.data(), (unsigned long)P, og_pull.data(), (size_t)og_pull_n);
                    std::lock_guard<std::mutex> lk(pmu);
                    snap.underruns = underruns;
                }
                NV_MARK(rub_base + rub_took.load(std::memory_order_relaxed));
                continue;
            }
            const long long tb = rt::now_ns();
            render_block(n0, buf.data());
            warm(tb, BLK, n0 + BLK);                    // (a cold phrase's waiting block)
            long w = NV_PUT(buf.data(), (unsigned long)BLK, og_blk.data(), (size_t)BLK);
            if (w < 0) {
                underruns += w == -32;                  // -EPIPE: the device ran dry
                // RECOVER AS PORTAUDIO DOES: the device prepared again, half
                // its buffer of silence ahead (a cushion, so one slow block in
                // a thick passage does not run it dry again, block after
                // block), and THIS block written after it rather than lost
                if (A.recover(A.pcm, (int)w, 1) >= 0) {
                    long half = std::max<long>(1, (long)((double)lat * 1e-6 * SR / 2.0 / BLK));
                    std::vector<float> zero(2 * BLK, 0.0f);
                    for (long q = 0; q < half && !NV_GROUPS; q++)     // (several tracks: no cushion -- each queue is its own)
                        A.writei(A.pcm, zero.data(), (unsigned long)BLK);
                    NV_PUT(buf.data(), (unsigned long)BLK, og_blk.data(), (size_t)BLK);
                }
                std::lock_guard<std::mutex> lk(pmu);
                snap.underruns = underruns;
            }
            n0 += BLK;
            NV_MARK(n0);
        }
        if (rubbing) {
            nv_host_set_rubato(this, 0, rub_wait);
            long long rs[8];
            nv_host_rubato_stats(this, rs);
            fprintf(stderr, "nvlive: rubato: %lld held, %lld frames borrowed, %lld returned in %lld; %lld frames rung on\n",
                    rs[0], rs[1], rs[6], rs[5], rs[7]);
        }
    };
    player = std::thread(audio);
    // THE NATIVE INTERFACE (--app, --app-windowed: nui/nui.cpp, drawn here on
    // the GPU, in this process -- no server, no browser)
    bool app_mode = false, app_windowed = false;
    for (int i = 1; i < argc; i++) {
        app_windowed = app_windowed || !strcmp(argv[i], "--app-windowed");
        app_mode = app_mode || !strcmp(argv[i], "--app") || !strcmp(argv[i], "--app-windowed") || !strcmp(argv[i], "--app-hosted");
    }
    const bool hosted = arg_hosted(argc, argv);
    // (the interface's Files card: its export and its renders' folder)
    auto start_ui = [&]() {
        if (!app_mode)
            return;
        // THE FILES CARD: the file export for best-quality renders
        // (--file-export=PATH; else the newest file-*.nvx beside this export)
        // and the folder renders go to (~/Music/renders)
        {
            std::string fx = opt(argc, argv, "file-export", "");
            if (fx.empty()) {
                const std::string ex = argv[1], edir = ex.rfind('/') == std::string::npos ? "." : ex.substr(0, ex.rfind('/'));
                time_t best = 0;
                if (DIR *dd = opendir(edir.c_str())) {
                    while (dirent *e = readdir(dd)) {
                        const std::string n = e->d_name;
                        if (n.rfind("file-", 0) != 0 || n.size() < 9 || n.compare(n.size() - 4, 4, ".nvx") != 0)
                            continue;
                        struct stat fs;
                        if (stat((edir + "/" + n).c_str(), &fs) == 0 && fs.st_mtime > best) {
                            best = fs.st_mtime;
                            fx = edir + "/" + n;
                        }
                    }
                    closedir(dd);
                }
            }
            const char *hm = getenv("HOME");
#if defined(__APPLE__) && TARGET_OS_IPHONE
            // (iOS: into Documents, where the Files app shows them -- the app's own Music is hidden)
            const std::string rd = std::string(hm ? hm : "/tmp") + "/Documents/Renders";
#else
            const std::string rd = std::string(hm ? hm : "/tmp") + "/Music/renders";
#endif
            nv_ui_files_config(fx.c_str(), rd.c_str());
            fprintf(stderr, "nvlive: files: renders to %s%s\n", rd.c_str(),
                    fx.empty() ? " (no file export: best quality off)" : ("; best quality from " + fx).c_str());
        }
    };
    if (nopanel) {
        globals_init();
        session_apply();
        if (app_mode)
            patches_init();                     // (the interface's library)
        start_ui();
        // (the routes in force, --pedal-key's own not among them)
        auto routes_now = [&]() {
            std::vector<std::array<int, 7>> rs;
            bool skipped = pks.empty();
            for (auto &a : E.routes) {
                if (!skipped && a == pedal_route) {
                    skipped = true;
                    continue;
                }
                rs.push_back(a);
            }
            return rs;
        };
        std::thread app_saver;
        if (app_mode) {
#if defined(NV_NATIVE_UI) || defined(NV_HOSTED_UI)
            // the session saved every 2 s beside the window, which runs on this thread to its close
            nv_ui_quit = []() { g_stop = true; };
            app_saver = std::thread([&]() {
                long last_over = 0, last_shed = 0;
                [[maybe_unused]] long long last_held = 0;
                [[maybe_unused]] long last_dry = 0, last_xruns = 0;
                for (int n = 0; !g_stop; n++) {
                    std::this_thread::sleep_for(std::chrono::milliseconds(100));
                    if (n % 20 == 19)
                        session_save(routes_now());
                    // (a start that finished: fifteen seconds in and nothing building -- THIS DEVICE's guard)
                    if (n >= 150 && dev_starts > 0 && !building())
                        device_started();
#if (defined(__APPLE__) && TARGET_OS_IPHONE) || defined(__ANDROID__)
                    // (iOS and Android end an app without its last words: the block counts every 10 s, as they move)
                    if (n % 100 == 99) {
                        const long sh = nv_part_partials_shed(part);
                        if (over != last_over || sh != last_shed)
                            fprintf(stderr, "nvlive: %ld blocks, %ld over %.2f ms (worst %.2f), %ld underruns, %ld partials shed\n",
                                    blocks, over, budget, worst, underruns, sh);
                        last_over = over;
                        last_shed = sh;
                        long long rs[8];                // (the time borrowed and returned, as it moves)
                        nv_host_rubato_stats(this, rs);
                        if (rs[0] != last_held)
                            fprintf(stderr, "nvlive: rubato: %lld hold(s), %.2f s borrowed, %.2f s returned in %lld cut(s), %.2f s owed now\n",
                                    rs[0], (double)rs[1] / SR, (double)rs[6] / SR, rs[5], (double)rs[2] / SR);
                        last_held = rs[0];
                        OutStats st;                    // (the output's own: Android's)
                        bool has;
                        {
                            std::lock_guard<std::mutex> lk(out_mu);
                            st = out_stats;
                            has = out_has;
                        }
                        if (has && (st.dry != last_dry || st.xruns != last_xruns))
                            fprintf(stderr, "nvlive: the output: ran dry %ld time(s), the device's own underruns %ld; the queue %.1f ms, "
                                    "least left %.1f ms; a callback at most %d frames\n", st.dry, st.xruns,
                                    st.rate ? 1000.0 * st.fill / st.rate : 0.0, st.rate && st.low >= 0 ? 1000.0 * st.low / st.rate : -1.0,
                                    st.callback_max);
                        last_dry = st.dry;
                        last_xruns = st.xruns;
                        // (...and the GPU's blocks since the last line: its setup -- the processor's packing --
                        //  and its sample pass, so a phone's log tells which half is slow. Read off the
                        //  render thread: a moment's tearing of four doubles, for a log line, is harmless)
                        if (gpu_acc[2] > 0.0) {
                            const double gn = gpu_acc[2];
                            fprintf(stderr, "nvlive: the GPU: %.0f blocks, its setup %.3f ms and samples %.3f ms a block on average, the worst block %.2f ms\n",
                                    gn, gpu_acc[0] / gn, gpu_acc[1] / gn, gpu_acc[3]);
                            gpu_acc[0] = gpu_acc[1] = gpu_acc[2] = gpu_acc[3] = 0.0;
                        }
                        // (...and the render thread kept busy since the last line, where it was: a phone's log
                        //  then tells whether THIS DEVICE's KEEP THE PROCESSOR BUSY is at work)
                        static long long last_hold = 0;
                        const long long hn = hold_ns.load();
                        if (hn != last_hold)
                            fprintf(stderr, "nvlive: the render thread kept busy %.1f s of these 10 (%.0f s in all)\n", (hn - last_hold) / 1e9,
                                    hn / 1e9);
                        last_hold = hn;
                    }
#endif
                }
            });
            if (hosted) {                       // (no window here: the unit's panel is the host's view -- played until stopped)
                g_hosted = this;
                while (!g_stop)
                    std::this_thread::sleep_for(std::chrono::milliseconds(50));
                g_hosted = nullptr;
            }
#ifdef NV_NATIVE_UI
            if (!hosted) {
            std::string d = nv_self_exe();
            d = d.substr(0, d.rfind('/') == std::string::npos ? 0 : d.rfind('/'));
            if (d.empty())
                d = ".";
            // (ui/ beside the program; a Mac app's in its Resources, where a bundle keeps what is not code)
            struct stat ust;
            if (stat((d + "/ui/fonts").c_str(), &ust) != 0 && stat((d + "/../Resources/ui/fonts").c_str(), &ust) == 0)
                d += "/../Resources";
            // (...or where NV_UI_DIR says: Android's, whose program is the system's app process --
            //  ui/ pushed beside the data, android/main.cpp)
            if (const char *ud = getenv("NV_UI_DIR"); ud && *ud)
                d = ud;
            const int r = nui_run(this, (d + "/ui/fonts").c_str(), app_windowed ? 1 : 0,
                                  nui_stopped);
            if (r == 0)
                fprintf(stderr, "nvlive: the window closed\n");
            }
#endif
            g_stop = true;
            app_saver.join();
#else
            fprintf(stderr, "nvlive: --app: built without the native interface (examples/third_party.py, then build again)\n");
            g_stop = true;
#endif
        }
        // (no interface: played until stopped -- a signal, or the native one's QUIT)
        nv_ui_quit = []() { g_stop = true; };
        for (int n = 0; !g_stop; n++) {
            std::this_thread::sleep_for(std::chrono::milliseconds(100));
        }
        nv_ui_quit = nullptr;
        session_save(routes_now());
    } else {
        // THE PANEL, on this thread
        panel::Host H;
        auto post = [&](std::function<void(long long)> f) { this->post(std::move(f)); };
        globals_init();
        session_apply();
        patches_init();
        start_ui();
        H.take = [&]() {
            std::lock_guard<std::mutex> lk(pmu);
            panel::Snap s = snap;
            snap.ms_max = snap.ms_sum = 0.0;
            snap.ms_n = 0;
            snap.peak[0] = snap.peak[1] = 0.0f;
            return s;
        };
        H.learn = [&](bool on) {
            learnt_ch = learnt_note = -1;
            learning = on ? 1 : 0;
        };
        H.learnt = [&]() {
            return learning == 2 ? std::make_pair(learnt_ch.load(), learnt_note.load()) : std::make_pair(-1, -1);
        };
        H.rate = SR;
        H.slots = slots;
        H.frames = (int)BLK;
        H.budget_ms = budget;
        auto name_of = [&](int sp) {             // (sp: a program, or 128 + a drum set)
            const Export::Prog &pr = E.prog[sp & 127];
            return sp >= 128 ? (pr.kit.empty() ? "drum set" : pr.kit) : pr.name;
        };
        // ...a variation by its own name (VNAM), its program's otherwise
        auto shown_name = [&](int sp, int v) {
            for (size_t j = 0; j < E.vpv.size() && v && sp < 128; j++)
                if (E.vpv[j][0] == sp && E.vpv[j][1] == v)
                    return E.vnames[j];
            return name_of(sp);
        };
        H.program = program;
        H.program_name = shown_name(shown_program, shown_var);
        H.port = port_name.empty() ? (dev.empty() ? std::string("no MIDI in") : dev) : port_name;
        // THE MIDI INPUTS (livetui.pick_inputs): those plugged in, each on or
        // off -- several at once, merged; the header names those open
        H.inputs = [&]() {
            std::vector<std::pair<std::string, bool>> out;
            std::vector<std::pair<std::string, std::string>> w;
            {
                std::lock_guard<std::mutex> lk(ins.mu);
                w = ins.want;
            }
            in_list = midi_devices();
            for (auto &x : w) {                 // (wanted, gone: shown, to turn off)
                bool here = false;
                for (auto &d : in_list)
                    here = here || d.first == x.first;
                if (!here)
                    in_list.push_back(x);
            }
            for (auto &d : in_list) {
                bool on = false;
                for (auto &x : w)
                    on = on || x.first == d.first;
                out.push_back(std::make_pair(d.second + "  (" + d.first.substr(5) + ")", on));
            }
            return out;
        };
        H.input_toggle = [&](int i) -> std::string {
            if (i < 0 || i >= (int)in_list.size())
                return "";
            std::vector<std::pair<std::string, std::string>> w;
            {
                std::lock_guard<std::mutex> lk(ins.mu);
                w = ins.want;
            }
            const auto d = in_list[i];
            auto it = std::find_if(w.begin(), w.end(), [&](const std::pair<std::string, std::string> &x) {
                return x.first == d.first;
            });
            const bool off = it != w.end();
            if (off)
                w.erase(it);
            else
                w.push_back(d);
            ins.set(w);
            return "MIDI in: " + d.second + (off ? " off" : " on");
        };
        H.port_label = [&]() {
            std::lock_guard<std::mutex> lk(ins.mu);
            std::string l;
            for (auto &x : ins.open)
                l += (l.empty() ? "" : ", ") + x.second;
            if (l.empty())
                l = midi2_label.empty() ? std::string("no MIDI in") : std::string();
            return midi2_label.empty() ? l : l + (l.empty() ? "" : "  ") + midi2_label;     // (livetui's midi2_label)
        };
        H.room = E.room.empty() ? "-" : E.room;
        H.reg_modes = rg0->M > 0 && !noreg ? rg0->M : 0;
        H.has_gpu = gval[6] > 0.5;
        H.has_room = gval[7] > 0.5;
        for (int i = 0; i < panel::NGLOBALS; i++)
            H.g[i] = gval[i];
        for (const auto &r : E.rooms)
            H.rooms.push_back(r.name);
        H.set_global = [&](int i, double v) { set_global(i, v); };
        H.routes = E.routes;
        if (!pks.empty())
            H.routes.push_back(pedal_route);
        H.add_route = [&](const std::array<int, 7> &a) {
            post([&, a](long long) { nv_rt_add(router, a[0], a[1], a[2], a[3], a[4], a[5], a[6]); });
        };
        H.del_route = [&](int i) { post([&, i](long long) { nv_rt_del(router, i); }); };
        H.panic = [&]() { reset(); };           // (the key is the rendering's reset: hostlive.h)
        H.part_solo = [&](int i) { part_solo((size_t)i); };
        H.mpe_zones = [&]() { return nv_part_mpe_zones(part); };
        H.meters = [&]() { return meter; };
        H.gs_reset = [&]() {                    // (as a sequencer sends it: through the queue, live.gs_reset)
            std::vector<uint8_t> x{0x41, 0x10, 0x42, 0x12, 0x40, 0x00, 0x7F, 0x00, 0x41};
            enqueue(Midi{6, 0, 0, 0, x});
        };
        // AN ORGAN'S STOPS (live's panel): its ranks, drawn and put in between two blocks
        auto stops_of = [&](int sp) {
            H.stop_names.clear();
            H.stop_rows.clear();
            H.stop_breaks.clear();
            if (sp >= 128 || E.stops[sp].names.empty())
                return;
            H.stop_names = E.stops[sp].names;
            H.stop_rows = E.stops[sp].rows;
            H.stop_breaks = E.stops[sp].breaks;
            H.drawn = [&, nr = (int)E.stops[sp].names.size()]() {
                std::vector<char> d(nr, 0);
                nv_part_drawn(part, 0, d.data(), nr);
                return d;
            };
            H.toggle_stop = [&](int ri) {
                post([&, ri](long long n) {
                    pending_drawn_prog = -1;            // (a stop drawn by hand: a preset's no longer)
                    nv_part_toggle_stop(part, 0, ri, n);
                });
            };
        };
        stops_of(shown_program);
        // THE PICKER: every program and set, which are native, and one picked
        // asked for on the part (posted: live's change_patch, a set or not)
        H.names = pnames;
        H.native.assign(pnative.begin(), pnative.end());
        H.kit = shown_program >= 128;
        // ...the variations (VNAM), native where every key of their slots the
        // capital plays is one the engine plays too
        H.vpv = E.vpv;
        H.vnames = E.vnames;
        H.vnative.assign(vnative.begin(), vnative.end());
        H.var = shown_var;
        H.channel = pats[0].channel;
        // THE INSERTION EFFECT: its tables, a setting sent as the GS exclusive
        // a file would carry (live.efx_send: into the block's events), the
        // controller last moved (the learn)
        panel::efx_tables(H, E.efxu);
        if (!H.efx_types.empty())
            H.efx_send = [&](const std::vector<uint8_t> &m) {
                post([&, m](long long) { nv_part_sysex(part, m.data(), (int)m.size()); });
            };
        H.last_ctl = [&]() { return std::make_pair(last_ctl_code.load(), last_ctl_ns.load()); };
        // THE SYSTEM EFFECTS (G): as in effect, and a setting sent as a
        // sequencer's GS message, into the block's events (live.inject)
        H.sysfx_get = [&]() {
            panel::Host::SysFx s;
            static const int TIME[8] = {80, 56, 64, 72, 64, 88, 32, 64};
            auto at = [&](const std::map<int, int> &m, int k, int d) {
                auto it = m.find(k);
                return it != m.end() ? it->second : d;
            };
            s.rev_macro = at(gs_rev, 0x30, -1);
            s.rev_level = at(gs_rev, 0x33, 64);
            s.rev_time = at(gs_rev, 0x34, TIME[s.rev_macro >= 0 && s.rev_macro < 8 ? s.rev_macro : 4]);
            s.rev_fb = s.rev_macro == 6 || s.rev_macro == 7 ? at(gs_rev, 0x35, s.rev_macro == 6 ? 40 : 32) : -1;
            s.room = room_now;
            s.gs = nv_part_gs_fx(part, s.cho, s.dly) != 0;
            for (int k = 0; k < 4; k++)
                s.eq[k] = at(gs_eq, k, k % 2 ? 0x40 : 0);
            return s;
        };
        H.chan_cc = [&](int ch, int cc) {
            const int c = ch < 0 ? 0 : ch;
            if (cc == 10) {                     // (as the part was sent it, before master pan)
                auto pr = gs_pan_raw.find(c);
                if (pr != gs_pan_raw.end())
                    return pr->second;
            }
            return nv_part_chan_cc(part, c, cc);
        };
        H.chan_cc_send = [&](int ch, int cc, int v) {
            v = std::max(0, std::min(127, v));
            for (int c = ch < 0 ? 0 : ch; c < (ch < 0 ? 16 : ch + 1); c++) {
                if (cc == panel::VSENSE_CC) {   // (velocity sense depth: GS's 40 1x 1A, as a sequencer sends it)
                    const int blk = c == 9 ? 0 : c < 9 ? c + 1 : c;
                    std::vector<uint8_t> x{0x41, 0x10, 0x42, 0x12, 0x40, (uint8_t)(0x10 | blk), 0x1A, (uint8_t)v};
                    x.push_back((uint8_t)((128 - (0x40 + x[5] + 0x1A + v) % 128) % 128));
                    enqueue(Midi{6, 0, 0, 0, x});
                } else
                    enqueue(Midi{2, c, cc, v, {}});
            }
        };
        // THE CONTROLLER MATRIX (C): as in effect, and an exclusive sent as
        // a sequencer's (live.cmx_send: into the block's events)
        H.cmx_get = [&](int ch, nv::Cmx &m) { return cmx_read(ch, m); };
        // THE USER DRUM SETS (U): as set, a setting sent as a sequencer's GS
        // message, a key struck; the sets and key names from the export
        panel::dkey_tables(H, E.dkey);
        H.udrum_get = [&](panel::Host::USets &u) { return udrum_read(u); };
        H.udrum_send = [&](int us, int key, int code, int v) { udrum_queue(us, key, code, v); };
        H.strike = [&](int ch, int note, int vel) {
            enqueue(Midi{vel ? 0 : 1, ch & 15, note & 127, vel, {}});
        };
        H.cmx_send = [&](const std::vector<uint8_t> &x) {
            enqueue(Midi{6, 0, 0, 0, x});
        };
        H.sysfx_send = [&](int hi, int lo, int v) {
            std::vector<uint8_t> x{0x41, 0x10, 0x42, 0x12, 0x40, (uint8_t)hi, (uint8_t)lo,
                                   (uint8_t)std::max(0, std::min(127, v))};
            x.push_back((uint8_t)((128 - (0x40 + hi + lo + x[7]) % 128) % 128));
            enqueue(Midi{6, 0, 0, 0, x});
        };
        if (E.has_prog)
            H.pick = [&](int sp) { pick(sp); };
        H.tuner = tuner_now;
        H.set_tuner = [&](const std::string &nm) { set_tuner(nm); };
        H.eastern = east_now;
        H.set_eastern = [&](const std::string &sp) { set_eastern(sp); };
        H.east_part = [&](int prog, bool dr) { return east_part(prog, dr); };
        // THE PARTS (livetui's PARTS pane)
        H.parts = [&]() { return part_rows(); };
        // THE SYNTH (livetui's synth pane)
        H.synth_get = [&](int i, int lay, double *pn, char *own) { return synth_state((size_t)i, lay, pn, own); };
        H.synth_set = [&](int i, int lay, int k, double v) { synth_set((size_t)i, lay, k, v); };
        H.synth_forget = [&](int i, int lay, int k) { synth_forget((size_t)i, lay, k); };
        H.synth_send = [&](int i) { return synth_send((size_t)i); };
        H.part_touch = [&](int i, bool fx) { part_touch((size_t)i, fx ? 1 : 0); };
        H.drive_get = [&](int i, double *o) { return drive_state((size_t)i, o); };
        H.drive_set = [&](int i, double v) { part_drive((size_t)i, v); };
        // THE ON-SCREEN CONTROLS (livetui's): the host's list, sent past the routes
        H.controls = &screen_controls;
        H.control_send = [&](int key, int v, int ch) { control_send(key, v, ch); };
        H.switch_on = [&](int key, int ch) {
            int sw[5];
            nv_part_switches(part, ch < 0 ? 0 : ch, sw);
            return key == 64 ? sw[0] != 0 : key == 66 ? sw[1] != 0 : key == 67 ? sw[2] != 0
                 : key == 65 ? sw[3] != 0 : key == -3 ? sw[4] != 0 : false;
        };
        H.messenger_reads = [&]() { return msgr_reads; };
        H.messenger_read = [&](bool on) { messenger_reading(on); };
        H.display = [&]() {
            // gsdisplay.text_window and half_blocks
            std::vector<std::string> dl;
            char text[33];
            double age = 0.0;
            int page = 0;
            unsigned char rows[256];
            if (!nv_part_display(part, text, &age, &page, rows))
                return dl;
            const std::string t = text;
            if (!t.empty()) {
                if (t.size() <= 16) {
                    dl.push_back(t);
                } else {
                    const std::string loop = t + "    ", two = loop + loop;
                    const size_t k = (size_t)(age / 0.3) % loop.size();
                    dl.push_back(two.substr(k, 16));
                }
            }
            if (page)
                for (int r = 0; r < 16; r += 2) {
                    std::string ln;
                    for (int c = 0; c < 16; c++) {
                        const bool tp = rows[16 * r + c], bt = rows[16 * (r + 1) + c];
                        ln += tp && bt ? "█" : tp ? "▀" : bt ? "▄" : " ";
                    }
                    dl.push_back(ln);
                }
            return dl;
        };
        H.messenger_line = [&]() {
            const std::string w = msgr && msgr->fd.load() >= 0 ? msgr->where() : msgr_out;
            if (w.empty())
                return std::string(msgr_auto ? "-" : "");      // ("-": none yet, watched for)
            return "sets the Messenger on " + w + ", " + (msgr_pre107 ? "pre-1.0.7" : "1.0.7+")
                   + " chart  (T: send the panel  F: firmware)";
        };
        H.messenger_firmware = [&]() {
            msgr_pre107 = !msgr_pre107;
            const double v = msgr_pre107 ? 1.0 : 0.0;
            post([this, v](long long) { nv_part_set(part, 9, v); });
            return std::string(msgr_pre107 ? "pre-1.0.7" : "1.0.7+");
        };
        H.part_set = [&](int i, int ch, int lo, int hi, int tr, double lv, bool mu) { part_set((size_t)i, ch, lo, hi, tr, lv, mu); };
        H.part_layer = [&](int i) { return part_layer((size_t)i); };
        H.part_split = [&](int i, std::string &why) { return part_split((size_t)i, why); };
        H.part_delete = [&](int i, std::string &why) { return part_delete((size_t)i, why); };
        if (E.has_prog)
            H.pick_part = [&](int i, int sp) { pick_row((size_t)i, sp); };
        H.progress = [&](long &d, long &t, std::string &nm) { return progress(&d, &t, &nm); };
        // ...A PROGRAM CHANGE FROM THE KEYBOARD: its name and its stops, and
        // what the builder said
        int shown = shown_program, shown_v = shown_var, shown_room = room_idx;
        auto routes_now = [&]() {               // (the panel's, --pedal-key's own not among them)
            std::vector<std::array<int, 7>> rs;
            bool skipped = pks.empty();
            for (auto &a : H.routes) {
                if (!skipped && a == pedal_route) {
                    skipped = true;
                    continue;
                }
                rs.push_back(a);
            }
            return rs;
        };
        // PRESETS AND SCENES (live's presets.json, scenes.json, beside the session)
        auto names_in = [](const std::string &path) {
            std::vector<std::string> ns;
            sess::J d;
            if (sess::load(path, d))
                for (const auto &kv : d.o)
                    ns.push_back(kv.first);
            return ns;
        };
        auto put = [](const std::string &path, const std::string &name, const sess::J &v) {
            sess::J d;
            if (!sess::load(path, d))
                d = sess::obj();
            d.o[name] = v;
            return sess::save(path, d);
        };
        auto base = [](const std::string &p) { return p.substr(p.rfind('/') + 1); };
        H.save_preset = [&, put, base](const std::string &name) {
            if (!put(presets_path(), name, session_state(routes_now())))
                return std::string("could not write ") + presets_path();
            return "saved '" + name + "' to " + base(presets_path());
        };
        H.preset_names = [&]() {
            std::vector<std::string> ns;
            sess::J d;
            if (presets_read(d))
                for (const auto &kv : d.o)
                    ns.push_back(kv.first);
            return ns;
        };
        H.load_preset = [&](const std::string &name) {
            sess::J d;
            const sess::J *p = presets_read(d) ? d.get(name) : nullptr;
            if (!p || !p->is(sess::J::OBJ))
                return "no preset '" + name + "'";
            routes_replaced = H.routes;
            apply_setup(*p, false);
            H.routes = routes_replaced;
            for (int i = 0; i < panel::NGLOBALS; i++)
                H.g[i] = gval[i];
            return "loading '" + name + "'";
        };
        H.save_scene = [&, put, base](const std::string &name) {
            const sess::J sc = scene_take();    // (the events, the parts' VOICE knobs, the voices' defaults)
            if (!put(scenes_path(), name, sc))
                return std::string("could not write ") + scenes_path();
            const sess::J *ev = sc.get("events");
            return "scene '" + name + "': " + std::to_string(ev ? ev->a.size() : 0) + " events -> " + base(scenes_path());
        };
        H.scene_names = [&, names_in]() { return names_in(scenes_path()); };
        H.recall_scene = [&](const std::string &name) {
            sess::J d;
            const sess::J *p = sess::load(scenes_path(), d) ? d.get(name) : nullptr;
            if (!p || !(p->is(sess::J::ARR) || p->is(sess::J::OBJ)))
                return "no scene '" + name + "'";
            return "scene '" + name + "': " + scene_put(*p);
        };
        auto saved_at = std::chrono::steady_clock::now();
        H.refresh = [&]() {
            {                                           // (a tuner switched to: its name; the Eastern tuning's)
                std::lock_guard<std::mutex> lk(bmu);
                H.tuner = tuner_now;
                H.eastern = east_now;
            }
            // THE SESSION, saved as it changes: at most every 2 s, on this
            // thread (livetui's _loop)
            if (std::chrono::steady_clock::now() - saved_at >= std::chrono::seconds(2)) {
                saved_at = std::chrono::steady_clock::now();
                session_save(routes_now());
            }
            if (room_idx != shown_room) {               // (a room switched to: its name, its global)
                shown_room = room_idx;
                H.g[8] = shown_room;
                if (shown_room >= 0 && shown_room < (int)E.rooms.size())
                    H.room = E.rooms[shown_room].name;
            }
            int sp = shown_program, sv = sp >= 128 ? 0 : shown_var.load();
            std::string m;
            if (sp != shown || sv != shown_v) {
                shown = sp;
                shown_v = sv;
                H.program = sp & 127;
                H.kit = sp >= 128;
                H.var = sv;
                H.program_name = shown_name(sp, sv);
                stops_of(sp);
                m = (sp >= 128 ? "drum set " : "program ") + std::to_string(sp & 127)
                    + (sv ? "." + std::to_string(sv & 127) : "") + ": " + H.program_name;
            }
            std::lock_guard<std::mutex> lk(bmu);
            for (auto &x : notes)
                m = m.empty() ? x : m + "; " + x;
            notes.clear();
            return m;
        };
        bool edited = false;
        auto was = H.routes;
        panel::Panel P(H);
        P.run([&]() { return !g_stop.load(); });
        g_stop = true;
        session_save(routes_now());             // (and once more on the way out)
        edited = H.routes != was;
        // ROUTES ADDED OR TAKEN AWAY HERE are kept beside the export, and read
        // back the next time (--pedal-key's own not among them)
        if (edited) {
            if (FILE *wf = fopen(routes_file.c_str(), "w")) {
                bool skipped = pks.empty();
                for (auto &a : H.routes) {
                    if (!skipped && a == pedal_route) {
                        skipped = true;
                        continue;
                    }
                    fprintf(wf, "%d %d %d %d %d %d %d\n", a[0], a[1], a[2], a[3], a[4], a[5], a[6]);
                }
                fclose(wf);
                fprintf(stderr, "nvlive: routes kept in %s\n", routes_file.c_str());
            }
        }
    }
    g_stop = true;
    nv_ui_files_shutdown(this);                 // (the Files card's player and render)
    player.join();
    bcv.notify_all();
    builder.join();
    fprintf(stderr, "nvlive: %ld blocks, %ld over %.2f ms (worst %.2f), %ld underruns, %ld partials shed%s\n", blocks,
            over, budget, worst, underruns, nv_part_partials_shed(part),
            rt::dropped ? ", real-time dropped by the guard" : "");
    if (nv_part_dropped(part))              // (the slab full: notes that never sounded)
        fprintf(stderr, "nvlive: %ld notes found the slab full (%ld slots) and did not sound: raise --slots\n",
                nv_part_dropped(part), slots);
    reader.join();
    if (recorder.joinable())
        recorder.join();
    if (m2play.joinable())
        m2play.join();
    if (umpthr.joinable())
        umpthr.join();
    A.close(A.pcm);
    fprintf(stderr, "nvlive: stopped\n");
    return 0;
}

// THE SESSION before the part is built: its program (unless --program,
// --drums or --bank says otherwise) and its routes. --session=PATH, else
// session.json beside nvlive (live's: beside live.py); --fresh: not read
// (but written, as live's); --test: neither.
// the program's whole: a host on the command line; own -- an in-process --test
// run's (nv_live_render_test) -- the host let go when its run returns
static int live_main(int argc, char **argv, bool own)
{
    nv_host *h = new nv_host();                 // (not own: never freed, its threads run to the end)
    std::vector<char *> args(argv, argv + argc);
    std::vector<std::string> extra;
    bool test = false, fresh = false, given = false, tuned = false;
    std::string sp;
    for (int i = 1; i < argc; i++) {
        test = test || !strcmp(argv[i], "--test");
        fresh = fresh || !strcmp(argv[i], "--fresh");
        given = given || !strncmp(argv[i], "--program=", 10) || !strcmp(argv[i], "--drums") || !strncmp(argv[i], "--bank=", 7);
        tuned = tuned || !strncmp(argv[i], "--tuner=", 8);
        if (!strncmp(argv[i], "--session=", 10))
            sp = argv[i] + 10;
    }
    if (!test || !sp.empty()) {                 // (--test: only a session named)
        if (sp.empty()) {
            std::string d = nv_self_exe();          // (macOS has no /proc)
            if (d.empty())
                d = ".";
            sp = d.substr(0, d.rfind('/') == std::string::npos ? 0 : d.rfind('/'));
            sp = (sp.empty() ? "." : sp) + "/session.json";
        }
        h->session_path = sp;
        h->session_on = true;
        if (!fresh && access(sp.c_str(), F_OK) == 0) {
            if (!sess::load(sp, h->session)) {          // (live's: set aside as .bad)
                rename(sp.c_str(), (sp + ".bad").c_str());
                fprintf(stderr, "nvlive: %s would not parse: set aside as .bad\n", sp.c_str());
                h->session = sess::J();
            } else {
                fprintf(stderr, "nvlive: the session from %s\n", sp.c_str());
                const sess::J *parts = h->session.get("parts");
                const sess::J *p0 = parts && parts->is(sess::J::ARR) && !parts->a.empty() ? &parts->a[0] : nullptr;
                if (p0 && p0->is(sess::J::OBJ) && !given) {
                    const sess::J *pg = p0->get("program"), *dr = p0->get("drums"), *bk = p0->get("bank");
                    if (pg && pg->is(sess::J::NUM))
                        extra.push_back("--program=" + std::to_string(pg->i()));
                    if (dr && dr->d() != 0.0)
                        extra.push_back("--drums");
                    if (bk && bk->i())
                        extra.push_back("--bank=" + std::to_string(bk->i()));
                }
                // THE MESSENGER turned off ("none"), unless --messenger-out says
                const sess::J *mp = h->session.get("messenger_port");
                bool mo_given = false;
                for (int i = 1; i < argc; i++)
                    mo_given = mo_given || !strncmp(argv[i], "--messenger-out=", 16);
                if (mp && mp->is(sess::J::STR) && mp->s == "none" && !mo_given)
                    extra.push_back("--messenger-out=none");
                // THE PART's TUNER (live.Part's), unless --tuner says otherwise
                const sess::J *tn = p0 && p0->is(sess::J::OBJ) ? p0->get("tuner") : nullptr;
                if (tn && tn->is(sess::J::STR) && !tn->s.empty() && !tuned)
                    extra.push_back("--tuner=" + tn->s);
                if (const sess::J *rs = h->session.get("routes")) {
                    for (const sess::J &r : rs->a) {
                        std::array<int, 7> a;
                        if (route_args(r, a))
                            h->session_routes.push_back(a);
                    }
                    h->session_routes_set = true;
                }
            }
        }
    }
    // THIS DEVICE's SETTINGS (device.json beside the session; the Setup card's section): each
    // one set turned into the option it stands for -- AFTER the command line's, so an option
    // given there wins (opt() takes the first), and under it the platform's own measure
    // (--auto-...). Not under --test (a check, an as-heard render) nor --fresh.
    // THE GUARD: a memory choice too big ends the app while the session's sounds build, at
    // every start, with no card to undo it on. In an app each start is counted in the file and
    // the count cleared once a start has finished (nvlive.cpp's saver: device_started); two
    // unfinished and the settings go back to AUTO, the card saying so.
    if (!test && !fresh && h->session_on && !sp.empty()) {
        const size_t sl = sp.rfind('/');
        h->dev_path = (sl == std::string::npos ? std::string(".") : sp.substr(0, sl)) + "/device.json";
        sess::J d;
        if (access(h->dev_path.c_str(), F_OK) == 0 && sess::load(h->dev_path, d) && d.is(sess::J::OBJ)) {
            bool app = false;
            for (int i = 1; i < argc; i++)
                app = app || !strcmp(argv[i], "--app") || !strcmp(argv[i], "--app-windowed");
            const sess::J *su = d.get("starts_unfinished");
            const long unfinished = su ? su->i() : 0;
            nv_host::DevSet &ds = h->dev_set;
            if (app && unfinished >= 2) {
                h->dev_set_aside = true;
                fprintf(stderr, "nvlive: %s set aside: the last %ld starts did not finish -- every setting AUTO\n",
                        h->dev_path.c_str(), unfinished);
            } else {
                auto numv = [&](const char *k, double lo, double hi, double none) {
                    const sess::J *x = d.get(k);
                    return x && x->is(sess::J::NUM) ? std::max(lo, std::min(hi, x->d())) : none;
                };
                ds.buffer_ms = numv("buffer_ms", 2.0, 500.0, -1.0);
                ds.bursts = (int)numv("device_bursts", 1.0, 64.0, 0.0);
                ds.memory_mb = numv("memory_mb", 16.0, 1e7, -1.0);
                const sess::J *g = d.get("gpu"), *th = d.get("thin");
                ds.gpu = !g ? -1 : g->is(sess::J::STR) ? (g->s == "off" ? 0 : -1)
                                 : g->is(sess::J::NUM) && g->d() >= 1.0 ? (int)std::min(65536.0, g->d()) : -1;
                ds.thin = th && th->is(sess::J::STR) && th->s == "never" ? 0.0 : numv("thin", 20.0, 100.0, -1.0);
                const sess::J *ch = d.get("cpu_hold");
                ds.hold = ch && ch->is(sess::J::STR) && ch->s == "off" ? 0 : (int)numv("cpu_hold", 5.0, 90.0, -1.0);
                auto onoff = [&](const char *k) {
                    const sess::J *x = d.get(k);
                    return x && x->is(sess::J::STR) ? (x->s == "on" ? 1 : x->s == "off" ? 0 : -1) : -1;
                };
                ds.hints = onoff("perf_hints");
                {
                    const sess::J *cu = d.get("cull"), *gm = d.get("gpu_math");
                    ds.cull = cu && cu->is(sess::J::STR) ? (cu->s == "drop" ? 1 : cu->s == "keep" ? 0 : -1) : -1;
                    ds.math = gm && gm->is(sess::J::STR) ? (gm->s == "fast" ? 1 : gm->s == "exact" ? 0 : -1) : -1;
                    const sess::J *sp = d.get("gpu_spl");
                    const int spn = sp && sp->is(sess::J::NUM) ? (int)sp->d() : -1;
                    ds.spl = spn == 1 || spn == 2 || spn == 4 || spn == 8 ? spn : -1;
                    ds.drop = numv("drop_db", 20.0, 120.0, -1.0);
                    ds.threads = (int)numv("cpu_threads", 1.0, 16.0, -1.0);
                    {
                        const int t = (int)numv("gpu_trip", 1.0, 8.0, -1.0);
                        ds.trip = t == 1 || t == 2 || t == 4 || t == 8 ? t : -1;
                    }
                }
                const sess::J *vx = d.get("voices");
                ds.voices = vx && vx->is(sess::J::STR) && vx->s == "none" ? 0 : (long)numv("voices", 64.0, 1e7, -1.0);
                ds.cores = onoff("fast_cores");
                char b[64];
                if (ds.buffer_ms >= 0.0) {
                    snprintf(b, sizeof b, "--latency-ms=%g", ds.buffer_ms);
                    extra.push_back(b);
                }
                if (ds.bursts > 0)
                    extra.push_back("--device-bursts=" + std::to_string(ds.bursts));
                if (ds.memory_mb >= 0.0) {
                    snprintf(b, sizeof b, "--patch-budget-mb=%g", ds.memory_mb);
                    extra.push_back(b);
                }
                if (ds.gpu == 0)
                    extra.push_back("--gpu-off");
                else if (ds.gpu > 0)
                    extra.push_back("--gpu-min=" + std::to_string(ds.gpu));
                if (ds.thin == 0.0)
                    extra.push_back("--no-governor");
                else if (ds.thin > 0.0) {
                    snprintf(b, sizeof b, "--govern-at=%g", ds.thin / 100.0);
                    extra.push_back(b);
                }
                if (ds.hold >= 0)
                    extra.push_back("--cpu-hold=" + std::to_string(ds.hold));
                if (ds.voices >= 0)
                    extra.push_back("--voice-max=" + std::to_string(ds.voices));
                if (ds.cull >= 0)
                    extra.push_back(ds.cull ? "--cull=1" : "--cull=0");
                if (ds.math >= 0)
                    extra.push_back(ds.math ? "--gpu-math=fast" : "--gpu-math=exact");
                if (ds.spl >= 0)
                    extra.push_back("--gpu-spl=" + std::to_string(ds.spl));
                if (ds.drop >= 0.0) {
                    snprintf(b, sizeof b, "--drop-db=%g", ds.drop);
                    extra.push_back(b);
                }
                if (ds.trip >= 1)
                    extra.push_back("--gpu-trip=" + std::to_string(ds.trip));
                if (ds.threads >= 1)
                    extra.push_back("--cpu-threads=" + std::to_string(ds.threads));
                if (ds.hints >= 0)
                    extra.push_back("--perf-hints=" + std::to_string(ds.hints));
                if (ds.cores >= 0)
                    extra.push_back("--fast-cores=" + std::to_string(ds.cores));
                std::string said;
                for (const auto &x : extra)
                    if (x.rfind("--latency-ms", 0) == 0 || x.rfind("--device-bursts", 0) == 0 || x.rfind("--patch-budget-mb", 0) == 0
                        || x.rfind("--gpu-", 0) == 0 || x.rfind("--no-governor", 0) == 0 || x.rfind("--govern-at", 0) == 0
                        || x.rfind("--cpu-hold", 0) == 0 || x.rfind("--perf-hints", 0) == 0 || x.rfind("--fast-cores", 0) == 0
                        || x.rfind("--voice-max", 0) == 0 || x.rfind("--cull", 0) == 0 || x.rfind("--gpu-math", 0) == 0
                        || x.rfind("--drop-db", 0) == 0 || x.rfind("--cpu-threads", 0) == 0)
                        said += " " + x;
                fprintf(stderr, "nvlive: this device's settings from %s:%s\n", h->dev_path.c_str(), said.empty() ? " all AUTO" : said.c_str());
            }
            if (app) {
                h->dev_starts = h->dev_set_aside ? 0 : (int)unfinished + 1;
                h->device_save();               // (the settings AUTO again if set aside; this start counted if not)
            }
        }
    }
    for (auto &x : extra)
        args.push_back(&x[0]);
    const int r = h->run((int)args.size(), args.data());
    if (own) {
        h->teardown();
        delete h;
    }
    return r;
}

// AN AS-HEARD RENDER IN THIS PROCESS (the Files card's, where no helper program
// runs: iOS): nvlive's command line, --test among it, on a host of its own that
// is let go at the end -- the live host beside it untouched (its builder, its
// workers and g_stop its own)
extern "C" int nv_live_render_test(int argc, char **argv)
{
    bool test = false;
    for (int i = 1; i < argc; i++)
        test = test || !strcmp(argv[i], "--test");
    g_heard_stop = false;
    return test ? live_main(argc, argv, true) : 2;
}

// THE HOSTED LOOP's THREE CALLS (the Audio Unit's, au/ClavitoneAU.mm). START: nvlive's command
// line (--app-hosted and --device=host among it) run on a thread of its own; the host once it
// plays, or NULL (the loop ended first: its reason on stderr). ONE AT A TIME in a process: the
// loop's stop is the process's (g_stop), as its real-time guard is.
static std::thread g_hosted_thread;
static std::atomic<bool> g_hosted_done{false};
extern "C" nv_host *nv_live_hosted_start(int argc, char **argv)
{
    if (g_hosted_thread.joinable() || !arg_hosted(argc, argv))
        return nullptr;
    static std::vector<std::string> kept;       // (the loop reads its options while it runs)
    static std::vector<char *> kv;
    kept.assign(argv, argv + argc);
    kv.clear();
    for (auto &x : kept)
        kv.push_back(&x[0]);
    g_stop = false;
    g_hosted_done = false;
    g_hosted = nullptr;
    g_hosted_thread = std::thread([] {
        live_main((int)kv.size(), kv.data(), false);     // (its host let go by the stop below, once nothing reads its queue)
        g_hosted_done = true;
    });
    while (!g_hosted.load() && !g_hosted_done.load())
        std::this_thread::sleep_for(std::chrono::milliseconds(5));
    if (nv_host *h = g_hosted.load())
        return h;
    g_hosted_thread.join();
    return nullptr;
}

// SEVERAL UNITS ON THE ONE LOOP. ATTACH: a unit takes a part of the engine's sixteen -- its
// own number (never 9, the drums' channel), or -1 with none left; with two or more attached
// the engine gives each its own output and queue (the loop takes the change between two blocks),
// with one it plays the one queue as before. DETACH gives the part back: how many are left
// (0: the caller stops the loop).
extern "C" void nv_live_hosted_take(nv_host *h, float *out, int n, int wait_ms);
static std::mutex g_units_mu;
static bool g_unit[16];
static int units_ask(nv_host *h)
{
    int n = 0, top = 0;
    for (int p = 0; p < 16; p++)
        if (g_unit[p]) {
            n++;
            top = p + 1;
        }
    std::lock_guard<std::mutex> lk(h->og_req_mu);
    h->og_req_n = n >= 2 ? top : 0;
    for (int c = 0; c < 256; c++)
        h->og_req_of[c] = (signed char)(c < 16 && g_unit[c] ? c : -1);
    h->og_req.store(true, std::memory_order_release);
    return n;
}
// A UNIT's ROWS: the rig's parts on its channel are its own (the first to come takes the rig's
// first part, which cannot be taken away -- it carries the free strings; a later one is given
// a part of its own, a piano). Gone, its parts go with it; the first part is muted and waits
// for the next to come.
static int g_first = -1;                        // (the unit that holds the rig's first part; -1: none does)
static std::vector<nv_host_partinfo> rows_now(nv_host *h)
{
    int n = nv_host_parts(h, nullptr, 0);
    std::vector<nv_host_partinfo> ps((size_t)std::max(0, n));
    n = nv_host_parts(h, ps.data(), n);
    ps.resize((size_t)std::max(0, n));
    return ps;
}
// A PRESET LOADED FROM A TRACK's PANEL (nv_ui_rig_keep before it, nv_ui_rig_changed after): its
// parts are the tracks' by their channels; those on every channel are the track's that loaded
// it; a track it leaves with no part has its own back as they were (kept here before the load)
static std::vector<std::pair<int, std::string>> g_kept;
static void units_rig_keep(nv_host *h, int ch)
{
    std::lock_guard<std::mutex> lk(g_units_mu);
    g_kept.clear();
    for (int p = 0; p < 16; p++) {
        if (!g_unit[p] || p == ch)
            continue;
        const int n = nv_host_unit_state(h, p, nullptr, 0);
        if (n <= 0)
            continue;
        std::string t((size_t)n + 1, '\0');
        nv_host_unit_state(h, p, &t[0], n + 1);
        t.resize((size_t)n);
        g_kept.push_back({p, t});
    }
}
static void rig_say(nv_host *h, const char *what)
{
    if (!getenv("NV_RIG_DEBUG"))
        return;
    std::string t;
    for (const auto &r : rows_now(h))
        t += " [row " + std::to_string(r.row) + " ch " + std::to_string(r.channel) + " " + r.name + "]";
    fprintf(stderr, "nvlive: rig %s:%s\n", what, t.c_str());
}
static void units_rig_changed(nv_host *h, int ch)
{
    rig_say(h, "after the preset");
    std::lock_guard<std::mutex> lk(g_units_mu);
    std::vector<std::pair<int, std::string>> kept;
    kept.swap(g_kept);
    if (ch < 0 || ch >= 16 || !g_unit[ch])
        return;                                 // (the load failed: nothing changed)
    bool has[16] = {};
    std::vector<nv_host_partinfo> ps = rows_now(h);
    for (const auto &r : ps) {
        if (r.channel < 0)
            nv_host_part_set(h, r.row, ch, r.lo, r.hi, r.transpose, r.level_db, r.muted);
        has[r.channel < 0 ? ch : std::min(15, r.channel)] = true;
    }
    for (int p = 0; p < 16; p++) {
        if (!g_unit[p] || has[p])
            continue;
        for (const auto &k : kept)
            if (k.first == p)
                nv_host_unit_apply(h, p, 0, 0, k.second.c_str());
        ps = rows_now(h);
        for (const auto &r : ps)
            has[p] = has[p] || r.channel == p;
        rig_say(h, "a track's own back");
        if (!has[p]) {                          // (nothing kept, or it gave no part: a piano, as when it came)
            nv_host::PartSpec sp;
            sp.channel = p;
            h->part_add(sp);
        }
    }
    ps = rows_now(h);
    g_first = !ps.empty() && ps[0].channel >= 0 && ps[0].channel < 16 && g_unit[ps[0].channel] ? ps[0].channel : -1;
}
extern "C" int nv_live_hosted_attach(nv_host *h)
{
    std::lock_guard<std::mutex> lk(g_units_mu);
    nv_ui_rig_keep = units_rig_keep;
    nv_ui_rig_changed = units_rig_changed;
    for (int p = 0; p < 16; p++)
        if (p != 9 && !g_unit[p]) {
            g_unit[p] = true;
            if (g_first < 0) {
                g_first = p;
                const std::vector<nv_host_partinfo> ps = rows_now(h);
                if (!ps.empty())
                    nv_host_part_set(h, ps[0].row, p, ps[0].lo, ps[0].hi, ps[0].transpose, ps[0].level_db, 0);
            } else {
                nv_host::PartSpec sp;
                sp.channel = p;
                h->part_add(sp);
            }
            units_ask(h);
            return p;
        }
    return -1;
}
extern "C" int nv_live_hosted_detach(nv_host *h, int part)
{
    std::lock_guard<std::mutex> lk(g_units_mu);
    if (part >= 0 && part < 16 && g_unit[part]) {
        g_unit[part] = false;
        const std::vector<nv_host_partinfo> ps = rows_now(h);
        for (size_t i = ps.size(); i-- > 0;) {
            if (ps[i].channel != part)
                continue;
            char why[128];
            if (i == 0)                         // (the rig's first: kept, silent, on a channel no unit plays)
                nv_host_part_set(h, ps[0].row, 9, ps[0].lo, ps[0].hi, ps[0].transpose, ps[0].level_db, 1);
            else
                nv_host_part_delete(h, ps[i].row, why, sizeof why);
        }
        if (g_first == part)
            g_first = -1;
    }
    return units_ask(h);
}
// A UNIT's STATE, read and given back (nv_host_unit_state, nv_host_unit_apply): the first unit
// to be given one since the loop began sets what every track shares
static bool g_shared_given = false;
extern "C" int nv_live_hosted_state(nv_host *h, int part, char *buf, int cap) { return nv_host_unit_state(h, part, buf, cap); }
extern "C" int nv_live_hosted_state_apply(nv_host *h, int part, const char *text)
{
    bool first, globals;
    {
        std::lock_guard<std::mutex> lk(g_units_mu);
        first = g_first == part;
        globals = !g_shared_given;
        g_shared_given = true;
    }
    return nv_host_unit_apply(h, part, first, globals, text);
}
// (the loop's host while it plays, or NULL: a later unit's way to it)
extern "C" nv_host *nv_live_hosted_now() { return g_hosted.load(); }

// TAKE FOR A PART: as nv_live_hosted_take, the part's own queue where several are attached
// (when: the host's sample time of the first frame, in engine frames, or -1)
extern "C" void nv_live_hosted_take_part(nv_host *h, int part, float *out, int n, int wait_ms, long long when)
{
#if defined(__APPLE__)
    if (h->A.hg_n.load(std::memory_order_acquire) > part && part >= 0) {
        h->A.hg_offline.store(wait_ms > 0, std::memory_order_relaxed);
        if (wait_ms > 0) {
            const auto until = std::chrono::steady_clock::now() + std::chrono::milliseconds(wait_ms);
            const size_t want = std::min<size_t>((size_t)n, h->A.hg[part].fill.load());
            h->A.hg_seen[part].store(h->A.hg_now(), std::memory_order_release);
            while (h->A.hg[part].queued() < want && !h->A.hg_stale[part].load() && !g_stop
                   && std::chrono::steady_clock::now() < until)
                std::this_thread::sleep_for(std::chrono::microseconds(300));
        }
        h->A.take_group(part, out, n, when);
        return;
    }
#endif
    (void)part;
    (void)when;
    nv_live_hosted_take(h, out, n, wait_ms);
}

// A NOTE's PLACE KEPT: the engine's frame at which the NEXT frame this part's unit reads will be
// heard had it been played now -- the queue's place plus the wait every note is given (the
// queue's target and a block: what the unit tells its host it is late by). A unit stamps each
// event with this plus the event's own offset in the host's buffer (nv_live_hosted_midi_at), so
// notes keep their spacing inside a buffer, and the same instant on two tracks is one instant.
extern "C" void nv_host_midi_engine_at(nv_host *h, const uint8_t *msg, int n, long long frame);
extern "C" long long nv_live_hosted_when(nv_host *h, int part)
{
#if defined(__APPLE__)
    if (part >= 0 && h->A.hg_n.load(std::memory_order_acquire) > part)
        return (long long)h->A.hg[part].rd.load(std::memory_order_acquire) + h->A.hg_off[part].load(std::memory_order_acquire)
               + (long long)h->A.hg[part].fill.load(std::memory_order_relaxed) + h->BLK;
    return (long long)h->A.hq.rd.load(std::memory_order_acquire) + h->A.host_off.load(std::memory_order_acquire)
           + (long long)h->A.hq.fill.load(std::memory_order_relaxed) + h->BLK;
#else
    (void)h;
    (void)part;
    return 0;
#endif
}
extern "C" void nv_live_hosted_midi_at(nv_host *h, const uint8_t *msg, int n, long long frame)
{
    nv_host_midi_engine_at(h, msg, n, frame);
}

// (a unit whose host has stopped reading keeps the engine turning by reading itself -- only
// while no OTHER track is being read: one that is, is the loop's clock. 1: this part may)
extern "C" int nv_live_hosted_idle(nv_host *h, int part)
{
#if defined(__APPLE__)
    const long long now = h->A.hg_now();
    for (int g = 0; g < h->A.hg_n.load(std::memory_order_acquire); g++) {
        const long long seen = h->A.hg_seen[g].load(std::memory_order_acquire);
        if (g != part && seen && now - seen < 150000000LL)
            return 0;
    }
#else
    (void)h;
    (void)part;
#endif
    return 1;
}

// TAKE: n frames of the queue, interleaved stereo -- the host's render call, as a device's
// callback (never waits: silence where the queue is short, counted dry). wait_ms over 0 (a host
// rendering faster than the clock -- a bounce): waited for, that long at most.
extern "C" void nv_live_hosted_take(nv_host *h, float *out, int n, int wait_ms)
{
#if defined(__APPLE__)
    if (wait_ms > 0) {
        const auto until = std::chrono::steady_clock::now() + std::chrono::milliseconds(wait_ms);
        // (never more than the queue's target is ever queued: a take longer than it is given what there is)
        const size_t want = std::min<size_t>((size_t)n, h->A.hq.fill.load());
        while (h->A.hq.queued() < want && !g_stop && std::chrono::steady_clock::now() < until)
            std::this_thread::sleep_for(std::chrono::microseconds(300));
    }
    h->A.hq.take(out, n);
#else
    (void)h;
    (void)wait_ms;
    memset(out, 0, (size_t)n * 2 * sizeof(float));
#endif
}

// the queue's target now, frames at the engine's rate: what the unit tells its host it is late by
extern "C" int nv_live_hosted_queue(nv_host *h)
{
#if defined(__APPLE__)
    return (int)h->A.hq.fill.load() + (int)h->BLK;     // (and the block a stamped note is given: nv_live_hosted_when)
#else
    (void)h;
    return 0;
#endif
}

// STOP: the loop ended and its host let go (h is gone when this returns). The queue is read on
// while the loop's writer may still be waiting at it.
extern "C" void nv_live_hosted_stop(nv_host *h)
{
    if (!g_hosted_thread.joinable())
        return;
    g_stop = true;
    std::vector<float> sink(2 * 256);
    {
        std::lock_guard<std::mutex> lk(g_units_mu);
        for (bool &u : g_unit)
            u = false;
        g_first = -1;
        g_shared_given = false;
    }
    while (!g_hosted_done.load()) {
        nv_live_hosted_take(h, sink.data(), 256, 0);
#if defined(__APPLE__)
        for (int g = 0; g < h->A.hg_n.load(); g++)      // (several tracks: the writer may be waiting at any of them)
            h->A.take_group(g, sink.data(), 256, -1);
#endif
        std::this_thread::sleep_for(std::chrono::milliseconds(1));
    }
    g_hosted_thread.join();
    h->teardown();
    delete h;
    g_stop = false;
}

// --inproc-test=N IN.mid OUT.wav [nvlive's options]: a live host opened and played
// (its blocks rendered on a thread, as an app's audio would) while N as-heard
// renders run in this process one after another -- each written OUT.k.wav, and
// this process's resident memory said after each (a host let go leaves little)
#if defined(__linux__)
#include <malloc.h>
#endif
static long heap_mb()                       // (bytes allocated now, the allocator's own count)
{
#if defined(__GLIBC__)
    malloc_trim(0);
    struct mallinfo2 mi = mallinfo2();
    return (long)((mi.uordblks + mi.hblkhd) >> 20);
#else
    return -1;
#endif
}
static long rss_mb()
{
    long kb = 0;
    if (FILE *f = fopen("/proc/self/status", "r")) {
        char ln[256];
        while (fgets(ln, sizeof ln, f))
            if (!strncmp(ln, "VmRSS:", 6))
                kb = atol(ln + 6);
        fclose(f);
    }
    return kb / 1024;
}
static int inproc_test(int argc, char **argv, int n)
{
    std::vector<std::string> a;
    for (int i = 0; i < argc; i++)
        if (strncmp(argv[i], "--inproc-test=", 14))
            a.push_back(argv[i]);
    if (a.size() < 4)
        return 2;
    const std::string mid = a[2], out = a[3];
    std::vector<char *> lav = {&a[0][0], &a[1][0]};
    std::string c1 = "--cpu", c2 = "--messenger-out=none", c3 = "--fresh";
    lav.push_back(&c1[0]);
    lav.push_back(&c2[0]);
    lav.push_back(&c3[0]);
    char err[256] = {};
    nv_host *live = nv_host_open_args((int)lav.size(), lav.data(), err, sizeof err);
    if (!live) {
        fprintf(stderr, "inproc: the live host refused: %s\n", err);
        return 2;
    }
    nv_host_start(live);
    std::atomic<bool> done{false};
    std::atomic<long> blocks{0};
    std::thread audio([&]() {
        const int blk = nv_host_block(live);
        std::vector<float> L(blk), R(blk);
        while (!done) {
            nv_host_render(live, L.data(), R.data(), blk);
            blocks++;
            std::this_thread::sleep_for(std::chrono::milliseconds(1));
        }
    });
    {
        const long hp = heap_mb();
        fprintf(stderr, "inproc: before, %ld MB resident, %ld MB allocated\n", rss_mb(), hp);
    }
    int rc = 0;
    for (int k = 0; k < n && rc == 0; k++) {
        const std::string o = out.substr(0, out.size() - 4) + "." + std::to_string(k) + ".wav";
        std::vector<std::string> t = {a[0], a[1], "--test", mid, o, "--programs", "--cpu", "--messenger-out=none"};
        for (size_t i = 4; i < a.size(); i++)
            t.push_back(a[i]);
        std::vector<char *> tv;
        for (auto &x : t)
            tv.push_back(&x[0]);
        std::thread stopper;
        const char *sm = getenv("NV_INPROC_STOP_MS");
        if (k == 0 && sm)                       // (the first render stopped partway: the next must be whole)
            stopper = std::thread([sm]() {
                std::this_thread::sleep_for(std::chrono::milliseconds(atol(sm)));
                nv_live_render_stop();
            });
        rc = nv_live_render_test((int)tv.size(), tv.data());
        if (stopper.joinable())
            stopper.join();
        if (k == 0 && sm && rc == -2)
            rc = 0;                             // (stopped, as asked)
        const long hp = heap_mb();
        fprintf(stderr, "inproc: render %d -> %s: rc %d, %ld MB resident, %ld MB allocated, the live host %ld blocks on\n", k,
                o.c_str(), rc, rss_mb(), hp, blocks.load());
    }
    done = true;
    audio.join();
    fprintf(stderr, "inproc: g_stop %d (the live host's: untouched)\n", g_stop ? 1 : 0);
    return rc;
}

// THE SOUND DATA PACKED (examples/nvx_pack.py's sound.nvz, native/nvz.h): an
// export named NAME.nvz is unpacked once into the cache (NV_NVZ_CACHE, else
// $XDG_CACHE_HOME/clavitone/sound or ~/.cache/..., a Mac's ~/Library/Caches/
// Clavitone/sound), its live.nvx played and its file.nvx the Files card's
// best quality (unless --file-export names another) -- the files the engine
// has always read, their zeros holes
static bool unpacked_args(int &argc, char **&argv)
{
    static std::vector<std::string> keep;
    static std::vector<char *> av;
    const std::string ex = argc > 1 ? argv[1] : "";
    if (ex.size() < 4 || ex.compare(ex.size() - 4, 4, ".nvz") != 0)
        return true;
    std::string root;
    if (const char *c = getenv("NV_NVZ_CACHE"))
        root = c;
    else {
        const char *hm = getenv("HOME");
#if defined(__APPLE__)
        root = std::string(hm ? hm : "/tmp") + "/Library/Caches/Clavitone/sound";
#else
        const char *xc = getenv("XDG_CACHE_HOME");
        root = xc && *xc ? std::string(xc) + "/clavitone/sound" : std::string(hm ? hm : "/tmp") + "/.cache/clavitone/sound";
#endif
    }
    const nvz::Result R = nvz::unpack(ex, root);
    fprintf(stderr, "nvlive: %s\n", nvz::say(R).c_str());
    if (!R.ok || !R.paths.count("live.nvx"))
        return false;
    bool fx = false;
    for (int i = 2; i < argc; i++)
        fx = fx || !strncmp(argv[i], "--file-export", 13);
    keep.push_back(R.paths.at("live.nvx"));
    if (!fx && R.paths.count("file.nvx"))
        keep.push_back("--file-export=" + R.paths.at("file.nvx"));
    av.push_back(argv[0]);
    av.push_back(&keep[0][0]);
    if (keep.size() > 1)
        av.push_back(&keep[1][0]);
    for (int i = 2; i < argc; i++)
        av.push_back(argv[i]);
    av.push_back(nullptr);
    argc = (int)av.size() - 1;
    argv = av.data();
    return true;
}

int main(int argc, char **argv)
{
    if (!unpacked_args(argc, argv))
        return 1;
    for (int i = 1; i < argc; i++)
        if (!strncmp(argv[i], "--inproc-test=", 14))
            return inproc_test(argc, argv, atoi(argv[i] + 14));
    return live_main(argc, argv, false);
}
