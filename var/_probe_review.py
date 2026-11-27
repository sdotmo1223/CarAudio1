import sys, io, re, xml.etree.ElementTree as ET
sys.path.insert(0, 'evidence/caraudio1/repo')
import idsp

print("== fmt() negatives/half ==")
for v in (-0.04, -0.0, -0.001, 0.0, -0.05, -0.5):
    print(repr(v), "->", repr(idsp.fmt(v, 1)))

print("\n== overwrite path risk ==")
for p in ("2027-base.idsp", "2027-BASE.IDSP", "tune.idsp.bak", "2027 base.idsp"):
    print(repr(p), "->", repr(p.replace('.idsp', '-out.idsp')))

print("\n== idsp structure ==")
root = idsp.load('evidence/caraudio1/2027-base.idsp')
mems = idsp.memories(root)
print("memories:", [m.get('index') for m in mems])
for m in mems:
    outs = idsp.outputs(m)
    print(" mem", m.get('index'), "outputs:", [o.get('index') for o in outs])
o = idsp.outputs(mems[0])[0]
print("\n== output child tags ==")
seen = {}
for ch in o:
    seen.setdefault(ch.tag, 0)
    seen[ch.tag] += 1
print(seen)
print("\n== passBand sample ==")
for pb in o.findall('passBand'):
    print(ET.tostring(pb).decode()[:400])
