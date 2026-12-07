"""A FLUE PIPE'S MOUTH IN CROSS-SECTION, lattice Boltzmann (D2Q9, TRT, OpenCL): the jet from the windway crossing
the mouth to the upper lip, the pipe's sound imposed as an oscillating flow through the mouth, the flow the lip
turns INTO the pipe measured -- bare, with a plate under the mouth, with a roller before it.

Layout (x across the pipe wall: inside the pipe x < XW, outside x > XW + wall; y up the pipe):
  the foot's channel (the windway, h wide, against the outer face of the languid) blows up from the bottom at the
  pipe wall's plane; the upper lip is the wall above y = cut-up; the inside is closed far away by a port whose
  velocity is the imposed acoustic flow; the outside is open (non-reflecting, sponge).
    python3 mouth_lbm.py --case bare|plate|roller [--f 196] [--uj 20] [--ua 0.5] [--periods 6] [--dx 5e-5]
Prints per period the jet's centre at the lip and the flow into the pipe (fundamental's amplitude and phase
against the imposed flow)."""
import argparse, math, sys, time
import numpy as np, pyopencl as cl

ap = argparse.ArgumentParser()
ap.add_argument("--case", default="bare"); ap.add_argument("--f", type=float, default=195.8)
ap.add_argument("--uj", type=float, default=20.0); ap.add_argument("--ua", type=float, default=0.5)
ap.add_argument("--periods", type=float, default=6.0); ap.add_argument("--dx", type=float, default=5e-5)
ap.add_argument("--h", type=float, default=0.65e-3); ap.add_argument("--W", type=float, default=8.7e-3)
ap.add_argument("--roller", default="3.0,2.0,3.0", help="diameter, gap from the wall's outer face, height of its axis above the flue, mm")
ap.add_argument("--plate", type=float, default=12.0, help="the plate under the mouth: its projection, mm")
ap.add_argument("--ulat", type=float, default=0.08); ap.add_argument("--out", default="")
ap.add_argument("--cs", type=float, default=0.14)
ap.add_argument("--nojet", action="store_true")
ap.add_argument("--off", type=float, default=0.0, help="the lip's edge outward of the flue's outer face, mm")
a = ap.parse_args()
dx = a.dx; NU = 1.5e-5
dt = a.ulat * dx / a.uj                         # lattice speed ulat <-> the jet's
nu_l = NU * dt / dx ** 2; tau = 3 * nu_l + 0.5
if tau < 0.5005:                                # too thin for stability: the viscosity raised (said)
    print("viscosity raised x%.1f for stability (tau %.4f -> 0.5005)" % (0.0005 / (tau - 0.5), tau)); tau = 0.5005
mm = lambda v: int(round(v * 1e-3 / dx))
wall = mm(1.0)                                  # the pipe wall's (lip's) thickness
NXI, NXO = mm(14.0), mm(16.0)                   # inside, outside
NX = NXI + wall + NXO; XW = NXI
below, above = mm(14.0), mm(10.0)                # under the flue (the foot's channel, the lower lip), above the lip's edge
Wc, hc = int(round(a.W / dx)), max(2, int(round(a.h / dx)))
NY = below + Wc + above
solid = np.zeros((NY, NX), np.uint8)
yy, xx = np.mgrid[0:NY, 0:NX]
lipx = XW + mm(a.off) if a.off else XW
# the upper lip: the wall above the cut-up, its inner lower corner bevelled 30 deg to an edge on the OUTER face... the
# organ's lip is bevelled on the outside, its edge at the inner face
up = (yy >= below + Wc) & (xx >= lipx) & (xx < lipx + wall) & ((yy - below - Wc) >= (xx - lipx) * 1.7)
solid[up] = 1
# below the mouth: the languid fills the pipe's inside up to the flue (the pipe's bore begins at the mouth), the
# lower lip is the wall outside the windway
lang = mm(1.5); PW0 = XW - mm(9.0)                                   # the languid's thickness; the foot's far wall
solid[(yy < below) & (xx < XW)] = 1                                  # languid, and the pipe's inside closed below it
solid[(yy < below - lang) & (xx >= PW0) & (xx < XW + hc)] = 0        # the foot: a chamber under the languid
solid[(yy < below) & (xx >= XW + hc) & (xx < XW + hc + wall)] = 1    # lower lip (the foot's front wall)
solid[(yy < below) & (xx >= XW) & (xx < XW + hc)] = 0                # the windway, through the languid's thickness
if a.case == "plate":
    solid[(yy >= below - mm(0.6)) & (yy < below) & (xx >= XW + hc) & (xx < XW + hc + mm(a.plate))] = 1
if a.case == "roller":
    D, gap, hy = [float(v) for v in a.roller.split(",")]
    cx, cy = XW + hc + mm(gap) + mm(D) / 2.0, below + mm(hy)
    solid[(xx - cx) ** 2 + (yy - cy) ** 2 <= (mm(D) / 2.0) ** 2] = 1
solid[0, :] |= ((xx[0] < PW0) | ((xx[0] >= XW + hc) & (xx[0] < XW + hc + wall))).astype(np.uint8)   # the foot's floor is its inlet; outside, open air below
# ports: the windway's inlet (bottom row, velocity up), the pipe's port (left column, velocity in x), the outside
# (right, top right, bottom right: open with a sponge), the pipe's top (top left: closed -- the bore goes on, but
# its flow is the port's)
solid[NY - 1, :XW + wall] = 1
ctx = cl.create_some_context(interactive=False); q = cl.CommandQueue(ctx)
src = r"""
#define NX %(NX)d
#define NY %(NY)d
#define CS2 %(CS2)ff
__constant int ex[9] = {0,1,0,-1,0,1,-1,-1,1};
__constant int ey[9] = {0,0,1,0,-1,1,1,-1,-1};
__constant int opp[9] = {0,3,4,1,2,7,8,5,6};
__constant float wt[9] = {4.f/9,1.f/9,1.f/9,1.f/9,1.f/9,1.f/36,1.f/36,1.f/36,1.f/36};
inline float feq(int k, float r, float ux, float uy){
    float eu = ex[k]*ux + ey[k]*uy;
    return wt[k]*r*(1.f + 3.f*eu + 4.5f*eu*eu - 1.5f*(ux*ux+uy*uy));
}
__kernel void step(__global const float *f, __global float *g, __global const uchar *solid, __global const float *sponge,
                   const float om, const float ujet, const float uport, const int xw, const int hc, const int pw0){
    int x = get_global_id(0), y = get_global_id(1);
    int i = y*NX + x;
    if (solid[i]) { for (int k=0;k<9;k++) g[k*NX*NY+i] = wt[k]; return; }
    float fi[9];
    for (int k=0;k<9;k++){
        int xs = x - ex[k], ys = y - ey[k];
        if (xs < 0 || xs >= NX || ys < 0 || ys >= NY) { fi[k] = -1.f; continue; }
        int j = ys*NX + xs;
        if (solid[j]) fi[k] = f[opp[k]*NX*NY + i];           /* half-way bounce-back */
        else fi[k] = f[k*NX*NY + j];
    }
    float r = 0, ux = 0, uy = 0; int miss = 0;
    for (int k=0;k<9;k++){ if (fi[k] < 0) { miss = 1; continue; } r += fi[k]; ux += ex[k]*fi[k]; uy += ey[k]*fi[k]; }
    if (miss){
        /* a boundary cell: equilibrium at the port's velocity (inlet, pipe port) or at rest density (outside) */
        float bx = 0, by = 0, br = 1.f;
        if (y == 0 && x >= pw0 && x < xw + hc) { by = ujet*hc/(float)(xw + hc - pw0); }   /* the foot's inlet: the windway's flow, spread over the chamber */
        else if (x == 0) { bx = uport; }
        if (y == 0 && x >= pw0 && x < xw + hc || x == 0) {
            /* a velocity port: its density its inner neighbour's */
            int j = (y == 0 ? 1 : y)*NX + (x == 0 ? 1 : x); float rn = 0;
            for (int k=0;k<9;k++) rn += f[k*NX*NY+j];
            br = rn;
        }
        else {
            /* the open air: rest pressure, the velocity its inner neighbour's (the flow passes freely) */
            int xn = x == NX-1 ? x-1 : x, yn = y == NY-1 ? y-1 : (y == 0 ? 1 : y);
            int j = yn*NX + xn; float rn = 0;
            if (!solid[j]) { for (int k=0;k<9;k++){ float v = f[k*NX*NY+j]; rn += v; bx += ex[k]*v; by += ey[k]*v; } bx /= rn; by /= rn; }
        }
        for (int k=0;k<9;k++) g[k*NX*NY+i] = feq(k, br, bx, by);
        return;
    }
    ux /= r; uy /= r;
    float sp = sponge[i];
    float fq[9]; for (int k=0;k<9;k++) fq[k] = feq(k, r, ux, uy);
    /* SMAGORINSKY: the eddies smaller than a cell as a viscosity from the local strain (the non-equilibrium stress) --
       the grid cannot hold a 20 m/s jet's shear at air's viscosity (the plain scheme broke into a checkerboard) */
    float pxx = 0, pyy = 0, pxy = 0;
    for (int k=0;k<9;k++){ float d = fi[k]-fq[k]; pxx += ex[k]*ex[k]*d; pyy += ey[k]*ey[k]*d; pxy += ex[k]*ey[k]*d; }
    float Q = sqrt(pxx*pxx + pyy*pyy + 2.f*pxy*pxy), t0 = 1.f/om;
    float te = 0.5f*(t0 + sqrt(t0*t0 + 18.f*1.41421f*CS2*Q/r));
    float o = 1.f/(te*(1.f + sp*40.f));                      /* the sponge: viscosity raised toward the open sides */
    o = 1.f/(te + sp*20.f);
    /* TRT: the odd part relaxed for magic 3/16 */
    float taup = 1.f/o, lam = 0.1875f, taum = lam/(taup-0.5f)+0.5f, om2 = 1.f/taum;
    for (int k=0;k<9;k++){
        int ko = opp[k];
        float fs = 0.5f*(fi[k]+fi[ko]), fa = 0.5f*(fi[k]-fi[ko]);
        float es = 0.5f*(fq[k]+fq[ko]), ea = 0.5f*(fq[k]-fq[ko]);
        float out = fi[k] - o*(fs-es) - om2*(fa-ea);
        if (sp > 0) out += sp*(feq(k, 1.f, ux, uy) - fq[k])*0.02f;     /* and its pressure drawn to the open air's */
        g[k*NX*NY+i] = out;
    }
}
__kernel void dens(__global const float *f, __global float *o, const int x0, const int y0, const int w){
    int x = get_global_id(0), y = get_global_id(1); int i = (y+y0)*NX + x + x0;
    float r=0; for (int k=0;k<9;k++) r += f[k*NX*NY+i];
    o[y*w+x] = r;
}
__kernel void probe(__global const float *f, __global float *o, const int y0, const int x0, const int x1){
    /* along the row y0 from x0 to x1: uy and ux per cell */
    int x = get_global_id(0) + x0; int i = y0*NX + x;
    float r=0, ux=0, uy=0;
    for (int k=0;k<9;k++){ float v = f[k*NX*NY+i]; r += v; ux += ex[k]*v; uy += ey[k]*v; }
    o[2*(x-x0)] = ux/r; o[2*(x-x0)+1] = uy/r;
}
""" % dict(NX=NX, NY=NY, CS2=a.cs ** 2)
prg = cl.Program(ctx, src).build()
sponge = np.zeros((NY, NX), np.float32)
sw = mm(4.0)
sponge = np.maximum(sponge, np.clip((xx - (NX - sw)) / sw, 0, 1) ** 2)
sponge = np.maximum(sponge, np.where(xx > XW + wall, np.clip((yy - (NY - sw)) / sw, 0, 1) ** 2, 0))
sponge = np.maximum(sponge, np.where(xx > XW + hc + wall, np.clip((sw - yy) / sw, 0, 1) ** 2, 0)).astype(np.float32)
solid[:below, 0] = 1                                                 # the port only above the languid
wt = np.array([4/9] + [1/9]*4 + [1/36]*4, np.float32)
f0 = (wt[:, None, None] * np.ones((1, NY, NX), np.float32)).astype(np.float32)
mf = cl.mem_flags
fa = cl.Buffer(ctx, mf.READ_WRITE | mf.COPY_HOST_PTR, hostbuf=f0); fb = cl.Buffer(ctx, mf.READ_WRITE | mf.COPY_HOST_PTR, hostbuf=f0)
sb = cl.Buffer(ctx, mf.READ_ONLY | mf.COPY_HOST_PTR, hostbuf=solid); spb = cl.Buffer(ctx, mf.READ_ONLY | mf.COPY_HOST_PTR, hostbuf=sponge)
# the probe: the row just under the lip's edge, from deep inside to well outside
py = below + Wc - 2; px0, px1 = XW - mm(6.0), XW + mm(8.0); npx = px1 - px0
pb = cl.Buffer(ctx, mf.READ_WRITE, 8 * npx); pout = np.zeros(2 * npx, np.float32)
# the pressure the pipe's inside stands at: a box well inside, against the open air's (rest density 1)
bx0, bx1, by0, by1 = mm(2.0), XW - mm(3.0), below + mm(3.0), NY - mm(3.0)
db = cl.Buffer(ctx, mf.READ_WRITE, 4 * (bx1 - bx0) * (by1 - by0)); dout = np.zeros((by1 - by0, bx1 - bx0), np.float32)
PSC = 1.2 * (dx / dt) ** 2 / 3.0                 # lattice density -> Pa
T = 1.0 / a.f; nper = int(round(T / dt)); nsteps = int(a.periods * nper); every = max(1, nper // 64)
ulj = 0.0 if a.nojet else a.ulat; ula = a.ua / a.uj * a.ulat
# the port's velocity for the mouth's: continuity through the bore (NY - below cells high) to the mouth (Wc)
port_scale = Wc / float(NY - below - 1)
if a.out.endswith('.geom'): np.save(a.out, solid); sys.exit(0)
print("%s: grid %d x %d, dx %.0f um, dt %.2e s, tau %.4f, %d steps/period, %d steps; jet %.1f m/s, mouth flow %.2f m/s at %.1f Hz" % (
    a.case, NX, NY, dx * 1e6, dt, tau, nper, nsteps, a.uj, a.ua, a.f), flush=True)
rec = []; dc = 0.0; rho_in = 1.0; rho_hist = []
t0 = time.time(); ramp = 0.5 * nper
for n in range(nsteps):
    up_ = ula * port_scale * math.sin(2 * math.pi * n / nper) * min(1.0, n / (2.0 * nper)) + dc
    uj_ = ulj * min(1.0, n / ramp)
    prg.step(q, (NX, NY), None, fa, fb, sb, spb, np.float32(1.0 / tau), np.float32(uj_), np.float32(up_), np.int32(XW), np.int32(hc), np.int32(PW0))
    fa, fb = fb, fa
    if n % every == 0:
        prg.probe(q, (npx,), None, fa, pb, np.int32(py), np.int32(px0), np.int32(px1)); cl.enqueue_copy(q, pout, pb)
        u = pout.reshape(-1, 2) * (a.uj / a.ulat)
        vy = u[:, 1]; xs = (np.arange(npx) + px0 - lipx + 0.5) * dx     # x from the lip's inner face (negative inside)
        m = np.clip(vy, 0, None) ** 2
        cen = float((m * xs).sum() / (m.sum() + 1e-30)); wid = float(np.sqrt((m * (xs - cen) ** 2).sum() / (m.sum() + 1e-30)))
        qin = float(np.clip(vy, 0, None)[xs < 0].sum() * dx)            # the jet's flow passing INSIDE the lip, m2/s
        qall = float(np.clip(vy, 0, None).sum() * dx)
        if not np.isfinite(cen): print("blew up at step", n); sys.exit(1)
        prg.dens(q, (bx1 - bx0, by1 - by0), None, fa, db, np.int32(bx0), np.int32(by0), np.int32(bx1 - bx0)); cl.enqueue_copy(q, dout, db)
        rho_in = float(dout.mean())
        # THE PIPE IS OPEN AT ITS FAR END: the steady flow the jet sends in passes on -- the port draws off what holds
        # the inside's MEAN pressure at the open air's (slowly: over about a period; the sound's own swing left alone)
        rho_hist.append(rho_in)
        if len(rho_hist) >= 64:           # (on the MEAN over a whole period: the sound's own swing must not move it)
            dc -= 0.02 * (float(np.mean(rho_hist[-64:])) - 1.0)
        rec.append((n * dt, cen, wid, qin, qall, float(vy.max()), (rho_in - 1.0) * PSC, dc / port_scale * a.uj / a.ulat))
    if n % (nper // 2) == 0 and n:
        q.finish()
rec = np.array(rec); q.finish()
if a.out.endswith(".png"):
    F_ = np.zeros(9 * NX * NY, np.float32); cl.enqueue_copy(q, F_, fa); F_ = F_.reshape(9, NY, NX)
    r_ = F_.sum(0); ex_ = np.array([0,1,0,-1,0,1,-1,-1,1]); ey_ = np.array([0,0,1,0,-1,1,1,-1,-1])
    ux_ = (F_ * ex_[:, None, None]).sum(0) / r_ * a.uj / a.ulat; uy_ = (F_ * ey_[:, None, None]).sum(0) / r_ * a.uj / a.ulat
    from PIL import Image
    sp_ = np.hypot(ux_, uy_); p_ = (r_ - 1) * PSC
    def col(v, lo, hi, signed):
        z = np.clip((v - lo) / (hi - lo), 0, 1)
        if signed: rgb = np.stack([np.clip(2 * z, 0, 1), 1 - np.abs(2 * z - 1), np.clip(2 - 2 * z, 0, 1)], -1)
        else: rgb = np.stack([z, np.sqrt(z), 0.3 + 0.7 * (1 - z) * (z > 0.02)], -1)
        rgb[solid > 0] = 0.0
        return (rgb[::-1] * 255).astype(np.uint8)
    both = np.concatenate([col(sp_, 0, a.uj * 1.2, False), np.zeros((NY, 8, 3), np.uint8), col(p_, -150, 150, True)], 1)
    k_ = max(1, 900 // both.shape[0]); Image.fromarray(both).resize((both.shape[1] * k_, both.shape[0] * k_), Image.NEAREST).save(a.out)
    print("picture: left speed 0..%.0f m/s, right pressure -150 (blue) .. +150 Pa (red); inside p mean by rows:" % (a.uj * 1.2),
          " ".join("%.0f" % np.nanmean(np.where(solid[y_, 1:XW] > 0, np.nan, p_[y_, 1:XW])) for y_ in range(below + 5, NY - 2, 30)))
print("%.0f s, %.0f Mcell/s" % (time.time() - t0, NX * NY * nsteps / (time.time() - t0) / 1e6))
if a.out: np.save(a.out, rec)
# the last whole periods: the fundamental of the centre and of the inside flow, against the mouth's imposed flow sin(wt)
k = rec[:, 0] >= (a.periods - 3) * T
t = rec[k, 0]; ph = np.exp(-2j * math.pi * a.f * t)
for name, col, sc, unit in (("jet centre at the lip", 1, 1e3, "mm"), ("pressure inside", 6, 1.0, "Pa")):
    v = rec[k, col]; c1 = 2 * np.mean((v - v.mean()) * ph); c2 = 2 * np.mean((v - v.mean()) * ph ** 2)
    print("%-22s mean %+8.3f  fundamental %7.3f %s at %+6.1f deg after the mouth's flow; 2nd harmonic %+5.1f dB" % (
        name, v.mean() * sc, abs(c1) * sc, unit, math.degrees(np.angle(c1 * 1j)), 20 * math.log10(abs(c2) / (abs(c1) + 1e-30) + 1e-30)))
v = rec[k, 6]; c1 = 2 * np.mean((v - v.mean()) * ph)
# against the mouth's flow u sin(wt) INTO the pipe: the part in phase with the flow is resistance (negative: the jet
# feeding the pipe), the part in phase with its rate (cos) the mouth's air mass
print("pressure inside per unit mouth flow: in phase with the flow %+8.2f Pa/(m/s) (negative = the jet drives), with its rate %+8.2f (mass: as a length %.2f mm)" % (
    -c1.imag / a.ua, c1.real / a.ua, -c1.real / a.ua / (1.2 * 2 * math.pi * a.f) * 1e3))
print("steady flow drawn through the pipe: %+.2f m/s at the mouth" % rec[k, 7].mean())
print("jet at the lip: width (rms) %.2f mm, peak speed %.1f m/s, total flow %.2f cm2/s (windway's %.2f)" % (
    rec[k, 2].mean() * 1e3, rec[k, 5].mean(), rec[k, 4].mean() * 1e4, a.uj * a.h * 1e4))
