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
    from collections import Counter
    counter_obj = Counter(tokens)
    # sort by frequency desc then word asc
    result = sorted(counter_obj.items(), key=lambda elem: (-elem[1], elem[0]))
    print(format_counts(result))

if __name__ == "__main__":
    main()
