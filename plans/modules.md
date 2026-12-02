# Module Definitions

> These are the module definitions **as implemented**. They were written before coding and updated as the design changed; each change is listed in [docs/design_log.md](../docs/design_log.md).
> Source: [src/iq_receiver.cpp](../src/iq_receiver.cpp) and [src/iq_receiver.h](../src/iq_receiver.h). Bit-exact reference: [model/iq_model.py](../model/iq_model.py).

## Run parameters (shared by all modules)

| Name | Type | Meaning |
|---|---|---|
| `phase_inc` | u32 | NCO increment Δ = round(f0/fs · 2³²) |
| `avg_log2m` | u5 | averaging length M = 2^avg_log2m (0–16) |
| `settle` | u16 | decimated samples discarded after each filter reset (≥ 16 required, 24 recommended) |
| `num_points` | u16 | measurement points per run |

Derived values: L = (settle + M) · 128 ADC samples per point. The FIR produces settle + M outputs per point.

**Sequencing.** All filter states (CIC, FIR, averager) reset at the start of every point. The NCO phase starts at 0 when the run starts and runs continuously through the whole run. Each module counts points itself, so no control tokens are needed.

---

## M2 `nco`: numerically controlled oscillator

- **Function:** phase accumulator φ[n+1] = φ[n] + Δ (mod 2³²), with sin = LUT[φ ≫ 20] and cos = LUT[(φ ≫ 20) + 1024].
- **Out:** `hls::stream<nco_tok_t>` carrying {cos, sin} as s16, one token per ADC sample.
- **Storage:** `SINE_LUT[4096]` (s16, round(32767·sin)) in ROM. It uses 4 BRAM18 for 2 reads per clock.
- **Timing:** II = 1, run length = num_points · L.

## M3 `mixer`: complex down-conversion, 2 channels

- **In:** `s_axis_adc` (AXI4-Stream, 32 bits: `[15:0]` ch0, `[31:16]` ch1, signed) and the NCO stream.
- **Function:** I_c = round(x_c·cos / 2¹⁰), Q_c = round(−x_c·sin / 2¹⁰), with round-half-up. Output is s22. Sets clip flag bit c if x_c = +32767 or −32768 anywhere in the point.
- **Out:** `hls::stream<mix_tok_t>` carrying 4 lanes of s22 {I0, Q0, I1, Q1}, plus `hls::stream<ap_uint<2>>` carrying clip flags (1 per point) directly to the packer.
- **Timing:** II = 1 over one flattened loop for the whole run, so the ADC stream never stalls between points. There are 4 16×16 multipliers. csynth reports 6 DSPs for the module, because the 48-bit run length (samples/point × points) is also computed with DSPs.

## M4 `cic_decim`: CIC decimator, N = 4, R = 64

- **In/Out:** 4 lanes of s22 at fs → 4 lanes of s24 at fs/64 (`cic_tok_t`).
- **Function:** pipelined integrators i₁[t] = i₁[t−1] + m[t], i_k[t] = i_k[t−1] + i_{k−1}[t−1]. The output is sampled at t mod 64 = 63, followed by 4 combs c_k = c_{k−1} − c_{k−1}[−1]. Output = round(c₄ / 2²²). Registers are s46: 22 + 4·log₂64 bits, so wrap-around is exact. The gain is 2²⁴ / 2²² = 4.
- **Timing:** II = 1, 4 lanes in parallel, no multipliers.

## M5 `fir_comp`: CIC compensation FIR, 32 taps, decimate by 2

- **In/Out:** 4 lanes of s24 at fs/64 → 4 lanes of s24 at fs/128 (`fir_tok_t`), plus a saturation flag (1 per point).
- **Function:** y[m] = round(Σₖ h[k]·z[2m+1−k] / 2¹⁷), saturated to s24. h is Q1.17, Σh = 2¹⁷ (DC gain exactly 1), designed by [model/gen_tables.py](../model/gen_tables.py). The passband is flat to ±0.03 dB up to 0.05·fs/64, with −25 dB at the output Nyquist and < −57 dB beyond 0.3·fs/64.
- **Timing:** one output per 128 input clocks is needed. The MAC loop takes 32 cycles at II = 1 with 4 lanes in parallel, giving about 48 cycles per output. **Folding** therefore uses 4 DSPs instead of 128.

## M6 `averager`: coherent averaging (lock-in integration)

- **In/Out:** 4 lanes of s24 → `avg_tok_t` with 4 lanes of s32, once per point.
- **Function:** discard `settle` samples, sum the next M (48-bit accumulators), then Y = round(sum · 2⁸ / M), using a variable shift. The 8 extra fraction bits keep the noise reduction from averaging.
- **Timing:** II = 1 at the low rate.

## M7 `cordic_stage` / `cordic_vec`: magnitude and phase

- **In/Out:** `avg_tok_t` → `pol_tok_t` {mag u32 ×2, phase s16 ×2}.
- **Function:** vectoring CORDIC, 16 iterations, 4 guard bits, s38 datapath. It first pre-rotates by π if x < 0. Magnitude is multiplied by 1/K = 159188 / 2¹⁸. Phase is a 32-bit binary angle rounded to Q1.15 in units of π.
- **Timing:** two instances (`COR_CH` unrolled). The loop is not pipelined (33 cycles), because it runs once per point.

## M8 `packer`: result record

- **Out:** `m_axis_result` (AXI4-Stream, 32 bits), 4 words per point, with TLAST on word 3:

| Word | Content |
|---|---|
| 0 | `[31:16]` point index, `[15:0]` flags: bit0 clip ch0, bit1 clip ch1, bit2 FIR saturation |
| 1 | mag_ref (u32), amplitude = mag / 16383.5 ADC counts |
| 2 | mag_meas (u32) |
| 3 | `[31:16]` phase_ref, `[15:0]` phase_meas (s16, Q1.15 × π rad) |

## Inter-module FIFOs

| Stream | Width | Depth | Rate |
|---|---|---|---|
| s_lo (NCO → mixer) | 32 | 4 | fs |
| s_mix | 4×22 | 4 | fs |
| s_cic | 4×24 | 4 | fs/64 |
| s_fir | 4×24 | 4 | fs/128 |
| s_avg | 4×32 | 2 | 1 per point |
| s_pol | 96 | 2 | 1 per point |
| s_clip (mixer → packer) | 2 | 16 | 1 per point |
| s_sat (FIR → packer) | 1 | 16 | 1 per point |

The flag FIFOs bypass several processes, so they are 16 deep. That is enough for many points in flight, because a point is at least (settle + 1)·128 clocks long.

**What if the input arrives faster than it can be consumed?** It can't. Every sample-rate stage runs at II = 1, and the slow stages finish each output well within their 64- or 128-clock budget. TREADY on `s_axis_adc` therefore stays high in steady state. RTL co-simulation confirms this: 9,320 cycles for 9,216 samples.
