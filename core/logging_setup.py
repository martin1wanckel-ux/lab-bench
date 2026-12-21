"""Central logging configuration for the lab-bench package.

Mirrors the pattern used by PyVISA/PyMeasure/QCoDeS: a rotating file with
full DEBUG-level instrument I/O (every SCPI/serial command and reply),
plus a quieter console stream so normal runs aren't noisy.
"""
from __future__ import annotations

import logging
import logging.handlers
from pathlib import Path

LOG_DIR = Path(__file__).resolve().parent.parent / "logs"


def setup_logging(level: int = logging.DEBUG, console_level: int = logging.INFO) -> None:
    LOG_DIR.mkdir(exist_ok=True)
    root = logging.getLogger("lab")
    root.setLevel(level)

    file_handler = logging.handlers.RotatingFileHandler(
        LOG_DIR / "lab.log", maxBytes=5_000_000, backupCount=5
    )
    file_handler.setFormatter(
        logging.Formatter("%(asctime)s %(levelname)-7s %(name)s: %(message)s")
    )
    file_handler.setLevel(level)

    console_handler = logging.StreamHandler()
    console_handler.setFormatter(logging.Formatter("%(levelname)-7s %(name)s: %(message)s"))
    console_handler.setLevel(console_level)

    root.handlers.clear()
    root.addHandler(file_handler)
    root.addHandler(console_handler)
