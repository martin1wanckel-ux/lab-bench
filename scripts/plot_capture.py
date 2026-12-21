#!/usr/bin/env python3
"""Plot a saved waveform capture: any data/<run>/waveform_ch*.csv plus its metadata.yaml.

Example:
    python scripts/plot_capture.py data/2026-12-21_180311_demo
    python scripts/plot_capture.py data/2026-12-21_180311_demo --save
"""
from __future__ import annotations

import argparse
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
import yaml


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("run_dir", type=Path)
    parser.add_argument("--save", action="store_true", help="save PNG into the run folder instead of showing it")
    args = parser.parse_args()

    meta = yaml.safe_load((args.run_dir / "metadata.yaml").read_text())
    csvs = sorted(args.run_dir.glob("waveform_ch*.csv"))
    if not csvs:
        raise SystemExit(f"No waveform_ch*.csv found in {args.run_dir}")

    fig, ax = plt.subplots()
    for csv_path in csvs:
        data = np.loadtxt(csv_path, delimiter=",", skiprows=1)
        ax.plot(data[:, 0] * 1e3, data[:, 1], label=csv_path.stem)

    ax.set_xlabel("time (ms)")
    ax.set_ylabel("voltage (V)")
    ax.set_title(f"{meta.get('instrument', {}).get('model', '')} — {args.run_dir.name}")
    ax.legend()
    ax.grid(True, alpha=0.3)

    if args.save:
        out = args.run_dir / "plot.png"
        fig.savefig(out, dpi=150)
        print(out)
    else:
        plt.show()


if __name__ == "__main__":
    main()
