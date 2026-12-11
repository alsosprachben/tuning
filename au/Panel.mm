// Panel.mm -- see Panel.h. A frame, as MetalKit's clock asks for one: the inputs since the last
// were given to ImGui as they arrived; the interface moves its state on (ui_step) and says
// whether there is anything to draw -- nothing, most frames, and then no drawable is taken.
#import "Panel.h"

#include <algorithm>
#include <cfloat>
#include <cstdio>
#include <vector>

#include "imgui.h"
#include "backends/imgui_impl_metal.h"
#include "run.h"

@interface ClavitonePanelView () <MTKViewDelegate>
@end

@implementation ClavitonePanelView {
    nui::Ui *_ui;
    id<MTLCommandQueue> _queue;
    BOOL _dirty;
    CFAbsoluteTime _last;
#if TARGET_OS_IPHONE
    UITouch *_first;                    // (the finger that is the mouse: the first down)
#endif
}

- (nullable instancetype)initWithFrame:(CGRect)frame engine:(struct nv_host *)engine part:(int)part uiDir:(NSString *)uiDir
{
    id<MTLDevice> dev = MTLCreateSystemDefaultDevice();
    if (!dev || !engine)
        return nil;
    self = [super initWithFrame:frame device:dev];
    if (!self)
        return nil;
    self.colorPixelFormat = MTLPixelFormatBGRA8Unorm;
    self.clearColor = MTLClearColorMake(0.106, 0.114, 0.125, 1.0);      // (the app's: nui.cpp's gfx_begin)
    self.preferredFramesPerSecond = 60;
    self.framebufferOnly = NO;          // (a test's shot blits from the drawable)
    self.delegate = self;
#if TARGET_OS_IPHONE
    self.multipleTouchEnabled = YES;
#endif
    _queue = [dev newCommandQueue];
    _ui = nui::ui_create();
    nui::ui_unit(_ui, part);
    NSString *fonts = [uiDir stringByAppendingPathComponent:@"fonts"];
    if (!ImGui_ImplMetal_Init(dev) || !nui::ui_load(_ui, engine, fonts.fileSystemRepresentation)) {
        NSLog(@"clavitone panel: the interface did not start (its data: %@)", uiDir);
        self.paused = YES;
        self.delegate = nil;
        return nil;                     // (what was made is left: a view that failed once, not a loop)
    }
    _dirty = YES;
    _last = CFAbsoluteTimeGetCurrent();
    return self;
}

- (void)stop
{
    if (!_ui)
        return;
    self.paused = YES;
    self.delegate = nil;
    nui::ui_current(*_ui);
    nui::ui_stop(_ui);
    ImGui_ImplMetal_Shutdown();
    nui::ui_destroy(_ui);
    _ui = nullptr;
}

- (void)dealloc
{
    [self stop];
}

- (void)mtkView:(MTKView *)view drawableSizeWillChange:(CGSize)size
{
    _dirty = YES;
}

- (void)drawInMTKView:(MTKView *)view
{
    if (!_ui)
        return;
    nui::ui_current(*_ui);
    ImGuiIO &io = ImGui::GetIO();
    const CGSize pts = self.bounds.size, px = self.drawableSize;
    if (pts.width <= 0 || pts.height <= 0)
        return;
    if (io.DisplaySize.x != (float)pts.width || io.DisplaySize.y != (float)pts.height)
        _dirty = YES;
    io.DisplaySize = ImVec2((float)pts.width, (float)pts.height);
    io.DisplayFramebufferScale = ImVec2((float)(px.width / pts.width), (float)(px.height / pts.height));
    const BOOL dirty = _dirty;
    _dirty = NO;
    if (!nui::ui_step(*_ui, dirty))
        return;                         // (nothing changed: no frame)
    @autoreleasepool {
        MTLRenderPassDescriptor *rpd = self.currentRenderPassDescriptor;
        id<CAMetalDrawable> drawable = self.currentDrawable;
        if (!rpd || !drawable) {
            _dirty = YES;               // (no drawable now: drawn when there is one)
            return;
        }
        const CFAbsoluteTime now = CFAbsoluteTimeGetCurrent();
        io.DeltaTime = (float)std::max(1.0 / 240.0, std::min(0.25, now - _last));
        _last = now;
        id<MTLCommandBuffer> cmd = [_queue commandBuffer];
        id<MTLRenderCommandEncoder> enc = [cmd renderCommandEncoderWithDescriptor:rpd];
        ImGui_ImplMetal_NewFrame(rpd);
        const char *shot = nui::ui_draw(*_ui);
        if (getenv("PANEL_DEBUG")) fprintf(stderr, "frame: mouse %.0f,%.0f down %d want %d size %.0fx%.0f dt %.3f\n", io.MousePos.x, io.MousePos.y, (int)io.MouseDown[0], (int)io.WantCaptureMouse, io.DisplaySize.x, io.DisplaySize.y, io.DeltaTime);     // (a test's script asked for this frame's pixels: NUI_SCRIPT's "shot")
        ImGui_ImplMetal_RenderDrawData(ImGui::GetDrawData(), cmd, enc);
        [enc endEncoding];
        id<MTLBuffer> buf = nil;
        const NSUInteger w = drawable.texture.width, h = drawable.texture.height;
        if (shot) {
            buf = [self.device newBufferWithLength:w * h * 4 options:MTLResourceStorageModeShared];
            id<MTLBlitCommandEncoder> bl = [cmd blitCommandEncoder];
            [bl copyFromTexture:drawable.texture sourceSlice:0 sourceLevel:0 sourceOrigin:MTLOriginMake(0, 0, 0)
                     sourceSize:MTLSizeMake(w, h, 1) toBuffer:buf destinationOffset:0 destinationBytesPerRow:w * 4
              destinationBytesPerImage:w * h * 4];
            [bl endEncoding];
        }
        [cmd presentDrawable:drawable];
        [cmd commit];
        if (buf) {                      // (as the app's gfx_end: a PPM, BGRA to RGB, top row first)
            [cmd waitUntilCompleted];
            const unsigned char *src = (const unsigned char *)buf.contents;
            if (FILE *f = fopen(shot, "wb")) {
                fprintf(f, "P6\n%d %d\n255\n", (int)w, (int)h);
                std::vector<unsigned char> row(w * 3);
                for (NSUInteger y = 0; y < h; y++) {
                    for (NSUInteger x = 0; x < w; x++) {
                        const unsigned char *q = src + (y * w + x) * 4;
                        row[x * 3] = q[2];
                        row[x * 3 + 1] = q[1];
                        row[x * 3 + 2] = q[0];
                    }
                    fwrite(row.data(), 1, row.size(), f);
                }
                fclose(f);
            }
        }
        nui::ui_drawn(*_ui);
    }
}

#if TARGET_OS_IPHONE

// THE FINGERS: each told to the interface where it is (its keys and pads play one a finger); the
// first one down is the mouse as well, as SDL makes one of a touch in the app
- (void)fingers:(NSSet<UITouch *> *)touches phase:(int)phase       // 0 down, 1 moved, 2 up, 3 canceled
{
    if (!_ui)
        return;
    nui::ui_current(*_ui);
    ImGuiIO &io = ImGui::GetIO();
    for (UITouch *t in touches) {
        const CGPoint p = [t locationInView:self];
        const unsigned long long fid = (unsigned long long)(uintptr_t)(__bridge void *)t;
        if (phase == 0 && !_first)
            _first = t;
        if (phase <= 1)
            nui::ui_finger(*_ui, fid, (float)p.x, (float)p.y, phase == 0);
        else
            nui::ui_finger_up(*_ui, fid, phase == 3);
        if (t == _first) {
            io.AddMouseSourceEvent(ImGuiMouseSource_TouchScreen);
            io.AddMousePosEvent((float)p.x, (float)p.y);
            if (phase == 0)
                io.AddMouseButtonEvent(0, true);
            else if (phase >= 2) {
                io.AddMouseButtonEvent(0, false);
                _first = nil;
            }
        }
    }
    _dirty = YES;
}

- (void)touchesBegan:(NSSet<UITouch *> *)touches withEvent:(UIEvent *)event { [self fingers:touches phase:0]; }
- (void)touchesMoved:(NSSet<UITouch *> *)touches withEvent:(UIEvent *)event { [self fingers:touches phase:1]; }
- (void)touchesEnded:(NSSet<UITouch *> *)touches withEvent:(UIEvent *)event { [self fingers:touches phase:2]; }
- (void)touchesCancelled:(NSSet<UITouch *> *)touches withEvent:(UIEvent *)event { [self fingers:touches phase:3]; }

- (void)didMoveToWindow
{
    [super didMoveToWindow];
    if (_ui && !self.window)
        nui::ui_leave(*_ui);
    _dirty = YES;
}

#else

// THE MOUSE AND THE KEYS (AppKit): the view's points, top row first, as ImGui has them
- (BOOL)isFlipped { return YES; }
- (BOOL)acceptsFirstResponder { return YES; }
- (BOOL)acceptsFirstMouse:(NSEvent *)event { return YES; }

- (void)mouse:(NSEvent *)e button:(int)b down:(int)down       // down: 1 pressed, 0 let go, -1 moved
{
    if (!_ui)
        return;
    nui::ui_current(*_ui);
    ImGuiIO &io = ImGui::GetIO();
    const NSPoint p = [self convertPoint:e.locationInWindow fromView:nil];
    io.AddMouseSourceEvent(ImGuiMouseSource_Mouse);
    io.AddMousePosEvent((float)p.x, (float)p.y);
    if (down >= 0)
        io.AddMouseButtonEvent(b, down == 1);
    _dirty = YES;
}

- (void)mouseDown:(NSEvent *)e
{
    [self.window makeFirstResponder:self];
    [self mouse:e button:0 down:1];
}
- (void)mouseUp:(NSEvent *)e { [self mouse:e button:0 down:0]; }
- (void)mouseDragged:(NSEvent *)e { [self mouse:e button:0 down:-1]; }
- (void)rightMouseDown:(NSEvent *)e { [self mouse:e button:1 down:1]; }
- (void)rightMouseUp:(NSEvent *)e { [self mouse:e button:1 down:0]; }
- (void)rightMouseDragged:(NSEvent *)e { [self mouse:e button:1 down:-1]; }
- (void)mouseMoved:(NSEvent *)e { [self mouse:e button:0 down:-1]; }

- (void)updateTrackingAreas
{
    [super updateTrackingAreas];
    for (NSTrackingArea *a in [self.trackingAreas copy])
        [self removeTrackingArea:a];
    [self addTrackingArea:[[NSTrackingArea alloc] initWithRect:self.bounds
                                                       options:NSTrackingMouseMoved | NSTrackingActiveInKeyWindow | NSTrackingInVisibleRect
                                                         owner:self
                                                      userInfo:nil]];
}

- (void)scrollWheel:(NSEvent *)e
{
    if (!_ui)
        return;
    nui::ui_current(*_ui);
    const double k = e.hasPreciseScrollingDeltas ? 0.1 : 1.0;
    ImGui::GetIO().AddMouseWheelEvent((float)(e.scrollingDeltaX * k), (float)(e.scrollingDeltaY * k));
    _dirty = YES;
}

// (the keys go to the panel only while it has a text field open: the host keeps its own -- the
//  space bar's play, its shortcuts)
- (void)keyDown:(NSEvent *)e
{
    if (!_ui) {
        [super keyDown:e];
        return;
    }
    nui::ui_current(*_ui);
    ImGuiIO &io = ImGui::GetIO();
    if (!io.WantTextInput) {
        [super keyDown:e];
        return;
    }
    ImGuiKey key = ImGuiKey_None;
    switch (e.keyCode) {
    case 51: key = ImGuiKey_Backspace; break;
    case 117: key = ImGuiKey_Delete; break;
    case 36: case 76: key = ImGuiKey_Enter; break;
    case 53: key = ImGuiKey_Escape; break;
    case 48: key = ImGuiKey_Tab; break;
    case 123: key = ImGuiKey_LeftArrow; break;
    case 124: key = ImGuiKey_RightArrow; break;
    case 125: key = ImGuiKey_DownArrow; break;
    case 126: key = ImGuiKey_UpArrow; break;
    default: break;
    }
    if (key != ImGuiKey_None) {
        io.AddKeyEvent(key, true);
        io.AddKeyEvent(key, false);
    } else if (e.characters.length && !(e.modifierFlags & (NSEventModifierFlagCommand | NSEventModifierFlagControl))) {
        io.AddInputCharactersUTF8(e.characters.UTF8String);
    }
    _dirty = YES;
}

- (void)viewDidMoveToWindow
{
    [super viewDidMoveToWindow];
    if (_ui && !self.window)
        nui::ui_leave(*_ui);
    _dirty = YES;
}

#endif

@end
