"""Score the frozen C/Rust function-pair cases through CyanHorn's comparison form."""

import argparse
from hashlib import sha256
from html import unescape
from io import BytesIO
import json
from pathlib import Path
import re
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from zipfile import ZipFile

from flask import template_rendered
from index_c_project import git_read
from run_app import create_app
from zip_project import prepare_uploaded_project


ROOT = Path(__file__).resolve().parents[1]
CASES = ROOT / "tests/fixtures/function_pair_benchmark.json"


def source_bytes(spec, xv6, sources):
    if "source" in spec:
        return (spec["source"] + "\n").encode()
    repo = xv6 if spec["repo"] == "xv6" else sources / (spec["repo"] + ".git")
    revision = spec["commit"] + ":" + spec["path"]
    if git_read(repo, "rev-parse", revision).decode().strip() != spec["blob"]:
        raise ValueError(f"Wrong Git object for {revision}")
    lines = git_read(repo, "cat-file", "blob", spec["blob"]).splitlines(keepends=True)
    selected = set()
    for first, last in spec["lines"]:
        if not 1 <= first <= last <= len(lines):
            raise ValueError(f"Invalid source range in {revision}")
        selected.update(range(first, last + 1))
    return b"".join(line if n in selected else b"\n" for n, line in enumerate(lines, 1))


def archive(path, data):
    stream = BytesIO()
    with ZipFile(stream, "w") as zipped:
        zipped.writestr(path, data)
    stream.seek(0)
    return stream


def predict(old_spec, new_spec, xv6, sources, work):
    old = source_bytes(old_spec, xv6, sources)
    new = source_bytes(new_spec, xv6, sources)
    history, repo = prepare_uploaded_project(
        SimpleNamespace(filename="history.zip", stream=archive(old_spec["path"], old)), work)
    snapshot, = history.catalog()
    app = create_app(history, history, historical_source_repo=repo)
    rendered = {}

    def capture(sender, template, context: dict, **extra):
        if template.name == "home.html":
            rendered.update(context)

    with app.test_client() as client, template_rendered.connected_to(capture, app):
        response = client.post("/?view=comparison", data={
            "historical": snapshot["project_id"] + ":" + snapshot["commit_sha"],
            "source_zip": (archive(new_spec["path"], new), "submission.zip"),
        })
    if response.status_code != 200:
        raise RuntimeError(f"Comparison returned HTTP {response.status_code}: {rendered.get('error')}")
    report = rendered["report"]
    if report["historical_project"]["commit_sha"] != snapshot["commit_sha"]:
        raise ValueError("Unexpected historical snapshot")
    exports = rendered["exports"]
    for fmt in ("html", "md"):
        plain = unescape(exports[fmt]).replace("\\", "") if fmt == "md" else unescape(exports[fmt])
        for ref in report["comparison"]["evidence"]:
            if f"{ref['file_path']}:{ref['start_line']}–{ref['end_line']}" not in plain:
                raise ValueError(f"Missing citation in {fmt} export")
        for pair in report["comparison"]["function_comparison"]:
            for field in ("observed_difference", "source_clue"):
                if pair.get(field) and pair[field] not in plain:
                    raise ValueError(f"Missing {field} in {fmt} export")
        for side in ("new_project", "historical_project"):
            if report[side]["commit_sha"] not in plain:
                raise ValueError(f"Missing snapshot in {fmt} export")
    return report, exports, {"old": sha256(old).hexdigest(), "new": sha256(new).hexdigest()}


def grade(case, report):
    rows = report["comparison"]["function_comparison"]
    found = {(p["new_symbol"], p["historical_symbol"]): p for p in rows}
    if len(rows) != len(found):
        raise ValueError("Benchmark expects unique function names on each side")
    expected = {tuple(edge) for edge in case["pairs"]}
    got = set(found)
    refs = report["evidence_checks"]
    result = {"id": case["id"], "kind": case["kind"], "tp": sorted(expected & got),
              "fp": sorted(got - expected), "fn": sorted(expected - got), "references": len(refs),
              "verified": sum(c["source_status"] == "verified" for c in refs),
              "asserted_exact": [edge for edge, row in found.items() if row["verification_status"] == "verified"]}
    if spec := case.get("difference"):
        row = found.get(tuple(spec["pair"]), {})
        claim = row.get("observed_difference", "")
        # Only credit an explicit, correctly attributed comparison. Quoted source lines alone cannot pass.
        _, _, sides = claim.partition("待比作品")
        left, sep, right = sides.partition("历史作品")
        result["difference"] = {"reported": claim, "matched": bool(sep) and all(
            re.search(".*?".join(map(re.escape, terms)), side, re.S) is not None
            for terms, side in ((spec["new_terms"], left), (spec["old_terms"], right)))}
    return result


def format_summary(rows, digest, description):
    tp, fp, fn = (sum(len(row[key]) for row in rows) for key in ("tp", "fp", "fn"))
    checked = [r["difference"] for r in rows if "difference" in r]
    precision = f"{tp}/{tp+fp}" if tp + fp else "无预测，无法计算"
    lines = ["# 函数配对测评", "",
             f"共 {len(rows)} 组输入。预期配对 {tp+fn} 条，页面列出 {tp+fp} 条，命中 {tp} 条，误配 {fp} 条，漏配 {fn} 条。",
             f"候选配对精确率为{precision}，召回率为 {tp}/{tp+fn}。"]
    if checked:
        lines.append(f"预设实现差异中有 {sum(x['matched'] for x in checked)}/{len(checked)} 条得到明确的双侧说明。")
    lines += ["", description, "", "每次指定历史对照，只上传源码。"
             "计数单位是一条待比函数与历史函数的职责对应关系。拆分和合并逐条计数。"
             "误配表示报告列出了与标注职责不对应的候选，同名和调用特征相似仍可作为定位线索。",
             "", "| 编号 | 场景 | 命中 | 误配 | 漏配 | 预设差异已解释 |",
             "| --- | --- | ---: | ---: | ---: | --- |"]
    for row in rows:
        delta = row.get("difference")
        label = ("是" if delta["matched"] else "否") if delta else "—"
        lines.append(f"| [{row['id']}]({row['id']}.html) | {row['kind']} | {len(row['tp'])} | "
                     f"{len(row['fp'])} | {len(row['fn'])} | {label} |")
    lines += ["", f"预先固定的标注文件 SHA-256 为 `{digest}`。",
              "", "[输入和预期配对](cases.json) · [逐项评分、遗漏和误配](results.json)"]
    return "\n".join(lines) + "\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-root", type=Path, required=True, help="Directory of A7.2 bare repositories")
    parser.add_argument("--cases", type=Path, default=CASES, help="Pre-labelled comparison cases")
    parser.add_argument("--xv6-repo", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True, help="New directory for this run")
    parser.add_argument("--strict", action="store_true", help="Fail on a scoring, difference or reference mismatch.")
    args = parser.parse_args()
    raw = args.cases.read_bytes()
    fixture = json.loads(raw)
    cases = fixture["cases"]
    digest = sha256(raw).hexdigest()
    args.output.mkdir(parents=True, exist_ok=False)
    (args.output / "cases.json").write_bytes(raw)
    rows = []
    for case in cases:
        with TemporaryDirectory(dir=args.output) as temp:
            report, exports, hashes = predict(case["old"], case["new"], args.xv6_repo, args.source_root, Path(temp))
        row = grade(case, report)
        row["source_sha256"] = hashes
        rows.append(row)
        for suffix, content in exports.items():
            (args.output / f"{case['id']}.{suffix}").write_text(content, encoding="utf-8")
        (args.output / f"{case['id']}.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        print(case["id"], len(row["tp"]), len(row["fp"]), len(row["fn"]), flush=True)
    (args.output / "results.json").write_text(json.dumps({"fixture_sha256": digest, "cases": rows},
                                                         ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    description = fixture.get("description", "前两组取自四个固定内核提交，其余为人工构造的对照。")
    (args.output / "summary.md").write_text(format_summary(rows, digest, description), encoding="utf-8")
    if args.strict and any(row["fp"] or row["fn"] or row["verified"] != row["references"]
                           or not row.get("difference", {}).get("matched", True) for row in rows):
        parser.exit(1, "Function-pair acceptance failed. See results.json.\n")


if __name__ == "__main__":
    main()
