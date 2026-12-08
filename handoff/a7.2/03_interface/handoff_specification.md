# A7.2 数据恢复与读取

## 从 Release 恢复

下载 A7.2 Release 中的公开分析 ZIP 和同名 `.sha256` 文件。本示例在仓库根目录执行，假设两个文件均已放入当前目录。

```powershell
$archive = Get-Item -LiteralPath '.\KernPrism_A7_2_public_analysis.zip'
$checksum = Get-Content -LiteralPath "$($archive.FullName).sha256" -TotalCount 1
$sha = ($checksum -split '\s+')[0]
python .\handoff\a7.2\restore_dataset.py --archive $archive.FullName --sha256 $sha --output .\kernprism_a7_2_data
```

脚本使用 Python 3.10+ 标准库，校验 ZIP 整体 SHA-256 后，将每个成员同包内清单核对。恢复目录须为新路径。

## 读取分析数据

1. 打开恢复目录根部的 `version_manifest.json`，按 `project_id` 查找对应项目。路径均相对于恢复目录。
2. 使用 `a2/files.jsonl` 建立文件范围，使用 `a3/functions.jsonl` 和 `a3/structs.jsonl` 查找定义。上游仓库地址和固定源码版本见项目的 `project_info.json`。
3. 使用 `a4/call_resolution.jsonl` 获取调用点和解析状态，使用 `a4/call_graph.graphml` 查看已解析的内部边。
4. 按 `build_context/coverage.json` 选择有证据的配置。关联调用记录时使用固定提交、源码路径、调用者 ID、字节范围和 `context_id`。
5. 使用 `a5/commits.jsonl` 和 `a5/timeline.jsonl` 分析版本历史。

恢复目录及仓库中的[数据字典](data_dictionary.md)均描述 A7.2 公开分析字段。

## 固定源码核验

取得成员 A 的源码快照包后，解压得到 `repos/` 和 `source_manifest.json`。其中 `repos/<project_id>.git` 是可直接读取的 Git 裸仓库，按 A7.2 的固定提交提供源码。Windows 上可以在仓库目录运行下列命令。

```powershell
$sourceRoot = '.\KernPrism_A7_2_Source_Snapshots\repos'
python .\scripts\run_app.py --data-root .\kernprism_a7_2_data --historical-source-root $sourceRoot
```

界面按本次选中的历史作品自动定位仓库和固定提交。命令行比对也接受 `--historical-source-root`。只准备了一份历史仓库时，可改用 `--historical-source-repo`。报告中的源码核验确认文件内容、字节范围及行号，函数行为仍由人工复核。

源码包保留 11 个固定提交的父仓库源码和 Titanix 的固定子模块。请按[源码索引](../04_evidence/source_snapshot_index.json)核对版本和样本。各项目的构建状态、NightHawkOS 依赖缺口和元数据补录见[核验补充](../04_evidence/source_and_build_verification.md)。
