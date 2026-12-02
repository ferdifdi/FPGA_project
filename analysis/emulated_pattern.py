"""Emulated antenna radiation-pattern measurement.

    python analysis/emulated_pattern.py [--tb build/tb_system]

No antenna range is available, so the antenna under test (AUT) is replaced by
an analytic model and the turntable by a loop over angles:

  AUT    : 4-element uniform linear array (lambda/2 spacing) of cos-pattern
           elements, phase centre offset 0.3 lambda from the rotation axis,
           so the pattern has a main lobe, -13 dB side lobes, deep nulls,
           180-degree phase jumps and a smooth phase slope.
  Source : drifts in amplitude (+/-0.5 dB) and phase (uniform) from point to
           point -- identical on both channels, so the ratio cancels it.
  Noise  : 2 LSB rms white noise on both ADC channels.

One measurement point per angle (180 points, -179..+179 deg in 2 deg steps)
is generated as one ADC stream and run through
  * the HLS C-simulation of the IP (tests/tb_system.cpp -> iq_receiver), and
  * the bit-exact golden model,
which must agree word for word. The recovered pattern is then compared with
the true pattern and with the noise-based uncertainty prediction.
Outputs: results/emulated_pattern.png, results/emulated_pattern.md
"""
import argparse
import os
import subprocess

import numpy as np

from common import M, RESULTS, ROOT, F0, FS, plt, sigma_theory, point_time, md_table, phase_floor_ratio

SETTLE, LOG2M = 24, 8
A_REF = 16000.0
A_PEAK = 16000.0          # AUT boresight amplitude at the ADC (counts)
NOISE = 2.0
ANGLES = np.arange(-179, 180, 2.0)       # odd grid: avoids sampling exact nulls


def aut_pattern(theta_deg):
    th = np.radians(theta_deg)
    n_el, d = 4, 0.5                        # elements, spacing (wavelengths)
    psi = 2 * np.pi * d * np.sin(th)
    k = np.arange(n_el) - (n_el - 1) / 2
    af = np.sum(np.exp(1j * np.outer(psi, k)), axis=1) / n_el      # real, signed
    elem = np.where(np.abs(th) < np.pi / 2, np.cos(th), 0.03 * np.abs(np.cos(th)))  # small back lobe
    offset = np.exp(-1j * 2 * np.pi * 0.3 * np.cos(th))             # phase-centre offset
    return af * elem * offset


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--tb", default=os.path.join(ROOT, "build", "tb_system"))
    a = ap.parse_args()
    work = os.path.join(ROOT, "build", "pattern")
    os.makedirs(work, exist_ok=True)

    G = aut_pattern(ANGLES)
    rng = np.random.default_rng(42)
    drift_db = rng.uniform(-0.5, 0.5, len(ANGLES))
    drift_ph = rng.uniform(-np.pi, np.pi, len(ANGLES))
    cable = 0.7                                             # fixed ref-path phase (rad)
    pts = []
    for g, ddb, dph in zip(G, drift_db, drift_ph):
        s = 10 ** (ddb / 20)
        pts.append(dict(a0=A_REF * s, phi0=cable + dph,
                        a1=A_PEAK * s * abs(g), phi1=dph + np.angle(g)))
    inc = M.phase_inc_for(F0 / FS)
    x0, x1 = M.make_stimulus(pts, inc / 2**32, SETTLE, LOG2M, noise_std=NOISE, seed=9)

    gold = M.run_fixed(x0, x1, inc, LOG2M, SETTLE, len(pts))
    stim, outp = os.path.join(work, "stim.bin"), os.path.join(work, "out.txt")
    np.column_stack([x0, x1]).astype("<i2").tofile(stim)
    proc = subprocess.run([a.tb, stim, outp, str(inc), str(LOG2M), str(SETTLE), str(len(pts))],
                          capture_output=True, text=True)
    hls = [int(v) for v in open(outp).read().split()]
    bit_exact = proc.returncode == 0 and hls == [w & 0xFFFFFFFF for w in gold]

    recs = M.unpack_records(hls)
    H = []
    for r in recs:
        a0, p0, a1, p1 = M.to_physical(r)
        H.append((a1 / a0) * np.exp(1j * (p1 - p0)))
    H = np.array(H) * (A_REF / A_PEAK) * np.exp(1j * cable)   # remove known cal constants
    true_db = 20 * np.log10(np.abs(G))
    meas_db = 20 * np.log10(np.abs(H))
    err_db = meas_db - true_db
    err_deg = (np.degrees(np.angle(H / G)) + 180) % 360 - 180

    # predicted 1-sigma from the white-noise model, per angle
    snr0 = A_REF**2 / (2 * NOISE**2)
    snr1 = (A_PEAK * np.abs(G)) ** 2 / (2 * NOISE**2)
    sig = np.sqrt(sigma_theory(snr1, SETTLE, LOG2M) ** 2 + sigma_theory(snr0, SETTLE, LOG2M) ** 2)
    sig_deg = np.degrees(np.sqrt(sig**2 + phase_floor_ratio() ** 2))   # + output-format floor
    sig_db = 20 * np.log10(np.e) * sig
    z_deg = err_deg / sig_deg
    z_db = err_db / sig_db

    main_lobe = np.abs(ANGLES) <= 25
    above30 = true_db > -30
    fig, ax = plt.subplots(3, 1, figsize=(9, 9), sharex=True)
    ax[0].plot(ANGLES, true_db, "k-", lw=1.2, label="true pattern")
    ax[0].plot(ANGLES, meas_db, ".", color="C3", ms=4, label="measured by IP (HLS C-sim)")
    ax[0].set_ylabel("|H| (dB, normalised)")
    ax[0].set_ylim(-70, 3)
    ax[0].legend(fontsize=8)
    ax[1].plot(ANGLES, np.degrees(np.angle(G)), "k-", lw=1.2)
    ax[1].plot(ANGLES, np.degrees(np.angle(H)), ".", color="C3", ms=4)
    ax[1].set_ylabel("angle(H) (deg)")
    ax[2].semilogy(ANGLES, np.abs(err_deg), ".", color="C0", ms=4, label="|phase error| (deg)")
    ax[2].semilogy(ANGLES, 3 * sig_deg, "-", color="C0", lw=1, label="3σ predicted (phase)")
    ax[2].semilogy(ANGLES, np.abs(err_db), ".", color="C2", ms=4, label="|amplitude error| (dB)")
    ax[2].semilogy(ANGLES, 3 * sig_db, "-", color="C2", lw=1, label="3σ predicted (amplitude)")
    ax[2].set_ylabel("error")
    ax[2].set_xlabel("rotation angle (deg)")
    ax[2].legend(fontsize=7, ncol=2)
    for x in ax:
        x.grid(True, alpha=0.3)
    fig.suptitle(f"Emulated pattern measurement: 4-element array AUT, {len(ANGLES)} angles, "
                 f"M = {1 << LOG2M}, noise {NOISE} LSB, source drift ±0.5 dB / random phase", fontsize=10)
    fig.tight_layout()
    fig.savefig(f"{RESULTS}/emulated_pattern.png", dpi=130)

    t_pt = point_time(SETTLE, LOG2M)
    rows = [
        ("HLS C-sim output == golden model (bit-exact)", "yes" if bit_exact else "NO"),
        ("Measurement points (angles)", len(ANGLES)),
        ("ADC samples per channel", f"{len(x0):,}"),
        ("Acquisition time per point / whole pattern at 250 MSa/s",
         f"{t_pt * 1e6:.1f} µs / {t_pt * len(ANGLES) * 1e3:.2f} ms"),
        ("RMS amplitude error, main lobe (|θ| ≤ 25°)", f"{np.sqrt(np.mean(err_db[main_lobe] ** 2)):.4f} dB"),
        ("RMS phase error, main lobe (|θ| ≤ 25°)", f"{np.sqrt(np.mean(err_deg[main_lobe] ** 2)):.4f} deg"),
        ("RMS amplitude error, all angles with |G| > -30 dB", f"{np.sqrt(np.mean(err_db[above30] ** 2)):.4f} dB"),
        ("RMS phase error, all angles with |G| > -30 dB", f"{np.sqrt(np.mean(err_deg[above30] ** 2)):.4f} deg"),
        ("Worst amplitude error (at true level)", f"{np.max(np.abs(err_db)):.3f} dB "
         f"(at {true_db[np.argmax(np.abs(err_db))]:.1f} dB, θ = {ANGLES[np.argmax(np.abs(err_db))]:.0f}°)"),
        ("Worst phase error (at true level)", f"{np.max(np.abs(err_deg)):.3f} deg "
         f"(at {true_db[np.argmax(np.abs(err_deg))]:.1f} dB, θ = {ANGLES[np.argmax(np.abs(err_deg))]:.0f}°)"),
        ("Deepest pattern level on the grid", f"{true_db.min():.1f} dB"),
        ("Normalised error z = err/σ_pred: RMS (phase, amplitude)",
         f"{np.sqrt(np.mean(z_deg ** 2)):.2f}, {np.sqrt(np.mean(z_db ** 2)):.2f}  (1.0 = matches noise model)"),
        ("Points with |z| > 3 (phase, amplitude)", f"{int(np.sum(np.abs(z_deg) > 3))}, {int(np.sum(np.abs(z_db) > 3))}"),
    ]
    with open(f"{RESULTS}/emulated_pattern.md", "w") as f:
        f.write("# Emulated antenna pattern measurement\n\n")
        f.write("Generated by `analysis/emulated_pattern.py` (`make analysis`). "
                "No antenna or RF instrument is used: the AUT is an analytic 4-element array "
                "model and the turntable is a loop over angles. The ADC stream is processed by "
                "the **HLS C-simulation of the IP** and checked word for word against the "
                "golden model.\n\n")
        f.write("The source amplitude (±0.5 dB) and phase (uniform random) drift from point to "
                "point on both channels; the ratio H = Y_meas / Y_ref removes this drift. "
                "Errors are compared with the white-noise prediction from "
                "`analysis/noise_vs_averaging.py` (σ grows where the pattern is weak, i.e. "
                "near nulls) combined in quadrature with the deterministic phase floor of the "
                f"output format (16-bit phase word + 16-iteration CORDIC, "
                f"{np.degrees(phase_floor_ratio()):.4f}° for the ratio).\n\n")
        f.write("![emulated pattern](emulated_pattern.png)\n\n")
        f.write(md_table(["Quantity", "Value"], rows))
    print(open(f"{RESULTS}/emulated_pattern.md").read())
    print(proc.stdout)


if __name__ == "__main__":
    main()
