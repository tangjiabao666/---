def parse_line(line):
    return [part.strip() for part in line.split(",") if part.strip()]

def run_pipeline(raw):
    items = parse_line(raw)
    out = deduplicate(items)
    return ",".join(out)

def deduplicate(items):
    first_pos = {}
    for pos, val in enumerate(items):
        if val not in first_pos:
            first_pos[val] = pos
    pairs = sorted((pos, val) for val, pos in first_pos.items())
    return [val for _, val in pairs]
