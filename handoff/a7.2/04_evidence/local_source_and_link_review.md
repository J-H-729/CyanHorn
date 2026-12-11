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

对同批快照中的 Cargo 清单逐项检索，还找到以下与比赛 Git 依赖包名、版本号相同的源码目录。恢复工具将普通文件留存在 `candidate-git/`，并在 `recovery.json` 记录供体提交、目录对象、供体锁文件及附件 SHA-256。供体锁文件中出现的同名条目可用于追查来源，比赛的精确 Git 提交仍需独立核验。

| 比赛依赖 | 供体及其锁文件线索 |
| --- | --- |
| `fatfs 0.4.0` | ByteOS 的根锁文件记录 `yfblock/rust-fatfs@3b45ddc5`，NightHawkOS 锁定 `EchudeT/rust-fatfs@e656ae24`。NoAxiom 的工作区锁文件记录一个本地包。 |
| `loongArch64 0.2.5` | NoAxiom 的工作区锁文件记录 crates.io 来源，NightHawkOS 锁定 `adong660/loongArch64@33e06725`。 |
| `lwext4_rust 0.2.0` | Pantheon 的根锁文件记录一个本地包，NightHawkOS 锁定 `EchudeT/lwext4_rust@d546cf34`。 |
| `printf-compat 0.1.1` | Pantheon 的根锁文件记录 crates.io 来源，NightHawkOS 锁定 `EchudeT/printf-compat@5f5c9cc3`。 |

以下命令重新生成 `vendor/`、原锁文件、逐包来源清单 `recovery.json` 及中文恢复说明。输出使用新目录。可用 `--crate-cache` 指向另行取得的本地 `.crate` 归档目录，脚本会按比赛锁文件核验归档字节后导入。

```powershell
python .\handoff\a7.2\04_evidence\recover_nighthawk_vendor.py --repos $root --output ..\CyanHorn-validation\reports\nighthawk-vendor-rerun
```

### 从 crates.io 补齐注册表依赖

在 `CyanHorn` 目录打开 PowerShell。以下命令先检查本地缓存和固定源码快照，再从 crates.io 官方下载站获取剩余的包。每个原始归档的 SHA-256 必须与比赛提交的 `Cargo.lock` 一致，才能存入缓存并用于生成 `vendor/`。

```powershell
$validation = '..\CyanHorn-validation'
$repos = Join-Path $validation 'KernPrism_A7_2_Source_Snapshots\repos'
$cache = Join-Path $validation 'crate-cache\nighthawk-db76d076'
$out = Join-Path $validation 'reports\nighthawk-registry-complete'
.\.venv\Scripts\python.exe .\handoff\a7.2\04_evidence\recover_nighthawk_vendor.py --repos $repos --crate-cache $cache --fetch-missing --output $out
```

下载中断或校验失败时可重跑同一条命令，已经通过校验的归档会从缓存复用。成功后打开 `$out\恢复说明.md` 核对注册表依赖是否达到 95/95。逐包的来源、校验值和文件数在 `$out\recovery.json`。

从 `CyanHorn` 目录运行下面的命令。程序先检查本次恢复清单，再选择当前 Windows 账号能读取的 A7.2 项目数据。已有数据不可用时，它会用本地发布 ZIP 和交接清单中的 SHA-256 恢复一份数据副本。终端会打印实际数据目录、恢复数量和已选中 NightHawkOS 的地址。打开该地址并点「生成描述」，即可看到「构建依赖恢复记录」。

```powershell
.\.venv\Scripts\python.exe .\scripts\view_nighthawk_recovery.py
```

### 获取并核验锁定的 Git 提交

在运行网页服务的 PowerShell 中按 `Ctrl+C`，然后在 `CyanHorn` 目录运行：

```powershell
.\.venv\Scripts\python.exe .\scripts\view_nighthawk_recovery.py --verify-git
```

程序从比赛提交读取 `Cargo.lock`，核对恢复清单的锁文件 SHA-256，再从其中指定的 GitHub 仓库按完整提交号获取各依赖。它对缓存的裸仓库运行 `git fsck`，记录提交号、源码树对象以及树中引用的子模块。单个依赖获取失败时，终端显示 Git 错误，其余依赖继续核验。重跑会复用已核验提交。

终端和网页中的“Git 固定提交”数量表示已取得并核验的仓库版本。子模块内容、Cargo 目录打包和离线构建仍需分别验证。裸仓库存放在本次恢复目录的 `git-sources/`，合并报告为同目录的 `recovery-with-git.json`。成功启动后在 NightHawkOS 描述页再次点击「生成描述」。以后普通启动也会读取与原始恢复清单对应的合并报告。

### 核对候选开发仓库

取得本地开发仓库后，可在同一条恢复命令中加入 `--candidate-repo <仓库路径>`。默认检查该仓库所有本地引用可达的提交，使用 `--candidate-rev <提交或标签>` 可仅核对一个版本。工具直接读取 Git 对象，也支持裸仓库。

工具分别核对 `kernel/`、`user/`、`Cargo.toml`、`Cargo.lock`、`.cargo/config.toml` 和 `rust-toolchain.toml`。报告列出各路径的对象 ID、最佳匹配以及包含 `lib/` 的最佳候选。多个提交共享相同的六个指纹和相同的 `lib/`、`vendor/` 对象时合为一组，最多展示 12 组。所有指纹完全吻合的候选，其不同 `lib/` 对象均计入汇总。工具按清单检查本地包的名称、版本、比赛清单声明的路径以及库入口文件。逐项结果保存在 `candidate_check`，候选源码仍需原始发布或构建记录佐证。

项目描述和深度比对会按项目编号和完整提交号显示依赖恢复记录。仓库内置的是上次已提交的清单。用 `--recovery-manifest <新输出目录>/recovery.json` 启动 `scripts/run_app.py` 或生成命令行报告，可查看本次核对的结果。

### RustFlyer/OS 的两个候选版本

开发仓库的 996 个可达提交中有两个提交匹配全部六项指纹，两者的 22 个本地包都通过了清单与库入口检查。将范围扩大到比赛提交实际收录的 13 个顶层条目，逐项比较 Git 对象、类型和文件模式，得到以下结果。

| 开发提交 | 顶层条目吻合数 | 有差异的条目 | `common::test_more_fs` 行为 |
| --- | ---: | --- | --- |
| `3b2a7397` | 12/13 | README.md | 返回传入的路径 |
| `db512ed0` | 11/13 | README.md、docs/ | 将路径中的六种 `mkfs.*` 名称替换为 `mkfs.ext2` |

`db512ed0` 是 `3b2a7397` 的直接父提交。比赛 README 在开发版末尾追加了开发仓库链接。比赛的 `docs/` 与子提交的目录对象完全一致。两棵 `lib/` 之间仅 `common/src/lib.rs` 不同，另外 21 个包的目录对象逐一相同。候选补充包采用 `3b2a7397` 的完整 `lib/`，并在 `comparison/` 中保留父提交的差异文件。比赛实际使用的版本仍需提交清单、构建日志或可用于区分两种实现的比赛产物确认。

比赛 Makefile 第 261、355 行引用 `submit/vendor.tar.gz`。两个开发提交均含同一份归档，SHA-256 为 `9c65799e76722a65585e6f6179d90eeef63692846870c5935ddd96e273101f54`。归档中的 101 个包逐一匹配比赛锁文件的包名和版本。已核对归档自带清单的完整文件集合，以及 3,671 个文件各自的 SHA-256。95 个注册表包还匹配锁文件中的包校验值。6 个 Git 包的归档清单中 `package` 值为 `null`，这项检查本身不能确定其上游提交。

可在 `CyanHorn` 目录用以下命令复核两棵目录的差异。项目描述和深度比对报告会按比赛提交和锁文件摘要载入此项独立复验。[逐包来源记录](../../../src/osinsight/data/nighthawk_source_review.json)

```powershell
$dev = '..\CyanHorn-validation\RustFlyer-OS.git'
git -C $dev diff db512ed0 3b2a7397 -- lib
git -C $dev rev-parse 3b2a7397:docs db512ed0:docs
git -C $dev rev-parse 3b2a7397:submit/vendor.tar.gz db512ed0:submit/vendor.tar.gz
```

### 用候选源码验证离线构建

验证包 `NightHawkOS-db76d076-offline-build-v2.pyz` 自带比赛提交的构建文件、`3b2a7397` 的 `lib/` 和展开后的候选 `vendor/`。每次运行都在新目录使用独立 Cargo 缓存，按比赛 Makefile 的顺序先编用户程序、再编内核。两个架构均使用 release、默认 features 和 `cargo build --frozen`。顶层 `make all` 会先删除 `.cargo` 再复制 `submit/config.toml`，这份输入没有收录该文件。验证程序直接使用比赛已提交的 `.cargo/config.toml`，执行两个子 Makefile 对应的 Cargo 命令。成功后逐个核对内核的 ELF 架构、可执行类型和入口所在的可执行段。

在 Windows MSVC 宿主上，验证程序设置 `CARGO_PROFILE_RELEASE_BUILD_OVERRIDE_OPT_LEVEL=2`。这样编译宿主构建脚本及其依赖时，编译器会移除 `kernel/build.rs` 未使用的目标内核符号引用，解决 `link.exe` 查找 `_skernel` 等符号时的 LNK2019 错误。此次调整无需修改候选 Rust 源码。

在具备 Rustup 与宿主编译工具的机器上，联网准备工具链只需执行一次。Windows 的 MSVC 宿主需要 Visual Studio C++ 构建工具。Linux 可直接用 Python 3.8 或更高版本运行同一份验证包。

```powershell
rustup toolchain install nightly-2025-01-18 --profile minimal
rustup target add --toolchain nightly-2025-01-18 riscv64gc-unknown-none-elf loongarch64-unknown-none
```

在 `CyanHorn` 目录中用下面的命令离线复跑。`--loongarch-qemu` 会在两项默认构建后，单独用上游的 `--no-default-features --features qemu` 构建 LoongArch 内核。程序打印结果目录，其中有各配置的日志、生成的 ELF 和 `build-result.json`。任一配置失败时总退出码为 1，成功配置的产物会保留。具备可核验的 LS2K1000 DP 板卡设备树时可附加 `--board-dtb "实际的文件路径"`，报告会记录其 SHA-256。

```powershell
.\.venv\Scripts\python.exe ..\CyanHorn-validation\releases\NightHawkOS-db76d076-offline-build-v2.pyz --results ..\CyanHorn-validation\reports --loongarch-qemu
```

使用指定 nightly 和候选补充包，RISC-V 默认配置生成 `kernel-rv`，LoongArch 的 QEMU 配置生成 `kernel-la-qemu`。两份内核均通过 ELF 核验。LoongArch 默认板卡配置在 `kernel/src/osdriver/mod.rs:53` 停止编译，缺少 `board/loongarch/ls2k1000_dp.dtb`。比赛和候选快照均未收录它，已有 `docs/loongarch.dts` 描述的是 QEMU 平台。本机另用 `--linker D:\msys64\ucrt64\bin\ld.lld.exe` 对两个架构的 lwext4 静态库完成整库可重定位链接。[本次验证记录](../../../src/osinsight/data/nighthawk_build_check.json)

### 用 QEMU 观察候选内核启动

本地验证目录的 `releases/nighthawk-boot-db76d076/` 含上述两份 ELF、原始 `build-result.json`、`verify_nighthawk_boot.py` 和 `minimal-ext4.img`。测试盘用候选依赖自带的 `lwext4-mkfs` 在普通文件中创建，大小为 64 MiB，块大小 4096 字节。该测试盘用于观察设备、文件系统和内置 init 程序的启动，未包含比赛测试集或 BusyBox。

在本机已有的 MSYS2 UCRT64 环境中安装 QEMU。若已安装两个系统模拟器，可直接运行验证程序。

```sh
pacman -S --needed mingw-w64-ucrt-x86_64-qemu
```

在 `CyanHorn` 目录的 PowerShell 中执行以下命令。验证程序核对两个内核的 SHA-256，在本次结果目录下为每个模拟器创建独立的临时快照目录，退出后回收。结果包含模拟器版本、命令行、串口原文和宿主诊断信息。要使用其他原始 ext4 磁盘镜像，可传入 `--disk` 指定路径。

```powershell
.\.venv\Scripts\python.exe ..\CyanHorn-validation\releases\nighthawk-boot-db76d076\verify_nighthawk_boot.py --qemu-dir D:\msys64\ucrt64\bin --results ..\CyanHorn-validation\reports
```

程序打印本次 `boot-result.json` 所在的目录。每个架构默认观察 60 秒。串口出现文件系统初始化成功标记后，验证程序识别两种用户提示：`please input app name:`，或 `NighthawkOS Quick Command Guide:` 之后出现的当前目录提示符。后者由 `user/src/initproclib.rs` 的 `usershell()` 打印，路径缓冲区长 64 字节，末尾跟一个冒号。若捕获内核 panic，报告优先记录 `guest_panic`。

QEMU 11.1.3 实测中，RISC-V 已初始化文件系统并显示用户命令提示符。LoongArch 默认直接加载该 QEMU 配置 ELF 时，串口没有输出。单独采集的指令跟踪显示从物理地址 `0x80200000` 进入内核，在 `0x8020001c` 写入 CRMD 启用地址转换后，下一段记录位于 `0x0`，被解码为非法指令。另用 MSYS2 随附的 EDK2 固件启动时，观察到的是 UEFI Shell。使用的磁盘为最小 ext4 测试盘，本次未运行比赛用例。

### LoongArch QEMU 11.1 的独立适配验证

QEMU 从物理地址 `0x80200000` 进入内核。原代码启用分页时只准备了高地址直接映射窗口，此时下一条指令仍在低地址。适配版在切换时为内核态临时建立低地址映射，跳入高地址代码后立即撤销。串口使用 QEMU 设备树指定的 `0x1fe001e0`。在本次单核、1 GiB 的 virt 机器上，低 256 MiB 与高 768 MiB RAM 分开，适配版将物理页分配限制在内核所在的连续高地址内存范围。上述设置仅供 LoongArch 的 QEMU 验证使用。[适配补丁](nighthawk-loongarch-virt.patch)

在 `CyanHorn` 目录执行下列命令，可从哈希已核对的 v2 离线包重建。验证程序只给新解压的副本应用补丁，使用原先的 `nightly-2025-01-18`、`--frozen`、`--no-default-features --features qemu` 和最小 ext4 盘。程序打印新报告目录，其中包含适配版 ELF、补丁副本、构建日志、串口记录和 `adapted-result.json`。

```powershell
$v = '..\CyanHorn-validation'
.\.venv\Scripts\python.exe handoff\a7.2\04_evidence\verify_nighthawk_loongarch_virt.py --bundle "$v\releases\NightHawkOS-db76d076-offline-build-v2.pyz" --disk "$v\releases\nighthawk-boot-db76d076\minimal-ext4.img" --qemu D:\msys64\ucrt64\bin\qemu-system-loongarch64.exe --results "$v\reports"
```

### 核对没有 Git 历史的源码 ZIP

在仓库根目录运行。把示例 ZIP 路径换成实际收到的文件，输出指向新目录。

```powershell
$root = '..\CyanHorn-validation\KernPrism_A7_2_Source_Snapshots\repos'
python .\handoff\a7.2\04_evidence\recover_nighthawk_vendor.py --repos $root --candidate-zip 'D:\NightHawkOS-source.zip' --output ..\CyanHorn-validation\reports\nighthawk-zip-review
```

ZIP 的顶层或唯一一层外包装目录应包含工作区 `Cargo.toml`。输出记录归档 SHA-256、六项指纹各自的文件增删、字节差异和可执行位差异。Windows 工具省略 Unix 权限时，报告会注明文件内容是否一致、哪些 Git 目录指纹仍不能确认。

当六项文件内容全部一致、已知权限相符且发现名称、版本、路径及库入口均符合条件的本地包时，输出会附上独立的 `candidate-lib.zip`，保留完整的候选 `lib/` 目录。该附件继续按候选材料记录。

ZIP 内原始 `.crate` 归档的 SHA-256 与比赛锁文件一致时，工具将归档内容恢复到 `vendor/` 并记入已恢复数量。对于仅有 `vendor/` 源文件的包，工具比对清单记载的包校验值、包名、版本、文件集合和逐文件 SHA-256。符合的材料单列在 `candidate-vendor/`，仍需原始 `.crate` 归档佐证。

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
