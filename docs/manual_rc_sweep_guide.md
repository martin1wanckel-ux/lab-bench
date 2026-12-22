# Running an RC frequency sweep yourself, from the front panel

This is the same measurement `scripts/characterize_rc.py` automates, but
with every step explained so you can do it by hand on the Rigol DS1104Z
and the Joy-IT JDS6600, without a PC at all if you want. The goal isn't
just "press these buttons" but "understand what each setting does", so
you can adapt it to other circuits later.

## The circuit, and what you're measuring

```
JDS6600 CHx OUTPUT --- R (potentiometer) ---+--- C --- GND
                                             |
          Rigol probe A probes here (before R: the generator's own output)
          Rigol probe B probes here (across C: the filtered output)
```

At each frequency you apply, you want two numbers: how much smaller the
capacitor's voltage is than the generator's own output (**gain**, in dB),
and how much it lags in time (**phase**, in degrees). Plotted against
frequency, that's a Bode plot. The corner frequency `fc = 1/(2*pi*R*C)`
is where gain has dropped 3 dB below its flat low-frequency value.

## Oscilloscope concepts you need

### Vertical scale and offset (don't clip)

Each channel's **Scale** (Volts/div) times the 8 vertical divisions on a
DS1104Z gives the total on-screen voltage range for that channel, centered
on its **Offset**. Rule of thumb: set the scale so your expected peak
voltage occupies 3-4 divisions, leaving headroom.

**This bit matters more than it sounds**: the very first live run of this
sweep failed because CH1 was still set to 20 mV/div from an earlier,
unrelated measurement, while we were driving the circuit with a 2 Vpp
signal -- the channel clipped hard and every downstream number (gain,
phase) came out as garbage. **Every time you change the generator's
amplitude, re-check both channels' vertical scale before you trust what
you're measuring.**

Also check **Probe ratio** (channel menu -> Probe) matches the physical
x1/x10 switch on the probe itself. If they disagree, every voltage
reading is off by exactly that factor.

### Horizontal scale ("the measurement window")

The Horizontal **Scale** (seconds/div) is the one setting that applies to
*both* channels at once -- a two-channel scope has a single shared time
base, sampled by one ADC clock. That's also the direct answer to "are the
two channels' starting points simultaneous": **yes, always** -- both
channels record the exact same physical time window relative to the one
trigger event. There's no separate per-channel synchronization to set up;
it's inherent to how the instrument works.

Pick the horizontal scale so a handful of periods of your current test
frequency fit across the screen (12 horizontal divisions on this model):

```
seconds/div = (periods you want on screen) / frequency / 12
```

For example, to see 5 periods of a 300 Hz signal: `5 / 300 / 12 ≈ 1.39
ms/div`. Too few periods and you can't judge the waveform shape well; too
many and each individual cycle gets too compressed to read accurately.

### Trigger: mode, source, level

The trigger is what decides *when* the scope considers a sweep "started".
For this measurement you want **Edge** trigger mode:

- **Source**: whichever probe is on the generator's own output (your
  "before R" node). Triggering off the fixed, known-amplitude input is
  more reliable than triggering off the attenuated, phase-shifted output.
- **Slope**: rising (either works; rising is the convention used here).
- **Level**: a voltage the signal actually crosses. For a sine centered
  at 0 V, **0 V is the right choice** -- it's the steepest, most
  noise-immune crossing point. This is the second thing that broke a
  live run: the trigger level was left at 1.39 V from a previous session,
  which was outside the new signal's swing entirely, so the scope just
  never found a qualifying edge.

### Sweep/acquisition mode: Auto vs. Normal vs. Single

This is the setting that most changes *behavior*, not just display:

- **Auto**: if no qualifying trigger edge shows up within a short
  timeout, the scope forces a trigger anyway so the display never
  freezes blank. Convenient for quickly eyeballing a signal, but it will
  quietly paper over a wrong trigger level or source by triggering on
  essentially an undefined point -- not what you want for a measurement
  you're going to read numbers off of.
- **Normal**: only updates when a genuine qualifying edge is found; if
  your trigger settings don't match the real signal, the display visibly
  stops updating (a useful sanity check that something's wrong, rather
  than silent bad data).
- **Single** (the hardware button labeled *Single*): arms exactly one
  acquisition, waits for one genuine qualifying trigger edge (same rule
  as Normal), captures one complete record, then stops and holds that
  exact trace indefinitely. **This is the mode to actually take a
  measurement in** -- it's the only one that guarantees a complete,
  non-changing waveform that both channels share, which you can then
  read measurements off or export, without it changing underneath you.

Practically: set Source/Slope/Level once, then for every new frequency,
press **Single** and wait for the trigger indicator to show it's stopped
(the status readout in the top right of the screen reads "STOP") before
reading anything. At slow timebases (low frequencies), this can
genuinely take as long as the full on-screen time span to finish filling
the record -- don't read the trace the instant it says triggered if the
sweep is still visibly drawing.

## Step by step: one frequency point, fully by hand

1. On the JDS6600: select the output channel wired into the circuit, set
   **waveform = sine**, set the **frequency**, set the **amplitude**, and
   make sure that channel's **output is enabled** (there's usually an
   on/off indicator per channel). Leave it running continuously -- unlike
   the scope, the generator doesn't need to be "single-shot" anything.
2. On the scope: make sure both channels are **on** (CH1/CH2 buttons),
   **DC coupled**, and their **Scale**/**Offset**/**Probe ratio** are
   appropriate for the amplitude you just set (see above).
3. Set the **Horizontal Scale** for a handful of periods of this
   frequency (formula above).
4. Set **Trigger**: Edge, Source = the channel on the generator's own
   output, Level = 0 V (or wherever your signal actually crosses), Slope
   = rising.
5. Press **Single**. Wait for the status readout to show **STOP**, and
   if the timebase is slow, wait out that same span of wall-clock time
   again to be sure the record actually finished filling, not just that
   a trigger was found.
6. Read your two numbers off the frozen trace -- see below.
7. Change the generator's frequency and repeat from step 3 (the vertical
   scale usually only needs revisiting if the attenuation becomes severe
   enough that the output channel is using only a tiny sliver of the
   screen -- zoom that channel in as you go for better resolution).

## Reading gain and phase without a PC

Press the **Meas** (Measure) button, **Add Measurement**, and add:

- **Vpp** on the generator-side channel
- **Vpp** on the capacitor-side channel
- a phase/delay measurement between the two channels (labeled something
  like "RPh" or "Phase" depending on firmware -- it's in the dual-channel
  measurement category)

Write those three numbers down per frequency (a notebook or a spreadsheet
both work fine). Gain in dB is `20 * log10(Vpp_cap / Vpp_gen)`.

If you'd rather keep the raw waveform instead of just the summary
numbers, use **Storage -> Save -> CSV** to export the displayed trace
(both channels) straight to a USB drive, no PC connection needed at all.

## Using the repo's scripts yourself instead

Everything above is exactly what `scripts/characterize_rc.py` does per
frequency point in software, over USB, instead of by hand: it sets the
generator, sets the scope's timebase, arms `:SINGLE`, waits it out, reads
both channels, and fits a sine to get amplitude/phase -- see
`instruments/rigol_ds1104.py` (`single()`, `wait_for_single_trigger()`,
`set_trigger_level()`, `get_waveform()`) if you want to see the exact
commands behind each manual step above. You already have this tool and
don't need my help to run it:

```bash
python scripts/characterize_rc.py \
    --resource "USB0::6833::1230::DS1ZC272901526::0::INSTR" \
    --port /dev/ttyUSB0 \
    --in-channel 2 --out-channel 1 \
    --fmin 10 --fmax 5000 --points 30 \
    --amplitude 2.0 --r-ohm 1000 --c-farad 1e-6 \
    --slug my_sweep

python scripts/plot_bode.py data/<the-folder-it-printed> --r-ohm 1000 --c-farad 1e-6 --save
```

(`--in-channel`/`--out-channel` tell it which scope channel is which --
on this bench CH2 turned out to be the generator-side probe and CH1 the
capacitor-side one, the reverse of how the circuit was first described;
confirm which is which on yours before trusting the sign of the result --
see "Reading gain and phase" above as the direct manual cross-check.)
