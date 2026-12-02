"""Write per-module test vectors for tests/tb_unit.cpp.

    python tests/gen_unit_vectors.py <out_dir>

Each file is plain text, one integer per token. The expected outputs come
from the bit-exact golden model (model/iq_model.py), so a passing unit test
means that module matches the model exactly.
"""
import os
import sys
import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from model import iq_model as M        # noqa: E402
from model import params as P          # noqa: E402

SETTLE, LOG2M = 8, 4                   # short points for unit tests
L = M.samples_per_point(SETTLE, LOG2M)  # 3072 samples per point
NPTS = 2


def save(path, *cols):
    arr = np.column_stack([np.asarray(c, dtype=np.int64) for c in cols])
    np.savetxt(path, arr, fmt="%d")


def main(out):
    os.makedirs(out, exist_ok=True)
    rng = np.random.default_rng(1)

    # --- NCO: a "random" increment that exercises every LUT region
    inc = 0x1234_5679
    cos, sin = M.nco(inc, L * NPTS)
    save(f"{out}/nco.txt", cos, sin)
    with open(f"{out}/cfg.txt", "w") as f:
        f.write(f"{inc} {SETTLE} {LOG2M} {NPTS} {L}\n")

    # --- Mixer: random full-range ADC samples incl. both clip values
    x0 = rng.integers(-32767, 32767, L * NPTS)   # excludes both clip codes
    x1 = rng.integers(-32767, 32767, L * NPTS)
    x0[5] = 32767                      # point 0: clip on ch0 only
    x1[L + 7] = -32768                 # point 1: clip on ch1 only
    i0, q0 = M.mixer(x0, cos, sin)
    i1, q1 = M.mixer(x1, cos, sin)
    save(f"{out}/mixer_in.txt", x0, x1)
    save(f"{out}/mixer_out.txt", i0, q0, i1, q1)
    clip = []
    for p in range(NPTS):
        sl = slice(p * L, (p + 1) * L)
        f = 0
        for ch, x in enumerate((x0, x1)):
            if np.any((x[sl] == 32767) | (x[sl] == -32768)):
                f |= 1 << ch
        clip.append(f)
    save(f"{out}/mixer_clip.txt", clip)

    # --- CIC: random 18-bit input (worst-case bit growth), per point reset
    cin = rng.integers(-(1 << (P.MIX_BITS - 1)), 1 << (P.MIX_BITS - 1), (L * NPTS, 4))
    cout = np.concatenate([np.column_stack([M.cic(cin[p * L:(p + 1) * L, l]) for l in range(4)])
                           for p in range(NPTS)])
    save(f"{out}/cic_in.txt", *cin.T)
    save(f"{out}/cic_out.txt", *cout.T)

    # --- FIR: 24-bit input; point 1 is driven to full scale to force saturation
    K = 2 * ((1 << LOG2M) + SETTLE)
    fin = rng.integers(-(1 << 22), 1 << 22, (K * NPTS, 4))
    fin[K:, 0] = (1 << 23) - 1         # constant +FS on lane 0, point 1
    fin[K:, 1] = ((-1) ** np.arange(K)) * ((1 << 23) - 1)  # alternating
    fouts, sats = [], []
    for p in range(NPTS):
        cols, s = [], False
        for l in range(4):
            y, sat = M.fir(fin[p * K:(p + 1) * K, l])
            cols.append(y)
            s |= sat
        fouts.append(np.column_stack(cols))
        sats.append(int(s))
    save(f"{out}/fir_in.txt", *fin.T)
    save(f"{out}/fir_out.txt", *np.concatenate(fouts).T)
    save(f"{out}/fir_sat.txt", sats)

    # --- Averager: several log2m values incl. both shift directions
    rows_in, rows_out = [], []
    for log2m in (0, 4, 8, 9, 12):
        n = SETTLE + (1 << log2m)
        y = rng.integers(-(1 << 23), 1 << 23, (n, 4))
        rows_in.append((log2m, y))
        rows_out.append([M.averager(y[:, l], SETTLE, log2m) for l in range(4)])
    with open(f"{out}/avg_in.txt", "w") as f:
        for log2m, y in rows_in:
            f.write(f"{log2m} {len(y)}\n")
            np.savetxt(f, y, fmt="%d")
    save(f"{out}/avg_out.txt", *np.array(rows_out).T)

    # --- CORDIC: random points, axes, all quadrants, extremes, zero
    pts = [(0, 0), (1, 0), (-1, 0), (0, 1), (0, -1), (-5, 0), (-5, -1), (-5, 1),
           ((1 << 31) - 1, 0), (-(1 << 31), 0), (0, -(1 << 31)), (-(1 << 31), -(1 << 31)),
           ((1 << 31) - 1, (1 << 31) - 1), (123, -456)]
    pts += [tuple(v) for v in rng.integers(-(1 << 31), 1 << 31, (500, 2))]
    pts += [tuple(v) for v in rng.integers(-1000, 1000, (200, 2))]
    res = [M.cordic(x, y) for x, y in pts]
    save(f"{out}/cordic.txt", [p[0] for p in pts], [p[1] for p in pts],
         [r[0] for r in res], [r[1] for r in res])
    print(f"unit vectors written to {out}")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "build/vectors")
