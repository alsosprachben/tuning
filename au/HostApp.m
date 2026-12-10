// HostApp.m -- the app that carries the Audio Unit extension while it is developed (the Clavitone
// app itself carries it later): a window that says so
#import <Cocoa/Cocoa.h>

int main(int argc, const char *argv[])
{
    @autoreleasepool {
        NSApplication *app = [NSApplication sharedApplication];
        [app setActivationPolicy:NSApplicationActivationPolicyRegular];
        NSWindow *w = [[NSWindow alloc] initWithContentRect:NSMakeRect(0, 0, 460, 140)
                                                  styleMask:NSWindowStyleMaskTitled | NSWindowStyleMaskClosable
                                                    backing:NSBackingStoreBuffered defer:NO];
        w.title = @"Clavitone Audio Unit";
        NSTextField *t = [NSTextField labelWithString:@"This app carries the Clavitone Audio Unit.\nOpen it in a host such as GarageBand."];
        t.frame = NSMakeRect(20, 30, 420, 80);
        [w.contentView addSubview:t];
        [w center];
        [w makeKeyAndOrderFront:nil];
        [app activateIgnoringOtherApps:YES];
        [app run];
    }
    return 0;
}
