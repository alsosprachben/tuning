// firsthit.mm -- IS A KEY's FIRST STRIKE ITS SOUND? Every key struck once, then every key again,
// through the unit as a host drives it; each strike's level and how noisy it is (zero crossings a
// second) compared between the two passes. A first strike that is another sound shows here.
//
//     firsthit LIVE.nvx [--vel=80] [--wait=0] [--program=N]     (--wait: seconds before the first key)
#import <AVFoundation/AVFoundation.h>
#import "ClavitoneAU.h"
#include <cmath>
#include <cstdio>
#include <cstring>
#include <unistd.h>
#include <vector>

int main(int argc, char **argv)
{
    @autoreleasepool {
        if (argc < 2) return 2;
        int vel = 80, program = -1, rotate = 0, struck = 0;   // (--rotate: each strike on the next channel)
        double wait = 0.0, rest = 0.0;      // (--rest: seconds the host does not render before each key, pass 1)
        for (int i = 2; i < argc; i++) {
            if (!strncmp(argv[i], "--vel=", 6)) vel = atoi(argv[i] + 6);
            else if (!strncmp(argv[i], "--wait=", 7)) wait = atof(argv[i] + 7);
            else if (!strcmp(argv[i], "--rotate")) rotate = 1;
            else if (!strncmp(argv[i], "--rest=", 7)) rest = atof(argv[i] + 7);
            else if (!strncmp(argv[i], "--program=", 10)) program = atoi(argv[i] + 10);
        }
        [ClavitoneAudioUnit setExportPath:[NSString stringWithUTF8String:argv[1]]];
        NSError *err = nil;
        ClavitoneAudioUnit *au = [[ClavitoneAudioUnit alloc] initWithComponentDescription:ClavitoneAUDescription() options:0 error:&err];
        if (!au) return 1;
        const double rate = 48000.0;
        AVAudioFormat *fmt = [[AVAudioFormat alloc] initStandardFormatWithSampleRate:rate channels:2];
        [au.outputBusses[0] setFormat:fmt error:&err];
        au.maximumFramesToRender = 512;
        if (![au allocateRenderResourcesAndReturnError:&err]) return 1;
        AURenderBlock render = au.renderBlock;
        AUScheduleMIDIEventBlock midi = au.scheduleMIDIEventBlock;
        std::vector<float> bl(512), br(512);
        long at = 0;
        auto pull = [&](std::vector<float> *keep) {
            AudioBufferList abl;
            abl.mNumberBuffers = 1;                       // (the left channel is enough here)
            AudioBufferList *p = (AudioBufferList *)calloc(1, sizeof(AudioBufferList) + sizeof(AudioBuffer));
            p->mNumberBuffers = 2;
            p->mBuffers[0].mNumberChannels = 1; p->mBuffers[0].mData = bl.data(); p->mBuffers[0].mDataByteSize = 512 * 4;
            p->mBuffers[1].mNumberChannels = 1; p->mBuffers[1].mData = br.data(); p->mBuffers[1].mDataByteSize = 512 * 4;
            AudioUnitRenderActionFlags flags = 0;
            AudioTimeStamp ts = {};
            ts.mSampleTime = (Float64)at;
            ts.mFlags = kAudioTimeStampSampleTimeValid;
            render(&flags, &ts, 512, 0, p, nil);
            free(p);
            if (keep) keep->insert(keep->end(), bl.begin(), bl.end());
            at += 512;
            usleep((useconds_t)(1e6 * 512 / rate));
        };
        if (program >= 0) {
            const uint8_t m[2] = {0xC0, (uint8_t)program};
            midi(AUEventSampleTimeImmediate, 0, 2, m);
        }
        for (int k = 0; k < (int)(wait * rate / 512); k++) pull(nullptr);
        const int LO = 21, HI = 108, ON = 14, GAP = 10;       // (blocks: 150 ms held, 107 ms after)
        double lev[2][128] = {}, zc[2][128] = {};
        for (int pass = 0; pass < 2; pass++) {
            for (int key = LO; key <= HI; key++) {
                std::vector<float> x;
                const uint8_t ch = (uint8_t)(rotate ? struck++ % 16 : 0);
                const uint8_t on[3] = {(uint8_t)(0x90 | ch), (uint8_t)key, (uint8_t)vel}, off[3] = {(uint8_t)(0x80 | ch), (uint8_t)key, 0};
                if (pass == 0 && rest > 0) usleep((useconds_t)(1e6 * rest));
                midi(AUEventSampleTimeImmediate, 0, 3, on);
                for (int k = 0; k < ON; k++) pull(&x);
                midi(AUEventSampleTimeImmediate, 0, 3, off);
                for (int k = 0; k < GAP; k++) pull(&x);
                double e = 0; int z = 0;
                for (size_t i = 0; i < x.size(); i++) {
                    e += (double)x[i] * x[i];
                    if (i && (x[i] > 0) != (x[i - 1] > 0)) z++;
                }
                lev[pass][key] = 10.0 * log10(e / x.size() + 1e-14);
                zc[pass][key] = z * rate / x.size();
            }
            for (int k = 0; k < 150; k++) pull(nullptr);      // (the pass rings out)
        }
        int odd = 0;
        for (int key = LO; key <= HI; key++) {
            const double d = lev[0][key] - lev[1][key], r = zc[0][key] / (zc[1][key] + 1.0);
            if (std::fabs(d) > 3.0 || r > 1.5 || r < 0.67) {
                odd++;
                printf("key %3d: first %.1f dB, %5.0f crossings/s; again %.1f dB, %5.0f crossings/s\n",
                       key, lev[0][key], zc[0][key], lev[1][key], zc[1][key]);
            }
        }
        printf("first strikes that differ from the second: %d of %d keys (velocity %d, %.1f s after the unit opened)\n",
               odd, HI - LO + 1, vel, wait);
        [au deallocateRenderResources];
    }
    return 0;
}
