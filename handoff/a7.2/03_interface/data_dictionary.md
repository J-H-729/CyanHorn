# KernPrism A7.2 公开分析版数据字典

UTF-8 文本。JSONL 每行一条记录。目录中的 `<project_id>/<commit_sha>/` 表示固定项目快照。`file_path` 使用 Git 仓库相对路径，行号从 1 开始，字节区间为 `[start_byte, end_byte)`。

| 路径 | 公开字段与用途 |
| --- | --- |
| `version_manifest.json` | 11 个固定项目、解析器检查点、逐项目记录数与快照内各级目录 |
| `project_info.json` | 项目名称、来源仓库 `repository_url`、固定提交、许可证和历史范围。`unknown` 表示尚无已核实信息 |
| `a2/files.jsonl` | 文件路径、语言、字节数、SHA-256、扫描状态和跳过状态 |
| `a3/functions.jsonl` | 函数 ID、名称、位置、`code_hash`、定义来源、解析状态和条件签名位置 |
| `a3/structs.jsonl` | 结构体及联合体名称、种类、位置、解析状态和 `member_count` |
| `a3/call_edges.jsonl` | 语法层调用点。调用者 `caller_id`、被调符号 `callee`、可用的 `callee_path`、调用种类和语法状态 |
| `a3/parse_errors.jsonl` | 解析诊断及节点类型、源码位置 |
| `a4/call_resolution.jsonl` | 静态调用解析。`a3_resolution`、`resolution`、`reason`、`candidate_ids`、`callee_id`、`target_scope` |
| `a4/call_graph.graphml` | 有向内部调用图。节点为 `function_id`，`call_count` 表示同一对函数上的聚合调用数 |
| `a4/graph_statistics.json` | 节点数、边数、各状态调用点数及连通性统计 |
| `build_context/coverage.json` | 构建证据覆盖范围及上下文列表 |
| `build_context/evidence.jsonl` | 结构化构建证据。含 `context_id`、目标、配置、适用的产物哈希、源码纳入和条件结果、已确认的绑定 |
| `build_context/context_calls.jsonl` | 配置下的源码调用点、嵌套证据、`activation`、`resolution` 和可用的目标标识 |
| `a5/commits.jsonl` | `snapshot_sha`、历史提交号、父提交、日期、变更文件及增删行统计 |
| `a5/timeline.jsonl` | 历史提交号、日期、文件数量、主要路径和变更统计 |

历史作品详情页的两项调用统计优先读取 `a4/graph_statistics.json`。

| 分析摘要字段 | A4 统计字段 | 计数口径 |
| --- | --- | --- |
| `call_graph.call_site_count` | `call_site_count` | 源码调用点总数，涵盖各种解析状态。相同函数间的多处调用逐处计数。 |
| `call_graph.internal_edge_count` | `edge_count` | 内部调用图中不同的有向 `(caller_id, callee_id)` 对数。同一对函数上的多处调用聚合为一条边。 |

缺少 A4 统计时，调用点数取已读取的调用记录条数，内部边数按带有内部目标 ID 的 `resolved` 调用去重。两项均汇总源码静态解析，具体构建目标的调用状态可查阅 `build_context/context_calls.jsonl`。

A3 与 A4 的调用点以 `(project_id, commit_sha, file_path, caller_id, start_byte, end_byte)` 关联。构建视图还要加 `context_id`。A4 的 `resolved` 表示绑定内部符号，`resolved_external` 表示静态分析标记为外部，`ambiguous` 表示有歧义，`unresolved` 表示证据不足。构建视图中 `active` 表示构建条件获得确认，`inactive` 表示已确认排除，`unknown` 表示纳入或条件仍待核实。已激活调用同样可能 缺少 最终绑定证据。`no_verified_evidence` 表示项目仅有覆盖记录。

源码正文、调用表达式原文、作者和提交文本已省略。构建证据保留结构化结论与适用目标的产物哈希。通过 `project_info.json` 的仓库地址、固定 SHA 和源码坐标查阅原文。FTL OS 固定源码重链、NPUcore 两种内置 libintl 配置各 8 条调用和 Pantheon 实际二进制绑定仍待验证。
