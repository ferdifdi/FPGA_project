# Literature Review and Research Gap

**Project:** FPGA Digital I/Q Receiver for Antenna Measurement
**Target venue:** IMEKO XXV World Congress 2027, Rimini, Italy. The extended abstract is due **15 Jan 2027**.

> **Status: preliminary.** This list comes from a first web search. Most entries were read only at abstract or summary level. Before citing any of them, open the full text and confirm the authors, year, venue and the numbers quoted here. Then run a systematic search on IEEE Xplore, ScienceDirect (*Measurement*), and ACTA IMEKO / IMEKO TC4 proceedings.

---

## 1. Related work

### A. FPGA digital lock-in amplifiers (DLIA)
These papers use the same core math as our IP: mixing with a reference, low-pass filtering, and amplitude/phase extraction.

| # | Paper | What they did | Limitation relevant to us |
|---|---|---|---|
| A1 | *Field-Programmable Gate Array (FPGA)-Based Lock-In Amplifier System with Signal Enhancement: A Comprehensive Review on the Design for Advanced Measurement Applications*, **Sensors (MDPI), 2025**. [doi:10.3390/s25020584](https://dx.doi.org/10.3390/s25020584) | A review of FPGA LIA architectures, including dual-phase designs that give amplitude and phase. | **Good starting point** for the related-work section. Use it to check what the review says is still open. |
| A2 | *Dual-Phase Lock-In Amplifier Based on FPGA for Low-Frequencies Experiments*. [PMC4813954](https://pmc.ncbi.nlm.nih.gov/articles/PMC4813954/) | A dual-phase DLIA on FPGA, benchmarked against a commercial SR830 lock-in. | **Low frequency only.** Single channel, so no reference/measurement ratio. |
| A3 | *FPGA-Based Digital Lock-in Amplifier With High-Precision Automatic Frequency Tracking*. [ResearchGate](https://www.researchgate.net/publication/342574977_FPGA-Based_Digital_Lock-in_Amplifier_With_High-Precision_Automatic_Frequency_Tracking) | Adds an FFT-based phase-locked loop to track the signal frequency, and reports amplitude error under different noise levels. | Low-frequency and single-channel. The focus is frequency tracking, not an uncertainty budget. |
| A4 | Wang, Shi, Wang, Cai (2022), *High-Performance Digital Lock-in Amplifier Module based on an Open-Source Platform*. [IEEE DataPort](https://ieee-dataport.org/documents/experimental-data-high-performance-digital-lock-amplifier-module-based-open-source) | A calibrated, open-source FPGA DLIA. Demonstrates phase-difference and thermal-noise measurements. | Not aimed at RF or antenna measurement. |
| A5 | *Development of a Low-Cost Accurate Phase Measurement System* (DLIA on FPGA). [ResearchGate](https://www.researchgate.net/publication/260589965_Development_of_a_Low-Cost_Accurate_Phase_Measurement_System) | Finds that **the low-pass filter dominates phase accuracy at low SNR, and the ADC dominates at high SNR**. | **Useful insight to build on.** It identifies the main error sources but does not separate the contribution of each fixed-point stage. |
| A6 | *A Wide-Band Digital Lock-In Amplifier and Its Application in Microfluidic Impedance Measurement*. [PMC6719078](https://www.ncbi.nlm.nih.gov/pmc/articles/PMC6719078/) | A wide-band DLIA for impedance measurement. | The application is impedance, not RF or antennas. |
| A7 | Galeski et al., *Application of FPGA based Lock-in amplifier for ultrasound…* [arXiv:2210.13221](https://arxiv.org/pdf/2210.13221) | An FPGA LIA that tracks the phase and amplitude of ultrasound echoes. | The application is ultrasound. |

### B. Low-cost VNA and SDR-based RF measurement

| # | Paper | What they did | Limitation relevant to us |
|---|---|---|---|
| B1 | *Software defined radio for vector network analysis: Configuration, characterization and calibration*, **Measurement (Elsevier)**. [ScienceDirect S0263224121013531](https://www.sciencedirect.com/science/article/abs/pii/S0263224121013531) | A portable VNA (30–850 MHz) built from a LimeSDR. | **The FPGA (Cyclone IV) mainly moves data to the PC**, and the DSP runs on the host. Published in a measurement journal, so it is a **key reference** for IMEKO. |
| B2 | *A Low-Cost Vector Network Analyzer based on Software-Defined Radio*. [IEEE Xplore 11180972](https://ieeexplore.ieee.org/document/11180972/) | A VNA based on a BladeRF SDR, with OSL calibration in scikit-rf. Reports < 0.13 dB magnitude error and phase deviation up to **12.3°** compared with an HP 8722D. | Processing runs on the host. **Phase error is large**, and there is no breakdown of where the error comes from. |
| B3 | *A Low-cost Vector Network Analyzer: Design and Realization*. [IEEE Xplore 8363957](https://ieeexplore.ieee.org/document/8363957/) | A VNA built around a DDS and an ARM processor. | Uses no FPGA signal processing. |
| B4 | *Low-cost VNA up to 6 GHz*, **Adv. Radio Sci., 19, 17–22, 2021**. [doi:10.5194/ars-19-17-2021](https://d-nb.info/1248310349/34) | A wide-band VNA (10 kHz–6 GHz) built from commercial off-the-shelf parts. | A hardware-centric design that does not analyze uncertainty from digital processing. |

### C. Antenna radiation pattern measurement systems

| # | Paper | What they did | Limitation relevant to us |
|---|---|---|---|
| C1 | Taygur et al. (2013), *Low-Cost FPGA Based Antenna Pattern Measurement System*. [ResearchGate](https://www.researchgate.net/publication/261273573_Low-Cost_FPGA_Based_Antenna_Pattern_Measurement_System) | An educational system: RF source, **logarithmic RF detector**, positioner, and FPGA control. | **Measures amplitude only (no phase).** The FPGA only does control and does **no signal processing**. |
| C2 | *A Low Cost Measurement System for Antenna Radiation Patterns with Logarithmic RF Detector*. [ResearchGate](https://www.researchgate.net/publication/335603473_A_Low_Cost_Measurement_System_for_Antenna_Radiation_Patterns_with_Logarithmic_RF_Detector) | An ADF4351 source with an AD8318 log detector, used in open air. | Amplitude only. The dynamic range is limited by the log detector. |
| C3 | *Development of a prototype antenna radiation pattern measurement system using Software-Defined Radio*, **HardwareX, 2025**. [doi:10.1016/j.ohx.2025.e00695](https://www.sciencedirect.com/science/article/pii/S2468067225000732) | An SDR with a stepper-motor turntable, controlled by a Raspberry Pi. Validated against manufacturer patterns. | **Processing runs on the host (Raspberry Pi).** The paper has no uncertainty analysis. |
| C4 | *Use of Software Defined Radio Receivers for Antenna Measurements* (book chapter). [ResearchGate](https://www.researchgate.net/publication/339645961_Use_of_Software_Defined_Radio_Receivers_for_Antenna_Measurements) | SDR receivers used for pattern reconstruction of dish and horn antennas. | Host-based processing. |
| C5 | Open-source antenna pattern system with bladeRF and 3-D-printed hardware (GRCon). [pubs.gnuradio.org](https://pubs.gnuradio.org/index.php/grcon/article/download/123/103) | Open-source, uses GNU Radio. | Host-based processing that is limited by the USB link. |

### D. Uncertainty and calibration of lock-in measurements (IMEKO)

| # | Paper | Relevance |
|---|---|---|
| D1 | *Calibration of lock-in amplifiers in the low-frequency range*, **IMEKO TC4 2019**. [PDF](https://www.imeko.org/publications/tc4-2019/IMEKO-TC4-2019-027.pdf) | An IMEKO paper on lock-in calibration. The uncertainty evaluation was still in progress (expected around 10⁻⁴). It shows that this topic fits IMEKO. |
| D2 | ACTA IMEKO 6(2), 2017, pp. 89–92. [PDF](https://acta.imeko.org/index.php/acta-imeko/article/download/IMEKO-ACTA-06%20(2017)-02-16/pdf) | Treats quantization as **negligible** and folds it into the general accuracy specifications. Our work will instead quantify it for each stage. |
| D3 | IMEKO TC4 / IWADC 2010, ADC measurement uncertainty. [PDF](https://www.imeko.org/publications/iwadc-2010/IMEKO-IWADC-2010-105.pdf) | An uncertainty budget for ADCs (offset, gain, quantization, DNL). We can extend this style of budget to the full digital signal chain. |

---

## 2. What is missing in existing work (research gap)

From the papers above, five gaps appear:

1. **FPGA lock-ins are mostly low-frequency and single-channel** (A2, A3, A6). They target sensors, impedance or ultrasound, **not RF or antenna measurement**.
2. **Low-cost RF and antenna systems either measure amplitude only or process on a host:**
   - Log-detector systems give **no phase** (C1, C2).
   - SDR systems stream data to a PC or Raspberry Pi and do the DSP there (B1, B2, C3, C5). The USB link limits throughput, and samples are lost between captures.
3. **No paper found has a per-stage uncertainty budget for the digital chain.** Papers report a final error (for example 0.13 dB / 12.3° in B2) or treat quantization as negligible (D2). Some identify the dominant error source qualitatively (A5), but **none breaks the uncertainty down by NCO, mixer, CIC, FIR and CORDIC bit widths**.
4. **The trade-off between measurement speed and uncertainty is not quantified** for antenna patterns. Total measurement time is (points × time per point), and the time per point is set by the averaging length M.
5. **Phase coherence between the two channels is rarely guaranteed by the architecture.** Host-based SDRs can have timing jitter or drift between channels.

---

## 3. What we can improve (our contribution)

| # | Improvement | Addresses gap | How we show it |
|---|---|---|---|
| **1** | **All DSP runs on the FPGA in real time, with no gaps.** NCO, mixing, filtering, averaging and CORDIC all run on-chip at the full ADC rate with II = 1. Every sample is used, and only one small result record per point goes to the CPU. | 2 | HLS synthesis report (II, clock). Compare time per point with a host-based (NumPy) version. |
| **2** | **Amplitude and phase from two phase-coherent channels.** Both channels share one NCO and run in lock-step. Taking the ratio cancels source drift. | 2, 5 | Inject a known inter-channel gain and phase offset in the testbench. Show that the error stays within the uncertainty bound. |
| **3** | **A per-stage fixed-point uncertainty budget (main contribution for IMEKO).** Quantify how bit widths in the NCO LUT, mixer, CIC, FIR and CORDIC affect amplitude and phase uncertainty. Combine them in a GUM-style budget. | 3 | Sweep the bit width of each stage in a bit-accurate Python model and the HLS C-simulation. Compare with analytical quantization-noise formulas. |
| **4** | **A model of measurement speed vs uncertainty.** Derive and verify σ_A and σ_θ as functions of averaging length M and SNR (expected ∝ 1/√M). Then estimate the total time for a full radiation pattern at a target uncertainty. | 4 | Monte-Carlo simulation over M and SNR. Compare theory, Python model and HLS. |
| **5** | **Open and reproducible.** Publish the HLS source, Python golden model, testbench and synthesis reports on GitHub. | — | The repository itself. |
| **6** | **Emulated antenna measurement.** Generate ADC samples from analytic antenna patterns (dipole, cos^q horn) for a virtual turntable sweep, and recover the pattern with the IP. | 2, 4 | Error between the recovered and true pattern, plotted against SNR and M. |
| *7 (optional)* | *Hardware check.* RFSoC DAC→ADC loopback through a cable and an optional step attenuator. Needs no antenna or external instruments. | 2 | Measured vs expected attenuation and phase. |

> **Scope note.** We have no access to an antenna range or RF instruments. The paper therefore presents antenna measurement as the **target application**. The contribution is the **receiver architecture and its uncertainty analysis**, validated by bit-accurate simulation and emulated pattern measurements. A measurement on a real antenna range is stated as future work.

### Proposed one-line contribution (for the abstract)
> *We present an FPGA-based, two-channel, phase-coherent digital I/Q receiver for antenna measurement that processes every ADC sample on-chip, together with a per-stage fixed-point uncertainty budget and a model of measurement speed versus uncertainty, which existing low-cost FPGA lock-in and SDR-based antenna systems do not provide. The receiver is validated by bit-accurate simulation and emulated radiation-pattern measurements.*

### Status of each contribution in this repository

| # | Status | Evidence |
|---|---|---|
| 1 | Implemented. II = 1 on every sample-rate loop, about 1 sample/clock in RTL co-simulation | [results/hls/summary.md](../results/hls/summary.md), [results/cpu_baseline.md](../results/cpu_baseline.md) |
| 2 | Implemented. Shared NCO; source drift cancels in the emulated pattern test | [results/emulated_pattern.md](../results/emulated_pattern.md) |
| 3 | Done as a one-at-a-time bit-width sweep per stage. Main finding: the NCO error (0.036° per channel) cancels in the ratio, which leaves a floor of about 0.0025° set by the output format. | [results/bitwidth_sweep.md](../results/bitwidth_sweep.md) |
| 4 | Done. Monte Carlo agrees with σ = √(κ/(N·SNR)), plus the 0.0027° output-format phase floor, within a ratio of 0.89–1.12 in all 21 (SNR, M) configurations. The planning table converts this into pattern measurement time. | [results/noise_vs_averaging.md](../results/noise_vs_averaging.md) |
| 5 | Done | this repository |
| 6 | Done with a 4-element array model (instead of a dipole or horn) because it has nulls and phase jumps | [results/emulated_pattern.md](../results/emulated_pattern.md) |
| 7 | Not done (no board) | — |

---

## 4. Next steps for the literature review

- [ ] Download the full text of A1 (the review), B1, B2, C1 and C3. Confirm their claims and numbers.
- [ ] Systematically search IEEE Xplore, *Measurement*, *IEEE Trans. Instrum. Meas.*, ACTA IMEKO, and the IMEKO TC4 proceedings for: "FPGA lock-in RF", "digital IF receiver antenna range", "RFSoC measurement", "fixed-point uncertainty digital down-converter".
- [ ] Check whether commercial antenna-range receivers (e.g., Keysight, NSI-MI) publish their digital-IF architecture or uncertainty data.
- [ ] Confirm that gap #3 really is open before calling it novel in the paper.
- [ ] Discuss the contribution and authorship with Prof. Rangan.
- [ ] Ask whether NYU Wireless can lend an RFSoC board for the optional DAC→ADC loopback test.
- [ ] Find IMEKO papers that were accepted with simulation-only validation, to check what reviewers expect.
