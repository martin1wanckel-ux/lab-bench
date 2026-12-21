"""Driver wrapper for the Joy-IT JDS6600 DDS function generator.

The JDS6600 is NOT SCPI -- it speaks a small custom ASCII protocol over a
USB-CDC serial port, and the exact byte layout is inconsistently
documented across hobbyist writeups. Rather than re-implementing that
protocol from scratch, this wraps the community `jds6600` package
(PyPI, github.com/WimDH/JDS6600), adding the same command logging and
metadata-friendly interface used by the Rigol driver.

    pip install jds6600

Verify the baud rate and method names against the version you actually
installed before first use -- see CHEATSHEET.md. 115200 is the commonly
reported default for this generator family, but was not independently
confirmed for every JDS6600 firmware revision.
"""
from __future__ import annotations

import logging
from typing import Any

log = logging.getLogger("lab.jds6600")

_WAVEFORMS = {
    "sine": 0,
    "square": 1,
    "pulse": 2,
    "triangle": 3,
    "sawtooth_up": 4,
    "sawtooth_down": 5,
}


class JDS6600Driver:
    def __init__(self, port: str, baudrate: int = 115200):
        try:
            import jds6600
        except ImportError as exc:
            raise ImportError(
                "pip install jds6600  (github.com/WimDH/JDS6600)"
            ) from exc

        log.debug("OPEN port=%s baud=%s", port, baudrate)
        self._dev = jds6600.jds6600(port, baudrate=baudrate)

    def _call(self, name: str, *args: Any, **kwargs: Any) -> Any:
        fn = getattr(self._dev, name, None)
        if fn is None:
            available = [a for a in dir(self._dev) if not a.startswith("_")]
            raise AttributeError(
                f"Installed jds6600 package has no '{name}'. "
                f"Available attributes: {available}. Check CHEATSHEET.md / package version."
            )
        log.debug("CALL %s(args=%r, kwargs=%r)", name, args, kwargs)
        result = fn(*args, **kwargs)
        log.debug("RESULT %r", result)
        return result

    def set_waveform(self, channel: int, waveform: str) -> None:
        code = _WAVEFORMS.get(waveform.lower())
        if code is None:
            raise ValueError(f"Unknown waveform {waveform!r}; known: {list(_WAVEFORMS)}")
        self._call("setwaveform", channel, code)

    def set_frequency(self, channel: int, hz: float) -> None:
        self._call("setfrequency", channel, hz)

    def set_amplitude(self, channel: int, vpp: float) -> None:
        self._call("setamplitude", channel, vpp)

    def set_offset(self, channel: int, volts: float) -> None:
        self._call("setoffset", channel, volts)

    def set_duty_cycle(self, channel: int, percent: float) -> None:
        self._call("setduty", channel, percent)

    def set_output(self, channel: int, enabled: bool) -> None:
        self._call("setoutput", channel, enabled)

    def apply(
        self,
        channel: int,
        frequency_hz: float | None = None,
        amplitude_vpp: float | None = None,
        offset_v: float | None = None,
        duty_cycle_pct: float | None = None,
        waveform: str | None = None,
        output_enabled: bool | None = None,
    ) -> None:
        if waveform is not None:
            self.set_waveform(channel, waveform)
        if frequency_hz is not None:
            self.set_frequency(channel, frequency_hz)
        if amplitude_vpp is not None:
            self.set_amplitude(channel, amplitude_vpp)
        if offset_v is not None:
            self.set_offset(channel, offset_v)
        if duty_cycle_pct is not None:
            self.set_duty_cycle(channel, duty_cycle_pct)
        if output_enabled is not None:
            self.set_output(channel, output_enabled)

    def close(self) -> None:
        close = getattr(self._dev, "close", None)
        if close:
            close()

    def __enter__(self) -> "JDS6600Driver":
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()
