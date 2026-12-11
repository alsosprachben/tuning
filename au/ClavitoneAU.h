// ClavitoneAU.h -- CLAVITONE AS AN AUDIO UNIT (version 3, an instrument): the
// live engine (native/host.h) rendered by the HOST's callback -- its buffer
// size, its sample rate, its MIDI at their sample positions -- in place of
// nvlive's own output device and threads. Step 1: no interface of its own, the
// processor's kernels only (no GPU), one program at the start (the host's
// program changes and GS messages choose the rest), the whole state the
// session's own text in fullState.
#import <AudioToolbox/AudioToolbox.h>

NS_ASSUME_NONNULL_BEGIN

// 'aumu' / 'Clav' / 'Clvt'
FOUNDATION_EXPORT AudioComponentDescription ClavitoneAUDescription(void);

// the memory this process is charged with and, on iOS, what the system still leaves it (a line to show)
FOUNDATION_EXPORT NSString *ClavitoneAUMemoryLine(void);

@interface ClavitoneAudioUnit : AUAudioUnit
// the live export (live.nvx) to open: the bundle's own when nil (a test's, set before the first unit is made)
+ (void)setExportPath:(nullable NSString *)path;
// the session's text as fullState carries it (nil: no engine)
- (nullable NSString *)sessionText;
// the engine itself (native/host.h's nv_host), for the unit's own panel: the unit's while it lives
- (nullable void *)engine;
// its own part of an engine shared with the process's other units (-1: an engine of its own)
- (int)enginePart;
// why the engine did not open (nil: it did)
@property (nonatomic, readonly, nullable) NSString *engineError;
@end

NS_ASSUME_NONNULL_END
