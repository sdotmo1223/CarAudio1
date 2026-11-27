import sys, warnings, numpy as np
sys.path.insert(0, 'evidence/caraudio1/repo')
import peq

f = np.logspace(np.log10(20), np.log10(20000), 250)
corr = -6.0*np.exp(-0.5*((np.log2(f/1000.0))/0.35)**2)

print("== A: all-zero weights in band ==")
w = np.zeros_like(f)
warnings.simplefilter('always')
try:
    filt, info = peq.fit_peq(f, corr, n_filters=3, weights=w, max_boost_db=3.0)
    print("  returned", len(filt), "filters; rms", info['rms_error'])
except Exception as e:
    print("  RAISED:", type(e).__name__, e)

print("\n== B: Q ceiling vs a 3 dB boost cap ==")
filt, info = peq.fit_peq(f, corr, n_filters=14, max_boost_db=3.0)
print("  used %d bands, rms %.2f dB" % (info['used'], info['rms_error']))
for f0, g, q in filt:
    print("   %8.1f Hz  %+5.2f dB  Q %5.2f" % (f0, g, q))
print("  max Q used: %.2f  (Q_MAX = %.1f)" % (max(q for _, _, q in filt), peq.Q_MAX))
