def count_items(seq):
    res = {}
    for x in seq:
        res[x] = res.get(x, 0) + 1
    return sorted(res.items())
