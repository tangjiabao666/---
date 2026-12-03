import ast
import json
import stat
import subprocess
import sys
import unittest
from contextlib import redirect_stderr
from dataclasses import asdict, dataclass
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from types import ModuleType, SimpleNamespace
from unittest.mock import Mock, call, patch

from codesim.__main__ import main


class FakeInputError(Exception):
    def __init__(self, code, message):
        super().__init__(message)
        self.code = code
        self.message = message


@dataclass(frozen=True)
class Evidence:
    left_lines: list[int]
    right_lines: list[int]


@dataclass(frozen=True)
class MethodResult:
    status: str
    score: float | None
    left_features: int
    right_features: int
    shared_features: int
    evidence: list[Evidence]


@dataclass(frozen=True)
class PairComparison:
    unmasked: MethodResult
    masked: MethodResult


def fake_engine():
    """Provide the shapes documented for A's engine and fixed test scores."""
    engine = ModuleType("codesim.engine")
    engine.InputError = FakeInputError

    def prepare(path, *, k=5):
        source = path.read_text(encoding="utf-8")
        try:
            ast.parse(source)
        except SyntaxError as error:
            raise FakeInputError("invalid_syntax", f"{path}: <语法错误>") from error
        return SimpleNamespace(name=path.name, k=k, features=8 if source.strip() else 0)

    def compare(left, right, *, template=None, min_features=3):
        def method(left_count, right_count, score):
            if min(left_count, right_count) < min_features:
                return MethodResult(
                    status="insufficient_features", score=None, evidence=[],
                    left_features=left_count, right_features=right_count, shared_features=0,
                )
            return MethodResult(
                status="ok", score=score,
                left_features=left_count, right_features=right_count, shared_features=3,
                evidence=[Evidence(left_lines=[1, 2], right_lines=[2, 3])],
            )

        unmasked = method(left.features, right.features, 0.9)
        masked_score = 0.59999 if (left.name, right.name) == ("s&01.py", "s03.py") else 0.6
        if template is None:
            masked = unmasked
        else:
            masked = method(max(left.features - 2, 0), max(right.features - 2, 0), masked_score)
        return PairComparison(unmasked=unmasked, masked=masked)

    engine.prepare = Mock(side_effect=prepare)
    engine.compare = Mock(side_effect=compare)
    return engine


class ScanTests(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        self.submissions = self.root / "submissions"
        self.submissions.mkdir()
        self.out = self.root / "artifacts" / "scan"
        self.template = self.root / "template&01.py"
        self.engine = fake_engine()
        inject_engine = patch.dict(sys.modules, {"codesim.engine": self.engine})
        inject_engine.start()
        self.addCleanup(inject_engine.stop)

    def write(self, name, text="x = 1\ny = 2\nprint(x + y)\n"):
        path = self.submissions / name
        path.write_text(text, encoding="utf-8")
        return path

    def command(self, *extra):
        return [
            "scan", "--submissions", str(self.submissions), "--out", str(self.out), *extra,
        ]

    def read_outputs(self):
        pairs = json.loads((self.out / "pairs.json").read_text(encoding="utf-8"))
        html = (self.out / "report.html").read_text(encoding="utf-8")
        return pairs, html

    def assert_error(self, argv, message, *, check_no_output=True):
        stderr = StringIO()
        with redirect_stderr(stderr), self.assertRaises(SystemExit) as raised:
            main(argv)
        self.assertEqual(raised.exception.code, 2)
        self.assertIn(message, stderr.getvalue())
        if check_no_output:
            self.assertFalse(self.out.exists())

    def test_batch_schema_errors_evidence_and_order(self):
        s03 = self.write("s03.py")
        s02 = self.write("s02.py")
        s01 = self.write("s&01.py")
        broken = self.write("broken.py", "def (\n")
        empty = self.write("zz-empty.py", "")
        self.write("ignore.txt")
        nested = self.submissions / "nested.py"
        nested.mkdir()
        (nested / "hidden.py").write_text("pass\n", encoding="utf-8")
        self.template.write_text("pass\n", encoding="utf-8")
        command = self.command("--template", str(self.template), "--threshold", "0.60")

        self.assertEqual(main(command), 0)
        data, html = self.read_outputs()
        self.assertEqual(self.engine.prepare.call_args_list, [
            call(path, k=5) for path in (self.template, broken, s01, s02, s03, empty)
        ])
        self.assertEqual(self.engine.compare.call_count, 6)
        for comparison in self.engine.compare.call_args_list:
            self.assertEqual(comparison.kwargs["template"].name, self.template.name)
            self.assertEqual(comparison.kwargs["min_features"], 3)
        self.assertEqual(set(data), {"schema_version", "config", "submissions", "skipped", "pairs"})
        self.assertEqual(data["schema_version"], 1)
        self.assertEqual(data["config"], {
            "k": 5, "min_features": 3, "threshold": 0.6, "template_id": self.template.name,
        })
        self.assertEqual(data["submissions"], [s01.name, s02.name, s03.name, empty.name])
        self.assertEqual(data["skipped"], [{
            "id": broken.name, "code": "invalid_syntax", "message": "broken.py: <语法错误>",
        }])
        self.assertEqual([(p["left_id"], p["right_id"]) for p in data["pairs"]], [
            (s01.name, s02.name), (s02.name, s03.name), (s01.name, s03.name),
            (s01.name, empty.name), (s02.name, empty.name), (s03.name, empty.name),
        ])
        exact = data["pairs"][0]["masked"]
        self.assertEqual(exact, {
            "status": "ok", "score": 0.6, "flagged": True,
            "left_features": 6, "right_features": 6, "shared_features": 3,
            "evidence": [{"left_lines": [1, 2], "right_lines": [2, 3]}],
        })
        rounded = data["pairs"][2]["masked"]
        self.assertEqual(rounded["score"], 0.59999)
        self.assertIs(rounded["flagged"], False)
        for pair in data["pairs"][3:]:
            for method in (pair["unmasked"], pair["masked"]):
                self.assertEqual(method["status"], "insufficient_features")
                self.assertIsNone(method["score"])
                self.assertIsNone(method["flagged"])
                self.assertEqual(method["evidence"], [])
        self.assertIn("<dt>有效提交</dt><dd>4</dd>", html)
        self.assertIn("<dt>跳过文件</dt><dd>1</dd>", html)
        self.assertIn("<dt>配对</dt><dd>6</dd>", html)
        self.assertIn("<dt>去模板前待复核</dt><dd>3</dd>", html)
        self.assertIn("<dt>去模板后待复核</dt><dd>2</dd>", html)
        self.assertIn("s&amp;01.py", html)
        self.assertIn("template&amp;01.py", html)
        self.assertIn("&lt;语法错误&gt;", html)
        self.assertIn("<strong>0.600</strong> · 低于演示阈值", html)
        self.assertIn("左侧第 1–2 行，右侧第 2–3 行", html)
        self.assertIn("证据不足", html)
        self.assertNotIn(str(self.root), json.dumps(data, ensure_ascii=False))
        self.assertEqual(main(command), 0)
        self.assertEqual(self.read_outputs(), (data, html))

    def test_fixed_pair_comparison_samples_from_engine_contract(self):
        source = "\n".join(f"x = {i}" for i in range(1, 12)) + "\n"
        self.write("a.py", source)
        self.write("b.py", source)
        self.template.write_text("pass\n", encoding="utf-8")
        command = self.command("--template", str(self.template))

        # A's fixed PairComparison samples from sections 3 and 4 of the interface handoff.
        retained = Evidence(left_lines=[8, 10], right_lines=[9, 11])
        sample_ok = PairComparison(
            unmasked=MethodResult(
                status="ok", score=3 / 7, left_features=5, right_features=5, shared_features=3,
                evidence=[Evidence([1, 3], [1, 3]), Evidence([4, 6], [4, 6]), retained],
            ),
            masked=MethodResult(
                status="ok", score=1 / 5, left_features=3, right_features=3, shared_features=1,
                evidence=[retained],
            ),
        )
        sample_insufficient = PairComparison(
            unmasked=MethodResult(
                status="ok", score=0.8, left_features=4, right_features=5, shared_features=4,
                evidence=[Evidence([1, 4], [1, 4]), Evidence([5, 8], [5, 8])],
            ),
            masked=MethodResult(
                status="insufficient_features", score=None,
                left_features=1, right_features=2, shared_features=1, evidence=[],
            ),
        )
        self.engine.compare.side_effect = None
        for sample, flags, evidence_sections in (
            (sample_ok, (False, False), 2),
            (sample_insufficient, (True, None), 1),
        ):
            with self.subTest(masked_status=sample.masked.status):
                self.engine.compare.return_value = sample
                self.assertEqual(main(command), 0)
                data, html = self.read_outputs()
                expected = asdict(sample)
                expected["unmasked"]["flagged"], expected["masked"]["flagged"] = flags
                self.assertEqual(data["pairs"], [{"left_id": "a.py", "right_id": "b.py", **expected}])
                self.assertEqual(html.count("<details>"), evidence_sections)
                if sample.masked.score is None:
                    self.assertIn("<strong>0.800</strong> · 待复核", html)
                    self.assertIn("<strong>—</strong> · 证据不足", html)
                    self.assertIn("左 1 / 右 2 / 共享 1", html)
                    self.assertIn("<dt>去模板后待复核</dt><dd>0</dd>", html)
                else:
                    self.assertIn("<strong>0.429</strong> · 低于演示阈值", html)
                    self.assertIn("<strong>0.200</strong> · 低于演示阈值", html)
                    self.assertIn("左侧第 8–10 行，右侧第 9–11 行", html)

    def test_no_template_and_custom_parameters(self):
        first = self.write("a.py")
        second = self.write("b.py")
        self.assertEqual(main(self.command("--k", "7", "--min-features", "4")), 0)
        data, _ = self.read_outputs()
        self.assertEqual(self.engine.prepare.call_args_list, [call(first, k=7), call(second, k=7)])
        self.assertEqual(self.engine.compare.call_args.kwargs, {"template": None, "min_features": 4})
        self.assertIsNone(data["config"]["template_id"])
        pair = data["pairs"][0]
        self.assertEqual(pair["unmasked"], pair["masked"])

    def test_one_valid_submission_still_produces_reports(self):
        self.write("okay.py")
        self.write("bad.py", "def (")
        self.assertEqual(main(self.command()), 0)
        data, html = self.read_outputs()
        self.assertEqual(data["submissions"], ["okay.py"])
        self.assertEqual([entry["id"] for entry in data["skipped"]], ["bad.py"])
        self.assertEqual(data["pairs"], [])
        self.assertIn("没有可比较的配对", html)
        self.engine.compare.assert_not_called()

    def test_empty_directory_through_module_entry_point(self):
        result = subprocess.run(
            [sys.executable, "-B", "-m", "codesim", *self.command()],
            capture_output=True, check=False,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        data, _ = self.read_outputs()
        self.assertEqual((data["submissions"], data["skipped"], data["pairs"]), ([], [], []))

    def test_module_entry_point_with_real_engine(self):
        self.template.write_text('print("starter")\n', encoding="utf-8")
        self.write("a.py", 'print("starter")\nvalue = 1\npass\n')
        self.write("b.py", '# Comment\nprint("starter")\nother = 2\nraise RuntimeError\n')
        bad_encoding = self.submissions / "bad_encoding.py"
        bad_encoding.write_bytes(b"# coding: no-such-encoding\n")
        self.write("bad_syntax.py", "def (\n")
        too_large = self.submissions / "too_large.py"
        too_large.write_bytes(b"#" * (200 * 1024 + 1))

        # With k=1, four template tokens are shared; only "=" and NUM
        # remain shared after masking. Each side has one distinct keyword.
        result = subprocess.run(
            [sys.executable, "-B", "-m", "codesim",
             *self.command("--template", str(self.template), "--k", "1")],
            capture_output=True, check=False,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        data, html = self.read_outputs()
        self.assertEqual(data["submissions"], ["a.py", "b.py"])
        self.assertEqual({entry["id"]: entry["code"] for entry in data["skipped"]}, {
            "bad_encoding.py": "invalid_encoding",
            "bad_syntax.py": "invalid_syntax",
            "too_large.py": "too_large",
        })
        self.assertEqual(data["pairs"], [{
            "left_id": "a.py",
            "right_id": "b.py",
            "unmasked": {
                "status": "ok", "score": 0.75, "flagged": True,
                "left_features": 7, "right_features": 7, "shared_features": 6,
                "evidence": [
                    {"left_lines": [1, 1], "right_lines": [2, 2]},
                    {"left_lines": [2, 2], "right_lines": [3, 3]},
                ],
            },
            "masked": {
                "status": "ok", "score": 0.5, "flagged": False,
                "left_features": 3, "right_features": 3, "shared_features": 2,
                "evidence": [{"left_lines": [2, 2], "right_lines": [3, 3]}],
            },
        }])
        self.assertIn("<strong>0.750</strong> · 待复核", html)
        self.assertIn("<strong>0.500</strong> · 低于演示阈值", html)

    def test_symlinks_are_ignored_and_disappearing_files_are_recorded(self):
        valid = self.write("valid.py")
        link = self.write("link.py")
        missing = self.write("missing.py")
        real_lstat = Path.lstat

        def lstat(path):
            if path == link:
                return SimpleNamespace(st_mode=stat.S_IFLNK)
            if path == missing:
                raise FileNotFoundError(path)
            return real_lstat(path)

        with patch.object(Path, "lstat", lstat):
            self.assertEqual(main(self.command()), 0)
        data, _ = self.read_outputs()
        self.engine.prepare.assert_called_once_with(valid, k=5)
        self.assertEqual(data["submissions"], [valid.name])
        self.assertEqual([(entry["id"], entry["code"]) for entry in data["skipped"]],
                         [(missing.name, "unreadable")])

    def test_unreadable_file_message_uses_only_the_anonymous_id(self):
        unreadable = self.write("unreadable.py")
        error = PermissionError(13, "Permission denied", str(unreadable))
        self.engine.prepare.side_effect = FakeInputError("unreadable", f"Failed to read: {error}")

        self.assertEqual(main(self.command()), 0)
        data, html = self.read_outputs()
        expected_message = str(PermissionError(13, "Permission denied", unreadable.name))
        self.assertEqual(data["skipped"], [{
            "id": unreadable.name,
            "code": "unreadable",
            "message": f"Failed to read: {expected_message}",
        }])
        self.assertIn("Permission denied", html)
        self.assertNotIn(str(unreadable.parent), html)
        self.assertNotIn(repr(str(unreadable.parent))[1:-1], html)

    def test_invalid_arguments_and_directory_exit_2(self):
        for option, value in (
            ("--k", "0"), ("--min-features", "0"), ("--threshold", "1.01"),
            ("--threshold", "-0.01"), ("--threshold", "nan"),
        ):
            with self.subTest(option=option, value=value):
                self.assert_error(self.command(option, value), option)
        self.assert_error(self.command("--submissions", str(self.root / "absent")), "提交目录")
        self.engine.prepare.assert_not_called()

    def test_invalid_template_exits_2_before_preparing_submissions(self):
        self.template.write_text("def (", encoding="utf-8")
        inside = self.write("inside.py")
        self.assert_error(self.command("--template", str(inside)), "提交目录之外")
        self.assert_error(self.command("--template", str(self.root / "missing.py")), "模板文件")
        self.assert_error(self.command("--template", str(self.root / "template.txt")), ".py")
        self.assert_error(self.command("--template", str(self.template)), "invalid_syntax")
        self.engine.prepare.assert_called_once_with(self.template, k=5)
        self.engine.compare.assert_not_called()

    def test_input_symlink_loop_exits_2(self):
        real_resolve = Path.resolve
        loop = self.root / "loop.py"

        def resolve(path):
            if path == loop:
                raise RuntimeError("Symlink loop")
            return real_resolve(path)

        with patch.object(Path, "resolve", resolve):
            self.assert_error(self.command("--template", str(loop)), "无法解析输入路径")
        self.engine.prepare.assert_not_called()

    def test_exceeding_batch_limit_exits_2(self):
        for index in range(101):
            self.write(f"s{index:03}.py")
        self.assert_error(self.command(), "100")
        self.engine.prepare.assert_not_called()

    def test_invalid_output_location_exits_2(self):
        self.out.parent.mkdir()
        self.out.write_text("keep", encoding="utf-8")
        self.assert_error(self.command(), "error:", check_no_output=False)
        self.assertEqual(self.out.read_text(encoding="utf-8"), "keep")

    def test_second_output_failure_restores_previous_reports(self):
        self.assertEqual(main(self.command()), 0)
        previous = self.read_outputs()
        self.write("replacement.py")
        original_replace = Path.replace

        def replace(path, target):
            if target.name == "report.html":
                raise OSError("模拟 HTML 写入失败")
            return original_replace(path, target)

        with patch.object(Path, "replace", replace):
            self.assert_error(self.command(), "模拟 HTML 写入失败", check_no_output=False)
        self.assertEqual(self.read_outputs(), previous)
        self.assertEqual({path.name for path in self.out.iterdir()}, {"pairs.json", "report.html"})

    def test_missing_engine_reports_actionable_error_for_nonempty_scan(self):
        self.write("submission.py")
        with patch.dict(sys.modules, {"codesim.engine": None}):
            self.assert_error(self.command(), "检测引擎未就绪")


if __name__ == "__main__":
    unittest.main()
