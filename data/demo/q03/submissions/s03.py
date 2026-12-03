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

def _overlap(a, b):
    return b[0] <= a[1]

def merge_intervals(intervals):
    ordered = sorted(intervals)
    result = []
    for cur in ordered:
        if result and _overlap(result[-1], cur):
            result[-1] = [result[-1][0], max(result[-1][1], cur[1])]
        else:
            result.append([cur[0], cur[1]])
    return result
