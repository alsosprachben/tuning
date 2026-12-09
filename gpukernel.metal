// THE GPU'S SAMPLE PASS ON METAL (macOS, and iOS, which has no OpenCL):
// gpukernel.cl's two kernels, the same voice_sample (voicedesc.h, its Metal
// branch), the same work-groups -- LK samples by LG groups, each group's
// descriptors summed per sample, each threadgroup's groups summed in its
// memory, the host adding the threadgroups up. native/gpu_metal.mm compiles
// this at run time (no Xcode: the Command Line Tools have no offline Metal
// compiler), voicedesc.h's text put in place of its #include.
#include <metal_stdlib>
using namespace metal;
#include "voicedesc.h"

// the scalars, as gpukernel.cl takes them one by one
struct vargs { int nd, per, frames, mg; ulong n0; int send, span, off, pad; };     // (span, off: gpukernel.cl's)

// SAMPLES PER THREAD (VSPL, defined ahead of this text by gpu_metal.mm -- THIS DEVICE's GPU
// SAMPLES PER THREAD, gpukernel.cl's): each thread makes VSPL consecutive samples, the phasor
// turned from one to the next by a multiply (voice_sample_run) -- a sine and cosine per partial
// per VSPL samples instead of per sample, the partial's description read once for them. The
// grid's x is then the block's samples in runs of VSPL. 1: one sample a thread, as before.
#ifndef VSPL
#define VSPL 1
#endif

constant int RED = 4 * 8 * 16 * VSPL;      // (4 channels by LG by LK by VSPL: the threadgroup's sums)

kernel void voices(constant vargs& A [[buffer(0)]], device const vdesc* D [[buffer(1)]],
                   device const vcell* C [[buffer(2)]], device const vsb* SB [[buffer(3)]],
                   device float* acc [[buffer(4)]],
                   uint2 gid [[thread_position_in_grid]], uint2 lid [[thread_position_in_threadgroup]],
                   uint2 lsz [[threads_per_threadgroup]], uint2 tg [[threadgroup_position_in_grid]],
                   uint2 ntg [[threadgroups_per_grid]])
{
    threadgroup float red[RED];
    int k0 = gid.x*VSPL, g = gid.y, lk = lid.x, lg = lid.y, LK = lsz.x, LG = lsz.y;
    int i0 = g*A.per, i1 = min(A.nd, i0+A.per);
    float invb = 1.f/(float)A.span, invg = 1.f/(float)A.mg;
    float o[4*VSPL];
    for(int q=0; q<4*VSPL; q++) o[q] = 0.f;
    int cnt = min(VSPL, A.frames-k0), kk0 = k0 + A.off;
    if(cnt > 0){
#if VSPL > 1
        if(kk0+cnt <= A.span)                    // (the whole run in the block: the phasor turned along it)
            for(int i=i0; i<i1; i++)
                voice_sample_run(D+i, C, SB, kk0, cnt, A.n0+(ulong)kk0, invb, A.mg, invg, A.send, o);
        else
#endif
            for(int j=0; j<cnt; j++){
                int kk = kk0 + j;
                if(kk < A.span)
                    for(int i=i0; i<i1; i++)
                        voice_sample(D+i, C, SB, kk, A.n0+(ulong)kk, invb, A.mg, invg, A.send, o+4*j);
                else
                    for(int i=i0; i<i1; i++)
                        voice_sample_ext(D+i, C, SB, kk, A.n0+(ulong)kk, A.span, A.mg, o+4*j);   // (gpukernel.cl's)
            }
    }
    for(int j=0; j<VSPL; j++)
        for(int c=0; c<4; c++) red[((j*4+c)*LG+lg)*LK+lk] = o[4*j+c];
    threadgroup_barrier(mem_flags::mem_threadgroup);
    if(lg == 0){
        int NG = ntg.y, wg = tg.y;
        for(int j=0; j<cnt; j++)
            for(int c=0; c<4; c++){
                float s = 0.f;
                for(int q=0; q<LG; q++) s += red[((j*4+c)*LG+q)*LK+lk];
                acc[(c*NG+wg)*A.frames+k0+j] = s;
            }
    }
}

// A FILE'S WINDOW (gpukernel.cl's voices_win): many blocks in one launch
kernel void voices_win(constant vargs& A [[buffer(0)]], device const int4* G [[buffer(1)]],
                       device const vdesc* D [[buffer(2)]], device const vcell* C [[buffer(3)]],
                       device const vsb* SB [[buffer(4)]], device float* acc [[buffer(5)]],
                       uint2 gid [[thread_position_in_grid]], uint2 lid [[thread_position_in_threadgroup]],
                       uint2 lsz [[threads_per_threadgroup]], uint2 tg [[threadgroup_position_in_grid]],
                       uint2 ntg [[threadgroups_per_grid]])
{
    threadgroup float red[RED];
    int k0 = gid.x*VSPL, g = gid.y, lk = lid.x, lg = lid.y, LK = lsz.x, LG = lsz.y;
    int4 gr = G[g];
    float invb = 1.f/(float)A.frames, invg = 1.f/(float)A.mg;
    float o[4*VSPL];
    for(int q=0; q<4*VSPL; q++) o[q] = 0.f;
    int cnt = min(VSPL, A.frames-k0);
    if(cnt > 0)
        for(int i=gr.x; i<gr.y; i++)
#if VSPL == 1
            voice_sample(D+i, C, SB, k0, A.n0+(ulong)(gr.z+k0), invb, A.mg, invg, A.send, o);
#else
            voice_sample_run(D+i, C, SB, k0, cnt, A.n0+(ulong)(gr.z+k0), invb, A.mg, invg, A.send, o);
#endif
    for(int j=0; j<VSPL; j++)
        for(int c=0; c<4; c++) red[((j*4+c)*LG+lg)*LK+lk] = o[4*j+c];
    threadgroup_barrier(mem_flags::mem_threadgroup);
    if(lg == 0){
        int NG = ntg.y, wg = tg.y;
        for(int j=0; j<cnt; j++)
            for(int c=0; c<4; c++){
                float s = 0.f;
                for(int q=0; q<LG; q++) s += red[((j*4+c)*LG+q)*LK+lk];
                acc[(c*NG+wg)*A.frames+k0+j] = s;
            }
    }
}

// the descriptor sizes as this compiler lays them out, against the host's
kernel void sizes(device int* out [[buffer(0)]])
{
    out[0] = sizeof(vdesc); out[1] = sizeof(vcell); out[2] = sizeof(vsb);
}
