// paneltest.mm -- THE UNIT's PANEL WITHOUT A HOST: a unit made in this process, its panel made on
// its engine at a size given, frames drawn by hand for some seconds -- a test's script (NUI_SCRIPT:
// nui.cpp's "tap", "wait", "shot FILE.ppm") touching it and saving what it drew.
//
//     NUI_SCRIPT=steps.txt paneltest LIVE.nvx UI_DIR [--size=1133x744] [--secs=8] [--scale=2]
#import <AVFoundation/AVFoundation.h>
#import <AppKit/AppKit.h>
#import "ClavitoneAU.h"
#import "Panel.h"
#include <cstdio>
#include <cstring>

int main(int argc, char **argv)
{
    @autoreleasepool {
        if (argc < 3) {
            fprintf(stderr, "usage: paneltest LIVE.nvx UI_DIR [--size=WxH] [--secs=N] [--scale=K]\n");
            return 2;
        }
        int w = 1133, h = 744;
        double secs = 8.0, scale = 2.0;
        for (int i = 3; i < argc; i++) {
            if (!strncmp(argv[i], "--size=", 7)) sscanf(argv[i] + 7, "%dx%d", &w, &h);
            else if (!strncmp(argv[i], "--secs=", 7)) secs = atof(argv[i] + 7);
            else if (!strncmp(argv[i], "--scale=", 8)) scale = atof(argv[i] + 8);
        }
        [NSApplication sharedApplication];
        [ClavitoneAudioUnit setExportPath:[NSString stringWithUTF8String:argv[1]]];
        NSError *err = nil;
        ClavitoneAudioUnit *au = [[ClavitoneAudioUnit alloc] initWithComponentDescription:ClavitoneAUDescription() options:0 error:&err];
        if (!au) {
            fprintf(stderr, "paneltest: no unit: %s\n", err.localizedDescription.UTF8String);
            return 1;
        }
        ClavitonePanelView *panel = [[ClavitonePanelView alloc] initWithFrame:NSMakeRect(0, 0, w, h)
                                                                      engine:(struct nv_host *)[au engine]
                                                                       uiDir:[NSString stringWithUTF8String:argv[2]]];
        if (!panel) {
            fprintf(stderr, "paneltest: no panel\n");
            return 1;
        }
        // (no window: the frames asked for by hand, the layer's pixels the view's points times --scale)
        panel.paused = YES;
        panel.enableSetNeedsDisplay = NO;
        panel.autoResizeDrawable = NO;
        panel.drawableSize = CGSizeMake(w * scale, h * scale);
        const CFAbsoluteTime t0 = CFAbsoluteTimeGetCurrent();
        int frames = 0;
        while (CFAbsoluteTimeGetCurrent() - t0 < secs) {
            @autoreleasepool {
                [panel draw];
                frames++;
                CFRunLoopRunInMode(kCFRunLoopDefaultMode, 1.0 / 60.0, false);
            }
        }
        printf("paneltest: %d frames asked in %.1f s at %dx%d points\n", frames, secs, w, h);
        [panel stop];
    }
    return 0;
}
