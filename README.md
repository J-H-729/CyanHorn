# CyanHorn

Evidence-grounded description and comparison for education-oriented operating-system kernel projects.

The system combines deterministic source analysis, historical-project retrieval, an LLM agent, and
fixed-source evidence verification. It produces human-readable project descriptions and comparison
reports for historical competition submissions and newly uploaded C, Rust, or mixed projects.

[比赛演示、固定样本与复验命令](handoff/competition/README.md)

## Local setup

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -e .
Copy-Item .env.example .env
```

Fill in `LLM_API_KEY`, `LLM_BASE_URL`, and `LLM_MODEL` in `.env`. Never commit
`.env` or raw source datasets.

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

Run the offline tests from PowerShell:

```powershell
$env:PYTHONPATH = "src"
python -m unittest discover -s tests -v
```

Generate the first local report from the restored A7.2 dataset after Ollama is running:

```powershell
$env:PYTHONPATH = "src"
$env:NO_PROXY = "localhost,127.0.0.1"
$env:no_proxy = "localhost,127.0.0.1"
python .\scripts\generate_first_report.py
```

The script reads `kernprism_a7_2_data` by default. Pass
`--data-root .\kernprism_a7_1_data` to use the earlier handoff.

For a quick local smoke test, reduce the evidence and response size:

```powershell
python .\scripts\generate_first_report.py --evidence-limit 3 --max-tokens 4096
```

### 生成深度比对报告

以下示例将 `2025_nighthawkos` 作为待比作品，从其余 A7.2 项目中检索候选，选择得分最高的项目并生成 JSON 报告：

```powershell
$env:PYTHONPATH = "src"
python .\scripts\generate_comparison_report.py --project-id 2025_nighthawkos
```

报告默认保存到 `data/reports/comparison.json`，包含候选排名、架构和模块差异、函数配对、调用关系、历史统计及双方的固定提交、文件路径和行号。报告分别标注相同哈希、同模块同名、声明改名后哈希一致、调用名称相近四种配对依据。

使用 `--data-root` 指定历史数据目录。传入 `--new-data-root` 可从单独的 A7.1 或 A7.2 格式数据目录读取待比作品。传入 `--query` 可指定技术关键词。使用 `--with-llm` 或在网页勾选「生成模型导读」，模型会从已形成的比对事实中选取两条。模型不可用时，网页仍提供源码对照和下载。

留空检索词时，系统会结合语言、架构、模块以及待比源码中的函数名和调用名排序。它从正常解析的非辅助目录提取符号，最多选取 12 个在历史项目中较少出现的函数名。网页和导出报告会列出实际使用的检索词。排名用于选择对照作品，函数及调用差异可在源码证据中查看。

可用下列命令复测已知来源的检索排名。脚本从每个固定提交按相同规则选择一个 C 或 Rust 文件，以统一文件名通过 ZIP 导入器重建索引，记录加入源码符号前后的原项目排名。每次复跑请指定新的输出文件。

```powershell
$v = '..\CyanHorn-validation'
.\.venv\Scripts\python.exe .\scripts\check_candidate_retrieval.py --data-root "$v\kernprism_a7_2_data" --source-root "$v\KernPrism_A7_2_Source_Snapshots\repos" --output "$v\reports\candidate-retrieval-rerun.json"
```

对异名函数，系统先在相同文件扩展名、行跨度和扣除函数名后字节数相同的定义中，检查替换声明名后的 SHA-256。每次最多核对 256 个待比定义，单个不超过 32 KiB，跳过候选超出 12 个的分组和简单返回模板。调用特征检索要求两侧至少共享两个少见调用名称、调用名称集合的交并比达到 0.6，且互为唯一最佳候选。报告默认最多展示 8 对。函数拆分、合并和运行时行为等价仍需另行验证。

有剩余展示名额时，系统还会检查跨模块的同名 C 或 Rust 文件。如果两边的文件名各自唯一，且至少有两个在各自文件内唯一定义的共同函数名，报告会列出其中尚未配对的同名函数。两边经核验的函数体仅由相同的一组无参调用语句组成时，报告可指出源码中调用次序的变化。

### 复测函数配对

固定样本包含四个内核提交的片段，以及 C、Rust 和跨语言的改写、拆合与无关对照。以下命令通过深度比对的网页上传入口测量候选精确率和召回率。每个案例指定历史作品，单独考察函数配对。每次运行请选新目录，结果中的 `summary.md` 链接到逐例导出。

```powershell
$v = '..\CyanHorn-validation'
.\.venv\Scripts\python.exe .\scripts\check_function_pairs.py --source-root "$v\KernPrism_A7_2_Source_Snapshots\repos" --xv6-repo .\xv6-riscv --output "$v\reports\function-pairs-rerun"
```

四个额外固定项目的独立复核样本位于 `tests/fixtures/function_pair_holdout.json`。在同一命令中加上 `--cases .\tests\fixtures\function_pair_holdout.json`，并改用新的输出目录，即可单独复跑。

深度比对还会用两侧的固定源码核对名称前后缀发生变化的 C 或 Rust 函数。程序检查形参数量及指针、引用所在位置，并在报告中列出共同的限定调用名、常量与运算、循环特征或直接返回的参数比较关系。只有名称候选在两侧均无歧义时才采用这条线索，每次最多检查 64 对。仅共享一对进入和退出记录的函数需要更多调用证据。该轮新增的串口、FAT 日期库及无关函数对照见 `tests/fixtures/function_pair_validation_v2.json`，可用同一脚本单独复跑。

### 导出历史作品描述

在「作品描述」中选择固定快照，点击「生成描述」后可下载 HTML 或 Markdown。报告包含中文概述、按路径归类的模块、代表函数、调用位置及代表提交。模型只选择概述采用的索引事实。缺少有效模型配置或模型输出格式错误时，页面会注明使用了索引自动摘要。

要对已恢复的数据集逐项生成两种文档并检查引用坐标，可在仓库根目录运行以下命令，`--output` 指向新目录。

```powershell
$env:PYTHONPATH = "src"
python .\scripts\check_description_catalog.py --data-root .\kernprism_a7_2_data --output .\data\reports\description-catalog --require-verified
```

### 核对固定版本源码

解压成员 A 的源码包后，在界面、比对或描述命令中传入 `--historical-source-root`，指向包含 11 个 `.git` 目录的 `repos`。在当前验收目录布局下，可从仓库根目录启动界面。

常规启动会在 A7.2 数据目录旁查找 `KernPrism_A7_2_Source_Snapshots/repos`。源码另存时，可在仓库根目录的 `.env` 设置 `KERNPRISM_SOURCE_ROOT` 为该 `repos` 的完整路径。报告会分别列出已经核验的实现差异，以及缺少源码或测试时仍待确认的结论。

```powershell
python .\scripts\run_app.py --data-root ..\CyanHorn-validation\kernprism_a7_2_data --historical-source-root ..\CyanHorn-validation\KernPrism_A7_2_Source_Snapshots\repos
```

两边都选自同一历史数据目录时，程序会按各自的项目编号与提交核验两边的引用。独立导入的作品可通过 `--new-source-repo` 提供源码。NightHawkOS 的依赖清单和 Pantheon 的本地链接结果见[成员 B 复验记录](handoff/a7.2/04_evidence/local_source_and_link_review.md)。

NightHawkOS 描述和比对报告中可查看比赛快照的依赖恢复记录，同时支持 HTML 和 Markdown 导出。核对开发仓库后，可通过 `--recovery-manifest` 传入新生成的 `recovery.json`。[候选开发版本核对方法](handoff/a7.2/04_evidence/local_source_and_link_review.md#核对候选开发仓库)

依赖恢复清单旁附有 `userspace-result.json`。项目描述、深度比对及其导出按比赛提交、候选提交和各架构内核 SHA-256 匹配实测结果。LoongArch 的 QEMU 适配版单独列出。

只有本地源码压缩包时，可用恢复工具的 `--candidate-zip` 核对六项指纹、封存候选 `lib/`，并从校验通过的原始 `.crate` 归档补齐第三方依赖。[源码 ZIP 的核对与恢复](handoff/a7.2/04_evidence/local_source_and_link_review.md#核对没有-git-历史的源码-zip)

比对和描述报告都会检查引用的项目、函数名、文件路径与行号。比对时传入 `--new-source-repo` 和 `--historical-source-repo`，或描述时传入 `--source-repo`，还会从本地 Git 仓库读取固定提交的源码，核对函数字节区间和 SHA-256。比对报告的 `evidence_checks` 保留每条引用的核对结果。同名候选和模型生成的技术判断保留待复核标记。

### 导入外部 C 或 Rust 作品

```powershell
python -m pip install -e '.[c-index]'
python .\scripts\index_c_project.py --repo .\xv6-riscv --commit HEAD `
  --project-id mit_xv6 --project-name 'MIT xv6 RISC-V' --architecture RISC-V `
  --source-prefix kernel --output .\data\cache\xv6-index
python .\scripts\generate_comparison_report.py --new-data-root .\data\cache\xv6-index `
  --project-id mit_xv6 --new-source-repo .\xv6-riscv
```

导入器读取固定提交中指定目录的 `.c` 和 `.rs` 文件，记录函数、源码范围和调用位置。对 Git 仓库还读取沿第一父提交回溯最近 150 条以内的全仓库记录，从有源码差异的提交中抽取最多三个时间点，列出文件及增删行数。只有源码的 ZIP 使用独立快照，历史留空。Rust 项目需安装 Node.js 并在仓库根目录运行 `npm install --prefix scripts`。Rust 索引覆盖源码中显式定义的函数、方法和异步函数，宏展开生成的函数不单独计入。Rust 调用位置可供核对，涉及类型和 trait 的调用目标保留未解析状态。

### 启动本地界面

```powershell
python -m pip install -e '.[ui]'
python .\scripts\run_app.py --data-root .\kernprism_a7_2_data
```

浏览器打开 `http://127.0.0.1:8000`。可浏览历史作品、调用本地模型生成描述、自动检索或手动选择历史作品进行比对，并下载 Markdown 或 HTML 报告。启动时传入 `--new-data-root` 可在比对页面选择单独准备的作品数据；传入 `--new-source-repo` 和 `--historical-source-repo` 可校验相应固定版本源码。

首页按快照展示架构分析总览。点击知识图谱中的函数可沿调用关系浏览，并查看源码路径和行号。DSM 的行和列分别对应调用模块和目标模块，桑基图用流带宽度展示同一组调用数。两张图都只计入已解析且两端位于当前快照的调用记录。

在「深度比对」页可上传含 `.c`、`.rs` 或两者的 ZIP。Rust 作品可直接打包 `src/` 或工作区中各 crate 的源码目录。请省略 `target/` 和 `.git/`，ZIP 须小于 16 MiB。系统对上传的源码建立固定快照并核验引用。Rust 上传只做静态分析，无需运行 Cargo 或构建脚本。

### 复跑系统验收

在仓库根目录运行以下命令。先按 [A7.2 数据交付](#a72-数据交付)恢复历史数据，并准备两个包含指定提交的本地 Git 仓库。

| 作品 | 上游仓库 | 固定提交 |
| --- | --- | --- |
| MIT xv6 RISC-V | [mit-pdos/xv6-riscv](https://github.com/mit-pdos/xv6-riscv) | `fa2ddcb7ca87a77af579380a6eafd5aff163b44f` |
| OSKernel2021-404 | [HappyEric/oskernel2021-404](https://gitlab.eduxiji.net/HappyEric/oskernel2021-404.git) | `8ffb4015950058f318d91c327789c05fb51fe02f` |

启动 Ollama，在 `.env` 中将 `LLM_BASE_URL` 指向 `http://127.0.0.1:11434/v1`，将 `LLM_MODEL` 设为本机已安装的模型名，并设置 `LLM_API_KEY=ollama`。本次验收使用 `modelscope.cn/Qwen/Qwen3-4B-GGUF:latest`。

连接本机 Ollama 时，客户端会自动使用原生接口并关闭 Qwen3 思考输出，避免思考内容占满 JSON 报告的输出长度。

```powershell
python -m pip install -e '.[ui,c-index]'
$env:NO_PROXY = 'localhost,127.0.0.1'
python .\scripts\run_system_acceptance.py --data-root .\kernprism_a7_2_data `
  --xv6-repo .\xv6-riscv --oskernel-repo .\oskernel2021-404
```

脚本导入 xv6，在 A7.2 中检索历史候选，生成 OSKernel2021-404 的作品描述及双方的比对报告，并检查两种文档在 HTML 和 Markdown 中的固定提交与源码行号。通过后，`data/reports/system-acceptance` 会保存 `acceptance.json` 和两种报告各自的 JSON、HTML、Markdown。加上 `--require-model` 可要求作品描述实际使用配置的模型。重复运行时用 `--output` 指定新的目录。

固定用例导入 23 个 C 文件、199 个函数和 1,062 条调用记录，从 11 个历史快照中返回 5 个候选。描述报告核验了 8 处源码引用，比对报告核验了 16 处。验收还将同一份 C 源码 ZIP 上传两次并核对两份结果、16 处源码引用与两个导出格式。固定样本中的 8 组同名函数均已完成静态语义复核。

### 简化人工核验

报告生成后，只需要输入项目编号。检查脚本会自动读取对应报告、固定提交和项目元数据，打印判断结果与源码链接：

```powershell
$env:PYTHONPATH = "src"
python .\scripts\check_report_evidence.py
```

脚本会自动检查 `data/reports` 下已有的全部报告。看到“已由项目元数据确认”即可结束。看到“需要打开固定提交源码确认”时，打开脚本输出的第一条链接，确认页面中的文件路径和代码内容与报告证据一致即可。

如果只检查一个项目，可以加上项目编号：

```powershell
python .\scripts\check_report_evidence.py --project-id 2021_oskernel404
```

如果报告不在默认目录，可以显式传入路径：

```powershell
python .\scripts\check_report_evidence.py `
  --project-id 2021_oskernel404 `
  --report .\data\reports\2021_oskernel404_description.json
```

## A7.1 handoff integration

After the A7.1 handoff is available on `main`, restore its verified dataset from
the repository root:

```powershell
python .\handoff\a7.1\restore_dataset.py --output .\kernprism_a7_1_data
```

The adapter reads `handoff_catalog.jsonl`, project metadata, functions, call
edges, structs, commits, and split JSONL files. Use
`AnalysisOrchestrator.from_kernprism("kernprism_a7_1_data", llm)` to build the
retrieval workflow from those records.

## A7.1 数据交付

- [交付说明与 11 个固定项目索引](handoff/a7.1/README.md)
- [复原数据与接口说明](handoff/a7.1/03_interface/handoff_specification.md)
- [AI 辅助质量审计](handoff/a7.1/02_quality/ai_quality_report.md)

## A7.2 数据交付

下载并恢复 A7.2 Release 数据后，加载器会自动识别 `version_manifest.json`
并读取 `a2`、`a3`、`a4`、`a5` 和 `build_context` 目录。恢复命令如下：

```powershell
$sha = ((Get-Content .\KernPrism_A7_2_public_analysis.zip.sha256 -TotalCount 1) -split '\s+')[0]
python .\handoff\a7.2\restore_dataset.py `
  --archive .\KernPrism_A7_2_public_analysis.zip `
  --sha256 $sha `
  --output .\kernprism_a7_2_data
```

- [A7.2 交接说明](handoff/a7.2/README.md)
- [读取接口](handoff/a7.2/03_interface/handoff_specification.md)
- [数据字典](handoff/a7.2/03_interface/data_dictionary.md)
