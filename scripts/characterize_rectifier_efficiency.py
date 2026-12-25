#!/usr/bin/env python3
"""Sweep the function generator and measure full-wave bridge rectifier
efficiency into a resistive load, via the scope's MATH=CHAN1-CHAN2 trace
(the differential voltage across the load resistor -- see
docs/manual_rc_sweep_guide.md and the earlier session notes on why a
single-ended probe on a non-isolated bridge rectifier is misleading).

Efficiency is the standard rectifier figure of merit:

    eta = P_dc / P_total = (V_dc / V_rms)^2

where V_dc is the mean of the captured resistor voltage and V_rms is its
RMS (both computed over many ripple cycles, so capture-window phase
doesn't matter). Current and power follow from Ohm's law on the known
load resistor -- no separate current probe needed. The complementary
ripple factor r = V_ac_rms / V_dc (V_ac_rms = sqrt(V_rms^2 - V_dc^2))
is related by eta = 1 / (1 + r^2) and is reported alongside it.

Three sweep modes:

    --sweep frequency   amplitude held fixed, cap connected recommended.
                        Ripple shrinks (efficiency rises) as the ripple
                        period shrinks relative to R*C, then plateaus.
    --sweep amplitude    frequency held fixed. With a bare resistive
                        load (no cap), shows a real diode's conduction
                        angle narrowing at low amplitude -- efficiency
                        rises towards the ideal 81%% full-wave limit as
                        amplitude grows past 2x the diode drop. With
                        the cap connected, found empirically (this
                        session, real hardware) to show a genuine
                        optimum rather than a plateau: efficiency rises
                        then falls again at the highest amplitudes, as
                        the generator's own output stage starts to
                        distort the source sine.
    --sweep grid         full factorial grid over both frequency and
                        amplitude (--f-points x --a-points), to check
                        whether the best setting for one depends on the
                        other -- a 1D sweep can't show that interaction.

Examples:
    python scripts/characterize_rectifier_efficiency.py --dry-run \\
        --sweep frequency --fmin 20 --fmax 2000 --points 20 \\
        --fixed-amplitude 1.5 --r-ohm 1000 --c-farad 100e-6 --slug demo_freq

    python scripts/characterize_rectifier_efficiency.py \\
        --resource USB0::6833::1230::<serial>::0::INSTR --port /dev/ttyUSB0 \\
        --sweep amplitude --amin 0.3 --amax 2.0 --points 15 \\
        --fixed-freq 200 --r-ohm 1000 --trig-channel 1 --slug amp_sweep

    python scripts/characterize_rectifier_efficiency.py \\
        --resource USB0::6833::1230::<serial>::0::INSTR --port /dev/ttyUSB0 \\
        --sweep grid --fmin 20 --fmax 2000 --f-points 10 \\
        --amin 0.8 --amax 8.0 --a-points 8 --r-ohm 1000 --slug grid_sweep
"""
from __future__ import annotations

import argparse
import logging
import sys
import time
from pathlib import Path

import numpy as np
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core.experiment import new_run_dir, write_metadata
from core.logging_setup import setup_logging

log = logging.getLogger("lab.characterize_rectifier_efficiency")


def _target_scale(peak_v: float, headroom: float = 3.0, min_scale: float = 1e-3, max_scale: float = 10.0) -> float:
    return float(np.clip(peak_v / headroom, min_scale, max_scale))


def _dry_run_point_filtered(freq: float, amplitude_v: float, r_ohm: float, c_farad: float,
                             diode_vf: float, cycles: int) -> np.ndarray:
    """Frequency-sweep model (cap connected): the cap recharges to
    V_peak at each ripple pulse, then discharges exponentially through R
    until the next one (the standard large-capacitor approximation --
    good enough to validate the efficiency/ripple math, not a precise
    diode-circuit simulation).
    """
    v_peak = max(amplitude_v / 2 - 2 * diode_vf, 0.0)
    f_ripple = 2 * freq
    t_ripple = 1.0 / f_ripple
    duration = cycles / freq
    t = np.linspace(0, duration, 2000, endpoint=False)
    phase = t % t_ripple
    rng = np.random.default_rng(int(freq * 1000 + amplitude_v * 997) % (2**32))
    v = v_peak * np.exp(-phase / (r_ohm * c_farad)) + 0.01 * v_peak * rng.standard_normal(t.size)
    return t, v


def _dry_run_point_unfiltered(freq: float, amplitude_v: float, diode_vf: float, cycles: int) -> np.ndarray:
    """Amplitude-sweep model (no cap, bare resistive load): a real diode
    only conducts once the instantaneous input exceeds its forward drop,
    so the full-wave-rectified output is a clipped sine --
    max(0, amplitude_peak*|sin(wt)| - 2*Vf) -- rather than a clean
    rectified sine. At low amplitude the conduction angle narrows (more
    of each cycle spent at the zero floor); efficiency approaches the
    ideal 81%% full-wave limit only once amplitude is well above 2*Vf.
    """
    amplitude_peak = amplitude_v / 2
    w = 2 * np.pi * freq
    duration = cycles / freq
    t = np.linspace(0, duration, 2000, endpoint=False)
    rng = np.random.default_rng(int(freq * 1000 + amplitude_v * 997) % (2**32))
    v = np.clip(amplitude_peak * np.abs(np.sin(w * t)) - 2 * diode_vf, 0.0, None)
    v += 0.005 * amplitude_peak * rng.standard_normal(t.size)
    return t, v


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--resource", help="VISA resource string for the scope")
    parser.add_argument("--port", default="/dev/ttyUSB0", help="generator serial port")
    parser.add_argument("--gen-channel", type=int, default=1)
    parser.add_argument("--trig-channel", type=int, default=1, help="scope channel to trigger from")
    parser.add_argument("--r-ohm", type=float, default=1000.0, help="load resistor value")
    parser.add_argument("--c-farad", type=float, help="smoothing cap value, recorded in metadata and used for --dry-run")
    parser.add_argument("--sweep", choices=["frequency", "amplitude", "grid"], required=True)
    parser.add_argument("--fmin", type=float, default=20.0)
    parser.add_argument("--fmax", type=float, default=2000.0)
    parser.add_argument("--fixed-freq", type=float, default=200.0, help="Hz, used when --sweep amplitude")
    parser.add_argument("--amin", type=float, default=0.3)
    parser.add_argument("--amax", type=float, default=2.0)
    parser.add_argument("--fixed-amplitude", type=float, default=1.5, help="V, used when --sweep frequency")
    parser.add_argument("--points", type=int, default=20, help="used by --sweep frequency/amplitude")
    parser.add_argument("--f-points", type=int, default=10, help="used by --sweep grid")
    parser.add_argument("--a-points", type=int, default=8, help="used by --sweep grid")
    parser.add_argument("--cycles", type=int, default=20, help="input periods captured per point (averaging window)")
    parser.add_argument("--settle", type=float, default=0.2)
    parser.add_argument("--diode-vf", type=float, default=0.65, help="per-diode forward drop, for --dry-run only")
    parser.add_argument("--slug", default="rectifier_efficiency")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    setup_logging()

    if args.sweep == "frequency":
        freqs = np.geomspace(args.fmin, args.fmax, args.points)
        grid = [(float(f), args.fixed_amplitude) for f in freqs]
    elif args.sweep == "amplitude":
        amps = np.linspace(args.amin, args.amax, args.points)
        grid = [(args.fixed_freq, float(a)) for a in amps]
    else:
        freqs = np.geomspace(args.fmin, args.fmax, args.f_points)
        amps = np.linspace(args.amin, args.amax, args.a_points)
        grid = [(float(f), float(a)) for f in freqs for a in amps]

    run_dir = new_run_dir(args.slug)

    scope = gen = None
    idn = "DRY-RUN (no instrument connected)"
    try:
        if not args.dry_run:
            if not args.resource:
                parser.error("--resource is required unless --dry-run is given")
            from instruments.jds6600 import JDS6600Driver
            from instruments.rigol_ds1104 import RigolDS1104

            scope = RigolDS1104(args.resource)
            idn = scope.idn()
            log.info("Connected to %s", idn)
            scope.run()

            gen = JDS6600Driver(args.port)
            init_freq, init_amp = grid[0]
            gen.apply(channel=args.gen_channel, waveform="sine", frequency_hz=init_freq,
                      amplitude_v=init_amp, offset_v=0.0, output_enabled=True)
            time.sleep(0.3)
            scope.set_trigger_source(args.trig_channel)
            scope.set_trigger_sweep("AUTO")

        rows = []
        math_scale = 0.5  # arbitrary starting guess, re-ranged after the first real point
        for freq, amplitude in grid:
            point_dir = run_dir / f"f{freq:010.3f}Hz_a{amplitude:07.4f}V"
            point_dir.mkdir()

            if args.dry_run:
                if args.sweep == "amplitude":
                    # bare resistive load -- no cap in the real setup for this mode
                    t, v = _dry_run_point_unfiltered(freq, amplitude, args.diode_vf, args.cycles)
                else:
                    # frequency sweep and grid both assume the cap is connected
                    t, v = _dry_run_point_filtered(freq, amplitude, args.r_ohm, args.c_farad or 100e-6,
                                                    args.diode_vf, args.cycles)
            else:
                gen.set_frequency(args.gen_channel, freq)
                gen.set_amplitude(args.gen_channel, amplitude)

                s_per_div = (args.cycles / freq) / 12.0
                scope.set_timebase(s_per_div)

                # This measurement only needs V_dc/V_rms averaged over many
                # cycles, not a precisely phase-aligned single-shot capture
                # (unlike the RC sine-fit sweep) -- so instead of arming
                # :SINGLE and waiting for a qualifying edge, just read off
                # the continuously-running, AUTO-triggering display. That
                # sidesteps a real fragility found on real hardware: CH1's
                # relationship to the true input isn't monotonic in this
                # circuit (the bridge floats relative to the shared scope/
                # generator ground on one half-cycle -- see the earlier
                # 'half wave' investigation), so no fixed edge-trigger level
                # reliably fires at every amplitude in the sweep. AUTO sweep
                # mode's forced-trigger fallback has no such failure mode.
                sweep_duration = 12 * s_per_div
                time.sleep(max(args.settle, 3 * sweep_duration))
                cap = scope.get_waveform(channel="MATH", mode="NORM")
                t, v = cap.time_s, cap.voltage_v

                desired = _target_scale(float(np.max(np.abs(v))))
                if abs(desired - math_scale) / math_scale > 0.3:
                    math_scale = desired
                    scope.set_math_scale(math_scale)

            v_dc = float(np.mean(v))
            v_rms = float(np.sqrt(np.mean(v**2)))
            v_ac_rms = float(np.sqrt(max(v_rms**2 - v_dc**2, 0.0)))
            ripple_factor = v_ac_rms / v_dc if v_dc > 0 else float("nan")
            efficiency = (v_dc / v_rms) ** 2 if v_rms > 0 else float("nan")
            i_dc = v_dc / args.r_ohm
            p_dc = v_dc * i_dc
            p_total = v_rms**2 / args.r_ohm

            np.savetxt(point_dir / "waveform_chMATH.csv", np.column_stack([t, v]),
                       delimiter=",", header="time_s,voltage_v", comments="")
            with (point_dir / "metadata.yaml").open("w") as f:
                yaml.safe_dump({
                    "frequency_hz": freq,
                    "amplitude_v": amplitude,
                    "v_dc": v_dc,
                    "v_rms": v_rms,
                    "ripple_factor": ripple_factor,
                    "efficiency_pct": efficiency * 100,
                    "i_dc_a": i_dc,
                    "p_dc_w": p_dc,
                    "p_total_w": p_total,
                }, f, sort_keys=False)

            rows.append((freq, amplitude, v_dc, v_rms, ripple_factor, efficiency * 100, i_dc, p_dc, p_total))
            log.info("freq=%10.4g Hz  amp=%6.3g V  V_dc=%.4f V  eta=%6.2f%%  ripple=%.4f",
                      freq, amplitude, v_dc, efficiency * 100, ripple_factor)

    finally:
        if gen is not None:
            try:
                gen.set_output(args.gen_channel, False)
            except Exception:
                log.warning("Could not confirm generator output was switched off", exc_info=True)
            gen.close()
        if scope is not None:
            scope.close()

    summary = np.array(rows)
    np.savetxt(run_dir / "summary.csv", summary, delimiter=",",
               header="frequency_hz,amplitude_v,v_dc,v_rms,ripple_factor,efficiency_pct,i_dc_a,p_dc_w,p_total_w",
               comments="")

    write_metadata(run_dir, {
        "experiment": "Full-wave bridge rectifier efficiency sweep",
        "instrument": {"scope_idn": idn, "scope_resource": args.resource, "gen_port": args.port},
        "sweep": {
            "type": args.sweep, "points": args.points, "f_points": args.f_points, "a_points": args.a_points,
            "fmin_hz": args.fmin, "fmax_hz": args.fmax, "fixed_freq_hz": args.fixed_freq,
            "amin_v": args.amin, "amax_v": args.amax, "fixed_amplitude_v": args.fixed_amplitude,
            "cycles_per_capture": args.cycles, "gen_channel": args.gen_channel, "trig_channel": args.trig_channel,
        },
        "components": {"r_ohm": args.r_ohm, "c_farad": args.c_farad},
    })

    log.info("Sweep complete: %s", run_dir)
    print(run_dir)


if __name__ == "__main__":
    main()
