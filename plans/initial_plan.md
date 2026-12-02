# Initial Plan: FPGA Digital I/Q Receiver for Antenna Measurement

> **Historical document.** This is the graded initial plan, kept unchanged. The design as built is described in the [README](../README.md). Every difference from this plan is listed with its reason in [docs/design_log.md](../docs/design_log.md). The main differences are: 22-bit mixer instead of 18-bit; standard HLS control registers instead of the custom `CTRL`/`STATUS`/`POINT_ACK` map; no wait-per-point mode; magnitude as an unsigned integer with a fixed scale instead of Q16.16; and synthesis for xczu9eg because no RFSoC device files were available.

## 1. Project Team

| Name | NetID |
|---|---|
| Ferdi Fadillah | ff2364 |
| Marizsa Rahima Indra | mri3585 |

**Repository:** https://github.com/ferdifdi/FPGA_project

---

## 2. IP Definition

### 2.1 What the IP does

The IP is a **two-channel digital I/Q (lock-in) receiver** for antenna and RF measurement. A signal generator transmits a continuous-wave (CW) tone at frequency `f0`. The IP digitizes two inputs:

- **Reference channel (ch0):** a coupled sample of the transmitted tone.
- **Measurement channel (ch1):** the signal received by the antenna under test (AUT).

For each measurement point, the IP outputs the **complex amplitude** (magnitude and phase) of the tone on both channels. The PS then computes the transfer ratio:

```
H = Y_meas / Y_ref      ->   |H| (dB) and angle(H) (degrees)
```

Taking the ratio of the two channels cancels source amplitude and phase drift. Repeating the measurement while a turntable rotates the AUT gives the **radiation pattern**. Sweeping `f0` gives **S21 versus frequency**. This is the core signal path of a vector network analyzer (VNA) or antenna-range receiver.

**Domain:** RF / antenna metrology. The project's goal beyond the course is an IMEKO 2027 contribution on the measurement uncertainty of this receiver.

**Validation approach (simulation-first).** We have no access to an antenna range or RF instruments. The receiver will therefore be validated in simulation:

- **Synthetic signals** with known amplitude, phase and SNR.
- An **emulated antenna measurement**: ADC samples are generated from an analytic antenna pattern model while the antenna is "rotated" in software, and the pattern recovered by the IP is compared with the true pattern.

Antenna measurement is the target application, not the experiment itself. If an RFSoC board becomes available, an optional **DAC→ADC loopback test** (the board generates its own tone, sent through a cable and optional step attenuator) will check the design on real hardware without external instruments.

### 2.2 Interaction with the PS and peripherals

| Direction | Interface | Content |
|---|---|---|
| ADC → IP | AXI4-Stream (`s_axis_adc`) | 2 real samples per clock: `tdata[31:0] = {ch1[15:0], ch0[15:0]}`, signed 16-bit. In simulation (the primary flow) they come from the Python stimulus generator. In the optional hardware test they come from the RFSoC ADCs in DAC→ADC loopback. |
| PS → IP | AXI4-Lite (`s_axi_ctrl`) | Configuration and control registers: NCO frequency, averaging length, settling length, number of points, start. |
| IP → PS | AXI4-Stream (`m_axis_result`) → AXI DMA → DDR | One 4-word result record per measurement point. |
| IP → PS | AXI4-Lite status register | `busy`, `done`, overflow flags. |

**Operating sequence**

1. The PS writes the configuration registers and sets `CTRL.start`.
2. For each of `NUM_POINTS` points, the IP:
   1. resets the filter state,
   2. discards `SETTLE` decimated samples (the filter transient),
   3. coherently averages the next `M` decimated samples, and
   4. emits one result record.
3. The IP asserts `STATUS.done`.
4. Between points, the PS can rotate the turntable or retune the source. A per-point handshake is included for this.

### 2.3 Mathematical operations

Notation: `x_c[n]` is the ADC sample of channel `c ∈ {0,1}`, `fs` is the ADC sample rate (target 250 MSa/s), and `f0` is the intermediate frequency (IF) of the tone.

**(a) Numerically controlled oscillator (NCO).** This is a 32-bit phase accumulator followed by a sine/cosine look-up table (LUT):

```
Δ        = round(f0 / fs · 2^32)            # phase increment (register)
φ[n+1]   = (φ[n] + Δ) mod 2^32
cos_n    = LUT_cos[ φ[n] >> 20 ]            # 12-bit address, 16-bit output
sin_n    = LUT_sin[ φ[n] >> 20 ]
```

**(b) Complex mixing (down-conversion to baseband).** One NCO is shared by both channels, so the two channels are phase-coherent by construction.

```
I_c[n] =  x_c[n] · cos_n
Q_c[n] = -x_c[n] · sin_n
```

**(c) CIC decimation.** A cascaded integrator–comb (CIC) filter with N = 4 stages and decimation factor R = 64 is applied to each of the 4 real streams (I0, Q0, I1, Q1):

```
integrators (rate fs):    y_k[n] = y_k[n-1] + y_{k-1}[n],     k = 1..N
decimate by R
combs (rate fs/R):        z_k[m] = z_{k-1}[m] - z_{k-1}[m-1], k = 1..N
bit growth = N·log2(R) = 24 bits  ->  18-bit input needs 42-bit registers
```

**(d) FIR compensation and decimation by 2.** A 32-tap symmetric FIR filter corrects the CIC passband droop and further rejects the 2·f0 mixing image:

```
v[m] = Σ_{k=0}^{31} h[k] · z[2m - k]
```

The output rate is fs/128 (≈ 1.95 MSa/s at fs = 250 MSa/s).

**(e) Coherent averaging (lock-in integration).** After discarding `SETTLE` samples:

```
Y_c = (1/M) · Σ_{m=0}^{M-1} ( v_I,c[m] + j·v_Q,c[m] ),    M = 2^k, k = 0..16
```

Averaging M samples reduces the noise variance by a factor of M. This trade-off between measurement speed and uncertainty is the main subject of the evaluation.

**(f) CORDIC vectoring (magnitude and phase).** A CORDIC unit with 16 iterations in vectoring mode computes:

```
A_c = sqrt(Re(Y_c)^2 + Im(Y_c)^2)     # CORDIC gain K ≈ 1.6468 corrected by a constant multiply
θ_c = atan2(Im(Y_c), Re(Y_c))
```

**Golden model (Python, floating-point reference).** A bit-accurate fixed-point version will mirror the HLS data types.

```python
import numpy as np
from scipy.signal import lfilter

def iq_receiver(x0, x1, f0, fs, R=64, N=4, h=None, settle=32, M=1024):
    n   = np.arange(len(x0))
    lo  = np.exp(-1j * 2*np.pi * f0/fs * n)
    out = []
    for x in (x0, x1):
        bb = x * lo                                   # (b) mixing
        for _ in range(N): bb = np.cumsum(bb)         # (c) CIC integrators
        bb = bb[::R]                                  #     decimate
        for _ in range(N): bb = np.diff(bb, prepend=0)#     combs
        bb = bb / R**N
        bb = lfilter(h, 1, bb)[::2]                   # (d) FIR + decim-by-2
        Y  = bb[settle:settle+M].mean()               # (e) coherent average
        out.append((abs(Y), np.angle(Y)))             # (f) magnitude / phase
    (A_ref, th_ref), (A_meas, th_meas) = out
    return A_meas/A_ref, th_meas - th_ref             # PS-side ratio H
```

### 2.4 Why these operations suit hardware acceleration

- **Sustained sample-rate throughput.** At 250 MSa/s on 2 channels, mixing, CIC filtering and FIR filtering need roughly 5 GOPs/s of multiply-accumulate and add operations. The ARM Cortex-A53 on the PS cannot sustain this in real time. It would have to capture blocks and process them offline, leaving gaps between blocks.
- **Gap-free averaging lowers measurement uncertainty.** The hardware processes every sample, so the averaging time per point is used fully. A CPU's capture-then-process approach wastes most of the acquisition time. For a pattern measurement of 360 angles × 201 frequencies (about 72,000 points), time per point directly sets the total measurement time.
- **Highly parallel and regular.** There are 4 independent real streams (I/Q × 2 channels) with identical filters. They map naturally onto parallel pipelines, each with initiation interval (II) = 1.
- **Phase coherence and determinism.** Both channels share one NCO and run in lock-step with fixed latency. Inter-channel phase error therefore comes only from the analog front end, not from software timing.
- **Analyzable fixed-point precision.** Bit widths are explicit, so quantization noise can be modeled and included in the uncertainty budget. This is required for a metrology result.

---

## 3. IP Architecture

### 3.1 Top-level dataflow

```
                       AXI4-Lite (config / status)
                                 │
                       ┌─────────▼─────────┐
                       │ M1  Control &     │── per-point config tokens ─┐
                       │     Sequencer     │                            │
                       └─────────┬─────────┘                            │
                                 │ phase inc Δ, reset                   │
                       ┌─────────▼─────────┐                            │
                       │ M2  NCO           │── cos/sin (16b) ──┐        │
                       └───────────────────┘                   │        │
 s_axis_adc            ┌───────────────────┐                   │        │
 {ch1,ch0} ───────────►│ M3  Mixer (×2 ch) │◄──────────────────┘        │
                       └─────────┬─────────┘                            │
                         I0,Q0,I1,Q1 (18b, rate fs)                     │
                       ┌─────────▼─────────┐                            │
                       │ M4  CIC decim ×4  │  R=64, N=4                 │
                       └─────────┬─────────┘                            │
                           (rate fs/64)                                 │
                       ┌─────────▼─────────┐                            │
                       │ M5  FIR comp. ×4  │  32 taps, ↓2               │
                       └─────────┬─────────┘                            │
                           (rate fs/128)                                │
                       ┌─────────▼─────────┐                            │
                       │ M6  Coherent      │◄── SETTLE, M ──────────────┘
                       │     Averager ×2   │
                       └─────────┬─────────┘
                           Y0, Y1 (complex, once per point)
                       ┌─────────▼─────────┐
                       │ M7  CORDIC ×2     │  vectoring, 16 iter
                       └─────────┬─────────┘
                       ┌─────────▼─────────┐
                       │ M8  Result Packer │──► m_axis_result ──► DMA ──► DDR
                       └───────────────────┘
```

### 3.2 Sub-modules

| # | Module | Function | Rate / target |
|---|---|---|---|
| M1 | **Control & Sequencer** | Holds the AXI4-Lite register file. Steps through `NUM_POINTS` measurement points and issues a config token (Δ, `SETTLE`, `M`, point index) and a filter reset at the start of each point. Raises `done`. | Control rate |
| M2 | **NCO** | 32-bit phase accumulator and cos/sin LUT (4096 × 16-bit, in BRAM). | 1 sample/clk, II = 1 |
| M3 | **Mixer** | 4 real multiplies per clock: ch0/ch1 × cos/sin. Rounds products to 18 bits. | II = 1, 4 DSP slices |
| M4 | **CIC Decimator** | 4 identical instances (I0, Q0, I1, Q1). N = 4, R = 64, 42-bit accumulators. Uses no multipliers. | Input II = 1, output every 64 clocks |
| M5 | **FIR Compensation** | 4 instances. 32-tap symmetric FIR with decimation by 2. Coefficients are in ROM. Because the input arrives only every 64 clocks, one multiplier can be time-shared across the taps. | Low rate, folded MAC |
| M6 | **Coherent Averager** | Per channel: discards `SETTLE` samples, accumulates M complex samples, then scales by 1/M (a shift, since M = 2^k). | Low rate |
| M7 | **CORDIC** | Vectoring mode, 16 iterations, outputs magnitude and phase. One instance per channel. | Once per point (latency is not critical) |
| M8 | **Result Packer** | Formats the 4-word result record and drives `m_axis_result` with `TLAST` at the end of each record. | Once per point |

### 3.3 Interfaces

**External interfaces**

*AXI4-Lite register map (`s_axi_ctrl`)*

| Offset | Name | Bits | Description |
|---|---|---|---|
| 0x00 | `CTRL` | [0] start, [1] soft reset, [2] wait-per-point mode | Control |
| 0x04 | `STATUS` | [0] busy, [1] done, [2] point_ready, [3] cic_overflow | Status (read-only) |
| 0x08 | `PHASE_INC` | 32 | NCO phase increment Δ |
| 0x0C | `AVG_LOG2M` | 5 | log2 of averaging length M (0–16) |
| 0x10 | `SETTLE` | 16 | Number of decimated samples discarded per point |
| 0x14 | `NUM_POINTS` | 16 | Number of measurement points per run |
| 0x18 | `POINT_ACK` | [0] | The PS writes 1 to start the next point in wait-per-point mode (e.g., after the turntable has moved). |

*`s_axis_adc` (AXI4-Stream in):* `tdata` is 32 bits, `{ch1[15:0], ch0[15:0]}`, signed. `tvalid`/`tready` follow the standard handshake. The IP is designed for II = 1, so it never applies back-pressure in steady state. A sticky `STATUS` bit records any overflow.

*`m_axis_result` (AXI4-Stream out):* 4 × 32-bit words per point, with `tlast` on word 3:

| Word | Content |
|---|---|
| 0 | `[31:16]` point index, `[15:0]` flags (overflow, saturation) |
| 1 | `A_ref`: unsigned fixed-point magnitude, Q16.16 |
| 2 | `A_meas`: unsigned fixed-point magnitude, Q16.16 |
| 3 | `[31:16]` θ_ref, `[15:0]` θ_meas: signed Q1.15 in units of π rad |

**Internal interfaces**

Every module-to-module link is an **`hls::stream` FIFO** inside an HLS `DATAFLOW` region:

- **M3 → M4:** 4 streams of `ap_fixed<18,…>`, one sample per clock.
- **M4 → M5 → M6:** the same 4 streams at the decimated rates.
- **M1 → M2/M6:** a small config-token stream, one token per point.
- **M6 → M7 → M8:** one `complex<ap_fixed<32,…>>` token per channel per point.

The rate drops by 64× after M4, so FIFOs after the CIC filters can be shallow (depth 2–4). Back-pressure from the DMA only affects M8 and the FIFO in front of it, and it never stalls the sample-rate front end within one point.

### 3.4 Use of existing AMD IP

AMD provides the **DDS Compiler**, **CIC Compiler**, **FIR Compiler**, and **CORDIC** IP cores, which could replace M2, M4, M5 and M7. We plan to write these modules in HLS first. This gives full control over fixed-point bit widths, which is needed for the quantization-noise part of the uncertainty analysis, and keeps the C-simulation bit-exact against the Python model. We will compare resource use against the AMD cores and switch to them if they are clearly better or if schedule pressure requires it.

### 3.5 Why this modularization

- **Testability.** Each module has a scalar or stream-level Python counterpart (NCO → `np.exp`, CIC → `cumsum`/`diff`, FIR → `lfilter`, CORDIC → `np.abs`/`np.angle`). Each module can be verified bit-exactly on its own before integration.
- **Separation by rate.** M2–M4 run at the full sample rate and must reach II = 1. M5–M8 run 64× to 128× slower and can time-share hardware. Splitting at the decimation boundary lets each side be optimized differently.
- **Parallelism.** In DATAFLOW, all modules run concurrently as a pipeline. Within a module, the 4 I/Q streams are processed in parallel.
- **Incremental development.** The path is NCO + mixer → add CIC → add FIR → add averager + CORDIC → add sequencer + AXI wrappers. Each step produces a runnable design that can be compared with the golden model.
- **Reuse for the measurement study.** Bit widths of the mixer, CIC and FIR stages, and the averaging length M, can be changed independently. This makes it easy to measure how each one contributes to amplitude and phase uncertainty.

---

## 4. Evaluation Plan (summary)

| Aspect | Method / target |
|---|---|
| Functional correctness | HLS C-simulation vs fixed-point Python model: **bit-exact**. Vs floating-point model: amplitude error < 0.01 dB, phase error < 0.1°. |
| Test signals | Single tone at several IFs, two-channel known gain/phase offset, additive white Gaussian noise at multiple SNRs, near-full-scale input (overflow check), `f0` near band edges. |
| Emulated antenna measurement | The Python stimulus generator models an AUT with an analytic pattern (e.g., half-wave dipole and a cos^q horn approximation). For each angle θ it scales the measurement channel by the pattern's complex gain G(θ), adds noise, and streams the samples to the IP. The recovered pattern \|H(θ)\| and ∠H(θ) are compared with G(θ). |
| Hardware check (optional) | If an RFSoC board is available: DAC→ADC loopback through a cable and an optional step attenuator. Measured attenuation and phase changes are compared with the expected values. No external instruments are needed. |
| Measurement metrics | Amplitude and phase standard deviation vs M, dynamic range, quantization-noise contribution per stage. |
| Performance | II = 1 at the input, target clock ≥ 250 MHz. Time per measurement point = (SETTLE + M) · 128 / fs. Also report latency, DSP/BRAM/LUT utilization, and a comparison to a NumPy implementation on the PS. |
