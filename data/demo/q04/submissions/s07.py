def group(words):
    d = {}
    for w in words:
        k = "".join(sorted(w))
        d.setdefault(k, []).append(w)
    return list(d.values())
