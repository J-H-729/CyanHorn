# A7.2 固定源码与构建核验补充

## 固定源码

11 个历史项目的父仓库快照包含 56,354 个 Git 树内跟踪文件。每个项目从 3 个文件抽查函数位置、字节范围和内容 SHA-256，33 处引用全部通过。Titanix 的 `Titanix-rootfs` 按 Gitlink 固定到 `a079840f8e0347f48e5e4b09a58bc821281aefa7`，另含 2,374 个跟踪文件。11 个父仓库和子模块均通过 `git fsck --full`。[固定源码索引与抽查记录](source_snapshot_index.json)

成员 A 提供的 `KernPrism_A7_2_Source_Snapshots.zip` 的 SHA-256 为 `4d9e221877b016412b4e4f7546c2dc32b067622e02152448e038579cb6006fe6`。解压后用 `--historical-source-root` 指定 `repos/`。A7.2 公开分析 Release 提供原有统计与索引。[数据恢复和源码使用说明](../03_interface/handoff_specification.md#固定源码核验)

NightHawkOS 固定提交的 `kernel/Cargo.toml:20` 引用 `../lib/osfs`，`Cargo.lock:643–645` 记录版本 `0.1.0`。父仓库的固定 Git 树缺少该目录和对应 Gitlink，需从项目作者或原始构建留档取得匹配的源码快照及版本凭据。

## 项目元数据

以下 11 个字段以固定源码为依据补录。A7.2 加载器在项目 ID 和提交同时匹配时填补空值或 `unknown`。架构表示固定版本中有证据支持的目标，语言表示内核主要实现语言。[字段和证据位置](../../../src/osinsight/data/historical_metadata.json)

| 项目 | 补录字段及值 | 固定源码 |
| --- | --- | --- |
| OSKernel2021-404 | C、RISC-V64 | `kernel/mm/mm.c:99–116`、`Makefile:3–4` |
| NPUcore | 基础框架为 rCore Tutorial | `README.md:7` |
| ByteOS | RISC-V64 | `rust-toolchain.toml:6` |
| UMI | RISC-V64 | `Makefile:1` |
| ChCore | C、RISC-V64、上海交通大学教学版 ChCore | `kernel/CMakeLists.txt:12`、`.config:1–2`、`README.md:2` |
| Pantheon | Rust、RISC-V64、BTD OS 为团队说明的基础架构来源 | `pantheon/kernel/Cargo.toml:1–4`、`Makefile:1`、`README.md:139` |

5 个项目的基础内核待确认（OSKernel2021-404、ByteOS、Titanix、UMI、NightHawkOS）。NightHawkOS 的 README 能支持组件级复用。OSKernel2021-404、NPUcore、ByteOS、NightHawkOS 的项目级许可证待确认，依赖或用户程序的许可证只适用于各自声明范围。[固定提交和上游地址](source_snapshot_index.json)

## ChCore 随附 ELF 核验

固定提交 `ff0d5de7c5b01fe46340bf12f1592965f754a812` 随附的 `build/kernel.img` 为小端 64 位 RISC-V 可执行文件（`e_machine=243`、`e_type=ET_EXEC`），没有 `PT_INTERP`，入口地址为 `0xfffffff080200000`。文件大小为 6,818,848 字节，SHA-256 为 `a93d8d54048fa403df3427a0d492ff5b0dfd4e161710e48010a4a560b7b0200e`。

| 证据位置 | 核对结果 |
| --- | --- |
| `.config:1–2` | 工具链前缀为 `riscv64-linux-gnu-`，平台为 `visionfive2`。 |
| `build/kernel/CMakeFiles/kernel.img.dir/flags.make:12–14` | 保存了 `-march=rv64imafd`、`-mabi=lp64` 和 RISC-V 宏定义。 |
| `build/kernel/CMakeFiles/kernel.img.dir/link.txt:1` | 保存了通过 `riscv64-linux-gnu-gcc` 链接 `kernel.img` 的命令。 |
| `kernel/arch/riscv64/main.c:55`、`kernel/mm/mm.c:73` | 源码调用为 `mm_init(fdt_get_mem_info())`，项目内存在 `mm_init` 定义。 |
| `build/kernel.img` 指令与符号表 | `main` 从 `0xfffffff080206084` 开始。在 `0xfffffff08020610c` 解码 `auipc ra, 0xa` 与 `jalr ra, -1820(ra)`（指令字 `0000a097`、`8e4080e7`），计算目标为 `0xfffffff08020f9f0`，与 ELF 中已定义的 `mm_init` 一致。 |

本次核验适用于随附 ELF 中的这一处调用。ChCore 的源码重链、实际构建日志和其他调用绑定待验证。原 A7.2 Release 中的构建上下文覆盖仍为 3 个项目。[原发布覆盖清单](build_context_report.json)

## 11 个项目的构建入口与证据

| 项目 | 固定源码入口 | 已有证据及缺口 |
| --- | --- | --- |
| OSKernel2021-404 | `README.txt:1–7`、`Makefile:3–4` | K210 与 QEMU 有独立配方。仓库有启动固件，内核 ELF 和最终调用绑定待复验。 |
| FTL OS | `code/libc-test/Makefile:1–3`、同目录下的 `static.txt` 和 `dynamic.txt` | 随附 static 和 dynamic ELF 的两处 `memstream.c` 调用均指向 musl。4 条固定源码重链记录仍需原 Buildroot musl 工具链生成 ELF、符号和链接 Map。 |
| NPUcore | `os/Makefile:2`、`bash-5.1.16/Makefile` | 随附 Bash 中 38 个已核对的调用未激活。启用内置 libintl 的两种配置各有 8 条最终绑定待验证，需核对归档成员和链接目标。 |
| OSKernel2022-X | `Makefile:24–26`、`README.md:13–14` | 有构建规则及编译工具版本。随附 `bootloader/payload.bin` 为原始字节，最终调用绑定待复验。 |
| ByteOS | `Makefile:67–71`、`rust-toolchain.toml:6` | 有 RISC-V 构建和运行入口，待取得构建日志和带符号内核 ELF。 |
| Titanix | `Makefile:1–8`、`kernel/Makefile:2`、`.gitmodules:1–3` | 根文件系统子模块的固定版本已取得。仓库有启动固件，内核链接待复验。 |
| UMI | `Makefile:1,14–16`、`mizu/kernel/Cargo.toml` | 有 Rust RISC-V64 构建入口，待取得内核 ELF、链接输入及构建日志。 |
| ChCore | `.config:1–2`、`kernel/CMakeLists.txt:20–22` | 随附 RISC-V64 ELF 已核对 `main → mm_init`。源码重链及其他调用待验证。 |
| Pantheon | `Makefile:1`、LTP `pthread_mutex_lock/NOTES` | 两处 `free()` 的静态解析结果为外部调用。2 条最终绑定仍需原 LTP 生成配方和相应 ELF 或链接 Map。 |
| NightHawkOS | `kernel/Makefile:5–10`、`kernel/Cargo.toml:20` | 构建入口覆盖 RISC-V64 和 LoongArch64。内核构建与链接验证需要固定 `lib/osfs` 源码。 |
| NoAxiom | `Makefile:30–39,109`、`rust-toolchain.toml:13` | 有 RISC-V64 与 LoongArch64 构建条件，待取得两种配置的产物、构建日志与链接输入。 |

A7.2 的既有 22 条待验证构建上下文记录继续保留。当前 Windows 环境缺少匹配的交叉工具链，Linux 子系统返回访问拒绝。真实模型生成仍需在部署机启动 `.env` 配置的 Ollama 服务，确定性分析与报告导出可离线演示。[评审复跑说明](../../../README.md#评审演示)
