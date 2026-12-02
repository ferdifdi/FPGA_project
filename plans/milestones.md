# Development Milestones

> Each milestone ends in something that runs and has a test. Status reflects the repository as submitted.

| # | Milestone | Smallest runnable result | Test that proves it | Status |
|---|---|---|---|---|
| 1 | Golden models and tables | `model/iq_model.py`, `model/gen_tables.py` produce Y = (a/2)e^{jφ} for a clean tone | Fixed and float models agree with the truth (sanity check) | Done |
| 2 | NCO + mixer | `nco`, `mixer` in HLS C++ | `tb_unit`: NCO and mixer bit-exact, clip flags | Done |
| 3 | CIC decimator | `cic_decim` | `tb_unit`: CIC bit-exact on random 22-bit input (worst-case growth) | Done |
| 4 | FIR compensation | `fir_comp`, coefficients from Python | `tb_unit`: FIR bit-exact, saturation flag forced | Done |
| 5 | Averager + CORDIC + packer | `averager`, `cordic_vec`, `packer` | `tb_unit`: 5 averaging lengths, 714 CORDIC points | Done |
| 6 | Integrated top level | `iq_receiver` with DATAFLOW and AXI interfaces | `run_system_tests.py`: 14 scenarios bit-exact + accuracy | Done (v1 failed −60 dB accuracy, which led to milestone 6b) |
| 6b | Mixer width fix | Mixer 18 → 22 bits | All tests re-run, 14/14 pass ([design log](../docs/design_log.md)) | Done |
| 7 | Synthesis | csynth at 4 ns on xczu9eg-2 | Every sample-rate loop has II = 1, estimated Fmax ≥ 250 MHz | Done (mixer loop flattened after the first run) |
| 8 | RTL co-simulation | xsim of the generated Verilog | RTL words == golden words, latency ≈ number of samples | Done |
| 9 | Implementation | Vivado OOC place and route | Timing met at 4 ns, utilization reported | Done |
| 10 | Uncertainty study | Monte Carlo + bit-width sweep | Scatter matches theory; every stage justified | Done |
| 11 | Emulated antenna measurement | 180-angle pattern through the HLS C-sim | Bit-exact; errors consistent with the predicted σ | Done |
| 12 | Hardware loopback | RFSoC DAC → ADC through a cable | Measured attenuation and phase vs expected | **Not done** (no board available), future work |

## Integration order and checks at each junction
1. NCO → mixer: compare mixer lanes with the model (unit test).
2. Mixer → CIC: compare CIC output on the mixer output of a real tone (system test, `return_stages=True` in the model for debugging).
3. CIC → FIR → averager: amplitude and phase of Y for a clean tone vs truth.
4. Averager → CORDIC → packer: whole-record bit-exact comparison and TLAST framing.
5. Top level in RTL: co-simulation against the same expected words.
