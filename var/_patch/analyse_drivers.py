"""Derive real per-driver passbands from measurements/7pack/*.csv (stdlib only)."""
import glob, os, statistics

REF_LO, REF_HI = 300.0, 3000.0
EDGES = (1/3)

def load(path):
    pts = []
    with open(path, newline='') as fh:
        for line in fh:
            line = line.strip()
            if not line or line.startswith('#'):
                continue
            parts = line.split(',')
            if len(parts) < 2 or not parts[0].strip():
                continue
            try:
                f = float(parts[0]); s = float(parts[1])
            except ValueError:
                continue
            pts.append((f, s))
    pts.sort()
    return pts

def at(pts, f):
    """SPL at nearest point to f."""
    best = min(pts, key=lambda p: abs(p[0] - f))
    return best[1]

def oct_avg(pts, fc, frac=6):
    lo, hi = fc / 2**(1/(2*frac)), fc * 2**(1/(2*frac))
    v = [s for f, s in pts if lo <= f <= hi]
    return statistics.fmean(v) if v else float('nan')

def edge(pts, ref, start, direction, thr):
    """Walk from start outward until level drops below ref+thr. Returns last freq."""
    seq = [p for p in pts if (p[0] > start if direction > 0 else p[0] < start)]
    if direction < 0:
        seq = list(reversed(seq))
    last = start
    for f, s in seq:
        if s < ref + thr:
            return last
        last = f
    return last

def main():
    root = "measurements/7pack"
    order = [
        ("ch2", "csv_pass front tweet ch2", "passenger front tweeter"),
        ("ch3", "csv_rear dr tweet ch3", "rear driver-side tweeter"),
        ("ch4", "csv_rear pass tweet ch4", "rear passenger-side tweeter"),
        ("ch5", "csv_front 3.5 ch5", "front 3.5in pair"),
        ("ch6", "csv_rear 3.5 ch 6", "rear 3.5in pair"),
        ("ch7", "csv_front 8 ch 7", "front 8in pair"),
        ("ch8", "csv_rear 6.5 ch 8", "rear 6.5in pair"),
    ]
    avail = {os.path.basename(os.path.dirname(p)): p for p in glob.glob(root + "/*/*.csv")}
    print("dirs found:", sorted(avail))
    print()
    rows = []
    for ch, d, name in order:
        path = avail.get(d)
        if not path:
            print(f"{ch:4s} MISSING dir {d!r}")
            continue
        pts = load(path)
        ref = statistics.fmean([s for f, s in pts if REF_LO <= f <= REF_HI])
        lo3 = edge(pts, ref, 1000, -1, -3)
        lo6 = edge(pts, ref, 1000, -1, -6)
        lo10 = edge(pts, ref, 1000, -1, -10)
        hi3 = edge(pts, ref, 2000, +1, -3)
        hi6 = edge(pts, ref, 2000, +1, -6)
        hi10 = edge(pts, ref, 2000, +1, -10)
        peak = max(s for f, s in pts if 100 <= f <= 12000)
        peakf = max(((s, f) for f, s in pts if 100 <= f <= 12000))[1]
        octs = [(fc, oct_avg(pts, fc)) for fc in
                (25, 31.5, 40, 50, 63, 80, 100, 125, 160, 200, 250, 315,
                 400, 500, 630, 800, 1000, 1250, 1600, 2000, 2500, 3150,
                 4000, 5000, 6300, 8000, 10000, 12500, 16000)]
        rows.append((ch, name, ref, lo3, lo6, lo10, hi3, hi6, hi10, peak, peakf, octs))
        print(f"{ch:4s} {name:28s} ref={ref:6.1f}  "
              f"lo(-3/-6/-10)={lo3:7.1f}/{lo6:7.1f}/{lo10:7.1f}  "
              f"hi(-3/-6/-10)={hi3:7.0f}/{hi6:7.0f}/{hi10:7.0f}  "
              f"peak={peak:6.1f}@{peakf:6.0f}")
        print("      oct:", "  ".join(f"{fc:g}:{v:5.1f}" for fc, v in octs if v == v))

    # relative-to-ref table for the markdown
    print()
    centers = [100, 125, 160, 200, 250, 315, 400, 500, 630, 800, 1000, 1250,
               1600, 2000, 2500, 3150, 4000, 5000, 6300, 8000, 10000, 12500]
    hdr = "ch".ljust(4) + "".join(f"{c:>7g}" for c in centers)
    print(hdr)
    for ch, name, ref, *rest in rows:
        octs = rest[-1]
        d = dict(octs)
        print(ch.ljust(4) + "".join(f"{d.get(c, float('nan'))-ref:+7.1f}" for c in centers))

if __name__ == "__main__":
    main()
