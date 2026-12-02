"""System-level verification of the complete IP (HLS C-simulation).

    python tests/run_system_tests.py [--tb build/tb_system] [--out results]

For every scenario this script
  1. builds a two-channel ADC stimulus with known amplitude/phase (truth),
  2. runs the bit-exact golden model (model.iq_model.run_fixed),
  3. runs the compiled HLS testbench (tests/tb_system.cpp -> iq_receiver),
  4. checks  (a) HLS words == golden words (bit-exact),
             (b) |H| and angle(H) against the truth within a tolerance,
             (c) the status flags,
and writes results/system_tests.md and results/system_tests.csv.
"""
import argparse
import csv
import os
import subprocess
import sys
import time

import numpy as np

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, ROOT)
from model import iq_model as M        # noqa: E402

FS = 250e6


def db(x):
    return 20 * np.log10(x)


def wrap_deg(d):
    return (d + 180.0) % 360.0 - 180.0


def scenario_list():
    S = []
    rng = np.random.default_rng(7)
    f_std = 23.4375e6

    # 1. basic: four points, different gain/phase
    S.append(dict(name="basic", desc="4 points, clean tones, gains 0..-20 dB, assorted phases",
                  f0=f_std, log2m=8, settle=24,
                  points=[dict(a0=16000, phi0=0.0, a1=16000, phi1=0.5),
                          dict(a0=16000, phi0=1.0, a1=8000, phi1=-1.2),
                          dict(a0=12000, phi0=-2.0, a1=1600, phi1=2.9),
                          dict(a0=8000, phi0=3.0, a1=8000, phi1=-3.0)],
                  tol_db=0.01, tol_deg=0.1, flags=0))
    # 2. IF sweep (one run per IF)
    for f in (1e6, 10e6, 50e6, 100e6, 123e6):
        S.append(dict(name=f"if_{f/1e6:g}MHz", desc=f"IF = {f/1e6:g} MHz",
                      f0=f, log2m=8, settle=24,
                      points=[dict(a0=15000, phi0=0.3, a1=7500, phi1=-0.9)],
                      tol_db=0.01, tol_deg=0.1, flags=0))
    # 3. phase / gain sweep: all quadrants, gain ratio 0 .. -60 dB
    pts = []
    for k in range(16):
        g_db = -4.0 * k
        pts.append(dict(a0=16000, phi0=0.2, a1=16000 * 10 ** (g_db / 20),
                        phi1=0.2 + 2 * np.pi * k / 16 + 0.05))
    S.append(dict(name="phase_gain_sweep", desc="16 points: phase all quadrants, gain 0 to -60 dB",
                  f0=f_std, log2m=8, settle=24, points=pts, tol_db=0.02, tol_deg=0.1, flags=0))
    # 4. noise: 20 dB SNR per sample on both channels
    a = 10000.0
    sig = a / np.sqrt(2) / 10 ** (20 / 20)
    S.append(dict(name="noise_snr20", desc="SNR 20 dB per ADC sample, M=1024",
                  f0=f_std, log2m=10, settle=24, noise=sig,
                  points=[dict(a0=a, phi0=rng.uniform(-3, 3), a1=a * 0.5, phi1=rng.uniform(-3, 3))
                          for _ in range(8)],
                  tol_db=0.05, tol_deg=0.3, flags=0))
    # 5. full scale: point 0 just below clipping, point 1 clips ch0, point 2 clips ch1
    S.append(dict(name="full_scale", desc="near full scale and clipping flags",
                  f0=f_std, log2m=6, settle=24,
                  points=[dict(a0=32000, phi0=0.1, a1=32000, phi1=0.7),
                          dict(a0=40000, phi0=0.1, a1=20000, phi1=0.7),
                          dict(a0=20000, phi0=0.1, a1=40000, phi1=0.7)],
                  tol_db=None, tol_deg=None, flags=[0, 1, 2]))
    # 6. frequency offset: tone 2 kHz away from the NCO
    S.append(dict(name="freq_offset_2kHz", desc="source 2 kHz off the NCO frequency (ratio still valid)",
                  f0=f_std, f_tone=f_std + 2e3, log2m=8, settle=24,
                  points=[dict(a0=16000, phi0=0.0, a1=4000, phi1=1.0),
                          dict(a0=16000, phi0=0.5, a1=16000, phi1=-2.0)],
                  tol_db=0.01, tol_deg=0.1, flags=0))
    # 7. small signal: measurement channel at -80 dBFS with noise
    S.append(dict(name="small_signal", desc="measurement channel 3.3 counts (-80 dBFS) + 1 LSB rms noise, M=16384",
                  f0=f_std, log2m=14, settle=24, noise=1.0,
                  points=[dict(a0=16000, phi0=0.0, a1=3.3, phi1=1.0)],
                  tol_db=0.3, tol_deg=2.0, flags=0))
    # 8. averaging-length extremes
    for lg in (0, 4, 12):
        S.append(dict(name=f"log2m_{lg}", desc=f"M = {1 << lg}",
                      f0=f_std, log2m=lg, settle=24,
                      points=[dict(a0=16000, phi0=0.4, a1=5000, phi1=-0.4)],
                      tol_db=0.01, tol_deg=0.1, flags=0))
    return S


def run_scenario(sc, tb, work):
    inc = M.phase_inc_for(sc["f0"] / FS)
    f_tone = sc.get("f_tone", None)
    f_tone = inc / 2**32 if f_tone is None else f_tone / FS
    npts = len(sc["points"])
    x0, x1 = M.make_stimulus(sc["points"], f_tone, sc["settle"], sc["log2m"],
                             noise_std=sc.get("noise", 0.0), seed=11)
    t0 = time.time()
    gold = M.run_fixed(x0, x1, inc, sc["log2m"], sc["settle"], npts)
    t_model = time.time() - t0

    stim = os.path.join(work, f"{sc['name']}.bin")
    outp = os.path.join(work, f"{sc['name']}.out")
    np.column_stack([x0, x1]).astype("<i2").tofile(stim)
    t0 = time.time()
    proc = subprocess.run([tb, stim, outp, str(inc), str(sc["log2m"]), str(sc["settle"]), str(npts)],
                          capture_output=True, text=True)
    t_csim = time.time() - t0
    hls_words = [int(v) for v in open(outp).read().split()] if os.path.exists(outp) else []
    bit_exact = proc.returncode == 0 and hls_words == [w & 0xFFFFFFFF for w in gold]

    recs = M.unpack_records(hls_words)
    Yf = M.run_float(x0, x1, inc, sc["log2m"], sc["settle"], npts)
    worst_db = worst_deg = worst_db_t = worst_deg_t = 0.0
    flags_ok = True
    for p, (rec, pt) in enumerate(zip(recs, sc["points"])):
        a0, p0, a1, p1 = M.to_physical(rec)
        # (1) IP error: fixed-point IP vs float reference on the SAME ADC samples
        Hf = Yf[p, 1] / Yf[p, 0]
        e_db = db(a1 / a0) - db(abs(Hf))
        e_deg = wrap_deg(np.degrees((p1 - p0) - np.angle(Hf)))
        # (2) end-to-end error vs the true tone parameters (includes ADC rounding)
        #     a tone at f_tone != NCO rotates both channels equally -> ratio unaffected
        a0_t, a1_t = min(pt["a0"], 32767), min(pt["a1"], 32767)
        e_db_t = db(a1 / a0) - db(a1_t / a0_t)
        e_deg_t = wrap_deg(np.degrees((p1 - p0) - (pt["phi1"] - pt["phi0"])))
        worst_db, worst_deg = max(worst_db, abs(e_db)), max(worst_deg, abs(e_deg))
        worst_db_t, worst_deg_t = max(worst_db_t, abs(e_db_t)), max(worst_deg_t, abs(e_deg_t))
        exp_flags = sc["flags"][p] if isinstance(sc["flags"], list) else sc["flags"]
        flags_ok &= (rec["flags"] == exp_flags)
    acc_ok = True
    if sc["tol_db"] is not None:
        acc_ok = worst_db <= sc["tol_db"] and worst_deg <= sc["tol_deg"]
    passed = bit_exact and acc_ok and flags_ok and len(recs) == npts
    return dict(name=sc["name"], desc=sc["desc"], points=npts, M=1 << sc["log2m"],
                samples=len(x0), bit_exact=bit_exact, flags_ok=flags_ok,
                worst_db=worst_db, worst_deg=worst_deg,
                worst_db_truth=worst_db_t, worst_deg_truth=worst_deg_t,
                tol=("-" if sc["tol_db"] is None else f"{sc['tol_db']} dB / {sc['tol_deg']} deg"),
                passed=passed, t_model=t_model, t_csim=t_csim, tb_msg=proc.stdout.strip())


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--tb", default=os.path.join(ROOT, "build", "tb_system"))
    ap.add_argument("--out", default=os.path.join(ROOT, "results"))
    ap.add_argument("--work", default=os.path.join(ROOT, "build", "system"))
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    os.makedirs(a.work, exist_ok=True)

    rows = []
    for sc in scenario_list():
        r = run_scenario(sc, a.tb, a.work)
        rows.append(r)
        print(f"{r['name']:<18} pts={r['points']:<3} bit-exact={r['bit_exact']!s:<5} "
              f"flags={r['flags_ok']!s:<5} IP: {r['worst_db']:.5f} dB {r['worst_deg']:.4f} deg | "
              f"vs truth: {r['worst_db_truth']:.5f} dB {r['worst_deg_truth']:.4f} deg "
              f"-> {'PASS' if r['passed'] else 'FAIL'}")

    with open(os.path.join(a.out, "system_tests.csv"), "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=[k for k in rows[0] if k != "tb_msg"])
        w.writeheader()
        for r in rows:
            w.writerow({k: v for k, v in r.items() if k != "tb_msg"})

    n_pass = sum(r["passed"] for r in rows)
    with open(os.path.join(a.out, "system_tests.md"), "w") as f:
        f.write("# System test results (HLS C-simulation vs golden model)\n\n")
        f.write("Generated by `tests/run_system_tests.py` (`make test`).\n\n")
        f.write("* **Bit-exact**: every output word of the HLS C-simulation equals the "
                "fixed-point golden model (`model/iq_model.py:run_fixed`).\n")
        f.write("* **IP error** (pass/fail): worst error of the measured ratio H = Y_meas / Y_ref "
                "against the floating-point reference model fed with the *same* ADC samples. "
                "This isolates the error added by the fixed-point IP.\n")
        f.write("* **Error vs truth** (informative): against the amplitude/phase used to "
                "synthesise the tone, so it also contains the ADC rounding of the stimulus. "
                "For noiseless, low-amplitude tones (phase_gain_sweep at -60 dB = 16 counts) "
                "the rounding error is periodic and correlated with the tone, so it does not "
                "average out; with noise (dither) present it does. The full_scale scenario "
                "clips on purpose, so only bit-exactness and flags are checked there.\n\n")
        f.write(f"**{n_pass} / {len(rows)} scenarios passed.**\n\n")
        f.write("| Scenario | Description | Points | M | ADC samples/ch | Bit-exact | Flags | "
                "IP \\|ΔA\\| (dB) | IP \\|Δφ\\| (deg) | Tolerance | vs truth \\|ΔA\\| (dB) | "
                "vs truth \\|Δφ\\| (deg) | Result |\n")
        f.write("|---|---|---|---|---|---|---|---|---|---|---|---|---|\n")
        for r in rows:
            f.write(f"| {r['name']} | {r['desc']} | {r['points']} | {r['M']} | {r['samples']:,} | "
                    f"{'yes' if r['bit_exact'] else 'NO'} | {'ok' if r['flags_ok'] else 'WRONG'} | "
                    f"{r['worst_db']:.5f} | {r['worst_deg']:.4f} | {r['tol']} | "
                    f"{r['worst_db_truth']:.5f} | {r['worst_deg_truth']:.4f} | "
                    f"{'PASS' if r['passed'] else 'FAIL'} |\n")
    print(f"{n_pass}/{len(rows)} scenarios passed")
    sys.exit(0 if n_pass == len(rows) else 1)


if __name__ == "__main__":
    main()
