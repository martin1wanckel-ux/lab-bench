"""Driver wrapper for the Joy-IT JDS6600 DDS function generator.

The JDS6600 is NOT SCPI -- it speaks a small custom ASCII protocol over a
USB-CDC serial port. Rather than re-implementing that protocol, this
wraps the community `jds6600` package (PyPI, github.com/WimDH/JDS6600),
adding the same command logging and metadata-friendly interface used by
the Rigol driver.

    pip install jds6600

Confirmed against the installed package on this bench (class `JDS6600`,
not lowercase `jds6600` as some older writeups suggest):

- `JDS6600(port)` takes no baud rate argument -- it's hardcoded to
  115200 inside the package itself, not independently configurable here.
- You must call `.connect()` after constructing it.
- `set_waveform(channel, value)` takes a *name string* from
  `jds6600.WAVEFORMS`, not a numeric code (that list includes the
  package's own typo, "parial_sine").
- There is no per-channel output on/off call. `set_channels(ch1, ch2)`
  sets the enabled state of *both* channels at once, so toggling one
  channel means reading `get_channels()` first and only flipping the
  requested one.
- The package's docstrings don't specify Vpp vs. another amplitude
  convention -- the value is passed straight through as "amplitude_v"
  rather than assumed to be peak-to-peak.
"""
from __future__ import annotations

import logging
from typing import Any

log = logging.getLogger("lab.jds6600")


class JDS6600Driver:
    def __init__(self, port: str):
        try:
            import jds6600
        except ImportError as exc:
            raise ImportError(
                "pip install jds6600  (github.com/WimDH/JDS6600)"
            ) from exc

        self._lib = jds6600
        log.debug("OPEN port=%s", port)
        self._dev = jds6600.JDS6600(port)
        self._call("connect")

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
        if waveform not in self._lib.WAVEFORMS:
            raise ValueError(f"Unknown waveform {waveform!r}; known: {self._lib.WAVEFORMS}")
        self._call("set_waveform", channel, waveform)

    def set_frequency(self, channel: int, hz: float) -> None:
        self._call("set_frequency", channel, hz)

    def set_amplitude(self, channel: int, volts: float) -> None:
        self._call("set_amplitude", channel, volts)

    def set_offset(self, channel: int, volts: float) -> None:
        self._call("set_offset", channel, volts)

    def set_duty_cycle(self, channel: int, percent: float) -> None:
        self._call("set_dutycycle", channel, percent)

    def get_channels(self) -> tuple[bool, bool]:
        return self._call("get_channels")

    def set_output(self, channel: int, enabled: bool) -> None:
        ch1, ch2 = self.get_channels()
        if channel == 1:
            ch1 = enabled
        elif channel == 2:
            ch2 = enabled
        else:
            raise ValueError(f"channel must be 1 or 2, got {channel}")
        self._call("set_channels", ch1, ch2)

    def apply(
        self,
        channel: int,
        frequency_hz: float | None = None,
        amplitude_v: float | None = None,
        offset_v: float | None = None,
        duty_cycle_pct: float | None = None,
        waveform: str | None = None,
        output_enabled: bool | None = None,
    ) -> None:
        if waveform is not None:
            self.set_waveform(channel, waveform)
        if frequency_hz is not None:
            self.set_frequency(channel, frequency_hz)
        if amplitude_v is not None:
            self.set_amplitude(channel, amplitude_v)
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
