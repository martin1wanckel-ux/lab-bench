#!/usr/bin/env python3
"""Plot a characterize_rectifier_efficiency.py sweep.

For a 1D sweep (--sweep frequency/amplitude): V_dc, efficiency, and
ripple factor vs. the swept parameter, each on its own axis (never
combined on one dual-axis chart), with the best efficiency point called
out directly.

For a 2D sweep (--sweep grid): a single efficiency heatmap over
frequency x amplitude -- the point of the grid sweep is checking
whether the best setting for one parameter depends on the other, which
only shows up as a pattern across this one shared plot, not as two
separate 1D lines.

Example:
    python scripts/plot_rectifier_efficiency.py data/<sweep-folder> --save
"""
from __future__ import annotations

import argparse
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
import yaml
from matplotlib.colors import LogNorm


def _plot_1d(run_dir: Path, sweep_type: str, freq: np.ndarray, amp: np.ndarray,
             v_dc: np.ndarray, ripple: np.ndarray, eta: np.ndarray) -> plt.Figure:
    x = freq if sweep_type == "frequency" else amp
    x_label = "Frequency (Hz)" if sweep_type == "frequency" else "Amplitude (V)"

    best = int(np.nanargmax(eta))
    print(f"Best efficiency: {eta[best]:.2f}% at {x_label.split()[0].lower()}={x[best]:.4g}  "
          f"(V_dc={v_dc[best]:.3f} V, ripple={ripple[best]:.4f})")

    fig, (ax1, ax2, ax3) = plt.subplots(3, 1, sharex=True, figsize=(7, 8))

    color = "tab:blue"
    for ax, y, ylabel in (
        (ax1, v_dc, "$V_{DC}$ (V)"),
        (ax2, eta, "Efficiency (%)"),
        (ax3, ripple, "Ripple factor"),
    ):
        fn = ax.semilogx if sweep_type == "frequency" else ax.plot
        fn(x, y, "o-", color=color, ms=4)
        ax.set_ylabel(ylabel)
        ax.grid(True, which="both", alpha=0.3)

    # Ripple factor spans orders of magnitude (it blows up near the
    # conduction threshold, where V_dc is close to zero) -- log scale
    # keeps the informative region readable instead of being squashed
    # flat by that one outlier.
    ax3.set_yscale("log")

    # Flip the annotation to whichever side of the best point has room,
    # so it doesn't run off the edge of the plot when the optimum sits
    # at the start or end of the sweep range.
    frac = (np.log10(x[best]) - np.log10(x[0])) / (np.log10(x[-1]) - np.log10(x[0])) if sweep_type == "frequency" \
        else (x[best] - x[0]) / (x[-1] - x[0])
    on_right = frac > 0.5
    ax2.axvline(x[best], color="gray", ls="--", lw=1)
    ax2.annotate(
        f"best: {eta[best]:.1f}%\nat {x[best]:.4g}" + (" Hz" if sweep_type == "frequency" else " V"),
        xy=(x[best], eta[best]),
        xytext=(-10 if on_right else 10, -10), textcoords="offset points",
        fontsize=9, ha="right" if on_right else "left",
    )

    ax3.set_xlabel(x_label)
    fig.suptitle(f"Rectifier efficiency vs. {sweep_type} — {run_dir.name}")
    fig.tight_layout()
    return fig


def _to_grid(freq: np.ndarray, amp: np.ndarray, z: np.ndarray, freqs: np.ndarray, amps: np.ndarray) -> np.ndarray:
    grid = np.full((amps.size, freqs.size), np.nan)
    for f, a, v in zip(freq, amp, z):
        grid[np.searchsorted(amps, a), np.searchsorted(freqs, f)] = v
    return grid


def _plot_grid(run_dir: Path, freq: np.ndarray, amp: np.ndarray,
                v_dc: np.ndarray, ripple: np.ndarray, eta: np.ndarray) -> plt.Figure:
    freqs = np.unique(freq)
    amps = np.unique(amp)

    best = int(np.nanargmax(eta))
    print(f"Best efficiency: {eta[best]:.2f}% at frequency={freq[best]:.4g} Hz, amplitude={amp[best]:.4g} V  "
          f"(V_dc={v_dc[best]:.3f} V, ripple={ripple[best]:.4f})")

    frac = (np.log10(freq[best]) - np.log10(freqs[0])) / (np.log10(freqs[-1]) - np.log10(freqs[0]))
    on_right = frac > 0.5

    # Small multiples -- one panel per quantity, each its own colorbar, never
    # combined into a single chart with multiple color scales.
    fig, axes = plt.subplots(1, 3, figsize=(17, 5.5), sharey=True)
    panels = (
        (axes[0], v_dc, "$V_{DC}$ (V)", False),
        (axes[1], ripple, "Ripple factor", True),
        (axes[2], eta, "Efficiency (%)", False),
    )
    for ax, z, label, log_color in panels:
        grid = _to_grid(freq, amp, z, freqs, amps)
        norm = LogNorm() if log_color else None
        mesh = ax.pcolormesh(freqs, amps, grid, cmap="Blues", shading="nearest", norm=norm)
        cbar = fig.colorbar(mesh, ax=ax)
        cbar.set_label(label)
        ax.set_xscale("log")
        ax.set_xlabel("Frequency (Hz)")
        ax.set_title(label)

        ax.plot(freq[best], amp[best], "o", ms=10, mfc="none", mec="black", mew=2)
        ax.annotate(
            f"{z[best]:.3g}", xy=(freq[best], amp[best]),
            xytext=(-10 if on_right else 10, 10), textcoords="offset points",
            fontsize=9, color="black", ha="right" if on_right else "left",
        )
    axes[0].set_ylabel("Amplitude (V)")

    fig.suptitle(
        f"Rectifier sweep: frequency × amplitude — {run_dir.name}\n"
        f"best efficiency {eta[best]:.1f}% at {freq[best]:.4g} Hz, {amp[best]:.3g} V (marked on all three)"
    )
    fig.tight_layout()
    return fig


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("run_dir", type=Path)
    parser.add_argument("--save", action="store_true")
    args = parser.parse_args()

    meta = yaml.safe_load((args.run_dir / "metadata.yaml").read_text())
    sweep_type = meta["sweep"]["type"]

    freq, amp, v_dc, v_rms, ripple, eta, i_dc, p_dc, p_total = np.loadtxt(
        args.run_dir / "summary.csv", delimiter=",", skiprows=1, unpack=True
    )

    if sweep_type == "grid":
        fig = _plot_grid(args.run_dir, freq, amp, v_dc, ripple, eta)
        out_name = "efficiency_grid.png"
    else:
        fig = _plot_1d(args.run_dir, sweep_type, freq, amp, v_dc, ripple, eta)
        out_name = "efficiency.png"

    if args.save:
        out = args.run_dir / out_name
        fig.savefig(out, dpi=150)
        print(out)
    else:
        plt.show()


if __name__ == "__main__":
    main()
