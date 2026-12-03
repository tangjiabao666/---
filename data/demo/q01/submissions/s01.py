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
    freq = {}
    for tok in tokens:
        freq[tok] = freq.get(tok, 0) + 1
    result = sorted(freq.items(), key=lambda kv: (-kv[1], kv[0]))
    print(format_counts(result))

if __name__ == "__main__":
    main()
