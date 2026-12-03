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
    events = []
    for s, e in intervals:
        events.append((s, -1))
        events.append((e, 1))
    events.sort()
    active = 0
    cur_start = None
    out = []
    for pos, delta in events:
        if active == 0:
            cur_start = pos
        active -= delta
        if active == 0:
            out.append([cur_start, pos])
    return out
