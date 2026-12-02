# Testbench and Verification Plan

> Status: implemented. Every item below has a script and a committed result. Results are linked in the last column.

## Golden models

| Model | File | Purpose |
|---|---|---|
| Bit-exact fixed-point | `run_fixed` in [model/iq_model.py](../model/iq_model.py) | Mirrors every rounding, wrap-around and saturation in the HLS code. **Defines correct** for the IP: the HLS output must match it word for word. |
| Float64 reference | `run_float` in the same file | Same signal chain with an ideal NCO and unquantized FIR. Separates filter effects from fixed-point effects. |
| Analytic truth | the stimulus parameters | Amplitude and phase used to synthesize the tone. Used for end-to-end accuracy. |
| Noise theory | `sigma_theory` in [analysis/common.py](../analysis/common.py) | σ_θ = √(κ/(N·SNR)), with κ taken from the chain's impulse response. |

The constants come from one place: [model/params.py](../model/params.py). The tables (sine LUT, FIR taps, CORDIC angles) are generated into [src/iq_tables.h](../src/iq_tables.h) by [model/gen_tables.py](../model/gen_tables.py). The model and the C++ code therefore cannot use different coefficients.

## Correctness criteria

| Check | Criterion | Why this check |
|---|---|---|
| Module and system output vs fixed model | **Bit-exact** (0 mismatches) | The IP is deterministic integer arithmetic, so anything other than an exact match is a bug. |
| Ratio H vs float reference (same samples) | ≤ 0.01 dB / 0.1° (clean tones). Relaxed where the noise makes a single realization uncertain. | Bounds the error the fixed-point design adds. |
| Ratio H vs truth | Reported for information only | Also contains the ADC rounding of the synthetic stimulus. That rounding is correlated with a noiseless tone, so it does not average away. |
| Monte Carlo scatter vs theory | Ratio ≈ 1 | Shows the IP adds no excess noise. |
| Flags | Exact per point | Checks clip and saturation detection. |
| AXI-Stream framing | 4 words per point, TLAST on word 3, input fully consumed | Checks the interface contract. |

## Test levels

| Level | What | How | Result |
|---|---|---|---|
| 1. Unit (C-sim) | Each of nco, mixer, cic_decim, fir_comp, averager, cordic_vec on its own | [tests/tb_unit.cpp](../tests/tb_unit.cpp) with vectors from [tests/gen_unit_vectors.py](../tests/gen_unit_vectors.py): random full-range inputs, both clip codes, forced FIR saturation, 5 averaging lengths, 714 CORDIC points (axes, quadrants, ±2³¹, zero) | [results/unit_tests.log](../results/unit_tests.log) |
| 2. System (C-sim) | Full `iq_receiver` top level, 14 scenarios | [tests/tb_system.cpp](../tests/tb_system.cpp) driven by [tests/run_system_tests.py](../tests/run_system_tests.py) | [results/system_tests.md](../results/system_tests.md) |
| 3. RTL co-simulation | Synthesized Verilog in xsim | Same tb_system with 3 points (clean, noisy, clipping) and an expected-words file | [results/hls/cosim.rpt](../results/hls/cosim.rpt) |
| 4. Application | Emulated antenna pattern, 180 angles, source drift | [analysis/emulated_pattern.py](../analysis/emulated_pattern.py), HLS C-sim compared with the golden model and the truth | [results/emulated_pattern.md](../results/emulated_pattern.md) |
| 5. Uncertainty | Monte Carlo vs averaging length and SNR; per-stage bit-width sweep | [analysis/noise_vs_averaging.py](../analysis/noise_vs_averaging.py), [analysis/bitwidth_sweep.py](../analysis/bitwidth_sweep.py) | [results/noise_vs_averaging.md](../results/noise_vs_averaging.md), [results/bitwidth_sweep.md](../results/bitwidth_sweep.md) |

### System scenarios (level 2)
Typical tones; IF sweep at 1, 10, 50, 100 and 123 MHz (near Nyquist); phase in all four quadrants with gain ratios down to −60 dB; SNR 20 dB per sample; near full scale and clipping on each channel; source 2 kHz away from the NCO; −80 dBFS measurement channel; M = 1, 16 and 4096.

## Performance measurement

| Metric | Target | Where it is measured |
|---|---|---|
| Initiation interval of every sample-rate loop | 1 | csynth report |
| Clock | 250 MHz (4 ns) | csynth estimate and post-route timing (Vivado out-of-context implementation) |
| Sustained input rate | 1 sample per clock per channel | RTL co-simulation latency vs sample count |
| Resources | Small fraction of a ZU9EG | post-route utilization |
| Time per point | (settle + M)·128 / fs | Derived; checked by co-simulation latency |
| CPU comparison | — | [analysis/cpu_baseline.py](../analysis/cpu_baseline.py) |

Settling requirement: the error vs `settle` was measured with the model. The output is settled (to < 1e-4 dB) for settle ≥ 16, so 24 is the default.
