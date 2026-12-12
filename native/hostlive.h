// hostlive.h -- THE LIVE HOST's internals (host step 2e): nvlive's struct
// nv_host and what it stands on, shared by libnative's host.cpp (open, a
// block) and nvlive.cpp (the --test runner, the devices, the panel) while
// host.h's C API grows over it. The statics both sides read are single
// (inline): the audio thread's busy_since the guard reads, g_stop, g_msgr_blk.
#ifndef NV_HOSTLIVE_H
#define NV_HOSTLIVE_H
#include <algorithm>
#include <climits>
#include <array>
#include <atomic>
#include <chrono>
#include <deque>
#include <cmath>
#include <csignal>
#include <cstdio>
#include <cstdlib>
#include <cerrno>
#include <cstring>
#include <dlfcn.h>
#include <fcntl.h>
#include <condition_variable>
#include <functional>
#include <map>
#include <set>
#include <sched.h>
#include <spawn.h>
#include <sys/resource.h>
#ifdef __APPLE__
#include <mach/mach.h>
#include <mach/mach_time.h>
#include <mach/thread_policy.h>
#include <pthread.h>
#else
#include <sys/syscall.h>
#endif
#include <sys/wait.h>
#include <memory>
#include <mutex>
#include "lfqueue.h"
#include "rtsem.h"
#include "rubfill.h"
#include <string>
#include <thread>
#include <unistd.h>
#include <vector>

#include "ump.h"
#include "panel.h"
#include "session.h"
#include "organlib.h"
#include "pycompat.h"
#include "eucseq.h"

// THE SEQUENCER's state as JSON (the session's "seq", the seq call's): lanes
// [key, steps, hits, rot, vel, accent, mute, nudge, drift]; a missing field its default's
namespace nv {
inline sess::J seq_json(const Seq &s)
{
    sess::J o = sess::obj();
    o.o["on"] = sess::integer(s.on);
    o.o["bpm"] = sess::real(s.bpm);
    o.o["spb"] = sess::integer(s.spb);
    o.o["swing"] = sess::real(s.swing);
    o.o["ch"] = sess::integer(s.ch);
    sess::J ls = sess::arr();
    for (const SeqLane &l : s.lane) {
        sess::J e = sess::arr();
        for (int v : {l.key, l.steps, l.hits, l.rot, l.vel, l.accent, l.mute, l.nudge, l.drift})
            e.a.push_back(sess::integer(v));
        ls.a.push_back(e);
    }
    o.o["lanes"] = ls;
    return o;
}
inline void seq_from(Seq &s, const sess::J &o)
{
    if (!o.is(sess::J::OBJ))
        return;
    if (const sess::J *x = o.get("bpm"))
        s.bpm = x->d(s.bpm);
    if (const sess::J *x = o.get("spb"))
        s.spb = (int)x->i(s.spb);
    if (const sess::J *x = o.get("swing"))
        s.swing = x->d(s.swing);
    if (const sess::J *x = o.get("ch"))
        s.ch = std::max(0, std::min(15, (int)x->i(s.ch)));
    if (const sess::J *ls = o.get("lanes"); ls && ls->is(sess::J::ARR))
        for (size_t i = 0; i < ls->a.size() && i < (size_t)SEQ_LANES; i++) {
            const sess::J &e = ls->a[i];
            if (!e.is(sess::J::ARR) || e.a.size() < 7)
                continue;
            SeqLane &l = s.lane[i];
            l.key = (int)e.a[0].i(l.key);
            l.steps = (int)e.a[1].i(l.steps);
            l.hits = (int)e.a[2].i(l.hits);
            l.rot = (int)e.a[3].i(l.rot);
            l.vel = (int)e.a[4].i(l.vel);
            l.accent = (int)e.a[5].i(l.accent);
            l.mute = (int)e.a[6].i(l.mute);
            if (e.a.size() >= 9) {
                l.nudge = (int)e.a[7].i(l.nudge);
                l.drift = (int)e.a[8].i(l.drift);
            }
        }
    seq_patterns(s);
}
}  // namespace nv

extern "C" {
void *nv_midi_read(const uint8_t *buf, long long len, int *err);
int nv_midi_master(void *p);
int nv_midi_banked(void *p);
unsigned nv_midi_stamped(void *p, double stamp_s, double share);
void nv_part_stamped(void *h, unsigned mask);
int nv_midi_sysex(void *p, int i, uint8_t *out, int cap);
void nv_part_sysex(void *h, const uint8_t *d, int n);
int nv_part_mpe_member(void *h, int ch);
int nv_part_mpe_zones(void *h);
int nv_part_take_reset(void *h);
void nv_part_vel_standard(void *h, int on);
int nv_part_vel_standard_get(void *h);
void nv_part_mts_ref(void *h, int note, double hz);
void nv_tcache_set_gm2(void *h, int on);
void nv_tcache_set_var(void *h, int v);
int nv_tcache_var(void *h);
int nv_tcache_add(void *h, int program, int note, int bucket, int speed, long long *bytes);
int nv_tcache_slots(void *h, int *nb, int *sp);
int nv_tcache_has(void *h, int note, int bucket, int speed);
void nv_part_late(void *h, int on);
void nv_part_rotary(void *h, int pi, int mode, double sep);
int nv_part_rotary_get(void *h, int pi, double *out);
void nv_part_stand_in(void *h, double ms);
int nv_part_asks(void *h, void **cache, int *prog, int *drums, int *note, int *bucket, int *axis, int cap);
void nv_part_late_counts(void *h, long *out);
int nv_drum_axis(int pitch, int pan);
int nv_tcache_build_var(void *h, int program, int note, int bucket, int nb, int axis);
int nv_drum_axis_ud(int pitch, int pan, const int *ud, int uset);
int nv_tcache_build_var_ud(void *h, int program, int note, int bucket, int nb, int axis, int pitch, int pan,
                           const int *ud);
void nv_live_vars(int nent, const int *nls, const int *ls, const double *trim, const int *gs, const int *gm2,
                  int nslot, const OrganSpec *const *so, const int *soff, const OrganSpec *const *sog,
                  long long kn);
void nv_midi_free(void *p);
double nv_midi_total(void *p);
void nv_midi_map_kits(const int *ids, int n);
void nv_midi_map_kits_play(int on);
int nv_midi_display_n(void *p);
const uint8_t *nv_midi_display(void *p, int i, int *n, double *t);
int nv_midi_n_events(void *p);
void nv_midi_event(void *p, int i, int *iv, double *t);
double nv_midi_event_x(void *p, int i);
void *nv_tcache_new(const NoteClass *const *K, const NoteIn *tmpl, const double *freq, const double *trim,
                    const int *kind, const int *fin, double scale, double full_db_s, double residual, double beta,
                    long long blk, double ring_floor, double ring_max, double knee_db, double ln10_20,
                    double xdec_nepers, double SR);
long nv_tcache_warm(void *h, int program, int lo, int hi, int nb, const int *speeds, int nsp);
long nv_tcache_warm_p(void *h, int program, int lo, int hi, int nb, const int *speeds, int nsp, long *done);
long long nv_tcache_sample(void *h, int program, int note, int bk, int q, int nb, const int *speeds, int nsp);
long nv_tcache_warm_b(void *h, int program, int lo, int hi, int nb, const int *speeds, int nsp, long *done,
                      unsigned oct, long long limit, long long *bytes);
void nv_tcache_kits(void *h, const double *f0, const double *seat, const unsigned long long *choke,
                    const int *skind, const double *spar, double oneshot_floor_db);
void nv_part_drums(void *h, int program, const unsigned long long *choke);
void nv_part_program(void *h, int program);
void nv_part_drone_patch(void *h, int pi, void *cache, int nbuckets, int speed);
void nv_part_toggle_stop(void *h, int pi, int rank, long long n0);
void nv_part_post_stops(void *h, int pi, long long word);
int nv_part_drawn(void *h, int pi, char *out, int cap);
void nv_part_set_drawn(void *h, int pi, const char *want, int n);
void nv_part_chanstate(void *h, double *out);
// THE CHANNELS CARD's state of each channel: NV_CV_N doubles a channel (nv.h's NV_CV_*)
void nv_part_chanview(void *h, double *out);
void nv_part_metronome(void *h, int pi, double bpm, int ring);
void nv_part_seq(void *h, const nv::Seq *s, long long n0);
long nv_part_seq_pos(void *h);
void nv_part_seq_lane_pos(void *h, long *out);
void nv_part_hits_out(void *h, std::atomic<unsigned> *ctr, unsigned char *vel);
int nv_part_synth_get(void *h, int pi, int layer, double *pn, char *own);
int nv_part_synth_set(void *h, int pi, int layer, int knob, double v);
void nv_part_synth_forget(void *h, int pi, int layer, int knob);
void nv_part_synth_set_later(void *h, int pi, int layer, int knob, double v);
int nv_part_synth_send(void *h, int pi);
void nv_part_patch_touch(void *h, int pi, int fixed);
void nv_part_drive(void *h, int pi, double v);
void nv_part_drive_later(void *h, int pi, double v);
int nv_part_drive_get(void *h, int pi, double *out);
int nv_part_amp_get(void *h, int pi, double *out);
long nv_part_amp_seq(void *h);
int nv_part_patch_touch_sensitive(void *h, int pi);
void nv_part_switches(void *h, int ch, int *out);
int nv_part_pedal(void *h, int ch);
void nv_part_set_drawn_names(void *h, int pi, const char *const *names, int n);
void nv_part_efx(void *h, const double *X, double SR);
void nv_part_place3d(void *h, const double *q);
int nv_part_efx_state(void *h, int *o, int cap, const char **why);
long nv_part_efx_rev(void *h);
void *nv_part_new(void *cache, long long pid, double level_db, int nbuckets, int speed, int damper_pedal,
                int soft_drop, int soft_top, double rate, double retrigger, long cap, double headroom,
                const double *pan_tab, double pan_beta);
void nv_part_event(void *h, int type, int ch, int a, int b);
void nv_part_event_x(void *h, int type, int ch, int a, int b, double x);
void nv_part_block(void *h, long long n0, long long blk);
void nv_part_moog_kernel(void *h, void *pcells, void *srows, void *crows);
void nv_part_render(void *h, long long n0, long frames, float *L, float *R, float *SL, float *SR, void *sv, void *sx,
                  void *sd, long long blk, double master_gain);
void nv_part_damper(void *h, double full_db_s, double residual, double knee_db, double beta, double ln10_20);
void nv_part_press_db(void *h, double db);
void nv_moog_tables(const double *t);
void nv_part_messenger(void *h, void (*send)(void *, const uint8_t *, int), void *ctx, double bend);
void nv_part_detune_wheel(void *h, int on);
void nv_part_gs_eq(void *h, int on, double lo_f, double hi_f, double lo_g, double hi_g, unsigned off);
void nv_part_gs_seen(void *h);
void nv_part_gs_chorus(void *h, int addr, int v);
void nv_part_gs_delay(void *h, int addr, int v);
int nv_part_gs_fx(void *h, int *cho, int *dly);
void nv_room_inline(int on);
void nv_part_gpu_depth(void *h, int depth);
void nv_part_gpu_span(void *h, long span);
long long nv_part_out_lag(void *h);
int nv_part_extend(void *h, long long pos, int frames, float *L, float *R, int first, int look, float *Lx, float *Rx);
int nv_part_cmx(void *h, int ch, int *src, int *col, double *dep, int max, int *cc);
int nv_part_chan_cc(void *h, int ch, int cc);
void nv_part_gs_chorus_reset(void *h, int gm1);
void nv_part_leslie(void *h, const double *L, int n);
void nv_part_scan(void *h, const double *X, long n);
void nv_part_scan_async(void *h);
void nv_part_busy_test(void *h, int n);
void nv_part_stop_workers(void *h);
void nv_part_free(void *h);
// THE FILES CARD's AUDIO PLAYER (audioplay.cpp): a file beside what is played
void *nv_aplay_new(double out_sr);
void nv_aplay_free(void *p);
int nv_aplay_open(void *p, const char *path, char *err, int cap);
void nv_aplay_close(void *p);
void nv_aplay_play(void *p, int on);
void nv_aplay_seek(void *p, double s);
void nv_aplay_level(void *p, double db);
void nv_aplay_state(void *p, double *at, double *len, int *playing, double *sr, int *ch, double *level_db);
const char *nv_aplay_path(void *p);
void nv_aplay_mix(void *p, float *L, float *R, long n);
void nv_part_rt_prepare(void *h, long frames);
void nv_part_busy_stats(void *h, long *out);
void nv_part_amp_async(void *h);
void nv_tcache_leslie(void *h, const double *L, int n);
void nv_tcache_spectra(void *h, const double *sp, int n);
int nv_tuning_table(const char *name, int ref_note, double ref_hz, double *out, int *have);
int nv_raga_info(const char *spec, double sa_hz, double *out, int *have, int *sa_note, double *sw, int *nsw);
extern "C" const char *nv_raga_system_name(int i);
extern "C" const char *nv_raga_name(int i, int *n, const int **idx);
void nv_tcache_set_raga(void *h, int sa, const double *sw, int nsw);
void nv_part_room(void *h, void *cn, void *cp, void *cf, const float *ir, long n, const float *mir, long m, int frames);
void *nv_room_new(void *cn, void *cp, void *cf, const float *ir, long n, const float *mir, long m, int frames);
void nv_part_room_set(void *h, void *room, long long frames);
void nv_part_conv(void *h, void *cn, void *cp, void *cf);
void nv_part_room_reap(void *h);
void nv_part_cache_retire(void *h, void *cache, const void *const *ts, long n);
int nv_part_cache_reap(void *h);
int nv_part_cache_retiring(void *h);
long nv_part_misses(void *h);
void nv_tcache_free(void *h);
long long nv_tcache_bytes(void *h);
void nv_tcache_shape(void *h, long *ntmpl, long long *rows);
long nv_tcache_templates(void *h, const void **out, long cap);
long nv_tcache_room_q(void *h, double *out, long cap);
long nv_room_tail_ir(const double *sp, const double *bq, int has_bq, int sr, int seed, double **out);
long nv_room_tail_modes(const double *sp, const double *bq, int has_bq, int sr, double **out, int *nmodes);
long nv_room_tail_device(const double *sp, const double *dv, const double *bq, int has_bq, int sr, double **out,
                         double ts, double dfb);
void nv_room_spec_scale(double *sp, double ts);
void nv_room_tail_free(double *p);
void nv_part_post(void *h, double thresh, double bend_range, double mod_cents);
void nv_part_output(void *h, long long n0, long frames, float *L, float *R, void *sv, void *sx, void *sd,
                  long long blk, double master_gain);
void *nv_rt_new();
void nv_rt_add(void *h, int src, int arg, int dst, int keep, int channel, int latch, int press);
int nv_rt_feed(void *h, int type, int ch, int a, int b, int *out, int cap);
void nv_part_gpu(void *h, void *vb, void *vbd, void *vds, void *vs, void *vz, void *cl, long gpu_min, int nthr);
void nv_part_gpu_min(void *h, long gpu_min);
void nv_part_voice_max(void *h, long n);
void nv_part_cull(void *h, int on);
void nv_part_cpu_threads(void *h, int n);
void nv_part_cpu_remake(void *h);              // (the render thread moved: CPU THREADS' team made again beside it)      // (THIS DEVICE's CPU THREADS: 1 to 16)
long nv_part_cpu_split(void *h);               // (blocks made on more than one thread)
void nv_part_drop_db(void *h, double db);   // (THIS DEVICE's DROP PARTIALS BELOW: dB under the loudest, at the voice cap)
long nv_part_room_freed(void *h);         // (THIS DEVICE's SILENT PARTIALS: a Moog note's silent slots freed)
long nv_part_culled(void *h);
void nv_gpu_fast(int on);                   // (gpu.cpp: GPU MATH FAST -- before the GPU is opened)
int nv_gpu_spl_get(void);                  // (...and what is in force once it is open: Metal's may be fewer)
void nv_gpu_spl(int n);                     // (gpu.cpp: GPU SAMPLES PER THREAD -- before the GPU is opened)     // (THIS DEVICE's MOST VOICES: 0 no limit)
// the Moog extensions' kernels: synth_voice_moogx, the GPU build's voice_block, voice_damp_set, voice_moogx_set
void nv_part_moogx(void *h, void *smx, void *vbm, void *vmd, void *vmm);
void nv_part_spectra(void *h, const double *sp, int n, void *scone);
void nv_part_rotor(void *h, int pi, int v);
int nv_part_spectra_fast(void *h);
void nv_part_set_spectra_fast(void *h, int fast);
int nv_part_couplers(void *h, int pi);
void nv_part_set_couplers(void *h, int pi, int v, long long n0);
// the maps' own drum sets: their keys' region of K, how many (live.cpp's) and the song's
void nv_tcache_mapk(int base, int n, const int *ids);
// a melodic cache's drum sets' tables, for a note that borrows a kit key's strokes
void nv_tcache_stroke_kits(void *h, const double *f0, const double *seat, const unsigned long long *choke,
                           const int *skind, const double *spar);
void nv_song_mapk_base(int base);
// the Sound Canvas's display now: its text, how long shown, its page's dots
int nv_part_display(void *h, char *text, double *text_age, int *page, unsigned char *rows);
void nv_part_pipeline(void *h, int on);
void nv_part_outs(void *h, int n, const signed char *of);
const float *nv_part_out(void *h, int g, int right);
int nv_part_add_patch(void *h, void *cache, long long pid, double level_db, int nbuckets, int speed, int damper_pedal,
                    int soft_drop, int soft_top, int drums, int program, const unsigned long long *choke, int channel,
                    unsigned excl, int lo, int hi, int transpose);
void nv_part_patch_range(void *h, int i, int channel, unsigned excl, int lo, int hi, int transpose);
void nv_part_patch_keyboards(void *h, int i, int n, const int *chs);    // an organ console's keyboards' channels
void nv_part_patch_hidden(void *h, int i, int on);    // a keyboard part's own patch: no key reaches it
void nv_part_patch_level(void *h, int i, double level_db, int muted);
void nv_part_patch_gone(void *h, int i, long long n0);
int nv_part_on_gpu(void *h);
void nv_part_gpu_ms(void *h, double *out);
void nv_part_reg_async(void *h);
void nv_part_reg_choirs(void *h, int nchoir, const long *bridges, double cross, int nbuff, const int *buffs);
void nv_part_reg_keys(void *h, const NoteClass *k);
void nv_part_swap_bank_keys(void *h, const NoteClass *k);
void nv_part_swap_bank(void *h, const StringMode *modes, int M, const double *k6, int top, int pedals, const int *note,
                     int nchoir, const long *cbr, double cross, int nbuff, const int *buffs);
void nv_part_swap(void *h, int pi, void *cache, int program, int drums, int nbuckets, int speed, int damper_pedal,
                int soft_drop, int soft_top, int detune_wheel, const unsigned long long *choke, const int *reg_note);
void nv_part_set(void *h, int what, double v);
void nv_part_stats(void *h, double *out);
void nv_part_panic(void *h, long long n0);
void nv_part_reset(void *h, long long n0);
void nv_part_conv_reset(void *fn);
void nv_rt_del(void *h, int i);
long nv_part_govern(void *h, double ms, double budget_ms, long long n);
long nv_part_partials_shed(void *h);
long nv_part_dropped(void *h);
void *nv_cl_new(const char *dir, const int *sizes, char *err, int errlen);
const char *nv_cl_api(void *h);
void nv_part_register(void *h, const StringMode *modes, int M, double kappa, double knock, double fall, double fl,
                    int top, double beta, int pedals, double rel, double full_db_s, double residual, double ln10_20,
                    long long blk, const int *reg_note);
}

#include "hostint.h"
using namespace nvh;

// A RAW MIDI DEVICE opened, closed, there or not: a /dev/snd/midiCxDy file
// on Linux; on macOS a CoreMIDI source and its destination (macio.h:
// "coremidi:N", one end of a socket pair), read and written as the file is
#ifdef __APPLE__
#include "macio.h"
#include "outring.h"
#endif
#ifdef __ANDROID__
#include "androidio.h"
#endif
inline int midi_open(const std::string &path, int flags)
{
#ifdef __APPLE__
    if (!path.compare(0, 9, "coremidi:"))
        return macio::open(path, flags);
#endif
#ifdef __ANDROID__
    if (!path.compare(0, 6, "amidi:"))
        return androidio::midi_open(path, flags);
#endif
    return ::open(path.c_str(), flags);
}
inline int midi_close(int fd)
{
#ifdef __APPLE__
    return macio::close(fd);
#elif defined(__ANDROID__)
    return androidio::midi_close(fd);
#else
    return ::close(fd);
#endif
}
inline bool midi_exists(const std::string &path)
{
#ifdef __APPLE__
    if (!path.compare(0, 9, "coremidi:"))
        return macio::exists(path);
#endif
#ifdef __ANDROID__
    if (!path.compare(0, 6, "amidi:"))
        return androidio::midi_exists(path);
#endif
    return access(path.c_str(), R_OK) == 0;
}

// A MESSENGER's OUTPUT (live.open_messenger): what the audio thread queues,
// written to the raw MIDI device by a thread of its own -- or, in --test,
// logged with the block it was sent in (g_msgr_blk)
inline std::atomic<long long> g_msgr_blk{0};
struct MsgrOut {
    std::atomic<int> fd{-1};
    FILE *log = nullptr;
    std::mutex mu;
    std::condition_variable cv;
    std::vector<uint8_t> q;
    bool started = false;
    // FOUND BY ITSELF (live.messenger_watch): the device it is on, its name,
    // what it answered to MIDI's Device Inquiry -- read by the panel's thread
    std::string path, name, ident;
    static void send(void *ctx, const uint8_t *b, int n)
    {
        MsgrOut *o = (MsgrOut *)ctx;
        if (o->log) {
            fprintf(o->log, "%lld", g_msgr_blk.load());
            for (int i = 0; i < n; i++)
                fprintf(o->log, " %d", b[i]);
            fprintf(o->log, "\n");
            return;
        }
        if (o->fd.load() < 0)
            return;                                 // (none plugged in: nothing kept for it)
        {
            std::lock_guard<std::mutex> lk(o->mu);
            o->q.insert(o->q.end(), b, b + n);
        }
        o->cv.notify_one();
    }
    void start()
    {
        if (started)
            return;
        started = true;
        std::thread([this] {
            for (;;) {
                std::vector<uint8_t> w;
                {
                    std::unique_lock<std::mutex> lk(mu);
                    cv.wait(lk, [this] { return !q.empty(); });
                    w.swap(q);
                }
                const int f = fd.load();
                size_t off = 0;
                while (f >= 0 && off < w.size()) {
                    ssize_t r = ::write(f, w.data() + off, w.size() - off);
                    if (r < 0 && errno != EINTR && errno != EAGAIN) {
                        drop();                     // (unplugged: let it go; the watcher finds it again)
                        break;
                    }
                    if (r <= 0)
                        break;              // (a message lost: never the audio thread's wait)
                    off += (size_t)r;
                }
            }
        }).detach();
    }
    void drop()
    {
        const int f = fd.exchange(-1);
        if (f >= 0)
            midi_close(f);
        std::lock_guard<std::mutex> lk(mu);
        q.clear();
        path.clear();
        name.clear();
        ident.clear();
    }
    std::string where()
    {
        std::lock_guard<std::mutex> lk(mu);
        return name.empty() ? path : name;
    }
};

// WHAT AN OUTPUT SAYS OF ITSELF (the Setup card's THIS DEVICE: Alsa::stats), where it can
struct OutStats {
    unsigned rate = 0;
    int burst = 0, device_frames = 0, capacity = 0, callback_max = 0;
    bool low_latency = false;
    long long fill = 0;         // the queue's target now, frames
    long long floor = 0;        // the least that target can be with the device's buffer as it is, frames (0: not told)
    long long low = -1;         // the least left as the device asked, this second and the last (frames; -1 none yet)
    long dry = 0;               // callbacks the queue could not fill
    long xruns = -1;            // the device's own underruns (under 0: not told)
};

// ALSA's PCM, loaded at run time: the five calls a blocking writer needs
#if defined(__APPLE__) || defined(__ANDROID__)
// (macOS: the same calls over CoreAudio's default output -- macio::Audio;
// Android: over AAudio -- androidio::Audio)
struct Alsa {
    void *pcm = nullptr;
#ifdef __APPLE__
    macio::Audio au;
#else
    androidio::Audio au;
#endif
    unsigned frames = 128;                      // (the block: the ring's least, the device buffer's)
    // "null" (--device=null, ALSA's null PCM): nothing heard, the writes kept
    // to the clock as a device would (the tests' silent output)
    bool null_dev = false;
    unsigned null_rate = 48000;
    long long null_frames = 0;
    std::chrono::steady_clock::time_point null_t0;
    // "host" (--device=host, the Audio Unit's: nvlive.cpp's nv_live_hosted_take): NO DEVICE OF
    // OURS -- the queue alone, read by the host's render call as a device's callback reads it.
    // Its target moves while it plays (the card's AUDIO BUFFER), and is never under the most a
    // render has asked and a block (a queue shorter than one render's worth is dry every time).
    bool host_dev = false;
    nv::OutRing hq;
    unsigned host_asked_us = 0;
    int host_floor_n = 0;                       // (the most a render had asked when the target was last set)
    size_t host_floor() const { return (size_t)host_floor_n + (size_t)frames; }
    // SEVERAL TRACKS ON THE ONE ENGINE (the engine's separate outputs, nv_host::outs_set): a
    // queue for each group (hg, a part's own number), each read by its own unit's render call;
    // hg_n over 0: these are written (put_groups), not hq. THE LOOP's CLOCK is every track
    // that is being read: a block is written to all of them once each has room, so they stay
    // in step, sample for sample. A track the host has stopped reading (hg_seen older than a
    // few renders) is left out -- never waited on -- and marked stale: what it still held is
    // let go at its next take. A track that begins is given silence up to where the others
    // stand, by the host's own sample times where the takes carry them (hg_end).
    static const int HG = 16;
    nv::OutRing hg[HG];
    // THE ENGINE's FRAME OF A QUEUE's FRAME: (a queue's count of frames written) + off is the
    // engine's own frame of that sample -- marked by the loop after each write (host_mark), the
    // same from write to write but for a held moment or time returned. A unit stamps a note by
    // it (nvlive.cpp's nv_live_hosted_when): the note's place in the host's buffer, kept.
    std::atomic<long long> host_off{0}, hg_off[HG];
    void host_mark(long long next)
    {
        host_off.store(next - (long long)hq.wr.load(std::memory_order_relaxed), std::memory_order_release);
        for (int g = 0; g < hg_n.load(std::memory_order_relaxed); g++)
            if (hg_alive[g])
                hg_off[g].store(next - (long long)hg[g].wr.load(std::memory_order_relaxed), std::memory_order_release);
    }
    std::atomic<long long> hg_seen[HG];         // (its last take, ns; 0: none yet)
    std::atomic<long long> hg_end[HG];          // (the host's sample time its last take ended at, engine frames; -1: not told)
    std::atomic<bool> hg_stale[HG];
    char hg_alive[HG] = {};                     // (the writer's: as it last found them)
    std::atomic<int> hg_n{0};
    std::atomic<bool> hg_offline{false};        // (a bounce: every track waited for, however long its host takes)
    std::mutex hg_mu;
    std::condition_variable hg_cv;
    static long long hg_now()
    {
        return std::chrono::duration_cast<std::chrono::nanoseconds>(std::chrono::steady_clock::now().time_since_epoch()).count();
    }
    int host_max_n() const
    {
        int m = hq.max_n.load(std::memory_order_relaxed);
        for (int g = 0; g < HG; g++)
            m = std::max(m, hg[g].max_n.load(std::memory_order_relaxed));
        return m;
    }
    // (the loop's, between two blocks: n groups from here on -- 0: the one queue again)
    void groups(int n)
    {
        n = std::max(0, std::min((int)HG, n));
        for (int g = 0; g < HG; g++)
            if (!hg_alive[g] || g >= n) {
                hg_alive[g] = false;
                hg_stale[g].store(true, std::memory_order_release);
            }
        hg_n.store(n, std::memory_order_release);
    }
    // THE UNIT's RENDER CALL for group g: n frames (when: the host's sample time of the first, in
    // engine frames, or -1)
    void take_group(int g, float *out, int n, long long when)
    {
        hg_seen[g].store(hg_now(), std::memory_order_release);
        hg_end[g].store(when >= 0 ? when + n : -1, std::memory_order_release);
        if (hg_stale[g].exchange(false, std::memory_order_acq_rel)) {
            // (left out a while: what it held is old -- let go, the writer brings it level again)
            hg[g].rd.store(hg[g].wr.load(std::memory_order_acquire), std::memory_order_release);
            memset(out, 0, (size_t)n * 2 * sizeof(float));
            if (n > hg[g].max_n.load(std::memory_order_relaxed))
                hg[g].max_n.store(n, std::memory_order_relaxed);
        } else {
            hg[g].take(out, n);
        }
        hg_cv.notify_one();
    }
    // THE LOOP's: n frames to every group -- group g's interleaved at src + 2 g stride
    long put_groups(const float *src, size_t stride, unsigned long n)
    {
        const int G = hg_n.load(std::memory_order_relaxed);
        bool x = false;
        for (int g = 0; g < G; g++)
            x = hg[g].xrun.exchange(false, std::memory_order_acq_rel) || x;
        if (x)
            return -EPIPE;
        unsigned long done = 0;
        while (done < n) {
            const long long now = hg_now();
            const bool off = hg_offline.load(std::memory_order_relaxed);
            size_t room = SIZE_MAX;
            int live = 0, ref = -1;
            size_t refq = 0;
            for (int g = 0; g < G; g++) {               // (a track already in step and still read: the one a new one is levelled to)
                const long long seen = hg_seen[g].load(std::memory_order_acquire);
                const long long dead = std::max<long long>(60000000LL, 3000000000LL * hg[g].max_n.load(std::memory_order_relaxed) / hg[g].rate);
                const bool al = seen && (off || now - seen < dead) && !hg_stale[g].load(std::memory_order_acquire);
                if (hg_alive[g] && !al)
                    hg_stale[g].store(true, std::memory_order_release);
                if (hg_alive[g] && al && (ref < 0 || hg[g].queued() > refq)) {
                    ref = g;
                    refq = hg[g].queued();
                }
                if (!al)
                    hg_alive[g] = false;
                else if (!hg_alive[g])
                    hg_alive[g] = 2;                    // (begins now: levelled below)
            }
            for (int g = 0; g < G; g++) {
                if ((int)hg_alive[g] == 2) {
                    // A TRACK BEGINS: silence up to where the others stand -- by the host's sample
                    // times where both carry them, else by when each was last read (within half a
                    // render of each other: the same render cycle)
                    hg_alive[g] = true;
                    if (ref >= 0) {
                        long long z = (long long)hg[ref].queued() - (long long)hg[g].queued();
                        const long long eg = hg_end[g].load(std::memory_order_acquire), er = hg_end[ref].load(std::memory_order_acquire);
                        const long long per = (long long)hg[ref].max_n.load(std::memory_order_relaxed);
                        if (eg >= 0 && er >= 0)
                            z += er - eg;
                        else if (std::llabs(hg_seen[g].load() - hg_seen[ref].load()) > 500000000LL * per / hg[ref].rate)
                            z -= per;
                        z = std::max<long long>(0, std::min<long long>(z, (long long)hg[g].fill.load() - (long long)hg[g].queued()));
                        size_t w = hg[g].wr.load(std::memory_order_relaxed);
                        for (long long i = 0; i < z; i++, w++) {
                            hg[g].ring[(w % hg[g].cap) * 2] = 0.0f;
                            hg[g].ring[(w % hg[g].cap) * 2 + 1] = 0.0f;
                        }
                        hg[g].wr.store(w, std::memory_order_release);
                    }
                }
                if (!hg_alive[g])
                    continue;
                live++;
                const size_t q = hg[g].queued(), f = hg[g].fill.load(std::memory_order_acquire);
                room = std::min(room, q < f ? f - q : (size_t)0);
            }
            if (!live || !room) {
                std::unique_lock<std::mutex> lk(hg_mu);
                hg_cv.wait_for(lk, std::chrono::milliseconds(1));
                continue;
            }
            const size_t k = std::min<size_t>(room, n - done);
            for (int g = 0; g < G; g++) {
                if (!hg_alive[g])
                    continue;
                const float *b = src + 2 * ((size_t)g * stride + done);
                size_t w = hg[g].wr.load(std::memory_order_relaxed);
                for (size_t i = 0; i < k; i++, w++) {
                    const size_t at = (w % hg[g].cap) * 2;
                    hg[g].ring[at] = b[2 * i];
                    hg[g].ring[at + 1] = b[2 * i + 1];
                }
                hg[g].wr.store(w, std::memory_order_release);
            }
            done += k;
        }
        return (long)n;
    }
    bool load() { return true; }
    int open(void **p, const char *name, int, int)
    {
        null_dev = name && !strcmp(name, "null");
        host_dev = name && !strcmp(name, "host");
        *p = &au;
        return 0;
    }
    int set_params(void *, int, int, unsigned, unsigned rate, int, unsigned latency_us)
    {
        if (null_dev) {
            null_rate = rate;
            null_frames = 0;
            null_t0 = std::chrono::steady_clock::now();
            return 0;
        }
        if (host_dev) {                         // (the ring a second long: the longest queue the card may ask is half that)
            host_asked_us = latency_us;
            host_floor_n = 0;
            hq.open((size_t)rate, std::max<size_t>((size_t)((double)latency_us * 1e-6 * rate), host_floor()), rate);
            for (int g = 0; g < HG; g++) {      // (the tracks' queues, all made here: none is made while one is read)
                hg[g].open((size_t)rate, hq.fill.load(), rate);
                hg_seen[g] = 0;
                hg_end[g] = -1;
                hg_stale[g] = false;
                hg_alive[g] = false;
            }
            return 0;
        }
        return au.set_params(rate, latency_us, frames);
    }
    long writei(void *, const void *buf, unsigned long n)
    {
        if (host_dev)
            return hq.put((const float *)buf, n);
        if (null_dev) {
            null_frames += (long long)n;
            std::this_thread::sleep_until(null_t0 + std::chrono::nanoseconds(null_frames * 1000000000LL / null_rate));
            return (long)n;
        }
        return au.writei((const float *)buf, n);
    }
    int recover(void *, int, int) { return 0; }
    // PANIC's (the player thread's): the output begun again with nothing queued -- the device's
    // stream itself where it can be (Android's closed and opened; CoreAudio's stopped and
    // started); the silent device's clock from now, so a writer that fell behind does not run
    // to catch it up
    int reset(void *)
    {
        if (null_dev) {
            null_frames = 0;
            null_t0 = std::chrono::steady_clock::now();
            return 0;
        }
        if (host_dev)                           // (the host's stream is the host's: nothing of ours to begin again)
            return 0;
        return au.restart();
    }
    int close(void *)
    {
        if (!null_dev && !host_dev)
            au.close();
        return 0;
    }
    const char *strerror(int e) { return ::strerror(-e); }
    // THE CARD's DEVICE SETTINGS, WHILE PLAYING (the player thread's): the queue's depth, the
    // device's own buffer, and what the device says of itself -- Android's (androidio.h: a
    // queue whose target moves). CoreAudio's ring is cut to its size at the open: false, from
    // the next start
    bool set_fill(unsigned latency_us, unsigned *eff_us)
    {
#ifdef __ANDROID__
        if (null_dev || !au.stream)
            return false;
        *eff_us = au.set_fill(latency_us);
        return true;
#else
        if (host_dev) {
            host_asked_us = latency_us;
            host_floor_n = host_max_n();
            // THE TARGET: a render's worth AND what was asked. A host takes its whole buffer at once
            // (512 frames where a device's callback takes a block or two), so what was asked is what
            // is LEFT after a take -- the time the engine may be late by, and what rubato's wait goes
            // by (measured with the target at the floor alone, 640 frames under 512-frame renders:
            // a held block ran the queue dry nearly every time, 148 dry in 153 holds).
            const size_t ask = std::max<size_t>((size_t)((double)latency_us * 1e-6 * hq.rate), (size_t)frames);
            const size_t f = hq.set_fill((size_t)host_floor_n + ask);
            for (int g = 0; g < HG; g++)
                hg[g].set_fill(f);
            *eff_us = (unsigned)((double)(f - std::min(f, (size_t)host_floor_n)) * 1e6 / hq.rate);
            return true;
        }
        (void)latency_us;
        (void)eff_us;
        return false;
#endif
    }
    // (a callback asked more than the queue's least allowed for -- Android's: set_fill again)
    bool floor_moved()
    {
#ifdef __ANDROID__
        return !null_dev && au.floor_moved();
#else
        return host_dev && host_max_n() > host_floor_n;
#endif
    }
    bool set_bursts(int n, int *frames_now)
    {
#ifdef __ANDROID__
        if (null_dev || !au.stream)
            return false;
        *frames_now = au.set_bursts(n);
        return true;
#else
        (void)n;
        (void)frames_now;
        return false;
#endif
    }
    bool stats(OutStats &s)
    {
#ifdef __ANDROID__
        if (null_dev || !au.stream)
            return false;
        s.rate = au.rate;
        s.burst = au.burst;
        s.device_frames = au.bufsz;
        s.capacity = au.capacity;
        s.callback_max = au.q.max_n.load(std::memory_order_relaxed);
        s.low_latency = au.low_latency;
        s.fill = (long long)au.q.fill.load(std::memory_order_relaxed);
        s.floor = (long long)au.floor_frames();
        s.low = au.q.low();
        s.dry = au.q.dry.load(std::memory_order_relaxed);
        s.xruns = au.xruns();
        return true;
#else
        if (host_dev) {
            s.rate = hq.rate;
            s.capacity = (int)hq.cap;
            s.callback_max = host_max_n();
            s.device_frames = s.callback_max;
            s.fill = (long long)hq.fill.load(std::memory_order_relaxed);
            s.floor = (long long)host_floor();
            s.low = hq.low();
            s.dry = hq.dry.load(std::memory_order_relaxed);
            if (const int G = hg_n.load(std::memory_order_relaxed)) {      // (several tracks: the worst of them)
                s.low = -1;
                s.dry = 0;
                for (int g = 0; g < G; g++) {
                    if (!hg_seen[g].load(std::memory_order_relaxed))
                        continue;
                    const long long l = hg[g].low();
                    if (l >= 0 && (s.low < 0 || l < s.low))
                        s.low = l;
                    s.dry += hg[g].dry.load(std::memory_order_relaxed);
                }
            }
            return true;
        }
        (void)s;
        return false;
#endif
    }
};
#else
struct Alsa {
    void *h = nullptr, *pcm = nullptr;
    int (*open)(void **, const char *, int, int);
    int (*set_params)(void *, int, int, unsigned, unsigned, int, unsigned);
    long (*writei)(void *, const void *, unsigned long);
    int (*recover)(void *, int, int);
    int (*close)(void *);
    const char *(*strerror)(int);

    bool load()
    {
        h = dlopen("libasound.so.2", RTLD_NOW);
        if (!h)
            return false;
        open = (int (*)(void **, const char *, int, int))dlsym(h, "snd_pcm_open");
        set_params = (int (*)(void *, int, int, unsigned, unsigned, int, unsigned))dlsym(h, "snd_pcm_set_params");
        writei = (long (*)(void *, const void *, unsigned long))dlsym(h, "snd_pcm_writei");
        recover = (int (*)(void *, int, int))dlsym(h, "snd_pcm_recover");
        close = (int (*)(void *))dlsym(h, "snd_pcm_close");
        strerror = (const char *(*)(int))dlsym(h, "snd_strerror");
        return open && set_params && writei && recover && close && strerror;
    }
    // PANIC's (the player thread's): the device prepared again, what it had queued let go
    int reset(void *p) { return recover(p, -32 /* EPIPE */, 1); }
    // (the card's device settings while playing: ALSA's buffer is set at the open -- from the next start)
    bool set_fill(unsigned, unsigned *) { return false; }
    bool floor_moved() { return false; }
    bool set_bursts(int, int *) { return false; }
    bool stats(OutStats &) { return false; }
};
#endif

inline std::atomic<bool> g_stop(false);
extern "C" char **environ;

// REAL-TIME, as live's rtsched.RtSched sets it by default (not pinned): the
// audio thread SCHED_RR at PRIO, under PipeWire's 20 -- directly when this
// user may, else through rtkit (the desktop's real-time broker, no sudo),
// which insists on RLIMIT_RTTIME: SIGXCPU at the soft limit, SIGKILL at the
// hard. THE GUARD: a thread waking every GUARD_MS that, finding a block
// running past STUCK_MS, puts the audio thread back on the desktop's
// scheduler -- a runaway block costs real-time, never the session; SIGXCPU
// does the same. rtkit's grants reset on fork, so the threads the audio
// thread starts (the GPU setup's OpenMP team) are not real-time; the
// register's worker is started before it is promoted, and is not either.
namespace rt {
// (Android: what rtkit() says when the thread got the most an app may have -- not an error,
//  and the render thread reads it to know it was raised: see rub_loop's keeping busy. Here,
//  before the systems part ways: host.cpp names it on each)
inline const char *const ANDROID_NICE_OK = "no real-time for an app on Android: this thread at nice -19";
const int PRIO = 18;                            // rtsched.PRIO
const long RTTIME_SOFT_US = 100000, RTTIME_HARD_US = 200000;
const int GUARD_MS = 25, STUCK_MS = 60;
const int RESET_ON_FORK = 0x40000000;           // SCHED_RESET_ON_FORK
inline std::atomic<long> tid(0);
inline std::atomic<long long> busy_since(0);    // steady_clock ns at the running block's start, 0 between
inline std::atomic<bool> promoted(false);
inline std::atomic<int> dropped(0);

inline long long now_ns()
{
    return std::chrono::duration_cast<std::chrono::nanoseconds>(std::chrono::steady_clock::now().time_since_epoch())
        .count();
}

#ifdef __APPLE__
// macOS: the audio thread on Mach's TIME-CONSTRAINT policy (CoreAudio's own
// for its I/O threads): each PERIOD it is owed COMPUTATION of CPU, done
// within CONSTRAINT -- a block's time, most of it (no rtkit, no rlimit: the
// kernel itself demotes a thread that overruns its claim). Back on the
// standard policy, as SCHED_OTHER. The guard below is the same.
inline std::atomic<unsigned> mach_tid(0);
inline double period_ms = 128.0 / 48000.0 * 1000.0;     // (the block's time: set_period)
inline void set_period(int frames, double rate) { period_ms = frames / rate * 1000.0; }

inline void demote()
{
    if (!promoted.exchange(false))
        return;
    thread_standard_policy_data_t sp{};
    thread_policy_set((thread_act_t)mach_tid.load(), THREAD_STANDARD_POLICY, (thread_policy_t)&sp,
                      THREAD_STANDARD_POLICY_COUNT);
    dropped++;
}

// the calling thread real-time; "" or why not (prio: Linux's; Mach's
// time-constraint policy has none)
inline std::string promote(int)
{
    mach_tid = (unsigned)pthread_mach_thread_np(pthread_self());
    mach_timebase_info_data_t tb;
    mach_timebase_info(&tb);
    const double ticks_per_ms = 1e6 * tb.denom / tb.numer;
    thread_time_constraint_policy_data_t pol;
    pol.period = (uint32_t)(period_ms * ticks_per_ms);
    pol.computation = (uint32_t)(period_ms * 0.75 * ticks_per_ms);
    pol.constraint = (uint32_t)(period_ms * ticks_per_ms);
    pol.preemptible = 1;
    if (thread_policy_set(mach_thread_self(), THREAD_TIME_CONSTRAINT_POLICY, (thread_policy_t)&pol,
                          THREAD_TIME_CONSTRAINT_POLICY_COUNT) != KERN_SUCCESS)
        return "the time-constraint policy refused";
    promoted = true;
    std::thread([] {
        while (!g_stop) {
            std::this_thread::sleep_for(std::chrono::milliseconds(GUARD_MS));
            long long b = busy_since.load();
            if (b && promoted.load() && now_ns() - b > (long long)STUCK_MS * 1000000)
                demote();
        }
    }).detach();
    return "";
}

// PANIC's: THE GUARDED THREAD REAL-TIME AGAIN, where the guard took it away (a block that ran
// past STUCK_MS cost it for the rest of the session: every block after it late beside whatever
// else the machine was doing). Called on that thread; true if it was given back
inline bool repromote()
{
    if (promoted.load() || !dropped.load())
        return false;
    mach_timebase_info_data_t tb;
    mach_timebase_info(&tb);
    const double ticks_per_ms = 1e6 * tb.denom / tb.numer;
    thread_time_constraint_policy_data_t pol;
    pol.period = (uint32_t)(period_ms * ticks_per_ms);
    pol.computation = (uint32_t)(period_ms * 0.75 * ticks_per_ms);
    pol.constraint = (uint32_t)(period_ms * ticks_per_ms);
    pol.preemptible = 1;
    if (thread_policy_set(mach_thread_self(), THREAD_TIME_CONSTRAINT_POLICY, (thread_policy_t)&pol,
                          THREAD_TIME_CONSTRAINT_POLICY_COUNT) != KERN_SUCCESS)
        return false;
    dropped = 0;
    promoted = true;
    return true;
}

// another thread on the time-constraint policy beside the guarded one (the Linux one's)
inline std::string promote_aux(int)
{
    mach_timebase_info_data_t tb;
    mach_timebase_info(&tb);
    const double ticks_per_ms = 1e6 * tb.denom / tb.numer;
    thread_time_constraint_policy_data_t pol;
    pol.period = (uint32_t)(period_ms * ticks_per_ms);
    pol.computation = (uint32_t)(period_ms * 0.75 * ticks_per_ms);
    pol.constraint = (uint32_t)(period_ms * ticks_per_ms);
    pol.preemptible = 1;
    return thread_policy_set(mach_thread_self(), THREAD_TIME_CONSTRAINT_POLICY, (thread_policy_t)&pol,
                             THREAD_TIME_CONSTRAINT_POLICY_COUNT) == KERN_SUCCESS ? "" : "the time-constraint policy refused";
}
#else
inline void set_period(int, double) {}

inline void demote()
{
    if (!promoted.exchange(false))
        return;
    sched_param p{};
    p.sched_priority = 0;
    sched_setscheduler((pid_t)tid.load(), SCHED_OTHER | RESET_ON_FORK, &p);
    dropped++;
}

inline void on_xcpu(int) { demote(); }

// rtsched.rtkit_promote: busctl, naming the pid, so it works from any process
inline std::string rtkit(long pid, long t, int prio)
{
#ifdef __ANDROID__
    // (no busctl, no D-Bus, and no real-time class for an app: AAudio's own thread is high
    //  priority, but the music is made on THIS one and the render thread, which ran at an
    //  ordinary app's priority beside everything else on the phone. The most an app may ask
    //  is a nicer place in the ordinary class -- asked, and said whether given)
    (void)pid; (void)prio;
    if (setpriority(PRIO_PROCESS, (id_t)t, -19) == 0)
        return ANDROID_NICE_OK;
    return std::string("no real-time for an app on Android; nice -19 refused: ") + strerror(errno);
#endif
    std::string a[] = {"busctl", "--system", "call", "org.freedesktop.RealtimeKit1",
                       "/org/freedesktop/RealtimeKit1", "org.freedesktop.RealtimeKit1",
                       "MakeThreadRealtimeWithPID", "ttu", std::to_string(pid), std::to_string(t),
                       std::to_string(prio)};
    std::vector<char *> argv;
    for (std::string &x : a)
        argv.push_back(&x[0]);
    argv.push_back(nullptr);
    posix_spawn_file_actions_t fa;
    posix_spawn_file_actions_init(&fa);
    posix_spawn_file_actions_addopen(&fa, 1, "/dev/null", O_WRONLY, 0);
    posix_spawn_file_actions_addopen(&fa, 2, "/dev/null", O_WRONLY, 0);
    pid_t c;
    int r = posix_spawnp(&c, "busctl", &fa, nullptr, argv.data(), environ);
    posix_spawn_file_actions_destroy(&fa);
    if (r != 0)
        return "no busctl";
    int st = 0;
    waitpid(c, &st, 0);
    return WIFEXITED(st) && WEXITSTATUS(st) == 0 ? "" : "rtkit refused";
}

// ANOTHER THREAD REAL-TIME beside the guarded one (rubato's render thread:
// it may run long by design -- the callback, guarded, is what must not):
// SCHED_RR at prio, and not the guard's; "" or why not. It must block at
// least every RTTIME_SOFT_US of running, or SIGXCPU demotes the guarded
// thread (rub_loop sleeps a moment when it has run long)
inline std::string promote_aux(int prio)
{
    sched_param p{};
    p.sched_priority = prio;
    if (sched_setscheduler(0, SCHED_RR | RESET_ON_FORK, &p) != 0)
        return rtkit((long)getpid(), (long)syscall(SYS_gettid), prio);
    return "";
}

// the calling thread real-time; "" or why not
inline std::atomic<int> prio_asked(0);
inline std::string promote(int prio)
{
    tid = (long)syscall(SYS_gettid);
    prio_asked = prio;
    rlimit rl{(rlim_t)RTTIME_SOFT_US, (rlim_t)RTTIME_HARD_US};
    setrlimit(RLIMIT_RTTIME, &rl);
    signal(SIGXCPU, on_xcpu);
    sched_param p{};
    p.sched_priority = prio;
    std::string why;
    if (sched_setscheduler(0, SCHED_RR | RESET_ON_FORK, &p) != 0) {
        why = rtkit((long)getpid(), tid.load(), prio);
        if (!why.empty())
            return why;
    }
    promoted = true;
    std::thread([] {
        while (!g_stop) {
            std::this_thread::sleep_for(std::chrono::milliseconds(GUARD_MS));
            long long b = busy_since.load();
            if (b && promoted.load() && now_ns() - b > (long long)STUCK_MS * 1000000)
                demote();
        }
    }).detach();
    return "";
}

// PANIC's: THE GUARDED THREAD REAL-TIME AGAIN, where the guard (or SIGXCPU) took it away -- a
// block that ran past STUCK_MS cost it for the rest of the session: every block after it made
// beside whatever else the machine was doing. Called on that thread; true if it was given back
inline bool repromote()
{
    if (promoted.load() || !dropped.load())
        return false;
    sched_param p{};
    p.sched_priority = prio_asked.load();
    if (sched_setscheduler(0, SCHED_RR | RESET_ON_FORK, &p) != 0
        && !rtkit((long)getpid(), tid.load(), prio_asked.load()).empty())
        return false;
    dropped = 0;
    promoted = true;
    return true;
}
#endif
}  // namespace rt
inline void on_signal(int) { g_stop = true; }

struct Midi {
    int type, ch, a, b;
    std::vector<uint8_t> x;     // an exclusive's bytes, between F0 and F7 (type 6)
    // MIDI 2.0's: a Note On's Pitch 7.9 (NAN none), a per-note message's
    // value (type 8: a the note, b its kind) -- past the routes, as live.on_ump
    double v = NAN;
    bool ump = false;           // from a MIDI 2.0 source (--midi2-play, --ump): past the routes and the bridge
    long long at = 0;           // (nv_host_midi_at's: the sample it is stamped with)
};

// raw MIDI bytes from a device file: running status; note-on at velocity 0 a
// note-off; channel aftertouch type 3, a key's polytouch 7; an exclusive (F0 .. F7) type 6, its
// bytes; realtime and the other system messages skipped
// A FILE's OCTAVES (A5: playing a file, only the octaves its notes use are
// built -- nv_host::file_octaves), BY ROOM: for each room the file plays
// in (its GS reverb macro, 40 01 30: 0..7; -1 the room it starts in, and
// after a GS Reset), each program's mask of octaves (note / 12) from the
// notes each channel plays under it there; the drum sets' one mask from
// every drum channel's notes (10, and a part GS sets to a drum map). A GS
// Reset or GM System On puts every channel back to program 0. Widened by
// the furthest any key shift in the file goes (GS master and part key
// shift, RPN coarse tuning); a note within half a second of a program
// change, or of a room change, counted for both (a change is heard from
// the next block). A program the file selects but never plays: OCT_NONE
// (nothing built); one it never selects: 0 (every octave, as for a
// program the file never asks for). out[0..127] the programs',
// out[128..255] the drum sets'.
// merged: one melodic part listening on every channel (nvlive --test's, a
// keyboard's ALL CH) -- a program change on any channel its program, as
// nv_host::asked has it; else a part a channel (the Files card's)
static const unsigned OCT_NONE = 0x80000000u;   // (an octave no key is in: no template built)
static const char *const GS_ROOM[8] = {"studio", "chamber", "large_chamber", "hall", "grand_hall", "plate", "delay",
                                       "pan_delay"};   // (blockrender.GS_REVERB_ROOM: the reverb macro's room)
inline void file_octave_masks(void *m, std::map<int, std::array<unsigned, 256>> &rooms, bool merged = false)
{
    rooms.clear();
    int prog[64] = {}, prev[64], rpn_m[64], rpn_l[64];
    double pc_t[64];
    bool drum[64] = {}, asked[256] = {};
    for (int c = 0; c < 64; c++) {
        drum[c] = c % 16 == 9;
        rpn_m[c] = rpn_l[c] = 127;
        prev[c] = 0;
        pc_t[c] = -1e9;
    }
    asked[0] = true;                            // (every part starts on program 0)
    int macro = -1, prev_macro = -1;
    double mac_t = -1e9;
    struct Note {
        int prog, note, room;                   // (prog -1: a drum note)
    };
    std::vector<Note> notes;
    int shift = 0;
    std::vector<uint8_t> x(4096);
    const int ne = nv_midi_n_events(m);
    for (int i = 0; i < ne; i++) {
        int iv[4];
        double t;
        nv_midi_event(m, i, iv, &t);
        // (the channel as the engine hears it -- the two-port gap: port B's
        // notes reach the part on port A's channel (ch & 15), its program
        // changes only a part listening everywhere (merged), as asked() has it)
        const int type = iv[0], ch = merged ? iv[1] & 15 : iv[1] & 63;     // (port B's its own, 16-31: a part a channel)
        if (type == 6) {
            const int n = nv_midi_sysex(m, iv[2], x.data(), (int)x.size());
            if (n >= 8 && x[0] == 0x41 && x[2] == 0x42 && x[3] == 0x12) {
                const int a0 = x[4], a1 = x[5], a2 = x[6], v = x[7];
                if (a0 == 0x40 && a1 == 0x00 && a2 == 0x7F) {           // (GS Reset: and the reverb's)
                    for (int c = 0; c < 64; c++) {
                        prev[c] = prog[c];
                        pc_t[c] = t;
                        prog[c] = 0;
                        drum[c] = c % 16 == 9;
                    }
                    prev_macro = macro;
                    mac_t = t;
                    macro = -1;
                } else if (a0 == 0x40 && a1 == 0x01 && a2 == 0x30) {    // (the reverb macro: its room)
                    prev_macro = macro;
                    mac_t = t;
                    macro = v < 8 ? v : -1;
                } else if ((a0 == 0x40 || a0 == 0x50) && (a1 & 0xF0) == 0x10 && a2 == 0x15) {   // (a part's rhythm mode; 50: port B's)
                    const int b = a1 & 15, c = (b == 0 ? 9 : b <= 9 ? b - 1 : b) + (a0 == 0x50 ? 16 : 0);
                    drum[c] = v != 0;
                } else if (a0 == 0x40 && ((a1 & 0xF0) == 0x10 && a2 == 0x16 || a1 == 0x00 && a2 == 0x05)) {
                    shift = std::max(shift, std::abs(v - 0x40));         // (a key shift)
                }
            } else if (n >= 4 && x[0] == 0x7E && x[2] == 0x09 && x[3] == 0x01) {   // (GM System On)
                for (int c = 0; c < 64; c++) {
                    prev[c] = prog[c];
                    pc_t[c] = t;
                    prog[c] = 0;
                    drum[c] = c % 16 == 9;
                }
            }
        } else if (type == 5) {
            // (a change heard from the next block -- a note at its moment plays
            // the program before: within half a second, both have its octave)
            const int pc = merged ? 0 : ch;
            prev[pc] = prog[pc];
            pc_t[pc] = t;
            prog[pc] = iv[2] & 127;
            asked[(drum[ch] ? 128 : 0) + prog[pc]] = true;
            if (merged)
                asked[prog[pc]] = true;
        } else if (type == 2) {
            if (iv[2] == 101)
                rpn_m[ch] = iv[3];
            else if (iv[2] == 100)
                rpn_l[ch] = iv[3];
            else if (iv[2] == 6 && rpn_m[ch] == 0 && rpn_l[ch] == 2)
                shift = std::max(shift, std::abs(iv[3] - 64));          // (RPN coarse tuning)
        } else if (type == 0 && iv[3] > 0) {         // (the reader's: 0 a note-on, 1 a note-off)
            const int pc = merged ? 0 : ch, nt = iv[2] & 127;
            const bool near_pc = !drum[ch] && t - pc_t[pc] < 0.5 && prev[pc] != prog[pc];
            for (int r : {macro, t - mac_t < 0.5 && prev_macro != macro ? prev_macro : -2}) {
                if (r == -2)
                    continue;
                notes.push_back({drum[ch] ? -1 : prog[pc], nt, r});
                if (near_pc)
                    notes.push_back({prev[pc], nt, r});
            }
        }
    }
    shift = std::min(shift, 48);
    std::map<int, unsigned> drums;              // (each room's)
    for (const auto &pn : notes) {
        unsigned m_ = 0;
        for (int k = std::max(0, pn.note - shift); k <= std::min(127, pn.note + shift); k++)
            m_ |= 1u << (k / 12);
        auto &o = rooms[pn.room];
        if (pn.prog < 0)
            drums[pn.room] |= m_;
        else
            o[(size_t)pn.prog] |= m_;
    }
    // (a drum set the file selects plays its drum channels' notes; every set, as the sets share keys)
    for (auto &kv : rooms)
        for (int i = 128; i < 256; i++)
            kv.second[(size_t)i] = drums[kv.first];
    // (selected, never played: nothing; in another room only: nothing here)
    std::array<unsigned, 256> any{};
    for (auto &kv : rooms)
        for (int i = 0; i < 256; i++)
            any[(size_t)i] |= kv.second[(size_t)i];
    for (auto &kv : rooms)
        for (int i = 0; i < 256; i++)
            if (!kv.second[(size_t)i] && (any[(size_t)i] || asked[i]))
                kv.second[(size_t)i] = OCT_NONE;
    if (rooms.empty()) {                        // (a file with no notes)
        std::array<unsigned, 256> z{};
        for (int i = 0; i < 256; i++)
            if (asked[i])
                z[(size_t)i] = OCT_NONE;
        rooms[-1] = z;
    }
}

struct MidiParse {
    int status = 0, need = 0, got = 0;
    uint8_t d[2];
    bool insx = false;                                  // inside an exclusive
    std::vector<uint8_t> sx;
    // n bytes, each message made given to push (a Midi)
    template <class F> void feed(const uint8_t *buf, long n, F &&push)
    {
        for (long i = 0; i < n; i++) {
            uint8_t c = buf[i];
            if (c >= 0xF8)
                continue;                               // realtime: clock, sensing
            if (c == 0xF7 && insx) {                    // its end: to the part
                insx = false;
                push(Midi{6, -1, 0, 0, sx});
                continue;
            }
            if (c >= 0x80) {
                insx = c == 0xF0;                       // (any other status ends one, cut short: dropped)
                sx.clear();
                status = c < 0xF0 ? c : 0;
                int hi = c & 0xF0;
                need = (hi == 0xC0 || hi == 0xD0) ? 1 : 2;
                got = 0;
                continue;
            }
            if (!status) {
                if (insx && sx.size() < 65536)
                    sx.push_back(c);                    // inside an exclusive
                continue;
            }
            d[got++] = c;
            if (got < need)
                continue;
            got = 0;
            int hi = status & 0xF0, ch = status & 0x0F;
            Midi m{-1, ch, d[0], need > 1 ? d[1] : 0, {}};
            if (hi == 0x90 && d[1] > 0)
                m.type = 0;
            else if (hi == 0x80 || hi == 0x90)
                m.type = 1;
            else if (hi == 0xB0)
                m.type = 2;
            else if (hi == 0xD0)
                m.type = 3;
            else if (hi == 0xA0)
                m.type = 7;                             // a key's polytouch (a the key, b the value)
            else if (hi == 0xE0) {
                m.type = 4;                             // the pitch wheel, -8192..8191
                m.a = ((d[1] << 7) | d[0]) - 8192;
            } else if (hi == 0xC0)
                m.type = 5;                             // a program change
            if (m.type >= 0)
                push(std::move(m));
        }
    }
};

// THE RAW MIDI DEVICES THERE ARE NOW (live.input_names): (path, name) -- the
// name ALSA gives /proc/asound/cardC/midiD's first line ("USB Midi")
inline std::vector<std::pair<std::string, std::string>> midi_devices()
{
#ifdef __APPLE__
    return macio::devices();                    // (CoreMIDI's sources, by display name)
#endif
#ifdef __ANDROID__
    return androidio::midi_devices();           // (AMidi's, opened through Java's MidiManager -- not /dev/snd, which an app may not read)
#endif
    std::vector<std::pair<std::string, std::string>> ds;
    for (int c = 0; c < 32; c++)
        for (int d = 0; d < 4; d++) {
            char p[64], q[64];
            snprintf(p, sizeof p, "/dev/snd/midiC%dD%d", c, d);
            if (access(p, R_OK) != 0)
                continue;
            snprintf(q, sizeof q, "/proc/asound/card%d/midi%d", c, d);
            std::string nm;
            if (FILE *f = fopen(q, "r")) {
                char ln[256];
                if (fgets(ln, sizeof ln, f))
                    nm = ln;
                fclose(f);
            }
            while (!nm.empty() && (nm.back() == '\n' || nm.back() == ' '))
                nm.pop_back();
            ds.push_back(std::make_pair(std::string(p), nm.empty() ? std::string(p + 9) : nm));
        }
    return ds;
}

// THE MESSENGER, FOUND BY ITS NAME (live.find_messenger): the raw MIDI
// device ALSA names "Moog Messenger"; false when none is plugged in
inline bool find_messenger(std::string &path, std::string &name)
{
    for (auto &d : midi_devices()) {
        std::string l = d.second;
        for (char &c : l)
            c = (char)tolower((unsigned char)c);
        if (l.find("messenger") != std::string::npos) {
            path = d.first;
            name = d.second;
            return true;
        }
    }
    return false;
}

// ...ASKED WHO IT IS (live.probe_messenger): MIDI's Device Inquiry, F0 7E 7F
// 06 01 F7 (its manual's chart: received), the reply read for 0.8 s. "" no
// reply (or the device is open as an input already: one reader at a time);
// else maker/family/model and the version's bytes. A Messenger answers Moog
// (04), family 49, model 153 -- and version 01 00 00 00 on a unit past
// 1.0.7 (measured 2026-11-13): never read as the firmware's chart
inline std::string probe_messenger(const std::string &path, bool *is_messenger)
{
    *is_messenger = false;
    int f = midi_open(path, O_RDWR | O_NONBLOCK);
    if (f < 0)
        return "";
    const uint8_t rq[6] = {0xF0, 0x7E, 0x7F, 0x06, 0x01, 0xF7};
    std::vector<uint8_t> in;
    uint8_t buf[256];
    while (read(f, buf, sizeof buf) > 0) {
    }
    std::string out;
    if (::write(f, rq, 6) == 6)
        for (int t = 0; t < 80 && out.empty(); t++) {
            usleep(10000);
            ssize_t n;
            while ((n = read(f, buf, sizeof buf)) > 0)
                in.insert(in.end(), buf, buf + n);
            for (size_t i = 0; i + 4 < in.size() && out.empty(); i++) {
                if (!(in[i] == 0xF0 && in[i + 1] == 0x7E && in[i + 3] == 0x06 && in[i + 4] == 0x02))
                    continue;
                size_t e = i;
                while (e < in.size() && in[e] != 0xF7)
                    e++;
                if (e >= in.size())
                    break;                          // (the rest still to come)
                std::vector<uint8_t> d(in.begin() + (long)i + 1, in.begin() + (long)e);
                size_t j = 4;
                int mk = d.size() > j ? d[j] : -1;
                j += mk == 0 ? 3 : 1;
                if (d.size() < j + 8)
                    break;
                int fam = d[j] | d[j + 1] << 7, mod = d[j + 2] | d[j + 3] << 7;
                char s[96];
                snprintf(s, sizeof s, "maker %02X, family %d, model %d, version %02X %02X %02X %02X",
                         mk, fam, mod, d[j + 4], d[j + 5], d[j + 6], d[j + 7]);
                out = s;
                *is_messenger = mk == 0x04 && fam == 49 && mod == 153;
            }
        }
    midi_close(f);
    return out;
}

// THE INPUTS OPEN (live.midi_inputs: several, merged): the devices wanted
// (path, name) -- the panel's I changes them, gen counts the changes -- and
// those the reader has open now
struct MidiIns {
    std::mutex mu;
    std::vector<std::pair<std::string, std::string>> want, open;
    std::atomic<int> gen{0};
    std::string err;                            // (the last that would not open, or went away)
    // ...and those unplugged while wanted (path, name): looked for again,
    // by name, until each is back -- the path may not be its old one
    std::vector<std::pair<std::string, std::string>> lost;
    // ...and told of each it opens (its path, its name) and of an IDENTITY
    // REPLY one sends (its name, the exclusive's bytes between F0 and F7) --
    // the host's: a Messenger's input turns its knobs' reading on, by its
    // name or by its answer (nv_host::input_opened, input_identity); on the
    // reader's thread
    std::function<void(const std::string &, const std::string &)> opened;
    std::function<void(const std::string &, const std::string &, const std::vector<uint8_t> &)> identity;
    void set(const std::vector<std::pair<std::string, std::string>> &w)
    {
        std::lock_guard<std::mutex> lk(mu);
        want = w;
        lost.clear();                           // (chosen again: none to look for)
        gen++;
    }
};

// ...read on one thread: each wanted device opened (non-blocking), each read
// in turn through its own parser (running status is a device's own), a
// device that goes away closed and dropped
inline void midi_reader_ins(MidiIns *ins, std::function<void(Midi &&)> push)
{
    struct In {
        int fd;
        std::string name;
        MidiParse mp;
    };
    std::map<std::string, In> open;
    int seen = -1;
    uint8_t buf[256];
    auto last_look = std::chrono::steady_clock::now();
    auto trim = [](std::string x) {
        while (!x.empty() && (x.back() == '\n' || x.back() == ' ' || x.back() == '\r'))
            x.pop_back();
        return x;
    };
    auto publish = [&]() {
        std::vector<std::pair<std::string, std::string>> o;
        for (auto &kv : open)
            o.push_back(std::make_pair(kv.first, kv.second.name));
        std::lock_guard<std::mutex> lk(ins->mu);
        ins->open = o;
    };
    while (!g_stop) {
        // AN INPUT PLUGGED IN AGAIN (unplugged while wanted): a look at the
        // devices a second, each lost one opened again where its name is back
        if (std::chrono::steady_clock::now() - last_look > std::chrono::seconds(1)) {
            last_look = std::chrono::steady_clock::now();
            std::vector<std::pair<std::string, std::string>> lost;
            {
                std::lock_guard<std::mutex> lk(ins->mu);
                lost = ins->lost;
            }
            if (!lost.empty()) {
                const auto ds = midi_devices();
                std::lock_guard<std::mutex> lk(ins->mu);
                for (const auto &l : lost)
                    for (const auto &d : ds)
                        if (trim(d.second) == trim(l.second) || (d.first == l.first && trim(l.second) == l.first)) {
                            ins->want.push_back(std::make_pair(d.first, l.second));
                            ins->lost.erase(std::remove(ins->lost.begin(), ins->lost.end(), l), ins->lost.end());
                            ins->err = trim(l.second) + " back";
                            ins->gen++;
                            break;
                        }
            }
        }
        if (ins->gen.load() != seen) {
            std::vector<std::pair<std::string, std::string>> w;
            {
                std::lock_guard<std::mutex> lk(ins->mu);
                w = ins->want;
                seen = ins->gen.load();
            }
            for (auto it = open.begin(); it != open.end();) {
                bool keep = false;
                for (auto &x : w)
                    keep = keep || x.first == it->first;
                if (keep) {
                    ++it;
                } else {
                    midi_close(it->second.fd);
                    it = open.erase(it);
                }
            }
            for (auto &x : w)
                if (!open.count(x.first)) {
                    int f = midi_open(x.first, O_RDONLY | O_NONBLOCK);
                    if (f >= 0) {
                        In in;
                        in.fd = f;
                        in.name = x.second;
                        open.emplace(x.first, std::move(in));
                        if (ins->opened)
                            ins->opened(x.first, x.second);
                    } else {
                        std::lock_guard<std::mutex> lk(ins->mu);
                        ins->err = x.second + ": " + strerror(errno);
                    }
                }
            publish();
        }
        bool any = false;
        for (auto it = open.begin(); it != open.end();) {
            ssize_t n = read(it->second.fd, buf, sizeof buf);
            if (n > 0) {
                any = true;
                it->second.mp.feed(buf, (long)n, [&](Midi &&m) {
                    if (m.type == 6 && ins->identity && m.x.size() >= 5 && m.x[0] == 0x7E && m.x[2] == 0x06
                        && m.x[3] == 0x02)
                        ins->identity(it->first, it->second.name, m.x);    // (an Identity Reply: who it is)
                    push(std::move(m));           // (the host's lock-free queue: enqueue)
                });
                ++it;
            } else if (n < 0 && errno != EAGAIN && errno != EINTR) {
                {                                       // (unplugged: gone -- looked for again, by name)
                    std::lock_guard<std::mutex> lk(ins->mu);
                    ins->err = it->second.name + " went away";
                    const std::string path = it->first;
                    ins->lost.push_back(std::make_pair(path, it->second.name));
                    ins->want.erase(std::remove_if(ins->want.begin(), ins->want.end(),
                                                   [&](const std::pair<std::string, std::string> &x) {
                                                       return x.first == path;
                                                   }),
                                    ins->want.end());
                }
                midi_close(it->second.fd);
                it = open.erase(it);
                publish();
            } else {
                ++it;
            }
        }
        if (!any)
            usleep(1000);
    }
    for (auto &kv : open)
        midi_close(kv.second.fd);
}

inline void midi_reader(int fd, std::mutex *mu, std::vector<Midi> *q)
{
    MidiParse mp;
    uint8_t buf[256];
    while (!g_stop) {
        ssize_t n = read(fd, buf, sizeof buf);
        if (n <= 0) {
            usleep(1000);
            continue;
        }
        mp.feed(buf, (long)n, [&](Midi &&m) {
            std::lock_guard<std::mutex> lk(*mu);
            q->push_back(std::move(m));
        });
    }
}

inline std::string opt(int argc, char **argv, const char *name, const char *def)
{
    std::string p = std::string("--") + name + "=";
    for (int i = 1; i < argc; i++)
        if (!strncmp(argv[i], p.c_str(), p.size()))
            return argv[i] + p.size();
    return def;
}

// THE LIVE HOST (host step 2a): main()'s locals its members, its body
// run() -- behaviour unchanged; the split into open, render and the
// devices follows
// a session's route (live.Route.to_dict) as nv_rt_add's seven: false for one
// nvlive cannot take (native/hostsession.cpp)
bool route_args(const sess::J &d, std::array<int, 7> &a);

struct nv_host {
    struct PartAt {
        int pi, channel;
        bool drums;
        int program, sid, posted;
        int var = 0, posted_var = 0;            // its variation (live.Patch.variation), 0 the capital tone
        // the last asked for and not yet swapped in (-1 none): a program
        // change is against it, not against what sounds -- else a pick back
        // to the sounding patch while another builds is dropped, and the
        // build lands over it
        int want = -1, want_var = 0;
        bool want_dr = false;
        // (the builder's draft built anew: its stops drawn again, by name, when the
        // organ keep_oid swaps in -- under keep_mu)
        std::vector<std::string> keep_drawn;
        int keep_oid = 0;
        // ITS PLACE ON THE KEYBOARD (livetui's PARTS columns), the host's copy
        // of the patch's: the channel bits it leaves out (a drum set beside
        // it: 10's), its keys, transpose, level, mute; taken away (its index
        // kept); its part id (the slab's keys)
        unsigned excl = 0;
        int lo = 0, hi = 127, tr = 0;
        double level = 0.0;
        bool muted = false, gone = false;
        bool solo = false;                      // (live.Live.solo: soloed, not saved)
        long long pid = 1;
        int fixed = -1;                         // its fixed touch (live's part.fixed_touch: -1 the patch's way)
        // AN ORGAN CONSOLE's KEYBOARDS (live's Part.keyboards): the channel each
        // is played on, the first the part's own; empty one keyboard, its channel
        std::vector<int> kbd;
        bool kbd_auto = false;                  // (...made from its keyboard parts: console_settle's)
        // A KEYBOARD PART (Ben, 2026-12-04: Audsley's console played the
        // Wurlitzer's way, a part a keyboard): the pid of the part whose console
        // it plays (-1 none: its own), the keyboard it plays there, and the one
        // asked for (the picker's, a session's: -1 the first free). Its own
        // patch, the same organ, stays -- hidden from the keys
        long long joined = -1;
        int keyboard = 0, want_kbd = -1;
        int rot_mode = -1;                      // its rotary heard (live's part.rotary: -1 its own way, 0 room, 1 mics)
        double rot_sep = -1.0;                  // ...the mics' angle apart, radians (<0 the default)
        double drive = -1.0;                    // an organ's drive knob (live's Part.drive: <0 the voice's)
        int cab = -1;                           // its cabinet, chosen (live's Part.cab: a CAB_CHOICES index, -1 none)
        int pk = -1;                            // its pickup, chosen (live's Part.pk: a PICKUP_CHOICES index, -1 none)
        // ITS KNOBS (a piano's: piano_knobs.py) -- each set one's value (vmask),
        // and the setting's id riding its variation key's bits 20-30 (0 none)
        std::array<double, NV_VK_N> vk{};
        nv_vkmask vmask = 0;
        int vid = 0;
        // ITS OWN TUNING (live's Part.own_tuner: "" its voice's natural one,
        // "rig" the rig's, a tuner's name), in the setting's id with the knobs
        std::string own;
        // ITS NATURAL VOICE (a synth's: native/natural.h) -- each natural
        // knob's x, the panel knobs set by hand (a natural move leaves them),
        // and the patch they are for (another program: cleared)
        std::map<std::string, double> nat;
        std::set<int> hand;
        int dflt_prog = -1, dflt_var = 0;       // (picked: that voice's default knobs, if it has some, once it is in --
                                                //  not an earlier pick's swap still on its way)
        int nat_prog = -1, nat_var = 0;
        bool is(int prog, bool dr, int v) const
        {
            return want >= 0 ? want == prog && want_dr == dr && want_var == v
                             : program == prog && drums == dr && var == v;
        }
    };
    void ask(size_t i, int prog, bool dr, int v)
    {
        {                                       // (a new program: its drive the voice's, as the slab's swap has it --
            const PartAt &q = pats[i];          //  a cabinet switch is the same voice, live's set_patch)
            const bool w = q.want >= 0;
            if ((w ? q.want : q.program) != prog || (w ? q.want_dr : q.drums) != dr
                || ((w ? q.want_var : q.var) & 4095) != (v & 4095))
                pats[i].drive = -1.0;
        }
        pats[i].want = prog;
        pats[i].want_dr = dr;
        pats[i].want_var = v;
        reqs.push_back(Req{i, prog, dr, v});
        nv_part_pending(part, pats[i].pi, 1, 0);   // (live's patch_want: a Messenger's knobs wait for it)
    }
    // a request done (swapped in, or not native): the part wants nothing more
    // if it was the last asked
    void answered(size_t i, int prog, bool dr, int v)
    {
        PartAt &pa = pats[i];
        if (pa.want == prog && pa.want_dr == dr && pa.want_var == v) {
            pa.want = -1;
            nv_part_pending(part, pa.pi, 0, 0);     // (posted after its swap: its held Messenger knobs then played)
        }
    }
    struct Req {
        size_t i;
        int prog;
        bool dr;
        int var = 0;
    };
    Export E;
    double SR;
    int program;
    bool drums;
    std::function<const int *(int prog, int var)> prec;
    const int * pp;
    std::string tname;
    int raga_sa;
    int raga_nsw;
    double raga_sw[12];
    std::string east;
    std::vector<std::vector<double>> ptab;
    std::vector<int> psa;
    std::vector<int> pnsw;
    std::vector<std::array<double, 12>> psw;
    std::function<const double *(int prog, bool dr, int var)> tune_for;
    std::string tl_;
    std::function<void(void *c, int prog, bool dr, int var)> raga_for;
    // A PART'S TUNING (live.tuner_for): the name a (program, drums, variation
    // key) plays -- its own, its voice's natural one -- "" the rig's; each
    // name's table (the builder's, cleared by a tuner's switch); natural
    // tunings on (live.NATURAL_TUNINGS: the builder's)
    std::function<std::string(int prog, bool dr, int var)> tuning_of;
    std::map<std::string, std::vector<double>> ttab;
    bool natural_on = true;
    // ...SET ASIDE BY A RESET (GM System On, GM 2 System On, GS Reset -- live.Live.natural_aside,
    // blockrender.natural_for): a reset says the file was written for a module, every part in one
    // tuning, so from it on every part plays the rig's tuner (Ben 2026-12-10). Asked where the
    // reset falls (reset_asked), taken by the builder before its next build (settle); the
    // switch turned on again (natural_switch) brings them back
    bool natural_aside = false;
    std::atomic<bool> aside_req{false};
    // ...and their own DYNAMIC RANGES with them (the part's vel_standard, slab.cpp): asked back
    // (vel_nat_req) with the natural tunings, taken at the next block; what stands now, for the card
    std::atomic<bool> vel_nat_req{false}, vel_standard_now{false};
    std::vector<char> retuned;
    std::function<void(int p)> retune;
    std::vector<int> kmap;
    std::vector<const NoteClass *> K;
    NoteIn t;
    void * cache;
    int bank;
    long built;
    long slots;
    void * part;
    bool nodrums;
    int split;
    int bank0;
    std::vector<PartAt> pats;
    std::map<long long, void *> caches;          // (by ckey: 64 bits, its variant's and room's fields wide)
    bool dry;
    void * conv_cn;
    void * conv_cp;
    void * conv_cf;
    bool noreg;
    bool anyreg;
    bool reg_on;
    void * fn[3];
    double master;
    std::string gopt;
    bool pipe;
    std::string routes_file;
    std::string export_path;            // (argv[1]: a path, or an APK's window -- exportfile.h)
    void * router;
    std::string pks;
    std::array<int, 7> pedal_route;
    std::function<void(int type, int ch, int a, int b)> event;
    std::mutex cmu;
    std::map<int, int> bmsb;
    std::map<int, int> blsb;
    std::function<int(int p, int v)> cab_mask_of;     // (the cabinets a variation's voice offers: its cab_mask)
    std::function<int(int p, int v)> pk_mask_of;      // (...the pickups: its pk_mask)
    // VARIATION v THROUGH CABINET c AND PICKUP k (live.with_cab): the
    // variant's key, each where the voice offers it (its class's cab_mask,
    // pk_mask: patch_map.cab_key's bits 12-15, pk_key's 16-18), else without
    int with_cab(int p, int v, int c, int k = 0) const
    {
        v &= 4095;
        int r = v;
        if (c > 0 && c <= 15 && cab_mask_of && ((cab_mask_of(p, v) >> c) & 1))
            r |= c << 12;
        if (k > 0 && k <= 7 && pk_mask_of && ((pk_mask_of(p, v) >> k) & 1))
            r |= k << 16;
        return r;
    }
    bool rxbank;
    // (THE HOST's CHANNELS: port A's 0-15 and a two-port file's port B, 16-31 -- the reader's channel + 16 x port)
    enum { NV_HCH = 32 };
    int chdr[NV_HCH] = {0, 0, 0, 0, 0, 0, 0, 0, 0, 1};    // each channel drums (live's ch_drums: port A's 10th alone)
    // THE CHANNELS CARD's: each channel's program change as last heard (-1 none since the start
    // or a reset), the bank it came with, its variation key (asked's); and the state read between
    // two blocks (nv_part_chanview), the last one handed back while the next is taken
    std::atomic<int> ch_prog[NV_HCH], ch_msb[NV_HCH], ch_lsb[NV_HCH], ch_var[NV_HCH];
    std::mutex cv_mu;
    std::vector<double> cv_now;
    std::atomic<bool> cv_asked{false};
    std::vector<double> chan_view();
    const char * tmap_;
    std::atomic<int> default_map{0};        // THE STANDARD (live.std_map): the map CC32 0 reads in -- global 13
    std::function<void(int type, int ch, int a, int b)> latch;
    std::function<bool(const uint8_t *x, int n)> sys_reset;
    std::function<int(int p, int v)> var_entry_of;
    std::function<const NoteClass *(int prog, int var)> cls60;
    std::function<void *(int prog, const NoteClass *k)> build_drone;
    std::function<void(int pi, int prog, bool dr, int var)> attach_drone;
    std::function<void *(int prog, bool dr, int var)> build;
    // percussion_map.kit_in_map: the drum set a program selects in map mp --
    // the map's own (a drum program 128 + j) where it has one, else the
    // program; and a drum set's name, a map's own included
    int kit_in_map(int prog, int mp) const;
    std::string kit_name(int prog) const;
    // ...and back: a map's own set's (128 + j) map, 0 none, and its program in that map
    int map_of(int prog) const;
    int map_base(int prog) const;
    std::atomic<int> shown_program;
    std::atomic<int> shown_var;
    std::atomic<int> last_ctl_code;
    std::atomic<long long> last_ctl_ns;
    std::function<void(size_t i, int prog, bool dr, int var, void *c)> swap;
    std::vector<Req> reqs;
    bool told_old;
    std::function<void(int ch, int prog)> asked;
    std::function<void()> reset_asked;
    std::function<void()> landed;
    std::function<int(std::vector<Req> &rq)> settle;
    std::string room_now;
    // THE PATCH CACHE (live's _PATCHES: an LRU by size, never a patch a part
    // plays or has asked for): each key's last use, each cache's bytes, the
    // cap (NV_PATCH_CACHE_MB); what the builder lets go -- the LRU's, and a
    // room's, tuner's or eastern tuning's old patches -- to the part between
    // two blocks with its templates (retire_req, under bmu), freed by the
    // builder once the part reaches it no more (nv_part_cache_reap); the
    // keys the parts play or want (the audio thread's, under bmu)
    std::map<long long, long long> cache_used;
    std::map<void *, long long> cache_bytes;
    long long cache_tick = 0, cache_cap = 256LL << 20;
    // THE PATCHES' BUDGET (A5: iOS ends an app over its memory): the bytes
    // every patch held may take, 0 none (--patch-budget-mb, NV_PATCH_BUDGET_MB;
    // the iPad's from its free memory). A build that would pass it stops
    // where it is and is let go: the part plays on as it was (refused, its
    // note why). Patches no part plays are kept while they fit, the least
    // recently used let go first to make room.
    long long patch_budget = 0;
    // ---- THIS DEVICE (the Setup card's section; device.json beside the session: host.cpp's
    // device_set, nvlive.cpp's device_resolve). WHAT THE PLAYER SET -- each "auto" unless
    // chosen -- and WHAT AUTO IS HERE: the platform's measure where it has one (iOS's memory
    // left, passed as --auto-patch-budget-mb; its --auto-gpu-min), else this build's own.
    struct DevSet {
        double buffer_ms = -1.0;        // (under 0: auto)
        int bursts = 0;                 // (0: auto -- the device's own buffer as it opened)
        double memory_mb = -1.0;        // (under 0: auto)
        int gpu = -1;                   // (-1 auto, 0 off, else the voices sounding from which it is used: 1, from the first)
        double thin = -1.0;             // (under 0: auto; 0 never; else the percent of a block's time)
        int hold = -1;                  // (-1 auto, 0 off, else the percent of its time the render thread is kept busy)
        int hints = -1;                 // (-1 auto, 0 off, 1 on: Android's performance hints)
        int cores = -1;                 // (-1 auto, 0 any core, 1 the fast cores only)
        long voices = -1;               // (-1 auto, 0 no limit, else the voices -- slots -- that may sound at once)
        int cull = -1;                  // (-1 auto (drop), 0 keep every slot, 1 drop a Moog note's silent ones)
        int math = -1;                  // (-1 auto (the platform's: exact, a phone's fast), 0 exact, 1 fast: the GPU's 32-bit draws and native trig)
        int spl = -1;                   // (-1 auto (the platform's: 1, a phone's 4), else 1, 2, 4 or 8: the samples each GPU work-item makes)
        double drop = -1.0;             // (-1 auto (60), else dB under the loudest partial: dropped at the voice cap)
        int threads = -1;               // (-1 auto, else 1 to 16: the threads the processor's partials are made on)
        int trip = -1;                  // (-1 auto (1), else 1, 2, 4 or 8: blocks per GPU trip)
    };
    DevSet dev_set;                     // (dev_mu)
    std::mutex dev_mu;
    std::string dev_path;               // device.json ("": none kept -- --test, --fresh, no session)
    bool dev_set_aside = false;         // (the last starts did not finish: its settings put back to AUTO)
    unsigned auto_lat_us = 10000;
    long long auto_budget = 0;          // (bytes; 0: no limit)
    long auto_gpu_min = 100;
    bool auto_gpu_off = false;
    double gpu_acc[4] = {0, 0, 0, 0};   // (the render thread's: GPU blocks' setup ms, samples ms, count, worst block ms -- since the last line)          // (AUTO is OFF here: --auto-gpu-off, Android's -- its GPU slower than its cores)
    double mem_max_mb = 0.0;            // (the most a player may choose: --device-mem-max-mb; 0 unknown)
    // ...and what is asked of the thread that owns each, and in force
    std::atomic<unsigned> lat_want{0}, lat_eff{0};      // (the player thread's: the queue, microseconds; want 0 none asked)
    std::atomic<int> bursts_want{-1}, device_frames_now{0};     // (want -1: none asked)
    std::atomic<bool> buffer_live{false};               // (the output takes a new depth while playing)
    long long budget_req = -1;                          // (bmu: the builder's -- under 0 none asked)
    std::atomic<long long> budget_now{0}, held_now{0};
    std::atomic<long> gpu_min_now{100};
    std::atomic<bool> gpu_have{false};
    std::string gpu_api_name;                           // (set once, at the open)
    OutStats out_stats;                                 // (out_mu: the player thread's copy, a quarter second old at most)
    bool out_has = false;
    std::mutex out_mu;
    bool device_set(const std::string &key, const sess::J &value, std::string &err);
    sess::J device_state();
    void device_save();
    void device_started();              // (a start that finished: the guard's count cleared)
    int dev_starts = 0;                 // (the guard: starts not yet seen to finish, this one among them; 0 not counting)
    std::atomic<double> thin_now{100.0};        // (the governor as the card says it: 0 never, else percent of a block's time)
    // KEEPING THE PROCESSOR UP TO THE MUSIC (cpuperf.h; the render thread's own -- rub_loop).
    // hold_pc: that share of the time of the frames it makes at each waking kept busy, so a
    // phone's governor never sees the thread idle and lets the core's speed fall -- while notes
    // sound and HOLD_TAIL_S after, never at rest. What AUTO is, is the platform's to say
    // (--auto-cpu-hold: Android's shell 50, elsewhere 0)
    static constexpr double HOLD_TAIL_S = 20.0;
    int auto_hold = 0;
    long auto_voices = 0, voices_now = 0;
    std::atomic<bool> cull_now{true};           // (SILENT PARTIALS in force)
    bool math_fast = false;                     // (GPU MATH as the GPU was opened: fast or exact -- a restart's to change)
    int spl_now = 1;
    bool auto_math_fast = false;                // (GPU MATH, SAMPLES AT ONCE: what AUTO is here -- --auto-gpu-math, --auto-gpu-spl)
    int auto_spl = 1;
    int auto_threads = 1;                       // (CPU THREADS: what AUTO is here -- --auto-cpu-threads -- and in force)
    std::atomic<int> threads_now{1};
    std::atomic<double> drop_now{60.0};         // (DROP PARTIALS BELOW in force)                            // (GPU SAMPLES PER THREAD as the GPU was opened)       // (MOST VOICES: what AUTO is here -- --auto-voice-max, 0 no limit -- and in force)
    std::atomic<int> hold_pc{0};
    // (AUTO only where the render thread was given its raised priority: kept busy at an ordinary
    //  one, the scheduler takes it for a hog and wakes it late -- cpu_hold_check.py's finding. A
    //  choice made by hand is kept whatever the priority)
    std::atomic<bool> hold_is_auto{true}, hold_prio{false};
    std::atomic<bool> hold_kick{false};         // (a note-on came: busy from the next waking, before a voice is counted)
    std::atomic<long long> hold_ns{0};          // (kept busy so far: the card's figure)
    std::atomic<int> hints_want{1}, cores_want{0};      // (asked of the render thread: it does them itself)
    std::atomic<int> hints_state{0};            // (0 not asked, 1 a session made, 2 this system gives none)
    std::atomic<int> cores_state{0};            // (0 any core, 1 on the fast ones, 2 could not)
    bool power_rows = false;                    // (the card shows these rows: Android -- or --power-rows, a test's)
    long long trim_to = -1;                     // (cache_trim's cap for one call; -1 its own)
    std::map<int, long long> built_bytes;       // (each patch's size when last built: the room to make for it)
    std::string refused;                        // (the builder's: why its last build was refused)
    // A FILE's OCTAVES (A5: playing a file, only the octaves its notes use are
    // built): each program's (0..127) and drum set's (128..255) mask of
    // octaves (note / 12), 0 not in the file -- every one built; set while a
    // file plays (fileplay), the patches so built finished when it stops
    // ...BY ROOM (each room the file plays in: its patches built there ahead,
    // key_room's; a room switch then a swap, at its block)
    std::mutex oct_mu;
    bool oct_on = false;
    std::map<int, std::array<unsigned, 256>> oct_rooms;  // (key_room -> masks)
    std::array<unsigned, 256> oct_any{};        // (every room's: a room the file did not name)
    std::set<long long> partial;                      // (cmu: the patches built for a file's octaves)
    bool fill_req = false;                      // (bmu: unused -- a file's patches now fill on demand)
    // A5's ON DEMAND: a note that found no template is held by the part
    // (nv_part_late), its template asked; the builder builds that one first,
    // then the rest of its octave, then the octaves either side -- a key at a
    // time, the next ask between. In step (--test --late) all of it after the
    // block. A patch's octaves are kept within the patch budget: one over it
    // is built from the middle octaves out, as far as it fits
    struct MissReq {
        void *c;
        int prog, drums, note, bucket, axis;
    };
    struct Fill {
        void *c;
        int prog, drums, oct, next;             // (next: the template to build, key x bucket x step; -1 not begun)
        bool first;                             // (the played octave: its neighbours queued when done)
        long long bytes;
        std::chrono::steady_clock::time_point t0;
    };
    bool late_test = false;                     // (--late: held notes in --test too)
    std::vector<MissReq> miss_swap;             // (the audio thread's, to the builder)
    std::vector<MissReq> miss_req;              // (bmu)
    std::deque<Fill> fills;                     // (the builder's)
    std::set<std::pair<void *, int>> unfilled;  // (the builder's: octaves the budget stopped, said once)
    std::atomic<long> late_n{0}, stand_n{0}, held_n{0}, fill_n{0}, lost_n{0};
    std::string fill_name;                      // (bmu: the octave filling, for the display)
    void on_demand(std::vector<MissReq> &q);
    bool fill_step();                           // (one key of the next octave: false none left)
    bool cache_alive(void *c);
    std::string tone_name(int prog, bool dr, int var) const;
    void tell(const std::string &m);
    bool prebuild_req = false;                  // (bmu: build them in the file's other rooms)
    // THE ROOM PATCHES ARE KEYED IN: 1 + its index in E.rooms (0: none) --
    // a patch's key holds it past bit 22, so a room's patches and another's
    // are told apart (a file's built ahead in each)
    int key_room = 0;
    // (a variation's VARIANT -- patch_map.cab_key's cabinet over its bit 12,
    // pk_key's pickup over bit 16: 8 bits -- in bits 22-29 of its own, past
    // the variation's 14; the room over them, in bit 32 on: a 64-bit key)
    static const int KEY_CAB_SHIFT = 22, KEY_ROOM_SHIFT = 32, KEY_VOICE_SHIFT = 44;   // (a piano's knobs' id: bits 20-30 of the key's variation)
    long long ckey(int prog, bool dr, int var) const
    {
        const long long k = dr && prog >= 128 ? 256LL * (4096 + prog) + 128
                                              : 256LL * (var & 4095) + (dr ? 128 : 0) + (prog & 127)
                                                + ((long long)((var >> 12) & 255) << KEY_CAB_SHIFT);
        return k + ((long long)key_room << KEY_ROOM_SHIFT)
               + ((long long)((var >> 20) & 2047) << KEY_VOICE_SHIFT);      // (a kit's knobs too: the drums')
    }
    // (a part's variation as its patch's key takes it: a kit's its knobs' id alone)
    static int kitvar(bool dr, int v) { return dr ? (v & ~0xFFFFF) : v; }
    nv_vkmask kit_knobs(int prog, double *v0) const;
    nv_vkmask layer_knobs(int prog, int var, double *v0) const;     // (a layered variation's LAYERS: each one's level and on/off)    // (a kit's knobs: its keys' families', relative)
    int room_key_of(const std::string &name) const;
    // a file's notes scanned (fileplay, --test --file-octaves): only their
    // octaves built while it plays, in each room it plays in; nullptr: it
    // stopped -- its patches built whole for what follows
    void file_octaves(void *m, bool merged);
    void file_octaves_off()
    {
        {
            std::lock_guard<std::mutex> lk(oct_mu);
            oct_on = false;
            oct_rooms.clear();
        }                                       // (its patches kept as they are: the rest on demand)
    }
    void file_rooms_prebuild()
    {
        std::lock_guard<std::mutex> lb(bmu);
        prebuild_req = true;
        bcv.notify_all();
    }
    void file_report();                         // (stderr: notes missed, the patches' MB -- a file played's)
    bool room_async = false;                    // (room_switch from the builder: old patches freed as it goes)
    std::vector<std::pair<void *, std::vector<const void *>>> retire_req;
    std::vector<long long> pin_keys;
    int cache_freed = 0;
    std::function<void(const std::vector<void *> &)> retire;
    std::function<void(const std::set<long long> &)> cache_trim;
    std::function<void()> pins_update;
    std::function<int(double *bq)> room_band_q;
    // (tl: a GS reverb's tail -- gain, time scale, delay feedback < 0 none --
    // NULL the room's plain one: live.room_irs's tail)
    std::function<void *(const Export::RoomData &rd, const double *bq, int has, const double *tl)> room_tail;
    std::function<bool(const std::string &name, const double *tl, void **tail,
                       const std::function<void(size_t, int, bool, int, void *)> &give)> room_switch;
    std::function<void(const Export::RoomData *)> room_fields;
    std::function<int()> prebuild_rooms;
    // A SEQUENCER's GS REVERB (live._gs_reverb): its macro the room, its level,
    // time and delay feedback the tail -- over the panel's room (user_room)
    // until a GS reset, or the panel moved; room_tl the tail in use. A request
    // from a block's events (gs_want) is the builder's when playing, the next
    // block's in step (nvlive --test, as live's check does it)
    std::map<int, int> gs_rev;
    std::string user_room;
    double room_tl[3] = {1.0, 1.0, -1.0};
    bool room_tl_on = false;
    bool gs_want = false;
    std::string gs_want_room;
    double gs_want_tl[3] = {1.0, 1.0, -1.0};
    bool gs_want_tl_on = false;
    std::function<void(int kind, int value)> gs_reverb;
    // ...AND ITS GS EQ (live._gs_eq): 40 02 0x and the parts' switches (4x 4p 20)
    std::map<int, int> gs_eq, gs_eq_sw;
    std::function<void()> gs_eq_apply;
    // ...AND ITS PARTS' RECEIVE SETTINGS (live._gs_rx): each part's RX.
    // CHANNEL (16 off), its Rx switches off (gs_rxsw), the RPN or NRPN its
    // data entry is for (gs_rx_sel: 0 none, 1, 2), master pan and each
    // part's own CC10; ASSIGN MODE and the CC1/CC2 numbers kept
    int gs_rx[16];
    std::map<int, std::set<int>> gs_rxsw;
    int gs_rx_sel[16];
    int gs_mpan = 64;
    std::map<int, int> gs_pan_raw, gs_assign;
    std::map<std::pair<int, int>, int> gs_ccnum;
    void gs_rx_reset()
    {
        for (int p = 0; p < 16; p++) {
            gs_rx[p] = p;
            gs_rx_sel[p] = 0;
        }
        gs_rxsw.clear();
        gs_mpan = 64;
        gs_pan_raw.clear();
        gs_assign.clear();
        gs_ccnum.clear();
    }
    bool rx_drop(int p, const Midi &m)
    {
        if (m.type == 2) {
            if (m.a == 101 || m.a == 100)
                gs_rx_sel[p] = 1;
            else if (m.a == 99 || m.a == 98)
                gs_rx_sel[p] = 2;
        }
        auto it = gs_rxsw.find(p);
        if (it == gs_rxsw.end() || it->second.empty())
            return false;
        const std::set<int> &sw = it->second;
        if (m.type != 2) {
            const int a = m.type == 4 ? 0x03 : m.type == 3 ? 0x04 : m.type == 5 ? 0x05 : m.type == 7 ? 0x07
                        : (m.type == 0 || m.type == 1) ? 0x08 : -1;
            return a >= 0 && sw.count(a);
        }
        const int c = m.a;
        if (sw.count(0x06))
            return true;
        if (c == 101 || c == 100)
            return sw.count(0x09) > 0;
        if (c == 99 || c == 98)
            return sw.count(0x0A) > 0;
        if (c == 6 || c == 38 || c == 96 || c == 97)
            return (gs_rx_sel[p] == 1 && sw.count(0x09)) || (gs_rx_sel[p] == 2 && sw.count(0x0A));
        const int a = c == 1 ? 0x0B : c == 7 ? 0x0C : c == 10 ? 0x0D : c == 11 ? 0x0E : c == 64 ? 0x0F
                    : c == 65 ? 0x10 : c == 66 ? 0x11 : c == 67 ? 0x12 : -1;
        return a >= 0 && sw.count(a);
    }
    // a channel message as the parts receive it (live._gs_rx)
    void gs_rx_stage(const Midi &m, std::vector<Midi> &out)
    {
        for (int p = 0; p < 16; p++) {
            if (gs_rx[p] != m.ch)
                continue;
            Midi q = m;
            q.ch = p;
            if (rx_drop(p, q))
                continue;
            if (q.type == 2 && q.a == 10) {
                gs_pan_raw[p] = q.b;
                if (gs_mpan != 64)
                    q.b = std::max(0, std::min(127, q.b + gs_mpan - 64));
            }
            out.push_back(q);
        }
    }
    // THE TUNER, switched while playing (livetui's TUNER column): the table
    // made again, every patch let go and the parts' built again in it on the
    // builder (as a room); notes sounding keep the tuning they were struck in
    std::function<bool(const std::string &name, const std::function<void(size_t, int, bool, int, void *)> &give)> tuner_switch;
    std::string tuner_req, tuner_now, tuner_asked;   // (asked: the panel's, for the session)
    std::atomic<bool> retune_bank{false};             // (the free strings' bank too, at the next swap)
    void set_tuner(const std::string &name);
    // THE EASTERN TUNING, switched while playing (livetui's E: live.set_eastern):
    // the parts whose voice is an Indian instrument built again in it -- or
    // back in their own tuner, the spec empty -- on the builder; the rest
    // untouched; notes sounding keep the tuning they were struck in
    std::function<bool(const std::string &spec, const std::function<void(size_t, int, bool, int, void *)> &give)> east_switch;
    std::string east_req, east_now, east_asked;      // (east_now: the builder's, under bmu)
    bool east_req_set = false;
    void set_eastern(const std::string &spec);
    bool east_part(int prog, bool drums);             // does this voice play the Eastern tuning now
    // NATURAL TUNINGS, switched (the TUNING card's): every patch built again,
    // on the builder; a part's own tuning (set_part_tuner: "" its voice's,
    // "rig", a tuner's name) and the name it resolves to
    std::function<bool(bool on, const std::function<void(size_t, int, bool, int, void *)> &give)> natural_switch;
    int nat_req = -1;                                 // (under bmu: -1 none asked)
    bool nat_asked = true;                            // (the panel's, for the session)
    void set_natural(bool on);
    // CONCERT PITCH (the TUNING card's): A4 for every tuning, the rig's and
    // the parts' own (they follow the rig's A), in place of each tuning's
    // own -- 0 each its own. Applied on the builder as a tuner's switch is:
    // the rig's table made at name~A (with_pitch), every patch built again
    double pitch_req = -1;                            // (under bmu: -1 none asked)
    double pitch_asked = 0;                           // (the panel's, for the session)
    double pitch_on = 0;                              // (the builder's: the tables at it)
    std::string tuner_built;                          // (the builder's: the name the rig's table was made from)
    void set_pitch(double hz);
    std::string with_pitch(const std::string &name) const;
    void set_part_tuner(size_t row, const std::string &own);
    std::string part_tuning_of(size_t row, std::string *own = nullptr, std::string *nat = nullptr);
    // THE SCENE (live.scene_from): each channel's captured controls as they
    // reached the part (the audio thread's), an event put past the routes
    std::map<std::pair<int, int>, int> chanlatch;
    void engine_event(int type, int ch, int a, int b, double v = NAN);
    void engine_raw(int type, int ch, int a, int b, double v);
    // MIDI 2.0 (live.midi2, midi2_label): the bridge carrying the keyboard's
    // MIDI 1.0 into the engine as MIDI 2.0 (--midi2, --midi2-pitch), when it
    // began holding a data entry; the label the panel shows
    nv::ump::Bridge m2b;
    std::chrono::steady_clock::time_point m2_held{};
    std::string midi2_label;
    void m2_out(const std::vector<nv::ump::Ev> &out);
    void m2_hold_mark();
    // THE PARTS (livetui's PARTS pane): read by the panel under parts_mu, changed
    // by posts (between two blocks); a part added built on the builder first
    // (add_req -> add_done), then added between two blocks
    std::mutex parts_mu;
    struct PartSpec {
        int program = 0, var = 0;
        bool drums = false;
        int channel = -1;
        unsigned excl = 0;
        int lo = 0, hi = 127, tr = 0;
        double level = 0.0;
        bool muted = false;
        bool metro = false;                 // (the metronome's own drum part: no row, no key)
        std::vector<int> kbd;               // (an organ console's keyboards' channels, the first its own)
        int keyboard = -1;                  // (a keyboard part's keyboard on another part's console: -1 none)
        int oid = 0;                        // (a user organ in its var's voicing id: a session's, organs.json's)
        std::map<int, double> syn[2];       // (its knobs, layers A and B: a session's or preset's)
        int fixed = -1;                     // (its fixed touch)
        int rot_mode = -1;                  // (its rotary heard: -1 its own way, 0 room, 1 mics)
        int map = 0;                        // (a drum set's map, as a session keeps it: program is then 128 + j)
        double rot_sep = -1.0;              // (...the mics' angle apart, radians: <0 the default)
        double drive = -1.0;                // (an organ's drive knob: <0 the voice's)
        int cab = -1;                       // (its cabinet, chosen: a CAB_CHOICES index, -1 none)
        int pk = -1;                        // (its pickup, chosen: a PICKUP_CHOICES index, -1 none)
        std::array<double, NV_VK_N> vk{};   // (its knobs: each set one's value, vmask which)
        nv_vkmask vmask = 0;
        std::string own;                    // (its own tuning: "" its voice's)
        std::vector<std::string> drawn;     // (an organ's stops by name: a session's or preset's; none the voice's)
        std::map<std::string, double> nat;  // (a synth's natural voice: each natural knob's x)
        std::set<int> hand;                 // (...and the panel knobs set by hand)
    };
    std::vector<PartSpec> add_req;
    std::vector<std::pair<PartSpec, void *>> add_done;
    long long next_pid = 10;
    std::vector<panel::PartRow> part_rows();
    std::string patch_name(int program, int var, bool drums) const;    // (a part row's name for a patch; E's, no lock)
    bool drawn_of(int pi, std::vector<char> &out);
    void part_set(size_t row, int channel, int lo, int hi, int tr, double level, bool muted);
    void part_keyboards(size_t row, std::vector<int> chs);
    void console_settle();                  // (keyboard parts joined, left, their consoles' keyboards: between two blocks)
    void part_keyboard(size_t row, int k);  // (a keyboard part's keyboard asked for)
    void part_add(const PartSpec &sp);
    void part_added(const PartSpec &sp, void *c);
    bool part_layer(size_t row, int keyboard = -1);   // (keyboard: a console organ's for the new part, -1 the first free)
    bool part_split(size_t row, std::string &why);
    bool part_delete(size_t row, std::string &why);
    void pick_row(size_t row, int sp, int mp = -1);     // (mp: a drum set's map, -1 the part's default)
    void part_touch(size_t row, int fixed);         // (livetui.toggle_touch: 1 fixed, 0 velocity)
    void part_rotary(size_t row, int mode, double sep);     // (live.set_rotary: -1 its own way, 0 room, 1 mics)
    void set_cabinet(size_t row, int choice);               // (live.set_cabinet: a CAB_CHOICES index, -1 none)
    void set_pickup(size_t row, int choice);                // (live.set_pickup: a PICKUP_CHOICES index, -1 none)
    // A PART's KNOBS (a piano's, piano_knobs.py): knob i to v (its own, in
    // the knob's units), or back to its voice's (forget; i -1 every one) --
    // its patch rebuilt through the setting, as a cabinet rebuilds one
    void set_voicing(size_t row, int knob, double v, bool forget);
    void set_voicing_many(size_t row, const std::vector<std::pair<int, double>> &kv);   // (one rebuild)
    void set_voicings(size_t row, const std::array<double, NV_VK_N> &vk, nv_vkmask vmask);     // (every knob at once: a session's)
    void voicing_apply(size_t row, const std::array<double, NV_VK_N> &vk, nv_vkmask vmask);
    // (the knobs' names in a session: piano_knobs.NAMES)
    static constexpr const char *VK_NAMES[NV_VK_N] = {"felt", "felt_left", "strike", "unison", "lid", "board", "pickup",
                                                            "tine", "gap", "swing", "tonebar", "reed", "pick", "strings", "tone", "pluck", "damper",
                                                            "body", "bow", "players", "spread", "vibrato",
                                                            "buzz", "cup", "bell", "bore", "cup_width", "throat", "shape",
                                                            "lay", "baffle", "jet", "air",
                                                            "tune", "muffle", "stick", "wires", "tip", "ring", "closed",
                                                            "mallet", "resonator", "motor", "musette", "case", "hands", "octave", "phonation", "formant", "point", "sympathetic", "jawari", "action", "pin", "tooth", "thumb",
                                                            "reservoir", "tremolo", "metaphone", "vowel", "cane", "holes", "wind", "groove",
                                                            "section1", "section2", "section3", "section4", "section5", "section6", "section7",
                                                            "timpani", "cymbal", "timpani_on", "cymbal_on",
                                                            "layer1", "layer2", "layer3", "layer4", "layer1_on", "layer2_on", "layer3_on", "layer4_on",
                                                            "pipe_scale", "pipe_mouth", "pipe_cutup", "pipe_windway", "pipe_pressure", "strike_top",
                                                            "dynamics", "tilt"};
    // (variation key v of program p through knob values vk, vmask: the setting's
    //  id against its key-60 class -- 0 none, -1 no more ids)
    int voicing_vid(int p, int v, const std::array<double, NV_VK_N> &vk, nv_vkmask vmask, const std::string &own = "",
                    bool dr = false, int oid = 0) const;     // (oid: a user organ in place of its pipe organ)
    static int with_voice(int v, int vid) { return (v & 0xFFFFF) | (vid > 0 ? vid << 20 : 0); }
    void rotary_refresh();                          // (the host's copies from the parts': a CC82 may have moved them)
    std::chrono::steady_clock::time_point rotary_read{};
    void part_drive(size_t row, double v);          // (an organ's drive knob, live.set_drive: <0 the voice's)
    void part_rotor(size_t row, int v);             // (its rotor's speed, CC80's value: live.set_rotor_speed)
    void part_couplers(size_t row, int v);          // (a divider organ's coupler switches: live.set_couplers)
    int drive_state(size_t row, double *out);       // (nv_part_drive_get's: 1 an organ's, 0 not, -1 unread)
    int amp_state(size_t row, double *out);         // (nv_part_amp_get's: 1 an organ, 2 amplified, 0 neither, -1 unread)
    void messenger_reading(bool on);                // (livetui's M: every part reads a Messenger's chart)
    // THE ON-SCREEN CONTROLS (live's screen_controls; the session's "controls"):
    // the panel's, one sent past the routes (every channel, or its own)
    std::vector<panel::ScreenControl> screen_controls;
    void control_send(int key, int value, int channel);
    // A MOOG PART's KNOBS (livetui's synth pane): a part's panel on a layer
    // read between two blocks (its layers; 0 not a Moog), one turned, one put
    // back to the patch's, the whole sent to a Messenger
    int synth_state(size_t row, int layer, double *pn, char *own);   // (-1: not read, and never was)
    struct SynthRead {
        int n = 0;
        double pn[NV_MK_N];
        char own[NV_MK_N];
    };
    std::map<size_t, SynthRead> synth_cache;        // (row x 2 + layer: the last read -- what a quit saves)
    std::mutex synth_mu;
    void synth_set(size_t row, int layer, int knob, double v);
    void synth_forget(size_t row, int layer, int knob);
    // ...several at once, one post (a natural knob's moves: heard together)
    void synth_set_many(size_t row, const std::vector<std::pair<int, double>> &set, const std::vector<int> &forget);
    // A SYNTH's NATURAL VOICE (native/natural.h): the model its program plays
    // as (-1 none) and each natural knob's x; one turned (or put back: a
    // name, "" every one) -- the panel knobs it moves set from the patch's own
    int natural_state(size_t row, std::map<std::string, double> &xs);
    bool natural_set(size_t row, const std::string &name, double x, bool forget = false);
    static void nat_sync(PartAt &pa);
    int synth_send(size_t row);
    // THE MESSENGER (live's): one set from the panel (--messenger-out; "" none),
    // its knobs read on every part (--messenger), the chart's firmware
    std::string msgr_out;                       // (a log's; a device's is msgr->where())
    bool msgr_reads = false, msgr_pre107 = false;
    bool msgr_reads_set = false;            // (the player switched the reading this run: a Messenger's input no longer turns it on)
    void input_opened(const std::string &path, const std::string &name);
    void input_identity(const std::string &path, const std::string &name, const std::vector<uint8_t> &x);
    // (a Messenger found by its answer: its device, the Messenger watcher's to set when no name says one)
    std::mutex msgr_id_mu;
    std::string msgr_id_path, msgr_id_name;
    MsgrOut *msgr = nullptr;                    // the Messenger's output (found by itself: msgr_auto)
    bool msgr_auto = false;
    bool msgr_connect(const std::string &path, const std::string &name);
    std::vector<std::pair<long long, std::string>> room_at;
    bool follow;
    float L[4096];
    float R[4096];
    std::string dev;
    int fd;
    MidiIns ins;                                // (the inputs open: the panel's I)
    std::vector<std::pair<std::string, std::string>> in_list;  // (the I list as last drawn: its rows' devices)
    bool cli_port = false;                      // (--port or --midi named one: the session's not opened over it)
    Alsa A;
    std::string pcmdev;
    unsigned lat;
    int r;
    std::mutex mu;
    // THE AUDIO THREAD's INPUTS, LOCK-FREE (lfqueue.h): the MIDI and the posted
    // work pushed by any thread (enqueue, post: allocated there), popped by the
    // block without a lock, and handed back through the trash queues to be
    // freed by whoever pushes next (reclaim) -- never freed on the audio
    // thread. What the block holds meanwhile is in arrays reserved once
    // (evs_rt, rx_store, rxo_p; tpend, due_rt the stamped MIDI's, sorted)
    struct Post {
        std::function<void(long long)> f;
    };
    nv::LfQueue<Midi *> mq{1 << 14}, tq{1 << 14}, mtrash{1 << 16};
    nv::LfQueue<Post *> pq{1 << 13}, ptrash{1 << 14};
    std::atomic<int> posted_n{0};
    std::vector<Midi *> evs_rt, tpend, due_rt, mstash;
    std::vector<Post *> pstash;
    std::vector<Midi> rx_store;
    std::vector<const Midi *> rxo_p;
    void enqueue(Midi &&m);
    // MIDI FROM OUTSIDE (the inputs, the app's nv_host_midi): to the engine,
    // or through the MODULE MODE first when one is on (uiapi's module.h: the
    // input read as a GM / GS / MT-32 module reads it). While one is on, the
    // session keeps the setup it set aside (module_saved), not the module's
    std::atomic<bool> module_on{false};
    void (*module_feed)(nv_host *, Midi &&) = nullptr;
    // ...and MIDI stamped with its frame (nv_host_midi_at: the apps'): the
    // module's messages for it heard at that frame too
    void (*module_feed_at)(nv_host *, Midi &&, long long) = nullptr;
    void push_timed(Midi &&m, long long frame);
    std::mutex module_mu;
    sess::J module_saved;
    void input(Midi &&m)
    {
        if (module_on.load(std::memory_order_acquire) && module_feed)
            module_feed(this, std::move(m));
        else if (cold_blocks > 0)
            cold_input(std::move(m));           // (a COLD START: nv_host_set_cold_start)
        else
            enqueue(std::move(m));
    }
    void reclaim();
    void trash(Midi *m);
    void trash(Post *p);
    std::thread reader;
    bool rsync;
    bool nort;
    bool nopanel;
    std::mutex pmu;
    // REAL TIME (nv_host_set_realtime: an app's callback): the block never
    // waits on pmu or mu (busy: next block); and the window's figures
    // carried while its lock is busy
    bool soft_locks = false;
    int gpu_nthr = 4;                           // (--gpu-threads: the GPU setup's team)
    double pend_max = 0.0, pend_sum = 0.0;
    long pend_n = 0;
    float pend_pk[2] = {0.0f, 0.0f};
    double pend_step = 0.0, pend_out = 0.0;     // (the slowest block's split, carried)
    double snap_step = 0.0, snap_out = 0.0;     // (...as published: the window's)
    double pend_st[4] = {0, 0, 0, 0}, snap_st[4] = {0, 0, 0, 0};  // (...its busy slots, GPU, setup, samples)
    double last_split[3] = {0, 0, 0}, pend_split[3] = {0, 0, 0}, snap_split[3] = {0, 0, 0};  // (queued work, events, step)
    double pend_cpu[2] = {0, 0}, snap_cpu[2] = {0, 0};  // (the slowest block's thread CPU time: user, system)
    panel::Snap snap;
    std::atomic<int> learning;
    std::atomic<int> learnt_ch;
    std::atomic<int> learnt_note;
    std::pair<int, int> swallow;
    long underruns;
    long over;
    long blocks;
    double worst;
    double budget;
    bool govern;
    double govern_at = 1.0;                     // (--govern-at: the governor's budget, a fraction of the block's)
    // (a cold start: nv_host_set_cold_start -- the phrase's shift, its warm-up)
    int cold_blocks = 0;
    long long cold_frames = 48000, phrase_shift = 0, last_midi_f = -1;
    double warm_frac = 0.6;
    std::atomic<long long> warm_until{-1};
    std::atomic<long long> blk_n0{-1};          // (the block last begun: an unstamped event's place, the cold start's)
    long long cold_at(long long f, bool on);    // (the frame a phrase's event is heard at: under timed_mu)
    void cold_input(Midi &&m);                  // (a key played, a phrase's shift on it)
    void warm(long long t_in, long long frames, long long next_n0);    // (the waiting block's spare time kept busy)
    double master_now;
    std::atomic<bool> rt_on;
    std::mutex bmu;
    std::condition_variable bcv;
    std::vector<Req> breq;
    std::vector<std::pair<Req, void *>> bdone;
    std::string room_req;
    double room_req_tl[3] = {1.0, 1.0, -1.0};   // (its tail: a GS reverb's, room_req_tl_on)
    bool room_req_tl_on = false;
    void * room_ready;
    bool room_ready_go;
    std::atomic<int> room_idx;
    std::vector<std::string> notes;
    std::function<void(const std::string &m)> note;
    std::function<void()> builder_loop;
    // AN EDITED DRUM KEY's TEMPLATES (live._drum_warm): the host's copy of the
    // drum keys' pitch and pan (the slab keeps the whole of each key's edits),
    // the NRPN selected per channel, each rhythm part's map; and the builds
    // asked (the builder's, or in step after the block: drum_build)
    struct DReq {
        void *c;
        int prog, note, axis;
        int pitch = INT_MIN, pan = INT_MIN;     // (a user set key's: its spec)
        int ud[4] = {-1, -1, -1, -1};
        bool has_ud = false;
    };
    std::map<std::pair<int, int>, std::map<int, int>> huset;    // the user drum sets (live's uset): the host's copy
    // ...each user key's borrowed class, 1 + 128 x its set + its note (0 none), for
    // kit_knobs off the audio thread (huset is the block's: read between blocks)
    std::atomic<int> usrc[2][128]{};
    void drum_warm(int ch, int key, int only_set);
    bool drum_req(int prog, int ch, int key, int tr, void *c, DReq &rq);
    std::vector<DReq> dreq_swap;        // a drum set swapped in: its own keys (swap's; moved to dreq)
    std::vector<DReq> dreq;
    // THE SOLO (live.toggle_solo): how many parts are soloed; a part toggled
    std::atomic<int> solo_n{0};
    void part_solo(size_t row);
    // EACH CHANNEL's ACTIVITY (live.meter), and its CC7 and CC11 as heard
    std::array<std::pair<double, double>, NV_HCH> meter{};
    // each channel's keys struck, a count each and the last velocity (the
    // touch interface's drum pads light from them)
    std::array<std::array<std::atomic<unsigned>, 128>, NV_HCH> key_hits{};
    std::array<std::array<unsigned char, 128>, NV_HCH> key_vel{};
    int hvol[NV_HCH] = {100, 100, 100, 100, 100, 100, 100, 100, 100, 100, 100, 100, 100, 100, 100, 100, 100, 100, 100, 100, 100, 100, 100, 100, 100, 100, 100, 100, 100, 100, 100, 100};
    int hexpr[NV_HCH] = {127, 127, 127, 127, 127, 127, 127, 127, 127, 127, 127, 127, 127, 127, 127, 127, 127, 127, 127, 127, 127, 127, 127, 127, 127, 127, 127, 127, 127, 127, 127, 127};
    std::map<int, std::map<int, std::array<int, 2>>> hdedit;
    int hn_msb[16] = {127, 127, 127, 127, 127, 127, 127, 127, 127, 127, 127, 127, 127, 127, 127, 127};
    int hn_lsb[16] = {127, 127, 127, 127, 127, 127, 127, 127, 127, 127, 127, 127, 127, 127, 127, 127};
    // A VOICE KNOB FROM MIDI (nv.h NV_DST_VOICE, NV_NRPN_VOICE): the VOICE
    // NRPN's data entry, coarse and fine; each channel's knobs waiting for
    // their controller to rest (a 0-1 position, and when it may be applied)
    int vn_msb[16] = {}, vn_lsb[16] = {};
    struct VoicePending {
        double t01 = 0.0, due = 0.0;
        bool on = false;
    };
    std::array<std::array<VoicePending, NV_VK_N>, 16> vpend{};
    void voice_from_midi(int ch, int knob, double t01);
    void voice_settle();
    std::map<int, int> hrmap;
    void drum_set(int ch, int key, int which, int v);
    void drum_build(std::vector<DReq> &q);
    std::function<void()> audio;
    std::thread player;
    std::thread builder;
    // THIS HOST's STOP (its close, its teardown): its builder and its own
    // threads end on it or on g_stop (the process's: Ctrl-C, nvlive's exit)
    // -- a host closed no longer stops the next one opened in the process.
    // Shared: a detached thread of the host's keeps it past the host's delete
    std::shared_ptr<std::atomic<bool>> quit = std::make_shared<std::atomic<bool>>(false);
    bool stopping() const { return g_stop.load() || quit->load(); }
    long long BLK;                          // (the export's block)
    // GPU TRIPS (--gpu-trip=N; the Setup card's BLOCKS PER GPU TRIP, from the next start): N blocks
    // stepped and made at once -- the GPU set up and launched once for them -- and handed out one
    // by one; what arrives meanwhile waits for the next trip. Only where blocks are made ahead of
    // the device (the rubato's render thread, or a test's): a callback that must answer each block
    // in its own time could not carry N at once
    int gpu_trip = 1;                       // (asked: 1, 2, 4 or 8)
    bool trip_test = false;                 // (--test: its blocks made ahead by the test itself -- else only the
                                            //  rubato's render thread may trip: an app's callback must not make
                                            //  N blocks in one call -- Android garbled, BORROW TIME off)
    long long trip_n0 = -1, trip_len = 0;   // (the trip being handed out: its first frame, its frames)
    std::vector<float> trip_buf;            // (its samples, interleaved)
    std::atomic<long> trips_made{0};
    long long eng_due = 0, rec_due = 0;     // (the next block the engine's stats, and a recording's line, are taken at)
    const Export::Reg *rg0;                 // (the start's register)
    int open(int argc, char **argv);        // (-1: opened, else the exit code)
    void start();                           // the workers and the builder, for playing
    // what the panel and a GUI change, between two blocks (live.post)
    void post(std::function<void(long long)> f);
    double gval[15] = {};                   // the globals as they stand (livetui.GLOBALS: the panel's g; 9 mod
                                            // rate, 10-12 the metronome: bpm, ring, level; 13 the standard)
    std::atomic<int> metro_pi{-1};          // the metronome's patch (-1 not built)
    // THE SEQUENCER (eucseq.h; the SEQ card): the host's copy, under seq_mu --
    // seq_apply hands it to the slab between two blocks; the session keeps it
    // (stopped)
    nv::Seq seq_state = nv::seq_default();
    std::mutex seq_mu;
    void seq_apply()
    {
        nv::Seq c;
        {
            std::lock_guard<std::mutex> lk(seq_mu);
            nv::seq_patterns(seq_state);
            c = seq_state;
        }
        post([this, c](long long n0) { nv_part_seq(part, &c, n0); });
    }
    bool metro_building = false;
    void globals_init();
    void set_global(int i, double v);
    // the patches: every program and set, and the variations, which are native
    std::vector<std::string> pnames;
    std::vector<char> pnative, vnative;
    void patches_init();
    void pick(int sp);                      // sp: a program, 128 + a set, 256 + a variation (vpv's)
    void panic();
    // PANIC IS A RESET OF THE RENDERING (Ben, 2026-12-08: "whenever we have a bug, we need the
    // panic button to reset the whole engine state ... Not the config, just the rendering
    // state"): the panel's key lets go of more than the keys -- everything sounding stopped and
    // the effects' memories emptied (nv_part_reset), the two timelines of borrowed time begun
    // again with nothing owed, the stamped MIDI still waiting dropped, a cold phrase forgotten,
    // the output begun again with nothing queued, the audio thread's real-time given back where
    // the guard took it. The session (programs, knobs, levels, routes, the device's settings) is
    // not touched. What it found is written to the log, so a stuck state says what it was.
    // (panic() itself stays the keys let go: a file stopped or sought, the module mode)
    void reset();
    std::atomic<bool> reset_time{false};    // (asked: the pulling thread's, between pulls -- render_reset)
    std::atomic<bool> reset_dev{false};     // (asked: the player thread's, which owns the output)
    std::atomic<long> resets{0};
    bool drop_notes = false;                // (the block the reset lands in: the notes queued before it not struck)
    void render_reset();
    // A HOST LET GO (an in-process --test run's, nv_live_render_test): its part
    // and its workers, its patches, the export's map -- the rest with the object
    void teardown();
    // (the Files card's audio player: made when first asked, mixed after the part's output)
    std::atomic<void *> aplay{nullptr};
    void *aplay_get()
    {
        void *p = aplay.load();
        if (!p) {
            void *n = nv_aplay_new(SR);
            if (aplay.compare_exchange_strong(p, n))
                p = n;
            else
                nv_aplay_free(n);
        }
        return p;
    }
    std::atomic<bool> builder_busy{false};
    int building();
    // THE BUILD UNDER WAY (the panel's progress): templates done of the
    // total, and what it is (bmu); total 0 none
    long bp_done = 0, bp_total = 0;
    std::string bp_name;
    long long bp_est = 0;                   // (its size, estimated or known: 0 not known)
    bool bp_over = false;                   // (...over the patches' budget: its middle octaves first)
    // EACH PATCH's SIZE BUILT WHOLE, KEPT (A5): patch_sizes.json beside the
    // session -- the room a patch needs known before it builds, next time
    std::map<long long, long long> sizes_known;
    double sizes_sr = 0.0;
    void sizes_load();
    void sizes_save();
    bool progress(long *done, long *total, std::string *name, long long *est = nullptr, bool *over = nullptr);
    MidiParse midi_in;                      // (nv_host_midi's)
    std::mutex midi_in_mu;
    long long play_n0 = 0;                  // (nv_host_render's)
    std::vector<float> play_buf;
    // AN APP's AUDIO CALLBACK (nv_host_pull, nv_host_midi_at): MIDI stamped
    // with its sample, held until the block it falls in; the last block's
    // frames not yet handed out (pull_pos of BLK taken)
    std::mutex timed_mu;                    // (the parse's, on the threads that stamp: never the audio thread's)
    MidiParse timed_parse;
    int pull_pos = -1;                      // (-1: none rendered yet)
    // RUBATO (nv_host_set_rubato; host.cpp): the blocks rendered on their own
    // thread into a ring -- the logical timeline -- the callback (the
    // physical) waiting for them only to a deadline, holding past it
    bool rub_on = false;
    // (rubato wished for: on by default, the Setup card's switch, the session's
    // "rubato"; nvlive's live loop turns it on and off between callbacks)
    std::atomic<bool> rub_wish{true};
    // (the interface's language, the session's "language": "" or "auto" follows the system; the
    //  interface reads and sets it, the session save reads it -- under lang_mu)
    std::string lang;
    std::mutex lang_mu;
    // (the interface's own preferences, the session's "ui": {"touch": {...}, ...} -- the engine keeps
    //  them whole for the interface; under lang_mu too)
    sess::J ui;
    double rub_frac = 0.75;                 // (of a callback's length: how long it waits)
    std::thread rub_thread;
    std::atomic<bool> rub_stop{false};
    std::vector<float> rub_ring;            // interleaved stereo, rub_cap frames
    long long rub_cap = 0;
    std::atomic<long long> rub_made{0};     // frames rendered into the ring, ever (the render thread's)
    std::atomic<long long> rub_took{0};     // frames handed out from it (the callback's)
    std::atomic<long long> rub_want{0};     // frames the callback wants made
    // THE TWO TIMELINES: the logical -- the music, as far as it has been
    // handed out (rub_took, a frame of the ring) -- and the physical -- the
    // frames the device has taken (rub_phys). Their difference is the time
    // borrowed: a hold lets the physical run on while the logical waits, a
    // return lets the logical catch up. MIDI comes in physical time and is
    // placed in logical (nv_host_midi_at: less the difference)
    std::atomic<long long> rub_phys{0};
    long long rub_base = 0;                 // (the engine's frame the rubato's ring began at: its frame k is rub_base + k)
    long long rub_owed_now() const { return rub_phys.load(std::memory_order_relaxed) - rub_took.load(std::memory_order_relaxed); }
    bool rub_hold = false;                  // the last callback ended in a hold (the logical waiting)
    bool rub_ringing = false;               // ...filled by the partials ringing on (else the replay)
    long long rub_run = 0;                  // frames the hold has filled so far
    std::atomic<long> rub_holds{0};         // callbacks that held
    std::atomic<long long> rub_held{0};     // frames held, ever
    nv::RtSem rub_go, rub_done;
    nv::RubFill rub_fill;                   // the held moment's sound (the callback's)
    // SEPARATE OUTPUTS (a host's tracks on this engine; nv_part_outs): og_n groups. A block's
    // -- og_blk, group g's at g x 2 BLK, interleaved -- beside the mix's; through the rubato
    // each in a ring of its own (og_ring), held and returned as the mix is, a replay of its
    // own for a held moment (og_fill); a pull's frames in og_pull (group g's at g x 2 x
    // og_pull_n). Set between two blocks (outs_set, posted)
    int og_n = 0;
    std::vector<float> og_blk, og_ring, og_pull;
    int og_pull_n = 0;
    std::vector<nv::RubFill> og_fill;
    void outs_set(int n, const signed char *of);
    int apply_unit = -1;                    // (apply_setup for a unit's state: its channel, nv_host_unit_apply; -1 the whole rig)
    bool apply_unit_first = false, apply_unit_globals = false;
    std::atomic<bool> og_req{false};        // (asked by a unit that came or went: taken by the loop between two blocks)
    std::mutex og_req_mu;
    int og_req_n = 0;
    signed char og_req_of[256];
    void og_take();                         // (after a block: the part's groups into og_blk)
    // RETURNING THE TIME: while frames are owed the render thread renders that
    // much further ahead, and the callback cuts them out of what is made -- a
    // crossfade between the two real streams -- once no event falls in the
    // stretch cut (rub_evr: the last blocks that took one, the render thread's)
    bool rub_return = true;
    bool rub_silent = false;                // (a test's: holds silent, as a late block was)
    enum { RUB_EVN = 64 };
    std::atomic<long long> rub_evr[RUB_EVN];
    std::atomic<unsigned> rub_evn{0};
    bool rub_events_in(long long a, long long b) const;     // (a block that took an event overlaps [a, b))
    std::atomic<long> rub_returns{0};
    std::atomic<long long> rub_returned{0};
    // THE PARTIALS RINGING ON (--gpu-span; nv_part_extend): a hold filled by
    // the logical moment's GPU block run on (rub_ext_n: frames so, ever)
    std::atomic<long long> rub_ext_n{0};    // frames played so, ever
    // (the ringing's next RUB_LOOK frames, made with its last: the crossfade's
    // source when the late block comes, and the waveform a splice is matched to)
    enum { RUB_LOOK = 512, RUB_SEEK = 960 };
    static constexpr double RUB_MAX_OWED_S = 0.1;   // (the most borrowed before a return is made beside an event)
    // THE SUPERVISOR (Ben, 2026-12-11: "never forget a debt without a warning"): A STALL -- no
    // block made for this long while the device ran on, and that much owed -- is past repaying
    // to a beat anyone still plays: the timing is begun again as PANIC begins it, the debt let
    // go, counted here and SAID (the interface's notice, whose key opens THIS DEVICE). A machine
    // merely behind -- late blocks, still coming -- is not this: its debt is repaid, all of it
    static constexpr double RUB_RESET_OWED_S = 0.5;
    long long sup_made = -1, sup_idle = 0;          // (the pulling thread's: blocks made as last seen, frames pulled since)
    std::atomic<long> time_resets{0};
    std::atomic<long long> time_forgiven{0};        // (frames let go by them, in all)
    // A RETURN IS MADE IN PIECES: no more than this cut at once, so the render
    // thread is never asked further ahead than a piece (nv_host_pull_rubato)
    static constexpr double RUB_PIECE_S = 0.02;
    double rub_piece_s = RUB_PIECE_S;               // (nv_host_set_rubato_piece: 0, all that is owed in one cut -- as it was)
    float rub_xl[RUB_LOOK], rub_xr[RUB_LOOK], rub_rl[RUB_LOOK], rub_rr[RUB_LOOK];
    // (--test's: each block's own work in place of timed_due + render_block --
    // nvlive's file events and switches; true if it took an event -- and the
    // stalls it injects)
    std::function<bool(long long n0, float *buf)> rub_block;
    long rub_stall_every = 0;
    long long rub_stall_from = 0, rub_stall_to = -1;    // (...only between these frames of the music: to < 0, throughout)
    int rub_rt_prio = -1;                   // (the render thread real-time at this priority: nvlive's live --rubato)
    double rub_stall_ms = 0.0;
    void rub_loop();
    // (in step, --test's: the room's tail to install after the block, the
    // programs asked for built in step; asks: a program change heard)
    void render_block(long long n0, float *buf, bool step = false);
    // --record=FILE: what was played, as it was taken -- each event, each
    // swap, and the blocks (time, slots, shed, peak) -- written by its own
    // thread (nvlive's), for a replay through --test
    // THE SESSION (live's session.json, shared with live.py; session.h):
    // read in main before the part is built, its program the part's and its
    // routes the router's; the rest applied once playing (session_apply);
    // written back at quit and every 2 s it changed (session_save)
    sess::J session;
    bool session_on = false;
    int room_asked = -1;                    // a room asked for (set_global 8), until it is the room
    std::string session_path, session_written;
    std::vector<std::array<int, 7>> session_routes;
    bool session_routes_set = false;
    void session_apply();
    void apply_setup(const sess::J &d, bool at_start);   // (a session's at the start; a preset's while playing)
    // SCENES AND PRESETS (live's scenes.json, presets.json, beside the session)
    std::vector<std::string> scene_cached;
    bool scene_inline = false;              // (no blocks to come: --test's end, read here)
    std::vector<std::string> scene_now();
    bool cmx_read(int ch, nv::Cmx &m);       // (the controller matrix: the panel's C)
    bool udrum_read(panel::Host::USets &u);  // (the user drum sets: the panel's U, the session)
    void udrum_queue(int s, int key, int code, int v);
    int scene_recall(const std::vector<std::string> &events);
    // A SCENE WITH THE VOICE CARD's KNOBS (Ben, 2026-12-03: "savable in the scene state"): the
    // events as before, each part's knobs (with the voice they are of) and the voices' defaults --
    // {"events": [...], "parts": [{row, program, variation, knobs}], "voice_defaults": {...}}; a
    // scene of events alone (a list: older, or live.py's) still read
    sess::J scene_take();
    std::string scene_put(const sess::J &scene);
    // THE VOICE CARD's DEFAULTS (Ben, 2026-12-03: "set default" and "reset", a default of the voice
    // everywhere): a voice's knobs -- by program and GS variation -- that any part picking it starts
    // from, and RESET puts back; kept in the session (voice_defaults) and in scenes. A part's knobs
    // as the session keeps them: voicing, natural, natural_hand, synth, synth_b
    sess::J voice_defaults = sess::obj();
    std::mutex vd_mu;
    static std::string voice_key(int program, int var) { return std::to_string(program & 127) + ":" + std::to_string(var & 4095); }
    bool voice_of(size_t row, int &program, int &var);                  // (false: no part, or a drum set's)
    sess::J knobs_of(size_t row);
    void knobs_put(size_t row, const sess::J &k, bool fresh = false);   // (exactly these: every other knob the voice's own;
                                                                        //  fresh: a voice just swapped in -- its knobs behind the swap)
    bool voice_default(size_t row, const std::string &what, std::string &err);    // ("set", "clear", "reset")
    bool voice_default_has(size_t row);
    void default_apply(size_t row, int program, int var, bool fresh = false);
    std::string presets_path() const, scenes_path() const;
    // THE PRESETS: the shipped defaults (ui/presets_default.json beside the
    // program, the app's bundle) under the player's own (presets.json beside the
    // session), the player's winning a name both have; d an object of them
    std::string presets_default_path() const;
    bool presets_read(sess::J &d, std::set<std::string> *defaults = nullptr, std::set<std::string> *mine = nullptr) const;
    // (var the part's whole key: a USER ORGAN rides its voicing id -- var >> 20 -- in place of the frame's)
    const OrganSpec *organ_of(int prog, int var) const;      // (live._organ_class)
    // THE STOPS a voice shows (the export's LSTOP; a user organ's from its description)
    const Export::Stops *stops_for(int prog, int var) const;
    // USER ORGANS (the organ builder's): organs.json beside the session, each built
    // on the device (nv_uorgan_build) on a built-in organ's FRAME -- its console,
    // divisions, wind, boxes -- and played on the frame's program and variation by a
    // voicing id naming it (oid). Kept for the run (pointers stay: never erased,
    // a deleted one marked gone); an edited one built again (a new oid)
    // THE BUILDER's LAYERS (organlib.h): the built-in organs' pipes, ranks and divisions (ids
    // "audsley:..." / "french:..." / "german:...", read-only), each built-in's organ record; read once
    std::mutex lib_mu;
    bool lib_read = false;
    olib::Libs lib;
    // (a built-in console's keyboards by name, as its shipped description has them; by program * 1000 +
    //  variation: the Stops card's pages are named by them where its area shows a row at a time)
    std::map<int, std::vector<std::string>> lib_kbd_names;
    std::map<std::string, sess::J> lib_organs;          // ("audsley", "french", "german": as shipped, split)
    olib::Libs mine;                                    // (the player's own: pipes.json, ranks.json, divisions.json)
    void lib_load();
    olib::Libs lib_with_mine();                         // (both, one set of ids: a copy)
    sess::J lib_selftest();                             // (builder_check: layers compiled + consoles from divisions)
    static constexpr int USER_BANK0 = 100, USER_SLOTS = 26;     // (program 19, banks 100-125: free in every map)
    // THE PIPE KINDS (patch_map.PIPE_KINDS_BANK): the organ whose ranks are the kinds a built organ's pipes
    // are made of -- an open principal, a stopped flute, a string, the reeds. No picker names it.
    static constexpr int PIPE_KINDS_BANK = 99;
    // THE PIPE BENCH (19.43 "Voiced Pipe", tonelib.VoicedPipeProperties; made 2026-12-09 as GS 16.29,
    // which is a synth fitted to this pipe instead): ONE PIPE across the keyboard -- Audsley's Grand Principal 8 -- its VOICE card the voicer's bench: SCALE, MOUTH, WINDWAY (NV_VK_PIPE_*; not its cut-up or pressure: hostsession.cpp's BENCH_KNOB,
    // the BUILDER's pipe's own values and ranges). A setting is the pipe SIMULATED AGAIN
    // (nv_uorgan_rank_voice, its speech scaled from the reference's modes: ~2 s on a laptop) and
    // the part's organ copied with that pipe's tables in the stop's place (nv_uorgan_revoice): the same
    // ranks in the same places, so the part's stop word draws it as before; the setting's id carries
    // that organ (voicing_vid). Heard when it is ready: until then the part plays as it did.
    static constexpr int BENCH_PROG = 19, BENCH_VAR = 43;       // (patch_map.PIPE_BENCH)
    struct Bench {
        std::mutex mu;
        bool read = false;                  // (audsley.json read)
        sess::J desc;                       // (his organ's description: null where it could not be read)
        double v0[5] = {0, 0, 0, 0, 0};     // (the pipe as built: d, mouth, cutup, flue, pressure)
        bool have_base = false;
        sess::J base;                       // (the pipe as built, voiced the bench's way: the moves are against it)
        std::map<std::string, int> oid;     // (a setting's organ, by its values)
        std::string want;                   // (the setting asked for and not yet built: the newest wins)
        double want_v[5] = {0, 0, 0, 0, 0};
        bool busy = false;
        std::string err;                    // (the last setting that could not be built, and why)
        std::thread th;
        volatile int cancel = 0;
    };
    mutable Bench bench;
    static bool bench_is(int prog, int var) { return (prog & 127) == BENCH_PROG && (var & 4095) == BENCH_VAR; }
    void bench_read() const;
    nv_vkmask bench_knobs(int prog, int var, double *v0) const;         // (its five knobs, their values as built)
    int bench_oid(const std::array<double, NV_VK_N> &vk, nv_vkmask vmask, int now) const;    // (the setting's organ; `now` until it is built)
    void bench_job();
    bool bench_rank(const double *v, sess::J &rank, double &own, std::string &err);      // (the pipe at v: its rank, moved; its level's move, dB)
    // THE PIPE AS A SYNTH (GS 16.29 "Digi Church"; native/natural.h's pipe model): a part's natural
    // knobs asked of the bench -- the pipe simulated, the panel fitted to it (pipe_synth_fit), the
    // fitted knobs set on the part (those not set by hand). The newest asked of a row wins.
    struct PipeAsk {
        double v[5];
        std::set<int> hand;
    };
    std::map<size_t, PipeAsk> psy_want;      // (bench.mu)
    // WHAT THE CARD TELLS OF THE PIPE (a row's; bench.mu): 1 its pipe being simulated, 2 the pipe as set does
    // not speak (the sound stays as it was), 3 it could not be voiced -- 0 nothing to tell
    std::map<size_t, int> psy_note;
    int pipe_note(size_t row);                  // (a synth's fitted pipe or the bench's own, whichever the part is)
    bool psy_busy = false;
    std::thread psy_th;
    void pipe_synth_ask(size_t row, const std::map<std::string, double> &xs, const std::set<int> &hand);
    void pipe_synth_job();
    void bench_close();
    bool bench_build(const double *v, int &oid, std::string &err);
    std::string layers_path() const;                    // (layers.json beside the session: the player's pipes, ranks, divisions)
    void mine_load();
    bool mine_church = false;               // (layers.json named the retired church organ's pipes: converted, to write)
    bool mine_write();
    // an organ saved before the layers (a description on a frame) as an organ record: each rank,
    // pipe and division a built-in's where it is one, unchanged, else the player's own
    sess::J legacy_layout(const sess::J &desc, int fp, int fv);
    int free_slot() const;                              // (uorg_mu held: the first free, -1 full)
    // a console from an organ record's divisions (each division's source organ and index)
    bool lib_plan(const sess::J &organ, const olib::Libs &L, NvConsolePlan &pl, std::string &err);
    struct UOrgan {
        std::string id, name;
        int fp = 19, fv = 0;                // (its frame: program, variation)
        std::string desc;                   // (its description, JSON: organ_construct.describe_organ's)
        std::string layout;                 // (its organ record, layers by id -- its console from its divisions; "" an old one: its frame's)
        int slot = -1;                      // (its place in the user bank: program 19, bank USER_BANK0 + slot)
        OrganSpec *og = nullptr;
        int oid = 0;
        bool gone = false;
        bool hidden = false;                // (the builder card's draft: played, never listed or written)
        Export::Stops st;                   // (its card's: names = its ranks' keys, labels, rows)
    };
    mutable std::mutex uorg_mu;
    std::vector<std::unique_ptr<UOrgan>> uorgs;
    bool uorg_compile(UOrgan &u, std::string &err);     // (its desc from its layout and the layers)
    bool uorgs_read = false;
    std::string uorgs_path() const;
    void uorgs_load();                      // (once: organs.json read, each built)
    int uorgs_pack(const std::string &path);
    void uorg_remember(const sess::J &parts);  // (a user organ's default: the stops last drawn on a part playing it)   // (the built ones in the user bank, for a render: uorgfile.h; how many, -1 not written)
    bool uorgs_write() const;
    bool uorg_build(UOrgan &u, std::string &err);
    const UOrgan *uorg_by_id(const std::string &id);
    const UOrgan *uorg_by_oid(int oid) const;
    int uorg_pick(const std::string &id);   // (its pick code: UORG_PICK + its index; -1 none)
    static constexpr int UORG_PICK = 0x10000;
    bool uorg_save(const std::string &id, const std::string &name, int fp, int fv, const std::string &desc, std::string &err,
                   std::string &id_out,
                   const std::string &layout = std::string());
    bool uorg_delete(const std::string &id);
    // THE BUILDER CARD's DRAFT: an organ opened to be voiced (one of mine, or a copy of a
    // built-in's shipped description, ui/organs/), played on a part as a hidden user organ;
    // each rank voiced again on a thread of its own (nv_uorgan_rank_voice: seconds), the draft
    // built anew and the parts on it picked to it; saved as one of mine, or reverted
    struct Draft {
        bool on = false;
        std::string id;                     // (the organ of mine it is, "" not saved yet)
        std::string name;
        int fp = 19, fv = 40;
        sess::J desc;                       // (now)
        sess::J first;                      // (as first opened: every rank's "old")
        sess::J pool;                       // (its frame's built-in organ: the ranks a NEW stop takes its level from)
        std::string saved;                  // (as last saved, JSON: dirty when it differs)
        std::map<std::string, sess::J> base;    // (each rank's first build as the device voices it: the gain rule's "old")
        std::map<std::string, std::pair<double, double>> delta;    // (each voiced rank's balance move and table power move, dB)
        double ref_shift = 0.0;             // (the reference rank's balance level moved, dB)
        std::set<std::string> fresh;        // (ranks placed since the organ opened, their first their template's: voiced once by the physics)
        int uidx = -1;                      // (its hidden organ in uorgs)
        std::map<size_t, int> sent;         // (rows picked to it whose pick has not run yet: draft_install)
        bool dirty = false;
        // the job
        bool busy = false;
        std::string job_rank, job_err;
        double job_prog = 0.0;
        volatile int cancel = 0;
        double job_s = 0.0;
        // THE LAYERS (builderhost.inc): an organ of the player's, its record; UNDO's; the row it was
        // opened on; its slot; ranks waiting to be voiced (class, build)
        bool layered = false;
        sess::J layout;
        std::vector<sess::J> undo;
        int row = -1, slot = -1;
        std::string built;                  // (the record its bank build was made from; keep: build it when the voicing ends)
        bool keep = false;
        std::deque<std::pair<std::string, std::string>> queue;
        void reset()                        // (all but the job's cancel flag, which the voicer may still read)
        {
            on = layered = busy = dirty = false;
            id.clear(), name.clear(), saved.clear(), job_rank.clear(), job_err.clear();
            fp = 19, fv = 40, uidx = -1, row = slot = -1;
            sent.clear();
            desc = first = pool = layout = sess::J();
            base.clear(), delta.clear(), undo.clear(), queue.clear();
            ref_shift = job_prog = job_s = 0.0;
        }
    };
    std::mutex keep_mu;                     // (PartAt keep_drawn / keep_oid)
    mutable std::mutex draft_mu;
    Draft draft;
    std::thread voicer;
    std::string ui_file(const char *rel) const;     // (a shipped file under ui/: presets_default_path's place)
    bool draft_install(std::string &err);   // (the draft's desc built and played: the parts on it picked to it)
    bool draft_voice(const std::string &rank, const sess::J &build, std::string &err);
    bool draft_save(const std::string &name, std::string &err);
    void draft_revert();
    void draft_close();
    sess::J draft_state(bool full);
    bool draft_playing();
    void draft_job(const std::string &rank, const std::string &build);
    void draft_gains();                     // (every rank's gain from its first and its moves: the gain rule)
    // THE BUILDER CARD BY LAYERS (builderhost.inc)
    olib::Libs lib_with_mine_locked();
    bool b_recompile(std::vector<std::pair<std::string, std::string>> &to_voice, std::string &err);
    void b_sync();
    bool b_changed(std::string &err, bool keep_undo = true);
    void b_mark();
    void b_tidy_rows();
    bool b_open(size_t row, std::string &err);
    bool b_organ_new(const std::string &name, size_t row, std::string &err);
    sess::J b_lists();
    sess::J b_get(const std::string &id);
    bool b_pipe_new(const std::string &type, double length, const std::string &from, std::string &id, std::string &err);
    bool b_pipe_set(const std::string &id, const sess::J &pipe, std::string &err);
    bool b_revoice(const std::function<bool(const std::string &rid, sess::J &build)> &edit, std::string &err);
    bool b_delete(const std::string &id, std::string &err);
    bool b_rank_new(const std::string &pipe, std::string &id, std::string &err);
    bool b_rank_set(const std::string &id, const sess::J &changes, std::string &err);
    bool b_division_new(const std::string &from, std::string &id, std::string &err);
    bool b_layer_name(const std::string &id, const std::string &name, std::string &err);
    // THE BUILDER SAVES ITSELF (Ben 2026-12-05 "save itself with undo and/or delete"): before each change
    // the open organ's record (one of the player's) and the player's layers, for UNDO (draft_mu); after it
    // the record written (b_record_save: organs.json, no build -- the parts play the draft's own); the
    // bank's build made again as the card closes (b_keep)
    std::vector<sess::J> b_hist;
    sess::J b_snapshot();
    void b_hist_push(sess::J s);
    bool b_hist_undo(std::string &err);
    void b_record_save();
    void b_keep();
    bool b_division_set(const std::string &id, const sess::J &changes, std::string &err);
    bool b_organ_division(const std::string &add, int remove_at, std::string &err);
    bool b_stop_add(const std::string &rid, int division, std::string &name, std::string &err);
    bool b_stops_out(const std::string &stop, int clear_division, std::string &err);
    bool b_solo(size_t row, const std::string &stop, std::string &err);
    bool b_label(const std::string &stop, const std::string &label, std::string &err);
    sess::J b_state();
    bool moog_pn_of(int prog, int var, double *pn) const;    // (live._moog_class)
    std::vector<std::string> pending_drawn; // a preset's stops (names), for its organ once it is swapped in
    int pending_drawn_prog = -1;
    int pending_drawn_var = 0, pending_drawn_oid = 0;   // (...that organ alone: its variation, or the player's organ -- all are program 19)
    bool pending_drawn_in = false;          // ...and whether that organ has come in yet
    std::vector<std::array<int, 7>> routes_replaced;     // (a preset's routes, for the panel's copy)
    sess::J session_state(const std::vector<std::array<int, 7>> &routes);
    bool session_save(const std::vector<std::array<int, 7>> &routes);
    bool recording = false;
    std::mutex rec_mu;
    std::vector<std::string> recq;
    void rec(const char *fmt, ...);
    bool asks = true;
    void *step_room = nullptr;
    bool step_room_go = false;               // (a switch to install: dry's tail is none)
    long step_swaps = 0;
    double last_step_ms = 0.0, last_out_ms = 0.0;    // (the block's events and step; its render)
    int run(int argc, char **argv);
};

#endif
