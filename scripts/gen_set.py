#!/usr/bin/env python3
"""Set the Joy-IT JDS6600 output and record the applied settings as metadata.

Example:
    python scripts/gen_set.py --port /dev/ttyUSB0 --channel 1 --freq 1000 \\
        --amplitude 2.0 --waveform sine --on

    python scripts/gen_set.py --dry-run --freq 1000 --amplitude 2.0 --waveform sine --on
"""
from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core.experiment import new_run_dir, write_metadata
from core.logging_setup import setup_logging

log = logging.getLogger("lab.gen_set")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--port", default="/dev/ttyUSB0")
    parser.add_argument("--baud", type=int, default=115200, help="verify against your unit; see CHEATSHEET.md")
    parser.add_argument("--channel", type=int, default=1, choices=[1, 2])
    parser.add_argument("--freq", type=float, help="Hz")
    parser.add_argument("--amplitude", type=float, help="Vpp")
    parser.add_argument("--offset", type=float, default=0.0, help="V")
    parser.add_argument("--duty", type=float, default=50.0, help="percent")
    parser.add_argument("--waveform", default="sine")
    parser.add_argument("--on", action="store_true")
    parser.add_argument("--off", action="store_true")
    parser.add_argument("--slug", default="gen_set")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    setup_logging()

    settings = {
        "channel": args.channel,
        "frequency_hz": args.freq,
        "amplitude_vpp": args.amplitude,
        "offset_v": args.offset,
        "duty_cycle_pct": args.duty,
        "waveform": args.waveform,
        "output_enabled": True if args.on else (False if args.off else None),
    }

    if args.dry_run:
        log.info("Dry run: not talking to hardware. Would apply: %s", settings)
    else:
        from instruments.jds6600 import JDS6600Driver

        with JDS6600Driver(args.port, baudrate=args.baud) as gen:
            gen.apply(**settings)

    run_dir = new_run_dir(args.slug)
    write_metadata(
        run_dir,
        {
            "instrument": {"model": "Joy-IT JDS6600", "port": args.port, "baud": args.baud},
            "generator": settings,
        },
    )
    log.info("Recorded generator settings to %s", run_dir)
    print(run_dir)


if __name__ == "__main__":
    main()
