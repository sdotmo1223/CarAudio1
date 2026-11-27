import importlib.util, hashlib, sys, glob, collections, xml.etree.ElementTree as ET
sys.path.insert(0, 'var/_patch')

sys.path.insert(0, 'var/_patch')
def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec); spec.loader.exec_module(mod); return mod

i2 = load('i2', 'var/_patch/s2_idsp.py')
lin = load('lin', 'var/_patch/s2_lincoln_setup.py')
i1 = load('i1', 'var/_patch/s1_idsp.py')

BASE = 'evidence/caraudio1/upstream/2027-base.idsp'
root = i2.load(BASE)

print("=== 1. eq band Fc: file vs DEFAULT_ISO_FC ===")
o0 = i2.output(i2.memories(root)[0], 0)
eq0 = o0.findall('eq')
fcs = [float(e.findtext('Fc')) for e in eq0]
print("  file Fc  :", fcs)
print("  DEFAULT  :", i2.DEFAULT_ISO_FC)
print("  identical:", [int(x) for x in fcs] == [int(x) for x in i2.DEFAULT_ISO_FC])
print("  file Q    :", [e.findtext('Q') for e in eq0][:8], "...")
print("  nonzero gains:", sum(1 for e in eq0 if float(e.findtext('Gain')) != 0))

print("\n=== 2. are eq Fc fixed across outputs / presets? ===")
o5 = i2.output(i2.memories(root)[0], 5)
print("  out0 == out5 Fc:", fcs == [float(e.findtext('Fc')) for e in o5.findall('eq')])
alt = i2.output(i2.memories(root)[1], 0)
print("  mem0 == mem1 Fc:", fcs == [float(e.findtext('Fc')) for e in alt.findall('eq')])

print("\n=== 3. passBand table, memory 0, outputs 0-7 ===")
for idx in range(8):
    pb = i2.read_passband(i2.output(i2.memories(root)[0], idx))
    print("  out%d  HP %-6g en=%-5s slope=%d type=%d butt=%d   LP %-6g en=%-5s slope=%d type=%d butt=%d" % (
        idx, pb['hpf']['fc'], pb['hpf']['enabled'], pb['hpf']['slope_idx'], pb['hpf']['filter_type'], pb['hpf']['butt_type'],
        pb['lpf']['fc'], pb['lpf']['enabled'], pb['lpf']['slope_idx'], pb['lpf']['filter_type'], pb['lpf']['butt_type']))

print("\n=== 4. <source> structure ===")
srcs = i2.sources(root)
print("  sources:", [s.get('index') for s in srcs])
for s in srcs[:1]:
    mixes = s.findall('mix_by_out_in')
    firsts = [int(m.get('index').split(',')[0]) for m in mixes]
    seconds = [int(m.get('index').split(',')[1]) for m in mixes]
    print("  source0 nodes:", len(mixes), "first range", min(firsts), max(firsts),
          "second range", min(seconds), max(seconds))
    missing_enable = sum(1 for m in mixes if m.find('enable') is None)
    print("  nodes missing <enable>:", missing_enable)
    print("  out0 inputs enabled:", [(m.get('index'), m.findtext('enable'), m.findtext('gain'))
          for m in mixes if m.get('index').startswith('0,')])
    print("  out4 inputs enabled:", [(m.get('index'), m.findtext('enable'), m.findtext('gain'))
          for m in mixes if m.get('index').startswith('4,')][:4])

print("\n=== 5. value census across all upstream presets ===")
slopes, ftypes, btypes = collections.Counter(), collections.Counter(), collections.Counter()
for p in glob.glob('evidence/caraudio1/upstream/*.idsp'):
    t = open(p, 'rb').read().decode('utf-8', 'replace')
    slopes.update(re.findall(r'<Slope>(\d+)</Slope>', t))
    ftypes.update(re.findall(r'<filterType>(\d+)</filterType>', t))
    btypes.update(re.findall(r'<butt_Type>(\d+)</butt_Type>', t))
print("  Slope    :", dict(slopes))
print("  filterType:", dict(ftypes))
print("  butt_Type :", dict(btypes))

print("\n=== 6. fmt() from the patch ===")
for v in (-0.04, -0.05, 2500.4):
    print("  fmt(%s) -> %r" % (v, i2.fmt(v, 1 if v != 2500.4 else 0)))

print("\n=== 7. does the routing actually differ from the file? ===")
for idx in range(8):
    r = i2.read_source_mix(srcs[0]).get((idx,0)), i2.read_source_mix(srcs[0]).get((idx,1))
    print("  out%d in0=%s in1=%s" % (idx, r[0], r[1]))

