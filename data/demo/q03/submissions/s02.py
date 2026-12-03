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
    if not segs:
        return []
    # sort by start then end
    segs.sort(key=lambda it: (it[0], it[1]))
    ans = [segs[0][:]]
    for lo, hi in segs[1:]:
        if lo <= ans[-1][1]:
            if hi > ans[-1][1]:
                ans[-1][1] = hi
        else:
            ans.append([lo, hi])
    return ans
