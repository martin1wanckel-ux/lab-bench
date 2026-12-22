# lab-bench

Personal instrument-control repo for a home electronics bench:

- **Rigol DS1104Z** oscilloscope (SCPI over USB/USBTMC or LAN, via PyVISA)
- **Joy-IT JDS6600** DDS function generator (custom serial protocol over USB, via the community `jds6600` package)

Design is deliberately lightweight: standard-library `logging` + plain
CSV/YAML files + matplotlib, not a full lab-automation framework. See
`reports/Lab instrument data workflow patterns.md` (one level up, in
`~/reports/`) for the research behind these choices — in short, frameworks
like QCoDeS, Labber and Bluesky are built for multi-instrument, multi-user
facilities, and their database/licensing/RunEngine overhead isn't worth it
for two instruments on one bench. What's worth borrowing from them:
**always log the raw instrument I/O**, and **never let measurement data
exist without metadata describing exactly how it was taken.**

## Layout

```
lab-bench/
├── instruments/          # one driver module per instrument
│   ├── rigol_ds1104.py
│   └── jds6600.py
├── core/
│   ├── logging_setup.py  # rotating debug log of all instrument I/O
│   └── experiment.py     # one timestamped folder per run + metadata.yaml
├── scripts/               # CLI entry points — the things you actually run
│   ├── capture_scope.py
│   ├── gen_set.py
│   └── plot_capture.py
├── udev/                  # Linux permission rules for both instruments
├── data/                  # one folder per experiment run (see below)
├── logs/                  # lab.log — every SCPI/serial command + reply
└── notebooks/             # ad hoc analysis once you have > 1 run to compare
```

### Experiment run convention

Every capture or generator-configuration action creates one folder:

```
data/2026-12-21_180311_sine_1khz/
├── waveform_ch1.csv     # time_s,voltage_v
└── metadata.yaml        # everything needed to reproduce the run
```

`metadata.yaml` always records: timestamp, operator, the instrument's
`*IDN?` string (or port, for the generator), the exact scope/generator
settings active during the run, the git commit hash of this repo (+ dirty
flag) at the time, and free-text notes. This is the one thing every
framework in the research agreed on: **capture settings automatically,
right next to the data, every time** — never rely on remembering what the
timebase or trigger was set to.

## Setup

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
```

Then install the udev rules so you don't need `sudo` for every run — see
`udev/` and `CHEATSHEET.md`.

## Quick start

```bash
# Scope: find your resource string first (see CHEATSHEET.md), then:
python scripts/capture_scope.py --resource USB0::6833::1230::DS1ZC272901526::0::INSTR \
    --channel 1 --slug sine_1khz

# No hardware yet? Everything works end-to-end with synthetic data:
python scripts/capture_scope.py --dry-run --channel 1 --slug demo

# Plot any saved run:
python scripts/plot_capture.py data/<run-folder> --save

# Generator:
python scripts/gen_set.py --port /dev/ttyUSB0 --channel 1 \
    --freq 1000 --amplitude 2.0 --waveform sine --on
```

Full command reference, connection strings, and Linux troubleshooting:
see **CHEATSHEET.md**.

Want to run a measurement (e.g. an RC frequency sweep) entirely by hand
from the scope's and generator's own front panels, with every
oscilloscope setting explained -- trigger modes, timebase, why the two
channels are always time-aligned -- see
**docs/manual_rc_sweep_guide.md**.
