def parse_line(line):
    return [part.strip() for part in line.split(",") if part.strip()]

def run_pipeline(raw):
    items = parse_line(raw)
    out = deduplicate(items)
    return ",".join(out)

def deduplicate(elements):
    # dict preserves insertion order in Python 3.7+
    mapping = dict.fromkeys(elements)
    return list(mapping)
