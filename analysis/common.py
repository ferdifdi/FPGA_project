"""Shared helpers for the analysis scripts."""
import os
import sys

import numpy as np

ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
sys.path.insert(0, ROOT)
RESULTS = os.path.join(ROOT, "results")
os.makedirs(RESULTS, exist_ok=True)

import matplotlib            # noqa: E402
matplotlib.use("Agg")
import matplotlib.pyplot as plt   # noqa: E402,F401

from model import iq_model as M   # noqa: E402,F401
from model import params as P     # noqa: E402,F401
from model import gen_tables as T  # noqa: E402,F401

FS = 250e6                       # ADC sample rate assumed for timing numbers
F0 = 23.4375e6                   # default IF (NCO frequency)


def chain_weights(settle, log2m):
    """Weights w[n] such that Y = sum_n w[n] * m[n] for the whole chain
    (CIC -> FIR -> average), where m[n] is the mixer output of one point.
    sum(w) = 1 (unity DC gain)."""
    M_ = 1 << log2m
    L = (settle + M_) * P.DECIM_TOTAL
    h = T.fir_float()
    # weights on CIC outputs c[j]
    n_cic = 2 * (settle + M_)
    u = np.zeros(n_cic)
    for m in range(settle, settle + M_):
        for k in range(P.FIR_TAPS):
            j = 2 * m + 1 - k
            if 0 <= j < n_cic:
                u[j] += h[k] / M_
    # CIC impulse response (boxcar^4) incl. the pipelined-integrator delay
    b = np.ones(P.CIC_R)
    for _ in range(P.CIC_N - 1):
        b = np.convolve(b, np.ones(P.CIC_R))
    b /= P.CIC_R ** P.CIC_N
    w = np.zeros(L)
    for j in np.nonzero(u)[0]:
        end = P.CIC_R * j + P.CIC_R - 1 - (P.CIC_N - 1)   # newest sample used
        idx = end - np.arange(len(b))
        ok = idx >= 0
        np.add.at(w, idx[ok], u[j] * b[ok])
    return w


def kappa(settle, log2m):
    """Noise-bandwidth factor: kappa = N * sum(w^2), N = 128*M (=1 for a boxcar)."""
    w = chain_weights(settle, log2m)
    N = P.DECIM_TOTAL * (1 << log2m)
    return N * np.sum(w ** 2) / np.sum(w) ** 2


def sigma_theory(snr_lin, settle, log2m):
    """Std (rad, and relative amplitude) of ONE channel's phase for a tone with
    per-sample SNR = a^2 / (2 sigma^2):  sigma_theta = sqrt(kappa / (N * SNR))."""
    N = P.DECIM_TOTAL * (1 << log2m)
    return np.sqrt(kappa(settle, log2m) / (N * snr_lin))


def phase_floor_ratio():
    """Deterministic phase floor of the ratio angle(H) (rad) from the IP's output
    format: Q1.15 phase quantisation (uniform, LSB = pi/2^15) plus the residual
    angle of a CORDIC_ITERS-iteration CORDIC (~uniform within +/-atan(2^-(n-1))),
    for each of the two channels."""
    lsb = np.pi / 2**(P.PHASE_OUT_BITS - 1)
    res = np.arctan(2.0 ** -(P.CORDIC_ITERS - 1))
    return np.sqrt(2 * (lsb**2 / 12 + res**2 / 3))


def point_time(settle, log2m, fs=FS):
    return (settle + (1 << log2m)) * P.DECIM_TOTAL / fs


def md_table(header, rows):
    s = "| " + " | ".join(header) + " |\n|" + "---|" * len(header) + "\n"
    for r in rows:
        s += "| " + " | ".join(str(v) for v in r) + " |\n"
    return s
