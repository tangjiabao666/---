"""Unit and integration tests for ``codesim.evaluate``."""

from __future__ import annotations

import csv
import json
import tempfile
import unittest
from pathlib import Path

from codesim.engine import MethodResult
from codesim.evaluate import (
    ManifestError,
    ManifestRow,
    ScoredPair,
    compute_confusion_metrics,
    evaluate_test_split,
    load_manifest,
    main,
    select_threshold,
)


def _make_method(status: str, score: float | None, left_f: int = 5, right_f: int = 5, shared_f: int = 3) -> MethodResult:
    return MethodResult(
        status=status,
        score=score,
        left_features=left_f,
        right_features=right_f,
        shared_features=shared_f,
        evidence=[],
    )


def _make_scored_pair(
    split: str,
    assignment_id: str,
    left_name: str,
    right_name: str,
    label: int,
    case_type: str,
    u_score: float | None,
    m_score: float | None,
) -> ScoredPair:
    row = ManifestRow(
        split=split,
        assignment_id=assignment_id,
        left_path=f"{assignment_id}/submissions/{left_name}.py",
        right_path=f"{assignment_id}/submissions/{right_name}.py",
        template_path=f"{assignment_id}/template.py",
        label=label,
        case_type=case_type,
        left_abs=Path(f"/tmp/{assignment_id}/submissions/{left_name}.py"),
        right_abs=Path(f"/tmp/{assignment_id}/submissions/{right_name}.py"),
        template_abs=Path(f"/tmp/{assignment_id}/template.py"),
    )
    u_res = _make_method("ok" if u_score is not None else "insufficient_features", u_score)
    m_res = _make_method("ok" if m_score is not None else "insufficient_features", m_score)
    return ScoredPair(row=row, unmasked=u_res, masked=m_res)


class EvaluateUnitTests(unittest.TestCase):
    def test_hand_table_confusion_metrics_and_coverage(self) -> None:
        records = [
            {"label": 1, "score": 0.80},  # TP
            {"label": 1, "score": 0.40},  # FN
            {"label": 1, "score": None},  # unscorable pos
            {"label": 0, "score": 0.70},  # FP
            {"label": 0, "score": 0.20},  # TN
            {"label": 0, "score": None},  # unscorable neg
        ]
        m = compute_confusion_metrics(records, method="unmasked", threshold=0.60)
        self.assertEqual(m["total_pairs"], 6)
        self.assertEqual(m["scorable"], 4)
        self.assertEqual(m["unscorable"], 2)
        self.assertEqual(m["tp"], 1)
        self.assertEqual(m["fp"], 1)
        self.assertEqual(m["tn"], 1)
        self.assertEqual(m["fn"], 1)
        self.assertAlmostEqual(m["fpr"], 0.5)
        self.assertAlmostEqual(m["fnr"], 0.5)
        self.assertAlmostEqual(m["precision"], 0.5)
        self.assertAlmostEqual(m["recall"], 0.5)
        self.assertAlmostEqual(m["f1"], 0.5)
        self.assertEqual(m["positive_coverage_fraction"], "2/3")
        self.assertEqual(m["negative_coverage_fraction"], "2/3")

    def test_zero_denominators_return_none(self) -> None:
        m = compute_confusion_metrics(
            [{"label": 0, "score": 0.10}],
            method="unmasked",
            threshold=0.50,
        )
        self.assertEqual(m["tn"], 1)
        self.assertIsNone(m["fnr"])
        self.assertIsNone(m["precision"])
        self.assertIsNone(m["recall"])
        self.assertIsNone(m["f1"])
        self.assertEqual(m["fnr_fraction"], "0/0")
        self.assertEqual(m["precision_fraction"], "0/0")

        empty_m = compute_confusion_metrics([], method="unmasked", threshold=0.50)
        self.assertIsNone(empty_m["fpr"])
        self.assertIsNone(empty_m["overall_coverage"])

    def test_common_scorable_excludes_unscorable_pairs(self) -> None:
        pairs = [
            _make_scored_pair("test", "q03", "s01", "s02", 1, "rename_format", 0.90, 0.85),
            _make_scored_pair("test", "q03", "s03", "s04", 0, "shared_template", 0.70, None),
        ]
        res = evaluate_test_split(pairs, threshold=0.60)
        self.assertEqual(res["all_scorable"]["unmasked"]["fp"], 1)
        self.assertEqual(res["all_scorable"]["masked"]["unscorable"], 1)
        self.assertEqual(res["common_scorable"]["common_pair_count"], 1)
        self.assertEqual(res["common_scorable"]["unmasked"]["fp"], 0)
        self.assertEqual(res["common_scorable"]["masked"]["tp"], 1)

    def test_select_threshold_tie_breaks(self) -> None:
        dev_pairs = [
            _make_scored_pair("dev", "q01", "s01", "s02", 1, "rename_format", 0.80, 0.80),
            _make_scored_pair("dev", "q01", "s03", "s04", 0, "shared_template", 0.20, 0.10),
        ]
        thr, _, _ = select_threshold(dev_pairs, candidate_thresholds=(0.30, 0.50, 0.80))
        self.assertEqual(thr, 0.80)

    def test_select_threshold_requires_both_classes(self) -> None:
        dev_pairs = [
            _make_scored_pair("dev", "q01", "s01", "s02", 1, "rename_format", 0.80, 0.80),
        ]
        with self.assertRaises(ManifestError):
            select_threshold(dev_pairs)


class ManifestValidationAndCLITests(unittest.TestCase):
    def _write_csv(self, path: Path, rows: list[dict[str, str]]) -> None:
        with path.open("w", encoding="utf-8", newline="") as fh:
            writer = csv.DictWriter(
                fh,
                fieldnames=[
                    "split",
                    "assignment_id",
                    "left_path",
                    "right_path",
                    "template_path",
                    "label",
                    "case_type",
                ],
            )
            writer.writeheader()
            writer.writerows(rows)

    def test_manifest_rejects_cross_split_reverse_duplicate_and_self_compare(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            sub_dir = base / "q01" / "submissions"
            sub_dir.mkdir(parents=True)
            for name in ("s01.py", "s02.py", "s03.py"):
                (sub_dir / name).write_text("x = 1\n", encoding="utf-8")

            # Cross-split assignment
            cross_csv = base / "cross.csv"
            self._write_csv(
                cross_csv,
                [
                    {
                        "split": "dev",
                        "assignment_id": "q01",
                        "left_path": "q01/submissions/s01.py",
                        "right_path": "q01/submissions/s02.py",
                        "template_path": "",
                        "label": "1",
                        "case_type": "rename_format",
                    },
                    {
                        "split": "test",
                        "assignment_id": "q01",
                        "left_path": "q01/submissions/s01.py",
                        "right_path": "q01/submissions/s03.py",
                        "template_path": "",
                        "label": "0",
                        "case_type": "short_idiom",
                    },
                ],
            )
            with self.assertRaises(ManifestError):
                load_manifest(cross_csv)

            # Reverse duplicate
            dup_csv = base / "dup.csv"
            self._write_csv(
                dup_csv,
                [
                    {
                        "split": "dev",
                        "assignment_id": "q01",
                        "left_path": "q01/submissions/s01.py",
                        "right_path": "q01/submissions/s02.py",
                        "template_path": "",
                        "label": "1",
                        "case_type": "rename_format",
                    },
                    {
                        "split": "dev",
                        "assignment_id": "q01",
                        "left_path": "q01/submissions/s02.py",
                        "right_path": "q01/submissions/s01.py",
                        "template_path": "",
                        "label": "1",
                        "case_type": "rename_format",
                    },
                ],
            )
            with self.assertRaises(ManifestError):
                load_manifest(dup_csv)

            # Self-comparison
            self_csv = base / "self.csv"
            self._write_csv(
                self_csv,
                [
                    {
                        "split": "dev",
                        "assignment_id": "q01",
                        "left_path": "q01/submissions/s01.py",
                        "right_path": "q01/submissions/s01.py",
                        "template_path": "",
                        "label": "1",
                        "case_type": "rename_format",
                    },
                ],
            )
            with self.assertRaises(ManifestError):
                load_manifest(self_csv)

    def test_cli_aborts_on_syntax_error_input(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            sub_dir = base / "q01" / "submissions"
            sub_dir.mkdir(parents=True)
            (sub_dir / "s01.py").write_text("def bad(:\n    pass\n", encoding="utf-8")
            (sub_dir / "s02.py").write_text("def ok():\n    return 1\n", encoding="utf-8")
            manifest = base / "pairs.csv"
            self._write_csv(
                manifest,
                [
                    {
                        "split": "dev",
                        "assignment_id": "q01",
                        "left_path": "q01/submissions/s01.py",
                        "right_path": "q01/submissions/s02.py",
                        "template_path": "",
                        "label": "1",
                        "case_type": "rename_format",
                    },
                ],
            )
            rc = main(["--manifest", str(manifest), "--out", str(base / "out")])
            self.assertEqual(rc, 2)

    def test_demo_manifest_is_deterministic_across_two_runs(self) -> None:
        demo_manifest = Path(__file__).resolve().parent.parent / "data" / "demo" / "pairs.csv"
        with tempfile.TemporaryDirectory() as tmp1, tempfile.TemporaryDirectory() as tmp2:
            rc1 = main(["--manifest", str(demo_manifest), "--out", tmp1, "--k", "5", "--min-features", "3"])
            rc2 = main(["--manifest", str(demo_manifest), "--out", tmp2, "--k", "5", "--min-features", "3"])
            self.assertEqual(rc1, 0)
            self.assertEqual(rc2, 0)

            csv1 = (Path(tmp1) / "scores.csv").read_text(encoding="utf-8")
            csv2 = (Path(tmp2) / "scores.csv").read_text(encoding="utf-8")
            self.assertEqual(csv1, csv2)

            m1 = json.loads((Path(tmp1) / "metrics.json").read_text(encoding="utf-8"))
            m2 = json.loads((Path(tmp2) / "metrics.json").read_text(encoding="utf-8"))
            m1.pop("runtime", None)
            m2.pop("runtime", None)
            self.assertEqual(m1, m2)


if __name__ == "__main__":
    unittest.main()
