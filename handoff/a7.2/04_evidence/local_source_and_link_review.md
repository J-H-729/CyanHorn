# A7.2 本地源码与链接复验

## NightHawkOS 的离线构建输入

固定提交 `db76d0767aaf6697364aab7508b4593bce2b345b` 的 `kernel/Cargo.toml` 和 `user/Cargo.toml` 合计引用 20 个不同的本地依赖目录。`config` 同时用于内核、构建脚本和用户库，计为一个目录。逐项查询该提交的 Git 树，以下 `lib/` 子目录全部缺失。

`arch`、`common`、`config`、`driver`、`executor`、`id_allocator`、`logger`、`mm`、`mutex`、`net`、`osfs`、`osfuture`、`polyhal-macro`、`pps`、`shm`、`signal`、`simdebug`、`systype`、`timer`、`vfs`。

`.cargo/config.toml` 启用离线模式，将 crates.io 和若干 Git 依赖重定向到 `vendor/`。该目录也缺失。`Cargo.lock` 将 `osfs` 记为 `0.1.0`，缺少对应的源码提交号。README 第 177 行给出了项目开发仓库，可用于追查与比赛版本匹配的归档及版本凭据。[README 指向的开发仓库](https://github.com/RustFlyer/OS)

在 `CyanHorn` 目录可复核清单、Cargo 配置和缺失目录。最后一行在该提交返回空结果。

```powershell
$root = '..\CyanHorn-validation\KernPrism_A7_2_Source_Snapshots\repos'
$repo = Join-Path $root '2025_nighthawkos.git'
$commit = 'db76d0767aaf6697364aab7508b4593bce2b345b'
git -C $repo show "${commit}:kernel/Cargo.toml"
git -C $repo show "${commit}:user/Cargo.toml"
git -C $repo show "${commit}:.cargo/config.toml"
git -C $repo ls-tree $commit -- lib vendor
```

### 从本地固定快照恢复的依赖

2026 年 12 月 10 日根据原提交的 `Cargo.lock` 复查了全部 125 个包。按包的来源计数如下。

| 来源 | 包数 | 已取得的材料 |
| --- | ---: | --- |
| crates.io | 95 | 58 个包已从其他固定快照恢复，覆盖 2,247 个清单文件。余下 37 个包的版本和注册表归档 SHA-256 已知。 |
| Git | 6 | 锁文件给出了 6 个完整提交号。11 个项目仓库及 Titanix 的子模块仓库中均无这 6 个提交对象。 |
| 本地工作区 | 24 | 比赛提交含 `kernel`、`user_lib`。两个 Cargo 清单直接引用的 20 个 `lib/` 包以及锁文件中的 `ext4`、`fat32` 仍缺源码。 |

恢复的 58 个包分别取自 NPUcore（1）、ByteOS（3）、Pantheon（13）和 NoAxiom（41）。每个包均匹配包名、版本、锁文件与供体清单记载的包校验值，并逐个核对供体清单内的文件 SHA-256。这次恢复的是可追溯的依赖文件集合。原始比赛归档中的目录布局、可能的本地补丁和完整离线构建仍待核实。

以下命令重新生成 `vendor/`、原锁文件、逐包来源清单 `recovery.json` 及中文恢复说明。输出使用新目录。可用 `--crate-cache` 指向另行取得的本地 `.crate` 归档目录，脚本会按比赛锁文件核验归档字节后导入。

```powershell
python .\handoff\a7.2\04_evidence\recover_nighthawk_vendor.py --repos $root --output ..\CyanHorn-validation\reports\nighthawk-vendor-rerun
```

### 核对候选开发仓库

取得本地开发仓库后，可在同一条恢复命令中加入 `--candidate-repo <仓库路径>`。默认检查该仓库所有本地引用可达的提交，使用 `--candidate-rev <提交或标签>` 可仅核对一个版本。工具直接读取 Git 对象，也支持裸仓库。

工具分别核对 `kernel/`、`user/`、`Cargo.toml`、`Cargo.lock`、`.cargo/config.toml` 和 `rust-toolchain.toml`。报告列出各路径的对象 ID、最佳匹配以及包含 `lib/` 的最佳候选。多个提交共享相同的六个指纹和相同的 `lib/`、`vendor/` 对象时合为一组，最多展示 12 组。所有指纹完全吻合的候选，其不同 `lib/` 对象均计入汇总。工具按清单检查本地包的名称、版本、比赛清单声明的路径以及库入口文件。逐项结果保存在 `candidate_check`，候选源码仍需原始发布或构建记录佐证。

项目描述和深度比对会按项目编号和完整提交号显示依赖恢复记录。仓库内置的是上次已提交的清单。用 `--recovery-manifest <新输出目录>/recovery.json` 启动 `scripts/run_app.py` 或生成命令行报告，可查看本次核对的结果。

## Pantheon 的两处 `free()` 调用

复验对象是提交 `40e403a9834b89f3d92cab0e89eaf28c6dddabeb` 的 `tests/24/ltp-full-20240524/testcases/open_posix_testsuite/stress/threads/pthread_mutex_lock/s-c2.c`。两条 A7.2 记录位于 `main`，源码字节区间分别为 `[8764, 8781)` 和 `[10519, 10536)`。

本地使用 Clang 和 LLD 23.1.5，目标为 RISC-V Linux `rv64gc/lp64d`。测试源码及其辅助文件取自 Pantheon，musl 头文件、启动文件、静态库和 `libgcc.a` 取自 NPUcore 固定提交 `fd7310cecc9d472870e06e5874b7e2b4c9a344f5` 中的 `riscv64-linux-musl-cross` 工具链。保留调试行表及重定位，关闭优化和链接松弛。以下地址均属于这次静态链接得到的 ELF。

| 源码行 | 调用地址 | `auipc`、`jalr` 指令字 | 解码目标 | 链接 Map 的定义 |
|---|---|---|---|---|
| 310 | `0x12bb6` | `00001097`、`eb6080e7` | `0x13a6c` | `libc.a(free.lo)` 中的 `free` |
| 379 | `0x12e58` | `00001097`、`c14080e7` | `0x13a6c` | `libc.a(free.lo)` 中的 `free` |

两处 `R_RISCV_CALL_PLT` 重定位均引用 ELF 已定义的 `free`。DWARF 行表将两处调用分别定位到第 310 和 379 行，机器指令解码的地址也与符号表相符。以上验证的是本地重建配置的链接结果。原 A7.2 配置及参赛产物的实际绑定仍待取得对应的构建记录。

### 复跑

在 `CyanHorn` 目录运行。脚本需要 Git、支持 RISC-V 的 Clang、LLD 和 Python。`readelf` 用于检查成品。下例使用本机 MSYS2 的安装路径，输出目录须为新目录。

```powershell
$env:Path = 'D:\msys64\ucrt64\bin;' + $env:Path
$root = '..\CyanHorn-validation\KernPrism_A7_2_Source_Snapshots\repos'
$out = '..\CyanHorn-validation\reports\pantheon-rerun'
python .\handoff\a7.2\04_evidence\rebuild_pantheon_sample.py --historical-source-root $root --output $out
readelf -Wr "$out/s-c2.elf" | Select-String '\bfree \+ 0'
readelf -Ws "$out/s-c2.elf" | Select-String '\bfree$'
readelf --debug-dump=decodedline "$out/s-c2.elf" | Select-String 's-c2\.c\s+(310|379)\s'
Select-String '\(free\.lo\):\(\.text\.free\)' "$out/s-c2.map"
```

两次独立构建得到逐字节相同的产物。`s-c2.elf` 的 SHA-256 为 `2d6d803391f48bc105e8bb49ddc87622cc020c8ea688b76d69897249c8072511`，`s-c2.map` 的 SHA-256 为 `5098a3f50209dfb95aaaa269210892f006b4301ad8c88f37f127f3850c32f362`。
