# KernPrism A7.1 成员 B 交接

## 在线浏览

- [11 个历史项目索引](01_dataset/README.md)
- [质量报告](02_quality/quality_report.md) · [AI 审计](02_quality/ai_quality_report.md)
- [数据字典](03_interface/data_dictionary.md) · [读取与复原说明](03_interface/handoff_specification.md)
- [固定版本及校验清单](04_evidence/candidate_v2_manifest.json)

## 复原完整数据目录

此脚本需要完整的 `01_dataset` 及其分片。若使用只含项目目录和说明的旧版精简应用包，请从相同版本仓库补齐该目录。当前系统的默认数据请按 [A7.2 说明](../a7.2/README.md)准备。

在仓库根目录运行以下命令。脚本使用 Python 标准库，按清单顺序合并分片，逐个校验 111 份文件。

```powershell
python .\handoff\a7.1\restore_dataset.py --output .\kernprism_a7_1_data
```

完成后使用 kernprism_a7_1_data/handoff_catalog.jsonl。小文件可在 GitHub 网页点阅，长数据可下载原始文件。JSONL 按完整数据行切分，GraphML 分片复原后可用图工具打开。

版本为 A7.1 封存基线，交付类型为GitHub 公开分析版。公开分析版保留函数和结构位置、调用状态及图、Git 历史拓扑与变更统计。源码正文、表达式原文、作者与提交消息不随包发布。根据 repository_url 和固定 commit_sha 查阅原文。

- 01_dataset/handoff_catalog.jsonl 是数据入口。
- 02_quality/ 有全量复验报告、AI 辅助审计报告、项目统计和已确认错连的定位。
- 03_interface/ 有数据字典、接口说明及 Python 读取示例。
- 04_evidence/ 有封存清单、代码提交和GitHub 目录内文件的 SHA-256 清单。

11 个固定历史项目含 55,080 个文件、189,405 个函数、47,980 个结构体及联合体、985,877 个调用点和 4,059 个 Git 提交。可先开展模块划分、项目架构理解、提交历史和跨项目比较。

调用关系适合探索与定位。AI 辅助审计中，内部已解析调用的项目 × 状态加权估计为 81.68%。外部已解析组 8 条样本一致。所有调用点的加权估计区间是 10.51%–11.41%，区间来自证据不足样本。请复核形成结论所依赖的边，特别是 02_quality/known_call_issue.json 标出的 Pantheon free() 错连。A7.2 作为单独的优化版本推进。

封存解析器提交为 0c49487018b1e883a6e6b95319440f2bde57e580。02_quality 下的原始报告保留封存时的证据路径。面向本包的文件入口见此说明。
