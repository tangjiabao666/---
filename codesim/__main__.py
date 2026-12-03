"""Command-line entry point for scanning one assignment."""

from __future__ import annotations

import argparse
import stat
from itertools import combinations
from pathlib import Path
from typing import TYPE_CHECKING

from .report import write_reports

if TYPE_CHECKING:
    from .engine import MethodResult


def _resolve_input(path: Path) -> Path:
    try:
        return path.resolve()
    except RuntimeError as error:
        raise ValueError(f"无法解析输入路径：{path}") from error


def _submission_paths(directory: Path) -> tuple[list[Path], list[dict]]:
    paths = []
    skipped = []
    for path in sorted(directory.iterdir(), key=lambda item: item.name):
        if path.suffix != ".py":
            continue
        try:
            mode = path.lstat().st_mode
        except OSError:
            skipped.append({
                "id": path.name, "code": "unreadable", "message": "文件缺失或无法读取",
            })
        else:
            if stat.S_ISREG(mode):
                paths.append(path)
    if len(paths) + len(skipped) > 100:
        raise ValueError("每批最多扫描 100 份 Python 提交")
    return paths, skipped


def _template_path(value: Path | None, directory: Path) -> Path | None:
    if value is None:
        return None
    if value.suffix != ".py":
        raise ValueError("模板必须是 .py 文件")
    path = _resolve_input(value)
    if path.is_relative_to(directory):
        raise ValueError("模板必须位于提交目录之外")
    if not path.is_file():
        raise ValueError("模板文件不存在或无法读取")
    return path


def _serialize(result: MethodResult, threshold: float) -> dict:
    return {
        "status": result.status,
        "score": result.score,
        "left_features": result.left_features,
        "right_features": result.right_features,
        "shared_features": result.shared_features,
        "evidence": [
            {"left_lines": list(hit.left_lines), "right_lines": list(hit.right_lines)}
            for hit in result.evidence
        ],
        "flagged": None if result.score is None else result.score >= threshold,
    }


def _scan(args: argparse.Namespace) -> None:
    directory = _resolve_input(args.submissions)
    if not directory.is_dir():
        raise ValueError("提交目录不存在或不是目录")
    template_path = _template_path(args.template, directory)
    paths, skipped = _submission_paths(directory)
    report = {
        "schema_version": 1,
        "config": {
            "k": args.k,
            "min_features": args.min_features,
            "threshold": args.threshold,
            "template_id": args.template.name if args.template is not None else None,
        },
        "submissions": [],
        "skipped": skipped,
        "pairs": [],
    }
    if paths or template_path is not None:
        try:
            from .engine import InputError, compare, prepare
        except ModuleNotFoundError as error:
            if error.name != f"{__package__}.engine":
                raise
            raise ValueError("检测引擎未就绪，需先接入 codesim/engine.py") from error

        template = None
        if template_path is not None:
            try:
                template = prepare(template_path, k=args.k)
            except InputError as error:
                raise ValueError(f"模板无效（{error.code}）：{error.message}") from error

        prepared = {}
        for path in paths:
            try:
                prepared[path.name] = prepare(path, k=args.k)
            except InputError as error:
                message = error.message
                for path_text in (str(path), path.as_posix()):
                    # OS error strings can quote the path and escape backslashes.
                    message = message.replace(repr(path_text), repr(path.name))
                    message = message.replace(path_text, path.name)
                skipped.append({"id": path.name, "code": error.code, "message": message})

        report["submissions"] = list(prepared)
        for left_id, right_id in combinations(prepared, 2):
            result = compare(
                prepared[left_id], prepared[right_id],
                template=template, min_features=args.min_features,
            )
            report["pairs"].append({
                "left_id": left_id,
                "right_id": right_id,
                "unmasked": _serialize(result.unmasked, args.threshold),
                "masked": _serialize(result.masked, args.threshold),
            })

    skipped.sort(key=lambda entry: entry["id"])
    report["pairs"].sort(key=_pair_order)
    write_reports(args.out, report)


def _pair_order(pair: dict) -> tuple[bool, float, str, str]:
    score = pair["masked"]["score"]
    return score is None, 0.0 if score is None else -score, pair["left_id"], pair["right_id"]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m codesim", description="生成 Python 作业相似性复核报告",
    )
    commands = parser.add_subparsers(dest="command", required=True)
    scan = commands.add_parser("scan", help="扫描一道题的 Python 提交")
    scan.add_argument("--submissions", type=Path, required=True, help="提交目录")
    scan.add_argument("--template", type=Path, help="提交目录之外的教师模板")
    scan.add_argument("--out", type=Path, required=True, help="报告输出目录")
    scan.add_argument("--k", type=int, default=5, help="窗口大小，默认 5")
    scan.add_argument("--min-features", type=int, default=3, help="最少有效窗口数，默认 3")
    scan.add_argument("--threshold", type=float, default=0.60, help="演示阈值，默认 0.60")
    args = parser.parse_args(argv)

    if args.k < 1:
        scan.error("--k 必须大于或等于 1")
    if args.min_features < 1:
        scan.error("--min-features 必须大于或等于 1")
    if not 0 <= args.threshold <= 1:
        scan.error("--threshold 必须在 0 到 1 之间")

    try:
        _scan(args)
    except (OSError, ValueError) as error:
        scan.error(str(error))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
