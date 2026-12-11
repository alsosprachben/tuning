// sharetest.mm -- SEVERAL UNITS, ONE ENGINE: units made in this process and driven as a host
// drives its tracks (each cycle, every unit rendered for the same sample time, at the clock's
// pace). What is checked: a unit's output carries its own notes and not another's; notes struck
// at the same sample on two units come out at the same sample; a unit can join while the others
// play, and leave, without the others stopping.
//
//     sharetest LIVE.nvx OUT_PREFIX [--rate=44100]
#import <AVFoundation/AVFoundation.h>
#import "ClavitoneAU.h"
#include <cmath>
#include <cstdio>
#include <cstring>
#include <string>
#include <unistd.h>
#include <vector>
#include <mach/mach.h>

static double footprint_mb()
{
    task_vm_info_data_t v;
    mach_msg_type_number_t n = TASK_VM_INFO_COUNT;
    if (task_info(mach_task_self(), TASK_VM_INFO, (task_info_t)&v, &n) != KERN_SUCCESS)
        return -1;
    return v.phys_footprint / 1048576.0;
}

struct Track {
    ClavitoneAudioUnit *au = nil;
    AURenderBlock render = nil;
    AUScheduleMIDIEventBlock midi = nil;
    std::vector<float> L, R;
    long from = 0;                              // (the frame it was made at)
};

static bool make(Track &t, double rate, long at, long total)
{
    NSError *err = nil;
    t.au = [[ClavitoneAudioUnit alloc] initWithComponentDescription:ClavitoneAUDescription() options:0 error:&err];
    if (!t.au) {
        fprintf(stderr, "sharetest: no unit: %s\n", err.localizedDescription.UTF8String);
        return false;
    }
    AVAudioFormat *fmt = [[AVAudioFormat alloc] initStandardFormatWithSampleRate:rate channels:2];
    t.au.maximumFramesToRender = 1024;
    if (![t.au.outputBusses[0] setFormat:fmt error:&err] || ![t.au allocateRenderResourcesAndReturnError:&err]) {
        fprintf(stderr, "sharetest: %s\n", err.localizedDescription.UTF8String);
        return false;
    }
    t.render = t.au.renderBlock;
    t.midi = t.au.scheduleMIDIEventBlock;
    t.L.assign((size_t)total, 0.0f);
    t.R.assign((size_t)total, 0.0f);
    t.from = at;
    return true;
}

static double rms_db(const std::vector<float> &x, double rate, double a, double b)
{
    double s = 0.0;
    const long i0 = (long)(a * rate), i1 = std::min<long>((long)(b * rate), (long)x.size());
    for (long i = i0; i < i1; i++)
        s += (double)x[(size_t)i] * x[(size_t)i];
    return 10.0 * log10(std::max(s / std::max<long>(1, i1 - i0), 1e-20));
}

// the lag (frames, b after a) at which b best matches a over the second from t
static long lag(const std::vector<float> &a, const std::vector<float> &b, double rate, double t)
{
    const long i0 = (long)(t * rate), n = (long)(0.4 * rate);
    long best = 0;
    double bv = -1e30;
    for (long d = -3000; d <= 3000; d++) {
        double s = 0.0;
        for (long i = 0; i < n; i += 3)
            s += (double)a[(size_t)(i0 + i)] * b[(size_t)(i0 + i + d)];
        if (s > bv) {
            bv = s;
            best = d;
        }
    }
    return best;
}

int main(int argc, char **argv)
{
    @autoreleasepool {
        if (argc < 3) {
            fprintf(stderr, "sharetest LIVE.nvx OUT_PREFIX [--rate=44100]\n");
            return 2;
        }
        double rate = 44100.0;
        for (int i = 3; i < argc; i++)
            if (!strncmp(argv[i], "--rate=", 7)) rate = atof(argv[i] + 7);
        [ClavitoneAudioUnit setExportPath:[NSString stringWithUTF8String:argv[1]]];
        const double secs = 15.0;
        const long total = (long)(secs * rate);
        Track T[3];
        if (!make(T[0], rate, 0, total))
            return 1;
        printf("memory: %.0f MB with one unit\n", footprint_mb());
        if (!make(T[1], rate, 0, total))
            return 1;
        printf("memory: %.0f MB with two\n", footprint_mb());
        // WHO PLAYS WHEN (seconds): A alone, B alone, both at one sample; C joins at 7 and all
        // three strike at 9; B leaves at 10.5; A and C strike at 12
        struct Ev { double t; int who; int key; bool on; };
        const Ev evs[] = {{1.0, 0, 60, true}, {2.0, 0, 60, false}, {3.0, 1, 60, true}, {4.0, 1, 60, false},
                          {5.0, 0, 64, true}, {5.0, 1, 64, true}, {6.0, 0, 64, false}, {6.0, 1, 64, false},
                          {9.0, 0, 67, true}, {9.0, 1, 67, true}, {9.0, 2, 67, true},
                          {10.0, 0, 67, false}, {10.0, 1, 67, false}, {10.0, 2, 67, false},
                          {12.0, 0, 62, true}, {12.0, 2, 62, true}, {13.0, 0, 62, false}, {13.0, 2, 62, false}};
        {                                       // (B an organ: its own sound, chosen as a host's program change would)
            const uint8_t pc[2] = {0xC0, 19};
            T[1].midi(AUEventSampleTimeImmediate, 0, 2, pc);
        }
        std::vector<float> bl(1024), br(1024);
        bool c_made = false, b_gone = false;
        long at = 0;
        size_t e = 0;
        const int n0 = 512;
        while (at < total) {
            const int n = (int)std::min<long>(n0, total - at);
            if (!c_made && at >= (long)(7.0 * rate)) {
                const double t0 = CFAbsoluteTimeGetCurrent();
                if (!make(T[2], rate, at, total))
                    return 1;
                c_made = true;
                printf("memory: %.0f MB with three (the third made in %.2f s, while the others played)\n", footprint_mb(),
                       CFAbsoluteTimeGetCurrent() - t0);
            }
            if (!b_gone && at >= (long)(10.5 * rate)) {
                [T[1].au deallocateRenderResources];
                T[1].render = nil;
                T[1].midi = nil;
                T[1].au = nil;
                b_gone = true;
                printf("memory: %.0f MB with the second gone\n", footprint_mb());
            }
            while (e < sizeof evs / sizeof evs[0] && (long)(evs[e].t * rate) < at + n) {
                const Ev &v = evs[e++];
                if (!T[v.who].midi)
                    continue;
                const uint8_t m[3] = {(uint8_t)(v.on ? 0x90 : 0x80), (uint8_t)v.key, (uint8_t)(v.on ? 100 : 0)};
                T[v.who].midi(AUEventSampleTimeImmediate + std::max<long>((long)(v.t * rate) - at, 0), 0, 3, m);
            }
            for (Track &t : T) {
                if (!t.render)
                    continue;
                AudioBufferList *abl = (AudioBufferList *)calloc(1, sizeof(AudioBufferList) + sizeof(AudioBuffer));
                abl->mNumberBuffers = 2;
                abl->mBuffers[0].mNumberChannels = 1; abl->mBuffers[0].mData = bl.data(); abl->mBuffers[0].mDataByteSize = n * 4;
                abl->mBuffers[1].mNumberChannels = 1; abl->mBuffers[1].mData = br.data(); abl->mBuffers[1].mDataByteSize = n * 4;
                AudioUnitRenderActionFlags flags = 0;
                AudioTimeStamp ts = {};
                ts.mSampleTime = (Float64)at;
                ts.mFlags = kAudioTimeStampSampleTimeValid;
                const AUAudioUnitStatus st = t.render(&flags, &ts, (AUAudioFrameCount)n, 0, abl, nil);
                free(abl);
                if (st != noErr) {
                    fprintf(stderr, "sharetest: render said %d at frame %ld\n", (int)st, at);
                    return 1;
                }
                memcpy(&t.L[(size_t)at], bl.data(), (size_t)n * 4);
                memcpy(&t.R[(size_t)at], br.data(), (size_t)n * 4);
            }
            at += n;
            usleep((useconds_t)(1e6 * n / rate));
        }
        for (int k = 0; k < 3; k += 2)          // (what each says of itself: a track's own state)
            if (NSString *t = [T[k].au sessionText])
                [t writeToFile:[NSString stringWithFormat:@"%s.%c.session.json", argv[2], "ABC"[k]] atomically:YES encoding:NSUTF8StringEncoding error:nil];
        // THE STATE: A's own, given to C -- C becomes what A is, A stays; then C's read back
        {
            NSString *sa = [T[0].au sessionText], *sc0 = [T[2].au sessionText];
            // (A's state with its program made a flute's: what C is given must change C, and only C)
            NSMutableDictionary *st = [T[0].au.fullState mutableCopy];
            st[@"com.clavitone.session"] = [sa stringByReplacingOccurrencesOfString:@"\"program\": 0" withString:@"\"program\": 73"];
            T[2].au.fullState = st;
            NSString *sc1 = nil, *sa1 = nil;
            for (int w = 0; w < 100; w++) {
                usleep(100000);
                sc1 = [T[2].au sessionText];
                sa1 = [T[0].au sessionText];
                if ([sc1 containsString:@"\"program\": 73"])
                    break;
            }
            auto parts = [](NSString *t) {
                NSDictionary *d = t ? [NSJSONSerialization JSONObjectWithData:[t dataUsingEncoding:NSUTF8StringEncoding] options:0 error:nil] : nil;
                NSMutableString *o = [NSMutableString string];
                for (NSDictionary *p in d[@"parts"])
                    [o appendFormat:@"[ch %@ program %@] ", p[@"channel"], p[@"program"]];
                return o;
            };
            printf("state: A says %s; C said %s; C given A's state as a flute (73) says %s; A then says %s\n", parts(sa).UTF8String, parts(sc0).UTF8String,
                   parts(sc1).UTF8String, parts(sa1).UTF8String);
        }
        const char *nm = "ABC";
        for (int k = 0; k < 3; k++) {
            const std::string p = std::string(argv[2]) + "." + nm[k] + ".raw";
            if (FILE *f = fopen(p.c_str(), "wb")) {
                fwrite(T[k].L.data(), 4, T[k].L.size(), f);
                fclose(f);
            }
        }
        printf("level, dB rms (left):        A        B        C\n");
        const struct { const char *what; double a, b; } W[] = {
            {"A alone plays   (1.1-1.9)", 1.1, 1.9}, {"B alone plays   (3.1-3.9)", 3.1, 3.9}, {"A and B         (5.1-5.9)", 5.1, 5.9},
            {"nothing         (7.5-8.5)", 7.5, 8.5}, {"A, B and C      (9.1-9.9)", 9.1, 9.9}, {"A and C, B gone (12.1-12.9)", 12.1, 12.9}};
        for (const auto &w : W)
            printf("  %-28s %7.1f  %7.1f  %7.1f\n", w.what, rms_db(T[0].L, rate, w.a, w.b), rms_db(T[1].L, rate, w.a, w.b),
                   rms_db(T[2].L, rate, w.a, w.b));
        printf("the same note struck at the same sample, the lag between units (frames):\n");
        printf("  A to B at 5 s: %ld;  A to B at 9 s: %ld;  A to C at 9 s: %ld;  A to C at 12 s: %ld\n", lag(T[0].L, T[1].L, rate, 5.0),
               lag(T[0].L, T[1].L, rate, 9.0), lag(T[0].L, T[2].L, rate, 9.0), lag(T[0].L, T[2].L, rate, 12.0));
        for (Track &t : T) {
            t.render = nil;
            t.midi = nil;
            t.au = nil;
        }
        printf("memory: %.0f MB with every unit gone\n", footprint_mb());
    }
    return 0;
}
