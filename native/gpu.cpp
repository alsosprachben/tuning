// gpu.cpp -- the GPU's sample pass for a live block (gpurender.Gpu.samples):
// voice_block's descriptors (the block's setup, on the CPU) through
// gpukernel.cl's `voices` on an OpenCL GPU, and the work-groups' sums added
// up on the host as numpy's res.sum(1) does. OpenCL is loaded at run time
// (libOpenCL.so.1), so nothing needs its headers and a machine without it
// still runs the rest: nv_cl_new says why it could not.
//
// The tables are written to the device on every call (Held, put): a buffer
// over host memory, read where voice_block wrote it, only works on a GPU that
// shares the host's memory -- one that copies it at creation (Adreno) played
// the first block's descriptors ever after. The self-test checks the kernels
// against voice_sample on the CPU before the GPU is used (Gpu::selftest).

#include <cstdint>
#include <cstdlib>
#include <cstdio>
#include <cstring>
#include <dlfcn.h>
#include <atomic>
#include <string>
#include <thread>
#include <vector>
#include "nvenv.h"
#include <cmath>
extern "C" {
#include "../voicedesc.h"
}

// GPU MATH: FAST (voicedesc.h's VFAST32 -- the Setup card's THIS DEVICE): set before the GPU is
// opened (nv_gpu_fast), read by the OpenCL build here and the Metal one (gpu_metal.mm)
extern "C" {
int nv_gpu_fast_on = 0;
void nv_gpu_fast(int on) { nv_gpu_fast_on = on != 0; }
// GPU SAMPLES PER THREAD (gpukernel.cl's VSPL -- THIS DEVICE's): set before the GPU is opened; 1 as
// it was. Metal's too (gpukernel.metal's VSPL), which may take fewer than asked -- a threadgroup's
// memory -- and says so here: nv_gpu_spl_get, read once the GPU is open
int nv_gpu_spl_n = 1;
void nv_gpu_spl(int n) { nv_gpu_spl_n = n == 2 || n == 4 || n == 8 ? n : 1; }
int nv_gpu_spl_get(void) { return nv_gpu_spl_n; }
}

namespace nv {
namespace gpu {

// OpenCL 1.2's types and the few constants used, as cl.h declares them
typedef int32_t cl_int;
typedef uint32_t cl_uint;
typedef uint64_t cl_ulong;
typedef cl_ulong cl_bitfield;
typedef cl_bitfield cl_device_type, cl_mem_flags, cl_command_queue_properties;
typedef intptr_t cl_context_properties;
typedef cl_uint cl_program_build_info;
typedef struct _cl_platform_id *cl_platform_id;
typedef struct _cl_device_id *cl_device_id;
typedef struct _cl_context *cl_context;
typedef struct _cl_command_queue *cl_command_queue;
typedef struct _cl_mem *cl_mem;
typedef struct _cl_program *cl_program;
typedef struct _cl_kernel *cl_kernel;
typedef struct _cl_event *cl_event;

static const cl_device_type CL_DEVICE_TYPE_GPU = 1 << 2;
static const cl_mem_flags CL_MEM_WRITE_ONLY = 1 << 1, CL_MEM_READ_ONLY = 1 << 2, CL_MEM_USE_HOST_PTR = 1 << 3;
static const cl_program_build_info CL_PROGRAM_BUILD_LOG = 0x1183;
static const cl_uint CL_TRUE = 1;

struct Api {
    void *h = nullptr;
    cl_int (*GetPlatformIDs)(cl_uint, cl_platform_id *, cl_uint *);
    cl_int (*GetDeviceIDs)(cl_platform_id, cl_device_type, cl_uint, cl_device_id *, cl_uint *);
    cl_context (*CreateContext)(const cl_context_properties *, cl_uint, const cl_device_id *, void *, void *,
                                cl_int *);
    cl_command_queue (*CreateCommandQueue)(cl_context, cl_device_id, cl_command_queue_properties, cl_int *);
    cl_program (*CreateProgramWithSource)(cl_context, cl_uint, const char **, const size_t *, cl_int *);
    cl_int (*BuildProgram)(cl_program, cl_uint, const cl_device_id *, const char *, void *, void *);
    cl_int (*GetProgramBuildInfo)(cl_program, cl_device_id, cl_program_build_info, size_t, void *, size_t *);
    cl_kernel (*CreateKernel)(cl_program, const char *, cl_int *);
    cl_mem (*CreateBuffer)(cl_context, cl_mem_flags, size_t, void *, cl_int *);
    cl_int (*SetKernelArg)(cl_kernel, cl_uint, size_t, const void *);
    cl_int (*EnqueueNDRangeKernel)(cl_command_queue, cl_kernel, cl_uint, const size_t *, const size_t *,
                                   const size_t *, cl_uint, const cl_event *, cl_event *);
    cl_int (*EnqueueReadBuffer)(cl_command_queue, cl_mem, cl_uint, size_t, size_t, void *, cl_uint,
                                const cl_event *, cl_event *);
    cl_int (*EnqueueWriteBuffer)(cl_command_queue, cl_mem, cl_uint, size_t, size_t, const void *, cl_uint,
                                 const cl_event *, cl_event *);
    cl_int (*ReleaseMemObject)(cl_mem);
    cl_int (*ReleaseKernel)(cl_kernel);
    cl_int (*ReleaseProgram)(cl_program);
    cl_int (*ReleaseCommandQueue)(cl_command_queue);
    cl_int (*ReleaseContext)(cl_context);
    cl_int (*WaitForEvents)(cl_uint, const cl_event *);
    cl_int (*ReleaseEvent)(cl_event);
    cl_int (*Flush)(cl_command_queue);

    bool load()
    {
#ifdef __APPLE__
        // (macOS: the system's OpenCL 1.2, deprecated but there on Apple
        // silicon -- the step before Metal, which iOS needs)
        h = dlopen("/System/Library/Frameworks/OpenCL.framework/OpenCL", RTLD_NOW | RTLD_LOCAL);
#else
        h = dlopen("libOpenCL.so.1", RTLD_NOW | RTLD_LOCAL);
        if (!h)
            h = dlopen("libOpenCL.so", RTLD_NOW | RTLD_LOCAL);
#endif
        if (!h)
            return false;
        bool ok = true;
#define SYM(n)                                                    \
    do {                                                          \
        *(void **)&n = dlsym(h, "cl" #n);                         \
        ok = ok && n != nullptr;                                  \
    } while (0)
        SYM(GetPlatformIDs); SYM(GetDeviceIDs); SYM(CreateContext); SYM(CreateCommandQueue);
        SYM(CreateProgramWithSource); SYM(BuildProgram); SYM(GetProgramBuildInfo); SYM(CreateKernel);
        SYM(CreateBuffer); SYM(SetKernelArg); SYM(EnqueueNDRangeKernel); SYM(EnqueueReadBuffer); SYM(EnqueueWriteBuffer);
        SYM(ReleaseMemObject); SYM(ReleaseKernel); SYM(ReleaseProgram); SYM(ReleaseCommandQueue);
        SYM(ReleaseContext); SYM(WaitForEvents); SYM(ReleaseEvent); SYM(Flush);
#undef SYM
        return ok;
    }
};

// A HOST TABLE's BUFFER ON THE DEVICE: kept while it is big enough, and the
// table WRITTEN INTO IT ON EVERY CALL. It had been a buffer over the host's
// memory (CL_MEM_USE_HOST_PTR) made once per address and size -- on a GPU
// that shares the host's memory (Intel's, Apple's) it reads the table as it
// is, but OpenCL lets a driver copy it once at creation, and one that does
// (Ben's brother's Adreno) rendered every later window from the first's
// descriptors wherever the next table landed at the same address: Mars as
// noise. Found by the self-test, whose tables do just that.
struct Held {
    const void *p = nullptr;
    size_t n = 0, cap = 0;
    cl_mem m = nullptr;
};

// THE SELF-TEST's BODY, over any back end with the two kernels (B.samples, B.win: Gpu's own, and
// Metal's through MetalTest below) -- see Gpu::selftest
template <class BE> static bool selftest_on(BE &B, int LG, std::string &report)
{
    const int frames = 512, mg = 128;
    const long long n0 = 1234567;
    auto make = [&](int nd, bool noise, unsigned seed) {
        std::vector<vdesc> D((size_t)nd);
        unsigned long long st = 0x9E3779B97F4A7C15ULL ^ seed;
        auto rnd = [&]() {                  // (splitmix64: the same on every machine)
            st += 0x9E3779B97F4A7C15ULL;
            unsigned long long z = st;
            z = (z ^ (z >> 30)) * 0xBF58476D1CE4E5B9ULL;
            z = (z ^ (z >> 27)) * 0x94D049BB133111EBULL;
            return z ^ (z >> 31);
        };
        for (int i = 0; i < nd; i++) {
            vdesc &d = D[(size_t)i];
            memset(&d, 0, sizeof d);
            d.kind = 1;
            d.ns = (int)(rnd() % 64);
            d.ne = frames - (int)(rnd() % 64);
            const double w = 0.002 + 0.6 * (double)(rnd() % 100000) / 100000.0;
            const double ph = 6.283185307179586 * (double)(rnd() % 100000) / 100000.0;
            d.winst = (float)w;
            d.zLr = (float)cos(ph); d.zLi = (float)sin(ph);
            d.zRr = (float)cos(ph + 0.3); d.zRi = (float)sin(ph + 0.3);
            for (int a = 0; a < 3; a++) {
                const double pa = ph + w * 128.0 * (a + 1);
                d.za[4 * a] = (float)cos(pa); d.za[4 * a + 1] = (float)sin(pa);
                d.za[4 * a + 2] = (float)cos(pa + 0.3); d.za[4 * a + 3] = (float)sin(pa + 0.3);
            }
            d.mL0 = 0.2f + 0.8f * (float)(rnd() % 1000) / 1000.0f; d.mL1 = 0.2f;
            d.mR0 = 0.5f; d.mR1 = 0.2f + 0.8f * (float)(rnd() % 1000) / 1000.0f;
            d.aL = d.aR = d.aLp = d.aRp = 1.0f / (float)nd;
            d.swp = 0.5f;
            d.kn = d.knR = d.ns + (int)(rnd() % 32);
            d.ka = d.kaR = d.ns;
            d.kgL = d.kgR = 0.3f;
            if (noise && (i % 2)) {
                d.flags = VD_NOISE;
                d.nk_hi = rnd() % 3;
                d.nk_lo = rnd();
                d.nseed = rnd();
            }
        }
        return D;
    };
    auto cpu = [&](const std::vector<vdesc> &D, std::vector<float> &o4) {
        o4.assign((size_t)4 * frames, 0.0f);
        const float invb = 1.0f / (float)frames, invg = 1.0f / (float)mg;
        for (int k = 0; k < frames; k++)
            for (const vdesc &d : D) {
                float o[4] = {0.f, 0.f, 0.f, 0.f};
                voice_sample(&d, nullptr, nullptr, k, (u64)(n0 + k), invb, mg, invg, 1, o);
                for (int c = 0; c < 4; c++)
                    o4[(size_t)c * frames + k] += o[c];
            }
    };
    auto db = [](const std::vector<float> &a, const std::vector<float> &b) {
        double peak = 0.0, err = 0.0;
        for (size_t i = 0; i < a.size(); i++) {
            peak = std::max(peak, (double)std::fabs(a[i]));
            const double e = std::fabs((double)a[i] - (double)b[i]);
            err = std::isnan(e) ? 1e30 : std::max(err, e);
        }
        return peak > 0.0 ? 20.0 * log10(std::max(err, 1e-30) / peak) : 999.0;
    };
    // the window kernel (the file's): nd voices over ngroups groups of LG
    auto gwin = [&](const std::vector<vdesc> &D, int ngroups, std::vector<float> &o4) {
        const int nd = (int)D.size(), ng = ngroups * LG;
        std::vector<int> G((size_t)4 * ng, 0);
        const int per = (nd + ng - 1) / ng;
        for (int g = 0; g < ng; g++) {
            const int a = std::min(nd, g * per), b = std::min(nd, a + per);
            G[4 * g] = a; G[4 * g + 1] = b;
        }
        vcell c0;
        vsb s0;
        memset(&c0, 0, sizeof c0);
        memset(&s0, 0, sizeof s0);
        std::vector<float> res((size_t)4 * ngroups * frames);
        if (B.win(G.data(), G.size() * sizeof(int), D.data(), D.size() * sizeof(vdesc), &c0, sizeof c0, &s0,
                sizeof s0, ng, frames, mg, n0, 1, res.data()) != 0)
            return false;
        o4.assign((size_t)4 * frames, 0.0f);
        for (int c = 0; c < 4; c++)
            for (int w = 0; w < ngroups; w++)
                for (int k = 0; k < frames; k++)
                    o4[(size_t)c * frames + k] += res[((size_t)c * ngroups + w) * frames + k];
        return true;
    };
    struct Stage {
        const char *name;
        int nd, groups;
        bool noise, live;
    } stages[] = {{"sines", 8, 1, false, false}, {"noise bands", 16, 1, true, false},
                  {"many groups", 3000, 8, true, false}, {"the live block", 64, 1, true, true}};
    bool ok = true;
    char line[160];
    for (const Stage &stg : stages) {
        // (FAST: the noise bands drawn from another hash than the CPU's -- not compared -- and
        //  the sines through the native trig, held to -50 dB of the reference, not -60)
        std::vector<vdesc> D = make(stg.nd, stg.noise && !nv_gpu_fast_on, (unsigned)stg.nd);
        std::vector<float> want, got;
        cpu(D, want);
        bool ran;
        if (stg.live) {
            vcell c0;
            vsb s0;
            memset(&c0, 0, sizeof c0);
            memset(&s0, 0, sizeof s0);
            got.assign((size_t)4 * frames, 0.0f);
            ran = B.samples(D.data(), D.size() * sizeof(vdesc), &c0, sizeof c0, &s0, sizeof s0, (int)D.size(), n0,
                          frames, 1, mg, got.data()) == 0;
        } else
            ran = gwin(D, stg.groups, got);
        const double e = ran ? db(want, got) : 999.0;
        const bool pass = ran && e < (nv_gpu_fast_on ? -50.0 : -60.0);
        ok = ok && pass;
        snprintf(line, sizeof line, "%s%s %s", report.empty() ? "" : ", ", stg.name,
                 !ran ? "did not run" : (std::string(pass ? "ok " : "WRONG ") + std::to_string((int)lround(e)) + " dB").c_str());
        report += line;
    }
    return ok;
}

struct Gpu {
    static const int LK = 16, LG = 8;       // gpurender.Gpu's work-group: 16 samples by 8 groups
    // (the work-items along a block's samples, VSPL samples each, and their work-group's width:
    //  LK where they divide by it, else 1 -- as frames % LK did when each made one)
    static size_t lanes(int frames) { return (size_t)((frames + nv_gpu_spl_n - 1) / nv_gpu_spl_n); }
    static size_t lane_wg(int frames) { return lanes(frames) % LK == 0 ? (size_t)LK : 1; }
    Api cl;
    cl_device_id dev = nullptr;
    cl_context ctx = nullptr;
    cl_command_queue q = nullptr;
    cl_program prg = nullptr;
    cl_kernel k = nullptr;
    cl_kernel kw = nullptr;                 // voices_win: a file's window of blocks (gpurender.FileRenderer)
    Held wtab[4];                           // ...over its G, D, C, S
    cl_mem wacc = nullptr;
    size_t wacc_cap = 0;
    Held tab[3];
    cl_mem acc = nullptr;
    size_t acc_cap = 0;                     // floats
    std::vector<float> res;
    std::string name;
    // PIPELINED (gpurender.Gpu.launch, collect): each slot its own buffers
    // over its own tables, its own result, and the read it waits on
    struct Slot {
        Held tab[3];
        cl_mem acc = nullptr;
        size_t cap = 0;
        std::vector<float> host;
        cl_event ev = nullptr;
        int NG = 0, frames = 0;
        // (its last launch, for extend: its descriptors' start and span)
        int nd = 0, per = 0, groups = 0, send = 0, mg = 0, span = 0;
        long long n0 = 0;
        bool valid = false;
        std::atomic<int> xbusy{0};          // an extend reading its tables (launch waits)
    } slot[3];                              // (three: a pipeline two deep, and the one being set up)
    // EXTEND (a held moment's): its own kernel object and queue -- another
    // thread's, beside the blocks' -- and its own result
    cl_kernel kx = nullptr;
    cl_command_queue qx = nullptr;
    cl_mem xacc = nullptr;
    size_t xcap = 0;
    std::vector<float> xres;

    ~Gpu()
    {
        for (Held &t : tab)
            if (t.m)
                cl.ReleaseMemObject(t.m);
        if (acc)
            cl.ReleaseMemObject(acc);
        for (Slot &s : slot) {
            if (s.ev) {
                cl.WaitForEvents(1, &s.ev);
                cl.ReleaseEvent(s.ev);
            }
            for (Held &t : s.tab)
                if (t.m)
                    cl.ReleaseMemObject(t.m);
            if (s.acc)
                cl.ReleaseMemObject(s.acc);
        }
        for (Held &t : wtab)
            if (t.m)
                cl.ReleaseMemObject(t.m);
        if (wacc)
            cl.ReleaseMemObject(wacc);
        if (xacc)
            cl.ReleaseMemObject(xacc);
        if (kx)
            cl.ReleaseKernel(kx);
        if (qx)
            cl.ReleaseCommandQueue(qx);
        if (kw)
            cl.ReleaseKernel(kw);
        if (k)
            cl.ReleaseKernel(k);
        if (prg)
            cl.ReleaseProgram(prg);
        if (q)
            cl.ReleaseCommandQueue(q);
        if (ctx)
            cl.ReleaseContext(ctx);
    }

    // the first GPU of the first platform that has one (pyopencl's
    // get_platforms() order), its context, queue and gpukernel.cl built with
    // -I DIR; the compiler's layout of voicedesc.h checked against `sizes`
    bool open(const char *dir, const int *sizes, std::string &err)
    {
        if (!cl.load()) {
            err = "no OpenCL (libOpenCL.so.1)";
            return false;
        }
        cl_uint np = 0;
        if (cl.GetPlatformIDs(0, nullptr, &np) != 0 || !np) {
            err = "no OpenCL platform";
            return false;
        }
        std::vector<cl_platform_id> ps(np);
        cl.GetPlatformIDs(np, ps.data(), nullptr);
        for (cl_platform_id p : ps) {
            cl_uint nd = 0;
            if (cl.GetDeviceIDs(p, CL_DEVICE_TYPE_GPU, 1, &dev, &nd) == 0 && nd)
                break;
            dev = nullptr;
        }
        if (!dev) {
            err = "no OpenCL GPU (is intel-opencl-icd installed?)";
            return false;
        }
        cl_int e = 0;
        ctx = cl.CreateContext(nullptr, 1, &dev, nullptr, nullptr, &e);
        if (e == 0)
            q = cl.CreateCommandQueue(ctx, dev, 0, &e);
        if (e != 0) {
            err = "OpenCL context: " + std::to_string(e);
            return false;
        }
        std::string path = std::string(dir) + "/gpukernel.cl";
        FILE *f = fopen(path.c_str(), "rb");
        if (!f) {
            err = "cannot read " + path;
            return false;
        }
        std::string src;
        char buf[4096];
        for (size_t n; (n = fread(buf, 1, sizeof buf, f)) > 0;)
            src.append(buf, n);
        fclose(f);
        const char *s = src.c_str();
        size_t sl = src.size();
        prg = cl.CreateProgramWithSource(ctx, 1, &s, &sl, &e);
        std::string opts = std::string("-I ") + dir;
        if (nv_gpu_fast_on)             // (FAST: 32-bit draws, native trig, and the compiler's relaxed maths)
            opts += " -DVFAST32 -cl-fast-relaxed-math -cl-mad-enable";
        if (nv_gpu_spl_n > 1)           // (several samples a work-item: gpukernel.cl's VSPL)
            opts += " -DVSPL=" + std::to_string(nv_gpu_spl_n);
        if (e == 0 && cl.BuildProgram(prg, 1, &dev, opts.c_str(), nullptr, nullptr) != 0) {
            size_t ln = 0;
            cl.GetProgramBuildInfo(prg, dev, CL_PROGRAM_BUILD_LOG, 0, nullptr, &ln);
            std::string log(ln, '\0');
            cl.GetProgramBuildInfo(prg, dev, CL_PROGRAM_BUILD_LOG, ln, &log[0], nullptr);
            err = "gpukernel.cl: " + log;
            return false;
        }
        // the layout, as this compiler sees voicedesc.h
        cl_kernel ks = cl.CreateKernel(prg, "sizes", &e);
        cl_mem b = e == 0 ? cl.CreateBuffer(ctx, CL_MEM_WRITE_ONLY, 3 * sizeof(int), nullptr, &e) : nullptr;
        int got[3] = {0, 0, 0};
        if (e == 0) {
            size_t one = 1;
            cl.SetKernelArg(ks, 0, sizeof(cl_mem), &b);
            e = cl.EnqueueNDRangeKernel(q, ks, 1, nullptr, &one, nullptr, 0, nullptr, nullptr);
            if (e == 0)
                e = cl.EnqueueReadBuffer(q, b, CL_TRUE, 0, sizeof got, got, 0, nullptr, nullptr);
        }
        if (b)
            cl.ReleaseMemObject(b);
        if (ks)
            cl.ReleaseKernel(ks);
        if (e != 0 || memcmp(got, sizes, sizeof got)) {
            char m[160];
            snprintf(m, sizeof m, "the GPU compiler lays voicedesc.h out as (%d, %d, %d), the host as (%d, %d, %d)",
                     got[0], got[1], got[2], sizes[0], sizes[1], sizes[2]);
            err = m;
            return false;
        }
        k = cl.CreateKernel(prg, "voices", &e);
        if (e != 0) {
            err = "no kernel `voices`";
            return false;
        }
        cl.SetKernelArg(k, 10, 4 * LG * LK * nv_gpu_spl_n * sizeof(float), nullptr);     // local: the work-group's sums
        kx = cl.CreateKernel(prg, "voices", &e);
        if (e == 0)
            qx = cl.CreateCommandQueue(ctx, dev, 0, &e);
        if (e != 0) {
            err = "no second `voices` (extend)";
            return false;
        }
        cl.SetKernelArg(kx, 10, 4 * LG * LK * nv_gpu_spl_n * sizeof(float), nullptr);
        kw = cl.CreateKernel(prg, "voices_win", &e);
        if (e != 0) {
            err = "no kernel `voices_win`";
            return false;
        }
        cl.SetKernelArg(kw, 9, 4 * LG * LK * nv_gpu_spl_n * sizeof(float), nullptr);
        return true;
    }

    // THE SELF-TEST (a phone's OpenCL is its maker's: Ben's brother's Adreno
    // rendered Mars as noise): synthetic voices through the GPU's two kernels
    // and through voice_sample itself on the CPU (voicedesc.h: the very
    // function the kernels compile), stage by stage -- plain sines, the noise
    // bands' 64-bit draws, many voices over many groups (the reduction), the
    // live block's kernel -- each stage's error in dB under its peak into
    // report; false where one is past -60 dB (the GPU then refused: the CPU
    // renders). NV_GPU_SELFTEST=0 skips it.
    bool selftest(std::string &report)
    {
        const bool ok = selftest_on(*this, LG, report);
        // (its tables let go: a buffer is kept by its host pointer, and the
        //  test's are gone -- a real table at a freed one's address must upload)
        for (Held &t : tab)
            if (t.m) {
                cl.ReleaseMemObject(t.m);
                t.m = nullptr;
                t.p = nullptr;
                t.n = 0;
            }
        for (Held &t : wtab)
            if (t.m) {
                cl.ReleaseMemObject(t.m);
                t.m = nullptr;
                t.p = nullptr;
                t.n = 0;
            }
        return ok;
    }

    // A WINDOW CHECKED ON THE CPU (the file render's first windows: the
    // self-test's synthetic voices passed on Ben's brother's phone while its
    // Mars still rendered as noise): res as win() left it, recomputed from the
    // same tables through voice_sample -- the function the kernel compiles --
    // group by group into the same layout. The error in dB under the window's
    // peak; the worst sample's heaviest voice described into why.
    double win_check(const void *G, const void *D, size_t dn, const void *C, const void *S, int ng, int frames,
                     int mg, long long n0, int send, const float *res, std::string &why)
    {
        const int nwg = ng / LG;
        const int32_t *gp = (const int32_t *)G;
        const vdesc *d = (const vdesc *)D;
        const long nd = (long)(dn / sizeof(vdesc));
        std::vector<float> ref((size_t)4 * nwg * frames, 0.0f);
        const float invb = 1.0f / (float)frames, invg = 1.0f / (float)mg;
        for (int g = 0; g < ng; g++) {
            const int a = gp[4 * g], b = gp[4 * g + 1], z = gp[4 * g + 2], wg = g / LG;
            for (int i = a; i < b && i < nd; i++)
                for (int k = 0; k < frames; k++) {
                    float o[4] = {0.f, 0.f, 0.f, 0.f};
                    voice_sample(d + i, (const vcell *)C, (const vsb *)S, k, (u64)(n0 + z + k), invb, mg, invg, send, o);
                    for (int c = 0; c < 4; c++)
                        ref[((size_t)c * nwg + wg) * frames + k] += o[c];
                }
        }
        double peak = 0.0, err = 0.0;
        size_t at = 0;
        for (size_t i = 0; i < ref.size(); i++) {
            peak = std::max(peak, (double)std::fabs(ref[i]));
            const double e = std::fabs((double)ref[i] - (double)res[i]);
            if (std::isnan(e) || e > err) {
                err = std::isnan(e) ? 1e30 : e;
                at = i;
            }
        }
        const double edb = peak > 0.0 ? 20.0 * log10(std::max(err, 1e-30) / peak) : -999.0;
        // (the worst sample's group: its loudest voice, what it is)
        const int k = (int)(at % frames), wg = (int)((at / frames) % nwg);
        double best = -1.0;
        int bi = -1;
        for (int g = wg * LG; g < (wg + 1) * LG && g < ng; g++)
            for (int i = gp[4 * g]; i < gp[4 * g + 1] && i < nd; i++) {
                float o[4] = {0.f, 0.f, 0.f, 0.f};
                voice_sample(d + i, (const vcell *)C, (const vsb *)S, k, (u64)(n0 + gp[4 * g + 2] + k), invb, mg, invg,
                             send, o);
                if (std::fabs(o[0]) > best) {
                    best = std::fabs(o[0]);
                    bi = i;
                }
            }
        char b[320];
        if (bi >= 0)
            snprintf(b, sizeof b, "peak %.3g, worst at sample %d of group %d: voice %d kind %d flags %d ns %d ne %d "
                                  "winst %.4f jfa %.3g xr %.3g kn %d ka %d knR %d kaR %d (of %ld voices, %d groups)",
                     peak, k, wg, bi, d[bi].kind, d[bi].flags, d[bi].ns, d[bi].ne, d[bi].winst, d[bi].jfa, d[bi].xr,
                     d[bi].kn, d[bi].ka, d[bi].knR, d[bi].kaR, nd, ng);
        else
            snprintf(b, sizeof b, "peak %.3g (of %ld voices, %d groups)", peak, nd, ng);
        why = b;
        return edb;
    }

    // FileRenderer._launch and _collect, waited for: a window's ng groups
    // (G: d0, d1, the block's offset; ng a multiple of LG) over its tables,
    // blocks of `frames` from n0; res[4][ng / LG][frames], each work-group's
    // sums as the kernel leaves them (the caller adds a block's up) -- 0 on success
    int win(const void *G, size_t gn, const void *D, size_t dn, const void *C, size_t cn, const void *S, size_t sn,
            int ng, int frames, int mg, long long n0, int send, float *res)
    {
        const void *p[4] = {G, D, C, S};
        size_t n[4] = {gn, dn, cn, sn};
        for (int i = 0; i < 4; i++)
            if (!held(wtab[i], p[i], n[i]))
                return -1;
        const int nwg = ng / LG;
        size_t need = (size_t)4 * nwg * frames;
        if (wacc_cap < need) {
            if (wacc)
                cl.ReleaseMemObject(wacc);
            wacc_cap = need > 2 * wacc_cap ? need : 2 * wacc_cap;
            cl_int e = 0;
            wacc = cl.CreateBuffer(ctx, CL_MEM_WRITE_ONLY, wacc_cap * sizeof(float), nullptr, &e);
            if (e != 0) {
                wacc = nullptr;
                wacc_cap = 0;
                return -1;
            }
        }
        cl_ulong u0 = (cl_ulong)n0;
        cl.SetKernelArg(kw, 0, sizeof(int), &frames);
        cl.SetKernelArg(kw, 1, sizeof(int), &mg);
        cl.SetKernelArg(kw, 2, sizeof(cl_ulong), &u0);
        cl.SetKernelArg(kw, 3, sizeof(int), &send);
        for (int i = 0; i < 4; i++)
            cl.SetKernelArg(kw, 4 + i, sizeof(cl_mem), &wtab[i].m);
        cl.SetKernelArg(kw, 8, sizeof(cl_mem), &wacc);
        size_t gs[2] = {lanes(frames), (size_t)ng}, ls[2] = {lane_wg(frames), (size_t)LG};
        if (cl.EnqueueNDRangeKernel(q, kw, 2, nullptr, gs, ls, 0, nullptr, nullptr) != 0)
            return -1;
        if (cl.EnqueueReadBuffer(q, wacc, CL_TRUE, 0, need * sizeof(float), res, 0, nullptr, nullptr) != 0)
            return -1;
        return 0;
    }

    bool over(int i, const void *p, size_t n)
    {
        if (!put(tab[i], p, n))
            return false;
        return cl.SetKernelArg(k, 6 + i, sizeof(cl_mem), &tab[i].m) == 0;
    }

    // a slot's buffer for a host table: grown when it is too small, the table written in
    bool held(Held &t, const void *p, size_t n)
    {
        return put(t, p, n);
    }

    bool put(Held &t, const void *p, size_t n)
    {
        const size_t want = n > 16 ? n : 16;
        if (!t.m || t.cap < want) {
            if (t.m)
                cl.ReleaseMemObject(t.m);
            cl_int e = 0;
            t.cap = want > 2 * t.cap ? want : 2 * t.cap;
            t.m = cl.CreateBuffer(ctx, CL_MEM_READ_ONLY, t.cap, nullptr, &e);
            if (e != 0) {
                t.m = nullptr;
                t.cap = 0;
                return false;
            }
        }
        t.p = p;
        t.n = n;
        // (blocking: the caller's table may change the moment this returns)
        return n == 0 || cl.EnqueueWriteBuffer(q, t.m, CL_TRUE, 0, n, p, 0, nullptr, nullptr) == 0;
    }

    // Gpu.launch: the sample pass for these tables enqueued in slot s, its
    // result read back without waiting (collect waits) -- 0 on success. The
    // kernel's arguments are set at each launch; samples() sets its own again
    int launch(int s, const void *D, size_t dn, const void *C, size_t cn, const void *S, size_t sn, int nd,
               long long n0, int frames, int send, int mg, int span)
    {
        Slot &st = slot[s];
        while (st.xbusy.load(std::memory_order_acquire))
            std::this_thread::yield();      // (an extend still reading this slot's tables: a fraction of a ms)
        st.valid = false;
        if (!held(st.tab[0], D, dn) || !held(st.tab[1], C, cn) || !held(st.tab[2], S, sn))
            return -1;
        for (int i = 0; i < 3; i++)
            cl.SetKernelArg(k, 6 + i, sizeof(cl_mem), &st.tab[i].m);
        for (Held &t : tab)
            t.p = nullptr;                  // (samples() binds its own again)
        int per = nd / 1024 + (nd % 1024 != 0);
        per = per > 2 ? per : 2;
        int groups = nd / per + (nd % per != 0);
        groups = groups > 1 ? groups : 1;
        groups = (groups / LG + (groups % LG != 0)) * LG;
        int NG = groups / LG;
        size_t need = (size_t)4 * NG * frames;
        if (st.cap < need) {
            if (st.acc)
                cl.ReleaseMemObject(st.acc);
            st.cap = need > 2 * st.cap ? need : 2 * st.cap;
            cl_int e = 0;
            st.acc = cl.CreateBuffer(ctx, CL_MEM_WRITE_ONLY, st.cap * sizeof(float), nullptr, &e);
            if (e != 0) {
                st.acc = nullptr;
                st.cap = 0;
                return -1;
            }
            st.host.resize(st.cap);
        }
        cl_ulong u0 = (cl_ulong)n0;
        cl.SetKernelArg(k, 0, sizeof(int), &nd);
        cl.SetKernelArg(k, 1, sizeof(int), &per);
        cl.SetKernelArg(k, 2, sizeof(int), &frames);
        cl.SetKernelArg(k, 3, sizeof(int), &mg);
        cl.SetKernelArg(k, 4, sizeof(cl_ulong), &u0);
        cl.SetKernelArg(k, 5, sizeof(int), &send);
        cl.SetKernelArg(k, 9, sizeof(cl_mem), &st.acc);
        const int zero = 0;
        cl.SetKernelArg(k, 11, sizeof(int), &frames);
        cl.SetKernelArg(k, 12, sizeof(int), &zero);
        (void)span;
        size_t gs[2] = {lanes(frames), (size_t)groups}, ls[2] = {lane_wg(frames), (size_t)LG};
        if (cl.EnqueueNDRangeKernel(q, k, 2, nullptr, gs, ls, 0, nullptr, nullptr) != 0)
            return -1;
        if (cl.EnqueueReadBuffer(q, st.acc, 0, 0, need * sizeof(float), st.host.data(), 0, nullptr, &st.ev) != 0)
            return -1;
        cl.Flush(q);                        // started now, not when it is waited for
        st.NG = NG;
        st.frames = frames;
        st.nd = nd;
        st.per = per;
        st.groups = groups;
        st.send = send;
        st.mg = mg;
        st.span = span;
        st.n0 = n0;
        st.valid = true;
        return 0;
    }

    // Gpu.collect: slot s's (L, R, SL, SR) into out[4 * frames], waited for,
    // summed over the work-groups as samples() sums them -- 0 on success
    int collect(int s, float *out)
    {
        Slot &st = slot[s];
        if (!st.ev)
            return -1;
        cl_int e = cl.WaitForEvents(1, &st.ev);
        cl.ReleaseEvent(st.ev);
        st.ev = nullptr;
        if (e != 0)
            return -1;
        int NG = st.NG, frames = st.frames;
        for (int c = 0; c < 4; c++)
            for (int j = 0; j < frames; j++) {
                const float *r = st.host.data() + (size_t)c * NG * frames + j;
                float v = r[0];
                for (int g = 1; g < NG; g++)
                    v += r[(size_t)g * frames];
                out[c * frames + j] = v;
            }
        return 0;
    }

    // EXTEND: frames [off, off + frames) of slot s's last block (its
    // descriptors' span permitting) into out[4 * frames], waited for -- on
    // the extend's own kernel and queue, from another thread than the
    // blocks'; the slot's launch waits while it reads. 0 on success
    int extend(int s, int off, int frames, float *out)
    {
        Slot &st = slot[s];
        st.xbusy.store(1, std::memory_order_release);
        struct Clear {
            std::atomic<int> &b;
            ~Clear() { b.store(0, std::memory_order_release); }
        } clear{st.xbusy};
        if (!st.valid || off < 0 || frames <= 0)
            return -1;
        const int NG = st.groups / LG;
        size_t need = (size_t)4 * NG * frames;
        if (xcap < need) {
            if (xacc)
                cl.ReleaseMemObject(xacc);
            xcap = need > 2 * xcap ? need : 2 * xcap;
            cl_int e = 0;
            xacc = cl.CreateBuffer(ctx, CL_MEM_WRITE_ONLY, xcap * sizeof(float), nullptr, &e);
            if (e != 0) {
                xacc = nullptr;
                xcap = 0;
                return -1;
            }
            xres.resize(xcap);
        }
        cl_ulong u0 = (cl_ulong)st.n0;
        cl.SetKernelArg(kx, 0, sizeof(int), &st.nd);
        cl.SetKernelArg(kx, 1, sizeof(int), &st.per);
        cl.SetKernelArg(kx, 2, sizeof(int), &frames);
        cl.SetKernelArg(kx, 3, sizeof(int), &st.mg);
        cl.SetKernelArg(kx, 4, sizeof(cl_ulong), &u0);
        cl.SetKernelArg(kx, 5, sizeof(int), &st.send);
        for (int i = 0; i < 3; i++)
            cl.SetKernelArg(kx, 6 + i, sizeof(cl_mem), &st.tab[i].m);
        cl.SetKernelArg(kx, 9, sizeof(cl_mem), &xacc);
        cl.SetKernelArg(kx, 11, sizeof(int), &st.frames);   // (the block: past it, run on)
        cl.SetKernelArg(kx, 12, sizeof(int), &off);
        size_t gs[2] = {lanes(frames), (size_t)st.groups}, ls[2] = {lane_wg(frames), (size_t)LG};
        if (cl.EnqueueNDRangeKernel(qx, kx, 2, nullptr, gs, ls, 0, nullptr, nullptr) != 0)
            return -1;
        if (cl.EnqueueReadBuffer(qx, xacc, CL_TRUE, 0, need * sizeof(float), xres.data(), 0, nullptr, nullptr) != 0)
            return -1;
        for (int c = 0; c < 4; c++)
            for (int j = 0; j < frames; j++) {
                const float *r = xres.data() + (size_t)c * NG * frames + j;
                float v = r[0];
                for (int g = 1; g < NG; g++)
                    v += r[(size_t)g * frames];
                out[c * frames + j] = v;
            }
        return 0;
    }

    // Gpu.samples: (L, R, SL, SR) into out[4 * frames], each the sum over the
    // work-groups' rows in order (numpy's res.sum(1): the first, then each
    // added) -- 0 on success
    int samples(const void *D, size_t dn, const void *C, size_t cn, const void *S, size_t sn, int nd,
                long long n0, int frames, int send, int mg, float *out)
    {
        if (!over(0, D, dn) || !over(1, C, cn) || !over(2, S, sn))
            return -1;
        int per = nd / 1024 + (nd % 1024 != 0);
        per = per > 2 ? per : 2;
        int groups = nd / per + (nd % per != 0);
        groups = groups > 1 ? groups : 1;
        groups = (groups / LG + (groups % LG != 0)) * LG;
        int NG = groups / LG;
        size_t need = (size_t)4 * NG * frames;
        if (acc_cap < need) {
            if (acc)
                cl.ReleaseMemObject(acc);
            acc_cap = need > 2 * acc_cap ? need : 2 * acc_cap;
            cl_int e = 0;
            acc = cl.CreateBuffer(ctx, CL_MEM_WRITE_ONLY, acc_cap * sizeof(float), nullptr, &e);
            if (e != 0) {
                acc = nullptr;
                acc_cap = 0;
                return -1;
            }
            res.resize(acc_cap);
        }
        cl_ulong u0 = (cl_ulong)n0;
        cl.SetKernelArg(k, 0, sizeof(int), &nd);
        cl.SetKernelArg(k, 1, sizeof(int), &per);
        cl.SetKernelArg(k, 2, sizeof(int), &frames);
        cl.SetKernelArg(k, 3, sizeof(int), &mg);
        cl.SetKernelArg(k, 4, sizeof(cl_ulong), &u0);
        cl.SetKernelArg(k, 5, sizeof(int), &send);
        cl.SetKernelArg(k, 9, sizeof(cl_mem), &acc);
        const int zero = 0;
        cl.SetKernelArg(k, 11, sizeof(int), &frames);   // (the span: the block itself)
        cl.SetKernelArg(k, 12, sizeof(int), &zero);
        size_t gs[2] = {lanes(frames), (size_t)groups}, ls[2] = {lane_wg(frames), (size_t)LG};
        if (cl.EnqueueNDRangeKernel(q, k, 2, nullptr, gs, ls, 0, nullptr, nullptr) != 0)
            return -1;
        if (cl.EnqueueReadBuffer(q, acc, CL_TRUE, 0, need * sizeof(float), res.data(), 0, nullptr, nullptr) != 0)
            return -1;
        for (int c = 0; c < 4; c++)
            for (int j = 0; j < frames; j++) {
                const float *r = res.data() + (size_t)c * NG * frames + j;
                float s = r[0];
                for (int g = 1; g < NG; g++)
                    s += r[(size_t)g * frames];
                out[c * frames + j] = s;
            }
        return 0;
    }
};

}  // namespace gpu
}  // namespace nv

// WHICH GPU API (macOS): Metal (native/gpu_metal.mm, gpukernel.metal), the
// default -- iOS has nothing else -- or OpenCL where TUNING_GPU_API=opencl,
// the reference it was measured against: on the M3 the two are identical
// sample for sample, and Metal identical to Python's GPU path (pyopencl).
// Every call below on the handle it made.
#ifdef __APPLE__
extern "C" {
void *nv_mtl_new(const char *dir, const int *sizes, char *err, int errlen);
int nv_mtl_samples(void *h, const void *D, long dn, const void *C, long cn, const void *S, long sn, int nd,
                   long long n0, int frames, int send, int mg, float *out);
int nv_mtl_launch(void *h, int slot, const void *D, long dn, const void *C, long cn, const void *S, long sn, int nd,
                  long long n0, int frames, int send, int mg, int span);
int nv_mtl_extend(void *h, int slot, int off, int frames, float *out);
int nv_mtl_collect(void *h, int slot, float *out);
void nv_mtl_free(void *h);
int nv_mtl_win(void *h, const void *G, long gn, const void *D, long dn, const void *C, long cn, const void *S, long sn,
               int ng, int frames, int mg, long long n0, int send, float *res);
}
#endif
namespace {
struct Handle {
    bool metal;
    void *g;
};
}

extern "C" {

// The GPU (gpukernel.cl -- or gpukernel.metal -- in DIR, voicedesc.h beside
// it) for descriptors of sizes[3] bytes (voice_sizes), or NULL and why in err
void *nv_cl_new(const char *dir, const int *sizes, char *err, int errlen)
{
#ifdef __APPLE__
    const char *api = nv_env("TUNING_GPU_API");
    if (!api || strcmp(api, "opencl")) {
        void *m = nv_mtl_new(dir, sizes, err, errlen);
        // (the same self-test as OpenCL's, through Metal's two kernels: its runs of samples a
        //  thread -- gpukernel.metal's VSPL -- and FAST maths checked against the processor
        //  before the GPU is used)
        const char *st = nv_env("NV_GPU_SELFTEST");
        if (m && (!st || strcmp(st, "0"))) {
            struct MetalTest {
                void *g;
                int samples(const void *D, size_t dn, const void *C, size_t cn, const void *S, size_t sn, int nd, long long n0,
                            int frames, int send, int mg, float *out)
                {
                    return nv_mtl_samples(g, D, (long)dn, C, (long)cn, S, (long)sn, nd, n0, frames, send, mg, out);
                }
                int win(const void *G, size_t gn, const void *D, size_t dn, const void *C, size_t cn, const void *S, size_t sn,
                        int ng, int frames, int mg, long long n0, int send, float *res)
                {
                    return nv_mtl_win(g, G, (long)gn, D, (long)dn, C, (long)cn, S, (long)sn, ng, frames, mg, n0, send, res);
                }
            } mt{m};
            std::string rep;
            const bool ok = nv::gpu::selftest_on(mt, 8, rep);      // (8: gpu_metal.mm's LG)
            fprintf(stderr, "nvlive: the GPU's self-test (Metal, %d sample(s) a thread%s): %s\n", nv_gpu_spl_n,
                    nv_gpu_fast_on ? ", FAST" : "", rep.c_str());
            if (!ok) {
                if (err && errlen > 0)
                    snprintf(err, errlen, "the GPU's self-test failed (%s)", rep.c_str());
                nv_mtl_free(m);
                return nullptr;
            }
        }
        return m ? new Handle{true, m} : nullptr;
    }
#endif
    nv::gpu::Gpu *g = new nv::gpu::Gpu();
    std::string e;
    if (!g->open(dir, sizes, e)) {
        if (err && errlen > 0)
            snprintf(err, errlen, "%s", e.c_str());
        delete g;
        return nullptr;
    }
    {
        const char *st = nv_env("NV_GPU_SELFTEST");
        if (!st || strcmp(st, "0")) {
            std::string rep;
            const bool ok = g->selftest(rep);
            fprintf(stderr, "nvlive: the GPU's self-test: %s\n", rep.c_str());
            if (!ok) {
                if (err && errlen > 0)
                    snprintf(err, errlen, "the GPU's self-test failed (%s)", rep.c_str());
                delete g;
                return nullptr;
            }
        }
    }
    return new Handle{false, g};
}

// which API the handle is on: "Metal" or "OpenCL"
const char *nv_cl_api(void *h) { return h && ((Handle *)h)->metal ? "Metal" : "OpenCL"; }

#ifdef __APPLE__
#define METAL_OR(call) if (((Handle *)h)->metal) return call
#else
#define METAL_OR(call)
#endif
#define CLG ((nv::gpu::Gpu *)((Handle *)h)->g)

int nv_cl_samples(void *h, const void *D, long dn, const void *C, long cn, const void *S, long sn, int nd,
                  long long n0, int frames, int send, int mg, float *out)
{
    METAL_OR(nv_mtl_samples(((Handle *)h)->g, D, dn, C, cn, S, sn, nd, n0, frames, send, mg, out));
    return CLG->samples(D, (size_t)dn, C, (size_t)cn, S, (size_t)sn, nd, n0, frames, send, mg, out);
}

int nv_cl_launch_span(void *h, int slot, const void *D, long dn, const void *C, long cn, const void *S, long sn, int nd,
                      long long n0, int frames, int send, int mg, int span);

int nv_cl_launch(void *h, int slot, const void *D, long dn, const void *C, long cn, const void *S, long sn, int nd,
                 long long n0, int frames, int send, int mg)
{
    return nv_cl_launch_span(h, slot, D, dn, C, cn, S, sn, nd, n0, frames, send, mg, frames);
}

// ...its descriptors set up for `span` samples from n0, the first `frames` rendered
int nv_cl_launch_span(void *h, int slot, const void *D, long dn, const void *C, long cn, const void *S, long sn, int nd,
                      long long n0, int frames, int send, int mg, int span)
{
    METAL_OR(nv_mtl_launch(((Handle *)h)->g, slot, D, dn, C, cn, S, sn, nd, n0, frames, send, mg, span));
    return CLG->launch(slot, D, (size_t)dn, C, (size_t)cn, S, (size_t)sn, nd, n0, frames, send, mg, span);
}

// frames [off, off + frames) of slot's last block (its span permitting) into
// out[4 * frames], waited for -- from another thread than the blocks' (a held
// moment's: the partials ringing on); 0 on success
int nv_cl_extend(void *h, int slot, int off, int frames, float *out)
{
    METAL_OR(nv_mtl_extend(((Handle *)h)->g, slot, off, frames, out));
    return CLG->extend(slot, off, frames, out);
}

int nv_cl_collect(void *h, int slot, float *out)
{
    METAL_OR(nv_mtl_collect(((Handle *)h)->g, slot, out));
    return CLG->collect(slot, out);
}

void nv_cl_free(void *h)
{
    if (!h)
        return;
#ifdef __APPLE__
    if (((Handle *)h)->metal)
        nv_mtl_free(((Handle *)h)->g);
    else
#endif
        delete CLG;
    delete (Handle *)h;
}

// the file render's window checked on the CPU (Gpu::win_check): its error in
// dB under the window's peak, and what the worst voice is into why (Metal: not checked, -999)
double nv_cl_win_check(void *h, const void *G, const void *D, long dn, const void *C, const void *S, int ng, int frames,
                       int mg, long long n0, int send, const float *res, char *why, int whylen)
{
#ifdef __APPLE__
    if (((Handle *)h)->metal) {
        if (why && whylen > 0)
            snprintf(why, (size_t)whylen, "Metal: not checked");
        return -999.0;
    }
#endif
    std::string w;
    const double e = CLG->win_check(G, D, (size_t)dn, C, S, ng, frames, mg, n0, send, res, w);
    if (why && whylen > 0)
        snprintf(why, whylen, "%s", w.c_str());
    return e;
}

int nv_cl_win(void *h, const void *G, long gn, const void *D, long dn, const void *C, long cn, const void *S, long sn,
              int ng, int frames, int mg, long long n0, int send, float *res)
{
    METAL_OR(nv_mtl_win(((Handle *)h)->g, G, gn, D, dn, C, cn, S, sn, ng, frames, mg, n0, send, res));
    return CLG->win(G, gn, D, dn, C, cn, S, sn, ng, frames, mg, n0, send, res);
}

}  // extern "C"
