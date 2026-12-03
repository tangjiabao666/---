def clean_words(raw_text):
    words = []
    for tok in raw_text.split():
        w = tok.strip().lower()
        if w.isalpha():
            words.append(w)
    return words

def format_groups(groups):
    sorted_groups = [sorted(g) for g in groups]
    sorted_groups.sort(key=lambda g: (len(g), g[0] if g else ""))
    return [" ".join(g) for g in sorted_groups]

from collections import defaultdict

def _signature(word):
    counts = [0] * 26
    for ch in word:
        counts[ord(ch) - ord("a")] += 1
    return tuple(counts)

def group_anagrams(words):
    table = defaultdict(list)
    for item in words:
        table[_signature(item)].append(item)
    return list(table.values())
