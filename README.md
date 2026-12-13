# CyanHorn

Evidence-grounded description and comparison for education-oriented operating-system kernel projects.

The system combines deterministic source analysis, historical-project retrieval, an LLM agent, and
fixed-source evidence verification. It produces human-readable project descriptions and comparison
reports for historical competition submissions and newly uploaded C, Rust, or mixed projects.

[比赛演示、固定样本与复验命令](handoff/competition/README.md)

## Windows 快速启动

解压后在包含 `start.cmd` 的目录打开 PowerShell。需要 Python 3.11 及以上、Git 和 Node.js。直接双击 `start.cmd` 或执行下面的命令，启动后访问 [本机工作台](http://127.0.0.1:8000)。右上角可以展开查看索引、源码、模型和两种解析器的状态。

```powershell
.\start.cmd
```

演示前可以先执行 `.\start.cmd --check --strict`。它会核对 A7.2 发布版清单及每个文件的 SHA-256、目录列出的固定提交、Ollama 已安装模型和解析器。任何一项缺失都会以非零状态退出。普通启动允许部分功能降级。端口占用时可用 `.\start.cmd --port 8011`。

| 使用场景 | 所需资源 |
| --- | --- |
| 本机复验包 `-local.zip` | 包含公开分析数据、11 份固定 Git 快照、xv6 复验仓库、示例 ZIP 和 Rust 解析资源。Windows x64 标准版 CPython 3.14 可用随包的 24 个 wheel 离线安装依赖。包内含源码，请仅限本地复验。 |
| 应用包 `-app.zip` | 含公开分析数据和答辩示例。首次创建虚拟环境时通过 pip 安装依赖，并尝试用 npm 准备 Rust 解析器。需要逐字节核验时另配固定源码。 |
| 从 Git 检出 | 先按 [A7.2 说明](handoff/a7.2/README.md) 获取 `KernPrism_A7_2_public_analysis.zip`，放到仓库根目录。首次运行会校验并解压，已有数据目录会保留。 |

数据和源码也可以集中放在单独的目录，用 `.\start.cmd --assets D:\CyanHorn-assets` 指向它。目录下应有 `kernprism_a7_2_data` 或上述 ZIP，以及 `KernPrism_A7_2_Source_Snapshots\repos`。需要分开指定时使用 `--data-root` 与 `--historical-source-root`。未指定位置时依次查找应用目录、`assets`、上级目录和上级目录下的 `CyanHorn-validation`。

两个包均不带模型权重或个人配置。工作台在未指定服务时查询本机 Ollama，优先选择已安装的 Qwen3-4B，其次为其他 Qwen 或可用模型。启动检查仅确认模型在列表中。实际生成失败时，描述会标记为索引摘要。可用 `.env` 指定模型，启动器不会改写它。手动运行模型验收脚本时需按下方说明配置环境变量。

## Local setup

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -e '.[ui,c-index]'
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

以下示例将 `2025_nighthawkos` 作为待比作品，从其余 A7.2 项目中检索候选，选择排名第一的项目并生成 JSON 报告。

```powershell
$env:PYTHONPATH = "src"
python .\scripts\generate_comparison_report.py --project-id 2025_nighthawkos
```

报告默认保存到 `data/reports/comparison.json`，包含候选排名、架构和模块差异、函数配对、调用关系、历史统计及双方的固定提交、文件路径和行号。每对函数都注明配对依据。固定源码核验确认定义的位置和内容，同名、异名和局部职责等候选仍需复核。

使用 `--data-root` 指定历史数据目录。传入 `--new-data-root` 可从单独的 A7.1 或 A7.2 格式数据目录读取待比作品。使用 `--with-llm` 或在网页勾选「生成模型导读」，模型会从已形成的比对事实中选取两条。若有已核验的实现差异，导读会保留其中一例。模型不可用时，网页仍提供源码对照和下载。

留空检索词时，系统先统计各历史快照与待比项目重合的不同函数哈希数，再按 BM25 得分排序。若待比项目含多个哈希，仅重合一个时按零个排序，表中仍显示实际数量。分母是待比项目可比较的不同函数哈希总数。BM25 使用语言、架构、模块和最多 12 个较少见的函数或调用名称。传入 `--query` 时只按关键词相关性排序，手选对照优先于自动排名。

参与项目哈希统计的定义须正常解析，并排除第三方依赖、测试和构建目录。报告同时给出全快照的重合数。两侧均有项目定义时，配对示例也排除辅助目录。若某一侧仅有辅助代码，报告标为片段对照。路径分类和相同哈希都不能判定代码归属或原创性。

可用下列命令复测已知来源的检索排名。脚本从每个固定提交按相同规则选择一个 C 或 Rust 文件，以统一文件名通过 ZIP 导入器重建索引，分别记录元数据、加入符号和自动排序的结果。追加 `--strict` 可要求每个样本的原项目自动排第一。每次复跑请指定新的输出文件。

```powershell
$v = '..\CyanHorn-validation'
.\.venv\Scripts\python.exe .\scripts\check_candidate_retrieval.py --data-root "$v\kernprism_a7_2_data" --source-root "$v\KernPrism_A7_2_Source_Snapshots\repos" --output "$v\reports\candidate-retrieval-rerun.json"
```

对异名函数，系统先在相同文件扩展名、行跨度和扣除函数名后字节数相同的定义中，检查替换声明名后的 SHA-256。每次最多核对 256 个待比定义，单个不超过 32 KiB，跳过候选超出 12 个的分组和简单返回模板。调用特征检索要求两侧至少共享两个少见调用名称、调用名称集合的交并比达到 0.6，且互为唯一最佳候选。报告默认最多展示 8 对。函数拆分、合并和运行时行为等价仍需另行验证。

在尝试异名配对前，系统会检查跨模块的同名 C 或 Rust 文件。两边的文件名各自唯一，且至少有两个在各自文件内唯一定义的共同函数名时，优先保留这些同名关系。调用特征相近的异名候选还要排除读写等方向冲突。有固定源码时最多检查 256 组候选的形参个数及 C 函数返回类型冲突。C 的函数指针形参和局部变量会遮蔽同名文件函数，这类调用保留为未解析。

### 复测函数配对

固定样本包含四个内核提交的片段，以及 C、Rust 和跨语言的改写、拆合与无关对照。以下命令通过深度比对的网页上传入口测量候选精确率和召回率。每个案例指定历史作品，单独考察函数配对。每次运行请选新目录，结果中的 `summary.md` 链接到逐例导出。

```powershell
$v = '..\CyanHorn-validation'
.\.venv\Scripts\python.exe .\scripts\check_function_pairs.py --source-root "$v\KernPrism_A7_2_Source_Snapshots\repos" --xv6-repo .\xv6-riscv --output "$v\reports\function-pairs-rerun"
```

四个额外固定项目的独立复核样本位于 `tests/fixtures/function_pair_holdout.json`。在同一命令中加上 `--cases .\tests\fixtures\function_pair_holdout.json`，并改用新的输出目录，即可单独复跑。

深度比对还会用两侧的固定源码核对名称前后缀发生变化的 C 或 Rust 函数。程序检查形参数量及指针、引用所在位置，并在报告中列出共同的限定调用名、常量与运算、循环特征或直接返回的参数比较关系。只有名称候选在两侧均无歧义时才采用这条线索，每次最多检查 64 对。仅共享一对进入和退出记录的函数需要更多调用证据。该轮新增的串口、FAT 日期库及无关函数对照见 `tests/fixtures/function_pair_validation_v2.json`，可用同一脚本单独复跑。

### 导出历史作品描述

在「作品描述」中选择固定快照，点击「生成描述」后可下载 HTML 或 Markdown。报告包含中文概述、按路径归类的模块、代表函数、调用位置及代表提交。模型从已有事实中选择两条。有函数引用时，概述至少保留一条带路径和函数名的实例，并注明核验情况或静态索引来源。模型不可用或输出无效时，页面注明使用了索引自动摘要，实验脚本单独记为 `fallback`。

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

### 复现固定函数的主机测试

下列命令按本机复验包的目录布局运行，需要 GCC 或 Clang。可用 `--cc` 指定编译器。脚本先检查四段固定定义的 SHA-256，再独立编译并比较 20 组输入和编译条件。默认与随附记录核对，传入 `--output 新文件.json` 可另存实测值。

```powershell
.\.venv\Scripts\python.exe scripts\check_fixed_behavior.py `
  --xv6-repo .\assets\xv6-riscv `
  --oskernel-repo .\KernPrism_A7_2_Source_Snapshots\repos\2021_oskernel404.git
```

网页不会运行上传源码。只有双方的定义都通过原始字节核验，且与固定样本的函数内容对应时，页面和报告才会附上实测记录。若关联样本时只差 LF 与 CRLF，报告会注明。实测范围限于所列主机环境、函数和输入，完整内核的行为仍需结合调用场景判断。详见[实测结果与语义复核](handoff/competition/semantic_review.md)。

### 按固定提交复核描述报告

检查脚本默认读取 `data/reports` 目录下的 `*_description.json`，逐份比对项目编号、固定提交和目标架构，再重新检查每处引用。旧版 JSON 缺少提交号时需重新生成。

```powershell
$env:PYTHONPATH = "src"
python .\scripts\check_report_evidence.py
```

缺少源码时，脚本会列出待核验项。正式复验时加上 `--require-verified`，任一引用未通过即返回非零退出码。可用 `--data-root` 指定索引目录，`--report-dir` 指定批量报告目录，`--historical-source-root` 指定包含固定 Git 仓库的 `repos` 目录。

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

当前主流程使用[独立发布的 A7.2 数据](handoff/a7.2/README.md)。复现 A7.1 时需要完整的 `handoff/a7.1/01_dataset`。早期精简应用包只带有目录索引，请从对应版本的完整仓库补齐数据后，在仓库根目录运行以下命令。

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
