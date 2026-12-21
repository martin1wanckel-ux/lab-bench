"""Least-squares single-frequency sine fit.

Used by scripts/characterize_rc.py to extract amplitude and phase from a
captured waveform at a known, generator-set frequency. Fitting is linear
(frequency held fixed) so it's robust and needs no external optimizer:

    V(t) = p*sin(w t) + q*cos(w t) + c = A*sin(w t + phi) + c

with A = hypot(p, q), phi = atan2(q, p).
"""
from __future__ import annotations

import numpy as np


def fit_sine(t: np.ndarray, v: np.ndarray, freq_hz: float) -> tuple[float, float, float]:
    """Return (amplitude, phase_rad, dc_offset) for v(t) at freq_hz."""
    w = 2 * np.pi * freq_hz
    design = np.column_stack([np.sin(w * t), np.cos(w * t), np.ones_like(t)])
    (p, q, c), *_ = np.linalg.lstsq(design, v, rcond=None)
    amplitude = float(np.hypot(p, q))
    phase = float(np.arctan2(q, p))
    return amplitude, phase, float(c)


def wrap_deg(angle_deg: float) -> float:
    """Wrap an angle in degrees to (-180, 180]."""
    return (angle_deg + 180.0) % 360.0 - 180.0
