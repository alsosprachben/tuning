// Extension.mm -- the app extension's own class: it makes the unit, and shows a plain card until the
// interface is brought into a host's view (a later step). The card says what memory the unit is
// charged with and, on iOS, what the system still leaves it: an extension's allowance is its own,
// far under an app's, and is not written down anywhere -- it is read here, on the device, in the host.
#import <CoreAudioKit/CoreAudioKit.h>
#import <TargetConditionals.h>
#import "ClavitoneAU.h"

@interface ClavitoneAUViewController : AUViewController <AUAudioUnitFactory>
@end

@implementation ClavitoneAUViewController {
#if TARGET_OS_IPHONE
    UILabel *_memory;
#else
    NSTextField *_memory;
#endif
    NSTimer *_tick;
}

- (AUAudioUnit *)createAudioUnitWithComponentDescription:(AudioComponentDescription)desc error:(NSError **)error
{
    return [[ClavitoneAudioUnit alloc] initWithComponentDescription:desc options:0 error:error];
}

static NSString *const kCard = @"Clavitone\nPlayed and set over MIDI: its own panel comes in a later version.";

- (void)loadView
{
#if TARGET_OS_IPHONE
    UIView *v = [[UIView alloc] initWithFrame:CGRectMake(0, 0, 480, 160)];
    v.backgroundColor = UIColor.systemBackgroundColor;
    UILabel *t = [[UILabel alloc] initWithFrame:CGRectMake(20, 16, 440, 70)];
    t.text = kCard;
    t.numberOfLines = 3;
    t.autoresizingMask = UIViewAutoresizingFlexibleWidth;
    [v addSubview:t];
    _memory = [[UILabel alloc] initWithFrame:CGRectMake(20, 92, 440, 50)];
    _memory.numberOfLines = 2;
    _memory.font = [UIFont monospacedDigitSystemFontOfSize:14 weight:UIFontWeightRegular];
    _memory.autoresizingMask = UIViewAutoresizingFlexibleWidth;
    [v addSubview:_memory];
#else
    NSView *v = [[NSView alloc] initWithFrame:NSMakeRect(0, 0, 480, 160)];
    NSTextField *t = [NSTextField labelWithString:kCard];
    t.frame = NSMakeRect(20, 74, 440, 70);
    t.maximumNumberOfLines = 3;
    [v addSubview:t];
    _memory = [NSTextField labelWithString:@""];
    _memory.frame = NSMakeRect(20, 16, 440, 50);
    _memory.maximumNumberOfLines = 2;
    _memory.font = [NSFont monospacedDigitSystemFontOfSize:12 weight:NSFontWeightRegular];
    [v addSubview:_memory];
#endif
    self.view = v;
    self.preferredContentSize = v.frame.size;
    [self readMemory];
    __weak ClavitoneAUViewController *me = self;
    _tick = [NSTimer scheduledTimerWithTimeInterval:1.0 repeats:YES block:^(NSTimer *) { [me readMemory]; }];
}

- (void)readMemory
{
    NSString *s = ClavitoneAUMemoryLine();
#if TARGET_OS_IPHONE
    _memory.text = s;
#else
    _memory.stringValue = s;
#endif
}

- (void)dealloc
{
    [_tick invalidate];
}

@end
