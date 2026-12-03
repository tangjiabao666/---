def combine_ranges(ranges):
    ranges.sort()
    out = []
    for a, b in ranges:
        if not out or out[-1][1] < a:
            out.append([a, b])
        else:
            out[-1][1] = max(out[-1][1], b)
    return out
