# 面向高校编程作业的代码相似性检测与误判分析

工程导论第 30 组课程项目。给定一道 Python 编程题的多份作业和一份公共模板，程序逐对计算词法窗口的 Jaccard 相似度，同时保留扣除模板前后的分数、共有窗口数和对应源码行号。教师可以据此定位值得复核的片段，并结合题面和作答记录解释相似的原因。

## 查看项目成果

1. 打开[实验结果汇总](artifacts/eval/summary.md)，查看开发集阈值选择、测试集误报与漏报，以及两个典型案例。
2. 下载并解压仓库，在浏览器中打开 [区间合并题离线报告](artifacts/demo/q03/report.html)。这道题有 8 份提交、28 个配对。页面支持展开查看命中行号，[逐对原始结果](artifacts/demo/q03/pairs.json)保留完整精度。
3. 在报告中找到 `s01.py` 与 `s04.py`：扣除模板后，相似度从 0.4800 降至 0.0845，消除了一例误报。同题的 `s01.py` 与 `s03.py` 则从 0.5233 降至 0.1800，漏掉了一例有来源记录的结构改写。页面分数保留三位小数，以上数值按逐对 JSON 保留四位。可以对照[该题源码](data/demo/q03/submissions)和[样本来源表](data/demo/provenance.csv)复核。

## 从源码复现

使用 Python 3.12，仅依赖标准库。下载并解压仓库后，在含有 `codesim/` 的目录运行以下命令。若本机的 Python 3 命令为 `python3`，请用它替换 `python`。

```sh
python -m unittest discover -s tests -v
python -m codesim scan --submissions data/demo/q03/submissions --template data/demo/q03/template.py --out output/q03 --k 5 --min-features 3 --threshold 0.40
python -m codesim.evaluate --manifest data/demo/pairs.csv --out output/eval --k 5 --min-features 3 --sensitivity-ks 3 7
```

第一条运行 37 项测试。第二条生成 `output/q03/report.html` 和 `pairs.json`。第三条按清单中预先划好的开发集与测试集运行评估，生成 `output/eval/summary.md`、`metrics.json` 和 `scores.csv`。扫描命令的默认阈值是 0.60，以上命令显式使用开发集选出的 0.40，以便与报告逐对核对。

## 实验结论与数据边界

五道题均为小组构造的样本，共 40 份提交、140 个同题配对。其中 40 对有来源标签，开发集 16 对，测试集 24 对。测试集包括 12 对独立编写样本与 12 对已知派生样本。两种方法在固定阈值 0.40 下均能为全部 24 对打分。

| 测试集结果 | 未扣模板 | 扣除模板 |
| --- | ---: | ---: |
| 误报（独立配对进入复核队列） | 9/12 | 3/12 |
| 漏报（派生配对未进入复核队列） | 0/12 | 7/12 |
| 召回率 | 100.0% | 41.7% |
| F1 | 0.7273 | 0.5000 |

扣除模板减少了独立作业被标记的次数，也使部分结构改写跌出复核队列。成绩汇总题的 [s04.py](data/demo/q05/submissions/s04.py) 含占位实现，其相关标签存疑。按原阈值剔除涉及它的三个测试配对后，误报从 8/11 降到 3/11，漏报从 0/10 升至 5/10。真实课堂中的误判频率仍需用获授权的数据验证。

## 实现与实验材料

| 模块 | 入口 |
| --- | --- |
| A · 检测引擎 | [规范化、窗口计分与证据回溯](codesim/engine.py) · [设计说明](docs/engine.md) |
| B · 批量扫描与离线报告 | [命令行](codesim/__main__.py) · [报告生成](codesim/report.py) · [使用说明](docs/scan.md) |
| C · 样本构造与实验评估 | [评估程序](codesim/evaluate.py) · [配对清单](data/demo/pairs.csv) · [评估说明](docs/evaluation.md) |
| 测试与结果 | [测试用例](tests) · [40 对逐对分数](artifacts/eval/scores.csv) · [完整指标](artifacts/eval/metrics.json) |
