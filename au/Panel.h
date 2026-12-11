// Panel.h -- CLAVITONE's OWN PANEL IN A HOST's VIEW: the native interface (nui/, by its parts:
// nui/run.h) drawn by Metal into a view of the Audio Unit's, its mouse, keys and fingers given
// to it from AppKit's or UIKit's events. No SDL: an app extension on iOS cannot run it.
#import <TargetConditionals.h>
#import <MetalKit/MetalKit.h>

struct nv_host;

NS_ASSUME_NONNULL_BEGIN

@interface ClavitonePanelView : MTKView
// the engine it shows and sets; uiDir: the interface's data (ui/: its fonts, its languages, its help).
// nil: no Metal, or the fonts are not there
// (part: the unit's own part of a shared engine -- its panel shows that track's parts alone; -1 the whole rig)
- (nullable instancetype)initWithFrame:(CGRect)frame engine:(struct nv_host *)engine part:(int)part uiDir:(NSString *)uiDir;
// the end, before the engine is freed: no frame after this
- (void)stop;
@end

NS_ASSUME_NONNULL_END
