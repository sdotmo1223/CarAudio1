import sys, hashlib
sys.path.insert(0, 'evidence/caraudio1/repo')
import idsp

for p in ('evidence/caraudio1/2027-base.idsp',
          'evidence/caraudio1/upstream/2027-base.idsp',
          'evidence/caraudio1/upstream/2027-B-safe.idsp'):
    raw = open(p, 'rb').read()
    root = idsp.load(p)
    out = idsp.dumps(root)
    print(p)
    print("  raw bytes %d crlf %d lf %d ends %r" % (len(raw), raw.count(b'\r\n'), raw.count(b'\n'), raw[-8:]))
    print("  dump bytes %d crlf %d lf %d ends %r" % (len(out), out.count(b'\r\n'), out.count(b'\n'), out[-8:]))
    print("  sha1 raw %s" % hashlib.sha1(raw).hexdigest())
    print("  sha1 out %s  MATCH %s" % (hashlib.sha1(out).hexdigest(), hashlib.sha1(raw).hexdigest()==hashlib.sha1(out).hexdigest()))
