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
    n = len(records)
    if n == 0:
        return (0.0, 0.0, 0.0)
    s = 0.0
    for _, v in records:
        s += v
    vals = [v for _, v in records]
    return (s / n, max(vals), min(vals))
