# Design Log: Changes from the Initial Plan

The [initial plan](../plans/initial_plan.md) is kept as the graded, historical document. This log records every place where the implemented design differs from it, and why. The [README](../README.md) describes the design as built and is authoritative.

| # | Area | Initial plan | As built | Why |
|---|---|---|---|---|
| 1 | Mixer output width | 18 bits (`>> 14`), CIC registers 42 bits | **22 bits (`>> 10`), CIC registers 46 bits** | See [§1](#1-mixer-widened-from-18-to-22-bits-measured-not-guessed). Small-signal error was dominated by mixer rounding. |
| 2 | Control and sequencer (M1) | Separate module with its own register file and a config-token stream to the other modules | The HLS `s_axilite` adapter is the register file. Each dataflow process receives the run parameters and keeps its own point and sample counters. | A token stream would add a FIFO and a process but no capability. With scalar arguments, the DATAFLOW region contains only process calls. |
| 3 | Register map | Custom `CTRL`/`STATUS`/`POINT_ACK` registers | Standard HLS `ap_ctrl_hs` block (`CTRL` at 0x00: start/done/idle) plus 4 argument registers (see README) | Uses the generated driver and the standard handshake. Status flags travel in each result record (word 0) instead of a sticky register. |
| 4 | Wait-per-point mode (`POINT_ACK`) | IP pauses between points until the PS acknowledges | Removed. For a turntable, the PS starts one run per angle (`num_points = 1`). For a frequency sweep or a continuous rotation, it starts a multi-point run. | Pausing inside a DATAFLOW region would need a back-channel from the PS into the middle of the pipeline. Starting one run per point gives the same behavior. |
| 5 | Magnitude output format | Q16.16 | Unsigned 32-bit integer with a fixed scale: **A = mag / 16383.5** ADC counts of tone amplitude | The scale follows from the bit widths (`A_SCALE` in [model/params.py](../model/params.py)). Calling it Q16.16 would have been misleading. |
| 6 | Mixer loop | Nested point/sample loop | **One flattened loop over the whole run** ([src/iq_receiver.cpp](../src/iq_receiver.cpp), `MIX_SAMPLE`) | The first synthesis showed the point loop was not flattened. That causes a pipeline drain of a few clocks between points, which would back-pressure an ADC stream that cannot stall. |
| 7 | Target device | RFSoC (ZU28DR/ZU48DR) | **xczu9eg-ffvb1156-2-e** (Zynq UltraScale+) | The RFSoC device files are not installed on the ECS server. ZU9EG has the same UltraScale+ programmable logic and the same −2 speed grade, so timing and resource numbers transfer. |
| 8 | Validation | Simulation first, optional RFSoC loopback | Simulation only: unit and system C-sim, RTL co-simulation, emulated pattern | No board was available in the project window. The loopback test remains future work. |
| 9 | FIR design method | Not specified | Window method (`firwin2`, Blackman) for an even-length type-II filter with inverse-CIC passband shaping | `firls` in SciPy only supports odd tap counts. 32 taps were kept for a symmetric, power-of-two delay line. |

## 1. Mixer widened from 18 to 22 bits (measured, not guessed)

In the first version (v1), the system-test scenario `phase_gain_sweep` failed its accuracy check at −60 dB (a 16-count tone with no noise). The IP was still bit-exact with the golden model. The error was a real fixed-point effect, measured against the float reference on the same samples:

| Version | Mixer bits | IP error at −60 dB, no noise (vs float) | `small_signal` scenario (−80 dBFS + 1 LSB noise) |
|---|---|---|---|
| v1 | 18 | 0.052 dB / 0.080° | 0.064 dB / 0.122° |
| **v2** | **22** | **0.0015 dB / 0.050°** | **0.0059 dB / 0.0099°** |

**Cause.** With a coherent tone and no noise, the mixer rounding error is periodic with the tone, so its DC component does not average away. Four extra mixer bits cost only 4 bits on each of the 16 CIC registers. The later bit-width sweep ([results/bitwidth_sweep.md](../results/bitwidth_sweep.md)) confirms that 22 bits is at the knee: going from 18 to 22 bits lowers the ratio error at −80 dBFS from 1.8e-2 to 2.6e-3 dB, while going to 26 bits gives only another factor of 2.

## 2. Things the analysis showed we do **not** need to change

- **NCO LUT address bits (12).** The phase truncation causes a 0.036° single-channel phase error. Both channels share the NCO, so this error cancels in the ratio H: the ratio error stays at about 0.0025° for 8 to 14 address bits.
- **CORDIC iterations (16).** 12 iterations would add about 0.02° to the ratio phase. With 16, the remaining floor of about 0.0025° is set by the 16-bit phase output word.
- **Averager fraction bits (8).** 4 bits would be enough. 8 bits cost nothing, because the accumulator is 48 bits anyway.
