def parse_line(line):
    return [part.strip() for part in line.split(",") if part.strip()]

def run_pipeline(raw):
    items = parse_line(raw)
    out = deduplicate(items)
    return ",".join(out)

def deduplicate(items):
    seen = set()
    result = []
    for item in items:
        if item not in seen:
            seen.add(item)
            result.append(item)
    return result
