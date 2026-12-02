# Project Overview (Plain-Language)

**Title:** FPGA Digital I/Q Receiver for Antenna Measurement

> **One sentence:** We build a tiny, very fast circuit that listens to an antenna and measures how strong its signal is and how "on-time" it is (its phase), so engineers can quickly check how good the antenna is.

For the full technical definition of the design as built, see the [README](../README.md).

### What we ended up with, in plain words
- **The circuit works in simulation, exactly.** Every output number matches our Python reference model bit for bit, first in the C++ simulation and then in a simulation of the generated hardware (RTL).
- **It keeps up with the ADC.** It takes one new sample per clock tick on both channels, at 250 million samples per second.
- **It is accurate.** The error it adds to the antenna ratio is typically below 0.002 dB and 0.005°. In our hardest test (a very weak signal with no noise) it was at most 0.05°. Antenna measurements typically need about 0.1 dB and 1°.
- **It measured a virtual antenna correctly.** We "rotated" a computer model of a 4-element antenna through 180 angles. The circuit recovered its pattern, and the errors were exactly as large as our noise theory predicted.
- **We know where every error comes from.** We changed the precision of each internal step one at a time and measured the effect. This is the part we plan to write up for IMEKO.

---

## What the title means

### FPGA
An FPGA is a **chip you can "rewire" yourself**.

- A normal CPU is like a **chef following a recipe**: it does one step after another.
- An FPGA is like **building your own kitchen machine** for one job. It does that job very fast and does many things at the same time.

Instead of writing a program, we **design a small circuit** that runs inside the FPGA.

### Receiver
A receiver **listens to radio signals**, like the radio in a car. Ours listens to the signal that comes in through an **antenna**.

### Digital
An ADC (analog-to-digital converter) first turns the radio signal into **numbers**. After that, everything is **math on numbers**, done by the FPGA.

### I/Q
A radio wave is like a **wave in the sea**. Two things describe it completely:

1. **How tall it is.** This is the **amplitude**, or how strong the signal is.
2. **Where it is in its up-and-down cycle.** This is the **phase**, or its timing.

**I/Q** is a way to measure both at once. The signal is split into two parts:

- **I (In-phase):** the part that lines up with a reference wave.
- **Q (Quadrature):** the part that is shifted by a quarter of a wave.

Think of I and Q as the **x and y coordinates of an arrow**:

- **Strength** = length of the arrow = √(I² + Q²)
- **Phase** = direction of the arrow = atan2(Q, I)

### Antenna Measurement
Engineers need to know **how good an antenna is**:

- In **which directions** does it send or receive strongly?
- How does it behave at **different frequencies**?

To find out, they rotate the antenna slowly, for example on a turntable, and **measure the signal strength and phase at each angle**. The resulting picture is called a **radiation pattern**.

---

## How it works, step by step

```
Antenna ─► ADC ─► [ Shift down to I/Q ] ─► [ Filter noise ] ─► [ Average ] ─► [ Strength & phase ] ─► CPU
                    (NCO + Mixer)           (CIC + FIR)        (Averager)      (CORDIC)
```

1. **Receive.** The antenna picks up a test tone, and the ADC turns it into numbers.
2. **Shift down.** The FPGA moves the signal down to zero frequency and splits it into **I and Q**.
3. **Clean up.** Filters (CIC and FIR) remove noise and unwanted signals.
4. **Average.** Many samples are averaged so the result is stable and accurate.
5. **Compute.** A CORDIC unit calculates the **strength** and **phase**.
6. **Report.** The result goes to the CPU, which draws the antenna pattern.

### Why two channels?
- **Channel 1** listens to the **antenna under test**.
- **Channel 0** listens to a **reference** copy of the transmitted signal.

Comparing the two cancels out drift in the signal source, so the measurement is more accurate.

### How we test it without a real antenna
We don't have antenna lab instruments, so we test with **simulation**:

- **Fake test signals.** We create signals with a known strength and phase, then check that the receiver gives back the right answer.
- **A virtual antenna.** A computer model of an antenna (for example a dipole or a horn) is "rotated" in software. We check that the receiver draws the same radiation pattern as the model.
- **Optional real-board test.** If we can borrow an RFSoC board, the board sends a tone out of its own transmitter (DAC), through a cable, back into its own receiver (ADC). This is called a loopback test and needs no extra instruments.

---

## What it is for

- **Testing antennas** for WiFi, 5G, radar, satellites and other systems.
- It works like the core of an expensive lab instrument called a **VNA (Vector Network Analyzer)**, built here on a low-cost FPGA.

## Why use an FPGA instead of a normal CPU?

A normal CPU is **too slow** to process hundreds of millions of samples per second **without gaps**. The FPGA processes **every sample**, which makes each measurement:

- **Faster**, because there is less waiting per measurement point.
- **More accurate**, because no data is thrown away and more averaging gives less noise.

---

## Key terms

| Term | Simple meaning |
|---|---|
| **IP / IP core** | A reusable hardware module that does one job, like a "library" made of circuits |
| **FPGA** | **Field-Programmable Gate Array**: a chip you can configure into your own custom circuit |
| **PS / PL** | PS is the CPU part of the chip. PL is the FPGA fabric where our IP lives. |
| **ADC** | A converter that turns a real-world signal into numbers |
| **I/Q** | Two parts of a signal, used to find its strength and phase |
| **Amplitude** | How strong the signal is |
| **Phase** | The timing or position of the wave |
| **NCO** | A digital oscillator that generates the reference wave |
| **Mixer** | Multiplies the signal by the reference wave to shift it down in frequency |
| **CIC / FIR** | Filters that remove noise and reduce the data rate |
| **CORDIC** | A hardware-friendly method to compute strength and angle |
| **Radiation pattern** | A map of how strongly an antenna sends or receives in each direction |
| **VNA** | A lab instrument that measures amplitude and phase of RF signals |
