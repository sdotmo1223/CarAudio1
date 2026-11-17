# System reference — 2017 Lincoln Continental

Everything in this file is either **measured in this car** or **quoted from a
manufacturer spec sheet**, and each row says which. It exists so that a
crossover or a level can be argued from the car's own data instead of from a
generic three-way recipe.

- Measurements on file: **2026-10-09**, seven solo sweeps, one per driver.
- Preset these were taken through: `2027-base.idsp` (crossovers and gains
  already active — see §4).
- Rated bands: manufacturer product pages, collected 2026-10-20.

> **Caveat that matters most:** the sweeps are the response of *driver **plus**
> whatever crossover and EQ were live in the DSP at the time*. They are not bare
> driver curves. Below each driver's high-pass the curve shows the crossover,
> not the driver. §4 lists exactly what was in the DSP.

---

## 1. Signal chain

| stage | what |
|---|---|
| source | factory head unit |
| DSP + amp | DS18 **DSP8.6iA** — 8 DSP channels, 6 amplified (ch 1–4: 80 W @ 4 Ω only; ch 5–6: 130 W @ 2 Ω) |
| 2nd amp | Deaf Bonce **ATOM-400.4 PRO** — 4 × 200 W @ 4 Ω, 1 Ω stable, 80 dB SNR |
| pre-outs | 2 × 2 V RMS, feeding the ATOM (dsp out 6 and 7) |
| sub | Rockford Fosgate **Power T2 12"**, own amp (Kicker **CXA1800.1**), fed **directly from the head unit** |

The sub is **outside the DSP**: no DSP delay, no DSP level, no DSP crossover.
Its level lives on the Kicker's gain and the head unit's sub trim, and the
Kicker's own low-pass is 12 dB/oct (50–200 Hz) with a fixed 25 Hz subsonic.

**Only the four tweeters are stereo.** Every pair below 2.5 kHz shares one DSP
output and one amp channel, so it is summed to mono by the hardware.

---

## 2. Drivers, by DSP output

| out | ch | driver | size | rated band | sensitivity | power | amps |
|---|---|---|---|---|---|---|---|
| 0 | ch1 | BZRK Audio RS-T150 | 1" dome | 1.5 k – 25 k | 93 dB | 150 W max | DSP ch 1 |
| 1 | ch2 | BZRK Audio RS-T150 | 1" dome | 1.5 k – 25 k | 93 dB | 150 W max | DSP ch 2 |
| 2 | ch3 | BZRK Audio RS-T150 | 1" dome | 1.5 k – 25 k | 93 dB | 150 W max | DSP ch 3 |
| 3 | ch4 | BZRK Audio RS-T150 | 1" dome | 1.5 k – 25 k | 93 dB | 150 W max | DSP ch 4 |
| 4 | ch5 | NVX XQS3v2 carbon/neo | 3.5" | 200 – 18 k (Fs 150) | **85 dB** | **50 W RMS** | DSP ch 5, pair @ 2 Ω |
| 5 | ch6 | NVX XQS3v2 carbon/neo | 3.5" | 200 – 18 k (Fs 150) | **85 dB** | **50 W RMS** | DSP ch 6, pair @ 2 Ω |
| 6 | ch7 | Deaf Bonce Apocalypse AP-M81SE | 8" | 110 – 10 k | 95.1 dB | 170 W RMS | ATOM 1+2 |
| 7 | ch8 | Orion XTR XTX654 | 6.5" | 140 – 12 k | 97 dB | 350 W RMS (pair) | ATOM 3+4 |
| — | — | Rockford Fosgate T2 12" | 12" | 20 – 250 (Fs 38.7) | 83.5 dB | 1200 W RMS | Kicker CXA1800.1 |

Left/right of the rear tweeters: **out2/ch3 is the driver's side (left)**,
out3/ch4 the passenger's side. That comes from the owner's own REW naming
(`rear dr tweet ch3`, `rear pass tweet ch4`) and agrees with the chain table.

Beaming (diameter ≈ wavelength, c = 343 m/s): 8" ≈ 1.7 kHz, 6.5" ≈ 2.1 kHz,
3.5" ≈ 3.9 kHz, 1" ≈ 13 kHz. In a car everything is heard off-axis, so the top
of each cone's *rated* band is not a crossover number.

---

## 3. Measurements on file

`measurements/7pack/` — REW sweeps, **Oct 9 2026**, 12:03–12:08 PM, 96 ppo,
20 Hz – 23.6 kHz, exported to CSV via `mdat2csv.py`.

| file | channel | driver |
|---|---|---|
| `csv_pass front tweet ch2/measurement_1_Oct_9_2026_12_03_21_PM.csv` | ch2 | passenger front tweeter |
| `csv_rear dr tweet ch3/measurement_1_Oct_9_2026_12_04_27_PM.csv` | ch3 | rear driver-side tweeter |
| `csv_rear pass tweet ch4/measurement_1_Oct_9_2026_12_05_04_PM.csv` | ch4 | rear passenger-side tweeter |
| `csv_front 3.5 ch5/measurement_1_Oct_9_2026_12_06_40_PM.csv` | ch5 | front 3.5" pair |
| `csv_rear 3.5 ch 6/measurement_1_Oct_9_2026_12_07_19_PM.csv` | ch6 | rear 3.5" pair |
| `csv_front 8 ch 7/measurement_1_Oct_9_2026_12_08_21_PM.csv` | ch7 | front 8" pair |
| `csv_rear 6.5 ch 8/measurement_1_Oct_9_2026_12_08_52_PM.csv` | ch8 | rear 6.5" pair |

**Never measured: ch1** (front driver's-side tweeter), and **the sub**. There is
also one older file, `measurements/Sep 9.mdat` (Sep 9 2025) — a single summed
RTA, 68–70 dB from 63 Hz to 8 kHz, useful only as a before-picture.

The raw `.mdat` files for all seven are in the same folders.

---

## 4. What the DSP was doing during the sweep

The CSV headers do not record which memory was active, so here are both
candidate slots from `2027-base.idsp`:

| out | memory 0 gain / crossover | memory 1 gain / crossover |
|---|---|---|
| 0 | −3.0 / HP 2500 | −0.6 / HP 2500 |
| 1 | −3.0 / HP 2500 | −3.0 / HP 2500 |
| 2 | −3.0 / HP 2500 | −3.0 / HP 2500 |
| 3 | −3.0 / HP 2500 | 0.0 / HP 2500 |
| 4 | 0.0 / HP 250 LP 2500 | 0.0 / **HP 100** LP 2500 |
| 5 | 0.0 / **HP 200 LP 4200** | 0.0 / **HP 100 LP 4200** |
| 6 | **−10.8 / HP 90** LP 2500 | **−11.4 / HP 100 LP 8000** |
| 7 | **−14.0 / HP 100** LP 2500 | **−5.1 / HP 100 LP 5000** |

So: everything below ~90–100 Hz in the ch7/ch8 curves is the crossover, and the
3.5" curves are gated at 100–250 Hz on the bottom. **The data cannot justify a
high-pass below ~90 Hz**, and it cannot see an 8" excursion limit at all.

---

## 5. Measured response (dB, uncalibrated, same session and mic gain)

Octave-band averages. Comparable **between channels** because all seven were run
at the same level — but not calibrated SPL, and not corrected for where the mic
sat for each sweep.

| Hz | ch2 tweet | ch3 tweet | ch4 tweet | ch5 3.5" | ch6 3.5" | ch7 8" | ch8 6.5" |
|---:|---:|---:|---:|---:|---:|---:|---:|
| 25 | 26.8 | 23.8 | 24.4 | 24.3 | 23.6 | 25.5 | 23.8 |
| 31.5 | 28.5 | 29.3 | 27.5 | 28.4 | 28.1 | 32.7 | 27.0 |
| 40 | 24.7 | 28.0 | 26.6 | 27.6 | 29.6 | 41.4 | 36.0 |
| 50 | 26.5 | 31.7 | 27.9 | 27.4 | 28.3 | 53.2 | 38.1 |
| 63 | 19.6 | 24.4 | 22.3 | 20.5 | 22.7 | 60.4 | 44.0 |
| 80 | 18.7 | 20.9 | 20.6 | 21.8 | 23.2 | 60.0 | 54.9 |
| 100 | 19.4 | 22.2 | 20.6 | 23.5 | 24.2 | 61.0 | 59.9 |
| 125 | 16.8 | 18.1 | 19.1 | 21.8 | 24.5 | 62.1 | 62.4 |
| 160 | 14.1 | 15.4 | 15.2 | 26.9 | 33.3 | 57.2 | 57.0 |
| 200 | 12.8 | 14.0 | 13.5 | 36.1 | 31.9 | 54.0 | 57.5 |
| 250 | 11.3 | 12.7 | 12.4 | 32.3 | 32.2 | 53.4 | 54.7 |
| 315 | 10.4 | 11.1 | 10.9 | **24.7** | 29.5 | 49.8 | **43.2** |
| 400 | 10.9 | 10.5 | 11.6 | 38.7 | 37.7 | 57.8 | 52.2 |
| 500 | 12.6 | 14.2 | 10.9 | 36.3 | 32.9 | 51.9 | 44.9 |
| 630 | 22.6 | 13.8 | 13.7 | 42.7 | 38.2 | 60.2 | 48.6 |
| 800 | 20.0 | 16.8 | 17.5 | **26.3** | 29.5 | 53.0 | **38.4** |
| 1000 | 24.4 | 21.9 | 25.9 | 39.7 | 31.5 | 55.3 | 42.2 |
| 1250 | **44.9** | **41.5** | 35.0 | 35.9 | 35.0 | 59.0 | 44.8 |
| 1600 | 42.9 | 46.0 | **45.7** | 40.7 | 36.4 | 47.8 | 53.1 |
| 2000 | 34.4 | 42.7 | 40.9 | 37.7 | 36.5 | 47.9 | 42.2 |
| 2500 | 32.9 | 35.8 | 37.7 | **20.8** | 30.2 | 43.5 | 37.6 |
| 3150 | 37.6 | 41.0 | 34.6 | 24.2 | 28.6 | 47.3 | 38.7 |
| 4000 | 41.4 | 39.1 | 38.2 | 21.6 | **18.3** | 50.5 | 40.5 |
| 5000 | 42.0 | 39.3 | 38.7 | 23.6 | 22.5 | 54.0 | 43.3 |
| 6300 | 38.8 | 37.4 | 34.9 | 23.9 | 24.9 | 50.2 | 42.0 |
| 8000 | 39.2 | 35.5 | 37.8 | 22.6 | 24.3 | 52.2 | 42.9 |
| 10000 | 38.4 | 33.3 | 35.0 | 28.8 | 28.3 | 48.4 | 41.7 |
| 12500 | 47.9 | 47.8 | 42.4 | 21.2 | 23.7 | 52.7 | 45.2 |
| 16000 | 43.1 | 37.8 | 39.7 | 20.8 | 21.2 | 48.9 | 41.9 |

### What the shapes say

- **Tweeters (ch2/3/4):** all three behave the same. Peak +18 dB above their own
  low end at **1250–1400 Hz**, essentially flat 1.6 k – 20 k. This is the classic
  dome resonance peak; it is what EQ is for, not what the crossover is for.
- **3.5" (ch5/ch6):** useful 200–2150 Hz, with a hard null at 315 Hz and another
  at 800 Hz (ch5) — door/panel comb filtering, not driver response. Above
  2.5 kHz they fall away quickly (2500 Hz is −28 dB from their 630 Hz level).
- **8" (ch7):** the loudest thing in the car, peak 63.1 dB at 121 Hz, still
  −3 dB at 80 Hz, drops steeply below 50 Hz. Flat to ~1250 Hz then falls
  −11 dB by 1600 Hz — which is exactly its beaming point.
- **6.5" (ch8):** peak 65.2 dB at 112 Hz, strong 80–250, then a −22 dB null at
  315 Hz and −27 dB at 800 Hz. Its usable band really is 80–250 Hz in this car.

---

## 6. Passband used by `lincoln_setup.py`

| out | driver | HP | LP | why |
|---|---|---|---|---|
| 0–3 | tweeters | **2500** | off | rated from 1.5 k; flat from ~1.25 k; 2.5 k is both safe and where the mids stop |
| 4–5 | 3.5" | **250** | **2500** | measured −3 dB at ~200–250 and ~2150; rated 200–18 k |
| 6 | front 8" | **80** | **1200** | measured −3 dB at 80 (the sweep ran through a 90 Hz HP); beams above ~1.7 k, so stop below it |
| 7 | rear 6.5" | **100** | **1200** | measured usable 80–250; the 315 Hz null is below the crossover; beams above ~2.1 k |

All Linkwitz-Riley, 24 dB/oct (`Slope` 3, `filterType` 1), matching every other
crossover already in the preset.

### Why the woofers are not low-passed at 250 Hz

That was the first draft's idea: a textbook 3-way, woofers 70/80 – 250, mids
250 – 2500. The measurements say no:

- At 250 Hz the 8" is at 53.4 dB and the 6.5" at 54.7 dB. At the same points the
  3.5" are at 32.3 and 32.2 dB. A 250 Hz low-pass hands **250–2500 Hz to a
  driver measuring 20 dB quieter** than the one it just switched off.
- The 3.5" is the weakest driver in the car and the one that sets the system
  ceiling: 85 dB and 50 W RMS gives 102 dB max, against 118 dB for the 8" and
  120 dB for the 6.5". Nothing in EQ recovers 20 dB from a driver already at
  its own limit.
- The 8" is −3 dB at 80 Hz and still flat at 1250 Hz. Asking it to stop at
  250 Hz throws away the only clean midbass in the system.

So the two pro drivers keep 250–1200 Hz and the 3.5" shares it. That overlap is
deliberate: it is the band the 3.5" cannot carry on its own, and it is the
hardware's own architecture (one mono output per pair, 200 W behind the 8"/6.5"
and 130 W behind the 3.5"). The change from the preset's original 2500 Hz
woofer low-pass still removes the 8" from 1200–2500, where it was beaming.

### Rated band vs usable band

The 8" is rated from 110 Hz and the 6.5" from 140 Hz; the chosen high-passes are
80 and 100. Those ratings are excursion/thermal margins for full-power use, and
the measurement already proves both drivers handle these corners at sweep level
(the sweeps ran through 90 and 100 Hz high-passes and came back −3 and −5 dB).
At sustained high volume, raising them to 110 / 140 is the conservative move:
`--front-woofer-hpf 110 --rear-woofer-hpf 140`.

---

## 7. Level imbalance (the thing EQ cannot fix)

Same session, same level, gains as stored in memory 1:

| driver | measured level at its own band centre | channel gain | net |
|---|---|---|---|
| ch7 8" | 53.4 dB @ 250 Hz | −11.4 | 64.8 |
| ch8 6.5" | 62.4 dB @ 125 Hz | −5.1 | 67.5 |
| ch5 3.5" | 42.7 dB @ 630 Hz | 0.0 | 42.7 |
| ch6 3.5" | 38.2 dB @ 630 Hz | 0.0 | 38.2 |
| ch2 tweeter | 42.9 dB @ 1600 Hz | −3.0 | 45.9 |
| ch3 tweeter | 46.0 dB @ 1600 Hz | −3.0 | 49.0 |
| ch4 tweeter | 45.7 dB @ 1600 Hz | 0.0 | 45.7 |

The woofers are ~20 dB hotter than the mids **after** their existing trims. Some
of that is genuinely sensitivity (95.1 / 97 dB drivers against an 85 dB one) and
some is likely mic position, since each sweep was a different seat. Either way,
it is **level**, not EQ, and it is why the midrange sounds shut in when the bass
is up.

---

## 8. Open questions for review

1. **Which memory was live on Oct 9?** The CSVs don't say. It changes how much of
   the woofer low end was crossover rather than driver.
2. **Was the mic in the same place for all seven sweeps?** If not, §7's absolute
   levels are not comparable and only the shapes are trustworthy.
3. **ch1 was never measured.** The front-left tweeter is assumed identical to
   ch2/ch3/ch4.
4. **The sub has never been measured** and it is outside the DSP, so the
   8"/6.5" high-pass corners cannot be checked against its actual low-pass.
5. **The 315 Hz / 800 Hz nulls in the 3.5" and 6.5"** are acoustic, not
   electrical. If they are panel resonances, EQ misses them and damping is the
   fix.
6. **Rated vs usable at volume:** 80/100 Hz high-passes are proven at sweep
   level only; 110/140 Hz is the datasheet-safe setting for sustained loud
   playback.

### What would settle each one

- Re-sweep ch7 and ch8 with **HP 20 Hz, LP 20 k, EQ flat** → the only way to see
  the drivers' real low end and excursion behaviour.
- One sub sweep with the mains muted (Kicker on, its LP knob recorded).
- One ch1 sweep, mic unmoved, same level as the other six.
