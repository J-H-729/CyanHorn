import json
import tempfile
import unittest
from pathlib import Path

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
            self.assertEqual([item.function_name for item in bundle.functions], ["a", "b"])


if __name__ == "__main__":
    unittest.main()

