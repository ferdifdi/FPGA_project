"""Fixed-point parameters of the I/Q receiver.

This file is the single source of truth for the bit widths and constants.
`model/gen_tables.py` writes the matching C++ header `src/iq_params.h` from it,
so the HLS design and the Python golden model cannot drift apart.
"""

# --- Data path structure -------------------------------------------------
NUM_CH = 2                # ch0 = reference, ch1 = measurement (AUT)
ADC_BITS = 16             # signed ADC samples

# NCO
PHASE_BITS = 32           # phase accumulator width
LUT_ADDR_BITS = 12        # 4096-entry sine table
LUT_AMP = 32767           # table amplitude (signed 16-bit)

# Mixer: m = round(x * lut / 2^MIX_SHIFT)
MIX_SHIFT = 10                # v2: was 14 (18-bit output), see docs/design_log.md
MIX_BITS = 22

# CIC decimator
CIC_R = 64                # decimation factor
CIC_N = 4                 # number of integrator/comb stages
CIC_REG_BITS = MIX_BITS + CIC_N * 6     # 22 + 4*log2(64) = 46
CIC_OUT_SHIFT = 22        # mixer gain 2^4 * CIC gain 2^24 / 2^22 -> 24-bit output
CIC_OUT_BITS = 24

# FIR compensation filter (decimate by 2)
FIR_TAPS = 32
FIR_DECIM = 2
FIR_COEF_BITS = 18
FIR_COEF_FRAC = 17        # Q1.17, sum of taps = 2^17 (DC gain 1)
FIR_OUT_BITS = 24

DECIM_TOTAL = CIC_R * FIR_DECIM          # 128 ADC samples per FIR output

# Coherent averager: Y = round(sum * 2^AVG_FRAC / M), M = 2^avg_log2m
AVG_FRAC = 8
AVG_LOG2M_MAX = 16
Y_BITS = 32

# CORDIC (vectoring mode)
CORDIC_ITERS = 16
CORDIC_GUARD = 4          # extra fractional bits inside the CORDIC
CORDIC_KINV_FRAC = 18     # 1/K stored as Q0.18
PHASE_OUT_BITS = 16       # output phase: signed Q1.15 in units of pi

# Overall nominal gain from ADC amplitude a (counts) to magnitude output:
#   (1/2) * (LUT_AMP / 2^MIX_SHIFT) * 2^(CIC_N*log2 R - CIC_OUT_SHIFT) * 2^AVG_FRAC
A_SCALE = 0.5 * LUT_AMP / 2**MIX_SHIFT * 2**(CIC_N * 6 - CIC_OUT_SHIFT) * 2**AVG_FRAC
# = 16383.5 output LSB per ADC count of tone amplitude
