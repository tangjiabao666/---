# 样本构造与评估模块说明（`codesim/evaluate.py`）

- **负责人**：组员 C（分支 `feat/evaluation`）
- **职责范围**：合成带标签样本集、清单校验与防泄漏隔离、Dev 集阈值选择、Test 集双口径指标评估（去模板前后）、分组统计与误判案例导出。
- **依赖环境**：Python 3.11+，仅使用标准库（`argparse`、`csv`、`dataclasses`、`json`、`pathlib`、`platform`、`sys`、`time`、`typing`），调用组员 A 的 `codesim.engine`（`prepare`、`compare`、`InputError`）。

---

## 1. 复现命令

在仓库根目录执行：

```bash
# 1) 运行全部测试（引擎、扫描与评估）
python3 -m unittest discover -s tests -v

# 2) 运行主评估实验（含 k=3/7 的 dev 敏感性对照）
python3 -m codesim.evaluate --manifest data/demo/pairs.csv --out output/eval --k 5 --min-features 3 --sensitivity-ks 3 7
```

本次输出位于 `output/eval/`，可与仓库里保存的[原始实验结果](../artifacts/eval/)核对：
- `scores.csv`：40 对样本的去模板前后分数、判定（`0`/`1`/空）与有效窗口数。
- `metrics.json`：实验参数、Dev 阈值扫描表、Test 双口径指标、按 `case_type` 分组结果、敏感性对照与运行环境信息。
- `summary.md`：人类可读的指标汇总与代表性误报/漏报案例。

---

## 2. 采样与标签说明（`data/demo/`）

### 2.1 数据集划分与题型
共构造 5 道贴近高校 Python 编程作业的小题，严格按题目隔离划分（同一道题及其全部代码家族仅属于单一集合）：
- **Dev 集（2 题，16 对：8 正 / 8 负）**：
  - `q01`：词频统计（8 对）
  - `q02`：去重保序（8 对）
- **Test 集（3 题，24 对：12 正 / 12 负）**：
  - `q03`：区间合并（8 对）
  - `q04`：字符串 / 异位词分组（8 对）
  - `q05`：成绩汇总（8 对，`s04.py` 的核心函数为占位实现，相关标签局限见下文）

### 2.2 场景覆盖与来源记录
按来源清单，每题包含 2 个独立解法家族（`family_A`、`family_B`）及 2 个独立短惯用写法（`idiom_C`、`idiom_D`），覆盖全部 4 类场景：
- `rename_format`（正例 `1`）：从同源原件改写标识符、注释与排版。
- `structural_edit`（正例 `1`）：从同源原件调整控制流（如 `for` 改 `while`、拆分辅助函数、更换容器实现）。
- `shared_template`（负例 `0`）：两份独立核心解法复用同一份题目给定 `template.py`。
- `short_idiom`（负例 `0`）：对窄约束小题独立实现，保留自然相似的惯用结构。

所有提交的匿名来源、变体归属、改写说明与标签复核人（`member_C`）均记录于 [data/demo/provenance.csv](../data/demo/provenance.csv)，跑分前冻结 [data/demo/pairs.csv](../data/demo/pairs.csv)。

### 2.3 边界测试样本（`data/demo/edge_cases/`）
另备独立边界样本供扫描与异常测试使用（不纳入 `pairs.csv`）：
- `empty.py`：空文件
- `syntax_error.py`：语法错误文件（`evaluate.py` 遇到此类实验输入异常会直接终止并报错）
- `template.py` / `template_only.py`：模板占满样本

---

## 3. 实测结果摘要

- **实测环境**：Python `3.12.3` on `Linux-7.0.0-44-generic-x86_64-with-glibc2.39`，主评估耗时 `0.0542s`。
- **Dev 阈值选择**：在 `{0.30, 0.40, 0.50, 0.60, 0.70, 0.80, 0.90}` 上扫描 `unmasked` 基线，选中 **`0.40`**（最高 `F1 = 0.7273 (16/22)`，`FPR = 0.7500 (6/8)`，`FNR = 0.0000 (0/8)`；与 `0.30` 同分同 FPR，按同分取更高阈值原则选 `0.40`）。
- **Test 集双口径结果（`threshold = 0.40`，`common_scorable = 24/24`）**：
  - `unmasked`：Pos Cov `1.0000 (12/12)`，Neg Cov `1.0000 (12/12)`，`TP=12, FP=9, TN=3, FN=0`，`FPR = 0.7500 (9/12)`，`FNR = 0.0000 (0/12)`，`Precision = 0.5714 (12/21)`，`Recall = 1.0000 (12/12)`，`F1 = 0.7273 (24/33)`。
  - `masked`：Pos Cov `1.0000 (12/12)`，Neg Cov `1.0000 (12/12)`，`TP=5, FP=3, TN=9, FN=7`，`FPR = 0.2500 (3/12)`，`FNR = 0.5833 (7/12)`，`Precision = 0.6250 (5/8)`，`Recall = 0.4167 (5/12)`，`F1 = 0.5000 (10/20)`。
- **Dev 敏感性对照**：`k=3` 选中阈值 `0.50`（`F1 = 0.7273`）；`k=7` 选中阈值 `0.40`（`F1 = 0.7273`）。

---

## 4. 代表性误判案例分析

1. **共享模板误报消除案例（`q03`: `s01` vs `s04`，`label=0`，`case_type=shared_template`）**
   - **去模板前（`unmasked`）**：`score = 0.4800 >= 0.40`，判定 `flagged`（误报 FP）；有效窗口 `L:202, R:168, shared:120`，匹配行号集中在 `L1-3<->R1-3` 等模板公共部分。
   - **去模板后（`masked`）**：`score = 0.0845 < 0.40`，判定 `clear`（正确排除）；有效窗口 `L:94, R:60, shared:12`，残留匹配仅为 `L15-17<->R15-17` 等少量函数签名/结构。
   - **人工判断依据**：`s01` 采用排序后线性扫描合并区间，`s04` 采用扫描线事件排序，来源表将两者标为独立编写。扣除模板后共有窗口由 120 个降至 12 个，使该配对跌至复核阈值以下。

2. **局部结构改写漏报案例（`q03`: `s01` vs `s03`，`label=1`，`case_type=structural_edit`）**
   - **去模板前（`unmasked`）**：`score = 0.5233 >= 0.40`，判定 `flagged`；有效窗口 `L:202, R:191, shared:135`。
   - **去模板后（`masked`）**：`score = 0.1800 < 0.40`，判定 `clear`（漏报 FN）；有效窗口 `L:94, R:83, shared:27`。
   - **人工判断依据**：`s03` 由 `s01` 派生而来，将内联重叠判断抽为 `_overlap(a, b)` 并改用 `sorted()` 与 `max()`。扣除模板后，由于 5-gram 词法窗口对控制流重排和函数拆分敏感，共享窗口从 135 骤降至 27，导致去模板后漏报。这体现了“去模板降低 FPR 的同时会抬高局部改写场景 FNR”的典型权衡。


## 5. 样本标签复核

[成绩汇总题的 s04.py](../data/demo/q05/submissions/s04.py) 中，`summarize` 直接返回三个零，而清单标为改名变体的 `s05.py` 实现了实际计算。主结果沿用原有标签。另从[逐对分数](../artifacts/eval/scores.csv)中只取 `split=test`，排除 `assignment_id=q05` 且任一侧是 `s04` 的三行，余下 21 对中有 10 对派生、11 对独立。

| 阈值 0.40 | TP | FP | TN | FN | F1 |
| --- | ---: | ---: | ---: | ---: | ---: |
| 未扣模板 | 10 | 8 | 3 | 0 | 0.7143 |
| 扣除模板 | 5 | 3 | 8 | 5 | 0.5556 |

剔除后误报仍减少，漏报仍增加。某一类改写的具体比例对样本标签敏感。
