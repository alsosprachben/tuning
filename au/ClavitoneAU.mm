// ClavitoneAU.mm -- see ClavitoneAU.h
#import "ClavitoneAU.h"
#include <mutex>
#import <AVFoundation/AVFoundation.h>
#import <CoreMIDI/CoreMIDI.h>
#include <algorithm>
#include <cmath>
#include <cstring>
#include <string>
#include <vector>
#include "host.h"

AudioComponentDescription ClavitoneAUDescription(void)
{
    AudioComponentDescription d = {};
    d.componentType = kAudioUnitType_MusicDevice;
    d.componentSubType = 'Clav';
    d.componentManufacturer = 'Clvt';
    return d;
}

#include <atomic>
#include <mach/mach.h>
#include <os/proc.h>
#include <TargetConditionals.h>
#include <chrono>
#include <thread>

// THE APP's OWN LOOP UNDER THE UNIT (native/nvlive.cpp, hosted): its audio thread fills a queue as
// it does for a device, and the host's render call reads the queue as a device's callback would --
// so the queue's depth (THIS DEVICE's AUDIO BUFFER), borrowed time and the device's kept settings
// are the app's, at work here (Ben, 2026-12-11: "treat the callback as a consumer of what would
// have been a low-level output buffer"). One loop a process: a second unit there pulls its
// engine itself, as every unit did before.
extern "C" nv_host *nv_live_hosted_start(int argc, char **argv);
extern "C" void nv_live_hosted_take(nv_host *h, float *out, int n, int wait_ms);
extern "C" int nv_live_hosted_queue(nv_host *h);
extern "C" void nv_live_hosted_stop(nv_host *h);
extern "C" nv_host *nv_live_hosted_now();
extern "C" int nv_live_hosted_attach(nv_host *h);
extern "C" int nv_live_hosted_detach(nv_host *h, int part);
extern "C" void nv_live_hosted_take_part(nv_host *h, int part, float *out, int n, int wait_ms, long long when);
extern "C" int nv_live_hosted_idle(nv_host *h, int part);
extern "C" long long nv_live_hosted_when(nv_host *h, int part);
extern "C" int nv_live_hosted_state(nv_host *h, int part, char *buf, int cap);
extern "C" int nv_live_hosted_state_apply(nv_host *h, int part, const char *text);
extern "C" void nv_live_hosted_midi_at(nv_host *h, const uint8_t *msg, int n, long long frame);
// (units come and go on any thread: the one loop found, begun, joined and left under this)
static std::mutex g_loop_mu;

namespace {

// THE ENGINE's RATE TO THE HOST's. The export is rendered at one rate (48 kHz);
// a host at another is given a windowed-sinc reading of it: TAPS engine frames
// around each output frame's own time, PHASES rows of the kernel between two
// frames (the two nearest rows mixed), the cutoff under the lower of the two
// rates' halves. At the engine's own rate the frames pass as they are.
struct Core {
    enum { TAPS = 32, PHASES = 512 };
    nv_host *h = nullptr;
    int esr = 48000;
    double host_rate = 48000.0, step = 1.0, pos = 0.0;
    bool direct = true;
    int have = 0, max_frames = 0;
    std::vector<float> fl, fr, table, out_l, out_r;
    // (hosted: the engine's frames taken from the app's loop's queue, interleaved there. A host
    //  rendering faster than the clock -- a bounce -- waits for the loop; one that plays never does)
    bool hosted = false;
    // ONE ENGINE FOR EVERY UNIT IN THE PROCESS: the first begins the app's loop, the others join
    // it; each is ONE PART of its sixteen (part: its notes go there, its sound comes from that
    // part's own output and queue once there are two)
    int part = 0;
    // (hosted: the engine's frame the event now being given belongs at -- the render block sets
    //  it for each event from the queue's place and the event's offset; -1: played as it comes)
    long long ev_at = -1;
    std::atomic<bool> offline{false};
    std::vector<float> il;

    void pull(float *L, float *R, int n)
    {
        if (!hosted) {
            nv_host_pull(h, L, R, n);
            return;
        }
        if ((int)il.size() < 2 * n) {           // (never: setup sizes it for the most a render may ask)
            memset(L, 0, (size_t)n * sizeof(float));
            memset(R, 0, (size_t)n * sizeof(float));
            return;
        }
        nv_live_hosted_take_part(h, part, il.data(), n, offline.load(std::memory_order_relaxed) ? 2000 : 0, -1);
        for (int i = 0; i < n; i++) {
            L[i] = il[2 * i];
            R[i] = il[2 * i + 1];
        }
    }

    // THE ENGINE KEPT TURNING WHEN THE HOST DOES NOT RENDER. The engine's messages, its program
    // changes and every question the session asks of it (nv_host_session_text) are answered by
    // the thread that pulls its audio. A host that has stopped pulling -- its engine paused, a
    // save as the project closes, a unit made only to be given a state -- would wait on answers
    // that never come (measured: a state read took seconds and came back unapplied). So a thread
    // of ours pulls the engine at its own pace into nothing whenever the host has not for IDLE_MS;
    // `busy` is the one door: the host's render never waits at it (a buffer of silence if our
    // pull is inside, once, as the host starts again).
    enum { IDLE_MS = 100, PUMP = 512 };
    std::atomic<bool> busy{false}, quit{false};
    std::atomic<long long> last_pull_ns{0};
    std::thread pump;

    static long long now_ns()
    {
        return std::chrono::duration_cast<std::chrono::nanoseconds>(std::chrono::steady_clock::now().time_since_epoch()).count();
    }

    void start_pump()
    {
        quit = false;
        pump = std::thread([this] {
            std::vector<float> l(PUMP), r(PUMP), both(2 * PUMP);
            const auto period = std::chrono::nanoseconds((long long)(1e9 * PUMP / (double)esr));
            while (!quit) {
                if (now_ns() - last_pull_ns.load() > IDLE_MS * 1000000LL && !busy.exchange(true)) {
                    if (now_ns() - last_pull_ns.load() > IDLE_MS * 1000000LL) {
                        if (hosted) {           // (the loop's writer kept from waiting at a full queue)
                            if (nv_live_hosted_idle(h, part))
                                nv_live_hosted_take_part(h, part, both.data(), PUMP, 0, -1);
                        } else
                            nv_host_pull(h, l.data(), r.data(), PUMP);
                    }
                    busy = false;
                }
                std::this_thread::sleep_for(period);
            }
        });
    }

    void stop_pump()
    {
        quit = true;
        if (pump.joinable())
            pump.join();
    }

    static double bessel0(double x)
    {
        double s = 1.0, t = 1.0;
        for (int k = 1; k < 40; k++) {
            t *= (x / (2.0 * k)) * (x / (2.0 * k));
            s += t;
        }
        return s;
    }

    void setup(double rate, int max_n)
    {
        host_rate = rate > 0 ? rate : (double)esr;
        max_frames = max_n;
        out_l.assign((size_t)max_n, 0.f);
        out_r.assign((size_t)max_n, 0.f);
        direct = std::fabs(host_rate - (double)esr) < 1e-6;
        step = (double)esr / host_rate;
        const double fc = std::min(1.0, host_rate / (double)esr) * (step > 1.0 ? 0.94 : 1.0);
        const double beta = 9.0, half = TAPS / 2.0, i0b = bessel0(beta);
        table.assign((size_t)(PHASES + 1) * TAPS, 0.f);
        for (int r = 0; r <= PHASES; r++) {
            double row[TAPS], sum = 0.0;
            for (int k = 0; k < TAPS; k++) {
                const double d = (double)k - (half - 1.0) - (double)r / PHASES;
                const double x = M_PI * fc * d;
                const double u = d / half;
                const double w = std::fabs(u) < 1.0 ? bessel0(beta * std::sqrt(1.0 - u * u)) / i0b : 0.0;
                row[k] = (std::fabs(x) < 1e-12 ? 1.0 : std::sin(x) / x) * fc * w;
                sum += row[k];
            }
            for (int k = 0; k < TAPS; k++)
                table[(size_t)r * TAPS + k] = (float)(row[k] / sum);
        }
        const size_t cap = (size_t)std::ceil((double)max_n * step) + 4 * TAPS + 16;
        fl.assign(cap, 0.f);
        fr.assign(cap, 0.f);
        il.assign(2 * std::max(cap, (size_t)max_n), 0.f);
        have = TAPS;                  // (silence before the first frame: the kernel's reach)
        pos = TAPS / 2.0;
    }

    // n frames at the host's rate (the audio thread's)
    void render(float *L, float *R, int n)
    {
        if (n <= 0)
            return;
        if (direct) {
            pull(L, R, n);
            return;
        }
        const int need = (int)std::floor(pos + (double)(n - 1) * step) + TAPS / 2 + 1;
        if (need > have) {
            const int more = std::min(need - have, (int)fl.size() - have);
            if (more > 0) {
                pull(fl.data() + have, fr.data() + have, more);
                have += more;
            }
        }
        const float *tb = table.data();
        for (int i = 0; i < n; i++) {
            const int i0 = (int)pos;
            const double fp = (pos - (double)i0) * PHASES;
            const int r = (int)fp;
            const float m = (float)(fp - (double)r);
            const float *a = tb + (size_t)r * TAPS, *b = a + TAPS;
            const float *xl = fl.data() + i0 - TAPS / 2 + 1, *xr = fr.data() + i0 - TAPS / 2 + 1;
            float sl = 0.f, sr = 0.f;
            for (int k = 0; k < TAPS; k++) {
                const float c = a[k] + (b[k] - a[k]) * m;
                sl += xl[k] * c;
                sr += xr[k] * c;
            }
            L[i] = sl;
            R[i] = sr;
            pos += step;
        }
        const int drop = (int)pos - TAPS / 2 + 1;
        if (drop > 0 && drop <= have) {
            memmove(fl.data(), fl.data() + drop, (size_t)(have - drop) * sizeof(float));
            memmove(fr.data(), fr.data() + drop, (size_t)(have - drop) * sizeof(float));
            have -= drop;
            pos -= (double)drop;
        }
    }

    // ONE INSTRUMENT: a host's track is one sound, whatever channel its notes come on. GarageBand
    // on iOS gives each new note the next of the 16 channels (a channel a note, for per-note bends);
    // the engine under us is 16 parts, its tenth the drums -- every sixteenth note was a drum (Ben,
    // on the iPad, 2026-12-10). So every channel message is played on the first part.
    void midi_in(const uint8_t *d, int n)
    {
        if (n >= 1 && n <= 3 && d[0] >= 0x80 && d[0] < 0xF0) {
            uint8_t m[3] = {(uint8_t)((d[0] & 0xF0) | (hosted ? part : 0)), n > 1 ? d[1] : (uint8_t)0, n > 2 ? d[2] : (uint8_t)0};
            if (hosted && ev_at >= 0)
                nv_live_hosted_midi_at(h, m, n, ev_at);
            else
                nv_host_midi(h, m, n);
        } else {
            nv_host_midi(h, d, n);
        }
    }

    // MIDI 1.0 as a Universal MIDI Packet's words (a host that sends event lists): the channel voice
    // messages as bytes; the rest (utility, system, data) passed over, each its own length
    void ump(const UInt32 *w, int n)
    {
        static const int words[16] = {1, 1, 1, 2, 2, 4, 1, 1, 2, 2, 2, 3, 3, 4, 4, 4};
        for (int i = 0; i < n;) {
            const UInt32 x = w[i];
            const int type = (int)(x >> 28);
            if (type == 2) {
                const uint8_t st = (uint8_t)((x >> 16) & 0xFF);
                const uint8_t msg[3] = {st, (uint8_t)((x >> 8) & 0x7F), (uint8_t)(x & 0x7F)};
                const int hi = st & 0xF0;
                midi_in(msg, hi == 0xC0 || hi == 0xD0 ? 2 : 3);
            }
            i += words[type];
        }
    }
};

NSString *g_export_path = nil;

}  // namespace

// THE MEMORY: what this process is charged with (the figure iOS holds against an extension's
// allowance, which no document gives: read on the device) and what is left of that allowance
NSString *ClavitoneAUMemoryLine(void)
{
    task_vm_info_data_t v;
    mach_msg_type_number_t n = TASK_VM_INFO_COUNT;
    const double used = task_info(mach_task_self(), TASK_VM_INFO, (task_info_t)&v, &n) == KERN_SUCCESS
                            ? v.phys_footprint / 1048576.0 : -1.0;
#if TARGET_OS_IPHONE
    const double left = os_proc_available_memory() / 1048576.0;
    return [NSString stringWithFormat:@"memory: %.0f MB in use, %.0f MB left by iOS\n(the allowance: %.0f MB)", used, left, used + left];
#else
    return [NSString stringWithFormat:@"memory: %.0f MB in use", used];
#endif
}

@implementation ClavitoneAudioUnit {
    Core _core;
    AUAudioUnitBus *_outputBus;
    AUAudioUnitBusArray *_inputBusses, *_outputBusses;
    NSString *_engineError;
    NSString *_givenState;          // (a state set and not yet the engine's own: see fullState)
    CFAbsoluteTime _givenAt;
}

+ (void)setExportPath:(NSString *)path
{
    g_export_path = [path copy];
}

- (void *)engine
{
    return _core.h;
}

- (int)enginePart
{
    return _core.hosted ? _core.part : -1;
}

- (NSString *)engineError
{
    return _engineError;
}

- (BOOL)openEngine
{
    if (_core.h)
        return YES;
    NSString *path = g_export_path;
    if (!path)
        path = [[NSBundle bundleForClass:[ClavitoneAudioUnit class]] pathForResource:@"live" ofType:@"nvx"];
    // (on iOS the extension lies in the app, App.app/PlugIns/X.appex, and reads the app's own
    //  copy of the sound data: one copy on the device)
    if (!path) {
        NSString *app = [[[NSBundle bundleForClass:[ClavitoneAudioUnit class]].bundlePath
                             stringByDeletingLastPathComponent] stringByDeletingLastPathComponent];
        NSString *p = [app stringByAppendingPathComponent:@"live.nvx"];
        if ([[NSFileManager defaultManager] isReadableFileAtPath:p])
            path = p;
    }
    if (!path) {
        _engineError = @"no sound data (live.nvx) in the bundle";
        return NO;
    }
    // nvlive's own options: the first part a piano, no synthesizer of ours to look for, the processor's kernels
    std::vector<std::string> a = {"nvlive", path.fileSystemRepresentation, "--program=0", "--messenger-out=none", "--cpu"};
    nv_host *h = nullptr;
    {
        // THE APP's LOOP, hosted. Its session file and the device's settings beside it
        // (device.json) in a folder of the unit's own; the session there is a unit's last
        // autosave, never read -- a new unit starts as a new track, and a project's own state
        // comes from the host (fullState).
        NSString *dir = [NSSearchPathForDirectoriesInDomains(NSApplicationSupportDirectory, NSUserDomainMask, YES).firstObject
                            stringByAppendingPathComponent:@"ClavitoneUnit"];
        [[NSFileManager defaultManager] createDirectoryAtPath:dir withIntermediateDirectories:YES attributes:nil error:nil];
        NSString *sess = [dir stringByAppendingPathComponent:@"session.json"];
        [[NSFileManager defaultManager] removeItemAtPath:sess error:nil];
        std::vector<std::string> b = a;
        if (!getenv("CLAV_AU_CPU"))             // the GPU as in the app (the device card's rows); a test's: the processor only
            b.pop_back();
        b.push_back("--app-hosted");
        b.push_back("--device=host");
        b.push_back(std::string("--session=") + sess.fileSystemRepresentation);
        if (const char *more = getenv("CLAV_AU_ARGS")) {     // (a test's: more of nvlive's options, a space between -- --stall=N:MS)
            std::string w;
            for (const char *c = more;; c++) {
                if (*c && *c != ' ') {
                    w += *c;
                    continue;
                }
                if (!w.empty())
                    b.push_back(w);
                w.clear();
                if (!*c)
                    break;
            }
        }
        std::vector<char *> bv;
        for (auto &s : b)
            bv.push_back(&s[0]);
        if (!getenv("CLAV_AU_DIRECT")) {        // (a test's: the unit's own pull, an engine of its own)
            std::lock_guard<std::mutex> lk(g_loop_mu);
            h = nv_live_hosted_now();           // (the loop another unit began: joined)
            if (!h)
                h = nv_live_hosted_start((int)bv.size(), bv.data());
            if (h) {
                const int p = nv_live_hosted_attach(h);
                if (p < 0)
                    h = nullptr;                // (every part taken: an engine of its own, below)
                else
                    _core.part = p;
            }
        }
        _core.hosted = h != nullptr;
    }
    if (!h) {
        std::vector<char *> argv;
        for (auto &s : a)
            argv.push_back(&s[0]);
        char err[512] = "";
        h = nv_host_open_args((int)argv.size(), argv.data(), err, (int)sizeof err);
        if (!h) {
            _engineError = [NSString stringWithFormat:@"the engine did not open: %s", err];
            return NO;
        }
        nv_host_set_realtime(h, 1);      // (the render never waits on another thread's lock)
        nv_host_start(h);
    }
    _core.h = h;
    _core.esr = nv_host_rate(h);
    _core.start_pump();
    return YES;
}

- (instancetype)initWithComponentDescription:(AudioComponentDescription)desc
                                     options:(AudioComponentInstantiationOptions)options
                                       error:(NSError **)outError
{
    self = [super initWithComponentDescription:desc options:options error:outError];
    if (!self)
        return nil;
    AVAudioFormat *fmt = [[AVAudioFormat alloc] initStandardFormatWithSampleRate:48000.0 channels:2];
    _outputBus = [[AUAudioUnitBus alloc] initWithFormat:fmt error:nil];
    _outputBus.maximumChannelCount = 2;
    _outputBusses = [[AUAudioUnitBusArray alloc] initWithAudioUnit:self busType:AUAudioUnitBusTypeOutput busses:@[_outputBus]];
    _inputBusses = [[AUAudioUnitBusArray alloc] initWithAudioUnit:self busType:AUAudioUnitBusTypeInput busses:@[]];
    self.maximumFramesToRender = 4096;
    if (![self openEngine] && outError)
        *outError = [NSError errorWithDomain:NSOSStatusErrorDomain code:kAudioUnitErr_FailedInitialization
                                    userInfo:@{NSLocalizedDescriptionKey: _engineError ?: @"no engine"}];
    return _core.h ? self : nil;
}

- (void)dealloc
{
    _core.stop_pump();
    if (_core.h) {
        if (_core.hosted) {
            std::lock_guard<std::mutex> lk(g_loop_mu);
            if (nv_live_hosted_detach(_core.h, _core.part) == 0)    // (the last unit: the loop ends)
                nv_live_hosted_stop(_core.h);
        } else
            nv_host_free(_core.h);
        _core.h = nullptr;
    }
}

- (AUAudioUnitBusArray *)inputBusses { return _inputBusses; }
- (AUAudioUnitBusArray *)outputBusses { return _outputBusses; }
- (NSArray<NSNumber *> *)channelCapabilities { return @[@0, @2]; }
- (BOOL)canProcessInPlace { return NO; }
- (BOOL)isMusicDeviceOrEffect { return YES; }
- (NSTimeInterval)tailTime { return 8.0; }
- (void)setRenderingOffline:(BOOL)off
{
    [super setRenderingOffline:off];
    _core.offline = off;
}
- (MIDIProtocolID)AudioUnitMIDIProtocol { return kMIDIProtocol_1_0; }

// (the resampler's reach when the host's rate is not the engine's; the engine's own block is not counted:
//  a note is heard from the block after it arrives, 2.7 ms at most)
- (NSTimeInterval)latency
{
    // (...and, on the app's loop, what its queue holds ahead: the host lines its tracks up by it)
    const double q = _core.hosted && _core.h ? (double)nv_live_hosted_queue(_core.h) / (double)_core.esr : 0.0;
    return q + (_core.direct ? 0.0 : (Core::TAPS / 2.0) / (double)_core.esr);
}

- (BOOL)allocateRenderResourcesAndReturnError:(NSError **)outError
{
    if (![super allocateRenderResourcesAndReturnError:outError])
        return NO;
    if (_outputBus.format.channelCount != 2) {
        if (outError)
            *outError = [NSError errorWithDomain:NSOSStatusErrorDomain code:kAudioUnitErr_FormatNotSupported userInfo:nil];
        [super deallocateRenderResources];
        return NO;
    }
    _core.setup(_outputBus.format.sampleRate, (int)self.maximumFramesToRender);
    return YES;
}

- (void)deallocateRenderResources
{
    [super deallocateRenderResources];
}

- (AUInternalRenderBlock)internalRenderBlock
{
    Core *c = &_core;                 // (no Objective-C on the audio thread)
    return ^AUAudioUnitStatus(AudioUnitRenderActionFlags *flags, const AudioTimeStamp *ts, AUAudioFrameCount frames,
                              NSInteger bus, AudioBufferList *out, const AURenderEvent *ev,
                              AURenderPullInputBlock __unsafe_unretained pull) {
        if (!c->h || (int)frames > c->max_frames)
            return kAudioUnitErr_TooManyFramesToProcess;
        const int n = (int)frames;
        if (c->busy.exchange(true)) {
            // (our idle pull is inside, as the host starts again: silence this once -- and the
            //  buffer's events given to the engine all the same, at its next block: dropped with
            //  the buffer, a note-on was lost and its note-off kept, a key's release alone)
            for (const AURenderEvent *e = ev; e; e = e->head.next) {
                if (e->head.eventType == AURenderEventMIDI || e->head.eventType == AURenderEventMIDISysEx) {
                    c->midi_in(e->MIDI.data, (int)e->MIDI.length);
                } else if (e->head.eventType == AURenderEventMIDIEventList) {
                    const MIDIEventList *list = &e->MIDIEventsList.eventList;
                    const MIDIEventPacket *p = &list->packet[0];
                    for (UInt32 i = 0; i < list->numPackets; i++) {
                        c->ump(p->words, (int)p->wordCount);
                        p = MIDIEventPacketNext(p);
                    }
                }
            }
            for (UInt32 b = 0; b < out->mNumberBuffers; b++)
                if (out->mBuffers[b].mData)
                    memset(out->mBuffers[b].mData, 0, (size_t)n * sizeof(float));
            c->last_pull_ns = Core::now_ns();
            return noErr;
        }
        float *L = out->mNumberBuffers > 0 ? (float *)out->mBuffers[0].mData : nullptr;
        float *R = out->mNumberBuffers > 1 ? (float *)out->mBuffers[1].mData : nullptr;
        if (!L) {
            L = c->out_l.data();
            if (out->mNumberBuffers > 0)
                out->mBuffers[0].mData = L;
        }
        if (!R) {
            R = c->out_r.data();
            if (out->mNumberBuffers > 1)
                out->mBuffers[1].mData = R;
        }
        // THE EVENTS AT THEIR FRAMES: the audio up to each one first, then the event (the engine
        // hears it from its next block)
        const AUEventSampleTime now = (AUEventSampleTime)ts->mSampleTime;
        int done = 0;
        // (hosted: the engine's frame of this buffer's first -- the queue's place, less the frames
        //  taken from it and not yet given out by the rate's conversion)
        const long long base = c->hosted ? nv_live_hosted_when(c->h, c->part) - (c->direct ? 0 : (long long)(c->have - (int)c->pos)) : -1;
        for (const AURenderEvent *e = ev; e; e = e->head.next) {
            long long off = (long long)(e->head.eventSampleTime - now);
            off = off < done ? done : off > n ? n : off;
            c->ev_at = base >= 0 ? base + (long long)((double)off * c->step) : -1;
            if (c->hosted) {
                // (stamped: the audio is not cut at the event -- the loop places it)
            } else
            if ((int)off > done) {
                c->render(L + done, R + done, (int)off - done);
                done = (int)off;
            }
            switch (e->head.eventType) {
            case AURenderEventMIDI:
            case AURenderEventMIDISysEx:
                c->midi_in(e->MIDI.data, (int)e->MIDI.length);
                break;
            case AURenderEventMIDIEventList: {
                const MIDIEventList *list = &e->MIDIEventsList.eventList;
                const MIDIEventPacket *p = &list->packet[0];
                for (UInt32 i = 0; i < list->numPackets; i++) {
                    c->ump(p->words, (int)p->wordCount);
                    p = MIDIEventPacketNext(p);
                }
                break;
            }
            default:
                break;
            }
        }
        c->ev_at = -1;
        if (done < n)
            c->render(L + done, R + done, n - done);
        for (UInt32 b = 0; b < out->mNumberBuffers; b++)
            out->mBuffers[b].mDataByteSize = (UInt32)(n * sizeof(float));
        c->last_pull_ns = Core::now_ns();
        c->busy = false;
        return noErr;
    };
}

// THE WHOLE STATE: the session's own text (native/session.h), under our key beside the host's
static NSString *const kSessionKey = @"com.clavitone.session";

- (NSString *)sessionText
{
    if (!_core.h)
        return nil;
    // (hosted: its own part of the shared engine, and a copy of what the tracks share)
    const int n = _core.hosted ? nv_live_hosted_state(_core.h, _core.part, nullptr, 0) : nv_host_session_text(_core.h, nullptr, 0);
    if (n <= 0)
        return nil;
    std::vector<char> buf((size_t)n + 1);
    if (_core.hosted)
        nv_live_hosted_state(_core.h, _core.part, buf.data(), n + 1);
    else
        nv_host_session_text(_core.h, buf.data(), n + 1);
    return [[NSString alloc] initWithBytes:buf.data() length:(NSUInteger)n encoding:NSUTF8StringEncoding];
}

- (NSDictionary<NSString *, id> *)fullState
{
    NSMutableDictionary *d = [[super fullState] mutableCopy] ?: [NSMutableDictionary dictionary];
    NSString *t = [self sessionText];
    // (a state just set is applied as the engine turns -- its program changes are messages, its
    //  patches are built beside it: a host that reads the state back at once is told what it gave,
    //  until the engine says the same or 10 s have gone)
    @synchronized (self) {
        if (_givenState) {
            if ((t && [t isEqualToString:_givenState]) || CFAbsoluteTimeGetCurrent() - _givenAt > 10.0)
                _givenState = nil;
            else
                t = _givenState;
        }
    }
    if (t)
        d[kSessionKey] = t;
    return d;
}

- (void)setFullState:(NSDictionary<NSString *, id> *)state
{
    [super setFullState:state];
    id t = state[kSessionKey];
    if (_core.h && [t isKindOfClass:[NSString class]]) {
        if ((_core.hosted ? nv_live_hosted_state_apply(_core.h, _core.part, [(NSString *)t UTF8String])
                          : nv_host_session_apply_text(_core.h, [(NSString *)t UTF8String])) == 0) {
            @synchronized (self) {
                _givenState = [(NSString *)t copy];
                _givenAt = CFAbsoluteTimeGetCurrent();
            }
        }
    }
}

@end
