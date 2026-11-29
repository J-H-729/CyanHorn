# KernPrism A7.1 成员 B 交接接口

1. 下载或克隆仓库。从仓库根目录运行 `python .\handoff\a7.1\restore_dataset.py --output .\kernprism_a7_1_data`，复原并校验完整数据。
2. 从 kernprism_a7_1_data/handoff_catalog.jsonl 读取项目版本和相对的 project_info 路径。
3. 使用 project_id、commit_sha 和同目录的函数 ID 关联源码记录。Git 历史通过 snapshot_sha 关联快照。
4. 做内核架构比较时按文件和模块路径区分内核、测试、依赖及工具。
5. 调用图用于探索。具体架构结论请结合调用点的解析状态、源码上下文和构建目标核对。

## Python 读取示例

从仓库根目录运行，使用 Python 标准库。

    import json
    from pathlib import Path

    root = Path("kernprism_a7_1_data")
    with (root / "handoff_catalog.jsonl").open(encoding="utf-8") as stream:
        entry = json.loads(next(stream))
    version = (root / entry["project_info"]).parent
    with (version / "functions.jsonl").open(encoding="utf-8") as stream:
        functions = {row["function_id"]: row for row in map(json.loads, stream)}
    with (version / "call_edges.jsonl").open(encoding="utf-8") as stream:
        call = next(row for row in map(json.loads, stream) if row["resolution"] == "resolved")
    print(entry["project_id"], entry["commit_sha"])
    print(functions[call["caller_id"]]["function_name"], "->", functions[call["callee_id"]]["function_name"])
    print(call["file_path"], call["start_line"])

## 校验

04_evidence/SHA256SUMS.txt 记录发布目录内文件的哈希。dataset_layout.json 记录所有逻辑数据文件的分片顺序和原公开版文件哈希。candidate_v2_manifest.json 记录原封存数据的哈希和解析器提交。
