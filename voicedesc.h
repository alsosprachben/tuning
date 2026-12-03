// THE SAMPLE PASS, ONCE, for the CPU and the GPU.
//
// synth_voice does two kinds of work. Once a partial a block: its amplitude at
// the block's edges, its chiff fade, vibrato and bends, the Moog's ladder on
// its grid, and the phasor's anchor -- the part that needs doubles. Then once
// a sample: the phasor turned, the chiff's hash, the noise band, FM, the
// moving shape, summed into the output. voice_block (synthkernel.c) runs the
// first half, through the SAME source text synth_voice runs (the voice_*.inc
// fragments), and writes what the second half needs into the descriptors
// below. voice_sample is that second half for one partial and one sample; it
// compiles as C (voice_samples, the reference) and as OpenCL C (gpukernel.cl),
// so the two cannot drift.
//
// ONE DIFFERENCE FROM synth_voice, deliberately: the phasors are not turned
// sample by sample but evaluated directly, z0 * e^{i k w}, because a GPU
// computes samples in parallel and a recurrence is a chain. k is at most a
// block, so k*w stays within a few hundred radians, where a float places it
// to ~1e-5 -- the recurrence's own rounding is of the same size. Every angle
// arrives here already reduced (the block's anchor in double, each step
// within (-pi, pi]), so nothing here needs a double: the Iris Xe has none.
#ifndef VOICEDESC_H
#define VOICEDESC_H

#if defined(__METAL_VERSION__)
// (Metal, macOS and iOS: gpukernel.metal -- every pointer its address space,
// the precise maths, not Metal's default fast approximations)
typedef ulong u64; typedef int i32; typedef long i64;
#define VGLOBAL device
#define VPRIV thread
#ifdef VFAST32
#define VCOS(x) metal::fast::cos(v_red(x))
#define VSIN(x) metal::fast::sin(v_red(x))
#else
#define VCOS metal::precise::cos
#define VSIN metal::precise::sin
#endif
#define VEXP metal::precise::exp
#define VLOG metal::precise::log
#define VFLOOR metal::floor
static inline u64 v_mulhi(u64 a, u64 b){ return metal::mulhi(a, b); }
static inline uint v_mulhi32(uint a, uint b){ return metal::mulhi(a, b); }
#define VRINT metal::rint
#elif defined(__OPENCL_VERSION__)
typedef ulong u64; typedef int i32; typedef long i64;
#define VGLOBAL __global
#define VPRIV
#ifdef VFAST32
#define VCOS(x) native_cos(v_red(x))
#define VSIN(x) native_sin(v_red(x))
#define VEXP native_exp             /* (a decay's: its argument a few units at most) */
#else
#define VCOS cos
#define VSIN sin
#define VEXP exp
#endif
#define VLOG log
#define VFLOOR floor
static inline u64 v_mulhi(u64 a, u64 b){ return mul_hi(a, b); }
static inline uint v_mulhi32(uint a, uint b){ return mul_hi(a, b); }
#define VRINT rint
#else
#include <stdint.h>
#include <math.h>
typedef uint64_t u64; typedef int32_t i32; typedef int64_t i64;
#define VGLOBAL
#define VPRIV
#define VCOS cosf
#define VSIN sinf
#define VEXP expf
#define VLOG logf
#define VFLOOR floorf
static inline u64 v_mulhi(u64 a, u64 b){ return (u64)(((unsigned __int128)a * b) >> 64); }
#endif

// GPU MATH: FAST (VFAST32 -- the Setup card's THIS DEVICE; Ben 2026-12-02: "Samsung OpenCL seems to
// emulate 64-bit precision", "adreno is much faster with native_sin() and manual range reduction").
// A phone's GPU has no 64-bit integer multiply (two or four 32-bit ones each) and its sin/cos do
// a full range reduction in software: FAST draws the noise bands' and the chiff's values from a
// 32-bit hash -- as random, not the CPU's sequence -- and turns the phasors with the native sin
// and cos after reducing the angle to (-pi, pi] here (a native sin is accurate only near 0).
// EXACT (the default, and always the C reference): bit for bit the CPU's draws, the precise trig.
#ifdef VFAST32
static inline float v_red(float a){ return a - 6.2831853f*VRINT(a*0.15915494f); }
#define V_IDX(n, hi, lo) ((u64)((uint)(n)*(uint)(hi) + v_mulhi32((uint)(n), (uint)((lo) >> 32))))
#define V_FRAC(n, lo) ((float)((uint)(n)*(uint)((lo) >> 32))*(1.0f/4294967296.0f))
#else
#define V_IDX(n, hi, lo) ((n)*(hi) + v_mulhi((n), (lo)))
#define V_FRAC(n, lo) ((float)((n)*(lo))*(1.0f/18446744073709551616.0f))
#endif

// what a partial's block carries beyond its sinusoid
#define VD_NOISE 1      // a Moog noise band (moog.NOISE)
#define VD_SHAPE 2      // a moving waveshape (MKI/MPK)
#define VD_FMO   4      // 1 -> 2 FM, unfiltered
#define VD_FMS   8      // 1 -> 2 FM as sidebands, each through the ladder
#define VD_PM    16     // OSC 2 on its pitch rows: the carrier re-anchored per cell
#define VD_LESLIE 32    // a rotor row: its level times the lobe, lg (leslie_grid)
#define VD_CONE  64     // ...a Spectra-Tone's (with VD_LESLIE): its gain complex, lg + i li (cone_grid)
#define VD_LG    5      // the lobe's grid points a block: a file's 512 over MOOG_GRID, and its end

// ONE PARTIAL'S BLOCK. kind 0: silent this block (skipped); 1: every voice but
// the Moog; 2: a Moog partial, whose cells follow in the cell table.
typedef struct {
    u64 chk_hi, chk_lo;          // the chiff's index step (chiff_step)
    u64 nk_hi, nk_lo, nseed;     // the noise band's draw step and seed
    i32 ns, ne;                  // samples [ns, ne) of the block, from its start
    i32 kind, flags, cell, kn;   // kn: the attack's knee, samples from the block's start (0: none)
    // ka: where the attack's ramp starts, samples from the block's start --
    // NEGATIVE for an attack begun in the block before (voice_block.inc's
    // second rule). The ramp ran from ns, the block's own first sample, so
    // such an attack restarted from zero at the block edge: the GPU and live
    // dipped and re-rose where the CPU file renderer (which ramps from kA)
    // did not -- found on the GS flanger's copies, whose ears' delays differ
    // and put the earlier ear's onset in the block before. kpad: alignment.
    i32 ka, knR, kaR, kpad;      // ...and the right ear's (knR, kaR): kn/ka the left's
                                 // -- each ear its own onset (voice_block.inc); kpad
                                 // a fast exponential's onset fade (xr), else 0
    float zLr, zLi, zRr, zRi;    // the carrier at ns, each ear
    float winst;                 // its step, radians a sample
    float mL0, mL1, mR0, mR1;    // kind 1: the amplitude at the block's edges
    float aL, aR, aLp, aRp;      // the partial's level (a Moog's: last block's, then this one's)
    float jfa, cc, swp;          // the chiff's level, its cycle, the send weight
    float kgL, kgR;              // kind 1: the amplitude at the knee (voice_block.inc), each ear
    float za[12];                // the carrier again at ns+128, +256, +384 (zLr zLi zRr zRi each)
    float lg[VD_LG];             // VD_LESLIE: the lobe at the block's grid points
    float li[VD_LG];             // VD_CONE: the gain's imaginary part there (lg its real)
    float xr;                    // kind 1: a fast exponential's rate a sample (0: the line);
                                 // mL0/mR0 its anchors' levels, mL1/mR1 their samples
} vdesc;

// THE CARRIER IS RE-ANCHORED EVERY V_SUB SAMPLES. A file renders in 512-sample
// blocks, and z0 e^{i k w} at k up to 511 puts the angle out to ~1600 rad,
// which a float places only to ~1e-4: -80 dB, against the -110 the live
// block's 128 reaches. So the setup computes the carrier afresh, in double,
// at each V_SUB samples of the block (za), and k never runs past V_SUB from
// an anchor. A live block of 128 uses the first anchor alone, as it did.
#define V_SUB 128

// ONE MOOG CELL (a grid interval, MOOG_GRID samples): its gains at both ends,
// and whatever turns within it
typedef struct {
    i32 s0, s1, sb, nsb;         // samples [s0, s1) from the block's start; sidebands sb..sb+nsb
    float gL0, gL1, gR0, gR1;    // the contour times the ladder, at the cell's ends
    float cRe0, cIm0, cRe1, cIm1;// VD_SHAPE: the harmonic's coefficient at the ends
    float zLr, zLi, zRr, zRi, wc;// VD_PM: the carrier at s0, and its step
    float z1r, z1i, th1, fmkI;   // VD_FMO: OSC 1 at s0, its step, k * index
    float B[16];                 // VD_FMO: OSC 1's wave (FT 14-29)
    float pad[3];
} vcell;

// ONE FM SIDEBAND in one cell: its gain at the cell's ends (as start and
// change), its phasor at s0 and its step
typedef struct { float g0r, g0i, dgr, dgi, pzr, pzi, th, pad; } vsb;

// synthkernel.c's sstep: a smoothstep, 0 under 0 and 1 over 1
static inline float v_sstep(float x){ if(x<=0.f) return 0.f; if(x>=1.f) return 1.f; return x*x*(3.f-2.f*x); }

// synthkernel.c's hash01, in integers and a float: the 53-bit value rounds to
// a float exactly as (float)hash01 does
#ifdef VFAST32
// (FAST: lowbias32, Wellons' -- 24 bits of a float's)
static inline uint v_h32(uint x){ x ^= x >> 16; x *= 0x7feb352dU; x ^= x >> 15; x *= 0x846ca68bU; x ^= x >> 16; return x; }
static inline float v_hash01(u64 x){ return (float)(v_h32((uint)x) >> 8)*(1.0f/16777216.0f); }
static inline float v_noise_phase(u64 seed, u64 ui, float uf){
    uint s=(uint)seed+(uint)ui;
    float h0=(float)(v_h32(s) >> 8)*(1.0f/16777216.0f), h1=(float)(v_h32(s+1U) >> 8)*(1.0f/16777216.0f), d=h1-h0;
    d -= VRINT(d);                      // (the short way round)
    return h0 + d*uf;
}
#else
static inline float v_hash01(u64 x){
    x += 0x9E3779B97F4A7C15UL;
    x = (x ^ (x >> 30)) * 0xBF58476D1CE4E5B9UL;
    x = (x ^ (x >> 27)) * 0x94D049BB133111EBUL;
    x ^= x >> 31;
    return (float)(x >> 11) * (1.0f / 9007199254740992.0f);
}

// A NOISE BAND'S PHASE at draw ui and fraction uf: the draw's value joined to
// the next's the short way round. Which way is short is decided EXACTLY as
// the CPU's double arithmetic decides it (voice_noise.inc: ndh = h1 - h0,
// ndh -= floor(ndh + 0.5)), from the hashes' 53-bit integers: in floats, two
// draws almost exactly half a turn apart went round the other way now and
// then, and for one draw (~27 samples at 6.6 kHz) the GPU's phase swept the
// wrong way -- samba's shakes, 1.7e-2 of the peak at one instant.
static inline float v_noise_phase(u64 seed, u64 ui, float uf){
    u64 x0=seed+ui, x1=seed+ui+1;
    x0 += 0x9E3779B97F4A7C15UL; x0 = (x0 ^ (x0 >> 30)) * 0xBF58476D1CE4E5B9UL;
    x0 = (x0 ^ (x0 >> 27)) * 0x94D049BB133111EBUL; x0 ^= x0 >> 31;
    x1 += 0x9E3779B97F4A7C15UL; x1 = (x1 ^ (x1 >> 30)) * 0xBF58476D1CE4E5B9UL;
    x1 = (x1 ^ (x1 >> 27)) * 0x94D049BB133111EBUL; x1 ^= x1 >> 31;
    i64 a=(i64)(x0 >> 11), d=(i64)(x1 >> 11) - a;
    const i64 H=(i64)1 << 52, F=(i64)1 << 53;
    if(d >= H) d -= F; else if(d < -H) d += F;
    return (float)a*(1.0f/9007199254740992.0f) + (float)d*(1.0f/9007199254740992.0f)*uf;
}
#endif

// a phasor z0 turned k steps of w: z0 e^{i k w}
#define V_TURN(r, i, z0r, z0i, k, w) { float a_=(float)(k)*(w), c_=VCOS(a_), s_=VSIN(a_); \
    r=(z0r)*c_-(z0i)*s_; i=(z0r)*s_+(z0i)*c_; }

#define V_TURN2(rL, iL, rR, iR, zLr, zLi, zRr, zRi, k, w) { float a_=(float)(k)*(w), c_=VCOS(a_), s_=VSIN(a_); \
    rL=(zLr)*c_-(zLi)*s_; iL=(zLr)*s_+(zLi)*c_; rR=(zRr)*c_-(zRi)*s_; iR=(zRr)*s_+(zRi)*c_; }

// partial d at sample k of the block (absolute sample n), added into o[0..3]:
// L, R, and the send pair when `send`
// (the phasor at sample k: both ears turn at one rate -- one sine and cosine for the two, from the
//  last anchor, V_SUB)
#define V_PHASOR(d, k, zrL, ziL, zrR, ziR) { int kk_=(k)-(d)->ns, sub_=kk_/V_SUB; \
    if(sub_==0){ V_TURN2(zrL, ziL, zrR, ziR, (d)->zLr, (d)->zLi, (d)->zRr, (d)->zRi, kk_, (d)->winst); } \
    else { const VGLOBAL float* an_=(d)->za+4*(sub_-1); V_TURN2(zrL, ziL, zrR, ziR, an_[0], an_[1], an_[2], an_[3], kk_-sub_*V_SUB, (d)->winst); } }

static inline void voice_sample_at(const VGLOBAL vdesc* d, const VGLOBAL vcell* C, const VGLOBAL vsb* SB,
                                   int k, u64 n, float invb, int mg, float invg, int send, VPRIV float* o,
                                   float zrL, float ziL, float zrR, float ziR);
static inline void voice_sample(const VGLOBAL vdesc* d, const VGLOBAL vcell* C, const VGLOBAL vsb* SB,
                                int k, u64 n, float invb, int mg, float invg, int send, VPRIV float* o)
{
    if(d->kind==0 || k<d->ns || k>=d->ne) return;
    float zrL, ziL, zrR, ziR;
    V_PHASOR(d, k, zrL, ziL, zrR, ziR);
    voice_sample_at(d, C, SB, k, n, invb, mg, invg, send, o, zrL, ziL, zrR, ziR);
}

// SEVERAL SAMPLES OF ONE PARTIAL (VSPL -- THIS DEVICE's GPU SAMPLES PER THREAD; Ben 2026-12-02, the
// Adreno audit): samples k0 .. k0+cnt-1 into o[4*j ...], the phasor turned from one to the next by
// a complex multiply (its step's sine and cosine once) instead of a sine and cosine each -- a fresh
// anchor where the partial starts, and at each V_SUB boundary, so no more than V_SUB steps of
// rounding build up (the reference's own recurrence has as many). The partial's description is
// read for the run, not for each sample.
static inline void voice_sample_run(const VGLOBAL vdesc* d, const VGLOBAL vcell* C, const VGLOBAL vsb* SB,
                                    int k0, int cnt, u64 n0, float invb, int mg, float invg, int send, VPRIV float* o)
{
    if(d->kind==0 || k0+cnt<=d->ns || k0>=d->ne) return;
    const float cw=VCOS(d->winst), sw=VSIN(d->winst);
    float zrL=0.f, ziL=0.f, zrR=0.f, ziR=0.f;
    int sub_was=-1;
    for(int j=0; j<cnt; j++){
        const int k=k0+j;
        if(k<d->ns || k>=d->ne) continue;
        const int sub=(k-d->ns)/V_SUB;
        if(sub!=sub_was){
            V_PHASOR(d, k, zrL, ziL, zrR, ziR);
            sub_was=sub;
        } else {
            const float aL=zrL*cw-ziL*sw, bL=zrL*sw+ziL*cw, aR=zrR*cw-ziR*sw, bR=zrR*sw+ziR*cw;
            zrL=aL; ziL=bL; zrR=aR; ziR=bR;
        }
        voice_sample_at(d, C, SB, k, n0+(u64)j, invb, mg, invg, send, o+4*j, zrL, ziL, zrR, ziR);
    }
}

static inline void voice_sample_at(const VGLOBAL vdesc* d, const VGLOBAL vcell* C, const VGLOBAL vsb* SB,
                                   int k, u64 n, float invb, int mg, float invg, int send, VPRIV float* o,
                                   float zrL, float ziL, float zrR, float ziR)
{
    float tb=(float)k*invb, mL, mR, sL, sR;
    if(d->kind==1){
        mL=(d->mL0+(d->mL1-d->mL0)*tb)*d->aL; mR=(d->mR0+(d->mR1-d->mR0)*tb)*d->aR;
        if(d->xr!=0.f){
            // A FAST EXPONENTIAL (synthkernel.c xdec_samples): from each
            // ear's anchor, its onset's fade (kpad samples) before it
            float kf=(float)k, fd=(float)d->kpad;
            mL = (kf<d->mL1 ? d->mL0*v_sstep((kf-(d->mL1-fd))/fd) : d->mL0*VEXP(d->xr*(kf-d->mL1)))*d->aL;
            mR = (kf<d->mR1 ? d->mR0*v_sstep((kf-(d->mR1-fd))/fd) : d->mR0*VEXP(d->xr*(kf-d->mR1)))*d->aR;
        }
        if(d->kn==d->knR && d->ka==d->kaR){
            if(k<d->kn){
                // the attack's ramp, up to its knee (voice_block.inc)
                float r=(float)(k-d->ka)/(float)(d->kn-d->ka);
                mL=d->kgL*r*d->aL; mR=d->kgR*r*d->aR;
            }
        } else {
            // EACH EAR ITS OWN ONSET: silent until its ramp, its ramp to its
            // knee, then the line
            if(k<d->kn)
                mL = (d->kn>d->ka && k>=d->ka) ? d->kgL*((float)(k-d->ka)/(float)(d->kn-d->ka))*d->aL : 0.f;
            if(k<d->knR)
                mR = (d->knR>d->kaR && k>=d->kaR) ? d->kgR*((float)(k-d->kaR)/(float)(d->knR-d->kaR))*d->aR : 0.f;
        }
        sL=zrL; sR=zrR;
        if(d->flags & VD_NOISE){
            // an ordinary noise band (voice_noise.inc), as the Moog's below
            u64 ui=V_IDX(n, d->nk_hi, d->nk_lo);
            float uf=V_FRAC(n, d->nk_lo);
            float jn=6.2831853f*v_noise_phase(d->nseed, ui, uf), cn=VCOS(jn), sn=VSIN(jn);
            sL=zrL*cn-ziL*sn; sR=zrR*cn-ziR*sn;
        }
    } else {
        int cl=k/mg; const VGLOBAL vcell* v=C+d->cell+cl;
        float t=(float)(k-cl*mg)*invg;
        mL=(v->gL0+(v->gL1-v->gL0)*t)*(d->aLp+(d->aL-d->aLp)*tb);
        mR=(v->gR0+(v->gR1-v->gR0)*t)*(d->aRp+(d->aR-d->aRp)*tb);
        int fl=d->flags;
        if(fl & VD_PM){
            V_TURN2(zrL, ziL, zrR, ziR, v->zLr, v->zLi, v->zRr, v->zRi, k-v->s0, v->wc);
        }
        sL=zrL; sR=zrR;
        if(fl & VD_NOISE){
            // the draw index floor(n * nrate / SRATE) and its fraction, exactly
            u64 ui=V_IDX(n, d->nk_hi, d->nk_lo);
            float uf=V_FRAC(n, d->nk_lo);
            float jn=6.2831853f*v_noise_phase(d->nseed, ui, uf), cn=VCOS(jn), sn=VSIN(jn);
            sL=zrL*cn-ziL*sn; sR=zrR*cn-ziR*sn;
        }
        float czL=zrL, czR=zrR, sgL=ziL, sgR=ziR;
        if(fl & VD_FMS){
            float Fr=0.f, Fi=0.f;
            for(int i=0;i<v->nsb;i++){
                const VGLOBAL vsb* q=SB+v->sb+i;
                float gr=q->g0r+q->dgr*t, gi=q->g0i+q->dgi*t, pr, pi;
                V_TURN(pr, pi, q->pzr, q->pzi, k-v->s0, q->th);
                Fr+=gr*pr-gi*pi; Fi+=gr*pi+gi*pr;
            }
            czL=zrL*Fr-ziL*Fi; sgL=zrL*Fi+ziL*Fr;
            czR=zrR*Fr-ziR*Fi; sgR=zrR*Fi+ziR*Fr;
            sL=czL; sR=czR;
        } else if(fl & VD_FMO){
            float z1r, z1i;
            V_TURN(z1r, z1i, v->z1r, v->z1i, k-v->s0, v->th1);
            float pr=z1r, pi=z1i, A=0.f;
            for(int jj=0;jj<8;jj++){
                A += v->B[2*jj]*pi + v->B[2*jj+1]*pr;
                float tr=pr*z1r-pi*z1i; pi=pr*z1i+pi*z1r; pr=tr;
            }
            float dl=v->fmkI*A, cd=VCOS(dl), sd=VSIN(dl);
            czL=zrL*cd-ziL*sd; sgL=zrL*sd+ziL*cd;
            czR=zrR*cd-ziR*sd; sgR=zrR*sd+ziR*cd;
            sL=czL; sR=czR;
        }
        if(fl & VD_SHAPE){
            float gr=v->cRe0+(v->cRe1-v->cRe0)*t, gi=v->cIm0+(v->cIm1-v->cIm0)*t;
            sL=gr*czL-gi*sgL; sR=gr*czR-gi*sgR;
        }
    }
    if(d->jfa>0.f){
        u64 idx=V_IDX(n, d->chk_hi, d->chk_lo);          // chiff_index, exactly
        float jit=6.2831853f*v_hash01(idx)*d->cc, cj=VCOS(jit), sj=VSIN(jit);
        sL+=(zrL*cj-ziL*sj)*d->jfa;
        sR+=(zrR*cj-ziR*sj)*d->jfa;
    }
    if(d->flags & VD_LESLIE){
        // the rotor's lobe, a line between its grid points (leslie_grid)
        int j=k/mg; float g=d->lg[j]+(d->lg[j+1]-d->lg[j])*((float)(k-j*mg)*invg);
        if(d->flags & VD_CONE){
            // A SPECTRA-TONE's (synthkernel.c cone_samples): the gain complex,
            // the output Re(z S) = x Sr - y Si, the chiff's jitter on both
            float gi=d->li[j]+(d->li[j+1]-d->li[j])*((float)(k-j*mg)*invg), yL=ziL, yR=ziR;
            if(d->jfa>0.f){
                u64 idx=V_IDX(n, d->chk_hi, d->chk_lo);
                float jit=6.2831853f*v_hash01(idx)*d->cc, cj=VCOS(jit), sj=VSIN(jit);
                yL+=(zrL*sj+ziL*cj)*d->jfa;
                yR+=(zrR*sj+ziR*cj)*d->jfa;
            }
            sL=sL*g-yL*gi; sR=sR*g-yR*gi;
        } else {
            mL*=g; mR*=g;
        }
    }
    o[0]+=mL*sL; o[1]+=mR*sR;
    if(send){ o[2]+=mL*sL*d->swp; o[3]+=mR*sR*d->swp; }
}

// ...AND PAST ITS BLOCK (k from the block's start, at or past blk): the
// partial ringing on from the state its block was set up in -- a held
// moment's (rubato: gpukernel's voices with an offset, slab.cpp's extend).
// Its carrier turns on from its anchor; its level goes on as the block's
// own line was going, as a decay (the end's level times end/start each
// block further: a partial's fall is exponential, and never crosses zero);
// a line that was rising is held at its end; a fast exponential runs on as
// it was. A partial whose block ended it stays silent. A Moog partial rings
// on from its LAST CELL: its pitch, waveshape and FM as they stood at the
// block's end (each phasor turned on from its anchor), its level the cell's
// end level, falling on as the block fell, held if it rose. Accurate to its
// block's first order -- what a held moment needs, not what a block does.
static inline void voice_sample_ext(const VGLOBAL vdesc* d, const VGLOBAL vcell* C, const VGLOBAL vsb* SB,
                                    int k, u64 n, int blk, int mg, VPRIV float* o)
{
    if(d->kind==2){
        if(d->ne<blk || k<d->ns) return;
        const VGLOBAL vcell* v=C+d->cell+(blk-1)/mg;         // the last cell
        const VGLOBAL vcell* v0=C+d->cell+d->ns/mg;          // ...and the first the partial sounds in
        float eL=v->gL1*d->aL, eR=v->gR1*d->aR;              // the level at the block's end
        float bL=v0->gL0*(d->aLp+(d->aL-d->aLp)*((float)v0->s0/(float)blk));
        float bR=v0->gR0*(d->aRp+(d->aR-d->aRp)*((float)v0->s0/(float)blk));
        float t=(float)(k-blk)/(float)(blk-v0->s0 > 0 ? blk-v0->s0 : blk);
        float mL=(bL>eL && eL>0.f) ? eL*VEXP(VLOG(eL/bL)*t) : eL;
        float mR=(bR>eR && eR>0.f) ? eR*VEXP(VLOG(eR/bR)*t) : eR;
        float zrL, ziL, zrR, ziR;
        int fl=d->flags;
        if(fl & VD_PM){
            V_TURN2(zrL, ziL, zrR, ziR, v->zLr, v->zLi, v->zRr, v->zRi, k-v->s0, v->wc);
        } else {
            V_TURN2(zrL, ziL, zrR, ziR, d->zLr, d->zLi, d->zRr, d->zRi, k-d->ns, d->winst);
        }
        float sL=zrL, sR=zrR;
        if(fl & VD_NOISE){
            u64 ui=V_IDX(n, d->nk_hi, d->nk_lo);
            float uf=V_FRAC(n, d->nk_lo);
            float jn=6.2831853f*v_noise_phase(d->nseed, ui, uf), cn=VCOS(jn), sn=VSIN(jn);
            sL=zrL*cn-ziL*sn; sR=zrR*cn-ziR*sn;
        }
        float czL=zrL, czR=zrR, sgL=ziL, sgR=ziR;
        if(fl & VD_FMS){
            float Fr=0.f, Fi=0.f;
            for(int i=0;i<v->nsb;i++){
                const VGLOBAL vsb* q=SB+v->sb+i;
                float gr=q->g0r+q->dgr, gi=q->g0i+q->dgi, pr, pi;     // (the gains at the cell's end)
                V_TURN(pr, pi, q->pzr, q->pzi, k-v->s0, q->th);
                Fr+=gr*pr-gi*pi; Fi+=gr*pi+gi*pr;
            }
            czL=zrL*Fr-ziL*Fi; sgL=zrL*Fi+ziL*Fr;
            czR=zrR*Fr-ziR*Fi; sgR=zrR*Fi+ziR*Fr;
            sL=czL; sR=czR;
        } else if(fl & VD_FMO){
            float z1r, z1i;
            V_TURN(z1r, z1i, v->z1r, v->z1i, k-v->s0, v->th1);
            float pr=z1r, pi=z1i, A=0.f;
            for(int jj=0;jj<8;jj++){
                A += v->B[2*jj]*pi + v->B[2*jj+1]*pr;
                float tr=pr*z1r-pi*z1i; pi=pr*z1i+pi*z1r; pr=tr;
            }
            float dl=v->fmkI*A, cd=VCOS(dl), sd=VSIN(dl);
            czL=zrL*cd-ziL*sd; sgL=zrL*sd+ziL*cd;
            czR=zrR*cd-ziR*sd; sgR=zrR*sd+ziR*cd;
            sL=czL; sR=czR;
        }
        if(fl & VD_SHAPE){
            sL=v->cRe1*czL-v->cIm1*sgL; sR=v->cRe1*czR-v->cIm1*sgR;
        }
        if(d->jfa>0.f){
            u64 idx=V_IDX(n, d->chk_hi, d->chk_lo);
            float jit=6.2831853f*v_hash01(idx)*d->cc, cj=VCOS(jit), sj=VSIN(jit);
            sL+=(zrL*cj-ziL*sj)*d->jfa;
            sR+=(zrR*cj-ziR*sj)*d->jfa;
        }
        if(fl & VD_LESLIE){ float g=d->lg[VD_LG-1]; mL*=g; mR*=g; }
        o[0]+=mL*sL; o[1]+=mR*sR;
        return;
    }
    if(d->kind!=1 || d->ne<blk || k<d->ns) return;
    float zrL, ziL, zrR, ziR;
    V_TURN2(zrL, ziL, zrR, ziR, d->zLr, d->zLi, d->zRr, d->zRi, k-d->ns, d->winst);
    float mL, mR;
    if(d->xr!=0.f){
        mL=d->mL0*VEXP(d->xr*((float)k-d->mL1))*d->aL;
        mR=d->mR0*VEXP(d->xr*((float)k-d->mR1))*d->aR;
    } else {
        float t=(float)(k-blk)/(float)blk;
        mL=(d->mL0>d->mL1 && d->mL1>0.f) ? d->mL1*VEXP(VLOG(d->mL1/d->mL0)*t) : d->mL1;
        mR=(d->mR0>d->mR1 && d->mR1>0.f) ? d->mR1*VEXP(VLOG(d->mR1/d->mR0)*t) : d->mR1;
        mL*=d->aL; mR*=d->aR;
    }
    float sL=zrL, sR=zrR;
    if(d->flags & VD_NOISE){
        u64 ui=V_IDX(n, d->nk_hi, d->nk_lo);
        float uf=V_FRAC(n, d->nk_lo);
        float jn=6.2831853f*v_noise_phase(d->nseed, ui, uf), cn=VCOS(jn), sn=VSIN(jn);
        sL=zrL*cn-ziL*sn; sR=zrR*cn-ziR*sn;
    }
    if(d->jfa>0.f){
        u64 idx=V_IDX(n, d->chk_hi, d->chk_lo);
        float jit=6.2831853f*v_hash01(idx)*d->cc, cj=VCOS(jit), sj=VSIN(jit);
        sL+=(zrL*cj-ziL*sj)*d->jfa;
        sR+=(zrR*cj-ziR*sj)*d->jfa;
    }
    if(d->flags & VD_CONE){                 // (a Spectra-Tone's gain held at the block's end)
        float g=d->lg[VD_LG-1], gi=d->li[VD_LG-1], yL=ziL, yR=ziR;
        if(d->jfa>0.f){
            u64 idx=V_IDX(n, d->chk_hi, d->chk_lo);
            float jit=6.2831853f*v_hash01(idx)*d->cc, cj=VCOS(jit), sj=VSIN(jit);
            yL+=(zrL*sj+ziL*cj)*d->jfa;
            yR+=(zrR*sj+ziR*cj)*d->jfa;
        }
        sL=sL*g-yL*gi; sR=sR*g-yR*gi;
    } else if(d->flags & VD_LESLIE){ float g=d->lg[VD_LG-1]; mL*=g; mR*=g; }    // (the lobe held at the block's end)
    o[0]+=mL*sL; o[1]+=mR*sR;
}
#endif
