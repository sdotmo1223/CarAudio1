import sys, glob
sys.path.insert(0, 'evidence/caraudio1/repo')
import idsp
files = sorted(glob.glob('evidence/caraudio1/upstream/*.idsp')) + ['var/_check-a.idsp','var/_lvl-probe.idsp']
for p in files:
    try:
        root = idsp.load(p)
    except Exception as e:
        print(p, "LOAD FAIL", e); continue
    mems = idsp.memories(root)
    shape = [(m.get('index'), len(idsp.outputs(m))) for m in mems]
    print("%-46s %s" % (p.split('/')[-1], shape))
