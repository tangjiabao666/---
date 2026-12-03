# Evaluation Summary

## Run Info
- Command: `python -m codesim.evaluate --manifest data/demo/pairs.csv --out artifacts/eval --k 5 --min-features 3 --sensitivity-ks 3 7`
- Parameters: `k=5`, `min_features=3`, `selected_threshold=0.40`
- Python: `3.12.3` on `Linux-7.0.0-44-generic-x86_64-with-glibc2.39`
- Elapsed: `0.0542s`

## Dev Threshold Scan (Unmasked Baseline)
Selected threshold 0.40 on dev unmasked baseline: highest F1=0.7273 (16/22), FPR=0.7500 (6/8), FNR=0.0000 (0/8) (tie-break: higher F1 -> lower FPR -> higher threshold).

| Threshold | TP | FP | TN | FN | FPR | FNR | Precision | Recall | F1 |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 0.30 | 8 | 6 | 2 | 0 | 0.7500 (6/8) | 0.0000 (0/8) | 0.5714 (8/14) | 1.0000 (8/8) | 0.7273 (16/22) |
| 0.40 | 8 | 6 | 2 | 0 | 0.7500 (6/8) | 0.0000 (0/8) | 0.5714 (8/14) | 1.0000 (8/8) | 0.7273 (16/22) |
| 0.50 | 7 | 6 | 2 | 1 | 0.7500 (6/8) | 0.1250 (1/8) | 0.5385 (7/13) | 0.8750 (7/8) | 0.6667 (14/21) |
| 0.60 | 5 | 4 | 4 | 3 | 0.5000 (4/8) | 0.3750 (3/8) | 0.5556 (5/9) | 0.6250 (5/8) | 0.5882 (10/17) |
| 0.70 | 4 | 4 | 4 | 4 | 0.5000 (4/8) | 0.5000 (4/8) | 0.5000 (4/8) | 0.5000 (4/8) | 0.5000 (8/16) |
| 0.80 | 3 | 4 | 4 | 5 | 0.5000 (4/8) | 0.6250 (5/8) | 0.4286 (3/7) | 0.3750 (3/8) | 0.4000 (6/15) |
| 0.90 | 3 | 2 | 6 | 5 | 0.2500 (2/8) | 0.6250 (5/8) | 0.6000 (3/5) | 0.3750 (3/8) | 0.4615 (6/13) |

## Test Metrics
### All Scorable Pairs (Per Method)
| Method | Scorable | Unscorable | Pos Cov | Neg Cov | TP | FP | TN | FN | FPR | FNR | Precision | Recall | F1 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| unmasked | 24/24 | 0 | 1.0000 (12/12) | 1.0000 (12/12) | 12 | 9 | 3 | 0 | 0.7500 (9/12) | 0.0000 (0/12) | 0.5714 (12/21) | 1.0000 (12/12) | 0.7273 (24/33) |
| masked | 24/24 | 0 | 1.0000 (12/12) | 1.0000 (12/12) | 5 | 3 | 9 | 7 | 0.2500 (3/12) | 0.5833 (7/12) | 0.6250 (5/8) | 0.4167 (5/12) | 0.5000 (10/20) |

### Common Scorable Pairs (Both Methods Valid)
- Common scorable pairs: `24/24`
| Method | Scorable | Unscorable | Pos Cov | Neg Cov | TP | FP | TN | FN | FPR | FNR | Precision | Recall | F1 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| unmasked | 24/24 | 0 | 1.0000 (12/12) | 1.0000 (12/12) | 12 | 9 | 3 | 0 | 0.7500 (9/12) | 0.0000 (0/12) | 0.5714 (12/21) | 1.0000 (12/12) | 0.7273 (24/33) |
| masked | 24/24 | 0 | 1.0000 (12/12) | 1.0000 (12/12) | 5 | 3 | 9 | 7 | 0.2500 (3/12) | 0.5833 (7/12) | 0.6250 (5/8) | 0.4167 (5/12) | 0.5000 (10/20) |

### By Case Type (All Scorable)
| Case Type | Total | Method | Scorable | TP | FP | TN | FN | FPR | FNR | F1 |
|---|---:|---|---:|---:|---:|---:|---:|---:|---:|---:|
| rename_format | 6 | unmasked | 6 | 6 | 0 | 0 | 0 | NA (0/0) | 0.0000 (0/6) | 1.0000 (12/12) |
| rename_format | 6 | masked | 6 | 5 | 0 | 0 | 1 | NA (0/0) | 0.1667 (1/6) | 0.9091 (10/11) |
| shared_template | 6 | unmasked | 6 | 0 | 6 | 0 | 0 | 1.0000 (6/6) | NA (0/0) | 0.0000 (0/6) |
| shared_template | 6 | masked | 6 | 0 | 0 | 6 | 0 | 0.0000 (0/6) | NA (0/0) | NA (0/0) |
| short_idiom | 6 | unmasked | 6 | 0 | 3 | 3 | 0 | 0.5000 (3/6) | NA (0/0) | 0.0000 (0/3) |
| short_idiom | 6 | masked | 6 | 0 | 3 | 3 | 0 | 0.5000 (3/6) | NA (0/0) | 0.0000 (0/3) |
| structural_edit | 6 | unmasked | 6 | 6 | 0 | 0 | 0 | NA (0/0) | 0.0000 (0/6) | 1.0000 (12/12) |
| structural_edit | 6 | masked | 6 | 0 | 0 | 0 | 6 | NA (0/0) | 1.0000 (6/6) | 0.0000 (0/6) |

## Dev Sensitivity Check
| k | Selected Threshold | Best F1 | FPR | FNR |
|---:|---:|---:|---:|---:|
| 3 | 0.50 | 0.7273 (16/22) | 0.7500 (6/8) | 0.0000 (0/8) |
| 7 | 0.40 | 0.7273 (16/22) | 0.7500 (6/8) | 0.0000 (0/8) |

## Representative Case Studies
### False Positive Case
- Selection basis: `error`
- Pair: `q03` `s01` vs `s04` (label=`0`, case_type=`shared_template`)
- Paths: `q03/submissions/s01.py` | `q03/submissions/s04.py` | template=`q03/template.py`
- Unmasked: status=`ok`, score=`0.4800`, decision=`flagged`, windows=`L:202, R:168, shared:120`
- Unmasked evidence: L1-1<->R1-1; L1-2<->R1-2; L2-2<->R2-2; L2-3<->R2-3; L3-3<->R3-3
- Masked: status=`ok`, score=`0.0845`, decision=`clear`, windows=`L:94, R:60, shared:12`
- Masked evidence: L15-17<->R15-17; L21-22<->R18-19; L22-22<->R19-19; L22-23<->R26-27; L26-27<->R19-20

### False Negative Case
- Selection basis: `error`
- Pair: `q03` `s01` vs `s03` (label=`1`, case_type=`structural_edit`)
- Paths: `q03/submissions/s01.py` | `q03/submissions/s03.py` | template=`q03/template.py`
- Unmasked: status=`ok`, score=`0.5233`, decision=`flagged`, windows=`L:202, R:191, shared:135`
- Unmasked evidence: L1-1<->R1-1; L1-2<->R1-2; L2-2<->R2-2; L2-3<->R2-3; L3-3<->R3-3
- Masked: status=`ok`, score=`0.1800`, decision=`clear`, windows=`L:94, R:83, shared:27`
- Masked evidence: L15-17<->R15-17; L20-20<->R27-27; L20-20<->R25-25; L20-21<->R21-22; L21-21<->R27-27
