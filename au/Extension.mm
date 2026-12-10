// Extension.mm -- the app extension's own class: it makes the unit, and shows a plain card until the
// interface is brought into a host's view (a later step)
#import <CoreAudioKit/CoreAudioKit.h>
#import "ClavitoneAU.h"

@interface ClavitoneAUViewController : AUViewController <AUAudioUnitFactory>
@end

@implementation ClavitoneAUViewController

- (AUAudioUnit *)createAudioUnitWithComponentDescription:(AudioComponentDescription)desc error:(NSError **)error
{
    return [[ClavitoneAudioUnit alloc] initWithComponentDescription:desc options:0 error:error];
}

- (void)loadView
{
    NSView *v = [[NSView alloc] initWithFrame:NSMakeRect(0, 0, 480, 120)];
    NSTextField *t = [NSTextField labelWithString:@"Clavitone\nPlayed and set over MIDI: its own panel comes in a later version."];
    t.frame = NSMakeRect(20, 20, 440, 80);
    t.maximumNumberOfLines = 3;
    [v addSubview:t];
    self.view = v;
    self.preferredContentSize = v.frame.size;
}

@end
