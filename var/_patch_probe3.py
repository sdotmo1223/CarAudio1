import importlib.util, sys, glob, re, collections, hashlib, shutil, os
sys.path.insert(0, 'var/_patch')
def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec); spec.loader.exec_module(mod); return mod
idsp = load('idsp', 'var/_patch/s2_idsp.py')
lin  = load('lin',  'var/_patch/s2_lincoln_setup.py')

BASE = 'evidence/caraudio1/upstream/2027-base.idsp'

print("=== 5. value census across all upstream presets ===")
slopes, ftypes, btypes, gains = collections.Counter(), collections.Counter(), collections.Counter(), collections.Counter()
for p in glob.glob('evidence/caraudio1/upstream/*.idsp'):
    t = open(p, 'rb').read().decode('utf-8', 'replace')
    slopes.update(re.findall(r'<Slope>(\d+)</Slope>', t))
    ftypes.update(re.findall(r'<filterType>(\d+)</filterType>', t))
    btypes.update(re.findall(r'<butt_Type>(\d+)</butt_Type>', t))
    gains.update(re.findall(r'<Gain>(-?[\d.]+)</Gain>', t))
print("  Slope     :", dict(slopes))
print("  filterType:", dict(ftypes))
print("  butt_Type :", dict(btypes))
print("  sample Gain values:", list(gains)[:12])

print("\n=== 6. fmt() from the patch ===")
print("  fmt(-0.04,1) ->", repr(idsp.fmt(-0.04,1)), " fmt(-0.05,1) ->", repr(idsp.fmt(-0.05,1)), " fmt(2500.4,0) ->", repr(idsp.fmt(2500.4,0)))

print("\n=== 7. are the 6 <source> blocks identical? ===")
root = idsp.load(BASE)
srcs = idsp.sources(root)
def sig(s):
    return tuple((m.get('index'), m.findtext('enable'), m.findtext('gain')) for m in s.findall('mix_by_out_in'))
sigs = [hashlib.sha1(repr(sig(s)).encode()).hexdigest()[:8] for s in srcs]
print("  per-source signatures:", sigs, " all identical:", len(set(sigs)) == 1)

print("\n=== 8. run lincoln_setup on a copy ===")
os.makedirs('var/_patch/out', exist_ok=True)
src_copy = 'var/_patch/out/base-copy.idsp'
shutil.copyfile(BASE, src_copy)
before = open(src_copy,'rb').read()
rc = lin.main([src_copy, '-o', 'var/_patch/out/lincoln.idsp'])
print("  exit code:", rc)
out = open('var/_patch/out/lincoln.idsp','rb').read()
print("  bytes before %d after %d  changed %s" % (len(before), len(out), before != out))
r2 = idsp.load('var/_patch/out/lincoln.idsp')
rt = idsp.dumps(r2)
print("  saved file re-serialises byte-exact:", hashlib.sha1(rt).hexdigest() == hashlib.sha1(out).hexdigest())
print("  trailing newline preserved (none):", out[-6:])

print("\n=== 9. what the patch actually wrote, outputs 0-7 ===")
for idx in range(8):
    pb = idsp.read_passband(idsp.output(idsp.memories(r2)[0], idx))
    print("  out%d  HP %-6g en=%-5s s=%d t=%d   LP %-6g en=%-5s s=%d t=%d" % (
        idx, pb['hpf']['fc'], pb['hpf']['enabled'], pb['hpf']['slope_idx'], pb['hpf']['filter_type'],
        pb['lpf']['fc'], pb['lpf']['enabled'], pb['lpf']['slope_idx'], pb['lpf']['filter_type']))
print("  routing after: ", [(i, idsp.read_source_mix(srcs[0]).get((i,0)), idsp.read_source_mix(srcs[0]).get((i,1))) for i in range(3)])

print("\n=== 10. reset_unused_fc churn ===")
o = idsp.output(idsp.memories(root)[0], 0)
before_fc = [e.findtext('Fc') for e in o.findall('eq')]
before_q  = [e.findtext('Q')  for e in o.findall('eq')]
idsp.set_eq(o, [(1000.0, -3.0, 1.5)], reset_unused_fc=True)
after_fc = [e.findtext('Fc') for e in o.findall('eq')]
after_q  = [e.findtext('Q')  for e in o.findall('eq')]
print("  bands whose Fc changed:", sum(1 for a,b in zip(before_fc, after_fc) if a != b), "of", len(after_fc))
print("  bands whose Q changed :", sum(1 for a,b in zip(before_q, after_q) if a != b), "of", len(after_q))
print("  Fc before[:5]", before_fc[:5], " after[:5]", after_fc[:5])
