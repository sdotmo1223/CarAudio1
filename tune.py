#!/usr/bin/env python3
"""
Generate a DSP tune from a measurement: measurement + target -> PEQ bands.

This is the "tuning brain". It does NOT measure anything - it takes a response
curve you already have (e.g. a REW text export), works out what correction is
needed to reach a target curve, and fits peaking filters to it within the
DSP's real limits.

    python3 tune.py measurement.txt --tilt -0.5 --bands 15 --max-boost 3

Add --idsp/--memory/--output to write the result straight into a loadable
`.idsp` preset (and automatically constrain EQ fitting to that channel's
active HPF/LPF crossover passband!).
"""

import argparse
import os
import sys
import numpy as np

import idsp
import peq


def read_measurement(path):
    """Return (freqs, spl_db) from a REW-style text export."""
    freqs, db = [], []
    with open(path, encoding='utf-8', errors='replace') as fh:
        for line in fh:
            line = line.strip()
            if not line or line.startswith(('*', '#', '//')):
                continue
            parts = line.replace(',', ' ').replace('\t', ' ').split()
            try:
                f = float(parts[0])
            except (ValueError, IndexError):
                continue
            if f <= 0:
                continue
            try:
                d = float(parts[1])
            except (ValueError, IndexError):
                continue
            freqs.append(f)
            db.append(d)
    if len(freqs) < 8:
        sys.exit(f'{path}: found only {len(freqs)} usable rows - is this a '
                 'REW "export measurement as text" file?')
    order = np.argsort(freqs)
    return np.array(freqs)[order], np.array(db)[order]


def detect_passband_limits(root, memory_arg, output_idx):
    """Extract active HPF and LPF cutoff frequencies from the .idsp preset."""
    mems = idsp.memories(root)
    targets = mems if memory_arg == 'all' else \
        [m for m in mems if m.get('index') == str(memory_arg)]
    if not targets:
        return 20.0, 20000.0
    ch_el = idsp.output(targets[0], output_idx)
    pb = idsp.read_passband(ch_el)
    f_lo = pb['hpf']['fc'] if pb['hpf']['enabled'] else 20.0
    f_hi = pb['lpf']['fc'] if pb['lpf']['enabled'] else 20000.0
    return max(20.0, f_lo), min(20000.0, f_hi)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('measurement', help='REW measurement text export')
    ap.add_argument('--bands', type=int, default=15,
                    help='max PEQ bands (default 15; DS18 supports up to 31)')
    ap.add_argument('--tilt', type=float, default=-0.5,
                    help='house-curve slope, dB per octave (default -0.5)')
    ap.add_argument('--tilt-anchor', type=float, default=1000.0,
                    help='frequency where the target sits at 0 dB (default 1000)')
    ap.add_argument('--sub-boost', type=float, default=0.0,
                    help='low-bass shelf boost in dB below --sub-corner (default 0.0)')
    ap.add_argument('--sub-corner', type=float, default=90.0,
                    help='corner frequency in Hz for --sub-boost shelf (default 90)')
    ap.add_argument('--level', type=float, default=None,
                    help='target level in dB at the anchor (default: auto, '
                         'aligned to the driver active passband)')
    ap.add_argument('--f-min', type=float, default=None,
                    help='override minimum fitting frequency in Hz (auto from .idsp HPF)')
    ap.add_argument('--f-max', type=float, default=None,
                    help='override maximum fitting frequency in Hz (auto from .idsp LPF)')
    ap.add_argument('--max-boost', type=float, default=3.0,
                    help='cap on upward gain in dB (default 3; use 0 for cuts only)')
    ap.add_argument('--max-cut', type=float, default=24.0,
                    help='cap on downward gain in dB (default 24)')
    ap.add_argument('--smooth', type=float, default=6.0,
                    help='smoothing, in windows per octave (default 6; 0 = none)')
    ap.add_argument('--grid', type=int, default=250,
                    help='points on the fitting grid (default 250; 0 = keep all)')
    ap.add_argument('--out', help='write the filter list here as text')
    # optional: go straight into a preset
    ap.add_argument('--idsp', help='base .idsp to write into')
    ap.add_argument('--memory', default=None,
                    help='memory slot (0-3) or "all" - required with --idsp')
    ap.add_argument('--output', type=int, help='output channel index for --idsp')
    args = ap.parse_args(argv)

    if args.idsp and args.memory is None:
        sys.exit('--idsp needs --memory <slot|"all"> - it will not guess which '
                 'slot to rewrite')

    root = None
    hpf_hz, lpf_hz = 40.0, 12000.0
    if args.idsp:
        if args.output is None:
            sys.exit('--idsp needs --output <channel index>')
        root = idsp.load(args.idsp)
        hpf_hz, lpf_hz = detect_passband_limits(root, args.memory, args.output)

    fit_lo = args.f_min if args.f_min is not None else hpf_hz
    fit_hi = args.f_max if args.f_max is not None else min(lpf_hz, 16000.0)

    f, spl = read_measurement(args.measurement)

    if args.smooth > 0:
        spl_fit = peq.smooth_log(f, spl, args.smooth)
    else:
        spl_fit = spl

    if args.grid and len(f) > args.grid:
        g = np.logspace(np.log10(max(f[0], 20.0)),
                        np.log10(min(f[-1], 20000.0)), args.grid)
        spl = np.interp(np.log10(g), np.log10(f), spl)
        spl_fit = np.interp(np.log10(g), np.log10(f), spl_fit)
        f = g

    # Align the target to the driver's actual active passband
    active_band = (f >= max(fit_lo, 40.0)) & (f <= min(fit_hi, 12000.0))
    if args.level is None:
        ref_band = (f >= max(fit_lo, 300.0)) & (f <= min(fit_hi, 3000.0))
        if not ref_band.any():
            ref_band = active_band
        med_spl = float(np.median(spl_fit[ref_band])) if ref_band.any() \
            else float(np.median(spl_fit))
        f_center = float(np.sqrt(max(fit_lo, 20.0) * min(fit_hi, 20000.0)))
        offset_at_center = float(peq.car_target_curve(
            [f_center], args.tilt_anchor, args.tilt,
            args.sub_boost, args.sub_corner, 0.0
        )[0])
        level = med_spl - offset_at_center
    else:
        level = args.level

    target = peq.car_target_curve(f, args.tilt_anchor, args.tilt,
                                  args.sub_boost, args.sub_corner, level)
    correction = target - spl_fit

    # Strictly weight the driver's active passband so we NEVER place EQ filters
    # below a tweeter's HPF or above a midbass/sub's LPF
    weights = np.ones_like(f)
    weights[f < fit_lo] = 0.0
    weights[f > fit_hi] = 0.0
    shoulder_lo = (f >= fit_lo * 0.85) & (f < fit_lo)
    shoulder_hi = (f > fit_hi) & (f <= fit_hi * 1.15)
    weights[shoulder_lo] = 0.15
    weights[shoulder_hi] = 0.15

    filters, info = peq.fit_peq(
        f, correction, n_filters=args.bands,
        weights=weights, max_boost_db=args.max_boost,
        max_cut_db=args.max_cut
    )
    filters = [
        (f0, g, q) for (f0, g, q) in filters
        if (fit_lo * 0.85) <= f0 <= (fit_hi * 1.15)
    ]

    eval_band = active_band if active_band.any() else ((f >= 100) & (f <= 10000))
    before = float(np.sqrt(np.mean(correction[eval_band] ** 2)))
    after = peq.bank_response(f, info['flat_params']) - correction
    rms_after = float(np.sqrt(np.mean(after[eval_band] ** 2)))

    print(f'{args.measurement}: {len(f)} points, smoothed {args.smooth}/oct')
    print(f'  passband: {fit_lo:g} Hz - {fit_hi:g} Hz')
    print(f'  target: {args.tilt:+.2f} dB/oct @ {args.tilt_anchor:g} Hz '
          f'(sub shelf: {args.sub_boost:+.1f} dB < {args.sub_corner:g} Hz)')
    print(f'  RMS error ({fit_lo:g}-{fit_hi:g} Hz): {before:.2f} dB -> {rms_after:.2f} dB')
    print(f'  bands: {len(filters)} used (max error after {np.max(np.abs(after[eval_band])):.2f} dB)')
    print()
    print('  Fc (Hz)      Gain (dB)   Q')
    for f0, g, q in filters:
        print(f'  {f0:9.1f}   {g:+8.2f}   {q:5.2f}')

    if args.out:
        with open(args.out, 'w', encoding='utf-8') as fh:
            fh.write('# Fc Hz\tGain dB\tQ\n')
            for f0, g, q in filters:
                fh.write(f'{f0:.1f}\t{g:.2f}\t{q:.2f}\n')
        print(f'\nfilter list -> {args.out}')

    if args.idsp:
        mems = idsp.memories(root)
        targets = mems if args.memory == 'all' else \
            [m for m in mems if m.get('index') == str(args.memory)]
        for m in targets:
            idsp.set_eq(idsp.output(m, args.output), filters, reset_unused_fc=True)
        stem, ext = os.path.splitext(args.idsp)
        out = stem + '-out' + (ext or '.idsp')
        if os.path.abspath(out) == os.path.abspath(args.idsp):
            sys.exit('refusing to overwrite the input preset - use --out or a '
                     'different --idsp path')
        idsp.save(root, out)
        print(f'preset -> {out} (channel {args.output}, memory {args.memory})')


if __name__ == '__main__':
    raise SystemExit(main())
