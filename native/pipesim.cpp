// pipesim.cpp -- the pipe organ's physics on the device (see pipesim.h): the
// pipe as a resonator (pipe_impedance.py), the flue's jet and lip by harmonic
// balance and its speech in the frequency domain (fluepipe_sim.py), the
// beating reed in time (reedpipe_sim.py), and a stop's tables baked from them
// (organ_bake.py). Each function names the Python it follows; the numbers are
// the same, the solver is ours (a Levenberg-Marquardt on the augmented least
// squares where scipy runs MINPACK's): a converged solution is the same
// solution, which examples/pipesim_check.py holds.
#include "pipesim.h"

#include <algorithm>
#include <chrono>
#include <cmath>
#include <complex>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <map>
#include <vector>

extern "C" {
int nv_pocket_rfft(const double *x, int n, double *out);
void *nv_npy_new(unsigned long long seed);
double nv_npy_uniform(void *g);
void nv_npy_free(void *g);
}

namespace {

typedef std::complex<double> cx;
typedef std::vector<double> vd;
typedef std::vector<cx> vc;
const cx J(0.0, 1.0);
const double PI_ = 3.14159265358979323846;

// ---- pipe_impedance.py ----
const double RHO = 1.204, C = 343.2, MU = 1.813e-5, WOOD_LOSS = 1.6;
const int CONE_STEPS = 24;

struct Sec {
    double L, a, loss;
};
struct End {
    int kind;           // 0 open, 1 closed, 2 chimney
    double L, a;
};

// keefe(): (Zc, Gamma) of a cylinder of radius a at angular frequency w
inline void keefe(double w, double a, double loss, cx &zc, cx &gam)
{
    w = std::max(w, 1e-6);
    double S = PI_ * a * a;
    double rv = a * std::sqrt(RHO * w / MU);
    double iv = loss / rv;
    zc = RHO * C / S * cx(1 + 0.369 * iv, -(0.369 * iv + 1.149 * iv * iv + 0.303 * iv * iv * iv));
    gam = w / C * cx(1.045 * iv + 1.080 * iv * iv + 0.750 * iv * iv * iv, 1 + 1.045 * iv);
}

// radiation(): an unflanged open end's impedance
inline cx radiation(double w, double a)
{
    double k = w / C, ka = k * a;
    double dl = a * 0.6133 * (1 + 0.044 * ka * ka) / (1 + 0.19 * ka * ka);
    cx z(0.25 * ka * ka, k * dl);
    double zc = RHO * C / (PI_ * a * a);
    return zc * z / (1.0 + z);
}

std::vector<Sec> cylinder(double L, double a, bool wood)
{
    return {Sec{L, a, wood ? WOOD_LOSS : 1.0}};
}

std::vector<Sec> cone(double L, double a_in, double a_out, bool wood)
{
    std::vector<Sec> out;
    int n = CONE_STEPS;
    for (int k = 0; k < n; k++)
        out.push_back(Sec{L / n, a_in + (a_out - a_in) * (k + 0.5) / n, wood ? WOOD_LOSS : 1.0});
    return out;
}

// input_impedance() at one frequency
cx impedance(double f, const std::vector<Sec> &secs, const End &end)
{
    double w = 2 * PI_ * f;
    cx Z;
    if (end.kind == 0)
        Z = radiation(w, secs.back().a);
    else if (end.kind == 1)
        Z = cx(1e15, 0.0);
    else
        Z = impedance(f, cylinder(end.L, end.a, false), End{0, 0, 0});
    for (int i = (int)secs.size() - 1; i >= 0; i--) {
        cx zc, g;
        if (secs[i].loss < 0) {         // (a side hole, PI.hole: its own impedance in shunt)
            cx Zh = impedance(f, cylinder(secs[i].L, secs[i].a, false), End{0, 0, 0});
            Z = Z * Zh / (Z + Zh);
            continue;
        }
        keefe(w, secs[i].a, secs[i].loss, zc, g);
        cx ch = std::cosh(g * secs[i].L), sh = std::sinh(g * secs[i].L);
        Z = (ch * Z + zc * sh) / (sh * Z / zc + ch);
    }
    return Z;
}

// np.linspace(a, b, n)
vd linspace(double a, double b, long n)
{
    vd y(std::max(n, 0L));
    if (n <= 0)
        return y;
    if (n == 1) {
        y[0] = a;
        return y;
    }
    double step = (b - a) / (double)(n - 1);
    for (long i = 0; i < n; i++)
        y[i] = (double)i * step + a;
    y[n - 1] = b;
    return y;
}

struct Mode {
    double f, q, pk;
};

// modes(): the local maxima of |H| on the grid f, each (Hz, Q, |H| at the peak)
std::vector<Mode> modes(const vd &f, const vc &H, int nmax)
{
    size_t n = f.size();
    vd m(n);
    for (size_t i = 0; i < n; i++)
        m[i] = 20 * std::log10(std::abs(H[i]) + 1e-300);
    std::vector<Mode> out;
    for (size_t i = 1; i + 1 < n; i++) {
        if (m[i] > m[i - 1] && m[i] >= m[i + 1]) {
            double d = 0.5 * (m[i - 1] - m[i + 1]) / (m[i - 1] - 2 * m[i] + m[i + 1]);
            double fp = f[i] + d * (f[i + 1] - f[i]);
            double top = m[i] - 0.25 * (m[i - 1] - m[i + 1]) * d;
            size_t lo = i, hi = i;
            while (lo > 0 && m[lo] > top - 3.0)
                lo--;
            while (hi < n - 1 && m[hi] > top - 3.0)
                hi++;
            double bw = f[hi] - f[lo];
            out.push_back(Mode{fp, bw > 0 ? fp / bw : INFINITY, std::pow(10.0, top / 20)});
            if ((int)out.size() >= nmax)
                break;
        }
    }
    return out;
}

double median(vd v)
{
    if (v.empty())
        return NAN;
    std::sort(v.begin(), v.end());
    size_t n = v.size();
    return n % 2 ? v[n / 2] : 0.5 * (v[n / 2 - 1] + v[n / 2]);
}

// np.polyfit(x, y, 1): (slope, intercept)
void line_fit(const vd &x, const vd &y, double &slope, double &icpt)
{
    double mx = 0, my = 0;
    size_t n = x.size();
    for (size_t i = 0; i < n; i++)
        mx += x[i], my += y[i];
    mx /= n, my /= n;
    double sxy = 0, sxx = 0;
    for (size_t i = 0; i < n; i++)
        sxy += (x[i] - mx) * (y[i] - my), sxx += (x[i] - mx) * (x[i] - mx);
    slope = sxx > 0 ? sxy / sxx : 0.0;
    icpt = my - slope * mx;
}

// ---- a radix-2 FFT for the harmonic balance's one period ----
struct Fft {
    int n = 0;
    vc tw;
    std::vector<int> rev;
    explicit Fft(int n_) : n(n_), tw(n_ / 2), rev(n_)
    {
        for (int k = 0; k < n / 2; k++)
            tw[k] = std::polar(1.0, -2 * PI_ * k / n);
        int bits = 0;
        while ((1 << bits) < n)
            bits++;
        for (int i = 0; i < n; i++) {
            int r = 0;
            for (int b = 0; b < bits; b++)
                if (i & (1 << b))
                    r |= 1 << (bits - 1 - b);
            rev[i] = r;
        }
    }
    // X_k = sum x_n e^{-2 pi i k n / N}, in place
    void fwd(cx *a) const
    {
        for (int i = 0; i < n; i++)
            if (i < rev[i])
                std::swap(a[i], a[rev[i]]);
        for (int len = 2; len <= n; len <<= 1) {
            int step = n / len;
            for (int i = 0; i < n; i += len)
                for (int j = 0; j < len / 2; j++) {
                    cx u = a[i + j], v = a[i + j + len / 2] * tw[j * step];
                    a[i + j] = u + v;
                    a[i + j + len / 2] = u - v;
                }
        }
    }
    // one period of the real signal whose harmonics 1..nh are H (and a mean H0)
    void synth(const cx *H, int nh, double *x, cx *work, cx h0 = 0.0) const
    {
        std::fill(work, work + n, cx(0.0));
        for (int k = 1; k <= nh; k++)
            work[k] = std::conj(H[k - 1]);
        fwd(work);
        for (int i = 0; i < n; i++)
            x[i] = work[i].real() + h0.real();
    }
    // harmonics 1..nh of one period (np.fft.rfft(x)[1:nh+1] * 2 / N); mean into *h0
    void harm(const double *x, int nh, cx *H, cx *work, double *h0 = nullptr) const
    {
        for (int i = 0; i < n; i++)
            work[i] = x[i];
        fwd(work);
        for (int k = 1; k <= nh; k++)
            H[k - 1] = work[k] * (2.0 / n);
        if (h0)
            *h0 = work[0].real() / n;
    }
};

// ---- MINPACK's lmdif (Moré, Garbow, Hillstrom 1980), as scipy's least_squares
// method "lm" runs it: forward differences at sqrt(eps) |x|, diag = 1 (scipy's
// x_scale 1.0: mode 2), the first step bound factor 100. The same algorithm, so
// the same path from the same start: a multi-basin solve (a cold start at the
// edge of a regime) lands where Python's did. Column-major (i + j ld).
struct LmOut {
    double cost;
    int nfev;
};

static double enorm(int n, const double *x)
{
    double s = 0;
    for (int i = 0; i < n; i++)
        s += x[i] * x[i];
    return std::sqrt(s);
}

// qrfac: A = Q R with column pivoting; R's diagonal into rdiag, the column norms into acnorm
static void qrfac(int m, int n, double *a, int lda, int *ipvt, double *rdiag, double *acnorm, double *wa)
{
    const double epsmch = 2.220446049250313e-16;
    for (int j = 0; j < n; j++) {
        acnorm[j] = enorm(m, a + (size_t)j * lda);
        rdiag[j] = acnorm[j];
        wa[j] = rdiag[j];
        ipvt[j] = j;
    }
    int minmn = std::min(m, n);
    for (int j = 0; j < minmn; j++) {
        int kmax = j;
        for (int k = j; k < n; k++)
            if (rdiag[k] > rdiag[kmax])
                kmax = k;
        if (kmax != j) {
            for (int i = 0; i < m; i++)
                std::swap(a[i + (size_t)j * lda], a[i + (size_t)kmax * lda]);
            rdiag[kmax] = rdiag[j];
            wa[kmax] = wa[j];
            std::swap(ipvt[j], ipvt[kmax]);
        }
        double *aj = a + (size_t)j * lda;
        double ajnorm = enorm(m - j, aj + j);
        if (ajnorm != 0.0) {
            if (aj[j] < 0.0)
                ajnorm = -ajnorm;
            for (int i = j; i < m; i++)
                aj[i] /= ajnorm;
            aj[j] += 1.0;
            for (int k = j + 1; k < n; k++) {
                double *ak = a + (size_t)k * lda;
                double sum = 0.0;
                for (int i = j; i < m; i++)
                    sum += aj[i] * ak[i];
                double temp = sum / aj[j];
                for (int i = j; i < m; i++)
                    ak[i] -= temp * aj[i];
                if (rdiag[k] != 0.0) {
                    temp = ak[j] / rdiag[k];
                    rdiag[k] *= std::sqrt(std::max(0.0, 1.0 - temp * temp));
                    double q = rdiag[k] / wa[k];
                    if (0.05 * q * q <= epsmch) {
                        rdiag[k] = enorm(m - j - 1, ak + j + 1);
                        wa[k] = rdiag[k];
                    }
                }
            }
        }
        rdiag[j] = -ajnorm;
    }
}

// qrsolv: the least squares solution of A x = b, D x = 0 from A P = Q R
static void qrsolv(int n, double *r, int ldr, const int *ipvt, const double *diag, const double *qtb, double *x,
                   double *sdiag, double *wa)
{
    auto R = [&](int i, int j) -> double & { return r[i + (size_t)j * ldr]; };
    for (int j = 0; j < n; j++) {
        for (int i = j; i < n; i++)
            R(i, j) = R(j, i);
        x[j] = R(j, j);
        wa[j] = qtb[j];
    }
    for (int j = 0; j < n; j++) {
        int l = ipvt[j];
        if (diag[l] != 0.0) {
            for (int k = j; k < n; k++)
                sdiag[k] = 0.0;
            sdiag[j] = diag[l];
            double qtbpj = 0.0;
            for (int k = j; k < n; k++) {
                if (sdiag[k] == 0.0)
                    continue;
                double sn, cs;
                if (std::fabs(R(k, k)) < std::fabs(sdiag[k])) {
                    double cotan = R(k, k) / sdiag[k];
                    sn = 0.5 / std::sqrt(0.25 + 0.25 * cotan * cotan);
                    cs = sn * cotan;
                } else {
                    double tn = sdiag[k] / R(k, k);
                    cs = 0.5 / std::sqrt(0.25 + 0.25 * tn * tn);
                    sn = cs * tn;
                }
                R(k, k) = cs * R(k, k) + sn * sdiag[k];
                double temp = cs * wa[k] + sn * qtbpj;
                qtbpj = -sn * wa[k] + cs * qtbpj;
                wa[k] = temp;
                for (int i = k + 1; i < n; i++) {
                    temp = cs * R(i, k) + sn * sdiag[i];
                    sdiag[i] = -sn * R(i, k) + cs * sdiag[i];
                    R(i, k) = temp;
                }
            }
        }
        sdiag[j] = R(j, j);
        R(j, j) = x[j];
    }
    int nsing = n;
    for (int j = 0; j < n; j++) {
        if (sdiag[j] == 0.0 && nsing == n)
            nsing = j;
        if (nsing < n)
            wa[j] = 0.0;
    }
    for (int k = 0; k < nsing; k++) {
        int j = nsing - 1 - k;
        double sum = 0.0;
        for (int i = j + 1; i < nsing; i++)
            sum += R(i, j) * wa[i];
        wa[j] = (wa[j] - sum) / sdiag[j];
    }
    for (int j = 0; j < n; j++)
        x[ipvt[j]] = wa[j];
}

// lmpar: the Levenberg-Marquardt parameter for a step of length about delta
static void lmpar(int n, double *r, int ldr, const int *ipvt, const double *diag, const double *qtb, double delta,
                  double &par, double *x, double *sdiag, double *wa1, double *wa2)
{
    const double dwarf = 2.2250738585072014e-308;
    auto R = [&](int i, int j) -> double & { return r[i + (size_t)j * ldr]; };
    int nsing = n;
    for (int j = 0; j < n; j++) {
        wa1[j] = qtb[j];
        if (R(j, j) == 0.0 && nsing == n)
            nsing = j;
        if (nsing < n)
            wa1[j] = 0.0;
    }
    for (int k = 0; k < nsing; k++) {
        int j = nsing - 1 - k;
        wa1[j] /= R(j, j);
        double temp = wa1[j];
        for (int i = 0; i < j; i++)
            wa1[i] -= R(i, j) * temp;
    }
    for (int j = 0; j < n; j++)
        x[ipvt[j]] = wa1[j];
    int iter = 0;
    for (int j = 0; j < n; j++)
        wa2[j] = diag[j] * x[j];
    double dxnorm = enorm(n, wa2);
    double fp = dxnorm - delta;
    if (fp <= 0.1 * delta) {
        par = 0.0;
        return;
    }
    double parl = 0.0;
    if (nsing >= n) {
        for (int j = 0; j < n; j++) {
            int l = ipvt[j];
            wa1[j] = diag[l] * (wa2[l] / dxnorm);
        }
        for (int j = 0; j < n; j++) {
            double sum = 0.0;
            for (int i = 0; i < j; i++)
                sum += R(i, j) * wa1[i];
            wa1[j] = (wa1[j] - sum) / R(j, j);
        }
        double temp = enorm(n, wa1);
        parl = ((fp / delta) / temp) / temp;
    }
    for (int j = 0; j < n; j++) {
        double sum = 0.0;
        for (int i = 0; i <= j; i++)
            sum += R(i, j) * qtb[i];
        wa1[j] = sum / diag[ipvt[j]];
    }
    double gnorm = enorm(n, wa1);
    double paru = gnorm / delta;
    if (paru == 0.0)
        paru = dwarf / std::min(delta, 0.1);
    par = std::max(par, parl);
    par = std::min(par, paru);
    if (par == 0.0)
        par = gnorm / dxnorm;
    while (true) {
        iter++;
        if (par == 0.0)
            par = std::max(dwarf, 0.001 * paru);
        double temp = std::sqrt(par);
        for (int j = 0; j < n; j++)
            wa1[j] = temp * diag[j];
        qrsolv(n, r, ldr, ipvt, wa1, qtb, x, sdiag, wa2);
        for (int j = 0; j < n; j++)
            wa2[j] = diag[j] * x[j];
        dxnorm = enorm(n, wa2);
        temp = fp;
        fp = dxnorm - delta;
        if (std::fabs(fp) <= 0.1 * delta || (parl == 0.0 && fp <= temp && temp < 0.0) || iter == 10)
            break;
        for (int j = 0; j < n; j++) {
            int l = ipvt[j];
            wa1[j] = diag[l] * (wa2[l] / dxnorm);
        }
        for (int j = 0; j < n; j++) {
            wa1[j] /= sdiag[j];
            temp = wa1[j];
            for (int i = j + 1; i < n; i++)
                wa1[i] -= R(i, j) * temp;
        }
        temp = enorm(n, wa1);
        double parc = ((fp / delta) / temp) / temp;
        if (fp > 0.0)
            parl = std::max(parl, par);
        if (fp < 0.0)
            paru = std::min(paru, par);
        par = std::max(parl, par + parc);
    }
    if (iter == 0)
        par = 0.0;
}

template <class F>
LmOut lm(F &&fcn, vd &xv, int m, int maxfev, double ftol, double xtol, double gtol = 1e-8)
{
    const double epsmch = 2.220446049250313e-16, factor = 100.0;
    int n = (int)xv.size();
    double *x = xv.data();
    vd fvec(m), fjac((size_t)m * n), diag(n, 1.0), qtf(n), wa1(n), wa2(n), wa3(n), wa4(m);
    std::vector<int> ipvt(n);
    const double eps = std::sqrt(epsmch);
    fcn(x, fvec.data());
    int nfev = 1;
    double fnorm = enorm(m, fvec.data());
    double par = 0.0, delta = 0.0, xnorm = 0.0;
    int iter = 1, info = 0;
    while (true) {
        // fdjac2
        for (int j = 0; j < n; j++) {
            double temp = x[j], h = eps * std::fabs(temp);
            if (h == 0.0)
                h = eps;
            x[j] = temp + h;
            fcn(x, wa4.data());
            x[j] = temp;
            for (int i = 0; i < m; i++)
                fjac[i + (size_t)j * m] = (wa4[i] - fvec[i]) / h;
        }
        nfev += n;
        qrfac(m, n, fjac.data(), m, ipvt.data(), wa1.data(), wa2.data(), wa3.data());
        if (iter == 1) {
            for (int j = 0; j < n; j++)
                wa3[j] = diag[j] * x[j];
            xnorm = enorm(n, wa3.data());
            delta = factor * xnorm;
            if (delta == 0.0)
                delta = factor;
        }
        for (int i = 0; i < m; i++)
            wa4[i] = fvec[i];
        for (int j = 0; j < std::min(m, n); j++) {
            double fjj = fjac[j + (size_t)j * m];
            if (fjj != 0.0) {
                double sum = 0.0;
                for (int i = j; i < m; i++)
                    sum += fjac[i + (size_t)j * m] * wa4[i];
                double temp = -sum / fjj;
                for (int i = j; i < m; i++)
                    wa4[i] += fjac[i + (size_t)j * m] * temp;
            }
            fjac[j + (size_t)j * m] = wa1[j];
            qtf[j] = wa4[j];
        }
        double gnorm = 0.0;
        if (fnorm != 0.0) {
            for (int j = 0; j < n; j++) {
                int l = ipvt[j];
                if (wa2[l] != 0.0) {
                    double sum = 0.0;
                    for (int i = 0; i <= j; i++)
                        sum += fjac[i + (size_t)j * m] * (qtf[i] / fnorm);
                    gnorm = std::max(gnorm, std::fabs(sum / wa2[l]));
                }
            }
        }
        if (gnorm <= gtol)
            info = 4;
        if (info)
            break;
        double ratio = 0.0;
        do {
            lmpar(n, fjac.data(), m, ipvt.data(), diag.data(), qtf.data(), delta, par, wa1.data(), wa2.data(),
                  wa3.data(), wa4.data());
            for (int j = 0; j < n; j++) {
                wa1[j] = -wa1[j];
                wa2[j] = x[j] + wa1[j];
                wa3[j] = diag[j] * wa1[j];
            }
            double pnorm = enorm(n, wa3.data());
            if (iter == 1)
                delta = std::min(delta, pnorm);
            fcn(wa2.data(), wa4.data());
            nfev++;
            double fnorm1 = enorm(m, wa4.data());
            double actred = -1.0;
            if (0.1 * fnorm1 < fnorm)
                actred = 1.0 - (fnorm1 / fnorm) * (fnorm1 / fnorm);
            for (int j = 0; j < n; j++) {
                wa3[j] = 0.0;
                double temp = wa1[ipvt[j]];
                for (int i = 0; i <= j; i++)
                    wa3[i] += fjac[i + (size_t)j * m] * temp;
            }
            double temp1 = enorm(n, wa3.data()) / fnorm, temp2 = std::sqrt(par) * pnorm / fnorm;
            double prered = temp1 * temp1 + temp2 * temp2 / 0.5;
            double dirder = -(temp1 * temp1 + temp2 * temp2);
            ratio = prered != 0.0 ? actred / prered : 0.0;
            if (ratio <= 0.25) {
                double temp = actred >= 0.0 ? 0.5 : 0.5 * dirder / (dirder + 0.5 * actred);
                if (0.1 * fnorm1 >= fnorm || temp < 0.1)
                    temp = 0.1;
                delta = temp * std::min(delta, pnorm / 0.1);
                par = par / temp;
            } else if (par == 0.0 || ratio >= 0.75) {
                delta = pnorm / 0.5;
                par = 0.5 * par;
            }
            if (ratio >= 1e-4) {
                for (int j = 0; j < n; j++) {
                    x[j] = wa2[j];
                    wa2[j] = diag[j] * x[j];
                }
                for (int i = 0; i < m; i++)
                    fvec[i] = wa4[i];
                xnorm = enorm(n, wa2.data());
                fnorm = fnorm1;
                iter++;
            }
            if (std::fabs(actred) <= ftol && prered <= ftol && 0.5 * ratio <= 1.0)
                info = 1;
            if (delta <= xtol * xnorm)
                info = info == 1 ? 3 : 2;
            if (info)
                break;
            if (nfev >= maxfev)
                info = 5;
            if (std::fabs(actred) <= epsmch && prered <= epsmch && 0.5 * ratio <= 1.0)
                info = 6;
            if (delta <= epsmch * xnorm)
                info = 7;
            if (gnorm <= epsmch)
                info = 8;
            if (info)
                break;
        } while (ratio < 1e-4);
        if (info)
            break;
    }
    return LmOut{0.5 * fnorm * fnorm, nfev};
}

// ---- jetwave.py: THE FLUE JET'S WAVE from its profile and its viscosity ----
#include "jettable.h"
namespace jw {
const double NU = 1.5e-5, WINDWAY_LEN = 3.0, SHEAR_K = 7.0, TURB_RE0 = 1500.0, TURB_RE1 = 4000.0;
const double TRANS_N = 6.0, BREAK_AT = 1.0, TURB_SPREAD = 0.25, WAVE_SLOW = 1.0;
// (the pipe being solved's: geometry() sets them, as fluepipe_sim.geometry does jetwave's)
thread_local double NICKS = 0.0, SLOW = 1.0;

// np.interp: clamped at the ends
double interp(double x, const double *xs, const double *ys, int n)
{
    if (x <= xs[0])
        return ys[0];
    if (x >= xs[n - 1])
        return ys[n - 1];
    int lo = 0, hi = n - 1;
    while (hi - lo > 1) {
        int mid = (lo + hi) / 2;
        (xs[mid] <= x ? lo : hi) = mid;
    }
    return ys[lo] + (ys[lo + 1] - ys[lo]) * (x - xs[lo]) / (xs[lo + 1] - xs[lo]);
}

cx slab(double Om)
{
    cx K = std::pow(Om, 2 / 3.0) * std::exp(J * (PI_ / 3));
    for (int i = 0; i < 40; i++) {
        cx t = std::tanh(K);
        cx f = (Om - K) * (Om - K) * t + Om * Om;
        K = K - f / (-2.0 * (Om - K) * t + (Om - K) * (Om - K) * (1.0 - t * t));
    }
    return K;
}

// _row(): (Kr, Ki) of profile i at Om
void row(int i, double Om, double &Kr, double &Ki)
{
    const double (*t)[3] = JW_T + JW_AT[i];
    int n = JW_N[i], a = 0;
    const double lo = JW_R[i] <= 0.1 ? 0.012 : t[0][0];
    while (a < n && t[a][0] < lo)
        a++;
    t += a, n -= a;
    if (Om < t[0][0]) {
        cx ks = slab(std::max(Om, 1e-9)), k0 = slab(t[0][0]);
        Kr = ks.real() * t[0][1] / k0.real();
        Ki = ks.imag() * t[0][2] / k0.imag();
        return;
    }
    if (Om > t[n - 1][0]) {
        Kr = Om * t[n - 1][1] / t[n - 1][0];
        Ki = 0.0;
        return;
    }
    int l = 0, h = n - 1;
    while (h - l > 1) {
        int mid = (l + h) / 2;
        (t[mid][0] <= Om ? l : h) = mid;
    }
    const double u = h > l ? (Om - t[l][0]) / (t[l + 1][0] - t[l][0]) : 0.0;
    Kr = t[l][1] + (t[l + 1][1] - t[l][1]) * u;
    Ki = t[l][2] + (t[l + 1][2] - t[l][2]) * u;
}

// K_of(): the wave's K = k lJ for the profile r at Om, between the table's profiles by log r
void K_of(double r, double Om, double &Kr, double &Ki)
{
    const int n = JW_NR;
    const double cap = JW_R[n - 2] * 2;
    r = std::min(std::max(r, JW_R[0]), cap);
    const double lg = std::log(r);
    int j = 0;                                  // np.searchsorted(lr, lg) - 1, clipped
    while (j < n && std::log(std::min(JW_R[j], cap)) < lg)
        j++;
    j = std::min(std::max(j - 1, 0), n - 2);
    const double l0 = std::log(std::min(JW_R[j], cap)), l1 = std::log(std::min(JW_R[j + 1], cap));
    double a = l1 > l0 ? (lg - l0) / (l1 - l0) : 0.0;
    a = std::min(std::max(a, 0.0), 1.0);
    double r0, i0, r1, i1;
    row(j, Om, r0, i0);
    row(j + 1, Om, r1, i1);
    Kr = (1 - a) * r0 + a * r1;
    Ki = (1 - a) * i0 + a * i1;
}

// _F(): lJ / l of the family's profile, on jetwave's grid (_FR, _FV)
struct FTab {
    double r[80], v[80];
    FTab()
    {
        for (int k = 0; k < 80; k++) {
            r[k] = 0.02 * std::pow(50 / 0.02, k / 79.0);
            const double top = 1 + 14 * r[k], th = 2 * std::tanh(1 / r[k]);
            double acc = 0, prev = 0;
            for (int i = 0; i < 4000; i++) {
                const double y = top * i / 3999.0;
                const double U = (std::tanh((y + 1) / r[k]) - std::tanh((y - 1) / r[k])) / th;
                if (i)
                    acc += 0.5 * (U * U + prev) * (top / 3999.0);
                prev = U * U;
            }
            v[k] = acc;
        }
    }
};
const FTab &ftab()
{
    static const FTab t;
    return t;
}

struct State {
    double V, l, d, lJ, r;
};
// state(): the jet x metres from the flue; xb < 0: the sheet whole
State state(double x, double h, double V0, double xb = -1.0)
{
    const FTab &F = ftab();
    const double l = 0.5 * h, re = V0 * h / NU;
    double turb = std::min(std::max((re - TURB_RE0) / (TURB_RE1 - TURB_RE0), 0.0), 1.0);
    turb = std::max(turb, NICKS);
    const double d0 = 1.5 * std::sqrt(NU * WINDWAY_LEN * h / V0);
    double xt = turb * x;
    if (xb >= 0)
        xt = std::max(xt, x - xb);
    const double d = std::sqrt(d0 * d0 + SHEAR_K * NU * x / V0) + TURB_SPREAD * xt;
    const double f0 = interp(d0 / l, F.r, F.v, 80), f = interp(d / l, F.r, F.v, 80);
    const double V = V0 * std::min(1.0, std::sqrt(f0 / f));
    return State{V, l, d, l * f0 * (V0 / V) * (V0 / V), d / l};
}

const int NSTEP = 24;
struct Grow {
    double gs[NSTEP], ds[NSTEP];
};
typedef std::vector<double> Key;
template <class V> V *memo_get(std::map<Key, V> &m, const Key &k)
{
    auto it = m.find(k);
    return it == m.end() ? nullptr : &it->second;
}

// _growth(): the fundamental's growth exponent and the shear thickness along the unbroken sheet
const Grow &growth(double w1, double h, double V0, double W)
{
    thread_local std::map<Key, Grow> memo;
    Key key{std::round(w1 * 1e6) / 1e6, h, V0, W, NICKS};
    if (Grow *g = memo_get(memo, key))
        return *g;
    if (memo.size() > 4000)
        memo.clear();
    Grow g;
    double gro = 0;
    for (int i = 0; i < NSTEP; i++) {
        State st = state((i + 0.5) * W / NSTEP, h, V0);
        double Kr, Ki;
        K_of(st.r, w1 * st.lJ / st.V, Kr, Ki);
        gro += Ki / st.lJ * W / NSTEP;
        g.gs[i] = gro;
        g.ds[i] = st.d;
    }
    return memo[key] = g;
}

// breakdown(): where the sheet breaks up, the mouth's acoustic displacement xi
double breakdown(double w1, double h, double V0, double W, double xi, double gain)
{
    const Grow &g = growth(w1, h, V0, W);
    double x0 = 0, a0 = 0;
    for (int i = 0; i < NSTEP; i++) {
        const double x = (i + 0.5) * W / NSTEP;
        const double a = gain * xi * (std::cosh(std::min(g.gs[i], 30.0)) - 1.0) / (BREAK_AT * g.ds[i]);
        if (a >= 1.0)
            return x0 + (x - x0) * (1.0 - a0) / (a - a0);
        x0 = x, a0 = a;
    }
    return W;
}

// natural_break(): where the sheet breaks up of itself (the e^N rule)
double natural_break(double h, double V0, double W)
{
    thread_local std::map<Key, double> memo;
    Key key{h, V0, W, NICKS};
    if (double *r = memo_get(memo, key))
        return *r;
    double w[48], gro[48] = {0};
    const double a = 0.25 * V0 / W, b = 4.0 * V0 / h;
    for (int k = 0; k < 48; k++)
        w[k] = 2 * PI_ * a * std::pow(b / a, k / 47.0);
    double x0 = 0, a0 = 0, out = W;
    for (int i = 0; i < NSTEP; i++) {
        const double x = (i + 0.5) * W / NSTEP;
        State st = state(x, h, V0);
        double mx = -INFINITY;
        for (int k = 0; k < 48; k++) {
            double Kr, Ki;
            K_of(st.r, w[k] * st.lJ / st.V, Kr, Ki);
            gro[k] += Ki / st.lJ * W / NSTEP;
            mx = std::max(mx, gro[k]);
        }
        const double av = mx / TRANS_N;
        if (av >= 1.0) {
            out = x0 + (x - x0) * (1.0 - a0) / (av - a0);
            break;
        }
        x0 = x, a0 = av;
    }
    if (memo.size() > 4000)
        memo.clear();
    return memo[key] = out;
}

// march(): each angular frequency's growth exponent and phase from the flue to the lip, the jet there
State march(const double *w, int n, double h, double V0, double W, double xb, double *gro, double *ph)
{
    std::fill(gro, gro + n, 0.0);
    std::fill(ph, ph + n, 0.0);
    for (int i = 0; i < NSTEP; i++) {
        State st = state((i + 0.5) * W / NSTEP, h, V0, xb);
        for (int k = 0; k < n; k++) {
            double Kr, Ki;
            K_of(st.r, w[k] * st.lJ / st.V, Kr, Ki);
            gro[k] += Ki / st.lJ * W / NSTEP;
            ph[k] += Kr / st.lJ * W / NSTEP;
        }
    }
    for (int k = 0; k < n; k++)
        ph[k] *= WAVE_SLOW * SLOW;
    return state(W, h, V0, xb);
}
} // namespace jw

// ---- fluepipe_sim.py ----
const double JET_CP = 0.40, JET_MU = 0.40, JET_SPREAD = 0.05, JET_EXP_MAX = 5.0, ETA_SAT = 3.0, ALPHA_VC = 0.6;
const double FOOT_RISE_S = 0.012, PALLET_GENTLE_S = 0.015, PALLET_SHARP_S = 0.004, LIP_THICK_M = 0.0005;
const double MAX_HZ = 16000.0, JET_PHASE_MAX = 1.9, VOICE_REF_HZ = 261.63, MIN_Q = 4.0;
const double ONSET_STEPS_PER_PERIOD = 1000, SETTLED_WOBBLE = 0.02;      // (fluepipe_sim's, organ_bake's)
const int SR = 96000;
const double PRESSURES[5] = {0.75, 0.875, 1.0, 1.125, 1.25};

struct Geo {
    double a, B, W, h, p;
    NvFlueStop s;
    bool harm;          // a harmonic pipe at this pitch (fluepipe_sim's g["harm"])
    int end;            // the pipe's end HERE (a chimney flute's basses plain stopped: chimney_from)
    double lipt;        // the upper lip's thickness, m
};
// fluepipe_sim's VENT_*: a harmonic pipe's vent, at 4/9 of the body, ~1/10 its diameter
const double VENT_AT = 4.0 / 9.0, VENT_DIAMETER = 0.10, VENT_WALL_M = 0.001;

double sat_of(const NvFlueStop &s)
{
    return s.sat < 0 ? ETA_SAT : s.sat;
}

// ---- THE CARRIED JET (fluepipe_sim JET_MODEL "carried") ----
const double JET_WAVE_SAT = 1.0, JET_FLOW_G = 1.5, LIP_IN_JET = 0.9, LIP_SHARE = 0.8, JET_WAVE_G = 1.0;
const double WINDWAY_MIN_M = 0.00025, VOICE_ISING_MAX = 1.6, NICKED_ISING = 2.4;
const double BRIDGE_SLOW = 2.0, BRIDGE_ISING = 5.0, TAPER_ISING = 2.0, CUT_PHASE_MAX = 3.0, BRIDGE_ROLL = 0.0;
// (JET_ROLL: steady()'s continuation in the roll moves it, on its thread)
thread_local double t_jet_roll = 0.5;
thread_local bool t_rolling = false;

// float("%.3g" % x)
double r3(double x)
{
    char b[40];
    snprintf(b, sizeof b, "%.3g", x);
    return strtod(b, nullptr);
}

double ising_limit(const NvFlueStop &s)
{
    double it = VOICE_ISING_MAX + (NICKED_ISING - VOICE_ISING_MAX) * s.nicks;
    if (s.bridge != 0)
        it = std::max(it, BRIDGE_ISING);
    else if (s.end == NV_PS_CONICAL)
        it = std::max(it, TAPER_ISING);
    return it;
}

double bridge_slow(const NvFlueStop &s)
{
    return s.bridge == 0 ? 1.0 : s.bridge < 0 ? BRIDGE_SLOW : s.bridge;
}

// _cut_phase(): the fundamental's wave's phase at the lip, the pipe at rest
double cut_phase(double h, double p, double W, double f0)
{
    const double u3 = r3(std::sqrt(2 * p / RHO));
    const double xb = jw::natural_break(h, u3, W);
    const double w = 2 * PI_ * f0;
    double gro, ph;
    jw::march(&w, 1, h, u3, W, xb, &gro, &ph);
    return ph;
}

thread_local std::map<jw::Key, double> t_cutcap;

// _late_wind(): the foot's pressure, at most p, at which the wave reaches the lip `late` rad after the flue
double late_wind(double h, double p, double W, double f0, double late)
{
    jw::Key key{-1.0, h, p, W, f0, late, jw::NICKS, jw::SLOW};
    if (double *r = jw::memo_get(t_cutcap, key))
        return *r;
    double r = p;
    if (cut_phase(h, p, W, f0) < late) {
        double lo = 0.02 * p, hi = p;
        for (int i = 0; i < 40; i++) {
            const double mid = 0.5 * (lo + hi);
            (cut_phase(h, mid, W, f0) < late ? hi : lo) = mid;
        }
        r = hi;
    }
    return t_cutcap[key] = r;
}

// _cut_cap(): the highest cut-up, at most W, whose jet brings the wave to the lip within cap
double cut_cap(double h, double p, double W, double f0, double cap)
{
    jw::Key key{h, p, W, f0, cap, jw::NICKS, jw::SLOW};
    if (double *r = jw::memo_get(t_cutcap, key))
        return *r;
    if (t_cutcap.size() > 4000)
        t_cutcap.clear();
    double r = W;
    if (cut_phase(h, p, W, f0) > cap) {
        double lo = 0.05 * W, hi = W;
        for (int i = 0; i < 40; i++) {
            const double mid = 0.5 * (lo + hi);
            (cut_phase(h, p, mid, f0) > cap ? hi : lo) = mid;
        }
        r = lo;
    }
    return t_cutcap[key] = r;
}

struct March {
    vd gro, ph;
    double dlip;
};
// jet_march(): jetwave.march's (growth, phase, shear thickness at the lip), remembered; xb < 0: the sheet whole
const March &jet_march(const double *mw, int n, double h, double uj, double W, double xb)
{
    thread_local std::map<jw::Key, March> memo;
    const double u3 = r3(uj);
    jw::Key key{(double)n, std::round(mw[0] * 1e6) / 1e6, h, u3, W, xb, jw::NICKS, jw::SLOW};
    if (March *r = jw::memo_get(memo, key))
        return *r;
    if (memo.size() > 4000)
        memo.clear();
    March m;
    m.gro.resize(n), m.ph.resize(n);
    m.dlip = jw::march(mw, n, h, u3, W, xb, m.gro.data(), m.ph.data()).d;
    return memo[key] = m;
}

// jet_break(): where the sheet breaks up, the mouth's acoustic velocity's fundamental v1
double jet_break(cx v1, double w, double h, double uj, double W)
{
    const double u3 = r3(uj);
    return std::min(jw::breakdown(w, h, u3, W, std::abs(v1) / w, JET_WAVE_G), jw::natural_break(h, u3, W));
}

// lip_edge_flow(), added into q x wt: the profile the march leaves at the lip, switched by the lip's edge
void lip_edge_flow(const double *eta, int n, double shift, double y0, double B, double uj, double h, double W,
                   double xb, double roll, double wt, double *q)
{
    jw::State st = jw::state(W, h, r3(uj), xb);
    double V = st.V, l = st.l, d = st.d;
    const double lip = LIP_IN_JET * LIP_SHARE * (y0 / h) * (l + d);
    roll *= t_jet_roll;
    if (roll != 0 && n > 1) {
        // the jet rolled up by its own swing: its shear layers wider by the swing's amplitude, its momentum kept
        double mu = 0, var = 0;
        for (int i = 0; i < n; i++)
            mu += eta[i];
        mu /= n;
        for (int i = 0; i < n; i++)
            var += (eta[i] - mu) * (eta[i] - mu);
        const double sd = std::sqrt(var / n);
        const double d2 = std::sqrt(d * d + (roll * std::sqrt(2.0) * sd) * (roll * std::sqrt(2.0) * sd));
        V = V * std::sqrt((l + d) / (l + d2));
        d = d2;
    }
    const double t = std::tanh(l / d);
    auto lc = [](double a) {
        a = std::fabs(a);
        return a + std::log1p(std::exp(-2 * a));
    };
    for (int i = 0; i < n; i++) {
        const double x = eta[i] + shift - lip;
        q[i] += wt * JET_FLOW_G * B * V * (d / (2 * t) * (lc((x + l) / d) - lc((x - l) / d)) + l / t);
    }
}

// lip_flow(): a thick lip's face divides the sheet across it (three Gauss points); a thin one is an edge
void lip_flow(const double *eta, int n, double y0, double B, double uj, double h, double W, double xb,
              double roll, double lipt, double *q)
{
    std::fill(q, q + n, 0.0);
    if (lipt < 1e-3) {
        lip_edge_flow(eta, n, 0.0, y0, B, uj, h, W, xb, roll, 1.0, q);
        return;
    }
    const double gx[3] = {-0.7745966692, 0.0, 0.7745966692}, gw[3] = {5 / 18.0, 8 / 18.0, 5 / 18.0};
    for (int k = 0; k < 3; k++)
        lip_edge_flow(eta, n, gx[k] * lipt / 2, y0, B, uj, h, W, xb, roll, gw[k], q);
}

// jet_eta(): the jet's deflection at the lip, harmonic by harmonic, from the flue's acoustic velocity's
// harmonics -- carried by the mouth's own air, its instability's wave grown on top and held by the longer ones
void jet_eta(const cx *vh, int nh, double w, double h, double uj, double W, double xb, cx *eh)
{
    vd mw(nh);
    for (int k = 0; k < nh; k++)
        mw[k] = (k + 1) * w;
    const March &mr = jet_march(mw.data(), nh, h, uj, W, xb);
    const double c = JET_WAVE_SAT * mr.dlip;
    double cum = 0;
    for (int k = 0; k < nh; k++) {
        const cx xi = vh[k] / (J * mw[k]);
        const cx e = std::exp(-J * mr.ph[k]);
        const cx wave = JET_WAVE_G * xi * (std::cosh(std::min(mr.gro[k], 30.0)) - 1.0) * e;
        cum += std::norm(wave);
        const double a = 2 * std::sqrt(cum) + 1e-30;
        eh[k] = xi * (1.0 - e) - wave * (c * std::tanh(a / c) / a);
    }
}

double roll_of(const NvFlueStop &s)
{
    return s.roll_own ? s.roll : (s.bridge != 0 ? BRIDGE_ROLL : 1.0);
}

Geo geometry(const NvFlueStop &s, double f0, bool voice_lower, bool toe)
{
    if (s.jet) {
        jw::NICKS = s.nicks;            // (the pipe being solved: its jet's state is jetwave's)
        jw::SLOW = bridge_slow(s);
    }
    double semis = 12 * std::log2(f0 / 65.406);
    double d;
    if (s.n_line >= 2) {
        // a STRAIGHT-LINE scale (Dom Bédos' diapason): the diameter linear in the pipe's length between the
        // pipes he gives, largest first, the line carried on past them
        int i = s.n_line - 2;
        for (int j = 0; j < s.n_line - 1; j++)
            if (f0 <= s.line_hz[j + 1]) {
                i = j;
                break;
            }
        const double da = s.line_d[i], fa = s.line_hz[i], db = s.line_d[i + 1], fb = s.line_hz[i + 1];
        d = db + (da - db) * (1.0 / f0 - 1.0 / fb) / (1.0 / fa - 1.0 / fb);
        d = std::max(d, s.d_min > 0 ? s.d_min : 0.6 * s.line_d[s.n_line - 1]);
    } else {
        d = s.d_c * std::pow(0.5, semis / s.halve);
    }
    double a = d / 2, B = s.mouth * PI_ * d, W = s.cutup * B, h = s.flue * d;
    if (s.n_ww > 0) {
        // the pipe maker's windway, the widest the voicer starts from
        double hm = s.ww_m[s.n_ww - 1];
        for (int k = 0; k < s.n_ww; k++)
            if (f0 <= s.ww_hz[k]) {
                hm = s.ww_m[k];
                break;
            }
        h = std::min(h, hm);
    }
    const int end = s.end == NV_PS_CHIMNEY && f0 < s.chimney_from ? NV_PS_STOPPED : s.end;
    if (s.jet) {
        // the voicer's pipe: its windway never thinner than he can cut it, its cut-up the stop's share of the
        // mouth at every key but no higher than the full wind's jet can cross in time, its toe closed where
        // it would overblow
        h = std::max(h, s.windway_min > 0 ? s.windway_min : WINDWAY_MIN_M);
        double p = s.pressure;
        const double late = s.jet_phase > 0 ? s.jet_phase : 0.0;
        const double wcap = cut_cap(h, p, W, f0, late > 0 ? late : CUT_PHASE_MAX);
        if (wcap < W) {
            W = wcap;
            toe = false;
        } else if (late > 0 && toe) {
            p = late_wind(h, p, W, f0, late);
            toe = false;
        }
        if (toe) {
            const double i0 = std::sqrt(2 * p * h / (RHO * W * W * W)) / f0;
            const double it = s.ising > 0 ? s.ising : ising_limit(s);
            if (i0 > it)
                p = p * (it / i0) * (it / i0);
        }
        if (f0 >= s.mouths_from)
            B = B * (s.mouths > 0 ? s.mouths : 1.0);
        const bool harm = s.harmonic_from > 0 && f0 >= s.harmonic_from && s.end == NV_PS_OPEN;
        return Geo{a, B, W, h, p, s, harm, end, std::max(LIP_THICK_M, s.lip * W)};
    }
    if (voice_lower) {
        Geo ref = geometry(s, VOICE_REF_HZ, false, false);
        if (ref.W * VOICE_REF_HZ / f0 < W) {
            W = ref.W * VOICE_REF_HZ / f0;
            h = W * ref.h / ref.W;
        }
        double wcap = JET_PHASE_MAX * JET_CP * std::sqrt(2 * s.pressure / RHO) / (2 * PI_ * f0);
        if (W > wcap) {
            h = h * wcap / W;
            W = wcap;
        }
    }
    // THE VOICER'S TOE (fluepipe_sim VOICE_ISING): under VOICE_REF_HZ the foot pressure throttled
    // wherever the pipe's Ising number would pass its stop's there
    double p = s.pressure;
    if (toe && voice_lower && f0 < VOICE_REF_HZ) {
        Geo ref = geometry(s, VOICE_REF_HZ, true, false);
        const double i_ref = std::sqrt(2 * p * ref.h / (RHO * ref.W * ref.W * ref.W)) / VOICE_REF_HZ;
        const double i0 = std::sqrt(2 * p * h / (RHO * W * W * W)) / f0;
        if (i0 > i_ref)
            p = p * (i_ref / i0) * (i_ref / i0);
    }
    if (f0 >= s.mouths_from)
        B = B * (s.mouths > 0 ? s.mouths : 1.0);   // (two mouths: twice the jet, each its own cut-up; from mouths_from)
    const bool harm = s.harmonic_from > 0 && f0 >= s.harmonic_from && s.end == NV_PS_OPEN;
    return Geo{a, B, W, h, p, s, harm, end, LIP_THICK_M};
}

// (the balance's: the voicer's toe open -- fluepipe_sim.VOICE_ISING False -- on this thread)
thread_local bool g_toe_open = false;

Geo geometry(const NvFlueStop &s, double f0)
{
    // (the carried jet's toe is the pipe's own voicing, closed where it would overblow whatever the balance asks:
    //  fluepipe_sim's carried geometry() does not read VOICE_ISING -- the device opened it, and a rank's balance
    //  level came 0.4-5.9 dB over the build's, a string's most: a pipe edited in the builder jumped, 2026-12-09)
    return geometry(s, f0, s.voice_lower != 0, !g_toe_open || s.jet);
}

void sections(const Geo &g, double L, std::vector<Sec> &secs, End &end)
{
    bool wood = g.s.wood != 0;
    switch (g.end) {
    case NV_PS_CONICAL:
        secs = cone(L, g.a, g.a * (g.s.taper > 0 ? g.s.taper : 0.5), wood);
        end = End{0, 0, 0};
        return;
    case NV_PS_STOPPED:
        secs = cylinder(L, g.a, wood);
        end = End{1, 0, 0};
        return;
    case NV_PS_CHIMNEY: {
        double cl = g.s.chim_l > 0 ? g.s.chim_l : 0.3, cr = g.s.chim_r > 0 ? g.s.chim_r : 0.3;
        secs = cylinder(L, g.a, wood);
        end = End{2, cl * L, cr * g.a};
        return;
    }
    default:
        if (g.harm) {                   // a harmonic pipe: its vent at VENT_AT of the body
            const double av = 0.5 * (g.s.vent > 0 ? g.s.vent : VENT_DIAMETER) * 2 * g.a;
            secs = cylinder(VENT_AT * L, g.a, wood);
            secs.push_back(Sec{VENT_WALL_M + 0.82 * av, av, -1.0});
            auto rest = cylinder((1 - VENT_AT) * L, g.a, wood);
            secs.insert(secs.end(), rest.begin(), rest.end());
        } else {
            secs = cylinder(L, g.a, wood);
        }
        end = End{0, 0, 0};
    }
}

// ears_mass(): the ears' and the beard's air mass, from how the flow spreads outside the mouth
double ears_mass(const Geo &g)
{
    const double B = g.B, W = g.W, e = g.s.ears * B, eb = g.s.beard * B;
    double m = 0.0;
    if (e > B / 2)
        m += RHO / (PI_ * B) * (std::log(2 * e / B) - (1 - B / (2 * e)));
    if (eb > W / 2)
        m += RHO / (PI_ * B) * std::log(std::min(eb, std::max(B / 2, e)) / (W / 2));
    return m;
}

// mouth_mass(): the mouth's whole air mass (Ingerslev & Frobenius), the carried jet's only
double mouth_mass(const Geo &g)
{
    if (!g.s.jet)
        return 0.0;
    const double a = g.a, Sm = g.B * g.W, Sp = PI_ * a * a;
    const double d_now = (0.6133 * std::sqrt(Sm / PI_) + LIP_THICK_M) * Sp / Sm;
    return RHO * std::max(2.3 * a * a / std::sqrt(Sm) - d_now, 0.0) / Sp + ears_mass(g);
}

// the mouth's own radiation, the lip's inertance and (the carried jet's) the mouth's air mass
inline cx mouth_z(const Geo &g, double f)
{
    double w = 2 * PI_ * f, Sm = g.B * g.W, am = std::sqrt(Sm / PI_);
    return radiation(w, am) + J * w * (RHO * g.lipt / Sm + mouth_mass(g));
}

vc loop_admittance(const Geo &g, double L, const vd &f)
{
    std::vector<Sec> secs;
    End end;
    sections(g, L, secs, end);
    vc Y(f.size());
    for (size_t i = 0; i < f.size(); i++)
        Y[i] = 1.0 / (impedance(f[i], secs, end) + mouth_z(g, f[i]));
    return Y;
}

// end_ratio(): each frequency's far-end flow over its driven-end flow
cx end_ratio(const std::vector<Sec> &secs, const End &end, double f)
{
    if (end.kind == 1)
        return 0.0;
    double w = 2 * PI_ * f;
    cx Zt;
    if (end.kind == 2)
        Zt = impedance(f, cylinder(end.L, end.a, false), End{0, 0, 0});
    else
        Zt = radiation(w, secs.back().a);
    cx p = Zt, U = 1.0;
    for (int i = (int)secs.size() - 1; i >= 0; i--) {
        cx zc, gm;
        if (secs[i].loss < 0) {         // (the vent takes its share, the pressure the same either side)
            U = U + p / impedance(f, cylinder(secs[i].L, secs[i].a, false), End{0, 0, 0});
            continue;
        }
        keefe(w, secs[i].a, secs[i].loss, zc, gm);
        cx ch = std::cosh(gm * secs[i].L), sh = std::sinh(gm * secs[i].L);
        cx p2 = ch * p + zc * sh * U, U2 = sh / zc * p + ch * U;
        p = p2, U = U2;
    }
    cx ratio = 1.0 / U;
    if (end.kind == 2) {
        cx zc, gm;
        keefe(w, end.a, 1.0, zc, gm);
        cx Zr = radiation(w, end.a);
        ratio = ratio / (std::cosh(gm * end.L) + std::sinh(gm * end.L) * Zr / zc);
    }
    return ratio;
}

double tuned_length(const Geo &g, double f0)
{
    bool closed = g.end == NV_PS_STOPPED || g.end == NV_PS_CHIMNEY;
    double L = C / (2 * f0) * (closed ? 0.5 : 1.0) * (g.harm ? 2.0 : 1.0);
    for (int it = 0; it < 6; it++) {
        vd f = linspace(0.7 * f0, 1.3 * f0, 3000);
        auto md = modes(f, loop_admittance(g, L, f), 1);
        if (md.empty()) {
            // (a small treble pipe's first mode can sit below the window: its end corrections grow
            //  against its length, every 2' rank's under 0.7 f0 above 4.7 kHz -- look below it once;
            //  fluepipe_sim.tuned_length)
            f = linspace(0.4 * f0, 0.7 * f0, 3000);
            md = modes(f, loop_admittance(g, L, f), 1);
        }
        if (md.empty() && g.end == NV_PS_CHIMNEY) {
            // (a half-covered pipe's first mode can start beyond the window: the Flauto d'Amore's
            //  pierced stopper puts it at 1.32 f0 on the stopped length below tenor F#, where the
            //  search gave up and left the pipe tuned that much sharp -- look above it once;
            //  fluepipe_sim.tuned_length)
            f = linspace(1.3 * f0, 2.0 * f0, 3000);
            md = modes(f, loop_admittance(g, L, f), 1);
        }
        if (md.empty())
            break;
        L *= md[0].f / f0;
    }
    return L;
}

struct PMode {
    double f, q, A;
    cx e;
};

// pipe_modes(): the pipe's modes to MAX_HZ, (Hz, Q, residue weight, end ratio)
std::vector<PMode> pipe_modes(const Geo &g, double f0, double &L)
{
    L = tuned_length(g, f0);
    double top = std::min(MAX_HZ, 0.45 * SR);
    vd f = linspace(0.5 * f0, top, (long)((top - 0.5 * f0) / (f0 / 400.0)));
    std::vector<Sec> secs;
    End end;
    sections(g, L, secs, end);
    vc Y(f.size());
    for (size_t i = 0; i < f.size(); i++)
        Y[i] = 1.0 / (impedance(f[i], secs, end) + mouth_z(g, f[i]));
    auto md = modes(f, Y, 80);
    std::vector<PMode> out;
    for (auto &m : md)
        if (m.q >= MIN_Q && 2 * PI_ * m.f / C * g.a < 1.84)
            out.push_back(PMode{m.f, m.q, m.pk * 2 * PI_ * m.f / m.q, end_ratio(secs, end, m.f)});
    return out;
}

const int NH = 32;

// fluepipe_sim's cold start: START_SWINGS, SPEAKS_REL
const double START_SWINGS[] = {0.3, 0.03, 0.1, 1.0};
const double SPEAKS_REL = 1e-3;

struct Steady {
    double fr = 0, lvl = -300, cost = 1e300, L = 0;
    vd db, x;           // dB re h1 (NH), the solution (2 NH)
    vc Q;               // the mouth flow's harmonics
    Geo g;
    // (fluepipe_sim.sounding: the fundamental's flow over SPEAKS_REL of the cold start's swing)
    bool sounding() const
    {
        return !Q.empty() && (std::abs(Q[0]) > 1e-9 || g.s.jet) &&
               std::abs(Q[0]) > SPEAKS_REL * 0.3 * std::sqrt(2 * g.p / RHO) * g.B * g.W;
    }
};

Steady flue_steady_core(const NvFlueStop &s, double f0, double pressure, const vd *guess, int nh, int npts);

// steady(): the steady tone by harmonic balance. The carried jet's, cold, is reached by continuation
// (fluepipe_sim.steady): in the roll, in a bridged pipe's wind, in a late jet's phase, in the harmonics
Steady flue_steady(const NvFlueStop &s, double f0, double pressure, const vd *guess, int nh = NH, int npts = 512,
                   bool stepping = false)
{
    const bool cold = s.jet && !guess;
    if (cold && t_jet_roll != 0 && !t_rolling) {
        const double full = t_jet_roll;
        Steady r;
        bool have = false;
        t_rolling = true;
        for (double k : {0.0, 0.25, 0.5, 0.75, 1.0}) {
            t_jet_roll = full * k;
            Steady r1 = flue_steady(s, f0, pressure, have ? &r.x : nullptr, nh, npts, stepping);
            if (have && !r1.sounding() && r.sounding())
                r1 = flue_steady(s, f0, pressure, nullptr, nh, npts, stepping);    // (lost on the way: cold at this roll)
            r = r1;
            have = true;
        }
        t_jet_roll = full;
        t_rolling = false;
        return r;
    }
    if (cold && s.bridge != 0 && !(s.ising > 0)) {
        NvFlueStop bare = s;
        bare.bridge = 0;
        const double top = ising_limit(s), lo = std::min(ising_limit(bare), top);
        Steady r;
        bool have = false;
        for (int k = 0; k < 5; k++) {
            NvFlueStop st = s;
            st.ising = lo + (top - lo) * k / 4.0;
            r = flue_steady(st, f0, pressure, have && r.sounding() ? &r.x : nullptr, nh, npts, stepping);
            have = true;
        }
        r.g.s = s;
        return r;
    }
    if (cold && s.jet_phase > CUT_PHASE_MAX && !stepping) {
        const int n = std::max(2, (int)std::ceil((s.jet_phase - CUT_PHASE_MAX) / 0.2) + 1);
        Steady r;
        bool have = false;
        for (int k = 0; k < n; k++) {
            NvFlueStop st = s;
            st.jet_phase = CUT_PHASE_MAX + (s.jet_phase - CUT_PHASE_MAX) * k / (n - 1.0);
            r = flue_steady(st, f0, pressure, have ? &r.x : nullptr, nh, npts, true);
            have = true;
        }
        r.g.s = s;
        return r;
    }
    if (cold && nh > 1) {
        // found on its fundamental alone, then the harmonics let in a few at a time
        Steady r;
        bool have = false;
        std::vector<int> ns;
        for (int k : {1, 3, 8, 16})
            if (k < nh)
                ns.push_back(k);
        ns.push_back(nh);
        for (int n : ns) {
            if (!have) {
                r = flue_steady(s, f0, pressure, nullptr, n, npts, stepping);
                have = true;
                continue;
            }
            const int n0 = ((int)r.x.size() + 1) / 2;
            vd gs(2 * n, 0.0);
            for (int i = 0; i < n0; i++)
                gs[i] = r.x[i];
            for (int i = 0; i < n0 - 1; i++)
                gs[n + i] = r.x[n0 + i];
            gs[2 * n - 1] = r.x.back();
            r = flue_steady(s, f0, pressure, &gs, n, npts, stepping);
        }
        return r;
    }
    return flue_steady_core(s, f0, pressure, guess, nh, npts);
}

Steady flue_steady_core(const NvFlueStop &s, double f0, double pressure, const vd *guess, int nh, int npts)
{
    Geo g = geometry(s, f0);
    if (pressure > 0)
        g.p = pressure;
    double L = tuned_length(g, f0);
    std::vector<Sec> secs;
    End end;
    sections(g, L, secs, end);
    double B = g.B, W = g.W, h = g.h, Sm = B * W;
    double b = 0.4 * h + JET_SPREAD * W, y0 = s.offset * h;
    double uj = std::sqrt(2 * g.p / RHO);
    double dd = 4 / PI_ * std::sqrt(2 * h * W), kdrv = RHO * dd / Sm;
    double kv = 0.5 * RHO / ((ALPHA_VC * Sm) * (ALPHA_VC * Sm));
    double jg = h / uj * std::exp(std::min(JET_MU / h * W, JET_EXP_MAX));
    double tau = W / (JET_CP * uj);
    double sat = s.jet ? 0.0 : sat_of(s);
    const bool carried = s.jet != 0;
    const double roll = roll_of(s);
    Fft fft(npts);
    vc Q(nh), v(nh), eh(nh), qh(nh), lh(nh), work(npts);
    vd eta(npts), qin(npts), vt(npts), loss(npts);
    auto resid = [&](const double *x, double *out) {
        for (int k = 0; k < nh; k++)
            Q[k] = cx(x[k], k ? x[nh + k - 1] : 0.0);
        double fr = x[2 * nh - 1], w = 2 * PI_ * fr;
        double a2 = 0;
        for (int k = 0; k < nh; k++)
            v[k] = Q[k] / Sm;
        const double xb = carried ? jet_break(v[0], w, h, uj, W) : -1.0;
        if (carried)
            jet_eta(v.data(), nh, w, h, uj, W, xb, eh.data());
        else
            for (int k = 0; k < nh; k++) {
                eh[k] = jg * v[k] * std::exp(-J * ((k + 1) * w * tau));
                a2 += std::norm(eh[k]);
            }
        if (sat) {
            double a1 = 2 * std::sqrt(a2) + 1e-30;
            double sc = sat * b * std::tanh(a1 / (sat * b)) / a1;
            for (auto &e : eh)
                e *= sc;
        }
        fft.synth(eh.data(), nh, eta.data(), work.data());
        if (carried)
            lip_flow(eta.data(), npts, y0, B, uj, h, W, xb, roll, g.lipt, qin.data());
        else
            for (int i = 0; i < npts; i++)
                qin[i] = B * b * uj * (1 + std::tanh((eta[i] - y0) / b));
        fft.synth(v.data(), nh, vt.data(), work.data());
        for (int i = 0; i < npts; i++)
            loss[i] = kv * (vt[i] * Sm) * std::fabs(vt[i] * Sm);
        fft.harm(qin.data(), nh, qh.data(), work.data());
        fft.harm(loss.data(), nh, lh.data(), work.data());
        for (int k = 0; k < nh; k++) {
            double m = k + 1;
            cx dp = J * m * w * kdrv * qh[k] - lh[k];
            cx Y = 1.0 / (impedance(m * fr, secs, end) + mouth_z(g, m * fr));
            cx r = (Q[k] - Y * dp) / 1e-4;
            out[k] = r.real();
            out[nh + k] = r.imag();
        }
    };
    vd x(2 * nh, 0.0);
    LmOut lo;
    if (guess && (int)guess->size() == 2 * nh) {
        x = *guess;
        lo = lm(resid, x, 2 * nh, 4000, 1e-12, 1e-12);
    } else {
        // (fluepipe_sim.START_SWINGS: 0.3 Uj x the mouth's area, the others where it ends near-silent)
        for (double sw : START_SWINGS) {
            std::fill(x.begin(), x.end(), 0.0);
            x[0] = sw * uj * Sm;
            x[2 * nh - 1] = f0;
            lo = lm(resid, x, 2 * nh, 4000, 1e-12, 1e-12);
            if (std::fabs(x[0]) > SPEAKS_REL * 0.3 * uj * Sm)
                break;
        }
    }
    Steady st;
    st.cost = lo.cost;
    st.x = x;
    st.L = L;
    st.g = g;
    st.Q.resize(nh);
    for (int k = 0; k < nh; k++)
        st.Q[k] = cx(x[k], k ? x[nh + k - 1] : 0.0);
    st.fr = x[2 * nh - 1];
    double w = 2 * PI_ * st.fr;
    vd pw(nh);
    double tot = 0;
    for (int k = 0; k < nh; k++) {
        double m = k + 1;
        cx er = end_ratio(secs, end, m * st.fr);
        cx dq = J * m * w * st.Q[k];
        pw[k] = std::norm(dq) + std::norm(dq * er);
        tot += pw[k];
    }
    st.db.resize(nh);
    for (int k = 0; k < nh; k++)
        st.db[k] = 10 * std::log10(pw[k] / pw[0] + 1e-30);
    st.lvl = 10 * std::log10(tot + 1e-30);
    return st;
}

// morph(): a narrow stop reached from the principal's solution at f0
vd flue_morph(const NvFlueStop &to, const NvFlueStop &from, double f0, int steps = 12)
{
    vd x;
    for (int k = 0; k <= steps; k++) {
        double t = (double)k / steps;
        NvFlueStop mid = to;
        mid.d_c = from.d_c * std::pow(to.d_c / from.d_c, t);
        mid.mouth = from.mouth + (to.mouth - from.mouth) * t;
        mid.cutup = from.cutup + (to.cutup - from.cutup) * t;
        mid.flue = from.flue + (to.flue - from.flue) * t;
        mid.pressure = from.pressure + (to.pressure - from.pressure) * t;
        mid.offset = from.offset + (to.offset - from.offset) * t;
        mid.halve = from.halve + (to.halve - from.halve) * t;
        Steady r = flue_steady(mid, f0, 0, x.empty() ? nullptr : &x);
        if (r.sounding())
            x = r.x;
        else
            x.clear();
    }
    if (x.empty()) {
        Steady r = flue_steady(to, f0, 0, nullptr);
        if (r.sounding())
            x = r.x;
    }
    return x;
}

typedef std::map<double, Steady> Table;     // round(f, 3) -> the solution

double round3(double f)
{
    return std::round(f * 1000.0) / 1000.0;
}

// sweep(): steady() over a compass by continuation from f_start
Table flue_sweep(const NvFlueStop &s, double f_lo, double f_hi, double f_start, const vd *guess0,
                 const volatile int *cancel)
{
    Table out;
    const double step = std::pow(2.0, 1 / 12.0);
    for (int dir : {-1, +1}) {
        double f = f_start, prev = f_start;
        vd guess;
        bool have = guess0 != nullptr;
        if (have)
            guess = *guess0;
        while (dir < 0 ? (f >= f_lo * 0.999) : (f <= f_hi * 1.001)) {
            if (cancel && *cancel)
                return out;
            if (have) {
                Geo g0 = geometry(s, prev), g1 = geometry(s, f);
                double sc = (g1.B * g1.W) / (g0.B * g0.W);
                for (size_t i = 0; i + 1 < guess.size(); i++)
                    guess[i] *= sc;
                guess.back() *= f / prev;
            }
            Steady r = flue_steady(s, f, 0, have ? &guess : nullptr);
            if (!r.sounding())
                break;
            guess = r.x;
            have = true;
            out[round3(f)] = r;
            prev = f;
            f = f * (dir > 0 ? step : 1 / step);
        }
    }
    return out;
}

const Steady &at(const Table &t, double f0)
{
    const Steady *best = nullptr;
    double bd = INFINITY;
    for (auto &kv : t) {
        double d = std::fabs(std::log(kv.first / f0));
        if (d < bd)
            bd = d, best = &kv.second;
    }
    return *best;
}

double table_top(const Table &t)
{
    return t.rbegin()->first;
}

// mode_times(): each harmonic's build time from the pipe alone: m -> (Q, 2Q/w)
std::map<int, std::pair<double, double>> mode_times(const NvFlueStop &s, double f0, double tol = 0.06)
{
    Geo g = geometry(s, f0);
    double L;
    auto md = pipe_modes(g, f0, L);
    std::map<int, std::pair<double, double>> out;
    for (int m = 1; m <= 5; m++) {
        if (md.empty())
            break;
        const PMode *k = &md[0];
        for (auto &x : md)
            if (std::fabs(x.f - m * f0) < std::fabs(k->f - m * f0))
                k = &x;
        if (std::fabs(k->f / (m * f0) - 1) < tol) {
            double bw = k->f / std::max(k->q, 1.0);
            vd f = linspace(k->f - 4 * bw, k->f + 4 * bw, 2001);
            auto fine = modes(f, loop_admittance(g, L, f), 3);
            double q = k->q;
            if (!fine.empty()) {
                const Mode *b = &fine[0];
                for (auto &x : fine)
                    if (std::fabs(x.f - k->f) < std::fabs(b->f - k->f))
                        b = &x;
                q = b->q;
            }
            out[m] = {q, 2 * q / (2 * PI_ * k->f)};
        }
    }
    return out;
}

double pallet_s(int vel)
{
    return PALLET_GENTLE_S * std::pow(PALLET_SHARP_S / PALLET_GENTLE_S, (std::max(1, std::min(127, vel)) - 1) / 126.0);
}

struct SpeechFit {
    vd rises;
    double cycles, exp, wobble;
};

// speech_fit(): each harmonic's 10-90% rise, the fundamental's as cycles, the
// uppers' as m^-exp of it
SpeechFit speech_fit(const vd &tt, const std::vector<vd> &env, double f0, int nfit = 3)
{
    SpeechFit sf;
    size_t n = tt.size();
    size_t tail = (n + 4) / 5;           // e[-len(e) // 5:] (floor of a negative: the ceiling)
    for (auto &e : env) {
        double top = median(vd(e.end() - tail, e.end()));
        if (!(top > 0)) {
            sf.rises.push_back(NAN);
            continue;
        }
        size_t i10 = 0, i90 = 0;
        for (size_t i = 0; i < n; i++)
            if (e[i] >= 0.1 * top) {
                i10 = i;
                break;
            }
        for (size_t i = 0; i < n; i++)
            if (e[i] >= 0.9 * top) {
                i90 = i;
                break;
            }
        sf.rises.push_back(tt[i90] - tt[i10]);
    }
    double full1 = sf.rises[0] / 0.608;
    vd lx, ly;
    for (int k = 0; k < nfit && k < (int)sf.rises.size(); k++)
        if (std::isfinite(sf.rises[k]) && sf.rises[k] > 0) {
            lx.push_back(std::log((double)(k + 1)));
            ly.push_back(std::log(sf.rises[k] / sf.rises[0]));
        }
    double sl = 0, ic;
    if (lx.size() > 2)
        line_fit(lx, ly, sl, ic);
    sf.exp = lx.size() > 2 ? -sl : 0.0;
    sf.cycles = full1 * f0;
    // has it settled: the fundamental's wobble over the last fifth (np.std / mean)
    const vd &e0 = env[0];
    double mu = 0, var = 0;
    for (size_t i = n - tail; i < n; i++)
        mu += e0[i];
    mu /= tail;
    for (size_t i = n - tail; i < n; i++)
        var += (e0[i] - mu) * (e0[i] - mu);
    sf.wobble = std::sqrt(var / tail) / (mu + 1e-30);
    return sf;
}

// onset(): the speech in the frequency domain; (t, amplitude per harmonic, Hz)
void flue_onset(const NvFlueStop &s, double f0, const Steady &st, double secs, vd &tt, std::vector<vd> &env,
                double &fr_out, int vel = 100, int nh_max = 16, int npts = 256, double seed_rel = 1e-3, double dt_in = 0)
{
    Geo g = geometry(s, f0);
    double fr = st.fr;
    double Lm;
    auto md0 = pipe_modes(g, f0, Lm);
    double top = fr;
    if (!md0.empty()) {
        top = md0[0].f;
        for (auto &x : md0)
            top = std::max(top, x.f);
    }
    int nh = (int)std::max(4.0, std::min((double)nh_max, std::floor(top * 1.02 / fr)));
    vc Qss(st.Q.begin(), st.Q.begin() + nh);
    double L = st.L;
    std::vector<Sec> secs_;
    End end;
    sections(g, L, secs_, end);
    double B = g.B, W = g.W, h = g.h, Sm = B * W;
    double b = 0.4 * h + JET_SPREAD * W, y0 = s.offset * h;
    double dd = 4 / PI_ * std::sqrt(2 * h * W), kdrv = RHO * dd / Sm;
    double kv = 0.5 * RHO / ((ALPHA_VC * Sm) * (ALPHA_VC * Sm));
    double w = 2 * PI_ * fr;
    vc Y(nh), r1(nh), s1(nh), Yrest(nh), arot(nh), er(nh);
    vd lam(nh);
    for (int k = 0; k < nh; k++) {
        double fm = (k + 1) * fr;
        Y[k] = 1.0 / (impedance(fm, secs_, end) + mouth_z(g, fm));
        size_t nn = 0;
        for (size_t q = 0; q < md0.size(); q++)
            if (std::fabs(md0[q].f - fm) < std::fabs(md0[nn].f - fm))
                nn = q;
        double wn = 2 * PI_ * md0[nn].f, qn = md0[nn].q, An = md0[nn].A;
        s1[k] = cx(-wn / (2 * qn), wn * std::sqrt(std::max(1 - 1 / (4 * qn * qn), 1e-9)));
        r1[k] = An * s1[k] / (s1[k] - std::conj(s1[k]));
        Yrest[k] = Y[k] - r1[k] / (J * (2 * PI_ * fm) - s1[k]);
        arot[k] = s1[k] - J * (2 * PI_ * fm);
        lam[k] = wn / (2 * qn);
        er[k] = end_ratio(secs_, end, fm);
    }
    double rise = pallet_s(vel) + FOOT_RISE_S;
    void *rng = nv_npy_new(1);
    double qmx = 0;
    for (auto &q : Qss)
        qmx = std::max(qmx, std::abs(q));
    vc Q(nh);
    for (int k = 0; k < nh; k++)
        Q[k] = seed_rel * qmx / (k + 1) * std::exp(J * (2 * PI_ * nv_npy_uniform(rng)));
    nv_npy_free(rng);
    double lmax = *std::max_element(lam.begin(), lam.end());
    double dt = dt_in > 0 ? dt_in : std::min(std::min(0.1 / lmax, 2e-4), 1.0 / (ONSET_STEPS_PER_PERIOD * fr));
    long n = (long)(secs / dt);
    tt.resize(n);
    env.assign(nh, vd(n));
    Fft fft(npts);
    vc work(npts), eh(nh), qh(nh), dj(nh), Z = Q, lh(nh), rvk(nh);
    vd xt(npts), qin(npts), lt(npts);
    double sat = s.jet ? 0.0 : sat_of(s);
    const bool carried = s.jet != 0;
    const double roll = roll_of(s);
    vc vh(nh), dj_lag;
    vd mw(nh);
    for (int k = 0; k < nh; k++)
        mw[k] = (k + 1) * w;
    double xb_now = -1.0;
    double q0_prev = 0.0;
    for (long i = 0; i < n; i++) {
        double t = (double)i * dt;
        tt[i] = t;
        fft.synth(Q.data(), nh, xt.data(), work.data());
        double qmax = 0;
        for (double q : xt)
            qmax = std::max(qmax, std::fabs(q));
        double rv = 8.0 / (3.0 * PI_) * kv * qmax;
        // the vortex loss, exactly: each harmonic's own resistance (fluepipe_sim ONSET_LOSS "exact")
        for (int j = 0; j < npts; j++)
            lt[j] = kv * xt[j] * std::fabs(xt[j]);
        fft.harm(lt.data(), nh, lh.data(), work.data());
        double qabs = 0;
        for (auto &q : Q)
            qabs = std::max(qabs, std::abs(q));
        for (int k = 0; k < nh; k++)
            rvk[k] = std::abs(Q[k]) > 1e-6 * (qabs + 1e-300) ? lh[k] / Q[k] : cx(rv);
        double p = g.p * (0.5 - 0.5 * std::cos(PI_ * std::min(t / rise, 1.0)));
        double q0 = 0.0;
        if (p <= 1.0)
            std::fill(dj.begin(), dj.end(), cx(0.0));
        else {
            double uj = std::sqrt(2 * p / RHO), tau = W / (JET_CP * uj);
            double jg = h / uj * std::exp(std::min(JET_MU / h * W, JET_EXP_MAX));
            double a2 = 0;
            if (carried) {
                // (the sheet's break to W / 256: the march is remembered by it)
                xb_now = std::round(jet_break(Q[0] / Sm, w, h, uj, W) / W * 256.0) / 256.0 * W;
                for (int k = 0; k < nh; k++)
                    vh[k] = Q[k] / Sm;
                jet_eta(vh.data(), nh, w, h, uj, W, xb_now, eh.data());
            } else
                for (int k = 0; k < nh; k++) {
                    eh[k] = jg * (Q[k] / Sm) * std::exp(-J * ((k + 1) * w * tau));
                    a2 += std::norm(eh[k]);
                }
            if (sat) {
                double a1 = 2 * std::sqrt(a2) + 1e-30;
                double sc = sat * b * std::tanh(a1 / (sat * b)) / a1;
                for (auto &e : eh)
                    e *= sc;
            }
            fft.synth(eh.data(), nh, xt.data(), work.data());
            if (carried)
                lip_flow(xt.data(), npts, y0, B, uj, h, W, xb_now, roll, g.lipt, qin.data());
            else
                for (int j = 0; j < npts; j++)
                    qin[j] = B * b * uj * (1 + std::tanh((xt[j] - y0) / b));
            for (int j = 0; j < npts; j++)
                q0 += qin[j];
            q0 /= npts;
            fft.harm(qin.data(), nh, qh.data(), work.data());
            for (int k = 0; k < nh; k++)
                dj[k] = J * ((k + 1) * w * kdrv) * qh[k];
        }
        if (carried) {
            // THE JET'S OWN LAG: the drive at the lip is what left the flue a transit ago (fluepipe_sim.onset)
            if (dj_lag.empty())
                dj_lag = dj;
            const double uj_now = std::sqrt(2 * std::max(p, 1.0) / RHO);
            const double tau_j = jet_march(mw.data(), nh, h, uj_now, W, xb_now).ph[0] / w;
            const double kk = 1.0 - std::exp(-dt / std::max(tau_j, dt));
            for (int k = 0; k < nh; k++) {
                dj_lag[k] = dj_lag[k] + (dj[k] - dj_lag[k]) * kk;
                dj[k] = dj_lag[k];
            }
        }
        // the jet's arrival: kdrv dQ0/dt rings each mode (fluepipe_sim ONSET_PULSE)
        double u = kdrv * (q0 - q0_prev) / dt;
        q0_prev = q0;
        for (int k = 0; k < nh; k++) {
            cx den = 1.0 + Yrest[k] * rvk[k];
            cx a = arot[k] - r1[k] * rvk[k] / den;
            cx fz = (r1[k] * dj[k] + 2.0 * r1[k] * u * std::exp(-J * ((k + 1) * w * t))) / den;
            cx ea = std::exp(a * dt);
            Z[k] = Z[k] * ea + fz * (ea - 1.0) / a;
            Q[k] = (Z[k] + Yrest[k] * dj[k]) / den;
            env[k][i] = std::abs(J * ((k + 1) * w) * Q[k]) * std::sqrt(1 + std::norm(er[k]));
        }
    }
    fr_out = fr;
}

// pressure_response(): pitch ~ p^a, level ~ p^b about the voiced pressure, the windway's draw
bool flue_pressure(const NvFlueStop &s, double f0, const Table &tab, double &a, double &b, double &draw)
{
    Geo g = geometry(s, f0);
    double p0 = g.p;
    const Steady &base = at(tab, f0);
    vd ks, lf, ll;
    for (double k : PRESSURES) {
        Steady r;
        const Steady *rp = &base;
        if (k != 1.0) {
            vd x = base.x;
            for (size_t i = 0; i + 1 < x.size(); i++)
                x[i] *= std::sqrt(k);
            r = flue_steady(s, f0, p0 * k, &x);
            rp = &r;
        }
        if (rp->sounding() && rp->cost < 1e-6) {
            ks.push_back(std::log(k));
            lf.push_back(std::log(rp->fr));
            ll.push_back(rp->lvl * std::log(10.0) / 20);
        }
    }
    double ic;
    a = 0, b = 1;
    if (ks.size() > 2) {
        line_fit(ks, lf, a, ic);
        line_fit(ks, ll, b, ic);
    }
    draw = g.B * g.h * std::sqrt(2 * p0 / RHO);
    return ks.size() > 2;
}

// ---- reedpipe_sim.py ----
const double BRASS_E = 1.0e11, BRASS_RHO = 8500.0, ALPHA = 0.25, TONGUE_L_CC = 0.133, TONGUE_HALVE = 16;
const double WIDTH_RATIO = 0.18, TONGUE_TUNE = 1.02, Q_TONGUE = 30.0, BEAT = 2.0, CONTACT = 3.0;

void tongue(double f0, double scale, double tune, double &L, double &wd, double &t, double &mu)
{
    double semis = 12 * std::log2(f0 / 65.406);
    L = TONGUE_L_CC * std::pow(0.5, semis / TONGUE_HALVE) * scale;
    double ft = f0 * tune;
    t = ft * L * L / (1.875 * 1.875 / (2 * PI_) * std::sqrt(BRASS_E / (12 * BRASS_RHO)));
    wd = WIDTH_RATIO * L;
    mu = BRASS_RHO * t * ALPHA;
}

void reed_shape(const NvReedStop &s, double f0, double length, std::vector<Sec> &secs, End &end)
{
    double semis = 12 * std::log2(f0 / 65.406);
    double k = std::pow(0.5, semis / s.halve);
    double L = length * C / (2 * f0);
    secs = s.form == NV_PS_CONE ? cone(L, s.a_in_c * k, s.a_top_c * k, false) : cylinder(L, s.a_cyl_c * k, false);
    end = End{0, 0, 0};
}

void resonator(const NvReedStop &s, double f0, std::vector<Sec> &secs, End &end)
{
    double length = s.length;
    int nmode = 1;
    double target = f0 * (s.tune_to > 0 ? s.tune_to : 1.0);
    if (s.harmonic_from > 0 && f0 >= s.harmonic_from) {
        length *= 2.0;
        nmode = 2;
    }
    if (!s.untuned) {
        for (int it = 0; it < 6; it++) {
            reed_shape(s, f0, length, secs, end);
            vd f = linspace(0.3 * f0, 2.6 * target * nmode, 6000);
            vc Z(f.size());
            for (size_t i = 0; i < f.size(); i++)
                Z[i] = impedance(f[i], secs, end);
            auto pk = modes(f, Z, 4);
            if ((int)pk.size() < nmode)
                break;
            length *= pk[nmode - 1].f / target;
        }
    }
    reed_shape(s, f0, length, secs, end);
}

struct ReedRun {
    vd U;                   // the shallot's flow at 48 kHz
    std::vector<Sec> secs;
    End end;
    double closed = 0;
};

// simulate(): one reed note held from t = 0
ReedRun reed_simulate(const NvReedStop &s, double f0, double secs, int vel = 100)
{
    ReedRun rr;
    resonator(s, f0, rr.secs, rr.end);
    double tune = s.tongue_tune > 0 ? s.tongue_tune : TONGUE_TUNE;
    double Lt, wt, tt_, mu;
    tongue(f0, s.tongue_scale > 0 ? s.tongue_scale : 1.0, tune, Lt, wt, tt_, mu);
    double wt0 = 2 * PI_ * f0 * tune, p0 = s.pressure;
    double y0 = (s.beat > 0 ? s.beat : BEAT) * p0 / (mu * wt0 * wt0);
    // res_modes(): the resonator's impedance peaks
    double fmax = std::min(16000.0, 0.45 * SR);
    vd f = linspace(0.3 * f0, fmax, (long)((fmax - 0.3 * f0) / (f0 / 300.0)));
    vc Zf(f.size());
    for (size_t i = 0; i < f.size(); i++)
        Zf[i] = impedance(f[i], rr.secs, rr.end);
    std::vector<Mode> md;
    for (auto &m : modes(f, Zf, 60))
        if (m.q >= 2.0)
            md.push_back(Mode{m.f, m.q, m.pk * 2 * PI_ * m.f / m.q});
    size_t nm = md.size();
    const double T = 1.0 / SR;
    vc pole(nm), gain(nm), z(nm, 0.0);
    double G = 0;
    for (size_t k = 0; k < nm; k++) {
        double wn = 2 * PI_ * md[k].f, qn = md[k].q;
        cx s1(-wn / (2 * qn), wn * std::sqrt(std::max(1 - 1 / (4 * qn * qn), 1e-9)));
        cx r1 = md[k].pk * s1 / (s1 - std::conj(s1));
        pole[k] = std::exp(s1 * T);
        gain[k] = r1 * (pole[k] - 1.0) / s1;
        G += 2.0 * gain[k].real();
    }
    long n = (long)(secs * SR);
    double rise = pallet_s(vel) + FOOT_RISE_S;
    double kc = CONTACT * mu * wt0 * wt0;
    double sth = s.st_hilaire;
    double y = y0, v = 0.0;
    vd U(n);
    long nshut = 0, nhalf = 0;
    vc zf(nm);
    for (long i = 0; i < n; i++) {
        double t = i * T;
        double pf = p0 * (0.5 - 0.5 * std::cos(PI_ * std::min(t / rise, 1.0)));
        double pfree = 0;
        for (size_t k = 0; k < nm; k++) {
            zf[k] = pole[k] * z[k];
            pfree += zf[k].real();
        }
        pfree *= 2.0;
        double a = wt * std::max(y, 0.0), u = 0.0;
        if (a > 0.0) {
            double lo = -a * 400.0, hi = a * 400.0;
            for (int it = 0; it < 40; it++) {
                u = 0.5 * (lo + hi);
                double d = pf - (pfree + G * u);
                double ff = u - a * std::sqrt(2 * std::fabs(d) / RHO) * std::copysign(1.0, d);
                if (ff > 0)
                    hi = u;
                else
                    lo = u;
            }
            u = 0.5 * (lo + hi);
        }
        double p = pfree + G * u;
        for (size_t k = 0; k < nm; k++)
            z[k] = zf[k] + gain[k] * u;
        double acc = -wt0 / Q_TONGUE * v - wt0 * wt0 * (y - y0) - (pf - p) / mu;
        if (sth != 0.0 && y > 0.0)
            acc += sth * RHO * std::sqrt(2.0 * std::fabs(pf - p) / RHO) * v / mu;
        if (y < 0.0)
            acc += kc * (-y) / mu;
        v += acc * T;
        y += v * T;
        U[i] = u;
        if (i >= n / 2) {
            nhalf++;
            if (y < 0.0)
                nshut++;
        }
    }
    rr.closed = nhalf ? (double)nshut / nhalf : 0.0;
    // to 48 kHz: np.convolve(U, [.5, .5], "same")[::2]
    rr.U.resize((n + 1) / 2);
    for (long i = 0, j = 0; i < n; i += 2, j++)
        rr.U[j] = 0.5 * U[i] + 0.5 * (i ? U[i - 1] : 0.0);
    return rr;
}

vd hanning(long M)
{
    vd w(M);
    if (M == 1) {
        w[0] = 1;
        return w;
    }
    for (long i = 0; i < M; i++)
        w[i] = 0.5 - 0.5 * std::cos(2 * PI_ * i / (M - 1));
    return w;
}

// np.fft.rfft of any length: (re, im) pairs into X
void rfft_any(const vd &x, vc &X)
{
    long n = (long)x.size();
    vd out(2 * (n / 2 + 1));
    nv_pocket_rfft(x.data(), (int)n, out.data());
    X.resize(n / 2 + 1);
    for (long k = 0; k <= n / 2; k++)
        X[k] = cx(out[2 * k], out[2 * k + 1]);
}

struct ReedTone {
    double fr = 0, lvl = -300, closed = 0;
    vd db;
    NvReedStop s;       // as voiced (its tongue's tuning where moved to the note)
};

// tone(): the settled tone
ReedTone reed_tone_once(const NvReedStop &s, double f0, double secs, vd *Uout = nullptr)
{
    ReedRun rr = reed_simulate(s, f0, secs);
    const double sr = 48000;
    vd x(rr.U.begin() + rr.U.size() / 2, rr.U.end());
    long n = (long)x.size();
    vd win = hanning(n);
    double ws = 0;
    for (long i = 0; i < n; i++)
        ws += win[i], x[i] *= win[i];
    vc X;
    rfft_any(x, X);
    for (auto &q : X)
        q *= 2.0 / ws;
    long nb = (long)X.size();
    auto frq = [&](long k) { return k * sr / n; };     // np.fft.rfftfreq
    double fp = 0, best = -1;
    for (long k = 0; k < nb; k++) {
        double fk = frq(k);
        if (fk > 0.8 * f0 && fk < 1.25 * f0 && std::abs(X[k]) > best)
            best = std::abs(X[k]), fp = fk;
    }
    vd amps(NH, 0.0);
    for (int m = 1; m <= NH; m++) {
        long j = -1;
        double bj = -1;
        bool any = false;
        for (long k = 0; k < nb; k++) {
            double fk = frq(k);
            if (fk > (m - 0.4) * fp && fk < (m + 0.4) * fp) {
                any = true;
                if (std::abs(X[k]) > bj)
                    bj = std::abs(X[k]), j = k;
            }
        }
        if (!any || m * fp > 0.45 * sr)
            continue;
        // (np.argmax(|X| * sel): the first largest among the selected; 0 if they are all 0)
        if (bj <= 0)
            j = 0;
        double fj = frq(j);
        amps[m - 1] = std::abs(X[j]) * std::abs(end_ratio(rr.secs, rr.end, fj)) * 2 * PI_ * fj;
    }
    ReedTone out;
    out.fr = fp;
    double tot = 0;
    for (double a : amps)
        tot += a * a;
    out.db.resize(NH);
    for (int k = 0; k < NH; k++)
        out.db[k] = 10 * std::log10(amps[k] * amps[k] / (amps[0] * amps[0]) + 1e-30);
    out.lvl = 10 * std::log10(tot + 1e-30);
    out.closed = rr.closed;
    out.s = s;
    if (Uout)
        *Uout = rr.U;
    return out;
}

// tuned_tone(): the tongue moved to the note where the stop asks it
ReedTone reed_tuned(const NvReedStop &s0, double f0, double secs, vd *Uout = nullptr)
{
    NvReedStop s = s0;
    if (!s.tune_tongue)
        return reed_tone_once(s, f0, secs, Uout);
    double tune = s.tongue_tune > 0 ? s.tongue_tune : TONGUE_TUNE;
    ReedTone r;
    for (int it = 0; it < 4; it++) {
        s.tongue_tune = tune;
        r = reed_tone_once(s, f0, secs, Uout);
        if (r.lvl < -100)
            break;
        tune *= f0 / r.fr;
    }
    return r;
}

// envelopes(): each harmonic's amplitude over the attack
void reed_envelopes(const NvReedStop &s, double f0, double secs, vd &tt, std::vector<vd> &env, double &fp,
                    int nh = 8)
{
    ReedRun rr = reed_simulate(s, f0, secs);
    const vd &U = rr.U;
    const double sr = 48000;
    vd x(U.begin() + U.size() / 2, U.end());
    long n = (long)x.size();
    double mean = 0;
    for (double q : x)
        mean += q;
    mean /= n;
    vd win = hanning(n);
    for (long i = 0; i < n; i++)
        x[i] = (x[i] - mean) * win[i];
    vc X;
    rfft_any(x, X);
    fp = 0;
    double best = -1;
    for (long k = 0; k < (long)X.size(); k++) {
        double fk = k * sr / n;
        if (fk > 0.8 * f0 && fk < 1.25 * f0 && std::abs(X[k]) > best)
            best = std::abs(X[k]), fp = fk;
    }
    long hop = (long)(sr * 0.001);
    long nwin = (long)(sr * std::max(4.0 / fp, 0.006));
    vd hw = hanning(nwin);
    long nt = 0;
    for (long i = 0; i < (long)U.size() - nwin; i += hop)
        nt++;
    tt.resize(nt);
    env.assign(nh, vd(nt));
    for (int m = 1; m <= nh; m++) {
        vc ph(nwin);
        for (long q = 0; q < nwin; q++)
            ph[q] = std::exp(cx(0.0, -2 * PI_ * m * fp * q / sr)) * hw[q];
        for (long ti = 0; ti < nt; ti++) {
            long i = ti * hop;
            double mu = 0;
            for (long q = 0; q < nwin; q++)
                mu += U[i + q];
            mu /= nwin;
            cx acc = 0;
            for (long q = 0; q < nwin; q++)
                acc += (U[i + q] - mu) * ph[q];
            env[m - 1][ti] = std::abs(acc);
            tt[ti] = (double)i / sr;
        }
    }
}

// pressure_response() of a reed
bool reed_pressure(const NvReedStop &s0, double f0, double &a, double &b, double &draw)
{
    vd U;
    ReedTone base = reed_tuned(s0, f0, 0.8, &U);
    NvReedStop s = base.s;
    double p0 = s.pressure;
    draw = 0;
    for (size_t i = U.size() / 2; i < U.size(); i++)
        draw += U[i];
    draw /= (double)(U.size() - U.size() / 2);
    vd ks, lf, ll;
    for (double k : PRESSURES) {
        ReedTone r = base;
        if (k != 1.0) {
            NvReedStop q = s;
            q.pressure = p0 * k;
            r = reed_tone_once(q, f0, 1.0);
        }
        if (r.lvl > -100) {
            ks.push_back(std::log(k));
            lf.push_back(std::log(r.fr));
            ll.push_back(r.lvl * std::log(10.0) / 20);
        }
    }
    double ic;
    a = 0, b = 1;
    if (ks.size() > 2) {
        line_fit(ks, lf, a, ic);
        line_fit(ks, ll, b, ic);
    }
    return ks.size() > 2;
}

const double SPEECH_FLOOR_S = 0.004;
const int WRITTEN[7] = {24, 36, 48, 60, 72, 84, 96};
const int WIND_KEYS[5] = {36, 48, 60, 72, 84};

double key_hz(double ratio, double key)
{
    return 261.63 * ratio * std::pow(2.0, (key - 60) / 12.0);
}

double nearest_250(const vd &fs)
{
    double best = fs[0];
    for (double f : fs)
        if (std::fabs(std::log(f / 250.0)) < std::fabs(std::log(best / 250.0)))
            best = f;
    return best;
}

struct Progress {
    void (*fn)(void *, double);
    void *ctx;
    void operator()(double x) const
    {
        if (fn)
            fn(ctx, x);
    }
};

}  // namespace

extern "C" {

// A STOP FROM ITS LAYERS (pipe_layers.compose): the pipe's dimensions carried from where it
// is drawn to NV_PS_REF_HZ by the rank's halving
static double ps_carry(double at_hz, double halve)
{
    if (at_hz <= 0.0 || at_hz == NV_PS_REF_HZ)
        return 1.0;
    const double semis = 12 * std::log2(at_hz / NV_PS_REF_HZ);
    return 1.0 / std::pow(0.5, semis / halve);
}

void nv_ps_compose_flue(const NvFluePipe *p, const NvRankScale *r, double pressure, NvFlueStop *o)
{
    // (a straight-line scale: the pipe's diameter against the line's at its pitch scales the line --
    //  pipe_layers.compose; a pipe with none leaves the line as it is)
    const bool line = r->n_line >= 2;
    double lk = 1.0;
    if (line && p->d > 0) {
        int i = r->n_line - 2;
        for (int j = 0; j + 1 < r->n_line; j++)
            if (p->at_hz <= r->line_hz[j + 1]) {
                i = j;
                break;
            }
        const double da = r->line_d[i], fa = r->line_hz[i], db = r->line_d[i + 1], fb = r->line_hz[i + 1];
        lk = p->d / (db + (da - db) * (1.0 / p->at_hz - 1.0 / fb) / (1.0 / fa - 1.0 / fb));
    }
    const double k = !line && p->d > 0 ? ps_carry(p->at_hz, r->halve) : 1.0;
    *o = NvFlueStop{};
    o->d_c = line ? 0.0 : k != 1.0 ? p->d * k : p->d;
    o->halve = r->halve;
    o->mouth = p->mouth;
    o->cutup = p->cutup;
    o->flue = p->flue;
    o->pressure = pressure;
    o->end = p->end;
    o->chim_l = p->chim_l;
    o->chim_r = p->chim_r;
    o->taper = p->taper;
    o->wood = p->wood;
    o->offset = p->offset;
    o->sat = p->sat;
    o->voice_lower = r->voice_lower;
    o->morph = p->morph;
    o->harmonic_from = r->harmonic_from;
    o->mouths = p->mouths;
    o->vent = p->vent;
    o->mouths_from = r->mouths_from;
    o->jet = p->jet;
    o->nicks = p->nicks;
    o->bridge = p->bridge;
    o->roll_own = p->roll_own;
    o->roll = p->roll;
    o->ising = p->ising;
    o->windway_min = p->windway_min;
    o->jet_phase = p->jet_phase;
    o->lip = p->lip;
    o->ears = p->ears;
    o->beard = p->beard;
    o->chimney_from = r->chimney_from;
    o->d_min = lk != 1.0 ? r->d_min * lk : r->d_min;
    o->n_line = r->n_line;
    o->n_ww = r->n_ww;
    for (int i = 0; i < 4; i++)
        o->line_d[i] = lk != 1.0 ? r->line_d[i] * lk : r->line_d[i], o->line_hz[i] = r->line_hz[i];
    for (int i = 0; i < 3; i++)
        o->ww_hz[i] = r->ww_hz[i], o->ww_m[i] = r->ww_m[i];
}

void nv_ps_compose_reed(const NvReedPipe *p, const NvRankScale *r, double pressure, NvReedStop *o)
{
    const double k = ps_carry(p->at_hz, r->halve);
    *o = NvReedStop{};
    o->form = p->form;
    o->length = p->length;
    o->a_top_c = k != 1.0 ? p->a_top * k : p->a_top;
    o->a_in_c = k != 1.0 ? p->a_in * k : p->a_in;
    o->a_cyl_c = k != 1.0 ? p->a_cyl * k : p->a_cyl;
    o->halve = r->halve;
    o->pressure = pressure;
    o->harmonic_from = r->harmonic_from;
    o->tune_to = p->tune_to;
    o->st_hilaire = p->st_hilaire;
    o->tongue_tune = p->tongue_tune;
    o->beat = p->beat;
    o->tongue_scale = p->tongue_scale;
    o->tune_tongue = p->tune_tongue;
    o->untuned = p->untuned;
}

// STEP 1, THE PIPE (organ_construct.voice_pipe)
int nv_pb_voice_flue(const NvFluePipe *p, const NvRankScale *r, double pressure, double f0, const NvFlueStop *ref,
                     NvPipeVoice *o)
{
    auto t0 = std::chrono::steady_clock::now();
    NvFlueStop s;
    nv_ps_compose_flue(p, r, pressure, &s);
    *o = NvPipeVoice{};
    Geo g = geometry(s, f0);
    vd guess;
    if (s.morph && ref)
        guess = flue_morph(s, *ref, f0);
    Steady st = flue_steady(s, f0, 0, guess.empty() ? nullptr : &guess);
    o->ok = st.sounding() && st.lvl > -100 ? 1 : 0;
    o->played_hz = st.fr, o->level_db = st.lvl;
    for (int k = 0; k < NH && k < 32; k++)
        o->db[k] = k < (int)st.db.size() ? st.db[k] : -300.0;
    o->radius = g.a, o->mouth_w = g.B, o->cutup_h = g.W, o->flue_h = g.h, o->foot_p = g.p;
    o->seconds = std::chrono::duration<double>(std::chrono::steady_clock::now() - t0).count();
    return o->ok;
}

int nv_pb_voice_reed(const NvReedPipe *p, const NvRankScale *r, double pressure, double f0, NvPipeVoice *o)
{
    auto t0 = std::chrono::steady_clock::now();
    NvReedStop s;
    nv_ps_compose_reed(p, r, pressure, &s);
    *o = NvPipeVoice{};
    ReedTone t = reed_tuned(s, f0, 0.8);
    o->ok = t.lvl > -100 ? 1 : 0;
    o->played_hz = t.fr, o->level_db = t.lvl, o->closed = t.closed;
    for (int k = 0; k < NH && k < 32; k++)
        o->db[k] = k < (int)t.db.size() ? t.db[k] : -300.0;
    const double k = std::pow(0.5, 12 * std::log2(f0 / NV_PS_REF_HZ) / s.halve);
    o->radius = (s.form == NV_PS_CONE ? s.a_top_c : s.a_cyl_c) * k;
    o->foot_p = s.pressure;
    o->seconds = std::chrono::duration<double>(std::chrono::steady_clock::now() - t0).count();
    return o->ok;
}

// STEP 2, THE RANK (organ_construct.rank_plan)
// ---- the rank at its level (organ_construct.level_rank, figure for figure) ----
static double pb_blend_db(double a, double b, double w)
{
    if (w <= 0.0)
        return b;
    if (w >= 1.0)
        return a;
    return std::pow(std::max(a, 1e-12), w) * std::pow(std::max(b, 1e-12), 1.0 - w);
}

// organ_construct.blend: the table at f, anchors' tables blended in dB along log f
static void pb_blend(const NvBakedStop *b, double f, double *g)
{
    const int n = b->n_pts;
    if (f <= b->pts_hz[0]) {
        std::copy(b->pts_g[0], b->pts_g[0] + 32, g);
        return;
    }
    if (f >= b->pts_hz[n - 1]) {
        std::copy(b->pts_g[n - 1], b->pts_g[n - 1] + 32, g);
        return;
    }
    for (int i = 0; i + 1 < n; i++) {
        const double fa = b->pts_hz[i], fb = b->pts_hz[i + 1];
        if (f <= fb) {
            const double w = std::log(fb / f) / std::log(fb / fa);
            for (int h = 0; h < 32; h++) {
                const double x = b->pts_g[i][h], y = b->pts_g[i + 1][h];
                g[h] = (x != 0.0 || y != 0.0) ? pb_blend_db(x, y, w) : 0.0;
            }
            return;
        }
    }
}

static double pb_table_db(const NvBakedStop *b, double f)
{
    double g[32], s = 0.0;
    pb_blend(b, f, g);
    for (double x : g)
        s += x * x;
    return 10.0 * std::log10(s + 1e-30);
}

// organ_construct.interp_db: linear in dB along log f, held past the ends (hz sorted)
static double pb_interp_db(const double *hz, const double *db, int n, double f)
{
    if (f <= hz[0])
        return db[0];
    if (f >= hz[n - 1])
        return db[n - 1];
    for (int i = 0; i + 1 < n; i++)
        if (f <= hz[i + 1]) {
            const double w = std::log(f / hz[i]) / std::log(hz[i + 1] / hz[i]);
            return db[i] + w * (db[i + 1] - db[i]);
        }
    return db[n - 1];
}

// Python's round(x, 1): the exact binary value correctly rounded (printf's is too)
static double pb_round1(double x)
{
    char buf[64];
    snprintf(buf, sizeof buf, "%.1f", x);
    return std::strtod(buf, nullptr);
}

// organ_construct.level_anchors
static int pb_level_anchors(const NvBakedStop *b, double *out)
{
    std::vector<double> a(b->pts_hz, b->pts_hz + b->n_pts);
    std::sort(a.begin(), a.end());
    const double *cand = b->lvl_hz;
    const int nc = b->n_lvl;
    const double cmin = *std::min_element(cand, cand + nc), cmax = *std::max_element(cand, cand + nc);
    for (double f : {cmin, cmax}) {
        bool far = true;
        for (double x : a)
            far = far && std::fabs(std::log2(f / x)) > 1 / 3.0;
        if (far && (int)a.size() < 8) {
            a.push_back(f);
            std::sort(a.begin(), a.end());
        }
    }
    while ((int)a.size() < 8) {
        // the widest gap (ties: Python's sort of (width, a, b) reversed -- the higher pair)
        size_t gi = 0;
        double gw = -1.0;
        for (size_t i = 0; i + 1 < a.size(); i++) {
            const double w = std::log2(a[i + 1] / a[i]);
            if (w > gw || (w == gw && (a[i] > a[gi] || (a[i] == a[gi] && a[i + 1] > a[gi + 1])))) {
                gw = w;
                gi = i;
            }
        }
        if (gw <= 1.0)
            break;
        const double lo = a[gi], hi = a[gi + 1], mid = std::sqrt(lo * hi);
        double f = cand[0];
        for (int i = 1; i < nc; i++)
            if (std::fabs(std::log(cand[i] / mid)) < std::fabs(std::log(f / mid)))
                f = cand[i];
        if (!(lo < f && f < hi) || std::min(std::log2(f / lo), std::log2(hi / f)) < 1 / 3.0)
            f = mid;
        a.push_back(pb_round1(f));
        std::sort(a.begin(), a.end());
    }
    std::copy(a.begin(), a.end(), out);
    return (int)a.size();
}

void nv_pb_table_at(const NvBakedStop *t, double f, double *g)
{
    pb_blend(t, f, g);
}

int nv_pb_level_rank(const NvBakedStop *bare, double ratio, const int *keys, int nkeys, const double *reg_hz,
                     const double *reg_db, int nreg, NvBakedStop *out, double *moved)
{
    if (!bare || !out || bare->n_pts < 1 || bare->n_lvl < 1 || nkeys < 1)
        return 0;
    const NvBakedStop b = *bare;                // (out may be bare)
    const double *lh = b.lvl_hz, *ld = b.lvl_db;
    const int nl = b.n_lvl;
    auto delta = [&](double f) { return pb_interp_db(lh, ld, nl, f) - pb_table_db(&b, f); };
    double ref = 0.0;
    for (int i = 0; i < nkeys; i++)
        ref += delta(261.63 * ratio * std::pow(2.0, (keys[i] - 60) / 12.0));
    ref /= nkeys;
    double anc[8];
    const int n = pb_level_anchors(&b, anc);
    *out = b;
    out->n_pts = n;
    for (int i = 0; i < n; i++) {
        double g[32];
        pb_blend(&b, anc[i], g);
        const double d = delta(anc[i]) - ref + (nreg > 0 ? pb_interp_db(reg_hz, reg_db, nreg, anc[i]) : 0.0);
        const double s = std::pow(10.0, d / 20.0);
        out->pts_hz[i] = anc[i];
        for (int h = 0; h < 32; h++)
            out->pts_g[i][h] = g[h] * s;
        if (moved)
            moved[i] = d;
    }
    return n;
}

int nv_pb_balance_flue(const NvFluePipe *pipe, const NvRankScale *rank, double pressure, double ratio,
                       const NvFlueStop *ref, double *db, const volatile int *cancel)
{
    NvFlueStop s;
    nv_ps_compose_flue(pipe, rank, pressure, &s);
    vd fs;
    for (int k : {48, 60, 72})
        fs.push_back(261.63 * ratio * std::pow(2.0, (k - 60) / 12.0));
    struct Open {
        Open() { g_toe_open = true; }
        ~Open() { g_toe_open = false; }
    } open;
    // (from where the bake's levels start -- the written C nearest 250 Hz -- the pipe followed
    //  by continuation, not re-found cold: a harmonic flute's break would lose it)
    vd cs;
    for (int k : WRITTEN)
        if (261.63 * ratio * std::pow(2.0, (k - 60) / 12.0) >= 16.0)
            cs.push_back(261.63 * ratio * std::pow(2.0, (k - 60) / 12.0));
    const double start = nearest_250(cs);
    vd g0;
    if (s.morph && ref)
        g0 = flue_morph(s, *ref, start);
    Table tab = flue_sweep(s, std::min(fs.front(), start) * 0.97, std::max(fs.back(), start) * 1.03, start,
                           g0.empty() ? nullptr : &g0, cancel);
    if (tab.empty())
        return 0;
    double pw = 0.0;
    for (double f : fs)
        pw += std::pow(10.0, at(tab, f).lvl / 10.0);
    *db = 10.0 * std::log10(pw / fs.size());
    return 1;
}

int nv_pb_balance_reed(const NvReedPipe *pipe, const NvRankScale *rank, double pressure, double ratio, double *db)
{
    NvReedStop s;
    nv_ps_compose_reed(pipe, rank, pressure, &s);
    double pw = 0.0;
    for (int k : {48, 60, 72})
        pw += std::pow(10.0, reed_tuned(s, 261.63 * ratio * std::pow(2.0, (k - 60) / 12.0), 0.8).lvl / 10.0);
    *db = 10.0 * std::log10(pw / 3.0);
    return 1;
}

int nv_pb_rank_anchors(const NvRankPlace *pl, double *hz, int max)
{
    const int lo = pl->lo || pl->hi ? pl->lo : 36, hi = pl->lo || pl->hi ? pl->hi : 96;
    const double ratio = pl->ratio > 0.0 ? pl->ratio : 1.0;
    int n = 0, last = -1;
    for (int k = lo; k <= hi; k++)
        if (k % 12 == 0) {
            if (n >= max)
                return -1;                      // (more anchors than a baked stop holds: refused)
            hz[n++] = 440.0 * std::pow(2.0, (k - 69) / 12.0) * ratio, last = k;
        }
    if (last != hi) {
        if (n >= max)
            return -1;
        hz[n++] = 440.0 * std::pow(2.0, (hi - 69) / 12.0) * ratio;
    }
    return n;
}

int nv_pb_bake_flue_rank(const NvFluePipe *p, const NvRankScale *r, double pressure, const NvRankPlace *pl,
                         const NvFlueStop *ref, double ref_cycles, double ref_exp, NvBakedStop *out,
                         void (*progress)(void *, double), void *ctx, const volatile int *cancel)
{
    NvFlueStop s;
    nv_ps_compose_flue(p, r, pressure, &s);
    double a[8];
    const int n = nv_pb_rank_anchors(pl, a, 8);
    if (n < 1) {
        *out = NvBakedStop{};
        return 0;
    }
    const int sp = pl->speech == NV_PB_SPEECH_ONSET ? 1 : pl->speech == NV_PB_SPEECH_MODES ? 2 : 0;
    return nv_ps_bake_flue(&s, pl->ratio > 0.0 ? pl->ratio : 1.0, a, n, sp, ref, ref_cycles, ref_exp, out, progress,
                           ctx, cancel);
}

int nv_pb_bake_reed_rank(const NvReedPipe *p, const NvRankScale *r, double pressure, const NvRankPlace *pl,
                         NvBakedStop *out, void (*progress)(void *, double), void *ctx, const volatile int *cancel)
{
    NvReedStop s;
    nv_ps_compose_reed(p, r, pressure, &s);
    double a[8];
    const int n = nv_pb_rank_anchors(pl, a, 8);
    if (n < 1) {
        *out = NvBakedStop{};
        return 0;
    }
    return nv_ps_bake_reed(&s, pl->ratio > 0.0 ? pl->ratio : 1.0, a, n, out, progress, ctx, cancel);
}

void nv_ps_impedance(const double *f, int n, const double *secs, int nsec, int end, double end_l, double end_a,
                     double *out)
{
    std::vector<Sec> ss;
    for (int i = 0; i < nsec; i++)
        ss.push_back(Sec{secs[3 * i], secs[3 * i + 1], secs[3 * i + 2]});
    End e{end, end_l, end_a};
    for (int i = 0; i < n; i++) {
        cx z = impedance(f[i], ss, e);
        out[2 * i] = z.real();
        out[2 * i + 1] = z.imag();
    }
}

int nv_ps_flue_steady(const NvFlueStop *s, double f0, double pressure, const double *guess, double *fr,
                      double *cost, double *lvl, double *db, double *sol, double *L)
{
    vd g;
    if (guess)
        g.assign(guess, guess + 2 * NH);
    Steady r = flue_steady(*s, f0, pressure, guess ? &g : nullptr);
    *fr = r.fr, *cost = r.cost, *lvl = r.lvl, *L = r.L;
    for (int k = 0; k < NH; k++)
        db[k] = r.db[k];
    for (int k = 0; k < 2 * NH; k++)
        sol[k] = r.x[k];
    return r.sounding() ? 1 : 0;
}

void nv_ps_reed_tone(const NvReedStop *s, double f0, double secs, double *fr, double *db, double *lvl,
                     double *closed)
{
    ReedTone r = reed_tuned(*s, f0, secs);
    *fr = r.fr, *lvl = r.lvl, *closed = r.closed;
    for (int k = 0; k < NH; k++)
        db[k] = r.db[k];
}

// a flue's speech at f0 from its cold steady solution (fluepipe_sim.onset +
// speech_fit, nfit 3): the rises of h1..h4 (s), cycles, exponent, the played Hz
void nv_ps_flue_speech(const NvFlueStop *s, double f0, double dt, double *rises, double *cycles, double *exp,
                       double *fr)
{
    Steady st = flue_steady(*s, f0, 0, nullptr);
    vd tt;
    std::vector<vd> env;
    flue_onset(*s, f0, st, std::max(0.5, 60.0 / f0), tt, env, *fr, 100, 16, 256, 1e-3, dt);
    SpeechFit sf = speech_fit(tt, env, *fr, 3);
    for (int k = 0; k < 4; k++)
        rises[k] = k < (int)sf.rises.size() ? sf.rises[k] : NAN;
    *cycles = sf.cycles;
    *exp = sf.exp;
}

// organ_bake.simulate (a flue), wind_response and organ_levels.simulate
// (two references: a narrow pipe is reached from mref's solution, a "modes" speech scaled
//  from sref's -- organ_bake's principal and the organ's reference class: GM 19's the same
//  stop, Audsley's not)
static int bake_flue2(const NvFlueStop *sp, double ratio, const double *anchors, int n_anch, int speech,
                      const NvFlueStop *mref, const NvFlueStop *sref, double ref_cycles, double ref_exp,
                      NvBakedStop *out, void (*progress)(void *, double), void *ctx, const volatile int *cancel)
{
    auto t0 = std::chrono::steady_clock::now();
    Progress prog{progress, ctx};
    const NvFlueStop &s = *sp;
    std::memset(out, 0, sizeof *out);
    vd anc(anchors, anchors + std::min(n_anch, 8));
    vd keys_hz;
    for (int i = 0; i < 6; i++)
        keys_hz.push_back(key_hz(ratio, 36 + 12 * i));
    double lo = INFINITY, hi = 0;
    for (double f : anc)
        lo = std::min(lo, f), hi = std::max(hi, f);
    for (double f : keys_hz)
        lo = std::min(lo, f), hi = std::max(hi, f);
    double start = nearest_250(anc);
    vd g0;
    if (s.morph && mref)
        g0 = flue_morph(s, *mref, start);
    prog(0.05);
    Table tab = flue_sweep(s, lo * 0.97, hi * 1.03, start, g0.empty() ? nullptr : &g0, cancel);
    if (tab.empty() || (cancel && *cancel))
        return 0;
    prog(0.35);
    double top = table_top(tab);
    out->n_pts = (int)anc.size();
    for (size_t i = 0; i < anc.size(); i++) {
        out->pts_hz[i] = anc[i];
        const Steady &st = at(tab, std::min(anc[i], top));
        for (int k = 0; k < NH; k++)
            out->pts_g[i][k] = std::round(std::pow(10.0, st.db[k] / 20.0) * 1e5) / 1e5;
    }
    vd cyc, exps;
    if (speech == 2 && sref) {
        for (double f0 : keys_hz) {
            if (f0 > top * 1.01)
                continue;
            auto mp = mode_times(*sref, f0), mf = mode_times(s, f0);
            if (!mp.count(1) || !mf.count(1))
                continue;
            cyc.push_back(ref_cycles * mf[1].first / mp[1].first);
            out->cyc_hz[out->n_cyc] = f0;
            auto tau_exp = [](const std::map<int, std::pair<double, double>> &mt) {
                vd x, y;
                for (auto &kv : mt)
                    if (kv.first <= 5) {
                        x.push_back(std::log((double)kv.first));
                        y.push_back(std::log(kv.second.second / mt.at(1).second));
                    }
                if (x.size() < 2)
                    return 0.0;
                double sl, ic;
                line_fit(x, y, sl, ic);
                return -sl;
            };
            double ep = tau_exp(mp);
            exps.push_back(ref_exp * (ep > 0 ? tau_exp(mf) / ep : 1.0));
            out->cyc_all[out->n_cyc] = cyc.back(), out->exp_all[out->n_cyc++] = exps.back();
        }
    } else if (speech == 1) {
        for (double f0 : keys_hz) {
            if (f0 > top * 1.01)
                continue;
            if (cancel && *cancel)
                return 0;
            const Steady &st = at(tab, f0);
            vd tt;
            std::vector<vd> env;
            double fr;
            // (the carried jet's top pipes speak: the wind's rise and 250 periods there -- organ_bake.simulate)
            const double osecs = s.jet ? std::min(std::max(0.5, 60.0 / f0), 0.08 + 250.0 / f0) : std::max(0.5, 60.0 / f0);
            flue_onset(s, f0, st, osecs, tt, env, fr);
            SpeechFit sf = speech_fit(tt, env, fr, 3);
            if (sf.wobble > SETTLED_WOBBLE) {
                if (std::getenv("NV_PS_DEBUG"))
                    std::fprintf(stderr, "    speech %.1f Hz: not settled (%.0f %%)\n", f0, 100 * sf.wobble);
                continue;
            }
            cyc.push_back((sf.rises[0] / 0.608 - SPEECH_FLOOR_S) * fr);
            exps.push_back(sf.exp);
            out->cyc_hz[out->n_cyc] = f0, out->cyc_all[out->n_cyc] = cyc.back(), out->exp_all[out->n_cyc++] = sf.exp;
            if (std::getenv("NV_PS_DEBUG"))
                std::fprintf(stderr, "    speech %.1f Hz (table's %.1f): %.1f cycles, exp %.2f\n", f0, st.fr, cyc.back(),
                             exps.back());
        }
    }
    out->cycles = cyc.empty() ? NAN : median(cyc);
    out->exp = exps.empty() ? NAN : median(exps);
    prog(0.55);
    // the levels over written C1..C7 and the wind at C2..C6: one sweep from
    // the pitch nearest 250 Hz among them (organ_levels' and wind_response's
    // sweeps start there; the wind's compass lies inside the levels')
    vd fs;
    for (int k : WRITTEN) {
        double f = key_hz(ratio, k);
        if (f >= 16.0)
            fs.push_back(f);
    }
    double lstart = nearest_250(fs);
    vd lg0;                 // (a narrow string reached from the principal here too: organ_bake._sweep)
    if (s.morph && mref)
        lg0 = flue_morph(s, *mref, lstart);
    Table lt = flue_sweep(s, fs.front() * 0.97, fs.back() * 1.03, lstart, lg0.empty() ? nullptr : &lg0, cancel);
    if (lt.empty() || (cancel && *cancel))
        return 0;
    double ltop = table_top(lt);
    out->n_lvl = (int)fs.size();
    for (size_t i = 0; i < fs.size(); i++) {
        out->lvl_hz[i] = fs[i];
        out->lvl_db[i] = at(lt, std::min(fs[i], ltop)).lvl;
    }
    prog(0.75);
    vd wa, wb, lf, ld;
    for (int k : WIND_KEYS) {
        double f = key_hz(ratio, k);
        if (f > ltop * 1.01)
            continue;
        if (cancel && *cancel)
            return 0;
        double a, b, draw;
        if (flue_pressure(s, f, lt, a, b, draw)) {
            wa.push_back(a), wb.push_back(b);
            lf.push_back(std::log(f / 261.6)), ld.push_back(std::log(draw));
        }
    }
    if (!wa.empty()) {
        out->wind_a = median(wa);
        out->wind_b = median(wb);
        double e, l0;
        line_fit(lf, ld, e, l0);
        out->draw_exp = e;
        out->draw_at_unit = std::exp(l0);
    }
    prog(1.0);
    out->ok = 1;
    out->seconds = std::chrono::duration<double>(std::chrono::steady_clock::now() - t0).count();
    return 1;
}

int nv_ps_bake_flue(const NvFlueStop *sp, double ratio, const double *anchors, int n_anch, int speech,
                    const NvFlueStop *ref, double ref_cycles, double ref_exp, NvBakedStop *out,
                    void (*progress)(void *, double), void *ctx, const volatile int *cancel)
{
    return bake_flue2(sp, ratio, anchors, n_anch, speech, ref, ref, ref_cycles, ref_exp, out, progress, ctx, cancel);
}

int nv_ps_bake_flue2(const NvFlueStop *sp, double ratio, const double *anchors, int n_anch, int speech,
                     const NvFlueStop *mref, const NvFlueStop *sref, double ref_cycles, double ref_exp,
                     NvBakedStop *out, void (*progress)(void *, double), void *ctx, const volatile int *cancel)
{
    return bake_flue2(sp, ratio, anchors, n_anch, speech, mref, sref, ref_cycles, ref_exp, out, progress, ctx, cancel);
}

// organ_bake._reed, wind_response and organ_levels.simulate for a reed
int nv_ps_bake_reed(const NvReedStop *sp, double ratio, const double *anchors, int n_anch, NvBakedStop *out,
                    void (*progress)(void *, double), void *ctx, const volatile int *cancel)
{
    auto t0 = std::chrono::steady_clock::now();
    Progress prog{progress, ctx};
    const NvReedStop &s = *sp;
    std::memset(out, 0, sizeof *out);
    int na = std::min(n_anch, 8);
    out->n_pts = na;
    for (int i = 0; i < na; i++) {
        if (cancel && *cancel)
            return 0;
        double a = anchors[i], f = a;
        ReedTone r = reed_tuned(s, f, 0.8);
        while (r.lvl < -100 && f > 60) {
            f /= std::pow(2.0, 1 / 12.0);
            r = reed_tuned(s, f, 0.8);
        }
        out->pts_hz[i] = a;
        for (int k = 0; k < NH; k++)
            out->pts_g[i][k] = std::round(std::pow(10.0, r.db[k] / 20.0) * 1e5) / 1e5;
        prog(0.3 * (i + 1) / na);
    }
    vd cyc, exps;
    for (int i = 0; i < 6; i++) {
        double f0 = key_hz(ratio, 36 + 12 * i);
        if (f0 > 4200)
            continue;
        if (cancel && *cancel)
            return 0;
        ReedTone r = reed_tuned(s, f0, 0.6);
        if (r.lvl < -100)
            continue;
        vd tt;
        std::vector<vd> env;
        double fp;
        reed_envelopes(r.s, f0, std::max(0.4, 40.0 / f0), tt, env, fp);
        SpeechFit sf = speech_fit(tt, env, fp, 3);
        if (!(std::isfinite(sf.cycles) && sf.cycles > 0))
            continue;
        cyc.push_back((sf.rises[0] / 0.608 - SPEECH_FLOOR_S) * fp);
        exps.push_back(sf.exp);
        out->cyc_hz[out->n_cyc] = f0, out->cyc_all[out->n_cyc] = cyc.back(), out->exp_all[out->n_cyc++] = sf.exp;
    }
    out->cycles = cyc.empty() ? NAN : median(cyc);
    out->exp = exps.empty() ? NAN : median(exps);
    prog(0.5);
    int nl = 0;
    double last = NAN;
    for (int k : WRITTEN) {
        double f = key_hz(ratio, k);
        if (f < 16.0)
            continue;
        if (cancel && *cancel)
            return 0;
        double lvl = reed_tuned(s, f, 0.8).lvl;
        if (lvl < -100)
            lvl = last;
        if (!std::isnan(lvl)) {
            out->lvl_hz[nl] = f;
            out->lvl_db[nl] = lvl;
            nl++;
            last = lvl;
        }
    }
    out->n_lvl = nl;
    prog(0.7);
    vd wa, wb, lf, ld;
    for (int k : WIND_KEYS) {
        double f = key_hz(ratio, k);
        if (f > 4200)
            continue;
        if (cancel && *cancel)
            return 0;
        double a, b, draw;
        if (reed_pressure(s, f, a, b, draw)) {
            wa.push_back(a), wb.push_back(b);
            lf.push_back(std::log(f / 261.6)), ld.push_back(std::log(draw));
        }
    }
    if (!wa.empty()) {
        out->wind_a = median(wa);
        out->wind_b = median(wb);
        double e, l0;
        line_fit(lf, ld, e, l0);
        out->draw_exp = e;
        out->draw_at_unit = std::exp(l0);
    }
    prog(1.0);
    out->ok = 1;
    out->seconds = std::chrono::duration<double>(std::chrono::steady_clock::now() - t0).count();
    return 1;
}

}  // extern "C"
