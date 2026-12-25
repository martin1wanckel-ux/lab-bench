#!/usr/bin/env python3
"""Capture a waveform from the Rigol DS1104 and save it with metadata.

Examples:
    python scripts/capture_scope.py --resource USB0::6833::1230::DS1ZA000000::0::INSTR \\
        --channel 1 --slug sine_1khz

    python scripts/capture_scope.py --dry-run --channel 1 --slug demo   # no hardware needed

    # Capture the MATH trace instead of a numbered channel -- e.g. to read
    # back CHAN1-CHAN2, the standard way to get the voltage across a
    # floating component (neither end grounded) using two single-ended
    # probes. Configure the operation/sources on the scope first (front
    # panel, or :MATH:OPER/:MATH:SOUR1/:MATH:SOUR2/:MATH:DISP via SCPI) --
    # this just reads back whatever MATH is already set up to compute.
    python scripts/capture_scope.py --resource USB0::6833::1230::DS1ZA000000::0::INSTR \\
        --channel MATH --slug resistor_voltage
"""
from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core.experiment import new_run_dir, write_metadata
from core.logging_setup import setup_logging

log = logging.getLogger("lab.capture_scope")


def _channel_arg(value: str) -> int | str:
    if value.upper() == "MATH":
        return "MATH"
    try:
        return int(value)
    except ValueError:
        raise argparse.ArgumentTypeError(f"--channel must be an integer or 'MATH', got {value!r}") from None


def _dry_run_capture(channel: int | str):
    from instruments.rigol_ds1104 import WaveformCapture

    t = np.linspace(0, 2e-3, 1200)
    v = 1.5 * np.sin(2 * np.pi * 1000 * t) + 0.02 * np.random.randn(t.size)
    meta = {
        "mode": "DRY_RUN",
        "scale": {"voltage_v_per_div": 0.5, "offset_v": 0.0, "probe_ratio": 1.0},
        "timebase": {"s_per_div": 2e-4, "offset_s": 0.0},
        "trigger": {"mode": "EDGE", "source": f"CHAN{channel}", "slope": "POS"},
    }
    return WaveformCapture(channel=channel, time_s=t, voltage_v=v, meta=meta)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--resource", help="VISA resource string for the scope")
    parser.add_argument("--channel", type=_channel_arg, default=1, help="1, 2, or MATH")
    parser.add_argument("--mode", default="NORM", choices=["NORM", "RAW"])
    parser.add_argument("--slug", default="capture", help="short label for the run folder")
    parser.add_argument("--notes", default="")
    parser.add_argument("--dry-run", action="store_true", help="generate synthetic data, no hardware")
    args = parser.parse_args()

    setup_logging()

    if args.dry_run:
        log.info("Dry run: generating synthetic waveform instead of talking to hardware")
        capture = _dry_run_capture(args.channel)
        idn = "DRY-RUN (no instrument connected)"
        resource = None
    else:
        if not args.resource:
            parser.error("--resource is required unless --dry-run is given")
        from instruments.rigol_ds1104 import RigolDS1104

        with RigolDS1104(args.resource) as scope:
            idn = scope.idn()
            log.info("Connected to %s", idn)
            capture = scope.get_waveform(channel=args.channel, mode=args.mode)
        resource = args.resource

    run_dir = new_run_dir(args.slug)
    csv_path = run_dir / f"waveform_ch{capture.channel}.csv"
    np.savetxt(
        csv_path,
        np.column_stack([capture.time_s, capture.voltage_v]),
        delimiter=",",
        header="time_s,voltage_v",
        comments="",
    )

    write_metadata(
        run_dir,
        {
            "instrument": {"model": "Rigol DS1104Z", "idn": idn, "resource": resource},
            "channel": capture.channel,
            "acquisition": capture.meta,
            "notes": args.notes,
        },
    )

    log.info("Saved capture to %s", run_dir)
    print(run_dir)


if __name__ == "__main__":
    main()
