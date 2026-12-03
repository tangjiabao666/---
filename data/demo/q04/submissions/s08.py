def cluster_words(items):
    mp = {}
    for s in items:
        key = "".join(sorted(s))
        mp.setdefault(key, []).append(s)
    return list(mp.values())
