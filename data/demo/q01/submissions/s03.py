import sys

def normalize_tokens(text):
    cleaned = []
    for raw in text.split():
        token = raw.strip(".,!?;:\"'()[]{}").lower()
        if token:
            cleaned.append(token)
    return cleaned

def format_counts(pairs):
    lines = []
    for word, cnt in pairs:
        lines.append(f"{word}: {cnt}")
    return "\n".join(lines)

def main():
    data = sys.stdin.read()
    tokens = normalize_tokens(data)
    def add_word(table, key):
        if key in table:
            table[key] += 1
        else:
            table[key] = 1
    table = {}
    idx = 0
    while idx < len(tokens):
        add_word(table, tokens[idx])
        idx += 1
    items = list(table.items())
    items.sort(key=lambda pair: (-pair[1], pair[0]))
    result = items
    print(format_counts(result))

if __name__ == "__main__":
    main()
