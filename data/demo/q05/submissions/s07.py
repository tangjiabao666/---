def grade_stats(scores):
    if not scores:
        return 0.0, 0.0, 0.0
    return sum(scores) / len(scores), max(scores), min(scores)
