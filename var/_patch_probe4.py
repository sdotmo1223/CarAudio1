import importlib.util, sys, difflib
sys.path.insert(0, 'var/_patch')
idsp = importlib.util.module_from_spec(importlib.util.spec_from_file_location('idsp','var/_patch/s2_idsp.py')); idsp.__spec__.loader.exec_module(idsp)

orig = open('var/_patch/out/base-copy.idsp','rb').read().decode('utf-8').split('\r\n')
new  = open('var/_patch/out/lincoln.idsp','rb').read().decode('utf-8').split('\r\n')
d = [l for l in difflib.unified_diff(orig, new, 'base', 'lincoln', n=0, lineterm='')]
print("=== diff lines:", len(d), "===")
for l in d[:40]:
    print(" ", l)

print("\n=== routing in the SAVED file (source 0) ===")
r2 = idsp.load('var/_patch/out/lincoln.idsp')
s0 = idsp.sources(r2)[0]
for idx in range(9):
    a = idsp.read_source_mix(s0).get((idx,0)); b = idsp.read_source_mix(s0).get((idx,1))
    print("  out%d in0=%-5s in1=%-5s" % (idx, a['enable'] if a else None, b['enable'] if b else None))

print("\n=== routing in the ORIGINAL (source 0) ===")
r0 = idsp.load('var/_patch/out/base-copy.idsp')
s0o = idsp.sources(r0)[0]
for idx in range(8):
    a = idsp.read_source_mix(s0o).get((idx,0)); b = idsp.read_source_mix(s0o).get((idx,1))
    print("  out%d in0=%-5s in1=%-5s" % (idx, a['enable'] if a else None, b['enable'] if b else None))

print("\n=== how many mix nodes did the patch flip, per source ===")
for k in range(6):
    so = idsp.sources(r0)[k]; sn = idsp.sources(r2)[k]
    flips = 0
    for idx in list(range(8)):
        for i in (0,1):
            before = (idsp.read_source_mix(so).get((idx,i)) or {}).get('enable')
            after  = (idsp.read_source_mix(sn).get((idx,i)) or {}).get('enable')
            if before != after: flips += 1
    print("  source %d: %d enable bits changed" % (k, flips))

print("\n=== total passBand fields changed ===")
changed = 0
for m_idx in range(4):
    for o_idx in range(8):
        pa = idsp.read_passband(idsp.output(idsp.memories(r0)[m_idx], o_idx))
        pb = idsp.read_passband(idsp.output(idsp.memories(r2)[m_idx], o_idx))
        for k in ('hpf','lpf'):
            for f in ('fc','enabled','slope_idx','filter_type'):
                if pa[k][f] != pb[k][f]:
                    changed += 1
print("  fields changed across 4 memories x 8 outputs:", changed)
