"""Evaluation pipeline for code similarity detection and false-positive analysis.

Loads labeled pair manifests, validates split isolation and pair uniqueness,
runs unmasked and template-masked comparisons via ``codesim.engine``, selects a
threshold on the ``dev`` split, evaluates ``test`` metrics under both
all-scorable and common-scorable protocols, and exports ``scores.csv``,
``metrics.json``, and ``summary.md``.

All runtime dependencies belong strictly to the Python 3.11 standard library.
"""

from __future__ import annotations

import argparse
import csv
import json
import platform
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Sequence

from codesim.engine import (
    InputError,
    MethodResult,
    PairComparison,
    Prepared,
    compare,
    prepare,
)

CANDIDATE_THRESHOLDS: tuple[float, ...] = (0.30, 0.40, 0.50, 0.60, 0.70, 0.80, 0.90)
REQUIRED_COLUMNS: tuple[str, ...] = (
    "split",
    "assignment_id",
    "left_path",
    "right_path",
    "template_path",
    "label",
    "case_type",
)
VALID_SPLITS: frozenset[str] = frozenset({"dev", "test"})


class ManifestError(ValueError):
    """Raised when a manifest CSV violates schema, path, or split rules."""


@dataclass(frozen=True)
class ManifestRow:
    """Validated single row from ``pairs.csv``."""

    split: str
    assignment_id: str
    left_path: str
    right_path: str
    template_path: str
    label: int
    case_type: str
    left_abs: Path
    right_abs: Path
    template_abs: Path | None


@dataclass(frozen=True)
class ScoredPair:
    """Comparison outputs for a single manifest pair."""

    row: ManifestRow
    unmasked: MethodResult
    masked: MethodResult


def _validate_positive_int(value: int, name: str) -> None:
    if isinstance(value, bool) or not isinstance(value, int) or value < 1:
        raise ValueError(f"{name} must be an integer >= 1, got {value!r}")


def _resolve_submission_path(
    base_dir: Path,
    rel_path: str,
    assignment_id: str,
    side: str,
    row_num: int,
) -> Path:
    if not rel_path:
        raise ManifestError(f"Row {row_num}: {side}_path must not be empty")
    expected_dir = (base_dir / assignment_id / "submissions").resolve()
    resolved = (base_dir / rel_path).resolve()
    if resolved.parent != expected_dir or resolved.suffix != ".py":
        raise ManifestError(
            f"Row {row_num}: {side}_path '{rel_path}' must be a .py file directly "
            f"inside '{assignment_id}/submissions/'"
        )
    return resolved


def load_manifest(manifest_path: Path) -> list[ManifestRow]:
    """Load and strictly validate a labeled pair manifest CSV."""
    path = Path(manifest_path)
    if not path.is_file():
        raise ManifestError(f"Manifest file not found: {path}")

    base_dir = path.parent.resolve()
    try:
        with path.open("r", encoding="utf-8", newline="") as fh:
            reader = csv.DictReader(fh)
            if reader.fieldnames is None:
                raise ManifestError(f"Manifest CSV is empty: {path}")
            missing_cols = [c for c in REQUIRED_COLUMNS if c not in reader.fieldnames]
            if missing_cols:
                raise ManifestError(
                    f"Manifest missing required columns: {', '.join(missing_cols)}"
                )

            rows: list[ManifestRow] = []
            assignment_splits: dict[str, str] = {}
            assignment_templates: dict[str, Path | None] = {}
            seen_pairs: set[frozenset[Path]] = set()

            for row_num, raw in enumerate(reader, start=2):
                split = (raw.get("split") or "").strip()
                if split not in VALID_SPLITS:
                    raise ManifestError(
                        f"Row {row_num}: invalid split {split!r}; expected 'dev' or 'test'"
                    )

                assignment_id = (raw.get("assignment_id") or "").strip()
                if not assignment_id:
                    raise ManifestError(f"Row {row_num}: assignment_id must not be empty")

                case_type = (raw.get("case_type") or "").strip()
                if not case_type:
                    raise ManifestError(f"Row {row_num}: case_type must not be empty")

                label_str = (raw.get("label") or "").strip()
                if label_str not in ("0", "1"):
                    raise ManifestError(
                        f"Row {row_num}: label must be '0' or '1', got {label_str!r}"
                    )
                label = int(label_str)

                left_rel = (raw.get("left_path") or "").strip()
                right_rel = (raw.get("right_path") or "").strip()
                template_rel = (raw.get("template_path") or "").strip()

                left_abs = _resolve_submission_path(
                    base_dir, left_rel, assignment_id, "left", row_num
                )
                right_abs = _resolve_submission_path(
                    base_dir, right_rel, assignment_id, "right", row_num
                )

                if left_abs == right_abs:
                    raise ManifestError(
                        f"Row {row_num}: self-comparison is not allowed ({left_rel})"
                    )

                pair_key = frozenset((left_abs, right_abs))
                if pair_key in seen_pairs:
                    raise ManifestError(
                        f"Row {row_num}: duplicate unordered pair "
                        f"({left_rel}, {right_rel})"
                    )
                seen_pairs.add(pair_key)

                template_abs: Path | None = None
                if template_rel:
                    template_abs = (base_dir / template_rel).resolve()

                prev_split = assignment_splits.get(assignment_id)
                if prev_split is not None and prev_split != split:
                    raise ManifestError(
                        f"Row {row_num}: assignment '{assignment_id}' appears in "
                        f"both '{prev_split}' and '{split}' splits"
                    )
                assignment_splits[assignment_id] = split

                if assignment_id in assignment_templates:
                    if assignment_templates[assignment_id] != template_abs:
                        raise ManifestError(
                            f"Row {row_num}: inconsistent template_path for "
                            f"assignment '{assignment_id}'"
                        )
                else:
                    assignment_templates[assignment_id] = template_abs

                rows.append(
                    ManifestRow(
                        split=split,
                        assignment_id=assignment_id,
                        left_path=left_rel,
                        right_path=right_rel,
                        template_path=template_rel,
                        label=label,
                        case_type=case_type,
                        left_abs=left_abs,
                        right_abs=right_abs,
                        template_abs=template_abs,
                    )
                )
    except UnicodeDecodeError as exc:
        raise ManifestError(f"Manifest is not valid UTF-8: {exc}") from exc
    except OSError as exc:
        raise ManifestError(f"Failed to read manifest: {exc}") from exc

    if not rows:
        raise ManifestError(f"Manifest contains no data rows: {path}")
    return rows


def score_manifest(
    rows: Sequence[ManifestRow],
    *,
    k: int = 5,
    min_features: int = 3,
    prepare_fn: Callable[..., Prepared] = prepare,
    compare_fn: Callable[..., PairComparison] = compare,
) -> list[ScoredPair]:
    """Prepare unique files once and score all manifest pairs."""
    _validate_positive_int(k, "k")
    _validate_positive_int(min_features, "min_features")

    cache: dict[Path, Prepared] = {}

    def _get_prepared(file_path: Path) -> Prepared:
        cached = cache.get(file_path)
        if cached is None:
            cached = prepare_fn(file_path, k=k)
            cache[file_path] = cached
        return cached

    scored: list[ScoredPair] = []
    for row in rows:
        left_prep = _get_prepared(row.left_abs)
        right_prep = _get_prepared(row.right_abs)
        tpl_prep = _get_prepared(row.template_abs) if row.template_abs else None
        comparison = compare_fn(
            left_prep,
            right_prep,
            template=tpl_prep,
            min_features=min_features,
        )
        scored.append(
            ScoredPair(
                row=row,
                unmasked=comparison.unmasked,
                masked=comparison.masked,
            )
        )
    return scored


def _extract_label_and_score(record: Any, method: str) -> tuple[int, float | None]:
    if isinstance(record, ScoredPair):
        label = record.row.label
        result = getattr(record, method)
        return label, result.score
    if isinstance(record, dict):
        label = int(record["label"])
        if method in record and isinstance(record[method], MethodResult):
            return label, record[method].score
        if f"{method}_score" in record:
            return label, record[f"{method}_score"]
        return label, record.get("score")
    label = int(getattr(record, "label"))
    result = getattr(record, method)
    return label, result.score


def _safe_ratio(num: int, den: int) -> float | None:
    if den == 0:
        return None
    return num / den


def _fraction_str(num: int, den: int) -> str:
    return f"{num}/{den}"


def _format_ratio(val: float | None, num: int, den: int) -> str:
    if val is None:
        return f"NA ({num}/{den})"
    return f"{val:.4f} ({num}/{den})"


def compute_confusion_metrics(
    records: Sequence[Any],
    *,
    method: str,
    threshold: float,
) -> dict[str, Any]:
    """Compute confusion matrix, rates, and scorable coverage for a set of pairs."""
    total = len(records)
    total_pos = 0
    total_neg = 0
    scorable_pos = 0
    scorable_neg = 0
    unscorable_pos = 0
    unscorable_neg = 0
    tp = fp = tn = fn = 0

    for rec in records:
        label, score = _extract_label_and_score(rec, method)
        if label == 1:
            total_pos += 1
        else:
            total_neg += 1

        if score is None:
            if label == 1:
                unscorable_pos += 1
            else:
                unscorable_neg += 1
            continue

        if label == 1:
            scorable_pos += 1
        else:
            scorable_neg += 1

        pred = 1 if score >= threshold else 0
        if label == 1 and pred == 1:
            tp += 1
        elif label == 0 and pred == 1:
            fp += 1
        elif label == 0 and pred == 0:
            tn += 1
        else:
            fn += 1

    scorable = scorable_pos + scorable_neg
    unscorable = unscorable_pos + unscorable_neg

    fpr = _safe_ratio(fp, fp + tn)
    fnr = _safe_ratio(fn, fn + tp)
    precision = _safe_ratio(tp, tp + fp)
    recall = _safe_ratio(tp, tp + fn)
    f1 = _safe_ratio(2 * tp, 2 * tp + fp + fn)

    pos_cov = _safe_ratio(scorable_pos, total_pos)
    neg_cov = _safe_ratio(scorable_neg, total_neg)
    all_cov = _safe_ratio(scorable, total)

    return {
        "threshold": threshold,
        "total_pairs": total,
        "total_pos": total_pos,
        "total_neg": total_neg,
        "scorable": scorable,
        "scorable_pos": scorable_pos,
        "scorable_neg": scorable_neg,
        "unscorable": unscorable,
        "unscorable_pos": unscorable_pos,
        "unscorable_neg": unscorable_neg,
        "positive_coverage": pos_cov,
        "positive_coverage_fraction": _fraction_str(scorable_pos, total_pos),
        "negative_coverage": neg_cov,
        "negative_coverage_fraction": _fraction_str(scorable_neg, total_neg),
        "overall_coverage": all_cov,
        "overall_coverage_fraction": _fraction_str(scorable, total),
        "tp": tp,
        "fp": fp,
        "tn": tn,
        "fn": fn,
        "fpr": fpr,
        "fpr_fraction": _fraction_str(fp, fp + tn),
        "fnr": fnr,
        "fnr_fraction": _fraction_str(fn, fn + tp),
        "precision": precision,
        "precision_fraction": _fraction_str(tp, tp + fp),
        "recall": recall,
        "recall_fraction": _fraction_str(tp, tp + fn),
        "f1": f1,
        "f1_fraction": _fraction_str(2 * tp, 2 * tp + fp + fn),
    }


def select_threshold(
    dev_pairs: Sequence[ScoredPair],
    candidate_thresholds: Sequence[float] = CANDIDATE_THRESHOLDS,
) -> tuple[float, list[dict[str, Any]], str]:
    """Select the best threshold on the dev split using unmasked F1, then FPR, then higher threshold."""
    if not dev_pairs:
        raise ManifestError("Dev split is empty; cannot select threshold")

    scorable_labels = {
        p.row.label for p in dev_pairs if p.unmasked.score is not None
    }
    if 1 not in scorable_labels or 0 not in scorable_labels:
        raise ManifestError(
            "Dev split unmasked scorable pairs must cover both positive (1) and negative (0) classes"
        )

    table: list[dict[str, Any]] = []
    for thr in candidate_thresholds:
        metrics = compute_confusion_metrics(dev_pairs, method="unmasked", threshold=thr)
        table.append(metrics)

    best = max(
        table,
        key=lambda m: (
            m["f1"] if m["f1"] is not None else -1.0,
            -(m["fpr"] if m["fpr"] is not None else 1.0),
            m["threshold"],
        ),
    )
    selected = float(best["threshold"])
    reason = (
        f"Selected threshold {selected:.2f} on dev unmasked baseline: "
        f"highest F1={_format_ratio(best['f1'], 2 * best['tp'], 2 * best['tp'] + best['fp'] + best['fn'])}, "
        f"FPR={_format_ratio(best['fpr'], best['fp'], best['fp'] + best['tn'])}, "
        f"FNR={_format_ratio(best['fnr'], best['fn'], best['fn'] + best['tp'])} "
        f"(tie-break: higher F1 -> lower FPR -> higher threshold)."
    )
    return selected, table, reason


def evaluate_test_split(
    test_pairs: Sequence[ScoredPair],
    threshold: float,
) -> dict[str, Any]:
    """Evaluate test split under all-scorable, common-scorable, and per-case-type views."""
    all_scorable = {
        "unmasked": compute_confusion_metrics(
            test_pairs, method="unmasked", threshold=threshold
        ),
        "masked": compute_confusion_metrics(
            test_pairs, method="masked", threshold=threshold
        ),
    }

    common_pairs = [
        p
        for p in test_pairs
        if p.unmasked.score is not None and p.masked.score is not None
    ]
    common_scorable = {
        "total_test_pairs": len(test_pairs),
        "common_pair_count": len(common_pairs),
        "unmasked": compute_confusion_metrics(
            common_pairs, method="unmasked", threshold=threshold
        ),
        "masked": compute_confusion_metrics(
            common_pairs, method="masked", threshold=threshold
        ),
    }

    case_types = sorted({p.row.case_type for p in test_pairs})
    by_case_type: dict[str, Any] = {}
    for ct in case_types:
        group = [p for p in test_pairs if p.row.case_type == ct]
        group_common = [
            p
            for p in group
            if p.unmasked.score is not None and p.masked.score is not None
        ]
        by_case_type[ct] = {
            "total_pairs": len(group),
            "common_pair_count": len(group_common),
            "all_scorable": {
                "unmasked": compute_confusion_metrics(
                    group, method="unmasked", threshold=threshold
                ),
                "masked": compute_confusion_metrics(
                    group, method="masked", threshold=threshold
                ),
            },
            "common_scorable": {
                "unmasked": compute_confusion_metrics(
                    group_common, method="unmasked", threshold=threshold
                ),
                "masked": compute_confusion_metrics(
                    group_common, method="masked", threshold=threshold
                ),
            },
        }

    return {
        "all_scorable": all_scorable,
        "common_scorable": common_scorable,
        "by_case_type": by_case_type,
    }


def _write_scores_csv(
    out_path: Path,
    pairs: Sequence[ScoredPair],
    threshold: float,
) -> None:
    fieldnames = [
        "split",
        "assignment_id",
        "left_id",
        "right_id",
        "left_path",
        "right_path",
        "template_path",
        "label",
        "case_type",
        "threshold",
        "unmasked_status",
        "unmasked_score",
        "unmasked_flagged",
        "unmasked_left_features",
        "unmasked_right_features",
        "unmasked_shared_features",
        "masked_status",
        "masked_score",
        "masked_flagged",
        "masked_left_features",
        "masked_right_features",
        "masked_shared_features",
    ]
    with out_path.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=fieldnames)
        writer.writeheader()
        for p in pairs:
            r = p.row
            u = p.unmasked
            m = p.masked
            u_score = "" if u.score is None else repr(u.score)
            u_flag = "" if u.score is None else ("1" if u.score >= threshold else "0")
            m_score = "" if m.score is None else repr(m.score)
            m_flag = "" if m.score is None else ("1" if m.score >= threshold else "0")
            writer.writerow(
                {
                    "split": r.split,
                    "assignment_id": r.assignment_id,
                    "left_id": Path(r.left_path).stem,
                    "right_id": Path(r.right_path).stem,
                    "left_path": r.left_path,
                    "right_path": r.right_path,
                    "template_path": r.template_path,
                    "label": r.label,
                    "case_type": r.case_type,
                    "threshold": f"{threshold:.2f}",
                    "unmasked_status": u.status,
                    "unmasked_score": u_score,
                    "unmasked_flagged": u_flag,
                    "unmasked_left_features": u.left_features,
                    "unmasked_right_features": u.right_features,
                    "unmasked_shared_features": u.shared_features,
                    "masked_status": m.status,
                    "masked_score": m_score,
                    "masked_flagged": m_flag,
                    "masked_left_features": m.left_features,
                    "masked_right_features": m.right_features,
                    "masked_shared_features": m.shared_features,
                }
            )


def _format_evidence_lines(result: MethodResult) -> str:
    if not result.evidence:
        return "none"
    spans = [
        f"L{ev.left_lines[0]}-{ev.left_lines[1]}<->R{ev.right_lines[0]}-{ev.right_lines[1]}"
        for ev in result.evidence
    ]
    return "; ".join(spans)


def _pick_case_study(
    test_pairs: Sequence[ScoredPair],
    threshold: float,
    *,
    kind: str,
) -> tuple[str, ScoredPair | None]:
    """Pick a representative FP or FN case (or boundary/insufficient fallback)."""
    target_label = 0 if kind == "fp" else 1
    preferred_case = "shared_template" if kind == "fp" else "structural_edit"

    if kind == "fp":
        errors = [
            p
            for p in test_pairs
            if p.row.label == 0
            and (
                (p.unmasked.score is not None and p.unmasked.score >= threshold)
                or (p.masked.score is not None and p.masked.score >= threshold)
            )
        ]
    else:
        errors = [
            p
            for p in test_pairs
            if p.row.label == 1
            and (
                (p.unmasked.score is not None and p.unmasked.score < threshold)
                or (p.masked.score is not None and p.masked.score < threshold)
            )
        ]

    if errors:
        errors.sort(
            key=lambda p: (
                0 if p.row.case_type == preferred_case else 1,
                p.row.assignment_id,
                p.row.left_path,
                p.row.right_path,
            )
        )
        return ("error", errors[0])

    scorable_class = [
        p
        for p in test_pairs
        if p.row.label == target_label
        and (p.unmasked.score is not None or p.masked.score is not None)
    ]
    if scorable_class:
        scorable_class.sort(
            key=lambda p: (
                abs(
                    (
                        p.masked.score
                        if p.masked.score is not None
                        else p.unmasked.score  # type: ignore[operator]
                    )
                    - threshold
                ),
                p.row.assignment_id,
                p.row.left_path,
            )
        )
        return ("boundary", scorable_class[0])

    insufficient = [p for p in test_pairs if p.row.label == target_label]
    if insufficient:
        return ("insufficient", insufficient[0])
    return ("none", None)


def _render_case_block(title: str, status: str, pair: ScoredPair | None, threshold: float) -> list[str]:
    lines = [f"### {title}"]
    if pair is None:
        lines.append("- No matching pairs in test split.")
        return lines

    r = pair.row
    u = pair.unmasked
    m = pair.masked
    u_score = "NA" if u.score is None else f"{u.score:.4f}"
    m_score = "NA" if m.score is None else f"{m.score:.4f}"
    u_pred = "NA" if u.score is None else ("flagged" if u.score >= threshold else "clear")
    m_pred = "NA" if m.score is None else ("flagged" if m.score >= threshold else "clear")

    lines.extend(
        [
            f"- Selection basis: `{status}`",
            f"- Pair: `{r.assignment_id}` `{Path(r.left_path).stem}` vs `{Path(r.right_path).stem}` (label=`{r.label}`, case_type=`{r.case_type}`)",
            f"- Paths: `{r.left_path}` | `{r.right_path}` | template=`{r.template_path or 'None'}`",
            f"- Unmasked: status=`{u.status}`, score=`{u_score}`, decision=`{u_pred}`, windows=`L:{u.left_features}, R:{u.right_features}, shared:{u.shared_features}`",
            f"- Unmasked evidence: {_format_evidence_lines(u)}",
            f"- Masked: status=`{m.status}`, score=`{m_score}`, decision=`{m_pred}`, windows=`L:{m.left_features}, R:{m.right_features}, shared:{m.shared_features}`",
            f"- Masked evidence: {_format_evidence_lines(m)}",
        ]
    )
    return lines


def _write_summary_md(
    out_path: Path,
    *,
    command: str,
    k: int,
    min_features: int,
    selected_threshold: float,
    selection_reason: str,
    dev_table: Sequence[dict[str, Any]],
    test_metrics: dict[str, Any],
    test_pairs: Sequence[ScoredPair],
    sensitivity: list[dict[str, Any]] | None,
    elapsed_sec: float,
) -> None:
    lines: list[str] = [
        "# Evaluation Summary",
        "",
        "## Run Info",
        f"- Command: `{command}`",
        f"- Parameters: `k={k}`, `min_features={min_features}`, `selected_threshold={selected_threshold:.2f}`",
        f"- Python: `{platform.python_version()}` on `{platform.platform()}`",
        f"- Elapsed: `{elapsed_sec:.4f}s`",
        "",
        "## Dev Threshold Scan (Unmasked Baseline)",
        selection_reason,
        "",
        "| Threshold | TP | FP | TN | FN | FPR | FNR | Precision | Recall | F1 |",
        "|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for m in dev_table:
        lines.append(
            "| {thr:.2f} | {tp} | {fp} | {tn} | {fn} | {fpr} | {fnr} | {prec} | {rec} | {f1} |".format(
                thr=m["threshold"],
                tp=m["tp"],
                fp=m["fp"],
                tn=m["tn"],
                fn=m["fn"],
                fpr=_format_ratio(m["fpr"], m["fp"], m["fp"] + m["tn"]),
                fnr=_format_ratio(m["fnr"], m["fn"], m["fn"] + m["tp"]),
                prec=_format_ratio(m["precision"], m["tp"], m["tp"] + m["fp"]),
                rec=_format_ratio(m["recall"], m["tp"], m["tp"] + m["fn"]),
                f1=_format_ratio(m["f1"], 2 * m["tp"], 2 * m["tp"] + m["fp"] + m["fn"]),
            )
        )

    lines.extend(["", "## Test Metrics"])
    for view_name, view_label in (
        ("all_scorable", "All Scorable Pairs (Per Method)"),
        ("common_scorable", "Common Scorable Pairs (Both Methods Valid)"),
    ):
        view = test_metrics[view_name]
        lines.append(f"### {view_label}")
        if view_name == "common_scorable":
            lines.append(
                f"- Common scorable pairs: `{view['common_pair_count']}/{view['total_test_pairs']}`"
            )
        lines.extend(
            [
                "| Method | Scorable | Unscorable | Pos Cov | Neg Cov | TP | FP | TN | FN | FPR | FNR | Precision | Recall | F1 |",
                "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
            ]
        )
        for method in ("unmasked", "masked"):
            m = view[method]
            lines.append(
                "| {method} | {sc}/{tot} | {un} | {pcov} | {ncov} | {tp} | {fp} | {tn} | {fn} | {fpr} | {fnr} | {prec} | {rec} | {f1} |".format(
                    method=method,
                    sc=m["scorable"],
                    tot=m["total_pairs"],
                    un=m["unscorable"],
                    pcov=_format_ratio(m["positive_coverage"], m["scorable_pos"], m["total_pos"]),
                    ncov=_format_ratio(m["negative_coverage"], m["scorable_neg"], m["total_neg"]),
                    tp=m["tp"],
                    fp=m["fp"],
                    tn=m["tn"],
                    fn=m["fn"],
                    fpr=_format_ratio(m["fpr"], m["fp"], m["fp"] + m["tn"]),
                    fnr=_format_ratio(m["fnr"], m["fn"], m["fn"] + m["tp"]),
                    prec=_format_ratio(m["precision"], m["tp"], m["tp"] + m["fp"]),
                    rec=_format_ratio(m["recall"], m["tp"], m["tp"] + m["fn"]),
                    f1=_format_ratio(m["f1"], 2 * m["tp"], 2 * m["tp"] + m["fp"] + m["fn"]),
                )
            )
        lines.append("")

    lines.extend(
        [
            "### By Case Type (All Scorable)",
            "| Case Type | Total | Method | Scorable | TP | FP | TN | FN | FPR | FNR | F1 |",
            "|---|---:|---|---:|---:|---:|---:|---:|---:|---:|---:|",
        ]
    )
    for ct, group in test_metrics["by_case_type"].items():
        for method in ("unmasked", "masked"):
            m = group["all_scorable"][method]
            lines.append(
                "| {ct} | {tot} | {method} | {sc} | {tp} | {fp} | {tn} | {fn} | {fpr} | {fnr} | {f1} |".format(
                    ct=ct,
                    tot=group["total_pairs"],
                    method=method,
                    sc=m["scorable"],
                    tp=m["tp"],
                    fp=m["fp"],
                    tn=m["tn"],
                    fn=m["fn"],
                    fpr=_format_ratio(m["fpr"], m["fp"], m["fp"] + m["tn"]),
                    fnr=_format_ratio(m["fnr"], m["fn"], m["fn"] + m["tp"]),
                    f1=_format_ratio(m["f1"], 2 * m["tp"], 2 * m["tp"] + m["fp"] + m["fn"]),
                )
            )

    if sensitivity:
        lines.extend(
            [
                "",
                "## Dev Sensitivity Check",
                "| k | Selected Threshold | Best F1 | FPR | FNR |",
                "|---:|---:|---:|---:|---:|",
            ]
        )
        for item in sensitivity:
            bm = item["best_metrics"]
            lines.append(
                "| {k} | {thr:.2f} | {f1} | {fpr} | {fnr} |".format(
                    k=item["k"],
                    thr=item["selected_threshold"],
                    f1=_format_ratio(bm["f1"], 2 * bm["tp"], 2 * bm["tp"] + bm["fp"] + bm["fn"]),
                    fpr=_format_ratio(bm["fpr"], bm["fp"], bm["fp"] + bm["tn"]),
                    fnr=_format_ratio(bm["fnr"], bm["fn"], bm["fn"] + bm["tp"]),
                )
            )

    fp_status, fp_pair = _pick_case_study(test_pairs, selected_threshold, kind="fp")
    fn_status, fn_pair = _pick_case_study(test_pairs, selected_threshold, kind="fn")
    lines.extend(["", "## Representative Case Studies"])
    lines.extend(_render_case_block("False Positive Case", fp_status, fp_pair, selected_threshold))
    lines.append("")
    lines.extend(_render_case_block("False Negative Case", fn_status, fn_pair, selected_threshold))
    lines.append("")

    out_path.write_text("\n".join(lines), encoding="utf-8")


def run_evaluation(
    manifest_path: Path,
    out_dir: Path,
    *,
    k: int = 5,
    min_features: int = 3,
    sensitivity_ks: Sequence[int] | None = None,
    command_str: str = "",
) -> dict[str, Any]:
    """Run the full evaluation pipeline and write all artifacts to ``out_dir``."""
    t0 = time.perf_counter()
    rows = load_manifest(manifest_path)
    scored = score_manifest(rows, k=k, min_features=min_features)

    dev_pairs = [p for p in scored if p.row.split == "dev"]
    test_pairs = [p for p in scored if p.row.split == "test"]
    if not test_pairs:
        raise ManifestError("Test split is empty; cannot evaluate test metrics")

    selected_threshold, dev_table, selection_reason = select_threshold(dev_pairs)
    test_metrics = evaluate_test_split(test_pairs, selected_threshold)

    sensitivity_results: list[dict[str, Any]] | None = None
    if sensitivity_ks:
        dev_rows = [r for r in rows if r.split == "dev"]
        sensitivity_results = []
        for sk in sensitivity_ks:
            s_scored = score_manifest(dev_rows, k=sk, min_features=min_features)
            s_thr, s_table, _ = select_threshold(s_scored)
            best_m = next(m for m in s_table if m["threshold"] == s_thr)
            sensitivity_results.append(
                {
                    "k": sk,
                    "selected_threshold": s_thr,
                    "best_metrics": best_m,
                }
            )

    elapsed_sec = time.perf_counter() - t0
    out_dir.mkdir(parents=True, exist_ok=True)

    _write_scores_csv(out_dir / "scores.csv", scored, selected_threshold)

    metrics_payload: dict[str, Any] = {
        "config": {
            "manifest": str(manifest_path),
            "k": k,
            "min_features": min_features,
            "selected_threshold": selected_threshold,
            "selection_reason": selection_reason,
        },
        "dev_threshold_scan": dev_table,
        "test_metrics": test_metrics,
        "dev_sensitivity": sensitivity_results,
        "runtime": {
            "python_version": platform.python_version(),
            "platform": platform.platform(),
            "elapsed_seconds": round(elapsed_sec, 6),
        },
    }
    (out_dir / "metrics.json").write_text(
        json.dumps(metrics_payload, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )

    _write_summary_md(
        out_dir / "summary.md",
        command=command_str or f"python -m codesim.evaluate --manifest {manifest_path} --out {out_dir} --k {k} --min-features {min_features}",
        k=k,
        min_features=min_features,
        selected_threshold=selected_threshold,
        selection_reason=selection_reason,
        dev_table=dev_table,
        test_metrics=test_metrics,
        test_pairs=test_pairs,
        sensitivity=sensitivity_results,
        elapsed_sec=elapsed_sec,
    )
    return metrics_payload


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m codesim.evaluate",
        description="Evaluate unmasked and template-masked similarity detection on a labeled manifest.",
    )
    parser.add_argument(
        "--manifest",
        type=Path,
        required=True,
        help="Path to labeled pairs.csv manifest.",
    )
    parser.add_argument(
        "--out",
        type=Path,
        required=True,
        help="Output directory for scores.csv, metrics.json, and summary.md.",
    )
    parser.add_argument(
        "--k",
        type=int,
        default=5,
        help="Sliding k-gram window size (>= 1, default: 5).",
    )
    parser.add_argument(
        "--min-features",
        type=int,
        default=3,
        help="Minimum distinct windows required on each side (>= 1, default: 3).",
    )
    parser.add_argument(
        "--sensitivity-ks",
        type=int,
        nargs="+",
        default=None,
        help="Optional k values for dev-split sensitivity check (e.g. --sensitivity-ks 3 7).",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entry point for ``python -m codesim.evaluate``."""
    parser = _build_parser()
    try:
        args = parser.parse_args(list(argv) if argv is not None else None)
    except SystemExit as exc:
        return int(exc.code) if isinstance(exc.code, int) else 2

    try:
        _validate_positive_int(args.k, "k")
        _validate_positive_int(args.min_features, "min_features")
        if args.sensitivity_ks:
            for sk in args.sensitivity_ks:
                _validate_positive_int(sk, "sensitivity-ks")

        cmd_parts = ["python -m codesim.evaluate"]
        if argv is not None:
            cmd_parts.extend(argv)
        else:
            cmd_parts.extend(sys.argv[1:])

        run_evaluation(
            args.manifest,
            args.out,
            k=args.k,
            min_features=args.min_features,
            sensitivity_ks=args.sensitivity_ks,
            command_str=" ".join(cmd_parts),
        )
    except (ManifestError, InputError, ValueError, OSError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
