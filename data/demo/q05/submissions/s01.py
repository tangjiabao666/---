def parse_records(lines):
    records = []
    for line in lines:
        line = line.strip()
        if not line:
            continue
        name, score_str = line.split(",")
        records.append((name.strip(), float(score_str)))
    return records

def format_summary(avg, highest, lowest):
    return f"avg={avg:.2f}, max={highest:.2f}, min={lowest:.2f}"

def summarize(records):
    if not records:
        return (0.0, 0.0, 0.0)
    total = 0.0
    hi = records[0][1]
    lo = records[0][1]
    for _, val in records:
        total += val
        if val > hi:
            hi = val
        if val < lo:
            lo = val
    return (total / len(records), hi, lo)
