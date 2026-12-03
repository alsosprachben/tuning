// THE GPU'S SAMPLE PASS: synth_voice's sample loops, for one live block, as
// voice_sample (voicedesc.h) -- the same function the C reference runs.
//
// One work-item per (sample k, group of `per` descriptors): it adds up its
// group's partials at sample k. Samples are independent here because every
// phasor is evaluated directly rather than turned (voicedesc.h says why that
// holds to float precision), so the block's samples run side by side, and the
// lanes of a work-group read the same descriptors at once. Each work-group
// then sums its groups in local memory, and the host adds up the few that are
// left: a second kernel to do that was a launch dearer than the sum.
#include "voicedesc.h"

// SAMPLES PER WORK-ITEM (VSPL, the build's -DVSPL=N -- THIS DEVICE's GPU SAMPLES PER THREAD): each
// work-item makes VSPL consecutive samples, the phasor turned from one to the next by a multiply
// (voice_sample_run) -- a sine and cosine per partial per VSPL samples instead of per sample, and
// the partial's description read once for them. 1: one sample a work-item, as before.
#ifndef VSPL
#define VSPL 1
#endif

// THE BLOCK RUN ON: `frames` samples rendered from sample `off` of the block
// (span: its length) -- normally all of it (off 0, frames = span), and on a
// held moment those past it, the partials ringing on from the state they
// were set up in (voice_sample_ext; slab.cpp's extend)
__kernel void voices(const int nd, const int per, const int frames, const int mg,
                     const ulong n0, const int send,
                     __global const vdesc* D, __global const vcell* C, __global const vsb* SB,
                     __global float* acc, __local float* red, const int span, const int off)
{
    int k0 = get_global_id(0)*VSPL, g = get_global_id(1);
    int lk = get_local_id(0), lg = get_local_id(1), LK = get_local_size(0), LG = get_local_size(1);
    int i0 = g*per, i1 = min(nd, i0+per);
    float invb = 1.f/(float)span, invg = 1.f/(float)mg;
    float o[4*VSPL];
    for(int q=0; q<4*VSPL; q++) o[q] = 0.f;
    int cnt = min(VSPL, frames-k0), kk0 = k0 + off;
    if(cnt > 0){
        if(VSPL > 1 && kk0+cnt <= span)          // (the whole run in the block: the phasor turned along it)
            for(int i=i0; i<i1; i++)
                voice_sample_run(D+i, C, SB, kk0, cnt, n0+(ulong)kk0, invb, mg, invg, send, o);
        else
            for(int j=0; j<cnt; j++){
                int kk = kk0 + j;
                if(kk < span)
                    for(int i=i0; i<i1; i++)
                        voice_sample(D+i, C, SB, kk, n0+(ulong)kk, invb, mg, invg, send, o+4*j);
                else
                    for(int i=i0; i<i1; i++)
                        voice_sample_ext(D+i, C, SB, kk, n0+(ulong)kk, span, mg, o+4*j);
            }
    }
    for(int j=0; j<VSPL; j++)
        for(int c=0; c<4; c++) red[((j*4+c)*LG+lg)*LK+lk] = o[4*j+c];
    barrier(CLK_LOCAL_MEM_FENCE);
    if(lg == 0){
        int NG = get_num_groups(1), wg = get_group_id(1);
        for(int j=0; j<cnt; j++)
            for(int c=0; c<4; c++){
                float s = 0.f;
                for(int q=0; q<LG; q++) s += red[((j*4+c)*LG+q)*LK+lk];
                acc[(c*NG+wg)*frames+k0+j] = s;
            }
    }
}

// A FILE'S WINDOW: many blocks in one launch, so the launch's fixed cost is
// paid once a window rather than once a block. Group g covers descriptors
// G[g].x .. G[g].y, all of one block, which starts G[g].z samples into the
// window; a work-group's LG groups are all of one block too (the host pads
// each block's groups to a multiple of LG), so its sum belongs to that block
// and the host adds the work-groups up block by block.
__kernel void voices_win(const int frames, const int mg, const ulong n0, const int send,
                         __global const int4* G,
                         __global const vdesc* D, __global const vcell* C, __global const vsb* SB,
                         __global float* acc, __local float* red)
{
    int k0 = get_global_id(0)*VSPL, g = get_global_id(1);
    int lk = get_local_id(0), lg = get_local_id(1), LK = get_local_size(0), LG = get_local_size(1);
    int4 gr = G[g];
    float invb = 1.f/(float)frames, invg = 1.f/(float)mg;
    float o[4*VSPL];
    for(int q=0; q<4*VSPL; q++) o[q] = 0.f;
    int cnt = min(VSPL, frames-k0);
    if(cnt > 0)
        for(int i=gr.x; i<gr.y; i++)
#if VSPL == 1
            voice_sample(D+i, C, SB, k0, n0+(ulong)(gr.z+k0), invb, mg, invg, send, o);
#else
            voice_sample_run(D+i, C, SB, k0, cnt, n0+(ulong)(gr.z+k0), invb, mg, invg, send, o);
#endif
    for(int j=0; j<VSPL; j++)
        for(int c=0; c<4; c++) red[((j*4+c)*LG+lg)*LK+lk] = o[4*j+c];
    barrier(CLK_LOCAL_MEM_FENCE);
    if(lg == 0){
        int NG = get_num_groups(1), wg = get_group_id(1);
        for(int j=0; j<cnt; j++)
            for(int c=0; c<4; c++){
                float s = 0.f;
                for(int q=0; q<LG; q++) s += red[((j*4+c)*LG+q)*LK+lk];
                acc[(c*NG+wg)*frames+k0+j] = s;
            }
    }
}

// the descriptor sizes as this compiler lays them out, against the host's
__kernel void sizes(__global int* out)
{
    out[0] = sizeof(vdesc); out[1] = sizeof(vcell); out[2] = sizeof(vsb);
}
