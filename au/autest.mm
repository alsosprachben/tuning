// autest.mm -- THE AUDIO UNIT WITHOUT A HOST: the unit made in this process, driven as a host drives
// it -- a rate, buffers of several sizes, MIDI at sample positions -- its output written as a WAV and
// read back in numbers; then its state carried to a second unit.
//
//     autest LIVE.nvx OUT.wav [--rate=44100] [--secs=6] [--program=N]
#import <AVFoundation/AVFoundation.h>
#import "ClavitoneAU.h"
#include <cmath>
#include <cstdio>
#include <cstring>
#include <string>
#include <unistd.h>
#include <vector>
#include <mach/mach.h>

// THE MEMORY this process is charged with (what iOS counts against an extension), MB
static double footprint_mb()
{
    task_vm_info_data_t v;
    mach_msg_type_number_t n = TASK_VM_INFO_COUNT;
    if (task_info(mach_task_self(), TASK_VM_INFO, (task_info_t)&v, &n) != KERN_SUCCESS)
        return -1;
    return v.phys_footprint / 1048576.0;
}

static void wav(const char *path, const std::vector<float> &l, const std::vector<float> &r, int sr)
{
    FILE *f = fopen(path, "wb");
    if (!f)
        return;
    const uint32_t n = (uint32_t)l.size(), bytes = n * 8;
    const uint16_t fmt = 3, ch = 2, bits = 32, align = 8;
    const uint32_t riff = 36 + bytes, sixteen = 16, rate = (uint32_t)sr, bps = rate * 8;
    fwrite("RIFF", 1, 4, f); fwrite(&riff, 4, 1, f); fwrite("WAVEfmt ", 1, 8, f); fwrite(&sixteen, 4, 1, f);
    fwrite(&fmt, 2, 1, f); fwrite(&ch, 2, 1, f); fwrite(&rate, 4, 1, f); fwrite(&bps, 4, 1, f);
    fwrite(&align, 2, 1, f); fwrite(&bits, 2, 1, f); fwrite("data", 1, 4, f); fwrite(&bytes, 4, 1, f);
    for (uint32_t i = 0; i < n; i++) {
        fwrite(&l[i], 4, 1, f);
        fwrite(&r[i], 4, 1, f);
    }
    fclose(f);
}

int main(int argc, char **argv)
{
    @autoreleasepool {
        if (argc < 3) {
            fprintf(stderr, "autest LIVE.nvx OUT.wav [--rate=44100] [--secs=6] [--program=N]\n");
            return 2;
        }
        double rate = 44100.0, secs = 6.0;
        int program = -1;
        for (int i = 3; i < argc; i++) {
            if (!strncmp(argv[i], "--rate=", 7)) rate = atof(argv[i] + 7);
            else if (!strncmp(argv[i], "--secs=", 7)) secs = atof(argv[i] + 7);
            else if (!strncmp(argv[i], "--program=", 10)) program = atoi(argv[i] + 10);
        }
        [ClavitoneAudioUnit setExportPath:[NSString stringWithUTF8String:argv[1]]];
        printf("memory: %.0f MB before the unit\n", footprint_mb());
        NSError *err = nil;
        ClavitoneAudioUnit *au = [[ClavitoneAudioUnit alloc] initWithComponentDescription:ClavitoneAUDescription() options:0 error:&err];
        if (!au) {
            fprintf(stderr, "autest: no unit: %s\n", err.localizedDescription.UTF8String);
            return 1;
        }
        printf("memory: %.0f MB with the unit made\n", footprint_mb());
        AVAudioFormat *fmt = [[AVAudioFormat alloc] initStandardFormatWithSampleRate:rate channels:2];
        if (![au.outputBusses[0] setFormat:fmt error:&err]) {
            fprintf(stderr, "autest: the format refused: %s\n", err.localizedDescription.UTF8String);
            return 1;
        }
        au.maximumFramesToRender = 1024;
        if (![au allocateRenderResourcesAndReturnError:&err]) {
            fprintf(stderr, "autest: no render resources: %s\n", err.localizedDescription.UTF8String);
            return 1;
        }
        printf("memory: %.0f MB with render resources\n", footprint_mb());
        AURenderBlock render = au.renderBlock;
        AUScheduleMIDIEventBlock midi = au.scheduleMIDIEventBlock;
        printf("unit: rate %.0f, latency %.2f ms, tail %.1f s\n", rate, au.latency * 1000.0, au.tailTime);

        const long total = (long)(secs * rate);
        std::vector<float> L((size_t)total), R((size_t)total), bl(1024), br(1024);
        const int sizes[] = {512, 471, 64, 1024, 256};
        // a chord at 1.0 s (each key 37 frames after the last, inside one buffer), off at 3.5 s
        const uint8_t keys[] = {48, 60, 64, 67};
        const long t_on = (long)(1.0 * rate), t_off = (long)(3.5 * rate);
        bool on = false, off = false, pc = program < 0;
        long at = 0;
        for (int k = 0; at < total; k++) {
            const int n = (int)std::min<long>(sizes[k % 5], total - at);
            if (!pc && at + n > (long)(0.1 * rate)) {
                const uint8_t m[2] = {0xC0, (uint8_t)program};
                midi(AUEventSampleTimeImmediate, 0, 2, m);
                pc = true;
            }
            if (!on && at + n > t_on) {
                for (int i = 0; i < 4; i++) {
                    const uint8_t m[3] = {0x90, keys[i], 100};
                    midi(AUEventSampleTimeImmediate + std::min<long>(std::max<long>(t_on - at, 0) + 37 * i, n - 1), 0, 3, m);
                }
                on = true;
            }
            if (!off && at + n > t_off) {
                for (int i = 0; i < 4; i++) {
                    const uint8_t m[3] = {0x80, keys[i], 0};
                    midi(AUEventSampleTimeImmediate + std::max<long>(t_off - at, 0), 0, 3, m);
                }
                off = true;
            }
            AudioBufferList *abl = (AudioBufferList *)calloc(1, sizeof(AudioBufferList) + sizeof(AudioBuffer));
            abl->mNumberBuffers = 2;
            abl->mBuffers[0].mNumberChannels = 1; abl->mBuffers[0].mData = bl.data(); abl->mBuffers[0].mDataByteSize = n * 4;
            abl->mBuffers[1].mNumberChannels = 1; abl->mBuffers[1].mData = br.data(); abl->mBuffers[1].mDataByteSize = n * 4;
            AudioUnitRenderActionFlags flags = 0;
            AudioTimeStamp ts = {};
            ts.mSampleTime = (Float64)at;
            ts.mFlags = kAudioTimeStampSampleTimeValid;
            const AUAudioUnitStatus st = render(&flags, &ts, (AUAudioFrameCount)n, 0, abl, nil);
            free(abl);
            if (st != noErr) {
                fprintf(stderr, "autest: render said %d at frame %ld\n", (int)st, at);
                return 1;
            }
            memcpy(&L[(size_t)at], bl.data(), (size_t)n * 4);
            memcpy(&R[(size_t)at], br.data(), (size_t)n * 4);
            at += n;
            usleep((useconds_t)(1e6 * n / rate));      // (the host's pace: the engine builds its patches beside it)
        }
        printf("memory: %.0f MB after %.0f s played\n", footprint_mb(), secs);
        wav(argv[2], L, R, (int)rate);
        // the numbers: each half second's level, the first frame over -60 dB, anything not a number
        int bad = 0;
        long first = -1;
        for (long i = 0; i < total; i++) {
            if (!std::isfinite(L[(size_t)i]) || !std::isfinite(R[(size_t)i])) bad++;
            if (first < 0 && std::fabs(L[(size_t)i]) > 1e-3f) first = i;
        }
        printf("half seconds, dB rms:");
        const long hs = (long)(rate / 2);
        for (long s = 0; s + hs <= total; s += hs) {
            double e = 0;
            for (long i = s; i < s + hs; i++) e += (double)L[(size_t)i] * L[(size_t)i] + (double)R[(size_t)i] * R[(size_t)i];
            printf(" %.0f", 10.0 * log10(e / (2.0 * hs) + 1e-12));
        }
        printf("\nfirst sound at %.1f ms after the note (frame %ld); not-a-number frames %d\n",
               first < 0 ? -1.0 : (first - t_on) * 1000.0 / rate, first, bad);

        // THE STATE to a second unit: what the first says of itself, set on the second, read back
        NSDictionary *state = au.fullState;
        NSString *t1 = [au sessionText];
        ClavitoneAudioUnit *b = [[ClavitoneAudioUnit alloc] initWithComponentDescription:ClavitoneAUDescription() options:0 error:&err];
        if (!b) {
            printf("state: no second unit: %s\n", err.localizedDescription.UTF8String);
            return 1;
        }
        b.fullState = state;
        // (the session is applied as its patches are built: asked until it agrees, 10 s at most)
        NSString *t2 = nil;
        int waited = 0;
        for (; waited < 100; waited++) {
            usleep(100000);
            // (the second unit is its own track of the one engine: the same but for its channel)
            t2 = [[b sessionText] stringByReplacingOccurrencesOfString:[NSString stringWithFormat:@"\"channel\": %d", [b enginePart]]
                                                            withString:[NSString stringWithFormat:@"\"channel\": %d", [au enginePart]]];
            if ([t1 isEqualToString:t2]) break;
        }
        printf("state: the second unit agreed after %.1f s\n", (waited + 1) * 0.1);
        printf("memory: %.0f MB with a second unit\n", footprint_mb());
        printf("state: %lu characters; a second unit given it says %s\n", (unsigned long)t1.length,
               [t1 isEqualToString:t2] ? "the same" : "something else");
        if (![t1 isEqualToString:t2]) {
            [t1 writeToFile:[[NSString stringWithUTF8String:argv[2]] stringByAppendingString:@".state1.json"] atomically:YES encoding:NSUTF8StringEncoding error:nil];
            [t2 writeToFile:[[NSString stringWithUTF8String:argv[2]] stringByAppendingString:@".state2.json"] atomically:YES encoding:NSUTF8StringEncoding error:nil];
        }
        [au deallocateRenderResources];
        b = nil;
        au = nil;
        printf("done\n");
    }
    return 0;
}
