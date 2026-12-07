import json
import tempfile
import unittest
from pathlib import Path

from osinsight.analysis import summarize_bundle
from osinsight.data import KernPrismLoader


class KernPrismLoaderTests(unittest.TestCase):
    def test_reads_catalog_and_split_records(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            version = root / "demo" / "abc"
            version.mkdir(parents=True)
            (root / "handoff_catalog.jsonl").write_text(
                json.dumps({"project_id": "demo", "commit_sha": "abc"}) + "\n", encoding="utf-8"
            )
            (version / "project_info.json").write_text(
                json.dumps({"project_id": "demo", "commit_sha": "abc", "project_name": "Demo", "language": "C"}),
                encoding="utf-8",
            )
            (version / "files.jsonl").write_text(
                json.dumps({"file_path": "a.c", "status": "parsed"}) + "\n", encoding="utf-8"
            )
            parts = version / "functions.jsonl.parts"
            parts.mkdir()
            (parts / "part-0002.jsonl").write_text(
                json.dumps({"project_id": "demo", "commit_sha": "abc", "function_id": "f2", "function_name": "b", "file_path": "b.c", "start_line": 2, "end_line": 3}) + "\n", encoding="utf-8"
            )
            (parts / "part-0001.jsonl").write_text(
                json.dumps({"project_id": "demo", "commit_sha": "abc", "function_id": "f1", "function_name": "a", "file_path": "a.c", "start_line": 1, "end_line": 1}) + "\n", encoding="utf-8"
            )
            bundle = KernPrismLoader(root).load_bundle("demo", "abc")
            self.assertEqual(bundle.project.language, ["C"])
            self.assertEqual(len(bundle.files), 1)
            self.assertEqual([item.function_name for item in bundle.functions], ["a", "b"])

    def test_reads_a72_manifest_and_stage_directories(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            version = root / "stored" / "demo-version"
            for stage in ("a3", "a4", "a5", "build_context"):
                (version / stage).mkdir(parents=True)
            (root / "version_manifest.json").write_text(
                json.dumps({
                    "frozen_projects": [{
                        "project_id": "demo",
                        "commit_sha": "abc",
                        "directory": "stored/demo-version",
                    }]
                }),
                encoding="utf-8",
            )
            (version / "project_info.json").write_text(
                json.dumps({"project_id": "demo", "commit_sha": "abc", "project_name": "Demo", "language": "unknown"}),
                encoding="utf-8",
            )
            (version / "a3" / "functions.jsonl").write_text(
                json.dumps({"project_id": "demo", "commit_sha": "abc", "function_id": "f1", "function_name": "a", "file_path": "a.c", "start_line": 1, "end_line": 1}) + "\n",
                encoding="utf-8",
            )
            (version / "a4" / "call_resolution.jsonl").write_text(
                json.dumps({"project_id": "demo", "commit_sha": "abc", "caller_id": "f1", "callee_id": None, "resolution": "unresolved"}) + "\n",
                encoding="utf-8",
            )
            (version / "a4" / "graph_statistics.json").write_text(
                json.dumps({"call_site_count": 7, "edge_count": 2}), encoding="utf-8"
            )
            (version / "a5" / "commits.jsonl").write_text(
                json.dumps({"project_id": "demo", "commit_sha": "abc", "commit_date": "2024-01-01"}) + "\n",
                encoding="utf-8",
            )
            (version / "build_context" / "coverage.json").write_text(
                json.dumps({"status": "exported"}), encoding="utf-8"
            )
            bundle = KernPrismLoader(root).load_bundle("demo", "abc")
            self.assertEqual(KernPrismLoader(root).format_version, "a7.2")
            self.assertEqual(bundle.project.language, [])
            self.assertEqual(len(bundle.functions), 1)
            self.assertEqual(len(bundle.call_edges), 1)
            self.assertEqual(bundle.build_coverage["status"], "exported")
            call_graph = summarize_bundle(bundle)["call_graph"]
            self.assertEqual(call_graph["call_site_count"], 7)
            self.assertEqual(call_graph["internal_edge_count"], 2)
            documents = KernPrismLoader(root).project_documents()
            self.assertEqual(documents[0]["build_context"]["context_calls"], 0)
            self.assertEqual(KernPrismLoader(root).project_documents(exclude_project_id="demo"), [])


if __name__ == "__main__":
    unittest.main()

