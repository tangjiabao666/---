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

def summarize(rows):
    if not rows:
        return (0.0, 0.0, 0.0)
    acc = 0.0
    best = rows[0][1]
    worst = rows[0][1]
    for _, sc in rows:
        acc += sc
        if sc > best:
            best = sc
        if sc < worst:
            worst = sc
    return (acc / len(rows), best, worst)
