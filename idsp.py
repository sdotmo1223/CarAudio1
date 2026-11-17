#!/usr/bin/env python3
"""
Byte-exact reader/writer for DS18 (.idsp) DSP parameter files.

The .idsp format is plain XML (CRLF line endings, 2-space indent, no trailing
newline, no self-closing tags). This module round-trips a file byte-for-byte so
that we can edit values without disturbing anything the DSP software cares about.

Verified: load() -> dumps() reproduces the original file exactly (same sha1).
"""

import xml.etree.ElementTree as ET

HEADER = '<?xml version="1.0" standalone="no"?>\r\n'

# Default 31-band ISO center frequencies used by DP12/DS18 firmware
DEFAULT_ISO_FC = [
    20, 25, 31, 39, 50, 63, 79, 100, 126, 158, 200, 251, 316, 399, 502,
    632, 796, 1002, 1261, 1588, 2000, 2517, 3169, 3990, 5023, 6324, 7962,
    10023, 12619, 15886, 20000
]

# Slope index mapping in DS18 / DP12 XML:
# 0 = 6 dB/oct, 1 = 12 dB/oct, 2 = 18 dB/oct, 3 = 24 dB/oct
SLOPE_DB_TO_IDX = {6: 0, 12: 1, 18: 2, 24: 3, 36: 4, 48: 5}
SLOPE_IDX_TO_DB = {v: k for k, v in SLOPE_DB_TO_IDX.items()}

# Filter type mapping: 0 = Butterworth, 1 = Linkwitz-Riley, 2 = Bessel
FILTER_TYPE_MAP = {'butterworth': 0, 'linkwitz-riley': 1, 'lr': 1, 'bessel': 2}


# --------------------------------------------------------------------------- io

def load(path):
    """Parse an .idsp file, preserving comments."""
    parser = ET.XMLParser(target=ET.TreeBuilder(insert_comments=True))
    return ET.parse(path, parser=parser).getroot()


def dumps(root):
    """Serialise back to the exact on-disk byte format."""
    out = [HEADER]

    def rec(el, ind):
        pad = '  ' * ind
        if el.tag is ET.Comment:
            out.append(f'{pad}<!--{el.text}-->\r\n')
            return
        attrs = ''.join(f' {k}="{v}"' for k, v in el.attrib.items())
        kids = list(el)
        if kids:
            out.append(f'{pad}<{el.tag}{attrs}>\r\n')
            for c in kids:
                rec(c, ind + 1)
            out.append(f'{pad}</{el.tag}>\r\n')
        else:
            out.append(f'{pad}<{el.tag}{attrs}>{el.text or ""}</{el.tag}>\r\n')

    rec(root, 0)
    data = ''.join(out)
    if data.endswith('\r\n'):
        data = data[:-2]          # original file has no trailing newline
    return data.encode('utf-8')


def save(root, path):
    with open(path, 'wb') as f:
        f.write(dumps(root))


# -------------------------------------------------------------------- accessors

def memories(root):
    """All <memory> blocks, in index order."""
    return sorted(root.findall('memory'), key=lambda m: int(m.get('index', 0)))


def sources(root):
    """All <source> blocks, in index order."""
    return sorted(root.findall('source'), key=lambda s: int(s.get('index', 0)))


def outputs(memory_el):
    """All <output> channels of a memory, in index order."""
    return sorted(memory_el.findall('output'),
                  key=lambda o: int(o.get('index', 0)))


def output(memory_el, index):
    for o in outputs(memory_el):
        if int(o.get('index', -1)) == index:
            return o
    raise KeyError(f'no output index {index} in memory {memory_el.get("index")}')


def read_eq(output_el):
    """Return the channel EQ as a list of (Fc, Gain, Q) floats."""
    r = []
    for e in sorted(output_el.findall('eq'), key=lambda x: int(x.get('index', 0))):
        r.append((float(e.findtext('Fc')), float(e.findtext('Gain')),
                  float(e.findtext('Q'))))
    return r


def read_passband(output_el):
    """Return crossover dict: {'hpf': {...}, 'lpf': {...}} from <passBand> tags."""
    res = {
        'hpf': {'enabled': False, 'fc': 20.0, 'slope_idx': 0, 'filter_type': 0},
        'lpf': {'enabled': False, 'fc': 20000.0, 'slope_idx': 0, 'filter_type': 0},
    }
    for pb in output_el.findall('passBand'):
        hl = int(pb.findtext('hiLowType', '0'))
        key = 'hpf' if hl == 0 else 'lpf'
        s_idx = int(pb.findtext('Slope', '0'))
        res[key] = {
            'enabled': int(pb.findtext('Enable', '0')) == 1,
            'fc': float(pb.findtext('Fc', '20' if hl == 0 else '20000')),
            'slope_idx': s_idx,
            'slope_db': SLOPE_IDX_TO_DB.get(s_idx, (s_idx + 1) * 6),
            'filter_type': int(pb.findtext('filterType', '0')),
            'butt_type': int(pb.findtext('butt_Type', '0')),
        }
    return res


def read_channel_info(output_el):
    """Return complete channel state dictionary for AI inspection or logging."""
    pb = read_passband(output_el)
    eq = read_eq(output_el)
    active_eq = [(f, g, q) for f, g, q in eq if abs(g) > 1e-4]
    return {
        'index': int(output_el.get('index', -1)),
        'mute': int(output_el.findtext('mute', '0')) == 1,
        'gain_db': float(output_el.findtext('gain', '0')),
        'invert_phase': int(output_el.findtext('revert', '0')) == 1,
        'delay_ms': float(output_el.findtext('delay', '0')),
        'hpf': pb['hpf'],
        'lpf': pb['lpf'],
        'active_eq': active_eq,
        'total_eq_bands': len(eq),
    }


def read_source_mix(source_el, max_out=17, max_in=16):
    """Return active input routing {(out_idx, in_idx): {'enable': bool, 'gain': float}}."""
    routes = {}
    for m in source_el.findall('mix_by_out_in'):
        idx_str = m.get('index', '')
        if ',' not in idx_str:
            continue
        o_idx, i_idx = [int(x) for x in idx_str.split(',', 1)]
        if o_idx < max_out and i_idx < max_in:
            routes[(o_idx, i_idx)] = {
                'enable': int(m.findtext('enable', '0')) == 1,
                'gain': float(m.findtext('gain', '0')),
            }
    return routes


# --------------------------------------------------------------------- mutators

def fmt(v, decimals=1):
    """Format a number the way the DSP software does (trim trailing zeros)."""
    s = f'{v:.{decimals}f}'
    if '.' in s:
        s = s.rstrip('0').rstrip('.')
    # -0.04 rounds to '-0', which is not zero to the preset parser.
    if s in ('-0', '', '-'):
        s = '0'
    return s


def set_eq(output_el, filters, gain_decimals=1, q_decimals=1, fc_decimals=0,
           zero_unused=True, reset_unused_fc=False):
    """
    Write a list of (Fc, Gain, Q) peaking filters into a channel's <eq> bands.
    Any unused bands are zeroed out so stale cuts/boosts from a previous tune
    cannot leak into the new one.
    """
    bands = sorted(output_el.findall('eq'), key=lambda x: int(x.get('index', 0)))
    if len(filters) > len(bands):
        raise ValueError(f'{len(filters)} filters but only {len(bands)} EQ bands')
    for i, band in enumerate(bands):
        if i < len(filters):
            fc, gain, q = filters[i]
        elif zero_unused:
            fc = DEFAULT_ISO_FC[i] if (reset_unused_fc and i < len(DEFAULT_ISO_FC)) \
                else float(band.findtext('Fc'))
            gain = 0.0
            q = 4.3 if reset_unused_fc else float(band.findtext('Q'))
        else:
            continue
        band.find('Fc').text = fmt(fc, fc_decimals)
        band.find('Gain').text = fmt(gain, gain_decimals)
        band.find('Q').text = fmt(q, q_decimals)


def set_delay(output_el, ms):
    output_el.find('delay').text = fmt(ms, 2)


def set_gain(output_el, db):
    output_el.find('gain').text = fmt(db, 1)


def set_mute(output_el, muted):
    output_el.find('mute').text = '1' if muted else '0'


def set_phase(output_el, inverted):
    output_el.find('revert').text = '1' if inverted else '0'


def set_passband(output_el, hpf_fc=None, hpf_enable=None, hpf_slope=None,
                 hpf_type=None, lpf_fc=None, lpf_enable=None, lpf_slope=None,
                 lpf_type=None):
    """Update HPF (index 0) and/or LPF (index 1) crossover parameters."""
    for pb in output_el.findall('passBand'):
        hl = int(pb.findtext('hiLowType', '0'))
        if hl == 0:
            if hpf_fc is not None:
                pb.find('Fc').text = fmt(hpf_fc, 0)
            if hpf_enable is not None:
                pb.find('Enable').text = '1' if hpf_enable else '0'
            if hpf_slope is not None:
                pb.find('Slope').text = str(int(hpf_slope))
            if hpf_type is not None:
                pb.find('filterType').text = str(int(hpf_type))
        elif hl == 1:
            if lpf_fc is not None:
                pb.find('Fc').text = fmt(lpf_fc, 0)
            if lpf_enable is not None:
                pb.find('Enable').text = '1' if lpf_enable else '0'
            if lpf_slope is not None:
                pb.find('Slope').text = str(int(lpf_slope))
            if lpf_type is not None:
                pb.find('filterType').text = str(int(lpf_type))


def set_source_route(source_el, out_idx, in_0_enable, in_1_enable,
                     in_0_gain=None, in_1_gain=None):
    """Set Left (in_0) and Right (in_1) input enables and gains for an output.

    A gain of None leaves the stored value alone, so re-routing an output does
    not silently flatten an input trim that was set on purpose.
    """
    for m in source_el.findall('mix_by_out_in'):
        idx_str = m.get('index', '')
        if idx_str == f'{out_idx},0':
            m.find('enable').text = '1' if in_0_enable else '0'
            if in_0_gain is not None:
                m.find('gain').text = fmt(in_0_gain, 1)
        elif idx_str == f'{out_idx},1':
            m.find('enable').text = '1' if in_1_enable else '0'
            if in_1_gain is not None:
                m.find('gain').text = fmt(in_1_gain, 1)
        elif idx_str.startswith(f'{out_idx},'):
            # Disable unused higher input indices (2..15) on that output
            m.find('enable').text = '0'
