# CyanHorn

Evidence-grounded description and comparison for education-oriented operating-system kernel projects.

The system combines deterministic source analysis, historical-project retrieval, an LLM agent, and
fixed-source evidence verification. It produces human-readable project descriptions and comparison
reports for historical competition submissions and newly uploaded C projects.

## 评审演示

历史作品浏览、ZIP 上传比对和报告导出可以离线执行。下载依赖、历史数据和演示源码时需要联网。已复跑的组合是代码 [`a3c8c40`](https://github.com/J-H-729/CyanHorn/tree/a3c8c40ad9c788c6b23fdf784046a1d4bda20daa) 与 [KernPrism A7.2 数据](https://github.com/J-H-729/CyanHorn/releases/tag/kernprism-a7.2)。

- [xv6 与 OSKernel2021-404 比对报告](docs/demo/xv6-vs-oskernel2021-404.md)。8 组候选函数配对提供 16 处固定源码引用，函数行为仍由人工复核。
- [8 组函数的固定源码复核](docs/demo/xv6-vs-oskernel2021-404-source-review.md)。逐组记录共同职责、实现差异和运行验证范围。
- [NPUcore 构建证据截图](docs/demo/npucore-build-evidence.png)。随附 Bash 的构建证据显示，覆盖范围内的 38 处源码调用均未激活。
- [固定源码、元数据与构建核验](handoff/a7.2/04_evidence/source_and_build_verification.md)。包含 11 个项目的源码索引和 ChCore 随附 ELF 的调用绑定核验。

### 安装 Windows 演示环境

在仓库根目录打开 PowerShell。需要 Git 和 Python 3.11 或更新版本，已用 Python 3.13 实测。如果 `python` 指向较旧版本，将 `$bootstrapPython` 改为已安装的新版本 `python.exe` 完整路径。

```powershell
$bootstrapPython = 'python'
& $bootstrapPython --version
& $bootstrapPython -m venv .venv
if ($LASTEXITCODE -ne 0) { throw '虚拟环境创建失败，请检查 Python 版本和路径' }
$python = '.\.venv\Scripts\python.exe'
& $python -m pip install -e '.[ui,c-index]'
if ($LASTEXITCODE -ne 0) { throw '依赖安装失败，请检查上方输出' }
& $python -m pip check
```

### A7.2 数据交付

在仓库根目录下载 [数据 ZIP](https://github.com/J-H-729/CyanHorn/releases/download/kernprism-a7.2/KernPrism_A7_2_public_analysis.zip) 和 [SHA-256 文件](https://github.com/J-H-729/CyanHorn/releases/download/kernprism-a7.2/KernPrism_A7_2_public_analysis.zip.sha256)，或者执行下列命令下载并恢复。恢复脚本校验压缩包和包内文件，成功时显示 `Verified and restored 149 payload files`。数据覆盖 11 个历史作品。

```powershell
$release = 'https://github.com/J-H-729/CyanHorn/releases/download/kernprism-a7.2'
$archive = 'KernPrism_A7_2_public_analysis.zip'
foreach ($file in @($archive, "${archive}.sha256")) {
    curl.exe --fail --location --remote-name "$release/$file"
    if ($LASTEXITCODE -ne 0) { throw "Release 下载失败 $file" }
}
$sha = ((Get-Content -LiteralPath "${archive}.sha256" -TotalCount 1) -split '\s+')[0]
& $python .\handoff\a7.2\restore_dataset.py --archive $archive `
  --sha256 $sha --output .\kernprism_a7_2_data
```

重新恢复时使用新的输出目录。加载器通过 `version_manifest.json` 定位 `a2`、`a3`、`a4`、`a5` 和 `build_context`。[A7.2 交接说明](handoff/a7.2/README.md) · [读取接口](handoff/a7.2/03_interface/handoff_specification.md) · [数据字典](handoff/a7.2/03_interface/data_dictionary.md)

### 打包 xv6 并运行比对

使用 Git 获取指定提交，并将该提交的 `kernel` 目录导出为 ZIP。

```powershell
$xv6Commit = 'fa2ddcb7ca87a77af579380a6eafd5aff163b44f'
New-Item -ItemType Directory -Force .\data\cache | Out-Null
$xv6Repo = '.\data\cache\xv6-riscv'
$zipPath = Join-Path (Get-Location) 'data\cache\xv6-kernel-fa2ddcb.zip'
git init --quiet $xv6Repo
git -C $xv6Repo fetch --depth 1 --no-tags https://github.com/mit-pdos/xv6-riscv.git $xv6Commit
if ($LASTEXITCODE -ne 0) { throw '无法取得 xv6 固定提交' }
git -C $xv6Repo archive --format=zip --output=$zipPath $xv6Commit kernel
```

准备好含提交 `8ffb4015950058f318d91c327789c05fb51fe02f` 的 OSKernel2021-404 本地 Git 仓库后，可用 `--historical-source-repo` 从固定提交核验历史作品引用。上游可访问时，运行 `git clone https://gitlab.eduxiji.net/HappyEric/oskernel2021-404.git .\oskernel2021-404`。遇到 HTTP 403 时，可使用含同一提交的本地镜像。

```powershell
# 将路径替换为自己的 OSKernel2021-404 仓库或本地镜像
$historicalRepo = '.\oskernel2021-404'
git -C $historicalRepo cat-file -t '8ffb4015950058f318d91c327789c05fb51fe02f^{commit}'
if ($LASTEXITCODE -ne 0) { throw '历史源码仓库缺少固定提交，请检查路径或使用下文的离线启动命令' }
& $python .\scripts\run_app.py --data-root .\kernprism_a7_2_data `
  --historical-source-repo $historicalRepo
```

只有 A7.2 数据时，运行 `& $python .\scripts\run_app.py --data-root .\kernprism_a7_2_data` 即可浏览和比对。报告会标明缺少固定源码的历史引用。

取得成员 A 的源码快照包后，用 `--historical-source-root` 指定解压后的 `repos/`，即可按选中的历史作品自动定位源码。[多项目源码核验说明](handoff/a7.2/03_interface/handoff_specification.md#固定源码核验)

1. 打开 `http://127.0.0.1:8000`，在「历史作品库」点击 NPUcore，展开「构建证据」中的一条调用。
2. 切换到「深度比对」，上传 `data/cache/xv6-kernel-fa2ddcb.zip`，填写检索词 `C RISC-V memory kalloc scheduler filesystem`，历史作品保持自动检索。两次复跑分别约 30 秒和 107 秒，请等待页面返回结果。
3. 确认 5 个历史候选中 OSKernel2021-404 排名第一，报告显示 8 组函数配对。提供历史固定源码时，示例中的 16 处引用均可核验。点击「下载 HTML」和「下载 Markdown」保存报告。

ZIP 上传适用于小于 16 MiB、包含 `.c` 文件的压缩包。导入器保留 C 文件的路径与内容，并为上传内容建立独立快照。通过固定 Git 提交导入可保留原仓库的提交信息。启动界面时还可传入 `--new-data-root` 选择预先索引的待比作品，或传入 `--new-source-repo` 核验其固定源码。

### 验证与 Windows 排错

安装上述依赖后运行离线单测。若本机的 SOCKS 代理导致客户端测试报告缺少 `socksio`，可仅在这次离线测试期间设置 `NO_PROXY=*`，运行后恢复原值。

```powershell
$savedNoProxy = $env:NO_PROXY
try {
    $env:NO_PROXY = '*'
    & $python -m unittest discover -s tests -v
} finally {
    $env:NO_PROXY = $savedNoProxy
}
```

若 `setuptools` 构建在含花括号的临时路径中报 `invalid variable`，可将本次 PowerShell 会话的 `TEMP` 和 `TMP` 指向普通可写目录，再重试安装。例如使用新建的 `.venv/pip-tmp`。

## 实现概览

`osinsight.retrieval.BM25Index` ranks parser-produced project records without a
vector database. `DescriptionAgent` and `ComparisonAgent` use the shared LLM
client and validate JSON responses against the report schemas. `EvidenceValidator`
checks that report references point to files and line ranges inside a project.

`AnalysisOrchestrator` connects retrieval, candidate selection, description, and
comparison into one callable workflow.

`osinsight.analysis` performs the deterministic first pass over A7.1 and A7.2 data. It
summarizes architecture, groups functions into modules, reports call-graph
resolution and commit evolution, and compares two projects before an LLM is
asked to write a narrative report.

## 本地模型与作品描述

使用本地模型前，将 `.env.example` 复制为 `.env`，配置 `LLM_API_KEY`、`LLM_BASE_URL` 和 `LLM_MODEL`。`.env` 和原始源码数据保存在本地。

Generate the first local report from the restored A7.2 dataset after Ollama is running:

```powershell
$env:NO_PROXY = "localhost,127.0.0.1"
& $python .\scripts\generate_first_report.py
```

The script reads `kernprism_a7_2_data` by default. Pass
`--data-root .\kernprism_a7_1_data` to use the earlier handoff.

For a quick local smoke test, reduce the evidence and response size:

```powershell
& $python .\scripts\generate_first_report.py --evidence-limit 3 --max-tokens 4096
```

### 生成深度比对报告

以下示例将 `2025_nighthawkos` 作为待比作品，从其余 A7.2 项目中检索候选，选择得分最高的项目并生成 JSON 报告：

```powershell
& $python .\scripts\generate_comparison_report.py --project-id 2025_nighthawkos
```

报告默认保存到 `data/reports/comparison.json`，包含候选排名、架构和模块差异、函数配对、调用关系、历史统计及双方的固定提交、文件路径和行号。函数哈希相同与同模块同名候选分别标注。原始源码核验可使用报告中的仓库地址和固定版本定位。

使用 `--data-root` 指定历史数据目录。传入 `--new-data-root` 可从单独的 A7.1 或 A7.2 格式数据目录读取待比作品。传入 `--query` 可指定技术关键词，传入 `--with-llm` 可使用本地配置生成一段待复核的摘要。

### 核对固定版本源码

比对和描述报告都会检查引用的项目、函数名、文件路径与行号。比对时传入 `--new-source-repo` 和 `--historical-source-repo`，或描述时传入 `--source-repo`，还会从本地 Git 仓库读取固定提交的源码，核对函数字节区间和 SHA-256。比对报告的 `evidence_checks` 保留每条引用的核对结果。同名候选和模型生成的技术判断保留待复核标记。

### 导入外部 C 作品

```powershell
& $python .\scripts\index_c_project.py --repo $xv6Repo --commit $xv6Commit `
  --project-id mit_xv6 --project-name 'MIT xv6 RISC-V' --architecture RISC-V `
  --source-prefix kernel --output .\data\cache\xv6-index
& $python .\scripts\generate_comparison_report.py --new-data-root .\data\cache\xv6-index `
  --project-id mit_xv6 --new-source-repo $xv6Repo
```

C 示例导入器读取固定提交中指定目录的 `.c` 文件，记录函数、源码范围、同文件可识别的直接调用和该快照的提交日期。其他语言可使用成员 A 提供的 A7.1 或 A7.2 格式数据。

### 复跑含模型的系统验收

在仓库根目录运行以下命令。先按 [A7.2 数据交付](#a72-数据交付)恢复历史数据，并准备两个包含指定提交的本地 Git 仓库。

| 作品 | 上游仓库 | 固定提交 |
| --- | --- | --- |
| MIT xv6 RISC-V | [mit-pdos/xv6-riscv](https://github.com/mit-pdos/xv6-riscv) | `fa2ddcb7ca87a77af579380a6eafd5aff163b44f` |
| OSKernel2021-404 | [HappyEric/oskernel2021-404](https://gitlab.eduxiji.net/HappyEric/oskernel2021-404.git) | `8ffb4015950058f318d91c327789c05fb51fe02f` |

启动 Ollama，在 `.env` 中将 `LLM_BASE_URL` 指向 `http://127.0.0.1:11434/v1`，将 `LLM_MODEL` 设为本机已安装的模型名，并设置 `LLM_API_KEY=ollama`。原系统验收使用 `modelscope.cn/Qwen/Qwen3-4B-GGUF:latest`。

连接本机 Ollama 时，客户端会自动使用原生接口并关闭 Qwen3 思考输出，避免思考内容占满 JSON 报告的输出长度。

```powershell
$env:NO_PROXY = 'localhost,127.0.0.1'
& $python .\scripts\run_system_acceptance.py --data-root .\kernprism_a7_2_data `
  --xv6-repo $xv6Repo --oskernel-repo $historicalRepo
```

脚本导入 xv6，在 A7.2 中检索历史候选并对排名第一的 OSKernel2021-404 生成描述和比对报告。通过后，`data/reports/system-acceptance` 会保存 `acceptance.json`、`description.json` 和三种格式的比对报告（JSON、HTML、Markdown）。重复运行时用 `--output` 指定新的目录。

固定用例导入 23 个 C 文件、199 个函数和 1,062 条调用记录，从 11 个历史快照中返回 5 个候选。描述报告核验了 8 处源码引用，比对报告核验了 16 处。验收还将同一份 C 源码 ZIP 上传两次并核对两份结果、16 处源码引用与两个导出格式。固定样本中的 8 组同名函数均已完成静态语义复核。

### 简化人工核验

报告生成后，只需要输入项目编号。检查脚本会自动读取对应报告、固定提交和项目元数据，打印判断结果与源码链接：

```powershell
& $python .\scripts\check_report_evidence.py
```

脚本会自动检查 `data/reports` 下已有的全部报告。看到“已由项目元数据确认”即可结束。看到“需要打开固定提交源码确认”时，打开脚本输出的第一条链接，确认页面中的文件路径和代码内容与报告证据一致即可。

如果只检查一个项目，可以加上项目编号：

```powershell
& $python .\scripts\check_report_evidence.py --project-id 2021_oskernel404
```

如果报告不在默认目录，可以显式传入路径：

```powershell
& $python .\scripts\check_report_evidence.py `
  --project-id 2021_oskernel404 `
  --report .\data\reports\2021_oskernel404_description.json
```

## A7.1 handoff integration

After the A7.1 handoff is available on `main`, restore its verified dataset from
the repository root:

```powershell
& $python .\handoff\a7.1\restore_dataset.py --output .\kernprism_a7_1_data
```

The adapter reads `handoff_catalog.jsonl`, project metadata, functions, call
edges, structs, commits, and split JSONL files. Use
`AnalysisOrchestrator.from_kernprism("kernprism_a7_1_data", llm)` to build the
retrieval workflow from those records.

## A7.1 数据交付

- [交付说明与 11 个固定项目索引](handoff/a7.1/README.md)
- [复原数据与接口说明](handoff/a7.1/03_interface/handoff_specification.md)
- [AI 辅助质量审计](handoff/a7.1/02_quality/ai_quality_report.md)
