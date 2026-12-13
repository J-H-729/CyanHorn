# CyanHorn 比赛演示与复验

[12 月 13 日答辩演示](CyanHorn-20261213.pptx) · [工作台实录](CyanHorn-demo-20261213.mp4) · [系统设计与实验](design-and-experiments.md)

原版材料保留在 [CyanHorn.pptx](CyanHorn.pptx) 和 [CyanHorn-demo.mp4](CyanHorn-demo.mp4)。

## 现场演示

1. 在应用根目录执行 `.\start.cmd --check --strict`。使用本机复验包时，Windows x64 标准版 CPython 3.14 可离线安装项目依赖。另需 Git、Node.js 及运行中的本机 Ollama。详见[快速启动](../../README.md#windows-快速启动)。
2. 执行 `.\start.cmd`，打开 [工作台](http://127.0.0.1:8000)。从右上角查看启动检查，进入历史作品库，选中 OSKernel2021-404 生成描述并核对函数位置。
3. 深度比对时上传本机包内的 `assets/demo-inputs/sample.zip`，留空关键词和历史对照，查看 umi 的排名。再上传 `assets/demo-inputs/xv6.zip` 并输入下文的检索词。展开 `memcmp` 和 `memmove` 下的实测结果，下载 HTML 或 Markdown。

## 从报告看系统的两个任务

1. 打开 [OSKernel2021-404 作品描述](examples/description.html)，从中文概述进入模块、代表函数与提交历史。函数引用可按项目版本、路径和行号核对。[Markdown 版本](examples/description.md)
2. 打开 [xv6 与历史作品的比对](examples/comparison.html)，查看历史候选、模块分布和 8 对函数。16 处引用都能在双方源码中定位。两对函数另有固定主机实测记录。[Markdown 版本](examples/comparison.md) · [ZIP 上传版](examples/upload.html) · [8 对函数的语义复核](semantic_review.md)
3. 打开 [Rust 系统调用比对](examples/s3.html)。Pantheon 把当前时间写入 `buf`；NPUcore 在 `tv` 非空时写回，函数体未使用时区形参 `tz`。报告分别给出取得时间的调用、写回目标和源码行号。[Markdown 版本](examples/s3.md)

## 自动选取历史对照

从 11 个固定提交分别选一个文件，统一更名为 `kernel/sample.c` 或 `kernel/sample.rs` 再上传。仅用元数据和模块名时，原项目排第一的有 1 份。加入符号后有 10 份。再考虑非辅助目录的相同函数哈希，11 份都排第一。这组测试衡量原样代码片段的来源检索能力，改写代码的准确率还需单独评估。

复现下方 xv6 固定案例时，检索词为 `C RISC-V memory kalloc scheduler filesystem`。留空时使用自动排序，可能选出其他对照。网页会展示每个候选的项目函数哈希重合数及 BM25 得分。

## 函数配对测评

每组用例上传指定版本的源码片段，并固定历史对照。命中数按人工预标的函数职责配对计数。新样本取自 NoAxiom、ByteOS、FTL OS 和 Titanix，含两个无对应职责的反例。

| 样本 | 输入组数 | 命中 / 预期 | 误配 | 漏配 |
| --- | ---: | ---: | ---: | ---: |
| 既有固定回归 | 56 | 53 / 53 | 0 | 0 |
| 首轮新样本，修复前 | 5 | 5 / 6 | 0 | 1 |
| 同一组样本，修复后复验 | 5 | 6 / 6 | 0 | 0 |
| 修复后另行预标的新样本，首次评分 | 5 | 5 / 5 | 0 | 0 |

最后一组的五对函数都具有同名、同模块线索。跨模块时间写回的修复由上一组的 Rust 案例及操作数反例覆盖。这些比例描述表内的样本。两处定义通过字节核验后，仍应结合报告列出的边界条件判断运行行为。

## 在 Windows 复验

在应用根目录打开 PowerShell。以下使用本机复验包的路径。若使用其他副本，请将 `$assets` 指向数据和源码的共同父目录，将 `$xv6` 指向含 `fa2ddcb7` 提交的 MIT xv6 仓库。按本机 `ollama list` 调整模型名。

```powershell
.\start.cmd --check --strict
if ($LASTEXITCODE) { throw '本机资源检查失败' }
$assets = (Resolve-Path .).Path
$xv6 = Join-Path $assets 'assets/xv6-riscv'
$run = Join-Path $assets ('data/reports/replay-' + [guid]::NewGuid().ToString('N'))
$env:TEMP = Join-Path $run 'temp'
$env:TMP = $env:TEMP
New-Item -ItemType Directory -Force $env:TEMP | Out-Null
$env:PYTHONPATH = (Resolve-Path src).Path
$env:KERNPRISM_SOURCE_ROOT = Join-Path $assets 'KernPrism_A7_2_Source_Snapshots/repos'
$data = Join-Path $assets 'kernprism_a7_2_data'
$py = '.\.venv\Scripts\python.exe'
$env:NO_PROXY = 'localhost,127.0.0.1'
$env:LLM_BASE_URL = 'http://127.0.0.1:11434/v1'
$env:LLM_API_KEY = 'ollama'
$env:LLM_MODEL = 'modelscope.cn/Qwen/Qwen3-4B-GGUF:latest'
& $py -m unittest discover -s tests
if ($LASTEXITCODE) { throw '单元测试失败' }
& $py scripts/run_system_acceptance.py --require-model --data-root $data --xv6-repo $xv6 --oskernel-repo "$env:KERNPRISM_SOURCE_ROOT/2021_oskernel404.git" --output "$run/system"
if ($LASTEXITCODE) { throw '端到端验收失败' }
& $py scripts/check_description_catalog.py --require-verified --require-model --data-root $data --output "$run/catalog"
if ($LASTEXITCODE) { throw '历史作品描述验收失败' }
& $py scripts/check_report_evidence.py --require-verified --data-root $data --report-dir "$run/catalog"
if ($LASTEXITCODE) { throw '描述引用核验失败' }
& $py scripts/check_candidate_retrieval.py --strict --data-root $data --source-root $env:KERNPRISM_SOURCE_ROOT --output "$run/retrieval.json"
if ($LASTEXITCODE) { throw '匿名单文件来源检索失败' }
foreach ($set in 'regression_all','syscall_regression','syscall_fresh') {
    & $py scripts/check_function_pairs.py --strict --cases "tests/fixtures/function_pair_$set.json" --source-root $env:KERNPRISM_SOURCE_ROOT --xv6-repo $xv6 --output "$run/$set"
    if ($LASTEXITCODE) { throw "函数配对验收失败：$set" }
}
```

在同一窗口运行下列命令可打开演示服务，再访问 [本机工作台](http://127.0.0.1:8011)。

```powershell
& $py scripts/run_app.py --data-root $data --historical-source-root $env:KERNPRISM_SOURCE_ROOT --port 8011
```
