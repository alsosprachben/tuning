// rigtest.mm -- THE WHOLE RIG FROM ONE TRACK's PANEL: three units on one engine; presets loaded
// and a file played through a unit's own panel calls, as the SCENES and FILES cards make them.
// What is checked: a preset with no channels changes its own track alone; a preset with
// channels gives each track its part; a file played from a panel plays each track's own part
// (track k sounds in the file's channel-k second, and not in the others').
//
//     rigtest LIVE.nvx FILE.mid
#import <AVFoundation/AVFoundation.h>
#import "ClavitoneAU.h"
#include <cmath>
#include <cstdio>
#include <cstring>
#include <string>
#include <unistd.h>
#include <vector>

struct nv_host;
struct nv_ui_watch;
extern "C" nv_ui_watch *nv_ui_watch_new(void);
extern "C" void nv_ui_watch_unit(nv_ui_watch *w, int channel);
extern "C" char *nv_ui_call(nv_host *h, nv_ui_watch *w, const char *req);
extern "C" void nv_ui_free(char *s);

struct Track {
    ClavitoneAudioUnit *au = nil;
    AURenderBlock render = nil;
    nv_ui_watch *w = nullptr;
    std::vector<float> L;
};
static std::string ask(Track &t, const std::string &q)
{
    char *r = nv_ui_call((nv_host *)[t.au engine], t.w, q.c_str());
    std::string s = r ? r : "";
    nv_ui_free(r);
    return s;
}
// (every "name":"..." of a reply's parts, in order)
static std::string names(const std::string &r)
{
    std::string out;
    const size_t p0 = r.find("\"parts\":[");
    if (p0 == std::string::npos)
        return "(no parts)";
    int depth = 0;
    size_t end = p0 + 8;
    for (size_t i = p0 + 8; i < r.size(); i++) {
        if (r[i] == '[') depth++;
        if (r[i] == ']' && --depth == 0) { end = i; break; }
    }
    for (size_t i = r.find("\"name\":\"", p0); i != std::string::npos && i < end; i = r.find("\"name\":\"", i + 1)) {
        const size_t a = i + 8, b = r.find('"', a);
        out += (out.empty() ? "" : " + ") + r.substr(a, b - a);
    }
    return out;
}
static double rms_db(const std::vector<float> &x, double rate, double a, double b)
{
    double s = 0;
    long n = 0;
    for (long i = (long)(a * rate); i < (long)(b * rate) && i < (long)x.size(); i++, n++)
        s += (double)x[(size_t)i] * x[(size_t)i];
    return n && s > 0 ? 10 * log10(s / n) : -200.0;
}
int main(int argc, char **argv)
{
    @autoreleasepool {
        if (argc < 3) {
            fprintf(stderr, "rigtest LIVE.nvx FILE.mid\n");
            return 2;
        }
        const double rate = 44100.0, secs = 27.0;
        const long total = (long)(secs * rate);
        [ClavitoneAudioUnit setExportPath:[NSString stringWithUTF8String:argv[1]]];
        Track T[3];
        for (Track &t : T) {
            NSError *err = nil;
            t.au = [[ClavitoneAudioUnit alloc] initWithComponentDescription:ClavitoneAUDescription() options:0 error:&err];
            AVAudioFormat *fmt = [[AVAudioFormat alloc] initStandardFormatWithSampleRate:rate channels:2];
            t.au.maximumFramesToRender = 1024;
            if (!t.au || ![t.au.outputBusses[0] setFormat:fmt error:&err] || ![t.au allocateRenderResourcesAndReturnError:&err]) {
                fprintf(stderr, "rigtest: %s\n", err.localizedDescription.UTF8String);
                return 1;
            }
            t.render = t.au.renderBlock;
            t.w = nv_ui_watch_new();
            nv_ui_watch_unit(t.w, [t.au enginePart]);
            t.L.assign((size_t)total, 0.0f);
        }
        nv_ui_watch *whole = nv_ui_watch_new();
        auto show = [&](const char *what) {
            printf("%s\n", what);
            {                                   // (the rig whole: each part's name and channel)
                char *r = nv_ui_call((nv_host *)[T[0].au engine], whole, "{\"call\":\"parts\"}");
                std::string s = r ? r : "", line;
                nv_ui_free(r);
                for (size_t i = s.find("\"channel\":"); i != std::string::npos; i = s.find("\"channel\":", i + 1)) {
                    const size_t nm = s.find("\"name\":\"", i), rw = s.find("\"row\":", i);
                    line += " [ch " + s.substr(i + 10, s.find_first_of(",}", i) - i - 10) + " " +
                            (nm == std::string::npos ? "?" : s.substr(nm + 8, s.find('"', nm + 8) - nm - 8)) + " row " +
                            (rw == std::string::npos ? "?" : s.substr(rw + 6, s.find_first_of(",}", rw) - rw - 6)) + "]";
                }
                printf("   the rig:%s\n", line.c_str());
            }
            for (int k = 0; k < 3; k++)
                printf("   track %c (channel %d): %s\n", "ABC"[k], [T[k].au enginePart] + 1, names(ask(T[k], "{\"call\":\"parts\"}")).c_str());
        };
        std::vector<float> bl(1024), br(1024);
        int step = 0;
        long at = 0;
        double file_t0[2] = {-1, -1};
        auto play = [&](int k, double t) {
            const std::string f = ask(T[0], std::string("{\"call\":\"file_play\",\"path\":\"") + argv[2] + "\",\"mode\":\"auto\"}");
            printf("A plays the file: mode %s\n", f.find("\"mode\":\"mine\"") != std::string::npos ? "MY PARTS" : "NOT my parts");
            file_t0[k] = t;
        };
        double wall0 = CFAbsoluteTimeGetCurrent();
        while (at < total) {
            const int n = (int)std::min<long>(512, total - at);
            const double t = at / rate;
            if (step == 0 && t >= 2.0) {
                show("as they come:");
                const std::string r = ask(T[2], "{\"call\":\"preset_load\",\"name\":\"trumpet\"}");
                printf("C loads 'trumpet' (no channels): %s\n", r.substr(0, 40).c_str());
                step++;
            } else if (step == 1 && t >= 5.0) {
                show("after it:");
                play(0, t);
                step++;
            } else if (step == 2 && t >= 13.0) {
                const std::string r = ask(T[0], "{\"call\":\"preset_load\",\"name\":\"wurlitzer-console-channels\"}");
                printf("A loads 'wurlitzer-console-channels' (channels 1-3): %s\n", r.substr(0, 40).c_str());
                step++;
            } else if (step == 3 && t >= 18.0) {
                show("after it:");
                const std::string r = ask(T[1], "{\"call\":\"scene_recall\",\"name\":\"none-such\"}");
                printf("B recalls a scene that is not there: %s\n", r.substr(0, 50).c_str());
                play(1, t);
                step++;
            }
            // (RIG_HOLD=AT:SECS, a test's: the host itself stops for SECS at AT -- no track is rendered, as a
            //  host held up or put aside; its clock goes on)
            static bool held = false;
            if (const char *hd = getenv("RIG_HOLD"); hd && !held && t >= atof(hd)) {
                held = true;
                const char *c = strchr(hd, ':');
                usleep((useconds_t)(1e6 * (c ? atof(c + 1) : 3.0)));
                wall0 += c ? atof(c + 1) : 3.0;
            }
            for (Track &tr : T) {
                AudioBufferList *abl = (AudioBufferList *)calloc(1, sizeof(AudioBufferList) + sizeof(AudioBuffer));
                abl->mNumberBuffers = 2;
                abl->mBuffers[0].mNumberChannels = 1; abl->mBuffers[0].mData = bl.data(); abl->mBuffers[0].mDataByteSize = n * 4;
                abl->mBuffers[1].mNumberChannels = 1; abl->mBuffers[1].mData = br.data(); abl->mBuffers[1].mDataByteSize = n * 4;
                AudioUnitRenderActionFlags flags = 0;
                AudioTimeStamp ts = {};
                ts.mSampleTime = (Float64)at;
                ts.mFlags = kAudioTimeStampSampleTimeValid;
                tr.render(&flags, &ts, (AUAudioFrameCount)n, 0, abl, nil);
                free(abl);
                memcpy(&tr.L[(size_t)at], bl.data(), (size_t)n * 4);
            }
            at += n;
            // (the host's clock: each cycle due at its own time, so a second of sound is a second by the clock --
            //  the file plays by the clock)
            const double due = wall0 + at / rate, nowc = CFAbsoluteTimeGetCurrent();
            if (due > nowc)
                usleep((useconds_t)(1e6 * (due - nowc)));
        }
        if (argc > 3)                           // (each track's left channel, raw floats: to look at)
            for (int k = 0; k < 3; k++)
                if (FILE *f = fopen((std::string(argv[3]) + "." + "ABC"[k] + ".raw").c_str(), "wb")) {
                    fwrite(T[k].L.data(), 4, T[k].L.size(), f);
                    fclose(f);
                }
        printf("the files began at %.2f and %.2f s\n", file_t0[0], file_t0[1]);
        // THE FILE: channel k's note in its second k (0-based) after it began
        for (int f = 0; f < 2; f++) {
            printf("the file, %s (dB): each track's own channel's note should be its loud one\n", f ? "on the console's keyboards" : "on three instruments");
            for (int k = 0; k < 3; k++) {
                printf("   track %c:", "ABC"[k]);
                for (int s2 = 0; s2 < 3; s2++)
                    printf("  note %d %7.1f", s2 + 1, rms_db(T[k].L, rate, file_t0[f] + 0.5 + s2 * 2.0, file_t0[f] + 1.5 + s2 * 2.0));
                printf("\n");
            }
        }
        return 0;
    }
}
