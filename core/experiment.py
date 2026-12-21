"""Experiment run bookkeeping: one timestamped folder per run under data/,
holding the raw waveform CSV(s), a metadata.yaml sidecar, and any derived
plot. Each folder is self-contained and reproducible on its own -- the
same convention used by PyMeasure's unique_filename() and by personal
Rigol-logging repos like RoGeorge/DS1054Z_data_logger, just with a YAML
sidecar instead of (or in addition to) a commented CSV header.
"""
from __future__ import annotations

import datetime as dt
import getpass
import platform
import subprocess
from pathlib import Path
from typing import Any

import yaml

REPO_ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = REPO_ROOT / "data"


def _git_commit() -> dict[str, Any]:
    try:
        commit = subprocess.check_output(
            ["git", "rev-parse", "HEAD"], cwd=REPO_ROOT, text=True, stderr=subprocess.DEVNULL
        ).strip()
        dirty = bool(
            subprocess.check_output(
                ["git", "status", "--porcelain"], cwd=REPO_ROOT, text=True, stderr=subprocess.DEVNULL
            ).strip()
        )
        return {"commit": commit, "dirty": dirty}
    except Exception:
        return {"commit": None, "dirty": None}


def new_run_dir(slug: str) -> Path:
    stamp = dt.datetime.now().strftime("%Y-%m-%d_%H%M%S")
    run_dir = DATA_DIR / f"{stamp}_{slug}"
    run_dir.mkdir(parents=True, exist_ok=False)
    return run_dir


def write_metadata(run_dir: Path, data: dict[str, Any]) -> Path:
    data = dict(data)
    data.setdefault("timestamp", dt.datetime.now().isoformat(timespec="seconds"))
    data.setdefault("operator", getpass.getuser())
    software = dict(data.get("software", {}))
    software.setdefault("python", platform.python_version())
    software.setdefault("git", _git_commit())
    data["software"] = software

    path = run_dir / "metadata.yaml"
    with path.open("w") as f:
        yaml.safe_dump(data, f, sort_keys=False)
    return path
