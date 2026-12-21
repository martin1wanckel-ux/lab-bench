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
from dataclasses import dataclass, field
from typing import Any

import numpy as np
import pyvisa

log = logging.getLogger("lab.rigol")


@dataclass
class WaveformCapture:
    channel: int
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

    def autoscale(self) -> None:
        self._write(":AUTO")

    def channel_scale(self, channel: int) -> dict[str, float]:
        return {
            "voltage_v_per_div": float(self._query(f":CHAN{channel}:SCAL?")),
            "offset_v": float(self._query(f":CHAN{channel}:OFFS?")),
            "probe_ratio": float(self._query(f":CHAN{channel}:PROB?")),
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

    def get_waveform(self, channel: int = 1, mode: str = "NORM") -> WaveformCapture:
        """Capture one channel via the :WAV subsystem.

        mode="NORM" reads the on-screen points (fast, works while running).
        mode="RAW" reads the full acquisition memory -- call self.stop()
        first, since RAW is only available on a stopped acquisition.
        """
        self._write(f":WAV:SOUR CHAN{channel}")
        self._write(f":WAV:MODE {mode}")
        self._write(":WAV:FORM BYTE")

        preamble = self._query(":WAV:PRE?").split(",")
        x_increment, x_origin, x_reference = (float(preamble[i]) for i in (4, 5, 6))
        y_increment, y_origin, y_reference = (float(preamble[i]) for i in (7, 8, 9))

        log.debug("WRITE :WAV:DATA?")
        raw = self.inst.query_binary_values(":WAV:DATA?", datatype="B", container=np.array)
        log.debug("REPLY <%d bytes>", raw.size)

        voltage_v = (raw - y_reference - y_origin) * y_increment
        time_s = (np.arange(raw.size) - x_reference) * x_increment + x_origin

        meta = {
            "mode": mode,
            "scale": self.channel_scale(channel),
            "timebase": self.timebase(),
            "trigger": self.trigger(),
        }
        return WaveformCapture(channel=channel, time_s=time_s, voltage_v=voltage_v, meta=meta)

    def close(self) -> None:
        log.debug("CLOSE %s", self.resource)
        self.inst.close()

    def __enter__(self) -> "RigolDS1104":
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()
