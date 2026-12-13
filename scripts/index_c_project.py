from __future__ import annotations

import argparse
from collections import defaultdict
from hashlib import sha256
import json
from pathlib import Path
import re
import subprocess


class IndexerUnavailable(RuntimeError):
    pass


def git_read(repo: Path, *args: str) -> bytes:
    return subprocess.run(["git", "-C", str(repo), *args], capture_output=True, check=True).stdout


def write_jsonl(path: Path, rows: list[dict]) -> None:
    with path.open("x", encoding="utf-8") as stream:
        for row in rows:
            stream.write(json.dumps(row, ensure_ascii=False) + "\n")


def syntax_nodes(root):
    pending = [root]
    while pending:
        node = pending.pop()
        yield node
        pending.extend(reversed(node.named_children))


def _declared_identifier(declarator):
    while declarator is not None and declarator.type != "identifier":
        if declarator.type == "parenthesized_declarator":
            declarator = next((child for child in declarator.named_children if child.type != "comment"), None)
        else:
            declarator = declarator.child_by_field_name("declarator")
    return declarator


def _c_calls(declarator, body):
    """Record visible local bindings so that callbacks aren't linked to a file-level namesake."""
    parameters = set()
    while declarator is not None:
        params = declarator.child_by_field_name("parameters")
        if params:
            for param in params.named_children:
                name = _declared_identifier(param.child_by_field_name("declarator"))
                if name:
                    parameters.add(name.text)
            break
        declarator = declarator.child_by_field_name("declarator")
    scopes = [(body.end_byte, parameters)]
    for node in syntax_nodes(body):
        while node.start_byte >= scopes[-1][0] and len(scopes) > 1:
            scopes.pop()
        if node.type in {"compound_statement", "for_statement"}:
            scopes.append((node.end_byte, set()))
        elif node.type == "declaration":
            for item in node.children_by_field_name("declarator"):
                name = _declared_identifier(item)
                if name:
                    scopes[-1][1].add(name.text)
        elif node.type == "call_expression":
            callee = node.child_by_field_name("function")
            if callee is not None and callee.type == "identifier":
                yield node, callee, any(callee.text in names for _, names in scopes)


def rust_definitions(sources: dict[str, bytes]):
    try:
        texts = [source.decode("utf-8") for source in sources.values()]
    except UnicodeDecodeError as error:
        raise ValueError("Rust 源文件须使用 UTF-8 编码。") from error
    try:
        run = subprocess.run(
            ["node", str(Path(__file__).with_name("index_rust.cjs"))], input=json.dumps(texts, ensure_ascii=False),
            capture_output=True, text=True, encoding="utf-8", timeout=120, check=False,
        )
    except FileNotFoundError as error:
        raise IndexerUnavailable("Rust 源码解析需要安装 Node.js。") from error
    except subprocess.TimeoutExpired as error:
        raise ValueError("Rust 源码解析超时，请分开上传较大的工作区。") from error
    if run.returncode:
        if "Cannot find module" in run.stderr or "ENOENT" in run.stderr:
            raise IndexerUnavailable("请先运行 npm install --prefix scripts 安装 Rust 源码解析依赖。")
        raise ValueError("Rust 语法解析器未能完成本次索引。")
    return zip(sources.items(), json.loads(run.stdout), strict=True)


def index_project(args, commit: str) -> tuple[list[dict], list[dict], list[dict]]:
    parser = None
    rust_sources = {}
    metadata = {"project_id": args.project_id, "commit_sha": commit}
    files, functions, candidates = [], [], []
    paths = git_read(args.repo, "ls-tree", "-rz", "--name-only", commit, "--", args.source_prefix).split(b"\0")
    for path in paths:
        if not path.endswith((b".c", b".rs")):
            continue
        filename = path.decode("utf-8")
        source = git_read(args.repo, "cat-file", "blob", f"{commit}:{filename}")
        language = "Rust" if path.endswith(b".rs") else "C"
        files.append({**metadata, "file_path": filename, "language": language, "sha256": sha256(source).hexdigest()})
        if language == "Rust":
            rust_sources[filename] = source
            continue
        if parser is None:
            try:
                from tree_sitter import Language, Parser
                import tree_sitter_c
            except ImportError as error:
                raise IndexerUnavailable("请安装 c-index 可选依赖以解析 C 源码。") from error
            parser = Parser(Language(tree_sitter_c.language()))
        for node in syntax_nodes(parser.parse(source).root_node):
            if node.type != "function_definition":
                continue
            declarator = _declared_identifier(node.child_by_field_name("declarator"))
            if declarator is None:
                continue
            name = source[declarator.start_byte:declarator.end_byte].decode("utf-8")
            start_line = node.start_point.row + 1
            end_line = node.end_point.row + bool(node.end_point.column)
            function_id = f"{args.project_id}::{filename}::{name}::{node.start_byte}"
            functions.append({
                **metadata, "file_path": filename, "function_id": function_id, "function_name": name,
                "start_line": start_line, "end_line": end_line, "start_byte": node.start_byte,
                "end_byte": node.end_byte, "code_hash": sha256(source[node.start_byte:node.end_byte]).hexdigest(),
                "parse_status": "partial" if node.has_error else "ok",
            })
            body = node.child_by_field_name("body")
            if body is None:
                continue
            for call, callee, local in _c_calls(node.child_by_field_name("declarator"), body):
                candidates.append({
                    **metadata, "caller_id": function_id, "file_path": filename,
                    "callee": callee.text.decode("utf-8"),
                    "start_line": call.start_point.row + 1,
                    "end_line": call.end_point.row + bool(call.end_point.column),
                    **({"reason": "local_binding"} if local else {}),
                })
    by_file_and_name: dict[tuple[str, str], list[str]] = defaultdict(list)
    for function in functions:
        if function["parse_status"] == "ok":
            by_file_and_name[(function["file_path"], function["function_name"])].append(function["function_id"])
    for call in candidates:
        targets = [] if call.get("reason") == "local_binding" else by_file_and_name[(call["file_path"], call["callee"])]
        call["resolution"] = "resolved" if len(targets) == 1 else "unresolved"
        call["callee_id"] = targets[0] if len(targets) == 1 else None
    if rust_sources:
        for (filename, source), definitions in rust_definitions(rust_sources):
            free_functions = defaultdict(list)
            for fn in definitions:
                if "free_scope" in fn:
                    free_functions[fn["free_scope"], fn["name"]].append(
                        f"{args.project_id}::{filename}::{fn['name']}::{fn['start_byte']}")
            for definition in definitions:
                calls = definition.pop("calls")
                scope = definition.pop("free_scope", None)
                name = definition.pop("name")
                start, end = definition["start_byte"], definition["end_byte"]
                function_id = f"{args.project_id}::{filename}::{name}::{start}"
                functions.append({
                    **metadata, **definition, "file_path": filename, "function_id": function_id,
                    "function_name": name, "code_hash": sha256(source[start:end]).hexdigest(),
                })
                # Rust methods and names may depend on traits, imports and type inference.
                # Keep the observed call site without guessing its resolved definition.
                for call in calls:
                    local = free_functions.get((scope, call["callee"]), [])
                    if len(local) == 1:
                        call.update(candidate_ids=local, reason="same_module_free_function")
                candidates.extend({**metadata, **call, "file_path": filename, "caller_id": function_id,
                                   "resolution": "unresolved", "callee_id": None} for call in calls)
    return files, functions, candidates


def snapshot_history(repo: Path, commit: str) -> list[dict]:
    """Index repository-wide first-parent changes, including the selected snapshot."""
    data = git_read(repo, "log", "--first-parent", "--diff-merges=first-parent", "--root", "-n", "150",
                    "--no-renames", "--numstat", "-z", "--format=commit:%H%x09%cI%x09%P", commit, "--")
    shallow = git_read(repo, "rev-parse", "--is-shallow-repository").strip() == b"true"
    commits = []
    for field in data.split(b"\0"):
        if not field:
            continue
        if field.startswith(b"commit:"):
            sha, date, parents = field[7:].decode("ascii").split("\t")
            has_diff = bool(parents) or not shallow
            record = {"commit_sha": sha, "commit_date": date, "diff_parent": parents.split()[0] if parents else None,
                      "diff_status": "available" if has_diff else "unavailable", "changed_files": [],
                      "insertions": 0 if has_diff else None, "deletions": 0 if has_diff else None,
                      "scope": "repository_first_parent_150"}
            commits.append(record)
        elif record["diff_status"] == "available":
            added, deleted, path = field.lstrip(b"\n").split(b"\t", 2)
            binary = added == b"-" or deleted == b"-"
            row = {"file_path": path.decode("utf-8", errors="replace"), "is_binary": binary,
                   "insertions": None if binary else int(added), "deletions": None if binary else int(deleted)}
            record["changed_files"].append(row)
            if not binary:
                record["insertions"] += row["insertions"]
                record["deletions"] += row["deletions"]
    return commits


def prepare_index(args, *, include_history: bool = True) -> tuple[str, int, int, int]:
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]*", args.project_id):
        raise ValueError("project ID must contain only letters, digits, underscores or hyphens")
    if args.output.exists():
        raise ValueError("select a new output directory")
    commit = git_read(args.repo, "rev-parse", "--verify", "--end-of-options", f"{args.commit}^{{commit}}").decode().strip()
    files, functions, calls = index_project(args, commit)
    if not functions:
        raise ValueError("选定的源码中没有可索引的 C 或 Rust 函数定义。")
    content = {
        "project_id": args.project_id, "project_name": args.project_name, "commit_sha": commit,
        "architecture": args.architecture, "repository_url": args.repository_url,
        "language": sorted({item["language"] for item in files}),
    }
    commits = snapshot_history(args.repo, commit) if include_history else []

    version = args.output / args.project_id / commit
    version.mkdir(parents=True, exist_ok=False)
    (version / "project_info.json").write_text(json.dumps(content, ensure_ascii=False), encoding="utf-8")
    write_jsonl(version / "files.jsonl", files)
    write_jsonl(version / "functions.jsonl", functions)
    write_jsonl(version / "call_edges.jsonl", calls)
    write_jsonl(version / "commits.jsonl", commits)
    write_jsonl(args.output / "handoff_catalog.jsonl", [content])
    return commit, len(files), len(functions), len(calls)


def main() -> None:
    parser = argparse.ArgumentParser(description="Prepare a fixed C or Rust project snapshot for CyanHorn comparison.")
    parser.add_argument("--repo", type=Path, required=True)
    parser.add_argument("--commit", required=True, help="Git revision whose tracked C and Rust files will be indexed.")
    parser.add_argument("--project-id", required=True)
    parser.add_argument("--project-name", required=True)
    parser.add_argument("--repository-url")
    parser.add_argument("--architecture")
    parser.add_argument("--source-prefix", default=".", help="Git path limiting the input source files.")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        commit, files, functions, calls = prepare_index(args)
    except (ValueError, IndexerUnavailable) as error:
        parser.error(str(error))
    print(f"snapshot={args.project_id}/{commit}; files={files}; functions={functions}; calls={calls}")


if __name__ == "__main__":
    main()
