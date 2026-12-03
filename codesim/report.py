"""Serialize and render a scan's data as local, standalone reports."""

import json
import stat
from html import escape
from pathlib import Path
from shutil import copyfile
from tempfile import TemporaryDirectory


def write_reports(directory: Path, data: dict) -> None:
    """Stage both outputs before replacing the existing report files."""
    documents = {
        "pairs.json": json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False) + "\n",
        "report.html": _render_html(data),
    }
    directory.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=directory) as temporary:
        staging = Path(temporary)
        backups = {}
        for filename, content in documents.items():
            (staging / filename).write_text(content, encoding="utf-8", newline="\n")
            target = directory / filename
            try:
                mode = target.lstat().st_mode
            except FileNotFoundError:
                continue
            if not stat.S_ISREG(mode):
                raise OSError(f"输出位置不是常规文件：{target}")
            backup = staging / f"{filename}.bak"
            copyfile(target, backup)
            backups[filename] = backup

        replaced = []
        try:
            for filename in documents:
                (staging / filename).replace(directory / filename)
                replaced.append(filename)
        except OSError:
            for filename in reversed(replaced):
                target = directory / filename
                if filename in backups:
                    backups[filename].replace(target)
                else:
                    target.unlink()
            raise


def _method_cell(method: dict) -> str:
    score = method["score"]
    if score is None:
        displayed_score, status = "—", "证据不足"
    else:
        displayed_score = f"{score:.3f}"
        status = "待复核" if method["flagged"] else "低于演示阈值"

    evidence = ""
    if method["evidence"]:
        windows = []
        for hit in method["evidence"]:
            left_start, left_end = hit["left_lines"]
            right_start, right_end = hit["right_lines"]
            windows.append(
                f"<li>左侧第 {left_start}–{left_end} 行，"
                f"右侧第 {right_start}–{right_end} 行</li>"
            )
        evidence = (
            "<details><summary>查看双侧行号</summary><ul>"
            + "".join(windows) + "</ul></details>"
        )
    return (
        f"<td><strong>{displayed_score}</strong> · {status}"
        f'<div class="counts">左 {method["left_features"]} / '
        f'右 {method["right_features"]} / 共享 {method["shared_features"]}</div>'
        f"{evidence}</td>"
    )


def _render_html(data: dict) -> str:
    pairs = data["pairs"]
    config = data["config"]
    unmasked_flagged = sum(pair["unmasked"]["flagged"] is True for pair in pairs)
    masked_flagged = sum(pair["masked"]["flagged"] is True for pair in pairs)
    template = config["template_id"]
    template_text = "无" if template is None else escape(template)
    rows = "\n".join(
        f'<tr><td><code>{escape(pair["left_id"])}</code></td>'
        f'<td><code>{escape(pair["right_id"])}</code></td>'
        f'{_method_cell(pair["unmasked"])}{_method_cell(pair["masked"])}</tr>'
        for pair in pairs
    ) or '<tr><td colspan="4">没有可比较的配对。</td></tr>'

    skipped = "\n".join(
        f'<tr><td><code>{escape(entry["id"])}</code></td>'
        f'<td><code>{escape(entry["code"])}</code></td>'
        f'<td>{escape(entry["message"])}</td></tr>'
        for entry in data["skipped"]
    ) or '<tr><td colspan="3">没有跳过的文件。</td></tr>'

    return f"""<!doctype html>
<html lang="zh-CN">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>作业相似性复核报告</title>
  <style>
    body {{ font: 1rem/1.55 system-ui, sans-serif; color: #142132; margin: 0; }}
    main {{ max-width: 68rem; margin: 2.5rem auto; padding: 0 1.25rem; }}
    h1, h2 {{ line-height: 1.25; }}
    h2 {{ margin-top: 2rem; }}
    dl {{ display: flex; flex-wrap: wrap; gap: .75rem; }}
    dl div {{ background: #edf3f8; padding: .5rem .8rem; border-radius: .25rem; }}
    dd {{ margin: 0; font-weight: 700; }}
    .table-wrap {{ overflow-x: auto; }}
    table {{ width: 100%; border-collapse: collapse; }}
    th, td {{ padding: .65rem; border-bottom: 1px solid #cbd6e1; text-align: left;
             vertical-align: top; overflow-wrap: anywhere; }}
    th {{ background: #edf3f8; }}
    .counts {{ color: #44566a; font-size: .9rem; }}
    details {{ margin-top: .25rem; }}
    summary {{ color: #164f76; cursor: pointer; }}
  </style>
</head>
<body>
<main>
  <h1>作业相似性复核报告</h1>
  <dl>
    <div><dt>有效提交</dt><dd>{len(data["submissions"])}</dd></div>
    <div><dt>跳过文件</dt><dd>{len(data["skipped"])}</dd></div>
    <div><dt>配对</dt><dd>{len(pairs)}</dd></div>
    <div><dt>去模板前待复核</dt><dd>{unmasked_flagged}</dd></div>
    <div><dt>去模板后待复核</dt><dd>{masked_flagged}</dd></div>
  </dl>
  <p>模板 <code>{template_text}</code> · 窗口大小 {config["k"]} ·
     最少有效窗口数 {config["min_features"]} · 演示阈值 {config["threshold"]}</p>
  <p>请结合题目、模板和原始代码复核相似配对。</p>
  <h2 id="pairs">配对结果</h2>
  <div class="table-wrap">
    <table aria-labelledby="pairs">
      <thead><tr><th scope="col">左侧 ID</th><th scope="col">右侧 ID</th>
      <th scope="col">去模板前</th><th scope="col">去模板后</th></tr></thead>
      <tbody>{rows}</tbody>
    </table>
  </div>
  <h2 id="skipped">跳过的文件</h2>
  <div class="table-wrap">
    <table aria-labelledby="skipped">
      <thead><tr><th scope="col">文件 ID</th><th scope="col">错误码</th>
      <th scope="col">原因</th></tr></thead>
      <tbody>{skipped}</tbody>
    </table>
  </div>
</main>
</body>
</html>
"""
