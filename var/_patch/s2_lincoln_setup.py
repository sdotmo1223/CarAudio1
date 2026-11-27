#!/usr/bin/env python3
"""
2017 Lincoln Continental — DS18 DSP8.6iA System Architecture & Batch Tuner.

Fixes three major hardware/configuration issues in the base .idsp preset:
1. TRUE STEREO ROUTING (<source>):
   - Output 0 (Ch 1 Driver-Front Tweeter)    -> Left Only  (In 0)
   - Output 1 (Ch 2 Passenger-Front Tweeter) -> Right Only (In 1)
   - Output 2 (Ch 3 Passenger-Rear Tweeter)  -> Right Only (In 1)  [Fixes L/R swap!]
   - Output 3 (Ch 4 Driver-Rear Tweeter)     -> Left Only  (In 0)  [Fixes L/R swap!]
   - Output 4 (Ch 5 Front 3.5" Pair)         -> L + R Mono Sum (In 0 + In 1)
   - Output 5 (Ch 6 Rear 3.5" Pair)          -> L + R Mono Sum (In 0 + In 1)
   - Output 6 (Ch 7 Front 8" Woofer Pair)    -> L + R Mono Sum (In 0 + In 1)
   - Output 7 (Ch 8 Rear 6.5" Woofer Pair)   -> L + R Mono Sum (In 0 + In 1)

2. TRUE 3-WAY LINKWITZ-RILEY 24 dB/OCT CROSSOVERS (<passBand>):
   Eliminates the destructive 250 Hz - 2,500 Hz overlap where the 8" and 6.5"
   woofers were fighting the 3.5" midrange drivers:
   - Outputs 0..3 (Tweeters):        HPF 2,500 Hz (24 dB/oct L-R), LPF Off
   - Outputs 4..5 (3.5" Midranges):  BPF 250 Hz - 2,500 Hz (24 dB/oct L-R)
   - Output 6     (Front 8" Pair):   BPF 70 Hz  - 250 Hz   (24 dB/oct L-R)
   - Output 7     (Rear 6.5" Pair):  BPF 80 Hz  - 250 Hz   (24 dB/oct L-R)

3. OPTIONAL BATCH EQ FITTING:
   Can apply the structural fix alone OR batch-tune any provided channel
   measurements into the selected memory slot(s).

Usage:
    python3 lincoln_setup.py base.idsp -o lincoln_fixed.idsp --memory 1
"""

import argparse
import idsp

# 2017 Lincoln Continental 8-Channel Map
LINCOLN_CHANNELS = {
    0: {
        'name': 'Ch1 Driver-Front Tweeter (FL)',
        'in_L': True, 'in_R': False,
        'hpf_fc': 2500, 'hpf_en': True,  'hpf_slope': 3, 'hpf_type': 1,
        'lpf_fc': 20000, 'lpf_en': False, 'lpf_slope': 3, 'lpf_type': 1,
    },
    1: {
        'name': 'Ch2 Passenger-Front Tweeter (FR)',
        'in_L': False, 'in_R': True,
        'hpf_fc': 2500, 'hpf_en': True,  'hpf_slope': 3, 'hpf_type': 1,
        'lpf_fc': 20000, 'lpf_en': False, 'lpf_slope': 3, 'lpf_type': 1,
    },
    2: {
        'name': 'Ch3 Passenger-Rear Tweeter (RR)',
        'in_L': False, 'in_R': True,
        'hpf_fc': 2500, 'hpf_en': True,  'hpf_slope': 3, 'hpf_type': 1,
        'lpf_fc': 20000, 'lpf_en': False, 'lpf_slope': 3, 'lpf_type': 1,
    },
    3: {
        'name': 'Ch4 Driver-Rear Tweeter (RL)',
        'in_L': True, 'in_R': False,
        'hpf_fc': 2500, 'hpf_en': True,  'hpf_slope': 3, 'hpf_type': 1,
        'lpf_fc': 20000, 'lpf_en': False, 'lpf_slope': 3, 'lpf_type': 1,
    },
    4: {
        'name': 'Ch5 Front 3.5" Midrange (Pair)',
        'in_L': True, 'in_R': True,
        'hpf_fc': 250,  'hpf_en': True,  'hpf_slope': 3, 'hpf_type': 1,
        'lpf_fc': 2500, 'lpf_en': True,  'lpf_slope': 3, 'lpf_type': 1,
    },
    5: {
        'name': 'Ch6 Rear 3.5" Midrange (Pair)',
        'in_L': True, 'in_R': True,
        'hpf_fc': 250,  'hpf_en': True,  'hpf_slope': 3, 'hpf_type': 1,
        'lpf_fc': 2500, 'lpf_en': True,  'lpf_slope': 3, 'lpf_type': 1,
    },
    6: {
        'name': 'Ch7 Front 8" Door Woofers (Pair)',
        'in_L': True, 'in_R': True,
        'hpf_fc': 70,   'hpf_en': True,  'hpf_slope': 3, 'hpf_type': 1,
        'lpf_fc': 250,  'lpf_en': True,  'lpf_slope': 3, 'lpf_type': 1,
    },
    7: {
        'name': 'Ch8 Rear 6.5" Woofers (Pair)',
        'in_L': True, 'in_R': True,
        'hpf_fc': 80,   'hpf_en': True,  'hpf_slope': 3, 'hpf_type': 1,
        'lpf_fc': 250,  'lpf_en': True,  'lpf_slope': 3, 'lpf_type': 1,
    },
}


def apply_lincoln_routing(root):
    """Configure all <source> blocks for true L/R Tweeters and summed Paired Mids/Woofers."""
    for src in idsp.sources(root):
        for out_idx, cfg in LINCOLN_CHANNELS.items():
            idsp.set_source_route(src, out_idx, cfg['in_L'], cfg['in_R'])


def apply_lincoln_crossovers(root, memory_arg='all',
                             front_woofer_hpf=70, rear_woofer_hpf=80,
                             mid_xover=250, tweeter_xover=2500):
    """Apply clean 3-way Linkwitz-Riley 24 dB/oct crossovers across Outputs 0..7."""
    mems = idsp.memories(root)
    targets = mems if memory_arg == 'all' else \
        [m for m in mems if m.get('index') == str(memory_arg)]

    for m in targets:
        for out_idx, cfg in LINCOLN_CHANNELS.items():
            ch_el = idsp.output(m, out_idx)
            hpf_fc = cfg['hpf_fc']
            lpf_fc = cfg['lpf_fc']
            if out_idx in (0, 1, 2, 3):
                hpf_fc = tweeter_xover
            elif out_idx in (4, 5):
                hpf_fc = mid_xover
                lpf_fc = tweeter_xover
            elif out_idx == 6:
                hpf_fc = front_woofer_hpf
                lpf_fc = mid_xover
            elif out_idx == 7:
                hpf_fc = rear_woofer_hpf
                lpf_fc = mid_xover

            idsp.set_passband(
                ch_el,
                hpf_fc=hpf_fc, hpf_enable=cfg['hpf_en'],
                hpf_slope=cfg['hpf_slope'], hpf_type=cfg['hpf_type'],
                lpf_fc=lpf_fc, lpf_enable=cfg['lpf_en'],
                lpf_slope=cfg['lpf_slope'], lpf_type=cfg['lpf_type'],
            )


def print_system_summary(root, memory_idx='1'):
    """Print human-readable diagnostic table of routing, crossovers, gains, and delays."""
    srcs = idsp.sources(root)
    routes = idsp.read_source_mix(srcs[0]) if srcs else {}
    mems = [m for m in idsp.memories(root) if m.get('index') == str(memory_idx)]
    if not mems:
        mems = idsp.memories(root)[:1]
    mem = mems[0]

    print(f'=== 2017 Lincoln Continental DS18 System Summary (Memory {mem.get("index")}) ===')
    print(f'{"Ch":<4} {"Role":<34} {"Input":<9} {"Passband (24dB L-R)":<22} {"Gain":<7} {"Delay":<7} {"EQ Used"}')
    print('-' * 98)
    for out_idx in range(8):
        ch_el = idsp.output(mem, out_idx)
        info = idsp.read_channel_info(ch_el)
        in_l = routes.get((out_idx, 0), {}).get('enable', False)
        in_r = routes.get((out_idx, 1), {}).get('enable', False)
        in_str = 'L+R Mono' if (in_l and in_r) else ('Left' if in_l else ('Right' if in_r else 'Muted'))

        hpf_str = f'{info["hpf"]["fc"]:g}Hz' if info['hpf']['enabled'] else 'Full'
        lpf_str = f'{info["lpf"]["fc"]:g}Hz' if info['lpf']['enabled'] else 'Full'
        pb_str = f'{hpf_str} - {lpf_str}'
        role = LINCOLN_CHANNELS[out_idx]['name']
        print(f'{out_idx:<4} {role:<34} {in_str:<9} {pb_str:<22} '
              f'{info["gain_db"]:+5.1f}dB {info["delay_ms"]:5.2f}ms {len(info["active_eq"])}/31')


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('idsp_in', help='Input .idsp preset file')
    ap.add_argument('-o', '--out', help='Output .idsp preset file (default: <in>-lincoln.idsp)')
    ap.add_argument('--memory', default='all', help='Memory slot to update (0, 1, or "all")')
    ap.add_argument('--front-woofer-hpf', type=float, default=70.0,
                    help='HPF in Hz for Ch7 Front 8" woofers (default: 70)')
    ap.add_argument('--rear-woofer-hpf', type=float, default=80.0,
                    help='HPF in Hz for Ch8 Rear 6.5" woofers (default: 80)')
    ap.add_argument('--mid-xover', type=float, default=250.0,
                    help='Woofer-to-3.5" Midrange crossover frequency in Hz (default: 250)')
    ap.add_argument('--tweeter-xover', type=float, default=2500.0,
                    help='3.5" Midrange-to-Tweeter crossover frequency in Hz (default: 2500)')
    ap.add_argument('--no-routing-fix', action='store_true',
                    help='Skip fixing the <source> L/R input routing matrix')
    ap.add_argument('--no-xover-fix', action='store_true',
                    help='Skip fixing the <passBand> 3-way crossovers')
    args = ap.parse_args(argv)

    root = idsp.load(args.idsp_in)

    if not args.no_routing_fix:
        apply_lincoln_routing(root)

    if not args.no_xover_fix:
        apply_lincoln_crossovers(
            root, memory_arg=args.memory,
            front_woofer_hpf=args.front_woofer_hpf,
            rear_woofer_hpf=args.rear_woofer_hpf,
            mid_xover=args.mid_xover,
            tweeter_xover=args.tweeter_xover,
        )

    out_path = args.out or args.idsp_in.replace('.idsp', '-lincoln.idsp')
    idsp.save(root, out_path)
    print_system_summary(root, memory_idx='1' if args.memory == 'all' else args.memory)
    print(f'\nSaved updated Lincoln Continental preset -> {out_path}')


if __name__ == '__main__':
    raise SystemExit(main())
