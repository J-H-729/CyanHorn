# CyanHorn

Evidence-grounded analysis and comparison for small operating systems.

## Member B development branch

This branch contains the agent and report foundation. It defines the data contracts
used by the parser module and provides one OpenAI-compatible client for future
description and comparison workflows.

## Local setup

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -e .
Copy-Item .env.example .env
```

Fill in `LLM_API_KEY`, `LLM_BASE_URL`, and `LLM_MODEL` in `.env`. Never commit
`.env` or raw source datasets.

## Member B foundation

`osinsight.retrieval.BM25Index` ranks parser-produced project records without a
vector database. `DescriptionAgent` and `ComparisonAgent` use the shared LLM
client and validate JSON responses against the report schemas. `EvidenceValidator`
checks that report references point to files and line ranges inside a project.

`AnalysisOrchestrator` connects retrieval, candidate selection, description, and
comparison into one callable workflow.

`osinsight.analysis` performs the deterministic first pass over A7.1 data. It
summarizes architecture, groups functions into modules, reports call-graph
resolution and commit evolution, and compares two projects before an LLM is
asked to write a narrative report.

Run the offline tests from PowerShell:

```powershell
$env:PYTHONPATH = "src"
python -m unittest discover -s tests -v
```

Generate the first local report after Ollama is running:

```powershell
$env:PYTHONPATH = "src"
$env:NO_PROXY = "localhost,127.0.0.1"
$env:no_proxy = "localhost,127.0.0.1"
python .\scripts\generate_first_report.py
```

For a quick local smoke test, reduce the evidence and response size:

```powershell
python .\scripts\generate_first_report.py --evidence-limit 3 --max-tokens 1024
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
