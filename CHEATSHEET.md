# Cheat sheet

## Connecting

**Rigol DS1104Z, over USB (pyvisa-py, no NI-VISA needed):**
```python
import pyvisa
rm = pyvisa.ResourceManager("@py")
rm.list_resources()   # find the exact resource string
# typically: USB0::6833::1230::<serial>::0::INSTR
# (6833 = 0x1AB1 Rigol, 1230 = 0x04CE DS1000Z family)
```

Confirmed on this bench (`lsusb -v -d 1ab1:04ce`): iProduct "DS1000Z Series",
serial `DS1ZC272901526` → resource string:
```
USB0::6833::1230::DS1ZC272901526::0::INSTR
```

**Rigol DS1104Z, over LAN (simplest on Linux — skips USB permissions entirely):**
```
TCPIP0::192.168.1.50::INSTR
```
Find the IP under the scope's `Utility > IO Setting` menu.

**JDS6600, over USB-serial:**
```bash
lsusb                  # identify vendor:product
dmesg | tail           # see which /dev/ttyUSBx or /dev/ttyACMx it became
```
Then `JDS6600Driver("/dev/ttyUSB0", baudrate=115200)` — **verify the baud
rate against your actual unit/firmware**; this wasn't independently
confirmed for every JDS6600 revision during research.

Confirmed on this bench: it enumerates as a CH340 USB-serial chip
(`1a86:7523`) at `/dev/ttyUSB0`, owned by the `uucp` group (not
`dialout` on this system) until the udev rule below is installed.

## udev rules (avoid running as root)

```bash
sudo cp udev/99-rigol-usbtmc.rules udev/99-jds6600-serial.rules /etc/udev/rules.d/
sudo udevadm control --reload-rules && sudo udevadm trigger
sudo usermod -aG dialout $USER   # for the serial generator; log out/in after
```
Fill in the real `idVendor`/`idProduct` for your JDS6600 unit in the rule
file first (`lsusb` after plugging it in).

**Gotcha:** use `MODE:=` (not `MODE=`) in udev rules — a later matching
rule can otherwise silently override a plain assignment.

**Gotcha:** `ModemManager` may probe a newly-plugged serial device; the
JDS6600 rule sets `ID_MM_DEVICE_IGNORE=1` to stop that.

## Common Rigol DS1000Z SCPI commands

| Command | Meaning |
|---|---|
| `*IDN?` | identify the instrument |
| `:RUN` / `:STOP` | start/stop acquisition |
| `:AUTO` | autoscale |
| `:WAV:SOUR CHAN<n>` | select channel for waveform transfer |
| `:WAV:MODE NORM\|RAW` | on-screen points vs full acquisition memory (needs `:STOP` first) |
| `:WAV:FORM BYTE` | transfer format |
| `:WAV:PRE?` | preamble: scaling factors for the waveform transfer |
| `:WAV:DATA?` | the waveform itself, as an IEEE-488.2 binary block |
| `:CHAN<n>:SCAL?` / `:OFFS?` / `:PROB?` | vertical scale/offset/probe ratio |
| `:TIM:SCAL?` / `:OFFS?` | horizontal scale/offset |
| `:TRIG:MODE?` / `:TRIG:EDGE:SOUR?` / `:TRIG:EDGE:SLOP?` | trigger settings |
| `:SYST:ERR?` | read the instrument's error queue when something looks wrong |

**Known quirk:** the byte→volts conversion formula in some vendor docs
doesn't exactly match observed DS1054Z/DS1104Z data across firmware
versions (flagged by the RigolWFM project). If your captured amplitude
looks off, cross-check against a known signal (e.g. the generator's own
calibration output) before trusting it blindly.

## JDS6600 driver quirks

- Not SCPI; wraps the third-party `jds6600` PyPI package.
- That package may expose different method names across versions — the
  wrapper in `instruments/jds6600.py` raises a clear `AttributeError`
  listing what's actually available if a call fails, rather than failing
  silently.
- Not every front-panel feature is confirmed remotely controllable.

## Troubleshooting

- **Permission denied on `/dev/usbtmc0` or `/dev/ttyUSB0`** → udev rule
  not installed/reloaded, or you're not in the right group yet (log out
  and back in after `usermod -aG dialout`).
- **Scope hangs on `:WAV:DATA?` with RAW mode** → make sure you called
  `.stop()` first; RAW mode needs a stopped acquisition. Also raise
  `timeout_ms` for large memory depths.
- **Nothing shows up in `rm.list_resources()`** → try the LAN resource
  string instead of fighting USB permissions.
- **Serial port vanishes / gets grabbed right after plugging in JDS6600** →
  likely ModemManager; the provided udev rule should stop this, or
  `sudo systemctl mask ModemManager` as a blunter fix.
- Always check `logs/lab.log` first — every SCPI/serial command and reply
  this repo ever sent is in there with a timestamp.

## Daily workflow

```bash
source .venv/bin/activate
python scripts/capture_scope.py --resource <...> --channel 1 --slug <name>
python scripts/plot_capture.py data/<run-folder> --save
```

Every run is self-contained under `data/<timestamp>_<slug>/` — nothing to
remember, nothing to lose track of.
