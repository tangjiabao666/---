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
    intervals.sort(key=lambda x: (x[0], x[1]))
    merged = [intervals[0][:]]
    for start, end in intervals[1:]:
        if start <= merged[-1][1]:
            if end > merged[-1][1]:
                merged[-1][1] = end
        else:
            merged.append([start, end])
    return merged
