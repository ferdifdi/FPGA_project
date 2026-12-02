"""Stimulus + expected words for C/RTL co-simulation (kept short: 3 points).

    python tests/make_cosim_vectors.py build/cosim

Point 0: clean tones; point 1: noisy tones; point 2: ch1 clips (flag check).
Run parameters must match cosim.argv in hls/hls_config.cfg.in.
"""
import os
import sys
import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from model import iq_model as M        # noqa: E402

INC, LOG2M, SETTLE = 0x18000000, 2, 20

out = sys.argv[1] if len(sys.argv) > 1 else "build/cosim"
os.makedirs(out, exist_ok=True)
pts = [dict(a0=16000, phi0=0.3, a1=4000, phi1=-1.1),
       dict(a0=9000, phi0=-2.0, a1=9000, phi1=2.5),
       dict(a0=12000, phi0=1.0, a1=40000, phi1=0.0)]
x0, x1 = M.make_stimulus(pts, INC / 2**32, SETTLE, LOG2M, noise_std=30.0, seed=5)
np.column_stack([x0, x1]).astype("<i2").tofile(os.path.join(out, "stim.bin"))
words = M.run_fixed(x0, x1, INC, LOG2M, SETTLE, len(pts))
np.savetxt(os.path.join(out, "expected.txt"), np.array(words, dtype=np.uint64), fmt="%d")
print(f"co-sim vectors: {len(x0)} samples, {len(words)} expected words -> {out}")
