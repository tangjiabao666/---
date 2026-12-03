def merge(iv):
    iv.sort()
    res = []
    for s, e in iv:
        if not res or res[-1][1] < s:
            res.append([s, e])
        else:
            res[-1][1] = max(res[-1][1], e)
    return res
