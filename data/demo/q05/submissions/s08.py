def calc_stats(nums):
    if not nums:
        return 0.0, 0.0, 0.0
    return sum(nums) / len(nums), max(nums), min(nums)
