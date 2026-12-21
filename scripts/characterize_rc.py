#!/usr/bin/env python3
"""Characterize an RC low-pass filter by sweeping frequency and measuring
gain/phase between the generator's output and the voltage across the
capacitor.

Wiring assumed:
    JDS6600 CH<gen-channel> --- R (potentiometer) ---+--- C --- GND
                                                       |
    Rigol CH<in-channel>  probes here (before R, i.e. the generator node)
    Rigol CH<out-channel> probes here (across C)

At each frequency: set the generator, re-adjust the scope's horizontal
timebase so a handful of periods fit on screen, arm a single-shot
acquisition (:SINGLE) and wait for it to actually complete before reading
anything. Both channels are then read from that one frozen, stopped
trace -- only the :WAV:SOUR channel selection changes between the two
reads, nothing about the acquisition itself. Reading off a continuously
running display instead was tried first and abandoned: at slow
timebases it's possible to catch the trace mid-update between the two
channel reads, which showed up as mismatched sample counts and
physically impossible gain (output amplitude exceeding input). A sine of
the known frequency is then fit to each channel to get amplitude and
phase; gain and phase lag come directly from those two fits.

Examples:
    python scripts/characterize_rc.py --resource USB0::6833::1230::<serial>::0::INSTR \\
        --port /dev/ttyUSB0 --fmin 10 --fmax 100000 --points 30 --slug rc_sweep

    python scripts/characterize_rc.py --dry-run --r-ohm 10000 --c-farad 10e-9 \\
        --fmin 10 --fmax 1000000 --points 30 --slug demo_sweep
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
from core.sinefit import fit_sine, wrap_deg

log = logging.getLogger("lab.characterize_rc")


def _target_scale(amplitude_v: float, headroom: float = 3.0, min_scale: float = 1e-3, max_scale: float = 10.0) -> float:
    """Volts/div so a signal of this amplitude uses a good fraction of the
    screen (headroom divisions of margin above the peak) without clipping.
    """
    return float(np.clip(amplitude_v / headroom, min_scale, max_scale))


def _dry_run_point(freq: float, r_ohm: float, c_farad: float, amplitude_v: float, cycles: int):
    w = 2 * np.pi * freq
    h = 1 / (1 + 1j * w * r_ohm * c_farad)
    t = np.linspace(0, cycles / freq, 1200, endpoint=False)
    rng = np.random.default_rng(int(freq * 1000) % (2**32))
    noise = lambda: 0.01 * amplitude_v * rng.standard_normal(t.size)
    vin = amplitude_v * np.sin(w * t) + noise()
    vout = amplitude_v * abs(h) * np.sin(w * t + np.angle(h)) + noise()
    return t, vin, vout


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--resource", help="VISA resource string for the scope")
    parser.add_argument("--port", default="/dev/ttyUSB0", help="generator serial port")
    parser.add_argument("--gen-channel", type=int, default=1)
    parser.add_argument("--in-channel", type=int, default=1, help="scope channel reading Vin (before R)")
    parser.add_argument("--out-channel", type=int, default=2, help="scope channel reading Vout (across C)")
    parser.add_argument("--amplitude", type=float, default=2.0, help="generator amplitude, volts")
    parser.add_argument("--fmin", type=float, default=10.0)
    parser.add_argument("--fmax", type=float, default=100_000.0)
    parser.add_argument("--points", type=int, default=25)
    parser.add_argument("--cycles", type=int, default=5, help="periods to fit across the screen per capture")
    parser.add_argument("--settle", type=float, default=0.1, help="generator settle time before arming each single-shot acquisition")
    parser.add_argument("--r-ohm", type=float, help="nominal/measured pot resistance, recorded in metadata; if given, implied C is printed")
    parser.add_argument("--c-farad", type=float, help="nominal capacitor value, recorded in metadata; if given, implied R is printed")
    parser.add_argument("--slug", default="rc_sweep")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    setup_logging()

    freqs = np.geomspace(args.fmin, args.fmax, args.points)
    run_dir = new_run_dir(args.slug)

    scope = gen = None
    idn = "DRY-RUN (no instrument connected)"
    try:
        if args.dry_run:
            r_ohm = args.r_ohm or 10_000.0
            c_farad = args.c_farad or 10e-9
            log.info("Dry run: simulating ideal RC low-pass, R=%.0f ohm, C=%.3g F", r_ohm, c_farad)
        else:
            if not args.resource:
                parser.error("--resource is required unless --dry-run is given")
            from instruments.jds6600 import JDS6600Driver
            from instruments.rigol_ds1104 import RigolDS1104

            scope = RigolDS1104(args.resource)
            idn = scope.idn()
            log.info("Connected to %s", idn)

            gen = JDS6600Driver(args.port)
            gen.apply(
                channel=args.gen_channel,
                waveform="sine",
                frequency_hz=float(freqs[0]),
                amplitude_v=args.amplitude,
                offset_v=0.0,
                output_enabled=True,
            )

            # Auto-range both channels for the known input amplitude. CH_in
            # stays fixed all sweep (the generator amplitude doesn't change);
            # CH_out starts at the same guess (gain ~0 dB near the passband)
            # and gets re-ranged below as the signal shrinks past the corner.
            scale_in = _target_scale(args.amplitude)
            scope.set_channel_scale(args.in_channel, scale_in)
            scope.set_channel_offset(args.in_channel, 0.0)
            scale_out = scale_in
            scope.set_channel_scale(args.out_channel, scale_out)
            scope.set_channel_offset(args.out_channel, 0.0)
            scope.set_trigger_source(args.in_channel)
            scope.set_trigger_level(0.0)
            time.sleep(0.5)

        rows = []
        for freq in freqs:
            point_dir = run_dir / f"f_{freq:011.3f}Hz"
            point_dir.mkdir()

            if args.dry_run:
                t, vin, vout = _dry_run_point(freq, r_ohm, c_farad, args.amplitude, args.cycles)
            else:
                gen.set_frequency(args.gen_channel, float(freq))
                s_per_div = (args.cycles / freq) / 12.0
                scope.set_timebase(s_per_div)
                time.sleep(args.settle)

                # Occasional one-off USB/serial glitches (empty reads, a
                # missed trigger) have been observed against real hardware;
                # retry the whole single-shot-and-capture a few times rather
                # than losing the entire sweep to a transient hiccup.
                for point_attempt in range(1, 4):
                    try:
                        scope.single()
                        # :TRIG:STAT? can report STOP as soon as the trigger
                        # fires, well before the on-screen record actually
                        # finishes filling -- at slow timebases that fill
                        # genuinely takes wall-clock time (12 divisions
                        # worth). Wait that out first; confirmed as
                        # empty-payload reads before this fix.
                        sweep_duration = 12 * s_per_div
                        time.sleep(sweep_duration * 1.2 + 0.05)
                        scope.wait_for_single_trigger(timeout_s=max(2.0, sweep_duration))
                        cap_in = scope.get_waveform(channel=args.in_channel, mode="NORM")
                        cap_out = scope.get_waveform(channel=args.out_channel, mode="NORM")
                        break
                    except (TimeoutError, RuntimeError) as exc:
                        log.warning("f=%.1f Hz attempt %d/3 failed: %s", freq, point_attempt, exc)
                        if point_attempt == 3:
                            raise
                t = cap_in.time_s
                vin, vout = cap_in.voltage_v, cap_out.voltage_v

            amp_in, phase_in, _ = fit_sine(t, vin, freq)
            amp_out, phase_out, _ = fit_sine(t, vout, freq)
            gain_db = 20 * np.log10(amp_out / amp_in) if amp_in > 0 else float("nan")
            phase_deg = wrap_deg(np.degrees(phase_out - phase_in))

            if not args.dry_run:
                desired = _target_scale(amp_out)
                if abs(desired - scale_out) / scale_out > 0.3:
                    scale_out = desired
                    scope.set_channel_scale(args.out_channel, scale_out)

            np.savetxt(point_dir / "waveform_in.csv", np.column_stack([t, vin]),
                       delimiter=",", header="time_s,voltage_v", comments="")
            np.savetxt(point_dir / "waveform_out.csv", np.column_stack([t, vout]),
                       delimiter=",", header="time_s,voltage_v", comments="")
            with (point_dir / "metadata.yaml").open("w") as f:
                yaml.safe_dump({
                    "frequency_hz": float(freq),
                    "vin_amplitude_v": float(amp_in),
                    "vout_amplitude_v": float(amp_out),
                    "gain_db": float(gain_db),
                    "phase_deg": float(phase_deg),
                    "scale_out_v_per_div": None if args.dry_run else float(scale_out),
                }, f, sort_keys=False)

            rows.append((freq, amp_in, amp_out, gain_db, phase_deg))
            log.info("f=%10.1f Hz  gain=%7.2f dB  phase=%7.2f deg", freq, gain_db, phase_deg)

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
               header="freq_hz,vin_v,vout_v,gain_db,phase_deg", comments="")

    write_metadata(run_dir, {
        "experiment": "RC low-pass frequency sweep",
        "instrument": {"scope_idn": idn, "scope_resource": args.resource, "gen_port": args.port},
        "sweep": {
            "fmin_hz": args.fmin, "fmax_hz": args.fmax, "points": args.points,
            "cycles_per_capture": args.cycles, "amplitude_v": args.amplitude,
            "gen_channel": args.gen_channel, "in_channel": args.in_channel, "out_channel": args.out_channel,
        },
        "components": {"r_ohm": args.r_ohm, "c_farad": args.c_farad},
    })

    log.info("Sweep complete: %s", run_dir)
    print(run_dir)


if __name__ == "__main__":
    main()
