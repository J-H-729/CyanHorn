# KernPrism A7.2 成员 B 交接

这份公开分析版沿用 A7.1 的发布口径，覆盖 11 个固定版本、189,405 个函数、985,877 个源码调用点、68,875 条内部调用图边和 4,059 条历史提交。可用项目来源和固定提交查阅原文。

- [11 个项目及固定版本](01_dataset/README.md)
- [冻结质量报告](02_quality/quality_report.md) · [逐项目统计](02_quality/project_statistics.csv)
- [解压、校验与读取](03_interface/handoff_specification.md) · [数据字典](03_interface/data_dictionary.md)
- [回归结果](04_evidence/regression_report.json) · [构建证据覆盖](04_evidence/build_context_report.json)
- [固定源码索引](04_evidence/source_snapshot_index.json) · [固定源码、元数据与构建核验](04_evidence/source_and_build_verification.md)
- [A7.1 交接入口](../a7.1/README.md)

完整公开分析数据通过 [A7.2 Release](https://github.com/J-H-729/CyanHorn/releases/tag/kernprism-a7.2) 获取。下载 `KernPrism_A7_2_public_analysis.zip` 和同名 `.sha256`，按照[恢复说明](03_interface/handoff_specification.md)解压并校验。

公开版保留源码定位、符号和调用解析结果、图边、历史拓扑与变更统计。源码正文、表达式原文、作者和提交文本均已省略。

构建证据覆盖 3 个项目、42 个源码调用点。A4 的 `resolved_external` 表示源码证据指向外部符号。最终链接状态请查阅对应的构建上下文。FTL OS 固定源码重链、NPUcore 两种内置 libintl 配置各 8 条调用和 Pantheon 的实际二进制绑定仍待验证。
