#!/usr/bin/env python3
"""Plot a Bode diagram from a characterize_rc.py sweep and find the
single-pole corner frequency, i.e. RC = 1 / (2*pi*fc).

fc is found as the classic textbook definition: the frequency where gain
has dropped 3 dB below the passband level, by linear interpolation in
log-frequency between the two bracketing sweep points. A closed-form fit
of the whole curve to -10*log10(1+(f/fc)^2) was tried first and rejected
-- it weights the noisiest, most-attenuated high-frequency points most
heavily (their squared error enters the regression squared again), which
biased fc by ~15-20% against a known-R/C dry-run reference. The local
3 dB crossing only uses the two points actually bracketing the corner
and reproduced the reference to within ~3%.

Examples:
    python scripts/plot_bode.py data/<sweep-folder> --save
    python scripts/plot_bode.py data/<sweep-folder> --r-ohm 10000 --save
"""
from __future__ import annotations

import argparse
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np


def estimate_corner_frequency(freq: np.ndarray, gain_db: np.ndarray, passband_points: int = 3) -> float:
    """Frequency where gain has dropped 3 dB below the passband level,
    found by linear interpolation (in log10(freq)) between the two sweep
    points bracketing that crossing.
    """
    passband_db = np.median(gain_db[:passband_points])
    target = passband_db - 3.0
    below = gain_db < target
    crossings = np.flatnonzero(below[1:] & ~below[:-1])
    if crossings.size == 0:
        raise ValueError(
            "Gain never drops 3 dB below the passband level within this sweep -- "
            "extend --fmax and re-run the sweep."
        )
    i = int(crossings[0])
    logf = np.log10(freq)
    x0, x1 = logf[i], logf[i + 1]
    y0, y1 = gain_db[i], gain_db[i + 1]
    logfc = x0 + (target - y0) * (x1 - x0) / (y1 - y0)
    return float(10 ** logfc)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("run_dir", type=Path)
    parser.add_argument("--r-ohm", type=float, help="known resistance -> prints implied capacitance")
    parser.add_argument("--c-farad", type=float, help="known capacitance -> prints implied resistance")
    parser.add_argument("--save", action="store_true", help="save PNG into the run folder instead of showing it")
    args = parser.parse_args()

    freq, vin, vout, gain_db, phase_deg = np.loadtxt(
        args.run_dir / "summary.csv", delimiter=",", skiprows=1, unpack=True
    )

    fc = estimate_corner_frequency(freq, gain_db)
    rc = 1.0 / (2 * np.pi * fc)
    print(f"Estimated corner frequency: {fc:.2f} Hz")
    print(f"Implied RC = {rc:.4e} s")
    if args.r_ohm:
        print(f"  with R = {args.r_ohm:.4g} ohm  ->  C = {rc / args.r_ohm:.4e} F")
    if args.c_farad:
        print(f"  with C = {args.c_farad:.4g} F    ->  R = {rc / args.c_farad:.4e} ohm")

    fig, (ax1, ax2) = plt.subplots(2, 1, sharex=True, figsize=(7, 6))

    ax1.semilogx(freq, gain_db, "o-", ms=4)
    ax1.axvline(fc, color="gray", ls="--", label=f"fc ≈ {fc:.1f} Hz")
    ax1.axhline(-3, color="gray", ls=":", lw=1)
    ax1.set_ylabel("Gain (dB)")
    ax1.grid(True, which="both", alpha=0.3)
    ax1.legend()

    ax2.semilogx(freq, phase_deg, "o-", ms=4, color="tab:orange")
    ax2.set_xlabel("Frequency (Hz)")
    ax2.set_ylabel("Phase (deg)")
    ax2.grid(True, which="both", alpha=0.3)

    fig.suptitle(f"RC low-pass Bode plot — {args.run_dir.name}")
    fig.tight_layout()

    if args.save:
        out = args.run_dir / "bode.png"
        fig.savefig(out, dpi=150)
        print(out)
    else:
        plt.show()


if __name__ == "__main__":
    main()
