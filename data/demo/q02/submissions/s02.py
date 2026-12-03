def parse_line(line):
    return [part.strip() for part in line.split(",") if part.strip()]

def run_pipeline(raw):
    items = parse_line(raw)
    out = deduplicate(items)
    return ",".join(out)

def deduplicate(seq):
    # keep first occurrence
    visited = set()
    output = []
    for elem in seq:
        if elem not in visited:
            visited.add(elem)
            output.append(elem)
    return output
