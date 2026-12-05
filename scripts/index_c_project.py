from __future__ import annotations

import argparse
from collections import defaultdict
from hashlib import sha256
import json
from pathlib import Path
import re
import subprocess

from tree_sitter import Language, Parser
import tree_sitter_c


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


def index_project(args, commit: str) -> tuple[list[dict], list[dict], list[dict]]:
    parser = Parser(Language(tree_sitter_c.language()))
    metadata = {"project_id": args.project_id, "commit_sha": commit}
    files, functions, candidates = [], [], []
    paths = git_read(args.repo, "ls-tree", "-rz", "--name-only", commit, "--", args.source_prefix).split(b"\0")
    for path in paths:
        if not path.endswith(b".c"):
            continue
        filename = path.decode("utf-8")
        source = git_read(args.repo, "cat-file", "blob", f"{commit}:{filename}")
        files.append({**metadata, "file_path": filename, "language": "C", "sha256": sha256(source).hexdigest()})
        for node in syntax_nodes(parser.parse(source).root_node):
            if node.type != "function_definition":
                continue
            declarator = node.child_by_field_name("declarator")
            while declarator and declarator.type != "identifier":
                declarator = declarator.child_by_field_name("declarator")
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
            for call in syntax_nodes(body):
                if call.type != "call_expression":
                    continue
                callee = call.child_by_field_name("function")
                if callee is not None and callee.type == "identifier":
                    candidates.append({
                        **metadata, "caller_id": function_id, "file_path": filename,
                        "callee": source[callee.start_byte:callee.end_byte].decode("utf-8"),
                        "start_line": call.start_point.row + 1,
                        "end_line": call.end_point.row + bool(call.end_point.column),
                    })
    by_file_and_name: dict[tuple[str, str], list[str]] = defaultdict(list)
    for function in functions:
        if function["parse_status"] == "ok":
            by_file_and_name[(function["file_path"], function["function_name"])].append(function["function_id"])
    for call in candidates:
        targets = by_file_and_name[(call["file_path"], call["callee"])]
        call["resolution"] = "resolved" if len(targets) == 1 else "unresolved"
        call["callee_id"] = targets[0] if len(targets) == 1 else None
    return files, functions, candidates


def prepare_index(args, *, include_history: bool = True) -> tuple[str, int, int, int]:
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]*", args.project_id):
        raise ValueError("project ID must contain only letters, digits, underscores or hyphens")
    if args.output.exists():
        raise ValueError("select a new output directory")
    commit = git_read(args.repo, "rev-parse", "--verify", "--end-of-options", f"{args.commit}^{{commit}}").decode().strip()
    files, functions, calls = index_project(args, commit)
    if not functions:
        raise ValueError("no C functions found in the selected source path")
    content = {
        "project_id": args.project_id, "project_name": args.project_name, "commit_sha": commit,
        "architecture": args.architecture, "repository_url": args.repository_url, "language": ["C"],
    }
    commits = []
    if include_history:
        snapshot_date = git_read(args.repo, "show", "-s", "--format=%cI", commit).decode().strip()
        commits.append({"commit_sha": commit, "commit_date": snapshot_date})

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
    parser = argparse.ArgumentParser(description="Prepare a fixed C project snapshot for CyanHorn comparison.")
    parser.add_argument("--repo", type=Path, required=True)
    parser.add_argument("--commit", required=True, help="Git revision whose tracked C files will be indexed.")
    parser.add_argument("--project-id", required=True)
    parser.add_argument("--project-name", required=True)
    parser.add_argument("--repository-url")
    parser.add_argument("--architecture")
    parser.add_argument("--source-prefix", default=".", help="Git path limiting the input C files.")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        commit, files, functions, calls = prepare_index(args)
    except ValueError as error:
        parser.error(str(error))
    print(f"snapshot={args.project_id}/{commit}; files={files}; functions={functions}; calls={calls}")


if __name__ == "__main__":
    main()
