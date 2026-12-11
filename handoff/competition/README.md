# CyanHorn 比赛演示与复验

[答辩演示](CyanHorn.pptx) · [网页操作演示](CyanHorn-demo.mp4) · [系统设计与实验](design-and-experiments.md)

## 从报告看系统的两个任务

1. 打开 [OSKernel2021-404 作品描述](examples/description.html)，从中文概述进入模块、代表函数与提交历史。函数引用可按项目版本、路径和行号核对。[Markdown 版本](examples/description.md)
2. 打开 [xv6 与历史作品的比对](examples/comparison.html)，查看历史候选、模块分布和 8 对函数。16 处引用都能在双方源码中定位。[Markdown 版本](examples/comparison.md) · [8 对函数的语义复核](semantic_review.md)
3. 打开 [Rust 系统调用比对](examples/s3.html)。Pantheon 把当前时间写入 `buf`；NPUcore 在 `tv` 非空时写回，函数体未使用时区形参 `tz`。报告分别给出取得时间的调用、写回目标和源码行号。[Markdown 版本](examples/s3.md)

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

在 D 盘的应用根目录打开 PowerShell。准备 Python 3.11 或更高版本、Git、Node.js、本地 Ollama，以及 [A7.2 数据](../a7.2/README.md)、配套的固定源码快照和含 `fa2ddcb7` 提交的 MIT xv6 仓库。根据实际位置设置前三个路径。

```powershell
$assets = 'D:/vscode.code/os-agent/CyanHorn-validation'
$xv6 = 'D:/vscode.code/os-agent/CyanHorn/xv6-riscv'
$run = Join-Path $assets ('reports/replay-' + [guid]::NewGuid().ToString('N'))
$env:TEMP = Join-Path $run 'temp'
$env:TMP = $env:TEMP
New-Item -ItemType Directory -Force $env:TEMP | Out-Null
$env:PYTHONPATH = (Resolve-Path src).Path
$env:KERNPRISM_SOURCE_ROOT = Join-Path $assets 'KernPrism_A7_2_Source_Snapshots/repos'
$data = Join-Path $assets 'kernprism_a7_2_data'
py -3 -m venv .venv
$py = '.\.venv\Scripts\python.exe'
& $py -m pip install --cache-dir "$run/pip-cache" -e '.[ui,c-index]'
npm install --prefix scripts --cache "$run/npm-cache"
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
foreach ($set in 'regression_all','syscall_regression','syscall_fresh') {
    & $py scripts/check_function_pairs.py --strict --cases "tests/fixtures/function_pair_$set.json" --source-root $env:KERNPRISM_SOURCE_ROOT --xv6-repo $xv6 --output "$run/$set"
    if ($LASTEXITCODE) { throw "函数配对验收失败：$set" }
}
```

在同一窗口运行下列命令可打开演示服务，再访问 [本机工作台](http://127.0.0.1:8011)。

```powershell
& $py scripts/run_app.py --data-root $data --historical-source-root $env:KERNPRISM_SOURCE_ROOT --port 8011
```
