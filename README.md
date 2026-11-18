# FPGA Digital I/Q Receiver for Antenna Measurement

A two-channel, phase-coherent digital I/Q (lock-in) receiver IP for FPGA (HLS). It measures the amplitude and phase of a test tone, which is the core signal path for antenna radiation-pattern and S21 measurement.

**Team:** Ferdi Fadillah (ff2364), Marizsa Rahima Indra (mri3585)

> Status: planning stage. This README will describe the final implemented design.

## Documents

| File | Content |
|---|---|
| [plans/initial_plan.md](plans/initial_plan.md) | Initial plan: IP definition, math, architecture, interfaces |
| [docs/overview.md](docs/overview.md) | Plain-language overview of the project |
| [docs/literature_review.md](docs/literature_review.md) | Related work and research gap (IMEKO 2027 preparation) |

## Repository layout

```
plans/    planning documents
docs/     overview and literature review
src/      HLS source (to be added)
tests/    Python golden model and testbenches (to be added)
results/  synthesis reports and simulation results (to be added)
```
