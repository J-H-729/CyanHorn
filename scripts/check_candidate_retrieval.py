"""Measure known-source retrieval on anonymous single-file uploads from the frozen catalog."""

import argparse
from collections import Counter
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path, PurePosixPath
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from zipfile import ZipFile

from osinsight.analysis.project_analysis import auxiliary_source
from osinsight.comparison_workflow import _comparison_query, rank_candidates
from osinsight.data import KernPrismLoader
from osinsight.retrieval import BM25Index
from index_c_project import git_read
from zip_project import prepare_uploaded_project


def positions(index, bundle, expected):
    results = {}
    for label, corpus in (("metadata", None), ("with_symbols", index)):
        query = _comparison_query(bundle, corpus)
        ranked = index.search(query, limit=len(index.documents))
        ids = list(dict.fromkeys(item.document_id for item in ranked))
        results[label] = {"query": query, "rank": ids.index(expected) + 1 if expected in ids else None,
                          "ranked_projects": ids}
    ranked, count = rank_candidates(index, bundle, results["with_symbols"]["query"])
    ids = [result.document_id for result, _ in ranked]
    results["automatic"] = {"rank": ids.index(expected) + 1 if expected in ids else None,
                            "ranked_projects": ids, "query_hash_count": count,
                            "shared_hashes": [n for _, n in ranked]}
    return results


def check_snapshot(history, index, source_root, entry, workspace):
    project, commit = entry["project_id"], entry["commit_sha"]
    counts = Counter(row["file_path"] for row in history.iter_snapshot(project, commit, "functions")
                     if row.get("parse_status") in (None, "ok"))
    eligible = sorted(path for path, count in counts.items() if count >= 3
                      and PurePosixPath(path).suffix in (".rs", ".c") and not auxiliary_source(path))
    # Prefer kernel directories, then the first path in lexical order. Ranking plays no role in selection.
    eligible.sort(key=lambda path: not bool({"kernel", "os"} & set(PurePosixPath(path).parts)))
    for path in eligible:
        source = git_read(source_root / f"{project}.git", "show", f"{commit}:{path}")
        if len(source) <= 64 * 1024:
            break
    else:
        raise ValueError(f"No eligible file in {project}")
    archive = BytesIO()
    with ZipFile(archive, "w") as out:
        out.writestr("kernel/sample" + PurePosixPath(path).suffix, source)
    archive.seek(0)
    with TemporaryDirectory(dir=workspace) as temp:
        loader, _ = prepare_uploaded_project(SimpleNamespace(filename="sample.zip", stream=archive), Path(temp))
        upload, = loader.catalog()
        bundle = loader.load_bundle(upload["project_id"], upload["commit_sha"])
        return {"project": project, "commit": commit, "file": path, "source_sha256": sha256(source).hexdigest(),
                "upload_commit": upload["commit_sha"], "uploaded_functions": len(bundle.functions),
                **positions(index, bundle, project)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-root", type=Path, required=True)
    parser.add_argument("--source-root", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--strict", action="store_true", help="Require the original project at rank one for every sample.")
    args = parser.parse_args()
    if args.output.exists():
        parser.error("Choose a new output file")
    args.output.parent.mkdir(parents=True, exist_ok=True)
    history = KernPrismLoader(args.data_root)
    index = BM25Index(history.comparison_documents)
    rows = []
    for entry in history.catalog():
        row = check_snapshot(history, index, args.source_root, entry, args.output.parent)
        rows.append(row)
        print(row["project"], row["metadata"]["rank"], row["with_symbols"]["rank"], row["automatic"]["rank"], flush=True)
    metrics = {label: {f"top_{k}": sum(0 < (r[label]["rank"] or 0) <= k for r in rows) for k in (1, 5)}
               for label in ("metadata", "with_symbols", "automatic")}
    with args.output.open("x", encoding="utf-8") as stream:
        json.dump({"samples": len(rows), "hits": metrics, "cases": rows}, stream, indent=2, ensure_ascii=False)
        stream.write("\n")
    print(metrics)
    if args.strict and (not rows or metrics["automatic"]["top_1"] != len(rows)):
        raise SystemExit("Automatic candidate retrieval missed at least one known source.")


if __name__ == "__main__":
    main()
