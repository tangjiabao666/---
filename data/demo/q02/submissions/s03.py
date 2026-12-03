def parse_line(line):
    return [part.strip() for part in line.split(",") if part.strip()]

def run_pipeline(raw):
    items = parse_line(raw)
    out = deduplicate(items)
    return ",".join(out)

def deduplicate(items):
    seen = set()
    kept = []
    idx = 0
    while idx < len(items):
        cur = items[idx]
        idx += 1
        if cur in seen:
            continue
        seen.add(cur)
        kept.append(cur)
    return kept
