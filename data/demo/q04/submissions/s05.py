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

def group_anagrams(items):
    clusters = []
    sigs = []
    for s in items:
        cur = sorted(s)
        found = False
        for idx, ref in enumerate(sigs):
            if ref == cur:
                clusters[idx].append(s)
                found = True
                break
        if not found:
            sigs.append(cur)
            clusters.append([s])
    return clusters
