# KernPrism A7.1 数据字典

数据根目录是 01_dataset/。目录清单的 project_info 路径相对于数据根目录。每个项目版本位于 <project_id>/<commit_sha>/，目录内包含以下文件。

| 文件 | 内容和关联字段 |
| --- | --- |
| handoff_catalog.jsonl | 每行一个项目版本，含 project_id、commit_sha、project_info 和 record_counts。 |
| project_info.json | 项目名、赛年、来源仓库 repository_url、固定提交、架构、许可证记录和 Git 历史覆盖。许可证 unknown 表示封存时未核实。 |
| files.jsonl | 文件相对路径 file_path、语言、字节数 size、sha256、扫描状态 status。部分跳过的文件仍有清单记录。 |
| functions.jsonl | function_id、名称、位置、code_hash、parse_status、definition_origin。signature_variants 记录条件签名的位置。 |
| structs.jsonl | struct_name、kind、位置及 parse_status。 |
| call_edges.jsonl | 一行一个调用点。caller_id 关联函数记录；callee、callee_path 是调用名和解析路径。resolution、candidate_ids、callee_id、reason 记录解析结果。 |
| call_graph.graphml | 有向图。节点 ID 对应 function_id，同一函数对的多个调用点合并，call_count 记录聚合次数。 |
| graph_statistics.json | 节点数、边数、各解析状态计数、连通性和示例路径。 |
| commits.jsonl | Git 历史。snapshot_sha 是分析快照，commit_sha 是历史提交。另含父提交、时间、变更文件和增删行统计。 |
| timeline.jsonl | 按时间排列的提交概要。用 commit_sha 关联同目录的 commits.jsonl。 |
| parse_errors.jsonl | Tree-sitter 错误或缺失节点的位置。空文件表示处理过的源码中无记录的错误。 |

联合键为 (project_id, commit_sha, function_id)。文件路径相对于 Git 仓库根目录，使用正斜杠。行号从 1 开始并包含首尾，字节范围使用 [start_byte, end_byte)。module_path 是所在目录，根目录为点号。code_hash 对固定源码字节计算。源码定位可使用 repository_url、commit_sha 和 file_path。

| resolution | 含义 |
| --- | --- |
| resolved | 静态规则绑定内部目标，callee_id 指向该函数，可出现在内部图中。 |
| resolved_external | 静态规则识别外部路径，callee_id 为 null。 |
| ambiguous | 保留候选但无法唯一确认，callee_id 为 null。 |
| unresolved | 当前证据不足以绑定，callee_id 为 null。 |

公开分析版的 project_info 去掉本地仓库字段和备注。函数保留签名变体位置，结构体保留 member_count，调用点保留位置与解析字段。源码及提交文本字段不适用于此版本。公开版记录的包内 SHA-256 校验转换后的文件。
