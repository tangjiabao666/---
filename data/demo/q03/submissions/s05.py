def read_intervals(lines):
    intervals = []
    for line in lines:
        line = line.strip()
        if not line:
            continue
        a, b = line.split()
        start, end = int(a), int(b)
        if start > end:
            start, end = end, start
        intervals.append([start, end])
    return intervals

def format_intervals(merged):
    return "\n".join(f"{s} {e}" for s, e in merged)

def merge_intervals(segs):
    pts = []
    for lo, hi in segs:
        pts.append((lo, -1))
        pts.append((hi, 1))
    pts.sort()
    depth = 0
    begin = None
    res = []
    for x, kind in pts:
        if depth == 0:
            begin = x
        depth -= kind
        if depth == 0:
            res.append([begin, x])
    return res
