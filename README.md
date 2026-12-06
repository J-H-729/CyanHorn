# CyanHorn

Evidence-grounded description and comparison for education-oriented operating-system kernel projects.

The system combines deterministic source analysis, historical-project retrieval, an LLM agent, and
fixed-source evidence verification. It produces human-readable project descriptions and comparison
reports for historical competition submissions and newly uploaded C projects.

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

报告默认保存到 `data/reports/comparison.json`，包含候选排名、架构和模块差异、函数配对、调用关系、历史统计及双方的固定提交、文件路径和行号。函数哈希相同与同模块同名候选分别标注。原始源码核验可使用报告中的仓库地址和固定版本定位。

使用 `--data-root` 指定历史数据目录。传入 `--new-data-root` 可从单独的 A7.1 或 A7.2 格式数据目录读取待比作品。传入 `--query` 可指定技术关键词，传入 `--with-llm` 可使用本地配置生成一段待复核的摘要。

### 核对固定版本源码

比对和描述报告都会检查引用的项目、函数名、文件路径与行号。比对时传入 `--new-source-repo` 和 `--historical-source-repo`，或描述时传入 `--source-repo`，还会从本地 Git 仓库读取固定提交的源码，核对函数字节区间和 SHA-256。比对报告的 `evidence_checks` 保留每条引用的核对结果。同名候选和模型生成的技术判断保留待复核标记。

### 导入外部 C 作品

```powershell
python -m pip install -e '.[c-index]'
python .\scripts\index_c_project.py --repo .\xv6-riscv --commit HEAD `
  --project-id mit_xv6 --project-name 'MIT xv6 RISC-V' --architecture RISC-V `
  --source-prefix kernel --output .\data\cache\xv6-index
python .\scripts\generate_comparison_report.py --new-data-root .\data\cache\xv6-index `
  --project-id mit_xv6 --new-source-repo .\xv6-riscv
```

C 示例导入器读取固定提交中指定目录的 `.c` 文件，记录函数、源码范围、同文件可识别的直接调用和该快照的提交日期。其他语言可使用成员 A 提供的 A7.1 或 A7.2 格式数据。

### 启动本地界面

```powershell
python -m pip install -e '.[ui]'
python .\scripts\run_app.py --data-root .\kernprism_a7_2_data
```

浏览器打开 `http://127.0.0.1:8000`。可浏览历史作品、调用本地模型生成描述、自动检索或手动选择历史作品进行比对，并下载 Markdown 或 HTML 报告。启动时传入 `--new-data-root` 可在比对页面选择单独准备的作品数据；传入 `--new-source-repo` 和 `--historical-source-repo` 可校验相应固定版本源码。

在「深度比对」页可直接上传包含 `.c` 文件的 ZIP。安装 `.[ui,c-index]`，选择小于 16 MiB 的压缩包并生成比对。页面用上传的 C 源码创建本地固定快照并核验引用。ZIP 上传保留 C 文件路径和内容，原仓库历史可通过固定 Git 提交导入。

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

脚本导入 xv6，在 A7.2 中检索历史候选并对排名第一的 OSKernel2021-404 生成描述和比对报告。通过后，`data/reports/system-acceptance` 会保存 `acceptance.json`、`description.json` 和三种格式的比对报告（JSON、HTML、Markdown）。重复运行时用 `--output` 指定新的目录。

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
