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
    from collections import defaultdict
    buckets = defaultdict(int)
    for item in tokens:
        buckets[item] += 1
    ordered = []
    for k, v in buckets.items():
        ordered.append((-v, k))
    ordered.sort()
    result = [(k, -neg_v) for neg_v, k in ordered]
    print(format_counts(result))

if __name__ == "__main__":
    main()
