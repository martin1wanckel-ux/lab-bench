"""PyVISA/SCPI driver for the Rigol DS1104Z-series oscilloscope.

Every command/response pair is logged at DEBUG through the "lab.rigol"
logger (see core.logging_setup) -- same idea as QCoDeS's visa logger and
PyMeasure's Adapter: nothing talks to the instrument without a trace of
exactly what was sent.

Connect over USB (needs pyvisa-py + a udev rule, see udev/ and
CHEATSHEET.md) or over LAN, which avoids USB permissions entirely:

    RigolDS1104("USB0::6833::1230::<serial>::0::INSTR")
    RigolDS1104("TCPIP0::192.168.1.50::INSTR")
"""
from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field
from typing import Any

import numpy as np
import pyvisa

log = logging.getLogger("lab.rigol")


@dataclass
class WaveformCapture:
    channel: int | str
    time_s: np.ndarray
    voltage_v: np.ndarray
    meta: dict[str, Any] = field(default_factory=dict)


class RigolDS1104:
    def __init__(self, resource: str, timeout_ms: int = 15000):
        rm = pyvisa.ResourceManager("@py")
        log.debug("OPEN %s", resource)
        self.inst = rm.open_resource(resource)
        self.inst.timeout = timeout_ms
        self.resource = resource

    def _write(self, cmd: str) -> None:
        log.debug("WRITE %s", cmd)
        self.inst.write(cmd)

    def _query(self, cmd: str) -> str:
        log.debug("QUERY %s", cmd)
        resp = self.inst.query(cmd).strip()
        log.debug("REPLY %s", resp)
        return resp

    def idn(self) -> str:
        return self._query("*IDN?")

    def run(self) -> None:
        self._write(":RUN")

    def stop(self) -> None:
        self._write(":STOP")

    def single(self) -> None:
        self._write(":SINGLE")

    def trigger_status(self) -> str:
        return self._query(":TRIG:STAT?")

    def wait_for_single_trigger(self, timeout_s: float, poll_interval_s: float = 0.05) -> None:
        """Block until a :SINGLE acquisition armed with .single() completes.

        Reading both channels from a *stopped*, completed single-shot
        acquisition avoids a race seen in practice: reading both channels
        off a continuously-running display can catch the trace mid-update,
        so the two channels come back with different point counts (or
        garbage data) if a new trigger fires between the two reads.
        """
        deadline = time.monotonic() + timeout_s
        while time.monotonic() < deadline:
            if self.trigger_status() == "STOP":
                return
            time.sleep(poll_interval_s)
        raise TimeoutError(f"Scope never reached STOP after :SINGLE within {timeout_s:.2f}s")

    def autoscale(self) -> None:
        self._write(":AUTO")

    def set_timebase(self, s_per_div: float) -> None:
        self._write(f":TIM:SCAL {s_per_div:.6e}")

    def set_channel_scale(self, channel: int, volts_per_div: float) -> None:
        self._write(f":CHAN{channel}:SCAL {volts_per_div:.6e}")

    def set_channel_offset(self, channel: int, volts: float) -> None:
        self._write(f":CHAN{channel}:OFFS {volts:.6e}")

    def set_trigger_source(self, channel: int) -> None:
        self._write(f":TRIG:EDGE:SOUR CHAN{channel}")

    def set_trigger_level(self, volts: float) -> None:
        self._write(f":TRIG:EDGE:LEV {volts:.6e}")

    def set_trigger_sweep(self, mode: str) -> None:
        """mode: AUTO (force-triggers if no qualifying edge is found --
        use this for continuous-run reads where you don't need a precise
        single-shot capture), NORMAL, or SINGLE."""
        self._write(f":TRIG:SWE {mode}")

    def set_math_scale(self, volts_per_div: float) -> None:
        self._write(f":MATH:SCAL {volts_per_div:.6e}")

    def channel_scale(self, channel: int) -> dict[str, float]:
        return {
            "voltage_v_per_div": float(self._query(f":CHAN{channel}:SCAL?")),
            "offset_v": float(self._query(f":CHAN{channel}:OFFS?")),
            "probe_ratio": float(self._query(f":CHAN{channel}:PROB?")),
        }

    def math_scale(self) -> dict[str, Any]:
        """Like channel_scale(), but for the MATH trace -- no probe ratio,
        and it additionally reports what operation it's configured to do
        (e.g. SUBT of CHAN1-CHAN2, the standard way to get the voltage
        across a floating component from two single-ended probes).
        """
        return {
            "voltage_v_per_div": float(self._query(":MATH:SCAL?")),
            "offset_v": float(self._query(":MATH:OFFS?")),
            "operator": self._query(":MATH:OPER?"),
            "source1": self._query(":MATH:SOUR1?"),
            "source2": self._query(":MATH:SOUR2?"),
        }

    def timebase(self) -> dict[str, float]:
        return {
            "s_per_div": float(self._query(":TIM:SCAL?")),
            "offset_s": float(self._query(":TIM:OFFS?")),
        }

    def trigger(self) -> dict[str, str]:
        return {
            "mode": self._query(":TRIG:MODE?"),
            "source": self._query(":TRIG:EDGE:SOUR?"),
            "slope": self._query(":TRIG:EDGE:SLOP?"),
        }

    def _read_waveform_block(self, retries: int = 3) -> np.ndarray:
        """Read the IEEE-488.2 definite-length block returned by :WAV:DATA?.

        pyvisa's query_binary_values()/read_binary_values() hang against
        this scope over pyvisa-py's USBTMC backend -- its chunked-read
        loop never settles on the end of the message. A plain write() +
        read_raw() returns the whole block (plus a trailing newline) in
        one shot, so we parse the '#<ndigits><length><data>' header
        ourselves instead of relying on the helper. The short sleep
        before reading is also required -- reading immediately after
        write() reliably times out, confirmed against real hardware.

        Occasionally (confirmed against real hardware, intermittent) the
        transfer comes back with a zero-length payload despite a
        well-formed header -- a one-off USB read glitch rather than
        anything reproducible. Retried a few times before giving up.
        """
        last_error: Exception | None = None
        for attempt in range(1, retries + 1):
            log.debug("WRITE :WAV:DATA? (attempt %d/%d)", attempt, retries)
            self.inst.write(":WAV:DATA?")
            time.sleep(0.2)
            raw = self.inst.read_raw()
            log.debug("REPLY <%d bytes>", len(raw))

            if raw[0:1] != b"#":
                last_error = ValueError(f"Unexpected waveform block header: {raw[:16]!r}")
                continue
            n_length_digits = int(raw[1:2])
            header_len = 2 + n_length_digits
            length = int(raw[2:header_len])
            if length == 0:
                last_error = ValueError("Waveform block header declared zero-length payload")
                continue
            data = raw[header_len : header_len + length]
            return np.frombuffer(data, dtype=np.uint8)
        raise RuntimeError(f"Failed to read waveform block after {retries} attempts") from last_error

    def get_waveform(self, channel: int | str = 1, mode: str = "NORM") -> WaveformCapture:
        """Capture one channel (or the MATH trace) via the :WAV subsystem.

        mode="NORM" reads the on-screen points (fast, works while running).
        mode="RAW" reads the full acquisition memory -- call self.stop()
        first, since RAW is only available on a stopped acquisition.

        channel="MATH" reads the configured math trace instead of a
        numbered channel -- e.g. CHAN1-CHAN2, the standard way to get the
        voltage across a floating component (like a load resistor with
        neither end grounded) using two single-ended probes: probe both
        ends against the shared ground and subtract, rather than needing
        a true differential probe. Configure the operation and sources
        first (:MATH:OPER SUBT, :MATH:SOUR1/2, :MATH:DISP ON), either
        from the front panel or via raw SCPI -- this method only reads
        back whatever is already configured, it doesn't set it up.
        """
        is_math = isinstance(channel, str) and channel.upper() == "MATH"
        source = "MATH" if is_math else f"CHAN{channel}"
        self._write(f":WAV:SOUR {source}")
        self._write(f":WAV:MODE {mode}")
        self._write(":WAV:FORM BYTE")

        preamble = self._query(":WAV:PRE?").split(",")
        x_increment, x_origin, x_reference = (float(preamble[i]) for i in (4, 5, 6))
        y_increment, y_origin, y_reference = (float(preamble[i]) for i in (7, 8, 9))

        raw = self._read_waveform_block()

        voltage_v = (raw - y_reference - y_origin) * y_increment
        time_s = (np.arange(raw.size) - x_reference) * x_increment + x_origin

        meta = {
            "mode": mode,
            "scale": self.math_scale() if is_math else self.channel_scale(channel),
            "timebase": self.timebase(),
            "trigger": self.trigger(),
        }
        return WaveformCapture(channel="MATH" if is_math else channel, time_s=time_s, voltage_v=voltage_v, meta=meta)

    def close(self) -> None:
        log.debug("CLOSE %s", self.resource)
        self.inst.close()

    def __enter__(self) -> "RigolDS1104":
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()
