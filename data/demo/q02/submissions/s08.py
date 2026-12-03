def unique_order(arr):
    used = set()
    ans = []
    for v in arr:
        if v not in used:
            used.add(v)
            ans.append(v)
    return ans
