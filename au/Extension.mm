// Extension.mm -- the app extension's own class: it makes the unit and shows CLAVITONE's OWN PANEL
// in the host's view (au/Panel.mm: the app's interface, on the unit's engine). Until the unit is
// made -- or if the panel cannot start -- a plain card, with the memory the unit is charged with
// and, on iOS, what the system still leaves it (an extension's allowance is read on the device).
#import <CoreAudioKit/CoreAudioKit.h>
#import <TargetConditionals.h>
#import "ClavitoneAU.h"
#import "Panel.h"

#if TARGET_OS_IPHONE
typedef UIView PlatformView;
#else
typedef NSView PlatformView;
#endif

@interface ClavitoneAUViewController : AUViewController <AUAudioUnitFactory>
@end

@implementation ClavitoneAUViewController {
    ClavitoneAudioUnit *_unit;          // (kept: the panel shows its engine, which lives as long as the unit)
    ClavitonePanelView *_panel;
#if TARGET_OS_IPHONE
    UILabel *_memory;
#else
    NSTextField *_memory;
#endif
    NSTimer *_tick;
}

- (AUAudioUnit *)createAudioUnitWithComponentDescription:(AudioComponentDescription)desc error:(NSError **)error
{
    ClavitoneAudioUnit *u = [[ClavitoneAudioUnit alloc] initWithComponentDescription:desc options:0 error:error];
    // (a host makes the unit on a thread of its own, before or after the view: the panel on the main one)
    dispatch_async(dispatch_get_main_queue(), ^{
        self->_unit = u;
        if (self.isViewLoaded)
            [self showPanel];
    });
    return u;
}

static NSString *const kCard = @"Clavitone\nPlayed and set over MIDI.";

// the interface's data: ui/ in the extension's own resources (the Mac's), else in the app that
// carries the extension (iOS: App.app/PlugIns/X.appex -- the app's copy, two folders up)
static NSString *uiDir(void)
{
    NSBundle *b = [NSBundle bundleForClass:[ClavitoneAUViewController class]];
    NSFileManager *fm = [NSFileManager defaultManager];
    NSString *own = [b.resourcePath stringByAppendingPathComponent:@"ui"];
    if ([fm fileExistsAtPath:[own stringByAppendingPathComponent:@"fonts/code7.bdf"]])
        return own;
    NSString *app = [[b.bundlePath stringByDeletingLastPathComponent] stringByDeletingLastPathComponent];
    return [app stringByAppendingPathComponent:@"ui"];
}

- (void)loadView
{
#if TARGET_OS_IPHONE
    UIView *v = [[UIView alloc] initWithFrame:CGRectMake(0, 0, 1133, 744)];
    v.backgroundColor = UIColor.blackColor;
    UILabel *t = [[UILabel alloc] initWithFrame:CGRectMake(20, 16, 440, 60)];
    t.text = kCard;
    t.numberOfLines = 3;
    t.textColor = UIColor.whiteColor;
    [v addSubview:t];
    _memory = [[UILabel alloc] initWithFrame:CGRectMake(20, 82, 440, 50)];
    _memory.numberOfLines = 2;
    _memory.textColor = UIColor.whiteColor;
    _memory.font = [UIFont monospacedDigitSystemFontOfSize:14 weight:UIFontWeightRegular];
    [v addSubview:_memory];
#else
    // (the iPad mini's canvas: the interface's iPad layout at its own size)
    NSView *v = [[NSView alloc] initWithFrame:NSMakeRect(0, 0, 1133, 744)];
    NSTextField *t = [NSTextField labelWithString:kCard];
    t.frame = NSMakeRect(20, 660, 440, 60);
    t.maximumNumberOfLines = 3;
    [v addSubview:t];
    _memory = [NSTextField labelWithString:@""];
    _memory.frame = NSMakeRect(20, 600, 440, 50);
    _memory.maximumNumberOfLines = 2;
    _memory.font = [NSFont monospacedDigitSystemFontOfSize:12 weight:NSFontWeightRegular];
    [v addSubview:_memory];
#endif
    self.view = v;
    self.preferredContentSize = v.frame.size;
    [self readMemory];
    __weak ClavitoneAUViewController *me = self;
    _tick = [NSTimer scheduledTimerWithTimeInterval:1.0 repeats:YES block:^(NSTimer *) { [me readMemory]; }];
    if (_unit)
        [self showPanel];
}

- (void)showPanel
{
    if (_panel || !_unit || ![_unit engine])
        return;
    PlatformView *v = self.view;
    _panel = [[ClavitonePanelView alloc] initWithFrame:v.bounds engine:(struct nv_host *)[_unit engine] part:[_unit enginePart] uiDir:uiDir()];
    if (!_panel)
        return;                         // (the card stays)
#if TARGET_OS_IPHONE
    _panel.autoresizingMask = UIViewAutoresizingFlexibleWidth | UIViewAutoresizingFlexibleHeight;
#else
    _panel.autoresizingMask = NSViewWidthSizable | NSViewHeightSizable;
#endif
    [v addSubview:_panel];
}

- (void)readMemory
{
    NSString *s = ClavitoneAUMemoryLine();
    if (_panel)
        return;                         // (the panel is over the card)
#if TARGET_OS_IPHONE
    _memory.text = s;
#else
    _memory.stringValue = s;
#endif
}

- (void)dealloc
{
    [_tick invalidate];
    [_panel stop];                      // (before the unit, and its engine, go)
}

@end
