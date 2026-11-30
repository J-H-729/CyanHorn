# KernPrism A7.2 最终候选冻结质量报告

11 个项目已按固定 Git SHA 冻结。A2 文件清单和 A5 历史沿用 A7.1 v2，A3/A4 和构建上下文来自 A7.2-5 Round 2。冻结前按原始清单复校了 A7.1 v2 的 111 份文件和 Round 2 的 112 份文件。

| 冻结验收项 | 结果 |
| --- | --- |
| 固定提交 | 11/11 项目、Git 提交与根树可读取，和 A7.1 v2 目录及冻结产物的版本一致 |
| A2 对应关系 | 11 份 SHA-256 与 A3 运行记录一致，55,080 条清单记录的快照字段已逐条核对 |
| 数据完整性 | 11 个项目 A3/A4 和构建证据覆盖文件齐全，A5 的 4,059 条提交及时间线一一对应 |
| 调用回归 | A7.1 15/15、Pantheon 2/2，冻结副本的调用解析与 GraphML 已重新读取验证 |
| 构建证据限制 | FTL OS 重链、NPUcore 内置 libintl 和 Pantheon 实际链接的未验证状态已保留 |
| SHA-256 | 最终候选目录与交付 ZIP 内的所有清单成员逐文件重新校验 |

自动化测试记录来自 Round 2 的真实执行，结果为 54/54 通过。逐项目规模、历史对照和配置级统计如下。

## 逐项目结果

| 项目 | A2 清单 | A3 文件 | 函数 | 结构体及联合体 | 调用点 | A7.1 v2 图边 | Round 2 图边 | C 调用变化 | 构建上下文 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| 2021_oskernel404 | 190 | 144 | 545 | 88 | 2,221 | 563 | 563 | 1 | 无已核实证据 |
| 2022_ftlos | 6,880 | 3,268 | 19,970 | 2,069 | 97,027 | 2,733 | 2,726 | 12 | 8 条 |
| 2022_npucore | 6,038 | 2,456 | 20,873 | 8,134 | 68,090 | 4,637 | 4,620 | 38 | 74 条 |
| 2022_oskernel-x | 2,464 | 1,166 | 931 | 5,309 | 2,408 | 990 | 990 | 0 | 无已核实证据 |
| 2023_byteos | 2,530 | 1,648 | 21,431 | 2,236 | 100,291 | 1,416 | 1,416 | 0 | 无已核实证据 |
| 2023_titanix | 584 | 285 | 2,362 | 363 | 11,536 | 119 | 119 | 0 | 无已核实证据 |
| 2023_umi | 194 | 142 | 1,880 | 269 | 10,135 | 153 | 153 | 0 | 无已核实证据 |
| 2024_chcore | 7,744 | 4,777 | 17,093 | 2,755 | 116,264 | 28,957 | 28,957 | 248 | 无已核实证据 |
| 2024_pantheon | 17,754 | 10,027 | 52,135 | 6,088 | 322,865 | 25,943 | 25,575 | 662 | 2 条 |
| 2025_nighthawkos | 141 | 109 | 850 | 89 | 9,365 | 88 | 88 | 0 | 无已核实证据 |
| 2025_noaxiom | 10,561 | 5,127 | 51,335 | 20,580 | 245,675 | 3,668 | 3,668 | 0 | 无已核实证据 |

共解析 29,149 个文件，输出 189,405 个函数、47,980 个结构体及联合体、985,877 个调用点。按既有规则跳过 600 个工具链 C++ 头文件。`parse_errors.jsonl` 共 294,829 条诊断记录，与 A7.1 v2 及上次 A7.2 一致。

## 版本对照

与上次 A7.2 比较，11 个项目的 77 份 A3/A4 主产物逐文件 SHA-256 相同。与 A7.1 v2 比较，去除 A6 封装附加的 `module_path` 和函数 `code` 后，函数、结构体及联合体与解析诊断逐记录相同。调用记录按项目、提交、路径、调用者和起止字节对齐。

| 解析状态 | A7.1 v2 | Round 2 | 变化 |
| --- | ---: | ---: | ---: |
| `resolved` | 107,257 | 106,545 | -712 |
| `resolved_external` | 15,457 | 16,418 | +961 |
| `ambiguous` | 73,434 | 73,186 | -248 |
| `unresolved` | 789,729 | 789,728 | -1 |

961 处变化均为 C `free()` 转成 `resolved_external`，其中 712 处原为内部解析，248 处原为歧义，1 处原为未解析。内部图减少 392 条边，剩余 68,875 条边。保留边的调用计数均一致。

检查了 640,896 条 Rust 调用记录，相对 A7.1 v2 的解析差异为 0。

## 重点回归

| 检查项 | 结果 |
| --- | --- |
| A7.1 已知误连 | 15/15 通过。核实原误连目标仍在图中，原错误边均不存在。 |
| Pantheon `s-c2.c` 第 310、379 行 | 2/2 均为 `resolved_external`。`flockfile-list.c:68` 节点仍在，原错误内部边为 0。 |
| ByteOS Cargo 构建脚本 | 固定提交的 `Cargo.toml` 声明 `build/build.rs`。冻结清单含 `vendor/rustversion-1.0.12/build/build.rs`，Git blob SHA-256 一致，A3 提取到第 15 行的 `main`。 |
| 自动化测试 | 54/54 通过，用时 14.01 s。 |

## 构建上下文

3 个项目依据已有证据重新导出 84 条记录，覆盖 42 个源码调用点。其余 8 个项目的 `build_context/coverage.json` 记录证据状态为 `no_verified_evidence`。

| 项目 | 配置 | 激活状态 | 绑定状态 | 记录 |
| --- | --- | --- | --- | ---: |
| 2022_ftlos | `shipped-dynamic` | `active` | `resolved_external` | 2 |
| 2022_ftlos | `shipped-static` | `active` | `resolved_external` | 2 |
| 2022_ftlos | `source-dynamic` | `unknown` | `unresolved` | 2 |
| 2022_ftlos | `source-static` | `unknown` | `unresolved` | 2 |
| 2022_npucore | `shipped-bash` | `inactive` | `not_applicable` | 38 |
| 2022_npucore | `source-bash-included-libintl-with-bash-malloc` | `inactive` | `not_applicable` | 10 |
| 2022_npucore | `source-bash-included-libintl-with-bash-malloc` | `unknown` | `unresolved` | 8 |
| 2022_npucore | `source-bash-included-libintl-without-bash-malloc` | `inactive` | `not_applicable` | 10 |
| 2022_npucore | `source-bash-included-libintl-without-bash-malloc` | `unknown` | `unresolved` | 8 |
| 2024_pantheon | `pantheon-ltp-s-c2-documented-linux-compile` | `active` | `unresolved` | 2 |

- FTL OS 两份随附 ELF 的 SHA-256 与已核实证据一致。其 4 条构建上下文记录绑定 `musl::free`。两种源码重链配置的另外 4 条仍为 `unknown / unresolved`。
- NPUcore 随附 Bash 的 SHA-256 与已核实证据一致。38 处均为 `inactive / not_applicable`。两种内置 libintl 配置各 10 条未激活、8 条缺少最终链接证据。
- Pantheon 的两处调用在文档所述单源码配置下为 `active / unresolved`。最终链接实物待核查。A4 中的 `resolved_external` 表示源码层的外部声明解析。

## 公开分析版保存范围

公开版沿用 A7.1 的字段范围。项目定位、解析标签、图、提交拓扑和变更计数随包提供。按固定仓库版本获取源码和提交详情。配套的版本清单、回归报告与构建上下文报告记录本包适用范围。
