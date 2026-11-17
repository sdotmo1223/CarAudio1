#!/usr/bin/env python3
"""
2017 Lincoln Continental - DS18 DSP8.6iA system setup.

Writes two things into a preset:

1. TRUE STEREO ROUTING (<source>). Each of the four tweeters gets exactly one
   input; the driver *pairs* (ch5/ch6 3.5", ch7 8", ch8 6.5") are summed L+R,
   because each pair shares one DSP output and one amp channel.

       out0  ch1 front-left tweeter    Left
       out1  ch2 front-right tweeter   Right
       out2  ch3 rear-left tweeter     Left
       out3  ch4 rear-right tweeter    Right
       out4  ch5 front 3.5" pair       L + R
       out5  ch6 rear 3.5" pair        L + R
       out6  ch7 front 8" pair         L + R
       out7  ch8 rear 6.5" pair        L + R

   The rear left/right assignment comes from the owner's own REW measurement
   folders - `rear dr tweet ch3` and `rear pass tweet ch4` - so ch3 is the
   driver's side (left in this car) and ch4 the passenger's side.

2. LINKWITZ-RILEY 24 dB/oct CROSSOVERS (<passBand>) taken from the in-car
   measurements in `measurements/7pack` plus the rated bands in `SYSTEM.md`,
   not from generic 3-way round numbers:

       out0..3  tweeters   HP 2500            rated from 1.5 k, flat from ~1.25 k
       out4..5  3.5" mids  HP 250   LP 2500   measured -3 dB at ~200-250 / ~2150
       out6     front 8"   HP 80    LP 1200   measured -3 dB at 80, beams > ~1.7 k
       out7     rear 6.5"  HP 100   LP 1200   measured -3 dB at 100, beams > ~2.1 k

   An earlier draft of this tool low-passed both woofers at 250 Hz. The
   measurements reject that - see `SYSTEM.md`, "Why the woofers are not
   low-passed at 250 Hz".

Usage:
    python3 lincoln_setup.py 2027-base.idsp -o lincoln.idsp --memory 1
"""

import argparse
import os
import sys

import idsp

# Slope index 3 = 24 dB/oct; filterType 1 = Linkwitz-Riley (see SYSTEM.md).
SLOPE = 3
FILTER_TYPE = 1

SLOPE_DB = {0: '6', 1: '12', 2: '18', 3: '24', 4: '36', 5: '48'}
FILTER_NAME = {0: 'BW', 1: 'LR', 2: 'BS'}

CHANNELS = {
    0: {'role': 'ch1 front-left tweeter', 'in_l': True, 'in_r': False,
        'kind': 'tweeter'},
    1: {'role': 'ch2 front-right tweeter', 'in_l': False, 'in_r': True,
        'kind': 'tweeter'},
    2: {'role': 'ch3 rear-left tweeter', 'in_l': True, 'in_r': False,
        'kind': 'tweeter'},
    3: {'role': 'ch4 rear-right tweeter', 'in_l': False, 'in_r': True,
        'kind': 'tweeter'},
    4: {'role': 'ch5 front 3.5" pair', 'in_l': True, 'in_r': True,
        'kind': 'mid'},
    5: {'role': 'ch6 rear 3.5" pair', 'in_l': True, 'in_r': True,
        'kind': 'mid'},
    6: {'role': 'ch7 front 8" pair', 'in_l': True, 'in_r': True,
        'kind': 'front_woofer'},
    7: {'role': 'ch8 rear 6.5" pair', 'in_l': True, 'in_r': True,
        'kind': 'rear_woofer'},
}

DEFAULT_XO = {
    'tweeter_hpf': 2500.0,
    'mid_hpf': 250.0,
    'mid_lpf': 2500.0,
    'front_woofer_hpf': 80.0,
    'rear_woofer_hpf': 100.0,
    'woofer_lpf': 1200.0,
}


# ------------------------------------------------------------------- mutators

def apply_lincoln_routing(root):
    """One input per tweeter, L+R summed for each driver pair."""
    for src in idsp.sources(root):
        for out_idx, cfg in CHANNELS.items():
            # gains left as stored: routing must not flatten an input trim
            idsp.set_source_route(src, out_idx, cfg['in_l'], cfg['in_r'])


def _passband_for(kind, xo):
    """(high-pass Hz, low-pass Hz or None) for one driver kind."""
    if kind == 'tweeter':
        return xo['tweeter_hpf'], None
    if kind == 'mid':
        return xo['mid_hpf'], xo['mid_lpf']
    if kind == 'front_woofer':
        return xo['front_woofer_hpf'], xo['woofer_lpf']
    if kind == 'rear_woofer':
        return xo['rear_woofer_hpf'], xo['woofer_lpf']
    raise ValueError(kind)


def apply_lincoln_crossovers(root, index_list, xo):
    """Apply the measured crossovers to outputs 0-7 of the given memories."""
    mems = {int(m.get('index')): m for m in idsp.memories(root)}
    missing = [i for i in index_list if i not in mems]
    if missing:
        raise KeyError(f'memory slot(s) {missing} not in this preset')

    for idx in index_list:
        m = mems[idx]
        for out_idx, cfg in CHANNELS.items():
            hp, lp = _passband_for(cfg['kind'], xo)
            idsp.set_passband(
                idsp.output(m, out_idx),
                hpf_fc=hp, hpf_enable=True, hpf_slope=SLOPE, hpf_type=FILTER_TYPE,
                lpf_fc=lp if lp is not None else 20000.0,
                lpf_enable=lp is not None,
                lpf_slope=SLOPE, lpf_type=FILTER_TYPE,
            )


# ------------------------------------------------------------------- reporting

def _shape(pb):
    if not pb['enabled']:
        return 'off'
    return (f"{SLOPE_DB.get(pb['slope_idx'], '?')}dB "
            f"{FILTER_NAME.get(pb['filter_type'], '?')}")


def print_system_summary(root, index_list, xo):
    """Routing, crossovers, gains and delays for every memory that was written."""
    srcs = idsp.sources(root)
    routes = [idsp.read_source_mix(s) for s in srcs]

    # All six <source> blocks must agree on the 8x2 grid below, or the stereo
    # image would depend on which input is selected. They legitimately differ
    # further out (other outputs, other inputs), so compare only what we write.
    grid = [(o, i) for o in range(8) for i in range(2)]

    def _enable_sig(routes_of_one_source):
        return tuple(routes_of_one_source.get(k, {}).get('enable', False)
                     for k in grid)

    agree = len({_enable_sig(r) for r in routes}) <= 1 if routes else True

    for idx in index_list:
        mem = next(m for m in idsp.memories(root) if int(m.get('index')) == idx)
        print(f'=== 2017 Lincoln Continental - memory {idx} ===')
        print(f'{"Ch":<3} {"Role":<24} {"Input":<8} {"HP":<10} {"Shape":<8} '
              f'{"LP":<10} {"Shape":<8} {"Gain":>7} {"Delay":>8} {"EQ":>4}')
        print('-' * 104)
        for out_idx, cfg in CHANNELS.items():
            info = idsp.read_channel_info(idsp.output(mem, out_idx))
            in_l = routes[0].get((out_idx, 0), {}).get('enable', False) if routes else False
            in_r = routes[0].get((out_idx, 1), {}).get('enable', False) if routes else False
            in_str = ('L+R' if (in_l and in_r) else
                      'Left' if in_l else 'Right' if in_r else 'MUTED')
            hp = f"{info['hpf']['fc']:g}Hz" if info['hpf']['enabled'] else 'off'
            lp = f"{info['lpf']['fc']:g}Hz" if info['lpf']['enabled'] else 'off'
            print(f'{out_idx:<3} {cfg["role"]:<24} {in_str:<8} {hp:<10} '
                  f'{_shape(info["hpf"]):<8} {lp:<10} {_shape(info["lpf"]):<8} '
                  f'{info["gain_db"]:+6.1f}dB {info["delay_ms"]:7.2f}ms '
                  f'{len(info["active_eq"]):3d}/31')
        print()

    print(f'inputs: {len(srcs)} <source> block(s), '
          f'{"identical" if agree else "DIFFERENT - routing is input-dependent"}')
    if xo['mid_hpf'] < xo['woofer_lpf']:
        print(f'note: mids high-pass at {xo["mid_hpf"]:g} Hz and woofers low-pass '
              f'at {xo["woofer_lpf"]:g} Hz deliberately share '
              f'{xo["mid_hpf"]:g}-{xo["woofer_lpf"]:g} Hz - the 3.5" cannot carry '
              'that band alone (SYSTEM.md, "Level imbalance").')


# ------------------------------------------------------------------------ main

def main(argv=None):
    ap = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('idsp_in', help='input .idsp preset')
    ap.add_argument('-o', '--out',
                    help='output .idsp preset (default: <in>-lincoln.idsp)')
    ap.add_argument('--memory', required=True,
                    help='memory slot (0-3) or "all" - required, this tool will '
                         'not pick a slot for you')
    ap.add_argument('--tweeter-hpf', type=float, default=DEFAULT_XO['tweeter_hpf'])
    ap.add_argument('--mid-hpf', type=float, default=DEFAULT_XO['mid_hpf'])
    ap.add_argument('--mid-lpf', type=float, default=DEFAULT_XO['mid_lpf'])
    ap.add_argument('--front-woofer-hpf', type=float,
                    default=DEFAULT_XO['front_woofer_hpf'],
                    help='default 80 Hz: measured, and 10 Hz below the 90 Hz HP '
                         'that was active during the Oct 9 sweep')
    ap.add_argument('--rear-woofer-hpf', type=float,
                    default=DEFAULT_XO['rear_woofer_hpf'],
                    help='default 100 Hz: the HP that was active during the sweep')
    ap.add_argument('--woofer-lpf', type=float, default=DEFAULT_XO['woofer_lpf'],
                    help='default 1200 Hz; the 8" beams above ~1.7 kHz')
    ap.add_argument('--no-routing-fix', action='store_true')
    ap.add_argument('--no-xover-fix', action='store_true')
    args = ap.parse_args(argv)

    root = idsp.load(args.idsp_in)
    all_idx = [int(m.get('index')) for m in idsp.memories(root)]
    if args.memory == 'all':
        index_list = all_idx
    else:
        try:
            want = int(args.memory)
        except ValueError:
            sys.exit(f'--memory takes 0-{max(all_idx)} or "all", got {args.memory!r}')
        if want not in all_idx:
            sys.exit(f'memory {want} not in this preset (has {all_idx})')
        index_list = [want]

    xo = {
        'tweeter_hpf': args.tweeter_hpf,
        'mid_hpf': args.mid_hpf,
        'mid_lpf': args.mid_lpf,
        'front_woofer_hpf': args.front_woofer_hpf,
        'rear_woofer_hpf': args.rear_woofer_hpf,
        'woofer_lpf': args.woofer_lpf,
    }

    if not args.no_routing_fix:
        apply_lincoln_routing(root)
    if not args.no_xover_fix:
        apply_lincoln_crossovers(root, index_list, xo)

    if args.out:
        out_path = args.out
    else:
        stem, ext = os.path.splitext(args.idsp_in)
        out_path = stem + '-lincoln' + (ext or '.idsp')
    if os.path.abspath(out_path) == os.path.abspath(args.idsp_in):
        sys.exit('refusing to overwrite the input preset - pass -o somewhere else')

    idsp.save(root, out_path)
    print_system_summary(root, index_list, xo)
    print(f'wrote memories {index_list} -> {out_path}')


if __name__ == '__main__':
    raise SystemExit(main())
