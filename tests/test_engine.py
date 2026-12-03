"""Unit tests for codesim.engine."""

from __future__ import annotations

import dataclasses
import json
import tempfile
import unittest
from pathlib import Path

from codesim.engine import (
    MAX_EVIDENCE,
    MAX_FILE_SIZE,
    Evidence,
    InputError,
    Occurrence,
    Prepared,
    compare,
    prepare,
)


def _make_window_key(label: str) -> tuple[tuple[str, str], ...]:
    return (("SYN", label),)


def _make_prepared(
    keys_with_spans: list[tuple[str, int, int, int]],
    *,
    k: int = 5,
) -> Prepared:
    grouped: dict[tuple[tuple[str, str], ...], list[Occurrence]] = {}
    for label, token_idx, start_line, end_line in keys_with_spans:
        key = _make_window_key(label)
        grouped.setdefault(key, []).append(
            Occurrence(
                token_index=token_idx,
                start_line=start_line,
                end_line=end_line,
            )
        )
    return Prepared(k=k, index={key: tuple(occs) for key, occs in grouped.items()})


class EngineTestCase(unittest.TestCase):
    def setUp(self) -> None:
        self._tmpdir = tempfile.TemporaryDirectory()
        self.tmp_path = Path(self._tmpdir.name)

    def tearDown(self) -> None:
        self._tmpdir.cleanup()

    def _write_text(self, name: str, content: str, encoding: str = "utf-8") -> Path:
        path = self.tmp_path / name
        path.write_text(content, encoding=encoding)
        return path

    def _write_bytes(self, name: str, raw: bytes) -> Path:
        path = self.tmp_path / name
        path.write_bytes(raw)
        return path

    def test_hand_calculated_example(self) -> None:
        """S={u,v,a,b,c}, R={u,v,c,d,e}, T={u,v} => unmasked=3/7, masked=1/5."""
        left = _make_prepared(
            [
                ("u", 0, 1, 2),
                ("v", 1, 3, 4),
                ("a", 2, 5, 6),
                ("b", 3, 7, 8),
                ("c", 4, 9, 10),
            ],
            k=5,
        )
        right = _make_prepared(
            [
                ("u", 0, 1, 2),
                ("v", 1, 3, 4),
                ("c", 2, 11, 12),
                ("d", 3, 13, 14),
                ("e", 4, 15, 16),
            ],
            k=5,
        )
        template = _make_prepared(
            [
                ("u", 0, 1, 2),
                ("v", 1, 3, 4),
            ],
            k=5,
        )

        result = compare(left, right, template=template, min_features=3)

        self.assertEqual(result.unmasked.status, "ok")
        self.assertAlmostEqual(result.unmasked.score, 3 / 7)
        self.assertEqual(result.unmasked.left_features, 5)
        self.assertEqual(result.unmasked.right_features, 5)
        self.assertEqual(result.unmasked.shared_features, 3)
        self.assertEqual(
            result.unmasked.evidence,
            [
                Evidence(left_lines=[1, 2], right_lines=[1, 2]),
                Evidence(left_lines=[3, 4], right_lines=[3, 4]),
                Evidence(left_lines=[9, 10], right_lines=[11, 12]),
            ],
        )

        self.assertEqual(result.masked.status, "ok")
        self.assertAlmostEqual(result.masked.score, 1 / 5)
        self.assertEqual(result.masked.left_features, 3)
        self.assertEqual(result.masked.right_features, 3)
        self.assertEqual(result.masked.shared_features, 1)
        # Masked mode only shows surviving shared windows.
        self.assertEqual(
            result.masked.evidence,
            [Evidence(left_lines=[9, 10], right_lines=[11, 12])],
        )

    def test_rename_comments_whitespace_and_literals_normalization(self) -> None:
        code_a = (
            "def count_words(items):\n"
            "    total = 0\n"
            "    for item in items:\n"
            "        if item != 'skip':\n"
            "            total += 1\n"
            "    return total\n"
        )
        code_b = (
            "# Header comment\n"
            "\n"
            "def tally_entries(records):  # inline comment\n"
            "  acc = 999\n"
            "\n"
            "  for elem in records:\n"
            '    if elem != "other":\n'
            "      acc += 42\n"
            "  return acc\n"
        )
        pa = prepare(self._write_text("a.py", code_a), k=5)
        pb = prepare(self._write_text("b.py", code_b), k=5)

        res = compare(pa, pb, min_features=3)
        self.assertEqual(res.unmasked.status, "ok")
        self.assertEqual(res.unmasked.score, 1.0)
        self.assertEqual(res.masked, res.unmasked)

    def test_token_key_prevents_marker_source_name_collision(self) -> None:
        # Identifier named STR vs actual string literal "STR"
        code_ident = "x = STR + NUM + ID\ny = x * 2\n"
        code_literal = 'x = "STR" + 123 + ID\ny = x * 2\n'
        p1 = prepare(self._write_text("ident.py", code_ident), k=3)
        p2 = prepare(self._write_text("literal.py", code_literal), k=3)
        res = compare(p1, p2, min_features=3)
        self.assertEqual(res.unmasked.status, "ok")
        self.assertLess(res.unmasked.score, 1.0)

    def test_empty_and_comment_only_files_are_insufficient_features(self) -> None:
        empty = prepare(self._write_text("empty.py", ""), k=5)
        comments = prepare(self._write_text("comments.py", "# only\n# comments\n"), k=5)
        normal = prepare(
            self._write_text("normal.py", "def f(x):\n    return x + 1\n"),
            k=5,
        )

        self.assertEqual(empty.index, {})
        self.assertEqual(comments.index, {})

        res = compare(empty, normal, min_features=3)
        self.assertEqual(res.unmasked.status, "insufficient_features")
        self.assertIsNone(res.unmasked.score)
        self.assertEqual(res.unmasked.left_features, 0)
        self.assertGreater(res.unmasked.right_features, 0)
        self.assertEqual(res.unmasked.shared_features, 0)
        self.assertEqual(res.unmasked.evidence, [])
        self.assertEqual(res.masked, res.unmasked)

    def test_input_errors_for_all_codes(self) -> None:
        # not_python
        txt_file = self._write_text("note.txt", "x = 1\n")
        with self.assertRaises(InputError) as cm:
            prepare(txt_file)
        self.assertEqual(cm.exception.code, "not_python")

        # unreadable (missing file and directory)
        missing = self.tmp_path / "does_not_exist.py"
        with self.assertRaises(InputError) as cm:
            prepare(missing)
        self.assertEqual(cm.exception.code, "unreadable")

        dir_as_py = self.tmp_path / "folder.py"
        dir_as_py.mkdir()
        with self.assertRaises(InputError) as cm:
            prepare(dir_as_py)
        self.assertEqual(cm.exception.code, "unreadable")

        # too_large (exact limit ok, limit + 1 fails)
        exact = self._write_bytes("exact.py", b"#" * MAX_FILE_SIZE)
        self.assertEqual(prepare(exact).index, {})

        oversize = self._write_bytes("oversize.py", b"#" * (MAX_FILE_SIZE + 1))
        with self.assertRaises(InputError) as cm:
            prepare(oversize)
        self.assertEqual(cm.exception.code, "too_large")

        # invalid_encoding (invalid utf-8 bytes & bad coding cookie)
        bad_utf8 = self._write_bytes("bad_utf8.py", b"x = '\xff\xfe'\n")
        with self.assertRaises(InputError) as cm:
            prepare(bad_utf8)
        self.assertEqual(cm.exception.code, "invalid_encoding")

        bad_cookie = self._write_bytes(
            "bad_cookie.py",
            b"# -*- coding: no_such_codec_xyz -*-\nx = 1\n",
        )
        with self.assertRaises(InputError) as cm:
            prepare(bad_cookie)
        self.assertEqual(cm.exception.code, "invalid_encoding")

        # invalid_syntax (syntax error, indentation error, null byte)
        bad_syntax = self._write_text("bad_syntax.py", "def f(:\n    pass\n")
        with self.assertRaises(InputError) as cm:
            prepare(bad_syntax)
        self.assertEqual(cm.exception.code, "invalid_syntax")

        bad_indent = self._write_text("bad_indent.py", "def f():\nreturn 1\n")
        with self.assertRaises(InputError) as cm:
            prepare(bad_indent)
        self.assertEqual(cm.exception.code, "invalid_syntax")

        null_byte = self._write_bytes("null_byte.py", b"x = 1\x00\n")
        with self.assertRaises(InputError) as cm:
            prepare(null_byte)
        self.assertEqual(cm.exception.code, "invalid_syntax")

    def test_valid_bom_and_coding_cookie_supported(self) -> None:
        bom_code = "\ufeffdef solve(x):\n    return x + 1\n"
        p_bom = prepare(self._write_bytes("bom.py", bom_code.encode("utf-8")), k=5)
        self.assertGreater(len(p_bom.index), 0)

        gbk_code = "# -*- coding: gbk -*-\n# 中文注释\ndef solve(x):\n    return x + 1\n"
        p_gbk = prepare(self._write_bytes("gbk.py", gbk_code.encode("gbk")), k=5)
        self.assertEqual(set(p_bom.index), set(p_gbk.index))

    def test_template_fully_covers_submission(self) -> None:
        template_src = (
            "def solve(nums):\n"
            "    result = []\n"
            "    for n in nums:\n"
            "        result.append(n)\n"
            "    return result\n"
        )
        t = prepare(self._write_text("template.py", template_src), k=5)
        s1 = prepare(self._write_text("s1.py", template_src), k=5)
        s2 = prepare(
            self._write_text(
                "s2.py",
                template_src + "\ndef extra(a, b):\n    return a * b + 1\n",
            ),
            k=5,
        )

        res = compare(s1, s2, template=t, min_features=3)
        self.assertEqual(res.unmasked.status, "ok")
        self.assertIsNotNone(res.unmasked.score)
        self.assertEqual(res.masked.status, "insufficient_features")
        self.assertIsNone(res.masked.score)
        self.assertEqual(res.masked.left_features, 0)
        self.assertGreater(res.masked.right_features, 0)
        self.assertEqual(res.masked.shared_features, 0)
        self.assertEqual(res.masked.evidence, [])

    def test_repeated_windows_use_earliest_occurrence_and_set_semantics(self) -> None:
        repeated_block = "if x > 0:\n    y = x + 1\n"
        code_left = (
            "a = 1\n"
            + repeated_block  # lines 2-3 (earliest)
            + "b = 2\n"
            + repeated_block  # lines 5-6 (duplicate)
        )
        code_right = (
            "p = 10\n"
            "q = 20\n"
            + repeated_block  # lines 3-4 (earliest)
            + "r = 30\n"
            + repeated_block  # lines 6-7 (duplicate)
        )
        left = prepare(self._write_text("rep_l.py", code_left), k=5)
        right = prepare(self._write_text("rep_r.py", code_right), k=5)

        # Ensure at least one window occurs multiple times in each file.
        self.assertTrue(any(len(occs) >= 2 for occs in left.index.values()))
        self.assertTrue(any(len(occs) >= 2 for occs in right.index.values()))

        res = compare(left, right, min_features=3)
        self.assertEqual(res.unmasked.status, "ok")
        # Earliest occurrences of the repeated block start at line 2 (left) and line 3 (right).
        self.assertIn(
            Evidence(left_lines=[2, 3], right_lines=[3, 4]),
            res.unmasked.evidence,
        )
        self.assertNotIn(
            Evidence(left_lines=[5, 6], right_lines=[6, 7]),
            res.unmasked.evidence,
        )

    def test_symmetry_and_deterministic_evidence_order(self) -> None:
        template_src = "def read_input():\n    return [1, 2, 3]\n"
        left_src = (
            template_src
            + "\n"
            + "def f(arr):\n"
            + "    out = 0\n"
            + "    for v in arr:\n"
            + "        if v % 2 == 0:\n"
            + "            out += v\n"
            + "        else:\n"
            + "            out -= v\n"
            + "    return out\n"
        )
        right_src = (
            template_src
            + "\n"
            + "def helper(z):\n"
            + "    return z * z\n"
            + "\n"
            + "def g(data):\n"
            + "    s = 0\n"
            + "    for x in data:\n"
            + "        if x % 2 == 0:\n"
            + "            s += x\n"
            + "        else:\n"
            + "            s -= x\n"
            + "    return s\n"
        )
        t = prepare(self._write_text("sym_t.py", template_src), k=5)
        a = prepare(self._write_text("sym_a.py", left_src), k=5)
        b = prepare(self._write_text("sym_b.py", right_src), k=5)

        ab = compare(a, b, template=t, min_features=3)
        ba = compare(b, a, template=t, min_features=3)

        self.assertEqual(ab.unmasked.score, ba.unmasked.score)
        self.assertEqual(ab.masked.score, ba.masked.score)
        self.assertEqual(ab.unmasked.left_features, ba.unmasked.right_features)
        self.assertEqual(ab.unmasked.right_features, ba.unmasked.left_features)
        self.assertEqual(ab.unmasked.shared_features, ba.unmasked.shared_features)
        self.assertEqual(ab.masked.left_features, ba.masked.right_features)
        self.assertEqual(ab.masked.right_features, ba.masked.left_features)
        self.assertEqual(ab.masked.shared_features, ba.masked.shared_features)

        # Deterministic across repeated runs and capped at MAX_EVIDENCE.
        self.assertLessEqual(len(ab.unmasked.evidence), MAX_EVIDENCE)
        self.assertLessEqual(len(ab.masked.evidence), MAX_EVIDENCE)
        for _ in range(5):
            again = compare(a, b, template=t, min_features=3)
            self.assertEqual(again.unmasked.evidence, ab.unmasked.evidence)
            self.assertEqual(again.masked.evidence, ab.masked.evidence)

    def test_evidence_exact_line_numbers_and_pure_structural_window_skipped(self) -> None:
        # Left starts at line 4 (3 comment/blank lines before code).
        left_src = (
            "# line 1\n"
            "# line 2\n"
            "\n"
            "def nested(a, b, c):\n"  # line 4
            "    if a:\n"             # line 5
            "        if b:\n"         # line 6
            "            if c:\n"     # line 7
            "                return 1\n"  # line 8 (followed by NEWLINE + 4 DEDENTs)
        )
        # Right starts at line 6 (5 comment/blank lines before code).
        right_src = (
            "# 1\n"
            "# 2\n"
            "# 3\n"
            "# 4\n"
            "\n"
            "def nested(x, y, z):\n"  # line 6
            "    if x:\n"             # line 7
            "        if y:\n"         # line 8
            "            if z:\n"     # line 9
            "                return 9\n"  # line 10
        )
        left = prepare(self._write_text("pos_l.py", left_src), k=5)
        right = prepare(self._write_text("pos_r.py", right_src), k=5)

        # Verify no window has line numbers outside actual code lines (4..8 and 6..10).
        for occs in left.index.values():
            for occ in occs:
                self.assertGreaterEqual(occ.start_line, 4)
                self.assertLessEqual(occ.end_line, 8)
        for occs in right.index.values():
            for occ in occs:
                self.assertGreaterEqual(occ.start_line, 6)
                self.assertLessEqual(occ.end_line, 10)

        res = compare(left, right, min_features=3)
        self.assertEqual(res.unmasked.status, "ok")
        self.assertEqual(res.unmasked.score, 1.0)
        # First evidence must map left line 4..4 to right line 6..6 (def nested(a, b, c):).
        self.assertEqual(
            res.unmasked.evidence[0],
            Evidence(left_lines=[4, 4], right_lines=[6, 6]),
        )

    def test_line_endings_lf_crlf_cr_produce_identical_scores_and_lines(self) -> None:
        lf_src = (
            "# header\n"
            "\n"
            "def total_even(nums):\n"
            "    acc = 0\n"
            "    for n in nums:\n"
            "        if n % 2 == 0:\n"
            "            acc += n\n"
            "    return acc\n"
        )
        crlf_src = lf_src.replace("\n", "\r\n")
        cr_src = lf_src.replace("\n", "\r")

        p_lf = prepare(self._write_bytes("lf.py", lf_src.encode("utf-8")), k=5)
        p_crlf = prepare(self._write_bytes("crlf.py", crlf_src.encode("utf-8")), k=5)
        p_cr = prepare(self._write_bytes("cr.py", cr_src.encode("utf-8")), k=5)

        self.assertEqual(p_lf.index, p_crlf.index)
        self.assertEqual(p_lf.index, p_cr.index)

        res_cr = compare(p_lf, p_cr, min_features=3)
        self.assertEqual(res_cr.unmasked.status, "ok")
        self.assertEqual(res_cr.unmasked.score, 1.0)
        self.assertEqual(res_cr.masked.score, 1.0)
        self.assertEqual(
            res_cr.unmasked.evidence[0],
            Evidence(left_lines=[3, 3], right_lines=[3, 3]),
        )
        self.assertTrue(
            any(ev.right_lines[1] >= 4 for ev in res_cr.unmasked.evidence)
        )

    def test_evidence_deduplicates_identical_line_spans_and_caps_at_five(self) -> None:
        left = _make_prepared(
            [
                ("w1", 0, 1, 2),
                ("w2", 1, 1, 2),  # duplicate line span as w1
                ("w3", 2, 3, 4),
                ("w4", 3, 5, 6),
                ("w5", 4, 7, 8),
                ("w6", 5, 9, 10),
                ("w7", 6, 11, 12),
            ],
            k=5,
        )
        right = _make_prepared(
            [
                ("w1", 0, 10, 11),
                ("w2", 1, 10, 11),  # duplicate line span as w1
                ("w3", 2, 12, 13),
                ("w4", 3, 14, 15),
                ("w5", 4, 16, 17),
                ("w6", 5, 18, 19),
                ("w7", 6, 20, 21),
            ],
            k=5,
        )

        res = compare(left, right, min_features=3)
        self.assertEqual(len(res.unmasked.evidence), 5)
        self.assertEqual(
            res.unmasked.evidence,
            [
                Evidence(left_lines=[1, 2], right_lines=[10, 11]),
                Evidence(left_lines=[3, 4], right_lines=[12, 13]),
                Evidence(left_lines=[5, 6], right_lines=[14, 15]),
                Evidence(left_lines=[7, 8], right_lines=[16, 17]),
                Evidence(left_lines=[9, 10], right_lines=[18, 19]),
            ],
        )

    def test_parameter_validation(self) -> None:
        p5 = prepare(self._write_text("p5.py", "def f(x):\n    return x + 1\n"), k=5)
        p3 = prepare(self._write_text("p3.py", "def f(x):\n    return x + 1\n"), k=3)

        with self.assertRaises(ValueError):
            prepare(self.tmp_path / "p5.py", k=0)
        with self.assertRaises(ValueError):
            prepare(self.tmp_path / "p5.py", k=-1)
        with self.assertRaises(ValueError):
            compare(p5, p3)
        with self.assertRaises(ValueError):
            compare(p5, p5, template=p3)
        with self.assertRaises(ValueError):
            compare(p5, p5, min_features=0)

    def test_dataclass_json_serialization(self) -> None:
        left = _make_prepared([("u", 0, 1, 2), ("v", 1, 3, 4), ("a", 2, 5, 6)], k=5)
        right = _make_prepared([("u", 0, 1, 2), ("v", 1, 3, 4), ("b", 2, 5, 6)], k=5)
        res = compare(left, right, min_features=3)

        payload = dataclasses.asdict(res)
        encoded = json.dumps(payload)
        decoded = json.loads(encoded)
        self.assertEqual(set(decoded.keys()), {"unmasked", "masked"})
        self.assertEqual(
            set(decoded["unmasked"].keys()),
            {
                "status",
                "score",
                "left_features",
                "right_features",
                "shared_features",
                "evidence",
            },
        )


if __name__ == "__main__":
    unittest.main()
