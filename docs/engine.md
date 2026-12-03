# 检测引擎模块说明（`codesim/engine.py`）

- **负责人**：组员 A（[原始合并记录](https://github.com/tangjiabao666/---/pull/1)）
- **职责范围**：静态解析 Python 源码、词法规范化、k-gram 窗口索引与原始行号保留、去模板前后 Jaccard 相似度评分及复核证据提取。
- **依赖环境**：Python 3.11+，仅使用标准库（`ast`、`dataclasses`、`io`、`keyword`、`pathlib`、`tokenize`）。

---

## 1. 对外接口

```python
from pathlib import Path
from codesim.engine import InputError, Prepared, PairComparison, prepare, compare

prepare(path: Path, *, k: int = 5) -> Prepared
compare(
    left: Prepared,
    right: Prepared,
    *,
    template: Prepared | None = None,
    min_features: int = 3,
) -> PairComparison
```

### 数据结构
- `Prepared(k, index, path=None)`：保存窗口长度 `k` 及 `WindowKey -> tuple[Occurrence, ...]` 索引，每个 `Occurrence` 记录 `token_index`、`start_line`、`end_line`（1-based 闭区间）。
- `PairComparison(unmasked, masked)`：包含未去模板与去模板两个 `MethodResult`。
- `MethodResult(status, score, left_features, right_features, shared_features, evidence)`：
  - `status`：`"ok"` 或 `"insufficient_features"`；
  - `score`：`0.0 ~ 1.0` 原精度浮点值，证据不足时为 `None`；
  - `evidence`：最多 5 条 `Evidence(left_lines=[起行, 终行], right_lines=[起行, 终行])`，证据不足时为空列表。
- `InputError(code, message)`：单文件解析失败时抛出，约定错误码：
  - `not_python`：非 `.py` 文件；
  - `too_large`：文件超过 200 KiB（204,800 字节）；
  - `unreadable`：路径不存在、非常规文件或读取 I/O 错误；
  - `invalid_encoding`：BOM / 编码声明识别失败或严格解码失败；
  - `invalid_syntax`：`ast.parse` 语法检查失败或词法分析失败。
- `ValueError`：`k < 1`、`min_features < 1`，或 `left` / `right` / `template` 的 `k` 不一致时抛出。

---

## 2. 核心实现流程

1. **静态读取与严格解码**：以二进制读取不超过 `200 KiB + 1` 字节，通过 `tokenize.detect_encoding` 识别 BOM 或编码声明并严格解码，在语法检查与分词前统一换行符（将 `\r\n` 与旧式 `\r` 规范为 `\n`），全过程静态分析、不执行任何提交代码。
2. **语法检查与词法规范化**：先调用 `ast.parse` 校验语法，再用 `tokenize.generate_tokens` 提取词法单元与起止行号：
   - 跳过 `COMMENT`、`NL`、`ENCODING`、`ENDMARKER`；
   - 保留 `NEWLINE`、`INDENT`、`DEDENT` 的类别，忽略具体缩进空格数；
   - 保留硬关键词（`("KW", word)`）、运算符与标点（`("OP", op)`）；
   - 其余 `NAME` 统一映射为 `("ID", "")`，数字映射为 `("NUM", "")`，字符串映射为 `("STR", "")`，使用 `(类别, 值)` 二元组避免标记与源码标识符重名。
3. **滑动窗口与行号提取**：在规范化 token 流上滑动取长度为 `k` 的元组窗口。窗口原始行范围仅取窗口内非结构 token 的最小起行到最大终行；跳过纯结构窗口，避免文件末尾连续 `DEDENT` 产生无效行号。
4. **去模板前后打分与证据排序**：
   - 未去模板：`score(S, R)`；去模板：`score(S - T, R - T)`，其中 `score(A, B) = len(A & B) / len(A | B)`。先取窗口再做集合差，避免删除模板 token 后跨缺口拼出虚假新窗口；无模板时两者结果相同。
   - 任一侧有效窗口数 `< min_features` 时返回 `insufficient_features`，保留特征计数并将 `score` 置为 `None`、`evidence` 置空。
   - 证据从交集窗口中取双方各自最早一次出现，按 `(left_token_index, right_token_index, window_key)` 稳定排序，去除完全相同的双侧行区间后取前 5 条。去模板模式仅展示扣除模板后保留的共享窗口。

---

## 3. 复现命令与验收

在仓库根目录运行：

```bash
python3 -m unittest discover -s tests -v
```

测试文件 [tests/test_engine.py](../tests/test_engine.py) 覆盖：
- 手算例 `S={u,v,a,b,c}`、`R={u,v,c,d,e}`、`T={u,v}`（结果精确等于 `3/7` 与 `1/5`）；
- 变量/函数改名、注释增删、缩进与空行变化、字面量替换及标记同名防冲突；
- 空文件、仅注释文件、全部 5 种 `InputError`、UTF-8 BOM 与 GBK 编码声明；
- 模板占满导致去模板后 `insufficient_features`、无模板一致性、重复窗口最早位置选取；
- 左右对称性、多次运行证据顺序确定性、证据行区间去重与 5 条上限、原始 1-based 行号与纯结构窗口跳过、参数校验与 JSON 序列化。

---

## 4. 已知局限与说明

1. **规范化信息损失**：将普通标识符与字面量统一映射为 `ID`、`NUM`、`STR` 可有效抵抗改名和常量替换，但也会弱化不同变量角色与常量语义的差异，在短小题或惯用写法中可能抬高非同源提交的相似度。
2. **Python 3.11 f-string 处理**：在 Python 3.11 的 `tokenize` 中，f-string 作为单个 `STRING` token 处理（不展开内部表达式），因此被整体规范化为 `("STR", "")`。
3. **模板扣除的副作用**：模板窗口经规范化后可能匹配到学生自写代码中结构恰好相同的片段；扣除模板既可能降低误报，也可能在部分场景下导致有效窗口不足（无法评分）甚至使剩余集合的 Jaccard 分数上升。
4. **证据定位语义**：行号证据仅用于辅助人工快速定位相似片段进行复核，单个或少量窗口的重合不足以作为抄袭或来源判定的充分依据。
