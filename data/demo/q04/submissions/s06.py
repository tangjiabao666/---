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

def group_anagrams(words):
    annotated = sorted(("".join(sorted(w)), w) for w in words)
    res = []
    prev = None
    for sig, w in annotated:
        if sig != prev:
            res.append([w])
            prev = sig
        else:
            res[-1].append(w)
    return res
