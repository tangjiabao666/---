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

def merge_intervals(intervals):
    if not intervals:
        return []
    pts = sorted([(s, 1) for s, _ in intervals] + [(e, -1) for _, e in intervals], key=lambda p: (p[0], -p[1]))
    res = []
    cnt = 0
    left = 0
    for x, d in pts:
        if cnt == 0:
            left = x
        cnt += d
        if cnt == 0:
            res.append([left, x])
    return res
