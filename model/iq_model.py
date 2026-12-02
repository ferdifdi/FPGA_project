"""Golden models of the two-channel digital I/Q receiver.

Two models are provided:

* ``run_fixed``  -- bit-exact model of the HLS design (integer arithmetic that
  mirrors every rounding, wrap-around and saturation in ``src/iq_receiver.cpp``).
  The HLS C-simulation output must match it word for word.
* ``run_float``  -- the same signal chain in float64 with an ideal NCO and
  unquantised FIR taps. It isolates filter effects from quantisation effects.

For a clean tone x[n] = a*cos(2*pi*f0*n + phi) with f0 equal to the NCO
frequency, both models converge to Y = (a/2) * exp(j*phi).

Stream layout (shared by the models, the stimulus files and the HLS code):
one run = ``num_points`` measurement points; each point consumes
``(settle + 2**log2m) * 128`` samples per channel. Filter state is reset at
the start of every point. The NCO phase runs continuously from 0 over the run.
"""
import numpy as np

try:
    from . import params as P
    from . import gen_tables as T
except ImportError:
    import params as P
    import gen_tables as T

SINE_LUT = T.sine_lut()
FIR_Q = T.fir_fixed()
FIR_F = T.fir_float()
CORDIC_ATAN = T.cordic_atan()
CORDIC_KINV = T.cordic_kinv()


# ------------------------------------------------------------------ helpers
def wrap(v, bits):
    """Two's-complement wrap of an int64 array (or Python int) to `bits` bits."""
    half = 1 << (bits - 1)
    mask = (1 << bits) - 1
    if isinstance(v, np.ndarray):
        return ((v + half) & mask) - half
    return ((int(v) + half) & mask) - half


def rshift_round(v, s):
    """Round-half-up arithmetic right shift: floor((v + 2^(s-1)) / 2^s)."""
    return (v + (1 << (s - 1))) >> s


def samples_per_point(settle, log2m):
    return (settle + (1 << log2m)) * P.DECIM_TOTAL


def phase_inc_for(f_norm):
    """NCO phase increment for a frequency given in cycles/sample (f0/fs)."""
    return int(round(f_norm * 2**P.PHASE_BITS)) & 0xFFFFFFFF


# ------------------------------------------------------- fixed-point stages
def nco(phase_inc, n_total):
    g = np.arange(n_total, dtype=np.uint64)
    phase = (g * np.uint64(phase_inc)) & np.uint64(0xFFFFFFFF)
    addr = (phase >> np.uint64(P.PHASE_BITS - P.LUT_ADDR_BITS)).astype(np.int64)
    size = 1 << P.LUT_ADDR_BITS
    sin = SINE_LUT[addr]
    cos = SINE_LUT[(addr + size // 4) & (size - 1)]
    return cos, sin


def mixer(x, cos, sin):
    x = x.astype(np.int64)
    i = rshift_round(x * cos, P.MIX_SHIFT)
    q = rshift_round(-(x * sin), P.MIX_SHIFT)
    return wrap(i, P.MIX_BITS), wrap(q, P.MIX_BITS)


def cic(m):
    """CIC decimator for one point of one lane (state reset at the start).

    Integrators are pipelined: stage k adds the *previous* output of stage k-1,
        i1[t] = i1[t-1] + m[t]
        ik[t] = ik[t-1] + i(k-1)[t-1],   k = 2..4
    The integrator output is sampled when (t mod R) == R-1, followed by
    N comb stages c_k[j] = c_(k-1)[j] - c_(k-1)[j-1] at the low rate.
    Wrap-around (mod 2^42) is exact for a CIC, so int64 overflow is harmless.
    """
    def delayed(a):
        return np.concatenate(([0], a[:-1]))

    acc = np.cumsum(m.astype(np.int64))
    for _ in range(P.CIC_N - 1):
        acc = np.cumsum(delayed(acc))
    v = wrap(acc[P.CIC_R - 1::P.CIC_R], P.CIC_REG_BITS)
    for _ in range(P.CIC_N):
        v = wrap(v - delayed(v), P.CIC_REG_BITS)
    return wrap(rshift_round(v, P.CIC_OUT_SHIFT), P.CIC_OUT_BITS)


def fir(z):
    """32-tap FIR, decimate by 2; output m uses inputs up to index 2m+1."""
    acc = np.convolve(z.astype(np.int64), FIR_Q)[:len(z)][1::P.FIR_DECIM]
    y = rshift_round(acc, P.FIR_COEF_FRAC)
    lo, hi = -(1 << (P.FIR_OUT_BITS - 1)), (1 << (P.FIR_OUT_BITS - 1)) - 1
    sat = bool(np.any((y < lo) | (y > hi)))
    return np.clip(y, lo, hi), sat


def averager(y, settle, log2m):
    s = int(np.sum(y[settle:settle + (1 << log2m)]))
    if log2m <= P.AVG_FRAC:
        return s << (P.AVG_FRAC - log2m)
    return rshift_round(s, log2m - P.AVG_FRAC)


def cordic(xi, yi):
    """Vectoring CORDIC. Returns (magnitude, phase) as (uint32, int16 Q1.15*pi)."""
    x = int(xi) << P.CORDIC_GUARD
    y = int(yi) << P.CORDIC_GUARD
    z = 0
    if x < 0:                       # pre-rotate by pi into the right half-plane
        x, y, z = -x, -y, -(1 << 31)
    for i in range(P.CORDIC_ITERS):
        a = int(CORDIC_ATAN[i])
        if y >= 0:
            x, y, z = x + (y >> i), y - (x >> i), z + a
        else:
            x, y, z = x - (y >> i), y + (x >> i), z - a
        z = wrap(z, 32)
    mag = rshift_round(x * CORDIC_KINV, P.CORDIC_KINV_FRAC + P.CORDIC_GUARD)
    mag = min(max(mag, 0), 0xFFFFFFFF)
    ph = wrap(rshift_round(z, 32 - P.PHASE_OUT_BITS), P.PHASE_OUT_BITS)
    return mag, ph


# --------------------------------------------------------------- full models
def pack_record(idx, flags, mag0, mag1, ph0, ph1):
    return [((idx & 0xFFFF) << 16) | (flags & 0xFFFF),
            mag0 & 0xFFFFFFFF,
            mag1 & 0xFFFFFFFF,
            ((ph0 & 0xFFFF) << 16) | (ph1 & 0xFFFF)]


def unpack_records(words):
    """Inverse of the output stream format -> list of dicts (physical units)."""
    words = [int(w) for w in words]
    out = []
    for k in range(0, len(words) - 3, 4):
        w0, w1, w2, w3 = words[k:k + 4]
        ph0 = wrap(w3 >> 16, 16)
        ph1 = wrap(w3 & 0xFFFF, 16)
        out.append(dict(idx=w0 >> 16, flags=w0 & 0xFFFF,
                        mag_ref=w1, mag_meas=w2, ph_ref=ph0, ph_meas=ph1))
    return out


def to_physical(rec):
    """Convert one record to amplitude (ADC counts) and phase (rad)."""
    a0 = rec["mag_ref"] / P.A_SCALE
    a1 = rec["mag_meas"] / P.A_SCALE
    p0 = rec["ph_ref"] * np.pi / 2**15
    p1 = rec["ph_meas"] * np.pi / 2**15
    return a0, p0, a1, p1


def run_fixed(x0, x1, phase_inc, log2m, settle, num_points, return_stages=False):
    """Bit-exact model of the IP. Returns the output word list (4 per point)."""
    L = samples_per_point(settle, log2m)
    n_total = L * num_points
    assert len(x0) >= n_total and len(x1) >= n_total
    cos, sin = nco(phase_inc, n_total)
    words, stages = [], []
    for p in range(num_points):
        sl = slice(p * L, (p + 1) * L)
        flags = 0
        ys, st = [], {}
        for ch, x in enumerate((x0, x1)):
            xs = np.asarray(x[sl], dtype=np.int64)
            if np.any((xs == 32767) | (xs == -32768)):
                flags |= 1 << ch                      # ADC clipping flag
            mi, mq = mixer(xs, cos[sl], sin[sl])
            ci, cq = cic(mi), cic(mq)
            fi, si = fir(ci)
            fq, sq = fir(cq)
            if si or sq:
                flags |= 1 << 2                       # FIR saturation flag
            Yi = averager(fi, settle, log2m)
            Yq = averager(fq, settle, log2m)
            ys.append((Yi, Yq))
            if return_stages:
                st[ch] = dict(mix=(mi, mq), cic=(ci, cq), fir=(fi, fq), Y=(Yi, Yq))
        (m0, p0), (m1, p1) = cordic(*ys[0]), cordic(*ys[1])
        words += pack_record(p, flags, m0, m1, p0, p1)
        stages.append(dict(st, Y=ys))
    if return_stages:
        return words, stages
    return words


def run_float(x0, x1, phase_inc, log2m, settle, num_points):
    """Floating-point reference. Returns complex Y[point, ch] in ADC counts,
    normalised so that a tone a*cos(.. + phi) gives (a/2) e^{j phi}."""
    L = samples_per_point(settle, log2m)
    n_total = L * num_points
    g = np.arange(n_total, dtype=np.uint64)
    theta = 2 * np.pi * ((g * np.uint64(phase_inc)) & np.uint64(0xFFFFFFFF)).astype(float) / 2**32
    lo = np.exp(-1j * theta)
    b = np.ones(P.CIC_R)
    for _ in range(P.CIC_N - 1):
        b = np.convolve(b, np.ones(P.CIC_R))
    b = b / P.CIC_R**P.CIC_N
    M = 1 << log2m
    Y = np.zeros((num_points, 2), dtype=complex)
    from scipy.signal import fftconvolve
    for p in range(num_points):
        sl = slice(p * L, (p + 1) * L)
        for ch, x in enumerate((x0, x1)):
            m = np.asarray(x[sl], dtype=float) * lo[sl]
            m = np.concatenate((np.zeros(P.CIC_N - 1), m[:-(P.CIC_N - 1)]))  # pipeline delay
            c = fftconvolve(m, b)[:L][P.CIC_R - 1::P.CIC_R]
            f = np.convolve(c, FIR_F)[:len(c)][1::P.FIR_DECIM]
            Y[p, ch] = f[settle:settle + M].mean()
    return Y


# ------------------------------------------------------------------ stimulus
def make_stimulus(points, f_tone, settle, log2m, noise_std=0.0, seed=0, phase_noise=None):
    """Two-channel int16 ADC stream.

    points : list of dicts with keys a0, phi0, a1, phi1 (counts, rad); the tone
             parameters change at each point boundary.
    f_tone : tone frequency in cycles/sample (may differ from the NCO).
    noise_std : std of additive white Gaussian noise (ADC counts), per channel.
    """
    rng = np.random.default_rng(seed)
    L = samples_per_point(settle, log2m)
    n = np.arange(L * len(points))
    x = [np.empty(len(n)), np.empty(len(n))]
    for p, pt in enumerate(points):
        sl = slice(p * L, (p + 1) * L)
        arg = 2 * np.pi * f_tone * n[sl]
        x[0][sl] = pt["a0"] * np.cos(arg + pt["phi0"])
        x[1][sl] = pt["a1"] * np.cos(arg + pt["phi1"])
    out = []
    for xc in x:
        if noise_std > 0:
            xc = xc + rng.normal(0.0, noise_std, len(xc))
        out.append(np.clip(np.round(xc), -32768, 32767).astype(np.int64))
    return out[0], out[1]
