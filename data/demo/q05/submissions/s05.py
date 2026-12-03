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
    vals = sorted(sc for _, sc in records)
    n = len(vals)
    if n == 0:
        return (0.0, 0.0, 0.0)
    return (sum(vals) / n, vals[-1], vals[0])
